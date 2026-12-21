"""A second, small application to verify that the host and acceptance engine are reusable."""

from __future__ import annotations

from . import deck, files, model

DECISION = "inventory.Recount"
BATCH = "inventory.Batch"
NOTE = "inventory.ReviewNote"
FIELDS = {"booked": "账面件数", "counted": "实盘件数", "limit": "允许差额"}


def init(store, pid, name, demo=False):
    s = model.empty(pid, name, "stock", demo)
    props = {k: {"label": label, "type": "integer", "unit": "件"} for k, label in FIELDS.items()}
    s["modules"] = {
        "inventory": {
            "module": "inventory",
            "version": "1.0.0",
            "objects": {
                "Batch": {
                    "label": "盘点批次",
                    "identity": "仓库、货位、物料号与截止时点",
                    "properties": props,
                },
                "Recount": {
                    "label": "是否复盘",
                    "role": "decision",
                    "description": "同批次绝对差额超过允许差额时建议复盘。",
                    "functions": ["variance"],
                    "actions": ["request-review"],
                    "properties": {
                        "variance": {"type": "integer", "unit": "件", "label": "绝对差额"},
                        "decision": {"type": "string", "label": "复核建议"},
                    },
                },
                "ReviewNote": {"label": "盘点复核单", "properties": {}},
            },
            "links": [
                {
                    "name": "checks",
                    "role": "input",
                    "from": "Recount",
                    "to": "Batch",
                    "label": "读取同一批次",
                },
                {
                    "name": "records",
                    "role": "output",
                    "from": "Recount",
                    "to": "ReviewNote",
                    "label": "形成复核意见",
                },
            ],
            "functions": [
                {
                    "id": "variance",
                    "label": "绝对差额",
                    "kind": "calculation",
                    "statement": "同批次实盘数减账面数，取绝对值。",
                    "reads": ["Batch.counted", "Batch.booked"],
                    "returns": "Recount.variance",
                }
            ],
            "actions": [
                {
                    "id": "request-review",
                    "label": "提交复核",
                    "does": "把复核建议交给盘点负责人。",
                    "outputs": ["复核建议"],
                    "only_outputs": True,
                }
            ],
        }
    }
    s["selection"] = {"template": "stock@1.0.0"}
    s["questions"] = {
        "inventory.review": {
            "topic": "库存核对",
            "decision": "是否复盘",
            "object": DECISION,
            "question": "同一批次是否需要重新盘点？",
            "acceptance": "给出账面数、实盘数、差额、允许范围及建议。",
        }
    }
    s["fields"] = {
        k: {**v, "object": BATCH, "value": None, "min": 0, "group": "同一盘点批次"}
        for k, v in props.items()
    }
    s["guidance"] = "同一批次的计量单位与截止时点要一致。复盘只是一项建议，不写入库存台账。"
    s["announcement"] = "绑定同一批次的账面件数、实盘件数及允许差额，检查复盘建议。"
    if demo:
        import json
        from pathlib import Path

        from . import assessment, bindings

        root = Path(__file__).parents[2] / "examples" / "studio-stock"
        files.register(
            store, s, "合成盘点.csv", (root / "batches.csv").read_bytes(), "input", "inventory@1"
        )
        bindings.apply(
            store, s, json.loads((root / "bindings.json").read_text(encoding="utf-8")), "fixture"
        )
        for filename, role in (("elements.csv", "rubric"), ("probes.json", "probes")):
            d = files.register(store, s, filename, (root / filename).read_bytes(), role)
            assessment.install(store, s, d)
    s["pages"] = build(s)
    return s


def derive(facts):
    def emit(k, label, kind, value, parents, logic, **extra):
        facts[k] = {
            "label": label,
            "kind": kind,
            "value": value,
            "parents": parents,
            "object": DECISION,
            "scope": facts["booked"]["scope"],
            "logic": logic,
            "pending": value is None,
            "verified": all(facts[p]["verified"] for p in parents),
            "evidence": [],
            **extra,
        }

    booked, counted, limit = (facts[k]["value"] for k in FIELDS)
    gap = None if booked is None or counted is None else abs(counted - booked)
    emit(
        "variance",
        "绝对差额",
        "calc",
        gap,
        ["counted", "booked"],
        "按同批次实盘与账面件数差的绝对值计算。",
        unit="件",
        function="inventory.variance",
    )
    choice = None if gap is None or limit is None else ("建议复盘" if gap > limit else "无需复盘")
    reason = (
        "缺少件数或允许范围，保留待核。"
        if choice is None
        else (f"差额 {gap} 件，允许差额 {limit} 件。仅当差额超过允许范围时复盘。")
    )
    emit("decision", "复盘建议", "decision", choice, ["variance", "limit"], reason, unit="")


def build(s):
    p = deck.page("count", "盘点复核")
    deck.heading(p, "盘点管理   /   同一批次", "盘点差额与复核建议", 1)
    for i, (key, label) in enumerate(FIELDS.items()):
        x = 67 + i * 393
        deck.add(p, key + "-label", label + "标题", label, x, 205, 352, 46, size=23, color=deck.GRAY)
        deck.add(
            p,
            key,
            label,
            "{{" + key + "}} 件",
            x,
            265,
            352,
            108,
            size=39,
            bold=True,
            fill=deck.LIGHT,
            kind="box",
            align="center",
        )
    deck.add(p, "gap", "差额", "绝对差额 {{variance}} 件", 68, 420, 604, 109, size=36, bold=True)
    deck.add(
        p,
        "decision",
        "复核意见",
        "{{decision}}",
        717,
        420,
        491,
        109,
        size=40,
        kind="box",
        fill=deck.TEAL,
        color=deck.WHITE,
        bold=True,
        align="center",
    )
    deck.add(p, "boundary", "适用边界", s["guidance"], 68, 613, 1140, 64, size=19, color=deck.GRAY)
    return [p]


def profile(s, result):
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
    return result


def application():
    from .applications import Application, Delivery, Workshop

    return Application(
        "stock",
        "盘点复核",
        "1.0.0",
        init,
        derive,
        Delivery(build, workshop=Workshop("1.0.0", "按批次读取盘点表，生成差额和复核意见。")),
        profile=profile,
        demo="D01 · 盘点复核",
        legacy=("stock@1.0.0",),
    )
