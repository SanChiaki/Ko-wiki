"""Confirm a project revision without changing a release or contributing any learning material."""

from __future__ import annotations

from ..agent import review
from ..ontology import require
from ..registry import digest
from . import catalogs, knowledge, office_return
from .store import now


def formal(s):
    pin, plan = s["selection"], s.get("deliveryPlan") or {}
    return bool(s.get("agentRun") and pin.get("releaseHash") and not s["demo"] and not pin.get("trialRev")
                and not plan.get("binding") and not plan.get("worksheet") and "pptx" in plan.get("formats", ()))


def _reason(s, *, returned=False):
    if not formal(s):
        return "仅正式项目的方案演示稿可在此定稿"
    basis = review.revision(s)
    final = s.get("finalization") or {}
    # Going back from an edited file to the draft itself is a new confirmation.
    if not returned and final.get("basis") == basis and "office" not in final:
        return "这份稿件已定稿"
    report = s["agentReview"]
    if report["basis"] != basis:
        return "稿件已修改，请先重新检查"
    if report["pending"] or (s["agentRun"]["incomplete"] and not s["agentRun"].get("wikiReview")):
        return "本稿仍有待核项，请补证并确认改稿后再定稿"
    if report["counts"]["error"]:
        return "请先解决成品检查中的错误"
    return ""


def status(store, s):
    if not formal(s):
        return None
    final = s.get("finalization")
    reason = _reason(s)
    return {
        "disabled": reason,
        "conflicts": [] if reason else office_return.drafted(store, s),
        "returned": office_return.view(store, s, _reason(s, returned=True)),
        "current": bool(final and final["basis"] == review.revision(s)),
        "final": {**{k: final[k] for k in ("rev", "actor", "time")}, "office": (final.get("office") or {}).get("name"),
                   "figures": final.get("figures", [])} if final else None,
        "supplements": s.get("supplements", []),
    }


def prepare(store, s, actor, body):
    from . import agent_host, deck

    require(body.get("checked") is True, "请确认本次定稿内容")
    office = body.get("returned")
    reason = _reason(s, returned=bool(office))
    require(not reason, reason)
    raw = deck.powerpoint(s)
    checked = agent_host.check(store, s, pptx=raw)
    require(checked["basis"] == review.revision(s) and not checked["counts"]["error"]
            and not checked["pending"], "成品或依据仍需复核")
    asset = store.put(s["id"], raw)
    require(checked["artifacts"]["pptx"]["sha256"] == asset, "文件与核对结果不一致")
    answers = body.get("figures", [])
    if office:
        # The draft above still has to pass. The returned bytes become the deliverable.
        raw, settled, source = office_return.select(store, s, office, answers)
        require((s.get("finalization") or {}).get("asset") != digest(raw), "这份传回稿已定稿")
        asset, extra = digest(raw), {"office": source}
    else:
        settled, extra = office_return.settle(office_return.drafted(store, s), answers), {}
    if settled:
        extra["figures"] = settled
    decisions, final = body.get("wikiDecisions", []), s.get("finalization") or {}
    if not decisions and (final.get("basis"), final.get("run")) == (checked["basis"], s["agentRun"]["id"]):
        # The same content only changes files. Its settled scope is shown again and rechecked on saving.
        decisions = [{k: d[k] for k in ("id", "choice", "why")} for d in final.get("wikiDecisions") or []]
    return {"basis": checked["basis"], "actor": actor.name, "rev": s["rev"],
            "answers": decisions,
            "asset": asset, "run": s["agentRun"]["id"], **extra}


def confirm(store, db, s, actor, frozen):
    require(frozen["rev"] == s["rev"] - 1 and frozen["basis"] == review.revision(s)
            and frozen["run"] == s["agentRun"]["id"] and frozen["actor"] == actor.name,
            "工作稿已变化，请重新核对")
    require("office" not in frozen or (s.get("officeReturn") or {}).get("id") == frozen["office"]["id"],
            "传回稿已被替换，请刷新后重新核对")
    catalogs.resume(db, actor, s)
    decisions = knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], s["agentRun"],
                                    final=s, answers=frozen.pop("answers"))
    if decisions:
        from ..agent import wiki_review

        frozen.update(wikiDecisions=decisions, scopeBasis=wiki_review.scope_basis(s))
    s["finalization"] = {**frozen, "time": now()}
    if "office" in frozen:
        return f"定稿 · 保存传回的 {frozen['office']['name']}"
    return f"定稿 · 保存 r{frozen['rev']} 的演示文稿"


def download(store, s):
    final = s.get("finalization")
    require(formal(s) and final, "尚未确认定稿")
    return f"{s['id']}-r{final['rev']}-final.pptx", store.blob(s["id"], final["asset"])
