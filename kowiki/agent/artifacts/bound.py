"""Office adapters for referenced tables. No calculations or domain field names."""

from __future__ import annotations

import unicodedata
from datetime import date
from io import BytesIO
from math import ceil

from lxml import etree

from ...ontology import require
from .. import bindings, canvas, selection_views
from . import native, scene, word


PAPER = {"A3": 8, "A4": 9}


def validate_layout(layout, outputs):
    """Output-specific preferences cannot select records or replace field values."""
    require(type(layout) is dict and layout and layout.keys() <= outputs.keys()
            and all(type(v) is dict for v in layout.values()), "版式选项只能用于所选文件")
    if "xlsx" in layout:
        settings = layout["xlsx"]
        require(set(settings) == {"paper"} and isinstance(settings["paper"], str) and settings["paper"] in PAPER, "请选择 A3 或 A4 打印纸")
    if "docx" in layout:
        settings = layout["docx"]
        names = settings.get("pageBefore")
        require(set(settings) == {"pageBefore"} and type(names) is list and names
                and all(n in outputs["docx"] for n in names) and len(names) == len(set(names)),
                "分页前须指定报审文档中不重复的视图")
    if "pptx" in layout:
        settings = layout["pptx"]
        limit = settings.get("maxRows")
        require(set(settings) == {"maxRows"} and type(limit) is int and 1 <= limit <= 9,
                "每张汇报表格的正文上限为一至九行")


def _width(value):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in bindings.display(value))


def _widths(view):
    return [max(10, min(66, max(map(_width, col)) + 4)) for col in zip(view["columns"], *view["rows"])]


def _tables(binding, model, fmt):
    return [model["views"][k] for k in binding["outputs"][fmt]]


def _chunks(views, limit=None):
    for view in views:
        weights = view["widths"] or _widths(view)
        size = 21 if len(weights) <= 7 else 16
        lines = max(1 + int(_width(v) * size / max(1, (1184 * w / sum(weights) - 23) * 1.81))
                    for row in [view["columns"], *view["rows"]] for v, w in zip(row, weights))
        chunk = max(1, min(9, int(445 / (12 + 1.22 * size * lines)) - 1))
        total = len(view["rows"])
        lengths = [chunk] * (total // chunk)
        if total % chunk:
            lengths.append(total % chunk)
        if limit:
            count = ceil(total / min(chunk, limit))
            size_per_table, extra = divmod(total, count)
            lengths = [size_per_table + (i < extra) for i in range(count)]
        offset = 0
        for length in lengths:
            ids = view["links"][offset:offset + length]
            offset += length
            yield {"name": view["name"], "columns": view["columns"], "widths": weights,
                   "size": size, "lines": lines, "ids": ids, "length": len(ids) + 1}


def _index(binding, model, facts):
    """A workspace needs a preview. A workbook or a document need not fit a slide."""
    specs = []
    for fmt in sorted(binding["outputs"]):
        names = binding["outputs"][fmt]
        for offset in range(0, len(names), 8):
            items = [
                {"id": "label", "box": [48, 28, 1184, 80], "text": model["titleTemplate"],
                 "size": 25, "color": "#086C64", "bold": True},
                {"id": "statement", "box": [48, 114, 1184, 118], "text": model["statementTemplate"],
                 "size": 21, "color": "#304958"},
                {"id": "heading", "box": [48, 242, 1184, 60], "text": fmt.upper() + " 交付目录",
                 "size": 32, "bold": True},
                {"id": "status", "box": [48, 657, 740, 42], "text": "详见本版原件，逐项结果以文件回读为准。",
                 "color": "#526674", "size": 18},
                {"id": "version", "box": [817, 657, 415, 42], "text": "{{edition}}", "size": 17,
                 "align": "right", "color": "#516777"},
            ]
            for i, name in enumerate(names[offset:offset + 8]):
                items.append({"id": f"view{i}", "box": [48, 310 + i * 42, 1184, 38], "text": name, "size": 21})
            specs.append({"title": fmt.upper() + " 交付目录", "header": False, "items": items})
    return canvas.draw({"pages": specs, "style": {"ink": "#163C50", "accent": "#086C64"}}, facts, {})


def pages(binding, model, facts):
    """Only the presentation adapter lays out business rows on slides."""
    if "pptx" not in binding["outputs"]:
        return _index(binding, model, facts)
    specs, links = [], []
    limit = binding.get("layout", {}).get("pptx", {}).get("maxRows")
    chunks = list(_chunks(_tables(binding, model, "pptx"), limit))
    while chunks:
        group = [chunks.pop(0)]
        first = group[0]
        if (chunks and chunks[0]["name"] != first["name"] and first["lines"] == chunks[0]["lines"] == 1
                and first["length"] + chunks[0]["length"] <= 8):
            group.append(chunks.pop(0))
        items = [
            {"id": "label", "box": [48, 25, 855, 40], "text": model["titleTemplate"],
             "size": 21, "color": "#086C64", "bold": True},
            {"id": "version", "box": [907, 25, 325, 40], "text": "{{edition}}", "size": 16,
             "align": "right", "color": "#516777"},
            {"id": "status", "box": [48, 674, 890, 29], "text": "供复核", "color": "#526674", "size": 16},
            {"id": "number", "box": [1100, 674, 132, 29], "text": "页", "size": 16, "align": "right"},
        ]
        y = 72
        tables = {}
        height = (375 if not specs else 438) / sum(part["length"] for part in group)
        for j, chunk in enumerate(group):
            suffix = "Next" if j else ""
            name = chunk["name"]
            items.append({"id": "heading" + suffix, "box": [48, y, 1184, 55],
                          "text": name, "size": 32 if j else 38, "bold": True})
            y += 66
            if not specs and not j:
                items.append({"id": "statement", "box": [48, y, 1184, 62], "text": model["statementTemplate"],
                              "size": 22, "color": "#304958"})
                y += 76
            ids = tables["grid" + suffix] = chunk["ids"]
            body = [["{{" + k + "}}" if facts[k]["value"] is not None else "" for k in row] for row in ids]
            h = min(90, height) * chunk["length"]
            if len(group) == 1:
                h = min(660 - y, chunk["length"] * (85 + max(0, chunk["lines"] - 1) * 25))
            items.append({"kind": "table", "id": "grid" + suffix, "box": [48, y, 1184, h],
                          "size": chunk["size"], "widths": chunk["widths"], "rows": [chunk["columns"], *body]})
            y += h + 5
        specs.append({"title": first["name"], "header": False, "items": items})
        links.append(tables)
    drawn = canvas.draw({"pages": specs, "style": {"ink": "#163C50", "accent": "#086C64"}}, facts, {})
    for page, tables in zip(drawn, links, strict=True):
        for item in page["items"]:
            cell = item.get("cell")
            if cell and cell["row"] and not item["text"]:
                # Keep the raw null and its citation. Do not turn an absent value into a date or zero.
                item["deps"] = [tables[cell["group"]][cell["row"] - 1][cell["col"]]]
            if item["id"] == "number":
                item["autoPage"] = True
    return drawn


def _document(model, tables, layout):
    ns = {"w": word._W[1:-1], "r": word._REL}
    doc = etree.Element(word._W + "document", nsmap=ns)
    body = word._node(doc, "body")
    word._paragraph(body, model["title"], size=36, bold=True, keep=True, after=100)
    word._paragraph(body, model["statement"], size=22, color=word._MUTED, keep=True)
    for view in tables:
        heading = word._paragraph(body, view["name"], size=24, color=word._ACCENT,
                                  bold=True, keep=True, before=160, after=85, level=0)
        if view["name"] in layout.get("pageBefore", ()):
            heading.find(word._W + "pPr").insert(1, etree.Element(word._W + "pageBreakBefore"))
        word._table(body, view["columns"], [[bindings.display(x) for x in r] for r in view["rows"]],
                    view["widths"] or _widths(view))
    section = word._node(body, "sectPr")
    word._node(section, "footerReference", type="default").set("{" + word._REL + "}id", "rId1")
    word._node(section, "pgSz", w=11906, h=16838)
    word._node(section, "pgMar", top=950, right=1080, bottom=980, left=1080, header=475, footer=475, gutter=0)
    footer = etree.Element(word._W + "ftr", nsmap=ns)
    word._paragraph(footer, model["version"] + "    /    供复核", size=17, color=word._MUTED)
    return word._package(doc, footer)


def _sheet(model, tables, layout):
    buf = BytesIO()
    with native.workbook(buf) as book:
        def style(size, bg, fg, *, bold=False, number="General"):
            return book.add_format({"font_name": "Microsoft YaHei", "font_size": size,
                                    "bg_color": bg, "font_color": fg, "bold": bold,
                                    "valign": "vcenter", "align": "left", "indent": 1,
                                    "num_format": number, "text_wrap": True})

        headings = [style(15, "#163C50", "#FFFFFF", bold=True), style(11, "#E2F0EF", "#15444A"),
                    style(10, "#F1F6FA", "#456375")]
        labels = style(11, "#09695F", "#FFFFFF", bold=True)
        cells = {(i, date_col): style(11, bg, "#173B4D", number="yyyy-mm-dd" if date_col else "General")
                 for i, bg in enumerate(["#F1F6FA", "#FFFFFF"]) for date_col in (True, False)}
        tick = book.add_format({"rotation": 90, "font_size": 10, "bold": True, "align": "center",
                                "valign": "vcenter", "num_format": "yyyy-mm-dd", "font_color": "#FFFFFF",
                                "bg_color": "#163C50"})
        bar = book.add_format({"align": "center", "valign": "vcenter", "font_size": 8, "bold": True,
                               "font_color": "#FFFFFF", "bg_color": "#09695F"})
        for view in tables:
            ws = book.add_worksheet(view["name"])
            widths = [max(17, n + 3) for n in _widths(view)]
            timeline = view.get("timeline", {})
            days = timeline.get("axis", [])
            if sum(widths) < 105:
                widths = [round(105 * w / sum(widths), 1) for w in widths]
            for j, w in enumerate(widths):
                ws.set_column(j, j, w)
            n = len(widths)
            if days:
                ws.set_column(n, n + len(days) - 1, 4.5)
            ws.hide_gridlines(2)
            ws.set_landscape()
            if "paper" in layout:
                ws.set_paper(PAPER[layout["paper"]])
            ws.fit_to_pages(1, 0)
            ws.repeat_rows(0, 3)
            ws.freeze_panes(4, n if days else 1)
            for i, name in enumerate(("title", "statement", "version")):
                ws.set_row(i, [40, max(34, 18 * (1 + _width(model[name]) // (sum(widths) - 10))), 24][i])
                if n + len(days) > 1:
                    ws.merge_range(i, 0, i, n + len(days) - 1, model[name], headings[i])
                else:
                    ws.write_string(i, 0, model[name], headings[i])
            ws.set_row(3, 82 if days else 29)
            for j, column in enumerate(view["columns"]):
                ws.write_string(3, j, column, labels)
            for j, day in enumerate(days, n):
                ws.write_datetime(3, j, date.fromisoformat(day), tick)
            for i, row in enumerate(view["rows"], 4):
                lines = max(1 + _width(v) // (w - 5) for v, w in zip(row, widths))
                ws.set_row(i, max(28, 20 * lines))
                for j, value in enumerate(row):
                    is_date = view["types"][j].rstrip("?") == "date"
                    if is_date and value is not None:
                        value = date.fromisoformat(value)
                    require(ws.write(i, j, value, cells[i % 2, is_date]) == 0, "表格写入失败")
                if days:
                    a, b = row[timeline["start"]], row[timeline["end"]]
                    for j, day in enumerate(days, n):
                        if a is not None and a <= day <= b:
                            ws.write_string(i, j, "●", bar)
                        else:
                            ws.write_blank(i, j, None, cells[i % 2, False])
    return scene._stable_package(buf.getvalue())


def render(project, fmt):
    plan = project["deliveryPlan"]
    binding, _ = selection_views.expand(plan["binding"], plan["snapshot"])
    require(fmt in binding["outputs"], "未为本文件选择视图")
    model = bindings.validate(project)
    layout = binding.get("layout", {}).get(fmt, {})
    return {"docx": _document, "xlsx": _sheet}[fmt](model, _tables(binding, model, fmt), layout)
