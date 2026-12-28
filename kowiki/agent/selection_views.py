"""Project an ordered selection without confusing the same primary key in different scenarios."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from . import adoption


def _label(source, item):
    op = source["operation"]
    labels = []
    for key in sorted(item["options"]):
        option = item["options"][key]
        label = op["options"][key][option]
        if list(op["options"][key].values()).count(label) > 1:
            values = op["decision"]["effects"][key][option]
            label += "（" + "、".join(values[k] for k in sorted(values)) + "）"
        labels.append(label)
    return " / ".join(labels)


def _name(index, name, pos):
    if index is None:
        return name
    prefix = f"方案{index}·"
    # Replaced sheet names for long labels must stay distinct, including after case folding.
    short = prefix + name
    if len(short) > 30:
        short = f"{prefix}{pos}·{name}"[:30].rstrip(" '")
    return short


def _distinct(name, used):
    if name.casefold() not in used:
        return name
    for i in range(2, len(used) + 3):
        suffix = f" ({i})"
        alternative = name[:30 - len(suffix)] + suffix
        if alternative.casefold() not in used:
            return alternative


def expand(binding, snapshot):
    """Create a view model only. The sealed original binding and result identities remain intact."""
    if snapshot.get("format") != adoption.FORMAT:
        return binding, snapshot

    from . import bindings

    source = binding["source"]
    cfg = adoption.settings(source)
    items = adoption.unpack(snapshot)
    separate = len(items) > 1
    summaries = [bindings.project(binding, part) for part in items]
    common = {m["title"] for m in summaries}
    role = {"proposal": "试算建议", "baseline": "拟采用方案", "compare": "方案比较", "conditional": "基线待确认"}[cfg["use"]]
    shared = len(common) == 1 and len(next(iter(common))) + len(role) + 3 <= 60
    title = next(iter(common)) + " · " + role if shared else role
    usage = adoption.USES[cfg["use"]]
    if cfg["question"]:
        usage += "。" + cfg["question"]
    elif not separate and len(usage) + len(summaries[0]["statement"]) < 140:
        usage += "。" + summaries[0]["statement"]
    digest = snapshot["digest"]
    reserved = {n.casefold() for n in binding["views"]}
    heading = _distinct("方案与口径", reserved)
    cols = ["方案", "计算口径", "结果说明"]
    sets = {"summary": {"key": "方案", "fields": dict.fromkeys([*cols, "标题", "用途"], "text")}}
    tables = {"summary": []}
    views = {heading: {"dataset": "summary", "columns": cols, "widths": [12, 38, 50]}}
    used = {heading.casefold()}
    outputs = {fmt: [heading] for fmt in binding["outputs"]}
    layout = deepcopy(binding.get("layout", {}))
    breaks = layout.get("docx", {}).get("pageBefore", [])
    before = []
    labels = set()
    for index, (part, intro) in enumerate(zip(items, summaries, strict=True), 1):
        name = f"方案{index}"
        statement = ("" if shared else intro["title"] + "。") + intro["statement"]
        label = _label(source, part)
        require(label not in labels, "不同选项的展示口径无法区分，请补充工具说明")
        labels.add(label)
        tables["summary"].append({"方案": name, "计算口径": label, "结果说明": statement,
                                  "标题": title, "用途": usage})
        # Keep the key and coverage of every original table. No alignment by row position across plans.
        datasets = {k: f"plan{index}d{i}" for i, k in enumerate(sorted(source["datasets"]))}
        for old, new in datasets.items():
            sets[new] = source["datasets"][old]
            tables[new] = part["datasets"][old]
        names = {}
        for pos, key in enumerate(sorted(binding["views"]), 1):
            spec = deepcopy(binding["views"][key])
            spec["dataset"] = datasets[spec["dataset"]]
            if "timeline" in spec:
                spec["timeline"]["axis"] = datasets[spec["timeline"]["axis"]]
            visible = _distinct(_name(index if separate else None, key, pos), used)
            used.add(visible.casefold())
            names[key] = visible
            views[visible] = spec
        before.extend(names[v] for v in breaks)
        for fmt, original in binding["outputs"].items():
            outputs[fmt].extend(names[v] for v in original)
    if before:
        layout["docx"]["pageBefore"] = before
    projection = {"source": {"inputs": source["inputs"], "datasets": sets},
                  "intro": {"dataset": "summary", "title": "{{标题}}", "statement": "{{用途}}"},
                  "views": views, "outputs": outputs, "layout": layout}
    return projection, {"datasets": tables, "sources": snapshot["sources"], "digest": digest}
