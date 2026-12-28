"""Explanations are optional observations of a frozen scene. Never clear or add a review condition."""

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from kowiki.agent import impact
from kowiki.agent.definition import encode
from kowiki.agent.runtime import Run
from kowiki.tests.test_bound_delivery import SPEC, runner, draft, INSPECT, DONE
from kowiki.tests.test_delivery_budget import example, run, DRAFT, FINISH
from kowiki.tests.test_delivery_diagnostics import arguments, execute
from kowiki.tests.test_record_repair import SOURCE, BASE, BAD


GAP = {"id": "private_gap", "statement": "缺一项材料", "state": "pending", "why": "本次未提供"}
RECORD = {"tool": "record", "items": [
    SOURCE, GAP, {**BASE, "refs": ["n", GAP["id"]]},
    {**BAD, "refs": ["b"], "state": "pending"},
    {**BASE, "id": "other", "state": "outside"},
    {**BASE, "id": "standalone", "state": "pending"},
    {**BASE, "id": "known"},
]}
PAGE = deepcopy(DRAFT)
PAGE["pages"][0]["items"][0].update(text="{{j}}", refs=["j"])


class DeliveryImpact(TestCase):
    def test_local_inherited_and_mixed_are_separate_without_changing_review_or_facts(self):
        r = run(example())
        for action in (RECORD, PAGE, FINISH):
            event = r.accept(action)
            self.assertTrue(event["ok"], str(event)[:200])
        output = r.finish()
        before = deepcopy(output)
        info = impact.explain(output["view"], r.graph)
        self.assertEqual(output, before)
        self.assertEqual(info["pendingCauses"], r.diagnostics()["pendingCauses"])
        self.assertEqual(info["pendingCauses"]["judgments"], {"upstream": 1, "mixed": 1, "outside": 1, "local": 1})
        self.assertEqual(info["referenced"], 4)
        self.assertEqual(info["unreferenced"], 3)
        records = info["records"]
        self.assertEqual(records["j"]["pending"], {"cause": "mixed", "via": ["b"]})
        self.assertEqual(records["b"]["pending"], {"cause": "upstream", "via": ["private_gap"]})
        self.assertEqual(records["private_gap"]["pending"], {"cause": "local", "via": []})
        self.assertEqual(records["other"]["pending"]["cause"], "outside")
        self.assertIsNone(records["known"]["pending"])
        self.assertEqual(records["j"]["directPages"], [1])
        self.assertEqual(records["private_gap"]["directPages"], [])
        self.assertEqual(records["private_gap"]["pages"], [1])
        self.assertEqual(records["known"]["pages"], [])
        self.assertNotIn("private_gap", encode(r.diagnostics()))

    def test_legacy_ambiguity_and_inactive_parents_are_not_treated_as_proof(self):
        r = run(example())
        for action in (RECORD, PAGE):
            self.assertTrue(r.accept(action)["ok"])
        legacy = deepcopy(r.view)
        for row in legacy["facts"].values():
            row.pop("localState", None)
        entries = impact.explain(legacy, r.graph)["records"]
        self.assertEqual(entries["j"]["pending"]["cause"], "unknown")
        self.assertEqual(entries["b"]["pending"]["cause"], "unknown")
        self.assertEqual(entries["j"]["prerequisites"]["base"], [{"record": "b", "ids": "unspecified"}])
        legacy["facts"]["b"]["supersededBy"] = "known"
        info = impact.explain(legacy, r.graph)
        self.assertEqual(info["pendingCauses"]["inactive"], 1)
        self.assertNotIn("b", info["records"])
        self.assertEqual(info["records"]["private_gap"]["pages"], [])
        self.assertEqual(info["referenced"], 1)
        self.assertEqual(info["records"]["j"]["pending"], {"cause": "unknown", "via": []})
        self.assertEqual(info["records"]["j"]["prerequisites"]["base"], [])

    def test_non_canvas_fields_are_counted_as_projected_even_when_not_visible(self):
        spec = deepcopy(SPEC)
        del spec["outputs"]["pptx"]
        r = runner(spec)
        for action in (draft(r), *INSPECT[:2], DONE):
            self.assertTrue(r.accept(action)["ok"])
        result = r.finish()
        audit = result["review"]["fileCheck"]
        info = impact.explain(result["view"], r.graph, projected=audit["projectedRecords"])
        self.assertEqual(info["referenced"], len(result["review"]["active"]))
        blank = next(k for k in audit["projectedRecords"] if result["view"]["facts"][k]["pending"])
        self.assertTrue(info["records"][blank]["projected"])
        self.assertEqual(info["records"][blank]["pages"], [])

    def test_different_identifiers_and_project_rules_do_not_introduce_a_new_gate(self):
        spec = example()
        r = Run(spec, [("x.csv", b"code,value\np,2\nq,7")], "test", pin=spec["digest"])
        plan = {"object": "ticket", "table": "T1", "key": "A"}
        self.assertTrue(r.accept({"tool": "instances", "plan": plan})["ok"])
        a, b = r.ledger.instances["entities"]
        event = r.accept({"tool": "record", "items": [
            SOURCE, {**BASE, "targets": [a]},
            {**BAD, "refs": ["b"], "targets": [b]},
            {**BAD, "id": "global", "refs": ["b"], "targets": []},
        ]})
        self.assertTrue(event["ok"], event)
        for action in (PAGE, FINISH):
            self.assertTrue(r.accept(action)["ok"])
        info = impact.explain(r.view, r.graph)
        self.assertEqual(info["records"]["j"]["prerequisites"]["base"][0]["ids"], "differentIds")
        self.assertEqual(info["records"]["global"]["prerequisites"]["base"][0]["ids"], "projectInvolved")
        self.assertFalse(r.ledger.facts["j"]["pending"])

    def test_cli_explains_the_verified_scene_only_on_request_even_when_incomplete(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            code, _, reason = execute(arguments(root), RECORD, PAGE, {**FINISH, "incomplete": True})
            self.assertEqual(code, 1, reason)
            args = ["verify", "--agent", str(root / "spec.json"), "--pin", example()["digest"],
                    "--dir", str(root / "out")]
            plain, frames, reason = execute(args)
            self.assertEqual(plain, 1, reason)
            code, details, reason = execute(args + ["--explain"])
            self.assertEqual(code, plain, reason)
            data = details[0].pop("impact")
            self.assertEqual(frames, details)
            self.assertEqual(data["records"]["j"]["pending"]["cause"], "mixed")
            self.assertNotIn("private_value", encode(data))
