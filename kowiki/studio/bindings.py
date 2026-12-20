"""Scoped, replayable multi-source projections over the standard Ko-wiki query format."""

from __future__ import annotations

import re
from copy import deepcopy

from ..ontology import require
from ..sources import query, validate_mapping, versioned
from . import files, model
from .store import short

FORMAT = "ko-bindings/1"
WORDS = {"single": "取唯一记录", "count": "统计明细行数", "sum": "合计", "distinct": "统计不同值"}


class Inputs:
    def __init__(self, store, s):
        self.store = store
        self.s = s
        self.data = {}

    def get(self, ref, *, runtime):
        if ref not in self.data:
            data = files.read(self.store, self.s, ref, runtime=runtime)
            self.data[ref] = (self.s["docs"][ref], data)
        return self.data[ref]


def describe(spec, scope, rows, missing):
    filters = "，".join(
        k + " = " + model.display(scope if v == "$scope" else v) for k, v in spec.get("where", {}).items()
    )
    action = WORDS.get(spec["op"], "分组计数")
    column = spec.get("field")
    return (
        f"{filters or '全表'}。{action}"
        + (f"「{column}」" if column else "")
        + f"，命中 {len(rows)} 行，缺失 {len(missing)} 行。"
    )


def apply(store, s, profile, actor):
    """Apply to an isolated working copy. An invalid join never commits part of the mapping."""
    require(
        isinstance(profile, dict)
        and set(profile) == {"format", "scope", "inputs", "rules"}
        and profile["format"] == FORMAT,
        "请使用 ko-bindings/1 映射方案",
    )
    scope = short(profile["scope"], 150)
    inputs = profile["inputs"]
    rules = profile["rules"]
    require(
        isinstance(inputs, dict)
        and 0 < len(inputs) <= 24
        and isinstance(rules, list)
        and 0 < len(rules) <= 120,
        "映射方案需包含 1 至 24 个输入和 1 至 120 条规则",
    )
    for ref in inputs.values():
        versioned(ref)
        require(
            ref in s["docs"] and s["docs"][ref]["role"] in ("input", "reference"),
            "只能使用已导入的业务输入和参考资料",
        )
    previous = s.get("bindingProfile", {})
    require(not previous or previous["scope"] == scope, "同一项目不能混合不同范围的映射结果，请另建项目")
    if s["kind"] == "station":
        require(s["fields"]["site"].get("value") in (None, scope), "映射范围与当前站点不一致，请另建项目")
    sources = Inputs(store, s)
    existing = model.facts(s)
    objects = model.catalog(s).objects
    details = []
    changes = {}
    proofs = {}
    for row in rules:
        require(
            isinstance(row, dict) and not set(row) - {"key", "label", "object", "mapping"},
            "规则只能包含 key、label、object 和 mapping",
        )
        k = row.get("key")
        require(
            isinstance(k, str) and re.fullmatch(r"[a-z][a-zA-Z0-9_-]{0,80}", k) and k not in changes,
            "字段代号应以小写字母开头且不能重复",
        )
        spec = row.get("mapping")
        validate_mapping(spec)
        require(
            spec["op"] in WORDS and "$scope" in spec.get("where", {}).values() and "property" not in spec,
            "每条映射需按 $scope 筛选，只支持 single、count、sum 和 distinct",
        )
        result = query(sources, inputs, spec, scope)
        doc = result["source"]
        vals, rows, missing = result["value"], result["rows"], result["missing"]
        require(rows, f"{k} 没有命中记录，请核对主键、筛选条件和范围")
        if missing:
            vals = None
        if k not in s["fields"]:
            require(k not in existing, "不能覆盖已有计算或决策")
            oid = row.get("object")
            require(not oid or oid in objects, "未知对象")
            s["fields"][k] = {
                "label": short(row.get("label") or spec.get("field") or k, 120),
                "object": oid,
                "type": "number" if type(vals) in (float, int) else "string",
                "unit": short(spec.get("unit", ""), 16, empty=True),
                "group": "跨表核对",
            }
        f = s["fields"][k]
        require(f.get("unit", "") == spec.get("unit", ""), f"{k} 的映射与目标单位不相同")
        require(not row.get("object") or f.get("object") == row["object"], f"{k} 所属对象不一致")
        value = model.validate_value(f, vals)
        address = spec["sheet"]
        if spec["op"] == "single":
            address += f"!{result['column']}{rows[0]}"
        note = describe(spec, scope, rows, missing)
        ev = {
            "type": "source",
            "ref": doc["ref"],
            "name": doc["name"],
            "sha": doc["sha"],
            "location": address,
            "header": spec.get("field"),
            "value": vals,
            "scope": scope,
            "rows": rows,
            "column": result["column"],
            "missing": missing,
            "query": deepcopy(spec),
            "reason": note,
        }
        proofs[k] = ev
        changes[k] = value
        details.append(
            {
                "key": k,
                "label": f["label"],
                "before": f.get("value"),
                "after": value,
                "source": doc["name"],
                "location": address,
                "unit": f.get("unit"),
                "reason": note,
                "pending": value is None,
            }
        )
    if s["kind"] == "station":
        require(
            changes.get("site", s["fields"]["site"]["value"]) == scope,
            "请先绑定站点代号，或在本方案为 site 指定一条取值规则",
        )
    model.set_fields(s, changes, actor, "按范围跨表取数", evidence=proofs)
    s["bindingProfile"] = deepcopy(profile)
    return details


def preview(store, s, profile, actor):
    actor.check("author", "reviewer")
    shadow = deepcopy(s)
    return apply(store, shadow, profile, actor.name)


def template(s):
    if s.get("bindingProfile"):
        return s["bindingProfile"]
    result = {"format": FORMAT, "scope": "", "inputs": {}, "rules": []}
    if s["kind"] == "station":
        from .station import SHEETS

        for alias, sheet, fields in SHEETS:
            result["inputs"][alias] = alias + "@1"
            for k, label, unit, *_ in fields:
                spec = {
                    "input": alias,
                    "sheet": sheet,
                    "op": "single",
                    "field": label,
                    "where": {"站点代号": "$scope"},
                }
                if unit:
                    spec["unit"] = unit
                result["rules"].append({"key": k, "mapping": spec})
        result["scope"] = s["fields"]["site"]["value"] or ""
    elif s["kind"] == "stock":
        from .stock import FIELDS

        result["inputs"]["inventory"] = "inventory@1"
        result["rules"] = [
            {
                "key": k,
                "mapping": {
                    "input": "inventory",
                    "sheet": "data",
                    "op": "single",
                    "field": label,
                    "where": {"批次": "$scope"},
                    "unit": "件",
                },
            }
            for k, label in FIELDS.items()
        ]
    else:
        result["inputs"]["inventory"] = "doc-1@1"
        result["rules"] = [
            {
                "key": "itemCount",
                "label": "明细行数",
                "mapping": {
                    "input": "inventory",
                    "sheet": "data",
                    "op": "count",
                    "where": {"编号": "$scope"},
                    "unit": "行",
                },
            }
        ]
    return result
