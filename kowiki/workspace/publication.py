"""Versioned delivery definitions, separate from ontology, data and decision results.

The host owns fact keys and renderers. Experts can select variants, set a page
order, add required checks and adopt a style. Authors only vary presentation.
"""

from __future__ import annotations

from copy import deepcopy

from ..agent.artifacts import design
from ..ontology import require
from ..registry import identifier, version
from ..sources import fingerprint
from . import applications, model
from .store import short

LAYOUTS = {"left": "左图右文", "right": "左文右图"}


def _check_cues(spec):
    cues = spec.get("cues", [])
    require(
        type(cues) is list
        and len(cues) <= 40
        and all(isinstance(t, str) and 0 < len(t.strip()) <= 80 for t in cues),
        "章节识别词无效",
    )


def check_catalog(c):
    require(
        type(c) is dict and {"id", "version", "required", "variants", "default"} <= c.keys(),
        "交付定义必须包含标识、版本、必答项及默认版本",
    )
    require(type(c["variants"]) is dict and isinstance(c["default"], str), "交付版本无效")
    require(
        isinstance(c.get("labels", {}), dict)
        and all(isinstance(v, str) and v.strip() for v in c.get("labels", {}).values()),
        "交付项说明无效",
    )
    identifier(c["id"])
    version(c["version"])
    require(isinstance(c["required"], dict) and 1 <= len(c["required"]) <= 100, "请定义共同交付项")
    for k, name in c["required"].items():
        require(model.TOKEN.fullmatch("{{" + k + "}}"), "交付项代号无效")
        short(name, 80)
    require(1 <= len(c["variants"]) <= 12 and c["default"] in c["variants"], "请选择默认交付版本")
    for k, variant in c["variants"].items():
        identifier(k)
        require(k not in ("constructor", "prototype"), "版本名称已预留")
        _check_cues(variant)
        short(variant["name"], 32)
        short(variant["purpose"], 240)
        require(variant["theme"] in design.THEMES and variant["layout"] in LAYOUTS, "主题或图文布局无效")
        pages = variant["pages"]
        require(
            type(pages) is list
            and 2 <= len(pages) <= 120
            and pages[0]["role"] == "cover"
            and sum(p["role"] == "cover" for p in pages) == 1,
            "请定义封面和内容页",
        )
        ids, covered = set(), set()
        for page in pages:
            identifier(page["id"])
            _check_cues(page)
            short(page["title"], 60)
            short(page["role"], 40)
            require(page["id"] not in ids, "交付页代号重复")
            ids.add(page["id"])
            for fact in page["facts"]:
                require(model.TOKEN.fullmatch("{{" + fact + "}}"), "页面字段无效")
                covered.add(fact)
        require(set(c["required"]) <= covered, "每个版本必须覆盖共同交付项")
    fingerprint(c)


def _order(spec):
    return [p["id"] for p in spec["pages"]]


def check_order(spec, order):
    source = _order(spec)
    require(
        type(order) is list
        and all(type(k) is str for k in order)
        and sorted(order) == sorted(source)
        and order[0] == source[0],
        "请保留封面和每个交付页，不能增加、遗漏或重复章节",
    )
    return order


def fit_order(order, sample, catalog, variant):
    """Reorder only the matched slots. Unmatched commitments retain their positions."""
    hits = sample.get("matches", {}).get(catalog["id"] + "/" + variant, [])
    linked = [r["id"] for r in hits if r["id"] in order[1:]]
    slots = iter(linked)
    return [next(slots) if k in linked else k for k in order]


def defaults(c):
    if not c:
        return None
    return {
        "version": c["version"],
        "catalogHash": fingerprint(c),
        "default": c["default"],
        "variants": {
            k: {
                "order": _order(v),
                "theme": v["theme"],
                "layout": v["layout"],
                "purpose": v["purpose"],
                "additional": [],
            }
            for k, v in c["variants"].items()
        },
    }


def configure(c, payload, candidates):
    """Compile an expert's selections. Do not accept palettes, prose or profiles from a file."""
    require(type(payload) is dict and type(payload.get("variants")) is dict, "请核对交付版本")
    d = defaults(c)
    require(set(payload["variants"]) == set(d["variants"]), "交付组件已变更，请刷新")
    require(
        isinstance(payload.get("default"), str) and payload.get("default") in d["variants"],
        "请选择一个默认版本",
    )
    d["default"] = payload["default"]
    for key, row in payload["variants"].items():
        require(type(row) is dict, "请逐个核对交付版本")
        spec = c["variants"][key]
        sample = None
        if sha := row.get("source"):
            require(isinstance(sha, str) and sha in candidates, "样本已撤回，请重新选择")
            sample = candidates[sha]
        theme = row.get("theme")
        require(
            isinstance(theme, str) and (theme in design.THEMES or (theme == "learned" and sample)),
            "请选择可用的候选主题",
        )
        require(isinstance(row.get("layout"), str) and row["layout"] in LAYOUTS, "请选择图文布局")
        extras = row.get("additional", [])
        allowed = {f for pg in spec["pages"] for f in pg["facts"]} - set(c["required"])
        require(
            type(extras) is list and all(isinstance(k, str) for k in extras) and set(extras) <= allowed,
            "额外交付项须来自该版本已有的业务字段",
        )
        config = {
            "order": check_order(spec, row.get("order")),
            "theme": theme,
            "layout": row["layout"],
            "purpose": short(row.get("purpose"), 240),
            "additional": sorted(set(extras)),
        }
        if sample:
            config["sample"] = portable(sample)
        d["variants"][key] = config
    return d


def portable(sample):
    return {
        k: deepcopy(sample[k])
        for k in ("sha", "count", "palette", "font", "titlePt", "layout", "ratio", "blocks", "accentSource")
    }


def catalog(s):
    app = applications.for_state(s)
    if not app or not app.delivery.presentation:
        return None
    c = app.delivery.presentation
    if "delivery" in s:
        require(s["delivery"]["catalogHash"] == fingerprint(c), "交付定义版本不匹配，请加载原交付组件")
    elif s["selection"].get("agent"):
        # A new component must not silently upgrade a released agent.
        return None
    return c


def definition(s):
    c = catalog(s)
    return (s.get("delivery") or defaults(c)) if c else None


def basic(d, key):
    variant = d["variants"][key]
    return {"variant": key, **{k: deepcopy(variant[k]) for k in ("theme", "layout", "order")}}


def options(s):
    d = definition(s)
    if not d:
        return None
    return deepcopy(s.get("presentation") or basic(d, d["default"]))


def activate(p, definition):
    if not definition:
        return
    p["delivery"] = deepcopy(definition)
    p["selection"]["deliveryHash"] = fingerprint(definition)
    p["presentation"] = basic(definition, definition["default"])
    catalog(p)


def samples(s, actor):
    return s.get("styleCandidates", {}).get(actor) or s.get("presentation", {}).get("reference")


def view(s, actor):
    c = catalog(s)
    if not c:
        return None
    d = definition(s)
    return {
        "catalog": c,
        "definition": d,
        "active": options(s),
        "bound": bool(s.get("presentation")),
        "sample": samples(s, actor),
        "themes": design.THEMES,
        "layouts": LAYOUTS,
        "edited": edited(s),
    }


def edited(s):
    if s.get("layoutEdited"):
        return True
    return any(
        item.get("geometryChange") or item.get("origin", {}).get("type") in ("model", "manual")
        for pg in s["pages"]
        for item in pg["items"]
    )


def plan(s, request, actor, *, previous=None):
    c = catalog(s)
    require(
        c
        and type(request) is dict
        and set(request) <= {"variant", "theme", "layout", "order", "useOrder", "reset"},
        "只支持调整交付版本、顺序、配色和图文位置",
    )
    d = definition(s)
    require(all(type(request.get(k, False)) is bool for k in ("reset", "useOrder")), "版式开关必须为布尔值")
    cur = deepcopy(previous) if previous else options(s)
    key = request.get("variant", cur["variant"])
    require(isinstance(key, str) and key in d["variants"], "这个版本未发布")
    target = basic(d, key) if (key != cur["variant"] or request.get("reset") is True) else cur
    for k in ("theme", "layout", "order"):
        if k in request:
            target[k] = deepcopy(request[k])
    sample = samples(s, actor)
    if request.get("useOrder"):
        require(sample, "请先上传参考 PPT")
        require(
            len(sample.get("matches", {}).get(c["id"] + "/" + key, [])) >= 2,
            "至少需要识别两个对应章节才能采用参考顺序",
        )
        check_order(c["variants"][key], target["order"])
        target["order"] = fit_order(target["order"], sample, c, key)
    check_order(c["variants"][key], target["order"])
    require(isinstance(target["layout"], str) and target["layout"] in LAYOUTS, "图文位置无效")
    theme = target["theme"]
    if theme == "reference":
        if "theme" in request or not target.get("reference"):
            require(sample, "请先上传参考 PPT")
            target["reference"] = portable(sample)
        if "layout" not in request and "theme" in request and target["reference"]["layout"]:
            target["layout"] = target["reference"]["layout"]
    else:
        target.pop("reference", None)
        require(
            isinstance(theme, str)
            and (theme in design.THEMES or (theme == "learned" and d["variants"][key].get("sample"))),
            "本版本没有这个主题",
        )
    if request.get("useOrder"):
        target["orderSource"] = sample["sha"]
    elif "order" in request and not request.get("useOrder"):
        target.pop("orderSource", None)
    return target


def style(s, target):
    name = target["theme"]
    if name in design.THEMES:
        return design.THEMES[name]
    info = (
        target["reference"] if name == "reference" else definition(s)["variants"][target["variant"]]["sample"]
    )
    return {
        "name": "本次参考" if name == "reference" else "已审模板",
        **info["palette"],
        "sourceFont": info["font"],
        "font": design.output_font(info["font"]),
        "titlePt": info["titlePt"],
        "sha": info["sha"],
    }


def receipt(s, facts=None):
    target = s.get("presentation")
    if not target:
        return None
    c, d = catalog(s), definition(s)
    key = target["variant"]
    spec = c["variants"][key]
    variant = d["variants"][key]
    theme = style(s, target)
    if facts is None:
        facts = model.facts(s)
    return {
        "id": c["id"],
        "version": c["version"],
        "definitionHash": fingerprint(d),
        "variant": key,
        "name": spec["name"],
        "purpose": variant["purpose"],
        "theme": target["theme"],
        "style": theme,
        "layout": target["layout"],
        "order": target["order"],
        "templateSource": variant.get("sample", {}).get("sha"),
        "orderSource": target.get("orderSource"),
        "factsHash": fingerprint(facts),
        "required": {**c["required"], **{k: facts[k]["label"] for k in variant["additional"]}},
    }


def _recolor(pages, theme):
    ink, accent, detail = theme["ink"], theme["accent"], theme["detail"]
    white = "#FFFFFF"
    palette = {
        "#142E4C": ink,
        "#2054D6": accent,
        "#007F75": detail,
        "#102C52": theme["cover"],
        "#536984": design.mix(ink, white, 0.25),
        "#EAF1FC": design.mix(accent, white, 0.90),
        "#F1F5FB": design.mix(accent, white, 0.94),
        "#FAFBFD": design.mix(accent, white, 0.985),
        "#75A6F9": design.mix(accent, white, 0.48),
        "#6B89B5": design.mix(accent, white, 0.25),
        "#92C8FF": design.mix(accent, white, 0.7),
        "#ADD4FF": design.mix(accent, white, 0.8),
        "#9CE9DB": design.mix(detail, white, 0.75),
        "#95F1DA": design.mix(detail, white, 0.72),
    }
    for pg in pages:
        pg["bg"] = palette.get(pg["bg"], pg["bg"])
        for it in pg["items"]:
            for k in ("fill", "stroke", "color"):
                it[k] = palette.get(it[k], it[k])
            if it["id"] == "head" and theme.get("titlePt"):
                it["size"] = max(34, min(46, round(theme["titlePt"] * 4 / 3)))
            if theme.get("font"):
                it["font"] = theme["font"]


def build(s):
    app = applications.for_state(s)
    if not s.get("presentation"):
        return app.delivery.build(s)
    c = catalog(s)
    target = s["presentation"]
    spec = c["variants"][target["variant"]]
    order = check_order(spec, target["order"])
    # Only presentation choices cross the renderer boundary. Never pass raw style uploads.
    state = {k: v for k, v in s.items() if k not in ("styleCandidates", "pages", "messages", "checks")}
    pages = app.delivery.build(deepcopy({**state, "pages": [], "messages": [], "checks": {}}))
    by_id = {p["id"]: p for p in pages}
    require(len(pages) == len(by_id) and set(order) == set(by_id), "交付组件生成的章节与定义不一致")
    pages = [by_id[k] for k in order]
    theme = style(s, target)
    if target["theme"] != "blue":
        _recolor(pages, theme)
    for i, p in enumerate(pages):
        p["template"] = f"{c['id']}@{c['version']}/{target['variant']}/{p['id']}"
        for it in p["items"]:
            if it["id"] == "section" and i and it["text"][:2].isdigit():
                it["text"] = str(i).zfill(2) + it["text"][2:]
        for it in p["items"]:
            if it.get("column") and target["layout"] == "right":
                it["x"] += it["column"]
                if "points" in it:
                    for index in (0, 2):
                        it["points"][index] += it["column"]
    return pages
