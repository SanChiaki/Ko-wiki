"""Workspace adapter for evidence-driven interviews and reviewable, versioned retests."""

from __future__ import annotations

from ..agent.provenance import tag
from ..ontology import require
from ..quality import capability, reassessment
from ..sources import fingerprint
from ..workspace.agent_host import _package_for
from ..workspace.exclusive import exclusive
from ..workspace.store import now, uid
from . import bridge, materials, runs


def current(s, record):
    proof = s.get("growth", {}).get("decisionSources", {}).get(record["decision"])
    return (record["source"] == s.get("growth", {}).get("source") == bridge.source_key(s)
            and record.get("proposal", {}).get("status") != "applied" and not record.get("withdrawn")
            and ("provenance" not in record or record["provenance"] == fingerprint(proof))
            and record["definition"] == runs.definition(s))


def select(s, key):
    record = next((v for v in s.get("decisionReports", []) if v["id"] == key), None)
    require(record and current(s, record), "该决策或资料版本已变更，请重新回放")
    return record


def authorized(s, b):
    require(b.get("authorized") is True, "请确认本次评测复盘的模型授权")
    require(bridge.enabled(s) and s.get("mode") == "grow" and s.get("learned")
            and s.get("growth", {}).get("source") == bridge.source_key(s),
            "需要当前学习版本、对应的历史材料和可用的 dsh Flash")


def _reflect(store, s, bundle, source, report, previous=None):
    if not report["cases"]:
        return {"state": "empty", "summary": "没有可回放的对照，请核对原件范围。", "findings": []}
    notes = [n for n in s.get("interviewNotes", []) if n["decision"] == report["decision"]]
    evidence = s["growth"].get("decisionSources", {})
    findings = (previous or {}).get("reflection", {}).get("findings", [])
    key = fingerprint([report, notes, evidence.get(report["decision"]), findings])
    folder = source.path / "reflections" / key
    try:
        with exclusive(("reflection", str(folder))):
            audit = reassessment.investigate(bundle, source, report, folder, evidence=evidence, notes=notes,
                                             prior_findings=findings)
    except ValueError as exc:
        # Keep both scores available if the optional investigation fails. Never invent a question.
        return {"state": "failed", "summary": "复盘中断，原评测已保留。" + str(exc)[:160], "findings": []}
    return {"state": "ready", "summary": audit["summary"], "findings": audit["findings"],
            "digest": audit["digest"], "asset": runs.put_json(store, s, audit)}


def _labels(s, *, legacy=False):
    # Pre-label reports can only use the role recorded at intake. Relabeling
    # the library today must not change the meaning of yesterday's assessment.
    return {
        ref: tag({"use": doc["use"]} if legacy else doc)
        for ref, key in materials.references(s).items()
        if (doc := s["docs"].get(key))
    }


def replay_metrics(store, s, record):
    """Early summaries kept the comparison key and case results only in the original report."""
    baseline, score = record.get("baseline"), record.get("scopeMetrics")
    if not baseline or not score:
        report = runs.get_json(store, s, record["report"])
        baseline = baseline or report.get("baseline")
        score = score or report.get("scopeMetrics") or capability.history(report["cases"])
    return baseline, score


def record(store, s, bundle, source, report, actor, *, previous=None, review=True):
    # A replay without differences can still be reviewed later, on request.
    review = _reflect(store, s, bundle, source, report, previous) if review else {}
    item = {
        "id": uid("benchmark"), "decision": report["decision"], "case": report["case"],
        "name": report["name"], "element": report["element"], "summary": report["summary"],
        "scopeMetrics": report.get("scopeMetrics"), "sourceTags": _labels(s),
        "definition": runs.definition(s), "baseline": report["baseline"], "source": bridge.source_key(s),
        "provenance": fingerprint(s["growth"].get("decisionSources", {}).get(report["decision"])),
        "report": runs.put_json(store, s, report), "time": now(), "by": actor.name, "reflection": review,
    }
    if reassessment.inconclusive(report):
        try:
            item["supplement"] = _supplement(store, s, bundle, source, report)
        except ValueError as exc:
            item["supplementError"] = "补查中断，原始试答仍保留。" + str(exc)[:160]
    return item


def reflect(store, s, b):
    authorized(s, b)
    rec = select(s, b.get("key"))
    require(rec.get("reflection", {}).get("state") in (None, "failed"), "这份报告已经复盘")
    previous = next((v for v in s["decisionReports"] if v["id"] == rec.get("previous")), None)
    report = runs.get_json(store, s, rec["report"])
    return _reflect(store, s, bridge.replayed_bundle(store, s, report["agent"]), bridge.replay_session(store, s),
                    report, previous)


def investigation(store, s, rec):
    review = rec.get("reflection", {})
    require(review.get("state") == "ready", "尚未完成复盘")
    audit = runs.get_json(store, s, review["asset"])
    require(audit["digest"] == review["digest"] == fingerprint({k: v for k, v in audit.items() if k != "digest"})
            and audit["report"] == fingerprint(runs.get_json(store, s, rec["report"])), "复盘与原评测不一致")
    return audit


def proposal_sources(store, s, rec, identity):
    """Show the references of this exact proposal even if more notes arrive later."""
    edit = rec.get("proposal", {})
    require(identity and identity == edit.get("id") and edit["status"] in ("pending", "applied"),
            "修订已变更，请重新查看评测")
    data = runs.get_json(store, s, edit["asset"])
    require(data["preview"] == edit["preview"] and data["audit"] == rec["reflection"]["digest"],
            "修订与原复盘不一致")
    used = {ref for row in data["preview"] for ref in row.get("basis", [])}
    return {key: {k: row[k] for k in ("kind", "quote", "by", "time", "simulated", "refs") if k in row}
            for key, row in data["evidence"].items() if key in used}


def _notes(s, rec):
    return [n for n in s.get("interviewNotes", []) if n.get("benchmark") == rec["id"]
            and n["decision"] == rec["decision"] and n.get("audit") == rec["reflection"]["digest"]]


def _basis(s, rec):
    return fingerprint([rec["id"], rec["definition"], rec["source"], rec["report"],
                        rec["reflection"]["digest"], _notes(s, rec),
                        s["growth"].get("decisionSources", {}).get(rec["decision"]), s.get("simulationOnly")])


def _affected(graph, key, cards):
    touched = {r["key"] for r in cards.values() if r["kind"] == "object"}
    for row in cards.values():
        if row["kind"] == "relation" and row.get("role") == "relation":
            touched.update((row["start"], row["target"]))
    marked = {key}
    while True:
        more = {k for k, d in graph["decisions"].items() if
                touched.intersection(d["inputs"] + d["outputs"]) or marked.intersection(d["depends"])}
        if more <= marked:
            return marked
        marked.update(more)


def _references(s, rec, affected):
    # A retry of the same assessment isn't another independent sample.
    result = {}
    for entry in (rec, *reversed(s["decisionReports"])):
        if entry["decision"] in affected and current(s, entry) and entry["summary"]["cases"]:
            result.setdefault((entry["decision"], entry["element"], entry["case"]), entry["id"])
    return list(result.values())


def _overlay(s, key, data):
    from copy import deepcopy

    candidate = deepcopy(s)
    candidate["items"].update(data["cards"])
    candidate["growth"].setdefault("decisionSources", {})[key] = data["proof"]
    return candidate


def proposal(store, s, b, actor):
    from ..agent.authoring import remediation

    authorized(s, b)
    rec = select(s, b.get("key"))
    audit = investigation(store, s, rec)
    notes = _notes(s, rec)
    require(not any(n["simulated"] for n in notes) or s.get("simulationOnly"),
            "模拟纪要只能在隔离的试验版本使用")
    selected = b.get("selected", [])
    old = rec.get("proposal", {})
    returned = None
    if old.get("status") == "returned":
        returned = {"reason": old["reason"], "previous": old["preview"]}
    basis = fingerprint([_basis(s, rec), selected])
    path = fingerprint([basis, returned]) if returned else basis
    source = bridge.replay_session(store, s)
    key = rec["decision"]
    report = runs.get_json(store, s, rec["report"])
    bundle = bridge.replayed_bundle(store, s, report["agent"])
    proof = s["growth"]["decisionSources"][key]
    with exclusive(("decision-amendment", str(source.path), path)):
        data = remediation.propose(source, source.path / "amendments" / path, s["items"], bundle,
                                   report, audit, proof, notes, selected=selected, returned=returned)
    if data.get("evolution"):
        return {"evolution": data["evolution"], "record": {"assessment": rec["id"], "time": now(),
                "by": actor.name, "asset": runs.put_json(store, s, data)}}
    candidate = _overlay(s, key, data)
    compiled = _package_for(store, runs.snapshot(candidate))
    require(compiled["digest"] not in bridge.replayed_agents(store, s) or data["proof"] != proof, "尚无可以合入的定义或依据变化")
    affected = _affected(bundle["graph"], key, data["cards"])
    references = _references(s, rec, affected)
    require(rec["id"] in references, "请先取得可复测的基准")
    identified = {select(s, k)["decision"] for k in references}
    return {
        "id": uid("amendment"), "basis": basis, "agent": compiled["digest"], "status": "pending", "selected": selected,
        "asset": runs.put_json(store, s, data), "by": actor.name, "time": now(),
        "feedback": returned["reason"] if returned else "",
        "simulated": bool(s.get("simulationOnly")), "references": references,
        "uncovered": [bundle["graph"]["decisions"][k]["label"] for k in sorted(affected - identified)],
        **{k: data[k] for k in ("summary", "preview", "pending", "unusedNotes")},
    }


def accept(store, s, b, actor):
    """Check every affected frozen test before the caller atomically commits the approved draft."""
    authorized(s, b)
    rec = select(s, b.get("key"))
    edit = rec.get("proposal", {})
    require(b.get("confirmed") is True and edit.get("status") == "pending" and edit["id"] == b.get("proposal")
            and edit["basis"] == fingerprint([_basis(s, rec), edit["selected"]]), "请核对最新纪要、修订和复测范围后再确认")
    data = runs.get_json(store, s, edit["asset"])
    require(data["audit"] == rec["reflection"]["digest"] and data["preview"] == edit["preview"]
            and data["agent"] in bridge.replayed_agents(store, s), "修订依据或内容已变化")
    require(not any(c["status"] == "pending" and c["item"] in data["cards"] for c in s["changes"].values()),
            "同一项已有待复核变更，请先处理冲突")
    candidate = _overlay(s, rec["decision"], data)
    updated = _package_for(store, runs.snapshot(candidate))
    require(edit["agent"] in bridge.replayed_agents(store, candidate), "修订与预览版本不同")
    affected = _affected(updated["graph"], rec["decision"], data["cards"])
    require(_references(s, rec, affected) == edit["references"], "关联评测已变化，请重新整理修订")
    source = bridge.replay_session(store, s)
    completed, comparable = [], set(bridge.replayed_agents(store, s))
    for key in edit["references"]:
        ref = select(s, key)
        before = runs.get_json(store, s, ref["report"])
        require(before["agent"] in comparable, "回放对象与修改前定义不一致")
        folder = source.path / "retests" / fingerprint([edit["basis"], updated["digest"], ref["report"]])
        with exclusive(("benchmark", str(folder))):
            after = reassessment.replay(updated, source, before, folder)
        delta = reassessment.changes(before, after)
        item = record(store, candidate, updated, source, after, actor, previous=ref)
        item.update(previous=key, amendment=edit["id"], comparison=runs.put_json(store, s, delta))
        item["regressions"] = len(delta["regressions"])
        completed.append(item)
    result = {"reports": completed, "patch": data}
    from . import correction_checks
    if correction_checks.packs(candidate):
        result["correctionChecks"] = correction_checks.measure(store, candidate, actor)
    return result


def commit(s, key, prepared, actor):
    """The repository transaction and revision check belong to the workspace."""
    from .workflow import _record

    rec = select(s, key)
    edit = rec["proposal"]
    data = prepared["patch"]
    subject = rec["decision"]
    parent = "decision-" + subject
    sources = s["growth"]["decisionSources"]
    # The parent also journals evidence-only changes. Relearning must not silently undo them.
    for ident, card in {parent: s["items"][parent], **data["cards"]}.items():
        old = s["items"].get(ident)
        change = uid("change")
        s["changes"][change] = _record(
            actor, id=change, item=ident, before=old, after=card, status="merge", interview=None, hint="", issue="",
            why=edit["summary"], review=_record(actor, why="已核对评测、依据及修改范围"),
            assessment={"report": key, "proposal": edit["id"], "simulated": edit["simulated"],
                        "decision": subject, "source": rec["source"], "prior": fingerprint(sources[subject])},
        )
        s["items"][ident] = card
    sources[subject] = data["proof"]
    from .overview import stamp

    for child in prepared["reports"]:
        child["measurement"] = {**stamp(s, child, "history"), "rev": s["rev"] + 1}
    if "correctionChecks" in prepared:
        s["correctionChecks"] = prepared["correctionChecks"]
    count = sum(child.get("regressions", 0) for child in prepared["reports"])
    if count:
        title = f"历史回放有 {count} 项原本正确的判断或约束退化，请核实基准和修改影响"
        s.setdefault("impacts", {})[parent] = {"doc": rec["name"], "message": title, "assessment": True}
    s["decisionReports"].extend(prepared["reports"])
    edit.update(status="applied", reviewedBy=actor.name, reviewedAt=now(), results=[r["id"] for r in prepared["reports"]])
    for field in ("ack", "proof", "witness", "validation"):
        s.pop(field, None)
    return "已合入草稿并按原基准复测 · " + rec["name"]


def preserve(s, prepared):
    """Reapply a coherent reviewed graph, or surface the divergence without splicing drafts."""
    from copy import deepcopy

    if not prepared.get("items"):
        return
    edits = [c for c in s["changes"].values() if c.get("assessment") and c["status"] == "merge"]
    if not edits:
        return
    originals, latest, subjects = {}, {}, {}
    for c in edits:
        meta = c["assessment"]
        if c["after"]["kind"] == "decision":
            subjects.setdefault(c["after"]["key"], meta)
        originals.setdefault(c["item"], c["before"])
        latest[c["item"]] = c["after"]
    cards, growth = prepared["items"], prepared["growth"]
    incoming = growth.get("decisionSources", {})
    previous = s["growth"].get("decisionSources", {})
    compatible = all(cards.get(k) in (originals[k], latest[k]) for k in latest)
    for key, meta in subjects.items():
        if (key not in incoming or key not in previous or meta.get("source") != growth.get("source")
                or fingerprint(incoming[key]) not in (meta.get("prior"), fingerprint(previous[key]))):
            compatible = False
    if compatible and subjects:
        cards.update(deepcopy(latest))
        for key in subjects:
            incoming[key] = deepcopy(previous[key])
        return
    # An attribute may be shared by several decisions. Never apply an isolated half of a patch.
    for key in subjects:
        target = "decision-" + key
        ident = target if target in cards else next(iter(cards))
        title = latest[target]["title"]
        message = "重新学习的定义与此前确认的评测修订不一致。未自动套用，请复核相关属性和判断。"
        s.setdefault("impacts", {})[ident] = {"doc": title, "assessment": True, "message": title + " · " + message}


def public(s):
    """Project only summary and review data. A newer run supersedes duplicate inbox entries."""
    result, seen, queue = [], set(), []
    for rec in reversed(s.get("decisionReports", [])):
        item = {k: v for k, v in rec.items() if k not in (
            "report", "comparison", "proposal", "reflection", "control", "supplement")}
        item["hasSupplement"] = bool(rec.get("supplement"))
        item["current"] = current(s, rec)
        if item["current"] and "sourceTags" not in item:
            item["sourceTags"] = _labels(s, legacy=True)
        for name in ("proposal", "reflection"):
            if name in rec:
                item[name] = {k: v for k, v in rec[name].items() if k != "asset"}
        if item["current"] and rec.get("reflection", {}).get("state") == "ready":
            notes = _notes(s, rec)
            item["confirmed"] = sorted({n["findingIndex"] for n in notes})
            if rec.get("proposal", {}).get("status") == "pending":
                edit = rec["proposal"]
                item["proposal"]["stale"] = (
                    fingerprint([_basis(s, rec), edit["selected"]]) != edit["basis"]
                )
            for index, finding in enumerate(rec["reflection"]["findings"]):
                if finding["kind"] != "ask":
                    continue
                key = (rec["decision"], rec["case"], rec["element"], finding["question"])
                if key not in seen and index not in item["confirmed"]:
                    queue.append({"benchmark": rec["id"], "index": index, "decision": rec["decision"],
                                  "subject": rec["element"] or rec["name"], "question": finding["question"]})
                seen.add(key)
        result.append(item)
    return {"decisionReports": result[::-1], "assessmentQuestions": queue}


def control(store, s, b):
    """Keep the autonomous run and a fixed-evidence comparison separately inspectable."""
    authorized(s, b)
    rec = select(s, b.get("key"))
    require(rec.get("previous") and not rec.get("control"), "请选择尚未做取证对照的复测")
    previous = next(r for r in s["decisionReports"] if r["id"] == rec["previous"])
    before = runs.get_json(store, s, previous["report"])
    active = runs.get_json(store, s, rec["report"])
    bundle = _package_for(store, runs.snapshot(s))
    require(active["agent"] in bridge.replayed_agents(store, s) and active["previous"] == fingerprint(before),
            "请核对当前候选和前次评测")
    source = bridge.replay_session(store, s)
    folder = source.path / "controls" / fingerprint([before, bundle["digest"]])
    with exclusive(("fixed", str(folder))):
        result = reassessment.replay(bundle, source, before, folder, fixed_evidence=True)
    return runs.put_json(store, s, {"run": result, "comparison": reassessment.changes(before, result)})


def supplement(store, s, b):
    """One bounded attempt to collect missing input evidence. Never prompt with the scored answer."""
    authorized(s, b)
    rec = select(s, b.get("key"))
    require(not rec.get("supplement"), "已经补查过这次试答")
    before = runs.get_json(store, s, rec["report"])
    bundle = bridge.replayed_bundle(store, s, before["agent"])
    source = bridge.replay_session(store, s)
    return _supplement(store, s, bundle, source, before)


def _supplement(store, s, bundle, source, before):
    folder = source.path / "supplements" / fingerprint(before)
    with exclusive(("supplement", str(folder))):
        result = reassessment.replay(bundle, source, before, folder, supplement=True)
    return runs.put_json(store, s, result)
