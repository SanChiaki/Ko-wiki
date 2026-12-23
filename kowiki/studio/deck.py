"""A native editable slide scene, in 1280 × 720 space. No executable expressions."""

from __future__ import annotations

import math
import re
import unicodedata
from copy import deepcopy
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ..ontology import require
from .model import (
    COLOR,
    TOKEN,
    facts,
    get_page,
    get_shape,
    lineage,
    resolve,
    shape_keys,
)
from .store import encode, short, uid

W, H = 1280, 720
INK, BLUE, TEAL, GRAY = "#142E4C", "#2054D6", "#007F75", "#536984"
LIGHT, WHITE = "#EAF1FC", "#FFFFFF"


def page(key, title, kind="slide", bg=WHITE):
    return {"id": key, "title": title, "kind": kind, "bg": bg, "items": []}


def add(
    p,
    key,
    label,
    value,
    x,
    y,
    w,
    h,
    *,
    kind="text",
    size=24,
    color=INK,
    fill="",
    stroke="",
    bold=False,
    align="left",
    deps=None,
    **options,
):
    row = dict(
        id=key,
        kind=kind,
        label=label,
        text=value,
        x=x,
        y=y,
        w=w,
        h=h,
        size=size,
        color=color,
        fill=fill,
        stroke=stroke,
        bold=bold,
        align=align,
        deps=deps or [],
        **options,
    )
    p["items"].append(row)
    return row


def wire(p, key, start, end, label="连接", color=BLUE, **options):
    return add(
        p,
        key,
        label,
        "",
        0,
        0,
        1,
        1,
        kind="line",
        stroke=color,
        start=start,
        end=end,
        arrow=True,
        **options,
    )


def heading(p, section, value, index):
    add(p, "section", "章节", section, 66, 35, 950, 30, size=18, bold=True, color=BLUE)
    add(p, "head", "标题", value, 64, 76, 1152, 76, size=41, bold=True)
    add(
        p,
        "index",
        "页序",
        str(index).zfill(2),
        1124,
        34,
        86,
        32,
        size=19,
        color=GRAY,
        align="right",
        autoPage=True,
    )


def _port(a, b):
    ax, ay = a["x"] + a["w"] / 2, a["y"] + a["h"] / 2
    dx, dy = b["x"] + b["w"] / 2 - ax, b["y"] + b["h"] / 2 - ay
    scale = max(abs(dx) / (a["w"] / 2), abs(dy) / (a["h"] / 2), 0.0001)
    return ax + dx / scale, ay + dy / scale


def geometry(item, shapes):
    out = dict(item)
    if item["kind"] == "line":
        if item.get("start"):
            a, b = (shapes[item[side]] for side in ("start", "end"))
            pos = (*_port(a, b), *_port(b, a))
        else:
            x, y = item["x"], item["y"]
            pos = (x, y, x + item["w"], y + item["h"])
        out["points"] = [round(v, 2) for v in pos]
    return out


# A technical reference, sector list or dimension must stay legible in a
# narrow column. This is opt-in to preserve existing published renderings.
_WORD = re.compile(
    r"(?:[A-Za-z0-9]+(?:[./_×+*:-][A-Za-z0-9]+)*(?: ?(?:mm|km|kW|MHz|GHz|RRU|AAU|m|W|台|站|组|根|条|行|个|年|米))?|.)[，。、；：）！？%]*"
)


def _technical_lines(part, width, capacity):
    tokens = _WORD.findall(part)
    units = [sum(map(width, word)) for word in tokens]
    if any(size > capacity for size in units):
        return None
    result = []
    total = sum(units)
    left = 0
    while left < len(tokens):
        if total <= capacity:
            result.append("".join(tokens[left:]))
            break
        taken, end = 0, left
        best = None
        while end < len(tokens) and taken + units[end] <= capacity:
            taken += units[end]
            end += 1
            if total - taken <= capacity:
                # Prefer a balanced final pair of lines with a natural clause break.
                bonus = 3 if tokens[end - 1][-1] in "，、。；" else 0
                penalty = abs(taken - total * 0.53) - bonus
                if best is None or penalty < best[0]:
                    best = penalty, taken, end
        if best is not None:
            _, taken, end = best
        if end == left:
            return None
        result.append("".join(tokens[left:end]))
        total -= taken
        left = end
    return result or [""]


def wrap(value, v):
    if not value:
        return [], v["size"], False
    padding = 10 if v["kind"] != "text" else 0
    usable = max(1, v["w"] - padding * 2)

    def width(c):
        if unicodedata.east_asian_width(c) in ("W", "F"):
            return 1.03
        return 0.36 if c in " .il1" else (0.76 if c.isupper() or c in "mw@" else 0.60)

    lower = min(13, v["size"])
    for size in range(v["size"], lower - 1, -1):
        lines = []
        for part in value.split("\n"):
            if v.get("keepWords"):
                wrapped = _technical_lines(part, width, usable / size)
                if wrapped is not None:
                    lines.extend(wrapped)
                    continue
                if size > lower:
                    # Try a smaller font before falling back to the character split.
                    lines = None
                    break
            row, units = "", 0
            for c in part:
                if (units + width(c)) * size > usable and row:
                    lines.append(row)
                    row, units = "", 0
                row += c
                units += width(c)
            lines.append(row)
        if lines is not None and len(lines) * size * 1.27 <= v["h"] - min(padding, 4):
            return lines, size, False
    return lines, size, True


def validate_item(row, fact_map):
    require(row["kind"] in ("text", "box", "ellipse", "line"), "不支持该形状")
    for prop in ("x", "y", "w", "h", "size"):
        v = row[prop]
        require(type(v) in (int, float) and math.isfinite(v), "位置或字号无效")
    require(type(row["size"]) is int and 10 <= row["size"] <= 90, "字号需要在 10 至 90 之间")
    require(row["align"] in ("left", "center", "right"), "对齐方式无效")
    require(type(row["bold"]) is bool, "字重无效")
    for prop in ("color", "fill", "stroke"):
        require(
            isinstance(row[prop], str)
            and (COLOR.fullmatch(row[prop]) or (not row[prop] and prop != "color")),
            "颜色需要使用六位色号",
        )
    require(
        (row["kind"] == "line" or min(row["w"], row["h"]) >= 1)
        and 0 <= row["x"] <= W
        and 0 <= row["y"] <= H
        and 0 <= row["x"] + row["w"] <= W + 0.01
        and 0 <= row["y"] + row["h"] <= H + 0.01,
        "请把整个图形放在画布内",
    )
    require(isinstance(row.get("deps"), list) and len(row["deps"]) <= 100, "要素绑定无效")
    short(row["label"], 160)
    short(row["text"], 3200, empty=True)
    require(all(isinstance(k, str) and k in fact_map for k in row["deps"]), "所选依据不存在")
    require(all(k in fact_map for k in shape_keys(row)), "请使用已有字段绑定")
    remain = TOKEN.sub("", row["text"])
    require("{{" not in remain and "}}" not in remain, "请用双大括号绑定字段代号")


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

        require(page_type in {"slide", *(k for k, _, _ in ui_for(s).diagrams)}, "未知画布类型")
        p = page(uid("page"), short(data.get("title"), 100), page_type)
        add(p, "head", "标题", p["title"], 64, 54, 1150, 83, size=41, bold=True, origin=origin)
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
            s["pages"].insert(i + 1, {**deepcopy(p), "id": uid("page"), "title": p["title"] + " 副本"})
        else:
            dest = data.get("index")
            require(type(dest) is int and 0 <= dest < len(s["pages"]), "页序无效")
            s["pages"].insert(dest, s["pages"].pop(i))
        return {"removePage": "移除", "copyPage": "复制", "movePage": "调整顺序"}[op] + p["title"][:120]
    require(len(p["items"]) < 160 or op not in ("add", "connect"), "本页要素过多")
    if op == "connect":
        a, b = data.get("start"), data.get("end")
        require(a != b and all(get_shape(p, k)["kind"] != "line" for k in (a, b)), "请选择两个不同节点")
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
        p["items"] = [v for v in p["items"] if key not in (v["id"], v.get("start"), v.get("end"))]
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
        op in ("add", "edit") and type(props) is dict and props and not set(props) - allowed,
        "请核对编辑字段",
    )
    if row["kind"] == "line":
        require(not set(props) - {"label", "stroke", "deps"}, "连线端点会随设备位置更新")
    before = deepcopy(row)
    row.update(props)
    validate_item(row, facts(s))
    keys = {k for k in props if row.get(k) != before.get(k)}
    if "text" in keys:
        for flag in ("excerpt", "ifMissing", "compactMissing"):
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


def _ppt_color(value):
    from pptx.dml.color import RGBColor

    return RGBColor.from_string(value.lstrip("#").upper())


def _stable_package(raw):
    """Office ZIP timestamps should not change the digest of an identical export."""
    result = BytesIO()
    with ZipFile(BytesIO(raw)) as z, ZipFile(result, "w", compression=ZIP_DEFLATED) as dst:
        for name in sorted(z.namelist()):
            dst.writestr(ZipInfo(name, (2000, 1, 1, 0, 0, 0)), z.read(name), compress_type=ZIP_DEFLATED)
    return result.getvalue()


def powerpoint(s, rendered=None):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Pt

    from .design import output_font
    from .tasks import material

    material.check(s)
    ea_font = output_font()
    r = rendered or resolve(s)
    require(r["pages"], "请先生成一份方案")
    prs = Presentation()

    def scale(px):
        return Pt(px * 0.75)

    prs.slide_width, prs.slide_height = scale(W), scale(H)
    prs.core_properties.title = s["name"]
    prs.core_properties.author = "Ko-wiki"
    prs.core_properties.subject = f"{s['id']} / r{s['rev']}"
    prs.core_properties.keywords = "ko-lineage/1"
    rcp = None
    if s.get("presentation"):
        from .publication import receipt

        rcp = receipt(s, r["facts"])
    for spec in r["pages"]:
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        bg = slide.background.fill
        bg.solid()
        bg.fore_color.rgb = _ppt_color(spec["bg"])
        shapes, edges, notes = (
            {},
            [],
            [
                s["name"] + "  ·  " + spec["title"],
                f"项目 {s['id']}   修订 {s['rev']}   每一项可按要素代号核对血缘。",
            ],
        )
        if rcp:
            notes.append(
                f"交付定义 {rcp['id']}@{rcp['version']}    {rcp['name']}    {spec.get('template', '自定义页')}"
            )
            if rcp["style"].get("sourceFont"):
                notes.append(f"参考字体 {rcp['style']['sourceFont']}    导出字体 {rcp['style']['font']}")
            notes.append(f"业务结果 {rcp['factsHash']}    主题 {rcp['style']['name']}")
        for item in spec["items"]:
            kind = item["kind"]
            if kind == "line":
                obj = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(scale, item["points"]))
                if item.get("start"):
                    edges.append((obj, item))
                if item.get("arrow"):
                    end = OxmlElement("a:tailEnd")
                    end.set("type", "triangle")
                    obj.line._get_or_add_ln().append(end)
            else:
                geo = [scale(item[k]) for k in ("x", "y", "w", "h")]
                if kind == "text":
                    obj = slide.shapes.add_textbox(*geo)
                else:
                    shape = MSO_SHAPE.OVAL if kind == "ellipse" else MSO_SHAPE.RECTANGLE
                    obj = slide.shapes.add_shape(shape, *geo)
                    obj.shadow.inherit = False
                if item["fill"]:
                    obj.fill.solid()
                    obj.fill.fore_color.rgb = _ppt_color(item["fill"])
                else:
                    obj.fill.background()
                tf = obj.text_frame
                tf.clear()
                tf.word_wrap = False
                tf.auto_size = None
                tf.vertical_anchor = MSO_ANCHOR.MIDDLE
                tf.margin_top = tf.margin_bottom = 0
                tf.margin_left = tf.margin_right = scale(0 if kind == "text" else 10)
                for i, line in enumerate(item["lines"]):
                    par = tf.add_paragraph() if i else tf.paragraphs[0]
                    par.alignment = {
                        "left": PP_ALIGN.LEFT,
                        "center": PP_ALIGN.CENTER,
                        "right": PP_ALIGN.RIGHT,
                    }[item["align"]]
                    par.space_before = par.space_after = Pt(0)
                    par.line_spacing = scale(item["fit"] * 1.25)
                    run = par.add_run()
                    run.text = line
                    run.font.size = (
                        Pt(round(item["fit"] * 1.5) / 2) if s.get("presentation") else scale(item["fit"])
                    )
                    run.font.color.rgb = _ppt_color(item["color"])
                    run.font.bold = item["bold"]
                    run.font.name = "Arial"
                    east = OxmlElement("a:ea")
                    selected = rcp["style"].get("font") if rcp else None
                    east.set("typeface", selected or item.get("font") or ea_font)
                    run._r.get_or_add_rPr().set("lang", "zh-CN")
                    run._r.get_or_add_rPr().append(east)
            obj.shadow.inherit = False
            if item["stroke"]:
                obj.line.color.rgb = _ppt_color(item["stroke"])
                obj.line.width = scale(item.get("weight", 3))
            else:
                obj.line.fill.background()
            shapes[item["id"]] = obj
            token = item["token"]
            tr = r["trace"][token]
            obj.name = "kw:" + token
            refs = list(
                dict.fromkeys(
                    f"{e.get('name', e.get('ref', ''))} {e.get('location', '')}"
                    for k in tr["path"]
                    for e in r["facts"][k].get("evidence", [])
                    if e.get("ref")
                )
            )
            logic = [r["facts"][k].get("logic", "") for k in tr["direct"]]
            source = "、".join(refs[:12]) or tr["origin"].get("reason", "版式模板")
            desc = " · ".join([item["label"], tr["status"], source, *logic])
            obj._element.xpath(".//p:cNvPr")[0].set("descr", desc[:850])
            notes.append(f"{token}  {desc[:500]}")
        for obj, edge in edges:
            # Preserve precise connector geometry and bind it to native PowerPoint shape IDs.
            parent = obj._element.xpath(".//p:cNvCxnSpPr")[0]
            for tag, end, x, y in (
                ("stCxn", "start", *edge["points"][:2]),
                ("endCxn", "end", *edge["points"][2:]),
            ):
                other = shapes[edge[end]]
                xy = [
                    (other.left + other.width / 2, other.top),
                    (other.left, other.top + other.height / 2),
                    (other.left + other.width / 2, other.top + other.height),
                    (other.left + other.width, other.top + other.height / 2),
                ]
                idx = min(range(4), key=lambda i: math.hypot(xy[i][0] - scale(x), xy[i][1] - scale(y)))
                cn = OxmlElement("a:" + tag)
                cn.set("id", str(other.shape_id))
                cn.set("idx", str(idx * (2 if get_shape(spec, edge[end])["kind"] == "ellipse" else 1)))
                parent.append(cn)
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)
    raw = BytesIO()
    prs.save(raw)
    result = _stable_package(raw.getvalue())
    material.verify_export(s, result)
    return result


def package(s):
    from ..registry import digest
    from .reading import trace

    r = resolve(s)
    ppt = powerpoint(s, r)
    result = BytesIO()
    with ZipFile(result, "w", ZIP_DEFLATED) as z:
        z.writestr("delivery.pptx", ppt)
        z.writestr("lineage.json", encode({**lineage(s, r), "pptx_sha256": digest(ppt)}))
        z.writestr("evidence.csv", evidence_csv(r))
        z.writestr("lineage.html", trace(s, r))
    return result.getvalue()


def evidence_csv(rendered):
    import csv
    from io import StringIO

    stream = StringIO()
    w = csv.writer(stream)
    w.writerow(["页码", "要素代号", "要素名称", "值", "状态", "处理过程", "来源", "修改说明"])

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
