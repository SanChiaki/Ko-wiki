"""Enumerate addressable figures in authorized documents. No external relationships or Office execution."""

from __future__ import annotations

import posixpath
from io import BytesIO
from zipfile import ZipFile

from PIL import Image, ImageOps

from ...ontology import require
from ...registry import digest
from ...source_documents import A, P, R, W, _slides, _xml
from ...sources import STUDY_IMAGES, column, fingerprint, inspect_package

SHEET = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
DRAW = "{http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing}"
SUPPORTED = {".pptx", ".docx", ".xlsx", ".pdf", *STUDY_IMAGES}


def _links(z, part, kind):
    """Resolve only the explicitly referenced local part, never every image in the ZIP."""
    folder, leaf = posixpath.split(part)
    rels = posixpath.join(folder, "_rels", leaf + ".rels")
    if rels not in z.NameToInfo:
        return {}
    entries = {}
    for rel in _xml(z, rels):
        if not rel.get("Type", "").endswith("/" + kind) or rel.get("TargetMode", "Internal") != "Internal":
            continue
        name = posixpath.normpath(posixpath.join(folder, rel.get("Target", ""))).lstrip("/")
        if name.startswith(part.split("/")[0] + "/") and name in z.NameToInfo:
            require(rel.get("Id") not in entries, "Office 引用编号重复")
            entries[rel.get("Id")] = name
    return entries


def _hidden(node):
    for item in (node, *node.iterancestors()):
        if item.tag in (W + "del", W + "moveFrom") or item.find(f"./{W}rPr/{W}vanish") is not None:
            return True
        if item.tag not in {P + "pic", P + "sp", P + "grpSp", DRAW + "pic", DRAW + "sp", DRAW + "grpSp"}:
            continue
        meta = item.find("./*/{*}cNvPr")
        if meta is not None and meta.get("hidden") in ("true", "1"):
            return True
    return False


def _pictures(images, part, parent, where, label, nearby):
    for n, blip in enumerate(parent.iter(A + "blip"), 1):
        if parent.tag == W + "p" and next(blip.iterancestors(W + "p"), None) is not parent:
            continue
        if _hidden(blip):
            continue
        file = images.get(blip.get(R + "embed"))
        row = {
            "where": where,
            "kind": "picture",
            "label": f"{label} · 图 {n}",
            "nearby": nearby[:300],
            "number": n,
        }
        if not file or not file.startswith(part.split("/")[0] + "/media/"):
            yield {**row, "blocked": "外链或无可读的内嵌图片"}
            continue
        crop = blip.getparent().find(A + "srcRect")
        try:
            clip = [int(crop.get(key, 0)) for key in "ltrb"] if crop is not None else [0] * 4
        except ValueError:
            yield {**row, "blocked": "无法核对图片裁剪范围"}
            continue
        # Office crops can extend outside the original. Never send cropped-away pixels.
        if (
            any(not 0 <= v < 100000 for v in clip)
            or clip[0] + clip[2] >= 100000
            or clip[1] + clip[3] >= 100000
        ):
            yield {**row, "blocked": "图片裁剪范围不受支持"}
            continue
        yield {**row, "part": file, "clip": clip}


def _unsupported(node, where, label):
    """Native charts and legacy drawings require a rendered export, even if the file has text."""
    for shape in node.iter(A + "graphicData", "{urn:schemas-microsoft-com:vml}imagedata"):
        if _hidden(shape):
            continue
        if node.tag == W + "p" and next(shape.iterancestors(W + "p"), None) is not node:
            continue
        if shape.tag == A + "graphicData" and (
            shape.get("uri", "").endswith("/picture") or shape.find(".//" + A + "blip") is not None
        ):
            continue
        yield {
            "where": where,
            "kind": "graphic",
            "label": label + " · 原生图形",
            "blocked": "图表、SmartArt 或旧式图形需要导出 PDF 或截图复核",
        }


def _office(z, ext, parsed, held):
    if ext == ".pptx":
        for page, (part, tree) in enumerate(_slides(z, with_paths=True), 1):
            where = f"slide:{page}"
            if where in held or tree.getroottree().getroot().get("show") in ("0", "false"):
                continue
            text = parsed["slides"][page - 1]
            yield from _pictures(_links(z, part, "image"), part, tree, where, f"第 {page} 页", text)
            items = parsed["shapes"][page - 1]
            if any(it["kind"] == "connector" for it in items):
                yield {
                    "where": where,
                    "kind": "layout",
                    "page": page,
                    "label": f"第 {page} 页 · 原生连线布局",
                    "nearby": text[:300],
                }
            if any(it["kind"] == "graphic" for it in items):
                yield {
                    "where": where,
                    "kind": "graphic",
                    "label": f"第 {page} 页 · 原生图表",
                    "blocked": "图表或 SmartArt 需要原页 PDF 或截图复核",
                }
    elif ext == ".docx":
        part = "word/document.xml"
        images = _links(z, part, "image")
        for n, para in enumerate(_xml(z, part).iter(W + "p"), 1):
            where = f"paragraph:{n}"
            if where in held:
                continue
            label = f"第 {n} 段"
            yield from _pictures(images, part, para, where, label, parsed["paragraphs"][n - 1])
            yield from _unsupported(para, where, label)
    elif ext == ".xlsx":
        part = "xl/workbook.xml"
        sheets = _links(z, part, "worksheet")
        for sheet in _xml(z, part).iter(SHEET + "sheet"):
            path = sheets.get(sheet.get(R + "id"))
            name = sheet.get("name")
            if (
                not path
                or sheet.get("state", "visible") != "visible"
                or any(x.startswith(name + "!") for x in held)
            ):
                continue
            rels = _links(z, path, "drawing")
            for drawing in _xml(z, path).iter(SHEET + "drawing"):
                file = rels.get(drawing.get(R + "id"))
                if not file:
                    continue
                images = _links(z, file, "image")
                for anchor in _xml(z, file):
                    start = anchor.find(DRAW + "from")
                    if start is None:
                        continue
                    i, j = (int(start.findtext(DRAW + k, "-1")) for k in ("row", "col"))
                    if not (0 <= i < 1048576 and 0 <= j < 16384):
                        continue
                    where = name + "!" + column(j + 1) + str(i + 1)
                    yield from _pictures(images, file, anchor, where, where, "")
                    yield from _unsupported(anchor, where, where)


def inventory(raw, ext, parsed, *, held=()):
    """Only stable parent addresses. A held page or paragraph never reaches the planner."""
    ext = parsed.get("readAs", ext)
    if ext not in SUPPORTED or "unreadable" in parsed:
        return []
    inspect_package(raw, ext)
    if ext in STUDY_IMAGES:
        rows = [] if held else [{"where": "image:1", "label": "原图", "kind": "image", "nearby": ""}]
    elif ext == ".pdf":
        pages = parsed["pages"]
        candidates = parsed.get("figurePages")
        if candidates is None:
            from ...source_pdf import decode

            candidates = decode(raw)["figurePages"]
        rows = [
            {
                "where": f"page:{i}",
                "label": f"第 {i} 页",
                "kind": "pdf",
                "page": i,
                "nearby": pages[i - 1][:300],
            }
            for i in candidates
            if f"page:{i}" not in held
        ]
    else:
        with ZipFile(BytesIO(raw)) as z:
            rows = list(_office(z, ext, parsed, set(held)))
    require(len(rows) <= 5000, "图像数量过多，请按章节拆分")
    return [{**entry, "index": n} for n, entry in enumerate(rows, 1)]


def content_key(raw, ext, parsed, images):
    """Distinguish otherwise identical study documents whose diagrams show different evidence."""
    ext = parsed.get("readAs", ext)
    if ext in STUDY_IMAGES or ext == ".pdf":
        return digest(raw)
    keys, parts = [], {}
    with ZipFile(BytesIO(raw)) as z:
        for item in images:
            if "part" in item:
                part = item["part"]
                if part not in parts:
                    parts[part] = digest(z.read(part))
                keys.append((item["where"], parts[part], item["clip"]))
            elif item["kind"] == "layout":
                keys.append((item["where"], parsed["shapes"][item["page"] - 1]))
    return fingerprint(keys) if keys else ""


def _decode(raw, clip=None):
    with Image.open(BytesIO(raw), formats=("PNG", "JPEG", "WEBP", "BMP", "TIFF", "GIF")) as im:
        require(im.width * im.height <= 24_000_000 and getattr(im, "n_frames", 1) == 1, "图片过大或包含多帧")
        image = ImageOps.exif_transpose(im).convert("RGBA")
    if clip and any(clip):
        from math import ceil

        w, h = image.size
        left, top, right, bottom = clip
        bounds = (
            ceil(w * left / 100000),
            ceil(h * top / 100000),
            w * (100000 - right) // 100000,
            h * (100000 - bottom) // 100000,
        )
        require(bounds[2] > bounds[0] and bounds[3] > bounds[1], "图片裁剪范围过小")
        image = image.crop(bounds)
    rgb = Image.new("RGB", image.size, "white")
    rgb.paste(image, mask=image.getchannel("A"))
    return rgb


def render(raw, item):
    """The item is produced by this module, never by an HTTP client or a model."""
    require(not item.get("blocked"), "这张图片无法直接读取")
    if item["kind"] == "image":
        return _decode(raw)
    if item["kind"] == "pdf":
        from ...source_pdf import decode

        return _decode(decode(raw, item["page"]))
    with ZipFile(BytesIO(raw)) as z:
        if item["kind"] == "layout":
            from .layout_view import diagram

            return diagram(z, item["page"])
        return _decode(z.read(item["part"]), item["clip"])


def png(image, box=None):
    """Normalize and strip metadata. Crops use a 0–1000 coordinate system on the full image."""
    w, h = image.size
    if box:
        require(valid_box(box), "放大范围越界")
        x, y, u, v = box
        image = image.crop((x * w // 1000, y * h // 1000, (u * w + 999) // 1000, (v * h + 999) // 1000))
    else:
        image = image.copy()
    image.thumbnail((1600, 1600), Image.Resampling.LANCZOS)
    image.info.clear()
    stream = BytesIO()
    image.save(stream, "PNG")
    require(0 < stream.tell() <= 8_000_000, "图片超出模型上限")
    return stream.getvalue()


def valid_box(value):
    return (
        type(value) is list
        and len(value) == 4
        and all(type(x) is int for x in value)
        and 0 <= value[0] < value[2] <= 1000
        and 0 <= value[1] < value[3] <= 1000
        and value[2] - value[0] >= 30
        and value[3] - value[1] >= 30
    )
