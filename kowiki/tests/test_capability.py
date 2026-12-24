"""The four rates and their composite use independent, deduplicated denominators."""

import json
import unittest

from kowiki.quality import capability, reports, rubric
from kowiki.tests.test_studio import Workspace


def probe(kind, **data):
    return {"kind": kind, "label": "核对" + kind, **data}


def decision(qty, answer):
    return probe("behavior", object="business.choose", result="action", input={"qty": qty}, expected=answer)


class Capability(Workspace):
    def setUp(self):
        super().setUp()
        self.make("stock")
        self.field = probe("field", object="inventory.Batch", field="booked", unit="件")
        self.missing = probe("object", object="inventory.Absent")

    def assess(self, rows, answers):
        cases = rubric.parse_probes(json.dumps(rows))
        checks = rubric.run_probes(self.s, cases, replays=answers)
        return capability.independent(checks, {"objects": {"business.choose": {"role": "decision"}}})

    def test_wrong_vs_absent_and_repeat(self):
        checks = [self.field, self.missing, {**self.field, "label": "同项重复"},
                  {**self.field, "field": "counted", "unit": "箱"},
                  decision(1, "借出"), decision(2, "借出"), decision(3, "借出"), decision(4, "借出")]
        result = self.assess(checks, {4: {"value": "借出", "reason": "符合"},
                                      5: {"value": "留存", "reason": "保留"},
                                      6: {"error": "缺输入"},
                                      7: {"value": None, "reason": "待核"}})
        self.assertEqual(result["facts"], {"required": 3, "covered": 2, "passed": 1,
                                           "coverage": 66.67, "accuracy": 50})
        self.assertEqual(result["decisions"], {"required": 4, "covered": 2, "passed": 1,
                                               "coverage": 50, "accuracy": 50})
        self.assertEqual(result["total"], 29.17)

    def test_empty_reference_vs_zero_and_expected_unknown(self):
        incomplete = self.assess([self.field], {})
        self.assertIsNone(incomplete["total"])
        self.assertIsNone(incomplete["decisions"]["coverage"])
        score = self.assess([self.missing, decision(0, None)], {1: {"error": "未执行"}})
        self.assertEqual(score["total"], 0)
        self.assertIsNone(score["decisions"]["accuracy"])
        self.assertEqual(score["decisions"]["coverage"], 0)
        valid = {"value": None, "reason": "应答待核"}
        score = self.assess([self.field, decision(0, None), decision(0, None)], {1: valid, 2: valid})
        self.assertEqual(score["total"], 100)
        self.assertEqual(score["decisions"]["required"], 1)

    def test_incompatible_reference_and_no_self_reported_coverage(self):
        v = {"value": True, "reason": "已核对"}
        result = self.assess([self.field, decision(1, True), decision(1, False)], {1: v, 2: v})
        self.assertIsNone(result["total"])
        self.assertIn("冲突", result["reasons"][0])
        with self.assertRaises(ValueError):
            rubric.parse_probes(json.dumps([{**self.missing, "covered": True}]))

    def test_independent_probes_do_not_borrow_other_dimensions(self):
        score = self.assess([probe("object", object="business.choose"),
                             probe("link", start="business.choose", end="inventory.Batch", role="input"),
                             probe("function", object="business.choose", key="f")], {})
        self.assertIsNone(score["total"])
        self.assertEqual(score["facts"]["required"], 0)
        self.assertEqual(score["decisions"]["required"], 0)

    def test_dashboard_independent_api_and_export_use_same_measurement(self):
        from kowiki.quality import assessment

        results = [self.field, decision(1, True), decision(2, False)]
        self.s["checks"]["probes"] = {"sha": "demo", "rows": rubric.parse_probes(json.dumps(results))}
        checks = {1: {"value": True, "reason": "已核对"}, 2: {"error": "未完成"}}
        result = assessment.score(self.db, self.s, replays=checks)
        dashboard = result["ontology"]["capability"]
        self.assertEqual(dashboard["total"], 75)
        text = reports.readable(result).decode()
        self.assertIn("Agent 能力总分　75 / 100", text)
        self.assertIn("事实准确率", text)
        self.assertNotEqual(result["ontology"]["state"], "pass")
        del result["ontology"]["capability"]
        self.assertNotIn("Agent 能力总分", reports.readable(result).decode())


class History(unittest.TestCase):
    def test_constraint_only_does_not_certify_a_decision(self):
        result = capability.history([{"scope": "one", "expected": [], "constraints": [{"status": "match"}]}])
        self.assertEqual(result["excluded"], 1)
        self.assertIsNone(result["coverage"])

    def test_scope_groups_conditional_conflict_unknown_and_bad_split(self):
        def case(scope, status, check="match"):
            return {"scope": scope, "expected": [{"status": status}], "constraints": [{"status": check}]}

        rows = [case("one", "match"), case("one", "match"), case("two", "match", "conditionalMatch"),
                case("three", "conflict"), case("three", "match"), case("four", "mismatch"),
                case("five", "unknown"), case("six", "match", "mismatch")]
        result = capability.history(rows)
        self.assertEqual((result["covered"], result["required"], result["passed"]), (4, 5, 1))
        self.assertEqual((result["coverage"], result["accuracy"]), (80, 25))
        self.assertEqual((result["conditional"], result["mismatch"], result["excluded"]), (1, 2, 1))
        self.assertNotIn("total", result)
        self.assertIsNone(capability.history([])["accuracy"])
