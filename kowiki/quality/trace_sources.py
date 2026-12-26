"""Bounded cell read-back for a selected set of local inputs. Do not evaluate formulas."""
from __future__ import annotations

import csv
import re
from collections import defaultdict
from decimal import Decimal, InvalidOperation
from io import BytesIO, StringIO
from pathlib import PurePosixPath
from unicodedata import normalize

from .. import sources
from ..agent import attributes
from ..ontology import require, text


def relative(name):
    require(text(name) and len(name) <= 512 and not re.search(r"[\\:#\x00-\x1f]", name)
            and all(part not in ("", ".", "..") and not part.startswith(".") for part in name.split("/")),
            "资料须使用作业目录内的相对路径")
    return normalize("NFC", name)


def split_source(value):
    name, sep, cell = value.rpartition("#")
    require(sep and PurePosixPath(name).suffix.lower() in (".csv", ".tsv", ".xlsx"), "需要 CSV、TSV 或 XLSX 单元格位置")
    sheet, _, address = cell.rpartition("!")
    match = re.fullmatch(r"([A-Z]{1,3})([1-9]\d{0,5})", address)
    require(match and len(sheet) <= 100, "请使用表名和单元格地址")
    col = 0
    for letter in match[1]:
        col = col * 26 + ord(letter) - 64
    row = int(match[2])
    require(row <= 200000 and col <= 1600, "原表位置超出可核对范围")
    return relative(name), sheet, address, row, col


def same_value(raw, declared):
    if type(declared) in (int, float):
        if isinstance(raw, bool) or raw is None:
            return False
        try:
            return Decimal(str(raw)) == Decimal(str(declared))
        except InvalidOperation:
            return False
    return sources.same(raw, declared)


def _cell(row, col):
    return row[col - 1] if col <= len(row) else None


def _subject_column(header):
    """Use a single identifier heading, otherwise the directory convention of a leading key."""
    keys = [i for i, name in enumerate(header, 1) if text(name)
            and attributes.identifier({"path": name.strip(), "label": name.strip()})]
    if keys:
        return keys[0] if len(keys) == 1 else None
    return 1 if header and text(header[0]) else None


def _read(sheet, rows, targets, limit):
    header = []
    key = None
    for i, row in enumerate(rows, 1):
        limit[0] -= len(row)
        require(limit[0] >= 0, "本次读取的表格过大")
        if i == 1:
            header = row
            key = _subject_column(header)
        if i not in targets:
            continue
        for fact, address, j in targets.pop(i):
            if j > max(len(header), len(row)):
                fact["issue"] = "引用超出原表列范围"
                continue
            raw = _cell(row, j)
            name = _cell(header, j)
            # Show the actual identifier even if far from the cited column. Never search notes for a match.
            indices = sorted({key or 1, *range(max(1, j-2), min(max(len(header), len(row)), j+2)+1)})
            identity = _cell(row, key) if key else None
            if (not key or key == j or i == 1 or identity in (None, "") or isinstance(identity, bool)
                    or (sheet and str(identity).startswith("="))):
                fact["subjectIssue"] = "原表没有可独立核对的对象标识，待核"
            elif str(identity) != fact["subject"]:
                fact["subjectIssue"] = f"原表 {sources.column(key)}{i} 的对象与记录不符，待核"
            fact["cell"] = {
                "sheet": sheet, "address": address, "row": i, "column": sources.column(j),
                "value": raw, "header": name,
                "context": [{"letter": sources.column(c), "name": _cell(header, c), "value": _cell(row, c)}
                            for c in indices],
            }
            if sheet and isinstance(raw, str) and raw.startswith("="):
                fact["issue"] = "原表含公式，未重算"
            elif name != fact["field"]:
                fact["issue"] = "列名与记录字段不符"
            elif not same_value(raw, fact["value"]):
                fact["issue"] = "原值与记录不符"
            elif raw is None and not fact["pending"]:
                fact["issue"] = "原表为空，记录未标待核"
        if not targets:
            break
    for missing in targets.values():
        for fact, _, _ in missing:
            fact["issue"] = "引用超出原表行范围"


def _workbook(raw, targets, limit):
    from openpyxl import load_workbook

    book = load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    try:
        for name, cells in targets.items():
            if not name and len(book.sheetnames) == 1:
                name = book.sheetnames[0]
            if name not in book.sheetnames:
                for missing in cells.values():
                    for fact, _, _ in missing:
                        fact["issue"] = "请确认工作表名" if name else "多个工作表须标明表名"
                continue
            sheet = book[name]
            require(not sheet.max_column or sheet.max_column <= 1600, "工作表过宽")
            # Keep formula text as-is. Never evaluate it or assume a missing cache means zero.
            rows = ([sources.plain(v) for v in row] for row in sheet.iter_rows(
                max_col=min(sheet.max_column or 1600, 1600), max_row=min(sheet.max_row or max(cells), max(cells)),
                values_only=True))
            _read(name, rows, cells, limit)
    finally:
        book.close()


def verify_inputs(facts, files):
    groups = defaultdict(list)
    for fact in facts:
        try:
            name, sheet, cell, row, col = split_source(fact["source"])
            groups[name].append((sheet, row, fact, cell, col))
        except ValueError as e:
            fact["issue"] = str(e)
    for name, group in groups.items():
        limit = [2000000]
        if name not in files:
            for _, _, fact, _, _ in group:
                fact["issue"] = "未提供引用的原表"
            continue
        data = files[name]
        ext = PurePosixPath(name).suffix.lower()
        targets = defaultdict(lambda: defaultdict(list))
        try:
            sources.inspect_package(data, ext)
            if ext in (".csv", ".tsv"):
                for sheet, row, fact, cell, col in group:
                    if sheet and sheet != "data":
                        fact["issue"] = "分隔文本不含指定工作表"
                    else:
                        targets["data"][row].append((fact, cell, col))
                if targets:
                    rows = ([v or None for v in r] for r in csv.reader(
                        StringIO(sources._as_text(data)), delimiter="\t" if ext == ".tsv" else ",", strict=True))
                    _read("", rows, targets["data"], limit)
            else:
                for sheet, row, fact, cell, col in group:
                    targets[sheet][row].append((fact, cell, col))
                _workbook(data, targets, limit)
        except Exception:
            for _, _, fact, _, _ in group:
                fact.pop("cell", None)
                fact.pop("subjectIssue", None)
                fact["issue"] = "无法按给定位置读取原表，请核对文件、范围和格式"
