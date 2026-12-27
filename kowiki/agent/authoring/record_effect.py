"""Test a scope restriction against the learner's own counterfactual predictions.

A difference is a reason to revisit an explanation. The alternatives are
assumptions, never a current fact, an approval or new assessment labels.
"""

from __future__ import annotations

from ...ontology import require, text
from . import record_rules as rules
from .session import encode

SCOPE = """只读本轮访谈原答和输入类别词表，识别是否有某一缺口的处置明确以“该缺口会改变结果”为条件。仅取确有原句支持的条件。不得猜测额外规则或一般化到安全、授权、审批要求本身。
仅考虑一个类别表示未获知，其余两个类别是该字段两种相反且穷尽的明确取值的情形。确认的是两种取值对结果的影响，不得假设缺失事实成立、把不同阶段或独立业务状态当作未知量、用取值替代取得授权。若超出范围、几种情况不能穷尽或不能从原答确认，返回空数组。
只输出 {"guards":[{"field":"输入字段名","open":"缺失信息类别的原词","basis":"答复中明确限定有影响时才采取相应处置的连续原文"}]}。"""

REPAIR = """请核对本轮答复和假设的适用范围。先前推导 first 通过历史复算，但在 tests 的每个反例中，固定其他条件，将 open 对应的未知项分别置为两种明确信息，所有结果完全相同。原答明确限定该未知项要有实际影响才进行相应处置。请检查当前阻断是否多余。已知某个边界足以决定结论时，不能用未知项遮蔽它。保持其他输入的已知事实，明确结论不等于推定获准。
若上述反例不自洽、答复不作此限定或需要另行确认，返回 pending。否则只修改导致这种情况的最少几个推导式，用共享中间量表达适用条件，保留其余推导顺序、原名、其余适用情形与缺口。原件须逐项吻合，两个明确取值的相同推论须保持不变。在反例以外也应尊重影响的边界。不要特判样本数值。"""


def scope(s, data, answers):
    domains = {}
    for k, kind in data["inputs"].items():
        if kind == "text":
            values = list(dict.fromkeys(r["x"][k] for r in data["records"]))
            if len(values) == 3 and all(text(v) for v in values):
                domains[k] = values
    if not domains:
        return []

    def check(item):
        require(set(item) == {"guards"} and type(item["guards"]) is list, "请列出有依据的判断范围")
        used = set()
        for guard in item["guards"]:
            key = guard["field"]
            require(
                set(guard) == {"field", "open", "basis"}
                and key in domains
                and key not in used
                and guard["open"] in domains[key]
                and text(guard["basis"])
                and len(guard["basis"]) >= 6
                and any(guard["basis"] in r["answer"] for r in answers),
                "只可选词表中的未明类别，需连续引用答复中有关影响的限定",
            )
            used.add(key)

    result = s.call("record-scope", SCOPE, {"domains": domains, "interviews": answers}, check=check)
    return [{**g, "closed": [v for v in domains[g["field"]] if v != g["open"]]} for g in result["guards"]]


def probes(data, plan, guards, variations):
    """Only test a full tie. Never assume a tie in quantity waives a distinct status."""
    cases = []
    for guard in guards:
        key = guard["field"]
        for row in variations:
            x = row["x"]
            if row["field"] != key or x[key] != guard["open"]:
                continue
            a, b = [rules.predict(data, plan, {**x, key: value}) for value in guard["closed"]]
            if a != b or None in a.values():
                continue
            current = rules.predict(data, plan, x)
            if current != a:
                cases.append({"x": x, "guard": guard, "first": current, "common": a})
            if len(cases) >= 12 or len(encode(cases).encode()) >= 16000:
                return cases
    return cases


def reconcile(s, data, first, answers, variations):
    guards = scope(s, data, answers)
    tests = probes(data, first, guards, variations)
    if not tests:
        return first, 0

    def check(item):
        if rules.pending(item):
            return
        rules.replay(data, item)
        for test in tests:
            guard, x = test["guard"], test["x"]
            for value in [guard["open"], *guard["closed"]]:
                actual = rules.predict(data, item, {**x, guard["field"]: value})
                require(actual == test["common"], "请检查影响条件与保持不变的推论，存在分歧则返回 pending")

    revised = s.call(
        "record-effect",
        rules.INFER + REPAIR,
        {
            "observations": data,
            "interviews": answers,
            "first": first,
            "tests": tests,
        },
        check=check,
    )
    return revised, len(tests)
