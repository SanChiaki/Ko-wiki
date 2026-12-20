"""dashboard: a single-file HTML page to watch the wiki and its ontology grow.

Everything is computed from the knowledge base's files; nothing calls an LLM or
the network, and the page itself loads nothing from the internet. Growth over
time comes from snapshots in derived/history.jsonl (one per day, written by
`index` and `dashboard`), optionally back-filled from the knowledge base's git
history.
"""
from __future__ import annotations

import datetime
import json
import re
import subprocess
import tarfile
import tempfile
from pathlib import Path

import yaml

from . import graph as graph_mod
from . import lint as lint_mod
from .core import DERIVED_DIR, FRONTMATTER, KB, PROPOSALS_DIR, as_list

HISTORY_PATH = f"{DERIVED_DIR}/history.jsonl"
DASHBOARD_PATH = f"{DERIVED_DIR}/dashboard.html"
TEMPLATE = Path(__file__).resolve().parent / "dashboard.html"
LOG_HEADING = re.compile(r"^##\s*\[([^\]]+)\]\s*([^|\n]+?)\s*(?:\|\s*(.*?))?\s*$")
METRICS = (
    "notes", "asserted_edges", "inferred_edges", "types", "types_used",
    "relations", "relations_used", "domains", "domains_used", "sources", "proposals_open",
)


# -- snapshots ---------------------------------------------------------------
def snapshot(kb: KB, date: str | None = None) -> dict:
    """Counts for the three layers. TBox = types, RBox = relations, ABox = pages and their edges."""
    from .infer import infer

    onto = kb.ontology
    triples = kb.asserted_triples()
    used_types = {t for n in kb.notes.values() for t in n.types if t in onto.types}
    used_rels = {r for _, r, _ in triples if r in onto.relations}
    used_domains = {d for n in kb.notes.values() for d in n.domains}
    return {
        "date": date or datetime.date.today().isoformat(),
        "notes": len(kb.notes),
        "asserted_edges": len(triples),
        "inferred_edges": len(infer(kb)["edges"]),
        "types": len(onto.types),
        "types_used": len(used_types),
        "relations": len(onto.relations),
        "relations_used": len(used_rels),
        "domains": len(onto.domains),
        "domains_used": len(used_domains),
        "sources": sum(onto.matches(n.types, ["source"]) for n in kb.notes.values()),
        "proposals_open": sum(p["status"] == "open" for p in proposals(kb)),
    }


def read_history(kb: KB) -> list[dict]:
    path = kb.root / HISTORY_PATH
    rows: list[dict] = []
    if not path.is_file():
        return rows
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            row = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(row, dict) and row.get("date"):
            rows.append(row)
    return rows


def _write_history(kb: KB, rows: list[dict]) -> None:
    by_date: dict[str, dict] = {}
    for row in rows:
        by_date[str(row["date"])] = row  # later rows for the same day win
    path = kb.root / HISTORY_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    text = "".join(json.dumps(by_date[d], ensure_ascii=False, sort_keys=True) + "\n" for d in sorted(by_date))
    path.write_text(text, encoding="utf-8")


def record(kb: KB, date: str | None = None) -> dict:
    """Append today's snapshot to derived/history.jsonl, replacing an earlier one from the same day."""
    snap = snapshot(kb, date)
    _write_history(kb, read_history(kb) + [snap])
    return snap


def backfill_from_git(kb: KB, limit: int = 120) -> int:
    """Rebuild one snapshot per day from the git history of the knowledge base, if it is in a git repository.

    Days that already have a snapshot are kept. Returns how many days were added.
    """
    root = kb.root.resolve()

    def git(*args: str) -> str:
        return subprocess.run(["git", "-C", str(root), *args], check=True, capture_output=True, text=True).stdout

    try:
        prefix = git("rev-parse", "--show-prefix").strip()
        top = git("rev-parse", "--show-toplevel").strip()
        lines = git("log", "--format=%H %cI", "--", "wiki", "schema").splitlines()
    except (OSError, subprocess.CalledProcessError):
        return 0
    last_per_day: dict[str, str] = {}
    for line in reversed(lines):  # oldest first, so the last commit of each day wins
        sha, stamp = line.split(" ", 1)
        last_per_day[stamp[:10]] = sha
    existing = {str(r["date"]) for r in read_history(kb)}
    days = [d for d in sorted(last_per_day) if d not in existing]
    if len(days) > limit:  # keep the shape of the curve without replaying every day
        step = len(days) / limit
        days = [days[int(i * step)] for i in range(limit)]
    added: list[dict] = []
    for day in days:
        with tempfile.TemporaryDirectory() as tmp:
            archive = Path(tmp) / "snap.tar"
            paths = [f"{prefix}wiki", f"{prefix}schema"]
            try:
                subprocess.run(
                    ["git", "-C", top, "archive", "--format=tar", "-o", str(archive), last_per_day[day], "--", *paths],
                    check=True, capture_output=True,
                )
                with tarfile.open(archive) as tar:
                    members = [m for m in tar.getmembers() if m.isfile() or m.isdir()]
                    options = {"filter": "data"} if hasattr(tarfile, "data_filter") else {}
                    tar.extractall(tmp, members=members, **options)
            except (OSError, subprocess.CalledProcessError, tarfile.TarError):
                continue
            past = KB(Path(tmp) / prefix)
            if past.notes:
                added.append(snapshot(past, day))
    if added:
        _write_history(kb, read_history(kb) + added)
    return len(added)


# -- other inputs --------------------------------------------------------------
def log_events(kb: KB) -> list[dict]:
    """Headings of log.md: `## [date] operation | object`."""
    path = kb.root / "log.md"
    if not path.is_file():
        return []
    events = []
    for line in path.read_text(encoding="utf-8").splitlines():
        m = LOG_HEADING.match(line.strip())
        if m:
            events.append({"date": m.group(1).strip(), "op": m.group(2).strip(), "target": (m.group(3) or "").strip()})
    return events


def proposals(kb: KB) -> list[dict]:
    folder = kb.root / PROPOSALS_DIR
    out: list[dict] = []
    if not folder.is_dir():
        return out
    for path in sorted(folder.glob("*.md")):
        if path.name == "README.md" or path.name.startswith("_"):
            continue
        match = FRONTMATTER.match(path.read_text(encoding="utf-8"))
        try:
            meta = yaml.safe_load(match.group(1)) if match else {}
        except yaml.YAMLError:
            meta = {}
        meta = meta if isinstance(meta, dict) else {}
        out.append({
            "file": kb.rel(path),
            "proposed": str(meta.get("proposed") or path.stem),
            "kind": str(meta.get("kind") or "type"),
            "status": str(meta.get("status") or "open"),
            "candidates": len(as_list(meta.get("candidates"))),
        })
    return out


# -- page --------------------------------------------------------------------
def build_data(kb: KB) -> dict:
    onto = kb.ontology
    graph = graph_mod.build(kb)
    problems, _ = lint_mod.lint(kb)
    frozen = [str(t) for t in as_list(onto.governance.get("frozen_top_level"))]

    def top(type_id: str) -> str:
        chain = onto.ancestors(type_id)
        return chain[-1] if chain else type_id

    direct = {t: 0 for t in onto.types}
    for n in kb.notes.values():
        if n.type in direct:
            direct[n.type] += 1
    types = {}
    for t, spec in onto.types.items():
        spec = spec or {}
        types[t] = {
            "label": onto.type_label(t),
            "parent": spec.get("parent"),
            "top": top(t),
            "description": str(spec.get("description") or ""),
            "count": direct[t],
            "frozen": t in frozen,
        }
    for t, entry in types.items():
        entry["total"] = sum(direct[s] for s in types if onto.is_a(s, t))

    rule_counts: dict[str, int] = {}
    rel_counts: dict[str, list[int]] = {r: [0, 0] for r in onto.relations}
    for e in graph["edges"]:
        if e["rel"] in rel_counts:
            rel_counts[e["rel"]][1 if e["inferred"] else 0] += 1
        if e["inferred"]:
            rule_counts[e["rule"]] = rule_counts.get(e["rule"], 0) + 1
    relations = {}
    for r, spec in onto.relations.items():
        spec = spec or {}
        relations[r] = {
            "label": onto.relation_label(r),
            "description": str(spec.get("description") or ""),
            "symmetric": bool(spec.get("symmetric")),
            "transitive": bool(spec.get("transitive")),
            "domain": [str(x) for x in as_list(spec.get("domain"))],
            "range": [str(x) for x in as_list(spec.get("range"))],
            "asserted": rel_counts[r][0],
            "inferred": rel_counts[r][1],
        }

    domains = {d: {"label": v["label"], "count": 0} for d, v in graph["domains"].items()}
    for n in kb.notes.values():
        for d in n.domains:
            domains.setdefault(d, {"label": d, "count": 0})["count"] += 1

    nodes = [{
        "id": n["id"], "title": n["title"], "type": n["type"], "top": top(n["type"]) if n["type"] in onto.types else n["type"],
        "domain": n["domain"], "summary": n["summary"], "classes": n["classes"],
    } for n in graph["nodes"]]

    rules = [{"id": "symmetric", "description": "对称关系自动补上反方向", "count": rule_counts.get("symmetric", 0)},
             {"id": "transitive", "description": "传递关系自动连成链", "count": rule_counts.get("transitive", 0)}]
    rules += [{"id": r["id"], "description": str(r.get("description") or ""), "count": rule_counts.get(r["id"], 0)}
              for r in onto.rules if isinstance(r, dict) and r.get("id")]
    members: dict[str, list[str]] = {}
    for c in graph["class_members"]:
        members.setdefault(c["class"], []).append(c["note"])
    classes = [{"id": c, "label": v["label"], "description": v["description"], "members": members.get(c, [])}
               for c, v in graph["classes"].items()]

    today = snapshot(kb)
    history = [r for r in read_history(kb) if r.get("date") != today["date"]] + [today]
    history.sort(key=lambda r: str(r["date"]))

    return {
        "generated": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        "root": kb.root.resolve().name,
        "governance": {
            "frozen": frozen,
            "new_type_min_instances": onto.governance.get("new_type_min_instances"),
            "prune_below_instances": onto.governance.get("prune_below_instances"),
        },
        "types": types,
        "relations": relations,
        "domains": domains,
        "nodes": nodes,
        "edges": graph["edges"],
        "rules": rules,
        "classes": classes,
        "history": [{k: r.get(k) for k in ("date", *METRICS)} for r in history],
        "events": log_events(kb),
        "problems": [p.as_dict() for p in problems],
        "proposals": proposals(kb),
    }


def render(data: dict) -> str:
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    return TEMPLATE.read_text(encoding="utf-8").replace("/*__KOWIKI_DATA__*/null", blob)


def write(kb: KB, output: str | Path | None = None) -> Path:
    path = Path(output) if output else kb.root / DASHBOARD_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(build_data(kb)), encoding="utf-8")
    return path
