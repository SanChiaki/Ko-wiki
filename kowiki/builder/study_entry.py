"""Workspace-side landing for a Harness Agent, including an ordinary Studio restart."""

from ..ontology import require
from ..workspace.store import now
from . import repository as repo


def register(store, study):
    """Host-side registration only. Don't invent a developer or import any original."""
    key = study.agent["id"]
    repo.initialize(store)
    with store.connection(write=True) as db:
        prior = db.execute("SELECT receipt FROM pending_studies WHERE agent=?", (key,)).fetchone()
        linked = db.execute(
            "SELECT json_extract(data,'$.harnessStudy') FROM builds WHERE id=? AND rev=1", (key,)
        ).fetchone()
        if prior or linked:
            require((prior or linked)[0] == study.key, "该 Agent 标识已登记到其他目录或团队")
        else:
            db.execute("INSERT INTO pending_studies VALUES(?,?,?,?,?,?)",
                       (key, str(study.root), study.team, study.name, study.key, now()))
    return {"id": key, "name": study.name, "team": study.team, "linked": True}


def pending(db, actor, lab):
    if not lab and actor.role == "developer":
        for row in db.execute("SELECT * FROM pending_studies ORDER BY rowid DESC"):
            if row["team"] in repo.teams(actor):
                yield row


def cards(db, actor, lab):
    from ..agent.definition import FORMAT

    for row in pending(db, actor, lab):
        yield {"runtime": FORMAT, "id": row["agent"], "team": row["team"], "name": row["name"], "time": row["created"],
               "actor": "Harness", "rev": 0, "status": "draft", "mode": "grow", "version": "1.0.0",
               "learning": True, "tracking": True}


def activate(store, key, actor, lab, reauthorize):
    from .handoff import Study

    with store.connection() as db:
        row = next((p for p in pending(db, actor, lab) if p["agent"] == key), None)
    if row:
        study = Study(row["root"], row["team"], row["name"])
        require(study.live and study.key == row["receipt"] and study.agent["id"] == key,
                "接入前学习登记已改变，请核实学习目录")
        study.open(store, actor, lab, reauthorize)


def landing(store, actor, lab):
    """Only a developer can land on a learning draft. Explicit URLs still take precedence."""
    if actor.role != "developer" or not repo.teams(actor):
        return None
    repo.initialize(store)
    with store.connection() as db:
        row = next(pending(db, actor, lab), None)
        if row:
            return row["agent"]
        for row in db.execute(
            """SELECT b.team,b.id FROM build_studies l JOIN builds b ON b.id=l.agent AND b.rev=l.rev
               WHERE b.lab=? AND json_type(b.data,'$.learning') IS NOT NULL ORDER BY l.rowid DESC""", (lab,)
        ):
            if row["team"] in repo.teams(actor):
                return row["id"]
