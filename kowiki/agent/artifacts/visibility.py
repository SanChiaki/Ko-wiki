"""Visibility checks for the bounded, solid-colour Office projections.

These checks concern actual text runs, not the colours requested by the
renderer. They are not a substitute for rendering arbitrary uploaded documents.
"""

from __future__ import annotations

from itertools import combinations

from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL_TYPE

from ...ontology import require
from . import design, word


def _contrast(ink, paper, points, where):
    require(isinstance(ink, str) and isinstance(paper, str) and len(ink) == len(paper) == 6,
            where + " 缺少可核对的前景或背景")
    dark, light = sorted(design.luminance("#" + rgb) for rgb in (ink, paper))
    require(points is not None and points >= 8 and (light + .05) / (dark + .05) >= 4.5,
            where + " 文字过小或与背景对比不足")


def cell(item):
    if item.value is None:
        return
    ink, paper = item.font.color, item.fill.fgColor
    require(item.fill.patternType == "solid" and ink and ink.type == paper.type == "rgb",
            item.coordinate + " 单元格显示样式不明")
    _contrast(ink.rgb[-6:], paper.rgb[-6:], item.font.sz, item.coordinate)


def sheet(ws, columns):
    require(ws.sheet_state == "visible" and not ws.sheet_format.zeroHeight
            and all(view.showZeros is not False for view in ws.views.sheetView)
            and all(not row.hidden and (row.height is None or row.height >= 12)
                    for row in ws.row_dimensions.values())
            and not ws.conditional_formatting and not ws._charts and not ws._images,
            "存在隐藏、遮挡、隐藏零值或条件格式")
    # A narrow column is expected only for the rotated ticks of a timeline.
    require(all(not col.hidden and col.width >= (12 if col.min <= columns else 4)
                for col in ws.column_dimensions.values()), "工作表列宽不足或已隐藏")


def document(root):
    ns = word._W
    require(root.find(ns + "background") is None, "文档背景已改变")
    require(root.find(".//" + ns + "trHeight") is None
            and all(s.get(ns + "lineRule") == "auto" for s in root.iter(ns + "spacing")),
            "文档行高或间距可能截断文字")
    for run in root.iter(ns + "r"):
        if not any(t.text for t in run.iter(ns + "t")):
            continue
        props = run.find(ns + "rPr")
        require(props is not None and not any(props.find(ns + tag) is not None for tag in (
            "highlight", "shd", "specVanish", "position")), "文档文字不可见或叠加底纹")
        size, color = props.find(ns + "sz"), props.find(ns + "color")
        require(size is not None and color is not None and color.get(ns + "themeColor") is None,
                "缺少实际文字样式或使用未解析的主题色")
        table_cell = next(run.iterancestors(ns + "tc"), None)
        paper = "FFFFFF"
        if table_cell is not None:
            shade = table_cell.find(ns + "tcPr/" + ns + "shd")
            require(shade is not None and shade.get(ns + "themeFill") is None, "缺少可核对的表格底色")
            paper = shade.get(ns + "fill")
        _contrast(color.get(ns + "val"), paper, int(size.get(ns + "val")) / 2, "文档")


def _rgb(color):
    require(color.type == MSO_COLOR_TYPE.RGB, "汇报使用了未解析的主题色")
    return str(color.rgb)


def _background(fill):
    require(fill.type == MSO_FILL_TYPE.SOLID, "汇报使用了非实色背景")
    return _rgb(fill.fore_color)


def _check_runs(frame, paper, where):
    for paragraph in frame.paragraphs:
        for run in paragraph.runs:
            if run.text:
                size = run.font.size
                _contrast(_rgb(run.font.color), paper, size.pt if size is not None else None, where)


def slide(prs, page):
    background = _background(page.background.fill)
    require(not page._element.xpath(".//a:alpha | .//a:alphaMod | .//a:alphaOff"),
            "汇报的文字或背景透明度已改变")
    boxes = []
    for shape in page.shapes:
        x, y = shape.left, shape.top
        right, bottom = x + shape.width, y + shape.height
        require(0 <= x < right <= prs.slide_width and 0 <= y < bottom <= prs.slide_height
                and not shape.rotation, shape.name + " 超出画布或发生旋转")
        boxes.append((x, y, right, bottom, shape.name))
        if shape.has_table:
            require(abs(sum(row.height for row in shape.table.rows) - shape.height) < 100
                    and abs(sum(col.width for col in shape.table.columns) - shape.width) < 100,
                    "汇报页表格实际尺寸与画布不符")
            for c in shape.table.iter_cells():
                _check_runs(c.text_frame, _background(c.fill), shape.name)
        elif shape.has_text_frame:
            require(shape.fill.type == MSO_FILL_TYPE.BACKGROUND, "汇报文字框底色已改变")
            _check_runs(shape.text_frame, background, shape.name)
    for a, b in combinations(boxes, 2):
        require(min(a[2], b[2]) <= max(a[0], b[0]) or min(a[3], b[3]) <= max(a[1], b[1]),
                a[4] + " 与 " + b[4] + " 相互遮挡")
