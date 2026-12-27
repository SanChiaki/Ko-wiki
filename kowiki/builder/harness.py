"""Private development and released-agent conversations, independent of any graphical host.

The thread stores a frozen run, not a project grant or a release. A team sees only
explicitly shared wording. Real projects reuse the same run and refinement routines.
"""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent import definition, review
from ..agent.provenance import tag
from ..ontology import require
from ..sources import fingerprint
from ..workspace import agent_host, model, providers
from ..workspace.store import Conflict, Forbidden, encode, now, short, uid
from . import (
    bridge,
    gates,
    harness_changes,
    interview_chat,
    live_study,
    materials,
    preview_access,
    runs,
)
from . import repository as repo


def available(s, *, released=False):
    if s.get("runtime") != definition.FORMAT or s.get("mode") != "grow":
        return False
    if s.get("checkpoint"):
        return bool(s["currentTrial"] and bridge.enabled(s))
    if s.get("previewRev"):
        return True  # resolve() has rechecked the named grant, version, role and current team.
    if released:
        return not s.get("lab") and providers.release_allowed(
            s["team"], s["id"], s["version"]
        )
    return bool(s.get("connector") and s.get("status") == "draft" and bridge.enabled(s))


def _scope(store, db, body, actor, lab):
    version = body.get("version") or ""
    require(type(version) is str, "请选择 Agent 版本")
    if version.startswith("checkpoint-"):
        return live_study.resolve(store, db, body, actor, lab)
    if version.startswith("preview-"):
        return preview_access.resolve(store, db, body, actor, lab)
    if version:
        actor.check(*repo.ROLES)
        s = repo.edition(db, actor, lab, body["id"], version)
        require(
            s.get("ontologyLock") and s.get("runtime") == definition.FORMAT and not lab,
            "请选择正式发布的独立 Agent",
        )
        return s, version, s
    s = repo.load(db, body["id"], actor, lab)
    require(s.get("runtime") == definition.FORMAT, "此版本不支持独立对话")
    snapshot = runs.snapshot(s) if s.get("connector") else None
    return s, "", snapshot


def _latest(db, s, version, actor, key):
    return db.execute(
        """SELECT * FROM build_conversations WHERE agent=? AND lab=? AND owner=? AND version=? AND id=?
           ORDER BY serial DESC LIMIT 1""",
        (s["id"], s["lab"], actor.name, version, key),
    ).fetchone()


def _load(store, db, s, version, actor, key):
    r = _latest(db, s, version, actor, key)
    if not r:
        raise Forbidden("找不到你的这次对话")
    thread = json.loads(store.blob(r["id"], r["asset"]))
    require(
        all(
            thread[k] == r[k]
            for k in ("id", "agent", "lab", "owner", "version", "serial", "base")
        ),
        "对话快照不一致",
    )
    return thread


def _save(store, db, t):
    t["serial"] += 1
    if t.get("dora"):
        interview_chat.index(db, t)
    elif t.get("project") and not t["version"]:
        # A navigation index only. Every read still goes through the scoped
        # conversation query, never through a project grant or a shared draft.
        db.execute(
            "INSERT OR IGNORE INTO build_conversation_outputs VALUES(?,?)",
            (t["id"], (t.get("trialOf") or {}).get("id")),
        )
    asset = store.put(t["id"], encode(t).encode())
    db.execute(
        "INSERT INTO build_conversations VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            t["id"],
            t["agent"],
            t["lab"],
            t["owner"],
            t["version"],
            t["serial"],
            now(),
            t["name"],
            t["base"],
            asset,
        ),
    )


def _listing(db, s, version, actor):
    return [
        dict(r)
        for r in db.execute(
            """SELECT id,name,base,updated,max(serial) serial,
                      o.thread IS NOT NULL AS hasOutput, o.interview AS trialOf
                 FROM build_conversations c
                 LEFT JOIN build_conversation_outputs o ON o.thread=c.id
        WHERE agent=? AND lab=? AND owner=? AND version=? GROUP BY id
        ORDER BY updated DESC, c.rowid DESC LIMIT 80""",
            (s["id"], s["lab"], actor.name, version),
        )
    ]


def _trial_source(store, db, s, version, actor, key):
    """The private link is for navigation. Never add the interview to model inputs."""
    require(not version and isinstance(key, str), "请选择本人已合入草稿的访谈")
    source = _load(store, db, s, version, actor, key)
    d = source.get("dora")
    require(d and d["confirmed"] and source["merged"], "请先确认访谈并合入修改")
    current = all(
        s["items"].get(row["target"], {}).get("body") == row["applied"]
        for row in source["merged"]
    )
    return {
        "id": source["id"], "title": d["title"], "focus": d["focus"],
        "mergedAt": source["mergedAt"], "unchanged": current,
    }


def _thread(s, version, snapshot, actor, name):
    return {
        "id": uid("conversation"),
        "owner": actor.name,
        "agent": s["id"],
        "lab": s["lab"],
        "version": version,
        "base": s.get("rev", 0),
        "serial": 0,
        "name": name,
        "basis": fingerprint(snapshot),
        "messages": [],
        "suggestions": [],
        "dismissed": [],
        "merged": [],
        "shared": [],
        "summary": "",
        "problem": "",
    }


def _new_turn(actor, role, text):
    return {
        "id": uid("turn"),
        "role": role,
        "text": text,
        "time": now(),
        "by": actor.name,
    }


def _inputs(store, s, b):
    case = b.get("case")
    data = b.get("inputs", [])
    if case:
        require(not data and "docs" in s, "请选择一种输入来源")
        items = [d for d in materials.pick(s, {"pastIn"}) if d["case"] == case]
        require(items, "请选择同一历史项目的输入资料")
        return runs._inputs(store, s, items)
    return materials.project_inputs(data)


def _files(store, p):
    return [
        store.attachment(p["id"], p["docs"][ref])
        for ref in p["bindingProfile"]["inputs"].values()
    ]


def _generate(store, s, snapshot, t, actor, inputs, request, *, case=None, on_step=None):
    require(inputs, "请先提供本次输入资料")
    # The user may only select historical inputs explicitly. Reject sealed holdout inputs too.
    forbidden = []
    if not t["version"]:
        forbidden = [
            {k: r[k] for k in ("sha", "content", "equivalents") if k in r}
            for r in [*materials.pick(s, {"blind"}), *s.get("retired", [])]
            if r["use"] == "blind"
        ]
    def keep_scene(scene):
        t["sourceCase"] = case
        t["sourceScene"] = store.put(t["id"], encode(scene).encode())

    if request.get("rowStudy"):
        actor.check("developer")
        require(not t["version"] and not case and not request.get("history")
                and s["status"] == "draft" and request.get("format") == ["xlsx"],
                "逐行试算仅限草稿的新输入与独立工作表")
        spec = bridge.row_trial(store, s, request["rowStudy"])
        guards = [*forbidden, *snapshot["inputGuards"]]
        p = agent_host.checkpoint_trial(store, {**snapshot, "checkpointTrial": spec}, inputs, t["name"],
                                        {**request, "reservedInputs": guards}, on_step)
        t["rowStudy"] = bridge.row_offer(s)
    elif s.get("checkpoint"):
        with store.connection() as db:
            live_study.check_inputs(db, s, inputs)
        spec = snapshot["checkpointTrial"]
        p = agent_host.checkpoint_trial(store, snapshot, inputs, t["name"], request, on_step)
    else:
        p = runs.generate(
            store,
            snapshot,
            t["name"],
            inputs,
            actor,
            name=t["name"],
            instructions={**request, "reservedInputs": forbidden},
            on_step=on_step,
            on_scene=keep_scene if case and not t["version"] and not request.get("history") else None,
            keep_files=True,
        )
        if snapshot.get("ontologyLock"):
            p["selection"]["releaseHash"] = fingerprint(snapshot)
        spec = agent_host.bundle(snapshot, p)
    require(
        spec["digest"] == p["selection"]["agentDigest"]
        and spec["status"] == ("released" if snapshot.get("ontologyLock") else "trial"),
        "会话版本不一致",
    )
    t.update(
        project=p,
        fileRev=p["rev"],
        request=request,
        spec=store.put(t["id"], encode(spec).encode()),
    )
    t["messages"].extend(
        [
            _new_turn(actor, "user", request["request"]),
            _new_turn(actor, "assistant", p["agentRun"]["message"]),
        ]
    )


def _chat(store, t, b, actor, *, on_step=None):
    p = t["project"]
    spec = json.loads(store.blob(t["id"], t["spec"]))
    p["messages"] = t["messages"]
    turns = agent_host.converse(
        store,
        p,
        b,
        actor,
        spec,
        allow_trial=not p["selection"].get("releaseHash"),
        keep_files=True,
        on_step=on_step,
    )
    p["messages"] = []
    p["rev"] += 1
    t["messages"].extend(turns)


def _adopt(store, t, b, actor):
    p = t.get("project")
    require(p and b.get("confirmed") is True, "请先预览并确认本稿修改")
    p["messages"] = t["messages"]
    p["rev"] += 1
    agent_host.accept(store, p, b, actor)
    t["fileRev"] = p["rev"]
    p["messages"] = []


def _collect(s, t, *, reply=False):
    if s.get("checkpoint") or t.get("rowStudy"):
        return  # No mutable definition or team suggestions before the full handoff.
    harness_changes.summarize(s, t, has_artifact=bool(t.get("project")))
    if reply and not t["problem"]:
        t["messages"].append(
            {
                "id": uid("turn"),
                "role": "assistant",
                "text": t["summary"],
                "time": now(),
                "by": t["owner"],
            }
        )


def _source_tags(p):
    """Limit the conversation to the input aliases in its own frozen run."""
    return {ref: tag(p["docs"][ref]) for ref in p["bindingProfile"]["inputs"].values()}


def _project_view(store, t):
    p = t["project"]
    view = model.resolve(p)
    result = {k: view[k] for k in ("pages", "trace", "facts")}
    result.update(
        revision=t.get("fileRev", p["rev"]),
        review=review.summary(p["agentReview"]),
        run=p["agentRun"],
        sourceTags=_source_tags(p),
        files=[p["docs"][k]["name"] for k in p["bindingProfile"]["inputs"].values()],
    )
    return result


def _public(store, db, t, s, snapshot, enabled):
    result = {
        k: t[k]
        for k in (
            "id",
            "name",
            "base",
            "serial",
            "suggestions",
            "merged",
            "summary",
            "problem",
        )
    }
    result["shared"] = harness_changes.statuses(db, t)
    result["messages"] = []
    for row in t["messages"]:
        m = {
            k: row[k]
            for k in ("id", "role", "text", "time", "accepted", "page", "run")
            if k in row
        }
        if proposal := row.get("proposal"):
            m["proposal"] = {
                k: proposal[k]
                for k in ("changes", "count", "pages", "review", "replacesEdits")
            }
            m["canAccept"] = bool(
                enabled
                and not t.get("saved")
                and not row.get("accepted")
                and row.get("rev") == t["project"]["rev"]
            )
        result["messages"].append(m)
    if t.get("dora"):
        result["dora"] = interview_chat.public(t)
        for group in ("suggestions", "merged"):
            result[group] = [
                {**row, "before": row.get("displayBefore", row["before"])} for row in result[group]
            ]
        stale = not interview_chat.current(s, t)
    else:
        stale = not s.get("currentTrial", True) or t["basis"] != fingerprint(snapshot)
    if t.get("rowStudy"):
        result["rowStudy"] = t["rowStudy"]
        stale = stale or t["rowStudy"] != bridge.row_offer(s)
    result.update(
        stale=stale,
        canWrite=enabled and not stale and not t["merged"] and not t.get("saved") and not t.get("rowStudy"),
        canRepeat=bool(enabled and t.get("project") and not (t.get("rowStudy") and stale)),
        canSave=bool(
            s.get("ontologyLock")
            and t["version"]
            and t.get("project")
            and not t.get("saved")
        ),
        saved=t.get("saved"),
        repeatFrom=t.get("repeatFrom"),
        mergedAt=t.get("mergedAt"),
    )
    if t.get("project"):
        result["project"] = _project_view(store, t)
        if not t["version"] and enabled and not stale:
            result["recorded"] = t.get("recorded")
            if t.get("sourceScene") and runs.trial_case(s, t):
                result["trialOffer"] = {"case": t["sourceCase"], "request": t["request"]["request"]}
    return result


def _release_context(store, s, t):
    """Same read-only projection as a project. Never load a draft, study, expert identities or held data."""
    from ..agent.decision_review import object_evidence
    from ..agent.reading import reading
    from . import definitions

    draft = t and t.get("project")
    p = draft or definitions.assemble(store, s, s["id"], s["name"])
    graph, agent = model.definition_views(p)
    facts = model.resolve(p) if draft else {"facts": {}, "pages": [], "trace": {}}
    return {
        "id": s["id"], "version": s["version"], "name": s["name"],
        "graph": graph, "agent": agent, "reading": reading(graph, agent),
        "guidance": p.get("guidance", []), "factStates": model.fact_states(facts["facts"]),
        "objectEvidence": object_evidence(graph["objects"], agent["decisions"], facts["facts"]),
        "kind": "trial" if draft else "definition", "rev": p.get("rev", 0),
        "docs": {}, "ref": "", "sourceTags": _source_tags(p) if draft else {}, **facts,
    }


def read(store, db, body, actor, lab):
    s, version, snapshot = _scope(store, db, body, actor, lab)
    if body["op"] == "conversationProgress":
        from . import progress

        return progress.read(store, body, actor, lab)
    enabled = available(s, released=bool(version))
    key = body.get("thread")
    t = _load(store, db, s, version, actor, key) if key else None
    if body["op"] == "conversationContext":
        require(enabled and version and s.get("ontologyLock") and not s.get("previewRev"),
                "只有当前获准使用的发布版能查看这份定义")
        require(not t or t["serial"] == int(body.get("serial", -1)), "工作稿已经变化，请刷新对话")
        return _release_context(store, s, t)
    trial = t.get("trialOf") if t else None
    if body.get("trialOf"):
        require(not t and enabled, "请另开一次试做")
        trial = _trial_source(store, db, s, version, actor, body["trialOf"])
    if body["op"] == "conversationPreview":
        require(
            t and t.get("project") and t["serial"] == int(body["serial"]),
            "请重新读取当前对话",
        )
        p = {**t["project"], "messages": t["messages"]}
        return agent_host.proposal(store, p, body.get("turn"), actor)
    cases = {}
    if not version:
        for d in materials.pick(s, {"pastIn"}):
            cases.setdefault(d["case"], []).append(d["name"])
    return {
        "id": s["id"],
        "name": s["name"],
        "version": version,
        "rev": s.get("rev", 0),
        "goal": s["contract"].get("deliver", ""),
        "canStart": enabled,
        "rowStudy": bridge.row_offer(s) if (enabled and actor.role == "developer" and not version
                                            and not t and not trial and set(s["contract"].get("formats", [])) <= {"xlsx"})
                    else None,
        "previewRev": s.get("previewRev"),
        "previewAccess": preview_access.controls(db, s) if not version else None,
        "canMerge": not version and enabled,
        "canShare": bool(version) and not s.get("checkpoint"),
        "checkpoint": s.get("checkpoint"),
        "waiting": len({k for k, _ in (s.get("growth") or {}).get("waiting", [])}),
        "cases": [{"id": k, "files": v} for k, v in cases.items()],
        "topics": interview_chat.topics(s) if enabled and not s.get("checkpoint") else [],
        "myTalks": interview_chat.listing(db, s, actor, version),
        "threads": _listing(db, s, version, actor),
        "previousTrials": live_study.private_trials(db, s, actor, version) if not version or s.get("checkpoint") else [],
        "trialOf": trial,
        "thread": _public(store, db, t, s, snapshot, enabled) if t else None,
    }


def download(store, db, b, actor, lab):
    s, version, _ = _scope(store, db, b, actor, lab)
    t = _load(store, db, s, version, actor, b["thread"])
    p = t.get("project")
    require(p and t["serial"] == int(b["serial"]), "请先打开最新的试用稿")
    fmt = b["format"]
    require(fmt in p["deliveryPlan"]["formats"], "此稿未生成指定文件")
    require(review.revision(p) == p["agentReview"]["basis"], "当前稿与检查记录不一致")
    try:
        raw = store.blob(p["id"], p["agentReview"]["artifacts"][fmt]["sha256"])
    except FileNotFoundError:
        raise ValueError("已检查的交付文件缺失，请用原输入重新生成") from None
    return f"{s['id']}-{t['id']}-r{t['fileRev']}.{fmt}", raw


def write(store, b, actor, lab, reauthorize, *, on_step=None):
    action = b["action"]
    require(
        action
        in (
            "send",
            "repeat",
            "accept",
            "summarize",
            "dismiss",
            "merge",
            "share",
            "save",
            "recordTrial",
            "interview",
            "retryInterview",
            "confirmInterview",
        ),
        "请选择有效的对话操作",
    )
    key = b.get("thread")
    with store.connection() as db:
        s, version, snapshot = _scope(store, db, b, actor, lab)
        require(
            available(s, released=bool(version)) and snapshot,
            "当前版本未开放对话，请检查团队授权和候选",
        )
        old = _load(store, db, s, version, actor, key) if key else None
        if "rowStudy" in b or "columns" in b:
            actor.check("developer")
            require(action == "send" and not version and not old and not b.get("case") and b.get("inputs")
                    and not b.get("trialOf") and type(b.get("rowStudy")) is str and b["rowStudy"]
                    and b.get("formats", ["xlsx"]) == ["xlsx"], "逐行试算请新建对话并上传新输入")
        if old and old.get("rowStudy"):
            actor.check("developer")
            require(action == "repeat" and old["rowStudy"] == bridge.row_offer(s)
                    and old["basis"] == fingerprint(snapshot) and not b.get("trialOf"),
                    "逐行试算已锁定本次输入和版本，要换用新版本请新建对话")
        if s.get("checkpoint"):
            require(action in ("send", "repeat", "accept") and not b.get("case") and not b.get("trialOf")
                    and (old or (action == "send" and b.get("inputs"))), "阶段试做请提供新输入，不可合入或发布")
        trial = None
        if b.get("trialOf"):
            require(
                action == "repeat" or action == "send" and not old and (b.get("case") or b.get("inputs")),
                "请为试做选择输入，或使用已有工作稿的原输入",
            )
            trial = _trial_source(store, db, s, version, actor, b["trialOf"])
        # A conversation pins one decision. Another developer may have advanced
        # an unrelated part of the draft while this expert was typing.
        continuing = old and old.get("dora") and not version
        require(
            type(b.get("rev")) is int and (
                b["rev"] == s.get("rev", 0) or continuing and old["base"] <= b["rev"] < s["rev"]
            ),
            "版本已变化，请重新打开会话",
        )
        if old and old.get("dora"):
            d = old["dora"]
            require(action in ("send", "summarize", "retryInterview", "confirmInterview", "merge", "share", "dismiss"),
                    "当前是访谈对话，生成交付物请新建对话")
            require(not b.get("inputs") and not b.get("case") and not b.get("focus"),
                    "访谈只使用已绑定的决策与原话")
            require(not d["confirmed"] or action in ("merge", "share", "dismiss"), "访谈已确认")
            if action in ("merge", "share"):
                require(d["confirmed"], "请先确认本次访谈纪要")
            if not interview_chat.current(s, old):
                raise Conflict("该决策、访谈计划或已确认记录发生变化，请核对后重新发起访谈")
        else:
            require(action not in ("retryInterview", "confirmInterview"), "请先开始一次访谈")
            require(action != "interview" or not old, "请另开访谈")
        if old:
            require(
                type(b.get("serial")) is int and old["serial"] == b["serial"],
                "对话已更新，请刷新",
            )
            require(
                action == "repeat"
                or action == "accept"
                and not old.get("saved")
                or not old["merged"]
                and not old.get("saved")
                and (old.get("dora") or old["basis"] == fingerprint(snapshot)),
                "原会话已固定，请按当前版本重新试用",
            )
        else:
            require(action in ("send", "interview"), "请先开启一次对话")
    if action in ("send", "summarize", "repeat", "interview", "retryInterview"):
        require(b.get("authorized") is True, "请确认将本次对话及所选输入交给 dsh Flash")
    if not version and action != "interview" and not (old and old.get("dora")):
        gates._check_inputs(s["items"])
    if action == "recordTrial":
        actor.check("developer")
        require(not version and b.get("confirmed") is True, "请确认将本稿、要求和依据交给开发团队")
        gates.exercise(s)
        attempt = runs.record_first_draft(store, s, old, actor)
        if b.get("investigate") is True:
            from .discovery import automatic
            attempt["_investigation"] = automatic(store, s, attempt, actor)
    if action == "repeat":
        require(old.get("project"), "还没有可复用的输入")
        t = _thread(s, version, snapshot, actor, old["name"])
        t["repeatFrom"] = old["id"]
        _generate(
            store, s, snapshot, t, actor, _files(store, old["project"]), old["request"],
            case=old.get("sourceCase"), on_step=on_step,
        )
    else:
        t = old or _thread(
            s, version, snapshot, actor, short(b.get("name") or "业务讨论", 96)
        )
    if action == "interview":
        interview_chat.begin(s, t, b)
        if b.get("correction"):
            t["messages"].append(_new_turn(actor, "user", short(b["correction"], 2400)))
        if not t["messages"] or b.get("correction"):
            interview_chat.advance(s, t, review=bool(b.get("correction")))
    elif t.get("dora") and action in ("send", "summarize", "retryInterview"):
        if action == "send":
            require(len(t["messages"]) < 100, "请先整理这次访谈，再继续新话题")
            t["messages"].append(_new_turn(actor, "user", short(b.get("text"), 2400)))
        if action == "retryInterview":
            require(t["problem"], "本轮已完成")
        interview_chat.advance(s, t, review=action == "summarize" or (
            action == "retryInterview" and t["dora"]["reviewing"]
        ))
    elif action == "send":
        require(len(t["messages"]) < 100, "请另开新对话，当前记录会保留")
        text = short(b.get("text"), 2400)
        inputs = _inputs(store, s, b)
        if inputs:
            require(not t.get("project"), "请新建对话以更换输入")
            t["name"] = short(b.get("name") or "本次输入的全部范围", 96)
            # Initial clarifications are part of this request. Never use subsequent edits
            # to prime a replay or incorporate them in the Agent without approval.
            history = [
                {"role": m["role"], "text": m["text"][:1600]}
                for m in t["messages"][-6:]
                if m["by"] == actor.name
            ]
            _generate(
                store,
                s,
                snapshot,
                t,
                actor,
                inputs,
                {"request": text, "format": b.get("formats", []), "history": history,
                 "allowImages": b.get("allowImages") is True,
                 **({"rowStudy": b["rowStudy"], "columns": b.get("columns", []), "format": ["xlsx"]}
                    if b.get("rowStudy") else {})},
                case=b.get("case"),
                on_step=on_step,
            )
        elif t.get("project"):
            _chat(store, t, b, actor, on_step=on_step)
        else:
            t["messages"].append(_new_turn(actor, "user", text))
        _collect(s, t, reply=not t.get("project"))
    elif action == "summarize":
        _collect(s, t)
    elif action == "accept":
        _adopt(store, t, b, actor)
    elif action == "dismiss":
        harness_changes.dismiss(t, b.get("key"))
    checks = None
    if action == "merge" and t.get("dora"):
        from . import correction_checks

        checks = correction_checks.interview_merge(store, s, t, b, actor)
    if trial:
        t["trialOf"] = trial
    private = None
    if action == "save" and b.get("investigate") is True:
        from ..workspace import conversation, investigations

        require(version and s.get("ontologyLock") and not s.get("previewRev") and t.get("project")
                and b.get("confirmed") is True, "仅可调查已确认保存的发布版工作稿")
        private = investigations.on_creation(store, t["project"], actor)
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("当前身份已变更")
        live, pin, current = _scope(store, db, b, actor, lab)
        changed = live.get("rev") != s.get("rev") or current != snapshot
        if changed and t.get("dora") and not pin and not checks:
            changed = not interview_chat.current(live, t)
        # An already authorized private trial may finish against its exact pinned version
        # during a correction. The superseded thread is then read-only, even for its owner.
        finished_trial = bool(s.get("checkpoint") and not live["currentTrial"] and t.get("project")
                              and bridge.enabled(live))
        if changed or not (finished_trial or available(live, released=bool(pin))):
            raise Conflict("处理期间版本已变更，未写入，请重新读取")
        if key and _latest(db, live, pin, actor, key)["serial"] != b["serial"]:
            raise Conflict("对话已从其他窗口更新，未写入")
        if action == "recordTrial":
            require(not pin and live["status"] == "draft", "仅草稿可登记团队试做")
            t["recorded"] = attempt["id"]
            audit = attempt.pop("_investigation", None)
            if audit:
                live.setdefault("investigations", []).append(audit)
            live["attempts"].append(attempt)
            live.pop("proof", None)
            repo.save(db, live, actor, "登记已有工作稿为团队试做 · " + str(attempt["pages"]) + " 页")
        elif action == "confirmInterview":
            interview_chat.confirm(live, t, b, actor)
            if not pin:
                repo.save(db, live, actor, "确认访谈纪要 · " + t["dora"]["title"])
        elif action == "merge":
            actor.check("developer")
            require(not pin and live["status"] == "draft", "只能确认合入可编辑草稿")
            note = harness_changes.merge(store, live, t, b, actor)
            if checks:
                live.update(checks)
            repo.save(db, live, actor, note)
        elif action == "share":
            require(pin, "请选择已开放的版本")
            harness_changes.share(db, live, t, b)
        elif action == "save":
            require(
                pin
                and live.get("ontologyLock")
                and t.get("project")
                and b.get("confirmed") is True,
                "仅可保存发布版的工作稿",
            )
            p = deepcopy(t["project"])
            p["messages"] = deepcopy(t["messages"])
            repo.attach_project(db, p, actor)
            if private is not None:
                conversation.save(db, p, actor, private)
            t["saved"] = p["id"]
        _save(store, db, t)
    return {
        "id": t["agent"],
        "rev": live.get("rev", 0),
        "version": version,
        "thread": t["id"],
        "serial": t["serial"],
        "saved": t.get("saved"),
    }
