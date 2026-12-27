"""A sealed trial definition, shared by checkpoint previews and standalone exports."""
from __future__ import annotations

from ...ontology import require
from .. import briefing, definition, projection, separation
from . import pipeline, record_learning, review


def candidate(session, *, name, agent_id, version, preview=False, reviewed=False):
    require((session.path / "progress.json").is_file(), "请先执行 learn 形成候选")
    stages = list(pipeline.STAGES)
    done = session.get("progress")["done"]
    require(
        done == stages or (preview and "reconcile" in done and done == stages[:len(done)]),
        "完成学习并核对 DORA 答复后方可导出候选，原件对照后可用 --preview 试评",
    )
    for name_key in record_learning.VERSIONS:
        record_learning.read(session, name_key, receipts=True)
    if reviewed:
        require(done == stages, "请先完成学习和补访")
        review.completed(session)
    draft = pipeline.projection(session, "reviewed" if reviewed else "revised" if done == stages else "contrasted")
    graph = projection.portable_graph(draft)
    guards = []
    for meta in session.manifest["files"]:
        if meta["role"] != "input":
            data = session.source.get(meta["ref"])[1]
            guards.append({"sha": meta["sha256"], "purpose": "study", **separation.input_signature(data)})
    return definition.seal(
        agent_id=agent_id,
        edition=version,
        name=name,
        goal=session.goal,
        graph=graph,
        delivery=briefing.options(session.manifest.get("contract", {})),
        ontology=draft["modules"],
        guards=guards,
    )
