"""Team-scoped immutable catalogues and explicit, revocable grants per published Agent."""

import json
import secrets

from ..agent.catalog import Catalog, assertions
from ..ontology import require
from ..sources import fingerprint
from .accounts import Forbidden

SCHEMA = """
CREATE TABLE IF NOT EXISTS shared_catalogs(
  team TEXT, lab INTEGER, id TEXT, version TEXT, digest TEXT, snapshot TEXT, actor TEXT, time TEXT,
  PRIMARY KEY(team,lab,id,version), UNIQUE(team,lab,digest));
CREATE TABLE IF NOT EXISTS catalog_grants(
  team TEXT, lab INTEGER, release TEXT, agent TEXT, digest TEXT, active INTEGER, actor TEXT, time TEXT);
CREATE TABLE IF NOT EXISTS catalog_manual_reviews(
  token TEXT PRIMARY KEY, team TEXT, lab INTEGER, release TEXT, digest TEXT, actor TEXT,
  review TEXT, previewed TEXT, approved TEXT);
CREATE INDEX IF NOT EXISTS catalog_lookup ON catalog_grants(team,lab,release,digest);
"""


def _team(actor, team):
    if not actor or team not in actor.projects:
        raise Forbidden("读取共享目录需要当前团队授权")
    actor.check("developer", "user")


def _grant(db, team, lab, release, digest):
    return db.execute(
        "SELECT agent,active FROM catalog_grants WHERE team=? AND lab=? AND release=? AND digest=? "
        "ORDER BY rowid DESC LIMIT 1", (team, lab, release, digest)
    ).fetchone()


def choices(db, actor, team, lab, release, *, manage=False):
    _team(actor, team)
    if manage:
        actor.check("developer")
    rows = db.execute(
        "SELECT id,version,digest,actor,time,json_array_length(snapshot,'$.entries') size "
        "FROM shared_catalogs WHERE team=? AND lab=? ORDER BY rowid DESC", (team, lab)
    )
    result = []
    for row in rows:
        grant = _grant(db, team, lab, release, row["digest"])
        active = bool(grant and grant["active"])
        if manage or active:
            result.append(dict(row, active=active))
    return result


def _load(db, team, lab, digest):
    row = db.execute("SELECT * FROM shared_catalogs WHERE team=? AND lab=? AND digest=?",
                     (team, lab, digest)).fetchone()
    require(row, "找不到此团队的目录版本")
    snapshot = json.loads(row["snapshot"])
    require(fingerprint(snapshot) == digest and snapshot["id"] == row["id"] and
            snapshot["version"] == row["version"], "共享目录内容与发布摘要不符")
    return snapshot


def review(db, actor, release, spec, request, *, candidate=None, excluded=(), manual=None):
    """A preview authorizes nothing. Confirm the same data and version in one transaction."""
    from .store import encode, now

    actor.check("developer")
    team, lab = release["team"], release["lab"]
    _team(actor, team)
    key = fingerprint(release)
    digest = fingerprint(candidate) if candidate is not None else request["digest"]
    grant = _grant(db, team, lab, key, digest)
    active = bool(grant and grant["active"])
    revoke = request["op"] == "catalogRevoke"
    require("manualId" not in request or manual is not None, "缺少手册审核依据")
    if revoke:
        require(active and request.get("checked") is True and candidate is None, "请确认撤销已授权的目录")
    else:
        data = candidate if candidate is not None else _load(db, team, lab, digest)
        directory = Catalog(data, digest, spec)
        require(not any(f["source"] in excluded for row in data["entries"]
                        for group in row["facts"].values() for f in assertions(group)),
                "不能将项目、试做或验收材料用于共享目录")
        proof = fingerprint([actor.name, key, directory.lock])
        if request["op"] == "catalogPreview":
            require(not (active and candidate is not None), "该版本已授权，请直接查看已有目录")
            if manual:
                proof = secrets.token_hex(24)
                db.execute("INSERT INTO catalog_manual_reviews VALUES(?,?,?,?,?,?,?,?,NULL)",
                           (proof, team, lab, key, digest, actor.name, encode(manual), now()))
            return {"snapshot": data, "proof": proof, "digest": digest, "active": active}
        if manual:
            proof = request.get("proof")
            require(isinstance(proof, str) and db.execute(
                "UPDATE catalog_manual_reviews SET approved=? WHERE token=? AND team=? AND lab=? AND release=? "
                "AND digest=? AND actor=? AND review=? AND approved IS NULL",
                (now(), proof, team, lab, key, digest, actor.name, encode(manual))
            ).rowcount == 1, "候选或审核内容有变化，请重新预览")
        require(request["op"] == "catalogPublish" and request.get("checked") is True
                and request.get("proof") == proof, "请先复核相同版本与完整的规格内容")
        require(not active, "该目录已授权")
        if candidate is not None:
            require(not db.execute(
                "SELECT 1 FROM shared_catalogs WHERE team=? AND lab=? AND id=? AND version=?",
                (team, lab, data["id"], data["version"])
            ).fetchone(), "已有同名版本，请选择已发布目录或使用新版本")
            db.execute("INSERT INTO shared_catalogs VALUES(?,?,?,?,?,?,?,?)",
                       (team, lab, data["id"], data["version"], digest, encode(data), actor.name, now()))
    db.execute("INSERT INTO catalog_grants VALUES(?,?,?,?,?,?,?,?)",
               (team, lab, key, spec["digest"], digest, int(not revoke), actor.name, now()))
    return {"digest": digest, "active": not revoke}


def _require_grant(db, actor, team, lab, release, agent, digest):
    _team(actor, team)
    grant = _grant(db, team, lab, release, digest)
    if not (grant and grant["active"] and grant["agent"] == agent):
        raise Forbidden("共享实例目录未授权或已撤销，不能用于此版本")


def authorized(db, actor, team, lab, release, agent, digest):
    _require_grant(db, actor, team, lab, release, agent, digest)
    return {"catalog": _load(db, team, lab, digest), "catalog_pin": digest}


def check_project(db, actor, project):
    sel = project["selection"]
    lock = sel.get("catalog")
    require(lock == project.get("deliveryPlan", {}).get("catalog") == project.get("agentRun", {}).get("catalog"),
            "工作稿、运行与项目锁定的共享目录不一致")
    if lock:
        _require_grant(db, actor, sel["team"], project["demo"], sel["releaseHash"],
                       sel["agentDigest"], lock["digest"])


def resume(db, actor, project):
    check_project(db, actor, project)
    sel = project["selection"]
    if not sel.get("catalog"):
        return {}
    digest = sel["catalog"]["digest"]
    return {"catalog": _load(db, sel["team"], project["demo"], digest), "catalog_pin": digest}
