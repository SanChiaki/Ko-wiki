"""An Agent's exact reference to a team ontology, and its reviewed move to another version."""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent.authoring import ontology_share as share
from ..agent.definition import FORMAT
from ..ontology import require
from ..workspace import center, ontologies
from ..workspace.store import now, short, uid
from . import repository as repo

ACTIONS = ("bindOntology",)
READS = {"ontologyPlan", "ontologyExtensions"}
WRITES = {"suggestOntology"}


def _open(s):
    return bool(s.get("mode") == "grow" and s.get("runtime") == FORMAT and s["status"] == "draft"
                and "learning" not in s and not s.get("outputPolicy", {}).get("binding"))


def can_bind(s):
    """Before learning starts, or once a learned candidate has no pending work."""
    from . import evolution

    return _open(s) and (evolution._ready(s) if s.get("growth") else True)


def verify(db, s):
    """Recheck the live draft against its immutable edition. A release was checked when it was sealed."""
    ref = s.get("ontologyRef")
    if ref and s.get("items") and not s.get("ontologyLock"):
        share.check(s["items"], ontologies.edition(db, ref, s["team"], s["lab"])["content"])


def guard(db, s):
    """Refuse a proposal on a shared definition as soon as it is made, not at release."""
    if s.get("ontologyRef") and s.get("items"):
        items = {**s["items"], **{c["item"]: c["after"] for c in s["changes"].values() if c["status"] == "pending"}}
        verify(db, {**s, "items": items})


def refused(store, s, items):
    """Why a reviewed proposal could not be merged here. Its owner is told before any replay is paid for."""
    if not s.get("ontologyRef"):
        return None
    try:
        with store.connection() as db:
            verify(db, {**s, "items": items})
    except ValueError as exc:
        return str(exc)[:500]
    return None


def start(db, s, b, actor):
    """A new Agent may name its ontology at once. It is the same reference as a later choice."""
    ref, _ = ontologies.choose(db, actor, s["team"], s["lab"], b["book"], b["version"])
    return apply(db, s, actor, {"ref": ref})


def seed(store, s):
    """The definitions that a new study starts from. Later versions never alter a finished study."""
    if ref := s.get("ontologySeed"):
        with store.connection() as db:
            return share.register(ontologies.edition(db, ref, s["team"], s["lab"])["content"])
    return {}


def _content(db, s, ref):
    return ontologies.edition(db, ref, s["team"], s["lab"])["content"] if ref else None


def _plan(db, s, b, actor):
    ref, target = ontologies.choose(db, actor, s["team"], s["lab"], b["book"], b["version"])
    require(ref != s.get("ontologyRef"), "已引用这个版本")
    if not s.get("items"):
        return ref, target, None
    current = s.get("ontologyRef")
    require(not current or current["book"] == ref["book"], "请先移除当前本体引用，再改用另一份本体")
    accept = b.get("accept") or []
    # A read arrives as a query string. An id never contains a comma.
    accept = accept.split(",") if isinstance(accept, str) else accept
    context = {"sources": s["growth"].get("decisionSources", {}), "origins": s.get("ontologySources", {}),
               "accept": accept}
    return ref, target, (_content(db, s, current), target, context)


def read(db, s, b, actor):
    actor.check("developer")
    if b["op"] == "ontologyExtensions":
        ref = s.get("ontologyRef")
        require(ref and s.get("items"), "当前 Agent 没有引用共用本体")
        data = ontologies.edition(db, ref, s["team"], s["lab"])
        return {"ref": ref, "owner": ontologies.owner(db, ref["book"]), "rows": share.listing(data["content"]),
                "extensions": share.extensions(s["items"], data["content"])}
    require(can_bind(s), "请在学习开始前，或当前候选处理完成后选择本体版本")
    ref, target, rebase = _plan(db, s, b, actor)
    result = {"ref": ref, "from": s.get("ontologyRef"), "rows": share.listing(target)}
    if rebase:
        old, new, context = rebase
        result["changes"] = share.diff(old, new) if old else []
        result["plan"] = share.preview(s["items"], old, new, **context)
        result["names"] = {i["key"]: i["title"] for i in s["items"].values()}
    return result


def prepare(store, s, b, actor):
    require(can_bind(s), "请在学习开始前，或当前候选处理完成后选择本体版本")
    if b.get("clear") is True:
        require(s.get("ontologyRef"), "当前没有引用本体")
        return {"ref": None}
    with store.connection() as db:
        ref, _, rebase = _plan(db, s, b, actor)
    if not rebase:
        return {"ref": ref}
    old, new, context = rebase
    require(b.get("checked") is True, "请先核对本体变化和受影响的判断")
    plan = share.rebase(s["items"], old, new, **context)
    require(plan["digest"] == b.get("plan"), "草稿或本体已变化，请重新核对变化")
    return {"ref": ref, "plan": plan, "why": short(b.get("why"), 900)}


def apply(db, s, actor, prepared):
    """The workflow runs this inside its own revision check and transaction."""
    require(can_bind(s), "请在学习开始前，或当前候选处理完成后选择本体版本")
    previous, ref = s.get("ontologyRef"), prepared["ref"]
    if ref:
        _content(db, s, ref)
        s["ontologyRef"] = ref
        s["ownLine"] = s.get("ownLine") or center.CONTINUED
    else:
        # The definitions stay. They simply become the Agent's own from now on.
        del s["ontologyRef"]
    if not s.get("growth"):
        s.pop("ontologySeed", None)
        if ref:
            s["ontologySeed"] = ref
    for field in ("ack", "proof", "witness", "validation"):
        s.pop(field, None)
    if plan := prepared.get("plan"):
        _record(s, actor, prepared, plan)
    verify(db, s)
    if not ref:
        return "取消引用本体 · " + previous["name"]
    label = ref["name"] + " " + ref["version"]
    return ("本体由 " + previous["version"] + " 换为 " + label) if previous else "引用本体 · " + label


def _record(s, actor, prepared, plan):
    ref, stamp = prepared["ref"], now()
    before, after = s["items"], plan["items"]
    why = prepared["why"]
    for ident in dict.fromkeys([*before, *after]):
        old, new = before.get(ident), after.get(ident)
        if old == new:
            continue
        change = uid("change")
        s["changes"][change] = {
            "id": change, "item": ident, "by": actor.name, "time": stamp, "status": "merge", "before": old,
            "after": new or {**old, "retired": True}, "removed": new is None, "why": why, "hint": "", "issue": "",
            "interview": None, "review": {"by": actor.name, "time": stamp, "why": why},
            "ontology": {k: ref[k] for k in ("book", "version")}}
        s["itemChecks"].pop(ident, None)
    if before != after:
        s["evolutionHead"] = plan["digest"]
    growth = s["growth"] = deepcopy(s["growth"])
    growth["decisionSources"] = plan["decisionSources"]
    index = {}
    for key, rows in growth.get("evidence", {}).items():
        targets = plan["migrations"].get(key, [key])
        if len(targets) == 1:
            index.setdefault(targets[0], []).extend(v for v in rows if v not in index.get(targets[0], []))
    growth["evidence"] = index
    s.update(items=after, ontologySources=plan["origins"])


def derived(store, b, actor, lab):
    """Take the chosen objects from an Agent the actor may open. Its judgements and examples stay behind."""
    pick = b.get("agent")
    if not pick:
        return None
    with store.connection() as db:
        if pick.get("version"):
            s = repo.edition(db, actor, lab, pick["id"], pick["version"])
        else:
            s = repo.load(db, pick["id"], actor, lab)
            require(pick.get("rev") == s["rev"], "Agent 草稿已更新，请重新选择")
        actor.check("developer")
    require(s["team"] == b["team"], "只能从同一团队的 Agent 提取本体")
    require(s.get("mode") == "grow" and s.get("items"), "请选择已学成的 Agent")
    require(lab or not s.get("simulationOnly"), "模拟答复形成的定义只能用于演练，不能发布为正式本体")
    content = share.extract(s["items"], pick.get("objects"))
    return content, {"agent": s["id"], "name": s["name"], "version": s["version"], "rev": s.get("rev")}


def _chosen(s, content, picked):
    """The draft may have changed since the list was shown. An id alone would carry a choice over to a new meaning."""
    from ..workspace.store import Conflict

    require(type(picked) is list and all(type(p) is dict and set(p) == {"id", "digest"} for p in picked),
            "请提供所选定义的标识和内容摘要")
    current = {r["id"]: r for r in share.extensions(s["items"], content)}
    if any(current.get(p["id"], {}).get("digest") != p["digest"] for p in picked):
        raise Conflict("勾选的定义已被修改或移除，请核对后重新勾选")
    return [p["id"] for p in picked]


def suggest(store, b, actor, lab, reauthorize):
    """File a request with the maintainer. The draft itself does not change."""
    from ..workspace.store import Conflict, Forbidden

    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("当前授权已改变，请重新打开")
        s = repo.load(db, b["id"], actor, lab)
        ref = s.get("ontologyRef")
        require(ref, "当前 Agent 没有引用共用本体")
        require(isinstance(b.get("base"), str), "请提供核对时的本体版本摘要")
        if b["base"] != ref["digest"]:
            # What the person read is not what the Agent holds now. Filing it here would undo the difference.
            raise Conflict(f"这个 Agent 引用的本体已换为 {ref['name']} {ref['version']}，请按新版核对后再提")
        require(lab or not s.get("simulationOnly"), "模拟答复形成的定义不能提给正式本体")
        base = content = ontologies.edition(db, ref, s["team"], s["lab"])["content"]
        kept = []
        if b.get("evolution"):
            from . import evolution

            after = evolution.candidate(s, b["evolution"])
            content, kept = share.revision(s["items"], after, content), share.private(s["items"], after)
        if b.get("items"):
            content = share.proposal(s["items"], content, _chosen(s, content, b["items"]))
        if b.get("edits"):
            content = share.amend(content, ontologies._allocate(b["edits"]))
        result = ontologies.suggest(db, actor, s["team"], lab, ref, content, b.get("why"), s)
        return {**result, "changes": share.diff(base, content), "kept": kept}


def with_usage(db, result, lab):
    rows = result.get("ontologies", [result])
    found = usage(db, {r["book"] for r in rows}, lab)
    for row in rows:
        row["agents"] = found.get(row["book"], [])
    return result


def usage(db, books, lab):
    """Which Agents hold which version. A maintainer sees the reach of a change before publishing it."""
    rows = {}
    for table, state in (("editions", "released"), ("builds", "draft")):
        query = f"SELECT id, json_extract(data,'$.name') name, json_extract(data,'$.version') version, " \
                f"json_extract(data,'$.ontologyRef') ref FROM {table} WHERE lab=? AND ref IS NOT NULL ORDER BY rowid"
        if state == "draft":
            query = """SELECT b.id, json_extract(b.data,'$.name') name, json_extract(b.data,'$.version') version,
                json_extract(b.data,'$.ontologyRef') ref FROM builds b JOIN
                (SELECT id, max(rev) rev FROM builds WHERE lab=? GROUP BY id) c ON b.id=c.id AND b.rev=c.rev
                WHERE json_extract(b.data,'$.status')!='published' AND ref IS NOT NULL"""
        for row in db.execute(query, (int(lab),)):
            ref = json.loads(row["ref"])
            if ref["book"] in books:
                rows.setdefault(ref["book"], []).append({"id": row["id"], "name": row["name"], "version": row["version"],
                                                         "ontology": ref["version"], "state": state})
    return rows


def view(db, s):
    """What the draft page shows about its reference."""
    result = {"canBindOntology": can_bind(s)}
    if ref := s.get("ontologyRef"):
        result["ontologyUpdate"] = ontologies.latest(db, ref)
    return result
