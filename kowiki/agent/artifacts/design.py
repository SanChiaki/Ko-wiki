"""Extract a small, non-executable design sample from an OOXML file.

The only strings copied are allowlisted font names, hex colours and host-owned
section IDs. Never resolve an external target, copy user text or retain media.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unicodedata
from collections import Counter
from functools import lru_cache
from io import BytesIO
from pathlib import PurePosixPath
from posixpath import dirname, join, normpath
from statistics import median
from zipfile import ZipFile

from lxml import etree

from ...ontology import require
from ...registry import digest
from ...sources import inspect_package

FONTS = {
    "微软雅黑": "Microsoft YaHei",
    "Microsoft YaHei": "Microsoft YaHei",
    "Microsoft YaHei UI": "Microsoft YaHei",
    "等线": "DengXian",
    "DengXian": "DengXian",
    "PingFang SC": "PingFang SC",
    "苹方-简": "PingFang SC",
    "黑体": "SimHei",
    "SimHei": "SimHei",
    "宋体": "SimSun",
    "SimSun": "SimSun",
    "Noto Sans CJK SC": "Noto Sans CJK SC",
    "思源黑体": "Source Han Sans SC",
    "Source Han Sans SC": "Source Han Sans SC",
    "Arial Unicode MS": "Arial Unicode MS",
}


@lru_cache(maxsize=1)
def _families():
    """Read the local font catalog once. No text from an upload reaches the command."""
    if sys.platform == "win32":
        return {"Microsoft YaHei", "SimSun", "SimHei", "DengXian"}
    fallback = (
        {"Arial Unicode MS", "PingFang SC"}
        if sys.platform == "darwin"
        else {"Noto Sans CJK SC"}
    )
    path = shutil.which("fc-list")
    if path:
        try:
            result = subprocess.run(
                [path, ":lang=zh", "family"], capture_output=True, timeout=2, check=True
            )
            families = set(
                re.split(r"[,\n]", result.stdout.decode("utf-8", errors="replace"))
            )
            if families & set(FONTS.values()):
                return families & set(FONTS.values())
        except (OSError, subprocess.SubprocessError):
            pass
    return fallback


def output_font(source=""):
    """The deployment's explicit target has priority over local font detection."""
    if fixed := os.getenv("KOWIKI_PPT_EA_FONT"):
        return fixed
    default = (
        "Arial Unicode MS"
        if sys.platform == "darwin"
        else "Noto Sans CJK SC"
        if sys.platform.startswith("linux")
        else "Microsoft YaHei"
    )
    if not source:
        return default
    installed = _families()
    for candidate in (
        source,
        default,
        "Noto Sans CJK SC",
        "Source Han Sans SC",
        "PingFang SC",
        "Microsoft YaHei",
        "Arial Unicode MS",
        "SimHei",
        "DengXian",
        "SimSun",
    ):
        if candidate in installed:
            return candidate
    return default


THEMES = {
    "blue": {
        "name": "工程蓝",
        "ink": "#142E4C",
        "accent": "#2054D6",
        "detail": "#007F75",
        "cover": "#102C52",
    },
    "jade": {
        "name": "松石绿",
        "ink": "#103D39",
        "accent": "#00695F",
        "detail": "#A54D14",
        "cover": "#073F3A",
    },
    "clay": {
        "name": "暖陶红",
        "ink": "#482E31",
        "accent": "#A44123",
        "detail": "#6B561C",
        "cover": "#532A2A",
    },
    "violet": {
        "name": "靛紫",
        "ink": "#2B2554",
        "accent": "#5840A8",
        "detail": "#007569",
        "cover": "#312A63",
    },
    "ink": {
        "name": "墨灰",
        "ink": "#202A38",
        "accent": "#374860",
        "detail": "#51515B",
        "cover": "#232C37",
    },
}


def mix(a, b, ratio):
    return "#" + "".join(
        format(
            round(int(a[k : k + 2], 16) * (1 - ratio) + int(b[k : k + 2], 16) * ratio),
            "02X",
        )
        for k in (1, 3, 5)
    )


def luminance(rgb):
    def channel(i):
        x = int(rgb[i : i + 2], 16) / 255
        return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4

    return sum(channel(i) * w for i, w in zip((1, 3, 5), (0.2126, 0.7152, 0.0722)))


def readable(rgb, limit=0.17):
    while luminance(rgb) > limit:
        rgb = mix(rgb, "#000000", 0.1)
    return rgb


def _root(zipfile, path):
    data = zipfile.read(path)
    require(len(data) <= 12 * 1024**2, "单页 XML 过大，请拆分参考稿")
    parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
    root = etree.fromstring(data, parser)
    require(not root.getroottree().docinfo.doctype, "不支持自定义 XML 实体")
    return root


def _rels(z, path):
    parent = dirname(path)
    rels = join(parent, "_rels", PurePosixPath(path).name + ".rels")
    if rels not in z.NameToInfo:
        return {}
    result = {}
    for row in _root(z, rels):
        if row.get("TargetMode", "").lower() == "external":
            continue
        target = normpath(join(parent, row.get("Target", ""))).lstrip("/")
        if (
            target.startswith("ppt/")
            and target.endswith(".xml")
            and target in z.NameToInfo
        ):
            result[row.get("Id")] = target
    return result


def _color(node, theme):
    if node is None:
        return None
    for c in node:
        val = c.get("val", "")
        if not isinstance(c.tag, str):
            continue
        if c.tag.endswith("}schemeClr"):
            return theme.get(val)
        if c.tag.endswith("}sysClr"):
            val = c.get("lastClr", "")
        if re.fullmatch("[0-9A-Fa-f]{6}", val):
            return "#" + val.upper()
    return None


def _dominant(colors, fallback):
    return colors.most_common(1)[0][0] if colors else fallback


def _normalized(text):
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()
    )


def _match(headings, catalogs):
    matches = {}
    for catalog in catalogs:
        for key, spec in catalog["variants"].items():
            seen = {}
            for number, heading in enumerate(headings, 1):
                if number == 1 and len(headings) > 1:
                    continue
                # Only the leading heading can nominate a section. Body text often
                # mentions the same objects on many unrelated pages.
                title = _normalized(heading)
                scores = {}
                for page in spec["pages"][1:]:
                    terms = (
                        _normalized(t) for t in (page["title"], *page.get("cues", []))
                    )
                    scores[page["id"]] = max(
                        (
                            (int(w == title), len(w), -title.index(w))
                            for w in terms
                            if len(w) >= 2 and w in title
                        ),
                        default=None,
                    )
                choices = {k: v for k, v in scores.items() if v is not None}
                if choices:
                    best = max(choices, key=choices.get)
                    if list(choices.values()).count(choices[best]) == 1:
                        seen.setdefault(best, []).append(number)
            if seen:
                matches[catalog["id"] + "/" + key] = [
                    {"id": k, "page": v[0], "others": v[1:]} for k, v in seen.items()
                ]
    return matches


def sample(raw, catalogs=()):
    inspect_package(raw, ".pptx")
    try:
        with ZipFile(BytesIO(raw)) as z:
            return _extract(z, raw, catalogs)
    except (
        etree.XMLSyntaxError,
        KeyError,
        IndexError,
        TypeError,
        AttributeError,
        OverflowError,
        OSError,
        RuntimeError,
    ) as exc:
        raise ValueError(
            "未能识别 PPTX 结构，请用 PowerPoint 另存为普通的 .pptx 文件"
        ) from exc


def _extract(z, raw, catalogs):
    path = "ppt/presentation.xml"
    doc = _root(z, path)
    size = doc.find("{*}sldSz")
    w, h = int(size.get("cx")), int(size.get("cy"))
    require(0 < w < 10**9 and 0 < h < 10**9, "请检查参考稿页面尺寸")
    rels = _rels(z, path)
    refs = [
        next((v for k, v in row.items() if k.endswith("}id")), "")
        for row in doc.findall("{*}sldIdLst/{*}sldId")
    ]
    require(
        0 < len(refs) <= 220 and len(set(refs)) == len(refs),
        "请选择 1 至 220 页的有效参考稿",
    )
    # A chart may come with an embedded XLSX. We never open the archive or copy the chart.
    require(
        not any(
            re.search(r"(?:^|/)activex/|(?:^|/)vba", p.lower())
            or ("/embeddings/" in p.lower() and not p.lower().endswith((".xlsx", "/")))
            for p in z.namelist()
        ),
        "参考稿含控件或不受支持的嵌入文件，请另存为静态演示文稿",
    )
    require(len({rels.get(rid) for rid in refs}) == len(refs), "参考稿有重复页面关系")
    theme, theme_font = {}, ""
    if "ppt/theme/theme1.xml" in z.NameToInfo:
        root = _root(z, "ppt/theme/theme1.xml")
        for c in root.findall(".//{*}clrScheme/*"):
            if isinstance(c.tag, str) and (val := _color(c, {})):
                theme[etree.QName(c).localname] = val
        for f in root.findall(".//{*}minorFont/{*}font"):
            if f.get("script") == "Hans":
                theme_font = FONTS.get(f.get("typeface"), "")
    accents, fonts, darks, layout = Counter(), Counter(), Counter(), Counter()
    heads, titles, blocks, examples = [], [], [], []
    cover, total = "", 0
    inherited = {}
    for i, rid in enumerate(refs):
        slide_path = rels[rid]
        require(
            re.fullmatch(r"ppt/slides/slide\d+\.xml", slide_path),
            "参考稿的页面关系无效",
        )
        slide = _root(z, slide_path)
        bg = _color(slide.find(".//{*}bg/{*}bgPr/{*}solidFill"), theme)
        if not bg:
            for parent in ("slideLayouts/", "slideMasters/"):
                part = next(
                    (
                        p
                        for p in _rels(z, slide_path).values()
                        if p.startswith("ppt/" + parent)
                    ),
                    None,
                )
                if not part:
                    break
                if part not in inherited:
                    inherited[part] = _color(
                        _root(z, part).find(".//{*}bg/{*}bgPr/{*}solidFill"), theme
                    )
                bg, slide_path = inherited[part], part
                if bg:
                    break
        if i == 0 and bg:
            cover = bg
        candidates, areas, boxes = [], [0, 0], 0
        for shape in slide.iter("{*}sp", "{*}pic", "{*}graphicFrame", "{*}cxnSp"):
            total += 1
            require(total <= 35000, "参考稿要素过多，请分段学习")
            tr = shape.find("{*}spPr/{*}xfrm")
            if tr is None:
                tr = shape.find("{*}xfrm")
            pos = tr.find("{*}off") if tr is not None else None
            ext = tr.find("{*}ext") if tr is not None else None
            x, y, cx, cy = (0, 0, 0, 0)
            if pos is not None and ext is not None:
                x, y = int(pos.get("x")) / w, int(pos.get("y")) / h
                cx, cy = int(ext.get("cx")) / w, int(ext.get("cy")) / h
            words = "".join(t.text or "" for t in shape.iter("{*}t")).strip()
            if not words and 0 < cx < 0.75 and cy > 0.02:
                areas[int(x + cx / 2 >= 0.5)] += cx * cy
            if words:
                boxes += 1
                heights = [
                    int(n.get("sz")) / 100
                    for n in shape.iter()
                    if n.get("sz", "").isdigit() and len(n.get("sz")) <= 5
                ]
                ph = shape.find(".//{*}ph")
                primary = ph is not None and ph.get("type") in ("title", "ctrTitle")
                high = max(heights, default=0)
                if primary or y < 0.32 or i == 0:
                    candidates.append((primary, high, cx, -y, words[:120]))
                for n in shape.iter("{*}ea", "{*}latin"):
                    if face := FONTS.get(n.get("typeface")):
                        fonts[face] += 1
            for cell in shape.iter("{*}solidFill"):
                color = _color(cell, theme)
                if not color or luminance(color) > 0.68:
                    continue
                if luminance(color) < 0.05:
                    darks[color] += 1
                else:
                    accents[color] += 1
        best = max(candidates, default=(False, 0, 0, 0, ""))
        heads.append(best[-1])
        if (i or len(refs) == 1) and best[1]:
            titles.append(best[1])
        side = ""
        if max(areas) > 0.015 and max(areas) > min(areas) * 1.4:
            side = "right" if areas[1] > areas[0] else "left"
            if i or len(refs) == 1:
                layout[side] += 1
        blocks.append(boxes)
        if len(examples) < 24:
            examples.append({"page": i + 1, "blocks": boxes, "layout": side})
    require(total > 0, "空白演示文稿没有可学习的版式")
    accent = _dominant(accents, theme.get("accent1", "#2054D6"))
    ink = _dominant(darks, theme.get("dk2", mix(accent, "#000000", 0.55)))
    other = mix(accent, ink, 0.6) if accents else theme.get("accent2", accent)
    palette = {
        "accent": readable(accent),
        "ink": readable(ink, 0.07),
        "detail": readable(
            next((c for c, _ in accents.most_common() if c != accent), other)
        ),
        "cover": cover if cover and luminance(cover) < 0.17 else readable(ink, 0.07),
    }
    return {
        "sha": digest(raw),
        "count": len(refs),
        "ratio": round(w / h, 3),
        "palette": palette,
        "font": _dominant(fonts, theme_font),
        "titlePt": round(median(titles) * 2) / 2 if titles else None,
        "layout": _dominant(layout, ""),
        "blocks": round(median(blocks)),
        "examples": examples,
        "matches": _match(heads, catalogs),
        "accentSource": "page"
        if accents
        else "theme"
        if theme.get("accent1")
        else "default",
    }
