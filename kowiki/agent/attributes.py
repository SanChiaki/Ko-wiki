"""Instance receipts. Freeze physical rows once, independently of the model's query window.

Column citations from learning describe where to look. Only an explicit value binding
or the verified identity can assign an ontology value. Keep other inputs identifiable.
"""

from __future__ import annotations

import re
from collections import defaultdict

from openpyxl.utils import column_index_from_string

from ..ontology import require
from ..registry import digest
from . import instances
from .definition import encode

FORMAT = "ko-instance-values/1"


def catalog(graph):
    fields = {}
    for owner, obj in graph["objects"].items():
        for name, spec in (obj.get("fields") or obj.get("properties") or {}).items():
            if not isinstance(spec, dict):
                continue
            path = owner + "." + name
            fields[path] = {
                "path": path,
                "owner": owner,
                "object": obj.get("label") or owner,
                "label": spec.get("label") or name,
                "type": spec.get("type", ""),
                "unit": spec.get("unit", ""),
            }
    return fields


def identifier(field):
    name = field["path"].rpartition(".")[2]
    return bool(
        re.search(r"(?:^id$|^key$|Id$|ID$|Key$|_id$|_key$)", name)
        or re.search(r"(?:唯一标识|唯一编号|编号|主键)$", field["label"])
    )


def default_plan(inputs, graph):
    """Only an unambiguous, named identifier. Never choose a key by uniqueness alone."""
    fields = catalog(graph)
    keys = [f for f in fields.values() if f["type"] and identifier(f)]
    candidates = []
    multiple = False
    named_key = False
    for table, info in inputs.profile.items():
        if info["rows"] < 2:
            continue
        multiple = True
        for col, (_, _, distinct, _) in info["columns"].items():
            header = inputs.tables[table][0][column_index_from_string(col) - 1]
            if distinct < 2 or not isinstance(header, str):
                continue
            if re.search(r"(?:编号|唯一标识|主键|\bID|[a-z]Id|_id)$", header) or header == "id":
                named_key = True
            for f in keys:
                if header in (f["path"], f["label"], f["path"].rpartition(".")[2]):
                    candidates.append(
                        {"object": f["owner"], "table": table, "key": col, "bindings": {f["path"]: col}}
                    )
    if len(candidates) == 1:
        return candidates[0], True
    return None, bool(multiple and fields and (keys or named_key))


def _column(inputs, table, col):
    pos = instances._col(inputs, table, col)
    header = inputs.tables[table][0][pos]
    require(header is not None and str(header).strip(), "不能绑定无表头的属性列")
    return pos


def _bindings(inputs, index, fields):
    """Explicit links use table-qualified keys. Candidate joins alone are not bindings."""
    master = index["table"]
    plan = index["plan"]
    provided = plan.get("bindings", {})
    require(isinstance(provided, dict) and len(provided) <= 500, "bindings 须为属性路径与来源列的对应表")
    mapping = {}
    for path, spec in provided.items():
        require(path in fields and fields[path]["type"], "请核对实例属性完整路径 " + str(path)[:100])
        if isinstance(spec, str):
            spec = {"column": spec}
        require(
            isinstance(spec, dict) and set(spec) <= {"table", "key", "column", "unit"} and "column" in spec,
            "属性只能绑定实际的表、标识列、值列和单位",
        )
        table, col = spec.get("table", master), spec["column"]
        require(table in index["tables"], "请在 sources 登记属性来源表")
        key = spec.get("key", index["column"] if table == master else None)
        require(
            (table == master and key == index["column"])
            or (
                table != master and any(v["table"] == table and v["column"] == key for v in index["sources"])
            ),
            "属性须指定该表已登记的标识列，不能任选一个候选列",
        )
        _column(inputs, table, col)
        unit = fields[path]["unit"]
        require("unit" not in spec or spec["unit"] == unit, "属性取值单位与定义不符")
        mapping[path] = [{"table": table, "column": col, "key": key, "kind": "bound"}]
    return mapping


def capture(inputs, graph, index, docs, *, references=None, historical=False):
    """Materialise a bounded, sparse receipt of source cells under the frozen plan."""
    fields = catalog(graph)
    mapping = _bindings(inputs, index, fields)
    master = index["table"]
    # Keep all primary input columns in the original order, including unbound fields.
    columns = defaultdict(set)
    columns[master].update(inputs.profile[master]["columns"])
    # Learning evidence is never promoted to a typed assignment, even for the same file.
    for path, sources in (references or {}).items():
        if path not in fields:
            continue
        for item in sources:
            if not any(
                (src["table"], src["column"]) == (item["table"], item["column"])
                for src in mapping.get(path, [])
            ):
                mapping.setdefault(path, []).append({**item, "kind": "source"})
    mappings = defaultdict(set)
    for items in mapping.values():
        for item in items:
            if item["table"] != master:
                columns[item["table"]].add(item["column"])
                mappings[item["table"]].add(item["key"])
    grids = {}
    budget = 4_000_000
    for table, selected in columns.items():
        names = sorted(selected, key=column_index_from_string)
        meta = inputs.profile[table]
        if table == master:
            rows = {n for r in index["entities"].values() for n in r["rows"]}
        else:
            keys = [table + "!" + c for c in mappings[table]]
            rows = {n for r in index["entities"].values() for key in keys for n in r["links"].get(key, [])}
        positions = [column_index_from_string(c) - 1 for c in names]
        budget -= len(positions) * len(rows)
        require(budget >= 0, "实例取值超过 400 万格，请拆分输入范围")
        table_rows = inputs.tables[table]
        grid = {
            "headers": {c: table_rows[0][pos] for c, pos in zip(names, positions)},
            "rows": {
                str(n): [instances._cell(table_rows[n - 1], pos) for pos in positions] for n in sorted(rows)
            },
        }
        if meta.get("native"):
            grid["locations"] = {
                str(n): {c: inputs.origin(table, n, c)["location"] for c in names} for n in sorted(rows)
            }
        grids[table] = grid
    return {
        **index,
        "format": FORMAT,
        "inputs": [d["sha"] for d in docs],
        "catalog": fields,
        "bindings": mapping,
        "grids": grids,
        "historical": historical,
    }


def receipt(index):
    raw = encode(index).encode()
    require(len(raw) <= 64 * 1024**2, "逐实例取值超过 64 MiB，请拆分输入范围")
    return {
        "format": FORMAT,
        "sha": digest(raw),
        "total": len(index["entities"]),
        "columns": len(index["grids"][index["table"]]["headers"]),
        "bound": len(index["bindings"]),
        "properties": len(index["catalog"]),
    }


def check(index, plan, docs):
    require(
        index.get("format") == FORMAT
        and index["plan"] == plan
        and index["inputs"] == [d["sha"] for d in docs],
        "实例取值与原始输入或索引定义不一致",
    )


def _rows(index, entity, source):
    if source["table"] == index["table"]:
        return entity["rows"]
    return entity["links"].get(source["table"] + "!" + source["key"], [])


def _cell(index, table, col, n, position):
    grid = index["grids"][table]
    doc = index["tables"][table]
    location = grid.get("locations", {}).get(str(n), {}).get(col) or f"{doc['sheet']}!{col}{n}"
    return {
        "table": table,
        "ref": doc["ref"],
        "file": doc.get("name", ""),
        "column": col,
        "header": grid["headers"][col],
        "location": location,
        "value": grid["rows"][str(n)][position],
    }


def _typed(field, value):
    # A CSV stores numbers as text. Only parse canonical decimals for explicit numeric fields.
    if (
        field["type"] in ("integer", "number")
        and isinstance(value, str)
        and len(value) <= 48
        and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value.strip())
    ):
        value = float(value) if "." in value else int(value)
    instances._check_type(field, field["label"], value, attribute=True)
    return value


def _blank(value):
    return value is None or isinstance(value, str) and not value.strip()


def _error(value):
    return not _blank(value) and instances._key(value) is None


def _resolve(field, observed, single):
    """A blank alongside a value is a disagreement. Keep every source row visible."""
    if all(_blank(value) for value in observed):
        return {"status": "empty"}
    if any(_error(v) for v in observed):
        return {"status": "error"}
    try:
        values = [None if _blank(v) else _typed(field, v) for v in observed]
    except ValueError:
        return {"status": "invalid"}
    if len({instances._key(v) for v in values}) != 1:
        return {"status": "conflict" if single else "multiple"}
    return {"status": "value", "value": values[0]}


def detail(index, entity_id, facts=None, *, owner="", raw=False, path_filter=""):
    """One member, all declared properties. Do not broadcast a group or use display scope as a key."""
    require(entity_id in index["entities"], "实例不属于本次试做")
    entity = index["entities"][entity_id]
    positions = {t: {c: i for i, c in enumerate(grid["headers"])} for t, grid in index["grids"].items()}
    recorded = defaultdict(list)
    for key, fact in (facts or {}).items():
        if (
            fact.get("instance") == entity_id
            and fact.get("field")
            and not (fact.get("staleBy") or fact.get("supersededBy"))
        ):
            recorded[fact["object"] + "." + fact["field"]].append(
                {"record": key, "value": fact.get("value"), "pending": bool(fact.get("pending"))}
            )
    properties = []
    for path, field in index["catalog"].items():
        if (owner and owner != field["owner"]) or (path_filter and path != path_filter):
            continue
        sources = index["bindings"].get(path, [])
        cells = []
        for item in sources:
            table, col = item["table"], item["column"]
            for n in _rows(index, entity, item):
                cells.append({**_cell(index, table, col, n, positions[table][col]), "kind": item["kind"]})
        row = {**field, "cells": cells, "records": recorded[path]}
        observed = [v["value"] for v in cells if v["kind"] == "bound"]
        observed.extend(v["value"] for v in recorded[path] if not v["pending"])
        if observed:
            row.update(
                _resolve(
                    field, observed, bool(recorded[path]) or any(c["table"] == index["table"] for c in cells)
                )
            )
        elif recorded[path]:
            row["status"] = "pending"
        elif cells:
            values = [v["value"] for v in cells if not _blank(v["value"])]
            row["status"] = "empty" if not values else "error" if all(map(_error, values)) else "source"
        else:
            row["status"] = "unmatched" if sources else "unmapped"
            if not sources and index["plan"].get("unmapped"):
                row["reason"] = index["plan"]["unmapped"]
        properties.append(row)
    require(not owner or properties, "找不到本次定义的对象属性")
    result = {
        "id": entity_id,
        "key": entity["key"],
        "groups": entity["groups"],
        "fields": properties,
        "historical": index["historical"],
    }
    if raw:
        table = index["table"]
        result["inputs"] = [
            _cell(index, table, c, n, pos) for n in entity["rows"] for c, pos in positions[table].items()
        ]
    return result


def mapped_plan(inputs, graph, plan, *, required=False):
    """The model supplies addresses, never per-row values. Retain unmatched columns as input only."""
    catalog_fields = catalog(graph)
    require(
        isinstance(plan, dict) and isinstance(plan.get("bindings", {}), dict),
        "instances 需要主表定义和按属性路径登记的 bindings",
    )
    bindings = dict(plan.get("bindings", {}))
    main = plan["object"]
    key = plan["key"]
    table = plan["table"]
    require(table in inputs.profile, "请检查实例主表")
    headings = defaultdict(list)
    for col in inputs.profile[table]["columns"]:
        header = inputs.tables[table][0][column_index_from_string(col) - 1]
        if header:
            headings[str(header)].append(col)
    named = defaultdict(set)
    for path, f in catalog_fields.items():
        if f["owner"] == main and f["type"]:
            for name in (f["path"], f["label"], path.rpartition(".")[2]):
                named[name].add(path)
    options = defaultdict(set)
    for header, cols in headings.items():
        if len(named[header]) == 1:
            options[next(iter(named[header]))].update(cols)
    for path, cols in options.items():
        if len(cols) == 1 and path not in bindings and identifier(catalog_fields[path]) == (key in cols):
            bindings[path] = next(iter(cols))
    if required:
        identity = [
            p for p, f in catalog_fields.items() if f["owner"] == main and f["type"] and identifier(f)
        ]
        if identity:
            require(
                any(
                    bindings.get(p) == key
                    or (
                        isinstance(bindings.get(p), dict)
                        and bindings[p].get("table", table) == table
                        and bindings[p].get("column") == key
                    )
                    for p in identity
                ),
                "请在 instances 的 plan.bindings 中把主对象标识属性绑定到主键列。如 "
                + identity[0]
                + " 对应 "
                + key,
            )
        missing = [p for p, f in catalog_fields.items() if f["type"] and p not in bindings]
        if missing:
            require(
                plan.get("unmapped"),
                f"还有 {len(missing)} 项属性未绑定，如 "
                + "、".join(missing[:3])
                + "。请补齐可核实的列，并在 plan.unmapped 说明剩余缺口。",
            )
    if "unmapped" in plan:
        require(
            isinstance(plan["unmapped"], str) and 0 < len(plan["unmapped"].strip()) <= 300,
            "请用 300 字以内的文字说明未映射的属性",
        )
    return {**plan, **({"bindings": bindings} if bindings else {})}


def automatic(inputs, graph, plan):
    """A partial match can suggest a plan. Never skip another potential source silently."""
    suggestion = mapped_plan(inputs, graph, plan)
    bound = suggestion["bindings"]
    remaining = [p for p, f in catalog(graph).items() if f["type"] and p not in bound]
    if remaining:
        more = any(
            info["rows"] and (table != plan["table"] or set(info["columns"]) - set(bound.values()))
            for table, info in inputs.profile.items()
        )
        if more:
            return suggestion, False
        suggestion["unmapped"] = "可用输入列已全部绑定，其他属性尚无直接来源。"
    return suggestion, True


def collect(inputs, graph, plan, docs, *, required=False):
    frozen = mapped_plan(inputs, graph, plan, required=required)
    return capture(inputs, graph, instances.build(inputs, graph, frozen), docs)


def target(index, task, row, facts):
    """Only a physical row or a calculation on already scoped inputs can write to a member."""
    members = instances.targets(index, task["targets"])
    require(len(members) == 1 and members[0] in index["entities"], "逐项属性须指定一个实例编号，不能使用组号")
    entity = index["entities"][members[0]]
    if "cell" in task:
        table, address = task["cell"].split("!")
        col, number = re.fullmatch(r"([A-Z]+)([0-9]+)", address).groups()
        path = task["field"]
        sources = index["bindings"].get(path, [])
        if sources:
            matches = any(
                s["kind"] == "bound"
                and s["table"] == table
                and s["column"] == col
                and int(number) in _rows(index, entity, s)
                for s in sources
            )
        else:
            matches = table == index["table"] and int(number) in entity["rows"]
        require(matches, "属性单元格与已绑定的来源列或目标实例的标识行不一致")
        require(not _error(row["value"]), "原单元格报错，请核对来源或登记待核判断")
        if sources and row["value"] is not None:
            # Keep the literal cell in evidence; the record follows its declared scalar type.
            row["value"] = _typed(index["catalog"][path], row["value"])
    else:
        require(
            row["parents"] and all(facts[k].get("instance") == members[0] for k in row["parents"]),
            "逐实例计算须引用同一实例的已绑定取值，汇总或单值 SQL 不能直接分配给单项",
        )
    row["instance"] = members[0]
