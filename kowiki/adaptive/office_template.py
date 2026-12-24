"""Optional native Office export. An approved blank form never becomes an input to the model.

Each binding replaces an entire text box, table cell, paragraph or spreadsheet cell.
Unapproved old values are cleared. Template bytes and approval must refer to the same
immutable file. This module has no path lookup, persistence, expression or model API.
"""

from __future__ import annotations

import math
import posixpath
import re
from copy import copy, deepcopy
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from lxml import etree

from ..ontology import require, text
from ..registry import digest
from ..source_documents import A, P, R, W
from ..sources import fingerprint, inspect_package
from ..workspace import model

_MAIN = {"pptx": "ppt/presentation.xml", "docx": "word/document.xml", "xlsx": "xl/workbook.xml"}
_PARTS = {
    "pptx": r"ppt/(?:presentation|slides/slide\d+|slideMasters/slideMaster\d+|slideLayouts/slideLayout\d+|theme/theme\d+|tableStyles)\.xml",
    "docx": r"word/(?:document|styles|numbering|theme/theme\d+)\.xml",
}
_REL = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_CT = "{http://schemas.openxmlformats.org/package/2006/content-types}"
_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
_REJECT = {
    "AlternateContent",
    "blip",
    "pic",
    "graphicDataProxy",
    "oleObj",
    "object",
    "control",
    "activeX",
    "hlinkClick",
    "hlinkHover",
    "hyperlink",
    "subDoc",
    "altChunk",
    "pict",
    "drawing",
    "dataBinding",
    "sdt",
    "del",
    "delText",
    "ins",
    "moveFrom",
    "moveTo",
    "fldChar",
    "instrText",
    "fldSimple",
    "footnoteReference",
    "endnoteReference",
    "embeddedFontLst",
    "oMath",
    "customXml",
}
_DROP = {
    "extLst",
    "custDataLst",
    "custShowLst",
    "notesMasterIdLst",
    "handoutMasterIdLst",
    "timing",
    "transition",
    "headerReference",
    "footerReference",
    "bookmarkStart",
    "bookmarkEnd",
    "commentReference",
    "commentRangeStart",
    "commentRangeEnd",
    "lastRenderedPageBreak",
    "proofErr",
    "tags",
}
_WARN = {
    "pptx": "保留版式和可编辑图形，清除母版及版式中的文字、备注和旧文档属性。",
    "docx": "保留段落、表格与文字样式，移除页眉、页脚、批注和旧文档属性。",
    "xlsx": "保留单元格格式、合并区域与行列尺寸，工作表改用中性名称，不复制批注或命名区域。",
}


def _xml(z, name):
    require(z.getinfo(name).file_size <= 12 * 1024**2, "单个模板部件过大，请拆分")
    parser = etree.XMLParser(
        no_network=True, resolve_entities=False, load_dtd=False, remove_comments=True, remove_pis=True
    )
    root = etree.fromstring(z.read(name), parser)
    require(not root.getroottree().docinfo.doctype, "模板不能含自定义实体")
    return root


def _secure(z):
    """Check every relationship, even in discarded parts, before opening any Office reader."""
    for name in z.namelist():
        path = name.casefold()
        require(
            not name.startswith("/")
            and "\\" not in name
            and ".." not in name.split("/")
            and not re.search(
                r"/(?:media|embeddings|activex|externallinks|connections|querytables|charts)/", path
            )
            and (not path.endswith(".bin") or "/printersettings/" in path)
            and not path.endswith((".exe", ".com", ".dll", ".js", ".vbs", ".ps1")),
            "模板含图片、嵌入文件或不受支持的部件，请先提供无旧图、无宏的原生模板",
        )
        if path.endswith(".rels"):
            for rel in _xml(z, name):
                target = rel.get("Target", "")
                require(
                    rel.get("TargetMode", "Internal").lower() == "internal"
                    and target
                    and not target.startswith("//")
                    and not re.search(r"[:\\%\x00-\x1f]", target)
                    and rel.get("Type", "").rsplit("/", 1)[-1]
                    not in {
                        "hyperlink",
                        "externalLink",
                        "externalLinkPath",
                        "oleObject",
                        "package",
                        "attachedTemplate",
                    },
                    "模板含外部关系或链接，请断开后重新上传",
                )
    types = _xml(z, "[Content_Types].xml")
    require(
        all("macroenabled" not in part.get("ContentType", "").lower() for part in types),
        "模板不支持宏",
    )


def _clean(root, master=False):
    """Strip non-rendering metadata. Reject hidden or dynamic content instead of silently approving it."""
    for node in list(root.iter()):
        tag = etree.QName(node).localname
        if tag == "AlternateContent" and all(
            child.tag == P + "transition" for branch in node for child in branch
        ):
            # LibreOffice writes a redundant transition choice even on static slides.
            node.getparent().remove(node)
            continue
        require(
            tag not in _REJECT
            and (
                tag not in {"vanish", "webHidden", "specVanish"}
                or node.get(W + "val", "on").lower() in ("false", "0", "off")
            )
            and node.get("hidden", "").lower() not in ("true", "1", "on")
            and node.get("show", "").lower() not in ("false", "0", "off"),
            "模板含隐藏内容、动态域、图像或修订，请先清理",
        )
        if tag in _DROP or (master and tag == "fld"):
            node.getparent().remove(node)
            continue
        require(tag != "fld", "请将页面中的动态域替换为普通文字")
        # Word renders list labels and symbols from attributes, outside the paragraph's runs.
        # A custom list prefix can contain an old answer even after every text run is cleared.
        if node.tag == W + "lvlText":
            literal = re.sub(r"%[1-9]", "", node.get(W + "val", ""))
            require(not re.search(r"\w", literal), "请将自定义编号文字改为正文后重新绑定")
        if node.tag == A + "buChar":
            require(len(node.get("char", "")) <= 1, "请先清除自定义项目符号文字")
        if master and node.tag == A + "t":
            node.text = ""
        if node.tag not in (A + "t", W + "t", A + "tableStyleId"):
            require(not text(node.text), "模板包含未识别的正文，请清理后重试")
        if node.tag == A + "tableStyleId":
            require(re.fullmatch(r"[{}0-9A-Fa-f-]{32,38}", node.text or ""), "表格样式标识无效")
        node.tail = None
        for attr in list(node.attrib):
            key = etree.QName(attr).localname
            if key in ("descr", "title", "author", "matchingName", "userDrawn") or key.startswith("rsid"):
                del node.attrib[attr]
            elif attr == "name":
                node.set(attr, "Shape " + node.get("id", "") if tag == "cNvPr" else "Office")
    return root


def _parts(z, fmt):
    """Build a new OPC package from supported parts only. Never copy arbitrary ZIP entries."""
    parts = {}
    for name in z.namelist():
        if re.fullmatch(_PARTS[fmt], name):
            master = "/slideMasters/" in name or "/slideLayouts/" in name
            parts[name] = _clean(_xml(z, name), master)
    targets = {}
    for name in ["", *parts]:
        folder, base = posixpath.split(name)
        path = posixpath.join(folder, "_rels", base + ".rels")
        if path not in z.NameToInfo:
            continue
        rels = etree.Element(_REL + "Relationships", nsmap={None: _REL[1:-1]})
        for rel in _xml(z, path):
            target = posixpath.normpath(posixpath.join(folder, rel.get("Target"))).lstrip("/")
            if target not in parts:
                continue
            key, relation = rel.get("Id"), rel.get("Type", "")
            require(
                key
                and (name, key) not in targets
                and relation.startswith(R[1:-1] + "/")
                and relation.rsplit("/", 1)[-1]
                in {
                    "officeDocument",
                    "slide",
                    "slideMaster",
                    "slideLayout",
                    "tableStyles",
                    "theme",
                    "styles",
                    "numbering",
                },
                "模板关系无效",
            )
            targets[name, key] = target
            etree.SubElement(rels, _REL + "Relationship", Id=key, Type=relation, Target="/" + target)
        if len(rels):
            parts[path] = rels
    require(("", _MAIN[fmt]) in {(part, dest) for (part, _), dest in targets.items()}, "模板缺少主文档关系")
    content = etree.Element(_CT + "Types", nsmap={None: _CT[1:-1]})
    for suffix, mime in (
        ("rels", "application/vnd.openxmlformats-package.relationships+xml"),
        ("xml", "application/xml"),
    ):
        etree.SubElement(content, _CT + "Default", Extension=suffix, ContentType=mime)
    for part in _xml(z, "[Content_Types].xml"):
        path = part.get("PartName", "").lstrip("/")
        if path in parts:
            mime = part.get("ContentType", "")
            require(mime.startswith("application/vnd.openxmlformats-officedocument."), "不支持此模板部件")
            etree.SubElement(content, _CT + "Override", PartName="/" + path, ContentType=mime)
    parts["[Content_Types].xml"] = content
    return parts, targets


def _package(parts):
    buf = BytesIO()
    with ZipFile(buf, "w") as out:
        for name, root in sorted(parts.items()):
            raw = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)
            out.writestr(ZipInfo(name), raw, compress_type=ZIP_DEFLATED)
    return buf.getvalue()


def _powerpoint(parts, targets):
    main = _MAIN["pptx"]
    slides = parts[main].findall(f"./{P}sldIdLst/{P}sldId")
    ordered = [targets.get((main, slide.get(R + "id"))) for slide in slides]
    known = {name for name in parts if name.startswith("ppt/slides/slide")}
    require(set(ordered) == known and len(ordered) == len(known), "模板含隐藏或未登记页面")
    for n, path in enumerate(ordered, 1):
        root = parts[path]
        for shape in root.iter(P + "sp", P + "graphicFrame"):
            meta = shape.find(f"*/{P}cNvPr")
            require(meta is not None and meta.get("id", "").isdigit(), "图元标识缺失")
            sid = meta.get("id")
            if shape.tag == P + "sp":
                body = shape.find(P + "txBody")
                if body is not None:
                    yield f"slide:{n}/shape:{sid}", f"第 {n} 页 · 文本框 {sid}", "shape", body
                continue
            table = shape.find(f".//{A}tbl")
            require(table is not None, "本版正式模板仅接受原生表格和文字形状")
            for r, row in enumerate(table.iterchildren(A + "tr"), 1):
                for c, cell in enumerate(row.iterchildren(A + "tc"), 1):
                    body = cell.find(A + "txBody")
                    if body is not None and not any(
                        cell.get(k) in ("1", "true") for k in ("vMerge", "hMerge")
                    ):
                        yield (
                            f"slide:{n}/table:{sid}/R{r}C{c}",
                            f"第 {n} 页 · 表 {sid} · {r} 行 {c} 列",
                            "cell",
                            body,
                        )


def _word(parts):
    root = parts[_MAIN["docx"]]
    for n, para in enumerate(root.iter(W + "p"), 1):
        cell = next(para.iterancestors(W + "tc"), None) is not None
        yield (
            f"paragraph:{n}",
            f"第 {n} 段" + (" · 表格内" if cell else ""),
            "cell" if cell else "paragraph",
            para,
        )


def _words(node, word):
    ps = [node] if word else node.iterchildren(A + "p")
    return "\n".join(
        "".join(
            n.text or "" if n.tag in (W + "t", A + "t") else "\t" if n.tag == W + "tab" else "\n"
            for n in p.iter(W + "t", A + "t", W + "tab", W + "br", A + "br")
            if not (n.tag == W + "tab" and n.getparent().tag != W + "r")
            and not (n.tag == W + "br" and n.get(W + "type") in ("page", "column"))
        )
        for p in ps
    )


def _replace(body, value, word):
    """Keep the first run's style and paragraph formatting. Remove every previous run."""
    ns = W if word else A
    p = body if word else body.find(A + "p")
    if p is None:
        p = etree.SubElement(body, A + "p")
    props = p.find(f".//{ns}rPr")
    breaks = [deepcopy(br) for br in p.iter(W + "br") if br.get(W + "type") in ("page", "column")]
    if not word:
        if props is None and (end := p.find(A + "endParaRPr")) is not None:
            props = deepcopy(end)
            props.tag = A + "rPr"
        for other in body.findall(A + "p")[1:]:
            body.remove(other)
    for child in list(p):
        if child.tag != ns + "pPr":
            p.remove(child)
    for n, line in enumerate(value.split("\n")):
        if n and not word:
            etree.SubElement(p, A + "br")
        run = etree.SubElement(p, ns + "r")
        if props is not None:
            run.append(deepcopy(props))
        if n and word:
            etree.SubElement(run, W + "br")
        node = etree.SubElement(run, ns + "t")
        if word:
            node.set(_SPACE, "preserve")
        node.text = line
    if breaks:
        etree.SubElement(p, W + "r").extend(breaks)


def _excel(z, raw):
    """Create a fresh workbook. The source shared string table is never copied."""
    from openpyxl import Workbook, load_workbook
    from openpyxl.cell.cell import MergedCell
    from openpyxl.styles.numbers import BUILTIN_FORMATS
    from openpyxl.utils import range_boundaries

    merged, count = 0, 0
    for name in z.namelist():
        if not re.fullmatch(r"xl/worksheets/sheet\d+\.xml", name):
            continue
        sheet = _xml(z, name)
        for elem in sheet.iter():
            tag = etree.QName(elem).localname
            require(
                tag not in ("f", "formula", "formula1", "formula2", "drawing", "hyperlink", "tableParts")
                and elem.get("hidden") not in ("1", "true")
                and elem.get("zeroHeight") not in ("1", "true"),
                "请先清除模板中的公式、隐藏行列、外链或动态表格",
            )
            if tag == "c":
                count += 1
                require(count <= 20000, "请按用途拆分超过两万个区域的模板")
            if tag == "mergeCell":
                a, b, c, d = range_boundaries(elem.get("ref"))
                merged += (c - a + 1) * (d - b + 1)
                require(merged <= 50000, "请缩小合并单元格范围")
    src = load_workbook(BytesIO(raw), keep_links=False)
    dest = Workbook()
    dest.remove(dest.active)
    slots = {}
    for n, ws in enumerate(src.worksheets, 1):
        require(ws.sheet_state == "visible", "请先删除隐藏工作表")
        out = dest.create_sheet(f"Sheet{n}")
        out.sheet_format = copy(ws.sheet_format)
        out.freeze_panes = ws.freeze_panes
        out.sheet_view.showGridLines = ws.sheet_view.showGridLines
        for row, options in ws.row_dimensions.items():
            out.row_dimensions[row].height = options.height
        for col, options in ws.column_dimensions.items():
            x = out.column_dimensions[col]
            x.width, x.min, x.max = options.width, options.min, options.max
        for src_cell in ws._cells.values():
            if isinstance(src_cell, MergedCell):
                continue
            require(src_cell.data_type != "f" and src_cell.hyperlink is None, "请先删除公式或超链接")
            fmt = src_cell.number_format
            require(
                fmt in BUILTIN_FORMATS.values() or re.fullmatch(r"[0#.,%? ymdhs:/\-]+", fmt, re.IGNORECASE),
                "请将带文字或隐藏数值的单元格格式改为标准格式",
            )
            address = src_cell.coordinate
            cell = out[address]
            for attr in ("font", "fill", "border", "alignment", "number_format"):
                setattr(cell, attr, copy(getattr(src_cell, attr)))
            slots[f"sheet:{n}/cell:{address}"] = (f"第 {n} 张表 · {address}", "cell", src_cell.value, cell)
        for block in ws.merged_cells.ranges:
            out.merge_cells(str(block))
    src.close()

    def save(values, fixed):
        for key, (_, _, old, cell) in slots.items():
            value = old if key in fixed else values.get(key, "")
            # Preserve leading zeros and formula-like text as literal text, including '='.
            cell.value = "" if value is None else value
            if isinstance(cell.value, str):
                cell.data_type = "s"
        result = BytesIO()
        dest.save(result)
        # Strip the timestamps and author injected by the writer for stable re-exports.
        with ZipFile(result) as fresh:
            parts = {name: _xml(fresh, name) for name in fresh.namelist()}
        parts["docProps/core.xml"].clear()
        return _package(parts)

    return slots, save


def _document(z, fmt):
    parts, targets = _parts(z, fmt)
    word = fmt == "docx"
    slots, covered = {}, set()
    entries = _word(parts) if word else _powerpoint(parts, targets)
    for key, label, kind, body in entries:
        require(key not in slots, "模板中存在重名区域，请修改后重新绑定")
        slots[key] = (label, kind, _words(body, word), body)
        covered.update(body.iter(A + "t", W + "t"))
    # Even in master, orphan or extension parts, never retain an unlisted text run.
    for root in parts.values():
        for node in root.iter(A + "t", W + "t"):
            if node not in covered:
                node.text = ""

    def save(values, fixed):
        for key, (_, _, _, node) in slots.items():
            if key not in fixed:
                _replace(node, values.get(key, ""), word)
        return _package(parts)

    return slots, save


def _open(raw, ext):
    fmt = str(ext).lower().lstrip(".")
    require(fmt in _MAIN and isinstance(raw, bytes), "正式模板支持 PPTX、DOCX 或 XLSX 文件")
    inspect_package(raw, "." + fmt)
    try:
        with ZipFile(BytesIO(raw)) as z:
            _secure(z)
            slots, save = _excel(z, raw) if fmt == "xlsx" else _document(z, fmt)
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("模板结构不完整，请另存为标准 Office 文件") from exc
    require(0 < len(slots) <= 20000, "请提供包含可编辑区域的模板，超过两万个区域请按用途拆分")
    areas = [
        {"id": key, "label": label, "kind": kind, "text": "" if value in (None, "") else model.display(value)}
        for key, (label, kind, value, _) in slots.items()
    ]
    return {"sha": digest(raw), "format": fmt, "regions": areas, "warnings": [_WARN[fmt]]}, save


def inspect(raw, ext):
    """List visible native regions. Inspection never grants permission to retain any content."""
    return _open(raw, ext)[0]


def _results(p):
    require(not (p["fields"].keys() & p["records"].keys()), "本次结果存在重复来源键，无法唯一定位")
    facts = model.resolve(p)["facts"]
    result = {}
    for key, fact in facts.items():
        value = fact.get("value")
        if type(value) not in (str, int, float, bool, type(None)) or fact.get("kind") == "mapping":
            continue
        if isinstance(value, float) and not math.isfinite(value):
            continue
        path = model.ancestors(facts, [key])
        if value is None or any(facts[k].get("pending") for k in path):
            status = "pending"
        elif value == "":
            status = "empty"
        elif all(facts[k].get("verified") for k in path):
            status = "linked"
        else:
            status = "review"
        result[key] = {
            "key": key,
            "label": fact.get("label") or key,
            "scope": fact.get("scope", ""),
            "value": value,
            "status": status,
            "path": path,
        }
    return result


def choices(p):
    """A binding uses a current result key. Labels are descriptive, never used to guess a match."""
    return list(_results(p).values())


def _value(result, fmt):
    value = result["value"]
    if result["status"] == "pending":
        value = "待核" if value in (None, "") else "待核 · " + model.display(value)
    elif fmt != "xlsx" and value != "":
        value = model.display(value)
    if isinstance(value, str):
        value = value.replace("\r\n", "\n").replace("\r", "\n")
        require(
            len(value) <= 32767 and not re.search(r"[\x00-\x08\x0b-\x1f]", value),
            "结果过长或含不支持的控制字符，请先整理",
        )
    return value


def render(raw, ext, p, spec):
    """Fill a separately approved form. Return a new file and a read-back receipt."""
    require(isinstance(spec, dict) and spec.get("approved") is True, "请明确批准本次正式模板及固定内容")
    require(
        isinstance(raw, bytes) and spec.get("sha") == digest(raw),
        "模板与确认版本不一致，请重新检查区域和绑定",
    )
    bindings, fixed = spec.get("bindings"), spec.get("fixed")
    require(
        isinstance(bindings, dict) and bindings and all(text(k) and text(v) for k, v in bindings.items()),
        "请按位置指定当前结果的唯一来源键",
    )
    require(
        isinstance(fixed, list) and all(text(k) for k in fixed) and len(set(fixed)) == len(fixed),
        "请逐项列出获准保留的固定区域",
    )
    require(not set(bindings).intersection(fixed), "同一区域不能同时作为固定与填充内容")
    info, save = _open(raw, ext)
    old = {r["id"]: r["text"] for r in info["regions"]}
    require(set(bindings).union(fixed) <= old.keys(), "模板区域不存在，请重新选择")
    results = _results(p)
    require(set(bindings.values()) <= results.keys(), "指定的业务结果不存在或不是单值，不能改用历史内容")
    values = {k: _value(results[source], info["format"]) for k, source in bindings.items()}
    require(
        sum(len(str(v).encode("utf-8")) for v in values.values()) <= 8 * 1024**2,
        "填充内容超过 8 MiB，请按用途分批导出",
    )
    output = save(values, set(fixed))
    checked = inspect(output, ext)
    after = {r["id"]: r["text"] for r in checked["regions"]}
    require(old.keys() == after.keys(), "模板回读时区域发生变化，已停止交付")
    for k, previous in old.items():
        expected = previous if k in fixed else values.get(k, "")
        require(after[k] == (model.display(expected) if expected != "" else ""), f"模板区域 {k} 回读不一致")
    trace = [{"region": k, **results[key], "value": values[k]} for k, key in bindings.items()]
    report = {
        "sha": info["sha"],
        "format": info["format"],
        "outputSha": digest(output),
        "trace": trace,
        "fixed": fixed,
        "cleared": [k for k in old if k not in fixed and k not in bindings],
        "warnings": [*info["warnings"], "请核对排版与换行，待核或未评审结果不代表已批准。"],
        "resultDigest": fingerprint(trace),
    }
    return output, report
