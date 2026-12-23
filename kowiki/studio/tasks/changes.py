"""Compare one project decision with an alternative. No executable model patch.

Only the server resolves evidence, scopes, slide tokens and original text. A reviewer may
adopt a subset into a new *draft* revision. This never changes the pinned agent or method.
"""

from __future__ import annotations

import re

from ...ontology import require
from ...sources import fingerprint
from .. import deck, files, model
from ..store import now, short, uid
from . import reasoning

POLICY = """比较原判断、拟变更的前提和当前文稿，只找确实受影响的原文。以当前对象和范围为界。
先逐条核对显式依赖，再找未绑定但语义冲突的表述。核对顺序、成立条件、风险、约束和对外承诺，数量未变也可能有矛盾。保留同时成立且无关的内容、数值和人工编辑。仅报告具体需要改动或重新核实的条目，不添加章节。只读项也可指出冲突，但不得要求自动覆盖。
写出精简、可直接上稿的新表述，保留不确定性。没有实证的新增条件、公司政策、实施窗口、许可、数量或效果不得当成事实。没有确认材料时，原先明确的承诺也须按新约束降级为待核，不得捏造补证。逐个核对同一要素中的每个独立承诺，包括句末的豁免或保证。原稿只能证明当时怎么写，无法证明仍满足新约束。无明确依据的豁免必须删去或显式待核。若 basis 已有适用本对象的材料，准确写明依据、范围和已满足的条件。不能输出模板语法。不得通过删除前提掩盖冲突。请用简短句，避免分号。
输出 {"items":[{"token":"原文唯一编号","reason":"触发原因和原文矛盾","after":"拟替换的完整短句","missing":"缺什么证据，无则空串"}]}。显式依赖 explicit=true 的要素都必须逐项回答。如果原文仍成立，将 after 原样保留、missing 留空，在 reason 中说明为何成立。直接相反的旧策略必须改正。非显式依赖只返回需要复核或更改的要素。每个 token 最多一次。"""
VERIFY = """独立复核同一业务范围的变更提案。对照原文、拟变更的条件、已提供的证据和候选修改，排查漏改、误改、矛盾、擅造事实或无依据的承诺。尤其要保留本来成立的事实，不要只因同属一章就改写。若需修正请返回完整的一组最终建议。缺少必要批复时禁止保留确定承诺，结论明确写成待核或条件试算。逐句检查是否残留与约束相冲突的旧承诺，不得保留没有当前证据的免办、免验、免批结论。在末尾也不得追加这类断言。"""


def roots(s):
    return {
        key: r
        for key, r in s["records"].items()
        if r.get("kind") == "decision"
        and not any(
            s["records"].get(v, {}).get("judgment")
            for v in r.get("parents", [])
            if r.get("origin") == "model" and not r.get("judgment")
        )
        and not r.get("supersededBy")
        and not r.get("staleBy")
        and r.get("scope")
        and isinstance(r.get("value"), str)
    }


def _scope(row):
    return str((row.get("judgment") or {}).get("entity") or row.get("entity") or row.get("scope") or "")


def _freeze(s):
    return fingerprint(
        [s["id"], s["selection"], s["methods"], s["records"], s["fields"], s["docs"], s["pages"]]
    )


def _locked(t, i, s):
    if t["pageId"] in s.get("artifacts", {}):
        return "有回执的成果需要重新取数和复核"
    if t["origin"].get("type") == "manual" or i.get("locked"):
        return "保留人工编辑"
    if i["kind"] == "line" or i.get("excerpt") or i.get("ifMissing"):
        return "需要复核原图或条件表达式"
    expr = model.TOKEN.findall(i["text"])
    if expr:
        if (
            len(expr) == 1
            and i["text"] == "{{" + expr[0] + "}}"
            and s["records"].get(expr[0], {}).get("origin") == "model"
        ):
            return ""
        return "保留动态字段，请核对上游"
    return ""


def _targets(s, key):
    view = model.resolve(s)
    facts = view["facts"]
    trace = view["trace"]
    scope = _scope(facts[key])
    project = {"", s["name"], s["id"]}
    scopes = {_scope(v) for v in roots(s).values()} - project
    items = {}
    excluded = 0
    for pg in view["pages"]:
        # Explicit page identity takes precedence over transitive project references.
        local = {str(pg.get("entity") or pg.get("scope") or "")}
        for row in pg["items"]:
            for k in trace[row["token"]]["direct"]:
                if facts[k].get("kind") != "mapping":
                    local.add(_scope(facts[k]))
        local -= project
        for i in pg["items"]:
            tok = i["token"]
            t = trace[tok]
            if i.get("autoPage") or not t["value"].strip() and not t["endpoints"]:
                continue
            explicit = key in t["path"]
            direct = {_scope(facts[k]) for k in t["direct"] if facts[k].get("kind") != "mapping"} - project
            effective = direct or local
            if (
                not explicit
                and scope not in project
                and (effective and effective != {scope} or not effective and len(scopes) > 1)
            ):
                excluded += 1
                continue
            locked = _locked(t, i, s)
            if scope not in project and effective - {scope}:
                locked = "混合范围只做提示"
            value = t["value"] or " → ".join(trace[v]["value"] for v in t["endpoints"])
            items[tok] = {
                "token": tok,
                "page": t["page"],
                "label": t["label"],
                "before": value,
                "explicit": explicit,
                "protect": locked,
                "pageId": pg["id"],
                "itemId": i["id"],
                "parents": t["direct"],
            }
    return items, excluded


def _valid(data, allowed):
    require(
        set(data) == {"items"} and type(data["items"]) is list and len(data["items"]) <= len(allowed),
        "请只列需要修改的要素",
    )
    used = set()
    for it in data["items"]:
        require(
            set(it) == {"token", "reason", "after", "missing"}
            and it["token"] in allowed
            and it["token"] not in used,
            "只可使用当前对象原文中的编号，每项一次",
        )
        used.add(it["token"])
        short(it["reason"], 500)
        short(it["missing"], 300, empty=True)
        short(it["after"], 700)
        require("{{" not in it["after"] and "}}" not in it["after"], "不接受模板注入")
    missing = [k for k, t in allowed.items() if t["explicit"] and k not in used]
    require(not missing, "逐项补齐显式依赖，尤其复核和新前提相反的原文 " + "、".join(missing[:10]))


def _numbers(t):
    return set(re.findall(r"[+-]?\d+(?:[.]\d+)?%?", str(t)))


def _entry(s, entry, change, evidence, raw, mode):
    row = {
        **entry,
        "reason": raw["reason"],
        "missing": raw["missing"],
        "after": raw["after"].strip().replace("；", "。"),
    }
    if mode == "constraint" and not evidence and not row["missing"]:
        row["missing"] = "新约束的满足情况尚未提供证据"
    if row["missing"] and not row["after"].startswith("待核"):
        row["after"] = "待核 · " + row["after"]
    if (
        _numbers(row["after"])
        - _numbers(entry["before"])
        - _numbers(change)
        - _numbers([e["value"] for e in evidence])
    ):
        row["protect"] = "存在原文和变更依据之外的数字"
    pg = model.get_page(s, entry["pageId"])
    i = model.get_shape(pg, entry["itemId"])
    if not row["protect"] and deck.wrap(row["after"], i)[2]:
        row["protect"] = "改后超出原有区域，请人工排版"
    return row


def preview(store, s, b, actor):
    actor.check("author", "reviewer")
    require(
        set(b) <= {"kind", "key", "change", "mode", "ref", "location", "rev", "authorized"}
        and b.get("authorized") is True,
        "请明确授权本次变更分析",
    )
    key = b["key"]
    mode = b["mode"]
    require(key in roots(s) and mode in ("premise", "constraint"), "请选择仍然有效的项目判断和变更类型")
    r = s["records"][key]
    change = short(b["change"], 900)
    require(change != r["value"] and "{{" not in change and "}}" not in change, "请写明新的业务前提")
    docs = []
    if b.get("ref") or b.get("location"):
        ref = b["ref"]
        require(
            s["docs"].get(ref, {}).get("role") in ("input", "reference"),
            "不能使用学习底稿或验收资料作为变更依据",
        )
        doc = files.evidence(store, s, ref, b["location"])
        require(doc["value"] is not None and str(doc["value"]).strip(), "证据位置为空")
        docs.append(doc)
    items, excluded = _targets(s, key)
    require(items, "此范围没有可复核的文稿")
    require(len(items) <= 1600, "范围超过单次复核上限，请选择更具体的判断")
    f = model.facts(s)[key]
    prior = {k: f.get(k) for k in ("label", "value", "scope", "logic", "object", "claim", "methods")}
    prior["version"] = r.get("judgment", {}).get("methodRefs", [])
    prior["evidence"] = [
        {k: e[k] for k in ("ref", "location", "value") if k in e}
        for e in f.get("evidence", [])[:16]
        if s["docs"].get(e.get("ref"), {}).get("role") in ("input", "reference")
    ]
    context = {
        "before": prior,
        "requested": change,
        "basis": docs,
        "mode": "约束变化" if mode == "constraint" else "前提变化",
    }
    model_calls = []
    edits = []
    kept = []
    available = list(items)
    # Bounded passes keep long decks reviewable. No raw workbooks or sealed historical pages.
    for i in range(0, len(items), 160):
        group = {a: items[a] for a in available[i : i + 160]}
        data = {
            **context,
            "paragraphs": [
                {k: v[k] for k in ("token", "page", "label", "before", "explicit", "protect")}
                for v in group.values()
            ],
        }

        def validate(reply, group=group):
            _valid(reply, group)

        first, receipt = reasoning.ask(s, change, POLICY, data, validate)
        model_calls.append(receipt)
        answer, receipt = reasoning.ask(
            s, change, VERIFY + "\n" + POLICY, {**data, "draft": first["items"]}, validate
        )
        model_calls.append(receipt)
        for raw in answer["items"]:
            original = group[raw["token"]]
            if original["before"] != raw["after"].strip() or raw["missing"]:
                edits.append(_entry(s, original, change, docs, raw, mode))
            elif original["explicit"]:
                kept.append({**original, "reason": raw["reason"]})
    edits.sort(key=lambda a: a["page"])
    return {
        "id": uid("impact"),
        "key": key,
        "mode": mode,
        "time": now(),
        "rev": s["rev"],
        "by": actor.name,
        "scope": _scope(r),
        "reason": change,
        "before": prior,
        "basis": docs,
        "model": model_calls,
        "state": "preview",
        "snapshot": _freeze(s),
        "items": edits,
        "kept": kept,
        "scanned": len(items),
        "excluded": excluded,
        "dependencies": [k for k, t in items.items() if t["explicit"]],
    }


def record(s, proposal):
    require(proposal["snapshot"] == _freeze(s), "判断、证据或文稿已发生变化")
    s.setdefault("impactPlans", []).append(proposal)
    return "复核变更影响 · " + proposal["before"]["label"][:80]


def review(s, b, actor):
    actor.check("reviewer")
    plan = next((p for p in s.get("impactPlans", []) if p["id"] == b["id"]), None)
    require(
        plan and plan["state"] == "preview" and actor.name != plan["by"], "须由另一名复核人处理尚未采用的建议"
    )
    selected = b.get("tokens")
    require(isinstance(selected, list) and len(set(selected)) == len(selected), "请逐项选择拟采用的文字")
    applied = set(selected)
    reason = short(b["why"], 500)
    audit = {"by": actor.name, "why": reason, "time": now(), "rev": s["rev"], "tokens": selected}
    if not applied:
        plan.update(state="dismissed", review=audit)
        return "不采用变更 · " + plan["before"]["label"][:80]
    require(plan["snapshot"] == _freeze(s) and plan["rev"] + 2 == s["rev"], "项目已有变化，请重新分析后复核")
    allowed = {row["token"] for row in plan["items"] if not row["protect"]}
    require(applied <= allowed, "只可采用已核对的候选文字，保护项请单独复核")
    key = plan["key"]
    records = s["records"]
    ref = plan["id"]
    old = records[key]
    # Preserve the original evidence and the original project version. New statements
    # remain pending even when the author and the reviewer agree on the wording.
    facts = model.facts(s)
    affected = [k for k in records if key in model.ancestors(facts, [k])]
    for k in affected:
        records[k].update(staleBy=ref, pending=True, verified=False)
    old["supersededBy"] = ref
    records[ref] = {
        "kind": "decision",
        "label": old["label"],
        "scope": plan["scope"],
        "object": old.get("object"),
        "logic": reason,
        "value": plan["reason"],
        "claim": "conditional",
        "pending": True,
        "verified": False,
        "parents": [],
        "previous": key,
        "changeRef": ref,
        "judgment": {
            **{k: old.get("judgment", {}).get(k, []) for k in ("inputs", "outputs", "methodRefs", "depends")},
            "entity": plan["scope"],
            "decision": old.get("object"),
            "status": "conditional",
            "approved": False,
            "outcome": plan["reason"],
            "effect": "部分改写已纳入待核稿。原有下游判断需要复验。",
            "premises": reason,
            "cells": [],
            "checks": [],
            "warnings": ["复核仅针对当前项目文字。不能据此更新已发布的函数定义。"],
        },
        "evidence": plan["basis"],
        "origin": "review",
    }
    for n, row in enumerate(plan["items"]):
        if row["token"] not in applied:
            continue
        pg = model.get_page(s, row["pageId"])
        item = model.get_shape(pg, row["itemId"])
        update = f"{ref}r{n}"
        records[update] = {
            "kind": "proposal",
            "label": row["label"],
            "scope": plan["scope"],
            "object": old.get("object"),
            "value": row["after"],
            "parents": list(dict.fromkeys([ref, *row["parents"]])),
            "logic": row["reason"],
            "pending": True,
            "verified": False,
            "missing": row["missing"],
            "evidence": [],
            "origin": "model",
            "changeRef": ref,
        }
        item.update(
            text="{{" + update + "}}",
            deps=[update],
            origin={
                "type": "model",
                "reviewed": True,
                "by": actor.name,
                "reason": row["reason"],
                "changeRef": ref,
                "previous": row["before"],
            },
        )
        deck.validate_item(item, records)
    plan.update(state="adopted", review=audit, invalidated=affected)
    view = model.resolve(s)
    for row in plan["items"]:
        if row["token"] in applied:
            require(view["trace"][row["token"]]["value"] == row["after"], "新稿与复核建议不符")
    return "纳入工作稿 · " + plan["before"]["label"][:80]
