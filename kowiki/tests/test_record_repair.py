"""Correct just the invalid inputs, while preserving one atomic ledger transaction."""

from copy import deepcopy
from unittest import TestCase

from kowiki.tests.test_delivery_budget import example, run, RECORD, DRAFT, FINISH
from kowiki.tests.test_instance_attributes import engine, PLAN


SOURCE = {"id": "n", "cell": "T1!B2"}
BASE = {"id": "b", "decision": "base", "refs": ["n"], "value": "已核", "why": "原值", "effect": "用于核对"}
BAD = {**BASE, "id": "j", "decision": "audit"}
FOLLOW = {"id": "note", "statement": "另附说明", "refs": ["j"], "why": "据核对"}
BATCH = {"tool": "record", "items": [SOURCE, BAD, FOLLOW]}


def fix(event, changes):
    return {"tool": "record", "repair": event["result"]["repair"]["id"], "replace": changes}


class RecordRepair(TestCase):
    def test_replace_one_slot_with_two_and_validate_the_whole_batch(self):
        r = run(example())
        request = deepcopy(BATCH)
        failed = r.accept(request)
        self.assertFalse(failed["ok"])
        self.assertEqual(r.steps[-1]["reason"], "missing_upstream")
        self.assertEqual(failed["result"]["issues"], [2])
        self.assertEqual(failed["result"]["repair"]["dependents"], [3])
        self.assertEqual(r.ledger.facts, {})
        self.assertNotIn("n", r.context()["records"])
        request["items"][0]["cell"] = "T1!A1"
        change = fix(failed, {"2": [BASE, {**BAD, "refs": ["n", "b"]}]})
        self.assertTrue(r.accept(change)["ok"])
        self.assertEqual(r.steps[-1]["records"], ["n", "b", "j", "note"])
        self.assertEqual(r.ledger.facts["n"]["value"], "5")
        self.assertEqual(r.ledger.facts["note"]["parents"], ["j"])
        self.assertFalse(r.accept(change)["ok"])
        self.assertEqual(len(r.ledger.facts), 4)
        self.assertTrue(r.accept(DRAFT)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])
        self.assertFalse(r.finish()["run"]["incomplete"])

    def test_invalid_edits_never_commit_or_join_an_unrelated_batch(self):
        r = run(example())
        failed = r.accept(BATCH)
        correction = fix(failed, {"2": BASE})
        for invalid in [
            {**correction, "items": [SOURCE]}, {**correction, "repair": "invalid"},
            {**correction, "replace": {}}, {**correction, "replace": {"0": BASE}},
            {**correction, "replace": {"2": "bad"}}, {"tool": "record", "replace": {}, "items": [SOURCE]},
        ]:
            self.assertFalse(r.accept(invalid)["ok"])
            self.assertEqual(r.ledger.facts, {})
        self.assertFalse(r.accept({"tool": "inspect", "record": "n"})["ok"])
        second = r.accept(correction)
        self.assertFalse(second["ok"])  # FOLLOW still refers to j
        self.assertEqual(second["result"]["issues"], [3])
        self.assertFalse(r.accept(correction)["ok"])
        self.assertEqual(r.ledger.facts, {})
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertFalse(r.accept(fix(second, {"3": []}))["ok"])
        self.assertEqual(list(r.ledger.facts), ["n"])

    def test_duplicate_can_be_removed_without_exceeding_capacity_or_replacing_facts(self):
        r = run(example())
        self.assertTrue(r.accept(RECORD)["ok"])
        failed = r.accept({"tool": "record", "items": [SOURCE, BASE]})
        self.assertEqual(r.steps[-1]["reason"], "duplicate_id")
        self.assertTrue(r.accept(fix(failed, {"1": []}))["ok"])
        self.assertEqual(list(r.ledger.facts), ["n", "b"])
        items = [{"id": f"k{i}", "cell": "T1!B2"} for i in range(64)]
        failed = r.accept({"tool": "record", "items": [SOURCE] + items[1:]})
        self.assertFalse(r.accept(fix(failed, {"1": items[:2]}))["ok"])
        self.assertEqual(list(r.ledger.facts), ["n", "b"])
        large = r.accept({"tool": "record", "items": items + [SOURCE]})
        self.assertNotIn("repair", large["result"])

    def test_no_repair_for_external_tools_or_alternate_protocols(self):
        r = run(example())
        for runner, items in [(r, [SOURCE, {"id": "k", "skill": "x", "refs": ["n"]}]),
                              (run(example(), tabular=True), [SOURCE, SOURCE])]:
            event = runner.accept({"tool": "record", "items": items})
            self.assertFalse(event["ok"])
            self.assertNotIn("repair", event["result"])
            self.assertEqual(runner.ledger.facts, {})

    def test_repair_cannot_smuggle_in_skills_or_expand_past_the_request_limit(self):
        r = run(example())
        failed = r.accept(BATCH)
        self.assertIn("技能", r.accept(fix(failed, {"2": {"id": "k", "skill": "x"}}))["result"]["error"])
        text = "s" * 460000
        failed = r.accept({"tool": "record", "items": [{**SOURCE, "extra": text}, SOURCE]})
        oversized = r.accept(fix(failed, {"2": {**SOURCE, "id": "other", "extra": text}}))
        self.assertIn("工具参数过长", oversized["result"]["error"])
        self.assertEqual(r.ledger.facts, {})

    def test_index_errors_have_actionable_positions_without_assuming_membership(self):
        r = engine()
        first = r.accept({"tool": "instances", "plan": {**PLAN, "table": "T7"}})
        self.assertFalse(first["ok"])
        self.assertIn("T1", first["result"]["available"]["tables"])
        self.assertEqual(r.steps[-1]["reason"], "instance_plan")
        row = {"id": "a", "cell": "T1!B2", "field": "asset.count", "targets": ["E100"]}
        event = r.accept({"tool": "record", "items": [row]})
        self.assertEqual(r.steps[-1]["reason"], "index_required")
        self.assertNotIn("repair", event["result"])
        self.assertTrue(r.accept({"tool": "instances", "plan": PLAN})["ok"])
        failed = r.accept({"tool": "record", "items": [row]})
        self.assertEqual(failed["result"]["issues"], [1])
        self.assertEqual(r.steps[-1]["reason"], "invalid_targets")
        self.assertIn("inspect", failed["result"]["hint"])
        found = r.accept({"tool": "inspect", "instance": "X2"})
        target = found["result"]["rows"][0]["id"]
        self.assertTrue(r.accept(fix(failed, {"1": {**row, "targets": [target]}}))["ok"])

    def test_simple_task_does_not_need_a_ticket_or_extra_turns(self):
        r = run(example(), max_turns=3)
        self.assertNotIn("repair", r.context())
        for step in (RECORD, DRAFT, FINISH):
            self.assertTrue(r.accept(step)["ok"])
        self.assertEqual(len(r.steps), 3)
        self.assertNotIn("repair", r.finish()["run"])
