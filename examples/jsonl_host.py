"""Minimal host of a trusted, unpacked ko-portable/1 runtime. No Studio imports.

The example uses an injected model callback. The command-line demo can use the
local Flash adapter, but only the host process receives provider credentials.
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import subprocess
import sys
from pathlib import Path


def run_agent(
    runtime,
    *,
    pin,
    scope,
    inputs,
    out,
    call_model,
    trial=False,
    request="",
    previous=None,
    ask=None,
    render_check=False,
    read_images=None,
    catalog=None,
    catalog_pin=None,
):
    """Run a trusted program with a host-approved definition and input selection."""
    if bool(previous) != bool(ask):
        raise ValueError("请同时提供原工作稿和本次问题")
    if not re.fullmatch(r"[0-9a-f]{64}", pin):
        raise ValueError("需要宿主已核对的完整版本摘要")
    runtime = Path(runtime).resolve(strict=True)
    cmd = [
        sys.executable,
        "-B",
        "-m",
        "kowiki.agent",
        "run",
        "--stdio",
        "--agent",
        "agent.json",
        "--pin",
        pin,
        "--scope",
        scope,
        "--out",
        str(Path(out).absolute()),
    ]
    if catalog is not None or catalog_pin is not None:
        if not catalog or not re.fullmatch(r"[0-9a-f]{64}", catalog_pin or ""):
            raise ValueError("请同时提供共享目录文件和经核准的摘要")
        cmd += ["--catalog", str(Path(catalog).absolute()), "--catalog-pin", catalog_pin]
    if trial:
        cmd.append("--trial")
    if request:
        cmd += ["--request", request]
    if previous:
        cmd += ["--from-run", str(Path(previous).resolve(strict=True)), "--ask", ask]
    if render_check:
        cmd.append("--render-check")
    if read_images:
        cmd.append("--allow-images")
    for path in ([inputs] if isinstance(inputs, (str, os.PathLike)) else inputs):
        # Preserve the caller's selected link itself for the runtime's scope checks.
        cmd += ["--input", str(Path(path).absolute())]
    env = {
        key: os.environ[key]
        for key in (
            "LANG",
            "LC_ALL",
            "PATH",
            "SystemRoot",
            "SYSTEMROOT",
            "TEMP",
            "TMP",
            "TMPDIR",
        )
        if key in os.environ
    }
    env["PYTHONUTF8"] = "1"
    with subprocess.Popen(
        cmd,
        cwd=runtime,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
    ) as agent:
        try:
            for line in agent.stdout:
                event = json.loads(line)
                if event["done"]:
                    if agent.wait(timeout=30) not in (0, 1):
                        raise RuntimeError("运行时退出异常")
                    return event
                # Forward exactly one request per line. Tools, pins and paths
                # are controlled by the runtime and host, never the model.
                if "images" in event:
                    if not read_images:
                        raise ValueError("本次未授权读图")
                    images = [base64.b64decode(image, validate=True) for image in event["images"]]
                    reply = read_images(event["prompt"], images)
                else:
                    reply = call_model(event["prompt"])
                if isinstance(reply, str):
                    reply = json.loads(
                        re.sub(r"^```(?:json)?\s*|\s*```$", "", reply.strip())
                    )
                agent.stdin.write(
                    json.dumps(
                        reply,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    )
                    + "\n"
                )
                agent.stdin.flush()
            raise RuntimeError("未收到结束事件，请检查运行时错误")
        finally:
            if agent.poll() is None:
                agent.kill()


def main():
    parser = argparse.ArgumentParser(
        description="用宿主进程调用 Flash，演示加载已核对的独立 Agent"
    )
    parser.add_argument("--runtime", type=Path, required=True)
    parser.add_argument("--pin", required=True)
    parser.add_argument("--scope", required=True)
    parser.add_argument("--input", dest="inputs", action="append", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--request", default="")
    parser.add_argument("--from-run", dest="previous")
    parser.add_argument("--ask")
    parser.add_argument("--trial", action="store_true")
    parser.add_argument("--allow-dsh", action="store_true", required=True)
    parser.add_argument("--render-check", action="store_true")
    parser.add_argument("--allow-images", action="store_true")
    options = vars(parser.parse_args())
    options.pop("allow_dsh")
    from kowiki.agent.dsh import run

    def flash(prompt, images=()):
        response, receipt = run(prompt, timeout=360, images=images)
        print("host", receipt["model"], receipt["output_sha256"][:12], file=sys.stderr)
        return response

    images = flash if options.pop("allow_images") else None
    result = run_agent(**options, call_model=flash, read_images=images)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
