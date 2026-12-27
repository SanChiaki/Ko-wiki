"""A sealed trial definition, shared by checkpoint previews and standalone exports."""
from __future__ import annotations

from ...ontology import require
from .. import briefing, definition, projection, separation
from . import pipeline, record_learning, review


def candidate(session, *, name, agent_id, version, preview=False, reviewed=False, bind_rows=False, binding=None):
    require((session.path / "progress.json").is_file(), "请先执行 learn 形成候选")
    stages = list(pipeline.STAGES)
    done = session.get("progress")["done"]
    require(
        done == stages or (preview and "reconcile" in done and done == stages[:len(done)]),
        "完成学习并核对 DORA 答复后方可导出候选，原件对照后可用 --preview 试评",
    )
    for name_key in record_learning.VERSIONS:
        record_learning.read(session, name_key, receipts=True)
    stage = "revised" if done == stages else "contrasted"
    if reviewed:
        require(done == stages, "请先完成学习和补访")
        review.completed(session)
        stage = "reviewed"
    plan = None
    if bind_rows:
        from . import record_check

        plan = record_check.row_plan(session, stage)
    return _seal(session, stage, name, agent_id, version, plan, binding=binding)


def _seal(session, stage, name, agent_id, version, plan, *, binding=None):
    """The CLI verifies receipts. A handoff host verifies its pinned private copy."""
    draft = pipeline.projection(session, stage)
    graph = projection.portable_graph(draft)
    if plan is not None:
        graph["rowPlan"] = plan
    guards = []
    for meta in session.manifest["files"]:
        if meta["role"] != "input":
            data = session.source.get(meta["ref"])[1]
            guards.append({"sha": meta["sha256"], "purpose": "study", **separation.input_signature(data)})
    delivery = briefing.options(session.manifest.get("contract", {}))
    if binding is not None:
        require(type(binding) is dict and type(binding.get("outputs")) is dict
                and set(delivery.get("formats", ())) <= binding["outputs"].keys(),
                "绑定视图须覆盖本版要求的全部文件")
        delivery.update(binding=binding, formats=list(binding["outputs"]))
    return definition.seal(
        agent_id=agent_id,
        edition=version,
        name=name,
        goal=session.goal,
        graph=graph,
        delivery=delivery,
        ontology=draft["modules"],
        guards=guards,
    )
