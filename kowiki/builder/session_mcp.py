"""Loopback MCP endpoint for live conversations. A token selects one grant and nothing else.

Studio's own port keeps refusing tokens. This listener opens on a random local port
only while a conversation is running, and never serves a page or a browser request.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sys
import threading
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


PROTOCOLS = ("2025-11-25", "2025-06-18", "2025-03-26")
LIMIT = 512_000


def _digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


def reply(grant, message):
    """Answer one JSON-RPC request. Tool failures are results the model can read, not protocol errors."""
    method, params = message.get("method"), message.get("params") or {}
    if method == "initialize":
        wanted = params.get("protocolVersion")
        return {"protocolVersion": wanted if wanted in PROTOCOLS else PROTOCOLS[1], "capabilities": {"tools": {}},
                "serverInfo": {"name": "ko-wiki", "version": "1"}}
    if method == "ping":
        return {}
    if method == "tools/list":
        return {"tools": [{"name": name, **spec} for name, spec in grant.tools().items()]}
    if method == "tools/call":
        try:
            result, failed = grant.call(params.get("name"), params.get("arguments") or {}), False
        except ValueError as exc:
            result, failed = str(exc)[:400], True
        except Exception:  # noqa: BLE001 - keep internals on the host side of this boundary
            traceback.print_exc(file=sys.stderr)
            result, failed = "操作未完成，请告诉专家稍后重试", True
        return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}], "isError": failed}
    return None


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    timeout = 90

    def log_message(self, *args):
        pass

    def _send(self, code, body=None):
        raw = b"" if body is None else json.dumps(body, ensure_ascii=False).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except ConnectionError:  # A stopped conversation no longer waits for its last answer.
            self.close_connection = True

    def _grant(self):
        # A browser always sends Origin across sites, and a rebound name changes Host.
        if self.headers.get("Origin") or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
            return None
        scheme, _, token = self.headers.get("Authorization", "").partition(" ")
        return self.server.grants.get(_digest(token)) if scheme == "Bearer" else None

    def do_POST(self):
        self.close_connection = True
        grant = self._grant()
        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            length = 0
        if not grant:
            return self._send(401, {"error": "授权无效"})
        if self.path != "/mcp" or not 0 < length <= LIMIT:
            return self._send(400, {"error": "请求无效"})
        try:
            message = json.loads(self.rfile.read(length))
            assert isinstance(message, dict) and isinstance(message.get("params") or {}, dict)
        except (ValueError, RecursionError, AssertionError):
            return self._send(400, {"error": "请求格式错误"})
        self.close_connection = False
        if "id" not in message:
            return self._send(202)
        result = reply(grant, message)
        body = {"result": result} if result is not None else {"error": {"code": -32601, "message": "不支持的方法"}}
        self._send(200, {"jsonrpc": "2.0", "id": message["id"], **body})

    def do_GET(self):
        self._send(405 if self._grant() else 401)

    def do_DELETE(self):
        self._send(200 if self._grant() else 401)


class Endpoint:
    """Open on first use and close with the last grant."""

    def __init__(self):
        self._lock = threading.Lock()
        self._grants = {}
        self._server = None

    def admit(self, grant):
        token = secrets.token_urlsafe(32)
        with self._lock:
            if self._server is None:
                self._server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
                self._server.daemon_threads = True
                self._server.grants = self._grants
                threading.Thread(target=self._server.serve_forever, args=(0.2,), name="ko-session-mcp", daemon=True).start()
            self._grants[_digest(token)] = grant
            return f"http://127.0.0.1:{self._server.server_port}/mcp", token

    def dismiss(self, token):
        with self._lock:
            if grant := self._grants.pop(_digest(token), None):
                grant.revoke()
            if self._grants or self._server is None:
                return
            server, self._server = self._server, None
            self._grants = {}
        server.shutdown()
        server.server_close()
