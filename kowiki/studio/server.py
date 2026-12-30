"""Same-origin studio service. Bind only to loopback. Use a trusted TLS gateway for shared deployments."""

from __future__ import annotations

import json
import sys
import traceback
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, unquote, urlsplit

from .. import builder
from ..ontology import require
from ..workspace import applications, commands
from ..workspace.store import Actor, Conflict, Forbidden, encode
from .cli import DEMO_USERS

# Bound the JSON transport frame. Attachments can span any number of upload frames.
MAX_JSON_BYTES = 32 * 1024**2 + 8192

WEB = Path(__file__).parent / "web"


class NotSignedIn(Forbidden):
    """Sign-in required. An authenticated user without permission still receives a 403."""


class Server(ThreadingHTTPServer):
    request_queue_size = 100
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, store, port=0, *, demo=False, origin=None, render_local=False, builder_lab=False, study=None):
        require(not builder_lab or (not demo and not origin), "构建演练只能在独立的本机服务上运行")
        require(not (demo and study), "演示项目不能接收学习资料")
        self.study = study
        self.lab_actors = builder.laboratory(store, builder_lab)
        self.registry = applications.current()
        self.store = store
        self.demo = demo
        self.origin = origin
        self.render_local = render_local
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Ko-wiki"
    sys_version = ""
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True
    timeout = 80

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, mime, raw, filename=None, *, session=None):
        self.send_response(status)
        # Reuse connections only for successful, bodyless static GETs. In particular,
        # a rejected request may still have unread bytes on the connection.
        if (
            self.close_connection or self.command != "GET" or status != 200
            or "Content-Length" in self.headers or "Transfer-Encoding" in self.headers
            or urlsplit(self.path).path.startswith("/api/")
        ):
            self.send_header("Connection", "close")
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        if session is not None:
            # No Domain attribute. A shared deployment terminates TLS at its trusted proxy.
            cookie = SimpleCookie()
            cookie["ko_studio"] = session
            value = cookie["ko_studio"]
            value["path"], value["samesite"], value["httponly"] = "/api", "Strict", True
            if self.server.origin:
                value["secure"] = True
            if not session:
                value["max-age"] = 0
            self.send_header("Set-Cookie", value.OutputString())
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'self' 'unsafe-inline'; script-src 'self'; img-src 'self' blob: data:; "
            "font-src 'self'; connect-src 'self'; base-uri 'none'; object-src 'none'; frame-ancestors 'none'; form-action 'none'",
        )
        if filename:
            self.send_header(
                "Content-Disposition", "attachment; filename*=UTF-8''" + quote(filename, safe="")
            )
        self.end_headers()
        self.wfile.write(raw)

    def _json(self, data, status=200, *, session=None):
        self._send(status, "application/json; charset=utf-8", encode(data).encode(), session=session)

    def _session(self):
        jar = SimpleCookie()
        try:
            jar.load(self.headers.get("Cookie", ""))
        except CookieError:
            return ""
        return jar["ko_studio"].value if "ko_studio" in jar else ""

    def _actor(self, projects):
        key = self._session()
        expected = self.headers.get("X-Ko-Actor")
        if key:
            try:
                actor = self.server.store.session_actor(key)
            except Forbidden:
                raise NotSignedIn("登录已过期，请重新登录") from None
            if expected and actor.name != unquote(expected):
                raise NotSignedIn("其他窗口已切换账号，请刷新后继续")
            return actor
        if self.server.demo:
            role = self.headers.get("X-Demo-Role", "user")
            require(role in DEMO_USERS, "演示身份不存在")
            if expected and unquote(expected) != DEMO_USERS[role]:
                raise NotSignedIn("当前账号已退出，请重新登录")
            return Actor(DEMO_USERS[role], role, tuple(p["project"] for p in projects if p["demo"]))
        raise NotSignedIn("请使用账号和密码登录")

    def _account(self, path, body):
        store = self.server.store
        old = self._session()
        if path == "/api/studio/logout":
            if old and self.headers.get("X-Ko-Actor"):
                self._actor([])
            if old:
                store.sign_out(old)
            return self._json({"ok": True}, session="")
        if path == "/api/studio/password":
            self._actor([])
            if not old or self.server.lab_actors:
                raise Forbidden("演练身份无法修改密码")
            try:
                key = store.change_password(old, body.get("currentPassword"), body.get("newPassword"))
            except Forbidden:
                return self._json({"error": "当前密码错误或尝试次数过多，请稍后再试"}, 400)
            return self._json({"ok": True}, session=key)
        if path == "/api/studio/laboratory":
            name = body.get("name")
            if not isinstance(name, str) or name not in self.server.lab_actors:
                raise Forbidden("当前服务未开放演练身份")
            key = store.issue_session(self.server.lab_actors[name])
        else:
            if self.server.lab_actors:
                raise Forbidden("请在独立演练空间选择演练身份")
            try:
                key = store.sign_in(body.get("username"), body.get("password"))
            except (Forbidden, ValueError):
                raise NotSignedIn("账号或密码不正确，连续失败请稍后再试") from None
        actor = store.session_actor(key)
        if old and old != key:
            store.sign_out(old)
        return self._json({"name": actor.name, "role": actor.role}, session=key)

    def _route(self):
        url = urlsplit(self.path)
        hostname = self.headers.get("Host", "")
        hosts = {"localhost:" + str(self.server.server_port), "127.0.0.1:" + str(self.server.server_port)}
        expected = "http://" + hostname
        if self.server.origin:
            hosts.add(urlsplit(self.server.origin).netloc)
        if hostname not in hosts:
            raise Forbidden("Host 不在服务允许范围内")
        if not url.path.startswith("/api/"):
            require(self.command == "GET", "只读资源")
            # Only host-declared bytes are addressable, never a directory or path from the project.
            if url.path in self.server.registry.assets:
                mime = "text/javascript" if url.path.endswith(".js") else "text/css"
                return self._send(200, mime + "; charset=utf-8", self.server.registry.assets[url.path])
            # The workbench URL selects a shell only. The account API checks draft access.
            entry = "builder.html" if "agent" in dict(parse_qsl(url.query)) else "index.html"
            file = WEB / (entry if url.path == "/" else url.path.lstrip("/"))
            if (
                file.parent != WEB
                or not file.is_file()
                or file.suffix not in (".html", ".css", ".js", ".svg")
            ):
                return self._json({"error": "找不到页面"}, 404)
            mime = {
                ".html": "text/html",
                ".css": "text/css",
                ".js": "text/javascript",
                ".svg": "image/svg+xml",
            }[file.suffix]
            return self._send(200, mime + "; charset=utf-8", file.read_bytes())
        if self.headers.get("X-Ko-Studio") != "1":
            raise Forbidden("请使用本工作台的同源请求")
        origin = self.headers.get("Origin")
        if origin and origin not in (
            {expected, self.server.origin}
            if hostname
            in ("localhost:" + str(self.server.server_port), "127.0.0.1:" + str(self.server.server_port))
            else {self.server.origin}
        ):
            raise Forbidden("请求来源与当前工作台不一致")
        if self.headers.get("Sec-Fetch-Site", "same-origin") not in ("same-origin", "none"):
            raise Forbidden("仅允许同源请求")
        write = self.command == "POST"
        account = url.path in (
            "/api/studio/login", "/api/studio/logout", "/api/studio/password", "/api/studio/laboratory"
        )
        if account and (url.query or (not write and url.path != "/api/studio/laboratory")):
            return self._json({"error": "账号请求仅接受 JSON 表单"}, 400)
        if self.headers.get("Authorization"):
            raise NotSignedIn("请改用账号和密码登录")
        if write:
            length = int(self.headers.get("Content-Length", 0))
            require(
                self.headers.get_content_type() == "application/json"
                and 0 < length <= (8192 if account else MAX_JSON_BYTES),
                "请求格式或大小无效",
            )
            try:
                body = json.loads(self.rfile.read(length), parse_constant=lambda x: None)
            except (ValueError, RecursionError):
                return self._json({"error": "请求格式错误"}, 400)
            require(isinstance(body, dict), "请求格式错误")
        else:
            body = dict(parse_qsl(url.query, max_num_fields=20))
        store = self.server.store
        if account:
            if not write:
                return self._json({"users": builder.LAB_USERS if self.server.lab_actors else {}})
            return self._account(url.path, body)
        # Anonymous visitors don't need to scan any project before the login form appears.
        listing = store.projects() if self.server.demo else None
        actor = self._actor(listing)
        if listing is None:
            listing = store.projects()
        study = self.server.study
        if url.path == "/api/studio/open-study":
            if not study or not study.permitted(actor):
                raise Forbidden("当前账号没有待接续的学习记录")
            require(write and not url.query and body == {"key": study.key}, "请刷新后打开本次学习记录")
            key = study.open(store, actor, bool(self.server.lab_actors), lambda: self._actor([]))
            return self._json({"id": key})
        if url.path == "/api/studio/input":
            require(write and not url.query, "只接受资料分块上传")
            if self.server.demo:
                raise Forbidden("请使用独立工作区的账号登录")
            return self._json(commands.append_upload(store, self._session(), body))
        with commands.bind_uploads(store, self._session(), body if write else None):
            return self._dispatch(url, body, write, store, listing, actor)

    def _dispatch(self, url, body, write, store, listing, actor):
        study = self.server.study
        if url.path == "/api/studio/directory-trace":
            require(write and not url.query, "只接受本次选择的作业文件")
            if self.server.demo:
                raise Forbidden("请先使用独立工作区账号登录")
            return self._json(commands.directory_trace(body))
        if url.path in ("/api/studio/builder", "/api/studio/build-file"):
            from ..builder import service as building

            if self.server.demo:
                raise Forbidden("请使用有团队权限的账号或独立的构建演练工作区")
            lab = bool(self.server.lab_actors)
            if url.path.endswith("/build-file"):
                require(not write, "下载请使用只读请求")
                filename, data = building.download(store, body, actor, lab)
                return self._send(200, "application/octet-stream", data, filename)
            if write and body.get("op") != "caseEvidence":
                return self._json(building.write(store, body, actor, lab, lambda: self._actor([]),
                                                 render_local=self.server.render_local))
            return self._json(building.get(store, body, actor, lab, render_local=self.server.render_local))
        if not write and url.path == "/api/info":
            result = commands.directory(
                listing, actor, demo=self.server.demo, render_local=self.server.render_local,
                store=store, lab=bool(self.server.lab_actors),
            )
            return self._json({
                **result,
                **({"study": study.key} if study and study.permitted(actor) else {}),
                "demoUser": self.server.demo and not self._session(),
                "lab": bool(self.server.lab_actors),
            })
        if write and url.path == "/api/create":
            return self._json(commands.create(store, actor, body))
        _, _, pid, op = url.path.split("/")
        result = commands.project(
            store, actor, pid, op, body, write=write,
            reauthorize=lambda: self._actor(store.projects()), render_local=self.server.render_local,
        )
        if isinstance(result, commands.Download):
            return self._send(200, result.mime, result.data, result.filename)
        if result is None:
            return self._json({"error": "没有这个操作"}, 404)
        return self._json(result)

    def do_GET(self):
        try:
            with self.server.registry.activate():
                self._route()
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            pass
        except NotSignedIn as e:
            self._json({"error": str(e)}, 401)
        except Forbidden as e:
            self._json({"error": str(e)}, 403)
        except Conflict as e:
            self._json({"error": str(e)}, 409)
        except (
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            OverflowError,
            AttributeError,
            RecursionError,
        ) as e:
            self._json(
                {"error": str(e)[:420] if isinstance(e, ValueError) else "请求字段或格式不符合要求"}, 400
            )
        except Exception:  # noqa: BLE001 - keep tracebacks on the host side of the HTTP boundary
            traceback.print_exc(file=sys.stderr)
            self._json({"error": "操作未完成，请检查服务端日志。"}, 500)

    do_POST = do_GET
