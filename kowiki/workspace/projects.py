"""Bridges the existing Ko-wiki stages, per-project findings and editable deliverables."""

from __future__ import annotations

import re
from copy import deepcopy
from pathlib import Path

from .. import delivery, learning, registry
from ..ontology import qualify, require
from ..quality import assessment
from ..sources import Sources, fingerprint, read_mapping
from . import applications, bindings, deck, files, model
from .store import project_id, uid

KINDS = {
    "fact": "原始事实",
    "mapping": "映射计算",
    "proposal": "方案建议",
    "pending": "待核",
    "record": "已确认决定",
}


def _question_object(app, question):
    mapping = app.delivery["mappings"].get(question.get("mapping"))
    return model.question_object(app.module, question, mapping)


def _answer(s, key, item, app, result, index):
    q = app.delivery["questions"][item["question"]]
    citations = list(item.get("evidence", []))
    logic = item.get("rationale") or item.get("pending") or "从已登记输入提取原始值。"
    if item.get("trace"):
        tr = item["trace"]
        spec = tr["mapping"]
        ref = tr["source"]["ref"]
        citations.append(
            {
                "ref": ref,
                "location": spec["sheet"],
                "column": tr["column"],
                "rows": tr["rows"],
                "missing": tr["missing"],
                "query": spec,
                "scope": item["scope"],
            }
        )
        logic = bindings.describe(spec, item["scope"], tr["rows"], tr["missing"])
    if item.get("chain"):
        logic = " → ".join(row["rationale"] for row in item["chain"])
        for step in item["chain"]:
            citations.extend(step["evidence"])
    value = item.get("value", item.get("pending"))
    if isinstance(value, (dict, list)):
        from .store import encode

        value = encode(value)
    oid = _question_object(app, q)
    s["records"]["answer" + str(index)] = {
        "label": q["question"],
        "kind": item["kind"],
        "parents": [],
        "object": oid,
        "question": qualify(app.module, item["question"]),
        "logic": logic,
        "scope": item["scope"],
        "value": value,
        "unit": item.get("unit") or "",
        "verified": item["kind"] in ("mapping", "record", "fact") and bool(citations),
        "pending": "pending" in item,
        "evidence": [
            {**e, "name": s["docs"].get(e.get("ref"), {}).get("name", e.get("ref"))} for e in citations
        ],
        "item": key,
        "record": item.get("record"),
        "sections": [title for title, refs in result["sections"].items() if key in refs],
    }
    if item.get("record"):
        row = s["records"]["answer" + str(index)]
        if item.get("methods"):
            row["methodRefs"] = item["methods"]
        if item.get("chose"):
            row["selectedAction"] = item["chose"]


def ingest(
    store, pid, name, folder, *, candidate=None, lock=None, registry_path=None, case=None, source_names=None
):
    """Explicit CLI-only import. Never follows paths provided through the browser."""
    project_id(pid)
    folder = Path(folder)
    repo = Path(registry_path) if registry_path else None
    if candidate:
        app = learning.select(folder, repo, candidate=candidate)
        study, _ = learning.snapshot(folder, candidate)
        cat = app.catalog
    else:
        require(lock and repo, "请选择候选或者已发布的版本锁")
        cat = registry.load_lock(folder, repo, lock)
        app = (
            learning.select(folder, repo, lock=lock)
            if any("delivery" in m for m in cat.modules.values())
            else None
        )
        study = {}
    s = model.empty(pid, name)
    s.update(
        modules=cat.modules,
        methods=cat.methods,
        selection=app.selection if app else {"lock": lock, "sha256": fingerprint(cat.modules)},
        guidance=app.delivery["guidance"] if app else "",
        issues=study.get("blockers", []),
    )
    project_file = folder / "project.yaml"
    sources = Sources(folder) if project_file.exists() else None
    if sources:
        goal = read_mapping(project_file).get("goal")
        if isinstance(goal, str) and goal.strip():
            s["goal"] = goal.strip()
    input_case = read_mapping(Path(case)) if case else {}
    needed = {
        row["ref"]
        for f in study.get("findings", [])
        for row in f.get("evidence", []) + f.get("counterevidence", [])
    }
    needed.update(input_case.get("inputs", {}).values())
    if sources:
        for ref in sources.refs():
            meta = sources.metadata(ref)
            if needed and ref not in needed:
                continue
            if not candidate and meta["role"] == "history":
                continue
            raw = (sources.folder / "blobs" / meta["sha256"]).read_bytes()
            require(registry.digest(raw) == meta["sha256"], f"资料 {ref} 已变化")
            display_name = (source_names or {}).get(ref, ref + meta["format"])
            # Historical versions of an input used solely for learning stay on the expert side.
            purpose = meta["role"]
            if input_case and ref not in input_case.get("inputs", {}).values():
                purpose = "history"
            files.register(store, s, display_name, raw, purpose, ref)
    for i, f in enumerate(study.get("findings", [])):
        q = app.delivery["questions"][f["question"]]
        for ev in f["evidence"] + f.get("counterevidence", []):
            # A previously verified text citation is serialized with header=None.
            checked = ev if ev.get("header") is not None else {k: v for k, v in ev.items() if k != "header"}
            sources.verify(checked)
        s["findings"].append(
            {
                **f,
                "id": f"knowledge-{i + 1}",
                "title": q["question"],
                "object": _question_object(app, q),
            }
        )
    if case:
        require(app is not None, "本体锁没有交付说明，无法加载评审输入")
        result = delivery.apply(folder, repo, app, input_case)
        for i, (k, item) in enumerate(result["items"].items(), 1):
            _answer(s, k, item, app, result, i)
        s["caseMeta"] = {"ready": result["ready"], "input": fingerprint(input_case)}
    elif app:
        for i, (k, q) in enumerate(app.delivery["questions"].items(), 1):
            s["fields"][f"answer{i}"] = {
                "label": q["question"],
                "unit": "",
                "type": "string",
                "value": None,
                "question": qualify(app.module, k),
                "object": _question_object(app, q),
            }
    s["pages"] = generic(s)
    s["announcement"] = "已从 Ko-wiki 项目导入已选定义和可见输入。历史依据仅在有权限的知识视图中显示。"
    # Work on an imported copy, keeping the signed source catalog untouched.
    s["modules"] = deepcopy(s["modules"])
    return model.separate_decisions(s)


def generic(s):
    p = deck.page("cover", "封面", bg=deck.INK)
    deck.add(p, "heading", "交付标题", s["name"], 82, 202, 1110, 205, size=67, color=deck.WHITE, bold=True)
    deck.add(
        p,
        "stage",
        "状态",
        "业务评审稿    /    " + ("候选试用" if s["selection"].get("candidate") else "项目工作稿"),
        84,
        463,
        1095,
        73,
        size=28,
        color="#A9E6E2",
    )
    pages = [p]
    rows = list(s["records"].items()) + list(s["fields"].items())
    for idx, (k, v) in enumerate(rows):
        if v.get("fromMethod"):
            continue
        p = deck.page("result-" + str(idx + 1), v["label"][:60])
        deck.heading(
            p,
            KINDS.get(v.get("kind"), "业务输入") + "  /  " + str(v.get("scope", s["id"])),
            v["label"],
            idx + 2,
        )
        suffix = (" " + v["unit"]) if v.get("unit") else ""
        deck.add(p, "answer", "本期结论", "{{" + k + "}}" + suffix, 72, 178, 1138, 309, size=31, bold=True)
        if v.get("logic") and v["logic"] != v.get("value"):
            deck.add(
                p,
                "reason",
                "依据",
                v["logic"][:560],
                72,
                506,
                1138,
                145,
                size=20,
                color=deck.GRAY,
                deps=[k],
            )
        pages.append(p)
    return pages


def new(store, pid, name, *, kind="generic", demo=False):
    project_id(pid)
    if kind != "generic":
        app = applications.select(kind)
        s = app.init(store, pid, name, demo=demo)
        require(s["id"] == pid and s["kind"] == kind and s["demo"] is demo, "应用初始化返回的项目不匹配")
        model.separate_decisions(s)
        s["application"] = app.pin()
        if not s["pages"]:
            s["pages"] = app.delivery.build(s)
        applications.validate(store, s)
        model.resolve(s)
        if demo and app.delivery.samples:
            assessment.seed(store, s, app.delivery.samples())
    else:
        s = model.empty(pid, name, kind, demo)
        s["selection"] = {"draft": "local"}
        s["modules"] = {
            "business": {
                "module": "business",
                "version": "candidate",
                "objects": {
                    "Delivery": {"label": "业务交付件", "properties": {}},
                },
                "links": [
                    {
                        "from": "Assessment",
                        "to": "Delivery",
                        "role": "output",
                        "name": "informs",
                        "label": "影响",
                    }
                ],
            }
        }
        s["decisions"] = {
            "business.Assessment": {
                "label": "业务判断",
                "results": {"conclusion": {"type": "string", "label": "结论"}},
            }
        }
        model.separate_decisions(s)
        s["pages"] = generic(s)
        s["announcement"] = "新项目可先导入资料、绑定原文，再添加交付内容。"
    return s


def bundle_findings(s, graph=None, agent=None):
    """One result per finding, accessible in reverse by every support or counterexample."""
    index = {ref: [] for ref, d in s["docs"].items() if d["role"] in ("input", "reference", "history")}
    entries = {}

    def save(k, row, refs):
        entries[k] = row
        for ref in set(refs):
            index.setdefault(ref, []).append(k)

    for f in s["findings"]:
        save(f["id"], f, [x["ref"] for x in f.get("evidence", []) + f.get("counterevidence", [])])
    for k, v in s["records"].items():
        if v.get("fromMethod"):
            continue
        if proof := v.get("catalog"):
            detail = proof["lock"]["id"] + " v" + proof["lock"]["version"] + " · " + proof["subject"]
            if proof["action"] == "read":
                detail += " · " + " · ".join(proof[q] for q in ("basis", "edition", "location"))
            save("rec-" + k, {
                "id": "rec-" + k, "fact": k, "title": v["label"],
                "answer": model.display(v["value"]) + v["unit"], "limits": detail,
                "object": v.get("object"), "basis": "shared" if proof["action"] == "read" else "selection",
            }, ["shared"])
            continue
        save(
            "rec-" + k,
            {
                "id": "rec-" + k,
                "title": v["label"],
                "answer": model.display(v["value"]),
                "limits": v["logic"],
                "object": v.get("object"),
                "basis": v["kind"],
                "evidence": v.get("evidence", []),
                "fact": k,
            },
            [e["ref"] for e in v["evidence"] if e.get("ref")],
        )
    for key, f in s["fields"].items():
        src = f.get("source", {})
        if not src.get("ref"):
            continue
        row = {
            "id": "input-" + key,
            "title": f["label"],
            "answer": model.display(f["value"]) + f.get("unit", ""),
            "object": f.get("object"),
            "basis": "fact",
            "evidence": [src],
            "fact": key,
        }
        save(row["id"], row, [src["ref"]])
    if graph is None or agent is None:
        graph, agent = model.definition_views(s)
    owners = {}
    for name, obj in {**graph["objects"], **agent["decisions"]}.items():
        for key in model.scoped_functions(graph, obj):
            owners.setdefault(key, []).append(name)
    for key, fn in graph["functions"].items():
        origin = fn.get("sourceRef")
        source = next(
            (v.get("source") for v in s["releases"] if v["key"] == origin and v["version"] == fn["version"]),
            None,
        )
        # Retain existing knowledge links to the underlying reviewed document.
        item = "method-" + origin if origin else "function-" + key
        targets = owners.get(key, [])
        row = {
            "id": item,
            "title": fn.get("label") or key,
            "answer": fn.get("statement") or "",
            "basis": "function",
            "function": key,
            "functionKind": fn["kind"],
            "evidence": [],
            "version": fn["version"],
        }
        if len(targets) == 1:
            row["object"] = targets[0]
        save(item, row, ["functions", *([source] if source else [])])
    for conv in s["conversations"]:
        refs = [conv["ref"]] if conv.get("ref") else []
        answers = conv.get("answers", {})
        row = {
            "id": conv["id"],
            "title": answers.get("D") or conv["title"],
            "answer": "\n".join(
                label + "　" + answers[k]
                for k, label in (("D", "决定"), ("O", "对象"), ("R", "判断"), ("A", "动作"))
                if answers.get(k)
            ),
            "object": conv["object"],
            "basis": "interview",
            "limits": "访谈状态 · "
            + {
                "draft": "草稿",
                "rehearsed": "模拟访谈 · 未获业务确认",
                "submitted": "待评审",
                "returned": "已退回",
                "approved": "已发布，尚未采用",
                "active": "已采用",
            }.get(conv["status"], conv["status"]),
            "evidence": [conv["evidence"]] if conv.get("evidence") else [],
        }
        save(row["id"], row, refs + ["interviews"])
    return {"entries": entries, "index": index}


def generate(s):
    if s["kind"] == "generic":
        return generic(s)
    from . import publication

    return publication.build(s)


def _passages(text):
    """Split at a nearby sentence break. Store offsets so every slide points to the full reviewed method."""
    start = 0
    while start < len(text):
        end = min(start + 490, len(text))
        breaks = [m.end() + start for m in re.finditer(r"\n", text[start:end])]
        if len(breaks) >= 10:
            end = breaks[9]
        elif end < len(text):
            sep = max(text.rfind(ch, start, end) for ch in "。！？\n")
            if sep > start + 195:
                end = sep + 1
        yield start, end
        start = end


def input_change_notice(s):
    """An adaptive run and its source evidence stay together across project edits."""
    if s["selection"].get("releaseHash"):
        return "本稿保留生成时的输入和版本。如需换一组输入，请从同一发布版另建工作稿。"
    return "本稿来自候选试做。更换输入时，请由开发者在原构建任务中重新试做，或用原候选另行回放。"


def regenerate(s, *, reset=False):
    """Respect authored layouts by default. Rebuilding from a template is explicit."""
    if s.get("deliveryPlan"):
        raise ValueError(input_change_notice(s))
    new_pages = generate(s)
    if reset or not s["pages"]:
        s["pages"] = new_pages
        s.pop("layoutEdited", None)
    elif s["kind"] == "generic":
        known = {k for p in s["pages"] for x in p["items"] for k in model.shape_keys(x)}
        ids = {p["id"] for p in s["pages"]}
        for page in new_pages[1:]:
            if any(k not in known for item in page["items"] for k in model.shape_keys(item)):
                if page["id"] in ids:
                    page["id"] = uid("result")
                s["pages"].append(page)
                ids.add(page["id"])
    # Reviewed, activated methods become guidance with visible provenance, never Python.
    active = [k for k, v in s["records"].items() if v.get("fromMethod")]
    for k in active:
        row = s["records"][k]
        if not any(k in model.shape_keys(it) for p in s["pages"] for it in p["items"]):
            parts = list(_passages(row["value"]))
            for n, (start, end) in enumerate(parts, 1):
                suffix = f"  {n} / {len(parts)}" if len(parts) > 1 else ""
                p = deck.page(f"method-{k}-{n}", "规则说明 · " + row["label"][:32] + suffix)
                deck.heading(p, "项目已选规则说明" + suffix, row["label"][:75], len(s["pages"]) + 1)
                deck.add(
                    p,
                    "guidance",
                    "判断与适用条件",
                    "{{" + k + "}}",
                    72,
                    175,
                    1135,
                    441,
                    size=27,
                    color=deck.INK,
                    excerpt=[start, end],
                )
                deck.add(
                    p,
                    "edition",
                    "规则版本",
                    row["fromMethod"],
                    72,
                    638,
                    1130,
                    44,
                    size=18,
                    color=deck.GRAY,
                    deps=[k],
                )
                s["pages"].append(p)
    require(len(s["pages"]) <= 120, "生成页数超过 120 页，请精简输入")
    s["last_generation"] = {"rev": s["rev"], "selection": fingerprint(s["selection"])}
