"""Incremental knowledge integration and trial-only capability snapshots for one intake."""
from __future__ import annotations

import os
from collections import Counter, defaultdict, deque
from copy import copy
from time import monotonic

from ... import sources
from ...ontology import require
from . import checkpoint_drafts, parallel, pilots, study_inquiry, synthesis
from . import checkpoint_store as store
from .session import load, save


def _frequency(key, default):
    value = os.environ.get("KOWIKI_STUDY_CHECKPOINT_" + key, str(default))
    require(value.isascii() and value.isdigit() and 0 < int(value) <= 10**7, "检查点间隔须为正整数")
    return int(value)


class Coordinator:
    """One ordered integration job at a time. The read scheduler never mutates a published snapshot."""
    def __init__(self, s, images, *, enabled=True):
        self.s = s
        self.book = store.Archive(s, images=images)
        self.book.verify_integrations()
        self.metas = {m["ref"]: m for m in s.manifest["files"]}
        self.records = {}
        self.queue = deque()
        self.enabled = enabled
        self.scope_ready = set()
        self.count = _frequency("FILES", 50)
        self.seconds = _frequency("SECONDS", 600)
        self.intent = self.book.root / "building.json"
        self.retry = {}
        if self.intent.is_file():
            plan = load(self.intent)
            require(plan.pop("digest", None) == sources.fingerprint(plan)
                    and plan["binding"] == self.book.binding, "待恢复的检查点已改变")
            if plan["parent"] == self.book.pin:
                self.retry = plan["files"]
                require(not self.book.files.keys() & self.retry.keys() and self.retry.keys() <= self.metas.keys(),
                        "待恢复的检查点资料范围有误")
            else:
                require(all(self.book.files.get(k) == v for k, v in plan["files"].items()),
                        "检查点版本不连续")

    def restore(self):
        """Already integrated inputs need validation, never another model turn or another render."""
        if self.s.manifest.get("pilot"):
            from . import study_inbox

            study_inbox.reconcile(self.book)
        for ref, pin in {**self.book.files, **self.retry}.items():
            self.records[ref] = store.restore_material(self.s, self.metas[ref], pin)
        return self.records

    def add(self, doc):
        if self.enabled:
            pin = store.remember(self.s, doc.meta, doc.counts, doc.notes, doc.visuals)
            if doc.meta.get("elements") or any(note.get("inventory") for note in doc.notes):
                self.scope_ready.add(doc.ref)
            self.queue.append((monotonic(), doc.ref, pin))

    def delay(self):
        if not self.enabled:
            return None
        if self.retry or self.book.training:
            return 0
        if not self.queue:
            return None
        if self.scope_ready or len(self.queue) >= self.count:
            return 0
        return max(0, self.queue[0][0] + self.seconds - monotonic())

    def take(self, *, drain=False):
        if not self.enabled:
            return None
        if self.book.training:
            return {}  # Resume an interrupted trial, with no new material.
        if self.retry:
            batch, self.retry = self.retry, {}
            return batch
        if not self.queue or (not drain and self.delay() != 0):
            return None
        batch = {}
        for _ in range(min(len(self.queue), self.count)):
            _, ref, batch_pin = self.queue.popleft()
            batch[ref] = batch_pin
        self.scope_ready.difference_update(batch)
        plan = {"parent": self.book.pin, "binding": self.book.binding, "files": batch}
        save(self.intent, {**plan, "digest": sources.fingerprint(plan)})
        return batch

    def integrate(self, batch, *, preview=True):
        """Freeze a deterministic input set first. Retrying a failed window reuses its successful calls."""
        if not batch:
            checkpoint_drafts.train(self.s, self.book, self.records)
            return
        for ref, pin in batch.items():
            if ref not in self.records:
                self.records[ref] = store.restore_material(self.s, self.metas[ref], pin)
        book = self.book
        records = [self.records[ref] for ref in self.metas if ref in batch]
        current, edges = dict(book.current), dict(book.edges)
        sections = []
        if self.s.manifest.get("collection"):
            from ...wiki.compilation import _topic_id

            view = copy(self.s)
            view.path = book.root / "integration"
            view.accepted = {}
            notes = (note for record in records for note in record["notes"])
            # Reserve output space for the required per-topic claims and provenance, even for
            # compact tabular input. This changes request boundaries only, never coverage.
            options = {"max_bytes": 24_000} if pilots.active(self.s, "reading") else {}
            for i, items in enumerate(synthesis.windows(notes, _topic_id, **options), 1):
                section = synthesis.integrate(view, f"wiki-links-{book.next_id}-{i}", items, current, edges)
                store.apply_section(current, edges, section, book.next_id)
                sections.append(section)
        ontology = book.ontology
        if self.s.manifest.get("collection", {}).get("ontologyStudy"):
            from . import ontology_impact, ontology_scope

            ontology = ontology_scope.discover(self.s, book, self.records, batch)
            if ontology:
                ontology = ontology_impact.integrate(self.s, ontology, current, edges, self.records,
                                                     book=book, sections=sections)
        drafts, pending, jobs = [], 0, {}
        if preview:
            drafts, pending, jobs = checkpoint_drafts.schedule(
                self.s, book, self.records, {**book.files, **batch}, current, edges, ontology=ontology
            )
        gaps = sum(any(row["state"] == "pending" for row in r["visuals"]) for r in records)
        uncertain = sum(any(row["state"] == "read" and row["uncertain"].strip()
                            for row in r["visuals"]) for r in records)
        book.commit("learning", batch, sections, drafts, pending + len(jobs), gaps, uncertain,
                    training=jobs, ontology=ontology)
        self.intent.unlink(missing_ok=True)
        if jobs:
            checkpoint_drafts.train(self.s, book, self.records, jobs)


def _materials(s):
    by_ref, images = defaultdict(list), defaultdict(list)
    for note in s.reading["notes"]:
        by_ref[note["ref"]].append(note)
    for row in (s.visual or {}).get("rows", ()):
        images[row["ref"]].append(row)
    for meta, counts in zip(s.manifest["files"], s.reading["files"], strict=True):
        ref = meta["ref"]
        require(ref == counts["ref"] and len(by_ref[ref]) == counts["blocks"], "整合前资料分块有误")
        if counts["blocks"]:
            yield ref, store.remember(s, meta, counts, by_ref[ref], images[ref])


def connect(s, key):
    """Flush the last partial group and check exact coverage. Never resubmit the full corpus."""
    coordinator = Coordinator(s, s.get("batch")["images"])
    book = coordinator.book
    pins = dict(_materials(s))
    require(all(pins.get(ref) == pin for ref, pin in {**book.files, **coordinator.retry}.items()),
            "检查点证据与全批通读记录不一致")
    if book.files and len(book.files) < len(pins) and s.manifest["collection"].get("ontologyStudy"):
        # Already bound by the identical material pins above. Only notes are needed for later mappings.
        for note in s.reading["notes"]:
            if note["ref"] in book.files:
                coordinator.records.setdefault(note["ref"], {"notes": []})["notes"].append(note)
    with parallel.single_lane():
        if coordinator.retry:
            coordinator.integrate(coordinator.take(), preview=False)
        missing = {r: p for r, p in pins.items() if r not in book.files}
        if missing:
            coordinator.integrate(missing, preview=False)
    warnings = []
    if (selected := s.manifest.get("elementRefs")) and not book.ontology:
        plan = s.get("route")
        require(sources.fingerprint(plan) == s.get("batch")["route"], "分流记录已改变")
        require(pilots.active(s, "reading") and plan.get("unconfirmedElements") and set(selected) <= pins.keys(),
                "请核对指定的要素清单，存在空白或无法读取的材料")
        warnings.append({"summary": plan["reason"], "links": []})
    expected = Counter((n["part"], i) for n in s.reading["notes"] for i in range(1, len(n["topics"]) + 1))
    actual = Counter(tuple(point) for item in book.entries() for part in item["sections"] for point in part["covered"])
    require(book.files == pins and expected == actual
            and {key(t) for n in s.reading["notes"] for t in n["topics"]} == book.current.keys(),
            "仍有主题未整合或重复整合")
    # The current conclusions replace older statements in the overview. The audit trail keeps both.
    sections = [{"summary": row["claim"], "current": row, "links": []} for row in book.current.values()] + [
        {"summary": "", "links": [e for e in book.edges.values() if not e.get("reviewRequired")]}
    ]
    return warnings + study_inquiry.overview(s) + sections


def finish(s, plan, child=None):
    """The full-batch trial supersedes case drafts only after the normal reconciliation checks."""
    book = store.Archive(s, images=s.get("batch")["images"])
    if not book.history:
        return  # Legacy completed Wiki. Never silently relaunch its model work.
    if child is None:
        if book.history[-1]["stage"] in ("integrated", "trial"):
            return
        # Independently verified projects remain usable when their delivery goals cannot be combined.
        usable = plan["mode"] == "ability" or bool(plan.get("sharedGoals"))
        drafts = book.drafts if usable else []
        pending = max(book.history[-1]["pendingCases"], int(not drafts and (usable or plan["needsExamples"])))
        book.commit("integrated", {}, [], drafts, pending)
        return
    _seal_final(s, child, book)


def _seal_final(s, child, book, files=None):
    progress = child.get("progress")
    if "reconcile" not in progress["done"]:
        return
    stamp = sources.fingerprint([progress, child.get("revised" if "distill" in progress["done"] else "contrasted")])
    if book.drafts and book.drafts[0]["basis"] == stamp:
        return
    context = child.manifest.get("checkpointKnowledge", [])
    if any(book.current[row["topic"]]["change"] == "conflict" for row in context):
        return
    files = files or {}
    draft = checkpoint_drafts.seal(s, child, book, "batch", stamp, list(book.files) + list(files), context)
    added = [row for row in (s.visual or {}).get("rows", ()) if row["ref"] in files]
    gaps = len({r["ref"] for r in added if r["state"] == "pending"})
    uncertain = len({r["ref"] for r in added if r["state"] == "read" and r["uncertain"].strip()})
    book.commit("trial", files, [], [draft], gaps=gaps, uncertain=uncertain)


def paired(s, *, once, allow_images):
    """Explicitly labelled projects can also be queried and tried at a reconciled version."""
    from . import pipeline, reading, streaming

    with store.writer(s):
        if not (s.path / "progress.json").exists() and store.latest(s):
            require(store.Archive(s).binding["images"] == allow_images, "请保持原检查点的图文授权范围")
        s.share_blind_attempts(s.path / store.ROOT / "blind")
        if s.manifest.get("pilot"):
            pilots.prepare(s, allow_images, incremental=not once)
        if (not pilots.active(s, "reading") and not once and not allow_images
                and len(s.manifest["files"]) > reading.INLINE_FILES
                and not (s.path / "progress.json").exists() and not s.manifest.get("batch")):
            streaming.prepare(s, {"scope": sources.fingerprint(s.manifest), "images": False})
        result = pipeline.advance(s, once=once, allow_images=allow_images)
        if "reconcile" in result["done"]:
            book = store.Archive(s, images=bool(s.visual))
            # A small explicit pair goes directly into the single inline discovery turn.
            # Its verified reading digest binds the inputs without inventing block receipts.
            files = {}
            for counts in (s.reading or {}).get("files", ()):
                ref = counts["ref"]
                if counts["blocks"] and ref not in book.files:
                    files[ref] = store._store(book.root, "materials", {
                        "reading": s.reading["digest"], "ref": ref, "counts": counts,
                    })
            _seal_final(s, s, book, files)
        return result
