"""Exercise login and session cookies through the Studio HTTP boundary."""

import json
from http.client import HTTPConnection
from http.cookies import SimpleCookie
from unittest.mock import patch
from urllib.parse import quote

from kowiki.tests.studio_accounts import account
from kowiki.tests.test_studio import Workspace


class SessionHTTP(Workspace):
    def test_login_assets_reuse_a_connection_and_guest_never_scans_projects(self):
        self.http = self.serve()
        conn = HTTPConnection("127.0.0.1", self.http.server_port, timeout=10)
        self.addCleanup(conn.close)
        conn.connect()
        socket = conn.sock
        for path in ("/", "/start.js", "/account.js", "/builder.html"):
            conn.request("GET", path)
            response = conn.getresponse()
            self.assertEqual(response.status, 200)
            self.assertEqual(response.getheader("Cache-Control"), "no-store")
            self.assertTrue(response.read())
            self.assertIs(conn.sock, socket)
        with patch.object(self.db, "projects", side_effect=AssertionError("unexpected directory scan")):
            conn.request("GET", "/api/info", headers={"X-Ko-Studio": "1"})
            response = conn.getresponse()
            self.assertEqual(response.status, 401)
            response.read()
            self.assertTrue(response.will_close)
        conn.request("GET", "/start.js", headers={"Connection": "close"})
        response = conn.getresponse()
        self.assertTrue(response.will_close)
        response.read()

    def send(self, endpoint, data=None, **headers):
        c = HTTPConnection("127.0.0.1", self.http.server_port, timeout=10)
        try:
            c.request(
                "POST" if data is not None else "GET",
                "/api/" + endpoint,
                json.dumps(data) if data is not None else None,
                {"X-Ko-Studio": "1", "Content-Type": "application/json", **headers},
            )
            r = c.getresponse()
            self.assertEqual(r.getheader("Cache-Control"), "no-store")
            jar = SimpleCookie()
            jar.load(r.getheader("Set-Cookie", ""))
            return r.status, json.loads(r.read()), jar
        finally:
            c.close()

    def test_account_switch_and_cookie_lifetime(self):
        self.http = self.serve()
        developer = account(self.db, "开发甲", "developer", ["team-test"])
        user = account(self.db, "同事", "user", ["team-test"])
        status, body, jar = self.send("studio/login", developer)
        self.assertEqual(status, 200)
        self.assertEqual(body, {"name": "开发甲", "role": "developer"})
        cookie = jar["ko_studio"]
        self.assertTrue(cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Strict")
        self.assertEqual(cookie["path"], "/api")
        self.assertFalse(cookie["secure"])
        self.assertFalse(cookie["domain"])
        first = "ko_studio=" + cookie.value
        self.assertEqual(self.send("info", Cookie=first)[1]["name"], "开发甲")
        status, body, second = self.send("studio/login", user, Cookie=first)
        self.assertEqual((status, body["role"]), (200, "user"))
        self.assertEqual(self.send("info", Cookie=first)[0], 401)
        active = "ko_studio=" + second["ko_studio"].value
        # A stale tab must not perform a write as the newly signed-in user.
        old = {"Cookie": active, "X-Ko-Actor": quote("开发甲")}
        self.assertEqual(self.send("studio/logout", {}, **old)[0], 401)
        self.assertEqual(self.send("info", Cookie=active)[1]["name"], "同事")
        status, _, ended = self.send("studio/logout", {}, Cookie=active)
        self.assertEqual(status, 200)
        self.assertEqual(ended["ko_studio"]["max-age"], "0")
        self.assertEqual(self.send("info", Cookie=active)[0], 401)

    def test_proxy_origin_and_rejection_of_legacy_login(self):
        self.http = self.serve()
        self.http.origin = "https://workspace.example.invalid"
        user = account(self.db, "reader", "user", ["team-test"])
        target = "studio/login"
        self.assertEqual(self.send(target + "?username=reader", user)[0], 400)
        self.assertEqual(self.send(target, user, Origin="https://other.invalid")[0], 403)
        self.assertEqual(self.send(target, user, **{"X-Ko-Studio": "0"})[0], 403)
        self.assertEqual(self.send("info", Authorization="Bearer obsolete")[0], 401)
        self.assertEqual(self.send("studio/laboratory", {"name": "林悦"})[0], 403)
        status, _, jar = self.send(target, user, Host="workspace.example.invalid", Origin=self.http.origin)
        self.assertEqual(status, 200)
        self.assertTrue(jar["ko_studio"]["secure"])

    def test_directory_trace_is_authenticated_ephemeral_and_identical_to_offline(self):
        from base64 import b64encode
        from kowiki.quality import job_trace
        from kowiki.tests.test_job_trace import trial, encoded, PPT, LOG

        self.http = self.serve()
        user = account(self.db, "读者", "user", ["team-test"])
        files, rows = trial()
        rows.append(dict(rows[0], id="unrelated", source="extra.csv#B2"))
        files[LOG] = b"\n".join(map(encoded, rows))
        body = {"pptx": PPT, "log": LOG, "files": [
            {"path": name, "data": b64encode(data).decode()} for name, data in files.items()]}
        route = "studio/directory-trace"
        self.assertEqual(self.send(route, body)[0], 401)
        _, _, jar = self.send("studio/login", user)
        session = {"Cookie": "ko_studio=" + jar["ko_studio"].value}
        before = self.db.projects()
        status, result, _ = self.send(route, body, **session)
        self.assertEqual(status, 200, result)
        self.assertEqual(result, job_trace.report(files, pptx=PPT, log=LOG))
        self.assertNotIn("unrelated", result["nodes"])
        self.assertEqual(self.db.projects(), before)
        self.assertEqual(self.send(route, body, Origin="https://other.invalid", **session)[0], 403)
        self.assertEqual(self.send(route, {"dir": "/tmp"}, **session)[0], 400)
        self.assertEqual(self.send(route, **session)[0], 400)
        body["files"].append({"path": "extra.csv", "data": "YWJj"})
        self.assertEqual(self.send(route, body, **session)[0], 400)
