"""Publish complete local files and directories without exposing a partial copy."""

from __future__ import annotations

import errno
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import NamedTemporaryFile
from time import sleep

_WINDOWS = os.name == "nt"


def _retry(operation, *args, **kwargs):
    # On Windows a reader without delete sharing can temporarily block a
    # rename or unlink. Access denied (5) can also be permanent. Bound the
    # wait, preserve the OS error and never retry the writer/model itself.
    for delay in (0.02, 0.05, 0.1, 0.2, 0.4, 0.8):
        try:
            return operation(*args, **kwargs)
        except OSError as exc:
            code = getattr(exc, "winerror", None)
            # The Windows CRT may report sharing conflicts from open() as
            # EACCES without a native winerror. Never retry POSIX EACCES.
            if code not in (5, 32, 33) and not (_WINDOWS and code is None and exc.errno == errno.EACCES):
                raise
            sleep(delay)
    return operation(*args, **kwargs)


def lock_handle(handle):
    """Take a nonblocking single-writer lock, held until this handle closes."""
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def read_bytes(path: Path):
    """An atomic replacement may briefly deny a Windows reader access to the record."""
    return _retry(path.read_bytes)


@contextmanager
def exclusive_marker(path: Path):
    """Only the writer that created this marker may remove it."""
    handle = path.open("xb")  # A collision must leave the other writer's marker alone.
    try:
        with handle:
            yield
    finally:
        _retry(path.unlink, missing_ok=True)


@contextmanager
def writer(path: Path, *, replace=False, encoding=None):
    """Close the temporary handle before publishing or removing its name."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, delete=False, mode="w" if encoding else "wb", encoding=encoding)
    pending = Path(tmp.name)
    try:
        with tmp:
            yield tmp
        if replace:
            _retry(pending.replace, path)
        elif _WINDOWS:
            # Windows rename fails on collision, including a concurrent writer.
            _retry(pending.rename, path)
        else:
            # POSIX rename could overwrite a winner. Link is create-only.
            os.link(pending, path)
            return
        pending = None
    finally:
        if pending is not None:
            _retry(pending.unlink, missing_ok=True)


def publish_directory(source: Path, target: Path, *, existing_empty=False):
    """Commit a sibling tree with a single rename. Never merge into a destination."""
    # Windows cannot rename onto even an empty directory. Only remove a
    # pre-validated placeholder, at commit time. rmdir rejects late arrivals.
    remove_empty = _WINDOWS and existing_empty
    if remove_empty:
        _retry(target.rmdir)
    try:
        _retry(source.rename, target)
    except OSError as exc:
        if remove_empty:
            try:
                target.mkdir(mode=0o700)
            except FileExistsError:
                pass  # Another writer owns this name now.
            except OSError as restore:
                exc.add_note(f"无法恢复原空目录 {target}: {restore}")
        raise
