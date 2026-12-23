"""Same-origin studio service. Bind only to loopback. Use a trusted TLS gateway for shared deployments."""

from __future__ import annotations

import json
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qsl, quote, urlsplit

from ..ontology import require
from ..registry import identifier
from . import (
    applications,
    assistant,
    bindings,
    builder,
    files,
    projects,
    scenarios,
    service,
    tooling,
    visual,
)
from .cli import DEMO_USERS
from .store import Actor, Conflict, Forbidden, encode, uid

WEB = Path(__file__).parent / "web"


class Server(ThreadingHTTPServer):
    request_queue_size = 100
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, store, port=0, *, demo=False, origin=None, render_local=False, builder_lab=False):
        require(not builder_lab or (not demo and not origin), "构建演练只能在独立的本机服务上运行")
        self.lab_keys = builder.laboratory(store, builder_lab)
        self.registry = applications.current()
        self.store = store
        self.demo = demo
        self.origin = origin
        self.render_local = render_local
        super().__init__(("127.0.0.1", port), Handler)


class Handler(BaseHTTPRequestHandler):
    server_version = "Ko-wiki"
    sys_version = ""
    timeout = 80

    def log_message(self, fmt, *args):
        pass

    def _send(self, status, mime, raw, filename=None):
        self.send_response(status)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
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

    def _json(self, data, status=200):
        self._send(status, "application/json; charset=utf-8", encode(data).encode())

    def _actor(self, projects):
        key = self.headers.get("Authorization", "")
        if key.startswith("Bearer "):
            return self.server.store.login(key[7:])
        if self.server.demo:
            role = self.headers.get("X-Demo-Role", "author")
            require(role in DEMO_USERS, "演示身份不存在")
            return Actor(DEMO_USERS[role], role, tuple(p["project"] for p in projects if p["demo"]))
        raise Forbidden("请输入项目访问凭证")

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
            file = WEB / ("index.html" if url.path == "/" else url.path.lstrip("/"))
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
        if write:
            length = int(self.headers.get("Content-Length", 0))
            require(
                self.headers.get_content_type() == "application/json"
                and 0 < length <= files.LIMIT * 4 // 3 + 8192,
                "请求格式或大小无效",
            )
            body = json.loads(self.rfile.read(length), parse_constant=lambda x: None)
            require(isinstance(body, dict), "请求格式错误")
        else:
            body = dict(parse_qsl(url.query, max_num_fields=20))
        store = self.server.store
        if url.path == "/api/studio/laboratory":
            if not write:
                return self._json({"users": builder.LAB_USERS if self.server.lab_keys else {}})
            if body.get("name") not in self.server.lab_keys:
                raise Forbidden("当前服务未开放演练身份")
            return self._json({"key": self.server.lab_keys[body["name"]]})
        listing = store.projects()
        actor = self._actor(listing)
        if url.path in ("/api/studio/builder", "/api/studio/build-file"):
            from .builder import service as building

            if self.server.demo or not self.headers.get("Authorization", "").startswith("Bearer "):
                raise Forbidden("请使用有团队权限的个人凭证或独立的构建演练工作区")
            lab = bool(self.server.lab_keys)
            if url.path.endswith("/build-file"):
                require(not write, "下载请使用只读请求")
                filename, data = building.download(store, body, actor, lab)
                return self._send(200, "application/octet-stream", data, filename)
            if write and body.get("op") != "caseEvidence":
                return self._json(building.write(store, body, actor, lab, lambda: self._actor([])))
            return self._json(building.get(store, body, actor, lab))
        if not write and url.path == "/api/info":
            visible = []
            unavailable = 0
            for row in listing:
                if not actor.allows(row["project"]):
                    continue
                pin, template = row.pop("app"), row.pop("template")
                if applications.is_compatible(row["kind"], json.loads(pin) if pin else None, template):
                    visible.append(row)
                else:
                    unavailable += 1
            return self._json(
                {
                    "projects": visible,
                    "builder": not self.server.demo
                    and any(k.startswith("team-") for k in actor.projects)
                    and actor.role != "viewer",
                    "unavailable": unavailable,
                    "name": actor.name,
                    "role": actor.role,
                    "applications": applications.choices(),
                    "demoUser": not self.headers.get("Authorization"),
                    "model": assistant.available(),
                    "canRender": self.server.render_local and visual.available(),
                    "canCreate": "*" in actor.projects and actor.role == "reviewer",
                }
            )
        if write and url.path == "/api/create":
            actor.check("reviewer")
            if "*" not in actor.projects:
                raise Forbidden("需要工作区创建权限")
            s = projects.new(store, uid("project"), body["name"], kind=body.get("type"))
            store.create(s, actor.name)
            return self._json({"id": s["id"]})
        _, _, pid, op = url.path.split("/")
        identifier(pid)
        if not actor.allows(pid):
            raise Forbidden("没有项目权限")
        if write and op == "upgrade":
            from . import versions
            from .builder import repository

            repository.initialize(store)
            return self._json(
                versions.upgrade(store, pid, body, actor, lambda: self._actor(store.projects()))
            )
        if write and op == "op":
            return self._json(
                service.modify(store, pid, body, actor, reauthorize=lambda: self._actor(store.projects()))
            )
        s = store.get(pid, int(body["rev"]) if not write and body.get("rev") else None)
        applications.for_state(s)
        if write and op == "caseEvidence":
            from .growth import case_audit

            actor.check("author", "reviewer", "expert")
            require(body.get("rev") == s["rev"], "项目版本已变化，请重新打开")
            return self._json(case_audit.find(store, pid, s.get("caseIndex"), body.get("entity")))
        if write and op == "tool":
            return self._json(
                tooling.preview(store, s, body, actor, reauthorize=lambda: self._actor(store.projects()))
            )
        if not write and op == "receipt":
            return self._json(tooling.receipt(store, pid, body["id"], actor))
        if write and op == "trial":
            return self._json(scenarios.trial(s, body))
        if write and op == "previewDelivery":
            from . import narrative

            actor.check("author", "reviewer")
            require(body.get("rev") == s["rev"], "项目版本已更新，请刷新")
            return self._json(narrative.preview(s, body["turn"], actor.name))
        if write and op == "previewBindings":
            require(body.get("rev") == s["rev"], "版本已更新，请刷新后再预览")
            return self._json(bindings.preview(store, s, body["profile"], actor))
        if write and op == "assess":
            if body.get("render") is True:
                actor.check("reviewer")
                require(
                    self.server.render_local and not body.get("submission") and body.get("rev") == s["rev"],
                    "只允许对当前修订的内部工作稿执行本机渲染",
                )
                visual.render_generated(store, s)
            return self._json(service.assess(store, s, body, actor))
        if not write:
            if op == "deliveryCheck":
                from . import composition

                return self._json(composition.inspect(s))
            if op == "state":
                return self._json(service.state(store, s, actor))
            if op == "file":
                filename, data = service.download(store, s, actor, body)
                return self._send(200, "application/octet-stream", data, filename)
            if op == "image":
                if not service.assessor(s, actor):
                    raise Forbidden("没有评测权限")
                raw = visual.image(
                    store, pid, store.report(pid, body["id"]), int(body["index"]), body["side"]
                )
                return self._send(200, "image/png", raw)
            if op == "report":
                if not service.assessor(s, actor):
                    raise Forbidden("没有评测权限")
                return self._json(store.report(pid, body["id"]))
            if op == "preview":
                service.doc_allowed(s, actor, body["ref"])
                return self._json(
                    files.preview(
                        store,
                        s,
                        body["ref"],
                        body.get("sheet", ""),
                        body.get("start", 1),
                        body.get("left", 1),
                        body.get("query", ""),
                    )
                )
            if op == "suggest":
                return self._json(service.suggestions(store, s, body["ref"], body["sheet"], int(body["row"])))
        self._json({"error": "没有这个操作"}, 404)

    def do_GET(self):
        try:
            with self.server.registry.activate():
                self._route()
        except (TimeoutError, BrokenPipeError, ConnectionResetError):
            pass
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
