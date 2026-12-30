"""One-use local upload tickets, scoped to an authenticated session. No caller-supplied paths."""

from __future__ import annotations

import base64
import re
import secrets
import time
from contextlib import contextmanager

from ..ontology import require
from ..registry import digest
from ..source_catalog import Attachment, relative_name
from .exclusive import exclusive

CHUNK = 2 * 1024**2
EXPIRES = 24 * 3600


def _root(store, session):
    require(session, "需要有效会话才能上传资料")
    return store.root / "incoming" / digest(session.encode())


def _part(folder, token, suffix):
    require(isinstance(token, str) and re.fullmatch("[a-f0-9]{48}", token), "无效的上传凭据")
    return folder / (token + suffix)


def _sweep(root):
    """Remove abandoned parts; in-use files are owned and removed by bind()."""
    until = time.time() - EXPIRES
    for folder in root.iterdir():
        if folder.is_symlink() or not re.fullmatch("[a-f0-9]{64}", folder.name) or not folder.is_dir():
            continue
        for path in folder.iterdir():
            if re.fullmatch(r"[a-f0-9]{48}\.(part|ready)", path.name):
                try:
                    if path.lstat().st_mtime < until:
                        path.unlink(missing_ok=True)
                except OSError:
                    continue


def append(store, session, body):
    """A chunk is a transport window, not a cap on an attachment or on a job."""
    folder = _root(store, session)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    token = body.get("upload")
    if token is None:
        token = secrets.token_hex(24)
        marker = folder.parent / "sweep"
        if not marker.exists() or time.time() - marker.stat().st_mtime > 3600:
            marker.touch()
            _sweep(folder.parent)
    path = _part(folder, token, ".part")
    with exclusive(path):
        if body.get("cancel") is True:
            path.unlink(missing_ok=True)
            path.with_suffix(".ready").unlink(missing_ok=True)
            return {"cancelled": True}
        offset = body.get("offset")
        payload = body.get("data")
        require(type(offset) is int and offset >= 0 and isinstance(payload, str)
                and len(payload) <= (CHUNK + 2) // 3 * 4, "上传分块无效")
        raw = base64.b64decode(payload, validate=True)
        require(len(raw) <= CHUNK and (raw or body.get("final") is True), "请检查上传分块")
        if "upload" not in body:
            require(offset == 0, "首块必须从头开始")
            path.touch(mode=0o600, exist_ok=False)
        require(path.is_file() and not path.is_symlink() and path.stat().st_size == offset,
                "上传进度不符，请重新选择资料")
        with path.open("ab") as handle:
            handle.write(raw)
        if body.get("final") is True:
            path.rename(path.with_suffix(".ready"))
        return {"upload": token, "offset": offset + len(raw)}


@contextmanager
def bind(store, session, body):
    """Only file fields are redeemed, just once, with cleanup even after a failed generation."""
    claimed = []

    def resolve(row, key, name):
        data = row[key] if isinstance(row, list) else row.get(key)
        if not isinstance(data, dict) or "upload" not in data:
            return
        require(set(data) == {"upload", "size"} and type(data["size"]) is int, "输入凭据格式错误")
        ready = _part(_root(store, session), data["upload"], ".ready")
        relative_name(name, check_role=False)
        with exclusive(ready.with_suffix(".part")):
            require(ready.is_file() and not ready.is_symlink(), "上传未完成、已使用或不属于当前会话")
            active = ready.with_suffix(".active")
            ready.rename(active)
            claimed.append(active)
        item = Attachment.from_path(name, active)
        require(item.size == data["size"], "输入资料未完整上传")
        row[key] = item

    try:
        if isinstance(body, dict):
            if body.get("op") in ("upload", "addKnowledge"):
                resolve(body, "data", body.get("name"))
            if body.get("kind") in ("upload", "style", "officeReturn"):
                resolve(body, "base64", body.get("name"))
            if body.get("op") in ("inspect", "export") and "format" in body:
                resolve(body, "data", "template")
            if body.get("op") == "previewUnits":
                resolve(body, "file", "delivery.pptx")
                for key in ("renders", "looks"):
                    if isinstance(rows := body.get(key), list):
                        for i in range(len(rows)):
                            resolve(rows, i, f"page-{i + 1}")
            if body.get("op") == "wikiPreview" or body.get("kind") == "chat":
                entries = body.get("sources" if body.get("op") == "wikiPreview" else "supplements", [])
                if isinstance(entries, list):
                    for row in entries:
                        if isinstance(row, dict):
                            resolve(row, "data", row.get("name"))
            if body.get("op") == "exam":
                for key in ("reference", "rubric", "probes"):
                    if isinstance(body.get(key), dict):
                        resolve(body[key], "data", body[key].get("name"))
            if body.get("op") in ("conversation", "use", "useTrial", "exam", "addCase"):
                fields = ("inputs", "outputs") if body["op"] == "addCase" else ("inputs",)
                for row in (row for field in fields for row in body.get(field, []) or []):
                    if isinstance(row, dict):
                        resolve(row, "data", row.get("name"))
                if isinstance(body.get("style"), dict):
                    resolve(body["style"], "data", "style.pptx")
            if isinstance(body.get("files"), list) and "pptx" in body and "log" in body:
                for row in body["files"]:
                    if isinstance(row, dict):
                        resolve(row, "data", row.get("path"))
        yield
    finally:
        for path in claimed:
            path.unlink(missing_ok=True)
