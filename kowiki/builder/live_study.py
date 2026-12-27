"""Follow an authorized Harness intake without making the workspace a learning worker.

The workspace retains its own append-only Agent history. A new ontology draft, a change
to the usable trial set or a full handoff creates a revision. Progress samples never do.
"""
from __future__ import annotations

import json
import re
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import _files
from ..agent import definition
from ..agent.authoring import checkpoint_store as checkpoints
from ..agent.authoring.candidate import candidate
from ..agent.authoring.session import Session, load
from ..ontology import require
from ..sources import fingerprint
from ..workspace.store import Conflict, Forbidden, Store, encode
from . import bridge, handoff, study_panel
from . import repository as repo


def _authorized(actor, reauthorize):
    if reauthorize() != actor:
        raise Forbidden("账号或团队授权已变更")


def _link(db, key):
    return db.execute("SELECT * FROM build_studies WHERE agent=?", (key,)).fetchone()


def enroll(study, store, actor, lab, reauthorize):
    """Only a server-selected study may bind a local directory to a team."""
    key = study.agent["id"]
    root = study.root
    require(not store.root.is_relative_to(root), "Studio 工作区须在学习目录之外")
    manifest = load(handoff._plain(root / "intake.json"))
    require(fingerprint(manifest) == study.scope, "学习登记已改变，请重新核对")
    with store.connection(write=True) as db:
        _authorized(actor, reauthorize)
        pending = db.execute("SELECT receipt FROM pending_studies WHERE agent=?", (key,)).fetchone()
        if pending:
            require(not lab and pending[0] == study.key, "该 Agent 标识已关联其他目录或团队")
            db.execute("DELETE FROM pending_studies WHERE agent=?", (key,))
        if db.execute("SELECT 1 FROM builds WHERE id=? LIMIT 1", (key,)).fetchone():
            s = repo.load(db, key, actor, lab)
            link = _link(db, key)
            require(link and s["team"] == study.team and s.get("harnessStudy") == study.key
                    and link["scope"] == study.scope and link["root"] == str(root),
                    "该 Agent 标识已绑定其他学习目录或团队")
        else:
            s = repo.new_draft({"name": study.name, "team": study.team, "mode": "grow"}, actor, lab)
            s.update(id=key, harnessStudy=study.key, learning={"total": len(manifest["files"]), "trials": []})
            repo.save(db, s, actor, "从 Harness 登记学习中的 Agent")
            db.execute("INSERT INTO build_studies VALUES(?,?,?,?,NULL,?)",
                       (key, str(root), study.scope, s["rev"], "{}"))
    return key


class _Source:
    """Small read-only checkpoint view. Never re-open thousands of source files on each poll."""
    def __init__(self, link):
        self.path = handoff._plain(Path(link["root"]))
        require(self.path.resolve() == self.path, "学习目录位置已改变")
        self.manifest = self.get("intake")
        require(fingerprint(self.manifest) == link["scope"], "学习登记已改变，请核对原目录")
        folder = handoff._plain(self.path / checkpoints.ROOT)
        handoff._plain(folder / "head.json")

    def get(self, key):
        return load(handoff._plain(self.path / (key + ".json")))

    def activity(self, cp, team):
        activity = self.get("reading-progress") if (self.path / "reading-progress.json").is_file() else {}
        docs, images = activity.get("documents", {}), activity.get("images", {})
        handoff._plain(self.path / ".learning.lock")
        state = "learning" if checkpoints.running(self.path) else "paused"
        review = {}
        if not cp and not activity and not (self.path / "batch.json").exists() and state == "paused":
            state = "registered"
        if cp.get("stage") == "integrated" and self.manifest.get("collection"):
            batch = self.get("batch")
            if batch.get("route"):
                route = self.get("route")
                require(fingerprint(route) == batch["route"], "分流记录已改变")
                if route.get("unconfirmedRoles"):
                    state = "needs_review"
                    if study_panel.shared(self, team):
                        review["reviewReason"] = route["reason"]
                elif route["mode"] != "ability":
                    state = "needs_examples"
        return {
            **review,
            "state": state, "phase": activity.get("phase"), "workers": activity.get("workers"),
            "ready": max(cp.get("covered", 0), docs.get("ready", 0)),
            "inFlight": activity.get("inFlight", {}).get("total", 0) if state == "learning" else 0,
            "images": {k: images[k] for k in ("enabled", "read", "unread", "completed", "total", "remaining") if k in images},
        }


def private_trials(db, s, actor, exclude=""):
    """Each developer can still find their own work after its checkpoint has been superseded."""
    if not s.get("harnessStudy") or not ("harnessCheckpoint" in s or "learning" in s):
        return []
    return [dict(row) for row in db.execute(
        """SELECT id, name, version, base, updated, max(serial) serial FROM build_conversations
           WHERE agent=? AND lab=? AND owner=? AND version LIKE 'checkpoint-%' AND version<>?
           GROUP BY id ORDER BY updated DESC, rowid DESC LIMIT 80""",
        (s["id"], s["lab"], actor.name, exclude),
    )]


def current(db, s, actor):
    link = _link(db, s["id"])
    return _view(s, link, _Source(link), private_trials(db, s, actor))


def _view(s, link, source, history):
    if "learning" not in s:
        return {"id": s["id"], "rev": s["rev"], "learning": None}
    cp = json.loads(link["progress"])
    return {
        **{k: s[k] for k in ("id", "name", "rev", "team")},
        "learning": {
            "total": s["learning"]["total"], "checkpoint": cp, "history": history,
            "trials": [{k: v for k, v in t.items() if k != "asset"} for t in s["learning"]["trials"]],
            **({"ontology": s["learning"]["ontology"]} if "ontology" in s["learning"] else {}),
            "enabled": bridge.enabled(s), **source.activity(cp, s["team"]), **study_panel.panel(source, s["team"]),
        },
    }


def _ontology(s, book):
    """Read one authorized immutable draft. It grants no trial, edit or publication permission."""
    from ..agent.authoring import ontology_draft

    if not book.ontology or s["learning"].get("ontology", {}).get("digest") == book.ontology["digest"]:
        return False
    draft = ontology_draft.read(book.root, book.ontology)
    project = ontology_draft.application(draft, book.s.manifest["goal"])
    ontology_draft.graph(project)
    s.update(bridge.components(s, project, []))
    rows = []
    for row in ontology_draft.decisions(draft):
        rows.append({
            **{k: row[k] for k in ("id", "group", "name", "label", "supported", "pending", "conflict", "rules",
                                     "verifySource")},
            "evidence": [{"file": m["evidence"]["file"], "location": m["evidence"]["source"].partition("/")[2],
                          "status": m["status"], "reason": m.get("conflictReason") or m["reason"]}
                         for m in row["matches"]],
            "origins": [{k: item[k] for k in ("file", "location", "groupLocation")} for item in row["sources"]],
        })
    proposed = [{k: item[k] for k in ("group", "name")} for item in draft.get("scopeReview", [])]
    s["learning"]["ontology"] = {**book.ontology, "items": rows, "proposed": proposed}
    return True


def _trials(store, s, book):
    # Cache a verified, immutable bundle. Never reconstruct a partial definition from Studio cards.
    rows = []
    for draft in book.drafts:
        spec = checkpoints.agent(book.s, draft)
        case = draft["case"]
        require(re.fullmatch(r"case-[0-9a-f]{12}|paired", case)
                and not any(t["case"] == case for t in rows)
                and set(draft["refs"]) <= book.files.keys(), "阶段试做范围无效")
        rows.append({
            **{k: draft[k] for k in ("case", "digest", "goal", "version", "questions")},
            "materials": len(draft["refs"]), "edition": spec["version"],
            "asset": store.put(s["id"] + "-trials", encode(spec).encode()),
        })
    return rows


def _complete(store, s, actor, book, tmp):
    """Check the exact current trial against the copied evidence before making it editable."""
    require(len(book.drafts) == 1 and book.drafts[0]["case"] == "batch", "全批候选无效")
    spec = checkpoints.agent(book.s, book.drafts[0])
    temp = Store(tmp)
    folder = temp.root / "study"
    handoff._records(handoff._study(book.s.path), folder)
    session = Session(folder)
    require(candidate(session, name=spec["name"], agent_id=s["id"], version=spec["version"], preview=True)
            == spec, "全批学习与已提交候选不一致，请等待对照完成")
    draft = repo.new_draft({"name": s["name"], "team": s["team"], "mode": "grow"}, actor, s["lab"])
    draft.update({k: s[k] for k in ("id", "rev", "creator", "participants", "harnessStudy")})
    draft["harnessCheckpoint"] = book.history[-1]
    handoff._attach(temp, draft, session, actor)
    files = [(folder, bridge.folder_for(store, draft))]
    if "learning" in s:
        files.append((temp.folder(s["id"]), store.folder(s["id"])))
    else:
        # A later Harness interview revises the same registered originals.
        for doc in draft["docs"].values():
            store.blob(s["id"], doc["sha"])
    return draft, files

def _commit(store, s, before, book, files, event, actor, reauthorize):
    """A head and its evidence become visible together, or neither does."""
    with ExitStack() as rollback:
        with store.connection(write=True) as db:
            _authorized(actor, reauthorize)
            current = _link(db, s["id"])
            latest = repo.load(db, s["id"], actor, s["lab"])
            if (current["head"] != before["head"] or latest["rev"] != before["rev"]
                    or checkpoints._head(book.s) != book.pin):
                return None  # A newer checkpoint, concurrent sync or first manual edit won.
            if event:
                if "learning" not in s:
                    # Serialize the handoff with the last team reply. Never transfer a private transcript.
                    s.update(study_panel.archive(book.s, s["team"]))
                repo.save(db, s, actor, event)
            for src, dest in files:
                dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                require(not dest.exists(), "该草稿的资料目录已存在")
                _files.publish_directory(src, dest)
                rollback.callback(_files.publish_directory, dest, src)
            db.execute("UPDATE build_studies SET rev=?,head=?,progress=? WHERE agent=?",
                       (s["rev"], book.pin, encode(book.history[-1]), s["id"]))
            result = _link(db, s["id"])
        rollback.pop_all()
        return result


def sync(store, key, actor, lab, reauthorize):
    """Refresh the authorized head, never accepting a browser path, team or chosen old revision."""
    repo.initialize(store)
    from . import study_entry

    study_entry.activate(store, key, actor, lab, reauthorize)
    for _ in range(3):
        with store.connection() as db:
            s = repo.load(db, key, actor, lab)
            link = _link(db, key)
            history = private_trials(db, s, actor) if "learning" in s else []
        require(link, "该 Agent 未接入 Harness 学习")
        _authorized(actor, reauthorize)
        if link["rev"] != s["rev"]:
            # Team changes own the editable draft from this point on.
            require("learning" not in s, "学习中的草稿被改动，请核对修订")
            return {"id": key, "rev": s["rev"], "learning": None, "detached": True}
        source = _Source(link)
        pin = checkpoints._head(source)
        if pin == link["head"]:
            return _view(s, link, source, history)
        book = checkpoints.Archive(source)
        require(book.pin and (not link["head"] or any(c["digest"] == link["head"] for c in book.history)),
                "学习记录回退或已分叉，保留已接收的版本")
        cp = book.history[-1]
        event, files = "", []
        with ExitStack() as stack:
            if cp["stage"] == "trial":
                tmp = stack.enter_context(TemporaryDirectory(dir=store.root))
                s, files = _complete(store, s, actor, book, tmp)
                event = "接入已对照的全批候选 · " + cp["id"]
            else:
                require("learning" in s, "全批对照后不能退回阶段试做")
                if _ontology(s, book):
                    event = "更新要素本体草稿 · " + cp["id"]
                trials = _trials(store, s, book)
                if s["learning"]["trials"] != trials:
                    s["learning"]["trials"] = trials
                    event = ("更新阶段试做" if trials else "暂停阶段试做，重新核对证据") + " · " + cp["id"]
            updated = _commit(store, s, link, book, files, event, actor, reauthorize)
            if updated:
                return _view(s, updated, source, history)
    raise Conflict("学习版本持续更新，请稍后刷新")


def resolve(store, db, body, actor, lab):
    """Read a private trial from its immutable revision. Superseded work stays readable."""
    match = re.fullmatch(r"checkpoint-(\d{1,10})-(paired|case-[0-9a-f]{12})", body["version"])
    require(match, "能力检查点标识无效")
    key = body["id"]
    s = repo.load(db, key, actor, lab, int(match[1]))
    trial = next((t for t in s.get("learning", {}).get("trials", []) if t["case"] == match[2]), None)
    require(trial, "此版本没有对应的试做候选")
    latest = repo.load(db, key, actor, lab)
    active = trial in latest.get("learning", {}).get("trials", [])
    spec = json.loads(store.blob(key + "-trials", trial["asset"]))
    definition.verify(spec, pin=trial["digest"], allow_trial=True)
    require(spec["status"] == "trial" and spec["id"] == key, "试做定义与 Agent 不一致")
    s.update(checkpoint=trial["version"], currentTrial=active, contract={"deliver": spec["goal"]})
    snapshot = {k: s[k] for k in ("id", "team", "lab", "mode", "runtime")}
    return s, body["version"], {**snapshot, "checkpointTrial": spec}


def check_inputs(db, s, inputs):
    """Like the CLI, exclude every original, including those outside this particular case."""
    link = _link(db, s["id"])
    source = _Source(link)
    require(checkpoints._head(source) == link["head"], "学习版本已有更新，请重新选择试用版本")
    definition.Files(inputs, [{"sha": f["sha256"]} for f in source.manifest["files"]])
