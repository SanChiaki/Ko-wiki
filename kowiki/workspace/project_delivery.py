"""Confirm a project revision without changing a release or contributing any learning material."""

from __future__ import annotations

from ..agent import review
from ..ontology import require
from . import catalogs, knowledge
from .store import now


def formal(s):
    pin, plan = s["selection"], s.get("deliveryPlan") or {}
    return bool(s.get("agentRun") and pin.get("releaseHash") and not s["demo"] and not pin.get("trialRev")
                and not plan.get("binding") and not plan.get("worksheet") and "pptx" in plan.get("formats", ()))


def _reason(s):
    if not formal(s):
        return "仅正式项目的方案演示稿可在此定稿"
    basis = review.revision(s)
    if (s.get("finalization") or {}).get("basis") == basis:
        return "这份稿件已定稿"
    report = s["agentReview"]
    if report["basis"] != basis:
        return "稿件已修改，请先重新检查"
    if report["pending"] or (s["agentRun"]["incomplete"] and not s["agentRun"].get("wikiReview")):
        return "本稿仍有待核项，请补证并确认改稿后再定稿"
    if report["counts"]["error"]:
        return "请先解决成品检查中的错误"
    return ""


def status(s):
    if not formal(s):
        return None
    final = s.get("finalization")
    return {
        "disabled": _reason(s),
        "current": bool(final and final["basis"] == review.revision(s)),
        "final": {k: final[k] for k in ("rev", "actor", "time")} if final else None,
        "supplements": s.get("supplements", []),
    }


def prepare(store, s, actor, body):
    from . import agent_host, deck

    require(body.get("checked") is True, "请确认本次定稿内容")
    reason = _reason(s)
    require(not reason, reason)
    raw = deck.powerpoint(s)
    checked = agent_host.check(store, s, pptx=raw)
    require(checked["basis"] == review.revision(s) and not checked["counts"]["error"]
            and not checked["pending"], "成品或依据仍需复核")
    asset = store.put(s["id"], raw)
    require(checked["artifacts"]["pptx"]["sha256"] == asset, "文件与核对结果不一致")
    return {"basis": checked["basis"], "actor": actor.name, "rev": s["rev"],
            "answers": body.get("wikiDecisions", []),
            "asset": asset, "run": s["agentRun"]["id"]}


def confirm(store, db, s, actor, frozen):
    require(frozen["rev"] == s["rev"] - 1 and frozen["basis"] == review.revision(s)
            and frozen["run"] == s["agentRun"]["id"] and frozen["actor"] == actor.name,
            "工作稿已变化，请重新核对")
    catalogs.resume(db, actor, s)
    decisions = knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], s["agentRun"],
                                    final=s, answers=frozen.pop("answers"))
    if decisions:
        from ..agent import wiki_review

        frozen.update(wikiDecisions=decisions, scopeBasis=wiki_review.scope_basis(s))
    s["finalization"] = {**frozen, "time": now()}
    return f"定稿 · 保存 r{frozen['rev']} 的演示文稿"


def download(store, s):
    final = s.get("finalization")
    require(formal(s) and final, "尚未确认定稿")
    return f"{s['id']}-r{final['rev']}-final.pptx", store.blob(s["id"], final["asset"])
