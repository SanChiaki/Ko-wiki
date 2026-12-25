"""Read bounded native document structures. Never run embedded content or follow external links."""

from __future__ import annotations

import os
import posixpath
import shutil
import subprocess
from collections import Counter
from io import BytesIO
from zipfile import ZipFile

from lxml import etree

from .ontology import require, text
from .source_grids import assemble

P = "{http://schemas.openxmlformats.org/presentationml/2006/main}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


DOCUMENTS = ("slides", "pages", "paragraphs", "lines")


def passages(data, *, include_tables=True, include_text=True):
    """Return the smallest independently citable text units, without synthetic spatial joins."""
    if "shapes" in data:
        for page in data["shapes"]:
            for item in page:
                if include_text and text(item.get("text")):
                    yield item["location"], item["text"]
                elif include_tables and item["kind"] == "table":
                    loc = item["location"]
                    for i, row in enumerate(data["native"][loc], 1):
                        for j, v in enumerate(row, 1):
                            if text(v):
                                yield f"{loc}/R{i}C{j}", v
    elif include_text:
        for kind in DOCUMENTS:
            for n, value in enumerate(data.get(kind, ()), 1):
                if text(value):
                    yield f"{kind[:-1]}:{n}", value


def _xml(z, path):
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
    root = etree.fromstring(z.read(path), parser)
    require(not root.getroottree().docinfo.doctype, "不支持自定义 XML 实体")
    return root


def word(raw):
    with ZipFile(BytesIO(raw)) as z:
        root = _xml(z, "word/document.xml")
    return {"paragraphs": ["".join(n.text or "" for n in p.iter(W + "t")) for p in root.iter(W + "p")]}


def pdf(raw):
    # Dsh deployments can decode pages without Poppler. Respect an explicit host opt-out.
    mode = os.getenv("KOWIKI_BUILDER_PDF")
    if mode in (None, "pdfium") or (mode == "1" and os.getenv("KOWIKI_MODEL_PROVIDER") == "dsh"):
        from .source_pdf import decode

        return decode(raw)
    exe = shutil.which("pdftotext")
    require(exe and os.getenv("KOWIKI_BUILDER_PDF") == "1", "宿主未开启 PDF 文本解析，请改用 Word 或导出文本")
    require(raw.startswith(b"%PDF-"), "PDF 文件无效")
    try:
        result = subprocess.run(
            [exe, "-f", "1", "-l", "601", "-enc", "UTF-8", "-", "-"],
            input=raw,
            capture_output=True,
            timeout=20,
            check=True,
        )
        pages = result.stdout.decode().rstrip("\f").split("\f")
        require(len(pages) <= 600 and len(result.stdout) <= 10 * 1024**2, "请将 PDF 拆分成较小的章节")
        return {"pages": pages}
    except (subprocess.SubprocessError, OSError, UnicodeError) as exc:
        raise ValueError("无法读取 PDF 文本，请核对文件或先做文字识别") from exc


def _slides(z, *, with_paths=False):
    """Resolve the presentation's actual slide order, not ZIP filenames."""
    main = _xml(z, "ppt/presentation.xml")
    rels = _xml(z, "ppt/_rels/presentation.xml.rels")
    paths = {}
    for rel in rels:
        if rel.get("Type", "").endswith("/slide") and rel.get("TargetMode", "Internal") == "Internal":
            path = posixpath.normpath(posixpath.join("ppt", rel.get("Target", ""))).lstrip("/")
            require(path.startswith("ppt/slides/") and path.endswith(".xml"), "幻灯片引用无效")
            paths[rel.get("Id")] = path
    seen = set()
    for part in main.findall(f"./{P}sldIdLst/{P}sldId"):
        path = paths.get(part.get(R + "id"))
        require(path and path not in seen, "幻灯片位置无效或重复")
        seen.add(path)
        slide = _xml(z, path)
        tree = slide.find(f"./{P}cSld/{P}spTree")
        require(tree is not None, "未找到原生幻灯片")
        yield (path, tree) if with_paths else tree


def _words(node):
    # Paragraphs and soft breaks belong to the same shape. Never join text across shapes here.
    return "\n".join(
        "".join("\v" if n.tag == A + "br" else (n.text or "") for n in para.iter(A + "t", A + "br"))
        for para in node.iter(A + "p")
    )


def _table(element):
    rows, merged = [], []
    for n, tr in enumerate(element.iter(A + "tr"), 1):
        row = []
        for j, cell in enumerate(tr.iterchildren(A + "tc"), 1):
            row.append(_words(cell) or None)
            if cell.attrib:
                spans = {k: cell.get(k) for k in ("gridSpan", "rowSpan") if int(cell.get(k, "1")) > 1}
                spans.update({k: cell.get(k) for k in ("hMerge", "vMerge") if cell.get(k) in ("true", "1")})
                if spans:
                    merged.append({"cell": f"R{n}C{j}", **spans})
        rows.append(row)
    return rows, merged


def _geometry(node):
    transform = node.find("{*}xfrm")
    if transform is None:
        transform = node.find("*/{*}xfrm")
    if transform is None:
        return {}
    # EMU coordinates are local to the containing group. Keep the group transform too.
    return {
        "transform": {
            **dict(transform.attrib),
            **{etree.QName(tag).localname: dict(tag.attrib) for tag in transform if isinstance(tag.tag, str)},
        }
    }


def _page(tree, page, native, pieces):
    shapes, body, seen = [], [], Counter()
    tables, title = [], ""
    kinds = {
        P + "sp": "shape",
        P + "grpSp": "group",
        P + "cxnSp": "connector",
        P + "pic": "picture",
        P + "graphicFrame": "graphic",
    }

    def walk(group, parent=None):
        nonlocal title
        for node in group:
            if node.tag not in kinds:
                continue
            meta = node.find(f"*/{P}cNvPr")
            require(meta is not None and meta.get("id", "").isdigit(), "图元缺少原始编号")
            sid = int(meta.get("id"))
            seen[sid] += 1
            suffix = str(sid) + (f"-{seen[sid]}" if seen[sid] > 1 else "")
            kind = kinds[node.tag]
            table = node.find(f".//{A}tbl") if kind == "graphic" else None
            if table is not None:
                kind = "table"
            location = f"slide:{page}/{'table' if kind == 'table' else 'shape'}:{suffix}"
            item = {
                "location": location,
                "kind": kind,
                "id": sid,
                "name": meta.get("name", ""),
                **_geometry(node),
            }
            if parent:
                item["parent"] = parent
            if meta.get("descr"):
                item["description"] = meta.get("descr")
            shapes.append(item)
            if kind == "group":
                walk(node, location)
            elif kind == "connector":
                for attr, tag in (("start", "stCxn"), ("end", "endCxn")):
                    endpoint = node.find(f".//{A}{tag}")
                    if endpoint is not None and endpoint.get("id", "").isdigit():
                        item[attr] = int(endpoint.get("id"))
            elif kind == "table":
                rows, merged = _table(table)
                native[location] = rows
                item.update(rows=len(rows), columns=len(rows[0]) if rows else 0)
                if merged:
                    item["merged"] = merged
                elif len(rows) > 1 and any(rows[0]) and all(len(r) == len(rows[0]) for r in rows):
                    require(len(rows[0]) <= 1600, "原生表格过宽，请按范围拆分")
                    tables.append((location, rows))
                body.extend(" | ".join(c or "" for c in row) for row in rows)
            elif kind == "shape":
                value = _words(node)
                if text(value):
                    item["text"] = value
                    body.append(value)
                    ph = node.find(f".//{P}ph")
                    is_title = ph is not None and ph.get("type") in ("title", "ctrTitle")
                    if is_title or (not title and not tables and not parent):
                        title = value.strip()

    walk(tree)
    for item in shapes:
        if item["kind"] == "connector":
            item["linked"] = all(seen[item.get(k)] == 1 for k in ("start", "end"))
    pieces.extend((page, title, loc, rows) for loc, rows in tables)
    return "\n".join(body), shapes


def presentation(raw):
    """Retain plain slides for historical quotation, plus input-only native projections."""
    native, pieces, slides, shapes = {}, [], [], []
    with ZipFile(BytesIO(raw)) as z:
        for page, tree in enumerate(_slides(z), 1):
            body, items = _page(tree, page, native, pieces)
            slides.append(body)
            shapes.append(items)
    return {"slides": slides, "shapes": shapes, "native": native, **assemble(pieces)}
