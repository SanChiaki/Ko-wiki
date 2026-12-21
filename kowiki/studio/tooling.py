"""Serve pinned, preview-only calculations. A request can never choose code or raw arguments."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..runtime import Host
from . import applications, model
from .store import Conflict, Forbidden, encode, now, uid


def _available(s, actor):
    if not actor.allows(s["id"]) or actor.role not in ("author", "reviewer"):
        return {}
    app = applications.for_state(s)
    if not app or not app.tools:
        return {}
    catalog = model.catalog(s)
    advertised = {
        Host.binding_ref(catalog, key)
        for key, fn in catalog.functions.items()
        if fn["kind"] == "calculation" and fn.get("returns")
    }
    return {
        t.binding: t
        for t in app.tools
        if t.binding in advertised and (t.allowed is None or t.allowed(actor, s["id"]) is True)
    }


def cards(s, actor):
    tools = _available(s, actor)
    if not tools:
        return []
    catalog = model.catalog(s)
    result = []
    for binding, tool in tools.items():
        fn = catalog.functions[binding.partition("@")[0]]
        result.append(
            {
                "capability": binding,
                "target": s["id"],
                "label": tool.label,
                "purpose": fn.get("statement", tool.label),
                "reads": fn.get("reads", []),
                "returns": fn["returns"],
            }
        )
    return result


def preview(store, s, body, actor, *, reauthorize=None):
    """Resolve the current project server-side and verify revision and grants again on return."""
    if not actor.allows(s["id"]):
        raise Forbidden("没有项目权限")
    actor.check("author", "reviewer")
    require(set(body) == {"rev", "capability", "target"}, "只能提交修订号、能力和对象引用")
    live = store.get(s["id"])
    if type(body["rev"]) is not int or body["rev"] != live["rev"] or s["rev"] != live["rev"]:
        raise Conflict("项目已经换版，请重新读取")
    s = live
    binding = body["capability"]
    require(isinstance(binding, str) and body["target"] == s["id"], "对象引用无效")
    tool = _available(s, actor).get(binding)
    if tool is None:
        raise Forbidden("当前项目或身份没有获准使用此工具")
    pid, revision = s["id"], s["rev"]

    def allowed(who, name, handle):
        if reauthorize is not None and reauthorize() != actor:
            return False
        return who == actor.name and name == binding and pid == handle and name in _available(s, actor)

    def load(*_):
        values = tool.load(deepcopy(model.facts(s)))
        return str(revision), values

    def current(who, name, handle, snapshot):
        return snapshot == str(revision) and store.get(pid)["rev"] == revision

    def record(who, event):
        key = uid("preview")
        with store.connection(write=True) as db:
            live = db.execute("SELECT MAX(rev) FROM versions WHERE project=?", (pid,)).fetchone()[0]
            if live != revision and event["state"] == "preview":
                raise Conflict("输入已变更，工具结果未采用")
            row = {
                **event,
                "id": key,
                "rev": revision,
                "actor": who,
                "time": now(),
                "application": applications.for_state(s).pin(),
            }
            db.execute("INSERT INTO tool_receipts(project,id,data) VALUES (?,?,?)", (pid, key, encode(row)))
        return key

    def calculate(params):
        value = tool.calculate(params)
        require(len(encode(value).encode()) <= 256 * 1024, "预览过大，请返回已授权的制品引用")
        return value

    host = Host(authorize=lambda *_: False, verify=lambda *_: False, functions={binding: calculate})
    tools = host.tools(model.catalog(s), allowed=allowed, load=load, current=current, record=record)
    result = tools.request(actor.name, {"capability": binding, "target": pid})
    return {**result, "rev": revision, "label": tool.label}


def receipt(store, pid, key, actor):
    import json

    if not actor.allows(pid):
        raise Forbidden("没有项目权限")
    actor.check("author", "reviewer")
    with store.connection() as db:
        row = db.execute("SELECT data FROM tool_receipts WHERE project=? AND id=?", (pid, key)).fetchone()
    require(row, "未找到该项目的工具回执")
    data = json.loads(row[0])
    if actor.role != "reviewer" and actor.name != data["actor"]:
        raise Forbidden("无权查看其他用户的回执")
    return data
