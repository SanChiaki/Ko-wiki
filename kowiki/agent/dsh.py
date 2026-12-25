"""Fresh dsh Flash processes for isolated turns and host-mediated tool requests.

Text enters stdin. Optional page images enter through a per-turn attachment
plugin, outside the empty working directory. Never expose any project paths.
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
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from ..ontology import require
from ..registry import digest

PATCH = Path(__file__).with_name("dsh-flash.yml")
IMAGE_PLUGIN = Path(__file__).with_name("dsh-images.mjs")
MODEL = "deepseek-flash"
PROVIDER = "deepseek-official"
EFFORTS = ("off", "low", "high")
EFFORT_POLICY = "adaptive-v1"
_EFFORT = ContextVar("ko_dsh_effort", default=None)


def delivery_budget():
    """Capture the process setting once per delivery. Other model uses are independent."""
    effort = os.getenv("KOWIKI_DELIVERY_EFFORT", "provider").strip().lower()
    if effort == "provider":
        return None  # Explicitly use the original provider patch, without overrides.
    require(effort in EFFORTS, "KOWIKI_DELIVERY_EFFORT 须为 off、low、high 或 provider")
    return effort


def turn_effort(baseline, previous=None, *, failures=0):
    """Escalation applies to one turn and cannot reduce the host's chosen floor."""
    if baseline is None:
        return None
    require(baseline in EFFORTS, "未知的默认推理档位")
    extra = "high" if failures >= 3 else "low" if failures >= 2 else "off"
    if previous and "nextEffort" in previous:
        extra = previous["nextEffort"]
        require(
            extra in ("low", "high")
            and previous["ok"]
            and previous["tool"] in ("record", "inspect"),
            "推理档位请求无效",
        )
    return max((baseline, extra), key=EFFORTS.index)


def patch_bytes(effort=None):
    """Derive the exact per-turn patch without changing user or authoring defaults."""
    base = PATCH.read_bytes()
    if effort is None:
        return base
    require(effort in EFFORTS, "未知的 dsh 推理档位")
    marker = f"    model: {MODEL}".encode()
    require(
        base.count(marker) == 1 and b"reasoningEffort:" not in base,
        "无法确认 dsh 推理配置",
    )
    return base.replace(marker, marker + f"\n    reasoningEffort: {effort}".encode())


@contextmanager
def delivery_turn(effort):
    """Isolate concurrent deliveries. All calls still go through run()."""
    require(effort is None or effort in EFFORTS, "未知的 dsh 推理档位")
    token = _EFFORT.set(effort)
    try:
        yield
    finally:
        _EFFORT.reset(token)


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
        "TEMP",
        "TMP",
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
    return {
        **{key: os.environ[key] for key in names if key in os.environ},
        "PWD": folder,
    }


def _nested_profile(env, settings):
    """Keep each nested Harness turn's mutable profile, sessions and attachments in its sandbox."""
    if not os.environ.get("DSH_SESSION_ID"):
        return []
    # The workspace sandbox cannot write the calling user's profile or chmod its attachment root.
    # Let dsh's own credentials plugin use the signed-in account. Never read or copy the key file.
    home = env.get("DSH_HOME") or str(Path.home() / ".dsh")
    require(Path(home).is_absolute(), "dsh 配置目录须为绝对路径")
    env["DSH_HOME"] = str(settings / "harness")
    overlay = settings / "account.yml"
    overlay.write_text(json.dumps([{"id": "credentials", "config": {"dshHome": home}}]), encoding="utf-8")
    return ["--patch", str(overlay)]


def _check(config, *, effort=None):
    # dsh config includes JS tags. Do not evaluate it, or persist any of its values.
    blocks = dict(re.findall(r"(?ms)^- id: (\S+)\s*\n(.*?)(?=^- id: |\Z)", config))
    model = blocks.get("agent-default-model", "")
    for key, value in (("model", MODEL), ("provider", PROVIDER)):
        require(
            re.search(rf"""(?m)^    {key}: ['"]?{re.escape(value)}['"]?\s*$""", model),
            "dsh 模型配置不符，未发送项目内容",
        )
    if effort is not None:
        require(
            effort in EFFORTS
            and re.findall(r"""(?m)^    reasoningEffort: ['"]?(\w+)['"]?\s*$""", model)
            == [effort],
            "dsh 未启用指定推理档位，未发送项目内容",
        )
    for key, value in blocks.items():
        if key.startswith(("tool-registry-", "tool-result-pruner")):
            continue
        if key.startswith("tool-") or key in (
            "agent-instructions",
            "skill-filesystem",
            "upstream-skills",
        ):
            require(
                re.search(r"(?m)^  disabled: true\s*$", value),
                "dsh 启用了额外工具，未发送项目内容",
            )
    require(
        all(
            k in blocks
            for k in ("tool-fs", "tool-bash", "tool-web", "agent-instructions")
        ),
        "无法确认 dsh 工具隔离",
    )


def _events(raw, *, images=()):
    attached = False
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
            counts = event.get("usage") or {}
            require(isinstance(counts, dict), "dsh 用量记录无效")
            for key, count in counts.items():
                if type(count) is int:
                    usage[key] = usage.get(key, 0) + count
        elif typ == "kowiki-images" and images:
            require(event.get("hashes") == list(images) and final is None, "dsh 收到的页面图片与请求不符")
            attached = True
        elif typ == "final":
            require(final is None, "dsh 出现多份最终答复，未采用本次结果")
            final = event
        elif typ not in ("session", "thinking", "text", "status"):
            raise ValueError("dsh 出现未授权工具、额外事件或执行错误，本次结果未采用")
    require(
        final and (final.get("reason") or {}).get("kind") == "completed",
        "dsh 未正常生成内容",
    )
    require(not images or attached, "dsh 未确认图片输入，未采用本次答复。请检查 Harness 版本和附件支持。")
    answer = final.get("text")
    require(isinstance(answer, str) and answer.strip(), "dsh 返回了空结果")
    return answer, usage


def _image_patch(uri):
    return ("\n- id: session-title-llm\n  disabled: true\n"
            "- insert:\n    - id: kowiki-page-images\n      name: " + uri + "\n").encode()


def image_config():
    """Stable across temporary directories, distinct from text-only turns."""
    return digest(patch_bytes() + _image_patch(IMAGE_PLUGIN.name) + IMAGE_PLUGIN.read_bytes())


def check_images(prompt, pages, answer, receipt):
    """Validate the actual PNGs, not just a successful text turn, in both hosts."""
    require(isinstance(answer, str) and isinstance(receipt, dict) and 1 <= len(pages) <= 2,
            "dsh 图片回执缺失")
    require(receipt.get("driver") == "dsh" and receipt.get("provider") == PROVIDER
            and receipt.get("model") == MODEL and receipt.get("image_config") == image_config()
            and receipt.get("input_sha256") == digest(prompt.encode())
            and receipt.get("output_sha256") == digest(answer.encode())
            and receipt.get("image_sha256") == [digest(raw) for raw in pages],
            "dsh 图片或模型回执不符，未采用本次判断")
    require(answer.strip() and len(answer) <= 3200, "dsh 视觉答复为空或过长，请重试")


def run(prompt: str, *, timeout=180, images=()):
    """Run a stateless task. Expose only the answer and non-sensitive provenance."""
    exe = shutil.which("dsh")
    require(exe and PATCH.is_file(), "找不到本机 dsh 或 Flash 配置")
    payload = prompt.encode()
    require(0 < len(payload) <= 1_200_000, "dsh 输入为空或超过上限")
    require(len(images) <= 2 and all(isinstance(im, bytes) and im.startswith(b"\x89PNG\r\n\x1a\n")
            and len(im) <= 8_000_000 for im in images), "请提供一至两张受控的页面 PNG")
    hashes = [digest(im) for im in images]
    start = time.monotonic()
    effort = _EFFORT.get()
    patch = patch_bytes(effort)
    with (
        tempfile.TemporaryDirectory(prefix="ko-turn-") as folder,
        tempfile.TemporaryDirectory(prefix="ko-settings-") as settings,
    ):
        env = _env(folder)
        config_path = Path(settings) / PATCH.name
        if images:
            plugin = Path(settings).resolve() / IMAGE_PLUGIN.name
            plugin.write_bytes(IMAGE_PLUGIN.read_bytes())
            patch += _image_patch(plugin.as_uri())
        config_path.write_bytes(patch)
        base = [exe, "headless", *_nested_profile(env, Path(settings).resolve()), "--patch", str(config_path)]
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
            composed = config.stdout.decode()
            _check(composed, effort=effort)
            if images:
                require(re.search(rf"""(?m)^- id: kowiki-page-images\s*\n  name: ['"]?{re.escape(plugin.as_uri())}['"]?\s*$""",
                                  composed), "dsh 未加载页面附件支持，未发送图片。请检查 Harness 版本。")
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
            args = [
                *base,
                "--permission-mode",
                "read-only",
                "--approval-policy",
                "never",
                "--json",
                "-",
            ]
            for i, image in enumerate(images):
                (Path(settings) / f"{i}.png").write_bytes(image)
            ready = time.monotonic()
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
                require(
                    child.returncode == 0, "dsh 执行失败，请检查本机账号、额度和网络"
                )
        except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
            raise ValueError(
                "dsh 未能启动、配置失败或响应超时。没有采用本次结果。"
            ) from exc
        finished = time.monotonic()
        require(not any(Path(folder).iterdir()), "dsh 在工作目录创建了文件，结果已丢弃")
        require(config_path.read_bytes() == patch, "dsh 配置在运行时被修改，结果已丢弃")
        answer, usage = _events(data, images=hashes)
    return answer, {
        "driver": "dsh",
        "version": version[:64],
        "provider": PROVIDER,
        "model": MODEL,
        "seconds": round(time.monotonic() - start, 2),
        "input_sha256": digest(payload),
        "output_sha256": digest(answer.encode()),
        "patch_sha256": digest(patch),
        **({"image_sha256": hashes, "image_config": image_config()} if images else {}),
        **(
            {"reasoning_effort": effort, "effort_policy": EFFORT_POLICY}
            if effort
            else {}
        ),
        "preflight_seconds": round(ready - start, 3),
        "headless_seconds": round(finished - ready, 3),
        "input_bytes": len(payload),
        "output_bytes": len(answer.encode()),
        "usage": usage,
    }
