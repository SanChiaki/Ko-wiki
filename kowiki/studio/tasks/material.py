"""A structured result drives the picture, list and note. Only an independent reviewer may adopt."""

from __future__ import annotations

import json
import math
from copy import deepcopy

from ...ontology import require, text
from ...sources import fingerprint
from .. import deck, model
from ..store import now, short
from . import catalog, goals


def _safe(v, size=72):
    return short(v, size).replace("{{", "｛｛").replace("}}", "｝｝")


def make(a):
    key = a["key"]
    card = a["card"]
    value = a["value"]
    title = _safe(card["result"])
    scope = "  /  ".join(_safe(v) for v in a["scope"].values())
    page = deck.page(key, title)

    def add(id, label, word, x, y, w, h, size=20, **kwargs):
        return deck.add(page, id, label, _safe(str(word), 620), x, y, w, h, size=size, deps=[key], **kwargs)

    add("scope", "范围", scope, 54, 31, 1128, 33, 19, color=deck.TEAL, bold=True)
    add("title", "成果", title, 54, 68, 1130, 63, 38, bold=True)
    if card["format"] == "graph":
        nodes = value["nodes"]
        edges = value["edges"]
        require(1 <= len(nodes) <= 16 and 1 <= len(edges) <= 6, "当前通用视图仅接受一页内可核验的图")
        require(
            all(
                type(n.get(k)) in (float, int) and math.isfinite(n[k]) and 0 <= n[k] <= 5000
                for n in nodes
                for k in ("x", "y", "w", "h")
            ),
            "布局坐标无效",
        )
        require(all(n["w"] and n["h"] and text(n["id"]) for n in nodes), "节点尺寸或标识无效")
        by_id = {n["id"]: ("node" + str(i), _safe(n["label"], 42)) for i, n in enumerate(nodes)}
        require(len(by_id) == len(nodes), "节点标识重复")
        factor = min(601 / max(n["x"] + n["w"] for n in nodes), 330 / max(n["y"] + n["h"] for n in nodes))
        add("graph", "图形", "关系图", 54, 155, 550, 40, 19, bold=True, color=deck.TEAL)
        add("table", "清单", "有向关系清单", 712, 155, 501, 40, 19, bold=True, color=deck.TEAL)
        for n in nodes:
            name, label = by_id[n["id"]]
            add(
                name,
                "节点",
                label,
                54 + n["x"] * factor,
                208 + n["y"] * factor,
                n["w"] * factor,
                n["h"] * factor,
                18,
                fill="#E4F2F1",
                stroke="#0A7569",
                kind="box",
                bold=True,
                align="center",
            )
        notes = []
        for i, pair in enumerate(edges):
            require(len(pair) == 2 and all(v in by_id for v in pair) and pair[0] != pair[1], "无效有向关系")
            (left, src), (right, dst) = [by_id[q] for q in pair]
            deck.wire(
                page, "wire" + str(i), left, right, label=src + " → " + dst, color=deck.TEAL, deps=[key]
            )
            add(
                "pair" + str(i),
                "关系清单",
                src + "  →  " + dst,
                712,
                208 + i * 55,
                500,
                54,
                20,
                kind="box",
                fill="#EEF4F7" if i % 2 == 0 else "#F8FAFC",
                bold=True,
            )
            notes.append(src + " 指向 " + dst)
        add("note", "关系说明", "，".join(notes) + "。", 54, 559, 1168, 71, 19)
    else:
        label = _safe(str(value), 160) + " " + card["unit"]
        add(
            "quantity",
            "计算结果",
            label,
            54,
            167,
            1170,
            185,
            54,
            kind="box",
            fill="#E5F2EF",
            color=deck.TEAL,
            bold=True,
            align="center",
        )
        add("basis", "口径", card["purpose"], 54, 387, 1170, 92, 23)
        add("condition", "适用边界", card["limits"], 54, 495, 1170, 108, 19)
    add(
        "receipt",
        "可追溯依据",
        card["capability"] + "   /   " + a["receipt"] + "   /   " + a["digest"][:14],
        54,
        656,
        1170,
        36,
        15,
        color="#526878",
    )
    return page


def semantic(pg):
    fields = ("id", "text", "deps", "kind", "start", "end", "arrow", "excerpt")
    return fingerprint(sorted([{k: i.get(k) for k in fields} for i in pg["items"]], key=lambda i: i["id"]))


def current_source(s, a):
    inputs = [d for d in catalog.latest_inputs(s) if a["card"]["source"]["sheet"] in d.get("sheets", {})]
    return (
        len(inputs) == 1
        and inputs[0]["ref"] == a["evidence"][0]["ref"]
        and inputs[0]["sha"] == a["evidence"][0]["sha"]
    )


def check(s):
    for k, a in s.get("artifacts", {}).items():
        if a["status"] != "adopted":
            continue
        require(current_source(s, a), "已采用成果的输入版本改变，须重新核对后再导出")
        rendered = [x for x in s["pages"] if x["id"] == k]
        require(
            len(rendered) == 1
            and semantic(rendered[0]) == a["render"]
            and fingerprint(a["value"]) == a["digest"]
            and fingerprint(s["records"].get(k)) == a["record"],
            "成果、图元、清单或说明与已采用记录不符，请复核或撤下该成果",
        )


def apply(store, s, db, b, actor):
    actor.check("reviewer")
    key = b["key"]
    a = s.get("artifacts", {}).get(key)
    require(a and b.get("receipt") == a["receipt"] and b.get("digest") == a["digest"], "请重新核对工具回执")
    reason = short(b["why"], 500)
    if b["kind"] == "withdrawResult":
        require(a["status"] == "adopted", "请选择已采用的成果")
        require(
            not any(k != key and key in fact.get("parents", []) for k, fact in s["records"].items()),
            "仍有其他依据引用此成果",
        )
        s["pages"] = [pg for pg in s["pages"] if pg["id"] != key]
        s["records"].pop(key)
        a.update(status="withdrawn", withdrawn={"by": actor.name, "time": now(), "why": reason})
        return "撤下成果并保留旧稿 · " + a["card"]["name"]
    require(a["status"] == "preview" and a["by"] != actor.name, "须由另一名复核人核对尚未采用的预览")
    spec = goals.check_current(store, s, a, actor)
    raw = db.execute(
        "SELECT data FROM tool_receipts WHERE project=? AND id=?", (s["id"], a["receipt"])
    ).fetchone()
    require(raw, "缺少本项目工具回执")
    ev = json.loads(raw[0])
    target = next((v for v in catalog.locate(store, s, spec, actor, {}) if v["target"] == a["target"]), None)
    require(
        target and target["scope"] == a["scope"] and target["evidence"] == a["evidence"],
        "原始关系或证据发生变化",
    )
    params = catalog.params(spec, target)
    require(
        ev["state"] == "preview"
        and ev["capability"] == spec.tool.binding
        and ev["actor"] == a["by"]
        and ev["target"] == a["target"]
        and ev["params_sha256"] == fingerprint(params)
        and ev["snapshot"] == a["snapshot"]
        and ev["result_sha256"] == a["digest"]
        and ev["pin"] == a["card"]["pin"]
        and spec.verify(deepcopy(params), deepcopy(a["value"])) is True,
        "成果验证失败",
    )
    require(
        not any(
            t["scope"] == a["scope"]
            and t["card"]["returns"] == a["card"]["returns"]
            and t["status"] == "adopted"
            for t in s["artifacts"].values()
        ),
        "同范围有已采用成果，先复核并撤下旧版",
    )
    pg = make(a)
    require(key not in model.facts(s) and not any(p["id"] == key for p in s["pages"]), "成果重复")
    fact = s["records"][key] = {
        "label": a["card"]["result"],
        "scope": " / ".join(a["scope"].values()),
        "kind": "record",
        "value": a["value"],
        "unit": a["card"]["unit"],
        "logic": a["reason"],
        "object": a.get("links", {}).get("object"),
        "requirement": a.get("links", {}).get("requirement"),
        "parents": [],
        "verified": True,
        "pending": False,
        "evidence": a["evidence"],
        "tool": {
            "capability": spec.tool.binding,
            "returns": a["card"]["returns"],
            "receipt": a["receipt"],
            "input": a["snapshot"],
            "result": a["digest"],
            "implementation": a["card"]["implementation"],
        },
    }
    s["pages"].append(pg)
    a.update(
        status="adopted",
        render=semantic(pg),
        record=fingerprint(fact),
        review={"by": actor.name, "time": now(), "why": reason},
    )
    view = model.resolve(s)
    for item in pg["items"]:
        deck.validate_item(item, view["facts"])
    require(not any(i.get("overflow") for i in view["pages"][-1]["items"]), "成果内容溢出，请重新安排布局")
    return "复核并采用 · " + a["card"]["name"]


def verify_export(s, raw):
    """Read the exported, native shape IDs back. Labels or edge counts alone do not prove direction."""
    from io import BytesIO

    from pptx import Presentation

    from ...sources import inspect_package

    check(s)
    adopted = {k for k, t in s.get("artifacts", {}).items() if t["status"] == "adopted"}
    if not adopted:
        return []
    inspect_package(raw, ".pptx")
    deck_out = Presentation(BytesIO(raw))
    expected = model.resolve(s)["pages"]
    require(len(deck_out.slides) == len(expected), "导出文件页数与工作稿不符")
    checks = []
    for n, page in enumerate(expected):
        if page["id"] not in adopted:
            continue
        prefix = "kw:" + page["id"] + "/"
        slide = deck_out.slides[n]
        shapes = {x.name: x for x in slide.shapes}
        require(
            len(shapes) == len(slide.shapes) and set(shapes) == {prefix + i["id"] for i in page["items"]},
            "导出的成果缺少图元、连线或说明，或存在额外内容",
        )
        require(len({v.shape_id for v in shapes.values()}) == len(shapes), "成果页图元标识重复")
        pairs = []
        for item in page["items"]:
            shape = shapes[prefix + item["id"]]
            if item["kind"] != "line":
                require(
                    shape.has_text_frame and shape.text == "\n".join(item["lines"]),
                    "导出的节点、清单或说明与回执不一致",
                )
                continue

            def endpoint(name):
                nodes = shape._element.xpath(".//a:" + name)
                require(len(nodes) == 1, "连线没有绑定到唯一端点")
                return nodes[0].get("id")

            tails = shape._element.xpath(".//a:tailEnd")
            require(
                endpoint("stCxn") == str(shapes[prefix + item["start"]].shape_id)
                and endpoint("endCxn") == str(shapes[prefix + item["end"]].shape_id)
                and len(tails) == 1
                and tails[0].get("type") == "triangle"
                and not shape._element.xpath(".//a:headEnd[not(@type='none')]"),
                "导出连接方向或端点与回执不符",
            )
            pairs.append([shapes[prefix + item[v]].text.replace("\n", "") for v in ("start", "end")])
        checks.append(
            {
                "key": page["id"],
                "receipt": s["artifacts"][page["id"]]["receipt"],
                "page": n + 1,
                "edges": pairs,
            }
        )
    require(len(checks) == len(adopted), "导出成果不完整")
    return checks
