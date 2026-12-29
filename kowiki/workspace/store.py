"""A workspace is a set of isolated, append-only project revisions and private assets."""

from __future__ import annotations

import json
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from ..agent.artifacts.scene import short
from ..ontology import require
from ..registry import digest, identifier, write_once
from ..source_catalog import Attachment
from ..sources import fingerprint
from . import accounts, catalogs, center
from .accounts import Actor, Forbidden

__all__ = [
    "Actor",
    "Conflict",
    "Forbidden",
    "Store",
    "encode",
    "now",
    "project_id",
    "short",
    "uid",
]


class Conflict(ValueError):
    pass


def project_id(pid):
    """Reserve team-* for builder grants, including when importing a project."""
    identifier(pid)
    require(not pid.startswith("team-"), "team- 前缀仅用于团队授权，请更换项目标识")
    return pid


def now():
    return datetime.now(UTC).isoformat(timespec="seconds")


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


def uid(prefix):
    return prefix + "-" + secrets.token_hex(5)


class Store(accounts.Accounts):
    def __init__(self, root):
        from . import knowledge

        self.root = Path(root).resolve()
        self.root.mkdir(exist_ok=True, parents=True, mode=0o700)
        self.db = self.root / "studio.sqlite"
        with self.connection() as conn:
            conn.executescript("""
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS versions(
                  project TEXT NOT NULL, rev INTEGER NOT NULL, actor TEXT, time TEXT,
                  action TEXT, hash TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(project,rev));
                CREATE TABLE IF NOT EXISTS reports(
                  project TEXT, id TEXT, rev INTEGER, time TEXT, actor TEXT, data TEXT,
                  PRIMARY KEY(project,id));
                CREATE TABLE IF NOT EXISTS tool_receipts(
                  project TEXT NOT NULL, id TEXT NOT NULL, data TEXT NOT NULL, PRIMARY KEY(project,id));
                CREATE TABLE IF NOT EXISTS users(
                  name TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, role TEXT, projects TEXT);
            """)
            conn.executescript(center.SCHEMA)
            conn.executescript(catalogs.SCHEMA)
            conn.executescript(knowledge.SCHEMA)
            conn.executescript(accounts.SCHEMA)
        self.db.chmod(0o600)

    @contextmanager
    def connection(self, *, write=False):
        conn = sqlite3.connect(str(self.db), timeout=12)
        conn.row_factory = sqlite3.Row
        try:
            if write:
                conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except BaseException:
            conn.rollback()
            raise
        finally:
            conn.close()

    def folder(self, pid):
        return self.root / "projects" / identifier(pid)

    def put(self, pid, data):
        sha = digest(data)
        path = self.folder(pid) / "assets" / sha
        if not path.exists():
            try:
                write_once(path, data)
            except ValueError:
                if not path.is_file():
                    raise
        require(digest(path.read_bytes()) == sha, "资料内容摘要错误")
        return sha

    def blob(self, pid, sha):
        require(
            isinstance(sha, str) and len(sha) == 64 and sha.isalnum(), "资料标识错误"
        )
        data = (self.folder(pid) / "assets" / sha).read_bytes()
        require(digest(data) == sha, "资料与登记版本不符")
        return data

    def attachment(self, pid, doc):
        """Rebind only a previously registered project blob, never a submitted file path."""
        sha = doc["sha"]
        require(isinstance(sha, str) and len(sha) == 64 and sha.isalnum(), "资料标识错误")
        path = self.folder(pid) / "assets" / sha
        return Attachment.from_path(doc["name"], path, expected=sha)

    def put_input(self, pid, item):
        from .._files import writer

        if isinstance(item.source, bytes):
            return self.put(pid, item.source)
        doc = {"sha": item.sha, "name": item.name}
        path = self.folder(pid) / "assets" / item.sha
        if not path.exists():
            try:
                with writer(path) as handle:
                    item.copy_to(handle)
            except FileExistsError:
                pass
        return self.attachment(pid, doc).sha

    def copy_release(self, source, pid, rev):
        """Transfer only the published references needed by an isolated review workspace."""
        from ..builder import repository

        repository.initialize(self)
        with source.connection() as src, self.connection(write=True) as dst:
            project = self._load(src, pid, rev)
            sel = project["selection"]
            if "ontology" not in sel:
                return
            version = (sel["agent"], sel["version"])
            row = src.execute(
                "SELECT * FROM editions WHERE id=? AND version=?", version
            ).fetchone()
            dst.execute(
                "INSERT OR IGNORE INTO editions VALUES(?,?,?,?,?,?,?,?,?)", tuple(row)
            )
            for key, pin in sel["ontology"]["modules"].items():
                row = src.execute(
                    "SELECT * FROM ontology_versions WHERE team=? AND lab=? AND module=? AND version=?",
                    (sel["team"], project["demo"], key, pin["version"]),
                ).fetchone()
                dst.execute(
                    "INSERT OR IGNORE INTO ontology_versions VALUES(?,?,?,?,?,?,?,?,?)",
                    tuple(row),
                )
            center.project_record(dst, project)

    def projects(self):
        with self.connection() as db:
            rows = db.execute("""SELECT v.project, v.rev, json_extract(v.data,'$.name') AS name,
                json_extract(v.data,'$.demo') AS demo, json_extract(v.data,'$.kind') AS kind,
                json_extract(v.data,'$.selection.agentName') AS agentName,
                json_extract(v.data,'$.selection.agent') AS agentId,
                json_extract(v.data,'$.selection.version') AS agentVersion,
                json_extract(v.data,'$.selection.wiki.version') AS wikiVersion,
                json_extract(v.data,'$.finalization.rev') AS finalRevision,
                json_extract(v.data,'$.selection.trialRev') AS trialRevision, v.time updated,
                json_extract(v.data,'$.application') AS app, json_extract(v.data,'$.selection.template') AS template
                FROM versions v JOIN (SELECT project,max(rev) r FROM versions GROUP BY project) x
                ON v.project=x.project AND v.rev=x.r ORDER BY v.project""")
            return [dict(row) for row in rows]

    @staticmethod
    def _load(conn, pid, rev=None):
        cond, params = (
            ("project=?", (pid,))
            if rev is None
            else ("project=? AND rev=?", (pid, rev))
        )
        item = conn.execute(
            f"SELECT * FROM versions WHERE {cond} ORDER BY rev DESC LIMIT 1", params
        ).fetchone()
        require(item is not None, "项目或版本不存在")
        data = json.loads(item["data"])
        require(fingerprint(data) == item["hash"], "工作区版本校验失败")
        return center.hydrate(conn, data)

    def _load_for_write(self, db, pid, actor):
        """Recheck the current project's grant inside the transaction committing the result."""
        live = self._load(db, pid)
        if live.get("selection", {}).get("catalog"):
            from . import catalogs

            catalogs.check_project(db, actor, live)
        return live

    def get(self, pid, rev=None):
        with self.connection() as db:
            return self._load(db, pid, rev)

    @staticmethod
    def _insert(db, data, who, action):
        if data["rev"] == 1:
            project_id(data["id"])
        data = center.project_record(db, data)
        db.execute(
            "INSERT INTO versions VALUES(?,?,?,?,?,?,?)",
            (
                data["id"],
                data["rev"],
                who,
                now(),
                action,
                fingerprint(data),
                encode(data),
            ),
        )

    def create(self, project, actor="local"):
        pid = project_id(project["id"])
        with self.connection(write=True) as db:
            require(
                not db.execute(
                    "SELECT 1 FROM versions WHERE project=?", (pid,)
                ).fetchone(),
                f"项目 {pid} 已存在，不能覆盖",
            )
            project["rev"] = 1
            self._insert(db, project, actor, "创建项目")
        return project

    def mutate(self, pid, rev, actor, update):
        """Update using a server-owned transition, never a client-supplied state object."""
        with self.connection(write=True) as db:
            state = self._load_for_write(db, pid, actor)
            if type(rev) is not int or state["rev"] != rev:
                raise Conflict("有人已更新项目。请刷新后重试，本次操作没有覆盖新内容。")
            locked = "ontology" in state["selection"]
            binding = (
                fingerprint([state["selection"], state.get("upgradedFrom")])
                if locked
                else None
            )
            state["rev"] += 1
            action = update(state, db)
            if locked:
                require(
                    fingerprint([state["selection"], state.get("upgradedFrom")])
                    == binding,
                    "原工作稿的版本与来源不可更换，请比较升级后另建工作稿",
                )
            self._insert(db, state, actor.name, short(action, 240))
            return state

    def history(self, pid):
        with self.connection() as db:
            return [
                dict(row)
                for row in db.execute(
                    "SELECT rev,actor,time,action,hash FROM versions WHERE project=? ORDER BY rev DESC LIMIT 150",
                    (pid,),
                )
            ]

    def save_report(self, pid, rev, actor, report):
        with self.connection(write=True) as db:
            if self._load_for_write(db, pid, actor)["rev"] != rev:
                raise Conflict("评测过程中项目已更新，请按新版本重测")
            parent = report.get("reviewParent")
            if (
                parent
                and db.execute(
                    "SELECT 1 FROM reports WHERE project=? AND json_extract(data,'$.reviewParent')=? LIMIT 1",
                    (pid, parent),
                ).fetchone()
            ):
                raise Conflict("这份报告已有新的判读，请从最新报告继续")
            report.update(id=uid("run"), rev=rev, actor=actor.name, time=now())
            db.execute(
                "INSERT INTO reports VALUES(?,?,?,?,?,?)",
                (pid, report["id"], rev, report["time"], actor.name, encode(report)),
            )
        return report

    def reports(self, pid):
        with self.connection() as db:
            return [
                dict(r)
                for r in db.execute(
                    """SELECT id,rev,time,actor,
                        json_extract(data,'$.target') AS target, json_extract(data,'$.basis') AS basis,
                        json_extract(data,'$.delivery.alignment') AS alignment,
                        json_extract(data,'$.delivery.deliveryMode') AS deliveryMode,
                        json_extract(data,'$.delivery.score') AS delivery,
                        json_extract(data,'$.ontology.score') AS ontology
                        FROM reports WHERE project=? ORDER BY rowid DESC LIMIT 60""",
                    (pid,),
                )
            ]

    def report(self, pid, rid):
        with self.connection() as db:
            row = db.execute(
                "SELECT data FROM reports WHERE project=? AND id=?", (pid, rid)
            ).fetchone()
            require(row is not None, "找不到评测记录")
            return json.loads(row[0])
