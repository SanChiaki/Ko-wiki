"""Bounded, non-executing read paths for source material and acceptance files."""

from __future__ import annotations

import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from ..ontology import require
from ..sources import _decode, column, locate, versioned
from .store import short

LIMIT = 24 * 1024 * 1024
KINDS = {"input", "reference", "history", "rubric", "gold", "submission", "probes"}
PRIVATE = {"history", "rubric", "gold", "submission", "probes"}
DATA = {".csv", ".xlsx", ".pptx", ".txt", ".md"}


def inspect_package(raw, ext):
    require(0 < len(raw) <= LIMIT, "文件须在 24 MB 以内")
    if ext not in (".xlsx", ".pptx"):
        return
    try:
        with ZipFile(BytesIO(raw)) as z:
            members = z.infolist()
            require(
                len(members) <= 5000 and sum(i.file_size for i in members) <= 130 * 1024**2,
                "解压后的文件太大或条目过多",
            )
            require(len(set(z.namelist())) == len(members), "文件包含重名内容")
            key = "ppt/presentation.xml" if ext == ".pptx" else "xl/workbook.xml"
            require(key in z.namelist(), "文档类型与扩展名不符")
            for item in members:
                require(
                    not item.flag_bits & 1 and "vbaproject" not in item.filename.lower(),
                    "不支持加密文件或宏",
                )
                if item.filename.endswith((".xml", ".rels")):
                    xml = z.read(item)
                    require(b"<!DOCTYPE" not in xml and b"<!ENTITY" not in xml, "不支持自定义实体")
                if re.match(r"xl/worksheets/sheet\d+\.xml$", item.filename):
                    bounds = re.search(rb'<dimension [^>]*ref="(?:\w+:)?([A-Z]+)(\d+)"', xml)
                    if bounds:
                        col = 0
                        for b in bounds[1]:
                            col = col * 26 + b - 64
                        require(
                            col <= 1600 and int(bounds[2]) <= 200000 and col * int(bounds[2]) <= 3000000,
                            "表格使用范围过大，请删除空白行列或按站点分包",
                        )
    except (BadZipFile, RuntimeError, KeyError) as e:
        raise ValueError("请提供可读取的 Office 文件") from e


@lru_cache(maxsize=5)
def _tables(sha, ext, data):
    try:
        if ext == ".xlsx":
            from openpyxl import load_workbook

            book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
            try:
                from ..sources import plain

                result, cells = {}, 0
                for sheet in book.worksheets:
                    rows = []
                    for row in sheet.values:
                        cells += len(row)
                        require(cells <= 4000000, "工作簿单元格过多，请按范围拆分")
                        rows.append([plain(v) for v in row])
                    result[sheet.title] = rows
                return {"tables": result}
            finally:
                book.close()
        return _decode(data, ext)
    except Exception as e:
        raise ValueError("资料解析失败，请核查格式、大小和编码") from e


def read(store, s, ref, *, runtime=False):
    doc = s["docs"].get(ref)
    require(doc is not None, "找不到指定版本的资料")
    require(not runtime or doc["role"] not in PRIVATE, "历史件和验收对照不能作为出稿输入")
    raw = store.blob(s["id"], doc["sha"])
    return _tables(doc["sha"], doc["ext"], raw)


def register(store, s, name, raw, role, ref=None):
    name = short(name, 180)
    ext = Path(name).suffix.lower()
    require(role in KINDS, "未知资料用途")
    allowed = {
        "gold": {".pptx"},
        "submission": {".pptx"},
        "rubric": {".csv", ".xlsx"},
        "probes": {".json"},
    }.get(role, DATA)
    require(ext in allowed, "该用途支持 " + " / ".join(sorted(allowed)))
    inspect_package(raw, ext)
    alias = next(
        (x["ref"].split("@")[0] for x in s["docs"].values() if x["name"] == name and x["role"] == role),
        "doc-" + str(len(s["docs"]) + 1),
    )
    if not ref:
        i = 1
        while f"{alias}@{i}" in s["docs"]:
            i += 1
        ref = f"{alias}@{i}"
    versioned(ref)
    require(ref not in s["docs"], "资料版本已存在")
    sha = store.put(s["id"], raw)
    doc = {"ref": ref, "name": name, "role": role, "sha": sha, "ext": ext, "size": len(raw), "sheets": {}}
    if role != "probes":
        decoded = _tables(sha, ext, raw)
        if "tables" in decoded:
            doc["sheets"] = {k: len(v) for k, v in decoded["tables"].items()}
        else:
            doc["count"] = len(decoded.get("slides", decoded.get("lines", [])))
    s["docs"][ref] = doc
    return doc


def evidence(store, s, ref, location, *, runtime=True):
    location = short(location, 220)
    source = read(store, s, ref, runtime=runtime)
    value, header = locate(source, location)
    doc = s["docs"][ref]
    return {
        "ref": ref,
        "name": doc["name"],
        "location": location,
        "header": header,
        "value": value,
        "sha": doc["sha"],
    }


def preview(store, s, ref, sheet="", start=1, left=1, query=""):
    data = read(store, s, ref)
    start, left = max(1, int(start)), max(1, int(left))
    terms = query.strip().casefold()
    if "tables" in data:
        sheets = data["tables"]
        sheet = sheet or next(iter(sheets), "")
        require(sheet in sheets, "找不到工作表")
        rows, title = sheets[sheet], "table"
    else:
        title = "slide" if "slides" in data else "line"
        rows = [[v] for v in data[title + "s"]]
    found = []
    for i in range(start - 1, len(rows)):
        row = rows[i]
        if terms and not any(terms in str(v).casefold() for v in row if v is not None):
            continue
        cells = []
        for j in range(left - 1, min(len(row), left + 11)):
            addr = f"{sheet}!{column(j + 1)}{i + 1}" if title == "table" else f"{title}:{i + 1}"
            cells.append({"location": addr, "value": str(row[j])[:3500] if row[j] is not None else ""})
        found.append({"row": i + 1, "cells": cells})
        if len(found) >= 22:
            break
    return {
        "rows": found,
        "total": len(rows),
        "sheet": sheet,
        "kind": title,
        "left": left,
        "start": start,
        "columns": max((len(r) for r in rows), default=0),
        "headers": rows[0][left - 1 : left + 11] if title == "table" and rows else [],
        "headings": [column(k) for k in range(left, left + 12)],
    }
