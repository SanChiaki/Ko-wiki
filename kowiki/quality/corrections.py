"""Blind paired exercises. Model-authored cases are regressions, never independent acceptance."""
from __future__ import annotations

from copy import deepcopy
from pathlib import Path

from ..agent import behavior, projection
from ..agent.authoring import corrections, parallel, pipeline
from ..ontology import require
from ..sources import fingerprint, same
from . import validation


def _matches(answer, expected):
    return "error" not in answer and answer["status"] == expected["status"] and same(answer["value"], expected["value"])


def compare(before, after, contract, folder, *, invoke=None, frozen=False):
    """Use the exact same typed challenge and model transport on both frozen projections."""
    require(not frozen or invoke is not None, "只读复核须提供冻结回执")
    contract = deepcopy(contract)
    require(contract["version"] == corrections.VERSION and type(contract["simulated"]) is bool
            and type(contract["trialOnly"]) is bool, "请核对访谈用例版本和来源")
    rules = contract["rules"]
    left, right = corrections.paired(before, after, rules)

    def exercise(pair):
        with parallel.slot():
            return validation._run(Path(folder), pair[1], invoke=invoke, retain_invalid=True, frozen=frozen)

    first = iter(parallel.ordered(exercise, left))
    second = iter(parallel.ordered(exercise, right))
    checks = []
    pending = []
    for n, rule in enumerate(rules):
        if "pending" in rule:
            pending.append({"rule": n, "decision": rule["decision"], "reason": rule["pending"]})
            continue
        for case in rule["examples"]:
            a, b = next(first), next(second)
            expected = {"status": case["status"], "value": case["value"]}
            if rule["result"].endswith("/state"):
                expected["value"] = behavior.STATES[case["status"]]
            old, new = _matches(a, expected), _matches(b, expected)
            malformed = "error" in a or "error" in b
            checks.append({
                "rule": n, "decision": rule["decision"], "result": rule["result"],
                "input": case["input"], "expected": expected, "before": a, "after": b,
                "beforePass": old, "afterPass": new,
                "outcome": "invalid" if malformed else ("maintained" if old else "fixed") if new else ("regressed" if old else "missed"),
            })
    summary = {
        "total": len(checks), "pending": len(pending),
        **{k: sum(row["outcome"] == k for row in checks) for k in ("fixed", "maintained", "regressed", "missed", "invalid")},
    }
    summary["passed"] = bool(checks) and not pending and not summary["invalid"] and all(row["afterPass"] for row in checks)
    return {
        "engine": corrections.VERSION, "baseline": fingerprint(contract),
        "before": fingerprint(before), "after": fingerprint(after),
        "simulated": contract["simulated"], "trialOnly": contract["trialOnly"],
        "rows": checks, "pending": pending, "summary": summary,
        "independent": False, "businessAccepted": False,
        "scope": "同一访谈生成的合成用例。需核对原答、规则与预期，不能代替独立项目验收。",
    }


def study(session, folder, *, follow_up=False, allow_model=False):
    """Read frozen blind responses by default. Never call a model during offline review."""
    from ..agent.authoring import review

    source = review.workspace(session) if follow_up else session
    pack = corrections.read(source)
    before, after = ("revised", "reviewed") if follow_up else ("contrasted", "revised")
    graphs = [projection.portable_graph(pipeline.projection(session, name)) for name in (before, after)]
    pin = source.get("progress").get("correctionReplay") if (source.path / "progress.json").exists() else None
    if pin and not allow_model:
        invoke = corrections.reader(source, pin, pack)
    else:
        require(allow_model, "学习目录缺少冻结的回放记录。如需重新调用模型，请选择获准的宿主，例如 --host")
        invoke = session.invoke
    return compare(*graphs, pack, folder, invoke=invoke, frozen=not allow_model)
