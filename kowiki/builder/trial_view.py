"""Bind the execution, per-element review and final artefact to one immutable trial."""

from __future__ import annotations

from ..agent import instances
from ..agent.provenance import bound_inputs, tag
from ..ontology import require
from ..quality import element_review, layers, page_review, policy, vision_model, visual, visual_quality
from ..workspace import model, population, providers
from . import (
    definitions,
    discovery,
    instance_values,
    knowledge,
    materials,
    repository,
    runs,
)


def _element_documents(store, s):
    return [(doc, materials.read(store, s, doc)) for doc in materials.pick(s, {"elements"})]


def knowledge_inventory(store, s, params):
    """Report explicit associations in the current definitions, even before a first run."""
    require(str(s["rev"]) == str(params.get("rev")), "定义已更新，请刷新知识视图")
    decisions = {v["key"]: v for v in s["items"].values() if v["kind"] == "decision"}
    return element_review.inventory(decisions, _element_documents(store, s))


def _edition(store, s, params, actor, lab):
    require(str(s["rev"]) == str(params.get("rev", s["rev"])), "草稿已更新，请刷新")
    key = params.get("key")
    trial = runs.trial_now(s)
    if key:
        trial = next((v for v in s["attempts"] if v["id"] == key), None)
        require(trial, "请选择本 Agent 的试做")
    if not trial:
        return s, None
    with store.connection() as db:
        record = repository.load(db, s["id"], actor, lab, trial["rev"])
    require(runs.definition(record) == trial["definition"], "本次记录缺少对应版本")
    return record, trial


def _original(record, trial, params):
    docs = [d for d in materials.pick(record, {"pastOut"})
            if d.get("ext") == ".pptx" and trial.get("historicalCase") and d["case"] == trial["historicalCase"]]
    key = params.get("original")
    if key:
        doc = next((x for x in docs if x["id"] == key), None)
        require(doc, "请选择同一历史项目的交付参考")
    else:
        doc = docs[0] if len(docs) == 1 else None
    return doc, [{"id": d["id"], "name": d["name"]} for d in docs]


def _page_review_reason(trial):
    if trial and "pptx" not in runs.trial_formats(trial):
        return "页面评测仅支持原始交付中包含 PPTX 的试做稿。本次可查看要素评测或下载原件。"
    return ""


def _page_deck(trial):
    reason = _page_review_reason(trial)
    require(not reason, reason)
    return runs.trial_file(trial, "pptx")


def page_file(store, s, params, actor, lab):
    record, trial = _edition(store, s, params, actor, lab)
    require(trial, "请先生成试做稿")
    deck = _page_deck(trial)
    doc, _ = _original(record, trial, params)
    side = params.get("side")
    require(side == "actual" or (side == "gold" and doc), "请指定试做稿或同项目原稿")
    sha = deck if side == "actual" else doc["sha"]
    info = visual.read(store, s["id"], sha)
    n = int(params["number"])
    require(info and 1 <= n <= len(info["pages"]), "此页没有已登记的渲染图")
    return f"{side}-{n}.png", store.blob(s["id"], info["pages"][n-1])


def pages(store, s, params, actor, lab, *, run=False, render=False, quality=False, render_local=False):
    record, trial = _edition(store, s, params, actor, lab)
    require(trial, "请先选择试做稿")
    deck = _page_deck(trial)
    doc, options = _original(record, trial, params)
    pid = s["id"]
    original = store.blob(pid, doc["sha"]) if doc else None
    candidate = store.blob(pid, deck)
    vision = vision_model.status(providers.builder_allowed(record["team"]))
    if run or quality:
        vision_model.authorize(vision, params.get("allowDsh"))
    if run:
        require(doc or not options, "请先选定同项目参考稿")
        require(not doc or visual.read(store, pid, doc["sha"]), "请先离线登记参考稿的逐页图片")
    if (run or render or quality) and not visual.read(store, pid, deck):
        require(render_local and trial.get("agentRun"), "请先登记生成稿的逐页图片或启用 --render-local")
        # Render only a verified original Agent output, never an uploaded reference.
        runs.trial_receipt(store, record, trial)
        visual.render_trial(store, pid, candidate, trial["agentReview"])
    inspect = ()
    if params.get("referencePage") or params.get("actualPage"):
        inspect = (int(params.get("referencePage", 0)), int(params.get("actualPage", 0)))
    result = page_review.compare(store, pid, original, candidate, run=run, inspect=inspect)
    result["visualQuality"] = visual_quality.inspect(
        store, pid, candidate, data=runs.get_json(store, s, trial["rendered"]),
        profile=params.get("visualProfile", "general"), run=quality,
    )
    result["visualProfiles"] = policy.describe()["visualProfiles"]
    for row in result["pages"]:
        for side in ("actual", "gold"):
            if row[side]:
                row[side].pop("shapes", None)
    missing = ""
    ready = bool(result["rendering"]["actual"])
    if not ready:
        if not trial.get("agentRun"):
            missing = "该稿缺少 Agent 回执，请离线登记试做稿逐页图片。"
        elif not render_local:
            missing = "请用 --render-local 启动服务，或离线登记试做稿逐页图片。"
        elif not visual.available():
            missing = "未找到渲染器。请检查桌面版 PowerPoint、WPS 演示或 LibreOffice 与 pdftoppm，或离线导入图片。"
    return {**result, "options": options, "original": doc and doc["id"],
            "vision": vision, "canRender": not ready and not missing, "renderReason": missing,
            "canCheckQuality": vision["enabled"] and not missing,
            "trial": trial["id"], "referenceReady": bool(doc and result["rendering"]["gold"]),
            "enabled": vision["enabled"] and not missing and (not options or bool(result["rendering"]["gold"])),
            "regression": bool(doc)}


def read(store, s, params, actor, lab, *, render_local=False):
    if params["op"] == "trialPages":
        return pages(store, s, params, actor, lab, render_local=render_local)
    record, trial = _edition(store, s, params, actor, lab)
    p = definitions.assemble(store, record, record["id"], record["name"])
    graph, agent = model.definition_views(p)
    index = None
    if trial:
        from ..agent.reading import reading
        from .graph import input_columns

        columns = ()
        if not trial.get("deliveryPlan", {}).get("instanceData"):
            reviews = reading(graph, agent, origins=knowledge.origins(record))["reviews"]
            columns = input_columns(store, record, instance_values.available(s, trial), reviews, graph["objects"])
        index = instance_values.read(store, s, trial, graph, columns)
    if params["op"] == "trialInstances":
        require(trial, "请先选择试做稿")
        output = runs.output(trial, params.get("variant"))
        return population.selection(index, params, runs.get_json(store, s, output["rendered"])["facts"])
    code = record.get("growth", {})
    refs = {k: record["docs"][v]["name"] for k, v in code.get("references", {}).items() if v in record["docs"]}
    docs = _element_documents(store, record)
    view = runs.get_json(store, s, trial["rendered"]) if trial else {}
    result = element_review.report(
        {**graph, "decisions": agent["decisions"]}, view, documents=docs,
        run=trial.get("agentRun", {}).get("id", "") if trial else "", scope=trial["scope"] if trial else "",
        origins=knowledge.origins(record), sources=refs,
        input_tags={d["sha"]: tag(d) for d in trial["inputs"]} if trial else {},
    )
    if trial:
        result["layerReview"] = layers.trial(trial, view)
    documents = bound_inputs(trial["inputs"], view["facts"]) if trial else {}
    if index:
        documents.update(instance_values.available(s, trial))
    targets = {}
    if index:
        for key in {k for d in result["decisions"] for k in d["targets"]}:
            group = index["groups"].get(key)
            entity = index["entities"].get(key)
            if group:
                view = group["view"]
                targets[key] = {"group": key, "view": view, "label": index["views"][view]["label"],
                                "values": group["values"], "count": len(group["members"])}
            elif entity:
                targets[key] = {"term": key, "label": str(entity["key"]), "values": [], "count": 1}
    return {**result, "trial": trial and trial["id"], "rev": record["rev"],
            "pageReviewReason": _page_review_reason(trial),
            "documents": code.get("references", {}),
            "inputDocuments": {ref: d["id"] for ref, d in documents.items()},
            "retest": discovery.retest_context(record, trial),
            "archived": bool(trial and trial != runs.trial_now(s)),
            "targets": targets, "population": instances.summary(index, limit=100) if index else None}
