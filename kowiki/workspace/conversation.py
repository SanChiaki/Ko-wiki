"""Private feedback derived from the caller's own project turns. No publication privileges."""

from __future__ import annotations

import json

from ..builder import harness_changes, repository
from ..ontology import require
from . import catalogs, center, investigations, providers
from .store import Conflict, Forbidden, encode


def eligible(p):
    return bool(
        p.get("agentRun") and p["selection"].get("releaseHash") and not p.get("demo")
    )


def _edition(db, p):
    pin = p["selection"]
    return center.released(
        db, pin["agent"], pin["version"], p["demo"], pin["releaseHash"]
    )


def _read(db, p, actor):
    # Optional investigation and summary calls can follow a long model turn.
    if p["selection"].get("catalog"):
        catalogs.check_project(db, actor, p)
    row = db.execute(
        "SELECT data FROM project_conversations WHERE project=? AND owner=? AND rev<=? ORDER BY serial DESC LIMIT 1",
        (p["id"], actor.name, p["rev"]),
    ).fetchone()
    data = (
        json.loads(row["data"])
        if row
        else {
            "serial": 0,
            "suggestions": [],
            "dismissed": [],
            "shared": [],
            "summary": "",
            "problem": "",
        }
    )
    data["messages"] = [
        m
        for m in p["messages"]
        if m.get("by") == actor.name and m.get("role") in ("user", "assistant")
    ]
    return data


def view(db, p, actor):
    if not eligible(p):
        return None
    thread = _read(db, p, actor)
    pin = p["selection"]
    links = {}
    # A project grant by itself never confers access to the Agent or its definition.
    if pin.get("team") in repository.teams(actor) and providers.release_allowed(
        pin["team"], pin["agent"], pin["version"]
    ):
        items = _edition(db, p)["items"].values()
        parents = {r["key"] for r in items if r["kind"] == "decision"}
        links = {
            row["key"]: row["id"] for row in items
            if row["kind"] == "decision" or (row["kind"] == "action" and row.get("target") in parents)
        }
    return {
        **{k: thread[k] for k in ("serial", "suggestions", "summary", "problem")},
        "shared": harness_changes.statuses(db, thread),
        "canSummarize": bool(thread["messages"]) and providers.available(p),
        "topicLinks": links,
        "observation": investigations.visible(p, thread),
        "canInvestigate": providers.available(p),
        "observationError": thread.get("observationError", ""),
    }


def save(db, p, actor, thread):
    current = _read(db, p, actor)
    if current["serial"] != thread["serial"]:
        raise Conflict("对话建议已变化，请刷新")
    data = {**thread, "serial": thread["serial"] + 1}
    data.pop("messages", None)
    db.execute(
        "INSERT INTO project_conversations VALUES(?,?,?,?,?)",
        (p["id"], actor.name, data["serial"], p["rev"], encode(data)),
    )


def prepare(store, p, actor, turns=()):
    repository.initialize(store)
    with store.connection() as db:
        s = _edition(db, p)
        thread = _read(db, p, actor)
    thread["messages"] = [*thread["messages"], *turns][-80:]
    require(thread["messages"] and providers.available(p), "请先与此 Agent 对话")
    harness_changes.summarize(s, thread, has_artifact=True)
    return thread


def update(store, p, actor, b, reauthorize):
    actor.check("developer", "user")
    require(
        actor.allows(p["id"]) and eligible(p) and p["rev"] == b.get("rev"),
        "请重新打开已授权的项目",
    )
    repository.initialize(store)
    action = b.get("action")
    require(action in ("summarize", "share", "dismiss", "investigate"), "请选择有效的反馈操作")
    if action == "investigate":
        require(b.get("authorized") is True, "请确认允许对当前项目进行调查")
        with store.connection() as db:
            thread = _read(db, p, actor)
        require(thread["serial"] == b.get("serial"), "请重新打开当前项目")
        investigations.inspect(store, p, actor, thread)
    if action == "summarize":
        require(b.get("authorized") is True, "请允许模型整理自己的对话")
        thread = prepare(store, p, actor)
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("身份已变更")
        live = store._load_for_write(db, p["id"], actor)
        require(live["rev"] == p["rev"], "项目已更新，请刷新")
        if action not in ("summarize", "investigate"):
            thread = _read(db, live, actor)
        require(thread["serial"] == b.get("serial"), "反馈已更新，请重新核对")
        if action == "share":
            harness_changes.share(db, _edition(db, live), thread, b)
        if action == "dismiss":
            harness_changes.dismiss(thread, b.get("key"))
        save(db, live, actor, thread)
        return view(db, live, actor)
