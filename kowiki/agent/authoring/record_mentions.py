"""Optional trial projection of an observed set of input names in a companion slot.

No keyword dictionary, new target values or calls. Ambiguous or contradictory
patterns do not travel. A model must still select the projection for its task.
"""
from __future__ import annotations

from ...sources import fingerprint
from .. import algebra, row_plan


def _alternatives(plan, field):
    """Only substitutions used as alternatives in the learned calculation."""
    ref = "$" + field
    replacements = set()
    contexts = set()

    def visit(expr):
        if type(expr) is not list:
            return
        op, *args = expr
        if op == "if" and args[0] == ["isNull", ref] and args[2] == ref and isinstance(args[1], str):
            replacements.add(args[1])
        if op in algebra.NUM:
            # Two branches using the same operation and remaining operand
            # supply alternatives for one slot; never try arbitrary numbers.
            for pos in (0, 1):
                if isinstance(args[pos], str):
                    contexts.add((op, pos, fingerprint(args[1 - pos]), args[pos]))
        for arg in args:
            visit(arg)

    for step in plan["steps"]:
        visit(step["expr"])
    slots = {ctx[:3] for ctx in contexts if ctx[3] == ref}
    replacements.update(v for *slot, v in contexts if tuple(slot) in slots)
    return [k for k, f in plan["inputs"].items()
            if f["type"] == "number" and not f["nullable"] and "$" + k in replacements]


def _witness(plan, records, pattern, name, marker):
    """A sufficient hypothetical scenario, never an assertion of actual evidence."""
    by = pattern["by"]
    outputs = [o["name"] for o in plan["outputs"] if o["type"] == "number"]
    selected = [r for r in records if r["y"][by] in pattern["active"]
                and all(r["y"][k] is not None for k in outputs)
                and row_plan.mentions(pattern, r["x"], r["y"]) == [name]]
    if not selected:
        return None
    literals = {w for step in plan["steps"] for w in row_plan.literals(step["expr"])}
    alternatives = {r["x"][name] for r in records if r["x"][name] in literals and r["x"][name] != marker}
    missing = [k for k, f in plan["inputs"].items() if f["type"] == "number" and f["nullable"]
               and all((r["x"][k] is None) == (r["x"][name] == marker) for r in records)]
    if len(missing) > 1:
        return None
    fills = [{missing[0]: other} for other in _alternatives(plan, missing[0])] if missing else [{}]
    if len(alternatives) * len(fills) > 24:
        return None
    candidates = []
    for value in sorted(alternatives):
        for fill in fills:
            test = {"value": value, "fill": fill}
            if all(row_plan.reproduces(plan, pattern, r["x"], r["y"], {name: test}) for r in selected):
                candidates.append(test)
    return candidates[0] if len(candidates) == 1 else None


def _profile(data, rows, column, by):
    names = [k for k, kind in data["inputs"].items() if kind == "text" and any(k in s for s in column)]
    if not names or len(names) > 8 or any(a in b for a in names for b in names if a != b):
        return
    sets = [[name for name in names if name in s] for s in column]
    active = {r["y"][by] for r, present in zip(rows, sets) if present}
    hidden = {r["y"][by] for r, present in zip(rows, sets) if not present}
    # Execution requires at least one trigger in every active category. Do not
    # export a gate that would reject even one of the observations it came from.
    if None in active | hidden or not active or not hidden or active & hidden:
        return
    # A class is off only if it actually suppresses at least one match.
    selected = sum(map(bool, sets))
    if selected < 2 or len(rows) - selected < 2:
        return
    markers = {}
    for name in names:
        values = {r["x"][name] for r, present in zip(rows, sets) if name in present}
        if len(values) != 1 or None in values:
            return
        marker, = values
        if not any(r["y"][by] in active and r["x"][name] != marker for r in rows):
            return
        markers[name] = marker
    pattern = {
        "by": by, "active": sorted(active), "inactive": sorted(hidden),
        "triggers": {name: fingerprint(value) for name, value in markers.items()},
        "rows": len(rows), "marked": selected, "assumptions": {},
    }
    for label in pattern["inactive"]:
        if not any(r["y"][by] == label and any(r["x"][k] == v for k, v in markers.items()) for r in rows):
            return
    if all(row_plan.mentions(pattern, r["x"], r["y"]) == seen for r, seen in zip(rows, sets)):
        return pattern, markers


def project(data, targets, plan):
    """One unambiguous categorical gate and one independently observed slot."""
    rows = data["records"]
    if not any(v == "number" for v in data["outputs"].values()):
        return
    gates = [k for k, v in data["outputs"].items() if v == "text"]
    if not gates or len(gates) > 4:
        return
    occupied = {target["slot"] for target in targets["targets"]}
    matches = []
    for slot, column in enumerate(zip(*(r["context"] for r in rows), strict=True), 1):
        if slot in occupied or not all(isinstance(s, str) for s in column):
            continue
        for by in gates:
            candidate = _profile(data, rows, column, by)
            if candidate:
                pattern, markers = candidate
                matches.append(({**pattern, "slot": slot}, markers))
    if len(matches) != 1:
        return
    pattern, markers = matches[0]
    for key, marker in markers.items():
        witness = _witness(plan, rows, pattern, key, marker)
        if witness:
            pattern["assumptions"][key] = witness
    return pattern
