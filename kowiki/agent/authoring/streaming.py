"""Process independent documents as soon as their own visual evidence is complete."""
from __future__ import annotations

from collections import Counter, deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextvars import copy_context
from dataclasses import dataclass, field
from functools import lru_cache
from heapq import heappop, heappush

from ...ontology import require
from ...sources import FORMATS
from . import checkpoints, figures, pages, parallel, pilot_reading, pilots, reading, vision
from .session import InvalidTurn
from .study_progress import Progress


@dataclass
class Document:
    number: int
    meta: dict
    visuals: list = field(default_factory=list)
    pictures: list = field(default_factory=list)
    notes: list = field(default_factory=list)
    counts: dict = field(default_factory=dict)
    blocks: object = None
    next_block: object = None
    pending: int = 0
    fragments: dict = field(default_factory=dict)
    withheld: bool = False
    investigate: bool = False
    invalid: bool = False

    @property
    def ref(self):
        return self.meta["ref"]


class Stream:
    def __init__(self, s, state, *, incremental=True):
        self.s, self.state = s, state
        self.limit = parallel.width()
        self.rotation = pilot_reading.Rotation(s, self.limit) if pilots.active(s, "reading") else None
        self.docs = [Document(i, meta) for i, meta in enumerate(s.manifest["files"], 1)]
        self.scan, self.ready, self.illustrated, self.opened = deque(), deque(), deque(), deque()
        self.pictures = []
        self.futures = {}
        self.active = Counter()
        self.previous = "image"
        self.prefer_visual = True
        self.paused = None
        self.invalid = None
        self.unreadable = None
        # Only bounded active source bytes are retained. The inventory contains descriptions, not images.
        self.blob = lru_cache(maxsize=self.limit)(s.source.blob)
        self.checkpoints = checkpoints.Coordinator(s, state["images"], enabled=incremental)
        self.recovered = self.checkpoints.restore()
        for doc in sorted(self.docs, key=lambda d: not d.meta.get("elements")):
            if doc.ref in self.recovered:
                continue
            if state["images"] and not s.visual and (
                    doc.meta["format"] in figures.SUPPORTED or doc.meta["format"] not in FORMATS
            ):
                self.scan.append(doc)
            else:
                self.ready.append(doc)
        self.progress = Progress(s, self.limit, len(self.scan), images=state["images"])

    def _inventory(self, doc):
        try:
            return [(scope, item) for scope, _, item in vision.jobs_for(self.s, self.reader, doc.meta)]
        finally:
            # A pending document can wait hours for its turn. Decode it again when text work begins.
            self.s.source.cache.pop(doc.ref, None)

    def _scanned(self, doc, jobs):
        self.progress.scanning["completed"] += 1
        self.progress.images["discovered"] += len(jobs)
        if jobs:
            self.progress.images["files"] += 1
            doc.visuals = [None] * len(jobs)
            doc.pictures = jobs
            heappush(self.pictures, (len(jobs), doc.number))
        elif doc.meta.get("elements"):
            self.ready.appendleft(doc)
        else:
            self.ready.append(doc)

    def _picture(self):
        # Short documents can finish even while a large presentation has outstanding calls.
        remaining, number = heappop(self.pictures)
        doc = self.docs[number - 1]
        index = len(doc.visuals) - remaining
        scope, item = doc.pictures[index]
        if remaining > 1:
            heappush(self.pictures, (remaining - 1, number))
        else:
            doc.pictures = []
        job = scope, self.blob(doc.ref)[1], item
        return doc, index, (self.reader.read, job)

    def _block(self):
        while self.ready or self.illustrated or self.opened:
            if (self.ready or self.illustrated) and (
                self.rotation.new(self.opened) if self.rotation else len(self.opened) < self.limit
            ):
                # Alternate between newly completed image files and text, even with just one worker.
                use_visual = self.illustrated and (self.prefer_visual or not self.ready)
                doc = (self.illustrated if use_visual else self.ready).popleft()
                self.prefer_visual = not doc.visuals
                try:
                    if doc.visuals:
                        reading.check_file(self.s, doc.meta, doc.visuals)
                except reading.UnreadableImage as exc:
                    self.unreadable = exc
                    self.progress.documents["blocked"] += 1
                    self.progress.documents["processed"] += 1
                    self.s.source.cache.pop(doc.ref, None)
                    continue
                if self.rotation:
                    self.rotation.admit(doc)
                doc.counts = reading.file_counts(doc.meta, doc.visuals)
                doc.blocks = reading.jobs_for(self.s, doc.number, doc.meta, doc.visuals, doc.counts)
                doc.next_block = next(doc.blocks, None)
                if doc.next_block is None:
                    if self.rotation:
                        self.rotation.release(doc)
                    self._finish(doc)
                    continue
            else:
                doc = self.opened.popleft()
                if doc.next_block is True:
                    doc.next_block = next(doc.blocks)
            job = doc.next_block
            doc.next_block = next(doc.blocks, None)
            if doc.next_block is not None:
                self.opened.append(doc)
            elif self.rotation:
                self.rotation.release(doc)
            index = len(doc.notes)
            doc.notes.append(None)
            return doc, index, (reading._read, self.s, job)

    def _finish(self, doc, *, restored=False):
        if doc.invalid:
            self.progress.documents["blocked"] += 1
            self.progress.documents["processed"] += 1
            self.s.source.cache.pop(doc.ref, None)
            return
        require(len(doc.notes) == doc.counts["blocks"] and all(doc.notes), "资料尚未全部通读")
        docs = self.progress.documents
        if doc.notes:
            record = pages.publish(self.s, self.state, doc.meta, doc.counts, doc.notes, doc.visuals)
            docs["ready"] += 1
            docs["readyWithImages"] += int(bool(doc.visuals))
            docs["withGaps"] += int(bool(record["unread"]))
            docs["uncertain"] += int(bool(record["uncertain"]))
            if not restored:
                self.checkpoints.add(doc)
        else:
            docs["empty"] += 1
        docs["processed"] += 1
        self.s.source.cache.pop(doc.ref, None)

    def _dispatch(self, pool):
        # A single non-model inventory task runs alongside, never ahead of the entire reading pass.
        if self.scan and not self.active["scan"]:
            doc = self.scan.popleft()
            future = pool.submit(copy_context().run, self._inventory, doc)
            self.futures[future] = "scan", doc, None
            self.active["scan"] += 1
        while self.active["image"] + self.active["block"] + self.active["integration"] < self.limit:
            if not self.active["integration"]:
                drain = not self.futures and not (self.ready or self.opened or self.illustrated or self.pictures)
                flush = drain and self.checkpoints.book.pin and not self.paused
                batch = self.checkpoints.take(drain=flush)
                if batch is not None:
                    future = pool.submit(copy_context().run, self.progress.integrate, self.checkpoints.integrate, batch)
                    self.futures[future] = "integration", None, None
                    self.active["integration"] += 1
                    continue
            pictures = self.pictures and not self.paused
            blocks = self.ready or self.illustrated or self.opened
            if not pictures and not blocks:
                break
            if (not pictures and not self.paused and self.active["scan"] and self.limit > 1
                    and self.active["block"] == self.limit - 1):
                break  # Leave one slot for the first image as its inventory arrives.
            balance = self.active["block"] - self.active["image"]
            if blocks and (not pictures or balance < 0 or (balance == 0 and self.previous == "image")):
                kind, task = "block", self._block()
                if task is None:
                    continue
            else:
                kind, task = "image", self._picture()
            doc, index, args = task
            future = pool.submit(copy_context().run, self.progress.run, *args)
            self.futures[future] = kind, doc, index
            doc.pending += 1
            self.active[kind] += 1
            self.previous = kind

    def _accept(self, future):
        kind, doc, index = self.futures.pop(future)
        self.active[kind] -= 1
        if kind == "integration":
            try:
                future.result()
            except InvalidTurn as exc:
                if not self.s.manifest.get("pilot"):
                    raise
                # A rejected preview or synthesis cannot advance the ordered checkpoint.
                # Leave its recovery record intact and drain the independent reading queue.
                self.checkpoints.enabled = False
                self.invalid = self.invalid or exc
            return
        if kind == "scan":
            self._scanned(doc, future.result())
            return
        doc.pending -= 1
        try:
            result, fresh = future.result()
        except InvalidTurn as exc:
            # A bad block cannot publish a page or pass coverage. Keep the other validated
            # receipts and continue independent work. Transport, scope and integrity errors propagate.
            if kind != "block" or not self.s.manifest.get("pilot"):
                raise
            self.invalid = self.invalid or exc
            doc.invalid = True
            if doc.next_block is None and not doc.pending:
                self._finish(doc)
            return
        except vision.BudgetReached as exc:
            # Pause only this lane. Finish all ready text and keep the batch incomplete.
            self.paused = exc
            return
        if kind == "image":
            doc.visuals[index] = result
            self.progress.image(result, fresh)
            if not doc.pictures and not doc.pending and all(doc.visuals):
                self.illustrated.append(doc)
        else:
            doc.notes[index] = result
            self.progress.blocks["completed"] += 1
            self.progress.blocks["cached"] += int(not fresh)
            if self.rotation:
                pilot_reading.record(self.s, self.state, doc, index, result)
                if not self.s.manifest.get("collection") and pilots.review_block(self.s, doc.meta):
                    require(result["role"] != "holdout", f"{doc.ref} 疑似含验收答案，请隔离后重新登记")
                    if result["role"] != doc.meta["role"]:
                        # No material checkpoint for a disputed role. Other files can still finish.
                        doc.invalid = True
                        self.invalid = self.invalid or ValueError(
                            f"{doc.ref} 的用途与登记有冲突，已暂停试做。请核对原件和隔离范围，另开学习目录")
                    else:
                        doc.notes[index] = {k: result[k] for k in ("part", "summary", "evidence", "role")}
            if doc.next_block is None and not doc.pending:
                self._finish(doc)

    def run(self):
        for doc in self.docs:
            if record := self.recovered.get(doc.ref):
                doc.counts = record["counts"]
                doc.notes = record["notes"]
                doc.visuals = record["visuals"]
                self.progress.blocks["completed"] += len(doc.notes)
                self.progress.blocks["cached"] += len(doc.notes)
                if not self.s.visual:
                    self.progress.images["files"] += int(bool(doc.visuals))
                    self.progress.images["discovered"] += len(doc.visuals)
                    for row in doc.visuals:
                        self.progress.image(row, False)
                self._finish(doc, restored=True)
        if self.s.visual:
            by_ref = {doc.ref: doc for doc in self.docs}
            for row in self.s.visual["rows"]:
                if row["ref"] not in self.recovered:
                    by_ref[row["ref"]].visuals.append(row)
                self.progress.image(row, False)
            self.progress.images["files"] = sum(bool(doc.visuals) for doc in self.docs)
            self.progress.images["discovered"] = len(self.s.visual["rows"])
        elif not self.state["images"]:
            reading.require_readable(self.s, {})
        with self.progress, ThreadPoolExecutor(max_workers=self.limit + 1, thread_name_prefix="study") as pool:
            if self.state["images"] and not self.s.visual:
                self.reader = vision.reader_for(self.s, authorized=True)
            try:
                while True:
                    self._dispatch(pool)
                    self.progress.publish()
                    if not self.futures:
                        break
                    timeout = None if self.active["integration"] else self.checkpoints.delay()
                    if timeout == 0 and self.active["image"] + self.active["block"] >= self.limit:
                        timeout = None
                    done, _ = wait(self.futures, timeout=timeout, return_when=FIRST_COMPLETED)
                    for future in done:
                        self._accept(future)
            finally:
                if self.rotation:
                    self.rotation.close()
                for pending in self.futures:
                    pending.cancel()
            if self.paused:
                raise self.paused
            if self.unreadable:
                raise self.unreadable
            if self.invalid:
                raise self.invalid
            require(self.progress.documents["processed"] == len(self.docs), "资料尚未全部通读")


def prepare(s, state, *, incremental=True):
    stream = Stream(s, state, incremental=incremental)
    stream.run()
    # Completion order, worker count and cache hits never change source or block order.
    if state["images"] and not s.visual:
        s.visual = vision.persist(stream.reader.root, [row for doc in stream.docs for row in doc.visuals],
                                  hosted=stream.reader.hosted)
        if s.manifest.get("collection"):
            state["vision"] = s.visual["digest"]
            s.put("batch", state)
    reading.persist(s, [doc.counts for doc in stream.docs], [n for doc in stream.docs for n in doc.notes])
