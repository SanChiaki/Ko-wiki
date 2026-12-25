"""A labelled geometry view for simple native PPT connectors. Never claim it is the original slide."""

from __future__ import annotations

import math

from PIL import Image, ImageDraw, ImageFont

from ...ontology import require
from ...source_documents import A, P, _slides, _words, _xml


def _color(sp, path, default):
    clr = sp.find(path)
    raw = clr.get("val", "") if clr is not None else ""
    return "#" + raw if len(raw) == 6 and all(x in "0123456789abcdefABCDEF" for x in raw) else default


def _geometry(node, rect):
    pose = node.find(f"./{P}spPr/{A}xfrm")
    if pose is None:
        pose = node.find(f"./{P}grpSpPr/{A}xfrm")
    require(pose is not None and int(pose.get("rot", "0")) % 21600000 == 0, "复杂旋转或母版布局需原页复核")
    off, size = pose.find(A + "off"), pose.find(A + "ext")
    require(off is not None and size is not None, "缺少图元位置")
    ox, oy, sx, sy = rect
    x, y = ox + sx * int(off.get("x")), oy + sy * int(off.get("y"))
    u, v = x + sx * int(size.get("cx")), y + sy * int(size.get("cy"))
    require(all(-100000 < n < 100000 for n in (x, y, u, v)), "图元坐标越界")
    if pose.get("flipH") in ("1", "true"):
        x, u = u, x
    if pose.get("flipV") in ("1", "true"):
        y, v = v, y
    return pose, (x, y, u, v)


def _shapes(tree, rect):
    for node in tree:
        if node.tag not in (P + "sp", P + "grpSp", P + "cxnSp", P + "pic"):
            continue
        info = node.find("./*/" + P + "cNvPr")
        if info is None or info.get("hidden") in ("true", "1"):
            continue
        if node.tag == P + "sp" and node.find(f"./{P}spPr/{A}xfrm") is None:
            continue
        pose, bounds = _geometry(node, rect)
        if node.tag == P + "grpSp":
            x, y, u, v = bounds
            off, size = pose.find(A + "chOff"), pose.find(A + "chExt")
            require(off is not None and size is not None, "缺少分组位置")
            sx, sy = (u - x) / max(1, int(size.get("cx"))), (v - y) / max(1, int(size.get("cy")))
            yield from _shapes(node, (x - sx * int(off.get("x")), y - sy * int(off.get("y")), sx, sy))
        else:
            yield node, bounds, info.get("id")


def _arrow(draw, start, end, color):
    angle = math.atan2(end[1] - start[1], end[0] - start[0])
    draw.polygon(
        [
            end,
            *[(end[0] - 18 * math.cos(angle + a), end[1] - 18 * math.sin(angle + a)) for a in (-0.43, 0.43)],
        ],
        fill=color,
    )


def diagram(z, page):
    size = _xml(z, "ppt/presentation.xml").find(P + "sldSz")
    require(size is not None, "缺少原页尺寸")
    w, h = int(size.get("cx")), int(size.get("cy"))
    require(w > 0 and h > 0 and 0.1 < w / h < 10, "原页尺寸无效")
    scale = 1600 / max(w, h)
    im = Image.new("RGB", (round(w * scale), round(h * scale)), "white")
    draw = ImageDraw.Draw(im)
    tree = next(t for i, t in enumerate(_slides(z), 1) if i == page)
    legend = {}
    for node, (x, y, u, v), key in _shapes(tree, (0, 0, scale, scale)):
        require(key not in legend and len(legend) < 220, "图元过密或编号重复，需原页复核")
        style = node.find(P + "spPr")
        line = _color(style, f"{A}ln/{A}solidFill/{A}srgbClr", "#334155")
        if node.tag == P + "cxnSp":
            geom = style.find(A + "prstGeom")
            require(
                geom is not None and geom.get("prst") in ("line", "straightConnector1"),
                "折线或曲线需原页复核",
            )
            draw.line([(x, y), (u, v)], fill=line, width=4)
            for end, start, tip in (("headEnd", (u, v), (x, y)), ("tailEnd", (x, y), (u, v))):
                marker = style.find(f"{A}ln/{A}{end}")
                if marker is not None and marker.get("type") in ("triangle", "arrow", "stealth"):
                    _arrow(draw, start, tip, line)
            ends = [node.find(".//" + A + k) for k in ("stCxn", "endCxn")]
            legend[key] = {"ends": [v.get("id") if v is not None else None for v in ends]}
            continue
        label = "S" + key
        legend[key] = _words(node)[:120] or ("[图片位置]" if node.tag == P + "pic" else "[无文字]")
        fill = _color(style, f"{A}solidFill/{A}srgbClr", "#e6edf6")
        draw.rectangle((min(x, u), min(y, v), max(x, u), max(y, v)), fill=fill, outline=line, width=2)
        draw.text(
            ((x + u) / 2, (y + v) / 2),
            label,
            font=ImageFont.load_default(size=22),
            fill="#162436",
            anchor="mm",
            stroke_width=2,
            stroke_fill="white",
        )
    im.info["legend"] = legend
    return im
