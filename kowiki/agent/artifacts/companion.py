"""Editable companion documents from the same resolved revision as the slide export.

A register is an independent, already computed result. A displayed slide is
never treated as a dataset from which the register can be reconstructed.
"""

from __future__ import annotations

import math
import re
import unicodedata
from io import BytesIO

from ...ontology import require
from ...sources import fingerprint
from . import native, worksheet
from . import scene as deck

_HEADERS = {
    "status": "状态",
    "label": "项目",
    "before": "现状",
    "after": "目标",
    "result": "处置与结果",
    "why": "依据与适用条件",
}
_STATUS = {
    "edited": "待复核",
    "linked": "有依据",
    "pending": "待核",
    "template": "版式",
    "unbound": "未绑定",
}


def _unique(parts):
    return "、".join(dict.fromkeys(str(v) for v in parts if v))


def _source(ev):
    where = _unique(ev.get("locations", [])) or ev.get("location", "")
    if ev.get("sampleLocations"):
        where += "（抽查位置 " + _unique(ev["sampleLocations"]) + "）"
    return " ".join(str(v) for v in (ev.get("name") or ev.get("ref"), where) if v)


def _rows(page):
    """Use the edited display text. Preserve a blank or a deleted field as such."""
    entries = {}
    for item in page["items"]:
        entry, field = item.get("entry"), item.get("field")
        if not entry:
            # Before named columns, Studio generated r1c0 / r1c1 / r1c2.
            match = re.fullmatch(r"(?:r|item)([0-9]+)c([012])", item["id"])
            if not match:
                continue
            entry, field = match[1], ("label", "result", "why")[int(match[2])]
        entries.setdefault(entry, {"tokens": []})[field] = item["value"]
        entries[entry]["tokens"].append(item["token"])
    return list(entries.values())


def _page(page):
    values = {item["id"]: item["value"] for item in page["items"]}
    limits, edges, points = [], [], []
    rows = _rows(page)
    covered = {t for row in rows for t in row["tokens"]}
    for item in page["items"]:
        key = item["id"]
        if "start" in item:
            phase = values.get(item.get("phase", "") + "Head", "")
            edges.append(
                [
                    phase,
                    values[item["start"]],
                    values.get(item.get("via"), item["label"]),
                    values[item["end"]],
                    item["token"],
                ]
            )
        if "chart" in item:
            graph = item["chart"]
            points.extend(
                [graph["title"], v["label"], v["value"], graph["unit"], v["entry"]]
                for v in graph["points"]
            )
        if key.startswith("limit") and item["value"]:
            limits.append(item["value"])
    extra = [
        [item["label"], item["value"]]
        for item in page["items"]
        if item["value"]
        and item["token"] not in covered
        and (item.get("origin") or not (rows or edges or points or limits))
        and item["id"]
        not in {
            "title",
            "subject",
            "head",
            "section",
            "scope",
            "status",
            "summary",
            "folio",
        }
    ]
    return {
        "number": page["number"],
        "section": values.get("section", ""),
        "title": values.get("title")
        or values.get("subject")
        or values.get("head")
        or page["title"],
        "summary": values.get("summary") or values.get("subtitle", ""),
        "scope": values.get("scope", ""),
        "limits": limits,
        "rows": rows,
        "edges": edges,
        "points": points,
        "extra": extra,
        "cover": page["id"] == "cover",
    }


def _references(view, tokens):
    entries = dict.fromkeys(k for token in tokens for k in view["trace"][token]["path"])
    return _unique(
        _source(ev) for k in entries for ev in view["facts"][k].get("evidence", [])
    )


def _width(value):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(value))


def _sheet_name(book, title, *, reserved=()):
    name = re.sub(r"[\x00-\x1f\[\]:*?/\\]", " ", title).strip(" '") or "清单"
    taken = {"history", *reserved, *(ws.name.lower() for ws in book.worksheets())}
    index = 1
    candidate = name[:31].rstrip(" '")
    while candidate.lower() in taken:
        index += 1
        suffix = f" ({index})"
        candidate = name[: 31 - len(suffix)] + suffix
    return candidate


def _spreadsheet(project, view, pages):
    from xlsxwriter.utility import xl_rowcol_to_cell

    out = BytesIO()
    continuation = []
    with native.workbook(out, streaming=True) as book:
        common = {
            "font_name": "Microsoft YaHei",
            "font_size": 10,
            "valign": "vcenter",
            "text_wrap": True,
        }
        heading = book.add_format(
            {**common, "bg_color": "#152F49", "font_color": "#FFFFFF", "bold": True}
        )
        description = book.add_format({**common, "font_color": "#006B65", "bold": True})
        styles = [
            book.add_format({**common, "bg_color": fill, "font_color": "#152F49"})
            for fill in ("#F0F5F8", "#FFFFFF")
        ]

        # Separate neighbouring numeric and text columns even when grid lines are hidden.
        numbers = [book.add_format({**common, "align": "right", "indent": 1,
                                    "bg_color": fill, "font_color": "#152F49"})
                   for fill in ("#F0F5F8", "#FFFFFF")]

        def sheet(name, labels, widths, data, notes=(), *, grid=False):
            require(1 <= len(labels) <= 16384, "清单列数超出 XLSX 支持范围")
            tab = book.add_worksheet(_sheet_name(book, name))
            tab.hide_gridlines(2)
            tab.set_landscape()
            tab.set_paper(9)
            tab.fit_to_pages(max(1, math.ceil(sum(widths) / 175)), 0)
            tab.repeat_columns(0, 0)
            tab.set_margins(0.3, 0.3, 0.45, 0.45)

            def literal(value, row, col):
                if len(value) <= 16383 or len(value.encode("utf-16-le")) <= 65534:
                    return value
                # Native Excel cells cannot exceed 32,767 UTF-16 units.
                cell = xl_rowcol_to_cell(row, col)
                key = f"{tab.name}!{cell}"
                continuation.extend(
                    [key, i // 650 + 1, value[i : i + 650]]
                    for i in range(0, len(value), 650)
                )
                return "完整内容见“长文本”工作表中的 " + key

            for c, width in enumerate(widths):
                tab.set_column(c, c, max(16 if notes else 0, width))
            if notes and len(widths) == 1:
                tab.set_column(0, 0, 78)
            for i, value in enumerate(notes):
                value = literal(value, i, 0)
                if len(widths) == 1:
                    tab.write_string(i, 0, value, description)
                else:
                    tab.merge_range(i, 0, i, len(widths) - 1, value, description)
                tab.set_row(
                    i,
                    min(
                        409,
                        21 + math.floor(_width(value) / max(20, sum(widths) - 5)) * 17,
                    ),
                )
            top = len(notes)
            tab.set_row(top, 32)
            tab.freeze_panes(top + 1, 1)
            tab.repeat_rows(top, top)
            for col, value in enumerate(labels):
                require(isinstance(value, str), "清单列头无效")
                tab.write_string(top, col, literal(value, top, col), heading)
            rownum = top
            for rownum, row in enumerate(data, top + 1):
                require(
                    len(row) == len(labels) and rownum < 1048576, "清单行列范围不匹配"
                )
                style = styles[(rownum - top - 1) % 2]
                lines = 1
                for c, value in enumerate(row):
                    if value is None:
                        if grid:
                            tab.write_blank(rownum, c, None, style)
                        continue
                    if (
                        isinstance(value, str)
                        or type(value) is int
                        and abs(value) >= 10**15
                    ):
                        value = literal(str(value), rownum, c)
                        tab.write_string(rownum, c, value, style)
                        lines = max(
                            lines,
                            sum(
                                1 + _width(v) // (widths[c] - 3)
                                for v in value.split("\n")
                            ),
                        )
                    else:
                        require(
                            type(value) in (bool, int, float) and math.isfinite(value),
                            "清单字段须为文本、数字或空值",
                        )
                        fmt = numbers[(rownum - top - 1) % 2] if grid and type(value) in (int, float) else style
                        tab.write(rownum, c, value, fmt)
                tab.set_row(rownum, min(409, 14 + lines * 16))
            tab.autofilter(top, 0, max(top + 1, rownum), len(widths) - 1)

        # An explicit table deserves its own worksheet even when the author
        # supplied no separate register. Trace and scope sheets are supporting data.
        for title, labels, data in worksheet.tables(project, view):
            widths = [
                min(62, max(13, _width(label) + 6, *(_width(row[c]) + 4 for row in data)))
                for c, label in enumerate(labels)
            ]
            sheet(title, labels, widths, data, grid=True)

        # Do not infer omitted registers from slide selections. Keep order, zeroes and nulls.
        provenance = []
        for reg in project.get("registers", []):
            labels, data = reg["columns"], reg["rows"]
            require(
                all(len(r) == len(labels) for r in data), "清单列数与原计算结果不一致"
            )
            if reg.get("digest"):
                require(
                    reg["digest"] == fingerprint([labels, data]),
                    "清单内容已改变，请重新核对输入和计算结果",
                )
            fact = view["facts"].get(reg.get("record"), {})
            if reg.get("record"):
                require(
                    fact
                    and (not reg.get("query") or reg["query"] == fact.get("logic")),
                    "找不到清单对应的计算记录",
                )
            sources = _unique(
                _source(ev) for ev in (reg.get("evidence") or fact.get("evidence", []))
            )
            widths = [
                min(
                    60,
                    max(
                        18, _width(name) + 7, *(_width(row[i]) + 4 for row in data[:80])
                    ),
                )
                for i, name in enumerate(labels)
            ]
            notes = [
                reg["title"],
                _unique([reg.get("scope"), f"{len(data)} 条"]),
                reg.get("condition"),
                "依据    " + sources if sources else "",
            ]
            name = _sheet_name(
                book,
                reg["title"],
                reserved={
                    "长文本",
                    "清单来源",
                    "交付明细",
                    "交付范围",
                    "关系",
                    "图表数据",
                    "要素血缘",
                },
            )
            sheet(name, labels, widths, data, [v for v in notes if v])
            digests = reg.get("sourceDigest", {})
            if isinstance(digests, dict):
                lines = []
                for ref, sha in sorted(digests.items()):
                    doc = project["docs"].get(ref, {})
                    require(
                        doc.get("role") == "input" and doc.get("sha") == sha,
                        "清单原始资料已变化",
                    )
                    lines.append(f"{doc['name']}  ·  {ref}  ·  {sha}")
                digests = "\n".join(lines)
            provenance.append(
                [
                    name,
                    reg.get("id"),
                    reg.get("record"),
                    reg.get("key"),
                    len(data),
                    sources,
                    reg.get("query") or fact.get("logic"),
                    reg.get("digest"),
                    reg.get("resultSha"),
                    digests,
                ]
            )
        if provenance:
            sheet(
                "清单来源",
                [
                    "工作表",
                    "清单代号",
                    "依据记录",
                    "唯一标识列",
                    "记录数",
                    "原文位置",
                    "计算逻辑",
                    "数据摘要",
                    "查询摘要",
                    "原始资料与摘要",
                ],
                [34, 24, 22, 20, 14, 50, 66, 40, 40, 60],
                provenance,
            )
        if any(p["rows"] for p in pages):
            sheet(
                "交付明细",
                [
                    "页码",
                    "主题",
                    "适用范围",
                    *_HEADERS.values(),
                    "原文位置",
                    "要素代号",
                ],
                [9, 32, 34, 11, 28, 24, 24, 42, 56, 55, 38],
                (
                    [
                        p["number"],
                        p["title"],
                        p["scope"],
                        *(row.get(k) for k in _HEADERS),
                        _references(view, row["tokens"]),
                        "、".join(row["tokens"]),
                    ]
                    for p in pages
                    for row in p["rows"]
                ),
            )
        if pages:
            sheet(
                "交付范围",
                ["页码", "章节", "主题", "概要", "适用范围", "条件与限制"],
                [9, 24, 38, 58, 44, 66],
                (
                    [
                        p["number"],
                        p["section"],
                        p["title"],
                        p["summary"],
                        p["scope"],
                        "\n".join(p["limits"]),
                    ]
                    for p in pages
                ),
            )
        if any(p["edges"] for p in pages):
            sheet(
                "关系",
                ["页码", "主题", "阶段", "起点", "关系", "终点", "要素代号"],
                [9, 34, 18, 26, 34, 26, 40],
                ([p["number"], p["title"], *r] for p in pages for r in p["edges"]),
            )
        if any(p["points"] for p in pages):
            sheet(
                "图表数据",
                ["页码", "图题", "类别", "数值", "单位", "依据记录"],
                [9, 34, 25, 20, 18, 26],
                ([p["number"], *r] for p in pages for r in p["points"]),
            )
        if view["trace"]:
            sheet(
                "要素血缘",
                [
                    "页码",
                    "要素代号",
                    "名称",
                    "现值",
                    "复核状态",
                    "原文位置",
                    "依据与处理逻辑",
                    "绑定记录",
                ],
                [9, 36, 22, 42, 14, 56, 60, 32],
                (
                    [
                        t["page"],
                        key,
                        t["label"],
                        t["value"],
                        _STATUS[t["status"]],
                        _references(view, [key]),
                        _unique(view["facts"][k].get("logic") for k in t["direct"]),
                        _unique(t["direct"]),
                    ]
                    for key, t in view["trace"].items()
                ),
            )
        if continuation:
            sheet("长文本", ["原单元格", "段序", "原文"], [40, 10, 90], continuation)
    return deck._stable_package(out.getvalue())


def render(project, fmt, *, rendered):
    require(fmt in ("docx", "xlsx"), "交付附件支持 DOCX 或 XLSX")
    if "binding" in (project.get("deliveryPlan") or {}):
        from . import bound

        return bound.render(project, fmt)
    view = rendered
    pages = [_page(p) for p in view["pages"]]
    if fmt == "xlsx":
        require(pages or project.get("registers"), "请先生成交付内容或清单")
        return _spreadsheet(project, view, pages)
    require(pages, "请先生成交付内容")
    from .word import document

    return document(project, view, pages, _HEADERS, _references)
