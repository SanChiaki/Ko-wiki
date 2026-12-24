"""Short-lived counters for a single in-flight conversation request."""

from __future__ import annotations

import re
from contextlib import contextmanager
from threading import Lock

from ..ontology import require

_lock = Lock()
_active = {}


def _key(store, body, actor, lab):
    token = body.get("progressId")
    require(isinstance(token, str) and re.fullmatch(r"[0-9a-f]{32}", token), "请重新发起本次请求")
    version = body.get("version") or ""
    require(isinstance(body["id"], str) and isinstance(version, str), "请指定 Agent 和版本")
    return store.root, lab, actor.name, actor.role, body["id"], version, token


def read(store, body, actor, lab):
    key = _key(store, body, actor, lab)
    with _lock:
        return dict(_active.get(key, {}))


@contextmanager
def observe(store, body, actor, lab):
    if not body.get("progressId"):
        yield None
        return
    key = _key(store, body, actor, lab)
    counters = {"step": 0, "records": 0, "pages": 0}

    def update(step):
        # Never copy a model message, error string, source value or identifier.
        with _lock:
            counters.update(step=step["step"], label=step["label"], ok=step["ok"])
            counters["records"] += len(step.get("records", []))
            if step.get("preview"):
                counters["pages"] = step["preview"]["pages"]

    with _lock:
        require(key not in _active, "请求正在执行，请勿重复提交")
        _active[key] = counters
    try:
        yield update
    finally:
        with _lock:
            _active.pop(key, None)
