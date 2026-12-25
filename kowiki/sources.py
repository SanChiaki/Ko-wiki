"""Project-local, content-addressed inputs. Reading an artifact never executes it."""
from __future__ import annotations

import csv
import json
import re
from collections import Counter
from io import BytesIO, StringIO
from pathlib import Path
from zipfile import BadZipFile, ZipFile

from . import registry
from .ontology import require, text

ROLES = ("input", "history", "reference")
FORMATS = (".xlsx", ".pptx", ".csv", ".md", ".txt", ".docx", ".pdf")


STUDY_IMAGES = (".png", ".jpg", ".jpeg")
LIMIT = 24 * 1024 * 1024


def inspect_package(raw, ext):
    require(0 < len(raw) <= LIMIT, "文件须在 24 MB 以内")
    if ext not in (".xlsx", ".pptx", ".docx"):
        return
    try:
        with ZipFile(BytesIO(raw)) as z:
            members = z.infolist()
            require(
                len(members) <= 5000 and sum(i.file_size for i in members) <= 130 * 1024**2,
                "解压后的文件太大或条目过多",
            )
            require(len(set(z.namelist())) == len(members), "文件包含重名内容")
            key = {".pptx": "ppt/presentation.xml", ".docx": "word/document.xml", ".xlsx": "xl/workbook.xml"}[ext]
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
                            "表格使用范围过大，请删除空白行列或分批导入",
                        )
    except (BadZipFile, RuntimeError, KeyError) as e:
        raise ValueError("请提供可读取的 Office 文件") from e


def fingerprint(data) -> str:
    try:
        raw = json.dumps(data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":"))
    except (ValueError, TypeError, RecursionError) as exc:
        raise ValueError("需要可用 JSON 表达的有限数值、文字和结构，日期请加引号") from exc
    return registry.digest(raw.encode())


def read_mapping(path: Path) -> dict:
    value = registry.read_yaml(path.read_text(encoding="utf-8"))
    require(isinstance(value, dict), f"{path.name} 应为映射")
    return value


def versioned(ref):
    require(text(ref), "资料需要 id@版本")
    key, _, ver = ref.partition("@")
    registry.identifier(key)
    require(re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", ver), f"无效资料版本 {ref}")
    return key, ver


def compact(s):
    return "".join(str(s).split())


def plain(value):
    return value if value is None or type(value) in (bool, int, float, str) else str(value)


def column(n):
    name = ""
    while n:
        n, letter = divmod(n-1, 26)
        name = chr(65 + letter) + name
    return name


def same(a, b):
    """Type-aware equality, including nested false vs zero and null vs omission."""
    return fingerprint(a) == fingerprint(b)


def _decode(data, suffix):
    if suffix in STUDY_IMAGES:
        from PIL import Image

        with Image.open(BytesIO(data), formats=("PNG", "JPEG")) as im:
            require(im.format == ("PNG" if suffix == ".png" else "JPEG") and im.width * im.height <= 24000000,
                    "图片格式不符或超过 2400 万像素")
            im.verify()
        return {"image": registry.digest(data)}
    if suffix == ".csv":
        rows = list(csv.reader(StringIO(data.decode("utf-8-sig")), strict=True))
        return {"tables": {"data": [[v or None for v in row] for row in rows]}}
    if suffix == ".xlsx":
        from openpyxl import load_workbook

        book = load_workbook(BytesIO(data), read_only=True, data_only=True, keep_links=False)
        try:
            return {"tables": {sheet.title: [[plain(v) for v in row] for row in sheet.values]
                               for sheet in book.worksheets}}
        finally:
            book.close()
    if suffix in (".pptx", ".docx", ".pdf"):
        from . import source_documents as docs

        return {".pptx": docs.presentation, ".docx": docs.word, ".pdf": docs.pdf}[suffix](data)
    return {"lines": data.decode("utf-8-sig").splitlines()}


def tables(data):
    """Sheets and reversible native grids are queryable. A slide remains a slide for browsing."""
    return data.get("tables", data.get("grids", {}))


def table(source, sheet):
    grids = tables(source)
    require(text(sheet) and sheet in grids and grids[sheet], f"工作表不存在或为空 {sheet}")
    return grids[sheet]


def shape(data, location):
    part = re.fullmatch(r"slide:([1-9]\d*)/(?:shape|table):\d+(?:-\d+)?", location)
    require(part and int(part[1]) <= len(data.get("shapes", ())), f"无效图元位置 {location}")
    for item in data["shapes"][int(part[1]) - 1]:
        if item["location"] == location:
            return item
    raise ValueError(f"未找到图元 {location}")


def shape_value(item):
    """Only endpoint IDs actually present in the document describe a connector."""
    if item.get("kind") == "connector":
        return {key: item.get(key) for key in ("kind", "id", "start", "end", "linked")}
    return item.get("text")


def locate(data, location):
    require(text(location), "缺少证据位置 location")
    match = re.fullmatch(r"(slide|line|page|paragraph):([1-9]\d*)", location)
    if match:
        values = data.get(match[1] + "s", [])
        require(int(match[2]) <= len(values), f"无效位置 {location}")
        return values[int(match[2])-1], None
    native = re.fullmatch(r"(slide:[1-9]\d*/table:\d+(?:-\d+)?)(?:/R([1-9]\d*)C([1-9]\d*))?", location)
    if native:
        rows = data.get("native", {}).get(native[1])
        require(rows is not None, f"找不到原生表格 {location}")
        if not native[2]:
            return "\n".join(" | ".join(v or "" for v in row) for row in rows), None
        i, j = int(native[2]) - 1, int(native[3]) - 1
        require(i < len(rows) and j < len(rows[i]), f"原生表格位置越界 {location}")
        return rows[i][j], rows[0][j] if j < len(rows[0]) else None
    if re.fullmatch(r"slide:[1-9]\d*/shape:\d+(?:-\d+)?", location):
        return shape_value(shape(data, location)), None
    cell = re.fullmatch(r"(.+)!([A-Z]{1,3})([1-9]\d*)", location)
    require(cell, f"位置应为 工作表!A2、slide:3、原生图元或表格、line:1、paragraph:1 或 page:1，收到 {location}")
    rows = table(data, cell[1])
    col = 0
    for c in cell[2]:
        col = col * 26 + ord(c) - 64
    row = int(cell[3])
    require(row <= len(rows) and col <= len(rows[0]), f"位置越界 {location}")
    return rows[row-1][col-1] if len(rows[row-1]) >= col else None, rows[0][col-1]


def _allowed(suffix, role):
    return suffix in FORMATS or (role in ROLES and suffix in STUDY_IMAGES)


class Sources:
    def __init__(self, folder: Path):
        self.folder = folder / "sources"
        self.project = read_mapping(folder / "project.yaml").get("project")
        require(text(self.project), "project.yaml 缺少 project")
        self.cache = {}

    def add(self, path, ref, role):
        return self._register(path.read_bytes, path.suffix.lower(), ref, role)

    def import_snapshot(self, source, ref, alias):
        """Copy a verified immutable snapshot, rebinding its reference in this project only."""
        entry, data = source.blob(ref)
        return self._register(lambda: data, entry["format"], alias, entry["role"])

    def _register(self, read_bytes, suffix, ref, role):
        versioned(ref)
        require(role in ROLES, f"未知资料角色 {role}")
        require(_allowed(suffix, role),
                f"不支持该文件类型 {suffix}")
        data = read_bytes()
        inspect_package(data, suffix)
        sha = registry.digest(data)
        entry = {"project": self.project, "ref": ref, "role": role, "format": suffix, "sha256": sha}
        target = self.folder / "blobs" / sha
        if target.exists():
            require(registry.digest(target.read_bytes()) == sha, f"快照已变化 {ref}")
        else:
            registry.write_once(target, data)
        registry.write_once(self.folder / (ref + ".yaml"), registry.dump(entry))
        return entry

    def refs(self):
        return [p.stem for p in sorted(self.folder.glob("*.yaml"))]

    def metadata(self, ref):
        versioned(ref)
        entry = read_mapping(self.folder / (ref + ".yaml"))
        sha = entry.get("sha256")
        require(entry.get("project") == self.project and entry.get("ref") == ref
                and entry.get("role") in ROLES and _allowed(entry.get("format"), entry.get("role"))
                and text(sha) and re.fullmatch("[0-9a-f]{64}", sha), f"资料登记不一致 {ref}")
        return entry

    def blob(self, ref):
        """Always check registration and bytes, even if decoded data was cached."""
        entry = self.metadata(ref)
        return entry, self._read_blob(entry)

    def _read_blob(self, entry):
        raw = (self.folder / "blobs" / entry["sha256"]).read_bytes()
        require(registry.digest(raw) == entry["sha256"], f"资料快照已变化 {entry['ref']}")
        return raw

    def get(self, ref, *, runtime=False):
        versioned(ref)
        entry = self.cache[ref][0] if ref in self.cache else self.metadata(ref)
        require(not runtime or entry["role"] != "history", f"出稿不能使用历史交付件 {ref}")
        if ref not in self.cache:
            blob = self._read_blob(entry)
            try:
                data = _decode(blob, entry["format"])
            except (BadZipFile, KeyError, csv.Error, ValueError, SyntaxError) as exc:
                raise ValueError(f"无法解析 {ref}，请检查文件及格式") from exc
            self.cache[ref] = (entry, data)
        return self.cache[ref]

    def inspect(self, ref):
        meta, data = self.get(ref)
        if "tables" in data:
            return {**meta, "tables": {s: {"rows": max(0, len(t)-1),
                    "headers": {column(i): h for i, h in enumerate(t[0], 1)} if t else {}}
                    for s, t in data["tables"].items()}}
        if "slides" in data:
            return {**meta, "slides": data["slides"], "grids": {
                k: {"rows": len(v) - 1, "headers": {column(i): h for i, h in enumerate(v[0], 1)}}
                for k, v in tables(data).items()
            }}
        return {**meta, **data}

    def verify(self, item, *, runtime=False):
        require(isinstance(item, dict), "证据应为映射")
        ref, location = item.get("ref"), item.get("location")
        meta, data = self.get(ref, runtime=runtime)
        value, header = locate(data, location)
        if "sha256" in item:
            require(item["sha256"] == meta["sha256"], f"{ref} 证据版本内容不符")
        if "project" in item:
            require(item["project"] == self.project, f"{ref} 证据不属于本项目")
        require("value" in item or text(item.get("quote")), f"{ref} {location} 需要原值或引文")
        if "value" in item:
            require(same(value, item["value"]), f"{ref} {location} 原值不一致，原表为 {type(value).__name__}，"
                    f"收到 {type(item['value']).__name__}")
        if "quote" in item:
            require(text(item["quote"]) and text(value) and compact(item["quote"]) in compact(value),
                    f"{ref} {location} 引文不匹配")
        if "header" in item:
            require(same(header, item["header"]), f"{ref} {location} 列名不一致")
        return {**meta, "location": location, "header": header,
                **{k: item[k] for k in ("quote", "value") if k in item}}

    def match(self, values, refs=None):
        """Recall only. Shared values do not establish identity or authority."""
        require(isinstance(values, list) and values and all(text(v) for v in values), "需要非空文字列表")
        targets = {compact(v) for v in values}
        result = []
        for ref in refs or self.refs():
            if not refs and self.metadata(ref)["role"] == "history":
                continue
            _, data = self.get(ref, runtime=True)
            for sheet, rows in tables(data).items():
                for i, header in enumerate(rows[0] if rows else []):
                    hits = Counter(compact(r[i]) for r in rows[1:] if len(r) > i and r[i] is not None)
                    shared = hits.keys() & targets
                    if shared:
                        result.append({"ref": ref, "sheet": sheet, "column": column(i+1), "header": header,
                                       "distinct": len(shared), "rows": sum(hits[v] for v in shared)})
        return {"targets": len(targets), "candidates": sorted(result, key=lambda x: -x["distinct"])}


def validate_mapping(spec):
    require(isinstance(spec, dict), "映射应为映射表")
    extra = spec.keys() - {"input", "sheet", "field", "where", "op", "unit", "property"}
    require(not extra, f"不能忽略未知的映射字段 {extra}")
    registry.identifier(spec.get("input"))
    require(text(spec.get("sheet")), "需要工作表名，CSV 用 data")
    op = spec.get("op")
    require(op in ("count", "distinct", "sum", "histogram", "single"), f"未知操作 {op}")
    require(("field" not in spec if op == "count" else text(spec.get("field"))),
            "count 只数行，其余操作须指定 field 列名")
    where = spec.get("where", {})
    require(isinstance(where, dict) and all(text(k) and (v is None or type(v) in (int, float, str, bool))
                                           for k, v in where.items()), "where 应为列名到原值的等值条件")
    for key in ("unit", "property"):
        require(key not in spec or text(spec[key]), f"无效的 {key}")


def _index(header, field):
    require(text(field) and header.count(field) == 1, f"找不到唯一列名 {field}，请复核输入版本")
    return header.index(field)


def query(sources, bindings, spec, scope=None):
    """Small, replayable table projections. No expression evaluation or guessed joins."""
    validate_mapping(spec)
    alias = spec["input"]
    require(alias in bindings, f"缺少输入绑定 {alias}")
    meta, data = sources.get(bindings[alias], runtime=True)
    rows = table(data, spec["sheet"])
    where = spec.get("where", {})
    if "$scope" in where.values():
        require(text(scope), "按范围筛选必须传入范围标识")
    filters = {_index(rows[0], k): scope if v == "$scope" else v for k, v in where.items()}
    for i, wanted in filters.items():
        if wanted is None:
            continue
        observed = {type(r[i]) for r in rows[1:] if len(r) > i and r[i] is not None}
        require(not observed or type(wanted) in observed,
                f"{spec['sheet']}!{column(i+1)} {rows[0][i]} 筛选值类型不符，"
                f"收到 {type(wanted).__name__}，原列为 {sorted(t.__name__ for t in observed)}")
    op = spec["op"]
    index = _index(rows[0], spec["field"]) if op != "count" else None
    selected, missing, values = [], [], []
    for rownum, row in enumerate(rows[1:], 2):
        if not any(x is not None for x in row):
            continue
        if any(not same(row[i] if i < len(row) else None, val) for i, val in filters.items()):
            continue
        selected.append(rownum)
        if index is not None:
            v = row[index] if index < len(row) else None
            if v is None or v == "" or v == "#N/A":
                missing.append(rownum)
            else:
                values.append(v)
    if op == "count":
        value = len(selected)
    elif op == "single":
        require(len(selected) <= 1, f"期望唯一记录，实际 {len(selected)} 条")
        value = values[0] if values else None
    elif op == "sum":
        require(all(type(v) in (float, int) for v in values), "求和必须是数值列，禁止隐式转换")
        value = sum(values) if values and not missing else None
    elif op == "distinct":
        value = len({fingerprint(v) for v in values}) if not missing else None
    else:
        require(len({str(v) for v in values}) == len({fingerprint(v) for v in values}), "分组键类型冲突")
        value = dict(Counter(str(v) for v in values))
    return {"value": value, "unit": spec.get("unit"), "rows": selected, "missing": missing,
            "column": column(index + 1) if index is not None else None, "source": meta, "mapping": spec}


def compare_keys(sources, left, right):
    """Report key coverage and collisions; never silently join rows."""
    def keys(args):
        ref, sheet, field = args
        meta, data = sources.get(ref, runtime=True)
        rows = table(data, sheet)
        idx = _index(rows[0], field)
        values = {}
        missing = []
        for n, row in enumerate(rows[1:], 2):
            v = row[idx] if idx < len(row) else None
            if v in (None, "", "#N/A"):
                missing.append(n)
            else:
                values.setdefault(fingerprint(v), []).append(n)
        return {"source": meta, "sheet": sheet, "field": field, "unique": len(values), "missing": missing,
                "duplicates": [refs for refs in values.values() if len(refs) > 1]}, values

    a, ka = keys(left)
    b, kb = keys(right)
    return {"left": a, "right": b, "matched": len(ka.keys() & kb.keys()),
            "left_only_rows": sorted(n for k in ka.keys()-kb.keys() for n in ka[k]),
            "right_only_rows": sorted(n for k in kb.keys()-ka.keys() for n in kb[k])}
