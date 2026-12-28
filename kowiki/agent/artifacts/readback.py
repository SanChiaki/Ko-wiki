"""Read joint deliveries from the actual Office files. No producer invocation.

Compare coordinates and the value at each (dataset, original key, field).
Two identical mistakes can agree with one another while failing the result check.
"""

from __future__ import annotations

from contextlib import closing
from datetime import datetime
from io import BytesIO
from itertools import combinations
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pptx import Presentation

from ...ontology import require
from ...sources import fingerprint
from .. import bindings, selection_views
from . import bound, visibility, word


def _excel(cell, typ):
    visibility.cell(cell)
    value = cell.value
    is_date = typ.rstrip("?") == "date"
    require(cell.data_type not in ("f", "e") and not cell.hyperlink and not cell.comment
            and cell.number_format == ("yyyy-mm-dd" if is_date else "General"), "值为公式、错误或显示格式已改变")
    if value is None:
        return ""
    if is_date:
        require(type(value) is datetime and value.time() == datetime.min.time(), "期望原生日期且无隐含时分秒")
        return value.date().isoformat()
    require({"bool": type(value) is bool, "integer": type(value) is int,
             "number": type(value) in (int, float), "text": type(value) is str}[typ.rstrip("?")],
            "单元格类型不符")
    return bindings.display(value)


def _xlsx(raw, expected, keys, model, layout):
    with closing(load_workbook(BytesIO(raw), data_only=False, keep_links=False)) as book:
        require(book.sheetnames == keys and len(book._sheets) == len(keys), "工作表数量、名称或顺序不符")
        for ws in book:
            view = model["views"][ws.title]
            n = len(view["columns"])
            timeline = view.get("timeline", {})
            days = timeline.get("axis", [])
            width = n + len(days)
            limit = len(view["rows"]) + 4
            require(ws.max_row == limit and ws.max_column == width, f"{ws.title} 行列范围不符")
            visibility.sheet(ws, n)
            if "paper" in layout:
                require(str(ws.page_setup.paperSize) == str(bound.PAPER[layout["paper"]]),
                        "工作表打印纸张设置不符")
            merges = {f"A{i}:{get_column_letter(width)}{i}" for i in range(1, 4)} if width > 1 else set()
            require({str(r) for r in ws.merged_cells.ranges} == merges, "合并范围不符")
            intro = [_excel(ws.cell(i, 1), "text") for i in range(1, 4)]
            require(intro == expected, "项目名称、说明或版本与选定结果不符")
            cols = [_excel(c, "text") for c in ws[4][:n]]
            rows = [[_excel(c, typ) for c, typ in zip(row, view["types"], strict=True)]
                    for row in ws.iter_rows(min_row=5, max_col=n)]
            table = {"name": ws.title, "columns": cols, "rows": rows, "location": ws.title, "start": 5,
                     "intro": intro}
            if days:
                axis = [_excel(c, "date") for c in ws[4][n:]]
                require(axis == days, "时段图的实际日期轴与选定日历不同")
                table["axis"], table["spans"] = axis, []
                for i, row in enumerate(rows, 5):
                    start, end = row[timeline["start"]], row[timeline["end"]]
                    occupied = []
                    for day, cell in zip(axis, ws[i][n:], strict=True):
                        mark = _excel(cell, "text")
                        fill = cell.fill.fgColor.rgb
                        expected_fill = "FF09695F" if mark else ("FFF1F6FA" if i % 2 else "FFFFFFFF")
                        require(mark in ("", "●") and fill == expected_fill and cell.fill.patternType == "solid",
                                f"时段图 {cell.coordinate} 符号与可见色条不符")
                        if mark:
                            occupied.append(day)
                    expected_days = axis[axis.index(start):axis.index(end) + 1] if start else []
                    require(occupied == expected_days, f"时段图第 {i} 行与实际起止不一致")
                    table["spans"].append(occupied)
            yield table


def _docx(raw, expected, keys, model, layout):
    w = word._W

    def text(elem):
        return "".join(t.text or "" for t in elem.iter(w + "t"))

    with ZipFile(BytesIO(raw)) as archive:
        require(set(archive.namelist()) == {"[Content_Types].xml", "_rels/.rels", "word/_rels/document.xml.rels",
                                          "word/document.xml", "word/footer.xml"}, "文档含额外内容或缺少组成部分")
        doc, footer = (etree.fromstring(archive.read(f"word/{part}.xml"), etree.XMLParser(
            resolve_entities=False, no_network=True)) for part in ("document", "footer"))
    for root in doc, footer:
        visibility.document(root)
        require(not any(root.find(".//" + w + tag) is not None for tag in (
            "vanish", "webHidden", "del", "ins", "vMerge", "gridSpan", "fldSimple", "instrText",
            "object", "drawing", "pict", "tab", "br", "fldChar", "altChunk")), "文档有隐藏、合并或额外内容")
    body = doc.find(w + "body")
    pattern = ["p", "p"] + ["p", "tbl"] * len(keys) + ["sectPr"]
    require([e.tag for e in body] == [w + t for t in pattern], "文档段落或表格结构不符")
    require(text(footer) == expected[2] + "    /    供复核" and body[-1].find(w + "footerReference") is not None,
            "文档版本不符")
    intro = [text(body[0]), text(body[1]), text(footer).split("    /")[0]]
    require(intro == expected, "文档标题或说明与选定结果不符")
    collected = intro[0] + intro[1]
    breaks = layout.get("pageBefore", [])
    require(len(doc.findall(".//" + w + "pageBreakBefore")) == len(breaks), "文档分页数不符")
    for n, key in enumerate(keys, 1):
        table = body[2 * n + 1]
        require(text(body[2 * n]) == key, "文档表题或顺序不符")
        start = body[2 * n].find(w + "pPr/" + w + "pageBreakBefore")
        require((start is not None) == (key in breaks) and
                (start is None or start.get(w + "val", "1") in ("1", "true")), "文档分页位置不符")
        grid = [[text(c) for c in row.findall(w + "tc")] for row in table.findall(w + "tr")]
        collected += key + "".join("".join(r) for r in grid)
        yield {"name": key, "columns": grid[0], "rows": grid[1:], "location": f"表{n}", "start": 2,
               "intro": intro}
    require(text(doc) == collected, "文档存在表外多余文字")


def _pptx(raw, expected, keys, model, layout):
    prs = Presentation(BytesIO(raw))
    slides = prs.slides
    found = []
    for i, slide in enumerate(slides, 1):
        visibility.slide(prs, slide)
        require(slide._element.get("show", "1") in ("1", "true") and not slide._element.xpath(
            ".//*[@hidden='1' or @hidden='true']"), "存在隐藏页或要素")
        shapes = {s.name.rsplit("/", 1)[-1]: s for s in slide.shapes}
        fields = {"label", "version", "heading", "number", "status", "grid"}
        if i == 1:
            fields.add("statement")
        if "gridNext" in shapes:
            fields.update(("headingNext", "gridNext"))
        require(len(slide.shapes) == len(fields) and set(shapes) == fields, "汇报页元素不符")
        intro = [shapes[k].text.replace("\n", "") for k in ("label", "statement", "version") if k in fields]
        require(intro == (expected if i == 1 else expected[::2]), "汇报页标题、说明或版本不符")
        for suffix in (("", "Next") if "gridNext" in shapes else ("",)):
            key = shapes["heading" + suffix].text.replace("\n", "")
            if not found or key != found[-1]:
                found.append(key)
            require(found == keys[:len(found)], "汇报页标题或顺序不符")
            table = shapes["grid" + suffix].table
            require(not any(c.is_merge_origin or c.is_spanned for c in table.iter_cells()), "汇报表格不应合并")
            grid = [[c.text.replace("\n", "") for c in row.cells] for row in table.rows]
            require(len(grid) - 1 <= layout.get("maxRows", 9), "汇报表格超过本版要求的行数")
            yield {"name": key, "columns": grid[0], "rows": grid[1:], "location": f"第{i}页/{key}", "start": 2,
                   "intro": intro}
    require(found == keys, "缺少汇报视图")


def inspect(raw, fmt, plan, model, out):
    binding, snapshot = selection_views.expand(plan["binding"], plan["snapshot"])
    keys = binding["outputs"][fmt]
    expected = [model[k] for k in ("title", "statement", "version")]
    layout = binding.get("layout", {}).get(fmt, {})
    tables = list({"pptx": _pptx, "docx": _docx, "xlsx": _xlsx}[fmt](raw, expected, keys, model, layout))
    seen = dict.fromkeys(keys, 0)
    mismatches = []
    count = 0
    for table in tables:
        name = table["name"]
        spec = binding["views"][name]
        require(table["columns"] == spec.get("labels", spec["columns"]) and table["rows"], f"{name} 表头或行数不符")
        # Re-select independently of the renderer. Compare with the original typed fields.
        rows = [r for r in snapshot["datasets"][spec["dataset"]]
                if "where" not in spec or r[spec["where"]] is True]
        for i, actual in enumerate(table["rows"], table["start"]):
            require(len(actual) == len(spec["columns"]) and seen[name] < len(rows), f"{name} 范围不符")
            item = rows[seen[name]]
            for j, (field, v) in enumerate(zip(spec["columns"], actual), 1):
                count += 1
                if v != bindings.display(item[field]):
                    mismatches.append(f"{table['location']} R{i}C{j} {field} 与选定结果不同")
            seen[name] += 1
    require(all(n == len(model["views"][k]["rows"]) for k, n in seen.items()), "缺少结果行")
    out.update(readback=tables, fields=count, mismatchCount=len(mismatches))
    out["errors"].extend(mismatches[:20])


def _values(binding, tables):
    values = {}
    for table in tables:
        view = binding["views"][table["name"]]
        ds = view["dataset"]
        for row in table["rows"]:
            for col, value in zip(view["columns"], row, strict=True):
                values.setdefault((ds, row[0], col), set()).add(value)
    return values


def compare(plan, audit, model):
    """Use the observed key. Count absent, conflicting and repeated values as gaps."""
    reads = {}
    targets = {}
    binding, _ = selection_views.expand(plan["binding"], plan["snapshot"])
    for fmt, keys in binding["outputs"].items():
        data = audit["files"][fmt]
        reads[fmt] = _values(binding, data.get("readback", []))
        targets[fmt] = set(_values(binding, [model["views"][k] for k in keys]))
    pairs = []
    for a, b in combinations(sorted(reads), 2):
        keys = targets[a] & targets[b]
        conflicts = []
        for key in sorted(keys):
            left, right = reads[a].get(key), reads[b].get(key)
            if not left or len(left) != 1 or left != right:
                conflicts.append(list(key))
        pairs.append({"formats": [a, b], "shared": len(keys), "equal": len(keys) - len(conflicts),
                      "differences": conflicts[:20]})
        if conflicts:
            audit["errors"].append(f"{a} 与 {b} 共有 {len(conflicts)} 个字段缺失或不一致")
    audit["alignment"] = {
        "resultDigest": plan["snapshot"]["digest"], "definitionDigest": fingerprint(plan["binding"]),
        "pairs": pairs, "consistent": all(p["shared"] == p["equal"] for p in pairs) if pairs else None,
        "matchesResult": not audit["errors"], "fields": sum(v.get("fields", 0) for v in audit["files"].values()),
    }
    # A deck may omit fields used in other native documents. Keep those links
    # even when a nullable field has no visible characters.
    audit["projectedRecords"] = sorted({
        link for view in model["views"].values() for row in view["links"] for link in row
    })
