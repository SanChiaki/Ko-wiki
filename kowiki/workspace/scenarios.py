"""Read-only, single-variable trials using the same resolver as the exported document."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..sources import same
from . import model


def controls(s, facts):
    from .applications import for_state

    app = for_state(s)
    scope_key = app.scope if app else ""
    groups = {}
    for key, obj in model.catalog(s).objects.items():
        if obj.get("role") != "decision":
            continue
        roots = [
            k for k, f in facts.items() if f.get("object") == key and f.get("kind") in ("decision", "calc")
        ]
        if roots:
            inputs = [k for k in model.ancestors(facts, roots) if k in s["fields"] and k != scope_key]
            if inputs:
                groups[key] = inputs
    return groups


def trial(s, body):
    require(body.get("rev") == s["rev"], "项目已更新，请刷新后重新试算")
    before = model.resolve(s)
    obj, key = body["object"], body["key"]
    require(key in controls(s, before["facts"]).get(obj, []), "该输入不在当前决策的可试算范围内")
    copy = deepcopy(s)
    model.set_fields(copy, {key: body["value"]}, "试算", "临时条件")
    after = model.resolve(copy)
    decisions = []

    def diff(k):
        x, y = before["facts"][k], after["facts"][k]
        return {
            "key": k,
            "label": y["label"],
            "before": x["value"],
            "after": y["value"],
            "logic": y["logic"],
            "unit": y.get("unit", ""),
            "changed": not same(x["value"], y["value"]),
        }

    change = diff(key)
    require(change["changed"], "试算值与当前相同。请改变一个条件。")
    for k, v in after["facts"].items():
        if v["kind"] not in ("decision", "calc"):
            continue
        row = diff(k)
        if v.get("object") == obj or row["changed"]:
            decisions.append({**row, "direct": v.get("object") == obj})
    pages = []
    for p in after["pages"]:
        items = []
        for el in p["items"]:
            old = before["trace"][el["token"]]["value"]
            if el["value"] != old:
                items.append(
                    {k: el[k] for k in ("token", "id", "label", "value", "lines", "fit", "overflow")}
                )
        if items:
            pages.append({"id": p["id"], "title": p["title"], "number": p["number"], "edits": items})
    return {"object": obj, "input": change, "outputs": decisions, "pages": pages, "rev": s["rev"]}
