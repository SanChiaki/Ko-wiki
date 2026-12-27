"""Render small finite condition spaces without asking a model to paraphrase them.

Keep quantities symbolic. Enumerate only category values seen in training and
truth values of closed numeric predicates. No new project or test input here.
"""

from __future__ import annotations

import math
from itertools import product

from ...ontology import require
from .. import algebra
from . import record_rules as rules
from .session import encode


class Unsupported(Exception):
    """Leave the complete verified expression in place."""


def _refs(e):
    if isinstance(e, list):
        return {k for v in e[1:] for k in _refs(v)}
    return {e[1:]} if isinstance(e, str) and e.startswith("$") else set()


def _numeric(e, names):
    if type(e) in (float, int):
        return True
    if isinstance(e, str):
        return e.startswith("$") and e[1:] in names
    if not isinstance(e, list):
        return False
    if e[0] == "if" and isinstance(e[1], list) and e[1][0] == "isNull":
        return all(_numeric(v, names) for v in (e[1][1], e[2], e[3]))
    return e[0] in algebra.NUM and all(_numeric(v, names) for v in e[1:])


def _known(e, required):
    """Conservative proof that an expression cannot yield null in the declared domain."""
    if isinstance(e, str):
        return not e.startswith("$") or e[1:] in required
    if not isinstance(e, list):
        return e is not None
    if e[0] == "isNull":
        return True
    if e[0] == "if" and e[1] == ["isNull", e[3]]:
        # The fallback must itself be non-null. Do not infer this from
        # correlations between fields that happen to hold in the examples.
        return _known(e[2], required)
    return all(_known(child, required) for child in e[1:])


def _plan(data, plan):
    material = {k for k, t in data["inputs"].items() if t == "number"}
    texts = {k for k, t in data["inputs"].items() if t == "text"}
    required = {name for name in data["inputs"] if all(r["x"][name] is not None for r in data["records"])}
    controls, common, values = {}, {}, {}
    axes = {}
    for step in plan["steps"]:
        k, e = step["name"], step["expr"]
        if _numeric(e, material):
            common[k] = e
            material.add(k)
            if _known(e, required):
                required.add(k)
        elif isinstance(e, list) and e[0] in algebra.ORDER | algebra.EQUAL | {"isNull"} and _refs(e) <= material:
            # A nullable predicate has a third outcome. A two-valued
            # truth table cannot safely collapse the corresponding branches.
            if not _known(e, required):
                raise Unsupported
            axes[k] = [False, True]
            controls[k] = e
        elif (
            isinstance(e, list)
            and e[0] in algebra.EQUAL | algebra.LOGIC | {"not"}
            and _refs(e) <= (texts | controls.keys())
        ):
            for name in sorted(_refs(e) & texts):
                domain = sorted({r["x"][name] for r in data["records"] if r["x"][name] is not None})
                if not domain or any(r["x"][name] is None for r in data["records"]):
                    raise Unsupported
                axes[name] = domain
            controls[k] = e
        elif k in data["outputs"]:
            values[k] = e
        else:
            raise Unsupported
    if set(data["outputs"]) - common.keys() != values.keys() or not values or not axes:
        raise Unsupported
    if math.prod(map(len, axes.values())) > 128 or len(axes) > 7:
        raise Unsupported
    return axes, common, controls, values


def _condition(e, env):
    if isinstance(e, str):
        if not e.startswith("$"):
            return e
        if e[1:] in env:
            return env[e[1:]]
    if isinstance(e, list) and e[0] in algebra.EQUAL | algebra.LOGIC | {"not"}:
        return algebra.compute(e[0], [_condition(v, env) for v in e[1:]])
    if type(e) is bool:
        return e
    raise Unsupported


def _leaf(e, env, terms):
    if isinstance(e, list) and e[0] == "if":
        cond, yes, no = e[1:]
        # A null-propagating arithmetic operation already propagates the missing operand.
        if (
            yes is None
            and isinstance(cond, list)
            and cond[0] == "isNull"
            and isinstance(cond[1], str)
            and isinstance(no, list)
            and no[0] in algebra.NUM
            and cond[1] in no[1:]
        ):
            return _leaf(no, env, terms)
        return _leaf(yes if _condition(cond, env) else no, env, terms)
    if isinstance(e, str) and not e.startswith("$") or e is None or _numeric(e, terms):
        return e
    raise Unsupported


def _null(e, missing):
    if isinstance(e, str):
        return e.startswith("$") and e[1:] in missing
    return e is None or (isinstance(e, list) and e[0] in algebra.NUM and any(_null(v, missing) for v in e[1:]))


def _enumerate(data, plan):
    axes, common, controls, values = _plan(data, plan)
    cases = {}
    for row in product(*axes.values()):
        env = dict(zip(axes, row, strict=True))
        for k, e in controls.items():
            if k not in env:
                env[k] = _condition(e, env)
        terms = set(data["inputs"]) | common.keys()
        out, missing = {}, set()
        for k, e in values.items():
            value = _leaf(e, env, terms)
            if _null(value, missing):
                missing.add(k)
                value = None
            out[k] = value
            terms.add(k)
        cases[row] = out
    return axes, common, controls, values, cases


def _common(e):
    if isinstance(e, list) and e[0] == "if" and e[1] == ["isNull", e[3]]:
        return f"优先用{rules._phrase(e[3])}（含零），仅在它为空时用{rules._phrase(e[2])}"
    return rules._phrase(e)


def _match(row, key):
    return all(v is None or row[i] == v for i, v in enumerate(key))


def _rows(axes, cases):
    # First factor out decisive single conditions. Then list every remaining
    # category combination explicitly. Prove the ordered rows preserve every cell.
    rest = dict(cases)
    ordered = []
    while rest:
        choices = []
        for i, (key, values) in enumerate(axes.items()):
            for v in values:
                selected = [row for row in rest if row[i] == v]
                if len(selected) > 1 and len({encode(rest[t]) for t in selected}) == 1:
                    choices.append((i, v, selected))
        if not choices:
            break
        i, v, selected = max(choices, key=lambda it: len(it[-1]))
        ordered.append((tuple(v if i == j else None for j in range(len(axes))), rest[selected[0]]))
        for t in selected:
            rest.pop(t)
    ordered.extend(rest.items())
    if len(ordered) > 24:
        raise Unsupported
    for k, out in cases.items():
        first = next(item for row, item in ordered if _match(k, row))
        require(encode(first) == encode(out), "条件表没有保持推导顺序")
    return ordered


def table(data, plan):
    """Produce a reading aid only if all branches are representable without approximation."""
    try:
        axes, common, controls, values, cases = _enumerate(data, plan)
        rows = _rows(axes, cases)
    except Unsupported:
        return {}
    parts = [
        "同一试用推导的条件表。每条记录先算通用量，再自上而下只选首个匹配行。"
        "一行的条件须同时成立，未提及的条件不影响该行。超出已知类别、相关判断不能确定时说明影响并核实。"
    ]
    parts.extend(f"{name} ＝ {_common(e)}" for name, e in common.items())
    headers = [rules._phrase(controls[k]) if k in controls else k for k in axes]
    for i, (key, out) in enumerate(rows, 1):
        facts = [
            f"{name}为{v}" if isinstance(v, str) else f"{name}为{'是' if v else '否'}"
            for name, v in zip(headers, key, strict=True)
            if v is not None
        ]
        results = [f"{name}＝{rules._phrase(v) if v is not None else '空值(null)'}" for name, v in out.items()]
        parts.append(f"{i}. " + " 且 ".join(facts) + " → " + "，".join(results))
    parts.append(
        "条件表同时给出一行的各项结果，不能混用其他行或借用别的记录。"
        "空值按交付格式表达，JSON 用 null，即使已有中间数也不填估算、上限、差额或零。"
        "公式可算时给出数值，需要假设则写明前提。逐项核实所有结果列与说明一致。"
    )
    body = "\n".join(parts)
    if len(body) > 2500:
        return {}
    return {"text": body, "branches": len(cases), "lines": len(rows)}
