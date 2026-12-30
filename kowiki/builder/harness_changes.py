"""Review private conversation proposals through the same business cards as manual edits."""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent.authoring import refinement
from ..agent.reading import action_text, prose
from ..ontology import require
from ..sources import fingerprint
from ..workspace import agent_host
from ..workspace.store import encode, now, short, uid
from . import definitions, runs, workflow


def collect(s, thread, *, has_artifact):
    """Model output is always a private suggestion. Never infer consent from a chat turn."""
    result = refinement.propose(
        s["contract"]["deliver"],
        s["items"],
        thread["messages"],
        ignored=thread["dismissed"],
        has_artifact=has_artifact,
    )
    suggestions = []
    for change in result["changes"]:
        if any(row["body"] == change["body"] for row in s["items"].values()):
            continue
        if any(row["body"] == change["body"] for row in thread["dismissed"]):
            continue
        suggestions.append({**change, "id": uid("suggestion")})
    thread.update(
        suggestions=suggestions,
        summary=result["reply"],
        lastReceipt=result["receipt"],
        problem="",
    )


def summarize(s, thread, *, has_artifact):
    try:
        collect(s, thread, has_artifact=has_artifact)
    except ValueError as exc:
        thread.update(
            problem="整理建议失败，已保留本次记录。" + str(exc)[:160],
            suggestions=[],
            summary="",
        )


def dismiss(thread, key):
    row = next((r for r in thread["suggestions"] if r["id"] == key), None)
    require(row, "建议已变化，请刷新")
    thread["dismissed"].append(row)
    thread["suggestions"].remove(row)


def _selected(thread, body):
    selected = body.get("selected")
    require(
        body.get("confirmed") is True
        and isinstance(selected, list)
        and 0 < len(selected) <= 8,
        "请选择并明确确认要提交的修改",
    )
    require(not thread.get("problem"), "请先重新整理当前对话")
    available = {x["id"]: x for x in thread["suggestions"]}
    for pick in selected:
        require(
            type(pick) is dict
            and set(pick) == {"id", "body"}
            and type(pick["id"]) is str,
            "请逐项核对修改文字",
        )
        row = available.pop(pick["id"], None)
        require(row, "此建议不存在、已处理或重复")
        yield row, refinement.language(pick["body"])


def merge(store, s, thread, body, actor):
    """Only consume stored targets and citations. A reviewer may edit the actual business text."""
    results = []
    for row, text in _selected(thread, body):
        key = row["target"]
        old = s["items"].get(key)
        require(
            not key
            or old
            and old["body"] == row["before"]
            and old["kind"] == row["kind"],
            "原说明已变化，请重新整理",
        )
        require(
            not any(c["body"] == text for c in s["items"].values()),
            "请勿合入重复的业务说明",
        )
        params = {
            "op": "change",
            "kind": row["kind"],
            "key": key,
            "title": row["title"],
            "body": text,
            "why": "专家确认的使用反馈"
            if thread.get("sourceVersion")
            else "开发试用中确认的可复用反馈",
        }
        if row.get("shape"):
            require(not old and row["kind"] == "decision" and thread.get("dora", {}).get("agenda", {}).get("investigation")
                    and thread["dora"]["confirmed"], "请先确认自主调查中的新判断")
            params["properties"] = row["shape"]["results"]
        if old and old["kind"] in ("decision", "action"):
            params["editAs"] = "wording"
        if thread.get("learning"):
            params["why"] = "专家确认新增知识的适用范围和引用依据"
        if thread.get("dora"):
            # The model's rationale can quote a private message. Only the
            # reviewed note and selected wording are shared with the team.
            params["why"] = "已复核本次访谈纪要和选中的说明"
            params["issue"] = thread["dora"].get("issue", "")
        if old and old["kind"] == "question":
            params["target"] = old.get("target", "")
        workflow._propose(s, params, actor)
        change = next(reversed(s["changes"].values()))
        if thread.get("learning"):
            change["learning"] = {**thread["learning"], "suggestion": row["id"]}
        elif thread.get("sourceVersion"):
            change["conversation"] = {
                "source": "shared",
                "id": row["id"],
                "version": thread["sourceVersion"],
            }
        else:
            change["conversation"] = {
                "source": "private",
                "id": thread["id"],
                "revision": thread["serial"],
                "base": thread["base"],
                "turns": row["evidence"],
                "suggestion": row["id"],
                "receipt": thread["lastReceipt"]["output_sha256"],
            }
            if thread.get("dora"):
                change["conversation"].update(
                    source="interview", focus=thread["dora"]["focus"],
                    confirmed=thread["dora"]["recorded"], simulated=thread["dora"]["simulated"],
                )
        workflow._review(
            s,
            {"key": change["id"], "why": "专家已逐项核对修改文字", "outcome": "merge"},
            actor,
        )
        if thread.get("dora", {}).get("investigation"):
            change["conversation"].update(investigation=thread["dora"]["investigation"],
                                          audit=thread["dora"]["audit"], findingIndex=thread["dora"]["findingIndex"])
        if row.get("shape"):
            _connect_decision(s, actor, row["shape"], change)
        results.append({**row, "target": change["item"], "applied": text, "change": change["id"]})
    # Confirm the published execution path can consume these cards, not just the web preview.
    if s.get("runtime") or not thread.get("learning"):
        agent_host._package_for(store, runs.snapshot(s))
    else:
        definitions.assemble(store, s, s["id"], s["name"])
    thread.update(merged=results, mergedAt=s["rev"] + 1, suggestions=[])
    for key in ("ack", "proof", "witness"):
        s.pop(key, None)
    return ("从访谈合入草稿 · " if thread.get("dora") else "从试用对话合入草稿 · ") + str(len(results)) + " 项"


def _connect_decision(s, actor, shape, proposal):
    """Links are generated only from reviewed server-side targets in this atomic merge."""
    for direction, role, verb in (("inputs", "input", "读取"), ("outputs", "output", "影响")):
        for obj in shape[direction]:
            require(any(r["key"] == obj["key"] and r["kind"] == "object" and r["title"] == obj["title"]
                        for r in s["items"].values()), "关联对象已改变，请重新核对")
            workflow._propose(s, {"op": "change", "kind": "relation", "title": proposal["after"]["title"][:44] + " · " + verb + obj["title"][:44],
                                  "body": "", "role": role, "start": proposal["after"]["key"],
                                  "target": obj["key"], "why": proposal["why"]}, actor)
            link = next(reversed(s["changes"].values()))
            link["conversation"] = deepcopy(proposal["conversation"])
            workflow._review(s, {"key": link["id"], "why": "已逐项确认读取与影响的对象", "outcome": "merge"}, actor)


def preserve(s, prepared, actor):
    """Distillation replaces learned cards. Reapply unchanged targets, surface conflicts for review."""
    if "items" not in prepared:
        return
    history = {}
    for change in s["changes"].values():
        if change.get("status") == "merge" and any(
                change.get(k) for k in ("conversation", "learning", "wordingOnly", "proposedTerms", "fromProposal")):
            history.setdefault(change["item"], []).append(change)
    after = prepared["items"]
    for key, chain in history.items():
        prior = chain[-1]
        if s["items"].get(key) != prior["after"]:
            continue
        desired = prior["after"]
        incoming = after.get(key)
        if incoming == chain[0]["before"] or any(incoming == c["after"] for c in chain):
            from . import wiki

            if wiki.restore_terms(s, after, chain):
                after[key] = deepcopy(desired)
                continue
        # The new candidate changed or removed the target. Never attach an old instruction
        # to a different action. Retain it as a pending suggestion, which blocks confirmation.
        terms_only = all("proposedTerms" in change for change in chain)
        reason = "新候选与已确认的说明存在差异，请复核后再采用。"
        if (
            incoming
            and incoming["kind"] == desired["kind"]
            and incoming.get("target") == desired.get("target")
        ):
            if terms_only:
                # Changing search terms gave no permission to restore an older method.
                proposed = deepcopy(incoming)
                reason = "判断逻辑或知识需求已变化，请按新判断复核必查词。"
            else:
                proposed = {**incoming, "body": desired["body"], "title": desired["title"]}
        else:
            incoming = None
            proposed = definitions.proposed(
                s,
                {
                    "kind": "guidance",
                    "title": short(("待核 · " + desired["title"])[:96], 100),
                    "body": desired["body"],
                },
            )
        ident = uid("change")
        s["changes"][ident] = workflow._record(
            actor,
            id=ident,
            status="pending",
            item=proposed["id"],
            before=incoming,
            after=proposed,
            why=reason,
            interview=None,
            hint="",
            issue="",
            rebasedFrom=prior["id"],
            wordingOnly=bool(incoming and (prior.get("wordingOnly") or terms_only)),
        )


def share(db, edition, thread, body):
    """The only information a user can send across the project boundary is reviewed wording."""
    require(
        body.get("share") is True
        and (edition.get("ontologyLock") or edition.get("previewRev")),
        "请确认分享范围和发布版本",
    )
    submitted, handled = [], set()
    for row, text in _selected(thread, body):
        target = row["target"]
        item = edition["items"].get(target)
        require(
            not target
            or item
            and item["kind"] == row["kind"]
            and item["body"] == row["before"],
            "建议与项目所用版本不一致",
        )
        require(text != row["before"], "请核对修改前后的差异")
        ident = uid("shared")
        data = {
            "target": target,
            "kind": row["kind"],
            "title": row["title"],
            "body": text,
        }
        db.execute(
            "INSERT INTO build_suggestions VALUES(?,?,?,?,?,?,?,'pending',NULL)",
            (
                ident,
                edition["id"],
                edition["team"],
                edition["lab"],
                "试用 r" + str(edition["previewRev"])
                if edition.get("previewRev")
                else "发布版 v" + edition["version"],
                now(),
                encode({**data, "basis": fingerprint(item) if item else ""}),
            ),
        )
        handled.add(row["id"])
        submitted.append({**data, "id": ident})
    thread.setdefault("shared", []).extend(submitted)
    thread["dismissed"].extend(r for r in thread["suggestions"] if r["id"] in handled)
    thread["suggestions"] = [r for r in thread["suggestions"] if r["id"] not in handled]
    thread["summary"] = "选中项已提交给开发团队，当前项目和已发布版本保持不变。"


def statuses(db, thread):
    result = []
    for row in thread.get("shared", []):
        state = db.execute(
            "SELECT status FROM build_suggestions WHERE id=?", (row["id"],)
        ).fetchone()
        if state:
            result.append({**row, "status": state["status"]})
    return result


def inbox(db, s):
    result = []
    for row in db.execute(
        """SELECT id,version,submitted,data FROM build_suggestions
        WHERE agent=? AND team=? AND lab=? AND status='pending' ORDER BY submitted DESC LIMIT 100""",
        (s["id"], s["team"], s["lab"]),
    ):
        data = json.loads(row["data"])
        target = s["items"].get(data["target"])
        basis = data.pop("basis", None)
        compatible = not data["target"] or (
            target and target["kind"] == data["kind"] and fingerprint(target) == basis
        )
        result.append(
            {
                **data,
                "id": row["id"],
                "version": row["version"],
                "time": row["submitted"],
                "before": target["body"] if target else "",
                "displayBefore": (
                    action_text(target)["description"] if target and target["kind"] == "action"
                    else prose(target["body"]) if target else ""
                ),
                "canMerge": bool(
                    compatible
                    and s.get("runtime")
                    and s["status"] == "draft"
                    and not any(
                        c["item"] == data["target"] and c["status"] == "pending"
                        for c in s["changes"].values()
                    )
                ),
            }
        )
    return result


def decide(store, db, s, b, actor):
    actor.check("developer")
    row = next((r for r in inbox(db, s) if r["id"] == b.get("key")), None)
    require(
        row and b.get("confirmed") is True and s["status"] == "draft",
        "请选择尚待处理的建议与可编辑草稿",
    )
    status = b.get("outcome")
    require(status in ("merge", "dismiss"), "请明确确认评审结果")
    if status == "merge":
        require(row["canMerge"], "原定义已变更，请复核冲突")
        thread = {"sourceVersion": row["version"], "suggestions": [row]}
        merge(
            store,
            s,
            thread,
            {"confirmed": True, "selected": [{"id": row["id"], "body": b.get("body")}]},
            actor,
        )
    db.execute(
        "UPDATE build_suggestions SET status=?,resolved=? WHERE id=? AND status='pending'",
        (status, now(), row["id"]),
    )
    return (
        ("确认合入" if status == "merge" else "不采纳")
        + " · 使用反馈 · "
        + row["title"]
    )
