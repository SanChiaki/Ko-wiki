"""Do not silently substitute correlated values for the requested business quantity."""

from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from kowiki import registry, sources
from kowiki.adaptive import author, criteria, field_review


class FieldReview(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        root = Path(folder) / "run"
        summary = "租约,计划总量,签收数,仓库\n" + "".join(
            f"R{i},{i + 2},{i},库{i}\n" for i in range(1, 7)
        )
        entries = "租约,签收记录\n" + "".join(
            f"R{i},E{j}\n" for i in range(1, 7) for j in range(i)
        )
        self.s = author.inputs_only(
            root,
            "核对签收",
            [("汇总.csv", summary.encode()), ("明细.csv", entries.encode())],
        )
        self.match = {"T1": "A", "T2": "A"}
        self.index = author.keyed(self.s.inputs, self.match)
        self.proposed = [
            {
                "label": "签收数",
                "role": "primary",
                "table": "T1",
                "column": "B",
                "reason": "初步对应总量",
                "basis": "receipt",
            }
        ]
        self.change = {
            "id": "1",
            "role": "primary",
            "table": "T1",
            "column": "C",
            "reason": "按签收记录核对同一租约",
        }
        self.reply = {"changes": [self.change], "warnings": ["需复核每行的计量单位"]}
        self.brief = {
            "requirements": {
                "scope": {"acceptance": "按签收分组"},
                "other": {"acceptance": "不参与选例"},
            },
            "intent": {
                "needs": {"scope": {"level": "example"}, "other": {"level": "register"}}
            },
        }

    def review(self, reply):
        def call(tag, instruction, data, *, check):
            self.assertEqual(tag, "review-fields")
            self.assertEqual(set(data["acceptance"]), {"scope"})
            self.assertNotIn("A", data["headers"]["T1"]["columns"])
            self.assertEqual(data["probes"][0]["detail"], "T2")
            check(reply)
            return reply

        with patch.object(self.s, "call", call):
            return field_review.review(
                self.s, self.brief, self.match, self.index, self.proposed
            )

    def test_competing_grain_reaches_model_and_preserves_prior(self):
        original = copy.deepcopy(self.proposed)
        result, audit = self.review(self.reply)
        self.assertEqual(self.proposed, original)
        self.assertEqual(result[0]["basis"], "receipt")
        self.assertEqual(audit["changes"][0]["before"]["column"], "B")
        self.assertEqual(audit["changes"][0]["after"]["column"], "C")
        self.assertEqual(audit["warnings"], self.reply["warnings"])
        guidance = field_review.hints(audit)["fieldReview"]
        self.assertEqual(guidance["revisions"][0]["column"], "C")
        self.assertNotIn("初步对应总量", str(guidance))
        self.assertNotIn("R1", str(guidance))
        self.assertEqual(field_review.hints({}), {})
        counts = {m["column"]: m["equal"] for m in audit["observed"][0]["columns"]}
        self.assertEqual(counts, {"C": 6, "B": 0})
        augmented = criteria.augment({"dimensions": []}, result)
        self.assertEqual(augmented["dimensions"][0]["column"], "C")
        self.assertEqual(augmented["dimensions"][0]["criterion"], "primary")

    def _reviewed(self):
        replies = iter([{"axes": [{"term": "签收数"}]}, self.reply])

        def invoke(prompt, *, timeout):
            raw = "```json\n" + json.dumps(next(replies), ensure_ascii=False) + "\n```"
            return raw, {
                "input_sha256": registry.digest(prompt.encode()),
                "output_sha256": registry.digest(raw.encode()),
            }

        files = {d["ref"]: d["sha256"] for d in self.s.manifest["files"]}
        self.s.put(
            "mappingReview", {"snapshot": sources.fingerprint([files, self.match])}
        )
        self.s.invoke = invoke
        self.s.call("case-axes", "选择条件", {})
        _, report = field_review.review(
            self.s, self.brief, self.match, self.index, self.proposed
        )
        self.s.put("fieldReview", report)
        self.s.put("turns/outline", {"pages": ["不进入单独核对"]})
        return report

    def test_case_uses_only_this_runs_reviewed_advice(self):
        self.assertEqual(field_review.for_case(self.s, self.match), {})
        audit = self._reviewed()
        self.assertEqual(field_review.for_case(self.s, {"T1": "A"}), {})
        self.assertEqual(field_review.for_case(self.s, {"T1": "B", "T2": "A"}), {})
        matching = field_review.for_case(self.s, self.match)
        self.assertEqual(matching, field_review.hints(audit))
        self.assertNotIn("observed", str(matching))
        self.assertNotIn("不进入单独核对", str(matching))
        self.assertNotIn("R1", str(matching))
        self.assertEqual(self.s.field_hints, {})
        self.s.put("mappingReview", {"snapshot": "other inputs"})
        self.assertEqual(field_review.for_case(self.s, self.match), {})

    def test_cannot_substitute_tampered_guidance_in_case(self):
        audit = self._reviewed()
        audit["changes"][0]["after"]["column"] = "B"
        self.s.put("fieldReview", audit)
        with self.assertRaisesRegex(ValueError, "复核"):
            field_review.for_case(self.s, self.match)
        self.s.put("turns/review-fields", {"changes": [], "warnings": []})
        with self.assertRaisesRegex(ValueError, "原始答复"):
            field_review.for_case(self.s, self.match)

    def test_correlation_never_overrides_or_proves_a_mapping(self):
        proposed, audit = self.review({"changes": [], "warnings": []})
        self.assertEqual(proposed, self.proposed)
        self.assertFalse(audit["changes"])
        reply = {
            "changes": [{**self.change, "role": "missing", "table": "", "column": ""}],
            "warnings": [],
        }
        missing, _ = self.review(reply)
        self.assertEqual(
            criteria.augment({"dimensions": []}, missing)["dimensions"], []
        )

    def test_invalid_revisions_rejected(self):
        for patching in [
            {"id": "7"},
            {"role": "unknown"},
            {"table": "T9"},
            {"column": "A"},
            {"column": "X"},
            {"role": "missing"},
            {"reason": ""},
        ]:
            with self.subTest(patching=patching), self.assertRaises(ValueError):
                self.review({"changes": [{**self.change, **patching}], "warnings": []})
        with self.assertRaises(ValueError):
            self.review({"changes": [self.change, self.change], "warnings": []})

    def test_no_review_for_same_grain_unambiguous_cross_project_or_oversized_inputs(
        self,
    ):
        q = copy.deepcopy(self.proposed)
        q[0]["column"] = "C"
        never = Mock(side_effect=AssertionError("unexpected model call"))
        with patch.object(self.s, "call", never):
            for match, mapping in [
                ({"T1": "A"}, self.proposed),
                (self.match, q),
                (self.match, []),
            ]:
                values, audit = field_review.review(
                    self.s, self.brief, match, self.index, mapping
                )
                self.assertEqual(values, mapping)
                self.assertFalse(audit)
            with patch.object(field_review, "_MAX_VALUES", 2):
                self.assertFalse(
                    field_review.probes(
                        self.s.inputs, self.match, self.index, self.proposed
                    )
                )
            self.s.inputs.groups = {"in1@1": {"case": "x"}, "in2@1": {"case": "y"}}
            self.assertFalse(
                field_review.probes(
                    self.s.inputs, self.match, self.index, self.proposed
                )
            )
