"""Data-only views for a model. Full rows stay in the host. A sealed slide is never indexed."""

from __future__ import annotations

import json
import re
import sqlite3
import time
from collections import Counter
from contextlib import closing, nullcontext
from functools import partial

from ..ontology import require, text
from ..source_documents import DOCUMENTS, passages
from ..source_grids import native_location
from ..source_text import Lines
from ..sources import column, compact, fingerprint, locate, shape, shape_value, tables


def shorten(value, n=110):
    if isinstance(value, str) and len(value) > n:
        return value[:n] + "…"
    return value


def _offset(n):
    require(type(n) is int and 0 <= n <= 2**31 - 1, "续读 offset 必须为非负整数")
    return n


def describe(rows):
    """Preserve Excel addresses, duplicate headers, empty columns and missing values."""
    headers = {}
    for i, header in enumerate(rows[0]):
        values = Counter(r[i] for r in rows[1:] if i < len(r) and r[i] is not None)
        if header is None and not values:
            continue
        headers[column(i + 1)] = [
            shorten(header, 180),
            sum(values.values()),
            len(values),
            [shorten(v, 85) for v, count in values.most_common(3)],
        ]
    return headers


FULL_RESULT_BYTES = 8 * 1024**2
SEARCH_LIMIT = 100


def _search_window(matches, offset, limit):
    """Show distinct explanations first. Keep every matching location available on later pages."""
    first, rest, seen = [], [], set()
    # Promote at most SEARCH_LIMIT hits regardless of the individual request size. A remaining hit
    # therefore moves right by at most that many slots. Buffer only the potentially visible range,
    # even if the caller asks to skip millions of matches. No rescan of a native grid is necessary.
    start, end = max(0, offset - SEARCH_LIMIT), offset + limit
    tail_index = 0
    for item, context in matches:
        if len(first) < SEARCH_LIMIT and context and context not in seen:
            seen.add(context)
            first.append(item)
            if len(first) == end:
                break
        else:
            if start <= tail_index < end:
                rest.append(item)
            tail_index += 1
        if len(first) == SEARCH_LIMIT and len(first) + tail_index >= end:
            break
    return (first + rest)[offset - start : end - start]


def _header_aliases(headers):
    """Use the same unambiguous SQL names for the SQLite schema and native cell citations."""
    if len(headers) > 900:
        return {}
    names = [h.casefold() if isinstance(h, str) else "" for h in headers]
    counts = Counter(names)
    reserved = {column(i + 1).lower() for i in range(len(headers))} | {
        "_row",
        "rowid",
        "_rowid_",
        "oid",
    }
    return {
        headers[i]: column(i + 1)
        for i, name in enumerate(names)
        if name
        and name not in reserved
        and counts[name] == 1
        and len(name) <= 200
        and "\x00" not in name
    }


def sql_columns(headers):
    """Map real SQL read names to column letters. Synthetic columns and '*' are not evidence."""
    letters = {letter: letter for letter in map(column, range(1, len(headers) + 1))}
    return {**letters, **_header_aliases(headers)}


def summary(data, ext, kind, keys):
    """A bounded overview. Large decks and images are not expanded into model context."""
    count = len(data[kind])
    if isinstance(data[kind], Lines):
        examples = list(data[kind].preview())
    else:
        examples = []
        for n, raw in enumerate(data[kind], 1):
            if text(raw):
                examples.append({"location": f"{kind[:-1]}:{n}", "quote": raw[:160]})
            if len(examples) == 3:
                break
    result = {
        "format": ext,
        "pages": count if kind in ("slides", "pages") else 0,
        "lines": count if kind == "lines" else 0,
        "locations": f"{kind[:-1]}:1 … {kind[:-1]}:{count}" if count else "",
        "tables": keys,
        "preview": examples,
    }
    if kind == "slides":
        result["shapes"] = dict(
            Counter(item["kind"] for page in data["shapes"] for item in page)
        )
        result["note"] = (
            "图元及连线按页读取。图片未识别。linked 仅指原生连接端点完整，不能凭位置推断业务关系。"
        )
    if not examples:
        result["warning"] = "未读取到正文，需补充文字或核对原件。"
    return result


class Inputs:
    """Read runtime inputs only. Never put project answers or prior queries in this database."""

    def __init__(self, sources, groups=None, *, selected=None):
        self.groups = groups or {}
        self.tables, self.profile = {}, {}
        self.documents, self._data = {}, {}
        self.sources = sources
        self.opened = []
        for ref in (sources.refs() if selected is None else selected):
            if sources.metadata(ref)["role"] == "input":
                self.open(ref)
        if selected is None:
            require(self.tables or self.documents or any("image" in data for data in self._data.values()),
                    "未找到可用于试做的输入资料")

    def open(self, ref):
        """Assign table numbers once in opening order. Never renumber previously cited tables."""
        if ref in self._data:
            return
        require(self.sources.metadata(ref)["role"] == "input", "只允许打开本次项目输入")
        info, data = self.sources.get(ref, runtime=True)
        if "unreadable" in data:
            return
        self._data[ref] = data
        self.opened.append(ref)
        keys = []
        for name, rows in tables(data).items():
            if not rows or not rows[0]:
                continue
            key = f"T{len(self.tables) + 1}"
            keys.append(key)
            self.tables[key] = rows
            self.profile[key] = {
                "ref": ref,
                "sheet": name,
                "rows": len(rows) - 1,
                "columns": describe(rows),
            }
            if name in data.get("origins", {}):
                bands = data["origins"][name]
                self.profile[key]["native"] = {
                    "parts": sum(b["pages"] for b in bands),
                    "bands": len(bands),
                    "first": bands[0]["first"],
                    "last": max(bands, key=lambda b: b["lastPage"])["last"],
                    "note": "原生表按同标题同列头分页。分栏按唯一首列值对齐。单元格保留原文，空白为 NULL，数值核实后再 CAST。",
                }
        for kind in DOCUMENTS:
            if kind in data:
                self.documents[ref] = summary(data, data.get("readAs", info["format"]), kind, keys)

    def overview(self):
        return {
            "tables": self.profile,
            **({"documents": self.documents} if self.documents else {}),
        }

    def origin(self, table, row, col):
        """A physical value and address, including missing values and the actual unabridged header."""
        require(
            table in self.profile and text(col) and re.fullmatch("[A-Z]{1,3}", col),
            "源表列无效",
        )
        require(re.fullmatch(r"[1-9]\d{0,8}", str(row)), "源行无效")
        meta = self.profile[table]
        ref, sheet = meta["ref"], meta["sheet"]
        data = self._data[ref]
        address = f"{col}{row}"
        location = f"{sheet}!{address}"
        if sheet in data.get("origins", {}):
            from openpyxl.utils import column_index_from_string

            location = native_location(
                data, sheet, int(row), column_index_from_string(col)
            )
        value, header = locate(data, location)
        return {
            "ref": ref,
            "sheet": sheet,
            "address": address,
            "location": location,
            "header": header,
            "value": value,
        }

    def read_columns(self, table, names):
        """Resolve the authorizer's read trail, never an output alias or guessed neighboring column."""
        columns = sql_columns(self.tables[table][0])
        return list(dict.fromkeys(columns[name] for name in names if name != "*" and name in columns))

    def read(self, ref, location):
        """An exact read. No history, reference material, arbitrary paths or external resources."""
        require(text(ref) and ref in self._data, "只能读取本次输入资料")
        data = self._data[ref]
        value, header = locate(data, location)
        result = {"ref": ref, "location": location, "text": ""}
        if isinstance(value, dict):
            result["structure"] = value
        elif value is not None:
            result["text"] = str(value)
        if header is not None:
            result["header"] = header
        if re.fullmatch(r"slide:\d+", location):
            result["shapes"] = data["shapes"][int(location[6:]) - 1]
        elif re.fullmatch(r"slide:\d+/(?:shape|table):[\d-]+", location):
            result["shapes"] = [shape(data, location)]
        return result

    def search(self, needle, *, ref=None, limit=12, offset=0):
        """Read contextual mentions before repeated labels and native cells, without dropping hits."""
        require(text(needle) and len(needle) <= 180, "需要 1 到 180 字的输入文档检索词")
        require(type(limit) is int and 1 <= limit <= SEARCH_LIMIT, "检索条数无效")
        offset = _offset(offset)
        require(
            ref is None or (text(ref) and ref in self.documents), "请输入本次文档的 ref"
        )
        refs = [ref] if ref else self.documents
        require(
            len({self.groups.get(k, {}).get("case") for k in refs}) <= 1,
            "跨项目检索须分别指定资料 ref",
        )
        term = re.compile(re.escape(needle), re.IGNORECASE)

        def matches():
            for grids in (False, True):
                for key in refs:
                    lines = self._data[key].get("lines")
                    if isinstance(lines, Lines):
                        if not grids:
                            for n, _, quote in lines.matches(term):
                                context = None if term.fullmatch(quote.strip()) else quote.strip().casefold()
                                yield {"ref": key, "location": f"line:{n}", "quote": quote}, context
                        continue
                    for location, value in passages(
                        self._data[key], include_tables=grids, include_text=not grids
                    ):
                        found = term.search(value)
                        if not found:
                            continue
                        quote = value[max(0, found.start() - 80) : found.end() + 120]
                        context = (
                            None
                            if term.fullmatch(value.strip())
                            else quote.strip().casefold()
                        )
                        yield (
                            {"ref": key, "location": location, "quote": quote},
                            context,
                        )

        return _search_window(matches(), offset, limit)

    def excerpts(self, identity, keys):
        """Find same-scope textual mentions only. Never scan the native grid a second time."""
        if not text(identity) or not self.documents:
            return {}
        cases = {self.groups.get(self.profile[t]["ref"], {}).get("case") for t in keys}
        require(len(cases) <= 1, "请在同一项目内核实实例")
        token = re.compile(
            r"(?<![A-Za-z0-9_])" + re.escape(identity) + r"(?![A-Za-z0-9_])"
        )
        hits = {}
        for ref in self.documents:
            if self.groups.get(ref, {}).get("case") not in cases:
                continue
            for location, value in passages(self._data[ref], include_tables=False):
                found = token.search(value)
                if not found or value.strip() == identity:
                    continue
                hits[f"d{len(hits) + 1}"] = {
                    "ref": ref,
                    "location": location,
                    "quote": value[max(0, found.start() - 100) : found.end() + 200],
                }
                if len(hits) >= 8:
                    return hits
        return hits

    def _document(self, job, limit):
        ref = job.get("ref")
        require(
            "sql" not in job and (("search" in job) != ("location" in job)),
            "每次只执行一种查询",
        )
        cap = min(40, max(1, limit))
        offset = _offset(job.get("offset", 0))
        more = None
        rows = []
        if "search" in job:
            hits = self.search(job["search"], ref=ref, limit=cap + 1, offset=offset)
            complete = len(hits) <= cap
            if not complete:
                more = {
                    "search": job["search"],
                    **({"ref": ref} if ref else {}),
                    "offset": offset + cap,
                }
            for hit in hits[:cap]:
                rows.append([hit["ref"], hit["location"], hit["quote"], {}])
            logic = f"检索 {ref or '本次输入文档'} · {job['search']}"
        else:
            location = job["location"]
            require(
                text(ref) and ref in self.documents, "按位置读取须指定本次输入文档 ref"
            )
            lines = self._data[ref].get("lines")
            line = re.fullmatch(r"line:([1-9]\d*)", location)
            paged = isinstance(lines, Lines) and line
            if paged:
                result = {"text": lines.window(int(line[1]), offset, 4001)}
            else:
                result = self.read(ref, location)
            logic = f"读取 {ref}/{location}"
            complete = True
            if "shapes" in result and "/table:" not in location:
                shapes = result["shapes"]
                # A slide is a list of shapes. A specific shape, table or paragraph is text.
                page = "/" not in location
                start = offset if page else 0
                require(not start or start < len(shapes), "续读位置超出该页图元范围")
                if len(shapes) > start + cap:
                    more = {"ref": ref, "location": location, "offset": start + cap}
                    complete = False
                for item in shapes[start : start + cap]:
                    details = {
                        k: v
                        for k, v in item.items()
                        if k
                        in {
                            "kind",
                            "id",
                            "parent",
                            "start",
                            "end",
                            "linked",
                            "columns",
                            "rows",
                            "transform",
                        }
                    }
                    value = item.get("text", "")
                    if item["kind"] == "table":
                        value = self.read(ref, item["location"])["text"]
                    pos = 0 if page else offset
                    require(not pos or pos < len(value), "续读位置超出图元原文范围")
                    rows.append(
                        [ref, item["location"], value[pos : pos + 1000], details]
                    )
                    if len(value) > pos + 1000:
                        following = {
                            "ref": ref,
                            "location": item["location"],
                            "offset": pos + 1000,
                        }
                        if page:
                            details["next"] = following
                        else:
                            more = following
                        complete = False
            else:
                value = result["text"]
                start = 0 if paged else offset
                require(not offset or start < len(value), "续读位置超出原文范围")
                rows.append(
                    [
                        ref,
                        location,
                        value[start : start + 4000],
                        {"header": result.get("header")},
                    ]
                )
                complete = len(value) <= start + 4000
                if not complete:
                    more = {"ref": ref, "location": location, "offset": offset + 4000}
        evidence = []
        for k, loc, value, details in rows:
            if text(value):
                evidence.append({"ref": k, "location": loc, "quote": value})
            elif details.get("kind") == "connector":
                evidence.append(
                    {"ref": k, "location": loc, "value": shape_value(details)}
                )
        return {
            "kind": "document",
            "sql": logic,
            "columns": ["ref", "location", "quote", "structure"],
            "rows": rows,
            "complete": complete,
            **({"next": more} if more else {}),
            "reads": [],
            "evidence": evidence,
        }

    def db(self, reads=None, derived=None):
        cn = sqlite3.connect(":memory:", cached_statements=0)
        try:
            cn.execute("pragma temp_store=memory")
            for key, rows in self.tables.items():
                n = len(rows[0])
                cols = ",".join(f'"{column(i + 1)}"' for i in range(n))
                # Expose unambiguous original headers as read-only aliases. The header is
                # always quoted as an identifier, never interpolated into an expression.
                for name, letter in _header_aliases(rows[0]).items():
                    header = name.replace('"', '""')
                    cols += f',"{header}" GENERATED ALWAYS AS ("{letter}") VIRTUAL'
                cn.execute(f"create table {key} (_row integer primary key,{cols})")
                marks = ",".join("?" for _ in range(n + 1))
                cn.executemany(
                    f"insert into {key} values({marks})",
                    (
                        (i, *r[:n], *([None] * max(0, n - len(r))))
                        for i, r in enumerate(rows[1:], 2)
                    ),
                )
            cn.commit()
            cn.execute("pragma query_only=on")
            if hasattr(cn, "setlimit"):
                for k, v in (
                    ("LENGTH", 300000),
                    ("SQL_LENGTH", 6000),
                    ("COMPOUND_SELECT", 48),
                    ("EXPR_DEPTH", 48),
                    ("COLUMN", 256),
                    ("VARIABLE_NUMBER", 0),
                    ("LIKE_PATTERN_LENGTH", 256),
                ):
                    cn.setlimit(getattr(sqlite3, "SQLITE_LIMIT_" + k), v)
            if hasattr(cn, "setconfig") and hasattr(sqlite3, "SQLITE_DBCONFIG_DQS_DML"):
                cn.setconfig(sqlite3.SQLITE_DBCONFIG_DQS_DML, False)
            # Each concurrent evaluation has its own authorization trail.
            cn.set_authorizer(
                partial(
                    self._authorizer,
                    set() if reads is None else reads,
                    set() if derived is None else derived,
                )
            )
            return cn
        except BaseException:
            cn.close()
            raise

    def _authorizer(self, reads, derived, op, table, col, db, origin):
        if op == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if op == sqlite3.SQLITE_READ and table in self.tables and db in (None, "main"):
            reads.add((table, col or "*"))
            if origin:
                derived.add(origin)
            return sqlite3.SQLITE_OK
        # SQLite also reports COUNT(*) over an input-backed CTE as a columnless
        # read with no database. An alias is not a second source of evidence.
        if (
            op == sqlite3.SQLITE_READ
            and db is None
            and col == ""
            and table in derived
            and not table.casefold().startswith(("sqlite_", "pragma_"))
        ):
            return sqlite3.SQLITE_OK
        if op == sqlite3.SQLITE_FUNCTION and (col or "").lower() in {
            "count",
            "max",
            "min",
            "sum",
            "avg",
            "total",
            "abs",
            "length",
            "trim",
            "rtrim",
            "ltrim",
            "replace",
            "substr",
            "substring",
            "round",
            "nullif",
            "coalesce",
            "ifnull",
            "lower",
            "iif",
            "upper",
            "typeof",
            "like",
            "glob",
            "instr",
            "group_concat",
            "row_number",
            "dense_rank",
            "rank",
        }:
            return sqlite3.SQLITE_OK
        return sqlite3.SQLITE_DENY

    def run(self, queries, *, limit=70, full=False):
        """Only the host can request unabridged fields. Bound the entire batch, not just each row."""
        require(
            isinstance(queries, list) and len(queries) <= 25, "每批至多 25 个只读查询"
        )
        remaining = FULL_RESULT_BYTES

        def buffer(values):
            nonlocal remaining
            raw = json.dumps(
                values, ensure_ascii=False, allow_nan=False, separators=(",", ":")
            )
            remaining -= len(raw.encode("utf-8")) + 1
            require(remaining >= 0, "整批查询原文超过 8 MiB，请减少列数或分批导出")
            return list(values)

        result, reads, derived = {}, set(), set()
        with (
            closing(self.db(reads, derived))
            if any("sql" in q for q in queries)
            else nullcontext() as db
        ):
            for job in queries:
                key, sql = job["id"], job.get("sql", "").strip()
                require(
                    re.fullmatch(r"[a-zA-Z][\w-]{0,58}", key) and key not in result,
                    "查询 id 无效或重复",
                )
                item = result[key] = {"purpose": job["purpose"], "sql": sql}
                try:
                    if "search" in job or "location" in job:
                        item["request"] = {
                            k: job[k]
                            for k in ("ref", "search", "location", "offset")
                            if k in job
                        }
                        item.update(self._document(job, limit))
                        item["digest"] = fingerprint(item)
                        continue
                    require(
                        0 < len(sql) <= 6000
                        and re.match(r"(?:SELECT|WITH)\b", sql, re.IGNORECASE)
                        and "\x00" not in sql,
                        "仅支持 SELECT",
                    )
                    end = time.monotonic() + 2
                    db.set_progress_handler(
                        lambda end=end: int(time.monotonic() > end), 5000
                    )
                    reads.clear()
                    derived.clear()
                    cur = db.execute(sql)
                    require(
                        len(
                            {
                                self.groups.get(self.profile[t]["ref"], {}).get("case")
                                for t, _ in reads
                            }
                        )
                        <= 1,
                        "不能拼接不同项目的输入，请各项目分别查询再对比",
                    )
                    require(reads, "查询必须读取本次输入")
                    names = [c[0] for c in cur.description]
                    if full:
                        buffer(names)
                    rows = []
                    for r in cur:
                        if len(rows) == limit:
                            break
                        rows.append(buffer(r) if full else [shorten(v, 210) for v in r])
                    else:
                        item["complete"] = True
                    item.update(
                        columns=names, rows=rows, complete=item.get("complete", False)
                    )
                    item["reads"] = [list(pair) for pair in sorted(reads)]
                    item["digest"] = fingerprint(item)
                except (sqlite3.Error, ValueError, OverflowError) as exc:
                    item["error"] = str(exc)[:200]
        return result


def visible(sources, held=()):
    result = {}
    for ref in sources.refs():
        role = sources.metadata(ref)["role"]
        if role == "input":
            continue
        _, data = sources.get(ref)
        for title, rows in data.get("tables", {}).items():
            for n, row in enumerate(rows, 1):
                for i, value in enumerate(row, 1):
                    key = f"{ref}/{title}!{column(i)}{n}"
                    if key not in held and value is not None and str(value).strip():
                        result[key] = str(value)
        for kind in DOCUMENTS:
            for index, body in enumerate(data.get(kind, []), 1):
                location = f"{kind[:-1]}:{index}"
                key = f"{ref}/{location}"
                if key not in held and compact(body):
                    result[key] = body
    return result


def extract(views, locator, quote):
    require(
        locator in views
        and isinstance(quote, str)
        and (len(compact(quote)) >= 2 or ("!" in locator and quote == views[locator]))
        and compact(quote) in compact(views[locator]),
        f"引文未命中可用原件 {locator} {str(quote)[:50]}",
    )
    ref, location = locator.split("/", 1)
    return {"ref": ref, "location": location, "quote": quote}
