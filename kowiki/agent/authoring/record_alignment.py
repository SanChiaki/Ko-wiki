"""Keep the user-facing instructions and the frozen trial hypothesis consistent."""

from __future__ import annotations

import re
from copy import deepcopy

from ...ontology import require, text
from . import corrections, record_rules
from .record_targets import pending
from .session import encode

ALIGN = """将一套逐条复算过的试用推导与未定稿的说明统一。proof 是对历史结果的拟合，不能声称唯一正确或已获审批。答复范围内 scopedRules 优先，试用假设仅填补其余有历史支持的部分。不要把假设写成事实。若二者抵触、与独立限制相抵触、不是同一任务或不能不丢信息地合并，则只返回 {"pending":"具体分歧"}。
只整理原目标、处理方法、校核和动作的文字。各判断的身份、适用范围、数据来源、依赖、输出和动作必须不变。保留证明、权限、安全、例外、单位、完整性和交付要求。已有计算口径按 proof 办，不重复索要同样口径。删除这部分旧稿的猜测和相互冲突的默认，不得扩大范围、补造任何现场事实或审批。将校核改为核对结果，不另设会推翻推导的前置门槛。
说明一条可直接应用的推导顺序，包括多个条件同时成立、边界、缺失如何影响数值与状态。structure 只描述要写的项目、校核及动作清单，按 proof 重新写出相关判断。若本项与推导无关，请返回 {"id":"原决策id","retain":true}，原样保留该判断。requirements 是从旧例识别的交付项清单，每项各写一条验收说明，以 proof 和原始交付中的检查要求为准。保留原本独立要求。不要引入新的前提。proof 已有的算式需明确写在对应方法中，不能把它作为待确认的规则。对已有数值关系给出明确计算方式。guidance 用简洁业务语言说清顺序、如何列出实际影响结果的缺口和使用假设时必须注明的前提。不要把所有不确定性都归为同一种状态。禁止带入特定实例、固定样本数值、标识、来源地址或原话。不要用“按规则”“见上文”代替具体判断。系统会另附复算步骤和 scopedRules 原文。
只输出 {"guidance":"交付和推导说明","acceptance":["逐项验收说明"],"decisions":[{"id":"原决策id","goal":"目标","method":"该判断完整方法","checks":["各校核语句"],"actions":["各动作说明"]}]}。逐项覆盖，列表严格按原顺序、原数量，只改文字。每个 checks 和 actions 元素只能是一个完整的字符串，多种条件写在同一句中，不拆成多条。各自长度见 checksCount 与 actionsCount。"""

HEADER = """本版把历史逐项复算吻合的推导作为同类输入的试用假设。原料、单位、字段含义和适用范围须相符。有明确访谈修订的，以修订在其范围内的约定为先。推导本身无需向当前项目再次索取，未提供的事实和授权仍不能代填。
按顺序逐条套用。未定不作零，条件推导要注明相应前提。空值参与运算或比较时结果未定，已足以判真的“或”及判假的“且”除外。超出已知条件、事实矛盾或推导无法决定时指出影响和待核项。"""


PRIORITY = """修订后重新阅读完整推导。严格区分已知输入和用于填补个别空白的条件假设。某一项未知不能覆盖另一项的已知事实。遇到以 isNull 或“未给定”为条件的替代项，写清仅何时启用、何时绝不可替代。假设只能用于其对应的缺口。若推导在某条件下给出数值，则必须在该前提下报出数值并注明条件，不能只给状态或将数值留空。未定的仍保持未定。
如有多项条件同时存在，分别判断影响，且不得让一个原因掩盖另一个。先处理使结果不受其他条件影响的界限，再处理影响结果的条件。把这种先后关系完整写入相关方法，不要用口语化的简写改变推导含义。逐一核对试用推导与其他判据一致。"""
ORDER = """逐项取值以复算步骤为准，仅在对应条件成立时才可采用替代值。其余输入已有的准确数值，包括零，保持有效。逐个判定尚未确定的条件会不会改变结果。假设下能算出的量同时给出数值和成立前提，未定才留空。"""


def _outline(skills):
    return [
        {
            "id": d["id"],
            "title": d["label"],
            "checksCount": len(d["functions"]),
            "actionsCount": len(d["actions"]),
            "checks": [f["label"] for f in d["functions"]],
            "actions": [{"label": a["label"], "outputs": a["outputs"]} for a in d["actions"]],
        }
        for d in skills["decisions"]
    ]


def _safe(item, identity):
    body = encode(item)
    require(
        not re.search(r"\b(?:out|in|ref)\d+@\d+/|(?:file|https?)://", body)
        and not any(len(v) >= 2 and not v.isdecimal() and v in body for v in identity),
        "请移除实例标识、原始地址与来源位置",
    )


def apply(skills, proposal, patch, identity, needs, contract=None, *, table=None):
    """Only prose may change. Rebind the protected clauses after editing."""
    require(
        type(patch) is dict
        and set(patch) == {"guidance", "acceptance", "decisions"}
        and text(patch["guidance"])
        and len(patch["guidance"]) <= 1400
        and type(patch["decisions"]) is list,
        "需逐个核对说明与判断",
    )
    proof = record_rules.render(proposal)
    _safe([proof, patch, table], identity)
    result = deepcopy(skills)
    require(
        isinstance(patch["acceptance"], list)
        and len(patch["acceptance"]) == len(needs)
        and all(text(v) and len(v) <= 640 for v in patch["acceptance"]),
        f"交付项需有 {len(needs)} 条验收说明，保留全部交付要求",
    )
    result["requirements"] = [
        {**item, "acceptance": value} for item, value in zip(needs, patch["acceptance"], strict=True)
    ]
    if table:
        # Replace a nested expression by its exact expansion. Preserve the remaining
        # obligations in the decisions, action checks and delivery requirements.
        result["guidance"] = HEADER.split("\n")[0] + "\n" + table["text"]
    else:
        result["guidance"] = HEADER + "\n" + proof + "\n\n" + patch["guidance"]
    bindings = corrections.clauses(contract) if contract else {}
    untested = {r["decision"] for r in (contract or {}).get("rules", []) if "pending" in r}
    edited = 0
    for d, updated in zip(result["decisions"], patch["decisions"], strict=True):
        if updated == {"id": d["id"], "retain": True}:
            continue
        require(
            type(updated) is dict
            and set(updated) == {"id", "goal", "method", "checks", "actions"}
            and updated["id"] == d["id"],
            "请按原顺序逐项核对判断",
        )
        if d["id"] in untested:
            # Preserve the interview path. The record fit cannot replace
            # an unsettled decision or silently convert it to confirmation.
            continue
        edited += 1
        for key in ("goal", "method"):
            require(text(updated[key]) and len(updated[key]) <= 800, "请提供简洁的目标和方法")
            d[key] = updated[key]
        if d["id"] in bindings and bindings[d["id"]] not in d["method"]:
            d["method"] = bindings[d["id"]] + "\n" + d["method"]
        for key, section, field in (("checks", "functions", "statement"), ("actions", "actions", "does")):
            values = updated[key]
            require(
                type(values) is list
                and len(values) == len(d[section])
                and all(text(v) and len(v) <= 520 for v in values),
                f"{d['id']} 的 {key} 需要 {len(d[section])} 条完整语句，请保持各校核及动作的数量和顺序",
            )
            for old, value in zip(d[section], values, strict=True):
                old[field] = value
    require(edited, "没有任何判断关联复算结果，请返回 pending")
    if contract:
        result["guidance"] = ORDER + "\n" + result["guidance"]
        corrections.bind(result, contract)
    return result


def align(s, skills, proposal, panel, contract=None):
    from .trial import requirements

    needs = requirements(s)
    identity = [r["identity"] for r in panel["links"]]
    data = {
        "proof": record_rules.render(proposal),
        "structure": _outline(skills),
        "requirements": [r["title"] for r in needs],
        "goal": s.goal,
        "history": [row["y"] for row in panel["rows"]],
        "scopedRules": corrections.clauses(contract) if contract else {},
    }

    def check(patch):
        if not pending(patch):
            apply(skills, proposal, patch, identity, needs, contract)

    instructions = s.manifest.get("contract", {})
    requested = {k: instructions[k] for k in ("boundary", "criteria", "users") if instructions.get(k)}
    if requested:
        data["userConstraints"] = requested
    tag = "record-align-review" if contract else "record-align"
    return s.call(tag, ALIGN + ("\n" + PRIORITY if contract else ""), data, check=check)
