"""An optional, trial-only projection of a replayed row calculation.

Only the closed expression tree and field contract travel with the candidate.
The source pin covers the study, including its outstanding questions. An answer
or an individual historical row is never needed to execute the projection.
"""

from __future__ import annotations

import re

from ..ontology import require
from ..sources import fingerprint
from . import algebra

FORMAT = "ko-row-trial/1"
_SHA = re.compile(r"[0-9a-f]{64}")


def check(plan):
    require(
        type(plan) is dict
        and set(plan) - {"mentions"} == {"format", "study", "version", "untested", "key", "inputs", "outputs", "steps"}
        and plan["format"] == FORMAT and plan["version"] in ("contrasted", "revised")
        and isinstance(plan["study"], str) and _SHA.fullmatch(plan["study"])
        and type(plan["untested"]) is int and plan["untested"] >= 0,
        "缺少试算的学习版本与待核范围",
    )
    require(algebra.plain(plan["key"]) and type(plan["inputs"]) is dict
            and 0 < len(plan["inputs"]) <= 64 and type(plan["outputs"]) is list
            and 0 < len(plan["outputs"]) <= 16, "请核对逐行试算的字段与标识")
    names = {plan["key"]}
    for name, field in plan["inputs"].items():
        require(algebra.plain(name) and name not in names and type(field) is dict
                and set(field) == {"type", "nullable", "categories"}
                and type(field["nullable"]) is bool and field["type"] in ("text", "number"),
                "试算的输入字段无效")
        cats = field["categories"]
        require(type(cats) is list and len(cats) <= 128
                and all(isinstance(v, str) and _SHA.fullmatch(v) for v in cats)
                and (field["type"] == "text") == bool(cats), "试算的类别范围无效")
        names.add(name)
    for item in plan["outputs"]:
        require(type(item) is dict and set(item) == {"name", "type"}
                and item["type"] in ("text", "number") and algebra.plain(item["name"])
                and item["name"] not in names, "试算的结果字段重名或类型错误")
        names.add(item["name"])
    # Validate all branches including unobserved ones. Run-time checks still apply.
    calculate(plan, {k: None for k in plan["inputs"]})
    if "mentions" in plan:
        _check_mentions(plan, plan["mentions"])


def _check_mentions(plan, spec):
    keys = {"slot", "by", "active", "inactive", "triggers", "assumptions", "rows", "marked"}
    require(type(spec) is dict and spec.keys() == keys and type(spec["slot"]) is int and spec["slot"] > 0
            and spec["by"] in [k["name"] for k in plan["outputs"] if k["type"] == "text"]
            and all(type(spec[k]) is int for k in ("rows", "marked"))
            and 2 <= spec["marked"] <= spec["rows"] - 2 <= 118, "列名引用缺少历史对照")
    for k in ("active", "inactive"):
        require(type(spec[k]) is list and spec[k] and all(algebra.plain(v) for v in spec[k]), "引用类别不完整")
    require(not set(spec["active"]) & set(spec["inactive"]), "列名引用类别冲突")
    flags, changes, fields = spec["triggers"], spec["assumptions"], plan["inputs"]
    require(type(flags) is dict and 0 < len(flags) <= 8 and type(changes) is dict
            and changes.keys() <= flags.keys(), "列名引用字段不完整")
    for name, value in flags.items():
        require(name in fields and fields[name]["type"] == "text"
                and value in fields[name]["categories"], "引用需要已核对的原始类别")
    for name, item in changes.items():
        require(type(item) is dict and set(item) == {"value", "fill"} and algebra.plain(item["value"])
                and fingerprint(item["value"]) in fields[name]["categories"]
                and fingerprint(item["value"]) != flags[name]
                and type(item["fill"]) is dict and len(item["fill"]) <= 1, "请核对用于复算的假设")
        for target, source in item["fill"].items():
            require(target in fields and type(source) is str and source in fields
                    and fields[target]["type"] == fields[source]["type"] == "number"
                    and fields[target]["nullable"] and not fields[source]["nullable"],
                    "复算只能为缺失字段指定同类的已知数值来源")


def mentions(spec, inputs, result):
    state = result[spec["by"]]
    require(state in spec["active"] + spec["inactive"], "新类别未覆盖列名引用，需单独复核")
    return ([k for k, tag in spec["triggers"].items() if fingerprint(inputs[k]) == tag]
            if state in spec["active"] else [])


def reproduces(plan, spec, inputs, result, changes):
    """Only the stated hypothetical inputs may change. Joint effects can invalidate individual examples."""
    alternative = {k: inputs[k] for k in plan["inputs"]}
    for name, item in changes.items():
        alternative[name] = item["value"]
        for target, source in item["fill"].items():
            if alternative[target] is not None or inputs[source] is None:
                return False
            alternative[target] = inputs[source]
    try:
        calculated = calculate(plan, normalize(plan["inputs"], alternative))
    except ValueError:
        return False
    return (calculated[spec["by"]] in spec["inactive"]
            and all(calculated[k["name"]] == result[k["name"]]
                    for k in plan["outputs"] if k["type"] == "number"))


def literals(expr, depth=0):
    require(depth <= 12, "试算表达式嵌套过深")
    if type(expr) is list:
        require(expr and isinstance(expr[0], str) and expr[0] in algebra.OPS,
                '操作符放第一项，例如 ["=","$字段","类别"]。直接引用只写 "$字段"，不加数组括号')
        for part in expr[1:]:
            yield from literals(part, depth + 1)
    elif isinstance(expr, str) and not expr.startswith("$"):
        require(algebra.plain(expr) and not any(c.isdigit() for c in expr), "只可使用简短类别词")
        yield expr


def calculate(plan, inputs, *, dependencies=None):
    steps = plan["steps"]
    require(type(steps) is list and 0 < len(steps) <= 32
            and all(type(s) is dict and "expr" in s for s in steps), "逐行试算缺少推导")
    vocab = {v for s in steps for v in literals(s["expr"])}
    result = algebra.exact(steps, inputs, [s["name"] for s in plan["outputs"]], vocab,
                           dependencies=dependencies)
    for item in plan["outputs"]:
        v = result[item["name"]]
        require(v is None or algebra.kind(algebra.convert(v)) == item["type"], "结果类型与试算声明不符")
    return result


def normalize(fields, raw):
    row = {}
    for name, field in fields.items():
        value = raw[name]
        if isinstance(value, str):
            value = value.strip() or None
        if value is None:
            require(field["nullable"], f"「{name}」缺值，未覆盖此空值口径")
        elif field["type"] == "text":
            require(type(value) is str and fingerprint(value) in field["categories"],
                    f"「{name}」出现未覆盖类别，请核对适用范围")
        else:
            value = algebra.as_number(value)
            require(value is not None, f"「{name}」需要可精确复算的数值")
        row[name] = value
    return row
