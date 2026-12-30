"""Bind paired regressions to the effective draft. Keep their labels out of runtime snapshots."""
from __future__ import annotations

from copy import copy, deepcopy

from ..agent import projection
from ..agent.authoring import corrections, pipeline
from ..ontology import require
from ..quality import corrections as paired
from ..registry import identifier
from ..sources import fingerprint, same
from ..workspace.store import now, short
from . import bridge, definitions, runs


ROUNDS = {"corrections": "contrasted", "followUpCorrections": "revised"}


def originals(s):
    growth = s.get("growth", {})
    return {**{k: growth[k] for k in ROUNDS if k in growth},
            **{k: x["contract"] for k, x in s.get("additionalChecks", {}).items() if "contract" in x}}


def packs(s):
    result = originals(s)
    for key, pack in result.items():
        review = s.get("caseReviews", {}).get(key)
        if review and review["source"] == fingerprint(pack):
            result[key] = {**pack, "rules": review["rules"]}
    return result


def queued(s):
    return [key for key, x in s.get("additionalChecks", {}).items() if "contract" not in x]


def active(s):
    return bool(originals(s) or queued(s))


def _basis(s):
    return fingerprint([runs.definition(s), packs(s)])


def current(s):
    report = s.get("correctionChecks")
    return report if report and not queued(s) and report["basis"] == _basis(s) else None


def trial_only(s):
    return any(a.get("trialOnly") for a in s.get("growth", {}).get("answers", [])) or any(
        a.get("trialOnly") for a in s.get("interviewNotes", [])
    )


def blockers(s):
    waiting = queued(s)
    if waiting:
        return [f"有 {len(waiting)} 条已合入的访谈纪要待生成对照用例并复测"]
    if not packs(s):
        return []
    checked = current(s)
    if not checked:
        return ["请用当前定义复测访谈前后的判断"]
    errors = []
    for report in checked["rounds"].values():
        summary = report["summary"]
        for key, message in (("pending", "项访谈缺少可执行用例"), ("invalid", "项回放输出无效"),
                             ("regressed", "项原本正确的判断发生退化"), ("missed", "项修订后仍不符合预期")):
            if summary[key]:
                errors.append(f'{summary[key]} {message}')
    if not errors and not checked.get("passed"):
        errors.append("访谈回放没有形成完整结论，请重新核实")
    if not errors and not checked.get("review"):
        errors.append("请逐项核实访谈原话、适用范围、用例预期和前后结果")
    return errors


def _graph(store, s):
    snapshot = runs.snapshot(s)
    return projection.portable_graph(definitions.assemble(store, snapshot, s["id"], s["name"]))


def _baseline(store, s, key, previous):
    prior = s.get("correctionChecks", {}).get("rounds", {}).get(key)
    if prior:
        graph = runs.get_json(store, s, prior["source"])
        require(fingerprint(graph) == prior["before"], "访谈前的定义记录已经改变")
        return graph
    if key in s.get("additionalChecks", {}):
        return runs.get_json(store, s, s["additionalChecks"][key]["source"])
    if previous and key not in packs(previous):
        return _graph(store, previous)
    # A Harness import has no server-side history. The importer verified and
    # copied its pre-distill checkpoint without access to raw model calls.
    session = bridge._session(store, s)
    return projection.portable_graph(pipeline.projection(session, ROUNDS[key]))


def interview_merge(store, s, thread, body, actor):
    """Prepare outside the writer lock. Never send private chat or an unapproved suggestion."""
    from . import harness_changes

    dora = thread.get("dora") or {}
    # Planned answers are covered at distill. A newly created decision has
    # no typed before state for paired exercises.
    if (not dora.get("confirmed") or dora.get("resolved") or not s.get("growth")
            or not dora.get("decision", "").startswith("business.")):
        return None
    actor.check("developer")
    require(s["status"] == "draft" and not thread["version"], "只能验证当前可编辑草稿")
    baseline = _graph(store, s)
    if dora["decision"] not in baseline["decisions"]:
        return None
    note = next((v for v in s.get("interviewNotes", []) if v["thread"] == thread["id"]), None)
    require(note and note["answer"] == dora["accepted"], "请先确认要合入的访谈纪要")
    key = fingerprint([thread["id"], thread["serial"], note["answer"]])
    draft = deepcopy(s)
    harness_changes.merge(store, draft, deepcopy(thread), body, actor)
    # Only the approved note, never the rest of the private transcript.
    record = {k: note[k] for k in ("answer", "simulated", "field", "by", "trialOnly") if k in note}
    record["decision"] = dora["decision"].removeprefix("business.")
    draft.setdefault("additionalChecks", {})[key] = {"record": record, "source": runs.put_json(store, s, baseline)}
    if body.get("verifyCorrections") is True and not draft["growth"].get("next"):
        return retest(store, draft, actor)
    return {"additionalChecks": draft["additionalChecks"]}


def retest(store, s, actor):
    from ..workspace.exclusive import exclusive

    require(bridge.enabled(s), "请为当前团队启用 dsh Flash")
    require(active(s) and not s["growth"].get("next"), "请先完成访谈修订")
    draft = deepcopy(s)
    with exclusive((store.root, s["id"])):
        for key in queued(draft):
            item = draft["additionalChecks"][key]
            session = copy(bridge.replay_session(store, s))
            session.path = session.path / "additional-checks" / identifier(key)
            original = _baseline(store, draft, key, None)
            plan = {"sessions": [{"decision": item["record"]["decision"]}]}
            item["contract"] = corrections.from_graph(session, original, [item["record"]], plan)
    return {"additionalChecks": draft.get("additionalChecks", {}), "correctionChecks": measure(store, draft, actor)}


def measure(store, s, actor, *, previous=None):
    require(bridge.enabled(s), "请为当前团队启用 dsh Flash")
    require(packs(s) and not s["growth"].get("next"), "当前没有完成修订的访谈用例")
    after = _graph(store, s)
    folder = store.root / "behavior" / identifier(s["id"]) / "corrections"
    rounds = {}
    for key, pack in packs(s).items():
        before = _baseline(store, s, key, previous)
        report = paired.compare(before, after, pack, folder)
        report["source"] = runs.put_json(store, s, before)
        rounds[key] = report
    basis = _basis(s)
    return {"id": fingerprint([basis, rounds]), "basis": basis, "time": now(), "by": actor.name,
            "rounds": rounds, "passed": all(r["summary"]["passed"] for r in rounds.values())}


def on_growth(store, previous, result, actor):
    if result["growth"]["next"] or not packs(result):
        return result
    from . import decision_loop, harness_changes

    draft, incoming = deepcopy(previous), deepcopy(result)
    decision_loop.preserve(draft, incoming)
    harness_changes.preserve(draft, incoming, actor)
    draft.update(incoming)
    result["correctionChecks"] = measure(store, draft, actor, previous=previous)
    return result


def verify(s, b, actor):
    checked = current(s)
    require(checked and checked["id"] == b.get("report") and not checked.get("review"), "请重新核对当前复测记录")
    require(checked["passed"] and b.get("confirmed") is True, "全部复测通过并逐项核实后才能确认")
    checked["review"] = {"why": short(b.get("why"), 800), "by": actor.name, "time": now()}


def amend(store, s, b, actor):
    """Correct a proposed oracle without editing history or dropping a hard input."""
    key, checked = b.get("round"), current(s)
    require(checked and checked["id"] == b.get("report") and key in packs(s), "请重新核对当前复测记录")
    require(b.get("confirmed") is True, "请确认更正的依据")
    rules, original = b.get("rules"), packs(s)[key]["rules"]
    require(type(rules) is list and len(original) == len(rules) and not same(rules, original),
            "不得增加、删除或重复提交访谈判断")
    graph = _baseline(store, s, key, None)
    corrections.check_rules(rules, {r["decision"] for r in original}, graph)
    pack = originals(s)[key]
    replies = ([s["additionalChecks"][key]["record"]] if key not in ROUNDS else
               [r for r in s["growth"]["answers"] if r["plan"] == pack["plan"]])
    corrections.check_basis(rules, replies)
    for old, new in zip(original, rules, strict=True):
        require(old["decision"] == new["decision"], "不得替换决策")
        if "pending" not in old:
            def frozen(rule):
                return {**rule, "examples": [v["input"] for v in rule.get("examples", [])]}
            require(same(frozen(old), frozen(new)), "已有用例仅能更正预期值与状态，问题、输入和规则须保留")
    return {"source": fingerprint(pack), "rules": deepcopy(rules), "prior": fingerprint(original),
            "why": short(b.get("why"), 800), "by": actor.name, "time": now(), "report": checked["id"]}


def public(s):
    checked = s.get("correctionChecks", {})
    result = {k: v for k, v in checked.items() if k != "rounds"}
    result.update(current=bool(current(s)), blockers=blockers(s), rounds={},
                  awaiting=[s["additionalChecks"][k]["record"]["decision"] for k in queued(s)])
    for key, pack in packs(s).items():
        report = checked.get("rounds", {}).get(key, {})
        info = {k: v for k, v in report.items() if k not in ("source", "rows")}
        rows = []
        for item in report.get("rows", []):
            row = dict(item)
            for side in ("before", "after"):
                row[side] = {k: v for k, v in item[side].items() if k in ("value", "status", "reason", "error")}
            rows.append(row)
        result["rounds"][key] = {**info, "rows": rows, "contract": pack}
    return result
