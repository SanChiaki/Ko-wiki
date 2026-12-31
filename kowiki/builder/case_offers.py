"""A finished project becomes a case only when its owner offers it and a developer then receives it.

An offer freezes the exact files the person agreed to share. It never touches the project,
a published version or the learner. The receiving draft decides what it learns from.
"""

from __future__ import annotations

import json

from ..agent import review
from ..ontology import require
from ..source_catalog import Attachment
from ..sources import fingerprint
from ..workspace.store import encode, now, short, uid

FORMAT = "ko-case-offer/1"
SCHEMA = """
CREATE TABLE IF NOT EXISTS case_offers(
  id TEXT PRIMARY KEY, agent TEXT, team TEXT, lab INTEGER, project TEXT, rev INTEGER, offered TEXT, actor TEXT,
  package TEXT, status TEXT, decided TEXT, decider TEXT, reason TEXT);
CREATE INDEX IF NOT EXISTS offers_team ON case_offers(agent,team,lab,status,offered);
CREATE INDEX IF NOT EXISTS offers_project ON case_offers(project,offered);
"""


def package(store, s):
    """List what this project would hand over. The confirmed file and its own inputs, nothing else."""
    final = s.get("finalization")
    if not final or final["basis"] != review.revision(s) or final["run"] != s["agentRun"]["id"]:
        return None
    proofs = {ref: row for row in s.get("supplements", []) for ref in row["refs"]}
    inputs = []
    for ref in s["bindingProfile"]["inputs"].values():
        doc, proof = s["docs"][ref], proofs.get(ref)
        inputs.append({"name": doc["name"], "sha": doc["sha"], "size": doc["size"], "supplement": bool(proof),
                       **({"by": proof["actor"], "time": proof["time"]} if proof else {})})
    office, elements = final.get("office"), None
    if office:
        elements = json.loads(store.blob(s["id"], office["report"]))["elements"]
    items = [i for p in s["pages"] for i in p["items"]]
    pin = s["selection"]
    data = {
        "format": FORMAT, "project": {"id": s["id"], "name": s["name"], "rev": final["rev"]},
        "scope": s["agentRun"].get("scope", ""),
        "agent": {"id": pin["agent"], "version": pin["version"], "digest": pin["agentDigest"]},
        **({"wiki": pin["wiki"]["version"]} if pin.get("wiki") else {}),
        "inputs": inputs,
        "output": {"name": office["name"] if office else s["name"] + "-定稿.pptx", "sha": final["asset"],
                   "size": len(store.blob(s["id"], final["asset"]))},
        "final": {"actor": final["actor"], "time": final["time"], "figures": final.get("figures", [])},
        # Mostly the Agent's own work. A later comparison must not read it as independent evidence.
        "written": {"by": "agent", "items": len(items),
                    "studio": sum((i.get("origin") or {}).get("type") == "manual" for i in items),
                    **({"office": elements} if elements else {})},
    }
    return {**data, "digest": fingerprint(data)}


def _latest(db, s):
    row = db.execute("SELECT * FROM case_offers WHERE project=? ORDER BY rowid DESC LIMIT 1", (s["id"],)).fetchone()
    return dict(row) if row else None


def _reason(row, data):
    if row and row["status"] == "received":
        return "这个项目已被接收为案例"
    if data is None:
        return "请先把当前稿件定稿"
    if row and row["status"] == "offered" and json.loads(row["package"])["digest"] == data["digest"]:
        return "已同意，等待开发者接收"
    return ""


def view(store, db, s):
    row, data = _latest(db, s), package(store, s)
    return {
        "disabled": _reason(row, data),
        "package": data and {k: data[k] for k in ("digest", "inputs", "output")},
        "latest": row and {**{k: row[k] for k in ("id", "status", "actor", "offered", "decided", "decider", "reason")},
                           "file": json.loads(row["package"])["output"]["name"],
                           "current": bool(data) and json.loads(row["package"])["digest"] == data["digest"]},
    }


def _close(db, key, status, actor, reason=""):
    """One decision per offer, even when two people act at the same time."""
    done = db.execute("UPDATE case_offers SET status=?,decided=?,decider=?,reason=? WHERE id=? AND status='offered'",
                      (status, now(), actor.name, reason, key)).rowcount
    require(done == 1, "这份案例已有处理结果，请刷新后查看")


def offer(store, db, s, actor, body):
    require(body.get("share") is True, "请确认同意提供本项目资料")
    row, data = _latest(db, s), package(store, s)
    reason = _reason(row, data)
    require(not reason, reason)
    require(body.get("package") == data["digest"], "要提供的资料已变化，请重新核对")
    if row and row["status"] == "offered":
        _close(db, row["id"], "withdrawn", actor, "改为提供新的定稿")
    pin = s["selection"]
    db.execute("INSERT INTO case_offers VALUES(?,?,?,?,?,?,?,?,?,'offered',NULL,NULL,NULL)",
               (uid("offer"), pin["agent"], pin["team"], s["demo"], s["id"], s["rev"] - 1, now(), actor.name, encode(data)))
    return "同意把定稿作为团队案例 · 等待开发者接收"


def withdraw(db, s, actor, body):
    row = _latest(db, s)
    require(row and row["id"] == body.get("key"), "请刷新后重试")
    _close(db, row["id"], "withdrawn", actor)
    return "撤回案例授权"


def inbox(db, draft, *, key=None):
    rows = db.execute(
        """SELECT id,project,offered,actor,package FROM case_offers
           WHERE agent=? AND team=? AND lab=? AND status='offered' AND (? IS NULL OR id=?)
           ORDER BY offered DESC LIMIT 100""", (draft["id"], draft["team"], draft["lab"], key, key))
    return [{"id": r["id"], "offered": r["offered"], "actor": r["actor"], **json.loads(r["package"])} for r in rows]


def select(db, draft, key):
    require(isinstance(key, str), "请选择案例")
    row = next(iter(inbox(db, draft, key=key)), None)
    require(row, "这份案例已有处理结果，请刷新后查看")
    return row


def file(store, db, draft, key, name):
    """The person agreed to share exactly these bytes. Read them by the frozen digest."""
    row = select(db, draft, key)
    item = row["output"] if name == "output" else next((d for d in row["inputs"] if d["sha"] == name), None)
    require(item, "找不到该文件")
    return item["name"], store.blob(row["project"]["id"], item["sha"])


def receive(store, draft, body, actor):
    """Read the agreed files outside the write transaction and check them like any other added project."""
    from . import added_cases, materials

    with store.connection() as db:
        row = select(db, draft, body.get("key"))
    project, final, pin = row["project"], row["final"], row["agent"]
    # Renaming the case must not hide that this project is already held back for acceptance.
    require(not any(materials.reserved(draft, name) for name in materials.project_names(project["name"])),
            "该项目已用作独立验收，不能再作学习案例")

    def opened(item):
        return Attachment.from_bytes(item["name"], store.blob(project["id"], item["sha"]))

    request = {
        "case": body.get("case") or project["name"][:90], "edition": f"r{project['rev']} 定稿", "scope": row["scope"],
        "authorized": True,  # The project owner agreed to exactly these files.
        "inputs": [opened(item) for item in row["inputs"]], "outputs": [opened(row["output"])],
    }
    origin = {
        "offer": row["id"], "package": row["digest"], "project": project, "agent": pin, "written": row["written"],
        "figures": final["figures"],
        "consent": {"actor": row["actor"], "time": row["offered"]},
        "label": f"来自正式项目“{project['name']}”，{row['actor']} 同意提供。成品由 Agent v{pin['version']} 写成、"
                 f"{final['actor']} 定稿，一致的部分不能当作独立证据",
    }
    return added_cases.prepare(store, draft, request, actor, origin=origin)


def take(db, draft, actor, key, prepared):
    """Close the offer and register the case together, or neither."""
    from . import added_cases

    require(select(db, draft, key)["digest"] == prepared["origin"]["package"], "这份案例已变化，请刷新后查看")
    _close(db, key, "received", actor)
    return added_cases.apply(draft, prepared, actor)


def decline(db, draft, actor, key, why):
    row = select(db, draft, key)
    _close(db, row["id"], "declined", actor, short(why, 400))
    return "不接收案例 · " + row["project"]["name"]
