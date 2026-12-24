"""Convert a host-verified tool or skill result to an editable Studio drawing."""

from __future__ import annotations

import math
import re

from ..ontology import require
from . import deck
from .model import ancestors
from .store import short

_ID = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,79}")


def _rect(values):
    require(isinstance(values, (tuple, list)) and len(values) == 4, "图框需要 x、y、宽、高")
    require(
        all(type(v) in (int, float) and 0 <= v <= deck.W and math.isfinite(v) for v in values)
        and min(values[2:]) >= 1,
        "图框位置或尺寸无效",
    )
    return values


def add_diagram(page, key, graph, *, frame, deps, fact_map):
    """Place one verified graph in page units. Never infer, merge or repair its endpoints.

    The host owns scope, evidence, tool choice and business checks. Only literal
    labels and local geometry cross this boundary. Commit the whole graph at once.
    Returns native node rows by local id and connector rows in source order.
    """
    require(isinstance(key, str) and _ID.fullmatch(key), "图纸标识无效")
    left, top, width, height = _rect(frame)
    require(left + width <= deck.W and top + height <= deck.H, "图框超出画布")
    require(
        isinstance(deps, list) and deps and all(isinstance(k, str) for k in deps),
        "请绑定图纸依据",
    )
    for k in ancestors(fact_map, deps):
        f = fact_map[k]
        require(
            not (f.get("pending") or f.get("conflict") or f.get("kind") == "pending"),
            "图纸依据待核或冲突",
        )
    require(
        isinstance(graph, dict)
        and set(graph) == {"nodes", "edges"}
        and isinstance(graph["nodes"], list)
        and graph["nodes"]
        and isinstance(graph["edges"], list),
        "图纸须提供节点和连线清单",
    )
    staged = {"items": []}
    nodes, wires = {}, []
    for node in graph["nodes"]:
        require(
            isinstance(node, dict) and set(node) - {"kind"} == {"id", "label", "x", "y", "w", "h"},
            "图纸节点字段无效",
        )
        name = node["id"]
        require(
            isinstance(name, str) and _ID.fullmatch(name) and name not in nodes,
            "图纸节点标识无效或重复",
        )
        text = short(node["label"], 160)
        require("{{" not in text and "}}" not in text, "外部图纸标签不能绑定项目字段")
        x, y, w, h = _rect([node[k] for k in ("x", "y", "w", "h")])
        require(x + w <= width and y + h <= height, "图纸节点超出图框")
        nodes[name] = deck.add(
            staged,
            f"{key}-{name}",
            text,
            text,
            left + x,
            top + y,
            w,
            h,
            kind="box",
            size=16,
            fill=deck.LIGHT,
            stroke=deck.BLUE,
            align="center",
            deps=list(deps),
        )
    for i, pair in enumerate(graph["edges"], 1):
        require(
            isinstance(pair, (list, tuple))
            and len(pair) == 2
            and all(isinstance(k, str) and k in nodes for k in pair)
            and pair[0] != pair[1],
            "图纸连线端点缺失或重合",
        )
        a, b = (nodes[k] for k in pair)
        wires.append(
            deck.wire(
                staged,
                f"{key}-wire{i}",
                a["id"],
                b["id"],
                label=f"连接 {i}",
                deps=list(deps),
            )
        )
    used = {item["id"] for item in page["items"]}
    for item in staged["items"]:
        require(item["id"] not in used, "图纸要素标识与同页内容重复")
        used.add(item["id"])
        deck.validate_item(item, fact_map)
    page["items"].extend(staged["items"])
    return nodes, wires
