"""Team ontologies with their own name, version and maintainer.

An edition is immutable. Agents bind one by digest and are never moved to a newer one.
Only the current maintainer publishes, answers suggestions or hands the ontology over.
"""

from __future__ import annotations

import json
import re
import secrets

from ..agent.artifacts.scene import short
from ..agent.authoring import ontology_share as share
from ..ontology import require
from ..sources import fingerprint
from .accounts import Forbidden

SCHEMA = """
CREATE TABLE IF NOT EXISTS shared_ontologies(
    book TEXT NOT NULL, version TEXT NOT NULL, team TEXT NOT NULL, lab INTEGER NOT NULL,
    digest TEXT NOT NULL UNIQUE, data TEXT NOT NULL, actor TEXT NOT NULL, time TEXT NOT NULL,
    PRIMARY KEY(book, version));
CREATE INDEX IF NOT EXISTS shared_ontology_team ON shared_ontologies(team, lab);
CREATE TABLE IF NOT EXISTS shared_ontology_owners(
    book TEXT NOT NULL, owner TEXT NOT NULL, actor TEXT NOT NULL, time TEXT NOT NULL, why TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS shared_ontology_owner ON shared_ontology_owners(book);
CREATE TABLE IF NOT EXISTS shared_ontology_requests(
    id TEXT PRIMARY KEY, book TEXT NOT NULL, team TEXT NOT NULL, lab INTEGER NOT NULL,
    data TEXT NOT NULL, actor TEXT NOT NULL, time TEXT NOT NULL, status TEXT NOT NULL, answer TEXT);
CREATE INDEX IF NOT EXISTS shared_ontology_request ON shared_ontology_requests(book, status);
CREATE TABLE IF NOT EXISTS shared_ontology_previews(
    token TEXT PRIMARY KEY, team TEXT NOT NULL, lab INTEGER NOT NULL, actor TEXT NOT NULL,
    data TEXT NOT NULL, time TEXT NOT NULL);
"""
READS = {"ontologyList", "ontologyOpen"}
WRITES = {"ontologyPreview", "ontologyPublish", "ontologyOwner", "ontologyReturn"}
REF = ("book", "name", "version", "digest")


def number(value):
    require(isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{0,4}\.[0-9]{1,5}", value), "本体版本号无效")
    return tuple(map(int, value.split(".")))


def following(version, rows):
    """Additions leave every reference valid. A change or a removal starts a new major version."""
    major, minor = number(version)
    return f"{major + 1}.0" if share.breaking(rows) else f"{major}.{minor + 1}"


def _teams(actor):
    return [t for t in actor.projects if t.startswith("team-") and len(t) > 5]


def access(actor, team):
    actor.check("developer")
    if team not in _teams(actor):
        raise Forbidden("需要当前本体的团队授权")


def _recheck(recheck, actor):
    if recheck() != actor:
        raise Forbidden("当前授权已改变，请重新打开本体中心")


def _verify(row):
    data = json.loads(row["data"])
    require(fingerprint(data) == row["digest"] and all(data[k] == row[k] for k in ("book", "version", "team"))
            and data["lab"] == bool(row["lab"]), "本体版本与登记摘要不符")
    return data


def _rows(db, book, team, lab):
    rows = db.execute("SELECT * FROM shared_ontologies WHERE book=? AND team=? AND lab=?",
                      (book, team, int(lab))).fetchall()
    if not rows:
        raise Forbidden("未获授权或找不到这个本体")
    return sorted(rows, key=lambda r: number(r["version"]))


def owner(db, book):
    return db.execute("SELECT owner FROM shared_ontology_owners WHERE book=? ORDER BY rowid DESC LIMIT 1",
                      (book,)).fetchone()["owner"]


def edition(db, ref, team, lab):
    """Resolve an exact reference held by a draft or a release. The digest covers name and content."""
    row = db.execute("SELECT * FROM shared_ontologies WHERE digest=? AND team=? AND lab=?",
                     (ref["digest"], team, int(lab))).fetchone()
    require(row, "引用的共用本体版本缺失，请恢复对应发布库")
    data = _verify(row)
    require(all(data[k] == ref[k] for k in ("book", "name", "version")), "共用本体版本与引用不符")
    return data


def choose(db, actor, team, lab, book, version):
    access(actor, team)
    row = next((r for r in _rows(db, book, team, lab) if r["version"] == version), None)
    require(row, "找不到这个本体版本")
    data = _verify(row)
    return {**{k: data[k] for k in ("book", "name", "version")}, "digest": row["digest"]}, data["content"]


def latest(db, ref):
    """A newer edition is only reported. Moving to it is a decision of the Agent's developer."""
    versions = [r["version"] for r in db.execute("SELECT version FROM shared_ontologies WHERE book=?", (ref["book"],))]
    newest = max(versions, key=number)
    return newest if number(newest) > number(ref["version"]) else None


def _requests(db, book, status=None):
    rows = db.execute("SELECT * FROM shared_ontology_requests WHERE book=? ORDER BY rowid DESC", (book,))
    return [{**json.loads(r["data"]), "id": r["id"], "by": r["actor"], "time": r["time"], "status": r["status"],
             "answer": json.loads(r["answer"]) if r["answer"] else None}
            for r in rows if status in (None, r["status"])]


def read(db, body, actor, lab):
    actor.check("developer")
    if body["op"] == "ontologyList":
        books = []
        for team in _teams(actor):
            found = {}
            for row in db.execute("SELECT * FROM shared_ontologies WHERE team=? AND lab=?", (team, int(lab))):
                found.setdefault(row["book"], []).append(row)
            for book, rows in found.items():
                rows.sort(key=lambda r: number(r["version"]), reverse=True)
                data = _verify(rows[0])
                books.append({**{k: data[k] for k in ("book", "name", "team", "version")}, "digest": rows[0]["digest"],
                              "versions": [r["version"] for r in rows], "time": rows[0]["time"],
                              "owner": owner(db, book), "objects": len(data["content"]["objects"]),
                              "requests": len(_requests(db, book, "open"))})
        return {"ontologies": sorted(books, key=lambda b: b["time"], reverse=True), "teams": _teams(actor)}
    access(actor, body["team"])
    rows = _rows(db, body["book"], body["team"], lab)
    history = [_verify(r) for r in rows]
    index = next((i for i, d in enumerate(history) if d["version"] == body.get("version", history[-1]["version"])), None)
    require(index is not None, "找不到这个本体版本")
    data = history[index]
    versions = [{"version": d["version"], "digest": r["digest"], "by": r["actor"], "time": r["time"], "note": d["note"],
                 "changes": len(share.diff(history[i - 1]["content"], d["content"])) if i else None}
                for i, (d, r) in enumerate(zip(history, rows, strict=True))]
    before = history[index - 1]["content"] if index else None
    keeper = owner(db, data["book"])
    return {
        **{k: data[k] for k in ("book", "name", "team", "version", "note")}, "digest": rows[index]["digest"],
        "content": data["content"], "rows": share.listing(data["content"]), "versions": versions[::-1],
        "changes": share.diff(before, data["content"]) if before else [],
        "owner": keeper, "canEdit": keeper == actor.name,
        "canClaim": keeper != actor.name and _abandoned(db, data["book"], data["team"]),
        "heirs": [n for n in _developers(db, data["team"]) if n != keeper] if keeper == actor.name else [],
        "requests": [_viewed(r, history) for r in _requests(db, data["book"])],
    }


def _viewed(request, history):
    base = next(d for d in history if d["version"] == request["base"])
    shown = {k: request[k] for k in ("id", "by", "time", "status", "answer", "why", "agent", "base")}
    result = {**shown, "changes": share.diff(base["content"], request["content"])}
    if request["status"] == "open":
        try:
            share.merge(base["content"], request["content"], history[-1]["content"])
        except ValueError as exc:
            result["stale"] = str(exc)[:500]
    return result


def suggest(db, actor, team, lab, ref, content, why, agent):
    """A request never touches an edition. It stays open until the maintainer answers it."""
    from .store import encode, now, uid

    access(actor, team)
    data = edition(db, ref, team, lab)
    packet = {"base": ref["version"], "content": share.content(content), "why": short(why, 1200),
              "agent": {k: agent[k] for k in ("id", "name", "version")}}
    require(packet["content"] != data["content"], "没有需要提交的变化")
    for row in _requests(db, ref["book"], "open"):
        require(row["content"] != packet["content"] or row["base"] != packet["base"], "相同的修改建议正在等待维护人处理")
    ident = uid("request")
    db.execute("INSERT INTO shared_ontology_requests VALUES(?,?,?,?,?,?,?,?,NULL)",
               (ident, ref["book"], team, int(lab), encode(packet), actor.name, now(), "open"))
    return {"id": ident, "owner": owner(db, ref["book"])}


def _fresh(ok, message):
    """The page shows an older state. The host answers so that a client can keep what was typed and reload."""
    from .store import Conflict

    if not ok:
        raise Conflict(message)


def _own(db, book, actor):
    if owner(db, book) != actor.name:
        raise Forbidden("只有本体维护人可以处理。你可以提交修改建议")


def _allocate(edits):
    """New definitions get host ids. A browser never chooses the address of a shared definition."""
    from .store import uid

    require(type(edits) is list, "修改内容无效")
    named, rows = {}, []
    for edit in edits:
        require(type(edit) is dict and isinstance(edit.get("id"), str), "修改内容无效")
        kind, _, key = edit["id"].partition(":")
        owner_id, _, name = key.partition(".")
        if owner_id.startswith("+"):
            owner_id = named.setdefault(owner_id, uid("object"))
        if name.startswith("+"):
            name = named.setdefault(key, uid("field"))
        body = edit.get("body")
        if kind == "relation" and type(body) is dict:
            body = {k: named.get(v, v) if k in ("from", "to") and isinstance(v, str) else v for k, v in body.items()}
        rows.append({**edit, "id": kind + ":" + owner_id + ("." + name if name else ""),
                     **({"body": body} if body is not None else {})})
    return rows


def _preview(store, body, actor, lab, recheck, derived):
    from .store import encode, now, uid

    team, book = body["team"], body.get("book")
    access(actor, team)
    requests = body.get("requests", [])
    require(type(requests) is list and len(set(requests)) == len(requests), "请重新选择修改建议")
    with store.connection() as db:
        if book:
            _own(db, book, actor)
            rows = _rows(db, book, team, lab)
            base = _verify(rows[-1])
            _fresh(body.get("base") == rows[-1]["digest"], "本体已有新版，请按新版核对后再发布")
            name, before = base["name"], base["content"]
            history = {d["version"]: d["content"] for d in map(_verify, rows)}
            open_requests = {r["id"]: r for r in _requests(db, book, "open")}
        else:
            require(not requests, "首版没有修改建议")
            book, base, before = uid("ontology"), None, share.EMPTY
            name = short(body.get("name"), 72)
            taken = {json.loads(r["data"])["name"] for r in db.execute(
                "SELECT data FROM shared_ontologies WHERE team=? AND lab=?", (team, int(lab)))}
            require(name not in taken, "团队已有同名本体，请从它发布新版")
    require(not (derived and "content" in body), "请选择一种本体来源")
    content, source = derived or (body.get("content"), None)
    after = share.content(content) if content is not None else before
    for key in requests:
        _fresh(key in open_requests, "修改建议已处理，请重新核对")
        row = open_requests[key]
        after = share.merge(history[row["base"]], row["content"], after)
    if body.get("edits"):
        after = share.amend(after, _allocate(body["edits"]))
    lost = [title for key in requests for title in
            share.unmet(history[open_requests[key]["base"]], open_requests[key]["content"], after)]
    require(not lost, "纳入的建议有内容没有进入新版：" + "、".join(lost[:6]) + "。请取消纳入，或放弃与它冲突的修改")
    changes = share.diff(before, after)
    require(changes, "没有需要发布的变化")
    packet = {"book": book, "name": name, "team": team, "lab": bool(lab), "content": after,
              "version": following(base["version"], changes) if base else "1.0",
              "base": body.get("base") if base else None, "requests": requests,
              "source": source}
    require(len(encode(packet).encode()) <= 3_000_000, "本体过大，请按领域拆分")
    token = secrets.token_hex(24)
    with store.connection(write=True) as db:
        _recheck(recheck, actor)
        db.execute("DELETE FROM shared_ontology_previews WHERE team=? AND lab=? AND actor=?", (team, int(lab), actor.name))
        db.execute("INSERT INTO shared_ontology_previews VALUES(?,?,?,?,?,?)",
                   (token, team, int(lab), actor.name, encode(packet), now()))
    return {"token": token, **{k: packet[k] for k in ("book", "name", "team", "version", "requests")},
            "changes": changes, "rows": share.listing(after), "breaking": bool(base and share.breaking(changes))}


def _publish(db, body, actor, lab):
    from .store import encode, now

    row = db.execute("SELECT * FROM shared_ontology_previews WHERE token=? AND lab=? AND actor=?",
                     (body.get("token"), int(lab), actor.name)).fetchone()
    require(row, "预览已更新，请重新核对")
    packet = json.loads(row["data"])
    team, book = packet["team"], packet["book"]
    access(actor, team)
    last = db.execute("SELECT digest FROM shared_ontologies WHERE book=?", (book,)).fetchall()
    if packet["base"]:
        _own(db, book, actor)
        _fresh(_rows(db, book, team, lab)[-1]["digest"] == packet["base"], "本体已有新版，请按新版核对后再发布")
    else:
        require(not last and not any(json.loads(r["data"])["name"] == packet["name"] for r in db.execute(
            "SELECT data FROM shared_ontologies WHERE team=? AND lab=?", (team, int(lab)))), "团队已有同名本体")
    still_open = {r["id"] for r in _requests(db, book, "open")}
    _fresh(set(packet["requests"]) <= still_open, "修改建议已处理，请重新核对")
    data = {**{k: packet[k] for k in ("book", "name", "team", "lab", "version", "content", "base", "requests", "source")},
            "note": short(body.get("note", ""), 600, empty=True)}
    digest, stamp = fingerprint(data), now()
    db.execute("INSERT INTO shared_ontologies VALUES(?,?,?,?,?,?,?,?)",
               (book, data["version"], team, int(lab), digest, encode(data), actor.name, stamp))
    if not packet["base"]:
        db.execute("INSERT INTO shared_ontology_owners VALUES(?,?,?,?,?)", (book, actor.name, actor.name, stamp, "创建"))
    answer = encode({"by": actor.name, "time": stamp, "version": data["version"], "why": data["note"]})
    db.executemany("UPDATE shared_ontology_requests SET status='accepted', answer=? WHERE id=?",
                   [(answer, key) for key in packet["requests"]])
    db.execute("DELETE FROM shared_ontology_previews WHERE token=?", (row["token"],))
    return {**{k: data[k] for k in ("book", "name", "team", "version")}, "digest": digest}


def _developers(db, team):
    return [r["name"] for r in db.execute("SELECT name,projects FROM users WHERE role='developer' ORDER BY name")
            if team in json.loads(r["projects"])]


def _abandoned(db, book, team):
    """A maintainer who left the team must not freeze the ontology for everyone else."""
    return owner(db, book) not in _developers(db, team)


def write(store, body, actor, lab, recheck, *, derived=None):
    """`derived` is (content, source) taken from an authorized Agent by the host, never by the client."""
    from .store import encode, now

    actor.check("developer")
    if body["op"] == "ontologyPreview":
        return _preview(store, body, actor, lab, recheck, derived)
    require(body.get("checked") is True, "请先核对本次变更")
    with store.connection(write=True) as db:
        _recheck(recheck, actor)
        if body["op"] == "ontologyPublish":
            return _publish(db, body, actor, lab)
        book, team = body["book"], body["team"]
        access(actor, team)
        _rows(db, book, team, lab)
        why = short(body.get("why"), 600)
        if body["op"] == "ontologyOwner" and body.get("owner") == actor.name:
            require(owner(db, book) != actor.name and _abandoned(db, book, team), "当前维护人仍在团队内，请由其移交")
            db.execute("INSERT INTO shared_ontology_owners VALUES(?,?,?,?,?)", (book, actor.name, actor.name, now(), why))
            return {"owner": actor.name}
        _own(db, book, actor)
        if body["op"] == "ontologyOwner":
            require(body.get("owner") in _developers(db, team), "请选择本团队的另一位开发者")
            db.execute("INSERT INTO shared_ontology_owners VALUES(?,?,?,?,?)", (book, body["owner"], actor.name, now(), why))
            return {"owner": body["owner"]}
        changed = db.execute("UPDATE shared_ontology_requests SET status='returned', answer=? "
                             "WHERE id=? AND book=? AND status='open'",
                             (encode({"by": actor.name, "time": now(), "why": why}), body.get("key"), book)).rowcount
        require(changed == 1, "修改建议已处理，请刷新")
        return {"id": body["key"]}
