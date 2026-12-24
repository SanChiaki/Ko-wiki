"""Propose a delivery change. The local parser and an optional LLM share one validator."""

from __future__ import annotations

import re
from copy import deepcopy

from ..agent.artifacts import design
from ..ontology import require
from ..sources import fingerprint
from ..workspace import model, projects
from ..workspace import publication as pub


def pending(s, actor):
    """A follow-up may refine only the actor's last unaccepted preview at this revision."""
    if not s.get("messages"):
        return None
    row = s["messages"][-1]
    p = row.get("proposal") or {}
    if (
        row.get("rev") == s["rev"]
        and not row.get("accepted")
        and p.get("kind") == "presentation"
        and p.get("by") == actor
    ):
        return deepcopy(p["target"])
    return None


def prompt(s, actor=None):
    c = pub.catalog(s)
    if not c:
        return None
    # Design samples, text from uploads, and acceptance data are intentionally absent.
    return {
        "variants": c["variants"],
        "themes": list(design.THEMES),
        "active": {
            k: v
            for k, v in (pending(s, actor) or pub.options(s)).items()
            if k in ("variant", "theme", "layout", "order")
        },
    }


def _chinese(text):
    digits = {k: str(i) for i, k in enumerate("零一二三四五六七八九")}
    digits["两"] = "2"

    def number(match):
        token = match[0]
        if "十" in token:
            a, b = token.split("十", 1)
            return digits.get(a, "1") + digits.get(b, "0")
        return "".join(digits.get(k, k) for k in token)

    return re.sub(r"[一二三四五六七八九十两零]+(?=页)", number, text)


def _position(body, keys):
    found = []
    for k, words in keys.items():
        for word in words:
            pos = body.find(word)
            if pos >= 0:
                found.append((pos, -len(word), k))
    return list(dict.fromkeys(k for _, _, k in sorted(found)))


def _move(order, clause, keys):
    ids = _position(clause, keys)
    if not ids:
        return
    first = ids[0]
    pos = None
    if len(ids) > 1 and re.search(r"之前|前面|前边|之后|后面|后边|紧跟|前$|后$", clause):
        order.remove(first)
        pos = order.index(ids[1]) + int(bool(re.search(r"后|紧跟", clause)))
    elif match := re.search(
        r"(?:[移调排放提改]?[至到在]|放|排|调为|设为|作为)第?(\d+)页|第(\d+)页(?:放|讲|展示|改为|排)",
        _chinese(clause),
    ):
        pos = int(match[1] or match[2]) - 1
        require(1 <= pos < len(order), "封面固定在第一页，请在其余页内调整")
    elif re.search("先讲|先说|先看|先放|提到前|提前|先行|放前面|置顶|放最前|放在前|开头", clause):
        pos = 1
    elif re.search("最后|放后面|移到末|收尾|放到末|放在后|置底", clause):
        pos = len(order) - 1
    if pos is not None:
        if first in order:
            order.remove(first)
        order.insert(pos, first)


def interpret(s, text, actor):
    c = pub.catalog(s)
    if not c:
        return None
    m = re.sub(r"\s+", "", text).lower()
    if not m or re.match(r"^(为什么|如何|怎么|解释|查看|列出|哪个|什么|哪些)", m):
        return None
    d = pub.definition(s)
    cur = pending(s, actor) or pub.options(s)
    variants = c["variants"]
    request = {}
    # A whole version is selected before any page-level intent.
    version_words = {k: [v["name"], *v.get("cues", [])] for k, v in variants.items()}
    # An audience name inside an input label is not an instruction to switch editions.
    targets = _position(m, version_words)
    editions = [
        k
        for k in targets
        if variants[k]["name"] in m
        or any(w + "版" in m for w in version_words[k])
        or any(
            re.search(
                r"(?:给|面向|换成|切换到?|改为|做成|改成|改回|出个|出一版|生成|发给|用|适合|^)(?:一份|一版|个)?"
                + re.escape(w)
                + r"(?:看|用|版|的?[演汇简报]|阅读|审阅|做|讲|[，,。]|$)",
                m,
            )
            or (w in m and w.endswith(("版", "汇报", "简报", "评审")) and not m.startswith(("不", "不要")))
            for w in version_words[k]
        )
    ]
    if editions:
        request["variant"] = editions[-1]
    count = re.search(
        r"(?:压缩[到至为]?|做成|改成|改为|精简[到至为]?|控制在|生成|共|只要|限|出|做|^|[，,])(\d+)页",
        _chinese(m),
    )
    if count:
        matching = [k for k, v in variants.items() if len(v["pages"]) == int(count[1])]
        if "variant" in request:
            matching = [k for k in matching if k == request["variant"]]
        require(len(matching) == 1, "这个页数没有获准的交付定义。请在交付设置中选择可用版本，必答项会保留。")
        request["variant"] = matching[0]
    if re.search("恢复默认|改回默认|还原默认|恢复原版|按默认|重置编排", m):
        request.update(variant=d["default"], reset=True)
    if re.search("左图右文|图在左|图放左|图居左|图放在左|右文左图", m):
        request["layout"] = "left"
    elif re.search("右图左文|图在右|图放右|图居右|图放在右|左文右图", m):
        request["layout"] = "right"
    if re.search(
        r"(参考|上传|样稿|样例|参照).{0,20}(配色|主题|颜色|风格|样式|版式|排版|模板|ppt)|(?:沿用|使用|套用|按|参照|应用|照着|跟随).{0,8}(?:参考稿|参考|样稿|上传的|样例)",
        m,
    ):
        request["theme"] = "reference"
        if re.search(r"顺序|编排|页序|章节", m):
            request["useOrder"] = True
    if re.search("学习的|已审模板|已审核的|历史模板", m):
        request["theme"] = "learned"
    for shade, words in {
        "blue": "蓝色|深蓝|蓝白|工程蓝|科技蓝|蓝调|蓝底|蓝灰|蓝系",
        "jade": "绿色|墨绿|松石绿|蓝绿|青绿|绿白|绿系",
        "ink": "灰色|黑白|墨灰|深灰",
        "clay": "暖色|陶红|暖橙|橙色|橙红|砖红|红色",
        "violet": "紫色|靛紫|深紫|紫调",
    }.items():
        if re.search(words, m):
            request["theme"] = shade
    key = request.get("variant", cur["variant"])
    spec = variants[key]
    if (
        re.search(r"结论(先行|放前|优先)|先(讲|看|说|给出)结论", m)
        and "variant" not in request
        and not any(p["role"] == "conclusion" for p in spec["pages"])
    ):
        matched = [k for k, v in variants.items() if any(p["role"] == "conclusion" for p in v["pages"])]
        if len(matched) == 1:
            key = request["variant"] = matched[0]
            spec = variants[key]
    order = (
        cur["order"] if key == cur["variant"] and not request.get("reset") else d["variants"][key]["order"]
    )[:]
    keys = {p["id"]: [p["title"], *p.get("cues", [])] for p in spec["pages"][1:]}
    original = order[:]
    for clause in re.split(r"[,，。；;、\n]", m):
        _move(order, clause, keys)
    if original != order:
        request["order"] = order
    if re.search(
        r"(?:去掉|删除|隐藏|不要|略去|不展示|省略|不用提|删掉|不提|删去).{0,10}(?:页|风险|待核|依据|复核|未决|未确认|许可|条件)",
        m,
    ):
        raise ValueError("交付定义要求保留必答项和未决条件。可以调整顺序，或切换到已发布的精简版本。")
    if not request:
        return None
    require(
        not re.search(
            r"(?:新增|估算|用量|数量|总长|需求|利旧|预留|改为|改成|写成|填成).{0,8}[\d一二三四五六七八九十两]+(?:根|条|米|台|个|面|套|瓦|w\b|u\b)|(?:修改|改为|改成|填成|设为|改回)(?:禁止|允许|不允许|通过|不通过|[否是]|未扣|已扣)",
            m,
        ),
        "版式调整不能改业务数值。请先在输入表核实数据，再单独调整交付版本。",
    )
    return request


def apply(s, proposal):
    require(
        proposal.get("kind") == "presentation"
        and proposal.get("definitionHash") == fingerprint(pub.definition(s)),
        "交付定义已变化，请重新预览",
    )
    before = fingerprint(model.facts(s))
    s["presentation"] = deepcopy(proposal["target"])
    projects.regenerate(s, reset=True)
    require(before == fingerprint(model.facts(s)) == proposal["factsHash"], "业务输入已变化，请重新预览")
    return "应用交付设置 · " + pub.receipt(s)["name"]


def propose(s, request, actor, *, continuing=True):
    previous = pending(s, actor) if continuing else None
    target = pub.plan(s, request, actor, previous=previous)
    trial = deepcopy(s)
    proposal = {
        "kind": "presentation",
        "target": target,
        "definitionHash": fingerprint(pub.definition(s)),
        "factsHash": fingerprint(model.facts(s)),
        "replacesEdits": pub.edited(s),
    }
    apply(trial, proposal)
    rendered = model.resolve(trial)
    receipt = pub.receipt(trial, rendered["facts"])
    details = []
    for p in rendered["pages"]:
        items = p["items"]
        title = next((it["value"] for it in items if it["id"] in ("head", "headline")), p["title"])
        details.append(
            {
                "id": p["id"],
                "page": p["number"],
                "title": p["title"],
                "headline": title[:160],
                "pending": sum(it["status"] == "pending" for it in items),
            }
        )
    require(
        not any(it["overflow"] for p in rendered["pages"] for it in p["items"]),
        "当前内容在这个版式中溢出，请选择其他主题或核对文本长度",
    )
    proposal.update(pages=details, by=actor, themeName=receipt["style"]["name"], name=receipt["name"])
    msg = f"{receipt['name']}，共 {len(details)} 页。采用{receipt['style']['name']}配色，图文页为{pub.LAYOUTS[target['layout']]}。"
    msg += f"\n沿用同一组业务结果，保留 {len(receipt['required'])} 项必答内容和待核条件。"
    if previous and not request.get("reset") and previous["variant"] == target["variant"]:
        msg += "本次调整沿用上一轮预览。"
    if target.get("orderSource"):
        msg += "只调整参考稿中能匹配的章节。"
    if proposal["replacesEdits"]:
        msg += "\n重新编排会覆盖本稿手动修改，原稿可从修订历史恢复。"
    return msg, proposal


def preview(s, turn, actor):
    row = next((m for m in s["messages"] if m["id"] == turn), {})
    p = row.get("proposal") or {}
    require(
        row.get("rev") == s["rev"] and p.get("kind") == "presentation" and p["by"] == actor,
        "预览已失效，请按当前工作稿重新发起",
    )
    trial = deepcopy(s)
    apply(trial, p)
    return model.resolve(trial)["pages"]
