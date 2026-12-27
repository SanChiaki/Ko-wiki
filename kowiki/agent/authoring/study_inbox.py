"""Durable, versioned questions for a trusted local host, separate from the learning lock.

A question is the outbox record. Opening the inbox does not acknowledge delivery.
An early reply is evidence for human review, never input to a blind trial or an approval.
"""
from __future__ import annotations

import json
import re
import sqlite3
import stat
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from functools import cache

from ...ontology import require, text
from ...sources import fingerprint
from . import pilots, study_inquiry
from .session import encode

NAME = "study-questions.sqlite3"


def _scope(s):
    require(pilots.active(s, "questions"), "本次学习未启用提问试点")
    scope = fingerprint(s.manifest)
    require(fingerprint(s.get("intake")) == scope, "学习登记已改变")
    if (s.path / "batch.json").exists():
        require(s.get("batch")["scope"] == scope, "学习范围已改变")
    return scope


@contextmanager
def _transaction(s, *, write=False):
    scope = _scope(s)
    path = s.path / NAME
    for name in (NAME, NAME + "-journal", NAME + "-wal", NAME + "-shm"):
        try:
            info = (s.path / name).lstat()
        except FileNotFoundError:
            continue  # The transient SQLite journal may disappear between two requests.
        require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1,
                "学习问题不能使用链接或非常规文件")
    if not write and not path.exists():
        yield None
        return
    if write and not path.exists():
        path.touch(mode=0o600, exist_ok=True)
    try:
        with _database(s, path, scope, write) as db:
            yield db
    except sqlite3.Error as exc:
        raise ValueError("无法读取或保存学习问题，请核对原目录后重试") from exc


@contextmanager
def _database(s, path, scope, write):
    with closing(sqlite3.connect(path, timeout=8)) as db, db:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        if write:
            db.execute("CREATE TABLE IF NOT EXISTS binding (id INTEGER PRIMARY KEY CHECK(id=1), scope TEXT)")
            db.execute("INSERT OR IGNORE INTO binding VALUES (1,?)", (scope,))
            db.execute("""CREATE TABLE IF NOT EXISTS events(
                seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, question TEXT NOT NULL,
                kind TEXT NOT NULL, body TEXT NOT NULL, created TEXT NOT NULL, digest TEXT NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS by_question ON events(question, seq)")
        elif not db.execute("SELECT 1 FROM sqlite_master WHERE name='binding'").fetchone():
            yield None  # First publish is still committing; the next read observes it.
            return
        require(db.execute("SELECT scope FROM binding WHERE id=1").fetchone() == (scope,),
                "学习问题与本次登记不符")
        yield db
        if write:
            require(_scope(s) == scope, "学习登记已改变")


def _append(db, event, qid, kind, data):
    body = encode(data)
    previous = db.execute("SELECT question,kind,body FROM events WHERE id=?", (event,)).fetchone()
    if previous:
        require(previous == (qid, kind, body), "同一请求编号不能用于不同的答复")
        return
    created = datetime.now(timezone.utc).isoformat()
    values = (event, qid, kind, body, created)
    db.execute("INSERT INTO events(id,question,kind,body,created,digest) VALUES(?,?,?,?,?,?)",
               (*values, fingerprint(values)))


def _entries(db, *, team=False, question=None):
    rows, seq = {}, 0
    if db is not None:
        query = "SELECT * FROM events" + (" WHERE question=?" if question else "") + " ORDER BY seq"
        for _, event, key, kind, body, at, digest in db.execute(query, (question,) if question else ()):
            require(digest == fingerprint([event, key, kind, body, at]), "问题或答复已改变")
            payload = json.loads(body)
            if team and kind in ("ack", "reply") and not payload.get("shared"):
                continue
            seq += 1
            if kind == "ask":
                rows[key] = {**payload, "id": key, "created": at, "delivered": False,
                             "state": "open", "replies": []}
            elif kind == "ack":
                rows[key]["delivered"] = True
            elif kind == "retire":
                rows[key]["state"] = "retired"
            elif kind == "reply":
                item = rows[key]
                item["delivered"] = True
                item["replies"].append({**payload, "id": event, "created": at})
                answers = {r["text"] for r in item["replies"] if not r["unknown"]}
                item["state"] = "conflict" if len(answers) > 1 else "review" if answers else "unsure"
            else:
                raise ValueError("无法读取新版本的学习问题")
    return seq, rows


def _post(db, scope, data):
    key = fingerprint([scope, data])
    _append(db, "ask-" + key, key, "ask", data)
    return key


def fragment(s, ref, note, *, blocked, pin=None):
    """Reading questions are scoped to a verified, explicitly shareable role."""
    if not pilots.active(s, "questions"):
        return
    ask = note.get("ask")
    if not blocked and not ask:
        return
    with _transaction(s, write=True) as db:
        if blocked:
            for key, row in _entries(db)[1].items():
                if row.get("ref") == ref:
                    _append(db, "retire-" + key, key, "retire", {})
            return
        point = note["evidence"][ask["basis"] - 1]
        if not point.get("visual"):
            _post(db, _scope(s), {"origin": "reading", "ref": ref, "part": note["part"], "block": pin,
                  "basis": fingerprint(note), "focus": ask["focus"], "impact": ask["impact"],
                  "case": point["source"] + " · " + point["quote"]})


def preview(child):
    """A single focus per decision, even for a legacy four-field interview."""
    plan = child.verified_turn("interview")
    return [{"decision": row["decision"], "focus": row.get("focus") or row["questions"]["D"],
             "case": row["case"], "impact": row["impact"], "plan": fingerprint(plan)}
            for row in plan["sessions"]]


def follow_up(s, review):
    """Publish only the agent's additional, evidence-backed questions. Safe to replay."""
    if review.get("asks"):
        with _transaction(s, write=True) as db:
            for item in review["asks"]:
                _post(db, review["scope"], {"origin": "inquiry", "basis": review["digest"], **item})


def reconcile(archive):
    """Replaying a committed head after interruption cannot duplicate a question or a reply."""
    s = archive.s
    if not pilots.active(s, "questions"):
        return
    with _transaction(s, write=True) as db:
        scope = _scope(s)
        active = set()
        for draft in archive.drafts:
            for q in draft.get("prompts", ()):
                active.add(_post(db, scope, {"origin": "preview", "basis": draft["basis"],
                            "draft": draft["case"], "version": draft["version"], **q}))
        for key, item in _entries(db)[1].items():
            if item["origin"] == "preview" and key not in active:
                _append(db, "retire-" + key, key, "retire", {})


def _validity(s, inquiry):
    """One checked revision per source and per poll. Never reuse a permission check between requests."""
    from . import checkpoint_store as store, pilot_reading

    @cache
    def published():
        pin = store._head(s)
        if not pin:
            return []
        latest = store._read(s.path / store.ROOT, "versions", pin)
        store._check_scope(s, latest, store.binding(s, s.get("batch")["images"]))
        return latest["drafts"]

    @cache
    def fragments():
        return pilot_reading.validity(s)

    def current(item):
        if item["state"] == "retired":
            return False
        if item["origin"] == "reading":
            return fragments()(item)
        if item["origin"] == "inquiry":
            return inquiry and item["basis"] == inquiry["digest"]
        return any(
            d["case"] == item["draft"] and d["basis"] == item["basis"] and d["version"] == item["version"]
            and any(all(q[k] == item[k] for k in q) for q in d.get("prompts", ()))
            for d in published())

    return current


def snapshot(s, *, team=False, full=False, evidence=False):
    """The delivery cursor belongs to the inbox, independent of candidate revisions."""
    with _transaction(s) as db:
        cursor, rows = _entries(db, team=team)
    inquiry = study_inquiry.read(s)
    current = _validity(s, inquiry)
    clarified = {part for row in (inquiry or {}).get("findings", []) for part in row["clarifies"]}
    visible = []
    for item in rows.values():
        if not current(item):
            if item["origin"] != "preview":
                continue  # A later block invalidated the provisional role. Withhold the content.
            item["state"] = "retired"
        if item["origin"] == "reading" and item["part"] in clarified:
            item["hasEvidence"] = True
            if item["state"] in ("open", "unsure"):
                item["state"] = "evidence"
        visible.append(item)
    if inquiry and (team or not full):
        inquiry = study_inquiry.summary(inquiry, evidence=team or evidence)
    return {"cursor": cursor, "items": visible, "open": sum(r["state"] == "open" for r in visible),
            "toReview": sum(r["state"] in {"unsure", "review", "conflict", "evidence"} for r in visible),
            **({"inquiry": inquiry} if inquiry else {})}


def receive(s, key, by, *, reply=None, request=None, unknown=False, simulated=False, shared=False,
            authorize=None):
    """Record an explicit receipt or a distinct answer. Retried deliveries never reopen a question."""
    require(text(key) and text(by) and len(by) <= 150, "请核对问题和接收人")
    channel = "studio" if authorize else "local"
    payload = {"by": by, "shared": shared, "channel": channel}
    case = "ack"
    if reply is not None:
        require(isinstance(request, str) and re.fullmatch("[a-zA-Z0-9_.-]{1,100}", request)
                and text(reply) and len(reply) <= 4000
                and all(type(v) is bool for v in (unknown, simulated, shared)), "请核对请求编号、答复和范围")
        payload.update(text=reply.strip(), unknown=unknown, simulated=simulated, shared=shared)
        case = "reply"
    event = case + "-" + fingerprint([channel, by, request if reply is not None else [key, shared]])
    with _transaction(s, write=True) as db:
        if authorize:
            authorize()
        item = _entries(db, question=key)[1].get(key)
        repeated = db.execute("SELECT 1 FROM events WHERE id=?", (event,)).fetchone()
        inquiry = study_inquiry.read(s) if item and item["origin"] == "inquiry" else None
        require(item and (repeated or _validity(s, inquiry)(item)), "问题已更新，请刷新查看当前版本")
        _append(db, event, key, case, payload)
        if authorize:
            authorize()
    return {"id": event, "saved": True, "applied": False}


def confirm(s, child, decision, reply_id, plan, by, *, trial_only=False):
    """An explicit, plan-bound human handoff. Never match a different question by its wording."""
    from . import interview

    require(text(by) and fingerprint(child.verified_turn("interview")) == plan, "正式访谈已更新，请重新确认")
    with _transaction(s, write=True) as db:
        pairs = [(item, reply) for item in _entries(db)[1].values() for reply in item["replies"]
                 if reply["id"] == reply_id and not reply["unknown"]]
        require(len(pairs) == 1, "请选取一条可确认的答复")
        item, reply = pairs[0]
        require(item["origin"] == "preview" and reply["shared"], "只能确认已同意共享的阶段访谈答复")
        if (child.path / "responses.json").is_file():
            entries = child.get("responses")
            for entry in entries:
                if entry.get("origin", {}).get("reply") == reply_id:
                    require(entry["plan"] == plan and entry["decision"] == decision
                            and entry["by"] == by and entry.get("trialOnly", False) == trial_only,
                            "该答复已用于其他判断、访谈或试验范围")
                    return entries
        return interview.record(child, decision, interview.NOTE, reply["text"], simulated=reply["simulated"],
                                by=by, trial_only=trial_only, origin={"reply": reply_id, "by": reply["by"],
                                               "channel": reply["channel"], "question": item["id"]})
