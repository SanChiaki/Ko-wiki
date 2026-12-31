"""What still waits for a person, across the drafts they can open.

Every missing release item appears here, because the list is read from the release checks themselves.
Work that those checks do not cover comes from SOURCES. Nothing is stored: an item disappears once
its cause is settled. Each item names a page action, never a result or a held-out answer.
"""

from __future__ import annotations

from ..workspace import knowledge as libraries
from ..workspace import ontologies
from . import case_offers, feedback, gates, harness_changes, recheck
from . import repository as repo

RECHECK = {
    "trial": ("改动后还没有重跑", "recheck"),
    "sign": ("重跑结果有变化，等你核对", "recheckSign"),
    "validate": ("独立验收还没有按这一版重跑", "recheckExam"),
    "images": ("独立验收还缺成品页图", "validate"),
    "signoff": ("独立验收等你逐页核对并签认", "signSheet"),
}
# The rerun settles these together, so one item carries them.
JOINED = {"k-confirm", "verify", "proof", "validate", "signSheet", "attest"}


def todo(title, act, arg="", *, step=None, detail="", count=1, own=False):
    """`own` marks what only this person can settle, even in a draft they never edited."""
    return {"title": title, "act": act, "arg": arg, "step": step, "detail": detail, "count": count, "own": own}


def _feedback(db, s, actor):
    rows = feedback.inbox(db, s)
    if rows:
        yield todo(f"{len(rows)} 条项目反馈等待处理", "runtime", detail=rows[0]["message"], count=len(rows))


def _suggestions(db, s, actor):
    rows = harness_changes.inbox(db, s)
    if rows:
        yield todo(f"{len(rows)} 条修改建议等待处理", "runtime", count=len(rows))


def _cases(db, s, actor):
    rows = case_offers.inbox(db, s)
    if rows:
        yield todo(f"{len(rows)} 份项目案例等待接收", "runtime", detail=rows[0]["project"]["name"], count=len(rows))


def _knowledge(db, s, actor):
    if not s.get("wiki"):
        return
    change = libraries.changes(db, s["wiki"])
    if change["mustReview"]:
        yield todo(f"知识 K{change['latest']} 已发布，旧规范须复核后才能继续使用", "library", "wiki")
    elif change["latest"]:
        yield todo(f"知识 K{change['latest']} 已发布，请决定是否换用", "library", "wiki")


def _ontology(db, s, actor):
    """A newer shared ontology changes nothing by itself. The developer of each Agent decides."""
    ref = s.get("ontologyRef")
    newest = ontologies.latest(db, ref) if ref else None
    if newest and s["status"] == "draft":
        yield todo(f"共用本体“{ref['name']}”已有 {newest}，请决定是否换用", "library", "ontology")
    elif newest and s["status"] == "published":
        yield todo(f"共用本体“{ref['name']}”已有 {newest}，另开新版后可以换用", "step", 5)


def _interviews(db, s, actor):
    if s["status"] != "draft":
        return
    row = db.execute("""SELECT count(*) n, max(id) id FROM build_interview_threads
                        WHERE agent=? AND lab=? AND owner=? AND version='' AND state='open'""",
                     (s["id"], s["lab"], actor.name)).fetchone()
    if row["n"]:
        yield todo(f"{row['n']} 次访谈还没有确认纪要", "workPane", "gaps", count=row["n"], own=True)


def _talks(db, s, actor):
    from . import embedded

    for key, title, detail in embedded.waiting(db, s, actor):
        yield todo(title, "talkOpen", key, detail=detail, own=True)


def _assessments(db, s, actor):
    if s["status"] != "draft" or not s.get("decisionReports"):
        return
    from .decision_loop import public

    rows = public(s)
    if rows["assessmentQuestions"]:
        yield todo(f"评测后有 {len(rows['assessmentQuestions'])} 个问题等你回答", "workPane", "gaps",
                   detail=rows["assessmentQuestions"][0]["question"], count=len(rows["assessmentQuestions"]))
    drafts = [r for r in rows["decisionReports"] if r.get("proposal", {}).get("status") == "pending"]
    if drafts:
        yield todo(f"{len(drafts)} 份判断修订等待复核", "step", 4, detail=drafts[-1]["name"], count=len(drafts))


def _evolution(db, s, actor):
    if s["status"] != "draft" or s.get("mode") != "grow" or not s.get("learned"):
        return
    from . import evolution

    rows = [p for p in evolution.public(s)["proposals"] if p["status"] == "pending"]
    if rows:
        yield todo(f"{len(rows)} 组本体演进提案待复核", "library", "evolution", count=len(rows))


def _assigned(db, s, actor):
    for key in gates.statuses(s)["openTasks"]:
        task = s["tasks"][key]
        if task["name"] == actor.name and key not in gates.TASK_KEYS:
            yield todo("分配给你的工作", "task-go", key, detail=task["why"] or task["by"] + " 分配")


# Other capabilities add a function here. Yield nothing once the work is settled.
SOURCES = [_feedback, _suggestions, _cases, _knowledge, _ontology, _interviews, _talks, _assessments, _evolution, _assigned]


def _release(db, s, actor):
    """Split the release checks into what can be done now and what has to wait for it."""
    progress = gates.statuses(s)
    view = recheck.view(db, s, actor)
    now, later = [], []
    joined = RECHECK.get(view["next"]) if view and not view["blocked"] else None
    owners = [s.get("tasks", {}).get(row["key"], {}).get("name") for row in progress["steps"]]

    def assigned(item, owner):
        return {**item, "owner": owner} if owner and owner != actor.name else item

    if joined:
        now.append(assigned(todo(*joined), owners[progress["step"]]))
    for n, row in enumerate(progress["steps"]):
        for text in row["missing"]:
            act, arg = getattr(text, "act", "step"), getattr(text, "arg", "")
            # One action settles these, but a part that someone else was given stays theirs.
            if joined and (act in JOINED or arg in JOINED) and owners[n] in (None, owners[progress["step"]]):
                now[0]["detail"] += ("；" if now[0]["detail"] else "") + text
                continue
            item = assigned(todo(text, act, n if act == "step" else arg, step=n), owners[n])
            (now if n == progress["step"] else later).append(item)
    return progress["label"], now, later


def _draft(db, s, actor):
    extra = [item for source in SOURCES for item in source(db, s, actor)]
    label, now, later = ("已发布", [], []) if s["status"] == "published" else _release(db, s, actor)
    return {
        "id": s["id"], "name": s["name"], "version": s["version"], "rev": s["rev"], "label": label,
        "mine": actor.name in s.get("participants", []) or any(i["own"] for i in extra)
        or any(t["name"] == actor.name for t in s.get("tasks", {}).values()),
        "now": now + extra, "later": later,
    }


def _shared(db, actor, lab):
    """Suggestions wait for the maintainer of a shared ontology, not for a draft."""
    for row in ontologies.read(db, {"op": "ontologyList"}, actor, lab)["ontologies"]:
        if row["requests"]:
            mine = row["owner"] == actor.name
            item = todo(f"{row['requests']} 条修改建议等待处理", "ontology", row["book"], count=row["requests"])
            yield {"id": row["book"], "book": True, "name": row["name"], "version": row["version"], "label": "共用本体",
                   "mine": mine, "now": [item if mine else {**item, "owner": row["owner"]}], "later": []}


def listing(db, actor, lab):
    """Developers settle drafts. Projects are listed by the page from its own authorized list."""
    if actor.role != "developer":
        return {"drafts": []}
    rows = []
    for record in repo.directory(db, actor, lab)["agents"]:
        if record["learning"]:
            continue
        rows.append(_draft(db, repo.load(db, record["id"], actor, lab), actor))
    return {"drafts": [*_shared(db, actor, lab), *(r for r in rows if r["now"] or r["later"])]}
