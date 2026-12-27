"""Unlabelled variations for inspecting extrapolation. No assessment or answer generation."""

from __future__ import annotations

from . import record_effect
from . import record_rules as rules
from .session import encode


def changes(data):
    """Change one categorical input, keeping the other observed facts fixed.

    Skip unsupported missing-value patterns. Even the retained variants may
    be impossible. They are inspection prompts, never labelled examples.
    """
    rows = [item["x"] for item in data["records"]]
    seen = {encode(x) for x in rows}
    variants = []
    fields = [k for k, kind in data["inputs"].items() if kind == "text"]
    for x in rows:
        for k in fields:
            vals = dict.fromkeys(
                row[k] for row in rows if all((row[m] is None) == (x[m] is None) for m in x if m != k)
            )
            for v in vals:
                alt = {**x, k: v}
                key = encode(alt)
                if key in seen:
                    continue
                seen.add(key)
                variants.append({"x": alt, "field": k})
                if len(variants) == 80:
                    return variants
    return variants


def contrast(data, first, second):
    result = {"probes": 0, "changed": 0, "excluded": 0, "examples": []}
    for probe in changes(data):
        try:
            a, b = (rules.predict(data, p, probe["x"]) for p in (first, second))
        except ValueError:
            result["excluded"] += 1
            continue
        result["probes"] += 1
        if a != b:
            result["changed"] += 1
            if len(result["examples"]) < 4:
                result["examples"].append({**probe, "first": a, "second": b})
    return result


def challenge(s, data, plan, replies):
    probes = []
    for item in changes(data):
        if len(encode(probes + [item]).encode()) > 18000:
            break
        probes.append(item)
    statements = []
    for r in replies:
        entry = {"answer": r["answer"], "trialOnly": r.get("trialOnly", False), "simulated": r["simulated"]}
        if entry not in statements:
            statements.append(entry)
    revised = rules.refine(s, data, plan, statements, probes)
    if not rules.pending(revised):
        revised = rules.compose(s, data, revised, statements, probes)
    if rules.pending(revised):
        return revised, {}
    revised, count = record_effect.reconcile(s, data, revised, statements, probes)
    if rules.pending(revised):
        return revised, {}
    return revised, {**contrast(data, plan, revised), "effectChecks": count}
