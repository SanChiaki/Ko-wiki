"""One multi-turn DSH process behind a host's own tools, through the official Python SDK.

The caller supplies the tool endpoint and its token, the instructions and the person's
words. DSH plans and talks. It gets no shell, files, web or plugins from this machine,
and any component this release has not been checked with stops the run before content is sent.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import threading
from importlib import metadata, util
from pathlib import Path

from ..ontology import require
from . import dsh

PLAN = Path(__file__).with_name("dsh-session.json")
TOKEN = "KOWIKI_SESSION_TOKEN"
SERVER = "ko"
ASK = "ask_user_question"
LOOPBACK = "127.0.0.1,localhost"
# Windows needs these to start any process. None of them carries a credential.
SYSTEM = ("SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "PROGRAMDATA", "PROGRAMFILES", "USERNAME", "PWD",
          "http_proxy", "https_proxy", "no_proxy")
# Only a scripted provider in tests replaces the account's own endpoint.
BASE_URL = None


class Stopped(ValueError):
    """The host closed the process on purpose. Its caller already knows the reason."""


def plan():
    return json.loads(PLAN.read_text(encoding="utf-8"))


def installed():
    """The optional SDK must match the release whose component list was checked."""
    if util.find_spec("deepseek_harness") is None:
        return False
    try:
        return metadata.version("deepseek-harness-sdk") == plan()["sdk"]
    except metadata.PackageNotFoundError:
        return False


def _environment(token):
    allowed = {*dsh._env(""), *SYSTEM}
    # The SDK copies the parent environment. Blank whatever the account does not need, such as other keys.
    env = {k: "" for k in os.environ if k not in allowed and k.upper() not in allowed}
    bypass = ",".join(filter(None, (os.environ.get("NO_PROXY") or os.environ.get("no_proxy"), LOOPBACK)))
    return {**env, "NO_PROXY": bypass, "no_proxy": bypass, TOKEN: token}


def patch_rows(url, instructions, account):
    rows = [{"id": key, "disabled": True} for key in plan()["off"]]
    rows += [
        {"id": "agent-default-model", "config": {"provider": dsh.PROVIDER, "model": dsh.MODEL}},
        # The signed-in account stays where dsh keeps it. Never read or copy the key file.
        {"id": "credentials", "config": {"dshHome": account}},
        {"id": "system-prompt", "config": {"personaPrefix": instructions}},
        {"insert": [{"id": "mcp-" + SERVER, "name": "@deepseek-ai/dsh-mcp-client", "config": {
            "serverName": SERVER, "transport": "streamable-http", "url": url, "failOnStartupError": True,
            "headers": {"Authorization": "@TOKEN@"}}}]},
    ]
    # JSON is valid YAML, except that this one value is resolved inside the process. The token never reaches a file.
    return json.dumps(rows, ensure_ascii=False, indent=1).replace(
        '"@TOKEN@"', "!!js '`Bearer ${process.env." + TOKEN + "}`'")


def check(composed):
    """Compare the composed configuration with the reviewed list, including rows a new release may add."""
    expected = plan()
    blocks = dict(re.findall(r"(?ms)^- id: (\S+)\s*\n(.*?)(?=^- id: |\Z)", composed))
    active = {k for k, v in blocks.items() if not re.search(r"(?m)^  disabled: true\s*$", v)}
    extra = sorted(active - {*expected["keep"], "mcp-" + SERVER})
    require(not extra, "DSH 启用了未核对的组件 " + "、".join(extra[:4]) + "，未发送项目内容")
    require({"agent-loop", "tool-ask-user", "mcp-" + SERVER, "user-questions"} <= active, "DSH 缺少对话所需组件")
    model = blocks.get("agent-default-model", "")
    for key, value in (("model", dsh.MODEL), ("provider", dsh.PROVIDER)):
        require(re.search(rf"""(?m)^    {key}: ['"]?{re.escape(value)}['"]?\s*$""", model),
                "DSH 模型配置不符，未发送项目内容")


class Turn:
    """One process for one message. History lives in the private home, so the next message resumes it."""

    def __init__(self, folder, conversation, *, url, token, instructions, on_question, on_text, on_beat=lambda: None):
        self.home, self.work = Path(folder) / "home", Path(folder) / "work"
        self.conversation = conversation
        self.url, self.token, self.instructions = url, token, instructions
        self.on_question, self.on_text, self.on_beat = on_question, on_text, on_beat
        self._lock = threading.Lock()
        self._client = None
        self._closed = False

    def _open(self):
        from deepseek_harness import DeepSeekHarness
        from deepseek_harness_runtime import resolve_bundled_launch_args

        for path in (self.home, self.work):
            path.mkdir(parents=True, exist_ok=True)
        account = os.environ.get("DSH_HOME") or str(Path.home() / ".dsh")
        require(Path(account).is_absolute(), "dsh 配置目录须为绝对路径")
        config = self.home / "ko-session.yml"
        config.write_text(patch_rows(self.url, self.instructions, account), encoding="utf-8")
        env = _environment(self.token)
        dump = subprocess.run(
            [*resolve_bundled_launch_args(), "--profile", "sdk", "--patch", str(config), "--dump-config"],
            stdin=subprocess.DEVNULL, capture_output=True, timeout=40, check=True, cwd=self.work,
            env={**os.environ, **env, "DSH_HOME": str(self.home)})
        check(dump.stdout.decode("utf-8"))
        return DeepSeekHarness(
            dsh_home=str(self.home), cwd=str(self.work), provider=dsh.PROVIDER, model=dsh.MODEL,
            patches=(str(config),), env=env, base_url=BASE_URL, on_user_question=self._ask,
            initialize_timeout_seconds=60, shutdown_timeout_seconds=3)

    def _ask(self, request, cancelled):
        return {"answers": self.on_question(request.request_id, request.questions, cancelled)}

    def _notice(self, note):
        self.on_beat()
        event = note.payload.get("event")
        if (note.method != "session.event" or note.payload.get("sessionId") != self.conversation
                or not isinstance(event, dict) or event.get("type") != "assistant/message"):
            return
        data = event.get("data") or {}
        content = (data.get("message") or data).get("content") or []
        text = "".join(str(v.get("text") or "") for v in content if isinstance(v, dict) and v.get("type") == "text")
        if text.strip():
            self.on_text(text.strip())

    def _session(self, client, resume):
        """A process that died before its first record has nothing to resume."""
        from deepseek_harness.errors import HarnessError

        if resume:
            try:
                return client.resume_session(self.conversation)
            except HarnessError:
                if self._closed:
                    raise
        return client.start_session(self.conversation)

    def run(self, text, *, resume, speaker="专家"):
        """Block until DSH is idle. Raise a readable reason when it cannot finish."""
        from deepseek_harness.errors import HarnessError

        try:
            client = self._open()
            with self._lock:
                if self._closed:
                    raise Stopped("对话已停止")
                self._client = client
            client.start()
            self.on_beat()
            # DSH treats a leading slash as a host command. Words from here are always plain text.
            result = self._session(client, resume).run(f"{speaker}说：{text}", on_notification=self._notice)
        except (OSError, subprocess.SubprocessError, HarnessError, TimeoutError, UnicodeError) as exc:
            if self._closed:
                raise Stopped("对话已停止") from None
            raise ValueError("DSH 未能启动或中途退出，请检查账号、额度和网络后重试") from exc
        finally:
            self.close()
        require(result.finish_reason == "completed", "DSH 未正常完成本轮，请检查账号、额度和网络后重试")

    def close(self):
        with self._lock:
            self._closed = True
            client, self._client = self._client, None
        if client:
            client.close()
