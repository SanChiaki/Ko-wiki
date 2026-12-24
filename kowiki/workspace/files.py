"""Bounded, non-executing read paths for source material and acceptance files."""

from __future__ import annotations

from functools import lru_cache
from io import BytesIO
from pathlib import Path

from .. import sources
from ..ontology import require
from ..sources import _decode, column, inspect_package, locate, versioned
from .store import short

LIMIT = sources.LIMIT
KINDS = {"input", "reference", "history", "rubric", "gold", "submission", "probes"}
PRIVATE = {"history", "rubric", "gold", "submission", "probes"}
DATA = set(sources.FORMATS)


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
        "probes": {".json", ".xlsx"},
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
            doc["count"] = len(next((decoded[x] for x in ("slides", "lines", "paragraphs", "pages") if x in decoded), []))
            if "grids" in decoded:
                doc["grids"] = {k: len(v) for k, v in decoded["grids"].items()}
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


def preview(store, s, ref, sheet="", start=1, left=1, query="", location=""):
    data = read(store, s, ref)
    start, left = max(1, int(start)), max(1, int(left))
    terms = query.strip().casefold()
    focused = None
    if location:
        location = short(location, 220)
        value, header = locate(data, location)
        focused = {"location": location, "header": header, "value": "" if value is None else str(value)[:3500]}
    if "tables" in data or (sheet and sheet in data.get("grids", {})):
        sheets = sources.tables(data)
        sheet = sheet or next(iter(sheets), "")
        require(sheet in sheets, "找不到工作表")
        rows, title = sheets[sheet], "table"
    else:
        title = next(k for k in ("slide", "line", "page", "paragraph") if k + "s" in data)
        rows = [[v] for v in data[title + "s"]]
    found = []
    for i in range(start - 1, len(rows)):
        row = rows[i]
        if terms and not any(terms in str(v).casefold() for v in row if v is not None):
            continue
        cells = []
        for j in range(left - 1, min(len(row), left + 11)):
            addr = f"{sheet}!{column(j + 1)}{i + 1}" if title == "table" else f"{title}:{i + 1}"
            if title == "table" and "origins" in data:
                from ..source_grids import native_location
                addr = native_location(data, sheet, i + 1, j + 1)
            cells.append({"location": addr, "value": str(row[j])[:3500] if row[j] is not None else ""})
        found.append({"row": i + 1, "cells": cells})
        if len(found) >= 22:
            break
    return {
        **({"focused": focused} if focused else {}),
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
