"""Rehearse the actual learned decisions on one subject before condensing them for a slide."""

from __future__ import annotations

from collections import Counter
from decimal import Decimal, InvalidOperation

from ...ontology import require, text
from ...sources import fingerprint
from . import author, probes


def arithmetic(row):
    """Small, non-executable arithmetic assertions. Verifies arithmetic, never business premises."""
    try:
        a, b, c = [Decimal(str(row[k])) for k in ("a", "b", "value")]
        require(
            all(n.is_finite() and abs(n) <= 10**15 and n.as_tuple().exponent >= -12 for n in (a, b, c)),
            "算式数值超出可验范围",
        )
        operations = {
            "+": lambda: a + b,
            "-": lambda: a - b,
            "*": lambda: a * b,
            "min": lambda: min(a, b),
            "max": lambda: max(a, b),
        }
        require(row["op"] in operations and text(row["unit"]) and text(row["meaning"]), "写清计算口径和单位")
        require(c == operations[row["op"]](), f"算式未闭合：{a} {row['op']} {b} 与 {c} 不符")
    except InvalidOperation as exc:
        raise ValueError("算式仅接受有限数值") from exc


def resolve(s, p, identity, match, *, active=None):
    brief = probes.context(s, p)
    if active is not None:
        brief["decisions"] = {k: brief["decisions"][k] for k in active}
    source = author.scope_details(s.inputs, author.keyed(s.inputs, match), identity)
    require(source, "请提供可核实的实例标识")
    if not brief["decisions"]:
        return {}
    data = {
        "subject": identity,
        "source": source,
        "tables": {
            t: {
                "name": s.inputs.profile[t]["sheet"],
                "headers": {k: v[0] for k, v in s.inputs.profile[t]["columns"].items()},
            }
            for t in source
        },
        "decisions": brief["decisions"],
        "guidance": brief["guidance"],
        "sequence": list(brief["decisions"]),
    }
    expected = set(brief["decisions"])

    def check(o):
        require(expected == set(o["results"]), "每个给定决策 id 分别回答，不适用也需标明")
        for name, v in o["results"].items():
            require(
                v["status"] in ("fact", "conditional", "unknown", "outside"),
                "区分事实、带条件试算、待补、范围外",
            )
            require(
                text(v["outcome"]) and text(v["premises"]) and text(v["effect"]), f"{name} 缺条件或下游影响"
            )
            require(v["status"] != "fact" or v["evidence"], "事实声明须有输入依据")
            for ev in v["evidence"]:
                k, idx, col = ev["table"], str(ev["row"]), ev["column"]
                require(
                    k in source and idx in source[k]["rows"] and col in data["tables"][k]["headers"],
                    f"{name} 仅引用本次实例提供的单元格，{k}.{col}{idx} 不在范围内",
                )
            for operation in v["checks"]:
                arithmetic(operation)

    return s.call(
        "apply-" + fingerprint([match, identity])[:12],
        """
你对本次真实实例逐项执行给定的决策逻辑。按 sequence 先处理上游，再沿 depends 推导后果，不同口径保留分支。此轮不写幻灯片，避免为压缩篇幅遗漏关键步骤。
从每项函数逻辑中找出真正要选择的结果及影响，给每项明确的可落地结论。先查同一实体的目标、实际状况、同一用途的适配性和证据边界；某字段空缺时查其他来源。
条件化试算是此次评审的一部分。凡函数定义允许，使用已知数值逐个条件演算，特别要明确数量从哪里来、哪些属于其他用途、现有总量和合格量有何区别、后果如何变化。来源不一时按口径分支，不得只写“待核”或抽象公式。不按历史成品倒推事实。已确认事实与测算严格分开。
不把上游推测当成已批准，下游按分支分别计算。对不适用项解释边界。没有可查证的结果不得虚构。每个判断最多引用四个关键单元格；引用须为本次实例给出的真实表号、行号和列字母。
输出 {"results":{"完整决策id":{"status":"fact或conditional或unknown或outside","outcome":"具体结果和关键数值，含单位，按用途分项和合计","premises":"成立前提、计算口径、反例","effect":"影响的连接、数量、处置与补证","evidence":[{"table":"表号","row":行号,"column":"列字母"}],"checks":[{"meaning":"条件及本次运算的含义","a":数,"op":"+或-或*或min或max","b":数,"value":运算结果,"unit":"单位"}]}}}。没有算式则留空数组，保留对结论有影响的关键算式。""",
        data,
        check=check,
    )


def verify(s, match, identity, result):
    """Materialize actual cell values separately from the model's text."""
    from openpyxl.utils import column_index_from_string

    out = []
    for name, row in result.get("results", {}).items():
        evidence = []
        for ref in row["evidence"]:
            key = ref["table"]
            values = s.inputs.tables[key][int(ref["row"]) - 1]
            pos = column_index_from_string(ref["column"]) - 1
            require(1 < int(ref["row"]) <= len(s.inputs.tables[key]) and pos >= 0, "源行列无效")
            require(
                str(values[column_index_from_string(match[key]) - 1]).strip() == identity, "单元格主体已改变"
            )
            meta = s.inputs.profile[key]
            evidence.append(
                {
                    "ref": meta["ref"],
                    "sheet": meta["sheet"],
                    "address": ref["column"] + str(ref["row"]),
                    "header": meta["columns"][ref["column"]][0],
                    "value": values[pos] if pos < len(values) else None,
                }
            )
        safe = {
            k: row[k]
            for k in ("status", "outcome", "premises", "effect", "evidence", "checks", "problem")
            if k in row
        }
        for rule in safe["checks"]:
            arithmetic(rule)
        out.append({**safe, "decision": name, "cells": evidence})
    return out


def review_delta(prior, current):
    """Keep rejected evidence separate from the live claim and its outgoing dependencies."""

    def signature(op):
        return (op["op"], Decimal(str(op["a"])), Decimal(str(op["b"])), op["unit"])

    kept = Counter(signature(c) for c in current["checks"])
    unmatched = []
    for i, op in enumerate(prior["checks"]):
        key = signature(op)
        if kept[key]:
            kept[key] -= 1
        else:
            unmatched.append(i)
    return {
        **{k: prior[k] for k in ("status", "outcome", "premises", "effect", "cells", "checks")},
        "unmatchedChecks": unmatched,
    }


def reconcile(s, p, match, identity, rows):
    """Ask Flash to challenge any cross-scope inference before presenting the decision record."""
    brief = probes.context(s, p)
    require(len(rows) == len({r["decision"] for r in rows}), "重复的项目判断")
    brief["decisions"] = {r["decision"]: brief["decisions"][r["decision"]] for r in rows}
    source = author.scope_details(s.inputs, author.keyed(s.inputs, match), identity)
    data = {
        "draft": rows,
        "definition": brief,
        "subject": identity,
        "source": source,
        "tables": {
            t: {
                "name": s.inputs.profile[t]["sheet"],
                "headers": {k: v[0] for k, v in s.inputs.profile[t]["columns"].items()},
            }
            for t in source
        },
    }
    expected = set(brief["decisions"])

    def check(o):
        changed = set()
        for edit in o["corrections"]:
            require(
                edit["decision"] in expected - changed
                and text(edit["problem"])
                and text(edit["outcome"])
                and text(edit["premises"]),
                "逐个修正有证据的判断，不重复",
            )
            changed.add(edit["decision"])
            require(edit["status"] in ("unknown", "conditional", "outside"), "不得借复核提升结论为确定事实")
            require(text(edit["effect"]) and edit["evidence"], "请给出影响与原始单元格依据")
            for cell in edit["evidence"]:
                tab = cell["table"]
                require(
                    tab in source
                    and str(cell["row"]) in source[tab]["rows"]
                    and cell["column"] in data["tables"][tab]["headers"],
                    "复核须引用真实输入地址",
                )
            for rule in edit["checks"]:
                arithmetic(rule)

    review = s.call(
        "recheck-" + fingerprint([match, identity])[:12],
        """
你在出稿前独立检查同一案例的判断记录，有些算术即使算对了，业务也可能错。
核对每个量的时间（现有、计划或变更）、对象粒度、范围、单位与用途。按表头、所在字段组、相邻列和明细判断来源性质。不同用途先分组再对照，不能用现有汇总直接当未来需求，不能用多个用途合计替代某一用途。在同一来源口径无法辨认时，明确写出有依据的多种前提，并列试算。原始值、推断、真实批准分开。
查上下游矛盾。若上游判断给了条件目标，下游应接着算出这一分支会导致什么具体结果。禁止忽略未确认条件而作肯定结论。仅纠正确有遗漏或错误的判断，不改写无关的条目，不发明产品或项目事实。逐个引用本次数据。
只输出 {"corrections":[{"decision":"给定决策id","problem":"原判断错误在哪里","outcome":"完整替换结论，分情形给出能核算的结果和单位","premises":"含条件和未核内容","effect":"下游变动","status":"unknown或conditional或outside","evidence":[{"table":"表号","row":原行号,"column":"列字母"}],"checks":[{"meaning":"含义及条件","a":数值,"op":"+或-或*或min或max","b":数值,"value":数值,"unit":"单位"}]}]}。最多五项重要修正，没有则留空。""",
        data,
        check=check,
    )
    previous = {item["decision"]: item for item in rows}
    changes = {item["decision"]: item for item in review["corrections"]}
    reviewed = verify(s, match, identity, {"results": {**previous, **changes}})
    for row in reviewed:
        key = row["decision"]
        if key in changes:
            row["beforeReview"] = review_delta(previous[key], row)
        else:
            row.pop("problem", None)
    return reviewed
