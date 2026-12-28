"""Project a checked result into named views. Values are never part of a view definition."""

from __future__ import annotations

import re
from copy import deepcopy
from itertools import combinations

from openpyxl.utils import get_column_letter

from ..ontology import require
from ..sources import fingerprint
from . import adoption, algebra, results, selection_views
from .artifacts import formats, scene

_SLOT = re.compile(r"\{\{([^{}]+)\}\}")


def _select(spec, datasets):
    table = spec["dataset"]
    require(table in datasets, "视图引用了未定义的结果集")
    fields = datasets[table]["fields"]
    if "where" in spec:
        require(fields.get(spec["where"]) == "bool", "按行筛选须引用已确定的布尔字段")
    return fields


def schema(binding, requested):
    require(type(binding) is dict and binding.keys() - {"layout"} == {"source", "views", "outputs", "intro"},
            "须指定结果来源、共用说明、视图和各成品引用的视图")
    results.schema(binding["source"])
    sets = binding["source"]["datasets"]
    views, outputs, intro = (binding[k] for k in ("views", "outputs", "intro"))
    require(type(views) is dict and 1 <= len(views) <= 32 and type(outputs) is dict
            and outputs and set(formats.formats(requested)) == outputs.keys(), "文件选择须与视图定义一致")
    for view, spec in views.items():
        require(algebra.plain(view) and len(view) <= 30 and not re.search(r"[:\\/?*\[\]]", view)
                and not view.startswith("'") and not view.endswith("'") and view.lower() != "history"
                and type(spec) is dict
                and spec.keys() - {"where", "widths", "timeline", "labels"} == {"dataset", "columns"},
                "视图名称或字段声明无效")
        fields = _select(spec, sets)
        cols = spec["columns"]
        require(type(cols) is list and 1 <= len(cols) <= 18 and all(c in fields for c in cols)
                and len(set(cols)) == len(cols) and cols[0] == sets[spec["dataset"]]["key"],
                "视图首列须为主键，其余列按顺序引用已定义字段，不重复")
        labels = spec.get("labels", cols)
        require(type(labels) is list and len(labels) == len(cols) and all(map(algebra.plain, labels))
                and len(set(labels)) == len(cols), "显示列名须逐一对应且不重复")
        if "widths" in spec:
            widths = spec["widths"]
            require(type(widths) is list and len(widths) == len(cols)
                    and all(type(w) is int and 1 <= w <= 100 for w in widths), "请逐列提供有效宽度权重")
        if "timeline" in spec:
            t = spec["timeline"]
            require(type(t) is dict and set(t) == {"axis", "start", "end"} and t["axis"] in sets
                    and sets[t["axis"]]["fields"][sets[t["axis"]]["key"]] == "date"
                    and all(t[k] in cols and fields[t[k]].rstrip("?") == "date" for k in ("start", "end"))
                    and [fmt for fmt, selection in outputs.items() if view in selection] == ["xlsx"],
                    "日期轴须为日期主键，起止须引用该表的日期列，时段图目前支持 XLSX")
    used = set()
    for names in outputs.values():
        require(type(names) is list and names and all(n in views for n in names)
                and len(set(n.casefold() for n in names)) == len(names), "文件应引用不同的已定义视图")
        used.update(names)
    require(used == views.keys(), "须分配全部视图")
    # Audiences may see different tables. Match data identities, never presentation labels.
    datasets = [{views[name]["dataset"] for name in names} for names in outputs.values()]
    require(all(left & right for left, right in combinations(datasets, 2)),
            "每两份交付件都应包含可按原始标识对照的结果集")
    if "layout" in binding:
        from .artifacts import bound

        bound.validate_layout(binding["layout"], outputs)
    require(type(intro) is dict and intro.keys() - {"where"} == {"dataset", "title", "statement"},
            "请声明绑定到同一条结果的标题和说明")
    fields = _select(intro, sets)
    templates = [(intro["title"], None)]
    text = intro["statement"]
    if isinstance(text, dict):
        require(set(text) == {"ifPresent", "present", "absent"} and text["ifPresent"] in fields
                and fields[text["ifPresent"]].endswith("?"), "分支说明必须以可空字段的实际取值为准")
        templates.extend([(text["present"], text["ifPresent"]), (text["absent"], None)])
    else:
        templates.append((text, None))
    for template, guarded in templates:
        require(results._text(template) and _SLOT.search(template)
                and not re.search(r"[{}\d]", _SLOT.sub("", template))
                and all(k == guarded or not fields.get(k, "?").endswith("?") for k in _SLOT.findall(template)),
                "标题和说明须引用非空字段，不可手抄数字或引用未定义字段")


def display(value):
    return "" if value is None else scene.display(value)


def _items(snapshot, spec):
    rows = snapshot["datasets"][spec["dataset"]]
    selected = [(i, r) for i, r in enumerate(rows) if "where" not in spec or r[spec["where"]]]
    require(selected, "必交视图不得为空，请核对筛选范围")
    return selected


def _id(source, name, i, field):
    sets = source["datasets"]
    return f"res{sorted(sets).index(name)}r{i}c{sorted(sets[name]['fields']).index(field)}"


def records(binding, snapshot):
    """Every projected cell uses a stable identity, including in the canvas and citations."""
    binding, snapshot = selection_views.expand(binding, snapshot)
    source = binding["source"]
    facts = {}
    sources = snapshot["sources"]
    for j, name in enumerate(sorted(sources)):
        table = sources[name]
        facts[f"src{j}"] = {
            "kind": "input", "label": name, "scope": table["name"], "value": len(table["rows"]),
            "unit": "行", "object": None, "parents": [], "verified": True, "pending": False,
            "logic": "本次输入范围",
            "evidence": [{k: table[k] for k in ("ref", "sha", "name", "sheet", "location")}],
        }
    roots = list(facts)
    facts["edition"] = {
        "kind": "mapping", "label": "结果版本", "scope": "本次输入", "unit": "", "object": None,
        "value": "结果版本 " + snapshot["digest"][:16], "parents": roots, "evidence": [],
        "pending": False, "verified": True, "logic": "结果摘要前十六位",
    }
    for name, spec in source["datasets"].items():
        for i, row in enumerate(snapshot["datasets"][name]):
            key = row[spec["key"]]
            parents = roots
            if "covers" in spec:
                src, col = spec["covers"]
                meta = sources[src]
                address = get_column_letter(source["inputs"][src].index(col) + 1) + str(i + 2)
                ident = "key" + _id(source, name, i, spec["key"])
                facts[ident] = {
                    "kind": "input", "label": col, "scope": key, "value": key, "unit": "", "object": None,
                    "parents": [], "verified": True, "pending": False, "logic": "原始标识",
                    "evidence": [{**{k: meta[k] for k in ("ref", "sha", "name", "sheet")},
                                  "address": address, "location": meta["sheet"] + "!" + address, "value": key}],
                }
                parents = [ident, *roots]
            for field, value in row.items():
                facts[_id(source, name, i, field)] = {
                    "kind": "mapping", "label": field, "scope": key, "value": value, "unit": "",
                    "object": None, "parents": parents, "evidence": [], "pending": value is None,
                    "verified": False, "logic": "引用本次结果 " + snapshot["digest"][:16],
                    "resultField": [name, key, field],
                }
    return facts


def _intro(binding, snapshot):
    source, intro = binding["source"], binding["intro"]
    choices = _items(snapshot, intro)
    i, item = choices[0]
    statement = intro["statement"]
    fields = set(_SLOT.findall(intro["title"]))
    if isinstance(statement, dict):
        condition = statement["ifPresent"]
        fields.add(condition)
        statement = statement["absent" if item[condition] is None else "present"]
    fields.update(_SLOT.findall(statement))
    require(all(all(r[f] == item[f] for f in fields) for _, r in choices), "标题或说明有多种取值，请缩小范围")
    result = {"version": "结果版本 " + snapshot["digest"][:16], "views": {}}
    for kind, limit in (("title", 60), ("statement", 140)):
        template = statement if kind == "statement" else intro["title"]
        result[kind] = _SLOT.sub(lambda m: display(item[m[1]]), template)
        require(len(result[kind]) <= limit, "结果标题或说明过长，请精简")
        result[kind + "Template"] = _SLOT.sub(
            lambda m: "{{" + _id(source, intro["dataset"], i, m[1]) + "}}", template)
    return result


def preview_statement(binding, snapshot):
    """A useful trial need not meet the final audience's filters, title or length limits."""
    try:
        return _intro(binding, snapshot)["statement"]
    except ValueError:
        return "已取得试算结果，可查阅明细。当前结果无法生成所需说明。"


def project(binding, snapshot):
    """The source contains no audience or file information. One result can be projected again."""
    binding, snapshot = selection_views.expand(binding, snapshot)
    source = binding["source"]
    result = _intro(binding, snapshot)
    count = 0
    for name, spec in binding["views"].items():
        ds, cols = spec["dataset"], spec["columns"]
        selected = _items(snapshot, spec)
        count += len(selected) * len(cols)
        require(count <= 12000, "视图合计超过一万两千格，请缩小范围")
        result["views"][name] = {
            "name": name, "dataset": ds, "columns": spec.get("labels", cols),
            "types": [source["datasets"][ds]["fields"][f] for f in cols],
            "widths": spec.get("widths"),
            "rows": [[r[f] for f in cols] for _, r in selected],
            "links": [[_id(source, ds, j, f) for f in cols] for j, _ in selected],
        }
        if t := spec.get("timeline"):
            key = source["datasets"][t["axis"]]["key"]
            axis = [r[key] for r in snapshot["datasets"][t["axis"]]]
            require(axis == sorted(set(axis)) and 1 <= len(axis) <= 120, "日期轴须递增且不超过一百二十列")
            for _, r in selected:
                a, b = r[t["start"]], r[t["end"]]
                require((a is None and b is None) or (a in axis and b in axis and a <= b),
                        "起止日期必须成对留空或在给定日期轴内且顺序正确")
            result["views"][name]["timeline"] = {
                "axis": axis, "start": cols.index(t["start"]), "end": cols.index(t["end"]),
            }
    views = result["views"]
    identities = [{(views[k]["dataset"], row[0]) for k in names for row in views[k]["rows"]}
                  for names in binding["outputs"].values()]
    require(all(left & right for left, right in combinations(identities, 2)),
            "筛选后文件间没有共同对象，无法核对交付一致性")
    return result


def _validate_result(binding, snapshot, docs):
    source = binding["source"]
    if adoption.settings(source):
        adoption.validate(snapshot, source, docs)
    else:
        results.check(snapshot, source, docs)


def materialize(binding, snapshot, docs):
    from .artifacts import bound

    schema(binding, list(binding["outputs"]))
    _validate_result(binding, snapshot, docs)
    shown, view = selection_views.expand(binding, snapshot)
    facts = records(shown, view)
    pages = bound.pages(shown, project(shown, view), facts)
    return pages, facts, {"binding": deepcopy(binding), "snapshot": deepcopy(snapshot)}


def validate(state, expected=None):
    plan = state["deliveryPlan"]
    binding, snapshot = plan["binding"], plan["snapshot"]
    schema(binding, plan["formats"])
    require(expected is None or fingerprint(expected) == fingerprint(binding), "与本版交付定义不符")
    _validate_result(binding, snapshot, state["docs"])
    if cfg := adoption.settings(binding["source"]):
        from . import choices

        require(cfg["context"] == choices.context(plan["scope"], plan["instruction"]), "选定方案的委托已变化")
    shown, view = selection_views.expand(binding, snapshot)
    require(fingerprint(records(shown, view)) == fingerprint(state["records"]),
            "逐项记录与选定结果不一致")
    from .artifacts import bound

    model = project(shown, view)
    require(fingerprint(bound.pages(shown, model, state["records"])) == fingerprint(state["pages"]),
            "工作稿与选定结果不一致，请从原始输入重新生成")
    return model
