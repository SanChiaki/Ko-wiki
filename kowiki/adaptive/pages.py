"""Project the current run into editable pages. No answer or original slide is loaded here."""

from __future__ import annotations

from ..agent.artifacts import native
from ..agent.artifacts.layout import NAVY, PALE, RED, TEAL, WHITE, clean, opening, theme
from ..agent.artifacts.layout import footer as _footer
from ..agent.artifacts.layout import head as _head
from ..agent.artifacts.layout import layout as _layout
from ..agent.artifacts.layout import stamp as _stamp
from ..agent.citations import _source, row_evidence
from ..agent.citations import query_evidence as _query_evidence
from ..ontology import require
from ..workspace import deck, files, model
from .author import keyed

__all__ = [
    "NAVY",
    "PALE",
    "RED",
    "TEAL",
    "WHITE",
    "_footer",
    "_head",
    "_layout",
    "_stamp",
    "attach",
    "clean",
    "row_evidence",
]


def attach(store, p, s):
    """Export only current inputs and query traces. A referenced model sentence remains a draft."""
    from . import execution, planning, scope

    for f in s.manifest["files"]:
        require(f["role"] == "input", "禁止将历史原件附到交付工程")
        files.register(
            store, p, f["name"], s.source.blob(f["ref"])[1], "input", f["ref"]
        )
    ids = {}
    for n, (key, result) in enumerate(s.get("facts").items(), 1):
        if result.get("error"):
            continue
        k = ids[key] = f"query{n}"
        p["records"][k] = {
            "label": result["purpose"][:94],
            "kind": "mapping",
            "parents": [],
            "object": None,
            "scope": p["name"],
            "logic": result["sql"],
            "value": f"{len(result['rows'])} 行查询结果"
            + ("（已截取）" if not result["complete"] else ""),
            "verified": True,
            "pending": False,
            "evidence": list(_query_evidence(p, s.inputs, result)),
            "queryId": key,
        }
    scope.attach(p, s)
    execution.attach(p, s.get("decisionBook"), ids)
    p["mappingReview"] = s.get("mappingReview")
    content = s.get("content")
    outline = s.get("turns/outline")
    match = s.get("turns/survey")["match"]
    index = keyed(s.inputs, match)
    style = theme(content.get("style"))
    p["pages"] = opening(content, style)
    for n, (spec, page) in enumerate(
        zip(outline["pages"], content["pages"], strict=True), 1
    ):
        entity = str(spec["entity"] or "")
        evidence = [
            row_evidence(p, s.inputs, table, nums, match[table], entity)
            for table, nums in index.get(entity, {}).items()
        ]
        keys = []
        for i, r in enumerate(page["rows"], 1):
            k = f"p{n}r{i}"
            direct = [
                {**item, **_source(p, item["ref"])} for item in r.get("evidence", [])
            ]
            p["records"][k] = {
                "label": r["label"],
                "kind": "decision" if r["decision"] else "proposal",
                "parents": list(dict.fromkeys(ids[q] for q in r["queries"]))
                + ([r["judgment"]] if r.get("judgment") else []),
                "object": r["decision"] or None,
                "value": clean(r["result"]),
                "scope": page["scope"],
                "entity": entity or p["name"],
                "pending": r["state"] == "pending",
                "verified": False,
                "logic": r["why"],
                "evidence": direct or ([] if r.get("judgment") else evidence),
                "origin": "model",
                "claim": r["state"],
            }
            keys.append(k)
        offset = len(p["pages"])
        _layout(p, page, spec, n, keys, style=style)
        for unit in p["pages"][offset:]:
            if spec.get("needs"):
                unit["deliveryNeeds"] = list(dict.fromkeys(spec["needs"]))
    p["announcement"] = "候选试做。可查看每行依据、修改评审稿和复核判断。"
    view = model.resolve(p)
    reflow = False
    for page, slide in zip(p["pages"], view["pages"], strict=True):
        for raw, item in zip(page["items"], slide["items"], strict=True):
            if item["overflow"] and "chart" not in item:
                # Keep the expression and lineage intact. Drop forced breaks only if needed.
                raw.update(reflow=True, keepWords=False)
                page["layoutRepair"] = "重新换行以保留完整文字"
                reflow = True
    if reflow:
        view = model.resolve(p)
    p["layoutReview"] = native.review_scene(view)
    planning.link_pages(p, view)
    for page in p["pages"]:
        for item in page["items"]:
            deck.validate_item(item, view["facts"])
    return view
