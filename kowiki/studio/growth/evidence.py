"""Data-only views for a model. Full rows stay in the host. A sealed slide is never indexed."""

from __future__ import annotations

import re
import sqlite3
import time
from collections import Counter
from contextlib import closing

from ...ontology import require
from ...sources import column, compact, fingerprint


def shorten(value, n=110):
    if isinstance(value, str) and len(value) > n:
        return value[:n] + "…"
    return value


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


class Inputs:
    """Read runtime inputs only. Never put project answers or prior queries in this database."""

    def __init__(self, sources, groups=None):
        self.groups = groups or {}
        self.tables = {}
        self.profile = {}
        for ref in sources.refs():
            if sources.metadata(ref)["role"] != "input":
                continue
            _info, data = sources.get(ref, runtime=True)
            require("tables" in data, "试做输入须为表格")
            for name, rows in data["tables"].items():
                if not rows or not rows[0]:
                    continue
                key = f"T{len(self.tables) + 1}"
                self.tables[key] = rows
                self.profile[key] = {
                    "ref": ref,
                    "sheet": name,
                    "rows": len(rows) - 1,
                    "columns": describe(rows),
                }
        require(self.tables, "未找到可用于试做的数据表")

    def db(self):
        cn = sqlite3.connect(":memory:", cached_statements=0)
        try:
            cn.execute("pragma temp_store=memory")
            for key, rows in self.tables.items():
                n = len(rows[0])
                cols = ",".join(f'"{column(i + 1)}"' for i in range(n))
                # Expose unambiguous original headers as read-only aliases. The header is
                # always quoted as an identifier, never interpolated into an expression.
                names = [h.casefold() if isinstance(h, str) else "" for h in rows[0]]
                counts = Counter(names)
                reserved = {column(i + 1).lower() for i in range(n)} | {"_row", "rowid", "_rowid_", "oid"}
                if n <= 900:
                    for i, name in enumerate(names):
                        if (
                            not name
                            or name in reserved
                            or counts[name] != 1
                            or len(name) > 200
                            or "\x00" in name
                        ):
                            continue
                        header = rows[0][i].replace('"', '""')
                        cols += f',"{header}" GENERATED ALWAYS AS ("{column(i + 1)}") VIRTUAL'
                cn.execute(f"create table {key} (_row integer primary key,{cols})")
                marks = ",".join("?" for _ in range(n + 1))
                cn.executemany(
                    f"insert into {key} values({marks})",
                    ((i, *r[:n], *([None] * max(0, n - len(r)))) for i, r in enumerate(rows[1:], 2)),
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
            self.reads = set()
            cn.set_authorizer(self._authorizer)
            return cn
        except BaseException:
            cn.close()
            raise

    def _authorizer(self, op, table, col, db, origin):
        if op == sqlite3.SQLITE_SELECT:
            return sqlite3.SQLITE_OK
        if op == sqlite3.SQLITE_READ and table in self.tables and db in (None, "main"):
            self.reads.add((table, col or "*"))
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

    def run(self, queries, *, limit=70):
        require(isinstance(queries, list) and len(queries) <= 25, "每批至多 25 个只读查询")
        result = {}
        with closing(self.db()) as db:
            for job in queries:
                key, sql = job["id"], job["sql"].strip()
                require(re.fullmatch(r"[a-zA-Z][\w-]{0,58}", key) and key not in result, "查询 id 无效或重复")
                item = result[key] = {"purpose": job["purpose"], "sql": sql}
                try:
                    require(
                        0 < len(sql) <= 6000
                        and re.match(r"(?:SELECT|WITH)\b", sql, re.IGNORECASE)
                        and "\x00" not in sql,
                        "仅支持 SELECT",
                    )
                    end = time.monotonic() + 2
                    db.set_progress_handler(lambda end=end: int(time.monotonic() > end), 5000)
                    self.reads.clear()
                    cur = db.execute(sql)
                    require(
                        len({self.groups.get(self.profile[t]["ref"], {}).get("case") for t, _ in self.reads})
                        <= 1,
                        "不能拼接不同项目的输入，请各项目分别查询再对比",
                    )
                    names = [c[0] for c in cur.description]
                    rows = []
                    for r in cur:
                        if len(rows) == limit:
                            break
                        rows.append([shorten(v, 210) for v in r])
                    else:
                        item["complete"] = True
                    item.update(columns=names, rows=rows, complete=item.get("complete", False))
                    require(self.reads, "查询必须读取本次输入")
                    item["reads"] = [list(pair) for pair in sorted(self.reads)]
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
        for kind in ("slides", "lines"):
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
        and len(compact(quote)) >= 2
        and compact(quote) in compact(views[locator]),
        f"引文未命中可用原件 {locator} {str(quote)[:50]}",
    )
    ref, location = locator.split("/", 1)
    return {"ref": ref, "location": location, "quote": quote}
