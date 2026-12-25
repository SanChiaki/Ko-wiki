"""A bounded, editable comparison of one real entity. The model supplies the semantics."""

from ..ontology import require, text
from ..sources import fingerprint
from ..workspace import deck, model
from . import author, execution, pages, probes


def explain(s, p, identity, match, assignment, *, findings=None):
    brief = probes.context(s, p)
    if findings is not None:
        active = {row["decision"] for row in findings}
        require(
            len(active) == len(findings)
            and active <= brief["decisions"].keys()
            and all(row.get("entity", identity) == identity for row in findings),
            "只可使用当前实例已核对的决策，且每项仅出现一次",
        )
        brief["decisions"] = {k: v for k, v in brief["decisions"].items() if k in active}
    source = author.scope_details(s.inputs, author.keyed(s.inputs, match), identity)
    require(source, "未在输入中找到该案例")

    def check(d):
        for item, n in (("title", 39), ("summary", 96), ("scope", 98)):
            require(text(d[item]) and len(d[item]) <= n, f"{item} 最多 {n} 字")
        require(1 <= len(d["rows"]) <= 24, "请按重要性挑选最多24行")
        for r in d["rows"]:
            require(
                all(text(r[k]) and len(r[k]) <= n for k, n in (("label", 11), ("result", 40), ("why", 50))),
                "项目最多11字，处置40字，理由50字",
            )
            require(r["state"] in ("fact", "proposal", "pending"), "需区分事实、建议和待核")
            r.pop("judgment", None)
            require(
                r["decision"] in brief["decisions"] or r["decision"] == "",
                "只可引用本次实际提供的决策标识，直接照录原表时用空串",
            )
            for addr in r["sources"]:
                require(
                    addr["table"] in source and str(addr["row"]) in source[addr["table"]]["rows"],
                    "只可使用当前标识实际出现的来源行号",
                )
            require(
                r["sources"] or (r["state"] != "fact" and r["decision"]),
                "事实需原始行，条件分支须有决策依据",
            )
        for phase in ("before", "after"):
            require(1 <= len(d[phase]) <= 5, "每侧用一到五条有实际意义的连接")
            for v in d[phase]:
                require(
                    all(text(v[k]) and len(v[k]) <= 18 for k in ("start", "via", "end")),
                    "端点与连接标注分别不超过18字",
                )
                require(
                    v["rows"] and all(type(i) is int and 1 <= i <= len(d["rows"]) for i in v["rows"]),
                    "连接依据应指向实际行序号",
                )
        require(
            isinstance(d["limits"], list) and all(text(i) for i in d["limits"]),
            "写明限制",
        )

    data = {
        "definition": brief,
        "subject": identity,
        **getattr(s, "field_hints", {}),
        "task": assignment,
        "source": source,
        "tables": {
            t: {
                "name": s.inputs.profile[t]["sheet"],
                "headers": {k: v[0] for k, v in s.inputs.profile[t]["columns"].items()},
            }
            for t in source
        },
    }
    kind = "exhibit-"
    if findings is not None:
        kind = "resolved-"
        # Do not reintroduce a superseded answer into the authoring prompt.
        data["decisionReview"] = [{k: v for k, v in r.items() if k != "beforeReview"} for r in findings]
    return s.call(
        kind + fingerprint([identity, match, assignment])[:12],
        """
按给定编号的全部原始输入，为评审人完成一个可执行的典型案例。选出关键的改造前后实体关系，同时给出同一范围完整的处置表。内容和颗粒度均由业务定义及输入决定。严禁只写流程或把理由逻辑的箭头画成实体之间的连接。
请先在各来源对照同一概念。核查对象属性、数量与明细归属，依据目标用途及上游变化推算每项需求、可用与缺口。某来源缺失时检查同一标识的其他字段。单位与口径不清时不得混用。
不能直接确定时，优先给明确写了前提、可复算的条件方案或范围，另一种条件时会改变哪些量。按目标要求计算而非把现网量当作目标量。必要证据完全缺失时明确待核，不能为了填满就臆测型号、拓扑或数量。
连接只列实际可解释的端点对和连接介质或数量，推演或不确定的关系在 via 中标注“拟”或“待核”。保持前后角色可对应，目标表和图中数据一致。
只输出 {"title":"主要特征，最多30字","summary":"结论和边界","scope":"标识和适用范围","rows":[{"label":"项目，尽量6字","result":"具体动作及数量，尽量18字","why":"依据或备选，尽量22字","decision":"完整决策id或空串","state":"fact或proposal或pending","sources":[{"table":"表号","row":原始行号}]}],"before":[{"start":"端点","via":"介质与数量","end":"端点","rows":[本表行序号从1开始]}],"after":[同结构],"limits":["需补证的事项和其他条件分支，不超过四项"]}。每侧至多五条连接，每条各字段不超过18字，按需选择，勿堆砌。"""
        + (
            """
另有上一轮用同一输入逐项执行规则的 decisionReview。请自行查验其前提，纠正冲突。优先展现每一项会改变交付的分支。例如同时存在“已核实”和“假设全合格”的口径时，明确写出分项实际数和假设下的具体值。检查所有细项算术，以及表格和连接中同一对象数量是否一致。不要重复全局统计和版本说明。标题最多30字，摘要不超过76字，范围不超过60字。"""
            if findings is not None
            else ""
        ),
        data,
        check=check,
    )


def bind_case(slides, identity):
    """A dedicated case has one subject, even when its table spans several slides."""
    for slide in slides:
        slide["outline"] = 1
        if slide.get("layout") != "cover" and slide.get("continuationOf") != "cover":
            slide["entity"] = identity


def attach(store, p, s, identity, match, data, *, book=None, standalone=False):
    from ..workspace import files

    if book is not None:
        snapshot = fingerprint([{d["ref"]: d["sha256"] for d in s.manifest["files"]}, match])
        require(
            all(r["entity"] == identity and r["snapshot"] == snapshot for r in book.values()),
            "判断与当前实例或资料快照不一致",
        )
        decisions = probes.context(s, p)["decisions"]
        require(
            all(
                k == execution.key(identity, r["decision"]) == r["id"]
                and r["decision"] in decisions
                and r["methodRefs"] == decisions[r["decision"]]["methodRefs"]
                and r["depends"] == decisions[r["decision"]]["depends"]
                and all(execution.key(identity, dep) in book for dep in r["depends"])
                and r["approved"] is False
                for k, r in book.items()
            ),
            "判断与当前规则、依赖或审核状态不一致",
        )
        for row in data["rows"]:
            row.pop("judgment", None)
            execution.apply_state(row, identity, book)
    for f in s.manifest["files"]:
        require(f["role"] == "input", "案例出稿禁止访问历史交付件")
        files.register(store, p, f["name"], s.source.blob(f["ref"])[1], "input", f["ref"])
    if book is not None:
        execution.attach(p, book, {})
    keys = []
    for n, row in enumerate(data["rows"], 1):
        ev = []
        for ref in row["sources"]:
            t = ref["table"]
            ev.append(pages.row_evidence(p, s.inputs, t, [int(ref["row"])], match[t], identity))
        key = f"item{n}"
        keys.append(key)
        p["records"][key] = {
            "label": row["label"],
            "kind": "decision" if row["decision"] else "proposal",
            "parents": [row["judgment"]] if book is not None and row.get("judgment") else [],
            "object": row["decision"] or None,
            "value": pages.clean(row["result"]),
            "scope": data["scope"],
            "pending": row["state"] == "pending",
            "verified": False,
            "logic": row["why"],
            "evidence": ev,
            "origin": "model",
            "claim": row["state"],
        }
    p["pages"] = []
    # Use the same safe presentation preferences as the complete project. A
    # standalone case never reopens the reference deck or reads its old values.
    reference = p.get("deliveryPlan", {}).get("style", {})
    style = pages.theme(reference.get("style"))
    if standalone:
        intro = {
            "title": data["title"],
            "subtitle": data["summary"],
            "status": "指定实例核对稿",
            "boundary": data["scope"],
        }
        p["pages"] = pages.opening(intro, style)
        for cover in p["pages"]:
            for item in cover["items"]:
                if item["id"] in {"subject", "subtitle", "boundary"} or cover["id"] != "cover":
                    item["deps"] = list(keys)
    overview = deck.page("contrast", data["title"])
    overview["style"] = style
    p["pages"].append(overview)
    pages._head(
        overview, len(p["pages"]), "典型案例    /    变更对照", data["title"], data["summary"], keys
    )
    stamp = pages._stamp
    for phase, x, caption, tint in (
        ("before", 44, "现状", style["ink"]),
        ("after", 319, "目标方案", style["accent"]),
    ):
        stamp(
            overview,
            phase + "Head",
            caption,
            caption,
            x,
            161,
            260,
            39,
            18,
            color=pages.WHITE,
            bold=True,
            align="center",
            kind="box",
            fill=tint,
        )
        lines = data[phase]
        slot = 446 / len(lines)
        for i, edge in enumerate(lines):
            deps = [keys[r - 1] for r in edge["rows"]]
            y = 202 + i * slot
            prefix = phase + str(i)
            stamp(
                overview,
                prefix + "via",
                "连接说明",
                edge["via"],
                x + 1,
                y + slot / 2 - 41,
                258,
                24,
                14,
                reflow=True,
                color=tint,
                align="center",
                deps=deps,
            )
            # Even with five connections a 3-line endpoint must fit and leave
            # room for the connector label. Measure at the normal 13 px minimum.
            for key, offset in (("start", 0), ("end", 146)):
                stamp(
                    overview,
                    prefix + key,
                    "连接端点",
                    edge[key],
                    x + offset,
                    y + slot / 2 - 12,
                    114,
                    54,
                    14,
                    textPadding=5,
                    reflow=True,
                    color=tint,
                    bold=True,
                    kind="box",
                    fill=style["tint"] if phase == "before" else style["light"],
                    align="center",
                    deps=deps,
                )
            deck.wire(overview, prefix + "link", prefix + "start", prefix + "end", color=tint, deps=deps)
    # Keep rows backing pictured edges together. The following pages contain the complete table.
    linked = {i - 1 for phase in ("before", "after") for v in data[phase] for i in v["rows"]}
    order = sorted(range(len(keys)), key=lambda i: (i not in linked, data["rows"][i]["state"] == "fact", i))
    shown = list(range(len(keys))) if len(keys) <= 12 else sorted(order[:11])
    widths = (101, 233, 301)

    def cell(row, col):
        return {"group": "comparisonRows", "row": row, "col": col, "size": [len(shown) + 1, len(widths)]}

    for j, title in enumerate(("项目", "处置与数量", "依据与条件")):
        stamp(
            overview,
            f"h{j}",
            title,
            title,
            597 + sum(widths[:j]),
            161,
            widths[j],
            39,
            17,
            kind="box",
            color=pages.WHITE,
            fill=style["ink"],
            bold=True,
            cell=cell(0, j),
        )
    height = 449 / len(shown)
    for offset, i in enumerate(shown):
        row = data["rows"][i]
        for j, k in enumerate(("label", "result", "why")):
            ink = (pages.RED if row["state"] == "pending" else style["accent"]) if j == 0 else style["ink"]
            item = stamp(
                overview,
                f"item{i}c{j}",
                row["label"],
                row[k],
                597 + sum(widths[:j]),
                200 + offset * height,
                widths[j],
                height,
                16,
                kind="box",
                color=ink,
                bold=j == 0,
                cell=cell(offset + 1, j),
                fill=style["tint"] if offset % 2 == 0 else pages.WHITE,
                deps=[keys[i]],
            )
            if j == 1:
                item["text"] = "{{" + keys[i] + "}}"
    pages._footer(
        overview,
        data["scope"] + ("　·　所列为关联项，完整明细见后页" if len(shown) < len(keys) else ""),
        keys,
    )
    details = {**data, "layout": "table", "before": [], "after": [], "connections": [], "limits": []}
    pages._layout(
        p, details, {"type": "case", "section": "典型案例    /    处置明细"}, 1, keys, style=style
    )
    if data["limits"]:
        last = deck.page("limits", "影响结论的待核事项")
        last["style"] = style
        p["pages"].append(last)
        pages._head(last, len(p["pages"]), "典型案例    /    适用边界", last["title"], data["scope"], keys)
        step = 458 / len(data["limits"])
        for i, v in enumerate(data["limits"]):
            stamp(
                last,
                f"n{i}",
                "待核序号",
                str(i + 1).zfill(2),
                54,
                175 + i * step,
                65,
                step - 9,
                22,
                color=style["accent"],
                bold=True,
            )
            stamp(
                last,
                f"limit{i}",
                "待核事项",
                v,
                121,
                175 + i * step,
                1092,
                step - 9,
                21,
                color=style["ink"],
                fill=style["tint"],
                kind="box",
                deps=keys,
            )
        pages._footer(last, "供评审，须取得对应的实测或授权资料后定稿。", keys)
    bind_case(p["pages"], identity)
    return model.resolve(p)
