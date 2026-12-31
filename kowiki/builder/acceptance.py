"""One form for the whole independent project: its input, the reference and every exam question.

The outline lists what can be asked about, never what the answer should be. All parts are registered
together through the ordinary operations, so a rejected file or question leaves nothing behind.
"""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..quality import rubric
from ..workspace.store import encode, short
from . import criteria, gates, runs
from . import definitions as defs
from . import materials as docs

ACTIONS = {"exam"}


def outline(store, s):
    """Names and typed slots only. A registered file is reported by name, without its content."""
    rubric, probes = (criteria.schema(store, s, use) for use in ("rubric", "probes"))
    decisions = []
    for key, row in probes["decisions"].items():
        results = [r for r in probes["results"] if r.get("decision", key) == key]
        decisions.append({"id": key, "label": row["label"], "results": results})
    return {
        "have": {use: [d["name"] for d in docs.pick(s, {use})] for use in docs.SEALED},
        "case": next((d["case"] for d in docs.pick(s, {"blind"})), ""),
        "ops": rubric["ops"],
        "pages": rubric["pages"],
        "objects": [{"id": k, "label": o["label"]} for k, o in probes["objects"].items()],
        "questions": [{"id": k, "label": q["question"]} for k, q in probes["questions"].items()],
        "inputs": probes["inputs"],
        "decisions": decisions,
    }


def prepare(store, s, b, actor):
    from . import workflow

    gates.exercise(s, independent=True)
    draft, steps = deepcopy(s), []

    def add(op, fields, value):
        # Later parts are checked against the earlier ones, as if they were saved one by one.
        workflow.apply(None, draft, {"op": op, **fields}, actor, value, store=store)
        steps.append((op, fields, value))

    def upload(use, row, **fields):
        require(isinstance(row, dict), "请选择文件")
        fields = {"use": use, "name": row.get("name", ""), **fields}
        add("upload", fields, docs.prepare(store, draft, {**fields, "data": row.get("data")}, actor))

    inputs = b.get("inputs") or []
    require(isinstance(inputs, list) and len(inputs) <= 200, "请选择本次独立项目的输入")
    if inputs:
        case = short(b.get("case"), 90)
        for row in inputs:
            upload("blind", row, case=case, edition=short(b.get("edition", ""), 80, empty=True))
    if b.get("reference"):
        upload("gold", b["reference"])
    for use in criteria.TITLES:
        rows = b.get(use)
        if isinstance(rows, dict):
            upload(use, rows)
        elif rows:
            add("criteria", {"use": use}, criteria.prepare(store, draft, {"use": use, "rows": rows}, actor))
    missing = [name for use, name in docs.SEALED.items() if not docs.pick(draft, {use})]
    require(not missing, "还缺：" + "、".join(missing))
    require(steps, "请填写要登记的验收资料")
    # Refuse here what the assessment itself would refuse, while the form still holds every answer.
    runs.check_exam(store, draft, docs.pick(draft, {"blind"})[0]["case"])
    project = defs.assemble(store, draft, s["id"], s["name"])
    rubric.parse_probes(encode(criteria.current(store, draft, project, "probes")))
    return steps


def apply(store, db, s, actor, prepared):
    from . import workflow

    for op, fields, value in prepared:
        workflow.apply(db, s, {"op": op, **fields}, actor, value, store=store)
    return "登记独立验收资料 · " + "、".join(
        dict.fromkeys(docs.SEALED[value["use"]] for _, _, value in prepared))
