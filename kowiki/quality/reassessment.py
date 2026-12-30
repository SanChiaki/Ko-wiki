"""Replay the original questions without letting either a proposal or the answerer set its own test."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from ..adaptive.author import inputs_only
from ..agent import briefing, definition
from ..agent.authoring import exercise, reflection
from ..ontology import require
from ..sources import fingerprint
from . import capability
from . import decision_cases as cases


def original(report):
    """Remove observations, reconstruct exactly the sealed pre-answer test, then check its digest."""
    rows = deepcopy(report["cases"])
    for row in rows:
        row["expected"] = {
            item["key"]: {k: v for k, v in item.items() if k not in ("key", "actual", "status")}
            for item in row["expected"]
        }
        for check in row["constraints"]:
            del check["actual"], check["status"]
    require(report["engine"] == "ko-decision/1" and
            fingerprint([report["outputs"], rows]) == report["baseline"], "原评测基准已变化")
    scopes = cases._scopes(rows)
    require(cases.compare(rows, report["answers"]) == (report["cases"], {
        k: report["summary"][k] for k in ("history", "constraints")
    }) and report["summary"]["scopes"] == len(scopes) and report["summary"]["cases"] == len(rows),
            "评测记录与原始答案不一致")
    if "scopeMetrics" in report:
        require(report["scopeMetrics"] == capability.history(report["cases"]), "回放统计与逐项结果不一致")
    return rows, scopes


def _session(bundle, source, report, folder, *, review=False):
    definition.verify(bundle, pin=bundle["digest"], allow_trial=True)
    case, inputs, history, limits = cases._select(source, report["case"])
    refs = {p.partition("/")[0] for p in {*history, *limits}}
    require(case == report["case"] and report["sources"] == {
        d["ref"]: {k: d[k] for k in ("name", "sha256", "role")}
        for d in source.manifest["files"] if d["ref"] in refs
    }, "历史原件或约束已变化")
    clean = inputs_only(Path(folder), bundle["goal"], inputs, invoke=source.invoke)
    require(report["inputs"] == {d["ref"]: {k: d[k] for k in ("name", "sha256")}
                                  for d in clean.manifest["files"]}, "本次输入与原评测不一致")
    briefing.isolated(clean.source, bundle["guards"])
    if review:
        # trial.query_batch routes only these explicit exhibit keys to the historical reader.
        # The independent answerer receives no exhibit view and no history capability.
        clean.examples = history
        clean.layouts = source.layouts
    return clean


def investigate(bundle, source, report, folder, *, evidence=None, notes=(), prior_findings=()):
    """No host/UI dependencies. Only the agent proposes findings. Grading remains unchanged."""
    original(report)
    require(report["agent"] == bundle["digest"], "请复盘同一版本的决策")
    clean = _session(bundle, source, report, folder, review=True)
    prior = [n for n in notes if n["decision"] == report["decision"] and n.get("case", "") in ("", report["case"])]
    scoped = reflection.project_evidence(source, report["case"], report["decision"], evidence or {})
    return reflection.run(clean, bundle["graph"], report, scoped, prior, prior_findings=prior_findings)


def unlinked(original_audit, current_audit, outputs):
    """Explain existing revisions which predate the dependency guard. Never change a score."""
    def linked(audit):
        return {path for rule in audit["definition"]["logic"].values() for path in rule["writes"]}

    lost = linked(original_audit) - linked(current_audit)
    return [v["label"] for v in outputs.values() if v["field"] in lost]


def _queries(report):
    rows = report["evidence"]["queries"]
    jobs, digests = [], {}
    for name, row in rows.items():
        if "error" in row:
            continue
        request = row.get("source") or {"sql": row["sql"]}
        jobs.append({"id": name, "purpose": row["purpose"],
                     **{k: v for k, v in request.items() if k in ("sql", "search", "location", "ref", "offset")}})
        digests[name] = row["digest"]
    return jobs, digests


def inconclusive(report):
    return bool(report["answers"]) and not any(item["status"] != "unknown"
        for row in report["answers"].values() for item in row["values"].values())


def replay(bundle, source, report, folder, *, fixed_evidence=False, supplement=False):
    rows, scopes = original(report)
    if supplement:
        require(not fixed_evidence and inconclusive(report) and not report.get("supplement")
                and bundle["digest"] == report["agent"], "只能对尚无可用结果的同版试答补查一次")
    key = report["decision"]
    clean = _session(bundle, source, report, folder)
    decision = bundle["graph"]["decisions"].get(key)
    require(decision, "复测决策不存在")
    fields = report["outputs"]
    current = cases._fields(key, decision)
    require(all(spec in current.values() for spec in fields.values()), "原有结果名称、含义、类型或单位改变，无法同口径复测")
    if report["element"]:
        matches = [e for e in decision.get("review", {}).get("elements", []) if e["name"] == report["element"]]
        require(len(matches) == 1 and all(v["field"] in matches[0]["results"] for v in fields.values()),
                "原有要素或结果归属改变，无法同口径复测")
    answers, queries, facts = {}, {}, {}
    if scopes:
        prior_queries = _queries(report) if fixed_evidence or supplement else None
        answers, queries, facts = exercise.run(clean, bundle["graph"], key, scopes, fields, element=report["element"],
                                              verified_queries=prior_queries, supplement=supplement)
    extra = {}
    if supplement:
        plan = clean.verified_turn("supplement")
        extra = {"supplement": {"reason": plan["reason"], "queries": len(plan["queries"]),
                                "completed": bool(answers)}}
        if not answers:
            return {**report, **extra, "previous": fingerprint(report),
                    "receipts": {**report["receipts"], "supplement": cases._trace(clean)}}
    if fixed_evidence:
        require(scopes and all(len(facts[k]["rows"]) == report["evidence"]["queries"][k]["shown"]
                               for k in queries), "前后试答的可见取证范围不一致")
    require(report["baseline"] == fingerprint([fields, rows]), "复测基准发生变化")
    results, counts = cases.compare(rows, answers)
    return {
        **report, "agent": bundle["digest"], "name": decision["label"], "trial": bundle["status"] == "trial",
        "cases": results, "answers": answers, "summary": {**counts, "cases": len(rows), "scopes": len(scopes)},
        "scopeMetrics": capability.history(results),
        "evidence": cases._evidence(clean, queries, facts),
        "receipts": {"extract": report["receipts"]["extract"], "replay": cases._trace(clean)},
        "previous": fingerprint(report), "businessAccepted": False, "independent": False,
        "fixedEvidence": fixed_evidence, **extra,
    }


def _condition(value):
    """A stated premise or gap is part of the answer. A plain fact has none."""
    return " ".join(str(value.get("condition") or "").split()) if value["status"] in ("conditional", "unknown") else ""


def _worse(old, new):
    """An answer stopped agreeing with history, or a gap that was admitted became a wrong answer."""
    if old == "match":
        return new != "match"
    if old == "conditionalMatch":
        return new not in ("match", "conditionalMatch")
    return old == "unknown" and new in ("mismatch", "conditionalMismatch")


def changes(before, after):
    """Scope observations count once even when more than one historical page uses that scope."""
    require(after["previous"] == fingerprint(before) and before["baseline"] == after["baseline"]
            and before["inputs"] == after["inputs"] and before["sources"] == after["sources"],
            "仅比较相同输入、条件与基准的相邻复测")
    original(before)
    original(after)
    changed = []
    for scope, answer in before["answers"].items():
        for key, spec in before["outputs"].items():
            left = answer["values"].get(key, cases._UNKNOWN)
            right = after["answers"][scope]["values"].get(key, cases._UNKNOWN)
            moved = any(left[k] != right[k] for k in ("status", "value"))
            if moved or _condition(left) != _condition(right):
                # No program can tell a reversed premise from a rephrased one. A person reads both.
                changed.append({"scope": scope, "key": key, "label": spec["label"], "before": left, "after": right,
                                **({} if moved else {"conditionOnly": True})})
    # Gains elsewhere must not mask a newly broken check. The same frozen
    # assertion may be printed on multiple historical pages. Count it once.
    regressions = {}
    for left, right in zip(before["cases"], after["cases"], strict=True):
        for section in ("expected", "constraints"):
            for old, new in zip(left[section], right[section], strict=True):
                if not _worse(old["status"], new["status"]):
                    continue
                subject = old["key"] if section == "expected" else [old["terms"], old["op"], old["value"]]
                token = fingerprint([left["scope"], section, subject])
                regressions[token] = {"scope": left["scope"], "section": section, "subject": subject,
                                      "before": old["status"], "after": new["status"]}
    return {"baseline": before["baseline"], "before": before["summary"], "after": after["summary"],
            "changed": changed, "regressions": list(regressions.values())}
