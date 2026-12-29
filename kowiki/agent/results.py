"""A versioned business result. No documents, layout, model calls, or domain rules.

The caller owns the allowlist and implementation of any read-only operation.
The definition can select a pin, never install or name an executable. Without
an operation, an input can itself be the result.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy
from datetime import date

from openpyxl.utils import get_column_letter

from ..ontology import require
from ..sources import fingerprint
from . import algebra, choices


def _size(value):
    return len(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode())


def _name(value):
    return isinstance(value, str) and re.fullmatch("[a-z][a-zA-Z0-9_]{0,39}", value)


def _text(value):
    return (type(value) is str and value.isprintable() and 0 < len(value) <= 360
            and value.strip() == value)


def _fields(names):
    return (isinstance(names, list) and 1 <= len(names) <= 48 and all(map(algebra.plain, names))
            and len(names) == len(set(names)))


def schema(source):
    require(isinstance(source, dict) and source.keys() - {"operation"} == {"inputs", "datasets"},
            "结果来源须声明输入表和结果集")
    inputs, sets = source["inputs"], source["datasets"]
    require(isinstance(sets, dict) and 1 <= len(sets) <= 16, "请提供有主键的结果集")
    require(isinstance(inputs, dict) and 1 <= len(inputs) <= 12
            and all(_name(k) and _fields(v) for k, v in inputs.items()), "输入表名或表头无效")
    require(len(set(map(tuple, inputs.values()))) == len(inputs), "每种输入须能由表头唯一识别")
    if "operation" in source:
        op = source["operation"]
        require(type(op) is dict and op.keys() - {"decision"} == {"id", "sha256", "options"} and _name(op["id"])
                and isinstance(op["sha256"], str) and re.fullmatch("[a-f0-9]{64}", op["sha256"])
                and isinstance(op["options"], dict) and len(op["options"]) <= 16,
                "须锁定结果工具、版本和有限选择")
        for name, variants in op["options"].items():
            require(_name(name) and isinstance(variants, dict) and 1 <= len(variants) <= 32
                    and all(_name(k) and _text(v) for k, v in variants.items()), "工具参数只支持已说明的枚举值")
        if "decision" in op:
            choices.schema(source)
    else:
        require(sets.keys() == inputs.keys(), "直接取表时须声明每张输入表")
    types = {"text", "integer", "number", "date", "bool"}
    for name, spec in sets.items():
        require(_name(name) and isinstance(spec, dict) and spec.keys() - {"covers"} == {"key", "fields"},
                "请给出结果集名称、主键和字段")
        fields = spec["fields"]
        require(isinstance(fields, dict) and _fields(list(fields))
                and all(isinstance(t, str) and t in types | {v + "?" for v in types} for t in fields.values())
                and fields.get(spec["key"]) in ("text", "date"), "结果主键须为文字或日期，各字段须有明确类型")
        if "covers" in spec:
            pair = spec["covers"]
            require(isinstance(pair, list) and len(pair) == 2 and pair[0] in inputs
                    and pair[1] in inputs[pair[0]], "逐项覆盖须引用原始表及标识列")
        if "operation" not in source:
            require(set(inputs[name]) == fields.keys() and spec.get("covers") == [name, spec["key"]],
                    "直接取表不能增减列或改变标识")


def provider(source, tools):
    if not (op := source.get("operation")):
        return None
    fn = (tools or {}).get((op["id"], op["sha256"]))
    require(callable(fn), "宿主未授权匹配本版的只读结果工具")
    return fn


def _capture(ledger, spec):
    tables = ledger.inputs.tables
    sources = {}
    require(len(tables) == len(spec) and set(ledger.files.refs()) ==
            {v["ref"] for v in ledger.inputs.profile.values()}, "请打开且只提供本版要求的全部输入表")
    for name, columns in spec.items():
        matches = [k for k, table in tables.items() if table and list(table[0]) == columns]
        require(len(matches) == 1, f"{name} 的表头不符或有歧义，请核对列名及顺序")
        table, = matches
        _, *rows = tables[table]
        require(1 <= len(rows) <= 500 and all(len(r) == len(columns) for r in rows),
                "输入须有 1 至 500 条完整原行")
        anchor = ledger.cell(f"{table}!A1")
        sources[name] = {
            "table": table, "ref": anchor["ref"], "sha": anchor["sha"], "name": anchor["name"],
            "sheet": anchor["sheet"], "rows": [dict(zip(columns, r)) for r in rows],
            "location": f"{anchor['sheet']}!A1:{get_column_letter(len(columns))}{len(rows) + 1}",
        }
    return sources


def _check_inputs(source, sources, docs, options):
    require(sources.keys() == source["inputs"].keys() and _size(sources) <= 600_000,
            "原始表缺失或过大")
    allowed = source.get("operation", {}).get("options", {})
    require(type(options) is dict and options.keys() == allowed.keys()
            and all(isinstance(v, str) and v in allowed[k] for k, v in options.items()),
            "请逐项选择 options 中的枚举标识，不能提供额外参数或结果")
    for name, data in sources.items():
        doc = docs[data["ref"]]
        columns = source["inputs"][name]
        rows = data["rows"]
        require(doc["sha"] == data["sha"] and doc["name"] == data["name"]
                and type(rows) is list and 1 <= len(rows) <= 500
                and all(type(r) is dict and r.keys() == set(columns) for r in rows)
                and data["location"] == f"{data['sheet']}!A1:{get_column_letter(len(columns))}{len(rows) + 1}",
                "结果输入与资料登记或表头不一致")
    for spec in source["datasets"].values():
        if "covers" in spec:
            name, col = spec["covers"]
            keys = [r[col] for r in sources[name]["rows"]]
            require(all(map(_text, keys)) and len(set(keys)) == len(keys), f"{name} 原始标识必须是非空且不重复的文字")


def check_sources(ledger, source, saved):
    """Check the actual rows and links, not just the file manifest."""
    require(fingerprint(_capture(ledger, source["inputs"])) == fingerprint(saved),
            "选案内的来源取值或位置与本次原表不符")


def _typed(value, kind):
    if value is None:
        return kind.endswith("?")
    kind = kind.rstrip("?")
    if kind == "text":
        return _text(value)
    if kind == "bool":
        return type(value) is bool
    if kind == "date":
        try:
            return (isinstance(value, str) and "1900-03-01" <= value <= "9999-12-31"
                    and date.fromisoformat(value).isoformat() == value)
        except ValueError:
            return False
    if kind == "integer":
        return type(value) is int and algebra.numeric(value)
    return algebra.numeric(value) and float(format(value, ".15g")) == value


def _copy(source, sources):
    result = {}
    for name, spec in source["datasets"].items():
        rows = result[name] = deepcopy(sources[name]["rows"])
        for row in rows:
            for key, kind in spec["fields"].items():
                v = row[key]
                if v in ("", None):
                    row[key] = None
                elif kind.rstrip("?") in ("number", "integer"):
                    n = algebra.as_number(v)
                    require(n is not None, "数值列含不能无损转换的输入")
                    row[key] = n
    return result


def check(result, source, docs):
    schema(source)
    extra = {"decision"} if choices.stated(source) else set()
    require(set(result) == {"format", "schema", "sources", "options", "datasets", "digest"} | extra
            and result["format"] == "ko-result/1"
            and result["schema"] == fingerprint(source)
            and result["digest"] == fingerprint({k: v for k, v in result.items() if k != "digest"}),
            "结果、来源或选择与锁定摘要不同")
    sources, tables = result["sources"], result["datasets"]
    _check_inputs(source, sources, docs, result["options"])
    choices.validate(source, sources, result["options"], result.get("decision"))
    check_datasets(source, {k: v["rows"] for k, v in sources.items()}, tables)
    if "operation" not in source:
        require(fingerprint(tables) == fingerprint(_copy(source, sources)), "直接取表的结果与原始输入不符")


def check_datasets(source, inputs, tables):
    """Use the same field, key and coverage checks in calibration and live execution."""
    require(type(tables) is dict and tables.keys() == source["datasets"].keys()
            and _size(tables) <= 600_000, "结果集缺失、多余或过大")
    count = 0
    for name, spec in source["datasets"].items():
        rows = tables[name]
        fields = spec["fields"]
        require(type(rows) is list and 1 <= len(rows) <= 500, "结果集行数超出范围")
        count += len(rows) * len(fields)
        require(count <= 8000, "结构化结果最多八千格，请缩小范围")
        for i, row in enumerate(rows, 1):
            require(type(row) is dict and row.keys() == fields.keys(), f"{name} 第 {i} 项结果字段不全或多余")
            for k, typ in fields.items():
                require(_typed(row[k], typ), f"{name} 第 {i} 项 {k} 不符合 {typ} 类型或精度要求")
        keys = [r[spec["key"]] for r in rows]
        require(len(set(keys)) == len(keys), f"{name} 结果主键重复")
        if "covers" in spec:
            table, column = spec["covers"]
            require(keys == [r[column] for r in inputs[table]], "结果必须逐项覆盖原始主键并保持顺序")


def evidence(ledger, source, *, records, reads):
    sources = _capture(ledger, source["inputs"])
    return sources, choices.evidence_pin(records, reads, sources)


def decide(ledger, source, identity, answers, *, records, reads, mode, purpose=None, turn=None):
    schema(source)
    require(choices.stated(source), "当前工具未声明业务判断")
    sources, basis = evidence(ledger, source, records=records, reads=reads)
    choice = choices.select(source, sources, identity, answers, evidence=basis, mode=mode,
                            purpose=purpose, turn=turn)
    _check_inputs(source, sources, ledger.files.docs, choice["options"])
    return choice


def compute(ledger, source, options, fn, *, decision=None):
    schema(source)
    sources = _capture(ledger, source["inputs"])
    _check_inputs(source, sources, ledger.files.docs, options)
    choices.validate(source, sources, options, decision)
    if "operation" in source:
        payload = {"inputs": {k: v["rows"] for k, v in sources.items()}, "options": options}
        try:
            tables = deepcopy(fn(deepcopy(payload)))
        except Exception as exc:
            # Never expose a host exception (paths, credentials, implementation) to a model.
            raise ValueError("只读工具未返回可用结果，请核对输入及选择") from exc
    else:
        tables = _copy(source, sources)
    result = {"format": "ko-result/1", "schema": fingerprint(source), "sources": sources,
              "options": deepcopy(options), "datasets": tables}
    if decision is not None:
        result["decision"] = deepcopy(decision)
    result["digest"] = fingerprint(result)
    check(result, source, ledger.files.docs)
    return result
