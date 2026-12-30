"""Local Studio accounts and revocable, opaque browser sessions."""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import threading
import time
from typing import NamedTuple

from ..ontology import require
from ..registry import digest, identifier
from . import ROLES

SESSION_SECONDS = 8 * 60 * 60
FAILURE_LIMIT = 5
RETRY_SECONDS = 5 * 60
DENIED = "账号或密码错误，或会话已失效。请稍后重新登录。"
SCHEME = "scrypt-131072-8-1"
_DUMMY_SALT = secrets.token_bytes(16)
_HASH_SLOTS = threading.BoundedSemaphore(2)

SCHEMA = """
    CREATE TABLE IF NOT EXISTS passwords(
        name TEXT PRIMARY KEY, scheme TEXT NOT NULL, salt BLOB NOT NULL, verifier BLOB NOT NULL);
    CREATE TABLE IF NOT EXISTS sessions(
        digest TEXT PRIMARY KEY, name TEXT NOT NULL, credential TEXT NOT NULL,
        expires INTEGER NOT NULL, lab INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS sessions_by_name ON sessions(name);
    CREATE INDEX IF NOT EXISTS sessions_by_expiry ON sessions(expires);
    CREATE TABLE IF NOT EXISTS login_failures(
        subject TEXT PRIMARY KEY, failures INTEGER NOT NULL, expires INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS failures_by_expiry ON login_failures(expires);
"""


class Forbidden(ValueError):
    pass


class Actor(NamedTuple):
    name: str
    role: str
    projects: tuple = ()

    def allows(self, pid):
        # A team grant must never implicitly expose a legacy project with that name.
        return self.role in ROLES and (
            "*" in self.projects or (pid in self.projects and not pid.startswith("team-"))
        )

    def check(self, *roles):
        if self.role not in ROLES or self.role not in roles:
            raise Forbidden("当前身份没有这项权限")


def _valid_text(value, minimum, maximum):
    return (
        isinstance(value, str)
        and minimum <= len(value) <= maximum
        and bool(value.strip())
        and all(ord(v) >= 32 and not 127 <= ord(v) <= 159 and not 0xD800 <= ord(v) <= 0xDFFF for v in value)
    )


def _derive(password, salt):
    # Limit memory-intensive work per process. Never hold a database write lock here.
    with _HASH_SLOTS:
        return hashlib.scrypt(
            password.encode(), salt=salt, n=2**17, r=8, p=1, maxmem=160 * 1024 * 1024, dklen=32
        )


def _password_record(password):
    require(_valid_text(password, 15, 256), "请设置 15 至 256 个字符的密码，不能全为空白或含控制字符")
    salt = secrets.token_bytes(16)
    return salt, _derive(password, salt)


def _session_digest(key):
    if not isinstance(key, str) or len(key) != 43 or not key.isascii():
        return None
    return digest(key.encode())


def _issue(db, row, *, lab=False):
    now = int(time.time())
    db.execute("DELETE FROM sessions WHERE expires<=?", (now,))
    key = secrets.token_urlsafe(32)
    db.execute(
        "INSERT INTO sessions VALUES(?,?,?,?,?)",
        (_session_digest(key), row["name"], row["token"], now + SESSION_SECONDS, int(lab)),
    )
    return key


def _session_user(db, key, lab):
    # Builder reauthorization may occur while a separate connection holds the writer lock.
    row = db.execute(
        """SELECT u.* FROM sessions s JOIN users u ON s.name=u.name AND s.credential=u.token
           WHERE s.digest=? AND s.expires>? AND s.lab=?""",
        (_session_digest(key), int(time.time()), int(lab)),
    ).fetchone()
    if not row or row["role"] not in ROLES:
        raise Forbidden(DENIED)
    return row


def _blocked(db, subject):
    return db.execute(
        "SELECT 1 FROM login_failures WHERE subject=? AND failures>=? AND expires>?",
        (subject, FAILURE_LIMIT, int(time.time())),
    ).fetchone()


def _failed(db, subject):
    now = int(time.time())
    db.execute("DELETE FROM login_failures WHERE expires<=?", (now,))
    db.execute(
        """INSERT INTO login_failures VALUES (?,1,?)
           ON CONFLICT(subject) DO UPDATE SET failures=failures+1, expires=excluded.expires""",
        (subject, now + RETRY_SECONDS),
    )


def _actor(row):
    return Actor(row["name"], row["role"], tuple(json.loads(row["projects"])))


class Accounts:
    """SQLite account operations shared by the local CLI and HTTP workspace."""

    @staticmethod
    def _replace_account(db, name, role, projects, keep_projects, *, record=None):
        require(role in ROLES, "角色请选择 developer（开发者）或 user（用户）")
        require(_valid_text(name, 1, 60), "请填写 1 至 60 个字符的账号")
        name = name.strip()
        if keep_projects:
            require(projects is None, "沿用原授权范围时不能另选项目")
            row = db.execute("SELECT projects FROM users WHERE name=?", (name,)).fetchone()
            require(row, "没有此账号的授权记录，请先明确指定团队或项目")
            projects = json.loads(row["projects"])
        require(
            isinstance(projects, (list, tuple))
            and projects
            and all(x == "*" or identifier(x) for x in projects),
            "需要明确授权项目",
        )
        db.execute("DELETE FROM sessions WHERE name=?", (name,))
        db.execute("DELETE FROM passwords WHERE name=?", (name,))
        db.execute("DELETE FROM login_failures WHERE subject=?", (digest(name.encode()),))
        # Reuse the legacy users table. Its token column is now only a rotation marker.
        token = ("password:" if record else "lab:") + secrets.token_hex(16)
        if record:
            db.execute("INSERT INTO passwords VALUES(?,?,?,?)", (name, SCHEME, *record))
        db.execute(
            "INSERT OR REPLACE INTO users VALUES(?,?,?,?)",
            (name, token, role, json.dumps(projects, ensure_ascii=False, separators=(",", ":"))),
        )
        return db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()

    def set_password(self, name, password, role, projects=None, *, keep_projects=False):
        require(not (self.root / ".builder-lab").exists(), "请为正式账号使用独立工作区")
        record = _password_record(password)
        with self.connection(write=True) as db:
            self._replace_account(db, name, role, projects, keep_projects, record=record)

    def _authenticate(self, name, password, *, session=None, replacement=None):
        if (self.root / ".builder-lab").exists():
            raise Forbidden(DENIED)
        name = name.strip() if _valid_text(name, 1, 60) else ""
        subject = digest(name.encode())
        with self.connection() as db:
            if _blocked(db, subject):
                raise Forbidden(DENIED)
            row = db.execute(
                """SELECT u.token, p.salt, p.verifier FROM users u JOIN passwords p ON p.name=u.name
                   WHERE u.name=? AND u.token LIKE 'password:%' AND p.scheme=?""",
                (name, SCHEME),
            ).fetchone()
        # Unknown accounts and malformed passwords follow the same verification path.
        valid = _valid_text(password, 15, 256)
        actual = _derive(password if valid else "", row["salt"] if row else _DUMMY_SALT)
        verified = hmac.compare_digest(actual, row["verifier"] if row else bytes(32)) and valid and bool(row)
        new_record = None
        if verified and session is not None:
            new_record = _password_record(replacement)
            require(not hmac.compare_digest(password.encode(), replacement.encode()), "请设置不同的新密码")
        with self.connection(write=True) as db:
            # Recheck in the writer transaction to serialize concurrent attempts and rotations.
            if _blocked(db, subject):
                raise Forbidden(DENIED)
            current = db.execute("SELECT * FROM users WHERE name=?", (name,)).fetchone()
            if session is not None:
                _session_user(db, session, False)
            if verified and current and current["token"] == row["token"] and current["role"] in ROLES:
                if new_record:
                    current = self._replace_account(db, name, current["role"], None, True, record=new_record)
                else:
                    db.execute("DELETE FROM login_failures WHERE subject=?", (subject,))
                return _issue(db, current)
            _failed(db, subject)
        # Commit the rate limit before reporting a rejected authentication.
        raise Forbidden(DENIED)

    def sign_in(self, name, password):
        return self._authenticate(name, password)

    def change_password(self, session_key, old_password, new_password):
        actor = self.session_actor(session_key)
        return self._authenticate(actor.name, old_password, session=session_key, replacement=new_password)

    def session_actor(self, session_key):
        with self.connection() as db:
            return _actor(_session_user(db, session_key, (self.root / ".builder-lab").exists()))

    def standing(self, actor):
        """Follow one account while no page is open. A reset, role or team change ends work done in its name."""
        def read(token=None):
            with self.connection() as db:
                row = db.execute("SELECT * FROM users WHERE name=?", (actor.name,)).fetchone()
            if not row or row["role"] not in ROLES or token not in (None, row["token"]) or _actor(row) != actor:
                raise Forbidden(DENIED)
            return row

        token = read()["token"]
        return lambda: _actor(read(token))

    def sign_out(self, session_key):
        with self.connection(write=True) as db:
            db.execute("DELETE FROM sessions WHERE digest=?", (_session_digest(session_key),))

    def _check_lab(self, name, role):
        from ..builder import LAB_USERS

        if (
            not (self.root / ".builder-lab").is_file()
            or not isinstance(name, str)
            or name not in LAB_USERS
            or LAB_USERS[name] != role
        ):
            raise Forbidden(DENIED)

    def prepare_lab_user(self, name, role, projects):
        self._check_lab(name, role)
        with self.connection(write=True) as db:
            return _actor(self._replace_account(db, name, role, projects, False))

    def issue_session(self, actor):
        """Issue a lab session against current grants, including newly created projects."""
        if not isinstance(actor, Actor):
            raise Forbidden(DENIED)
        self._check_lab(actor.name, actor.role)
        with self.connection(write=True) as db:
            row = db.execute("SELECT * FROM users WHERE name=?", (actor.name,)).fetchone()
            if not row or row["role"] != actor.role or not row["token"].startswith("lab:"):
                raise Forbidden(DENIED)
            return _issue(db, row, lab=True)
