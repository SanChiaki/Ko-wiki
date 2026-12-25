"""Materialise project-local candidates from an explicit, reproducible allocation of columns.

The model proposes which keys and partitions matter. Exact matches in other tables
are *candidates*, never permissions to infer a value. A population is not a decision.
"""
from __future__ import annotations

import math
import re
from collections import defaultdict

from openpyxl.utils import column_index_from_string

from ..ontology import require
from ..sources import fingerprint
from .artifacts.scene import short

GUIDE = """
批量业务对象须用 instances 建立实例索引和属性列映射。job.population 已有索引时先核对主键和 bindings。job.suggestedInstancePlan 仅是建议，须核对和补齐后调用 instances。
{"tool":"instances","plan":{"object":"主对象完整id","table":"T1","key":"A","sources":{"T2":["A","B"],"T3":["A"]},
"bindings":{"主对象完整id.标识属性":"A","完整对象id.属性键":"D","其他对象id.属性键":{"table":"T2","key":"B","column":"C"}},
"fields":{"kind":{"label":"分类","column":"D"},"size":{"label":"规模","sum":["F","G"]},"check":{"label":"另一口径","column":"H"}},
"views":[{"label":"场景条件组合","by":["kind","size"]},{"label":"对照分组","by":["kind","check"]}]}}
主表尽量覆盖全部候选，不默认所有行都纳入实施。sources 列出其余表可能对应同一主对象的标识列，不同口径分列，匹配不代表已确认。
bindings 按 job.instanceFields 或定义逐项核对，填写能直接取值的属性完整路径和列。主表用列字母，跨表须同时指定 sources 中确认的标识列 key。只声明物理映射，运行时自动逐项记录全部原行，不能把合计、示例、单位不符或推断结果当成原值。缺证留空。逐项核对全部属性。仍有未映射属性时，用 plan.unmapped 简要说明缺少哪些列或哪些需要计算，不能默默跳过。
fields 取主表中区分场景的现状、目标及核验字段。单列用 column，确需合计才用 sum，逐列列举，缺值不补零。
每种场景视角按会改变结论的少数条件联合分组，可将不同口径分别分组。缺少条件的组单列，不能照搬示例字段。
建立实例索引后继续取证，首条 targets 或落稿后索引锁定，不可重复建立。单项 cell 属性或仅据同一实例属性的计算可附 field 和 targets:["E编号"]，不要给汇总 SQL 贴上实例编号。inspect 加 instance 和 properties:["完整属性路径"] 可回查该实例的值和来源。
"""

USAGE = """
job.population 已有索引时直接使用其中编号。若未列出需要的组，使用 {"tool":"inspect","groups":["真实维度值"]}，也可传空数组和 offset 分页。inspect 加 group 可查组内标识。
知道实例标识时用 {"tool":"inspect","instance":"标识"} 查编号，核对返回的 key 和原行。逐项判断要逐项记录不同的值和依据。若同一结论和依据确实适用于多个成员，可在同一条判断的 targets 列出这些 E 编号。只写 scope 或在表格中列出成员不会建立关联。
组号只标范围，组内数量和资格仍要取证。对具体实例或分组作判断时，record 中的 decision 项请填 targets:["G…"] 或 ["E…"]（用索引返回的真实编号），范围写 scope，项目级判断明确写 targets:[]。有 job.instanceRequirement 时，先建立实例索引。有索引后登记属性或判断必须显式填写 targets。只判断一个成员时用其 E 编号；所属组可写入依据，不能把成员个案绑定给整组。
用 results 对象登记能明确的决策结果，以已定义的结果字段名作键。严格核对 resultTypes 或 results 中的 type。
number / integer 只填数值，boolean 只填 true/false，未知填 null。描述、范围、单位写在 value 和 why 中。
请分批提交决策，每批建议 1 至 4 项。按分组做出的具体判断要在 targets 中指定对应编号。
整份交付逐项核对适用决策，关联实际引用，缺证写 pending 并说明影响，不适用写 outside 说明理由。不可为凑覆盖率虚构执行。
"""


def _key(v):
    if v is None or (isinstance(v, str) and (not v.strip() or v.strip().upper() in
                                              {"#N/A", "#VALUE!", "#REF!", "#DIV/0!", "#NULL!", "#NUM!", "#NAME?"})):
        return None
    return (type(v).__name__, v)


def _col(source, table, code):
    require(isinstance(code, str) and re.fullmatch("[A-Z]{1,3}", code)
            and code in source.profile[table]["columns"], f"找不到 {table} 的列 {str(code)[:32]}")
    return column_index_from_string(code) - 1


def _cell(row, pos):
    return row[pos] if pos < len(row) else None


def _measure(row, columns, summed):
    raw = [_cell(row, i) for i in columns]
    if not summed:
        return raw[0] if _key(raw[0]) else None
    # CSV and native document grids retain literal strings. Only an explicit
    # sum may parse plain decimal quantities, never identifiers or unit labels.
    nums = []
    for v in raw:
        if isinstance(v, str) and len(v) <= 48 and re.fullmatch(r"[+-]?\d+(?:\.\d+)?", v.strip()):
            v = float(v) if "." in v else int(v)
        if type(v) not in (float, int) or not math.isfinite(v):
            return None
        nums.append(v)
    total = sum(nums)
    return total if math.isfinite(total) else None


def _alternatives(inputs, mapping, links):
    """Flag a better-matching candidate without silently changing identity or joining a row."""
    candidates = []
    budget = 2_000_000
    for table in dict.fromkeys(x["table"] for x in links):
        selected = [x for x in links if x["table"] == table]
        rows = inputs.tables[table]
        best = max(s["matched"] for s in selected)
        if min(len(mapping), len(rows)-1) < 5 or best >= min(len(mapping), len(rows)-1):
            continue
        for col, info in inputs.profile[table]["columns"].items():
            if info[2] <= best or col in (v["column"] for v in selected):
                continue
            budget -= len(rows)
            if budget < 0:
                return candidates
            pos = _col(inputs, table, col)
            matches = {_key(_cell(r, pos)) for r in rows[1:]} & mapping.keys()
            if len(matches) > best and len(matches) >= max(5, info[2]*.5):
                candidates.append({"table": table, "column": col, "label": info[0],
                                   "matched": len(matches), "distinct": info[2],
                                   "insteadOf": best})
    return candidates


def build(inputs, graph, plan):
    """Produce an immutable lookup. Row numbers refer to the original logical input grids."""
    require(isinstance(plan, dict), "需要实例索引定义")
    obj, table, code = plan["object"], plan["table"], plan["key"]
    require(obj in graph["objects"] and table in inputs.tables, "核对主对象与主表编号")
    primary = _col(inputs, table, code)
    dims = plan.get("fields", {})
    views = plan.get("views", [])
    require(isinstance(dims, dict) and len(dims) <= 40 and isinstance(views, list) and len(views) <= 10,
            "实例字段最多 40 个，场景视角最多 10 个")
    fields = []
    for k, f in dims.items():
        require(isinstance(k, str) and 0 < len(k) <= 80 and isinstance(f, dict)
                and ("sum" in f) != ("column" in f), "每项使用 column 或 sum")
        cols = f.get("sum", [f.get("column")])
        require(isinstance(cols, list) and 1 <= len(cols) <= 100 and len(set(cols)) == len(cols),
                "合计列需逐一列出且不可重复")
        fields.append({"key": k, "label": short(f["label"], 100), "columns": cols, "sum": "sum" in f})
    field_index = {f["key"]: i for i, f in enumerate(fields)}
    for v in views:
        short(v["label"], 100)
        by = v["by"]
        require(isinstance(by, list) and 1 <= len(by) <= 12 and len(set(by)) == len(by)
                and all(k in dims for k in by), "视角须引用已有字段且不能重复")
    extra = plan.get("sources", {})
    require(isinstance(extra, dict) and len(extra) <= 100, "来源表清单无效")
    joins = []
    for t, cols in extra.items():
        if isinstance(cols, str):
            cols = [cols]
        require(t in inputs.tables and isinstance(cols, list) and 1 <= len(cols) <= 6
                and len(set(cols)) == len(cols), "请核对来源表和可选标识列")
        for c in cols:
            _col(inputs, t, c)
            if (t, c) != (table, code):
                joins.append((t, c))
    require(len(inputs.tables[table]) * (len(fields) + len(views) + 1)
            + sum(len(inputs.tables[t]) for t, _ in joins) <= 4_000_000, "请缩小实例范围或减少视角")
    mapping = defaultdict(list)
    blank = []
    for n, row in enumerate(inputs.tables[table][1:], 2):
        key = _key(_cell(row, primary))
        if key is None:
            blank.append(n)
        else:
            mapping[key].append(n)
    require(mapping, "主表没有有效标识")
    refs = {t: {"ref": inputs.profile[t]["ref"], "sheet": inputs.profile[t]["sheet"]}
            for t in dict.fromkeys([table, *(t for t, _ in joins)])}
    links, matches = [], defaultdict(dict)
    for t, c in joins:
        col = _col(inputs, t, c)
        index = defaultdict(list)
        missing = 0
        for row_id, row in enumerate(inputs.tables[t][1:], 2):
            k = _key(_cell(row, col))
            if k is not None:
                index[k].append(row_id)
            else:
                missing += 1
        common = index.keys() & mapping.keys()
        for k in common:
            matches[k][t + "!" + c] = index[k]
        links.append({"table": t, "column": c, "rows": len(inputs.tables[t])-1,
                      "distinct": len(index), "matched": len(common), "blank": missing,
                      "unmatched": len(index) - len(common), "candidate": True})
    alternatives = _alternatives(inputs, mapping, links)
    ids, groups, group_keys = {}, {}, {}
    positions = [[_col(inputs, table, c) for c in f["columns"]] for f in fields]
    for key, row_ids in mapping.items():
        entity = "E" + fingerprint([obj, table, code, key])[:16]
        require(entity not in ids, "实例标识冲突")
        rows = [inputs.tables[table][n-1] for n in row_ids]
        cells, ambiguous = [], []
        for f, pos in zip(fields, positions):
            values = [_measure(r, pos, f["sum"]) for r in rows]
            if len({_key(x) for x in values}) > 1:
                ambiguous.append(f["key"])
                cells.append(None)
            else:
                cells.append(values[0])
        memberships = []
        for number, v in enumerate(views):
            values = [cells[field_index[k]] for k in v["by"]]
            identity = (number, tuple(_key(x) for x in values))
            if identity not in group_keys:
                gid = "G" + fingerprint([obj, table, code, v["by"], number, values])[:12]
                require(gid not in groups, "分组标识冲突")
                group_keys[identity] = gid
                groups[gid] = {"id": gid, "view": number, "values": values,
                               "complete": None not in values, "members": []}
            gid = group_keys[identity]
            memberships.append(gid)
            groups[gid]["members"].append(entity)
        native = {}
        if inputs.profile[table].get("native"):
            native = {c: inputs.origin(table, row_ids[0], c)["location"]
                      for c in dict.fromkeys([code, *(c for f in fields for c in f["columns"])])}
        ids[entity] = {"id": entity, "key": key[1], "rows": row_ids, "values": cells,
                       "disputed": ambiguous, "groups": memberships, "links": matches.get(key, {}),
                       **({"native": native} if native else {})}
    return {"object": obj, "label": graph["objects"][obj]["label"], "table": table, "column": code,
            "fields": fields, "views": views, "tables": refs, "sources": links, "missingKeys": blank,
            "entities": ids, "groups": groups, "plan": plan, "alternatives": alternatives}


def summary(index, limit=12, *, view_number=None, group_start=0, selected=""):
    """The Agent sees the top groups. Desktop clients can page through a single view."""
    require(type(group_start) is int and group_start >= 0, "分组起始位置无效")
    if view_number is not None:
        require(type(view_number) is int and 0 <= view_number < len(index["views"]), "请检查分组口径")
    if selected:
        require(selected in index["groups"] and index["groups"][selected]["view"] == view_number,
                "请核对分组与口径")
    groups = list(index["groups"].values())
    examples = []
    labels = {d["key"]: d["label"] for d in index["fields"]}
    for i, view in enumerate(index["views"]):
        rows = [g for g in groups if g["view"] == i]
        rows.sort(key=lambda g: (not g["complete"], -len(g["members"])))
        start = group_start if view_number == i else 0
        if selected and view_number == i:
            position = next(n for n, g in enumerate(rows) if g["id"] == selected)
            start = position // limit * limit
        shown = rows[start:start + limit]
        examples.append({"label": view["label"], "dimensions": [labels[k] for k in view["by"]],
                         **({"start": start} if view_number is not None else {}),
                         "total": len(rows), "unclassified": sum(len(g["members"]) for g in rows if not g["complete"]),
                         "groups": [{"id": g["id"], "values": g["values"], "count": len(g["members"]),
                                     "complete": g["complete"]} for g in shown]})
    return {**{k: index[k] for k in ("label", "object", "table", "column", "tables", "sources", "fields")},
            "total": len(index["entities"]), "missingKeys": len(index["missingKeys"]),
            "bindings": index["plan"].get("bindings", {}),
            **({"unmapped": index["plan"]["unmapped"]} if index["plan"].get("unmapped") else {}),
            "alternatives": index.get("alternatives", [])[:20],
            "duplicates": sum(len(x["rows"]) > 1 for x in index["entities"].values()), "views": examples}


def find_groups(index, values, *, offset=0, limit=20):
    """Match whole dimension values, including small groups omitted by the summary."""
    require(isinstance(values, list) and len(values) <= 12 and all(
        type(v) in (int, float, str, bool) and len(str(v)) <= 200 for v in values
    ), "请提供要查找的维度值列表")
    require(type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 100, "请核对分页范围")
    terms = {str(v).strip().casefold() for v in values}
    found = [g for g in index["groups"].values()
             if terms <= {str(v).strip().casefold() for v in g["values"] if v is not None}]
    return {"total": len(found), "offset": offset, "groups": [
        {"id": g["id"], "values": g["values"], "count": len(g["members"]), "complete": g["complete"],
         "view": index["views"][g["view"]]["label"]}
        for g in found[offset:offset+limit]
    ]}


def page(index, *, group="", query="", offset=0, limit=25, allowed=None):
    require(type(offset) is int and 0 <= offset and type(limit) is int and 1 <= limit <= 100,
            "请核对分页范围")
    require(isinstance(query, str) and len(query) <= 140, "检索条件过长")
    entities = index["entities"]
    require(not group or group in index["groups"], "该分组不在本次索引")
    selected = index["groups"][group]["members"] if group else entities
    rows = [entities[k] for k in selected if (allowed is None or k in allowed)
            and (not query or query.casefold() in str(entities[k]["key"]).casefold() or k == query)]
    return {"total": len(rows), "offset": offset, "rows": rows[offset:offset + limit]}


def targets(index, value):
    require(isinstance(value, list) and len(value) <= 100 and len(value) == len(set(value)),
            "实例范围须为不重复的编号列表")
    require(not value or (index and all(key in index["entities"] or key in index["groups"] for key in value)),
            "实例或分组不在本次索引内")
    return value


def _check_type(field, name, value, *, attribute=False):
    if value is None:
        return
    kind = field.get("type")
    hint = (f"请核对属性类型 {name} 应为 {kind or 'string'}，原值不符时请省略 field"
            if attribute else f"请核对结果类型 {name} 应为 {kind or 'string'}，未知可留 null，把说明写入 value")
    require((kind in ("number", "integer") and type(value) in (int, float)
             and math.isfinite(value) and (kind != "integer" or type(value) is int))
            or (kind == "boolean" and type(value) is bool)
            or (kind not in ("boolean", "number", "integer") and isinstance(value, str)
                and 0 < len(value.strip()) <= 720),
            hint)


def bind_field(graph, path, row):
    """Only bind an explicit, typed attribute. A scope or matching label is insufficient."""
    require(isinstance(path, str), "请提供完整的对象属性路径")
    owner, _, name = path.rpartition(".")
    require(owner not in graph["decisions"], "决策取值请使用 results")
    obj = graph["objects"].get(owner, {})
    field = (obj.get("fields") or obj.get("properties") or {}).get(name)
    require(isinstance(field, dict) and field.get("type"), "未定义的对象属性，请核对完整路径 " + path[:100])
    _check_type(field, name, row["value"], attribute=True)
    unit = field.get("unit") or ""
    require(not unit or not row["unit"] or unit == row["unit"], "记录单位与对象属性定义不符")
    row.update(object=owner, field=name, unit=row["unit"] or unit)


def result_fields(decision, key, data):
    require(isinstance(data, dict), "results 必须是字段与值的对应表")
    out = {}
    for prop, value in data.items():
        name = prop.removeprefix(key + ".")
        field = decision.get("results", {}).get(name)
        require(field and name not in out, "未定义或重复的决策结果 " + name[:70])
        _check_type(field, name, value)
        out[name] = value
    return out
