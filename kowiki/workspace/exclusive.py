"""Avoid overlapping work on the same immutable snapshot within one process."""

import threading
from contextlib import contextmanager

from ..ontology import require

_mutex = threading.Lock()
_running = set()


@contextmanager
def exclusive(key):
    with _mutex:
        require(key not in _running, "该任务已由团队成员启动，请稍后刷新")
        _running.add(key)
    try:
        yield
    finally:
        with _mutex:
            _running.remove(key)
