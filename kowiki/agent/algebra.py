"""Bounded, typed row arithmetic shared by historical replay and current input.

The caller supplies permitted categorical constants. This module has no access to
files, tools, historical rows, expected answers or project state.
"""

from __future__ import annotations

import math
import re
from decimal import Decimal, Inexact, localcontext

from ..ontology import require, text


def plain(name):
    return (
        text(name)
        and len(name) <= 42
        and name.strip() == name
        and name.isprintable()
        and not any(t in name for t in "\n$<>[]{}=")
    )


def numeric(v):
    return (type(v) is int and abs(v) < 10**15) or (type(v) is float and math.isfinite(v) and abs(v) < 10**15)


def as_number(v):
    if numeric(v):
        return v
    if not isinstance(v, str) or len(v) > 32 or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?", v):
        return None
    x = Decimal(v)
    if abs(x) >= 10**15:
        return None
    f = float(x)
    return int(x) if x == int(x) else (f if Decimal(str(f)) == x else None)


NUM = {"+", "-", "*", "min", "max"}
ORDER = {"<", "<=", ">", ">="}
EQUAL = {"=", "!="}
LOGIC = {"and", "or"}
OPS = NUM | ORDER | EQUAL | LOGIC | {"if", "not", "isNull"}


def kind(value):
    if value is None:
        return None
    if type(value) is bool:
        return "bool"
    return "number" if isinstance(value, Decimal) else "text"


def compute(op, args):
    a, b = args[0], args[-1]
    kinds = {kind(v) for v in args if v is not None}
    if op == "if":
        require(a is None or type(a) is bool, "if 的首项应为条件")
        require(None in args[1:] or kind(args[1]) == kind(b), "同一条件的两支须同类型")
        return None if a is None else args[1] if a else b
    if op == "isNull":
        return a is None
    if op in LOGIC or op == "not":
        require(kinds <= {"bool"}, "逻辑运算只接受条件")
        if op == "and" and False in args:
            return False
        if op == "or" and True in args:
            return True
        if None in args:
            return None
        return (not a) if op == "not" else op == "and"
    if op in EQUAL:
        require(len(kinds) <= 1, "比较类型不一致")
    else:
        require(kinds <= {"number"}, "大小与算术运算只接受数值")
    if None in args:
        return None
    if op in EQUAL:
        return (a == b) == (op == "=")
    if op in ORDER:
        return {"<": a < b, "<=": a <= b, ">": a > b, ">=": a >= b}[op]
    # Only the requested operation can consume precision or fail.
    if op == "+":
        v = a + b
    elif op == "-":
        v = a - b
    elif op == "*":
        v = a * b
    else:
        v = max(a, b) if op == "max" else min(a, b)
    require(abs(v) < 10**30, "复算数值过大")
    return v


def evaluate(expr, env, vocab, budget, depth=0, *, origins=None, used=None):
    budget[0] -= 1
    require(depth <= 12 and budget[0] >= 0, "请简化推导，避免嵌套和枚举")
    if isinstance(expr, str):
        if expr.startswith("$"):
            name = expr[1:]
            require(name in env, "仅可引用输入或已定义的量，请检查 " + name[:42])
            if used is not None:
                used.update(origins[name])
            return env[name]
        require(expr in vocab, "类别常量须为原件中出现的短类别原词")
        return expr
    if expr is None or type(expr) is bool:
        return expr
    if numeric(expr):
        require(expr in (0, 1), "不允许推导中直接嵌入样本数值")
        return Decimal(str(expr))
    require(
        type(expr) is list and expr and type(expr[0]) is str and expr[0] in OPS, "请检查操作符，引用名以 $ 开头"
    )
    op, *args = expr
    size = 3 if op == "if" else 1 if op in ("not", "isNull") else 2
    require(len(args) == size or (op in LOGIC and 2 <= len(args) <= 8), f"{op} 参数数量错误")
    if used is None:
        return compute(op, [evaluate(v, env, vocab, budget, depth + 1) for v in args])
    # Evaluate every branch for type/size checks, trace only the branch taken.
    sources = [set() for _ in args]
    values = [evaluate(v, env, vocab, budget, depth + 1, origins=origins, used=deps)
              for v, deps in zip(args, sources)]
    result = compute(op, values)
    if op == "if":
        used.update(sources[0])
        if values[0] is not None:
            used.update(sources[1 if values[0] else 2])
    else:
        used.update(*sources)
    return result


def convert(v):
    return Decimal(str(v)) if numeric(v) else v


def execute(steps, inputs, outputs, vocab, *, dependencies=None):
    """Evaluate in dependency order. Do not treat an absent operand as zero."""
    require(type(steps) is list and 0 < len(steps) <= 32, "请给出 1 至 32 步推导")
    env = {k: convert(v) for k, v in inputs.items()}
    origins = {k: {k} for k in inputs} if dependencies is not None else {}
    budget = [180]
    with localcontext() as ctx:
        ctx.prec = 60
        for step in steps:
            require(
                type(step) is dict and set(step) == {"name", "expr"}
                and plain(step["name"]) and step["name"] not in env,
                "结果名和中间量须唯一，不得覆盖输入",
            )
            used = set() if dependencies is not None else None
            env[step["name"]] = evaluate(step["expr"], env, vocab, budget, origins=origins, used=used)
            origins[step["name"]] = used
    missing = [k for k in outputs if k not in env]
    require(not missing, "必须按原名定义结果列 " + "、".join(missing))
    if dependencies is not None:
        dependencies.update({k: [f for f in inputs if f in origins[k]] for k in outputs})
    return {k: env[k] for k in outputs}


def scalar(value):
    if isinstance(value, Decimal):
        n = int(value) if value == int(value) else float(value)
        require(numeric(n) and value == Decimal(str(n)), "推导数值超出可精确核对范围")
        return n
    return value


def exact(steps, inputs, outputs, vocab, *, dependencies=None):
    try:
        with localcontext() as ctx:
            ctx.traps[Inexact] = True
            result = execute(steps, inputs, outputs, vocab, dependencies=dependencies)
            return {k: scalar(value) for k, value in result.items()}
    except ArithmeticError as exc:
        raise ValueError("推导精度超出可核对范围") from exc
