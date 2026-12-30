"""Replay one pending wording change on the frozen decision reports, before anyone merges it.

The replay belongs to the pending change. It never edits a definition, and a stale
one never unlocks a merge. Hosts only pass a change id here, never a result.
"""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..quality import reassessment
from ..sources import fingerprint
from ..workspace.agent_host import _package_for
from ..workspace.exclusive import exclusive
from ..workspace.store import now, short, uid
from . import bridge, citations, decision_loop, runs

ACTION = "replayChange"
HOSTS = {"dsh": "DSH"}
SUPERSEDED = "由同一次对话的新版本取代"
EXPIRED = "这份评测已经失效，请重新回放，再从新的评测开始对话"
LIMITS = {"atMost": "至多", "atLeast": "至少", "sum": "合计"}


class Expired(ValueError):
    """The result a conversation set out from no longer describes the draft."""


def talk(s, via):
    """Which conversation proposes this. One about a report may only propose while that result still holds."""
    require(isinstance(via, dict) and via.get("host") in HOSTS and isinstance(via.get("conversation"), str)
            and 0 < len(via["conversation"]) <= 80, "对话提案需要注明来自哪次对话")
    if via.get("report"):
        standing(s, via["report"])
    return {k: via[k] for k in ("host", "conversation", "report") if via.get(k)}


def cite(store, s, b, actor):
    """Quotes are checked before the writer lock. The draft keeps only what was found."""
    return {**talk(s, b["via"]), "basis": citations.verify(store, s, b["via"].get("basis"), actor)}


def origin(s, b, actor, via):
    """Mark a change drafted with a Harness. Its own earlier version is withdrawn, never another person's."""
    require(b.get("editAs") == "wording", "对话中只能提出文字修改")
    talk(s, via)  # Another definition may have been merged while the quotes were being checked.
    if b.get("replaces"):
        supersede(s, b["replaces"], via, actor)
    return via


def supersede(s, key, via, actor):
    """Withdraw the earlier version in the same revision that records the next one, whichever kind either is."""
    review = {"by": actor.name, "time": now(), "why": SUPERSEDED}
    change, state = s["changes"].get(key), s.get("evolutionState", {})
    if change:
        prior, still = {**change.get("via", {}), "by": change["by"]}, change["status"] == "pending"
    else:
        prior, still = state.get("talks", {}).get(key, {}), key not in state.get("reviews", {})
    require(still and prior.get("conversation") == via["conversation"] and prior["by"] == actor.name,
            "只能替换本次对话里待复核的修改")
    if change:
        change.update(status="cancel", review=review)
    else:
        state.setdefault("reviews", {})[key] = {**review, "outcome": "dismiss"}


def latest(records, key):
    """Follow a report through the merges it led to, so a later question reads the current result."""
    record = next((r for r in records if r["id"] == key), None)
    while record and (later := next((r for r in records if r.get("replayOf") == record["id"]), None)):
        record = later
    return record


def standing(s, key):
    record = latest(s.get("decisionReports", []), key)
    if not record or not decision_loop.current(s, record):
        raise Expired(EXPIRED)
    return record


def unhooked(s, before, after):
    """Knowledge lookups are keyed by the exact wording. A text edit must not silently drop one."""
    from . import wiki

    if not s.get("wiki"):
        return []
    prior = {t["term"] for t in (wiki.impact(s, before) or {"terms": []})["terms"] if t["stale"]}
    return [t["wording"] for t in (wiki.impact(s, after) or {"terms": []})["terms"]
            if t["stale"] and t["term"] not in prior]


def _candidate(s, change):
    candidate = deepcopy(s)
    candidate["items"][change["item"]] = deepcopy(change["after"])
    return candidate


def _affected(before, after):
    """Compare compiled decisions, so shared logic reaches every decision that reads it."""
    old, new = before["graph"], after["graph"]
    cards = {k: {"kind": "object", "key": k} for k, v in new["objects"].items() if v != old["objects"].get(k)}
    keys = {k for k, d in new["decisions"].items()
            if d != old["decisions"].get(k) or cards.keys() & {*d["inputs"], *d["outputs"]}}
    return sorted(set().union(*(decision_loop._affected(new, k, cards) for k in keys)))


def _references(s, affected):
    found = {}
    for record in reversed(s.get("decisionReports", [])):
        if record["decision"] in affected and decision_loop.current(s, record) and record["summary"]["cases"]:
            found.setdefault((record["decision"], record["element"], record["case"]), record)
    return list(found.values())


def _basis(s, change, affected):
    growth = s.get("growth", {})
    return fingerprint([runs.definition(s), s["name"], runs.input_guards(s), growth.get("source"), bridge.source_key(s),
                        growth.get("decisionSources", {}), s.get("ontologySources", {}),
                        change["before"], change["after"], [r["report"] for r in _references(s, affected)]])


def current(s, change):
    replay = change.get("replay")
    return bool(replay and change["status"] == "pending" and s["items"].get(change["item"]) == change["before"]
                and replay["basis"] == _basis(s, change, replay["affected"]))


def dependencies(s, key):
    """Minutes of model work may finish after an unrelated note or upload, never after another definition."""
    change = s["changes"].get(key)
    return [change, runs.definition(s), s.get("growth"), s.get("ontologySources"),
            [r["id"] for r in s.get("decisionReports", [])]]


def prepare(store, s, b, actor):
    decision_loop.authorized(s, b)
    change = s["changes"].get(b.get("key"))
    require(change and change["status"] == "pending", "请选择待复核的修改")
    require(change.get("wordingOnly") and "proposedTerms" not in change, "合入前重跑只适用于文字修改")
    require(change["before"] == s["items"].get(change["item"]), "原定义已变化，请重新提出修改")
    candidate = _candidate(s, change)
    before, after = (_package_for(store, runs.snapshot(v)) for v in (s, candidate))
    require(before["digest"] != after["digest"], "这次修改没有改变判断内容，不需要重跑")
    affected = _affected(before, after)
    references, comparable = [], set(bridge.replayed_agents(store, s))
    for record in _references(s, affected):
        report = runs.get_json(store, s, record["report"])
        # A guard added after the benchmark changes the package. Only the same definition is comparable.
        if report["agent"] in comparable:
            references.append((record, report))
    require(references, "这条判断还没有当前版本的评测，请先回放决策，再重跑修改")
    number = len(change.get("replays", [])) + 1
    source = bridge.replay_session(store, s)
    rows, deltas = [], []
    for record, report in references:
        # A repeated attempt asks the model again. Resuming an interrupted attempt reuses its receipts.
        folder = source.path / "change-replays" / fingerprint([change["id"], after["digest"], record["report"], number])
        with exclusive(("benchmark", str(folder))):
            result = reassessment.replay(after, source, report, folder)
        delta = reassessment.changes(report, result)
        deltas.append(delta)
        rows.append({
            "reference": record["id"], "report": runs.put_json(store, s, result),
            **{k: result[k] for k in ("decision", "case", "name", "element", "summary", "baseline")},
            "scopeMetrics": result.get("scopeMetrics"),
            "changed": len(delta["changed"]), "regressions": len(delta["regressions"]),
            "conditions": sum(bool(d.get("conditionOnly")) for d in delta["changed"]),
        })
    covered = {record["decision"] for record, _ in references}
    return {
        "id": uid("replay"), "number": number, "basis": _basis(s, change, affected), "affected": affected,
        "items": fingerprint(candidate["items"]), "agent": after["digest"], "reports": rows,
        "asset": runs.put_json(store, s, deltas), "changed": sum(r["changed"] for r in rows),
        "regressions": sum(r["regressions"] for r in rows), "conditions": sum(r["conditions"] for r in rows),
        "uncovered": [after["graph"]["decisions"][k]["label"] for k in affected if k not in covered],
        "time": now(), "by": actor.name,
    }


def apply(s, b, prepared):
    change = s["changes"][b["key"]]
    change["replay"] = prepared
    change.setdefault("replays", []).append(
        {k: prepared[k] for k in ("id", "number", "changed", "regressions", "time", "by")})
    result = f"变差 {prepared['regressions']} 项" if prepared["regressions"] else "未发现变差"
    return f"第 {prepared['number']} 次按修改重跑 · {result}，草稿未变"


def gate(s, change, b):
    """Runs inside the merge transaction, on the live draft."""
    if not change.get("via") and not b.get("replay"):
        return None
    replay = change.get("replay")
    require(replay, "这条修改来自对话，请先按修改重跑，再决定是否合入")
    require(current(s, change), "重跑之后草稿、案例或修改有变化，请重新重跑")
    require(b.get("replay") == replay["id"], "请按最近一次重跑结果确认")
    if not replay["regressions"]:
        return {"replay": replay["id"]}
    require(b.get("acceptRegressions") is True, f"重跑有 {replay['regressions']} 项变差，请逐项核对后单独确认")
    return {"replay": replay["id"], "regressions": replay["regressions"],
            "regressionWhy": short(b.get("regressionWhy"), 900)}


def settle(s, change, actor):
    """The checked result becomes the current report, so the next reader sees the merged wording."""
    from .overview import stamp

    replay = change["replay"]
    require(fingerprint(s["items"]) == replay["items"], "合入内容与重跑时不一致，请重新重跑")
    proofs = s["growth"].get("decisionSources", {})
    for row in replay["reports"]:
        record = {
            **{k: row[k] for k in ("decision", "case", "name", "element", "summary", "scopeMetrics", "baseline",
                                   "report", "regressions")},
            "id": uid("benchmark"), "sourceTags": decision_loop._labels(s), "definition": runs.definition(s),
            "source": bridge.source_key(s), "provenance": fingerprint(proofs.get(row["decision"])),
            "time": now(), "by": actor.name, "change": change["id"], "replayOf": row["reference"],
        }
        record["measurement"] = {**stamp(s, record, "history"), "rev": s["rev"] + 1}
        s["decisionReports"].append(record)


def listed(s, change):
    """Counts and freshness for the draft view. Files stay behind the detail request."""
    if not change.get("replay"):
        return change
    return {**{k: v for k, v in change.items() if k != "replays"}, "replay": _summary(s, change)}


def _summary(s, change):
    replay = change["replay"]
    return {**{k: replay[k] for k in ("id", "number", "changed", "conditions", "regressions", "uncovered", "time", "by")},
            "reports": len(replay["reports"]), "current": current(s, change)}


def _value(output, value):
    if value["status"] == "unknown" or value["value"] is None:
        return "待核" + (f"（{value['condition']}）" if value.get("condition") else "")
    text = f"{value['value']} {output['unit']}".strip()
    return text + (f"（{value['condition']}）" if value.get("condition") else "")


def detail(store, s, key):
    """What a reviewer reads before merging, independent of any host."""
    change = s["changes"].get(key)
    require(change and change.get("wordingOnly"), "找不到这条文字修改")
    result = {
        "id": key, "status": change["status"], "item": change["item"], "title": change["after"]["title"],
        "before": change["before"]["body"], "after": change["after"]["body"],
        "beforeTitle": change["before"]["title"], "why": change["why"], "by": change["by"], "time": change["time"],
        "via": {**change["via"], "label": HOSTS[change["via"]["host"]]} if change.get("via") else None,
        "attempts": len(change.get("replays", [])),
    }
    if review := change.get("review"):
        result["review"] = {k: review[k] for k in ("by", "time", "why", "regressions", "regressionWhy") if k in review}
    if not change.get("replay"):
        return result
    replay = change["replay"]
    rows = []
    for row, delta in zip(replay["reports"], runs.get_json(store, s, replay["asset"]), strict=True):
        report = runs.get_json(store, s, row["report"])
        fields = report["outputs"]
        scopes = {}
        for case in report["cases"]:
            scopes.setdefault(case["scope"], case["title"])
        regressions = []
        for item in delta["regressions"]:
            if item["section"] == "expected":
                name = fields[item["subject"]]["label"]
            else:
                terms, kind, value = item["subject"]
                name = "、".join(fields[k]["label"] for k in terms) + f" {LIMITS[kind]} {value}"
            regressions.append({"where": scopes[item["scope"]], "name": name, "before": item["before"], "after": item["after"]})
        rows.append({
            "name": row["element"] or row["name"], "case": row["case"], "reference": row["reference"],
            "before": delta["before"], "after": delta["after"], "regressions": regressions,
            "changed": [{"where": scopes.get(d["scope"], ""), "name": d["label"],
                         "before": _value(fields[d["key"]], d["before"]), "after": _value(fields[d["key"]], d["after"]),
                         "conditionOnly": bool(d.get("conditionOnly"))}
                        for d in delta["changed"]],
        })
    result["replay"] = {**_summary(s, change), "rows": rows}
    return result
