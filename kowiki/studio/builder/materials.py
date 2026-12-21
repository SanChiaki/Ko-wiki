"""Document intake and evidence windows. A sealed case never enters the learner."""

from __future__ import annotations

import base64
import os
import re
import shutil
import subprocess
import unicodedata
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from ...ontology import require
from ...registry import digest
from ...sources import _decode, column, fingerprint, inspect_package
from .. import design, files, rubric
from ..store import now, short, uid

GENERAL = {"product": "产品文档", "package": "方案包", "guide": "指导手册", "standard": "规范与约束"}
HISTORY = {"pastIn": "历史输入", "pastOut": "历史交付件"}
TRAIN = {**GENERAL, **HISTORY}
SEALED = {"blind": "独立输入", "gold": "参考交付件", "rubric": "验收要素表", "probes": "本体验收用例"}
USES = {**TRAIN, "trial": "试做输入", "template": "版式样本", **SEALED}
SUPPORTED = {".txt", ".md", ".csv", ".xlsx", ".pptx", ".docx", ".pdf"}


def raw_bytes(data):
    require(isinstance(data, str), "请选择文件")
    return base64.b64decode(data, validate=True)


def _word(raw):
    from lxml import etree

    try:
        with ZipFile(BytesIO(raw)) as z:
            members = z.infolist()
            require(
                len(members) <= 5000
                and sum(i.file_size for i in members) < 100 * 1024**2
                and len(set(z.namelist())) == len(members)
                and not any(i.flag_bits & 1 or "vbaproject" in i.filename.lower() for i in members),
                "不支持过大的文档、宏或加密文件",
            )
            body = z.read("word/document.xml")
        parser = etree.XMLParser(no_network=True, resolve_entities=False, load_dtd=False)
        root = etree.fromstring(body, parser)
        require(not root.getroottree().docinfo.doctype, "不支持自定义 XML 实体")
        return {"paragraphs": ["".join(n.text or "" for n in p.iter("{*}t")) for p in root.iter("{*}p")]}
    except (BadZipFile, KeyError, RuntimeError, etree.XMLSyntaxError) as exc:
        raise ValueError("请提供可读的 Word 文档") from exc


def _pdf(raw):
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


def decode(raw, ext):
    inspect_package(raw, ext)
    if ext == ".docx":
        return _word(raw)
    if ext == ".pdf":
        return _pdf(raw)
    if ext == ".json":
        return rubric.parse_probes(raw)
    return files._tables(digest(raw), ext, raw)


def _anchors(data):
    if "tables" in data:
        for title, rows in data["tables"].items():
            for num, row in enumerate(rows, 1):
                for i, value in enumerate(row, 1):
                    if value is None or not str(value).strip():
                        continue
                    yield (
                        f"{title}!{column(i)}{num}",
                        str(value),
                        ("表头" if num == 1 else str(rows[0][i - 1] or "") if i <= len(rows[0]) else ""),
                    )
    else:
        for name, prefix in (
            ("slides", "第 {} 页"),
            ("pages", "第 {} 页"),
            ("lines", "第 {} 行"),
            ("paragraphs", "第 {} 段"),
        ):
            for n, v in enumerate(data.get(name, []), 1):
                if str(v).strip():
                    yield prefix.format(n), str(v).strip(), ""


def read(store, s, doc):
    return decode(store.blob(s["id"], doc["sha"]), doc["ext"])


def inspect(store, s, doc, query="", start=0):
    data = read(store, s, doc)
    query = short(query, 120, empty=True).casefold()
    result = []
    more = False
    for i, (where, value, label) in enumerate(_anchors(data)):
        if i < int(start) or query not in (where + value + label).casefold():
            continue
        if len(result) >= 60:
            more = i
            break
        result.append({"where": where, "value": value[:12000], "label": label[:90]})
    return {"rows": result, "more": more}


def prepare(store, s, b, actor, raw=None):
    name = short(b["name"], 180)
    ext = Path(name).suffix.lower()
    use = b["use"]
    require(use in USES, "请选择资料用途")
    allowed = {
        "trial": {".xlsx", ".csv"},
        "blind": {".xlsx", ".csv"},
        "gold": {".pptx"},
        "template": {".pptx"},
        "rubric": {".xlsx", ".csv"},
        "probes": {".json", ".xlsx"},
    }.get(use, SUPPORTED)
    require(ext in allowed, "支持 " + "、".join(sorted(allowed)))
    raw = raw if raw is not None else raw_bytes(b.get("data"))
    sample = None
    if use == "template":
        from .definitions import provider

        catalog = provider(s).delivery.presentation
        require(catalog and b.get("authorized") is True, "请确认已获版式学习授权")
        sample = design.sample(raw, [catalog])
        # Reuse the same content fingerprint as sealed PPTX files without caching any
        # template text or retaining the upload. Only a user-assigned alias is recorded.
        try:
            data = _decode(raw, ext)
        except Exception as exc:
            raise ValueError("无法核对样本与独立验收资料是否重复，请另存为标准 PPTX") from exc
    else:
        data = decode(raw, ext)
    if use == "rubric":
        rubric.parse_rows(data)
    if use in TRAIN:
        first = next(_anchors(data), None)
        require(first, "没有可学习的文本或表格，扫描件请先做文字识别")
    case = short(b.get("case", ""), 90, empty=use not in HISTORY and use != "blind")
    version = short(b.get("edition", ""), 80, empty=use not in TRAIN)
    scope = short(b.get("scope", ""), 200, empty=use not in GENERAL)
    return {
        "id": uid("file"),
        "name": name,
        "ext": ext,
        "use": use,
        "case": case,
        "sha": sample["sha"] if sample else store.put(s["id"], raw),
        **({"sample": sample} if sample else {}),
        "content": fingerprint(data),
        "edition": version,
        "scope": scope,
        "by": actor.name,
        "time": now(),
        "size": len(raw),
        "shared": use in GENERAL and b.get("shared") is True,
        "sheets": list(data.get("tables", {})) if isinstance(data, dict) else [],
    }


def normal(scope):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(scope))).casefold()


def reserved(s, scope):
    key = normal(scope)
    return bool(
        key
        and (
            any(normal(d["case"]) == key for d in pick(s, {"blind"}) + s["retired"] if d["use"] == "blind")
            or any(normal(v["scope"]) == key for v in s.get("sealedRuns", []))
        )
    )


def validate(s, doc):
    private = doc["use"] in SEALED
    active = list(s["docs"].values())
    require(len(active) < 500, "单个构建最多登记 500 份资料")
    for old in active + s["retired"]:
        if old["sha"] == doc["sha"] or old["content"] == doc["content"]:
            require((old["use"] in SEALED) == private, "独立验收和学习、试做必须使用不同资料")
            if old in active:
                require(old["use"] != doc["use"] or old["case"] != doc["case"], "已登记相同资料")
    if private and doc["use"] != "blind":
        require(not any(x["use"] == doc["use"] for x in active), "已登记该对照，请先撤下旧文件")
    if doc["use"] in HISTORY:
        require(not reserved(s, doc["case"]), "该项目已用作独立验收")
    if doc["use"] == "blind":
        require(not overlap(s, doc["case"]), "独立项目不能与学习或试做范围相同")
        require(all(x["case"] == doc["case"] for x in pick(s, {"blind"})), "当前请登记同一个独立项目")
    if doc["use"] in GENERAL:
        require(
            not any(
                old["use"] in GENERAL and old["name"] == doc["name"] and old["edition"] == doc["edition"]
                for old in active
            ),
            "同名资料的这个版本已存在，请核实版本",
        )


def pick(s, uses):
    return [d for d in s["docs"].values() if d["use"] in uses]


def groups(s):
    groups = {}
    for d in pick(s, TRAIN):
        key = "case-" + d["case"] if d["use"] in HISTORY else d["id"]
        groups.setdefault(key, []).append(d)
    return groups


def overlap(s, scope):
    previously = {normal(v["case"]) for v in list(s["docs"].values()) + s["retired"] if v["use"] in HISTORY}
    previously.update(normal(v["scope"]) for v in s["attempts"])
    return normal(scope) in previously
