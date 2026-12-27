"""Live collection counters. Only validated receipts and reports drive resumption."""
from __future__ import annotations

from collections import deque
from datetime import datetime, timezone
from math import ceil
from threading import Lock, local
from time import monotonic

from ...ontology import text


def _now():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Progress:
    def __init__(self, s, workers, scan_count, *, images=True):
        self.session, self.workers = s, workers
        self.started = _now()
        self.scanning = {"completed": 0, "total": scan_count}
        self.images = dict(enabled=images, files=0, discovered=0, completed=0, read=0, unread=0,
                           zoomed=0, uncertain=0, cached=0)
        self.documents = dict(total=len(s.manifest["files"]), processed=0, ready=0, readyWithImages=0,
                              withGaps=0, uncertain=0, empty=0, blocked=0)
        self.blocks = dict(completed=0, cached=0)
        self.times = deque(maxlen=201)
        self.active = dict(images=0, reading=0)
        self.calls = dict(images=0, reading=0)
        self.peak = 0
        self.lock = Lock()
        self.thread = local()
        self.original = s.invoke

    def __enter__(self):
        self.publish()
        self.session.invoke = self._invoke
        return self

    def __exit__(self, exc_type, *_):
        self.session.invoke = self.original
        self.publish("paused" if exc_type else "finished")

    def _write(self):
        self.session.put("reading-progress", {
            **self.snapshot, "updatedAt": _now(), "calls": self.calls.copy(),
            **({"driver": "host"} if self.session.hosted else {}),
            "inFlight": {**{k: v for k, v in self.active.items() if k != "integration" or v},
                         "total": sum(self.active.values())}, "peak": self.peak,
        })

    def _invoke(self, *args, **kwargs):
        """Measure actual calls inside the shared model semaphore, excluding render, cache and retries in queue."""
        kind = "images" if "images" in kwargs else "reading"
        if getattr(self.thread, "integration", False):
            kind = "integration"
        self.thread.fresh = True
        try:
            with self.lock:
                self.active[kind] = self.active.get(kind, 0) + 1
                self.calls[kind] = self.calls.get(kind, 0) + 1
                self.peak = max(self.peak, sum(self.active.values()))
                self._write()
            return self.original(*args, **kwargs)
        finally:
            with self.lock:
                self.active[kind] -= 1
                self._write()

    def run(self, fn, *args):
        self.thread.fresh = False
        result = fn(*args)
        return result, self.thread.fresh

    def integrate(self, fn, *args):
        from . import parallel

        self.thread.integration = True
        try:
            with parallel.single_lane():
                return fn(*args)
        finally:
            self.thread.integration = False

    def image(self, row, fresh):
        self.images["completed"] += 1
        self.images["read" if row["state"] == "read" else "unread"] += 1
        self.images["zoomed"] += int("crop" in row)
        self.images["uncertain"] += int(row["state"] == "read" and text(row["uncertain"]))
        if fresh:
            self.times.append(monotonic())
        elif row.get("calls"):
            self.images["cached"] += 1

    def _timing(self, state):
        counted = self.images["enabled"] and self.scanning["completed"] == self.scanning["total"]
        total = self.images["discovered"] if counted else None
        remaining = None if total is None else total - self.images["completed"]
        speed = eta = None
        # Discard the first completion and require both a meaningful interval and enough new images.
        # One image can require a zoom, a retry, or no request at all.
        if len(self.times) >= 11 and (elapsed := self.times[-1] - self.times[0]) >= 60:
            seconds = elapsed / (len(self.times) - 1)
            speed = round(3600 / seconds, 1)
            if state == "running" and remaining is not None:
                eta = ceil(seconds * remaining)
        return {"total": total, "remaining": remaining, "perHour": speed, "etaSeconds": 0 if remaining == 0 else eta}

    def publish(self, state="running"):
        # The coordinator alone changes counters. Calls from workers only update the live gauges.
        with self.lock:
            self.snapshot = {
                "phase": "streaming", "unit": "materials", "completed": self.documents["ready"],
                "files": self.documents["total"], "workers": self.workers, "startedAt": self.started,
                "stream": state, "inventory": self.scanning.copy(), "documents": self.documents.copy(),
                "blocks": self.blocks.copy(), "images": {**self.images, **self._timing(state)},
            }
            self._write()
