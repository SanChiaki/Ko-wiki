"""Private, optional research. These records never become build or execution state."""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent.authoring import progressive
from ..ontology import require
from ..sources import fingerprint
from .store import Forbidden, encode, now, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS learning_proposals(
  id TEXT PRIMARY KEY, audience TEXT NOT NULL, agent TEXT NOT NULL, rev INTEGER NOT NULL,
  packet TEXT NOT NULL, identity TEXT NOT NULL, selection TEXT NOT NULL, result TEXT NOT NULL,
  state TEXT NOT NULL, created TEXT NOT NULL, change_id TEXT UNIQUE, report TEXT,
  UNIQUE(audience, packet, identity));
CREATE TABLE IF NOT EXISTS withdrawn_run_grants(
  run_id TEXT PRIMARY KEY, generation INTEGER NOT NULL);
"""


def withdrawn(db, run):
    """Invalidate outstanding pointers even when the same run is shared again immediately."""
    db.execute("""INSERT INTO withdrawn_run_grants VALUES(?,1)
                  ON CONFLICT(run_id) DO UPDATE SET generation=generation+1""", (run,))


def run_basis(db, run, row):
    epoch = db.execute("SELECT generation FROM withdrawn_run_grants WHERE run_id=?", (run,)).fetchone()
    return fingerprint([run, row["file_rev"], row["shared"], epoch[0] if epoch else 0])


def audience(s, actor):
    return fingerprint([s["team"], s["id"], s["lab"], actor.name, "private-learning"])


def save(db, s, actor, selection, result):
    """Keep pointers and the model's private proposal. Never copy a conversation or validation report."""
    who = audience(s, actor)
    key = fingerprint({k: v for k, v in result.items() if k != "output"})
    db.execute("""INSERT INTO learning_proposals
        (id,audience,agent,rev,packet,identity,selection,result,state,created)
        VALUES(?,?,?,?,?,?,?,?,?,?) ON CONFLICT(audience,packet,identity) DO NOTHING""",
        (uid("proposal"), who, s["id"], s["rev"], result["packet"], key,
         encode(selection), encode(result), "private", now()))
    row = db.execute("SELECT id,state FROM learning_proposals WHERE audience=? AND packet=? AND identity=?",
                     (who, result["packet"], key)).fetchone()
    return {"proposal": row["id"], "state": row["state"], "status": result["status"]}


def private(db, s, actor, key):
    require(type(key) is str and key, "请选择个人提议")
    row = db.execute("""SELECT * FROM learning_proposals
                        WHERE id=? AND audience=? AND agent=? AND state='private'""",
                     (key, audience(s, actor), s["id"])).fetchone()
    if not row:
        raise Forbidden("没有可用的私人提议")
    return {**dict(row), "selection": json.loads(row["selection"]), "result": json.loads(row["result"])}


def close(db, s, actor, key, *, change=None, report=None):
    require(type(key) is str and key, "请选择个人提议")
    state = "submitted" if change else "dismissed"
    update = db.execute("""UPDATE learning_proposals SET state=?,change_id=?,report=?
                           WHERE id=? AND audience=? AND agent=? AND state='private'""",
                        (state, change, report, key, audience(s, actor), s["id"]))
    if update.rowcount != 1:
        raise Forbidden("没有可用的私人提议")
    return {"proposal": key, "state": state}


def reader(reference, *, pin, record, refresh):
    """Read an optional trial projection, with no cached grant.

    The trusted host's refresh(target, study, key) must check the actual recipient,
    source revisions, purpose and current quote OR interpretation rights. Return
    the current (packet, proposal) or None on withdrawal, never model-supplied data.
    A withheld optional reference is distinct from a corrupt reply or a revoked tool.
    """
    require(callable(refresh) and type(reference) is dict and type(record) is dict
            and type(reference.get("target")) is dict and fingerprint(reference) == pin
            and reference["target"].get("study") == fingerprint(record)
            and {"study", "key", "display"} <= record.keys()
            and record["display"] == reference.get("display"), "请核对这次试做的展示授权")
    target, item = deepcopy(reference["target"]), deepcopy(record)

    def read(query):
        require(type(query) is dict and type(query.get("step")) is int and query["step"] >= 2
                and query == {**target, "pin": pin, "step": query["step"]}, "请核对授权对象与轮次")
        current = refresh(deepcopy(target), item["study"], item["key"])
        if current is None:
            return None
        fresh = progressive.offer(*current, pin=item["study"], key=item["key"])
        require(fresh == item, "原授权依据已变更，请重新核对")
        return {"target": deepcopy(target), "display": fresh["display"]}

    return read
