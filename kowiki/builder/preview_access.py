"""Named, revocable access to one private conversational trial. No draft or project grant."""

from __future__ import annotations

import json

from ..ontology import require
from ..workspace import agent_host, providers
from ..workspace.store import Forbidden, encode, now, uid
from . import bridge, gates, runs
from . import repository as repo


def _enabled(team):
    return bridge.enabled({"team": team}) and providers.team_runs_enabled(team)


def _eligible(s):
    return bool(
        s.get("runtime")
        and s.get("connector")
        and not s.get("lab")
        and s["status"] == "draft"
        and not s.get("simulationOnly")
        and _enabled(s["team"])
    )


def _members(db, team):
    return [
        r["name"]
        for r in db.execute(
            """SELECT u.name,u.projects FROM users u JOIN passwords p ON p.name=u.name
        WHERE u.role='user' AND u.token LIKE 'password:%' ORDER BY u.name"""
        )
        if team in json.loads(r["projects"])
    ]


def controls(db, s):
    if s.get("lab"):
        return None
    rows = [
        dict(row)
        for row in db.execute(
            """SELECT id,member,rev,created FROM build_previews
            WHERE agent=? AND team=? AND revoked IS NULL ORDER BY created DESC""",
            (s["id"], s["team"]),
        )
    ]
    current = {row["member"] for row in rows if row["rev"] == s["rev"]}
    candidates = (
        [name for name in _members(db, s["team"]) if name not in current]
        if _eligible(s)
        else []
    )
    return {"members": candidates, "active": rows} if rows or candidates else None


def listing(db, actor, lab):
    if lab or actor.role != "user":
        return []
    return [
        {
            "id": r["agent"],
            "version": r["id"],
            "name": r["label"],
            "rev": r["rev"],
            "canConverse": True,
        }
        for r in db.execute(
            """SELECT id,agent,team,rev,label FROM build_previews
           WHERE member=? AND revoked IS NULL ORDER BY created DESC""",
            (actor.name,),
        )
        if r["team"] in repo.teams(actor) and _enabled(r["team"])
    ]


def resolve(store, db, b, actor, lab):
    actor.check("user")
    row = db.execute(
        """SELECT * FROM build_previews WHERE id=? AND agent=? AND member=? AND revoked IS NULL""",
        (b["version"], b["id"], actor.name),
    ).fetchone()
    if (
        lab
        or not row
        or row["team"] not in repo.teams(actor)
        or not _enabled(row["team"])
    ):
        raise Forbidden("没有当前试用权限，或授权已收回")
    payload = json.loads(store.blob(row["id"], row["asset"]))
    require(
        payload["id"] == b["id"]
        and payload["team"] == row["team"]
        and not payload["lab"]
        and not payload.get("ontologyLock")
        and not payload.get("simulationOnly"),
        "试用快照与授权范围不一致",
    )
    return {**payload, "previewRev": row["rev"], "rev": row["rev"]}, row["id"], payload


def change(store, b, actor, lab, reauthorize):
    actor.check("developer")
    require(not lab and b.get("confirmed") is True, "请确认试用授权范围")
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("授权已改变")
        s = repo.load(db, b["id"], actor, lab)
        require(
            type(b.get("rev")) is int and s["rev"] == b["rev"],
            "当前草稿已变化，请重新确认",
        )
        if b.get("action") == "revoke":
            cursor = db.execute(
                """UPDATE build_previews SET revoked=?,revoked_by=?
                WHERE id=? AND agent=? AND team=? AND revoked IS NULL""",
                (now(), actor.name, b.get("key"), s["id"], s["team"]),
            )
            require(cursor.rowcount == 1, "试用授权已收回或不存在")
            return {"message": "已收回试用权限"}
        member = b.get("member")
        require(
            b.get("action") == "invite"
            and _eligible(s)
            and member in (controls(db, s) or {}).get("members", []),
            "请选择尚未获此版本授权的同团队用户",
        )
        gates._check_inputs(s["items"])
        payload = runs.snapshot(s)
        # Only the run definition and non-reversible blocking keys, never DORA or examples.
        for row in [*s["docs"].values(), *s.get("retired", [])]:
            if row["use"] == "blind":
                payload["inputGuards"].append(
                    {
                        "purpose": "sealed",
                        **{
                            k: row[k]
                            for k in ("sha", "content", "equivalents")
                            if k in row
                        },
                    }
                )
        if agent_host._package_for(store, payload)["status"] != "trial":
            raise Forbidden("只能开放指定的试用快照")
        key = uid("preview")
        db.execute(
            "INSERT INTO build_previews VALUES(?,?,?,?,?,?,?,?,?,NULL,NULL)",
            (
                key,
                s["id"],
                s["team"],
                member,
                s["rev"],
                s["name"],
                actor.name,
                now(),
                store.put(key, encode(payload).encode()),
            ),
        )
        return {"message": "已开放指定草稿，后续修订不会自动共享", "key": key}
