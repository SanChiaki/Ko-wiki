"""Read-only explanations of existing records. No inference of approval or business eligibility."""

from __future__ import annotations

from collections import Counter, defaultdict


def _active(facts):
    return {k: v for k, v in facts.items() if not (v.get("staleBy") or v.get("supersededBy"))}


def _pending(facts):
    for key, row in facts.items():
        if not row.get("pending"):
            continue
        refs = row.get("parents", [])
        parents = [k for k in refs if k in facts and facts[k].get("pending")]
        state = row.get("localState")
        if state == "outside" or row.get("judgment", {}).get("applicability") == "outside":
            cause = "outside"
        elif any(k not in facts for k in refs):
            cause = "unknown"
        elif not parents:
            cause = "local" if state != "proposal" else "unknown"
        elif state == "pending":
            cause = "mixed"
        elif state == "proposal":
            cause = "upstream"
        else:
            # Older receipts collapsed the local and inherited states into one bit.
            cause = "unknown"
        yield key, {"cause": cause, "via": parents}


def counts(facts):
    """Export only fixed categories. Count record occurrences, not independent business gaps."""
    active = _active(facts)
    rows, decisions = Counter(), Counter()
    for k, item in _pending(active):
        rows[item["cause"]] += 1
        if active[k].get("judgment"):
            decisions[item["cause"]] += 1
    return {"records": dict(rows), "judgments": dict(decisions), "inactive": len(facts) - len(active)}


def _scope(child, parent):
    """Compare declared identifiers only. Different groups can have overlapping membership."""
    if child is None or parent is None:
        return "unspecified"
    if not child or not parent:
        return "projectInvolved"
    a, b = set(child), set(parent)
    if a == b:
        return "sameIds"
    return "sharedIds" if a & b else "differentIds"


def _upstream(facts, refs):
    seen = set()
    todo = list(refs)
    while todo:
        key = todo.pop()
        if key not in facts or key in seen:
            continue
        seen.add(key)
        yield key
        todo.extend(facts[key].get("parents", []))


def explain(view, graph, *, projected=()):
    """Local drill-down only. The caller verifies the delivery and its definition first."""
    facts = _active(view["facts"])
    pending = dict(_pending(facts))
    pages, direct = defaultdict(set), defaultdict(set)
    for trace in view["trace"].values():
        for key in trace["direct"]:
            direct[key].add(trace["page"])
        # A precomputed path can run through a superseded record. Do not
        # attribute the page to ancestors reachable only through that record.
        for key in _upstream(facts, trace["direct"]):
            pages[key].add(trace["page"])
    projected = facts.keys() & set(projected)
    referenced = len(pages.keys() | projected)
    records = {}
    for key, row in facts.items():
        judgment = row.get("judgment")
        if not judgment and key not in pending:
            continue
        item = records[key] = {
            "pages": sorted(pages.get(key, ())),
            "directPages": sorted(direct.get(key, ())),
            "projected": key in projected,
            "pending": pending.get(key),
        }
        if judgment:
            code, targets = judgment["decision"], judgment.get("targets")
            dependencies = {d: [] for d in graph["decisions"].get(code, {}).get("depends", [])}
            if dependencies:
                for k in _upstream(facts, row.get("parents", [])):
                    other = facts[k].get("judgment")
                    if other and other["decision"] in dependencies:
                        dependencies[other["decision"]].append({
                            "record": k, "ids": _scope(targets, other.get("targets"))
                        })
            item.update(decision=code, targets=targets, prerequisites=dependencies)
    return {
        "format": "ko-delivery-impact/1", "records": records, "pendingCauses": counts(view["facts"]),
        "referenced": referenced, "unreferenced": len(facts) - referenced, "projected": len(projected),
        "note": "仅说明已记录的待核来源与引用位置。不同组可包含同一实例。编号关系不能判定适用性或交付资格。",
    }
