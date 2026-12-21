"""Resolve exactly the wheel filenames and SHA-256 values reviewed in Git."""

import hashlib
import json
import re
import shutil
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException, IncompleteRead
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import urlopen

LOCK = Path(__file__).resolve().parent / "ops/wheel-digests.json"


def requirements(pins):
    packages = {}
    for name, checksum in pins.items():
        parts = name.split("-")
        if (
            len(parts) != 5
            or not re.fullmatch(r"[\w.]+-[0-9.]+-[\w.-]+\.whl", name, re.ASCII)
            or not re.fullmatch("[a-f0-9]{64}", checksum)
        ):
            raise ValueError(f"无效的 wheel 锁定项 {name}")
        dist, version = parts[0].replace("_", "-").lower(), parts[1]
        expected, hashes = packages.setdefault(dist, (version, {}))
        if version != expected:
            raise ValueError(f"依赖版本不唯一 {dist}")
        hashes[name] = checksum
    if not packages:
        raise ValueError("缺少离线依赖锁")
    return packages


def download(address, limit, *, size=None):
    for attempt in range(3):
        try:
            with urlopen(address, timeout=30) as reply:
                body = reply.read(limit + 1)
                if len(body) > limit:
                    raise ValueError("依赖或元数据超出大小限制")
                if size is not None and len(body) != size:
                    raise IncompleteRead(body, size - len(body))
                if reply.length:
                    raise IncompleteRead(body, reply.length)
                return body
        except (URLError, TimeoutError, ConnectionError, HTTPException):
            if attempt == 2:
                raise


def fetch(dist, version, names, dest):
    """Download by immutable identity. Registry metadata cannot change the chosen artifacts."""
    metadata = download(f"https://pypi.org/pypi/{dist}/{version}/json", 4 * 1024**2)
    files = {row["filename"]: row for row in json.loads(metadata)["urls"]}
    for name, checksum in names.items():
        row = files.get(name, {})
        address = row.get("url", "")
        parsed = urlsplit(address)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "files.pythonhosted.org"
            or row.get("digests", {}).get("sha256") != checksum
            or row.get("yanked")
        ):
            raise ValueError(f"未找到与仓库记录一致的可用 wheel {name}")
        (dest / name).write_bytes(download(address, 80 * 1024**2, size=row["size"]))


def provision(runtime, wheelhouse=None):
    """A supplied cache turns off all downloads. Ignore every file not explicitly pinned."""
    dest = runtime / "wheels"
    dest.mkdir()
    packages = requirements(json.loads(LOCK.read_text(encoding="utf-8")))

    def obtain(dist):
        version, names = packages[dist]
        if wheelhouse is None:
            try:
                fetch(dist, version, names, dest)
            except (URLError, TimeoutError, ConnectionError, HTTPException) as exc:
                raise ValueError(f"下载 {dist} 失败，请重试或指定 --wheelhouse。{exc}") from exc
        for name, expected in names.items():
            if wheelhouse is not None:
                source = wheelhouse / name
                if not source.is_file() or source.is_symlink():
                    raise ValueError(f"离线缓存中缺少普通文件 {name}")
                shutil.copyfile(source, dest / name)
            with (dest / name).open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != expected:
                    raise ValueError(f"离线依赖摘要不符 {name}")
        hashes = "".join(" --hash=sha256:" + val for val in sorted(names.values()))
        return f"{dist}=={version}{hashes}\n"

    with ThreadPoolExecutor(max_workers=4) as pool:
        lock = "".join(pool.map(obtain, sorted(packages)))
    (runtime / "requirements.lock").write_bytes(lock.encode("ascii"))
