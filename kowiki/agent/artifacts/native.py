"""Round-trip editable tables, charts and connector bindings through OOXML."""

from __future__ import annotations

from collections import Counter, defaultdict
from datetime import datetime
from io import BytesIO
from itertools import combinations

from lxml import etree

_CELL = "{urn:ko-wiki:lineage:1}cell"
_EXTENSION = "{190B510A-B67B-4B42-9CCD-1BED4E64552B}"


def cell_token(cell):
    """Studio cells carry a stable relative ID. Missing metadata uses ordinary RnCm indexing."""
    link = cell._tc.find(".//" + _CELL)
    return link.get("id", "") if link is not None else ""


def _cell_id(cell, item):
    from pptx.oxml.xmlchemy import OxmlElement

    extensions = OxmlElement("a:extLst")
    entry = OxmlElement("a:ext")
    entry.set("uri", _EXTENSION)
    etree.SubElement(entry, _CELL, id=item["id"])
    extensions.append(entry)
    cell._tc.append(extensions)


def _grids(spec):
    """Never undo a manual move/removal or collapse a connector endpoint into a table cell."""
    tables = defaultdict(list)
    ends = set()
    for item in spec["items"]:
        if "cell" in item:
            tables[item["cell"]["group"]].append(item)
        if "start" in item:
            ends.update((item["start"], item["end"]))
    for name, items in tables.items():
        rows, cols = items[0]["cell"]["size"]
        cells = {(it["cell"]["row"], it["cell"]["col"]): it for it in items}
        if (
            len(items) != rows * cols
            or cells.keys() != {(r, c) for r in range(rows) for c in range(cols)}
            or any(it["id"] in ends or it.get("geometryChange") for it in items)
        ):
            continue
        grid = [[cells[r, c] for c in range(cols)] for r in range(rows)]
        # The layout engine supplies touching rectangles. Don't coerce arbitrary SDK scenes.
        x, y = grid[0][0]["x"], grid[0][0]["y"]
        if all(
            abs(cell["x"] - x - sum(it["w"] for it in grid[0][:c])) < 0.01
            and abs(cell["y"] - y - sum(other[0]["h"] for other in grid[:r])) < 0.01
            and cell["w"] == grid[0][c]["w"]
            and cell["h"] == row[0]["h"]
            for r, row in enumerate(grid)
            for c, cell in enumerate(row)
        ):
            yield name, grid


def tables(slide, spec, scale, color, write_text):
    """A native, resizeable table with one Studio source token per editable cell."""
    from pptx.enum.text import MSO_ANCHOR
    from pptx.oxml.xmlchemy import OxmlElement

    rendered = set()
    for name, rows in _grids(spec):
        widths = [scale(i["w"]) for i in rows[0]]
        heights = [scale(row[0]["h"]) for row in rows]
        origin = rows[0][0]
        obj = slide.shapes.add_table(
            len(heights),
            len(widths),
            scale(origin["x"]),
            scale(origin["y"]),
            sum(widths),
            sum(heights),
        )
        obj.name = f"kw:{spec['id']}/{name}"
        table = obj.table
        table.first_row = table.horz_banding = False
        for i, width in enumerate(widths):
            table.columns[i].width = width
        for r, row in enumerate(rows):
            table.rows[r].height = heights[r]
            for c, item in enumerate(row):
                cell = table.cell(r, c)
                cell.margin_left = cell.margin_right = scale(10)
                cell.margin_top = cell.margin_bottom = 0
                cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                for side in ("L", "R", "T", "B"):
                    border = OxmlElement("a:ln" + side)
                    border.append(OxmlElement("a:noFill"))
                    cell._tc.get_or_add_tcPr().append(border)
                cell.fill.solid()
                cell.fill.fore_color.rgb = color(item["fill"])
                write_text(cell.text_frame, item, cell=True)
                _cell_id(cell, item)
                rendered.add(item["id"])
    return rendered


def workbook(target, *, streaming=False):
    """Literal strings only, even for model-authored labels beginning with '=' or an URL."""
    from xlsxwriter import Workbook

    book = Workbook(
        target,
        {
            "in_memory": not streaming,
            "constant_memory": streaming,
            "strings_to_formulas": False,
            "strings_to_urls": False,
        },
    )
    book.set_properties({"created": datetime(2000, 1, 1), "author": "Ko-wiki"})
    return book


def chart_text(points):
    return "\n".join(f"{p['label']}  {p['value']}" for p in points)


def chart_source(points):
    ids = [point.get("entry") for point in points]
    if not all(ids):
        return ""
    return "来源（按行）  " + "、".join(ids)


def chart(slide, item, geometry, color, font):
    from pptx.chart.data import CategoryChartData
    from pptx.enum.chart import (
        XL_CHART_TYPE,
        XL_LABEL_POSITION,
        XL_TICK_LABEL_POSITION,
        XL_TICK_MARK,
    )
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Pt

    spec = item["chart"]
    points = spec["points"]
    title = spec["unit"] or spec["title"]

    class LiteralData(CategoryChartData):
        @property
        def xlsx_blob(self):
            # python-pptx normally lets XlsxWriter infer formulas and links from category names.
            out = BytesIO()
            with workbook(out) as book:
                sheet = book.add_worksheet("Sheet1")
                value = book.add_format({"font_name": "Arial"})
                header = book.add_format({"font_name": "Arial", "bold": True})
                sheet.write_string(0, 0, "项目", header)
                sheet.write_string(0, 1, title, header)
                for n, point in enumerate(points, 1):
                    sheet.write_string(n, 0, point["label"], value)
                    sheet.write_number(n, 1, point["value"], value)
                sheet.set_column(0, 1, 32)
                if source := chart_source(points):
                    note = book.add_format({"font_name": "Arial", "text_wrap": True})
                    sheet.merge_range(len(points) + 2, 0, len(points) + 2, 1, "", note)
                    sheet.write_string(len(points) + 2, 0, source, note)
                    sheet.set_row(len(points) + 2, max(36, 15 * len(points)))
            return out.getvalue()

    data = LiteralData()
    data.categories = [x["label"] for x in points]
    data.add_series(title, [x["value"] for x in points])
    obj = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, *geometry, data)
    graph = obj.chart
    graph.has_title = graph.has_legend = False
    axis, values = graph.category_axis, graph.value_axis
    axis.reverse_order = True
    axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
    for ax in (axis, values):
        ax.major_tick_mark = ax.minor_tick_mark = XL_TICK_MARK.NONE
        ax.has_major_gridlines = False
        ax.format.line.fill.background()
    values.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    # Keep the origin, plus space for labels even when all the values are identical or negative.
    hi, lo = max(0, *data[0].values), min(0, *data[0].values)
    values.minimum_scale = lo * 1.7
    values.maximum_scale = hi * 1.30 if hi else (0 if lo else 1)
    plot = graph.plots[0]
    plot.gap_width = 98
    plot.has_data_labels = True
    plot.data_labels.position = XL_LABEL_POSITION.OUTSIDE_END
    plot.data_labels.show_value = True
    for label in (axis.tick_labels, plot.data_labels):
        label.font.name = "Arial"
        east = OxmlElement("a:ea")
        east.set("typeface", font)
        label.font._element.append(east)
        label.font.size = Pt(12 if len(points) <= 8 else 10)
        label.font.color.rgb = color(item["color"])
    series = graph.series[0]
    # Some Impress versions render the OOXML default as an absolute value.
    series.invert_if_negative = False
    series.format.fill.solid()
    series.format.fill.fore_color.rgb = color(spec["color"])
    series.format.line.fill.background()
    return obj


def _crosses_box(points, box):
    """Clip a finite straight connector against the interior, ignoring border contact."""
    x, y, u, v = points
    if (x, y) == (u, v):
        return False
    first, last = 0.0, 1.0
    for origin, delta, axis, size in ((x, u - x, "x", "w"), (y, v - y, "y", "h")):
        inset = min(2.0, box[size] * 0.1)
        lo, hi = box[axis] + inset, box[axis] + box[size] - inset
        if delta == 0:
            if not lo < origin < hi:
                return False
            continue
        a, b = (lo - origin) / delta, (hi - origin) / delta
        first, last = max(first, min(a, b)), min(last, max(a, b))
        if first >= last:
            return False
    return True


def is_background(item):
    """Only genuinely empty, unbound panels can sit behind content."""
    return (
        item.get("decoration") is True
        and item.get("kind") in ("box", "ellipse")
        and not any(item.get(k) for k in ("value", "text", "deps", "cell", "chart"))
    )


def review_scene(rendered):
    """Check the actual wrapped scene. Decorative template layers may intentionally overlap."""
    errors, warnings, repairs, crossings = [], [], [], []
    modes = Counter(page.get("layout", "custom") for page in rendered["pages"])
    for page in rendered["pages"]:
        label = f"第 {page['number']} 页"
        if page.get("layoutRepair"):
            repairs.append(f"{label} {page['layoutRepair']}")
        content = [
            v for v in page["items"] if v["kind"] != "line" and not is_background(v)
        ]
        # Only bound straight connectors. A decorative line, an empty background,
        # or a connector's own endpoints may deliberately overlap. The shape bounds
        # are an approximation of the ink, so a hit calls for review, not rejection.
        for wire in page["items"]:
            if (
                wire["kind"] != "line"
                or not wire.get("start")
                or not wire.get("points")
            ):
                continue
            ends = {wire["start"], wire["end"]}
            for box in content:
                if (
                    box["id"] not in ends
                    and box["value"]
                    and _crosses_box(wire["points"], box)
                ):
                    crossings.append(
                        {
                            "page": page["number"],
                            "line": wire["token"],
                            "through": box["token"],
                        }
                    )
        for item in content:
            if item["overflow"]:
                errors.append(f"{label} 文本溢出 {item['token']}")
            if item["value"] and item["fit"] < 14:
                warnings.append(f"{label} 字号偏小 {item['token']}")
        if page.get("outline"):
            for a, b in combinations(content, 2):
                if all(
                    min(a[k] + a[size], b[k] + b[size]) - max(a[k], b[k]) > 0.5
                    for k, size in (("x", "w"), ("y", "h"))
                ):
                    errors.append(f"{label} 内容重叠 {a['token']} 和 {b['token']}")
    return {
        "ok": not errors,
        "pages": len(rendered["pages"]),
        "modes": dict(modes),
        "errors": errors,
        "warnings": warnings,
        "crossings": crossings,
        "repairs": repairs,
    }


def inspect_pptx(raw, rendered=None):
    """Reopen a saved package. This structural check does not estimate visual similarity."""
    from .fidelity import extract

    slides = extract(raw)
    report = (
        review_scene(rendered)
        if rendered is not None
        else {"errors": [], "warnings": [], "repairs": [], "modes": {}}
    )
    report.update(pages=len(slides), tables=0, charts=0, connectors=0)
    errors = report["errors"]
    expected = rendered["pages"] if rendered is not None else None
    if expected is not None and len(expected) != len(slides):
        errors.append("导出页数与工作稿不一致")
    for n, page in enumerate(slides):
        label = f"第 {n + 1} 页"
        ids = {}
        for item in page["items"]:
            kind = item["kind"]
            if kind in ("table", "chart"):
                report[kind + "s"] += 1
            if kind == "line":
                report["connectors"] += 1
            x, y, w, h = item["box"]
            if min(x, y) < -0.0001 or x + w > 1.0001 or y + h > 1.0001:
                errors.append(f"{label} 越界 {item['id']}")
            for v in [item, *item["cells"]]:
                if v["id"] in ids:
                    errors.append(f"{label} 要素重复 {v['id']}")
                ids[v["id"]] = v
        if expected is None or n >= len(expected):
            continue
        panels = {v["token"] for v in expected[n]["items"] if is_background(v)}
        if panels:
            for shape in page["items"][len(panels) :]:
                if shape["id"] in panels:
                    errors.append(f"{label} 装饰背景未置底 {shape['id']}")
        for v in expected[n]["items"]:
            token = v["token"]
            if token not in ids:
                errors.append(f"{label} 缺少要素 {token}")
                continue
            if v["kind"] != "line" and ids[token]["kind"] != "cell":
                ref = [v["x"] / 1280, v["y"] / 720, v["w"] / 1280, v["h"] / 720]
                if any(abs(a - b) > 0.0001 for a, b in zip(ref, ids[token]["box"])):
                    errors.append(f"{label} 要素位置发生变化 {token}")
            if "start" in v:
                if ids[token].get("ends") != rendered["trace"][token]["endpoints"]:
                    errors.append(f"{label} 连线端点发生变化 {token}")
            elif "chart" in v:
                if ids[token]["kind"] != "chart" or ids[token]["text"] != v["value"]:
                    errors.append(f"{label} 图表数据发生变化 {token}")
            elif ids[token]["text"] != "\n".join(v["lines"]):
                errors.append(f"{label} 要素内容发生变化 {token}")
    report["ok"] = not errors
    return report
