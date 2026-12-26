"""Host-owned file selection. A model can name a registered reference, never a filesystem path."""

from __future__ import annotations

import hashlib
import os
import re
import stat
from contextlib import contextmanager
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path

from .ontology import require
from .registry import digest

SYSTEM_FILES = {".DS_Store", "Thumbs.db", "desktop.ini"}
# This catches obvious mistakes. File names are never proof of independence.
RESERVED = re.compile(
    r"独立验收|独立对照|验收答案|标准答案|验收对照|参考答案|评分标准|验收要素表|本体验收用例"
    r"|(?:^|[._ /-])(?:holdout|expected|ground[-_ ]?truth|gold|rubric|probes)(?:$|[._ /-])",
    re.I,
)


def relative_name(name, *, check_role=True):
    """Validate a display name shared by local paths, browser uploads and the Python API."""
    require(
        isinstance(name, str) and name.strip() and not re.search(r"[\\:\x00-\x1f\x7f]", name)
        and all(p.strip() and not p.startswith((".", "~$")) for p in name.split("/")),
        "资料须使用有效的相对路径，不可含隐藏项、临时文件或上级目录",
    )
    if check_role:
        require(not RESERVED.search(name), "请将独立验收答案和评分资料另存，只选择本次获准输入")
    return name


def check_link(path):
    require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
            f"资料目录不能包含链接，请核对原件范围：{path.name}")


def children(folder):
    for child in sorted(folder.iterdir(), key=lambda p: p.name):
        check_link(child)
        if child.name in SYSTEM_FILES and child.is_file():
            continue
        relative_name(child.name, check_role=False)
        yield child


def walk(root, *, outside=(), check_role=True):
    """Stable, recursive enumeration, without absolute paths in model data or receipts."""
    root = Path(root)
    check_link(root)
    excluded = tuple(Path(p).resolve() for p in outside if p)
    resolved = root.resolve()
    if root.is_dir():
        root = resolved
        require(root.name and all(not p.is_relative_to(root) and not root.is_relative_to(p) for p in excluded),
                "输入目录须与输出、学习、验收和 Agent 定义分开")
        stack = [root]
        while stack:
            item = stack.pop()
            check_link(item)
            name = item.relative_to(root.parent).as_posix()
            relative_name(name, check_role=check_role)
            if item.is_dir():
                stack.extend(reversed(list(children(item))))
            else:
                require(item.is_file(), f"只能读取普通文件：{name}")
                yield name, item
    else:
        require(root.is_file(), f"找不到普通文件：{root.name}")
        require(all(not resolved.is_relative_to(p) for p in excluded), "请勿将定义、样式或旧结果作为项目输入")
        yield relative_name(root.name, check_role=check_role), root


def _identity(info):
    # Windows Python 3.12 can give stat() the creation time and fstat() the
    # change time in st_ctime_ns. Use the explicit creation time on both.
    stamp = info.st_ctime_ns
    if os.name == "nt":
        stamp = getattr(info, "st_birthtime_ns", stamp)
    return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, stamp


@dataclass(frozen=True)
class Attachment:
    """Immutable source identity. Hash through a bounded buffer, decode only on demand."""
    name: str
    source: Path | bytes
    size: int
    sha: str
    identity: tuple = ()

    @classmethod
    def from_bytes(cls, name, data):
        require(isinstance(data, bytes), "请输入文件原始字节")
        return cls(name, data, len(data), digest(data))

    @classmethod
    def from_path(cls, name, path, *, expected=None):
        path = Path(path)
        check_link(path)
        path = path.resolve(strict=True)
        info = path.stat()
        require(stat.S_ISREG(info.st_mode), "只能读取普通文件")
        item = cls(name, path, info.st_size, "", _identity(info))
        with item.stream() as f:
            sha = hash_stream(f)
        require(expected is None or sha == expected, "输入内容与原始快照不符")
        return cls(name, path, info.st_size, sha, item.identity)

    def verify(self):
        if self.identity:
            require(self.source.resolve() == self.source and _identity(self.source.lstat()) == self.identity,
                    f"本次输入已变化，请重新登记：{self.name}")

    @contextmanager
    def stream(self):
        if isinstance(self.source, bytes):
            with BytesIO(self.source) as handle:
                yield handle
            return
        self.verify()
        # The descriptor and the path must still designate the enumerated regular file.
        def opener(path, flags):
            return os.open(path, flags | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))

        with open(self.source, "rb", opener=opener) as handle:
            require(_identity(os.fstat(handle.fileno())) == self.identity, "输入已变化")
            yield handle
            self.verify()

    def read(self):
        if isinstance(self.source, bytes):
            return self.source
        with self.stream() as f:
            data = f.read()
        require(digest(data) == self.sha, "资料与登记版本不符")
        return data

    def copy_to(self, target):
        with self.stream() as f:
            require(hash_stream(f, target) == self.sha, "复制过程中原件发生变化")


def hash_stream(handle, target=None):
    sha = hashlib.sha256()
    while chunk := handle.read(1024 * 1024):
        sha.update(chunk)
        if target is not None:
            target.write(chunk)
    return sha.hexdigest()


def attachments(items, *, outside=()):
    """Accept mixed file/directory arguments and the original (name, bytes) host API."""
    if isinstance(items, (str, os.PathLike)):
        items = [items]
    seen = set()
    for entry in items:
        if isinstance(entry, (str, os.PathLike)):
            for name, path in walk(entry, outside=outside):
                require(path.resolve() not in seen, "同一资料路径重复，请核对所选范围")
                seen.add(path.resolve())
                yield Attachment.from_path(name, path)
        elif isinstance(entry, Attachment):
            relative_name(entry.name)
            yield entry
        else:
            name, data = entry
            relative_name(name)
            yield Attachment.from_bytes(name, data)
