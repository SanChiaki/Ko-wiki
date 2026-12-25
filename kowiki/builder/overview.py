"""Version-bound aggregates. Never synthesize grades from execution counts or mix benchmarks."""

from __future__ import annotations

from collections import Counter
from itertools import chain

from ..agent.provenance import TAGS, tag
from ..ontology import require
from ..quality import capability
from ..sources import fingerprint
from . import decision_loop, knowledge, materials, repository, runs


def counts(s):
    cards = list(s["items"].values())
    objects = {v["key"] for v in cards if v["kind"] == "object"}
    types = Counter(v["kind"] for v in cards)
    sizes = {
        "decisions": types["decision"], "objects": len(objects),
        "relations": sum(v["kind"] == "relation" and v.get("start") in objects
                         and v.get("target") in objects for v in cards),
        "functions": types["function"] + types["method"], "actions": types["action"],
    }
    # Count one learned source per original file. Reusing a file in another case
    # does not multiply its weight. Conflicting labels need explicit resolution.
    active = knowledge.learned(s)
    unique = {}
    for d in materials.pick(s, materials.SOURCES):
        if d["id"] in active:
            unique.setdefault(d["sha"], set()).add(tag(d))
    distribution = Counter(next(iter(v)) if len(v) == 1 else "" for v in unique.values())
    return {**sizes, "ontology": sum(sizes.values()) - sizes["decisions"],
            "knowledge": len(unique), "tags": {k: distribution[k] for k in TAGS},
            "unclassified": distribution[""]}


def stamp(s, record, kind):
    """Capture immediately before the report is appended to a new revision."""
    if kind == "history":
        basis = [record["decision"], record.get("element", ""), record["baseline"], capability.VERSION]
    else:
        basis = [sorted((d["use"], d["sha"]) for d in materials.pick(s, materials.SEALED)),
                 record.get("policy"), record.get("threshold"),
                 (record.get("ontology", {}).get("capability") or {}).get("version")]
    return {"rev": s["rev"], "version": s["version"], "sizes": counts(s),
            "suite": fingerprint([kind, *basis])}


def _prior(db, s, actor, kind, record):
    # Recover only the revision which first stored this exact legacy report.
    # Never substitute today's ontology or source count for an old measurement.
    path = "$.decisionReports" if kind == "history" else "$.sealedRuns"
    row = db.execute(
        """SELECT b.rev FROM builds b, json_each(b.data, ?) e
           WHERE b.id=? AND b.lab=? AND b.team=? AND b.rev<=?
           AND json_extract(e.value, '$.id')=? ORDER BY b.rev LIMIT 1""",
        (path, s["id"], s["lab"], s["team"], s["rev"], record["id"]),
    ).fetchone()
    if not row:
        return None
    # An ordinary assessment tests the prior revision. A DORA amendment and
    # replay may have committed atomically in the report's own revision.
    for rev in (row["rev"] - 1, row["rev"]):
        if rev < 1:
            continue
        prior = repository.load(db, s["id"], actor, s["lab"], rev)
        if runs.definition(prior) == record.get("definition"):
            return stamp(prior, record, kind)
    return None


def read(store, db, s, actor, params):
    require(str(s["rev"]) == str(params.get("rev")), "草稿已更新，请刷新概览")
    current = runs.verified(s)
    reports = s.get("decisionReports", [])
    history = [("history", r) for r in reports]
    tests = [("independent", r) for r in s.get("sealedRuns", [])]
    groups = {}
    missing = 0
    for kind, r in chain(tests, history):
        if kind == "history":
            baseline, score = decision_loop.replay_metrics(store, s, r)
            if not baseline:
                missing += 1
                continue
            r = {**r, "baseline": baseline}
        meta = r.get("measurement") or _prior(db, s, actor, kind, r)
        if not meta:
            missing += 1
            continue
        if kind == "history":
            card = {"decisions": score}
            name = "历史回放 · " + (r.get("element") or r["name"])
            valid = decision_loop.current(s, r)
        else:
            card = r.get("ontology", {}).get("capability")
            if not card:
                missing += 1
                continue
            name = "独立验收"
            valid = bool(current and r["id"] == current["id"])
        key = (kind, meta["suite"], card.get("version") or card["decisions"].get("version"))
        group = groups.setdefault(key, {"label": name, "kind": kind, "points": []})
        group["points"].append({
            "id": r["id"], "time": r["time"], "rev": meta["rev"], "version": meta["version"],
            "sizes": meta["sizes"], "current": valid,
            "scores": {k: card.get(k) for k in ("facts", "decisions", "total")},
        })
    series = sorted(groups.values(), key=lambda v: v["points"][-1]["rev"], reverse=True)
    series.sort(key=lambda v: (not any(p["current"] for p in v["points"]), v["kind"] != "independent"))
    return {"series": series, "missing": missing, "rev": s["rev"]}
