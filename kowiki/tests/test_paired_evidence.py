"""Existing verdicts, even those beyond a layer preview, remain the sole evidence."""

from copy import deepcopy
import unittest
from unittest.mock import patch

from kowiki.quality import business, layers, paired
from kowiki.sources import fingerprint
from kowiki.tests.test_layer_review import check, observation


class Pairing(unittest.TestCase):
    def test_in_place_revision_of_a_criterion_cannot_relabel_an_earlier_verdict(self):
        out, binding = observation(pause=True)
        checks = [check("委托", ["action"], ["choose"], choices=True)]
        _, left = layers.observe(out, binding=binding, checks=checks, with_evidence=True)
        original = fingerprint(left)
        checks[0]["expected"][0] = "pause"
        _, right = layers.observe(out, binding=binding, checks=checks, with_evidence=True)
        self.assertEqual(fingerprint(left), original)
        reports = {fingerprint(r): r for r in (left, right)}
        entry = dict(basis=fingerprint("委托"), version=fingerprint("版本"), sources=fingerprint("输入"), outcome="pause")
        planned = {"例": {"checks": checks, "basis": entry["basis"]}}
        result = paired.compare(planned, {"例": dict(entry, report=original)},
                                {"例": dict(entry, report=fingerprint(right))}, read=reports.get)
        self.assertEqual(result["checks"], {"incomparable": 1})
        checks[0]["path"].append("别处")
        self.assertIn(fingerprint(right), reports)

    def test_preview_and_evidence_use_one_evaluation_and_do_not_truncate_evidence(self):
        out, binding = observation()
        assertions = [check("末项", ["action"], "choose")]
        assertions += [check(f"独立位置{i}", ["instances", 0, "lots", f"{i}", "数量"], 4) for i in range(94)]
        before = deepcopy(out)
        with patch.object(business, "evaluate", wraps=business.evaluate) as evaluate:
            view, report = layers.observe(out, binding=binding, checks=assertions, with_evidence=True)
            self.assertEqual(evaluate.call_count, 1)
        self.assertEqual(before, out)
        self.assertEqual(view, layers.observe(out, binding=binding, checks=assertions))
        self.assertTrue(view["layers"][1]["omitted"])
        self.assertEqual(report["axes"]["calculation"]["missing"], 94)
        self.assertFalse(report["businessAccepted"])
        self.assertIsNone(layers.observe(out, binding=binding, with_evidence=True)[1])

    def test_planned_outcomes_changed_inputs_missing_reports_and_simultaneous_regression(self):
        common = fingerprint("相同委托、对象、权限、工具和预算")
        rows = [check("核对目标", ["action"], "choose"), check("定位", ["instances", 0, "receipts", "A", "值"], 5)]
        planned = {name: {"basis": common, "checks": rows}
                   for name in ("保持", "改版", "缺证", "运算超时", "缺字段", "口径变了", "补了资料", "没有返回")}
        reports = {}

        def entry(action, value, checks=rows):
            record = {"action": action}
            if value is not None:
                record["instances"] = [{"receipts": {"A": {"值": value}}}]
            report = business.evaluate({"facts": record}, checks)
            reports[fingerprint(report)] = report
            return {"basis": common, "sources": fingerprint("同一原料"), "outcome": "complete",
                    "version": fingerprint("一个版本"), "report": fingerprint(report)}

        old = entry("choose", 1)
        new = entry("pause", 5, rows[::-1])
        before = {case: old for case in planned if case != "没有返回"}
        after = {"保持": old, "改版": {**new, "basis": fingerprint("另一委托")},
                 "运算超时": {"basis": common, "outcome": "timeout"},
                 "缺字段": entry("choose", None), "口径变了": entry("choose", 1, [rows[0], {**rows[1], "expected": 1}]),
                 "补了资料": {**new, "sources": fingerprint("含专家补充")}}
        summary = paired.compare(planned, before, after, read=reports.get)
        self.assertEqual(len(summary["pairs"]), len(planned))
        self.assertEqual(summary["checks"], dict(fixed=1, regressed=1, kept=3, missed=1,
                                                  incomparable=3, missing=7))
        self.assertEqual(summary["regressions"], ["补了资料"])
        self.assertEqual(summary["pairs"][6]["mode"], "differentSources")
        self.assertIn("运算超时", summary["gaps"])
        self.assertEqual(summary["pairs"][3]["outcomes"], ["complete", "timeout"])
        self.assertFalse(summary["businessAccepted"])
        reports[new["report"]]["axes"]["decision"]["rows"][0]["pass"] = True
        with self.assertRaises(ValueError):
            paired.compare(planned, before, after, read=reports.get)

    def test_cycle_includes_failures_and_unexposed_jobs_unknowns_stay_unknown(self):
        costs = paired.costs(["A", "B", "C"], unit="分", execution={"A": 40, "B": 7, "C": 0},
                             study=24, validation=13, upkeep=1)
        self.assertEqual(costs["cycle"], 85)
        partial = paired.costs(["A", "B", "C"], unit="分", execution={"A": 40, "B": 7}, study=24)
        self.assertEqual(partial["missing"], ["C"])
        self.assertIsNone(partial["studyAndExecution"])
        self.assertIsNone(partial["cycle"])
        with self.assertRaises(ValueError):
            paired.costs(["A", "A"], unit="分", execution={"A": 10}, study=24)
