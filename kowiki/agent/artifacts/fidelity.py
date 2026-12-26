"""Evaluate saved PowerPoint packages, not a screenshot of the authoring UI.

The visual term is a structural proxy. We never invoke a slide renderer on an upload.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache
from io import BytesIO

from ...ontology import require
from ...registry import digest
from .native import cell_token, chart_text


def norm(v):
    return "".join(unicodedata.normalize("NFKC", str(v)).casefold().split())


def _position(shape, transform, size):
    sx, sy, ox, oy = transform
    x, y = (shape.left or 0) * sx + ox, (shape.top or 0) * sy + oy
    w, h = (shape.width or 0) * sx, (shape.height or 0) * sy
    return [round(z / n, 5) for z, n in zip((x, y, w, h), size * 2)]


def _group(shape, parent):
    tf = shape._element.xpath("./p:grpSpPr/a:xfrm")
    if not tf:
        return parent

    def xy(node, x="x", y="y"):
        found = tf[0].xpath("./a:" + node)
        return tuple(int(found[0].get(k, 0)) for k in (x, y)) if found else (0, 0)

    x, y = xy("off")
    a, b = xy("chOff")
    w, h = xy("ext", "cx", "cy")
    cw, ch = xy("chExt", "cx", "cy")
    sx, sy, ox, oy = parent
    fx, fy = w / (cw or w or 1), h / (ch or h or 1)
    return sx * fx, sy * fy, ox + sx * (x - a * fx), oy + sy * (y - b * fy)


def _color(shape):
    for path in (
        "./p:spPr/a:solidFill/*",
        "./p:spPr/a:ln/a:solidFill/*",
        ".//a:rPr/a:solidFill/*",
    ):
        items = shape._element.xpath(path)
        if items:
            return items[0].get("val", "")
    return ""


def _typography(shape):
    """Keep explicit typesetting separate from the features used for page matching."""
    xml = shape._element
    sizes = [int(v) / 100 for v in xml.xpath(".//a:rPr/@sz")
             if re.fullmatch(r"[0-9]{1,6}", v) and int(v)]
    # Theme, gradient, inherited and translucent colours need the rendered image.
    bg = xml.xpath("./p:spPr/a:solidFill/a:srgbClr[not(*)]/@val")
    inks = xml.xpath(".//a:rPr/a:solidFill/a:srgbClr[not(*)]/@val") if bg else []
    result = {"minFontPt": min(sizes)} if sizes else {}
    if inks and re.fullmatch(r"[0-9a-fA-F]{6}", bg[0]):
        result["backgroundRGB"] = "#" + bg[0]
        result["textRGB"] = sorted({"#" + c for c in inks if re.fullmatch(r"[0-9a-fA-F]{6}", c)})
    return result


@lru_cache(maxsize=4)
def extract(data):
    from pptx import Presentation
    from pptx.enum.shapes import MSO_SHAPE_TYPE
    from pptx.oxml.ns import qn

    try:
        deck = Presentation(BytesIO(data))
    except Exception as e:
        raise ValueError("无法读取演示文稿，请检查 PPTX 文件") from e
    size = (deck.slide_width, deck.slide_height)
    require(
        all(n and n > 0 for n in size) and 0 < len(deck.slides) <= 220,
        "只支持 1 到 220 页的 PPTX",
    )
    total_chars = 0

    def parse_slide(number, slide):
        items, ends, by_id = [], {}, {}

        def visit(shapes, transform, depth):
            nonlocal total_chars
            require(depth <= 16, "形状组合层次过深")
            for shape in shapes:
                if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
                    visit(shape.shapes, _group(shape, transform), depth + 1)
                    continue
                name = shape.name or ""
                key = (
                    name[3:]
                    if name.startswith("kw:")
                    else f"p{number}/{shape.shape_id}"
                )
                title = shape.text if shape.has_text_frame else ""
                kind, graphic = "shape", ""
                cells = []
                grid = {}
                if shape.has_table:
                    kind = "table"
                    table = shape.table
                    require(
                        len(table.rows) * len(table.columns) <= 50000,
                        "原生表格过大，请按页拆分",
                    )
                    # Keep the real grid tracks for per-cell readback against rendered pages.
                    # Coordinates use the same outer group transform as the frame.
                    grid = {
                        "columnWidths": [
                            col.width * transform[0] / size[0] for col in table.columns
                        ],
                        "rowHeights": [
                            row.height * transform[1] / size[1] for row in table.rows
                        ],
                    }
                    for y, row in enumerate(table.rows, 1):
                        for x, cell in enumerate(row.cells, 1):
                            if cell.is_spanned:
                                continue
                            relative = (
                                cell_token(cell) if name.startswith("kw:") else ""
                            )
                            identifier = (
                                key.partition("/")[0] + "/" + relative
                                if re.fullmatch(
                                    r"[a-zA-Z][a-zA-Z0-9_-]{0,80}", relative
                                )
                                else f"{key}#R{y}C{x}"
                            )
                            cells.append(
                                {
                                    "id": identifier,
                                    "name": f"{name}#R{y}C{x}",
                                    "kind": "cell",
                                    "text": cell.text,
                                    **(
                                        {"span": [cell.span_width, cell.span_height]}
                                        if cell.is_merge_origin
                                        else {}
                                    ),
                                }
                            )
                    title = "\n".join(
                        " | ".join(c.text for c in row.cells) for row in table.rows
                    )
                elif shape.has_chart:
                    kind = "chart"
                    graph = shape.chart._element
                    title = "\n".join(x.text or "" for x in graph.xpath(".//a:t"))
                    if name.startswith("kw:") and graph.xpath(".//c:barChart"):
                        labels = graph.xpath(".//c:cat/c:strRef/c:strCache/c:pt/c:v")
                        values = graph.xpath(".//c:val/c:numRef/c:numCache/c:pt/c:v")
                        if labels and len(labels) == len(values):
                            title = chart_text(
                                {"label": a.text, "value": b.text}
                                for a, b in zip(labels, values)
                            )
                elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
                    kind = "picture"
                    blips = shape._element.xpath(".//a:blip")
                    rid = blips[0].get(qn("r:embed")) if blips else None
                    if rid:
                        graphic = digest(slide.part.related_part(rid).blob)[:20]
                elif shape.shape_type == MSO_SHAPE_TYPE.LINE:
                    kind = "line"
                    points = []
                    for tag in ("stCxn", "endCxn"):
                        nodes = shape._element.xpath(".//a:" + tag)
                        if nodes:
                            points.append(int(nodes[0].get("id")))
                    if len(points) == 2:
                        ends[key] = points
                elif shape.shape_type == MSO_SHAPE_TYPE.TEXT_BOX:
                    kind = "text"
                total_chars += len(title)
                require(
                    total_chars <= 2500000 and len(items) < 1400,
                    "文稿内容过多，请分段对照",
                )
                items.append(
                    {
                        "id": key,
                        "name": name,
                        "text": title,
                        "kind": kind,
                        "box": _position(shape, transform, size),
                        "color": _color(shape),
                        **(
                            {
                                "eastAsianFonts": sorted(
                                    {
                                        n.get("typeface", "")
                                        for n in shape._element.xpath(".//a:rPr/a:ea")
                                    }
                                )
                            }
                            if title and name.startswith("kw:")
                            else {}
                        ),
                        "graphic": graphic,
                        "cells": cells,
                        **(_typography(shape) if title else {}),
                        **grid,
                    }
                )
                by_id[shape.shape_id] = key

        visit(slide.shapes, (1, 1, 0, 0), 0)
        keys = Counter(
            it["id"].partition("/")[0] for it in items if it["name"].startswith("kw:")
        )
        for it in items:
            if it["id"] in ends:
                it["ends"] = [by_id.get(k, "") for k in ends[it["id"]]]
        title = next(
            (e["text"] for e in items if e["id"].endswith(("/head", "/headline"))), None
        )
        # XML order often begins with the page number or the distribution marking.
        # Prefer a native title placeholder, then a prominent line across the top.
        if (
            not title
            and slide.shapes.title is not None
            and slide.shapes.title.has_text_frame
        ):
            title = slide.shapes.title.text.strip()
        if not title:
            choices = [
                e
                for e in items
                if e["kind"] in ("text", "shape")
                and len(e["text"].strip()) >= 3
                and 0 <= e["box"][1] <= 0.28
                and e["box"][2] >= 0.17
            ]
            best = max(
                choices,
                key=lambda e: (
                    min(1, e["box"][2]) + min(0.16, e["box"][3]) - e["box"][1]
                ),
                default=None,
            )
            title = (
                best["text"]
                if best
                else next((e["text"] for e in items if e["text"].strip()), "未标标题")
            )
        return {
            "number": number,
            "id": keys.most_common(1)[0][0] if keys else str(number),
            "title": " ".join(title.split())[:96],
            "items": items,
        }

    return [parse_slide(number, slide) for number, slide in enumerate(deck.slides, 1)]


def _tokens(v):
    x = norm(v)
    if not x:
        return Counter()
    t = Counter(x[i : i + 2] for i in range(max(1, len(x) - 1)))
    for n in re.findall(r"\d+(?:\.\d+)?", x):
        t["#" + n] += 3
    return t


def _dice(a, b):
    if not a and not b:
        return 1.0
    return 2 * sum((a & b).values()) / (sum(a.values()) + sum(b.values()) or 1)


def _features(p):
    text, layout, media = Counter(), Counter(), Counter()
    for it in p["items"]:
        text.update(_tokens(it["text"]))
        kind = it["kind"]
        x, y, w, h = it["box"]
        for n in (3, 8):
            layout[
                (
                    kind,
                    n,
                    int((x + w / 2) * n),
                    int((y + h / 2) * n),
                    round(w * n),
                    round(h * n),
                )
            ] += 1
        media[(kind, it["color"], it["graphic"])] += 1
    return text, layout, media


STRUCTURE_WEIGHTS = (0.5, 0.3, 0.2)


def _pair(a, b):
    parts = [_dice(x, y) for x, y in zip(a, b)]
    # Do not grant half the points for two empty text channels.
    present = [bool(x or y) for x, y in zip(a, b)]
    weights = [w if ok else 0 for ok, w in zip(present, STRUCTURE_WEIGHTS)]
    score = sum(w * p for w, p in zip(weights, parts)) / (sum(weights) or 1)
    return score, [round(v * 100, 1) if ok else None for v, ok in zip(parts, present)]


def _assignment(weights):
    """Maximum-weight one-to-one slide allocation, including blank dummy pages."""
    n = len(weights)
    u, v, p, way = ([0] * (n + 1) for _ in range(4))
    for i in range(1, n + 1):
        p[0] = i
        j = 0
        best, used = [float("inf")] * (n + 1), [False] * (n + 1)
        while True:
            used[j] = True
            a = p[j]
            delta = float("inf")
            idx = 0
            for k in range(1, n + 1):
                if not used[k]:
                    cur = -weights[a - 1][k - 1] - u[a] - v[k]
                    if cur < best[k]:
                        best[k] = cur
                        way[k] = j
                    if best[k] < delta:
                        delta, idx = best[k], k
            for k in range(n + 1):
                if used[k]:
                    u[p[k]] += delta
                    v[k] -= delta
                else:
                    best[k] -= delta
            j = idx
            if p[j] == 0:
                break
        while j:
            before = way[j]
            p[j] = p[before]
            j = before
    return {p[j] - 1: j - 1 for j in range(1, n + 1)}


def _summary(page):
    if page is None:
        return None
    return {k: page[k] for k in ("title", "number", "id")} | {
        "count": len(page["items"]),
        "shapes": [
            [e["kind"], *e["box"], e["color"], e["text"][:55]]
            for e in page["items"][:180]
        ],
    }


# A soft correspondence is a way to target review. An assignment must be allowed to abstain.
MIN_STRUCTURE = 0.35
MIN_TEXT = 15.0


def _correspondences(reference, actual, pairs, alignment):
    n = max(len(reference), len(actual))
    weights = [[0.0] * n for _ in range(n)]
    anchors = set()
    left_ids = Counter(p["id"] for p in reference)
    right_ids = Counter(p["id"] for p in actual)
    for i, left in enumerate(reference):
        for j, right in enumerate(actual):
            name = left["id"]
            anchor = bool(
                name
                and name == right["id"]
                and not name.isdigit()
                and left_ids[name] == right_ids[name] == 1
            )
            if anchor:
                anchors.add((i, j))
            score, parts = pairs[i][j]
            if not anchor and (
                score < MIN_STRUCTURE or (parts[0] is not None and parts[0] < MIN_TEXT)
            ):
                continue
            weights[i][j] = score + (2 if anchor else 0) + 0.00001 / (1 + abs(i - j))
    best = _assignment(weights) if alignment == "content" else dict(enumerate(range(n)))
    used = set()
    for i in range(len(reference)):
        j = best[i]
        if j < len(actual) and (alignment == "index" or weights[i][j] > 0):
            used.add(j)
            yield (
                i,
                j,
                "index"
                if alignment == "index"
                else "anchor"
                if (i, j) in anchors
                else "content",
            )
        else:
            yield i, None, "unmatched"
    for j in range(len(actual)):
        if j not in used:
            yield None, j, "extra"


def _numbers(p):
    return Counter(
        re.findall(r"\d+(?:\.\d+)?", " ".join(e["text"] for e in p["items"]))
    )


def compare(reference, actual, alignment="content"):
    require(alignment in ("content", "index"), "请选择按内容或按页码比较")
    a, b = list(map(_features, reference)), list(map(_features, actual))
    pairs = [[_pair(x, y) for y in b] for x in a]
    rows = []
    for i, j, match in _correspondences(reference, actual, pairs, alignment):
        left = reference[i] if i is not None else None
        right = actual[j] if j is not None else None
        if left and right:
            score, parts = pairs[i][j]
            reasons = [
                f"{name}相似度 {parts[k]:g}%"
                for k, name in enumerate(("页面文字", "位置与尺寸", "类型、颜色与图像"))
                if parts[k] is not None and parts[k] < 100
            ]
            missing = list((_numbers(left) - _numbers(right)).elements())[:8]
            if missing:
                reasons.append("参考页中的部分数字未对应到 · " + "、".join(missing))
            if i != j:
                reasons.append(
                    "页序变化，已按稳定页标匹配"
                    if match == "anchor"
                    else "页序变化，已按内容匹配"
                )
        else:
            score, parts = 0, [None] * 3
            reasons = ["参照页未匹配到受测页" if left else "额外页面未匹配到参照页"]
            if left and alignment == "content" and pairs[i]:
                best = max(pairs[i], key=lambda v: v[0])
                reasons.append(
                    f"最高结构相似度 {best[0] * 100:.1f}%，未满足一对一匹配条件。可按页码复核。"
                )
        rows.append(
            {
                "gold": _summary(left),
                "actual": _summary(right),
                "score": round(score * 100, 1),
                "match": match,
                "factors": parts,
                "why": reasons,
            }
        )
    return rows
