"""A run points at one saved delivery, never at the moving tip of a private chat.

The index contains no input files or messages. Sharing changes only its visibility.
Only explicit version verification can bind a run to a builder attempt.
"""

from __future__ import annotations

import json

from ..agent import review
from ..agent.artifacts import scene
from ..agent.provenance import tag
from ..ontology import require
from ..quality import layers
from ..sources import fingerprint
from ..workspace import learning, model
from ..workspace.store import Forbidden, encode, now, uid
from . import repository as repo
from . import runs


_ROW_PRIVATE = "逐行试算使用锁定的学习快照，仅供本人核查和下载，不能共享或纳入版本验证。"


def snapshot(store, row):
    thread = json.loads(store.blob(row["id"], row["asset"]))
    require(
        all(thread[k] == row[k] for k in ("id", "agent", "lab", "owner", "version", "serial", "base")),
        "对话快照不一致",
    )
    if thread.get("project"):
        thread.setdefault("fileRev", thread["project"]["rev"])
    return thread


def _insert(db, t, registration=None):
    """Questions and proposed edits keep fileRev. Accepting an edit creates a private row."""
    if t["version"] or not t.get("project"):
        return
    p = t["project"]
    # Only the original generation can inherit a historical verification, never a later edit.
    if registration and (p["agentRun"]["mode"] != "create"
                         or p["agentRun"]["id"] != registration["agentRun"]["id"]):
        registration = None
    # Repair an early index once. Preserve the run key and explicit visibility
    # choices, including withdrawals. Only a late registration pointer used the
    # import time in place of the original verification time.
    db.execute(
        """INSERT INTO build_runs(id,thread,serial,file_rev,pages,shared,attempt,created)
           SELECT ?,id,serial,?,?,?,?,updated FROM build_conversations WHERE id=? AND serial=?
           ON CONFLICT(thread,file_rev) DO UPDATE SET serial=excluded.serial, created=excluded.created,
               shared=CASE WHEN build_runs.serial>excluded.serial AND build_runs.attempt=excluded.attempt
                           THEN excluded.shared ELSE build_runs.shared END
           WHERE build_runs.created IS NULL AND excluded.serial<=build_runs.serial""",
        (uid("run"), t["fileRev"], len(p["pages"]), registration and registration["time"],
         registration and registration["id"], t["id"], t["serial"]),
    )


def index(store, db, s, t):
    if t["version"] or not t.get("project"):
        return
    # Replay only unindexed threads, earliest first. Later questions keep the file
    # revision and must never supply its timestamp or its saved observation.
    if t["serial"] > 1 and not db.execute(
        "SELECT 1 FROM build_runs WHERE thread=? AND created IS NOT NULL", (t["id"],)
    ).fetchone():
        registration = _verification(s, t["recorded"]) if t.get("recorded") else None
        # Finish this read before attempting the first write. Another visitor
        # can create the same index while a live cursor holds a WAL snapshot.
        older = db.execute(
            """SELECT * FROM build_conversations WHERE id=? AND agent=? AND lab=? AND owner=?
               AND version='' AND serial<? ORDER BY serial""",
            (t["id"], t["agent"], t["lab"], t["owner"], t["serial"]),
        ).fetchall()
        for row in older:
            _insert(db, snapshot(store, row), registration)
    _insert(db, t)


def _backfill(store, db, s, actor):
    old = db.execute(
        """SELECT c.*, EXISTS(SELECT 1 FROM build_runs r WHERE r.thread=c.id AND r.shared IS NOT NULL) AS shared
           FROM build_conversations c JOIN build_conversation_outputs o ON o.thread=c.id
           WHERE c.agent=? AND c.lab=? AND c.version=''
           AND NOT EXISTS(SELECT 1 FROM build_runs r WHERE r.thread=c.id AND r.created IS NOT NULL)
           AND c.serial=(SELECT max(serial) FROM build_conversations WHERE id=c.id)""",
        (s["id"], s["lab"]),
    ).fetchall()
    if not old:
        return
    # Old registered drafts already belong to the team. Resolve their original
    # delivery even if a colleague opens history before the author does.
    indexed = {r["attempt"] for r in db.execute(
        """SELECT r.attempt FROM build_runs r JOIN build_conversations c
           ON c.id=r.thread AND c.serial=r.serial WHERE c.agent=? AND c.lab=? AND r.attempt IS NOT NULL""",
        (s["id"], s["lab"]),
    )}
    registered = {a["id"]: a for a in s["attempts"] if a.get("originalScene") and a["id"] not in indexed}
    candidates = {(a["by"], a["scope"]) for a in registered.values()}
    for row in old:
        check_registration = not row["shared"] and row["owner"] != actor.name
        if check_registration and (row["owner"], row["name"]) not in candidates:
            continue
        t = snapshot(store, row)
        if check_registration:
            a = registered.get(t.get("recorded"))
            if not a or a["by"] != t["owner"] or a["originalScene"] != t.get("sourceScene"):
                continue
        index(store, db, s, t)


# Every detail and download uses the same access predicate as the list. The agent's
# team and the developer role are checked by repository.load before this query.
_VISIBLE = """
    SELECT c.*,r.id AS run_key,r.file_rev,r.pages,r.shared,r.attempt,r.created
    FROM build_runs r JOIN build_conversations c ON c.id=r.thread AND c.serial=r.serial
    WHERE c.agent=? AND c.lab=? AND c.version='' AND (c.owner=? OR r.shared IS NOT NULL)
"""


def _read(store, db, s, actor, key, *, shared_only=False):
    require(isinstance(key, str) and key, "请选择有效的运行记录")
    args = (s["id"], s["lab"], actor.name, key)
    query = _VISIBLE + " AND r.id=?" + (" AND r.shared IS NOT NULL" if shared_only else "")
    row = db.execute(query, args).fetchone()
    if row and row["created"] is None:
        _backfill(store, db, s, actor)
        row = db.execute(query, args).fetchone()
    if not row:
        raise Forbidden("此运行不存在或已停止共享")
    t = snapshot(store, row)
    require(t["fileRev"] == row["file_rev"] and t.get("project"), "运行与工作稿修订不一致")
    return row, t


def _summary(row, actor):
    mine = row["owner"] == actor.name
    return {
        "id": row["run_key"], "name": row["name"], "owner": row["owner"], "mine": mine,
        "base": row["base"], "revision": row["file_rev"], "time": row["created"], "pages": row["pages"],
        "shared": row["shared"], "attempt": row["attempt"],
        **({"thread": row["id"]} if mine else {}),
    }


def _verification_entry(a, actor):
    # Registered-input replays and older verifications already have a team-scoped snapshot.
    return {
        "id": a["id"], "name": a["scope"], "owner": a["by"], "mine": a["by"] == actor.name,
        "base": a["rev"], "time": a["time"], "pages": a["pages"], "shared": a["time"], "attempt": a["id"],
    }


def _verification(s, key):
    return next((a for a in s["attempts"] if a["id"] == key), None)


def _status(s, entry, current):
    entry.update(current=entry["attempt"] == (current or {}).get("id"),
                 confirmed=entry["attempt"] == (s.get("proof") or {}).get("id"))


def listing(store, db, s, actor):
    _backfill(store, db, s, actor)
    rows = db.execute(_VISIBLE + " ORDER BY c.rowid DESC", (s["id"], s["lab"], actor.name))
    entries = [_summary(row, actor) for row in rows]
    by_attempt = {r["attempt"]: r for r in entries if r["attempt"]}
    current = runs.trial_now(s)
    for a in reversed(s["attempts"]):
        entry = by_attempt.get(a["id"])
        if not entry:
            entry = _verification_entry(a, actor)
            entries.append(entry)
        _status(s, entry, current)
    return {"rev": s["rev"], "entries": sorted(entries, key=lambda e: e["time"], reverse=True)}


def _actions(row, t, s, enabled, stale):
    result = {
        "id": row["run_key"], "shared": row["shared"], "attempt": row["attempt"],
        "canShare": not row["shared"], "canWithdraw": bool(row["shared"] and not row["attempt"]),
    }
    if t.get("rowStudy"):
        return {**result, "canShare": False, "reason": _ROW_PRIVATE}
    if row["attempt"]:
        return result
    blocker = (
        "请用当前的可运行草稿重新试做。" if stale or not enabled
        else "此稿已有更新，请查看最新工作稿。" if row["file_rev"] != t["fileRev"]
        else runs.trial_blocker(s, t)
    )
    if blocker:
        result["reason"] = blocker
    elif row["shared"]:
        result["offer"] = {
            "case": t["sourceCase"], "request": t["request"]["request"],
            "thread": t["id"], "serial": t["serial"],
        }
    return result


def actions(store, db, s, t, enabled, stale):
    # Legacy conversations get a stable run key on their first visit.
    query = "SELECT id AS run_key,* FROM build_runs WHERE thread=? AND file_rev=?"
    args = (t["id"], t["fileRev"])
    row = db.execute(query, args).fetchone()
    if not row or row["created"] is None:
        index(store, db, s, t)
        row = db.execute(query, args).fetchone()
    return _actions(row, t, s, enabled, stale)


def verify_shared(db, t, key, attempt=None):
    """Check again inside the transaction committing the attempt, in case of withdrawal."""
    require(t.get("project") and isinstance(key, str), "请先将这次运行共享给开发团队")
    row = db.execute(
        """SELECT id FROM build_runs WHERE id=? AND thread=? AND file_rev=?
           AND shared IS NOT NULL AND attempt IS NULL""", (key, t["id"], t["fileRev"])
    ).fetchone()
    require(row, "请先将这次运行共享给开发团队，并确认尚未纳入验证")
    if attempt:
        db.execute("UPDATE build_runs SET attempt=? WHERE id=?", (attempt, key))


def change(store, body, actor, lab, reauthorize):
    require(body.get("confirmed") is True, "请先确认此次共享范围")
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("当前授权已变更，请重新登录")
        s = repo.load(db, body["id"], actor, lab)
        row, t = _read(store, db, s, actor, body["key"])
        if actor.name != t["owner"]:
            raise Forbidden("只有发起人可以变更运行的共享范围")
        require(not row["attempt"], "已纳入版本验证，团队需保留复核依据")
        share = body["op"] == "shareRun"
        if share and t.get("rowStudy"):
            raise Forbidden(_ROW_PRIVATE)
        require(share != bool(row["shared"]), "共享状态已变化，请刷新后重试")
        db.execute("UPDATE build_runs SET shared=? WHERE id=?", (now() if share else None, row["run_key"]))
        if not share:
            learning.withdrawn(db, row["run_key"])
        return {"id": s["id"], "rev": s["rev"], "message": "已共享这版成品和血缘" if share else "已停止共享"}


def _observation(run, linked):
    """Share the recorded operation labels, never model messages, prompts or raw tool errors."""
    steps = []
    for step in run["steps"]:
        entry = {k: step[k] for k in ("step", "tool", "label", "ok")}
        entry["records"] = [k for k in step.get("records", []) if k in linked]
        if receipt := step.get("receipt"):
            entry["receipt"] = {k: receipt[k] for k in ("driver", "model", "seconds") if k in receipt}
        steps.append(entry)
    return {k: run[k] for k in ("id", "mode", "agent", "incomplete")} | {"steps": steps}


def _shared_fact(fact):
    """A citation identifies the source. Raw query samples and duplicate input values stay private."""
    fields = ("label", "scope", "value", "unit", "parents", "object", "verified", "pending", "kind", "logic", "formula")
    citation = ("ref", "name", "file", "sha", "location", "sheet", "cell", "address", "resultSha")
    row = {k: fact[k] for k in fields if k in fact}
    row["evidence"] = [{k: ev[k] for k in citation if k in ev} for ev in fact.get("evidence", [])]
    if judgment := fact.get("judgment"):
        fields = ("decision", "title", "status", "premises", "effect", "functions")
        row["judgment"] = {k: judgment[k] for k in fields if k in judgment}
    return row


def project_view(t, *, shared=False):
    p = t["project"]
    view = model.resolve(p)
    refs = list(p["bindingProfile"]["inputs"].values())
    linked = {key for tr in view["trace"].values() for key in tr["path"]}
    if shared:
        # Unused inputs and unused facts can contain unrelated private information.
        view["facts"] = {k: _shared_fact(f) for k, f in view["facts"].items() if k in linked}
        used = {ev.get("ref") for f in view["facts"].values() for ev in f.get("evidence", [])}
        refs = [ref for ref in refs if ref in used]
    mentioned = {fn for f in view["facts"].values() for fn in (f.get("judgment") or {}).get("functions", [])}
    labels = {k: fn.get("label", k) for k, fn in model.ontology(p)["functions"].items() if k in mentioned}
    report = review.summary(p["agentReview"])
    if shared:
        report = {k: report[k] for k in ("status", "counts", "formats", "linked", "elements", "pages", "issues")}
        report["issues"] = [i for i in report["issues"] if i.get("token") in view["trace"]]
    view.update(
        editReasons=scene.edit_reasons(view),
        scopePending=bool(p["agentRun"].get("wikiReview")),
        revision=t["fileRev"], review=report,
        run=_observation(p["agentRun"], linked) if shared else p["agentRun"],
        sourceTags={ref: tag(p["docs"][ref]) for ref in refs},
        files=[p["docs"][ref]["name"] for ref in refs],
        functionLabels=labels,
    )
    return view


def detail(store, db, s, body, actor, enabled):
    if a := _verification(s, body["key"]):
        _backfill(store, db, s, actor)
        row = db.execute(_VISIBLE + " AND r.attempt=?", (s["id"], s["lab"], actor.name, a["id"])).fetchone()
        entry = _summary(row, actor) if row else _verification_entry(a, actor)
        _status(s, entry, runs.trial_now(s))
        view = runs.get_json(store, s, a["rendered"])
        view["editReasons"] = scene.edit_reasons(view)
        view["functionLabels"] = a.get("functionLabels", {})
        if a.get("agentReview"):
            view.update(run=a["agentRun"], review=review.summary(a["agentReview"]),
                        layerReview=layers.trial(a, view))
        return {"rev": s["rev"], "entry": entry, "project": view}
    row, t = _read(store, db, s, actor, body["key"])
    entry = _summary(row, actor)
    if entry["attempt"]:
        _status(s, entry, runs.trial_now(s))
    if entry["mine"]:
        latest = db.execute("SELECT * FROM build_conversations WHERE id=? ORDER BY serial DESC LIMIT 1",
                            (t["id"],)).fetchone()
        live = snapshot(store, latest) if latest["serial"] != t["serial"] else t
        stale = not enabled or live["basis"] != fingerprint(runs.snapshot(s))
        entry["actions"] = _actions(row, live, s, enabled, stale)
    view = project_view(t, shared=not entry["mine"])
    if entry["mine"]:
        # Shared snapshots exclude the commission, unused records and raw selection evidence.
        view["layerReview"] = layers.project(t["project"], facts=view["facts"])
    return {"rev": s["rev"], "entry": entry, "project": view}


def lineage(t, *, shared=False):
    """Keep downloaded evidence scoped to exactly the same delivery as the inspector."""
    shared = shared or bool(t["version"])
    view = project_view(t, shared=shared)
    p = t["project"]
    data = model.lineage(p, view)
    if shared:
        # No input registry, project settings, or unrelated input names in a shared export.
        data = {k: data[k] for k in ("format", "revision", "scope", "facts", "elements", "ontologyDigest")}
        data["selection"] = view["run"]["agent"]
    data["revision"] = t["fileRev"]
    return encode(data).encode()


def download(store, db, s, body, actor):
    if a := _verification(s, body["key"]):
        if body["what"] == "runLineage":
            return f"{a['id']}-血缘.json", store.blob(s["id"], a["lineage"])
        fmt = body.get("variant")
        require(fmt in ("pptx", "docx", "xlsx"), "请选择交付文件格式")
        asset = runs.trial_file(a, fmt)
        return f"{a['id']}.{fmt}", store.blob(s["id"], asset)
    row, t = _read(store, db, s, actor, body["key"])
    key = row["run_key"]
    if body["what"] == "runLineage":
        return f"{key}-血缘.json", lineage(t, shared=t["owner"] != actor.name)
    fmt = body.get("variant")
    p = t["project"]
    require(fmt in p["deliveryPlan"]["formats"], "此稿未生成指定文件")
    require(review.revision(p) == p["agentReview"]["basis"], "工作稿与检查记录不一致")
    return f"{key}.{fmt}", store.blob(p["id"], p["agentReview"]["artifacts"][fmt]["sha256"])
