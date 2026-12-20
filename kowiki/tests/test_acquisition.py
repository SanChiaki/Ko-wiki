import contextlib
import io
import json
import shutil
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

import yaml

from kowiki import acquisition, registry
from kowiki.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "dora"


class AcquisitionTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        self.folder = root / "project"
        shutil.copytree(EXAMPLES / "power-cable" / "solution", self.folder)
        self.path = self.folder / "cards" / "cable-reuse.yaml"
        self.card = yaml.safe_load(self.path.read_text(encoding="utf-8"))

    def run_cli(self, *args, expected=0):
        output, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(err):
            code = main(["dora", *args, "--dir", str(self.folder)])
        self.assertEqual(code, expected, err.getvalue())
        return output.getvalue()

    def save(self):
        self.path.write_text(registry.dump(self.card), encoding="utf-8")

    def test_new_default_is_single_ontology_and_markdown(self):
        self.assertEqual(json.loads(self.run_cli("check", "--json"))["problems"], [])
        self.run_cli("merge")
        proposal = self.folder / "proposal"
        onto = yaml.safe_load((proposal / "ontology.yaml").read_text(encoding="utf-8"))
        method = (proposal / "methods/cable-reuse.md").read_text(encoding="utf-8")
        self.assertFalse(list(self.folder.rglob("jobs*.yaml")))
        self.assertFalse({"principles", "decisions", "decision_order", "jobs"} & onto.keys())
        obj = onto["objects"]["CableReuseAssessment"]
        self.assertEqual(obj["role"], "decision")
        self.assertEqual(obj["actions"], ["estimate", "request-review"])
        self.assertEqual(set(obj["functions"]), {"cable-reuse-quantity", "cable-reuse-gap"})
        self.assertEqual(onto["actions"][0]["criteria"], ["cable-reuse-quantity"])
        self.assertNotIn("优先考虑", str(onto))
        for value in ("优先考虑", "不能解释为零", "solution.CableReuseAssessment", "设计需求核算表", "施工风险"):
            self.assertIn(value, method)
        self.run_cli("merge")
        (proposal / "report.md").write_text("人工意见", encoding="utf-8")
        self.run_cli("merge", expected=2)
        self.assertEqual((proposal / "report.md").read_text(encoding="utf-8"), "人工意见")

    def test_pending_card_cannot_seed_definition(self):
        self.card["status"] = "interviewing"
        self.save()
        files = acquisition.propose(self.folder)
        self.assertNotIn("methods/cable-reuse.md", files)
        self.assertNotIn("CableReuseAssessment", files["ontology.yaml"])
        self.card["status"] = "confirmed"
        self.card["relations"][0].pop("verdict")
        self.save()
        self.run_cli("merge", expected=2)
        self.assertFalse((self.folder / "proposal").exists())

    def test_calculated_inputs_and_return_must_be_defined(self):
        for change in ({"result_inputs": ["missing"]}, {"returns": "missing"}):
            self.card["relations"][1].update(change)
            self.save()
            result = json.loads(self.run_cli("check", expected=1))
            self.assertIn("card-result-ref", {p["code"] for p in result["problems"]})
            self.card = yaml.safe_load((EXAMPLES / "power-cable/solution/cards/cable-reuse.yaml").read_text())

    def test_conditions_do_not_collapse_and_ids_survive_other_insertions(self):
        rel = self.card["relations"][0]
        del rel["id"]
        rel["applies_when"] = {"区域": "北"}
        other = deepcopy(rel)
        other["applies_when"] = {"区域": "南"}
        self.card["relations"].append(other)
        self.card["actions"][0]["requires"] = [rel["statement"]]
        self.save()
        onto = yaml.safe_load(acquisition.propose(self.folder)["ontology.yaml"])
        self.assertIn("不唯一", str(onto["review_required"]))
        ids = {f["id"] for f in onto["functions"]}
        self.assertEqual(len(ids), 3)
        regions = {f["applies_when"]["区域"] for f in onto["functions"] if f["kind"] == "check"}
        self.assertEqual(regions, {"北", "南"})
        self.card["relations"].insert(0, {**other, "statement": "另一个条件"})
        self.save()
        after = yaml.safe_load(acquisition.propose(self.folder)["ontology.yaml"])
        self.assertTrue(ids < {f["id"] for f in after["functions"]})

    def test_simulation_cannot_be_released(self):
        self.card["simulation_only"] = True
        self.save()
        files = acquisition.propose(self.folder)
        self.assertIn("模拟访谈", files["report.md"])
        self.assertIn("review_required", files["methods/cable-reuse.md"])

    def test_invalid_inputs_do_not_modify_project(self):
        for bad in ("relations: 1", "actions: [{requires: 123}]", "id: abc\nid: xyz", "[]"):
            self.path.write_text(bad, encoding="utf-8")
            self.run_cli("merge", expected=2)
            self.assertFalse((self.folder / "proposal").exists())

    def test_bad_shapes_produce_diagnostics_instead_of_python_exceptions(self):
        for broken in ("objects: {resource: {properties: []}}", "links: [a]", "functions: [a]",
                       "imports: false", "objects: {resource: 1}"):
            (self.folder / "ontology.yaml").write_text(broken, encoding="utf-8")
            self.run_cli("merge", expected=2)
            self.assertFalse(json.loads(self.run_cli("check", "--json", expected=1))["ok"])
        (self.folder / "ontology.yaml").unlink()
        self.card["actions"][0]["requires"] = [{}]
        self.save()
        self.run_cli("merge", expected=2)
        self.assertFalse((self.folder / "proposal").exists())

    def test_upstream_evidence_is_a_link_and_not_a_schedule(self):
        other = deepcopy(self.card)
        other.update(id="downstream", object_type="Downstream", impacts=[],
                     actions=[], relations=[], depends_on=[{"card": "cable-reuse", "takes": "电源线工程量估算"}])
        (self.path.parent / "downstream.yaml").write_text(registry.dump(other), encoding="utf-8")
        onto = yaml.safe_load(acquisition.propose(self.folder)["ontology.yaml"])
        link, = [item for item in onto["links"] if item["name"] == "uses_result"]
        self.assertEqual((link["from"], link["to"]), ("Downstream", "CableReuseAssessment"))
        self.assertNotIn("decision_order", onto)
