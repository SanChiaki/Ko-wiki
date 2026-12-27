"""Open a checked Harness study as an editable team draft, without invoking a model."""

from __future__ import annotations

import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Lock

from .. import _files
from ..agent import briefing, dsh
from ..agent.authoring import collection, corrections, induction, interview, pipeline, record_learning
from ..agent.authoring.evolution import learning as evolution_study
from ..agent.authoring.session import Session, load
from ..ontology import require
from ..registry import identifier
from ..source_catalog import hash_stream
from ..sources import fingerprint
from ..workspace import agent_host
from ..workspace.store import Forbidden, Store, now, short
from . import bridge, materials, runs, workflow
from . import repository as repo


def _plain(path):
    require(not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
            "学习记录不能通过链接指向其他文件")
    return path


def _check_tree(root):
    # Session opens source descriptors, original bytes and the pinned reading/vision reports.
    for folder in ("", "sources", "sources/blobs", "vision", "points", "candidates", "turns", "previews"):
        directory = _plain(root / folder)
        if directory.is_dir():
            for path in directory.iterdir():
                _plain(path)


def _study(root):
    require((root / "intake.json").is_file(), "请指定含 intake.json 的学习根目录。试做包不含原件与访谈记录")
    _check_tree(root)
    session = Session(root)
    if session.manifest.get("collection"):
        _check_tree(root / "ability")
        session = collection.ability(session)
    else:
        require(not session.manifest.get("batch"), "请指定包含 ability 的原学习根目录")
    require(not session.manifest.get("hold"), "含隔离位置的学习目录不可将原件转入团队草稿")
    require((session.path / "progress.json").is_file(), "请先学习到原件对照修订阶段")
    done = session.get("progress")["done"]
    require(done == list(pipeline.STAGES)[:len(done)] and "reconcile" in done,
            "请先完成原件对照修订并核对学习进度")
    return session


def _records(session, destination=None):
    """Pin just the evidence and checkpoints used by the builder. Never copy calls or a whole tree."""
    root = session.path
    progress = session.get("progress")
    paths = ["intake.json", "project.yaml", "progress.json"]
    if "distill" in progress["done"] and (progress.get("correctionDigest") or
            (root / "corrections.json").is_file() or (root / "turns/correction-cases.json").is_file()):
        for name in ("receipts", "receipts/" + corrections.TAG + ".json", "calls"):
            _plain(root / name)
        meta = session.get("receipts/" + corrections.TAG)
        require(re.fullmatch("[a-f0-9]{64}", meta["key"]), "访谈复测回执无效")
        directory = _plain(root / "calls" / f"{corrections.TAG}-{int(meta['attempt'])}-{meta['key'][:10]}")
        _plain(directory / "call.json")
        corrections.read(session)
        paths.extend(["corrections.json", "turns/correction-cases.json"])
    for version, tags in record_learning.VERSIONS.items():
        if version == "revised" and "distill" not in progress["done"]:
            continue
        name = "records-" + version + ".json"
        if version in progress.get("recordStudies", {}) or (root / name).is_file():
            _plain(root / name)
            report = record_learning.read(session, version)
            for tag in report["calls"]:
                require(tag in tags, "复算记录名无效")
                for file in ("receipts", "receipts/" + tag + ".json", "calls", "turns/" + tag + ".json"):
                    _plain(root / file)
                meta = session.get("receipts/" + tag)
                require(re.fullmatch("[a-f0-9]{64}", meta["key"]), "复算回执无效")
                folder = _plain(root / "calls" / f"{tag}-{int(meta['attempt'])}-{meta['key'][:10]}")
                _plain(folder / "call.json")
            record_learning.read(session, version, receipts=True)
            paths.append(name)
    blobs = {}
    for entry in session.manifest["files"]:
        paths.append(f"sources/{entry['ref']}.yaml")
        blobs[f"sources/blobs/{entry['sha256']}"] = entry["sha256"]
    for name in ("research", "trial-facts", "counterexamples", "families", "decision-sources", "decision-sources-revised",
                 "delivery-examples", "responses", "reading-progress", "schema", "turns/discover",
                 "turns/trial", "turns/compare", "turns/reconcile", "turns/interview", "turns/distill"):
        if (root / (name + ".json")).is_file():
            paths.append(name + ".json")
    # Validate original replies here. The private copy never contains calls, prompts or receipts.
    bindings = {}
    for stage in ("interview", "distill"):
        if f"turns/{stage}.json" in paths:
            reply = session.get("turns/" + stage)
            if reply.get("evolution"):
                path = f"evolution-bindings/{stage}.json"
                bindings[path] = evolution_study.authenticate(session, stage, reply)
                paths.append(path)
    for version in ("initial", "contrasted", "revised"):
        if version != "revised" or "distill" in progress["done"]:
            paths.extend([version + ".json", version + "-draft.json", "context-" + version + ".json",
                          "candidates/" + version + ".yaml"])
    if pin := progress.get("visualDigest"):
        require(re.fullmatch("[a-f0-9]{64}", pin), "读图记录编号无效")
        paths.append(f"vision/{pin}.report.json")
    if pin := progress.get("readingDigest"):
        require(re.fullmatch("[a-f0-9]{64}", pin), "学习记录编号无效")
        report = f"reading-{pin}.json"
        paths.append(report)
        for ref, key in load(root / report).get("pointIndex", {}).items():
            require(re.fullmatch("[a-f0-9]{64}", key), "笔记编号无效")
            note = f"points/{key}.json"
            paths.append(note)
            rows = load(root / note)
            require(fingerprint(rows) == key and all(r["source"].partition("/")[0] == ref for r in rows),
                    "分块笔记或引用已改变")
    # Registered originals are already pinned by the manifest. Hash their bytes during the
    # authenticated copy, without another full pass over a large archive at server startup.
    records = dict(blobs)
    if destination:
        paths.extend(blobs)
    for path in paths:
        source = _plain(root / path)
        require(source.is_file(), "缺少学习记录或候选，请核实原学习目录")
        with source.open("rb") as handle:
            if destination:
                target = destination / path
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with _files.writer(target, replace=True) as dest:
                    records[path] = hash_stream(handle, dest)
                    if path in blobs:
                        require(records[path] == blobs[path], "资料快照已变化")
            else:
                records[path] = hash_stream(handle)
    for path, binding in bindings.items():
        require(binding == load((destination or root) / path), "交接期间本体提案已变化")
    return records


def _attach(store, s, session, actor):
    # Preserve the supplied goal and requirements. An imported candidate never went through
    # the blank draft form and must not inherit that form's suggested audience or criteria.
    original = session.manifest.get("contract", {})
    contract = {key: short(original.get(key, ""), 4000, empty=True) for key in ("users", "boundary", "criteria")}
    contract["deliver"] = short(session.goal, 4000)
    s.update(contract=contract, contractRev=s["rev"] + 1, outputPolicy=briefing.policy(original))
    groups = session.manifest.get("groups", {})
    roles = {"input": "pastIn", "history": "pastOut", "reference": "guide"}
    for entry in session.manifest["files"]:
        ref = entry["ref"]
        group = groups.get(ref, {})
        role = roles[entry["role"]]
        use = group.get("use", "elements" if ref in session.manifest.get("elementRefs", []) else role)
        require(use == role or (role == "guide" and use in materials.GENERAL), "资料用途与学习角色不一致")
        body = {
            "op": "upload", "name": entry["name"], "use": use,
            "case": group.get("case", "历史案例" if use in materials.HISTORY else ""),
            "edition": group.get("edition", ref),
            "scope": group.get("scope", "本次学习" if use in materials.GENERAL else ""),
        }
        doc = materials.prepare(store, s, body, actor, raw=session.source.attachment(ref, body["name"]))
        require(doc["ext"] == entry["format"], "资料格式与原件不一致")
        doc["studyRef"] = ref
        if "relativePath" in entry:
            doc["relativePath"] = entry["relativePath"]
        workflow.apply(None, s, body, actor, doc)
    # Keep same-name documents as an unresolved edition conflict. The existing review
    # gates require the team to resolve it before further learning or publication.
    bridge.validate_cases(s)
    status = pipeline.describe(session, session.get("progress")["done"], verified_import=True)
    for row in status.get("interview", {}).get("sessions", []):
        recorded = interview.recorded(row, status.get("answers", []), status["interview"])
        require(not recorded or recorded == interview.fields(row), "请在原学习目录中先答完该项旧版四段访谈")
    require(status["next"] or not status.get("waiting"), "访谈记录不完整")
    version = status["version"]
    # Check the projected rules and citations against the frozen candidate on the private copy.
    induction.freeze(session, session.get(version), version)
    model = "host" if session.get("progress").get("driver") == "host" else dsh.MODEL
    status.update(source=bridge.source_key(s), by=actor.name, time=now(), model=model)
    if session.manifest.get("pilot"):
        s["harnessPilot"] = bridge.imported_pilot(s, session.manifest)
    s.update(bridge.package(s, session, status, actor))
    require(len(set(status["references"].values())) == len(s["docs"]), "部分学习资料没有对应的原件")
    agent_host._package_for(store, runs.snapshot(s))


class Study:
    """Server-selected study. The browser never selects paths, teams or permissions."""

    def __init__(self, root, team, name=None):
        require(identifier(team).startswith("team-") and len(team) > 5, "请指定已授权的 team- 团队")
        self.team = team
        self.root = _plain(Path(root)).resolve()
        intake = _plain(self.root / "intake.json")
        require(intake.is_file(), "请指定含 intake.json 的学习根目录。试做包不含原件与访谈记录")
        self.live = "agent" in load(intake)
        if self.live:
            _plain(self.root / "project.yaml")
            directory = _plain(self.root / "sources")
            _plain(directory / "blobs")
            for file in directory.glob("*.yaml"):
                _plain(file)
            session = Session(self.root)
            self.agent = session.manifest["agent"]
            self.name = short(name or self.agent["name"], 64)
            self.scope = fingerprint(session.manifest)
            self.key = fingerprint([self.team, self.scope, str(self.root)])
        else:
            require(name, "旧学习记录还需要 --name 指定 Agent 名称")
            self.name = short(name, 64)
            self.key = self._snapshot()
        self.lock = Lock()

    def _snapshot(self, destination=None):
        try:
            records = _records(_study(self.root), destination)
        except (KeyError, TypeError, AttributeError, IndexError, OSError):
            raise ValueError("无法读取完整的学习记录，请核实原件和学习目录") from None
        return fingerprint([self.team, self.name, records])

    def permitted(self, actor):
        return actor.role == "developer" and self.team in repo.teams(actor)

    def _existing(self, db, actor, lab):
        row = db.execute(
            """SELECT id FROM builds WHERE team=? AND lab=? AND rev=1
               AND json_extract(data,'$.harnessStudy')=? LIMIT 1""", (self.team, lab, self.key)
        ).fetchone()
        if row:
            return repo.load(db, row["id"], actor, lab)["id"]

    def _commit(self, store, s, actor, reauthorize, files):
        # Recheck access and uniqueness under the writer lock, even across processes.
        with ExitStack() as rollback:
            with store.connection(write=True) as db:
                if reauthorize() != actor:
                    raise Forbidden("账号或团队授权已变更")
                if key := self._existing(db, actor, s["lab"]):
                    return key
                repo.save(db, s, actor, "从 Harness 学习记录创建 Agent 草稿")
                for src, dest in files:
                    dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    require(not dest.exists(), "该草稿的资料目录已存在")
                    _files.publish_directory(src, dest)
                    rollback.callback(_files.publish_directory, dest, src)
            rollback.pop_all()
        return s["id"]

    def open(self, store, actor, lab, reauthorize):
        if not self.permitted(actor):
            raise Forbidden("需要目标团队的开发者权限")
        repo.initialize(store)
        if self.live:
            from . import live_study

            return live_study.enroll(self, store, actor, lab, reauthorize)
        with self.lock:
            with store.connection() as db:
                if reauthorize() != actor:
                    raise Forbidden("账号或团队授权已变更")
                if key := self._existing(db, actor, lab):
                    return key
            with TemporaryDirectory(dir=store.root) as tmp:
                temp = Store(tmp)
                s = repo.new_draft({"name": self.name, "team": self.team, "mode": "grow"}, actor, lab)
                s["harnessStudy"] = self.key
                folder = temp.root / "study"
                require(self._snapshot(folder) == self.key, "学习目录已改变，请核实后重新启动")
                _attach(temp, s, Session(folder), actor)
                files = [(temp.folder(s["id"]), store.folder(s["id"])), (folder, bridge.folder_for(store, s))]
                return self._commit(store, s, actor, reauthorize, files)
