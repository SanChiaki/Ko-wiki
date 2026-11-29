#!/usr/bin/env python3
"""Minimal MCP server (stdio, JSON-RPC 2.0, one message per line) wrapping the kowiki CLI.

Optional. It adds no logic of its own: every tool call runs the same code as
`python3 -m kowiki ...` and returns what the command printed.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))  # the directory that contains the kowiki/ folder

from kowiki.cli import main as cli_main  # noqa: E402

STR = {"type": "string"}
TOOLS = {
    "kb_validate": ("按本体校验所有笔记，返回 JSON 问题列表。写完笔记后必须调用。", {}, lambda a: ["validate", "--json"]),
    "kb_infer": ("跑推理规则并写入 derived/inferred.yaml。校验未通过时拒绝执行。", {}, lambda a: ["infer"]),
    "kb_index": ("生成目录页 derived/index.md。", {}, lambda a: ["index"]),
    "kb_lint": ("体检：孤立笔记、缺出处、过期文件、类型使用情况。", {}, lambda a: ["lint", "--json"]),
    "kb_search": (
        "关键词搜索笔记。",
        {"query": STR, "type": STR, "domain": STR},
        lambda a: ["search", "--json"]
        + ([f"--type={a['type']}"] if a.get("type") else [])
        + ([f"--domain={a['domain']}"] if a.get("domain") else [])
        + ["--", *str(a["query"]).split()],  # after "--" nothing is parsed as an option
    ),
    "kb_graph": (
        "导出某篇笔记周围的知识图谱（含推出的关系）。format 可选 json、mermaid、dot。",
        {"node": STR, "depth": {"type": "integer"}, "format": STR},
        lambda a: ["graph", f"--node={a['node']}", f"--depth={a.get('depth', 1)}", f"--format={a.get('format', 'json')}"],
    ),
}
REQUIRED = {"kb_search": ["query"], "kb_graph": ["node"]}


def call(root: str | None, name: str, arguments: dict) -> dict:
    _, _, build = TOOLS[name]
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        try:
            code = cli_main([*(["--root", root] if root else []), *build(arguments)])
        except SystemExit as exc:  # argparse errors
            code = exc.code if isinstance(exc.code, int) else 2
    text = out.getvalue() + err.getvalue()
    return {"content": [{"type": "text", "text": text.strip() or f"exit {code}"}], "isError": code == 2}


def handle(root: str, request: dict) -> dict | None:
    method, rid = request.get("method"), request.get("id")
    if rid is None:
        return None  # notification
    if method == "initialize":
        result = {
            "protocolVersion": (request.get("params") or {}).get("protocolVersion", "2024-11-05"),
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "kowiki", "version": "0.1.0"},
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": [
            {"name": name, "description": desc,
             "inputSchema": {"type": "object", "properties": props, "required": REQUIRED.get(name, [])}}
            for name, (desc, props, _) in TOOLS.items()
        ]}
    elif method == "tools/call":
        params = request.get("params") or {}
        name, arguments = params.get("name"), params.get("arguments") or {}
        missing = [k for k in REQUIRED.get(name, []) if not arguments.get(k)]
        if name not in TOOLS or missing:
            message = f"unknown tool: {name}" if name not in TOOLS else f"missing arguments: {missing}"
            return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32602, "message": message}}
        result = call(root, name, arguments)
    else:
        return {"jsonrpc": "2.0", "id": rid, "error": {"code": -32601, "message": f"method not found: {method}"}}
    return {"jsonrpc": "2.0", "id": rid, "result": result}


def serve(root: str) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            request = json.loads(line)
        except json.JSONDecodeError:
            response = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "parse error"}}
        else:
            response = handle(root, request)
        if response is not None:
            sys.stdout.write(json.dumps(response, ensure_ascii=False) + "\n")
            sys.stdout.flush()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", default=None, help="knowledge base directory; default: resolved like the CLI")
    serve(parser.parse_args().root)
