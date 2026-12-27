"""A native editable slide scene, in 1280 × 720 space. No executable expressions."""

from __future__ import annotations

from copy import deepcopy
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from ..agent.artifacts import native, scene
from ..agent.artifacts.scene import (
    _WORD,
    BLUE,
    GRAY,
    INK,
    LIGHT,
    TEAL,
    WHITE,
    H,
    W,
    _port,
    _ppt_color,
    _stable_package,
    _technical_lines,
    add,
    geometry,
    heading,
    page,
    validate_item,
    wire,
    wrap,
)
from ..ontology import require
from .model import (
    facts,
    get_page,
    get_shape,
    lineage,
    resolve,
    shape_keys,
)
from .store import encode, short, uid

__all__ = [
    "BLUE",
    "GRAY",
    "INK",
    "LIGHT",
    "TEAL",
    "WHITE",
    "_WORD",
    "H",
    "W",
    "_port",
    "_ppt_color",
    "_stable_package",
    "_technical_lines",
    "add",
    "edit",
    "evidence_csv",
    "geometry",
    "heading",
    "inspect_pptx",
    "package",
    "page",
    "powerpoint",
    "validate_item",
    "wire",
    "wrap",
]

inspect_pptx = native.inspect_pptx


def edit(s, data, actor, *, model=False):
    """Only apply whitelisted operations. Geometry changes preserve data lineage."""
    op = data.get("op")
    origin = {
        "type": "model" if model else "manual",
        "by": actor,
        "rev": s["rev"],
        "reason": short(data.get("reason") or "在工作台编辑", 500),
    }
    if op == "page":
        require(len(s["pages"]) < 120, "最多 120 页")
        page_type = data.get("pageType", "slide")
        from .applications import ui_for

        require(
            page_type in {"slide", *(k for k, _, _ in ui_for(s).diagrams)},
            "未知画布类型",
        )
        p = page(uid("page"), short(data.get("title"), 100), page_type)
        add(
            p,
            "head",
            "标题",
            p["title"],
            64,
            54,
            1150,
            83,
            size=41,
            bold=True,
            origin=origin,
        )
        s["pages"].append(p)
        return "新增页面"
    p = get_page(s, data.get("page"))
    if op in ("removePage", "copyPage", "movePage"):
        i = s["pages"].index(p)
        if op == "removePage":
            require(len(s["pages"]) > 1, "至少保留一页")
            s["pages"].pop(i)
        elif op == "copyPage":
            require(len(s["pages"]) < 120, "最多 120 页")
            s["pages"].insert(
                i + 1, {**deepcopy(p), "id": uid("page"), "title": p["title"] + " 副本"}
            )
        else:
            dest = data.get("index")
            require(type(dest) is int and 0 <= dest < len(s["pages"]), "页序无效")
            s["pages"].insert(dest, s["pages"].pop(i))
        return {"removePage": "移除", "copyPage": "复制", "movePage": "调整顺序"}[
            op
        ] + p["title"][:120]
    require(len(p["items"]) < 160 or op not in ("add", "connect"), "本页要素过多")
    if op == "connect":
        a, b = data.get("start"), data.get("end")
        require(
            a != b and all(get_shape(p, k)["kind"] != "line" for k in (a, b)),
            "请选择两个不同节点",
        )
        row = wire(
            p,
            uid("wire"),
            a,
            b,
            short(data.get("label") or "手工连线", 120),
            data.get("color", BLUE),
            origin=origin,
        )
        validate_item(row, facts(s))
        return "绘制连线"
    if op == "add":
        kind = data.get("shape", data.get("kind"))
        require(kind in ("box", "ellipse", "text"), "请选择文本、设备或圆形")
        row = add(
            p,
            uid("element"),
            "新要素",
            "新要素",
            488,
            300,
            266,
            90,
            kind=kind,
            fill=LIGHT if kind != "text" else "",
            origin=origin,
            align="center",
        )
    else:
        row = get_shape(p, data.get("item"))
    if op == "remove":
        key = row["id"]
        p["items"] = [
            v for v in p["items"] if key not in (v["id"], v.get("start"), v.get("end"))
        ]
        return "移除要素及相连的线"
    props = data.get("props")
    allowed = {
        "x",
        "y",
        "w",
        "h",
        "label",
        "size",
        "color",
        "fill",
        "stroke",
        "text",
        "align",
        "bold",
        "deps",
    }
    require(
        op in ("add", "edit")
        and type(props) is dict
        and props
        and not set(props) - allowed,
        "请核对编辑字段",
    )
    if row["kind"] == "line":
        require(
            not set(props) - {"label", "stroke", "deps"}, "连线端点会随设备位置更新"
        )
    before = deepcopy(row)
    row.update(props)
    if "chart" in row and any(row[k] != before[k] for k in ("text", "deps")):
        # A manual rewrite is a new statement. Never keep showing a stale chart.
        row.pop("chart")
    validate_item(row, facts(s))
    keys = {k for k in props if row.get(k) != before.get(k)}
    if "text" in keys:
        for flag in ("excerpt", "ifMissing", "compactMissing", "reflow"):
            row.pop(flag, None)
    if keys & {"text", "deps", "label"} or op == "add":
        row["origin"] = {
            **origin,
            "prior": before.get("text", "") if op != "add" else "",
            "priorKeys": shape_keys(before) if op != "add" else [],
        }
    if keys - {"text", "deps", "label"}:
        row["geometryChange"] = origin
    return ("新增" if op == "add" else "编辑") + row["label"][:120]


def powerpoint(s, rendered=None):
    from ..tasks import material
    from .publication import receipt

    material.check(s)
    if (s.get("agentRun") or {}).get("resultDigest") or "binding" in (s.get("deliveryPlan") or {}):
        from ..agent import bindings

        bindings.validate(s)
        require("pptx" in s["deliveryPlan"]["formats"], "未选中 PPTX")
    r = rendered or resolve(s)
    rcp = receipt(s, r["facts"]) if s.get("presentation") else None
    result = scene.powerpoint(s, r, rcp=rcp)
    material.verify_export(s, result)
    if s.get("layoutReview") and all(
        not item.get("origin") and not item.get("geometryChange")
        for pg in r["pages"]
        for item in pg["items"]
    ):
        review = inspect_pptx(result, r)
        require(review["ok"], "出稿检查发现问题：" + "、".join(review["errors"][:3]))
    return result


def is_bound_delivery(s):
    plan = s.get("deliveryPlan") or {}
    return bool((s.get("agentRun") or {}).get("resultDigest") or {"binding", "snapshot"} & plan.keys())


def package(s, *, store=None):
    from ..registry import digest
    from .reading import trace

    reviewed = None
    if is_bound_delivery(s):
        from . import agent_host

        require(store is not None, "导出绑定结果须提供保管已核验原件的工作区")
        reviewed = agent_host.frozen_outputs(store, s)
    r = resolve(s)
    formats = ["pptx"]
    if s.get("deliveryPlan"):
        from ..adaptive import briefing, companion

        formats = briefing.formats(s["deliveryPlan"].get("formats") or formats)
    result = BytesIO()
    manifest = lineage(s, r)
    with ZipFile(result, "w", ZIP_DEFLATED) as z:
        for fmt in formats:
            raw = reviewed[fmt] if reviewed is not None else (
                powerpoint(s, r)
                if fmt == "pptx"
                else companion.export(s, fmt, rendered=r)
            )
            z.writestr("delivery." + fmt, raw)
            manifest[fmt + "_sha256"] = digest(raw)
        if s.get("agentRun"):
            from ..adaptive.author import project
            from ..agent import review

            if reviewed is not None:
                checked = s["agentReview"]
            else:
                checked, _, _ = review.report(s, project(s), rendered=r,
                                              exports={fmt:z.read("delivery."+fmt) for fmt in formats})
            z.writestr("evaluation.json", encode(checked))
            z.writestr("run.json", encode(s["agentRun"]))
            if s.get("initialAgentRun") and s["initialAgentRun"]["id"] != s["agentRun"]["id"]:
                z.writestr("initial-run.json", encode(s["initialAgentRun"]))
        if "xlsx" in formats and s.get("registers"):
            manifest["registers"] = [
                {k: v for k, v in reg.items() if k != "rows"} for reg in s["registers"]
            ]
        z.writestr("lineage.json", encode(manifest))
        z.writestr("evidence.csv", evidence_csv(r))
        z.writestr("lineage.html", trace(s, r))
    return result.getvalue()


def evidence_csv(rendered):
    import csv
    from io import StringIO

    stream = StringIO()
    w = csv.writer(stream)
    w.writerow(
        ["页码", "要素代号", "要素名称", "值", "状态", "处理过程", "来源", "修改说明"]
    )

    def safe(t):
        return "'" + t if str(t).lstrip().startswith(("=", "+", "-", "@")) else t

    for key, row in rendered["trace"].items():
        path = [rendered["facts"][k] for k in row["path"]]
        logic = " → ".join(f"{f['label']} · {f.get('logic', '')}" for f in path)
        refs = " | ".join(
            str(e.get("name", e.get("type", ""))) + " " + str(e.get("location", ""))
            for f in path
            for e in f.get("evidence", [])
        )
        w.writerow(
            [
                row["page"],
                key,
                safe(row["label"]),
                safe(row["value"]),
                row["status"],
                safe(logic),
                safe(refs),
                safe(row["origin"].get("reason", "")),
            ]
        )
    return b"\xef\xbb\xbf" + stream.getvalue().encode()
