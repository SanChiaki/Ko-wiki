"""Bind a private Harness interview to a versioned decision, never a project grant."""

from __future__ import annotations

from ..agent.authoring import dialogue, interview
from ..agent.reading import prose
from ..ontology import require
from ..sources import fingerprint
from ..workspace.store import Conflict, now, short, uid


def topics(s):
    parents = {r["key"]: r for r in s["items"].values() if r["kind"] == "decision"}
    by_parent = {key: [] for key in parents}
    for r in s["items"].values():
        if r["kind"] == "action" and r.get("target") in parents:
            by_parent[r["target"]].append({"id": r["id"], "title": prose(r["title"]) or "相关动作"})
    return [
        {"id": r["id"], "title": prose(r["title"]) or "决策", "actions": by_parent[key]}
        for key, r in parents.items()
    ]


def index(db, t):
    d = t["dora"]
    if d.get("benchmark"):
        db.execute("INSERT OR REPLACE INTO build_assessment_threads VALUES(?,?,?)",
                   (t["id"], d["benchmark"], d["findingIndex"]))
    state = "merged" if t["merged"] else "recorded" if d.get("confirmed") else "open"
    db.execute(
        """INSERT OR REPLACE INTO build_interview_threads
        (id,agent,lab,owner,version,focus,decision,state,updated,base)
        VALUES(?,?,?,?,?,?,?,?,?,?)""",
        (t["id"], t["agent"], t["lab"], t["owner"], t["version"],
         d["focus"], d["decision"], state, now(), t["base"]),
    )


def listing(db, s, actor, version=""):
    return [
        dict(row) for row in db.execute(
            """SELECT t.id,focus,decision,state,updated,base,a.benchmark,a.finding FROM build_interview_threads t
            LEFT JOIN build_assessment_threads a ON t.id=a.id
            WHERE agent=? AND lab=? AND owner=? AND version=? ORDER BY updated DESC,t.rowid DESC LIMIT 160""",
            (s["id"], s["lab"], actor.name, version),
        )
    ]


def _waiting(s, decision):
    growth = s.get("growth") or {}
    key = next((k for k, _ in growth.get("waiting", []) if "business." + k == decision), None)
    if not key:
        return None, None
    plan = growth["followUp" if growth.get("next") == "improve" else "interview"]
    return plan, next(row for row in plan["sessions"] if row["decision"] == key)


def basis(s, focus, issue="", benchmark=""):
    """Unrelated edits may proceed. Changing this decision, its source or its plan expires the turn."""
    cards = s["items"]
    if focus not in cards:
        return None
    try:
        parent = dialogue.decision_for(cards, focus)
    except ValueError:
        return None
    key = parent["key"]
    attached = [r for r in cards.values() if key in (r.get("target"), r.get("start"))]
    g = s.get("growth") or {}
    return fingerprint([s["version"], s["contract"], s.get("resetAt"), s.get("componentHash"),
                        s.get("issues", {}).get(issue) if issue else None,
                        g.get("source"), g.get("next"), g.get("evidence", {}).get(key),
                        parent, attached, _waiting(s, key), dialogue.context(cards, focus),
                        [n for n in s.get("interviewNotes", []) if n["decision"] == key
                         and not (benchmark and n.get("benchmark") == benchmark)]])


def begin(s, t, body):
    if body.get("feedback"):
        from . import discovery
        require(not any(body.get(k) for k in ("benchmark", "issue", "investigation", "correction")),
                "请只选一条已收取的反馈")
        return discovery.discuss_feedback(s, t, body["feedback"])
    if body.get("investigation"):
        from . import discovery
        return discovery.begin(s, t, body)
    key = short(body.get("focus"), 320)
    cards = s["items"]
    parent = dialogue.decision_for(cards, key)
    topic = dialogue.context(cards, key)
    label = next(r["title"] for r in topic["targets"].values() if r["focus"])
    name = parent["key"]
    agenda, issue = {}, None
    names = {}
    if not t["version"]:
        g = s.get("growth") or {}
        plan, issue = _waiting(s, name)
        if issue:
            agenda.update({k: issue[k] for k in ("case", "impact", "focus") if k in issue})
        agenda["evidence"] = [
            {"source": str(r.get("source", ""))[:140], "excerpt": str(r.get("quote", ""))[:380]}
            for r in g.get("evidence", {}).get(name, [])[:6] if isinstance(r, dict)
        ]
        agenda["prior"] = [n["answer"][:1400] for n in s.get("interviewNotes", []) if n["decision"] == name][-3:]
        from . import materials

        names = {
            ref: s["docs"][doc]["name"] for ref, doc in materials.references(s).items()
            if doc in s.get("docs", {}) and any(ref in row["source"] for row in agenda["evidence"])
        }
        if body.get("issue"):
            item = s["issues"].get(body["issue"])
            require(item and item.get("status") != "closed", "请关联当前未解决的问题")
            agenda["problem"] = {k: str(item.get(k, ""))[:400] for k in ("label", "why", "expected")}
    linked = body.get("issue", "") if not t["version"] else ""
    t.update(
        basis=basis(s, key, linked, body.get("benchmark")), name="访谈 · " + label[:85],
        dora={
            "focus": key, "decision": name, "title": label, "topic": topic,
            "agenda": agenda, "issue": linked, "references": names,
            "planned": bool(issue), "plan": fingerprint(plan) if issue else "",
            "simulated": bool(s["lab"] or s.get("simulationOnly")),
            "finding": "", "pending": [], "confirmed": False,
        },
    )
    if body.get("benchmark"):
        from .decision_loop import select

        require(not t["version"] and not linked and not body.get("correction"),
                "评测访谈只能从当前草稿的复盘问题发起")
        rec = select(s, body["benchmark"])
        audit = rec.get("reflection", {})
        index = body.get("finding")
        require(rec["decision"] == name and key == "decision-" + name and audit.get("state") == "ready"
                and type(index) is int and 0 <= index < len(audit["findings"]), "请从关联决策选择复盘问题")
        item = audit["findings"][index]
        require(item["kind"] == "ask", "这项复盘没有需要专家判断的问题")
        # The actual first question already exists, even if no one has opened the inbox yet.
        agenda = {"assessment": True, "focus": item["title"], "case": item["why"], "impact": item["impact"],
                  "prior": [n["answer"][:1400] for n in s.get("interviewNotes", [])
                            if n["decision"] == name and n.get("case", "") in ("", rec["case"])][-3:]}
        t["dora"].update(agenda=agenda, planned=False, plan="", references={}, benchmark=rec["id"], case=rec["case"],
                         findingIndex=index, audit=audit["digest"], question=item["question"])
        t["name"] = "评测访谈 · " + item["title"][:85]
        t["messages"].append({"id": uid("turn"), "by": t["owner"], "role": "assistant", "time": rec["time"],
                              "text": item["question"], "audit": audit["digest"]})


def current(s, t):
    d = t["dora"]
    if d.get("feedback"):
        from . import discovery
        return t["basis"] == discovery.feedback_basis(s, d["feedback"])
    if d.get("investigation"):
        from . import discovery
        entry = next((r for r in s.get("investigations", []) if r["id"] == d["investigation"]), None)
        return bool(entry and discovery.current(s, entry) and entry["digest"] == d["audit"] == t["basis"])
    if d.get("benchmark"):
        from .decision_loop import current as same_revision

        report = next((r for r in s.get("decisionReports", []) if r["id"] == d["benchmark"]), None)
        if not report or not same_revision(s, report) or report.get("reflection", {}).get("digest") != d["audit"]:
            return False
    # Multiple experts can complete independent conversations against the same sealed question.
    # Any new confirmed note still invalidates a pending amendment before it can be approved.
    return t["basis"] == basis(s, d["focus"], d.get("issue"), d.get("benchmark"))


def advance(s, t, *, review=False):
    d = t["dora"]
    require(not d["confirmed"], "这次访谈已经确认，请另开一次访谈")
    if review:
        require(any(m["role"] == "user" for m in t["messages"]), "请先回答或说明实际做法")
    d.update(finding="", pending=[], reviewing=review)
    t.update(suggestions=[], summary="", problem="")
    try:
        result = dialogue.turn(s["contract"]["deliver"], d["topic"], t["messages"],
                               agenda=d["agenda"], review=review, ignored=t["dismissed"])
    except ValueError as exc:
        # The speaker's last turn is retained, but an earlier proposal is never actionable after a failure.
        t["problem"] = "访谈暂时中断，原话已保留。可重试本轮。" + str(exc)[:180]
        return
    d.update(finding=result["finding"], pending=result["pending"])
    for row in result["changes"]:
        if not any(row["body"] == prior["body"] for prior in t["dismissed"]):
            # Preserve exact preconditions privately, show only semantic wording in every review.
            t["suggestions"].append({
                **row, "id": uid("suggestion"), "displayBefore": row["before"],
                "before": s["items"][row["target"]]["body"] if row["target"] else "",
            })
    t["lastReceipt"] = result["receipt"]
    t["messages"].append({
        "id": uid("turn"), "by": t["owner"], "role": "assistant", "time": now(),
        "text": result["reply"], "receipt": result["receipt"],
    })


def confirm(s, t, body, actor):
    """Record only the reviewed note. Private transcripts stay with the speaker."""
    d = t["dora"]
    require(
        body.get("confirmed") is True and not d["confirmed"] and d["finding"] and not t["problem"]
        and any(m["role"] == "user" for m in t["messages"]),
        "请先整理并核对访谈纪要",
    )
    require(type(body.get("trialOnly", False)) is bool, "请核对本次试验范围")
    note = short(body.get("finding"), 4000)
    resolved = body.get("resolve") is True
    require(not resolved or (d["planned"] and not t["version"]), "只能答复当前草稿中的待办")
    d.update(confirmed=True, resolved=resolved, accepted=note, recorded=now())
    if t["version"]:
        return
    actor.check("developer")
    require(s["status"] == "draft", "只能向当前草稿提交纪要")
    plan, item = _waiting(s, d["decision"])
    if d["planned"] and (not item or fingerprint(plan) != d["plan"]):
        raise Conflict("该分歧已答复或本轮访谈已变化，请查看最新纪要")
    record = {
        "decision": d["decision"], "focus": d["focus"], "thread": t["id"],
        "serial": t["serial"] + 1, "by": actor.name, "time": d["recorded"],
        "answer": note, "simulated": d["simulated"], "base": t["base"],
        "field": interview.NOTE, "question": d["title"], "resolved": resolved,
        **({"trialOnly": True} if body.get("trialOnly") else {}),
    }
    if d.get("benchmark"):
        record.update(benchmark=d["benchmark"], audit=d["audit"], findingIndex=d["findingIndex"], case=d.get("case", ""),
                      question=d["question"])
    if d.get("investigation"):
        record.update(investigation=d["investigation"], audit=d["audit"], findingIndex=d["findingIndex"],
                      decisions=d["decisions"], question=d.get("question") or d["title"])
    if d.get("feedback"):
        record.update(feedback=d["feedback"], decisions=d["decisions"])
    s.setdefault("interviewNotes", []).append(record)
    if resolved:
        g = s["growth"]
        k = item["decision"]
        require(not any(a["decision"] == k and a["plan"] == d["plan"] for a in g.get("answers", [])),
                "已有本轮访谈记录")
        g.setdefault("answers", []).append({**record, "decision": k, "plan": d["plan"]})
        g["waiting"] = [r for r in g["waiting"] if r[0] != k]
    if d["simulated"]:
        s["simulationOnly"] = True
    if not d.get("investigation") and not d.get("feedback"):
        t["basis"] = basis(s, d["focus"], d.get("issue"), d.get("benchmark"))


def public(t):
    d = t["dora"]
    info = {k: v for k, v in d.items() if k not in ("plan", "issue", "topic", "agenda")}
    info.update(
        items=[{k: v for k, v in row.items() if k != "id"} for row in d["topic"]["targets"].values()],
        links=d["topic"]["links"],
        agenda={k: d["agenda"][k] for k in ("case", "impact", "focus", "problem") if k in d["agenda"]},
        evidence=[row["source"] for row in d["agenda"].get("evidence", [])],
        excerpts=[row["excerpt"] for row in d["agenda"].get("evidence", [])],
        prior=d["agenda"].get("prior", []),
        canSummarize=any(m["role"] == "user" for m in t["messages"]),
    )
    return info
