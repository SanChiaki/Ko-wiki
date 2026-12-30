"""Compare against quoted history and separately check independently stated limits."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import copy
from decimal import Decimal
from pathlib import Path

from ..adaptive.author import inputs_only
from ..agent import briefing, definition
from ..agent.authoring import exercise
from ..agent.authoring.decisions import element_refs
from ..agent.authoring.session import historical_preview
from ..agent.separation import input_signature, normal
from ..ontology import require
from ..source_documents import DOCUMENTS
from ..sources import column, fingerprint
from . import capability, historical


def _select(source, case):
    files = source.manifest["files"]
    groups = source.manifest.get("groups", {})

    def scope(doc):
        return groups.get(doc["ref"], {}).get("case", "")

    names = {scope(d) for d in files if d["role"] == "input"}
    if not case and len(names) == 1:
        case = next(iter(names))
    require(case in names, "请选择同一个历史项目的输入和交付件")
    inputs = [(d["name"], source.source.blob(d["ref"])[1]) for d in files
              if d["role"] == "input" and scope(d) == case]
    refs = {d["ref"] for d in files if d["role"] == "history" and scope(d) == case}
    history = {k: v for k, v in source.examples.items() if k.partition("/")[0] in refs}
    require(inputs and history, "须有成组的历史输入和可见交付件")
    limits = {k: v for ref, doc in source.references.items() if ref not in element_refs(source)
              and groups.get(ref, {}).get("case", "") in ("", case) for k, v in doc.items()}
    for d in files:
        if d["role"] != "input" or scope(d) != case:
            continue
        ref = d["ref"]
        _, data = source.source.get(ref, runtime=True)
        for kind in DOCUMENTS:
            for n, raw in enumerate(data.get(kind, []), 1):
                if isinstance(raw, str) and historical.limit_text(raw):
                    limits[f"{ref}/{kind[:-1]}:{n}"] = raw
        for sheet, rows in data.get("tables", {}).items():
            for n, row in enumerate(rows, 1):
                for i, raw in enumerate(row, 1):
                    if isinstance(raw, str) and historical.limit_text(raw):
                        limits[f"{ref}/{sheet}!{column(i)}{n}"] = raw
    return case, inputs, history, limits


def _fields(decision, row):
    fields = {}
    for name, spec in row.get("results", {}).items():
        if spec.get("type") in ("integer", "number", "string", "boolean"):
            fields[f"O{len(fields)+1}"] = {"field": decision + "." + name, "label": spec.get("label", name),
                                          "type": spec["type"], "unit": spec.get("unit", "")}
    return fields


def _scopes(cases):
    """Do not let document order or headings' sequence numbers distinguish identical prompts."""
    scopes = {}
    ids = {}
    for case in cases:
        key = normal(case["condition"])
        if key not in ids:
            ids[key] = f"C{len(ids)+1}"
            scopes[ids[key]] = case["condition"]
        case["scope"] = ids[key]
    return scopes


def _value(value):
    if type(value) in (int, float):
        return Decimal(str(value))
    return (type(value), value)


def _outcome(entries, expected, actual):
    if any(v["status"] == "unknown" for v in entries):
        return "unknown"
    match = expected == actual
    if any(v["status"] == "conditional" for v in entries):
        return "conditionalMatch" if match else "conditionalMismatch"
    return "match" if match else "mismatch"


SAMPLED = "材料超出单轮可见范围，本次只覆盖取样片段。"
_UNKNOWN = {"value": None, "status": "unknown", "condition": "试答未提供该字段"}


def _check(rule, values):
    parts = [values.get(k, _UNKNOWN) for k in rule["terms"]]
    if any(v["value"] is None for v in parts):
        return {**rule, "status": "unknown", "actual": None}
    value = sum(_value(v["value"]) for v in parts)
    bound = _value(rule["value"])
    ok = {"sum": value == bound, "atMost": value <= bound, "atLeast": value >= bound}[rule["op"]]
    return {**rule, "actual": str(value), "status": _outcome(parts, True, ok)}


def compare(cases, answers):
    """All arithmetic is fixed here. No evaluation code, thresholds or scores from the model."""
    observed = defaultdict(set)
    for case in cases:
        for k, v in case["expected"].items():
            observed[case["scope"], k].add(_value(v["value"]))
    history, constraints, rows = Counter(), Counter(), []
    for case in cases:
        scope = case["scope"]
        values = answers[scope]["values"]
        results = []
        for key, item in case["expected"].items():
            actual = values.get(key, _UNKNOWN)
            status = _outcome([actual], _value(item["value"]), _value(actual["value"]))
            if len(observed[scope, key]) > 1:
                status = "conflict"
            history[status] += 1
            results.append({"key": key, **item, "actual": actual, "status": status})
        checks = [_check(rule, values) for rule in case["constraints"]]
        constraints.update(rule["status"] for rule in checks)
        rows.append({**case, "expected": results, "constraints": checks})
    return rows, {"history": {"total": history.total(), **history},
                  "constraints": {"total": constraints.total(), **constraints}}


def _trace(session):
    for key in session.accepted:
        session.verified_turn(key)
    return session.accepted


def _evidence(session, data, visible):
    result = {}
    for key, row in data.items():
        if "error" in row:
            result[key] = {"error": str(row["error"])[:500]}
            continue
        reads = defaultdict(list)
        for table, col in row.get("reads", []):
            if table in session.inputs.profile:
                reads[table].append(col)
        result[key] = {**{k: row[k] for k in ("purpose", "columns", "sql")},
                       "complete": not visible[key]["truncated"], "shown": len(visible[key]["rows"]),
                       "rows": row["rows"][:5], "count": len(row["rows"]), "digest": fingerprint(row),
                       "reads": dict(reads)}
        if row.get("kind") == "document":
            result[key]["source"] = row["request"]
    tables = {key: {"ref": tab["ref"], "sheet": tab["sheet"]} for key, tab in session.inputs.profile.items()}
    return {"tables": tables, "queries": result}


def run(bundle, source, decision, folder, *, case=None, element=None):
    """The independent extractor reads only field labels, history and reference text.
    The test subject receives only its portable definition, project inputs and case headings.
    """
    definition.verify(bundle, pin=bundle["digest"], allow_trial=True)
    graph = bundle["graph"]
    require(decision in graph["decisions"], "该决策不属于当前定义")
    row = graph["decisions"][decision]
    fields = _fields(decision, row)
    if element:
        options = [v for v in row.get("review", {}).get("elements", []) if v["name"] == element]
        require(len(options) == 1, "请核对当前决策要素的名称及范围")
        fields = {k: v for k, v in fields.items() if v["field"] in options[0]["results"]}
    require(fields, "这项决策尚未定义可核验的单值结果，请先补充结果属性")
    case, inputs, history, limits = _select(source, case)
    root = Path(folder)
    clean = inputs_only(root / "predict", bundle["goal"], inputs, invoke=source.invoke)
    blocked = [{"sha": d["sha256"], **input_signature(source.source.get(d["ref"])[1])}
               for d in source.manifest["files"] if d["role"] != "input"]
    briefing.isolated(clean.source, blocked + bundle["guards"])
    examiner = copy(source)
    examiner.path, examiner.accepted, examiner.manifest = root / "baseline", {}, {}
    examiner.goal = "按已提供的原件摘取可复核的历史结果和独立约束"
    samples = historical_preview({"materials": limits}, budget=70_000)
    visible = historical_preview({"history": history})
    payload = {**visible, "limits": samples["materials"], "decision": element or row["label"],
               "outputs": {k: {f: v[f] for f in ("label", "type", "unit")} for k, v in fields.items()}}

    def parse(data):
        return historical.parse(data, visible["history"], payload["limits"], fields)

    result = examiner.call("historical-cases", historical.INSTRUCTION, payload, check=parse)
    cases, gaps = parse(result)
    gaps = list(gaps)
    if "historyPreview" in visible or "historyPreview" in samples:
        gaps.append(SAMPLED)
    scopes = _scopes(cases)
    sealed = fingerprint([fields, cases])
    answers, queries, facts = {}, {}, {}
    if scopes:
        answers, queries, facts = exercise.run(clean, graph, decision, scopes, fields, element=element)
    require(sealed == fingerprint([fields, cases]), "基准在试答过程中发生变化")
    rows, summary = compare(cases, answers)
    covered = {k for c in cases for k in c["expected"]}
    contexts = Counter((v["key"], v.get("part", False)) for c in cases for v in c["contextOnly"])
    for (key, part), count in contexts.items():
        place = "分项数量栏" if part else "合计栏"
        gaps.append(f"{fields[key]['label']} 有 {count} 处引文属于{place}，保留为上下文，不另计为独立结论。")
    missing = [v["label"] for k, v in fields.items() if k not in covered]
    if missing:
        gaps.append("以下输出未提取到可直接对照的历史值：" + "、".join(missing))
    if not summary["constraints"]["total"]:
        gaps.append("没有找到可独立核对的合计或上下限。约束仍待核实。")
    return {
        "engine": "ko-decision/1", "agent": bundle["digest"], "trial": bundle["status"] == "trial",
        "decision": decision, "name": row["label"], "element": element or "", "case": case, "outputs": fields,
        "baseline": sealed, "summary": {**summary, "cases": len(rows), "scopes": len(scopes)},
        "scopeMetrics": capability.history(rows),
        "cases": rows, "answers": answers, "gaps": gaps, "evidence": _evidence(clean, queries, facts),
        "sources": {d["ref"]: {k: d[k] for k in ("name", "sha256", "role")}
                    for d in source.manifest["files"]
                    if d["ref"] in {p.partition("/")[0] for p in {*history, *limits}}},
        "inputs": {d["ref"]: {k: d[k] for k in ("name", "sha256")} for d in clean.manifest["files"]},
        "receipts": {"extract": _trace(examiner), "replay": _trace(clean)},
        "businessAccepted": False, "independent": False,
        "scope": "同一项目的历史条件回放。原件可能参与过学习。只核对有原文的结果与约束，"
                 "证据适用性和字段对应仍需专家复核。不能据此认定跨项目准确率或发布通过。",
    }
