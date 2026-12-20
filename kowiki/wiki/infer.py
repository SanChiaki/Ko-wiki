"""infer: derive new edges and defined-class memberships from the ontology's rules.

Deterministic forward chaining to a fixpoint. Every derived fact carries the rule
that produced it and the facts it was derived from, and is written to
derived/inferred.yaml -- never back into the notes.
"""
from __future__ import annotations

import hashlib
import json

import yaml

from .core import INFERRED_PATH, KB, as_list

Triple = tuple[str, str, str]
HEADER = (
    "# 由 `python3 -m kowiki wiki infer` 生成，请勿手改；改了也会被下次运行覆盖。\n"
    "# 这里只有机器推出来的内容，人写的关系在 wiki/ 各笔记的 frontmatter 里。\n"
)


def infer(kb: KB) -> dict:
    """Return {"edges": [...], "classes": [...], "input_hash": str}."""
    onto = kb.ontology
    asserted = kb.asserted_triples()
    known: set[Triple] = set(asserted)
    derived: dict[Triple, dict] = {}

    def add(triple: Triple, rule: str, premises: list[Triple]) -> bool:
        s, rel, o = triple
        if s == o or triple in known or rel not in onto.relations:
            return False
        known.add(triple)
        derived[triple] = {"rule": rule, "because": [" ".join(p) for p in premises]}
        return True

    def index() -> tuple[dict[str, list[tuple[str, str]]], dict[tuple[str, str], list[str]]]:
        by_rel: dict[str, list[tuple[str, str]]] = {}
        out: dict[tuple[str, str], list[str]] = {}
        for s, rel, o in sorted(known):
            by_rel.setdefault(rel, []).append((s, o))
            out.setdefault((s, rel), []).append(o)
        return by_rel, out

    def differ(a: str, b: str, field: str | None) -> bool:
        if not field:
            return True
        return set(as_list(kb.notes[a].meta.get(field))).isdisjoint(as_list(kb.notes[b].meta.get(field)))

    def direct_pass() -> bool:
        """Symmetry, chains and co-target rules: one round. True if anything was added."""
        changed = False
        by_rel, out = index()
        for rel, spec in onto.relations.items():
            if (spec or {}).get("symmetric"):
                for s, o in by_rel.get(rel, []):
                    changed |= add((o, rel, s), "symmetric", [(s, rel, o)])
        for rule in onto.rules:
            target_rel = rule.get("infer")
            if rule.get("kind") == "chain":
                first, second = as_list(rule.get("chain"))
                for a, b in by_rel.get(first, []):
                    for c in out.get((b, second), []):
                        changed |= add((a, target_rel, c), rule["id"], [(a, first, b), (b, second, c)])
            elif rule.get("kind") == "co_target":
                rel = rule.get("relation")
                sources: dict[str, list[str]] = {}
                for s, o in by_rel.get(rel, []):
                    sources.setdefault(o, []).append(s)
                for target in sorted(sources):
                    members = sources[target]
                    for a in members:
                        for b in members:
                            if a != b and differ(a, b, rule.get("require_different")):
                                changed |= add((a, target_rel, b), rule["id"], [(a, rel, target), (b, rel, target)])
        return changed

    def transitive_pass() -> bool:
        changed = False
        by_rel, out = index()
        for rel, spec in onto.relations.items():
            if (spec or {}).get("transitive"):
                for a, b in by_rel.get(rel, []):
                    for c in out.get((b, rel), []):
                        changed |= add((a, rel, c), "transitive", [(a, rel, b), (b, rel, c)])
        return changed

    # Direct rules run to a fixpoint before each transitive step, so that an edge
    # reachable both ways is attributed to the more informative rule.
    while True:
        while direct_pass():
            pass
        if not transitive_pass():
            break

    edges = [
        {"from": s, "rel": rel, "to": o, **derived[(s, rel, o)]}
        for (s, rel, o) in sorted(derived)
    ]
    return {
        "input_hash": input_hash(kb, asserted),
        "edges": edges,
        "classes": _defined_classes(kb, known),
    }


def _defined_classes(kb: KB, known: set[Triple]) -> list[dict]:
    onto = kb.ontology
    results: list[dict] = []
    for class_id in sorted(onto.defined_classes):
        spec = onto.defined_classes[class_id] or {}
        for note_id in sorted(kb.notes):
            note = kb.notes[note_id]
            if not onto.matches(note.types, spec.get("base")):
                continue
            because: list[str] = []
            satisfied = True
            for cond in as_list(spec.get("where")):
                rel = cond.get("relation")
                if cond.get("direction", "out") == "in":
                    peers = sorted(s for s, r, o in known if r == rel and o == note_id)
                else:
                    peers = sorted(o for s, r, o in known if r == rel and s == note_id)
                target_type = cond.get("target_type")
                if target_type:
                    peers = [p for p in peers if onto.matches(kb.notes[p].types, [target_type])]
                domains = sorted({d for p in peers for d in kb.notes[p].domains})
                if len(peers) < int(cond.get("min", 1)) or len(domains) < int(cond.get("min_domains", 0)):
                    satisfied = False
                    break
                arrow = "←" if cond.get("direction", "out") == "in" else "→"
                because.append(f"{rel} {arrow} {', '.join(peers)}（领域：{', '.join(domains)}）")
            if satisfied and as_list(spec.get("where")):
                results.append({"note": note_id, "class": class_id, "because": because})
    return results


def input_hash(kb: KB, asserted: list[Triple]) -> str:
    """Fingerprint of everything inference depends on."""
    onto = kb.ontology.data
    payload = {
        "ontology": {k: onto.get(k) for k in ("types", "relations", "rules", "defined_classes")},
        "notes": {n.id: [n.types, n.domains] for n in kb.notes.values()},
        "edges": asserted,
    }
    blob = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(blob.encode("utf-8")).hexdigest()[:16]


def render(result: dict) -> str:
    body = yaml.safe_dump(
        {"input_hash": result["input_hash"], "edges": result["edges"], "classes": result["classes"]},
        allow_unicode=True, sort_keys=False, width=1000,
    )
    return HEADER + body


def is_current(kb: KB, result: dict | None = None) -> bool:
    path = kb.root / INFERRED_PATH
    if not path.is_file():
        return False
    return path.read_text(encoding="utf-8") == render(result or infer(kb))


def write(kb: KB, result: dict) -> str:
    path = kb.root / INFERRED_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render(result), encoding="utf-8")
    return INFERRED_PATH
