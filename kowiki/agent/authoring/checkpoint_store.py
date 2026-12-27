"""Immutable deltas and a single atomic head. An in-progress build is invisible to readers."""
from __future__ import annotations

import os
import re
from contextlib import contextmanager
from copy import copy
from datetime import datetime, timezone

from ... import sources
from ...ontology import require, text
from .. import definition
from . import vision
from .session import load, save

ROOT = "checkpoints"
VERSION = "study-checkpoint/1"


def _lock(handle):
    if os.name == "nt":
        import msvcrt
        handle.seek(0)
        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def running(root):
    """An unclean exit can leave the marker behind. Only a live writer holds the lock."""
    if not (root / ".learning").is_file():
        return False
    try:
        with (root / ".learning.lock").open("rb") as handle:
            try:
                _lock(handle)
            except BlockingIOError:
                return True
            except PermissionError:
                # Windows reports a conflicting byte-range lock as EACCES.
                if os.name == "nt":
                    return True
                raise
    except FileNotFoundError:
        return False
    return False


@contextmanager
def writer(s):
    """A kernel lock survives competing writers and is released on process death."""
    marker = s.path / ".learning"
    # Keep the lock inode stable. Removing a lock file on exit lets two writers lock different files.
    with (s.path / ".learning.lock").open("a+b") as handle:
        try:
            _lock(handle)
        except OSError as exc:
            raise FileExistsError("已有学习进程正在处理本目录") from exc
        # A legacy marker has no kernel lock. Never overwrite that writer's marker.
        if marker.exists() and marker.read_bytes() != b"checkpoint-writer-v1":
            raise FileExistsError("请确认旧版学习进程是否仍在运行")
        if not marker.exists():
            from ... import _files
            with _files.writer(marker) as f:
                f.write(b"checkpoint-writer-v1")
        try:
            yield
        finally:
            marker.unlink(missing_ok=True)


def _path(root, kind, pin):
    require(text(pin) and re.fullmatch("[0-9a-f]{64}", pin), "检查点摘要无效")
    return root / kind / (pin + ".json")


def _read(root, kind, pin):
    path = _path(root, kind, pin)
    require(all(not p.is_symlink() and not getattr(p, "is_junction", lambda: False)()
                for p in (root, path.parent, path)), "检查点不可通过链接读取")
    value = load(path)
    require(sources.fingerprint(value) == pin, "检查点记录已改变")
    return value


def _store(root, kind, value):
    pin = sources.fingerprint(value)
    path = _path(root, kind, pin)
    if path.is_file():
        _read(root, kind, pin)
    else:
        save(path, value)
    return pin


def binding(s, images):
    return {"format": VERSION, "scope": sources.fingerprint(s.manifest), "images": images}


def _head(s):
    path = s.path / ROOT / "head.json"
    if path.is_file():
        item = load(path)
        require(isinstance(item, dict) and text(item.get("digest")), "检查点入口已改变")
        return item["digest"]


def _check_scope(s, item, expected):
    require(type(expected.get("images")) is bool and item["binding"] == expected, "检查点与本次资料、版本或图像授权不符")
    if s.manifest.get("collection"):
        batch = s.get("batch")
        require(expected["scope"] == batch["scope"] and expected["images"] == batch["images"],
                "检查点与批次范围不符")
    elif (s.path / "progress.json").exists():
        progress = s.get("progress")
        if progress.get("done") or progress.get("visualDigest"):
            require(bool(progress.get("visualDigest")) == expected["images"], "检查点与图像授权不符")


def public(item, pin):
    return {
        "id": item["id"], "digest": pin, "at": item["at"], "stage": item["stage"],
        "covered": item["covered"], "total": item["total"], "added": len(item["files"]),
        "topics": item["topics"], "revisions": item["revisions"], "conflicts": item["conflicts"],
        "withGaps": item["withGaps"], "uncertain": item["uncertain"],
        **({"ontology": item["ontology"]} if item.get("ontology") else {}),
        "trials": len(item["drafts"]), "pendingCases": item["pendingCases"], "training": len(item["training"]),
    }


def latest(s):
    pin = _head(s)
    if pin:
        item = _read(s.path / ROOT, "versions", pin)
        _check_scope(s, item, binding(s, item["binding"]["images"]))
        return public(item, pin)


def remember(s, meta, counts, notes, visuals):
    """Bind the full structured evidence. Human-readable pages are never a training input."""
    ref = meta["ref"]
    receipt = {n["part"]: sources.fingerprint(s.accepted.get(n["part"]) or s.get("receipts/" + n["part"]))
               for n in notes}
    return _store(s.path / ROOT, "materials", {
        "ref": ref, "source": meta["sha256"], "counts": {k: v for k, v in counts.items() if k != "cautions"},
        "notes": notes, "visuals": visuals, "receipts": receipt,
    })


def restore_material(s, meta, pin):
    record = _read(s.path / ROOT, "materials", pin)
    ref = meta["ref"]
    require(record["ref"] == ref and record["source"] == s.source.attachment(ref, meta["name"]).sha
            and record["counts"]["blocks"] == len(record["notes"]), "检查点原件或分块不符")
    for note in record["notes"]:
        tag = note["part"]
        require(re.fullmatch(r"read-file-\d+-\d+", tag) and note["role"] != "holdout"
                and all(row["source"].partition("/")[0] == ref for row in note["evidence"]),
                "检查点通读范围不符")
        accepted = s.get("receipts/" + tag)
        require(record["receipts"][tag] == sources.fingerprint(accepted), "检查点通读回执已改变")
        s.verified_turn(tag)
        s.accepted[tag] = accepted
    held = sorted(k.partition("/")[2] for k in s.manifest["hold"] if k.startswith(ref + "/"))
    for row in record["visuals"]:
        require(row["ref"] == ref and row["file"] == meta["sha256"] and row["role"] == meta["role"],
                "检查点读图范围不符")
        if row.get("calls"):
            vision.verify_calls(s.path / "vision", row, meta["role"], held)
    return record


def _verify_agent(s, bundle, pin=None):
    definition.verify(bundle, pin=pin, allow_trial=True)
    require(bundle["status"] == "trial", "检查点仅允许试做")
    if identity := s.manifest.get("agent"):
        require(bundle["id"] == identity["id"] and bundle["name"] == identity["name"], "候选与已登记 Agent 不一致")


def save_agent(s, bundle):
    _verify_agent(s, bundle)
    return _store(s.path / ROOT, "agents", bundle)


def agent(s, draft):
    bundle = _read(s.path / ROOT, "agents", draft["object"])
    _verify_agent(s, bundle, pin=draft["digest"])
    require(bundle["goal"] == draft["goal"], "候选目标不一致")
    return bundle


class Archive:
    """Walk only published ancestors. Deltas contain new material pins and changed conclusions."""
    def __init__(self, s, *, images=None, at=None):
        self.s, self.root = s, s.path / ROOT
        self.pin = self.ontology = None
        self.history, self.files, self.current, self.edges = [], {}, {}, {}
        self.drafts, self.training = [], []
        self.binding = binding(s, images)
        self.total = len(s.manifest["files"])
        self.refs = {m["ref"] for m in s.manifest["files"]}
        self.gaps = self.uncertain = 0
        chain = []
        pin = _head(s)
        while pin:
            item = _read(self.root, "versions", pin)
            if not chain and images is None:
                self.binding["images"] = item["binding"]["images"]
            _check_scope(s, item, self.binding)
            chain.append((pin, item))
            pin = item["parent"]
        for pin, item in reversed(chain):
            self._apply(pin, item)
            if at == item["id"]:
                break
        require(at is None or (self.history and self.history[-1]["id"] == at), "找不到指定的学习检查点")

    @property
    def next_id(self):
        return f"CP-{len(self.history) + 1:04d}"

    def _apply(self, pin, item):
        require(item["id"] == self.next_id and item["parent"] == self.pin
                and not self.files.keys() & item["files"].keys() and item["files"].keys() <= self.refs
                and item["covered"] == len(self.files) + len(item["files"]) and item["total"] == self.total,
                "检查点版本或覆盖范围异常")
        self.files.update(item["files"])
        for section in item["sections"]:
            apply_section(self.current, self.edges, section, item["id"])
        self.drafts, self.training = item["drafts"], item["training"]
        self.ontology = item.get("ontology")
        self.gaps, self.uncertain = item["withGaps"], item["uncertain"]
        self.pin = pin
        self.history.append(public(item, pin))

    def entries(self):
        for record in self.history:
            yield _read(self.root, "versions", record["digest"])

    def verify_integrations(self):
        if self.ontology:
            from . import ontology_draft, ontology_impact
            ontology_impact.verify(self.s, ontology_draft.read(self.root, self.ontology))
        audit = copy(self.s)
        audit.path = self.root / "integration"
        for item in self.entries():
            for i, section in enumerate(item["sections"], 1):
                tag = f"wiki-links-{item['id']}-{i}"
                for j, pin in enumerate([section["receipt"], *section.get("additional", [])]):
                    name = f"{tag}-related-{j}" if j else tag
                    require(sources.fingerprint(audit.get("receipts/" + name)) == pin, "检查点整合回执已改变")
                    audit.verified_turn(name)

    def commit(self, stage, files, sections, drafts, pending_cases=0, gaps=0, uncertain=0, *, training=(),
               ontology=None):
        current = dict(self.current)
        changes = [u for part in sections for u in part["updates"]]
        current.update((u["topic"], u) for u in changes)
        body = {
            "binding": self.binding, "id": self.next_id, "parent": self.pin, "stage": stage,
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "files": files, "covered": len(self.files) + len(files), "total": self.total,
            "withGaps": self.gaps + gaps, "uncertain": self.uncertain + uncertain,
            "sections": sections, "topics": len(current),
            "revisions": sum(u["change"] == "revise" for u in changes),
            "conflicts": sum(u["change"] == "conflict" for u in current.values()),
            "drafts": drafts, "pendingCases": pending_cases, "training": list(training),
        }
        if ontology or self.ontology:
            body["ontology"] = ontology or self.ontology
        require(_head(self.s) == self.pin, "检查点已由其他学习进程更新")
        pin = _store(self.root, "versions", body)
        self._apply(pin, body)
        save(self.root / "head.json", {"digest": pin})
        if self.s.manifest.get("pilot"):
            from . import study_inbox

            study_inbox.reconcile(self)


def apply_section(current, edges, section, version):
    for update in section["updates"]:
        key = update["topic"]
        if update["change"] in ("revise", "conflict"):
            # A previous link may have relied on the superseded conclusion.
            for edge in list(edges):
                if key in edge:
                    edges[edge] = {**edges[edge], "reviewRequired": True}
        current[key] = {**update, "version": version}
    for link in section["links"]:
        edges[link["from"], link["target"]] = link
