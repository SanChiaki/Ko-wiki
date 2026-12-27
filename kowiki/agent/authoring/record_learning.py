"""Pair, fit, replay and reconcile a small study. No inferred law is a release gate."""

from __future__ import annotations

from copy import deepcopy

from ...ontology import require
from ...sources import fingerprint
from . import (
    decisions,
    ledger,
    record_alignment,
    record_challenge,
    record_rules,
    record_table,
    record_targets,
    trial,
)
from .session import encode

LEARN = ("record-targets", "record-law", "record-simplify", "record-align")
REVIEW = ("record-revise", "record-compose", "record-scope", "record-effect", "record-align-review")
VERSIONS = {"contrasted": LEARN, "revised": REVIEW}


def eligible(s):
    if (
        s.manifest.get("recordStudy") != ledger.VERSION
        or s.manifest.get("checkpointKnowledge")
        or s.manifest.get("hold")
        or any(v["role"] == "reference" for v in s.manifest["files"])
    ):
        return None
    return ledger.collect(s)


def _start(s, skills, panel):
    return {
        "format": ledger.VERSION,
        "data": fingerprint(panel),
        "links": panel["links"],
        "source": fingerprint(s.manifest),
        "draft": skills,
    }


def _finish(s, version, report, adapted=None):
    result = adapted if adapted is not None else report["draft"]
    if version == "contrasted" or adapted is not None:
        result = decisions.organize(s, result, version=version)
    report["candidate"] = fingerprint(result)
    report["calls"] = {tag: fingerprint(s.verified_turn(tag)) for tag in VERSIONS[version] if tag in s.accepted}
    s.put("records-" + version, report)
    return s.put(version, result)


def _merge(s, version, panel, report, hypothesis, contract=None):
    if record_targets.pending(hypothesis):
        report.update(hypothesis)
        return _finish(s, version, report)
    data = record_targets.examples(panel, report["targets"])
    metrics = record_rules.replay(data, hypothesis)
    report.update(proposal=hypothesis, replay=metrics)
    patch = record_alignment.align(s, report["draft"], hypothesis, panel, contract)
    if record_targets.pending(patch):
        report.update(patch)
        return _finish(s, version, report)
    report["table"] = record_table.table(data, hypothesis)
    adapted = record_alignment.apply(
        report["draft"],
        hypothesis,
        patch,
        [v["identity"] for v in panel["links"]],
        trial.requirements(s),
        contract,
        table=report["table"],
    )
    return _finish(s, version, report, adapted)


def learn(s, skills):
    panel = eligible(s)
    if not panel or not skills["decisions"] or len(encode(skills).encode()) > 100000:
        return decisions.organize(s, skills)
    report = _start(s, skills, panel)
    targets = record_targets.select(s, panel)
    if record_targets.pending(targets):
        return _merge(s, "contrasted", panel, report, targets)
    report["targets"] = targets
    data = record_targets.examples(panel, targets)
    initial = record_rules.infer(s, data)
    if not record_targets.pending(initial):
        plan = record_rules.refine(s, data, initial)
        if not record_targets.pending(plan):
            report["sensitivity"] = record_challenge.contrast(data, initial, plan)
    else:
        plan = initial
    return _merge(s, "contrasted", panel, report, plan)


def remember(s, progress, version):
    path = "records-" + version
    if s.manifest.get("recordStudy") == ledger.VERSION and (s.path / (path + ".json")).is_file():
        progress.setdefault("recordStudies", {})[version] = fingerprint(s.get(path))


def read(s, version, *, receipts=False):
    if version not in VERSIONS or not (s.path / "progress.json").is_file():
        return None
    progress = s.get("progress")
    pin = progress.get("recordStudies", {}).get(version)
    path = "records-" + version
    if not pin:
        stage = "reconcile" if version == "contrasted" else "distill"
        require(
            stage not in progress["done"] or not (s.path / (path + ".json")).exists(), "缺少历史复算记录摘要"
        )
        return None
    report = s.get(path)
    require(
        fingerprint(report) == pin
        and report["format"] == s.manifest.get("recordStudy") == ledger.VERSION
        and report["source"] == fingerprint(s.manifest)
        and report["candidate"] == fingerprint(s.get(version)),
        "复算记录与本次资料或候选不一致",
    )
    if version == "revised":
        require(
            report["responses"] == fingerprint(s.get("responses"))
            and report["before"] == progress["recordStudies"]["contrasted"],
            "复算时使用的访谈或初版已改变",
        )
    if receipts:
        _check_calls(s, report, version)
    return report


def _unverified(replies, contract):
    rules = (contract or {}).get("rules", [])
    scoped = {r["decision"] for r in rules if "pending" not in r}
    outstanding = {r["decision"] for r in rules if "pending" in r}
    return sorted({r["decision"] for r in replies} - (scoped - outstanding))


def _check_calls(s, report, version):
    """Before exporting or importing, bind the projection to the selected literal evidence."""
    replies = {}
    for tag, digest in report["calls"].items():
        require(tag in VERSIONS[version], "复算记录名无效")
        replies[tag] = s.verified_turn(tag)
        require(digest == fingerprint(replies[tag]), "复算模型回执不一致")
    panel = eligible(s)
    require(
        panel and report["data"] == fingerprint(panel) and report["links"] == panel["links"],
        "历史配对或原件已改变",
    )
    if "proposal" not in report:
        require("pending" in report, "缺少复算假设或待核原因")
        return
    if version == "contrasted":
        targets = replies["record-targets"]
        sources = ("record-law", "record-simplify")
        patch = "record-align"
        contract = None
    else:
        from . import corrections

        targets = read(s, "contrasted")["targets"]
        sources = ("record-revise", "record-compose", "record-effect")
        patch = "record-align-review"
        contract = corrections.read(s)
        require(report["untested"] == _unverified(s.get("responses"), contract), "待核判断与访谈记录不一致")
    require(
        fingerprint(targets) == fingerprint(report["targets"])
        and any(fingerprint(report["proposal"]) == fingerprint(replies.get(k)) for k in sources),
        "选取的结果列或复算假设与原始答复不同",
    )
    data = record_targets.examples(panel, targets)
    require(record_rules.replay(data, report["proposal"]) == report["replay"], "历史复算结果不一致")
    if "pending" in report:
        require(record_targets.pending(replies.get(patch)), "缺少复算待核记录")
        return
    table = record_table.table(data, report["proposal"])
    require(table == report["table"], "复算条件表已经改变")
    rebuilt = record_alignment.apply(
        report["draft"],
        report["proposal"],
        replies[patch],
        [v["identity"] for v in panel["links"]],
        trial.requirements(s),
        contract,
        table=table,
    )
    candidate = s.get(version)
    # Evidence indexes are rebuilt after alignment, never part of the model patch.
    for obj in (candidate, rebuilt):
        obj.pop("decisionNotes", None)
    require(fingerprint(candidate) == fingerprint(rebuilt), "试用定义与已复算的说明不同")


def base_for_revision(s, result):
    """Do not leak the fitted hypothesis back in when the interview overturns it."""
    before = read(s, "contrasted")
    if before and not before.get("pending"):
        base = deepcopy(before["draft"])
        if result.get("decisionNotes"):
            base["decisionNotes"] = result["decisionNotes"]
        return base
    return result


def revisit(s, skills, contract):
    before = read(s, "contrasted")
    if not before or before.get("pending"):
        return skills
    panel = eligible(s)
    require(panel and before["data"] == fingerprint(panel), "复算资料已改变，请重新学习")
    replies = s.get("responses")
    report = _start(s, skills, panel)
    report.update(targets=before["targets"], responses=fingerprint(replies), before=fingerprint(before))
    # A question that cannot be tested does not revoke separate, grounded
    # corrections. Keep it visible in the original gate and out of this pass.
    # A decision may contain both a testable rule and an unresolved condition.
    report["untested"] = _unverified(replies, contract)
    active = [r for r in replies if r["decision"] not in report["untested"]]
    if not active or contract["simulated"]:
        plan = {"pending": "访谈含模拟答复或规则范围尚未明确，保留常规修订，暂停合并复算假设。"}
    else:
        data = record_targets.examples(panel, before["targets"])
        plan, report["sensitivity"] = record_challenge.challenge(s, data, before["proposal"], active)
    return _merge(s, "revised", panel, report, plan, contract)


def public(report):
    summary = {
        "pairedRows": len(report["links"]),
        "applied": "pending" not in report,
        "columns": [v["name"] for v in report.get("targets", {}).get("targets", [])],
        "notice": "复算只说明吻合历史。变更一个条件的假想输入没有标准答案，须另用新项目独立验收。",
    }
    if "replay" in report:
        summary.update(report["replay"])
    if report.get("untested"):
        summary["untested"] = len(report["untested"])
    if report.get("table"):
        summary["conditionRows"] = report["table"]["lines"]
        summary["combinations"] = report["table"]["branches"]
    if "pending" in report:
        summary["reason"] = report["pending"]
    if report.get("sensitivity"):
        summary.update(
            {
                k: report["sensitivity"][k]
                for k in ("probes", "changed", "excluded", "effectChecks")
                if k in report["sensitivity"]
            }
        )
    return summary
