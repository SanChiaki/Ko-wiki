"""Small, macro-free WordprocessingML export. No external templates or linked resources."""

from __future__ import annotations

from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from lxml import etree

from . import scene as deck

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_PACKAGE = "http://schemas.openxmlformats.org/package/2006/relationships"
_INK, _MUTED, _ACCENT = "152F49", "476078", "006B65"
_WIDTH = 9746


def _node(parent, name, **attrs):
    return etree.SubElement(
        parent, _W + name, {_W + k: str(v) for k, v in attrs.items()}
    )


def _paragraph(
    parent,
    value,
    *,
    size=21,
    color=_INK,
    bold=False,
    keep=False,
    before=0,
    after=90,
    level=None,
):
    p = _node(parent, "p")
    style = _node(p, "pPr")
    if keep:
        _node(style, "keepNext")
    _node(style, "spacing", before=before, after=after, line=245, lineRule="auto")
    if level is not None:
        _node(style, "outlineLvl", val=level)
    r = _node(p, "r")
    fmt = _node(r, "rPr")
    _node(fmt, "rFonts", ascii="Arial", hAnsi="Arial", eastAsia="Microsoft YaHei")
    if bold:
        _node(fmt, "b")
    _node(fmt, "color", val=color)
    _node(fmt, "sz", val=size)
    for i, line in enumerate(str(value).split("\n")):
        if i:
            _node(r, "br")
        text = _node(r, "t")
        text.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
        text.text = line
    return p


def _table(parent, labels, values, weights):
    grid = [_WIDTH * v // sum(weights) for v in weights]
    table = _node(parent, "tbl")
    props = _node(table, "tblPr")
    _node(props, "tblW", w=sum(grid), type="dxa")
    _node(props, "tblLayout", type="fixed")
    pad = _node(props, "tblCellMar")
    for side in ("top", "left", "bottom", "right"):
        _node(pad, side, w=90, type="dxa")
    cols = _node(table, "tblGrid")
    for width in grid:
        _node(cols, "gridCol", w=width)
    for i, row in enumerate([labels, *values]):
        tr = _node(table, "tr")
        trpr = _node(tr, "trPr")
        _node(trpr, "cantSplit")
        if i == 0:
            _node(trpr, "tblHeader")
        for width, value in zip(grid, row, strict=True):
            cell = _node(tr, "tc")
            cellpr = _node(cell, "tcPr")
            _node(cellpr, "tcW", w=width, type="dxa")
            _node(
                cellpr,
                "shd",
                val="clear",
                fill=_INK if i == 0 else "EFF4F7" if i % 2 else "FFFFFF",
            )
            _node(cellpr, "vAlign", val="center")
            _paragraph(
                cell,
                value,
                size=19,
                bold=not i,
                color=_INK if i else "FFFFFF",
                keep=not i,
                after=0,
            )


def _xml(element):
    return etree.tostring(
        element, encoding="UTF-8", xml_declaration=True, standalone=True
    )


def _package(doc, footer):
    content = etree.Element(
        "Types", xmlns="http://schemas.openxmlformats.org/package/2006/content-types"
    )
    etree.SubElement(
        content,
        "Default",
        Extension="rels",
        ContentType="application/vnd.openxmlformats-package.relationships+xml",
    )
    etree.SubElement(content, "Default", Extension="xml", ContentType="application/xml")
    root, links = (etree.Element("Relationships", xmlns=_PACKAGE) for _ in range(2))
    etree.SubElement(
        root,
        "Relationship",
        Id="rId1",
        Type=_REL + "/officeDocument",
        Target="word/document.xml",
    )
    etree.SubElement(
        links, "Relationship", Id="rId1", Type=_REL + "/footer", Target="footer.xml"
    )
    buf = BytesIO()
    with ZipFile(buf, "w", ZIP_DEFLATED) as archive:
        for path, obj, mime in (
            ("document", doc, "document.main"),
            ("footer", footer, "footer"),
        ):
            entry = f"word/{path}.xml"
            etree.SubElement(
                content,
                "Override",
                PartName="/" + entry,
                ContentType=f"application/vnd.openxmlformats-officedocument.wordprocessingml.{mime}+xml",
            )
            archive.writestr(entry, _xml(obj))
        archive.writestr("[Content_Types].xml", _xml(content))
        archive.writestr("_rels/.rels", _xml(root))
        archive.writestr("word/_rels/document.xml.rels", _xml(links))
    return deck._stable_package(buf.getvalue())


def document(project, view, pages, headers, refs):
    ns = {"w": _W[1:-1], "r": _REL}
    doc = etree.Element(_W + "document", nsmap=ns)
    body = _node(doc, "body")
    cover = pages[0] if pages[0]["cover"] else {}
    _paragraph(
        body,
        cover.get("title", project["name"]),
        size=39,
        bold=True,
        keep=True,
        after=130,
    )
    if cover.get("summary"):
        _paragraph(body, cover["summary"], size=23, color=_MUTED, keep=True)
    _paragraph(
        body, f"待复核    /    修订 {project['rev']}", color=_ACCENT, size=19, keep=True
    )
    last_section = ""
    for page in pages:
        if page["cover"]:
            continue
        if page["section"] and page["section"] != last_section:
            last_section = page["section"]
            _paragraph(
                body,
                last_section,
                size=23,
                bold=True,
                color=_ACCENT,
                before=205,
                keep=True,
                level=0,
            )
        _paragraph(
            body, page["title"], size=28, bold=True, keep=True, before=160, level=1
        )
        for text in (page["summary"], page["scope"]):
            if text:
                _paragraph(
                    body,
                    text,
                    color=_MUTED if text == page["scope"] else _INK,
                    keep=True,
                )
        if page["rows"]:
            fields = [k for k in headers if any(k in r for r in page["rows"])]
            units = {
                "label": 15,
                "status": 10,
                "before": 16,
                "after": 16,
                "result": 26,
                "why": 37,
            }
            _table(
                body,
                [headers[k] for k in fields],
                ([row.get(k, "") for k in fields] for row in page["rows"]),
                [units[k] for k in fields],
            )
        for title, data, captions, widths in (
            ("关系", page["edges"], ["阶段", "起点", "关系", "终点"], [15, 28, 29, 28]),
            (
                "图表数据",
                page["points"],
                ["图题", "类别", "数值", "单位"],
                [34, 34, 20, 12],
            ),
        ):
            if data:
                _paragraph(
                    body,
                    title,
                    size=21,
                    color=_ACCENT,
                    bold=True,
                    before=140,
                    keep=True,
                )
                _table(body, captions, [r[:4] for r in data], widths)
        for value in page["limits"]:
            _paragraph(body, value, color="9B3F1C", before=100)
        for label, value in page["extra"]:
            _paragraph(body, label + "    " + value)
        tokens = [
            token for token, t in view["trace"].items() if t["page"] == page["number"]
        ]
        sources = refs(view, tokens)
        if sources:
            _paragraph(body, "依据    " + sources, size=17, color=_MUTED, before=115)
    section = _node(body, "sectPr")
    _node(section, "footerReference", type="default").set("{" + _REL + "}id", "rId1")
    _node(section, "pgSz", w=11906, h=16838)
    _node(
        section,
        "pgMar",
        top=1080,
        right=1080,
        bottom=1080,
        left=1080,
        header=475,
        footer=475,
        gutter=0,
    )
    footer = etree.Element(_W + "ftr", nsmap=ns)
    line = _paragraph(
        footer, project["name"] + "    /    待复核     ·     ", size=17, color=_MUTED
    )
    _node(line, "fldSimple", instr="PAGE")
    return _package(doc, footer)
