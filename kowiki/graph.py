"""graph: export the knowledge graph (human-written + inferred edges) for agents and viewers."""
from __future__ import annotations

from .core import KB
from .infer import infer


def build(kb: KB, with_inferred: bool = True) -> dict:
    onto = kb.ontology
    result = infer(kb) if with_inferred else {"edges": [], "classes": []}
    classes: dict[str, list[str]] = {}
    for item in result["classes"]:
        classes.setdefault(item["note"], []).append(item["class"])

    nodes = [
        {
            "id": n.id,
            "title": n.title,
            "type": n.type,
            "types": n.types,
            "domain": n.domains,
            "summary": str(n.meta.get("summary") or ""),
            "classes": classes.get(n.id, []),
        }
        for n in (kb.notes[i] for i in sorted(kb.notes))
    ]
    comments = {
        (n.id, rel, target): comment
        for n in kb.notes.values() for rel, target, comment in n.edges if comment
    }
    edges = [
        {"from": s, "rel": rel, "to": o, "inferred": False, "note": comments.get((s, rel, o), "")}
        for s, rel, o in kb.asserted_triples()
    ]
    edges += [
        {"from": e["from"], "rel": e["rel"], "to": e["to"], "inferred": True, "rule": e["rule"], "because": e["because"]}
        for e in result["edges"]
    ]
    return {
        "nodes": nodes,
        "edges": edges,
        "class_members": result["classes"],
        "types": {t: {"label": onto.type_label(t), "parent": (s or {}).get("parent"), "description": (s or {}).get("description", "")} for t, s in onto.types.items()},
        "relations": {r: {"label": onto.relation_label(r), "symmetric": bool((s or {}).get("symmetric")), "transitive": bool((s or {}).get("transitive")), "description": (s or {}).get("description", "")} for r, s in onto.relations.items()},
        "domains": {d: {"label": (s or {}).get("label") or d} for d, s in onto.domains.items()},
        "classes": {c: {"label": (s or {}).get("label") or c, "description": (s or {}).get("description", "")} for c, s in onto.defined_classes.items()},
        "rules": {r["id"]: r.get("description", "") for r in onto.rules if isinstance(r, dict) and r.get("id")},
    }


def neighbourhood(graph: dict, center: str, depth: int = 1) -> dict:
    """Keep only nodes within `depth` hops of `center` (edges followed in both directions)."""
    keep = {center}
    frontier = {center}
    for _ in range(max(depth, 0)):
        nxt = set()
        for e in graph["edges"]:
            if e["from"] in frontier:
                nxt.add(e["to"])
            if e["to"] in frontier:
                nxt.add(e["from"])
        frontier = nxt - keep
        keep |= nxt
    sub = dict(graph)
    sub["nodes"] = [n for n in graph["nodes"] if n["id"] in keep]
    sub["edges"] = [e for e in graph["edges"] if e["from"] in keep and e["to"] in keep]
    sub["class_members"] = [c for c in graph["class_members"] if c["note"] in keep]
    return sub


def _quote(text: str) -> str:
    return text.replace('"', "'")


def to_mermaid(graph: dict) -> str:
    lines = ["graph LR"]
    names = {n["id"]: f"n{i}" for i, n in enumerate(graph["nodes"])}
    for n in graph["nodes"]:
        label = graph["types"].get(n["type"], {}).get("label", n["type"])
        lines.append(f'  {names[n["id"]]}["{_quote(n["title"])}<br/><small>{_quote(label)}</small>"]')
    for e in graph["edges"]:
        label = _quote(graph["relations"].get(e["rel"], {}).get("label", e["rel"]))
        arrow = "-.->" if e["inferred"] else "-->"
        lines.append(f'  {names[e["from"]]} {arrow}|{label}| {names[e["to"]]}')
    return "\n".join(lines) + "\n"


def to_dot(graph: dict) -> str:
    lines = ["digraph kowiki {", "  rankdir=LR;", "  node [shape=box];"]
    for n in graph["nodes"]:
        lines.append(f'  "{n["id"]}" [label="{_quote(n["title"])}"];')
    for e in graph["edges"]:
        label = _quote(graph["relations"].get(e["rel"], {}).get("label", e["rel"]))
        style = ' style=dashed' if e["inferred"] else ""
        lines.append(f'  "{e["from"]}" -> "{e["to"]}" [label="{label}"{style}];')
    lines.append("}")
    return "\n".join(lines) + "\n"
