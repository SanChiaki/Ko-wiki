"""Exchange one turn with the calling agent. Ko-wiki never selects or launches its model."""

from __future__ import annotations

import base64
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from ..ontology import require
from ..registry import digest
from .definition import encode

LIMIT = 800_000


class ChannelError(OSError):
    """Transport failures must never count as an invalid model answer or a failed test case."""


def emit(event):
    """Keep the JSONL wire in UTF-8, including when Windows redirects stdout."""
    line = encode(event)
    if stream := getattr(sys.stdout, "buffer", None):
        stream.write(line.encode() + b"\n")
        stream.flush()
    else:
        print(line, flush=True)


def calling(args):
    return getattr(args, "host", False) or getattr(args, "stdio", False)


def options(parser, *, required=True):
    group = parser.add_mutually_exclusive_group(required=required)
    group.add_argument("--host", action="store_true", help="由当前会话逐轮读取提示和图片并提交 JSON 文件")
    group.add_argument("--stdio", action="store_true", help="由宿主通过标准输入输出逐行交换 JSON")
    group.add_argument("--allow-dsh", action="store_true", help="另行授权启动本机 dsh Flash")


def flag(args):
    require(sum((args.host, args.stdio, args.allow_dsh)) == 1, "请选择本次授权的模型宿主")
    if args.allow_dsh:
        return "--allow-dsh"
    return "--stdio" if args.stdio else "--host"


def select(args):
    mode = flag(args)
    return None if mode == "--allow-dsh" else Host(mode[2:])


def _stdio(request):
    emit({"done": False, **request})
    line = getattr(sys.stdin, "buffer", sys.stdin).readline(LIMIT + 2)
    if isinstance(line, str):
        line = line.encode()
    require(line.endswith(b"\n") and len(line) <= LIMIT + 1, "宿主已断开或答复过长")
    return line.rstrip(b"\r\n")


def _files(prompt, images, timeout):
    # Shell tools may lack interactive stdin. A private directory per turn also keeps long
    # prompts and binary images out of the terminal and prevents late replies crossing turns.
    with TemporaryDirectory(prefix="ko-turn-") as temp:
        root = Path(temp).resolve()
        question, reply = root / "prompt.txt", root / "reply.json"
        payload = prompt.encode()
        question.write_bytes(payload)
        paths = [root / f"{i}.png" for i in range(len(images))]
        for path, page in zip(paths, images):
            path.write_bytes(page)
        emit({"done": False, "promptFile": str(question), "images": list(map(str, paths)),
              "replyFile": str(reply)})
        deadline = time.monotonic() + timeout
        while not reply.exists():
            require(time.monotonic() < deadline, "等待当前会话答复超时，未采用本轮结果")
            time.sleep(0.1)
        require(not reply.is_symlink() and reply.is_file() and reply.stat().st_size <= LIMIT,
                "请原子提交本轮 JSON 答复，不能使用链接或超长文件")
        require(question.read_bytes() == payload and all(p.read_bytes() == im for p, im in zip(paths, images)),
                "本轮提示或图片已改变，未采用答复")
        return reply.read_bytes().rstrip(b"\r\n")


class Host:
    """Single request/response channel. The host owns model identity and context isolation."""

    def __init__(self, driver):
        require(driver in ("host", "stdio"), "未知的宿主协议")
        self.driver = driver
        self._lock = Lock()
        self._closed = False

    def _exchange(self, transport, *args):
        # One outstanding turn, even if the caller uses an independent worker pool.
        with self._lock:
            if self._closed:
                raise ChannelError("宿主连接已关闭")
            try:
                raw = transport(*args)
                require(raw.strip() and len(raw) <= LIMIT, "宿主答复为空或过长")
                return raw.decode()
            except (OSError, ValueError) as exc:
                self._closed = True
                raise ChannelError(str(exc)) from exc

    def operation(self, call, request):
        """A pinned read-only tool frame is never a model prompt or a file handoff."""
        require(self.driver == "stdio", "只读业务工具需要已获授权的 JSONL 宿主")
        return self._exchange(_stdio, {"operation": call, "request": request})

    def reference(self, query, request, nonce):
        """Only the host may release a historical reference, or withhold it for this turn."""
        require(self.driver == "stdio", "历史参考需要已获授权的 JSONL 宿主")
        return self._exchange(_stdio, {"reference": query, "nonce": nonce, "request": request})

    def assessment(self, call, request, nonce):
        """Adoption checks are a separate host capability, never delegated to a model."""
        require(self.driver == "stdio", "采用检查需要已获授权的 JSONL 宿主")
        return self._exchange(_stdio, {"assessment": call, "nonce": nonce, "request": request})

    def __call__(self, prompt, *, images=(), timeout=1200):
        if self.driver == "stdio":
            frame = {"prompt": prompt}
            if images:
                frame["images"] = [base64.b64encode(p).decode("ascii") for p in images]
            answer = self._exchange(_stdio, frame)
        else:
            answer = self._exchange(_files, prompt, images, timeout)
        receipt = {"driver": self.driver, "input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}
        if images:
            receipt["image_sha256"] = [digest(page) for page in images]
        return answer, receipt

    def read_images(self, prompt, pages):
        return self(prompt, images=pages)[0]
