"""Reviewable ontology evolution. Planning has no authority to write a draft or run a model."""

from __future__ import annotations

from copy import deepcopy

from ....ontology import require, text
from ....sources import fingerprint
from . import impact
from .migration import migrate
from .operations import KINDS, OPS, Edits, inventory, validate

FORMAT = "ko-evolution/1"


def counts(packets):
    """Count requested operations, independently of the number of incidental reference edits."""
    result = {kind: dict.fromkeys(OPS, 0) for kind in KINDS}
    for packet in packets:
        for edit in packet["operations"]:
            result[edit["kind"]][edit["op"]] += 1
    return {k: v for k, v in result.items() if k in ("object", "property", "relation") or any(v.values())}


def propose(items, operations, evidence):
    """Seal untrusted operations against a real inventory and host-provided passages.

    Retain only actually cited passages. A valid edit language does not imply that
    the resulting migration is possible, or that it has been approved.
    """
    require(isinstance(evidence, list), "请提供原文依据")
    validate(operations, evidence)
    numbers = sorted({n for row in operations for n in row["evidence"]})
    points = [deepcopy(evidence[n - 1]) for n in numbers]
    require(all(type(p) is dict and text(p.get("quote")) and text(p.get("location") or p.get("where"))
                for p in points), "缺少引文和可核对位置")
    rows = [{**deepcopy(edit), "evidence": [numbers.index(n) + 1 for n in edit["evidence"]]} for edit in operations]
    proposal = {"format": FORMAT, "base": fingerprint(items), "operations": rows, "evidence": points}
    return {**proposal, "id": fingerprint(proposal)}


def verify(items, proposal):
    require(type(proposal) is dict and proposal.get("format") == FORMAT
            and proposal.get("id") == fingerprint({k: v for k, v in proposal.items() if k != "id"}),
            "本体提案或依据已变化")
    require(proposal["base"] == fingerprint(items), "本体已变化，须基于当前定义重新提议")
    require(proposal == propose(items, proposal["operations"], proposal["evidence"]), "本体操作或引文不符")


def diff(before, after):
    """Definition-level view. Property changes must remain visible even when counts stay flat."""
    result = []
    for key in sorted(before.keys() | after.keys()):
        old, new = before.get(key), after.get(key)
        if old == new:
            continue
        result.append({"id": key, "kind": (old or new)["kind"],
                       "op": "delete" if new is None else "add" if old is None else "modify",
                       "before": old, "after": new})
    return result


def plan(items, proposal, *, sources=None, origins=None):
    """Build a complete proposed version, retaining evidence outside executable definitions."""
    verify(items, proposal)
    require(all(v["kind"] in {*KINDS, "method", "guidance"} and v.get("origin") != "delivery"
                for v in items.values()), "绑定交付组件的定义需由组件维护者迁移")
    before = inventory(items)
    edits = Edits(before, proposal["operations"])
    citations = {}
    for row in proposal["operations"]:
        points = [proposal["evidence"][n - 1] for n in row["evidence"]]
        require(any(p.get("kind") != "visual" for p in points), "图像判读不能独立作为结构修改的依据")
        for target in row["to"]:
            citations[edits.ids[target["id"]]] = points
    return compiled(items, edits, proposal["id"], citations, sources=sources, origins=origins)


def compiled(items, edits, ident, citations, *, sources=None, origins=None, confirmed=()):
    """Shared by reviewed proposals and by a change of the referenced ontology version."""
    before = edits.base
    updated, proofs = migrate(items, edits, sources or {}, citations, confirmed)
    after = inventory(updated)
    changes = diff(before, after)
    require(changes, "整组操作没有改变本体")
    changed = {row["id"] for row in changes}
    mapping = edits.mapping()
    history = {}
    for key, prior in (origins or {}).items():
        for dst in mapping.get(key, []):
            if len(mapping[key]) == 1:
                rows = history.setdefault(dst, [])
                rows.extend(deepcopy(r) for r in prior if r not in rows)
    for key, proof in citations.items():
        rows = history.setdefault(key, [])
        rows.extend(deepcopy(p) for p in proof if p not in rows)
    moved = {k: v for k, v in mapping.items() if v != [k]}
    affected = impact.scope(before, after, changed, mapping)
    result = {"proposal": ident, "items": updated, "decisionSources": proofs,
              "origins": history, "changes": changes, "migrations": moved, "affected": affected}
    return {**result, "digest": fingerprint(result)}


def preview(items, proposal, **context):
    """Keep blocked proposals inspectable, without leaking any partly migrated definitions."""
    try:
        result = plan(items, proposal, **context)
    except ValueError as exc:
        return {"blocked": str(exc)[:500]}
    return {k: result[k] for k in ("digest", "changes", "migrations", "affected")}
