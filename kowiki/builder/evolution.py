"""Draft adapter for learning proposals. A replay never changes a definition or a release gate."""

from __future__ import annotations

from copy import deepcopy

from ..agent import definition
from ..agent.authoring import evolution
from ..agent.authoring.evolution import learning
from ..ontology import require
from ..quality import ontology_replay
from ..sources import fingerprint
from ..workspace.agent_host import _package_for
from ..workspace.exclusive import exclusive
from ..workspace.store import now, short, uid
from . import bridge, change_replay, citations, decision_loop, materials, ontology_ref, runs, study

ACTIONS = ("proposeEvolution", "draftEvolution", "replayEvolution", "reviewEvolution")


def _packets(s):
    for packet in s.get("growth", {}).get("evolution", []):
        yield packet, "学习与访谈"
    for key, batch in s.get("supplements", {}).items():
        if batch["state"] == "ready":
            for packet in batch.get("evolution", []):
                yield packet, s["docs"][key]["name"]
    state = s.get("evolutionState", {})
    for packet in state.get("proposals", {}).values():
        yield packet, ("决策复盘纪要" if packet["id"] in state.get("assessments", {}) else
                       "网页对话" if packet["id"] in state.get("talks", {}) else "本体复查")


def _ready(s):
    growth = s.get("growth", {})
    return bool(s.get("mode") == "grow" and s.get("runtime") == definition.FORMAT and s.get("learned")
                and s.get("status") == "draft" and not growth.get("next")
                and growth.get("source") == bridge.source_key(s)
                and not any(c["status"] == "pending" for c in s["changes"].values()))


def _context(s):
    return {"sources": s["growth"].get("decisionSources", {}), "origins": s.get("ontologySources", {})}


def _find(s, key):
    packet = next((p for p, _ in _packets(s) if p["id"] == key), None)
    require(packet, "请选择本次学习产生的提案")
    return packet


def _basis(s):
    return fingerprint([runs.definition(s), s["name"], runs.input_guards(s), s.get("growth", {}).get("source"),
                        s.get("growth", {}).get("decisionSources", {}), s.get("ontologySources", {}),
                        [r["report"] for r in s.get("decisionReports", []) if decision_loop.current(s, r)]])


def _headlines(packet, labels, review):
    """Keep a reviewed rename legible after the draft has moved on to a different name."""
    prior = {c["id"]: c["before"]["label"] for c in review.get("preview", {}).get("changes", [])
             if c["before"]}

    def name(key):
        return prior.get(key) or labels.get(key, key)

    for edit in packet["operations"]:
        left = "、".join(map(name, edit["from"]))
        right = "、".join(v.get("label") or name(v["id"]) for v in edit["to"])
        title = left + " → " + right if left and right and left != right else left or right
        yield evolution.OPS[edit["op"]] + evolution.KINDS[edit["kind"]] + " · " + title


def public(s):
    state = s.get("evolutionState", {})
    reviews = state.get("reviews", {})
    rows, base, basis = {}, fingerprint(s.get("items", {})), _basis(s) if state.get("replays") else None
    packets = {}
    labels = {k: v["label"] for k, v in evolution.inventory(s["items"]).items()}
    for packet, source in _packets(s):
        key = packet["id"]
        packets[key] = packet
        review = reviews.get(key, {})
        replay = state.get("replays", {}).get(key)
        current = packet["base"] == base
        row = rows[key] = {"id": key, "source": source, "status": review.get("outcome", "pending" if current else "stale"),
                           "operations": list(_headlines(packet, labels if current else {}, review)),
                           "count": len(packet["evidence"])}
        if key in state.get("talks", {}):
            row["via"] = state["talks"][key]
        if replay and (review or replay["basis"] == basis):
            row["replay"] = {k: replay[k] for k in ("status", "id", "time", "by")}
    counts = {status: evolution.counts(packets[k] for k, row in rows.items() if row["status"] == status)
              for status in ("pending", "merge")}
    return {"ready": _ready(s), "proposals": list(rows.values()), "counts": counts, "scan": state.get("scan")}


def detail(store, s, key):
    packet = _find(s, key)
    state = s.get("evolutionState", {})
    review = state.get("reviews", {}).get(key)
    result = {"proposal": packet, "review": review}
    if review and "preview" in review:
        result["preview"] = review["preview"]
    else:
        result["preview"] = evolution.preview(s["items"], packet, **_context(s))
        if not review and not result["preview"].get("blocked"):
            if refused := ontology_ref.refused(store, s, candidate(s, key)):
                result["preview"] = {"blocked": refused, "shared": True}
    if record := state.get("replays", {}).get(key):
        result["replay"] = runs.get_json(store, s, record["asset"])["summary"]
        result["replayCurrent"] = bool(not review and record["basis"] == _basis(s))
    ready = not review and _ready(s) and not result["preview"].get("blocked")
    result["canReplay"] = bool(ready and bridge.enabled(s))
    result["canMerge"] = bool(ready and result.get("replayCurrent") and
                              result["replay"]["status"] in ("structural", "passed"))
    result["names"] = {k: v["label"] for k, v in evolution.inventory(s["items"]).items()}
    for change in result["preview"].get("changes", []):
        result["names"][change["id"]] = (change["before"] or change["after"])["label"]
    result["operations"] = list(_headlines(packet, result["names"], review or {}))
    return result


def candidate(s, key):
    return evolution.plan(s["items"], _find(s, key), **_context(s))["items"]


def cases(store, s, key, replay, number):
    _find(s, key)
    record = s.get("evolutionState", {}).get("replays", {}).get(key)
    require(record and replay == record["id"], "请按当前回放摘要查看案例")
    return ontology_replay.inspect_run(runs.get_json(store, s, record["asset"]), replay, number)


def _points(store, s, source):
    yield from learning.confirmed_notes(s.get("interviewNotes", []))
    yield from learning.evidence(source, s["growth"].get("answers", []))
    for key, batch in s.get("supplements", {}).items():
        if batch["state"] != "ready":
            continue
        doc = s["docs"][key]
        require(doc["use"] == "knowledge", "非学习资料不可用于本体复查")
        for row in study.passages(materials.read(store, s, doc), doc):
            yield {**row, "kind": "reference", "ref": key, "sha": doc["sha"], "location": row["where"]}


def _spoken(s, conversation, row):
    return {"kind": "interview", "ref": "", "location": "talk:" + conversation, "quote": row["quote"],
            "simulated": bool(s["lab"]), "by": row["by"]}


def draft(store, s, b, actor):
    """Seal operations agreed in a conversation. The same plan a learned proposal needs must already build."""
    via = change_replay.talk(s, b.get("via"))
    require(s.get("status") == "draft" and s.get("runtime") == definition.FORMAT
            and s["growth"].get("source") == bridge.source_key(s) and not s["growth"].get("next"),
            "请先完成本次学习，再修改本体")
    rows = citations.verify(store, s, b.get("basis"), actor)
    require(all(r["from"] != "report" for r in rows), "修改本体要引用原文或专家原话，评测结果不能作为依据")
    points = [_spoken(s, via["conversation"], r) if r["from"] == "expert" else
              {"kind": "history" if r["use"] in materials.HISTORY else "reference", "ref": r["document"],
               "sha": r["sha"], "location": r["location"], "quote": r["quote"]} for r in rows]
    packet = evolution.propose(s["items"], b.get("operations"), points)
    require(packet["id"] not in {p["id"] for p, _ in _packets(s)}, "这组修改已经提过，请查看原提案")
    evolution.plan(s["items"], packet, **_context(s))
    return {"packet": packet, "via": {**via, "by": actor.name, "time": now()}, "replaces": b.get("replaces")}


def _stage(s, packet):
    plan = evolution.plan(s["items"], packet, **_context(s))
    candidate = deepcopy(s)
    refs = materials.references(candidate)
    docs = set(s.get("evolutionDocuments", []))
    for point in packet["evidence"]:
        if point["kind"] == "interview":
            if point["location"].startswith("note:"):
                require(point in learning.confirmed_notes(s.get("interviewNotes", [])), "复盘纪要已变化")
            if point["location"].startswith("talk:"):
                talk = s.get("evolutionState", {}).get("talks", {}).get(packet["id"], {})
                require(point["location"] == "talk:" + talk.get("conversation", "") and point["by"] == talk["by"],
                        "对话依据与提案不一致")
            require(not point.get("simulated") or s.get("simulationOnly"), "模拟记录不得升格为生产依据")
            continue
        doc = s["docs"].get(refs.get(point["ref"], point["ref"]))
        require(doc and doc["use"] in materials.SOURCES and doc["sha"] == point["sha"], "提案来源已变化")
        if doc["use"] != "pastIn":
            docs.add(doc["id"])
    candidate.update(items=plan["items"], ontologySources=plan["origins"], evolutionHead=plan["digest"],
                     evolutionDocuments=sorted(docs))
    candidate["growth"]["decisionSources"] = plan["decisionSources"]
    # Old evidence belongs to its original decision. Do not copy one claim to several meanings.
    index = {}
    for key, rows in candidate["growth"].get("evidence", {}).items():
        targets = plan["migrations"].get(key, [key])
        if len(targets) == 1:
            current = index.setdefault(targets[0], [])
            current.extend(v for v in rows if v not in current)
    candidate["growth"]["evidence"] = index
    return plan, candidate


def _bundles(store, s, candidate):
    return _package_for(store, runs.snapshot(s)), _package_for(store, runs.snapshot(candidate))


def prepare(store, s, b, actor):
    op, key = b["op"], b.get("key")
    state = s.get("evolutionState", {})
    require(s.get("mode") == "grow" and s.get("learned"), "需要自主学习的候选")
    if op == "draftEvolution":
        return draft(store, s, b, actor)
    if op != "reviewEvolution":
        decision_loop.authorized(s, b)
    if op != "proposeEvolution":
        packet = _find(s, key)
        require(key not in state.get("reviews", {}), "该提案已处理")
    if op == "reviewEvolution":
        require(b.get("confirmed") is True and b.get("outcome") in ("merge", "dismiss"), "请明确确认整组复核结论")
        review = {"by": actor.name, "time": now(), "outcome": b["outcome"], "why": short(b["why"], 900)}
        if b["outcome"] == "dismiss":
            return {"review": review}
    require(_ready(s), "请先完成学习并处理待复核的定义修改")
    source = bridge.replay_session(store, s)
    root = source.path / "evolution"
    if op == "proposeEvolution":
        with exclusive((store.root, s["id"], "evolution")):
            return learning.scan(source, root / "study", s["items"], _points(store, s, source),
                                 previous=state.get("scan"))
    plan, candidate = _stage(s, packet)
    # Re-open the workspace copies too. A valid learning snapshot alone does not
    # guarantee that a reviewer can still inspect the linked original or supplement.
    for doc in s["docs"].values():
        if doc["use"] in materials.TRAIN or doc["id"] in candidate["evolutionDocuments"]:
            try:
                store.attachment(s["id"], doc)
            except OSError as exc:
                raise ValueError("无法复核本体提案的来源文件") from exc
    before, after = _bundles(store, s, candidate)
    if op == "replayEvolution":
        # An otherwise unchanged draft may have acquired a new guard since its last
        # benchmark. Only compare reports bound to this exact portable definition.
        reports, earlier = [], list(bridge.replayed(store, s))
        comparable = {bundle["digest"] for bundle in earlier}
        for record in reversed(s.get("decisionReports", [])):
            if decision_loop.current(s, record):
                report = runs.get_json(store, s, record["report"])
                if report["agent"] in comparable:
                    reports.append(report)
        with exclusive((store.root, s["id"], "evolution")):
            result = ontology_replay.run(before, after, plan, source, root / plan["digest"], reports=reports,
                                         earlier=earlier)
        summary = result["summary"]
        return {"asset": runs.put_json(store, s, result), "status": summary["status"], "id": summary["id"],
                "basis": _basis(s), "time": now(), "by": actor.name}
    replay = state.get("replays", {}).get(key)
    require(replay and replay["basis"] == _basis(s) and b.get("replay") == replay["id"], "请先按当前版本回放并核对摘要")
    result = runs.get_json(store, s, replay["asset"])
    ontology_replay.verify(result, before, after, plan, source, b["replay"])
    review.update(replay=b["replay"], before=before["digest"], after=after["digest"],
                  preview={k: plan[k] for k in ("digest", "changes", "migrations", "affected")})
    return {"review": review, "candidate": {k: candidate[k] for k in
            ("items", "growth", "ontologySources", "evolutionDocuments", "evolutionHead")}}


def apply(s, b, actor, prepared):
    """The workflow applies this inside the same revision/actor check and transaction as a normal draft."""
    op, key = b["op"], b.get("key")
    state = s.setdefault("evolutionState", {})
    if op == "proposeEvolution":
        packets = [p for p in prepared.pop("evolution") if p["id"] not in state.get("reviews", {})]
        state.setdefault("proposals", {}).update((p["id"], p) for p in packets)
        state["scan"] = {**prepared, "by": actor.name, "time": now(), "count": len(packets)}
        return f"本体复查完成，提出 {len(packets)} 组变更"
    if op == "draftEvolution":
        packet = prepared["packet"]
        if old := prepared["replaces"]:
            change_replay.supersede(s, old, prepared["via"], actor)
        state.setdefault("proposals", {})[packet["id"]] = packet
        state.setdefault("talks", {})[packet["id"]] = prepared["via"]
        return f"在对话中提出本体修改 · {len(packet['operations'])} 项，等待复核"
    if op == "replayEvolution":
        state.setdefault("replays", {})[key] = prepared
        return {"passed": "本体回放未发现退化", "structural": "无关联决策，仅完成结构验证",
                "blocked": "本体回放发现问题，未修改定义"}[prepared["status"]]
    review = prepared["review"]
    state.setdefault("reviews", {})[key] = review
    if "candidate" not in prepared:
        return "已拒绝本体提案，保留原定义"
    candidate = prepared["candidate"]
    before, after = s["items"], candidate["items"]
    for ident in sorted(before.keys() | after.keys()):
        old, new = before.get(ident), after.get(ident)
        if old == new:
            continue
        change = uid("change")
        # A tombstone is only for historical viewers. It is never a definition.
        s["changes"][change] = {"id": change, "item": ident, "by": actor.name, "time": review["time"],
            "status": "merge", "before": old, "after": new or {**old, "retired": True},
            "removed": new is None, "why": review["why"], "hint": "", "issue": "", "interview": None,
            "review": {k: review[k] for k in ("by", "time", "why")}, "evolution": key}
        s["itemChecks"].pop(ident, None)
    s.update(candidate)
    for field in ("ack", "proof", "witness", "validation"):
        s.pop(field, None)
    return "已按复验版本整组合入本体，需重新核对草稿"
