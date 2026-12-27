"""Export explicitly authored canvas grids, without guessing tables from page text.

This is independent of full registers and their coverage claims. A grid is only
the cells the author placed on the page. A bound sheet additionally has a
frozen row/column-to-record map; reordering equal-looking values is a change.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ...ontology import require
from ...sources import fingerprint
from . import scene


def _value(item, facts):
    """A pure binding can keep its type. A formatted sentence stays a string."""
    match = scene.TOKEN.fullmatch(item["text"])
    if match:
        fact = facts[match[1]]
        v = fact.get("value")
        if (v is None or type(v) in (bool, int, float, str)) and scene.display(v) == item["value"]:
            return v, match[1]
    return item["value"], None


def _grids(page, facts):
    groups = defaultdict(list)
    for item in page["items"]:
        if "cell" in item:
            groups[item["cell"]["group"]].append(item)
    for group, items in groups.items():
        n, m = items[0]["cell"]["size"]
        require(type(n) is int and type(m) is int and 2 <= n <= 35 and 1 <= m <= 20
                and len(items) == n * m, "Excel 原生表格缺行或缺列，请核对 " + group)
        cells = {}
        for item in items:
            spec = item["cell"]
            pos = (spec["row"], spec["col"])
            require(spec["size"] == [n, m] and pos not in cells
                    and all(type(v) is int and 0 <= v < size for v, size in zip(pos, [n, m])),
                    "Excel 原生表格存在重复位置或越界单元格")
            cells[pos] = item
        labels = [cells[0, c]["value"] for c in range(m)]
        data, identities = [], []
        for r in range(1, n):
            values, keys = zip(*(_value(cells[r, c], facts) for c in range(m)))
            data.append(list(values))
            identities.append(list(keys))
        yield labels, data, identities


def _name(index, name):
    clean = re.sub(r"[\x00-\x1f\[\]:*?/\\]", " ", name).strip(" '")
    return (f"表{index} " + clean)[:31].rstrip(" '")


def seal(spec, records):
    keys = spec["records"]
    require(len(keys) == len(set(keys)) and all(k in records for k in keys), "绑定记录缺失或重复")
    require(all(not records[k].get("staleBy") and not records[k].get("supersededBy") for k in keys),
            "逐行依据已失效，须重新试算")
    return fingerprint([{k: v for k, v in spec.items() if k != "pin"}, [records[k] for k in keys]])


def tables(project, view):
    grids = []
    for page in view["pages"]:
        if page.get("template") == "agent@1":
            for headers, rows, links in _grids(page, view["facts"]):
                grids.append((_name(len(grids) + 1, page["title"]), headers, rows, links))
    spec = project.get("deliveryPlan", {}).get("worksheet")
    if spec is None:
        return [(name, labels, rows) for name, labels, rows, _ in grids]
    require(grids and spec["pin"] == seal(spec, view["facts"]), "逐行推导或记录已改变，请重新核算")
    for page in view["pages"]:
        other = [i for i in page["items"] if "cell" not in i]
        require(page.get("template") == "agent@1" and len(other) == 1 and other[0]["id"] == "head"
                and page["title"] == other[0]["text"] == other[0]["value"] == spec["title"],
                "逐行表页标题或附加文字已改变，请从原输入重新出稿")
    require(all(labels == spec["columns"] for _, labels, _, _ in grids), "工作表列头与核算列不一致")
    refs = [row for _, _, _, links in grids for row in links]
    require(refs == spec["links"], "工作表主键、列序或逐格绑定已改变，请按原行重新核算")
    data = [row for _, _, values, _ in grids for row in values]
    policy = spec["policy"]
    outputs = ([f["name"] for f in policy["plan"]["outputs"]] if policy["kind"] == "trial"
               else policy["outputs"])
    fields = [spec["source"]["key"], *outputs]
    aliases = spec["presentation"].get("rename", {})
    require(spec["columns"][:len(fields)] == [aliases.get(k, k) for k in fields]
            and fingerprint([fields, [row[:len(fields)] for row in data]]) == spec["coreDigest"],
            "工作表的原始标识、列序或结果与出稿前的核算不一致")
    require(fingerprint(data) == spec["data"], "工作表结果与已核算的行不一致")
    return [(_name(1, spec["title"]), spec["columns"], data)]
