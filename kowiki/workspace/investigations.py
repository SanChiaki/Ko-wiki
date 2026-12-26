"""A private observation of a pinned release. No access to development material."""

from __future__ import annotations

from ..agent.authoring.session import inputs_only
from ..agent import definition, review
from ..agent.authoring import discovery
from ..ontology import require
from ..sources import fingerprint
from . import agent_host, model, providers
from .exclusive import exclusive
from .store import now


def basis(p):
    return fingerprint([p["selection"]["agentDigest"], p["agentRun"]["id"], review.revision(p)])


def on_creation(store, p, actor):
    """Optional, private follow-up before the authorized project is committed."""
    from .conversation import _read, eligible

    if not eligible(p):
        return None
    with store.connection() as db:
        thread = _read(db, p, actor)
    try:
        return inspect(store, p, actor, thread)
    except (ValueError, OSError, RuntimeError):
        thread["observationError"] = "自主调查中断。工作稿已保留，可重试调查。"
        return thread


def inspect(store, p, actor, thread):
    """Investigate only files bound to this run, with the current user's explicit consent."""
    require(providers.available(p), "此项目当前未获模型授权")
    require(p["agentReview"]["basis"] == review.revision(p), "稿件已变更，请先重新检查当前成品")
    current = basis(p)
    require(thread.get("observation", {}).get("basis") != current, "当前稿已有调查，请先查看")
    spec = agent_host._pinned(store, p)
    docs = [p["docs"][ref] for ref in p["bindingProfile"]["inputs"].values()]
    require(docs and all(d["role"] == "input" for d in docs), "仅可读取当前项目输入")
    files = [store.attachment(p["id"], d) for d in docs]
    require(fingerprint(definition.Files(files, spec["guards"]).docs) == p["agentRun"]["inputDigest"],
            "项目原始输入已变化，请重新出稿")
    # Separate users, releases, working copies and receipts even when their inputs coincide.
    folder = store.root / "investigations" / fingerprint([actor.name, p["id"], current])
    with exclusive(("discovery", str(folder))):
        session = inputs_only(folder, spec["goal"], files, guards=[*spec["guards"], *p.get("reservedInputs", ())],
                              selected=p.get("deliveryPlan", {}).get("inputSelection"))
        report = discovery.investigate(
            session, spec, model.resolve(p), run_id=p["agentRun"]["id"],
            scope=p["agentRun"]["scope"], request=p.get("deliveryPlan", {}).get("instruction", ""),
            checks=[{"name": "当前交付检查", "detail": p["agentReview"]["counts"]},
                    {"name": "成稿状态", "detail": {"incomplete": p["agentRun"]["incomplete"]}}],
        )
    thread["observation"] = {"basis": current, "time": now(), "rev": p["rev"], "report": report}
    thread.pop("observationError", None)
    return thread


def visible(p, thread):
    item = thread.get("observation")
    if not item:
        return None
    report = item["report"]
    require(report["digest"] == fingerprint({k: v for k, v in report.items() if k != "digest"}),
            "调查记录校验不一致")
    return {"current": item["basis"] == basis(p), "rev": item["rev"], "time": item["time"],
            **{k: report[k] for k in ("findings", "summary", "digest", "steps", "evidence", "run")}}


def decisions(db, p, actor, link):
    """Never accept client-supplied decision ids or copy a private report to the team."""
    from .conversation import _read

    item = visible(p, _read(db, p, actor))
    require(isinstance(link, dict) and item and item["current"] and link.get("digest") == item["digest"]
            and type(link.get("index")) is int and 0 <= link["index"] < len(item["findings"]),
            "调查或工作稿已变化，请重新查看")
    return item["findings"][link["index"]]["decisions"]
