"""Project reports cross the team boundary only as a user-confirmed description.

Never copy the project, source value, account name, generated text or assessment answers.
An inbox entry cannot modify a published definition or bypass the draft review process.
"""

from __future__ import annotations

from ..ontology import require
from ..workspace import model
from ..workspace.store import now, short, uid

SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_feedback(
  id TEXT PRIMARY KEY, agent TEXT, team TEXT, lab INTEGER, version TEXT, project TEXT, rev INTEGER,
  submitted TEXT, message TEXT, decision TEXT, page INTEGER, category TEXT, issue TEXT, closed TEXT);
CREATE INDEX IF NOT EXISTS feedback_team ON agent_feedback(agent,team,lab,submitted);
CREATE INDEX IF NOT EXISTS feedback_project ON agent_feedback(project,submitted);
"""


def submit(db, project, b):
    from .runs import CAUSES

    pin = project["selection"]
    trial = project["demo"] and pin.get("trialRev") and project.get("trialDefinition")
    require(project.get("agentRun") and (pin.get("releaseHash") or trial), "找不到反馈所需的版本")
    require(
        b.get("share") is True and b["cause"] in CAUSES, "请确认反馈范围并选择问题类别"
    )
    view = model.resolve(project)
    token = b.get("token")
    trace = view["trace"].get(token) if token else None
    require(not token or trace, "该要素已变化，请重新选择")
    decisions = list(
        dict.fromkeys(
            view["facts"][k].get("object")
            for k in (trace or {}).get("path", [])
            if view["facts"][k].get("kind") == "decision"
        )
    )
    why = short(b.get("why"), 900)
    db.execute(
        "INSERT INTO agent_feedback VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
        (
            uid("feedback"),
            pin["agent"],
            pin["team"],
            project["demo"],
            f"{pin['version']} · 试做 r{pin['trialRev']}" if trial else pin["version"],
            project["id"],
            project["rev"] - 1,
            now(),
            why,
            decisions[0] if decisions else None,
            (trace or {}).get("page"),
            b["cause"],
        ),
    )
    return "提交问题给 Agent 开发团队"


def inbox(db, s):
    return [
        dict(r)
        for r in db.execute(
            """
       SELECT id,version,submitted,message,decision,page,category FROM agent_feedback
        WHERE agent=? AND team=? AND lab=? AND issue IS NULL ORDER BY submitted DESC LIMIT 100
       """,
            (s["id"], s["team"], s["lab"]),
        )
    ]


def history(db, p):
    return [
        dict(r)
        for r in db.execute(
            """
       SELECT id,version,submitted,message,decision,page,category,rev,
            CASE WHEN closed IS NOT NULL THEN 'closed'
                 WHEN issue IS NOT NULL THEN 'working' ELSE 'submitted' END status
           FROM agent_feedback WHERE project=? AND agent=? AND team=? AND lab=? AND rev<=?
           ORDER BY submitted DESC LIMIT 50
       """,
            (
                p["id"],
                p["selection"]["agent"],
                p["selection"]["team"],
                p["demo"],
                p["rev"],
            ),
        )
    ]


def take(db, s, actor, key):
    from .runs import definition

    row = next((r for r in inbox(db, s) if r["id"] == key), None)
    require(row and s["status"] == "draft", "反馈已被领取或未创建新版草稿")
    ident = uid("issue")
    desc = "v" + row["version"] + " 使用反馈"
    if row["page"]:
        desc += " · 第 " + str(row["page"]) + " 页"
    s["issues"][ident] = {
        "id": ident,
        "origin": "project",
        "status": "open",
        "feedback": key,
        "label": desc,
        "by": actor.name,
        "time": now(),
        "why": row["message"],
        "cause": row["category"],
        "decision": row["decision"],
        "definition": definition(s),
    }
    s.pop("proof", None)
    db.execute(
        "UPDATE agent_feedback SET issue=? WHERE id=? AND issue IS NULL", (ident, key)
    )
    return "纳入试做与纠错 · " + desc
