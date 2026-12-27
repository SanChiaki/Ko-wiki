"""Coverage and correctness on the frozen scope, independent of publication gates."""

from __future__ import annotations

from collections import Counter, defaultdict

from ..sources import fingerprint

VERSION = "ko-capability/1"
RULE = (
    "事实和决策各占 50 分。每部分得分为 50 × 覆盖率 × 已覆盖项的通过率，"
    "等于 50 × 通过数 ÷ 应测数。未覆盖的用例不得分，缺整类基准时不计算总分。"
    "仅衡量本次登记的能力范围。交付质量、关键项和发布条件单独核验。"
)


def percent(numerator, denominator):
    return round(100 * numerator / denominator, 2) if denominator else None


def _track(groups):
    # A duplicate check can add a restriction, never a second vote for the same target.
    total = len(groups)
    covered = sum(all(r["covered"] for r in entries) for entries in groups.values())
    passed = sum(all(r["covered"] and r["pass"] for r in entries) for entries in groups.values())
    return {
        "required": total, "covered": covered, "passed": passed,
        "coverage": percent(covered, total), "accuracy": percent(passed, covered),
    }


def independent(rows, graph):
    """Read scored probes only. The model, rubric files and UI cannot supply grades."""
    facts, decisions = defaultdict(list), defaultdict(list)
    kinds = Counter()
    conflicts = set()
    decisions_in_graph = {key for key, obj in graph["objects"].items() if obj.get("role") == "decision"}
    decisions_in_graph.update(graph.get("decisions", {}))
    for row in rows:
        kind = row["kind"]
        obj = row.get("object")
        if kind == "behavior":
            key = (obj, row["result"], fingerprint(row["input"]))
            target = decisions
        elif kind == "mapping_case":
            key = (kind, row["question"], fingerprint(row["input"]))
            target = facts
        elif kind == "link":
            if (row["start"] in decisions_in_graph or row["end"] in decisions_in_graph
                    or row["role"] in ("input", "output", "dependsOn")):
                continue
            key = (kind, row["start"], row["end"], row["role"])
            target = facts
        elif kind in ("object", "field", "record_case"):
            role = row.get("role") if kind == "object" else None
            if role == "decision" or (not role and obj in decisions_in_graph):
                continue
            key = (kind, obj)
            if kind == "field":
                key += (row["field"],)
            if kind == "record_case":
                key += (fingerprint(row["input"]),)
            target = facts
        else:
            continue
        group = target[key]
        if not group and target is facts:
            kinds[kind] += 1
        if (group and kind in ("behavior", "mapping_case", "record_case")
                and fingerprint([group[0]["expected"], group[0].get("expectedStatus")]) !=
                fingerprint([row["expected"], row.get("expectedStatus")])):
            conflicts.add((kind, key))
        group.append(row)
    f, d = _track(facts), _track(decisions)
    reasons = []
    if not facts:
        reasons.append("缺少独立的事实核对项")
    if not decisions:
        reasons.append("缺少独立的决策行为用例")
    if conflicts:
        reasons.append(f"{len(conflicts)} 组相同输入的预期相互冲突，请复核基准")
    # Compute once from unrounded counts. An existing, wholly unanswered track earns zero.
    total = None if reasons else round(50 * f["passed"] / len(facts) + 50 * d["passed"] / len(decisions), 2)
    return {"version": VERSION, "total": total, "facts": f, "decisions": d, "reasons": reasons,
            "factKinds": dict(kinds), "rule": RULE}


def history(rows):
    """One answer per condition. A historical match cannot certify an independent fact."""
    groups = defaultdict(list)
    anchored = set()
    for row in rows:
        if row["expected"]:
            anchored.add(row["scope"])
        groups[row["scope"]].extend(v["status"] for v in (*row["expected"], *row["constraints"]))
    counts = Counter()
    for scope, statuses in groups.items():
        if scope not in anchored or "conflict" in statuses:
            counts["excluded"] += 1
        elif "unknown" in statuses:
            counts["unanswered"] += 1
        elif "mismatch" in statuses or "conditionalMismatch" in statuses:
            counts["mismatch"] += 1
        elif "conditionalMatch" in statuses:
            counts["conditional"] += 1
        elif all(s == "match" for s in statuses):
            counts["passed"] += 1
        else:
            raise ValueError("无法识别的评测状态")
    required = len(groups) - counts["excluded"]
    covered = required - counts["unanswered"]
    return {
        "version": VERSION, "required": required, "covered": covered, "passed": counts["passed"],
        "coverage": percent(covered, required), "accuracy": percent(counts["passed"], covered),
        "conditional": counts["conditional"], "unanswered": counts["unanswered"],
        "mismatch": counts["mismatch"], "excluded": counts["excluded"],
    }
