"""Review a trial or a sealed delivery without changing its facts, grade or Agent definition."""

from __future__ import annotations

import json

from ..ontology import require
from ..sources import fingerprint
from ..workspace import knowledge


def _required(item):
    return bool(item.get("scopeReceipt") or item.get("agentRun", {}).get("wikiReview"))


def _load(store, s, item):
    """Reuse the unmodified trial scene or sealed submission, both frozen before grading."""
    if item.get("scopeReceipt"):
        sealed = json.loads(store.blob(s["id"], item["scopeReceipt"]))
        scene, run, review = sealed["project"], sealed["run"], sealed["review"]
    else:
        require(item.get("originalScene"), "旧稿未保留可供核对的原稿，请重新试做")
        scene = json.loads(store.blob(s["id"], item["originalScene"]))
        run, review = item["agentRun"], item["agentReview"]
    require(run["wiki"] == s.get("wiki") and run["sceneDigest"] == fingerprint(scene)
            and run["basis"] == review["basis"], "知识版本或原稿已变化，请重新核对")
    # Only expose adopted sources. Do not reopen unrelated exploratory searches.
    run = {**run, "steps": [{"wiki": r} for r in run["wikiEvidence"] if not r.get("reused")]}
    return {"id": scene["id"], "demo": s["lab"], "records": scene["records"],
            "agentRun": run, "agentReview": review, "selection": {"team": s["team"], "wiki": run["wiki"]}}


def view(store, s, item, actor, decisions=None):
    if not _required(item):
        return {}
    data = _load(store, s, item)
    if decisions:
        data["finalization"] = {"run": data["agentRun"]["id"], "basis": data["agentReview"]["basis"],
                                "wikiDecisions": decisions}
    return {"wikiTrace": knowledge.trace(store, actor, data)}


def confirm(store, db, s, item, actor, answers):
    if not _required(item):
        require(not answers, "当前稿件没有可确认的适用范围")
        return []
    data = _load(store, s, item)
    return knowledge.check_run(store, db, actor, s["team"], s["lab"], data["agentRun"],
                               final=data, answers=answers)


def _answers(decisions):
    return [{k: d[k] for k in ("id", "choice", "why")} for d in decisions]


def assess(store, s, actor, body, current, frozen, report):
    """A first report may be inspected but never pass on the strength of an unchecked miss."""
    answers = body.get("wikiDecisions")
    if not frozen:
        require(not answers, "当前独立稿没有待确认的适用范围")
        return 0
    if answers or body.get("validation"):
        require(current and body.get("validation") == current["id"]
                and current.get("scopeReceipt") == frozen["scopeReceipt"], "请在当前独立验收稿上核对适用范围")
        if answers is None and current["by"] == actor.name:
            previous = json.loads(store.blob(s["id"], current["report"]))
            answers = _answers(previous.get("wikiDecisions", []))
    if not answers:
        report["delivery"]["state"] = "blocked"
        report["delivery"]["blockers"].append("请在独立验收稿上确认知识条款的适用范围")
        return 1
    with store.connection() as db:
        report["wikiDecisions"] = confirm(store, db, s, frozen, actor, answers)
    return 0


def recheck(store, db, s, actor, *, assessment=None):
    """Reopen evidence under the write lock, including before signing or releasing."""
    if assessment is None:
        trial = s["attempts"][-1] if s["attempts"] else {}
        if _required(trial):
            confirm(store, db, s, trial, actor, _answers(s.get("proof", {}).get("wikiDecisions", [])))
        assessment = s.get("validation")
    if assessment and assessment.get("scopeReceipt"):
        report = json.loads(store.blob(s["id"], assessment["report"]))
        if assessment["passed"] or report.get("wikiDecisions"):
            confirm(store, db, s, assessment, actor, _answers(report.get("wikiDecisions", [])))
