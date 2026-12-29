"""Deterministic, non-compensating business checks on frozen observations.

The generator never receives these checks. The standalone adapter takes extracted
observations. The project adapter reads unambiguous text from the submitted bytes.
"""
from __future__ import annotations

from collections import Counter
from copy import deepcopy
from datetime import date
from fractions import Fraction
import json
import math

from ..ontology import require, text
from ..registry import digest
from ..sources import document, fingerprint, same

VERSION = "ko-business/1"
AXES = {
    "calculation": "计算正确",
    "constraint": "约束满足",
    "decision": "决策合理",
    "consistency": "交付一致",
}
OPS = {
    "calculation": ("eq", "sum"),
    "constraint": ("eq", "gt", "ge", "lt", "le", "oneOf", "notIn"),
    "decision": ("eq", "oneOf"),
    "consistency": ("eq", "text"),
}
MISSING = object()


def decode(raw):
    """Reject duplicate keys, including duplicate fields in the actual evidence."""
    def unique(pairs):
        data = dict(pairs)
        require(len(data) == len(pairs), "同一份记录包含重复键")
        return data
    def finite(value):
        number = float(value)
        require(math.isfinite(number), "数值须为有限值")
        return number

    require(len(raw.encode("utf8") if isinstance(raw, str) else raw) <= 8_000_000, "单份验收材料最大 8 MB")
    return json.loads(raw, object_pairs_hook=unique, parse_float=finite, parse_constant=finite)


def _number(x):
    return type(x) is int or (type(x) is float and math.isfinite(x))


def _date(x):
    try:
        return isinstance(x, str) and date.fromisoformat(x).isoformat() == x
    except ValueError:
        return False


def _scalar(x):
    return x is None or type(x) is bool or _number(x) or (isinstance(x, str) and len(x) <= 4000)


def _path(path, root):
    require(type(path) is list and 2 <= len(path) <= 16 and path[0] == root and
            all((text(k) and len(k) <= 240) or (type(k) is int and 0 <= k <= 1_000_000) for k in path[1:]),
            f"请提供以 {root} 开头的字段路径，索引从 0 开始")


def validate(rows):
    require(isinstance(rows, list) and 0 < len(rows) <= 300, "请提供 1 至 300 条独立业务核对项")
    labels, tests = set(), set()
    for row in rows:
        require(type(row) is dict and row.get("kind") == "business" and text(row.get("label"))
                and len(row["label"]) <= 120 and row["label"].strip() not in labels, "请逐项填写不同的业务核对名称")
        labels.add(row["label"].strip())
        axis, op = row.get("axis"), row.get("op")
        require(text(axis) and axis in OPS and op in OPS[axis], "请核对业务维度及核对方式")
        _path(row.get("path"), "facts")
        target = "terms" if op == "sum" else "other" if axis == "consistency" or "other" in row else "expected"
        require(set(row) == {"kind", "label", "axis", "op", "path", target}, "请仅填写路径、判据与预期，不能填入判定结果")
        want = row[target]
        if target == "terms":
            require(type(want) is list and 2 <= len(want) <= 100, "复算至少需要两个独立的加数")
            for path in want:
                _path(path, "facts")
                require(path != row["path"], "复算不能引用待核结果本身")
            require(len({tuple(p) for p in want}) == len(want), "同一加数不能重复计入")
        elif target == "other":
            require(axis == "consistency" or (axis == "constraint" and op not in ("oneOf", "notIn")),
                    "计算或决策须给出独立预期，集合须直接给出")
            _path(want, "delivery" if axis == "consistency" else "facts")
            require(want != row["path"], "不能把同一个字段与自身比较")
        elif op in ("oneOf", "notIn"):
            require(type(want) is list and 0 < len(want) <= 256 and all(map(_scalar, want)), "请提供非空候选值列表")
        elif op == "eq":
            require(_scalar(want), "请提供单一预期值")
        else:
            require(_number(want) or _date(want), "范围比较需要有限数值或 YYYY-MM-DD 日期")
        token = fingerprint({k: v for k, v in row.items() if k not in ("label", "axis")})
        require(token not in tests, "重复判据不能重复计入覆盖")
        tests.add(token)
    return rows


def _read(data, path):
    for key in path:
        if type(data) is dict and isinstance(key, str) and key in data:
            data = data[key]
        elif type(data) is list and type(key) is int and key < len(data):
            data = data[key]
        else:
            return MISSING
    return data if _scalar(data) else MISSING


def _test(op, x, y):
    if op in ("oneOf", "notIn"):
        if op == "notIn" and (x is None or not any(type(x) is type(v) or (_number(x) and _number(v)) for v in y)):
            return False
        # A forbidden numeric value stays forbidden if printed with a decimal
        # point. Positive matches still require the original type.
        if op == "notIn":
            return not any(same(x, v) or (_number(x) and _number(v) and x == v) for v in y)
        return any(same(x, v) for v in y)
    if op == "text":
        return x is not None and text(y) and str(x).strip() == y.strip()
    if op == "eq":
        return same(x, y)
    if op == "sum":
        return _number(x) and all(map(_number, y)) and Fraction(str(x)) == sum(Fraction(str(v)) for v in y)
    if (_number(x) and _number(y)) or (_date(x) and _date(y)):
        return {"ge": x >= y, "le": x <= y, "gt": x > y, "lt": x < y}[op]
    return False


def evaluate(data, checks, *, allow_empty=False):
    require(type(data) is dict and set(data) <= {"facts", "delivery"} and
            all(type(v) is dict for v in data.values()), "实际观测仅含 facts 与 delivery 两个对象")
    axes = {k: {"label": v, "rows": []} for k, v in AXES.items()}
    for check in ([] if allow_empty and checks == [] else validate(checks)):
        left = _read(data, check["path"])
        right = check.get("expected")
        if "other" in check:
            right = _read(data, check["other"])
        if "terms" in check:
            terms = [_read(data, path) for path in check["terms"]]
            right = MISSING if MISSING in terms else terms
        missing = [k for k, v in (("actual", left), ("reference", right)) if v is MISSING]
        verdict = None if missing else _test(check["op"], left, right)
        row = {**check, "pass": verdict, "missing": missing}
        if left is not MISSING:
            row["actual"] = left
        if right is not MISSING:
            row["reference"] = right
        # A caller may reuse and edit a nested path or expected set for the next
        # evaluation. Keep this verdict tied to the inputs that produced it.
        axes[check["axis"]]["rows"].append(deepcopy(row))
    for axis in axes.values():
        counts = Counter(r["pass"] for r in axis["rows"])
        axis.update(total=len(axis["rows"]), passed=counts[True], failed=counts[False], missing=counts[None],
                    state="failed" if counts[False] else "incomplete" if counts[None] or not counts else "pass")
    states = {a["state"] for a in axes.values()}
    state = next(s for s in ("failed", "incomplete", "pass") if s in states)
    return {
        "engine": VERSION, "axes": axes, "state": state, "passed": state == "pass",
        "observations": fingerprint(data), "checks": fingerprint(checks),
        "businessAccepted": False,
        "scope": "只对已列判据负责。缺项不计通过，各项不可互相抵扣。判据的独立性、充分性与业务签收仍需专家确认。",
    }


def _fields(facts):
    """Avoid sample-dependent IDs. A non-unique judgment is never selected by order."""
    fields = {k: v["value"] for k, v in facts.items() if "value" in v}
    require(not fields.keys() & {"@meta", "@decision", "@scope"}, "事实编号与保留路径重复")
    fields["@meta"] = {k: {a: row[a] for a in ("kind", "unit", "pending", "object") if a in row}
                       for k, row in facts.items()}
    by_id, by_scope = {}, {}
    for row in facts.values():
        j = row.get("judgment") or {}
        decision = j.get("decision")
        if not text(decision) or row.get("object") != decision:
            continue
        values = {k: row[k] for k in ("value", "pending") if k in row}
        if "status" in j:
            values["status"] = j.get("applicability", j["status"])
        if "results" in j:
            values["results"] = j["results"]
        by_id.setdefault(decision, []).append(values)
        scope = j.get("entity") or row.get("scope")
        if text(scope):
            by_scope.setdefault((scope, decision), []).append(values)
    fields["@decision"] = {k: rows[0] for k, rows in by_id.items() if len(rows) == 1}
    scoped = fields["@scope"] = {}
    for (scope, decision), rows in by_scope.items():
        if len(rows) == 1:
            scoped.setdefault(scope, {})[decision] = rows[0]
    return fields


def from_delivery(data, pages, checks, *, trusted, artifacts=None):
    # A slide deck can be used privately as a rendering intermediate for an
    # XLSX/DOCX job. It must never count as the actual submission in that case.
    slides = pages if artifacts is None or "pptx" in artifacts else []
    items = [item for page in slides for shape in page["items"] for item in (shape, *shape.get("cells", []))]
    ids = Counter(item["id"] for item in items)
    # No last-write-wins on a repeated delivery ID. Only bind a calculation
    # trace to the exact rendered artifact from which it originated.
    fields = _fields(data["facts"]) if trusted else {}
    observed = {item["id"]: item["text"] for item in items if ids[item["id"]] == 1 and item["id"]}
    files = {}
    for fmt, raw in (artifacts or {}).items():
        if fmt not in ("pptx", "docx", "xlsx"):
            continue
        files[fmt] = digest(raw)
        if fmt == "pptx" or not any(r.get("other", [])[:2] == ["delivery", fmt] for r in checks):
            continue
        # These are exact addresses in the final file. A formula without
        # evaluated data, an absent sheet or an unreadable document has no credit.
        decoded = document(raw, "." + fmt)
        if fmt == "xlsx":
            # A visually blank cell and a formula without a cached result both
            # read as None. Neither establishes an explicit null in the file.
            observed[fmt] = {sheet: [[{} if v is None else v for v in row] for row in table]
                             for sheet, table in decoded.get("tables", {}).items()}
        else:
            observed[fmt] = decoded.get("paragraphs", [])
    result = evaluate({"facts": fields, "delivery": observed}, checks, allow_empty=True)
    if files:
        result["files"] = files
    return result
