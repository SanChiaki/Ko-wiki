"""A local stand-in for the provider behind a real DSH process. It never contacts a model."""

from __future__ import annotations

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def spoken(messages):
    """The latest words of the person, after DSH's own context blocks."""
    for message in reversed(messages):
        content = message["content"]
        blocks = [{"type": "text", "text": content}] if isinstance(content, str) else content
        for block in reversed(blocks):
            if message["role"] == "user" and block.get("type") == "text" and "专家说：" in block["text"]:
                return block["text"].split("专家说：", 1)[1]
    return ""


def results(messages):
    """Tool results since the person last spoke, oldest first."""
    rows = []
    for message in messages:
        content = message["content"]
        for block in [{"type": "text", "text": content}] if isinstance(content, str) else content:
            if message["role"] == "user" and block.get("type") == "text" and "专家说：" in block["text"]:
                rows = []
            elif block.get("type") == "tool_result":
                value = block["content"]
                rows.append(value if isinstance(value, str) else "".join(p.get("text", "") for p in value))
    return rows


class Provider:
    """`script(words, results, body)` returns ("text", words) or ("tool", name, arguments)."""

    def __init__(self, script):
        self.bodies = []
        outer = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.bodies.append(body)
                act = script(spoken(body["messages"]), results(body["messages"]), body)
                if act is None:  # A provider that drops the connection.
                    self.close_connection = True
                    return
                raw = _stream(body["model"], act)
                try:
                    self.send_response(200)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Content-Length", str(len(raw)))
                    self.end_headers()
                    self.wfile.write(raw)
                except OSError:
                    self.close_connection = True

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, args=(0.1,), daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def _stream(model, act):
    text = act[0] == "text"
    block = {"type": "text", "text": ""} if text else {
        "type": "tool_use", "id": f"tool{time.time_ns()}", "name": act[1], "input": {}}
    delta = {"type": "text_delta", "text": act[1]} if text else {
        "type": "input_json_delta", "partial_json": json.dumps(act[2], ensure_ascii=False)}
    events = [
        ("message_start", {"message": {"id": "m", "type": "message", "role": "assistant", "model": model, "content": [],
                                       "stop_reason": None, "stop_sequence": None,
                                       "usage": {"input_tokens": 1, "output_tokens": 1}}}),
        ("content_block_start", {"index": 0, "content_block": block}),
        ("content_block_delta", {"index": 0, "delta": delta}),
        ("content_block_stop", {"index": 0}),
        ("message_delta", {"delta": {"stop_reason": "end_turn" if text else "tool_use", "stop_sequence": None},
                           "usage": {"output_tokens": 5}}),
        ("message_stop", {}),
    ]
    return "".join(f"event: {n}\ndata: {json.dumps({'type': n, **d}, ensure_ascii=False)}\n\n" for n, d in events).encode()
