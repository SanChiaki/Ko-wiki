"""Opt-in projection → private proposal → explicitly worded, pending change.

Only identifiers cross into source lookup. No sealed answers, project search,
background model call or new publishing path. The author requests each turn.
"""

from __future__ import annotations

import json

from ..agent.authoring import progressive
from ..ontology import require
from ..sources import fingerprint
from ..workspace import learning
from ..workspace.store import Forbidden, encode, short
from . import feedback, materials, repository as repo, run_history, runs, workflow

ACTIONS = {"proposalPrompt", "saveProposal", "readProposal", "dismissProposal", "submitProposal"}


def _material_revision(doc):
    # A byte-identical document can be registered under different scopes.
    return fingerprint({k: doc.get(k) for k in ("id", "sha", "edition", "case", "scope", "use")})


def _sources(store, db, s, actor, refs):
    """Resolve only the selected units. Read a document or shared view at most once per request."""
    ordered, wanted, resolved = [], {}, {}
    for ref in refs:
        require(type(ref) is dict and all(type(v) is str and 0 < len(v) <= 320 for v in ref.values()),
                "请按编号选择有权学习的依据")
        if set(ref) == {"material", "location"}:
            pointer = ("material", ref["material"]), ref["location"]
        elif set(ref) == {"feedback"}:
            pointer = ("feedback", ref["feedback"]), "message"
        else:
            require(set(ref) == {"run", "fact"}, "请指定已共享的一条可见记录")
            pointer = ("run", ref["run"]), ref["fact"]
        ordered.append(pointer)
        wanted.setdefault(pointer[0], set()).add(pointer[1])

    for source, locations in wanted.items():
        kind, key = source
        if kind == "material":
            doc = s["docs"].get(key)
            require(doc and doc["use"] in materials.SOURCES and not doc.get("unreadable"),
                    "请选择当前可学习的材料")
            event, revision = "document-" + doc["sha"], _material_revision(doc)
            values = {}
            for name, value, _ in materials._anchors(materials.read(store, s, doc), verbatim=True):
                if name in locations:
                    require(name not in values, "请指定唯一的材料位置")
                    values[name] = value
        elif kind == "feedback":
            messages = feedback.inbox(db, s, key=key)
            require(messages, "请选择仍在本团队收件箱的反馈")
            event, revision = key, fingerprint(messages[0])
            values = {"message": messages[0]["message"]}
        else:
            row, turn = run_history._read(store, db, s, actor, key, shared_only=True)
            require(not turn.get("rowStudy"), "请指定仍获共享授权的运行")
            facts = run_history.project_view(turn, shared=True)["facts"]
            event, revision = key, learning.run_basis(db, key, row)
            values = {name: encode({k: fact[k] for k in ("label", "value", "unit", "pending", "verified") if k in fact})
                      for name, fact in facts.items() if name in locations and "value" in fact}
        require(locations <= values.keys(), "请核对材料位置或可见记录")
        for name in locations:
            resolved[source, name] = {"event": event, "revision": revision, "location": name, "text": values[name]}
    return [resolved[pointer] for pointer in ordered]


def _packet(store, db, s, actor, selection):
    refs = selection.get("evidence")
    require(type(refs) is list and 0 < len(refs) <= 500, "请明确选择本批获准的依据")
    sources = _sources(store, db, s, actor, refs)
    packet = progressive.prepare(
        agent=runs.definition(s), audience=fingerprint([learning.audience(s, actor), s["rev"]]),
        scope=selection.get("scope"), goal=selection.get("goal"),
        sources=sources)
    selection["basis"] = [r["revision"] for r in sources]
    if "inquiry" in selection:
        inquiry = selection["inquiry"]
        require(type(inquiry) is dict and set(inquiry) == {"pin", "refs", "question"}, "请核对调查范围")
        packet = progressive.investigate(packet, **inquiry)
    # Retain the private mapping after deduplication and narrowing the inquiry.
    documents = {row["revision"]: ref["material"] for ref, row in zip(refs, sources) if "material" in ref}
    selection["materialByRef"] = {key: documents[row["revision"]] for key, row in packet["blocks"].items()
                                  if row["revision"] in documents}
    return packet


def _submit(store, db, s, actor, b, saved):
    result = saved["result"]
    require(b.get("confirmed") is True and result["status"] == "proposed"
            and (result.get("keep") or result.get("reading")), "请先核实有用的依据并确认可共享的措辞")
    report = b.get("reportRef")
    if report is not None:
        current = runs.verified(s)
        require(current and current.get("report") == report, "请指定同版原评测")
        runs.get_json(store, s, report)  # validate the stored blob, never copy checks into a prompt
    # The approved text is supplied separately. A model cannot set a binding,
    # rights, interview, acceptance, source, or even the kind of draft change.
    change = {"op": "change", "kind": "guidance", "title": short(b.get("title"), 180),
              "body": short(b.get("body"), 5200), "why": short(b.get("why"), 1200)}
    before = set(s["changes"])
    note = workflow.apply(db, s, change, actor, workflow.prepare(store, s, change, actor))
    key, = set(s["changes"]) - before
    s["changes"][key]["fromProposal"] = True
    closed = learning.close(db, s, actor, b["proposal"], change=key, report=report)
    repo.save(db, s, actor, note)
    return {**closed, "id": s["id"], "rev": s["rev"], "change": key}


def _pending(db, s, change):
    row = db.execute("""SELECT selection,result FROM learning_proposals
                        WHERE change_id=? AND agent=? AND state='submitted'""",
                     (change, s["id"])).fetchone()
    message = "提议原依据已变化，请退回并重新核实"
    require(row, message)
    selection, result = json.loads(row["selection"]), json.loads(row["result"])
    _current(db, s, selection)
    return selection, result


def inspect_pending(store, s, actor, change):
    """Check availability and integrity of originals outside the writer lock."""
    try:
        with store.connection() as db:
            selection, _ = _pending(db, s, change)
            for key in {r["material"] for r in selection["evidence"] if "material" in r}:
                store.attachment(s["id"], s["docs"][key])
            for key in {r["run"] for r in selection["evidence"] if "run" in r}:
                run_history._read(store, db, s, actor, key, shared_only=True)
    except OSError as exc:
        raise ValueError("无法复核提议来源，请核对后再合入") from exc


def check_pending(db, s, change):
    """Recheck current rights on merge. Never export the private proposal."""
    selection, result = _pending(db, s, change)
    return {doc for alias, doc in selection["materialByRef"].items()
            if "reading" in result or alias in result["keep"]}


def _current(db, s, selection):
    message = "提议原依据已变化，请重新核实"
    for ref, basis in zip(selection["evidence"], selection["basis"], strict=True):
        if "run" in ref:
            current = db.execute("""SELECT r.file_rev,r.shared FROM build_runs r
                                    JOIN build_conversations c ON c.id=r.thread AND c.serial=r.serial
                                    WHERE r.id=? AND c.agent=? AND c.lab=? AND c.version=''""",
                                 (ref["run"], s["id"], s["lab"])).fetchone()
            require(current and current["shared"] and learning.run_basis(db, ref["run"], current) == basis, message)
        elif "material" in ref:
            doc = s["docs"].get(ref["material"])
            require(doc and doc["use"] in materials.SOURCES and not doc.get("unreadable")
                    and _material_revision(doc) == basis, message)
        elif "feedback" in ref:
            require(any(r["id"] == ref["feedback"] and fingerprint(r) == basis
                        for r in feedback.inbox(db, s, key=ref["feedback"])), message)


def dispatch(store, b, actor, lab, reauthorize):
    op = b["op"]

    def current(db):
        s = repo.load(db, b["id"], actor, lab)
        if reauthorize() != actor:
            raise Forbidden("身份或团队授权已变化")
        if op != "dismissProposal":
            require(type(b.get("rev")) is int and s["rev"] == b["rev"], "请核对当前构建版本")
        return s

    if op == "dismissProposal":
        with store.connection(write=True) as db:
            return learning.close(db, current(db), actor, b.get("proposal"))

    # Read large files and build projections outside the workspace writer lock.
    resolving = op in ("proposalPrompt", "saveProposal")
    with store.connection() as db:
        # One WAL snapshot pins both the grant and its generation during projection.
        db.execute("BEGIN")
        s = current(db)
        if resolving:
            require(b.get("authorized") is True, "请先确认本批材料允许用于本次学习")
            selection = {k: b[k] for k in ("scope", "goal", "evidence", "inquiry") if k in b}
        else:
            saved = learning.private(db, s, actor, b.get("proposal"))
            require(saved["rev"] == s["rev"], "提议基于旧版，请重新核对")
            selection = saved["selection"]
        packet = _packet(store, db, s, actor, selection)
    batch = fingerprint(packet)
    if op == "saveProposal":
        result = progressive.reconcile(packet, b.get("reply"), pin=batch)

    # A share can change independently of s.rev between projection and release.
    with store.connection(write=True) as db:
        live = current(db)
        _current(db, live, selection)
        if op == "proposalPrompt":
            return {"packet": batch, "prompt": progressive.prompt(packet)}
        if op == "saveProposal":
            return learning.save(db, live, actor, selection, result)
        saved = learning.private(db, live, actor, b.get("proposal"))
        require(batch == saved["packet"] == saved["result"]["packet"], "学习依据已变更")
        pin = fingerprint(saved["result"])
        coverage = progressive.coverage(packet, saved["result"], pin=pin)
        if op == "readProposal":
            return {"result": saved["result"], "pin": pin, "coverage": coverage}
        require(op == "submitProposal" and pin == b.get("pin"), "请选择复核过的提议")
        return _submit(store, db, live, actor, b, saved)
