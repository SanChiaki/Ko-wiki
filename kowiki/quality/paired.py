"""Read paired *existing* business verdicts. No re-evaluation, scoring or approvals.

The authorized evaluation host freezes the plan and both manifests independently.
It controls report access. Keep even labels and opaque report IDs off the learning
and execution prompts. The plan may select a subset of the original checks.
"""

from __future__ import annotations

import re
from collections import Counter

from ..ontology import require, text
from ..sources import fingerprint
from . import business

_RESULT = {(False, True): "fixed", (True, True): "kept", (True, False): "regressed", (False, False): "missed"}
_OUTPUT = {"actual", "reference", "pass", "missing"}


def _pin(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value)


def _read(entry, basis, read):
    if not entry:
        return "missing", {}
    require(type(entry) is dict and text(entry.get("outcome")), "请逐项登记实际委托结果")
    if entry.get("basis") != basis:
        return "incomparable", {}
    if not entry.get("report"):
        return "missing", {}
    require(all(_pin(entry.get(k)) for k in ("version", "sources", "report")), "请核对定义、材料与原报告版本")
    report = read(entry["report"])
    if report is None:
        return "missing", {}
    require(fingerprint(report) == entry["report"], "原评测报告摘要已变化")
    if report.get("engine") != business.VERSION:
        return "incomparable", {}
    rows = {}
    for axis, section in report["axes"].items():
        for index, row in enumerate(section["rows"]):
            verdict = row["pass"]
            require(row["axis"] == axis and row["label"] not in rows and
                    (verdict is None or type(verdict) is bool), "请核对原报告的判据和结论")
            criterion = {k: v for k, v in row.items() if k not in _OUTPUT}
            rows[row["label"]] = (fingerprint(criterion), verdict, [axis, index])
    return "", rows


def compare(planned, before, after, *, read):
    """Compare the frozen list of commissions, retaining gaps, changed checks and regressions.

    basis pins the shared question, object namespace, inputs, scope and protocol.
    sources pins the underlying authorized information, not its representation.
    A different sources pin permits only an end-to-end comparison. Equal pins alone
    cannot establish independence, comparable opportunities, or a causal effect.
    """
    require(type(planned) is dict and planned and all(text(k) for k in planned)
            and all(type(m) is dict and m.keys() <= planned.keys() for m in (before, after)),
            "请按事先登记的委托配对")
    pairs = []
    for key, item in planned.items():
        require(_pin(item.get("basis")), "请核对事先冻结的共同条件")
        checks = business.validate(item["checks"])
        sides = [m.get(key) for m in (before, after)]
        (ls, left), (rs, right) = [_read(entry, item["basis"], read) for entry in sides]
        states = {ls, rs}
        mode = "incomparable" if "incomparable" in states else "missing" if "missing" in states else (
            "sameSources" if sides[0]["sources"] == sides[1]["sources"] else "differentSources")
        details = []
        for check in checks:
            name = check["label"]
            expected = fingerprint(check)
            a, b = (index.get(name, (None, None, None)) for index in (left, right))
            if "incomparable" in states or any(c and c != expected for c in (a[0], b[0])):
                state = "incomparable"
            elif a[1] is None or b[1] is None:
                state = "missing"
            else:
                state = _RESULT[a[1], b[1]]
            details.append({"label": name, "axis": check["axis"], "criterion": expected, "state": state,
                            "before": a[2], "after": b[2], "verdicts": [a[1], b[1]]})
        pairs.append({"case": key, "mode": mode, "outcomes": [v.get("outcome") if v else None for v in sides],
                      "reports": [v.get("report") if v else None for v in sides], "checks": details})
    by_state = Counter(row["state"] for p in pairs for row in p["checks"])
    return {"planned": len(planned), "manifest": fingerprint([planned, before, after]),
            "pairs": pairs, "checks": dict(by_state),
            "regressions": [p["case"] for p in pairs if any(r["state"] == "regressed" for r in p["checks"])],
            "gaps": [p["case"] for p in pairs if any(r["state"] in ("incomparable", "missing")
                                                      for r in p["checks"])],
            "businessAccepted": False}


def costs(planned, *, unit, execution, study, validation=None, upkeep=None):
    """Account for one path, in a single unit and cycle. Unknown is not zero.

    Supply costs for every assigned job, including failures and out-of-scope use.
    Marginal and first-use comparisons differ only in the supplied one-off costs.
    This ledger has no access to business verdicts and cannot offset a regression.
    """
    require(text(unit) and planned and type(execution) is dict and execution.keys() <= set(planned)
            and len(set(planned)) == len(planned), "请按同一单位核对全部委托")
    amounts = [*execution.values(), study, validation, upkeep]
    require(all(v is None or type(v) is int and v >= 0 for v in amounts), "请使用非负整数或留空")
    absent = [k for k in planned if execution.get(k) is None]
    spent = sum(v for v in execution.values() if v is not None)
    once = None if absent or study is None else spent + study
    total = None if once is None or validation is None or upkeep is None else once + validation + upkeep
    return {"unit": unit, "planned": len(planned), "missing": absent, "executionKnown": spent,
            "study": study, "studyAndExecution": once, "validation": validation, "upkeep": upkeep,
            "cycle": total}
