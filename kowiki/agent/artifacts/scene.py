"""Single editable geometry, evidence trace and Office serializer for all hosts."""

from __future__ import annotations

import math
import re
import unicodedata
from io import BytesIO
from shutil import copyfileobj
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ...ontology import require
from . import native


def short(value, size=600, *, empty=False):
    require(
        isinstance(value, str)
        and (empty or bool(value.strip()))
        and len(value) <= size,
        f"请填写不超过 {size} 字的内容",
    )
    require(
        not any(ord(c) < 32 and c not in "\t\n\r" for c in value), "内容含无效控制字符"
    )
    return value.strip()


TOKEN = re.compile(r"\{\{([a-z][a-zA-Z0-9_-]{0,80})\}\}")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def display(v):
    if v is None or v == "":
        return "待核"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def ancestors(fact_map, keys):
    """Stable, parent-first traversal with cycle detection, including shared ancestors once."""
    visiting, seen, ordered = set(), set(), []

    def walk(k):
        require(k in fact_map, f"资料字段 {k} 不存在")
        require(k not in visiting, "发现循环血缘")
        if k in seen:
            return
        visiting.add(k)
        for src in fact_map[k].get("parents", []):
            walk(src)
        visiting.remove(k)
        seen.add(k)
        ordered.append(k)

    for key in keys:
        walk(key)
    return ordered


def evaluate_template(template, f):
    def repl(m):
        k = m[1]
        require(k in f, f"未绑定字段 {k}")
        return display(f[k].get("value"))

    return TOKEN.sub(repl, template)


def shape_keys(item):
    return list(
        dict.fromkeys(TOKEN.findall(item.get("text", "")) + item.get("deps", []))
    )


def get_page(s, key):
    page = next((p for p in s["pages"] if p["id"] == key), None)
    require(page is not None, "找不到该页")
    return page


def get_shape(page, key):
    item = next((item for item in page["items"] if item["id"] == key), None)
    require(item is not None, "找不到该要素")
    return item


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


def _technical_lines(part, width, capacity, *, mixed=False, split=False):
    tokens = _WORD.findall(part)
    # Office applications may add spacing at CJK/Latin boundaries. Native
    # cells can silently rewrap these runs even when a line break is supplied.
    if mixed and split:
        # Prefer a break between a designation and its quantity to breaking
        # the designation. A trailing hyphen can turn into a discretionary one.
        for boundary in (r"(?=[×+])|(?<=[/:])(?=[a-zA-Z0-9])", r"(?=[_-][a-zA-Z0-9])"):
            tokens = [
                piece
                for word in tokens
                for piece in (
                    re.split(boundary, word)
                    if sum(map(width, word)) > capacity
                    else [word]
                )
                if piece
            ]
    units = []
    prev = None
    for word in tokens:
        length = sum(map(width, word))
        if mixed:
            for char in word:
                # East Asian list separators also get space on each side of Latin acronyms.
                script = char.isascii() if char.isalnum() or char in "=+#、" else None
                if prev is not None and script is not None and prev != script:
                    length += 0.24
                prev = script
        units.append(length)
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
                # In a narrow label, prefer to move the entire parenthetical unit
                # to the next line instead of splitting the last word of the label.
                if mixed and end < len(tokens) and tokens[end] == "（" and tokens[-1].endswith("）"):
                    bonus = max(bonus, 2)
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
    if v.get("reflow"):
        value = " ".join(value.splitlines())
    padding = v.get("textPadding", 10) if v["kind"] != "text" else 0
    usable = max(1, v["w"] - padding * 2)
    mixed = v.get("scriptSpacing", False)

    def width(c):
        if unicodedata.east_asian_width(c) in ("W", "F"):
            return 1.03
        if (
            mixed
            and unicodedata.east_asian_width(c) == "A"
            and unicodedata.category(c) == "Sm"
        ):
            return 1.0
        if mixed and c == "1":
            return 0.60
        return 0.36 if c in " .il1" else (0.76 if c.isupper() or c in "mw@" else 0.60)

    lower = min(v.get("minSize", 13), v["size"])
    # Try the requested font first, retaining fractional sizes. Always try
    # the exact lower bound before reporting overflow.
    for step in range(math.ceil(v["size"] - lower) + 1):
        size = max(lower, v["size"] - step)
        lines = []
        for part in value.split("\n"):
            if v.get("keepWords"):
                wrapped = _technical_lines(
                    part, width, usable / size, mixed=mixed, split=size == lower
                )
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
    require(10 <= row["size"] <= 90, "字号需要在 10 至 90 之间")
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
    require(
        isinstance(row.get("deps"), list) and len(row["deps"]) <= 100, "要素绑定无效"
    )
    short(row["label"], 160)
    text = short(row["text"], 3200, empty=True)
    if row.get("decoration") and not text:
        require(
            native.is_background(row) and (row["fill"] or row["stroke"]),
            "装饰背景需有填色或描边，绑定数据时请同时填写文字",
        )
    require(
        all(isinstance(k, str) and k in fact_map for k in row["deps"]), "所选依据不存在"
    )
    missing = [k for k in shape_keys(row) if k not in fact_map]
    require(not missing, "未绑定字段 " + "、".join(missing[:3]) + "，请使用已有记录")
    remain = TOKEN.sub("", row["text"])
    require("{{" not in remain and "}}" not in remain, "请用双大括号绑定字段代号")


def _modified(origin, endpoints):
    return (origin.get("type") in ("manual", "model") and not origin.get("reviewed")) or any(
        end.get("type") in ("manual", "model") for end in endpoints
    )


def edit_reasons(view):
    """Explain the existing 'edited' flag without rewriting historical traces or receipts."""
    trace = view["trace"]
    reasons = {}
    for token, tr in trace.items():
        if tr["status"] != "edited":
            continue
        origin = tr.get("origin") or {}
        ends = [trace.get(key, {}).get("origin") or {} for key in tr.get("endpoints", [])]
        if _modified(origin, ends):
            reasons[token] = "modified"
        elif (origin.get("type") and "endpoints" in tr and all(e.get("type") for e in ends)
              and any(view["facts"].get(k, {}).get("verified") is False for k in tr.get("path", []))):
            reasons[token] = "unverified"
    return reasons


def resolve(s, f):
    """Produce the single display model used by the browser, native PPTX and trace export."""
    slides, trace = [], {}
    for n, p in enumerate(s["pages"], 1):
        slide = {**p, "number": n, "items": []}
        shapes = {item["id"]: item for item in p["items"]}
        require(len(shapes) == len(p["items"]), "同页要素 ID 重复")
        for item in p["items"]:
            token = p["id"] + "/" + item["id"]
            direct = shape_keys(item)
            endpoints = []
            if "start" in item:
                for key in (item["start"], item["end"]):
                    require(
                        key in shapes
                        and shapes[key]["kind"] != "line"
                        and not native.is_background(shapes[key]),
                        f"连线 {token} 端点不存在或为装饰背景，检查 {key}",
                    )
                    direct += shape_keys(shapes[key])
                    endpoints.append(p["id"] + "/" + key)
            direct = list(dict.fromkeys(direct))
            path = ancestors(f, direct)
            pending = [k for k in path if f[k].get("pending")]
            if item.get("autoPage") and not item.get("origin"):
                item = {**item, "text": str(n).zfill(2)}
            expression = item.get("text", "")
            if pending and item.get("ifMissing"):
                expression = item["ifMissing"]
                require(
                    set(TOKEN.findall(expression)) <= set(direct),
                    "待核说明引用了未声明的字段",
                )
            if pending and item.get("compactMissing"):
                for k in pending:
                    if f[k].get("value") is not None:
                        continue
                    placeholder = "{{" + k + "}}"
                    unit = f[k].get("unit")
                    if unit:
                        expression = expression.replace(
                            placeholder + " " + unit, placeholder
                        )
                    if unit == "m":
                        expression = expression.replace(
                            placeholder + " 米", placeholder
                        )
            value = evaluate_template(expression, f)
            # Follow only explicit bindings. Re-exporting an older, already reviewed
            # artifact must not change its outline or PowerPoint notes.
            if p.get("titleSource") == item["id"]:
                slide["title"] = value
            if item.get("excerpt"):
                value = value[slice(*item["excerpt"])]
            v = geometry(item, shapes)
            # A human editor can turn a former backdrop into a text box.
            # Re-check its current contents without mutating the saved revision.
            if v.get("decoration") and not native.is_background(v):
                v.pop("decoration")
            lines, fit, overflow = wrap(value, v)
            origin = item.get(
                "origin",
                {"type": "template", "ref": p.get("template", s["kind"] + "@1")},
            )
            changed = _modified(origin, (
                shapes[k].get("origin", {}) for k in (item["start"], item["end"])
            ) if endpoints else ())
            status = (
                "pending"
                if pending
                else (
                    "edited"
                    if changed or any(not f[k].get("verified", False) for k in path)
                    else "linked"
                    if direct
                    else "template"
                )
            )
            if not direct and item.get("semantic") and not changed:
                status = "unbound"
            tr = {
                "id": token,
                "page": n,
                "pageId": p["id"],
                "label": item["label"],
                "value": value,
                "status": status,
                "direct": direct,
                "path": path,
                "origin": origin,
                "endpoints": endpoints,
                "excerpt": item.get("excerpt"),
                "expression": expression,
                "object": item.get("object"),
                "geometryChange": item.get("geometryChange"),
                "scope": list(
                    dict.fromkeys(str(f[k].get("scope", "")) for k in direct)
                ),
            }
            if s.get("presentation"):
                tr["delivery"] = {
                    "variant": s["presentation"]["variant"],
                    "section": p["id"],
                    "template": p.get("template"),
                }
            trace[token] = tr
            slide["items"].append(
                {
                    **v,
                    "token": token,
                    "value": value,
                    "lines": lines,
                    "fit": fit,
                    "overflow": overflow,
                    "status": status,
                }
            )
        # Keep the same stacking order for the editable page, thumbnails and
        # Office output even when the model declared a backdrop last.
        slide["items"].sort(key=lambda row: not row.get("decoration"))
        slides.append(slide)
    return {"pages": slides, "facts": f, "trace": trace}


def _ppt_color(value):
    from pptx.dml.color import RGBColor

    return RGBColor.from_string(value.lstrip("#").upper())


def _stable_package(raw):
    """Office ZIP timestamps should not change the digest of an identical export."""
    result = BytesIO()
    with (
        ZipFile(BytesIO(raw)) as z,
        ZipFile(result, "w", compression=ZIP_DEFLATED) as dst,
    ):
        for name in sorted(z.namelist()):
            info = ZipInfo(name, (2000, 1, 1, 0, 0, 0))
            info.compress_type = ZIP_DEFLATED
            with z.open(name) as src, dst.open(info, "w") as out:
                copyfileobj(src, out)
    return result.getvalue()


def powerpoint(s, rendered, *, rcp=None):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Pt

    from .design import output_font

    ea_font = output_font()
    r = rendered
    require(r["pages"], "请先生成一份方案")
    prs = Presentation()

    def scale(px):
        return Pt(px * 0.75)

    prs.slide_width, prs.slide_height = scale(W), scale(H)
    prs.core_properties.title = s["name"]
    prs.core_properties.author = "Ko-wiki"
    prs.core_properties.subject = f"{s['id']} / r{s['rev']}"
    prs.core_properties.keywords = "ko-lineage/1"

    def write_text(tf, item, *, cell=False):
        tf.clear()
        tf.word_wrap = False
        tf.auto_size = None
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        if not cell:
            tf.margin_top = tf.margin_bottom = 0
            tf.margin_left = tf.margin_right = scale(
                0 if item["kind"] == "text" else item.get("textPadding", 10)
            )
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
            # Use the same half-point grid in editable tables, free layouts and templates.
            run.font.size = Pt(round(item["fit"] * 1.5) / 2)
            run.font.color.rgb = _ppt_color(item["color"])
            run.font.bold = item["bold"]
            run.font.name = "Arial"
            east = OxmlElement("a:ea")
            selected = rcp["style"].get("font") if rcp else None
            east.set("typeface", selected or item.get("font") or ea_font)
            run._r.get_or_add_rPr().set("lang", "zh-CN")
            run._r.get_or_add_rPr().append(east)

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
                notes.append(
                    f"参考字体 {rcp['style']['sourceFont']}    导出字体 {rcp['style']['font']}"
                )
            notes.append(f"业务结果 {rcp['factsHash']}    主题 {rcp['style']['name']}")
        cells = None
        for item in spec["items"]:
            kind = item["kind"]
            # Native tables are added as complete shapes. Insert them only
            # after the decorative layer, so no opaque panel can cover a cell.
            if cells is None and not item.get("decoration"):
                cells = native.tables(slide, spec, scale, _ppt_color, write_text)
            grouped = cells is not None and item["id"] in cells
            if grouped:
                obj = None
            elif "chart" in item:
                geo = [scale(item[k]) for k in ("x", "y", "w", "h")]
                obj = native.chart(
                    slide, item, geo, _ppt_color, item.get("font") or ea_font
                )
            elif kind == "line":
                obj = slide.shapes.add_connector(
                    MSO_CONNECTOR.STRAIGHT, *map(scale, item["points"])
                )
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
                write_text(obj.text_frame, item)
            if not grouped:
                shapes[item["id"]] = obj
                obj.name = "kw:" + item["token"]
                if "chart" not in item:
                    obj.shadow.inherit = False
                    if spec.get("layout"):
                        # Impress can still apply the master effect when effectLst is empty.
                        for effect in obj._element.xpath("./p:style/a:effectRef"):
                            effect.set("idx", "0")
                    if item["stroke"]:
                        obj.line.color.rgb = _ppt_color(item["stroke"])
                        obj.line.width = scale(item.get("weight", 3))
                    else:
                        obj.line.fill.background()
            token = item["token"]
            tr = r["trace"][token]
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
            if not grouped:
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
                idx = min(
                    range(4),
                    key=lambda i: math.hypot(xy[i][0] - scale(x), xy[i][1] - scale(y)),
                )
                cn = OxmlElement("a:" + tag)
                cn.set("id", str(other.shape_id))
                cn.set(
                    "idx",
                    str(
                        idx
                        * (2 if get_shape(spec, edge[end])["kind"] == "ellipse" else 1)
                    ),
                )
                parent.append(cn)
        slide.notes_slide.notes_text_frame.text = "\n".join(notes)
    raw = BytesIO()
    prs.save(raw)
    result = _stable_package(raw.getvalue())
    return result
