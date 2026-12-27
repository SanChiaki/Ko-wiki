"""Bounded study work. Only independent tasks run together. Results follow source order."""

from __future__ import annotations

import os
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import contextmanager
from contextvars import ContextVar, copy_context
from functools import lru_cache
from threading import BoundedSemaphore, Lock

from ...ontology import require


def workers():
    raw = os.environ.get("KOWIKI_STUDY_WORKERS", "4")
    require(raw in {str(i) for i in range(1, 9)}, "KOWIKI_STUDY_WORKERS 须为 1 到 8")
    return int(raw)


@lru_cache(maxsize=16)
def _gate(size, pool):
    return BoundedSemaphore(size)


_lock = Lock()
_single = ContextVar("study_single_lane", default=False)


@contextmanager
def single_lane():
    """Use one lane for a caller-driven conversation or nested checkpoint work."""
    token = _single.set(True)
    try:
        yield
    finally:
        _single.reset(token)


def width():
    return 1 if _single.get() else workers()


def slot(pool="model"):
    """Bound model calls and decoded images separately across all uploads and builds in this process."""
    with _lock:
        return _gate(workers(), pool)


def ordered(fn, tasks, *, progress=None):
    """Keep at most N pending jobs and join started work on error before releasing the build."""
    it, size = iter(tasks), width()
    results, queued = [], {}
    completed = 0
    if size == 1:
        for task in it:
            results.append(fn(task))
            if progress:
                progress(len(results))
        return results
    with ThreadPoolExecutor(max_workers=size, thread_name_prefix="study") as pool:
        try:
            while True:
                while len(queued) < size:
                    try:
                        task = next(it)
                    except StopIteration:
                        break
                    future = pool.submit(copy_context().run, fn, task)
                    queued[future] = len(results)
                    results.append(None)
                if not queued:
                    return results
                done, _ = wait(queued, return_when=FIRST_COMPLETED)
                for future in done:
                    results[queued.pop(future)] = future.result()
                    completed += 1
                    if progress:
                        progress(completed)
        finally:
            for pending in queued:
                pending.cancel()
