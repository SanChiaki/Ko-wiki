"""Account and session checks use only ephemeral stores and synthetic credentials."""

import json
import secrets
import sqlite3
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kowiki import builder
from kowiki.cli import main
from kowiki.registry import digest
from kowiki.workspace import accounts
from kowiki.workspace.store import Actor, Forbidden, Store


class StudioAccounts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root)
        self.password = secrets.token_urlsafe(24)
        self.new = secrets.token_urlsafe(24)
        self.scope = ("team-test", "sample")

    def create(self):
        self.store.set_password("小陈", self.password, "developer", self.scope)
        return self.store.sign_in("小陈", self.password)

    def denied(self, fn, *args):
        with self.assertRaises(Forbidden) as exc:
            fn(*args)
        self.assertEqual(str(exc.exception), accounts.DENIED)

    def test_storage_salts_expiry_and_logout(self):
        with patch.object(accounts.time, "time", return_value=1000):
            first = self.create()
            second = self.store.sign_in("小陈", self.password)
            self.store.set_password("小王", self.password, "user", self.scope)
        self.assertNotEqual(first, second)
        with self.store.connection() as db:
            salt, verifier = zip(*db.execute("SELECT salt,verifier FROM passwords"), strict=True)
            self.assertNotEqual(*salt)
            self.assertNotEqual(*verifier)
            sessions = dict(db.execute("SELECT digest,expires FROM sessions"))
            self.assertEqual(sessions[digest(first.encode())], 1000 + 8 * 3600)
            serialized = "\n".join(db.iterdump())
            for secret in (first, second, self.password):
                self.assertNotIn(secret, serialized)
        reopened = Store(self.root)
        with patch.object(accounts.time, "time", return_value=1000 + accounts.SESSION_SECONDS - 1):
            reopened.sign_out(first)
            reopened.sign_out(first)
            self.denied(reopened.session_actor, first)
            self.assertEqual(reopened.session_actor(second), Actor("小陈", "developer", self.scope))
            for invalid in (None, "", [], second + "x", self.password, digest(second.encode())):
                self.denied(reopened.session_actor, invalid)
                reopened.sign_out(invalid)
        with patch.object(accounts.time, "time", return_value=1000 + accounts.SESSION_SECONDS):
            self.denied(reopened.session_actor, second)

    def test_live_grants_and_rotation_across_all_sessions(self):
        first = self.create()
        other = self.store.sign_in("小陈", self.password)
        with self.store.connection(write=True) as db:
            # Builder reauthorization can happen inside a separate write transaction.
            self.assertEqual(self.store.session_actor(first).projects, self.scope)
            db.execute("UPDATE users SET projects=?", (json.dumps([*self.scope, "project-new"]),))
        self.assertTrue(self.store.session_actor(first).allows("project-new"))
        with self.assertRaisesRegex(ValueError, "不同"):
            self.store.change_password(first, self.password, self.password)
        renewed = self.store.change_password(first, self.password, self.new)
        for key in (first, other):
            self.denied(self.store.session_actor, key)
        self.denied(self.store.sign_in, "小陈", self.password)
        self.assertEqual(
            self.store.session_actor(renewed), Actor("小陈", "developer", (*self.scope, "project-new"))
        )
        self.store.set_password("小陈", self.password, "user", ["sample"])
        self.denied(self.store.session_actor, renewed)
        self.denied(self.store.sign_in, "小陈", self.new)
        key = self.store.sign_in("小陈", self.password)
        self.assertEqual(self.store.session_actor(key), Actor("小陈", "user", ("sample",)))

    def test_throttle_is_durable_and_shared_between_login_and_password_changes(self):
        with patch.object(accounts.time, "time", return_value=1000):
            key = self.create()
            for name in ("小陈", "不存在"):
                for _ in range(accounts.FAILURE_LIMIT - 1):
                    self.denied(self.store.sign_in, name, self.new)
            self.denied(self.store.change_password, key, self.new, self.password)
            self.denied(self.store.sign_in, "不存在", self.new)
            reopened = Store(self.root)
            with patch.object(accounts, "_derive", side_effect=AssertionError("still throttled")):
                for name in (" 小陈 ", "不存在"):
                    self.denied(reopened.sign_in, name, self.password)
                self.denied(reopened.change_password, key, self.password, self.new)
        with patch.object(accounts.time, "time", return_value=1000 + accounts.RETRY_SECONDS):
            fresh = reopened.sign_in("小陈", self.password)
            self.assertEqual(reopened.session_actor(fresh), reopened.session_actor(key))

    def test_failed_and_missing_accounts_have_the_same_response(self):
        self.create()
        with patch.object(accounts, "_derive", wraps=accounts._derive) as kdf:
            for name, supplied in (("小陈", self.new), ("不存在", self.new), (None, None), ("小陈", [])):
                self.denied(self.store.sign_in, name, supplied)
            self.assertEqual(kdf.call_count, 4)

    def test_rotation_while_verifying_cannot_authorize_stale_login(self):
        self.create()
        derive = accounts._derive

        def rotate(password, salt):
            result = derive(password, salt)
            if password == self.password:
                self.store.set_password("小陈", self.new, "user", keep_projects=True)
            return result

        with patch.object(accounts, "_derive", side_effect=rotate):
            self.denied(self.store.sign_in, "小陈", self.password)
        fresh = self.store.sign_in("小陈", self.new)
        self.assertEqual(self.store.session_actor(fresh), Actor("小陈", "user", self.scope))

    def test_existing_workspace_requires_explicit_migration(self):
        root = self.root / "upgrade"
        root.mkdir()
        previous = secrets.token_urlsafe(32)
        with sqlite3.connect(root / "studio.sqlite") as db:
            db.execute(
                "CREATE TABLE users(name TEXT PRIMARY KEY, token TEXT UNIQUE NOT NULL, role TEXT, projects TEXT)"
            )
            db.execute(
                "INSERT INTO users VALUES(?,?,?,?)",
                ("王工", digest(previous.encode()), "reviewer", json.dumps(self.scope)),
            )
        db.close()
        upgraded = Store(root)
        self.denied(upgraded.session_actor, previous)
        self.denied(upgraded.sign_in, "王工", previous)
        upgraded.set_password("王工", self.password, "user", keep_projects=True)
        self.denied(upgraded.session_actor, previous)
        fresh = upgraded.sign_in("王工", self.password)
        self.assertEqual(upgraded.session_actor(fresh), Actor("王工", "user", self.scope))

    def test_lab_sessions_are_explicit_and_derive_scope_only_from_storage(self):
        name, role = next(iter(builder.LAB_USERS.items()))
        self.denied(self.store.prepare_lab_user, name, role, self.scope)
        self.denied(self.store.issue_session, Actor(name, role))
        people = builder.laboratory(self.store, True)
        self.denied(self.store.prepare_lab_user, name, "wrong", self.scope)
        self.denied(self.store.issue_session, Actor("其他人", role))
        self.denied(self.store.sign_in, name, self.password)
        with self.assertRaises(ValueError):
            self.store.set_password(name, self.password, role, self.scope)
        with self.store.connection(write=True) as db:
            db.execute("UPDATE users SET projects=? WHERE name=?", (json.dumps(self.scope), name))
        for actor in (people[name], Actor(name, role, ("*",))):
            key = self.store.issue_session(actor)
            self.assertEqual(self.store.session_actor(key), Actor(name, role, self.scope))
        self.denied(self.store.change_password, key, self.password, self.new)
        (self.root / ".builder-lab").unlink()
        self.denied(self.store.session_actor, key)

    def test_cli_secret_input_and_scope_migration(self):
        command = ["studio", "account", "--dir", str(self.root), "--user", "小陈", "--role", "developer"]
        out, err = StringIO(), StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            with patch("sys.stdin", StringIO(" " + self.password + " \r\n")):
                args = [*command, "--password-stdin", "--project", "team-test", "--project", "sample"]
                self.assertEqual(main(args), 0)
            key = self.store.sign_in("小陈", " " + self.password + " ")
            with patch("getpass.getpass", side_effect=[self.new, self.password]):
                self.assertEqual(main([*command, "--keep-projects"]), 2)
            self.assertEqual(self.store.session_actor(key).projects, self.scope)
            with patch("getpass.getpass", side_effect=[self.new, self.new]):
                self.assertEqual(main([*command, "--keep-projects"]), 0)
            self.denied(self.store.session_actor, key)
            current = self.store.sign_in("小陈", self.new)
            self.assertEqual(self.store.session_actor(current).projects, self.scope)
            for args in (["studio", "grant"], [*command, "--keep-projects", "--password"]):
                with self.assertRaises(SystemExit):
                    main(args)
        for secret in (self.password, self.new, key, current):
            self.assertNotIn(secret, out.getvalue() + err.getvalue())

    def test_password_length_and_input_validation(self):
        for password in ("a" * 14, "a" * 257, " " * 20, "换行\n" + self.password, None, {}):
            with self.assertRaisesRegex(ValueError, "15 至 256"):
                self.store.set_password("小陈", password, "user", self.scope)
        for password in ("汉" * 15, "a" * 256):
            self.store.set_password("小陈", password, "user", self.scope)
            key = self.store.sign_in("小陈", password)
            self.assertEqual(self.store.session_actor(key).role, "user")
