"""A reviewed delivery unit travels with the output policy, separately from past cases.

A unit is a repeatable piece of the deliverable that can be checked on its own.
The model suggests intent and components. Only explicitly selected, observable
requirements can block acceptance. Free text is not a program or a passing test.
"""

from __future__ import annotations

import math
import re
import unicodedata

from ...ontology import require
from ...sources import fingerprint, inspect_package


def _phrase(value, size, label, *, optional=False):
    require(
        isinstance(value, str) and len(value) <= size and (optional or value.strip()),
        f"请检查{label}（至多 {size} 字）",
    )
    return value.strip()


def _list(value, size=80, limit=32, *, field="内容"):
    require(isinstance(value, list), f"{field} 应为短语列表")
    require(len(value) <= limit, f"{field} 有 {len(value)} 条，请合并为不超过 {limit} 条短语")
    return [_phrase(v, size, field) for v in value]


def normalize(value):
    return re.sub(
        r"[\s\u200b·*＊]+", "", unicodedata.normalize("NFKC", value)
    ).casefold()


def _part(raw):
    require(isinstance(raw, dict), "请检查交付区域")
    kind = raw.get("kind")
    require(
        kind in ("diagram", "table", "text", "chart", "image", "other"),
        "请检查区域内容形式",
    )
    box = raw.get("box", [0, 0, 100, 100])
    require(
        isinstance(box, list)
        and len(box) == 4
        and all(
            type(v) in (int, float) and 0 <= v <= 100 and math.isfinite(v) for v in box
        )
        and 0 < box[2] <= 100 - box[0] + 0.01
        and 0 < box[3] <= 100 - box[1] + 0.01,
        "受检区域必须落在页面内，且有宽度和高度",
    )
    result = {
        "name": _phrase(raw.get("name"), 80, "区域名称"),
        "kind": kind,
        "box": list(box),
        "show": _phrase(raw.get("show", ""), 600, "呈现要求", optional=True),
        "anchors": _list(raw.get("anchors", []), limit=12, field="区域标识 anchors"),
        "columns": _list(raw.get("columns", []), field="表头 columns"),
        "subjects": _list(raw.get("subjects", []), limit=60, field="首列项目 subjects"),
    }
    require(
        kind == "table" or not (result["subjects"] or result["columns"]),
        "只有表格区域能指定列与项目",
    )
    require(type(raw.get("conditional", False)) is bool, "条件区域标志格式不正确")
    if raw.get("conditional"):
        require(result["show"], "请写清区域在什么情况下才需要出现")
        result["conditional"] = True
    if "singleDiagram" in raw:
        require(
            kind == "diagram" and type(raw["singleDiagram"]) is bool,
            "请标明示意图中的提示词是图注还是分图标题",
        )
        result["singleDiagram"] = raw["singleDiagram"]
    for field in ("anchors", "columns", "subjects"):
        values = result[field]
        require(
            all(all(normalize(a) for a in v.split("/")) for v in values),
            "检查项不能为空",
        )
        choices = [normalize(v) for label in values for v in label.split("/")]
        require(len(set(choices)) == len(choices), "同一区域有重复的检查项或别名")
    for field, description in (("filled", "必填列"), ("uniqueBy", "唯一组合")):
        if field not in raw:
            continue
        values = _list(raw[field])
        resolved = []
        for v in values:
            matches = [
                name
                for name in result["columns"]
                if normalize(v) in {normalize(a) for a in [name, *name.split("/")]}
            ]
            require(
                len(matches) == 1 and matches[0] not in resolved,
                f"请从表头中选择不重复的{description}",
            )
            resolved.append(matches[0])
        if resolved:
            result[field] = resolved
    return result


def unit(raw):
    """Explicit projection: do not propagate examples, evidence, screenshots or file names."""
    require(isinstance(raw, dict), "交付单元格式错误")
    parts = raw.get("parts")
    require(
        isinstance(parts, list) and 1 <= len(parts) <= 16,
        "每个交付单元需要 1 至 16 个同页区域",
    )
    result = {
        "name": _phrase(raw.get("name"), 80, "交付单元名称"),
        "purpose": _phrase(raw.get("purpose"), 600, "交付目的"),
        "repeat": _phrase(raw.get("repeat"), 600, "分组条件"),
        "parts": [_part(p) for p in parts],
        "ties": _list(raw.get("ties", []), 400, 16, field="联动要求 ties"),
        "reject": _list(raw.get("reject", []), 400, 16, field="不合格条件 reject"),
    }
    require(
        len({p["name"] for p in result["parts"]}) == len(parts),
        "请给每个区域不同的名称",
    )
    require(
        any(not p.get("conditional") for p in result["parts"]), "请保留至少一个共同要求"
    )
    return result


def selected(raw):
    require(isinstance(raw, list) and len(raw) <= 12, "交付单元列表格式错误或过长")
    result = [unit(v) for v in raw]
    require(len({v["name"] for v in result}) == len(result), "交付单元名称重复")
    require(sum(len(str(v)) for v in result) <= 32000, "交付说明过长，请精简表达")
    return result


def audit(raw, definitions, *, instances=None, renders=None, looks=None):
    """Read back the actual package; do not consult the generation plan or its claimed coverage."""
    from ...registry import digest
    from .fidelity import extract
    from .unit_review import examine

    inspect_package(raw, ".pptx")
    specs = selected(definitions)
    pages = extract(raw)
    result = examine(pages, specs, instances=instances, renders=renders)
    if looks is not None:
        from .unit_review import appearance

        require(
            len(specs) == 1 and renders,
            "画面对照需要选择一份交付说明，并提供这次成品的逐页图片",
        )
        result["appearance"] = appearance(looks, renders, result["rows"])
    return {
        **result,
        "file": digest(raw),
        "definition": fingerprint(specs),
        "instances": fingerprint(instances or {}),
        "renderDigests": [digest(r) for r in renders] if renders else [],
    }
