"""Fresh dsh Flash processes for text-only Studio proposals and reproducible trials.

Only the explicitly selected text enters stdin. Neither the command line nor the
workspace contains a project path. The adapter does not store harness event logs.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import tempfile
import time
from pathlib import Path

from ..ontology import require
from ..registry import digest

PATCH = Path(__file__).with_name("dsh-flash.yml")
MODEL = "deepseek-flash"
PROVIDER = "deepseek-official"


def configured():
    return os.getenv("KOWIKI_MODEL_PROVIDER") == "dsh"


def available():
    return bool(shutil.which("dsh")) and PATCH.is_file()


def _env(folder):
    names = (
        "HOME",
        "USER",
        "LOGNAME",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "PATH",
        "TMPDIR",
        "SHELL",
        "DSH_HOME",
        "DEEPSEEK_API_KEY",
        "HTTP_PROXY",
        "HTTPS_PROXY",
        "NO_PROXY",
        "NODE_EXTRA_CA_CERTS",
        "SSL_CERT_FILE",
        "SYSTEMROOT",
        "LOCALAPPDATA",
        "APPDATA",
        "USERPROFILE",
    )
    return {**{key: os.environ[key] for key in names if key in os.environ}, "PWD": folder}


def _check(config):
    # dsh config includes JS tags. Do not evaluate it, or persist any of its values.
    blocks = dict(re.findall(r"(?ms)^- id: (\S+)\s*\n(.*?)(?=^- id: |\Z)", config))
    model = blocks.get("agent-default-model", "")
    for key, value in (("model", MODEL), ("provider", PROVIDER)):
        require(
            re.search(rf"""(?m)^    {key}: ['"]?{re.escape(value)}['"]?\s*$""", model),
            "dsh 模型配置不符，未发送项目内容",
        )
    for key, value in blocks.items():
        if key.startswith(("tool-registry-", "tool-result-pruner")):
            continue
        if key.startswith("tool-") or key in ("agent-instructions", "skill-filesystem", "upstream-skills"):
            require(re.search(r"(?m)^  disabled: true\s*$", value), "dsh 启用了额外工具，未发送项目内容")
    require(
        all(k in blocks for k in ("tool-fs", "tool-bash", "tool-web", "agent-instructions")),
        "无法确认 dsh 工具隔离",
    )


def _events(raw):
    usage = {}
    final = None
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except (ValueError, UnicodeError):
            raise ValueError("dsh 事件格式错误") from None
        require(isinstance(event, dict), "dsh 事件格式错误")
        typ = event.get("type", "")
        if typ == "status" and event.get("phase") == "step_end":
            usage = {k: v for k, v in (event.get("usage") or {}).items() if type(v) is int}
        elif typ == "final":
            final = event
        elif typ not in ("session", "thinking", "text", "status"):
            raise ValueError("dsh 出现未授权工具、额外事件或执行错误，本次结果未采用")
    require(final and (final.get("reason") or {}).get("kind") == "completed", "dsh 未正常生成内容")
    answer = final.get("text")
    require(isinstance(answer, str) and answer.strip(), "dsh 返回了空结果")
    return answer, usage


def run(prompt: str, *, timeout=180):
    """Run a stateless task. Expose only the answer and non-sensitive provenance."""
    exe = shutil.which("dsh")
    require(exe and PATCH.is_file(), "找不到本机 dsh 或 Flash 配置")
    payload = prompt.encode()
    require(0 < len(payload) <= 1_200_000, "dsh 输入为空或超过上限")
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="ko-turn-") as folder:
        env = _env(folder)
        base = [exe, "headless", "--patch", str(PATCH)]
        try:
            config = subprocess.run(
                [*base, "--dump-config"],
                stdin=subprocess.DEVNULL,
                cwd=folder,
                env=env,
                capture_output=True,
                timeout=18,
                check=True,
            )
            _check(config.stdout.decode())
            version = (
                subprocess.run(
                    [exe, "--version"],
                    stdin=subprocess.DEVNULL,
                    cwd=folder,
                    env=env,
                    capture_output=True,
                    timeout=10,
                    check=True,
                )
                .stdout.decode()
                .strip()
            )
            args = [*base, "--permission-mode", "read-only", "--approval-policy", "never", "--json", "-"]
            with subprocess.Popen(
                args,
                cwd=folder,
                env=env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as child:
                try:
                    data, _ = child.communicate(payload, timeout=timeout)
                except subprocess.TimeoutExpired:
                    if os.name == "posix":
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                    else:
                        child.kill()
                    child.communicate()
                    raise
                require(child.returncode == 0, "dsh 执行失败，请检查本机账号、额度和网络")
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise ValueError("dsh 未能启动、配置失败或响应超时。没有采用本次结果。") from exc
        require(not any(Path(folder).iterdir()), "dsh 在工作目录创建了文件，结果已丢弃")
        answer, usage = _events(data)
    return answer, {
        "driver": "dsh",
        "version": version[:64],
        "provider": PROVIDER,
        "model": MODEL,
        "seconds": round(time.monotonic() - start, 2),
        "input_sha256": digest(payload),
        "output_sha256": digest(answer.encode()),
        "patch_sha256": digest(PATCH.read_bytes()),
        "usage": usage,
    }
