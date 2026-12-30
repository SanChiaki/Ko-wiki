"""Replay affected decisions on both sides of an ontology migration, without exposing the oracle."""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy
from pathlib import Path

from ..agent import definition
from ..agent.authoring import exercise
from ..agent.authoring.evolution.impact import paired
from ..agent.prompt_view import DefinitionView
from ..ontology import require
from ..sources import fingerprint
from . import decision_cases as cases
from . import reassessment

FORMAT = "ko-evolution-replay/1"


def _check_materials(source):
    """Rehash the underlying snapshots, even if a decoded copy or prior report is cached."""
    for doc in source.manifest["files"]:
        try:
            checked = source.source.attachment(doc["ref"], doc["name"])
        except OSError as exc:
            raise ValueError("无法复核原始材料 · " + doc["ref"]) from exc
        require(checked.sha == doc["sha256"], "学习原件与登记不一致 · " + doc["ref"])


def projects(source):
    groups = source.manifest.get("groups", {})
    return sorted({groups.get(f["ref"], {}).get("case", "") for f in source.manifest["files"]
                   if f["role"] == "input"})


def _translate(before, graph, mapping):
    """Follow result identities, not spelling or position. Keep the original examiner's O keys."""
    targets = {}
    owners = mapping.get(before["decision"], [before["decision"]])
    for key, spec in before["outputs"].items():
        paths = mapping.get(spec["field"], [spec["field"]])
        require(len(paths) == 1, "历史结果被移除或拆成多项，缺少可比口径 · " + spec["label"])
        path = paths[0]
        dest = path.rpartition(".")[0]
        require(dest in owners and dest in graph["decisions"], "历史结果的决策归属无法对应 · " + path)
        fields = cases._fields(dest, graph["decisions"][dest])
        expected = {**spec, "field": path}
        require(expected in fields.values(), "结果名称、单位或类型变化，无法沿用原回放口径 · " + spec["label"])
        if before["element"]:
            require(any(e["name"] == before["element"] and path in e["results"]
                        for e in graph["decisions"][dest].get("review", {}).get("elements", [])),
                    "原评测要素与迁移后的结果不再对应")
        group = targets.setdefault(dest, {})
        require(expected not in group.values(), "两个历史结果合为一项，无法保持独立约束")
        group[key] = expected
    return targets


def _answer(bundle, source, baseline, targets, folder, *, fixed=False):
    """Join split decisions on frozen scopes. The control arm also freezes the read plan."""
    rows, scopes = reassessment.original(baseline)
    require(scopes, "未提取到可对照的历史结果")
    if list(targets) == [baseline["decision"]] and targets[baseline["decision"]] == baseline["outputs"]:
        return reassessment.replay(bundle, source, baseline, folder, fixed_evidence=fixed)
    answers = {k: {"values": {}} for k in scopes}
    attempts = []
    for dest, fields in targets.items():
        clean = reassessment._session(bundle, source, baseline, folder / fingerprint(dest)[:24])
        reply, queries, facts = exercise.run(clean, bundle["graph"], dest, scopes, fields,
            element=baseline["element"], verified_queries=reassessment._queries(baseline) if fixed else None)
        if fixed:
            require(all(len(facts[k]["rows"]) == baseline["evidence"]["queries"][k]["shown"] for k in queries),
                    "迁移前后可见取证不一致")
        for k in scopes:
            answers[k]["values"].update(reply[k]["values"])
        attempts.append(dict(decision=dest, outputs=fields, answers=reply, receipts=cases._trace(clean),
                             evidence=cases._evidence(clean, queries, facts)))
    results, counts = cases.compare(rows, answers)
    return {"agent": bundle["digest"], "previous": fingerprint(baseline), "baseline": baseline["baseline"],
            "answers": answers, "cases": results, "attempts": attempts, "fixedEvidence": fixed,
            "summary": {**counts, "cases": len(rows), "scopes": len(scopes)}}


def compare(before, after):
    """A gain in one scope cannot cancel a loss on another scope, field or limit."""
    left = before["cases"] if before else after["cases"]
    comparable, changes, problems = 0, [], []
    for n, (old, new) in enumerate(zip(left, after["cases"], strict=True), 1):
        require(old["scope"] == new["scope"], "原回放范围已变化")
        for side in ("expected", "constraints"):
            for i, (a, b) in enumerate(zip(old[side], new[side], strict=True), 1):
                previous = a["status"] if before else None
                status = b["status"]
                key = b.get("key", "约束" + str(i))
                if status in ("match", "mismatch", "conditionalMatch", "conditionalMismatch") and side == "expected":
                    comparable += 1
                if previous != status or a["actual"] != b["actual"]:
                    changes.append({"case": n, "scope": new["scope"], "key": key, "before": previous,
                                    "after": status, "old": a["actual"] if before else None, "new": b["actual"]})
                if (previous == "match" and status != "match"
                        or previous == "conditionalMatch" and status not in ("match", "conditionalMatch")
                        or status in ("mismatch", "conditionalMismatch") and status != previous
                        or status == "unknown" and previous not in ("unknown", "conflict")
                        or before is None and status not in ("match", "conditionalMatch")):
                    problems.append(f"案例 {n} {key} 从 {previous or '新增'} 变为 {status}")
    if not comparable:
        problems.append("无可核验的作答，仅有空白、冲突或待核结果")
    return comparable, changes, problems


def _additions(report, keys):
    """Existing results already have a frozen baseline. Score only new fields and their joint limits."""
    rows, scopes = reassessment.original(report)
    for row in rows:
        row["expected"] = {key: spec for key, spec in row["expected"].items() if key in keys}
        row["constraints"] = [rule for rule in row["constraints"] if keys.intersection(rule["terms"])]
    compared, totals = cases.compare(rows, report["answers"])
    return {**report, "cases": compared, "summary": {**totals, "cases": len(rows), "scopes": len(scopes)}}


def _behavior(graph):
    """Compare what the solver sees, apart from version stamps and empty descriptions."""
    normalized = deepcopy(graph)
    for kind in ("functions", "actions"):
        for item in normalized.get(kind, {}).values():
            item.pop("version", None)
    for row in normalized["decisions"].values():
        for field in ("methodRefs", "functions", "actions"):
            for item in row.get(field, []):
                if isinstance(item, dict):
                    item.pop("version", None)
    for kind, field in (("objects", "fields"), ("decisions", "results")):
        for row in normalized[kind].values():
            for spec in row.get(field, {}).values():
                spec.setdefault("description", "")
    view = DefinitionView(normalized)
    return {k: exercise.definitions(normalized, k, view=view) for k in normalized["decisions"]}


def _impact(before, after, plan):
    # Check the compiled graphs independently. Also catch changes from removing bindings or defaults.
    left, right = before["graph"], after["graph"]
    old, new = left["decisions"], right["decisions"]
    changed = old.keys() ^ new.keys()
    visible, proposed = _behavior(left), _behavior(right)
    changed.update(k for k in old.keys() & new.keys() if visible[k] != proposed[k])
    affected = paired({k: d["depends"] for k, d in old.items()}, {k: d["depends"] for k, d in new.items()},
                      changed.intersection(old) | set(plan["affected"]["before"]),
                      changed.intersection(new) | set(plan["affected"]["after"]), plan["migrations"])
    return affected["before"], affected["after"]


def _compound(bundle, scope):
    """The historical examiner can only compare scalar fields. Never lose other outputs silently."""
    result = {}
    for decision in scope:
        row = bundle["graph"]["decisions"][decision]
        scalar = {v["field"] for v in cases._fields(decision, row).values()}
        for key, spec in row.get("results", {}).items():
            path = decision + "." + key
            if path not in scalar:
                result[path] = {"description": "", **spec}
    return result


def _result_checks(before, after, prior, current, mapping):
    """Enforce one-to-one comparability across all decisions, not just within one report."""
    issues = []
    old_complex, new_complex = _compound(before, prior), _compound(after, current)
    unsupported = sorted(old_complex.keys() | new_complex.keys())
    for path in unsupported:
        if old_complex.get(path) != new_complex.get(path) or mapping.get(path, [path]) != [path]:
            issues.append(f"复合结果发生变化，无法用单值历史基准核对 · {path}")
    incoming = defaultdict(set)
    for decision in prior:
        old = before["graph"]["decisions"][decision]
        outputs = cases._fields(decision, old)
        if not outputs:
            issues.append(f"{decision} 缺少迁移前可对照的单值结果")
            continue
        try:
            groups = _translate({"decision": decision, "outputs": outputs, "element": ""},
                                after["graph"], mapping)
        except ValueError as exc:
            issues.append(f"{decision} · {exc}")
            continue
        for fields in groups.values():
            for key, spec in fields.items():
                incoming[spec["field"]].add(outputs[key]["field"])
    for dest, original in incoming.items():
        if len(original) > 1:
            issues.append("多个决策的历史结果不能共用一个回放字段 · " + "、".join(sorted(original)) + " → " + dest)
    for decision in current:
        if not cases._fields(decision, after["graph"]["decisions"][decision]):
            issues.append(f"{decision} 缺少迁移后可对照的单值结果")
    return issues, unsupported


def _content(bundle):
    """What a decision is answered from. Registering another project only adds its delivery to the guards."""
    return {k: v for k, v in bundle.items() if k not in ("digest", "guards")}


def run(before, after, plan, source, folder, *, reports=(), earlier=()):
    """Only the examiner reads historical output. Never promote this comparison to independent acceptance.

    `earlier` are packages that saved reports were made with. They count only with the same definition.
    """
    for bundle in (before, after):
        definition.verify(bundle, pin=bundle["digest"], allow_trial=True)
    require(plan["digest"] == fingerprint({k: v for k, v in plan.items() if k != "digest"}),
            "迁移计划已改变")
    require(before["digest"] != after["digest"], "编译后的定义没有变化")
    _check_materials(source)
    prior, current = _impact(before, after, plan)
    known = {b["digest"] for b in (before, *earlier) if _content(b) == _content(before)}
    root = Path(folder)
    baselines, seen = [], set()
    scope = projects(source)
    require(scope, "没有可用的历史项目")
    issues, unsupported = _result_checks(before, after, prior, current, plan["migrations"])
    summaries, artifacts = [], []

    def finish():
        summary = {"format": FORMAT, "before": before["digest"], "after": after["digest"], "plan": plan["digest"],
                   "source": fingerprint(source.manifest), "affected": {"before": prior, "after": current},
                   "scope": scope, "runs": summaries, "issues": issues, "unsupported": unsupported,
                   "evidence": fingerprint(artifacts),
                   "independent": False, "businessAccepted": False,
                   "status": "blocked" if issues else "passed" if summaries else "structural"}
        return {"summary": {**summary, "id": fingerprint(summary)}, "artifacts": artifacts}

    # No model can make an ambiguous output migration comparable.
    if issues:
        return finish()
    for report in reports:
        if report["decision"] not in prior:
            continue
        require(report["agent"] in known and report["case"] in scope, "历史评测与当前版本或材料不符")
        reassessment.original(report)
        key = (report["case"], report["decision"], report["element"], report["baseline"])
        if key not in seen:
            baselines.append(report)
            seen.add(key)
    for case in scope:
        for decision in prior:
            if any(r["case"] == case and r["decision"] == decision and not r["element"] for r in baselines):
                continue
            slot = fingerprint([before["digest"], case, decision])[:24]
            baselines.append(cases.run(before, source, decision, root / "before" / slot, case=case))

    # Declaring an output is different from testing it. A frozen report may list fields
    # for which no historical value was found or for which the answer was unknown.
    mapped, observed = set(), set()
    changed_fields = {c["id"] for c in plan["changes"] if c["kind"] == "property" and c["after"]}

    def record(old, new, targets, mode, *, extra=None):
        artifacts.append({"before": old, "after": new, "targets": targets, "mode": mode})
        if extra is not None:
            new = _additions(new, extra)
        ref = old or new
        count, changes, failures = compare(old, new)
        issues.extend(f'{ref["case"]} {ref["name"]} · {v}' for v in failures)
        comparable = {v["key"] for row in new["cases"] for v in row["expected"]
                      if v["status"] not in ("conflict", "unknown")}
        tested = {}
        for target, group in targets.items():
            paths = [v["field"] for k, v in group.items() if k in comparable]
            tested[target] = paths
            # A different successful field of the same decision cannot establish
            # coverage for a revised or reassigned output. Check each full replay,
            # including the fixed-query control, independently.
            if old and not old["element"]:
                for spec in group.values():
                    if spec["field"] in changed_fields and spec["field"] not in paths:
                        issues.append(f'{ref["case"]} {target} 变更结果缺少可比的历史值 · {spec["field"]}')
            if paths:
                observed.add((ref["case"], target))
        summaries.append({"decision": ref["decision"], "name": ref["name"], "case": ref["case"], "mode": mode,
                          "element": ref["element"], "baseline": ref["baseline"], "targets": list(targets), "tested": tested,
                          "before": old["summary"] if old else None, "after": new["summary"],
                          "compared": count, "changes": changes, "gaps": ref["gaps"]})

    # A saved case may supersede an extracted one on the next attempt. Never tie
    # an input-only directory to a position in that changing list.
    for baseline in sorted(baselines, key=lambda r: (r["case"], r["decision"], r["element"], r["baseline"])):
        try:
            targets = _translate(baseline, after["graph"], plan["migrations"])
            require(baseline["cases"], "未提取到可对照的历史结果")
        except ValueError as exc:
            issues.append(f'{baseline["case"]} {baseline["name"]} · {exc}')
            continue
        slot = fingerprint([after["digest"], baseline])[:24]
        replay = _answer(after, source, baseline, targets, root / "after" / slot)
        # Let the revised agent choose its own queries. Where that changed the
        # observed facts, also isolate the rule change with the old verified queries.
        # Equal evidence includes query text, full result digest and visible row count.
        same = all(v["evidence"] == baseline["evidence"] for v in replay.get("attempts", [replay]))
        record(baseline, replay, targets, "same" if same else "autonomous")
        if not same:
            control = _answer(after, source, baseline, targets, root / "control" / slot, fixed=True)
            record(baseline, control, targets, "fixed")
        if not baseline["element"]:
            mapped.update((baseline["case"], v["field"]) for group in targets.values() for v in group.values())

    for case in scope:
        for decision in current:
            fields = cases._fields(decision, after["graph"]["decisions"][decision])
            extra = {k for k, v in fields.items() if (case, v["field"]) not in mapped}
            if not extra:
                if (case, decision) not in observed:
                    issues.append(f"{case} {decision} 迁移后的决策没有可比的历史结果")
                continue
            slot = fingerprint([after["digest"], case, decision])[:24]
            new = cases.run(after, source, decision, root / "new" / slot, case=case)
            verified = {v["key"] for row in new["cases"] for v in row["expected"]
                        if v["status"] in ("match", "conditionalMatch")}
            if extra - verified:
                issues.append(f"{case} {decision} 新结果缺少可核对的历史支持")
            record(None, new, {decision: {k: v for k, v in fields.items() if k in extra}}, "new", extra=extra)
    return finish()


def _pinned(result, pin):
    summary = result["summary"]
    require(pin == summary["id"] == fingerprint({k: v for k, v in summary.items() if k != "id"})
            and summary["format"] == FORMAT and summary["evidence"] == fingerprint(result["artifacts"]),
            "复验记录或摘要已变化")
    return summary


def inspect_run(result, pin, number):
    """Read a pinned comparison on demand. Do not send traces, prompts or input rows to the client."""
    summary = _pinned(result, pin)
    if isinstance(number, str) and number.isascii() and number.isdigit() and len(number) < 10:
        number = int(number)
    require(type(number) is int and 1 <= number <= len(summary["runs"]), "请选择本次回放中的案例组")
    run = summary["runs"][number - 1]
    item = result["artifacts"][number - 1]
    before, after = item["before"], item["after"]
    fields = {k: v for group in item["targets"].values() for k, v in group.items()}
    if before is None:
        after = _additions(after, set(fields))
    require(compare(before, after)[:2] == (run["compared"], run["changes"]), "案例与回放摘要不符")
    rows = []
    for n, row in enumerate(after["cases"]):
        entry = {k: row[k] for k in ("source", "title", "scope", "condition")}
        for side in ("expected", "constraints"):
            entry[side] = []
            for i, spec in enumerate(row[side]):
                prior = before["cases"][n][side][i] if before else None
                entry[side].append({**spec, "previous": {k: prior[k] for k in ("status", "actual")} if prior else None})
        rows.append(entry)
    return deepcopy({"id": pin, "run": number, "baseline": run["baseline"], "mode": run["mode"],
                     "fields": fields, "cases": rows})


def verify(result, before, after, plan, source, pin):
    summary = _pinned(result, pin)
    require(summary["before"] == before["digest"]
            and summary["after"] == after["digest"] and summary["plan"] == plan["digest"]
            and summary["source"] == fingerprint(source.manifest), "复验记录、原件或候选版本已变化")
    require(summary["status"] in ("passed", "structural") and not summary["issues"], "本体复验尚未通过")
    _check_materials(source)
    return deepcopy(summary)
