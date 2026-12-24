"""Read back a generated PPTX and test it against the chosen delivery definition.

Neither text equality to a screenshot nor an independent answer key is inferred.
Checks cover the published slots, authored order, native geometry and dependencies.
"""

from __future__ import annotations

from copy import deepcopy

from ..agent.artifacts import design, fidelity
from ..ontology import require
from ..registry import digest
from ..sources import compact
from ..workspace import deck, model, publication


def _inside(box):
    x, y, w, h = box
    return min(x, y) >= -0.0001 and x + w <= 1.0001 and y + h <= 1.0001


def _overlap(a, b):
    x, y, w, h = a["box"]
    u, v, r, t = b["box"]
    area = max(0, min(x + w, u + r) - max(x, u)) * max(0, min(y + h, v + t) - max(y, v))
    return area > 0.08 * min(w * h, r * t) and area > 0.0001


def _font_color(item, page):
    bg = item.get("fill") or page["bg"]
    a, b = sorted(design.luminance(c) for c in (bg, item["color"]))
    return (b + 0.05) / (a + 0.05)


def _check(number, spec, page, resolved, data, receipt, template):
    theme, layout = receipt["style"], receipt["layout"]
    checks = []

    def add(label, issues, critical=False):
        checks.append(
            {
                "label": label,
                "passed": not issues,
                "why": "、".join(dict.fromkeys(issues))[:600],
                "critical": critical,
            }
        )

    correct = bool(page and spec and resolved and spec["id"] == page["id"] == resolved["id"])
    label = spec["title"] if spec else "额外页面"
    add("章节顺序", [] if correct else ["缺少本页或顺序不同" if spec else "不在当前编排内"], True)
    if correct:
        matched, bounds, styles, edges, changed = set(), [], [], [], []
        native = {it["id"]: it for it in page["items"]}
        if len(native) != len(page["items"]):
            changed.append("原生要素编号重复")
        # A remaining line elsewhere on a diagram cannot stand in for a deleted connection.
        for expected in template["items"]:
            token = spec["id"] + "/" + expected["id"]
            if expected.get("start"):
                ends = [spec["id"] + "/" + expected[k] for k in ("start", "end")]
                if native.get(token, {}).get("ends") != ends:
                    edges.append(expected["label"] + "缺失或改变了规定的连接方向")
            elif expected["id"] in ("head", "headline") and not native.get(token, {}).get("text"):
                changed.append("缺少标题")
        for it in resolved["items"]:
            token = it["token"]
            mark = native.get(token)
            tr = data["trace"][token]
            if not mark or compact(mark["text"]) != compact(tr["value"]):
                changed.append(it["label"] + "导出内容与工作稿不同")
                continue
            if tr["status"] in ("edited", "unbound"):
                changed.append(it["label"] + "需核实改写或依据")
            # Optional values may be pending if the uncertainty is visible on the page.
            if tr["status"] == "pending" and any(w in mark["text"] for w in ("待核", "待确认", "未知")):
                matched.update(k for k in tr["direct"] if k not in receipt["required"])
            if tr["status"] == "linked":
                # Declaring a dependency on a value does not prove that it is visible.
                for key in model.TOKEN.findall(tr["expression"]):
                    value = data["facts"][key]["value"]
                    if value is not None and compact(model.display(value)) in compact(mark["text"]):
                        matched.add(key)
            if not _inside(mark["box"]) or it["overflow"]:
                bounds.append(it["label"] + "越界或文字溢出")
            if tr["endpoints"] and mark.get("ends") != tr["endpoints"]:
                edges.append(it["label"] + "原生接线端点不符")
            if mark["text"] and (_font_color(it, resolved) < 3 or it["fit"] < 14):
                styles.append(it["label"] + "字号或对比度过低")
            if mark["text"] and theme.get("font") and mark.get("eastAsianFonts") != [theme["font"]]:
                styles.append(it["label"] + "中文字体与交付设置不同")
            if it["id"] == "head" and ("#" + mark["color"]).upper() != theme["ink"]:
                styles.append("标题颜色偏离所选主题")
            if it["id"] == "head" and len(it["lines"]) > 1:
                styles.append("标题换行")
        text = [it for it in page["items"] if it["text"].strip()]
        for idx, it in enumerate(text):
            if any(_overlap(it, other) for other in text[idx + 1 :]):
                bounds.append(it["id"] + "与其他文本框重叠")
        if spec["role"] == "diagram" and not any(it["kind"] == "line" for it in page["items"]):
            edges.append("缺少原生连线")
        if spec["role"] == "cover" and resolved["bg"] != theme["cover"]:
            styles.append("封面背景偏离所选主题")
        left = [it["x"] + it["w"] / 2 for it in resolved["items"] if it.get("column", 0) > 0]
        right = [it["x"] + it["w"] / 2 for it in resolved["items"] if it.get("column", 0) < 0]
        if left and right and ((min(left) < max(right)) if layout == "right" else (max(left) > min(right))):
            bounds.append("图文位置与选项不符")
        add(
            "交付项",
            [
                data["facts"].get(k, {}).get("label", k) + "未呈现或未核实"
                for k in spec["facts"]
                if k not in matched
            ],
            True,
        )
        add("原生内容与连线", changed + edges, True)
        add("版面与可读性", bounds + styles, True)
    why = [v["why"] for v in checks if not v["passed"]]
    return {
        "number": number,
        "id": spec["id"] if spec else None,
        "title": label,
        "actual": page["id"] if page else None,
        "passed": not why,
        "why": why,
        "checks": checks,
        "score": round(100 * sum(x["passed"] for x in checks) / len(checks), 1),
    }


def inspect(s, data=None, raw=None, native=None):
    c = publication.catalog(s)
    require(c and s.get("presentation"), "请先选择交付版本并生成工作稿")
    data = data or model.resolve(s)
    raw = raw or deck.powerpoint(s, data)
    native = native or fidelity.extract(raw)
    receipt = publication.receipt(s, data["facts"])
    specs = {p["id"]: p for p in c["variants"][receipt["variant"]]["pages"]}
    order = receipt["order"]
    rows = []
    templates = {p["id"]: p for p in publication.build(s)}
    for i in range(max(len(order), len(native))):
        p = native[i] if i < len(native) else None
        pg = data["pages"][i] if i < len(data["pages"]) else None
        spec = specs[order[i]] if i < len(order) else None
        rows.append(_check(i + 1, spec, p, pg, data, receipt, templates.get(spec["id"]) if spec else None))
    items = []
    visible = {it["id"]: it["text"] for p in native for it in p["items"]}
    for key, label in receipt["required"].items():
        f = data["facts"][key]
        value = compact(model.display(f["value"]))
        refs = [
            t
            for t in data["trace"].values()
            if key in model.TOKEN.findall(t["expression"])
            and t["status"] == "linked"
            and value
            and value in compact(visible.get(t["id"], ""))
        ]
        items.append(
            {
                "key": key,
                "label": label,
                "value": f["value"],
                "unit": f.get("unit", ""),
                "pages": list(dict.fromkeys(t["page"] for t in refs)),
                "tokens": [t["id"] for t in refs],
                "pageTokens": {str(t["page"]): t["id"] for t in reversed(refs)},
                "passed": bool(refs) and not f.get("pending"),
            }
        )
    blockers = [
        "第 " + str(row["number"]) + " 页 · " + "，".join(row["why"]) for row in rows if not row["passed"]
    ]
    blockers.extend("必答项未落实 · " + it["label"] for it in items if not it["passed"])
    return {
        "receipt": receipt,
        "fileDigest": digest(raw),
        "rows": rows,
        "items": items,
        "passed": sum(it["passed"] for it in items),
        "total": len(items),
        "score": round(sum(row["score"] for row in rows) / len(rows), 2),
        "blockers": blockers,
        "ok": not blockers,
    }


def edition(s, key):
    project = deepcopy(s)
    project["presentation"] = publication.basic(s["delivery"], key)
    project["pages"] = publication.build(project)
    return project


def suite(s, collect=None):
    """Exercise every published view with the same inputs, including non-default variants."""
    results = []
    if s.get("presentation"):
        for key in s["delivery"]["variants"]:
            project = edition(s, key)
            data = model.resolve(project)
            raw = deck.powerpoint(project, data)
            check = inspect(project, data, raw)
            if collect:
                collect(key, project, data, raw)
            results.append(
                {
                    "id": key,
                    "name": check["receipt"]["name"],
                    "pages": len(check["rows"]),
                    "passed": check["passed"],
                    "total": check["total"],
                    "ok": check["ok"],
                    "score": check["score"],
                    "blockers": check["blockers"][:10],
                    "factsHash": check["receipt"]["factsHash"],
                }
            )
        require(len({r["factsHash"] for r in results}) == 1, "不同交付版本的业务结果不一致")
    return results
