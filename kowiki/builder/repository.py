"""Shared workspaces. Revisions and releases are append-only, scoped to one team."""

from __future__ import annotations

import json
from functools import lru_cache

from ..ontology import require
from ..registry import identifier
from ..sources import fingerprint
from ..workspace import ROLES, learning
from ..workspace.store import Conflict, Forbidden, Store, encode, now, short, uid
from . import case_offers, feedback, talks


@lru_cache(maxsize=32)
def initialize(store):
    with store.connection() as db:
        db.executescript(feedback.SCHEMA)
        db.executescript(case_offers.SCHEMA)
        db.executescript(learning.SCHEMA)
        db.executescript(talks.SCHEMA)
        db.executescript("""
            CREATE TABLE IF NOT EXISTS builds(
                id TEXT NOT NULL, rev INTEGER NOT NULL, team TEXT NOT NULL, lab INTEGER NOT NULL,
                actor TEXT, time TEXT, event TEXT, hash TEXT NOT NULL, data TEXT NOT NULL,
                PRIMARY KEY(id, rev));
            CREATE INDEX IF NOT EXISTS builds_team ON builds(team, lab, id, rev);
            CREATE TABLE IF NOT EXISTS pending_studies(
                agent TEXT PRIMARY KEY, root TEXT NOT NULL, team TEXT NOT NULL, name TEXT NOT NULL,
                receipt TEXT NOT NULL, created TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS build_studies(
                agent TEXT PRIMARY KEY, root TEXT NOT NULL, scope TEXT NOT NULL, rev INTEGER NOT NULL,
                head TEXT, progress TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS editions(
                id TEXT NOT NULL, version TEXT NOT NULL, team TEXT NOT NULL, lab INTEGER NOT NULL,
                rev INTEGER, actor TEXT, time TEXT, hash TEXT NOT NULL, data TEXT NOT NULL,
                PRIMARY KEY(id,version));
            CREATE TABLE IF NOT EXISTS upgrade_previews(
                project TEXT, actor TEXT, rev INTEGER, target TEXT, proof TEXT, asset TEXT,
                PRIMARY KEY(project,actor,target));
            CREATE TABLE IF NOT EXISTS build_previews(
                id TEXT PRIMARY KEY, agent TEXT NOT NULL, team TEXT NOT NULL, member TEXT NOT NULL,
                rev INTEGER NOT NULL, label TEXT NOT NULL, owner TEXT NOT NULL, created TEXT NOT NULL,
                asset TEXT NOT NULL, revoked TEXT, revoked_by TEXT);
            CREATE UNIQUE INDEX IF NOT EXISTS active_preview ON build_previews(agent,member,rev)
                WHERE revoked IS NULL;
            CREATE TABLE IF NOT EXISTS build_conversations(
                id TEXT NOT NULL, agent TEXT NOT NULL, lab INTEGER NOT NULL, owner TEXT NOT NULL,
                version TEXT NOT NULL, serial INTEGER NOT NULL, updated TEXT NOT NULL, name TEXT NOT NULL, base INTEGER NOT NULL,
                asset TEXT NOT NULL, PRIMARY KEY(id, serial));
            CREATE TABLE IF NOT EXISTS project_conversations(
                project TEXT NOT NULL, owner TEXT NOT NULL, serial INTEGER NOT NULL,
                rev INTEGER NOT NULL, data TEXT NOT NULL, PRIMARY KEY(project, owner, serial));
            CREATE TABLE IF NOT EXISTS build_suggestions(
                id TEXT PRIMARY KEY, agent TEXT NOT NULL, team TEXT NOT NULL, lab INTEGER NOT NULL,
                version TEXT NOT NULL, submitted TEXT NOT NULL, data TEXT NOT NULL,
                status TEXT NOT NULL, resolved TEXT);
            CREATE INDEX IF NOT EXISTS suggestion_agent ON build_suggestions(agent, team, lab, status);
            CREATE INDEX IF NOT EXISTS build_conversations_owner
                ON build_conversations(agent, lab, owner, id, serial);
            CREATE TABLE IF NOT EXISTS build_interview_threads(
                id TEXT PRIMARY KEY, agent TEXT NOT NULL, lab INTEGER NOT NULL, owner TEXT NOT NULL,
                version TEXT NOT NULL, focus TEXT NOT NULL, decision TEXT NOT NULL,
                state TEXT NOT NULL, updated TEXT NOT NULL, base INTEGER NOT NULL);
            CREATE INDEX IF NOT EXISTS build_interview_owner
                ON build_interview_threads(agent,lab,owner,version,focus);
            CREATE TABLE IF NOT EXISTS build_assessment_threads(
                id TEXT PRIMARY KEY, benchmark TEXT NOT NULL, finding INTEGER NOT NULL);
            CREATE TABLE IF NOT EXISTS build_conversation_outputs(
                thread TEXT PRIMARY KEY, interview TEXT);
            CREATE TABLE IF NOT EXISTS build_runs(
                id TEXT PRIMARY KEY, thread TEXT NOT NULL, serial INTEGER NOT NULL,
                file_rev INTEGER NOT NULL, pages INTEGER NOT NULL, shared TEXT, attempt TEXT, created TEXT,
                UNIQUE(thread, file_rev));
            CREATE TABLE IF NOT EXISTS build_activity(
                id TEXT NOT NULL, actor TEXT NOT NULL, time INTEGER, step INTEGER, PRIMARY KEY(id,actor));
        """)
        # An early run index stored only a pointer to a conversation turn. Leave
        # its timestamps unset for scoped recovery when that history is opened.
        missing = "SELECT 1 FROM pragma_table_info('build_runs') WHERE name='created'"
        if not db.execute(missing).fetchone():
            db.execute("BEGIN IMMEDIATE")
            if not db.execute(missing).fetchone():
                db.execute("ALTER TABLE build_runs ADD COLUMN created TEXT")


def teams(actor):
    return [k for k in actor.projects if k.startswith("team-") and len(k) > 5]


def members(db, team):
    return [
        {"name": r["name"], "role": r["role"]}
        for r in db.execute(
            """SELECT name,projects,role FROM users
               WHERE token LIKE 'lab:%' OR name IN (SELECT name FROM passwords)
               ORDER BY name"""
        )
        if team in json.loads(r["projects"]) and r["role"] == "developer"
    ]


def access(actor, team):
    if team not in teams(actor) or actor.role not in ROLES:
        raise Forbidden("需使用已获团队授权的账号")


def load(db, key, actor, lab, rev=None):
    actor.check("developer")
    identifier(key)
    suffix = "" if rev is None else " AND rev=?"
    row = db.execute(
        f"SELECT * FROM builds WHERE id=? AND lab=?{suffix} ORDER BY rev DESC LIMIT 1",
        (key, lab) if rev is None else (key, lab, rev),
    ).fetchone()
    if not row:
        raise Forbidden("找不到这个团队的构建记录")
    access(actor, row["team"])
    s = json.loads(row["data"])
    require(
        fingerprint(s) == row["hash"]
        and s["id"] == key
        and s["team"] == row["team"]
        and s["lab"] == bool(lab)
        and s["rev"] == row["rev"],
        "构建快照校验失败",
    )
    return s


def history(db, s):
    return [
        dict(r)
        for r in db.execute(
            "SELECT rev,time,actor,event FROM builds WHERE id=? ORDER BY rev DESC LIMIT 100", (s["id"],)
        )
    ]


def presence(db, s, actor, step):
    db.execute(
        "INSERT OR REPLACE INTO build_activity VALUES(?,?,CAST(strftime('%s','now') AS INTEGER),?)",
        (s["id"], actor.name, max(-1, min(5, int(step)))),
    )
    return [
        dict(r)
        for r in db.execute(
            "SELECT actor,step FROM build_activity WHERE id=? AND time>=CAST(strftime('%s','now') AS INTEGER)-40 ORDER BY actor",
            (s["id"],),
        )
    ]


def save(db, s, actor, event):
    s["rev"] += 1
    db.execute(
        "INSERT INTO builds VALUES(?,?,?,?,?,?,?,?,?)",
        (
            s["id"],
            s["rev"],
            s["team"],
            s["lab"],
            actor.name,
            now(),
            short(event, 500),
            fingerprint(s),
            encode(s),
        ),
    )


def edition(db, actor, lab, key, version):
    row = db.execute(
        "SELECT * FROM editions WHERE id=? AND version=? AND lab=?", (key, version, lab)
    ).fetchone()
    if not row:
        raise Forbidden("找不到可用版本")
    access(actor, row["team"])
    payload = json.loads(row["data"])
    require(
        fingerprint(payload) == row["hash"]
        and payload["id"] == key
        and payload["version"] == version
        and payload["team"] == row["team"]
        and payload["lab"] == bool(lab),
        "发布内容校验失败",
    )
    return payload


def published_build(db, actor, lab, key, version):
    """Check the same projection that was sealed, including derived guards and style."""
    from . import runs

    actor.check("developer")
    payload = edition(db, actor, lab, key, version)
    rev = db.execute("SELECT rev FROM editions WHERE id=? AND version=?", (key, version)).fetchone()["rev"]
    s = load(db, key, actor, lab, rev)
    require(
        s["status"] == "published"
        and s["published"]["hash"] == fingerprint(payload)
        and runs.snapshot(s) == payload,
        "定版记录不一致",
    )
    return payload, s


def published_record(db, actor, lab, key, version):
    """Inspect the revision sealed at publish time, including after a later fork."""
    payload, s = published_build(db, actor, lab, key, version)
    rev = s["rev"]
    report = s["validation"]
    return {
        **payload,
        "rev": rev,
        "release": s["published"],
        "approval": s["approval"],
        "submission": s["submission"],
        "witness": s["witness"],
        "deliveryDefinition": payload.get("delivery"),
        "delivery": report["delivery"],
        "ontology": report["ontology"],
        "changes": [
            {
                "title": v["after"]["title"],
                "by": v["by"],
                "checked": v["review"]["by"],
                "why": v["why"],
                "interview": bool(v["interview"]),
            }
            for v in s["changes"].values()
            if v["status"] == "merge"
        ],
    }


def publish(db, s, actor, payload):
    db.execute(
        "INSERT INTO editions VALUES(?,?,?,?,?,?,?,?,?)",
        (
            s["id"],
            s["version"],
            s["team"],
            s["lab"],
            s["rev"] + 1,
            actor.name,
            now(),
            fingerprint(payload),
            encode(payload),
        ),
    )


def directory(db, actor, lab):
    records = []
    releases = []
    for team in teams(actor):
        if actor.role == "developer":
            rows = db.execute(
                """SELECT b.id,b.rev,b.actor,b.time,b.team,json_extract(b.data,'$.name') name,
                json_extract(b.data,'$.version') version,json_extract(b.data,'$.status') status,
                json_extract(b.data,'$.mode') mode, json_extract(b.data,'$.runtime') runtime,
                json_extract(b.data,'$.connector.id') connector,
                json_type(b.data,'$.learning') IS NOT NULL learning,
                EXISTS(SELECT 1 FROM build_studies WHERE agent=b.id AND rev=b.rev) tracking
                FROM builds b JOIN (SELECT id,max(rev) rev FROM builds WHERE team=? AND lab=? GROUP BY id) c
                ON b.id=c.id AND b.rev=c.rev""",
                (team, lab),
            )
            records.extend(map(dict, rows))
        rows = db.execute(
            """SELECT id,version,team,actor,time,hash,json_extract(data,'$.name') name,
                    json_extract(data,'$.contract') contract,json_extract(data,'$.intake') intake,
                    json_extract(data,'$.ontologyLock') ontology, json_extract(data,'$.connector.id') component,
                    json_extract(data,'$.mode') mode, json_extract(data,'$.runtime') runtime,
                    json_extract(data,'$.wiki.version') wikiVersion,
                    json_extract(data,'$.wiki') wiki,
                    json_extract(data,'$.outputPolicy.formats') requiredFormats
                    FROM editions WHERE team=? AND lab=? ORDER BY rowid DESC""",
            (team, lab),
        )
        for row in rows:
            releases.append(
                {
                    **dict(row),
                    "wiki": json.loads(row["wiki"]) if row["wiki"] else None,
                    "contract": json.loads(row["contract"]),
                    "intake": json.loads(row["intake"]),
                    "requiredFormats": json.loads(row["requiredFormats"]) if row["requiredFormats"] else [],
                    "ontology": json.loads(row["ontology"]) if row["ontology"] else None,
                }
            )
    return {
        "teams": teams(actor),
        "actor": actor.name,
        "role": actor.role,
        "lab": bool(lab),
        "agents": sorted(records, key=lambda x: x["time"], reverse=True),
        "releases": releases,
    }


def new_draft(b, actor, lab):
    """Prepare an authorized draft. Its first revision is saved only once it is complete."""
    actor.check("developer")
    team = b["team"]
    access(actor, team)
    name = short(b.get("name"), 64)
    s = {
        "id": uid("agent"),
        "team": team,
        "name": name,
        "version": "1.0.0",
        "lab": bool(lab),
        "rev": 0,
        "creator": actor.name,
        "contract": {},
        "status": "draft",
        "docs": {},
        "studies": {},
        "items": {},
        "changes": {},
        "issues": {},
        "tasks": {},
        "attempts": [],
        "participants": [actor.name],
        "notes": [],
        "reviews": [],
        "retired": [],
        "contractRev": 0,
    }
    if b.get("mode") == "grow":
        s["mode"] = "grow"
        s["ownLine"] = True
        from ..agent.definition import FORMAT

        runtime = b.get("runtime", FORMAT)
        from ..workspace.applications import current
        require(
            runtime == FORMAT or (runtime == "adaptive-delivery/1" and current().legacy_builds),
            "新建学习任务需使用独立 Agent 运行协议",
        )
        if runtime == FORMAT:
            s["runtime"] = runtime
    else:
        require(not b.get("runtime"), "预置组件无法导出为自主 Agent")
    return s


def create(db, b, actor, lab):
    s = new_draft(b, actor, lab)
    save(db, s, actor, "创建空白 Agent")
    return s


def only_new_own_projects(db, before, current):
    """A concurrent creation may append private project IDs to the same signed-in user."""
    if (not isinstance(current, type(before)) or current.name != before.name or current.role != before.role
            or current.projects[:len(before.projects)] != before.projects):
        return False
    added = current.projects[len(before.projects):]
    return bool(added) and all(
        pid.startswith("project-") and db.execute(
            "SELECT 1 FROM versions WHERE project=? AND rev=1 AND actor=?", (pid, before.name)
        ).fetchone() for pid in added
    )


def attach_project(db, project, actor):
    """Creation and the private project grant must commit together."""
    row = db.execute("SELECT projects,role FROM users WHERE name=?", (actor.name,)).fetchone()
    require(row and row["role"] == actor.role, "账号授权已变更，重新登录后再试")
    projects = json.loads(row["projects"])
    projects.append(project["id"])
    db.execute("UPDATE users SET projects=? WHERE name=?", (encode(projects), actor.name))
    title = "升级另建工作稿" if project.get("upgradedFrom") else "从已发布 Agent 新建工作稿"
    if project["selection"].get("trialRev"):
        title = "开发者试做 · 未发布"
    Store._insert(db, project, actor.name, title)


def changed():
    raise Conflict("同一项或其依据刚被更新。已保留你的填写，请先对照最新内容。")
