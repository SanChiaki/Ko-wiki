"""Private, append-only records of conversations held in Studio. No model or process here."""

from __future__ import annotations

import json

from ..ontology import require
from ..workspace.store import Forbidden, encode, now, uid

SCHEMA = """
    CREATE TABLE IF NOT EXISTS build_talks(
        id TEXT PRIMARY KEY, agent TEXT NOT NULL, lab INTEGER NOT NULL, owner TEXT NOT NULL,
        kind TEXT NOT NULL, report TEXT, title TEXT NOT NULL, state TEXT NOT NULL, reason TEXT NOT NULL,
        created TEXT NOT NULL, updated TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS build_talks_owner ON build_talks(agent, lab, owner, updated);
    CREATE TABLE IF NOT EXISTS build_talk_events(
        talk TEXT NOT NULL, n INTEGER NOT NULL, time TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL,
        PRIMARY KEY(talk, n));
"""
PAGE = 200


def create(db, s, actor, kind, report, title):
    key, stamp = uid("talk"), now()
    db.execute("INSERT INTO build_talks VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (key, s["id"], int(s["lab"]), actor.name, kind, report, title, "idle", "", stamp, stamp))
    return find(db, s, actor, key)


def find(db, s, actor, key):
    """Only its owner can open a conversation, and only while the Agent itself is open to them."""
    require(isinstance(key, str) and key, "请选择一次对话")
    row = db.execute("SELECT * FROM build_talks WHERE id=? AND agent=? AND lab=? AND owner=?",
                     (key, s["id"], int(s["lab"]), actor.name)).fetchone()
    if not row:
        raise Forbidden("找不到你的这次对话")
    return dict(row)


def listed(db, s, actor):
    return [dict(r) for r in db.execute(
        "SELECT * FROM build_talks WHERE agent=? AND lab=? AND owner=? ORDER BY updated DESC, id LIMIT 30",
        (s["id"], int(s["lab"]), actor.name))]


def add(db, key, kind, /, **data):
    db.execute("""INSERT INTO build_talk_events SELECT ?, COALESCE(MAX(n),0)+1, ?, ?, ? FROM build_talk_events WHERE talk=?""",
               (key, now(), kind, encode(data), key))


def mark(db, key, state, reason=""):
    db.execute("UPDATE build_talks SET state=?, reason=?, updated=? WHERE id=?", (state, reason, now(), key))


def events(db, key, after=0, kinds=(), limit=-1):
    clause = f" AND kind IN ({','.join('?' * len(kinds))})" if kinds else ""
    return [{"n": r["n"], "time": r["time"], "kind": r["kind"], **json.loads(r["data"])} for r in db.execute(
        f"SELECT * FROM build_talk_events WHERE talk=? AND n>?{clause} ORDER BY n LIMIT ?", (key, after, *kinds, limit))]


def spoken(db, key):
    """The expert's own words: what they typed, and the options they chose."""
    words = []
    for row in events(db, key, kinds=("user", "answer")):
        words += [row["text"]] if row["kind"] == "user" else [
            v for a in row["answers"] for v in (*a["selected"], a.get("custom", "")) if v]
    return words


def open_question(db, key):
    """A question stays answerable after its process ends, until the expert says something else."""
    last = events(db, key, kinds=("question", "answer", "user"))
    return last[-1] if last and last[-1]["kind"] == "question" else None
