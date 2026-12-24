"""Local-only image reader. No model paths, prompts, URLs or subprocess args from the browser."""

from __future__ import annotations

import json
import os
import select
import subprocess
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from ..ontology import require
from ..registry import digest

_LOCK = BoundedSemaphore(1)


def settings():
    python, model = os.getenv("KOWIKI_VISION_PYTHON"), os.getenv("KOWIKI_VISION_MODEL")
    if not python or not model:
        return None
    folder = Path(model)
    if not (Path(python).is_absolute() and Path(python).is_file() and folder.is_absolute()
            and (folder / "config.json").is_file() and any(folder.glob("*.safetensors"))):
        return None
    return python, folder


def identity():
    selected = settings()
    if not selected:
        return None
    _, model = selected
    config = (model / "config.json").read_bytes()
    data = json.loads(config)
    return {"engine": "mlx-vlm", "model": os.getenv("KOWIKI_VISION_NAME") or data.get("model_type", model.name),
            "config": digest(config), "weights": [
                [p.name, p.stat().st_size, p.stat().st_mtime_ns] for p in sorted(model.glob("*.safetensors"))
            ]}


@contextmanager
def reader():
    """One isolated, bounded worker per batch. Free GPU memory before leaving the job."""
    selected = settings()
    require(selected, "此环境尚未启用本机多模态模型")
    python, model = selected
    require(_LOCK.acquire(blocking=False), "本机视觉评测进行中，请稍后再试")
    try:
        with TemporaryDirectory(prefix="ko-vision-") as tmp:
            env = {k: v for k, v in os.environ.items() if k in ("HOME", "PATH", "LANG", "TMPDIR", "LC_ALL")}
            env.update(HF_HUB_OFFLINE="1", TRANSFORMERS_OFFLINE="1", HF_HUB_DISABLE_TELEMETRY="1")
            with subprocess.Popen([python, "-IBu", str(Path(__file__).with_name("vision_worker.py").resolve()),
                                   str(model)], env=env, cwd=tmp, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, start_new_session=True) as process:
                def ask(images, task, limit=320):
                    require(1 <= len(images) <= 2 and 1 <= limit <= 500, "视觉复核请求超出范围")
                    for i, im in enumerate(images):
                        im.save(Path(tmp, f"{i}.png"), format="PNG")
                    cmd = {"task": task, "count": len(images), "limit": limit}
                    process.stdin.write((json.dumps(cmd) + "\n").encode())
                    process.stdin.flush()
                    require(select.select([process.stdout], [], [], 150)[0], "本机视觉模型推理超时")
                    line = process.stdout.readline(65536)
                    require(line and line.endswith(b"\n"), "视觉模型没有给出有效结果，请检查本机推理环境")
                    result = json.loads(line)["text"].strip()
                    require(result, "视觉模型返回空答复")
                    return result
                try:
                    yield ask
                finally:
                    process.stdin.close()
                    if process.poll() is None:
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
    finally:
        _LOCK.release()
