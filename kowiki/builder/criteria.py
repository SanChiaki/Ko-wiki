"""Developers may define holdout checks using forms or spreadsheets."""

from __future__ import annotations

from ..ontology import require
from ..quality import business, rubric
from ..workspace import model
from ..workspace.store import encode
from . import definitions as defs
from . import gates, runs
from . import materials as docs

TITLES = {"rubric": "交付要素表", "probes": "本体验收用例"}


def current(store, s, project, use):
    require(use in TITLES, "未知的验收清单")
    found = docs.pick(s, {use})
    if not found:
        return []
    doc = found[0]
    data = docs.read(store, s, doc)
    if use == "rubric":
        return rubric.parse_rows(data)
    if doc["ext"] == ".json":
        return data
    return runs.probe_from_sheet(project, data)


def schema(store, s, use):
    """Offer names and typed input slots, with no suggested answers or overrides."""
    gates.exercise(s, independent=True)
    p = defs.assemble(store, s, s["id"], s["name"])
    rows = current(store, s, p, use)
    trial = runs.trial_now(s)
    sample = runs.get_json(store, s, trial["rendered"]) if trial else {"pages": [], "facts": {}}
    if use == "rubric":
        return {
            "rows": rows,
            "ops": rubric.OPS,
            "pages": [
                {
                    "id": pg["id"],
                    "title": pg["title"],
                    "number": pg["number"],
                    "items": [{"id": it["token"], "label": it["label"]} for it in pg["items"]],
                }
                for pg in sample["pages"]
            ],
        }
    graph, agent = model.definition_views(p)
    inputs = {
        k: {name: f.get(name) for name in ("label", "type", "choices", "unit")}
        for k, f in p["fields"].items()
    }
    results = []
    for k, row in sample["facts"].items():
        if row.get("object") not in agent["decisions"] or row["kind"] in ("input", "note", "record"):
            continue
        results.append(
            {
                "id": k,
                "label": row["label"],
                "unit": row["unit"],
                "numeric": bool(row["unit"]) or type(row["value"]) in (int, float),
                "keys": [name for name in model.ancestors(sample["facts"], [k]) if name in inputs],
            }
        )
    if s.get("mode") == "grow":
        from ..quality.validation import describe

        inputs, choices = describe(p)
        results = list(choices.values())
    return {
        "rows": rows,
        "business": {
            "axes": business.AXES, "ops": business.OPS,
            "facts": [
                {"id": encode(["facts", "@decision", key, field]), "label": d["label"] + " · " + name}
                for key, d in agent["decisions"].items()
                for field, name in (("value", "判断结果"), ("status", "判断状态"), ("pending", "是否待核"))
            ] + [
                {"id": encode(["facts", "@decision", key, "results", field]),
                 "label": d["label"] + " · " + meta.get("label", field)}
                for key, d in agent["decisions"].items() for field, meta in d.get("results", {}).items()
            ] + [
                {"id": k, "label": row.get("label", k)} for k, row in sample["facts"].items() if not row.get("judgment")
            ] + [
                {"id": encode(["facts", "@meta", k, "pending"]), "label": row.get("label", k) + " · 是否待核"}
                for k, row in sample["facts"].items() if "pending" in row and not row.get("judgment")
            ],
            "delivery": [{"id": item["token"], "label": item["label"]}
                         for page in sample["pages"] for item in page["items"]],
        },
        "inputs": inputs,
        "results": results,
        "objects": graph["objects"],
        "decisions": agent["decisions"],
        "questions": agent["questions"],
    }


def prepare(store, s, b, actor):
    gates.exercise(s, independent=True)
    use = b["use"]
    require(use in TITLES, "请选择交付要素表或本体验收用例")
    rows = b.get("rows")
    require(isinstance(rows, list) and all(isinstance(x, dict) for x in rows), "请填写验收项目")
    if use == "rubric":
        require(len(rows) <= 2000, "最多登记 2000 条验收要素")
        parsed = rubric.parse_rows(
            {"tables": {"要素表": [rubric.COLUMNS, *[[row.get(k) for k in rubric.FIELDS] for row in rows]]}}
        )
        raw = rubric.workbook(parsed)
        ext = ".xlsx"
    else:
        raw = encode(rubric.parse_probes(encode(rows))).encode()
        ext = ".json"
    return docs.prepare(store, s, {"use": use, "name": TITLES[use] + " · 网页编制" + ext}, actor, raw)
