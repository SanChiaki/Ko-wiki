"""A small, typed algebra for checking hypotheses against observed records.

Only used while authoring. No eval, code generation, external functions,
model-written lookups or access to a current project's answers.
"""

from __future__ import annotations

from decimal import Decimal, localcontext

from ...ontology import require
from .record_targets import numeric, pending, plain

INFER = """依据一一对应的历史输入和成品，提出尽量简单的、可逐项复算的试用假设。只用下列数据结构，不得给代码。
从输入 x 推导全部 y。context 是同一条成品，解释各类证据和缺口。识别有决定作用的约束、边界、先后次序、数值与结论状态的联动。若不同约束同时出现，先判断未知项能否改变结果；不要因无影响的缺口阻断。勿把未知当零，勿为个例设例外，勿用序号、特定数值、逐行枚举、专名或身份记忆结果。不假设输入外的事实。对未覆盖组合只延用最简一致逻辑，不能声称是已确认政策。
只输出 {"steps":[{"name":"中间量或结果名","expr":["操作符",参数1,参数2]}]}。顺序计算，引用用 "$输入名" 或 "$已定义名称"。每个目标必须按 outputs 原名定义一次，中间量用短的业务名。expr 也可直接是引用或常量。
允许常量为 0、1、true、false、null 或记录中反复用于分类的短类别原词。null 表示未知；运算与比较的任何一项未知则结果未知，除非 and 已有假、or 已有真，或使用 isNull。可用的运算只有
["if",条件,真时的值,假时的值]；["isNull",值]；["not",条件]；["and" 或 "or",条件,条件,...]；
["=" 或 "!=" 或 "<" 或 "<=" 或 ">" 或 ">=",左,右]；["+" 或 "-" 或 "*" 或 "min" 或 "max",数值,数值]。不要使用除法、字符串拼接和其余函数。
先检查每一行，包括边界、明确结果及缺值。若无统一关系、依据不足、同输入不同结果或必须引入未提供的前提，返回 {"pending":"具体分歧"}。"""

NUM = {"+", "-", "*", "min", "max"}
ORDER = {"<", "<=", ">", ">="}
EQUAL = {"=", "!="}
LOGIC = {"and", "or"}
OPS = NUM | ORDER | EQUAL | LOGIC | {"if", "not", "isNull"}


def _kind(value):
    if value is None:
        return None
    if type(value) is bool:
        return "bool"
    return "number" if isinstance(value, Decimal) else "text"


def _compute(op, args):
    a, b = args[0], args[-1]
    kinds = {_kind(v) for v in args if v is not None}
    if op == "if":
        require(a is None or type(a) is bool, "if 的首项应为条件")
        require(None in args[1:] or _kind(args[1]) == _kind(b), "同一条件的两支须同类型")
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
    v = {"+": a + b, "-": a - b, "*": a * b, "max": max(a, b), "min": min(a, b)}[op]
    require(abs(v) < 10**30, "复算数值过大")
    return v


def _evaluate(expr, env, vocab, budget, depth=0):
    budget[0] -= 1
    require(depth <= 12 and budget[0] >= 0, "请简化推导，避免嵌套和枚举")
    if isinstance(expr, str):
        if expr.startswith("$"):
            name = expr[1:]
            require(name in env, "仅可引用输入或已定义的量，请检查 " + name[:42])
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
    return _compute(op, [_evaluate(v, env, vocab, budget, depth + 1) for v in args])


def _convert(v):
    return Decimal(str(v)) if numeric(v) else v


def replay(data, proposal):
    """Check every column in every record, including unknowns and categorical outcomes."""
    rows, outputs = data["records"], data["outputs"]
    require(
        type(proposal) is dict
        and set(proposal) == {"steps"}
        and type(proposal["steps"]) is list
        and len(outputs) <= len(proposal["steps"]) <= len(outputs) + 16,
        "请覆盖所有结果，中间量最多 16 个",
    )
    for i, row in enumerate(rows, 1):
        actual = _predict(data, proposal, row["x"])
        for name, kind in outputs.items():
            value = actual[name]
            expected = _convert(row["y"][name])
            require(
                value == expected and _kind(value) == _kind(expected) and (value is None or _kind(value) == kind),
                f"第 {i} 条的 {name} 算出 {value}，原件为 {expected}。请沿中间量修正成因，复核全部记录",
            )
    return {"matchedRows": len(rows), "matchedCells": len(rows) * len(outputs)}


def _predict(data, proposal, x):
    rows = data["records"]
    vocab = {
        v
        for row in rows
        for area in ("x", "y")
        for v in row[area].values()
        if isinstance(v, str) and plain(v) and not any(ch.isdigit() for ch in v)
    }
    env = {k: _convert(v) for k, v in x.items()}
    budget = [180]
    with localcontext() as ctx:
        ctx.prec = 60
        for step in proposal["steps"]:
            require(
                type(step) is dict
                and set(step) == {"name", "expr"}
                and plain(step["name"])
                and step["name"] not in env,
                "结果名和中间量须唯一，不得覆盖输入",
            )
            env[step["name"]] = _evaluate(step["expr"], env, vocab, budget)
    missing = [k for k in data["outputs"] if k not in env]
    require(not missing, "必须按原名定义结果列 " + "、".join(missing))
    return {k: env[k] for k in data["outputs"]}


def predict(data, proposal, x):
    def scalar(v):
        if isinstance(v, Decimal):
            return int(v) if v == int(v) else float(v)
        return v

    return {k: scalar(v) for k, v in _predict(data, proposal, x).items()}


def infer(s, data):
    def check(proposal):
        if not pending(proposal):
            replay(data, proposal)

    return s.call("record-law", INFER, data, check=check)


def _phrase(expr):
    if expr is None:
        return "未定"
    if type(expr) is bool:
        return "真" if expr else "假"
    if not isinstance(expr, list):
        if isinstance(expr, str):
            return expr[1:] if expr.startswith("$") else f"「{expr}」"
        return str(expr)
    op, *parts = expr
    a, *tail = [_phrase(p) for p in parts]
    if op == "if":
        return f"（若{a}，取{tail[0]}，否则取{tail[1]}）"
    if op == "isNull":
        return f"（{a}未给定）"
    if op == "not":
        return f"非（{a}）"
    if op in ("min", "max"):
        word = "较小值" if op == "min" else "较大值"
        return f"{word}（{a}，{tail[0]}）"
    word = {"and": " 且 ", "or": " 或 ", "!=": "≠", ">=": "≥", "<=": "≤", "*": "×"}.get(op, op)
    return "（" + word.join([a, *tail]) + "）"


def render(proposal):
    return "\n".join(f"{step['name']} ＝ {_phrase(step['expr'])}" for step in proposal["steps"])


def complexity(proposal):
    def count(e):
        return sum(count(x) for x in e) if isinstance(e, list) else 1

    return sum(1 + count(v["expr"]) for v in proposal["steps"])


def refine(s, data, proposal, records=None, issues=()):
    """Consider a more compositional explanation or reconcile scoped, recorded answers."""
    study = {"observations": data, "first": proposal}
    if records is None:
        tag = "record-simplify"
        direction = """
first 已经逐项吻合。再给一个更简洁、自洽的解释，删去无用中间量、同结果的重复分支和仅因训练材料中碰巧共现而绑定的条件。
区分有影响与没有影响的约束，把决定数值的因素与决定能否给出该值的条件分别表达，多个条件可同时成立。优先复用同一中间量联系不同输出。对各分支检查只改一个输入时是否仍合理。不能改进可原样返回 first。"""
    else:
        tag = "record-revise"
        study = {
            "observations": data,
            "interviews": records,
            "challenges": list(issues),
            "requiredNames": list(data["outputs"]),
        }
        direction = """
请独立重建一套逻辑。challenges 只是在历史输入上改动单个类别的未标注假想情形，可能并不成立，先排除不合实际的情形。用这些输入检查是否遗漏条件，禁止把它们作为事实或初始结果。按 interviews 中给出的原答，在各自的明确范围内修订推导，确保同时成立的约束能组合处理，别让一个分支掩盖另一个分支。核对每一条适用范围，特别检查仅一个条件变化和不同缺口并存时。既有资料支持、且未被答复否定的部分仍可保留为试用假设。未提到的口径不能称为专家已确认，禁止由口径推断缺失的现场事实。模拟答复只作演练。
务必分开处理“哪些影响结果”“哪些条件影响结果的确认程度”“哪些只需说明”。先定义共享的条件量，再用这些条件推出各结果。避免逐个枚举组合。每个 expr 中 if 至多嵌套两层，结果按 requiredNames 原名定义，保留量纲。若实际口径否定了历史结果、答复不相容或无法同时满足本次范围与原件，明确返回 pending，交由人工裁定，不要强求吻合。"""

    def check(item):
        if not pending(item):
            replay(data, item)

    alternative = s.call(tag, INFER + direction, study, check=check)
    if records is None and not pending(alternative) and complexity(proposal) <= complexity(alternative):
        return proposal
    return alternative


def compose(s, data, plan, interviews, variations):
    """Expose holes in a fitted explanation; do not count a hypothetical as evidence."""
    complete = [k for k in data["outputs"] if all(r["y"][k] is not None for r in data["records"])]
    holes = []
    for probe in variations:
        try:
            out = predict(data, plan, probe["x"])
        except ValueError:
            continue
        if any(out[k] is None for k in complete):
            holes.append(probe["x"])
    prompt = """
请为同一任务独立设计一个简洁方案。holes 是某个原本都有的结果变成空的假想输入，仅用于检查，不是事实，不能凭空补值。遵守 interviews 里的明确修订，不能用简化抹掉适用范围和例外。
寻求更简单、更完整的因果分解。每次先计算不依赖未知事实的边界。对每个未知因素分别设想成立和不成立，若结论不随之改变，就不应因该因素阻断。如果不确定性确实会影响结果，在一个共享条件中合并同样处置的多种原因，避免条件交叉时落空。再按适用条件决定能给出的数值和表示方式，所有列共用这些判断。保留缺值、明确结果与有条件结果的区别。使用简短中间量，不要重述每个输入组合。不得把仅有推测的结论说成已得到确认。
在 steps 中先定义用于组合条件的中间量，后定义所有结果。请注意运算符的数量限制，控制 if 的嵌套深度。以已知事实为先，不要用粗略的假设替代已有的精确数据，某一前提不明时其余已知事实仍须生效。保留原有计算边界。若有实质分歧须由专家裁定，返回 pending。"""

    def check(item):
        if not pending(item):
            replay(data, item)

    alternative = s.call(
        "record-compose",
        INFER + prompt,
        {
            "observations": data,
            "interviews": interviews,
            "holes": holes[:8],
            "requiredNames": list(data["outputs"]),
        },
        check=check,
    )
    if pending(alternative) or complexity(alternative) < complexity(plan):
        return alternative
    return plan
