"""Turn an Agent's drawing commands into native editable objects. No domain templates."""

from __future__ import annotations

import math
from copy import deepcopy

from ..ontology import require
from .artifacts import layout, native, scene
from .artifacts.scene import short
from .tools import key, references


def _area(value):
    require(
        isinstance(value, list)
        and len(value) == 4
        and all(type(v) in (int, float) and math.isfinite(v) for v in value),
        "box 填 [左,上,宽,高]，使用 1280 × 720 画布坐标",
    )
    return value


def _ink(value):
    require(isinstance(value, str) and scene.COLOR.fullmatch(value), "颜色请用 #RRGGBB")
    return value


def _table(pg, tag, item, box, style, deps):
    cells = item["rows"]
    require(
        isinstance(cells, list)
        and 2 <= len(cells) <= 35
        and isinstance(cells[0], list)
        and 1 <= len(cells[0]) <= 20
        and all(isinstance(r, list) and len(r) == len(cells[0]) for r in cells),
        "表格需要等长的二维数组，第一行为列名",
    )
    n, m = len(cells), len(cells[0])
    x, y, w, h = box
    weights = item.get("widths", [1] * m)
    require(
        isinstance(weights, list)
        and len(weights) == m
        and all(type(v) in (float, int) and 0 < v < 10000 for v in weights),
        "列宽比例与列数不一致",
    )
    rh = h / n
    for i, row in enumerate(cells):
        left = x
        for j, value in enumerate(row):
            cw = w * weights[j] / sum(weights)
            require(
                type(value) in (str, int, float), "单元格填写文字、数值或 {{记录id}}"
            )
            label = str(cells[0][j])[:130] or f"列 {j + 1}"
            template = short(str(value), 1400, empty=True)
            scene.add(
                pg,
                f"{tag}r{i}c{j}",
                label,
                template,
                left,
                y + rh * i,
                cw,
                rh,
                kind="box",
                size=item.get("size", 19),
                bold=i == 0,
                align="center",
                fill=style["ink"]
                if not i
                else (style["tint"] if i % 2 else scene.WHITE),
                color=scene.WHITE if not i else style["ink"],
                font=style["font"],
                deps=[] if "{{" in template or not i else deps,
                # Office may insert spacing at CJK/Latin boundaries and
                # reflow a cell even when the nominal line length fits.
                textPadding=12,
                keepWords=True,
                scriptSpacing=True,
                cell={"group": tag, "row": i, "col": j, "size": [n, m]},
            )
            left += cw


def _item(pg, spec, index, facts, style):
    require(type(spec) is dict, "请逐个定义可编辑要素")
    ident = key(spec.get("id", "v" + str(index)))
    kind = spec.get("kind", "text")
    label = short(spec.get("label", ident), 120)
    refs = references(spec.get("refs", []), facts)
    if kind == "line":
        start, end = key(spec["from"]), key(spec["to"])
        require(start != end, "连线端点不可相同")
        scene.wire(
            pg,
            ident,
            start,
            end,
            label,
            _ink(spec.get("color", style["accent"])),
            deps=refs,
        )
        return
    box = _area(spec.get("box"))
    if kind == "table":
        _table(pg, ident, spec, box, style, refs)
        return
    if kind == "chart":
        require(1 <= len(refs) <= 20, "条形图须绑定 1 至 20 个数值记录")
        points = []
        for ref in refs:
            rec = facts[ref]
            require(
                type(rec["value"]) in (int, float)
                and math.isfinite(rec["value"])
                and abs(rec["value"]) < 1e16,
                "图表请绑定已核算的有限数值记录",
            )
            points.append({"entry": ref, "label": rec["label"], "value": rec["value"]})
        chart = {
            "title": label,
            "unit": short(spec.get("unit", ""), 32, empty=True),
            "color": _ink(spec.get("color", style["accent"])),
            "points": points,
        }
        scene.add(
            pg,
            ident,
            label,
            native.chart_text(points),
            *box,
            deps=refs,
            chart=chart,
            size=18,
            font=style["font"],
            color=style["ink"],
        )
        return
    require(
        kind in ("box", "text", "ellipse"),
        "只支持 text / box / ellipse / table / line / chart",
    )
    value = short(spec.get("text", ""), 3200, empty=True)
    if not value and len(refs) == 1:
        value = "{{" + refs[0] + "}}"
    shape = kind != "text"
    background = shape and not value and not refs
    require(value or background, "请给出文字，或绑定一项记录")
    scene.add(
        pg,
        ident,
        label,
        value,
        *box,
        kind=kind,
        deps=refs,
        size=spec.get("size", 22),
        keepWords=True,
        scriptSpacing=True,
        bold=spec.get("bold", False),
        font=style["font"],
        align=spec.get("align", "center" if shape else "left"),
        color=spec.get("color", style["ink"]),
        fill=spec.get("fill", style["light"] if shape else ""),
        stroke=spec.get("stroke", ""),
        **({"decoration": True} if background else {}),
    )


def draw(request, facts, preferences):
    """The model chooses spatial composition. Layout hints do not prescribe page semantics."""
    rows = request["pages"]
    require(isinstance(rows, list) and 0 < len(rows) <= 160, "请给出 1 至 160 页内容")
    style = layout.theme(
        {
            **preferences.get("reference", {}).get("style", {}),
            **request.get("style", {}),
        }
    )
    pages = []
    total = 0
    for number, spec in enumerate(rows, 1):
        name = short(spec["title"], 150)
        pg = scene.page(
            key(spec.get("id", "p" + str(number))),
            name,
            bg=_ink(spec.get("bg", scene.WHITE)),
        )
        # Record provenance at construction. A host's container kind (generic,
        # imported, ...) cannot identify the producer of an editable slide.
        pg.update(layout="canvas", outline=True, template="agent@1")
        if spec.get("header", True) is not False:
            scene.add(
                pg,
                "head",
                "标题",
                name,
                48,
                22,
                1184,
                68,
                color=style["ink"],
                size=style["titleSize"],
                keepWords=True,
                scriptSpacing=True,
                font=style["font"],
                bold=True,
            )
        items = spec["items"]
        require(
            isinstance(items, list) and 1 <= len(items) <= 160,
            "页面缺少可编辑要素或超过 160 项",
        )
        errors = []
        ids = {v["id"] for v in pg["items"]}
        for i, item in enumerate(items, 1):
            start = len(pg["items"])
            try:
                _item(pg, item, i, facts, style)
                require(len(pg["items"]) <= 900, "单页要素超过 900，请分页")
                for element in pg["items"][start:]:
                    tag = element["id"]
                    require(
                        tag not in ids,
                        "head 已自动生成，自排标题请设置 header:false"
                        if tag == "head" and spec.get("header", True) is not False
                        else f"同页要素 ID 重复 {tag}",
                    )
                    scene.validate_item(element, facts)
                ids.update(v["id"] for v in pg["items"][start:])
            except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
                # A rejected table can have partially expanded cells. Never let
                # these hide later, independent errors or leak into a preview.
                del pg["items"][start:]
                name_hint = (
                    str(item.get("id", "v" + str(i))) if isinstance(item, dict) else ""
                )
                errors.append(f"第 {i} 项 {pg['id']}/{name_hint[:28]}，{str(exc)[:90]}")
                if len(errors) >= 4:
                    break
        if errors:
            raise ValueError(f"第 {number} 页要素有误，" + "；".join(errors))
        if scene.TOKEN.search(name):
            matching = [
                i["id"]
                for i in pg["items"]
                if i["kind"] == "text" and i.get("text") == name
            ]
            if len(matching) == 1:
                pg["titleSource"] = matching[0]
        total += len(pg["items"])
        require(total <= 18000, "交付要素过多，请分批")
        pages.append(pg)
    return pages


def revise(pages, changes, facts):
    """Targeted edits preserve unrelated human work and links. No JSON pointer or code."""
    require(
        isinstance(changes, list) and 1 <= len(changes) <= 120, "请提供明确的要素修改"
    )
    result = deepcopy(pages)

    def change(row):
        page_id, sep, item_id = short(row["token"], 150).partition("/")
        require(sep, "目标需填写 pageId/itemId")
        pg = scene.get_page({"pages": result}, page_id)
        original = scene.get_shape(pg, item_id)
        item = original.copy()
        attrs = set(row) - {"token"}
        require(
            attrs
            and attrs
            <= {
                "text",
                "refs",
                "box",
                "color",
                "fill",
                "stroke",
                "size",
                "bold",
                "align",
            },
            "仅支持文字、引用、位置和基础样式修改",
        )
        require(
            item["kind"] != "line" and "chart" not in item, "图表和连线需在新稿中修改"
        )
        if "box" in row:
            require("cell" not in item, "表格单元格不能脱离表格移动")
            item.update(zip(("x", "y", "w", "h"), _area(row["box"]), strict=True))
        if "refs" in row:
            item["deps"] = references(row["refs"], facts)
        # A custom layout can supply its own heading instead of the built-in "head".
        # Keep the outline in sync only when the previous title identifies one text box.
        changes_title = (
            "text" in row
            and item.get("text") == pg["title"]
            and (
                item_id == "head"
                or item_id == pg.get("titleSource")
                or (
                    item.get("kind") == "text"
                    and sum(s.get("text") == pg["title"] for s in pg["items"]) == 1
                )
            )
        )
        item.update({k: v for k, v in row.items() if k not in ("token", "box", "refs")})
        if item.get("decoration") and "text" in row:
            item["text"] = short(item["text"], 3200, empty=True)
            if item["text"]:
                item.pop("decoration")
        if attrs & {"text", "refs"}:
            item["origin"] = {"type": "model", "reason": "Agent 提议修改，需人工复核"}
        scene.validate_item(item, facts)
        if changes_title:
            pg["title"] = short(row["text"], 180)
            if scene.TOKEN.search(pg["title"]):
                pg["titleSource"] = item_id
            else:
                pg.pop("titleSource", None)
        original.clear()
        original.update(item)

    errors = []
    for i, row in enumerate(changes, 1):
        try:
            change(row)
        except (ValueError, KeyError, TypeError, IndexError, AttributeError) as exc:
            token = str(row.get("token", "")) if isinstance(row, dict) else ""
            errors.append(f"第 {i} 项 {token[:50]}，{str(exc)[:90]}")
            if len(errors) >= 4:
                break
    if errors:
        raise ValueError("本批修改未采用，" + "；".join(errors))
    return result


def resolve(project):
    pages, facts = project["pages"], project["records"]
    require(
        pages and len({p["id"] for p in pages}) == len(pages),
        "交付页缺失或页面 id 重复",
    )
    for p in pages:
        for item in p["items"]:
            scene.validate_item(item, facts)
    return scene.resolve(project, facts)
