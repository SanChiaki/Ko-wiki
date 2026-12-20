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

    def legacy(self):
        self.path.unlink()
        for name in ("power-check", "cabinet-reuse", "ontology", "jobs"):
            folder = self.folder if name in ("ontology", "jobs") else self.path.parent
            shutil.copy(EXAMPLES / f"example-{name}.yaml", folder / f"{name}.yaml")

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

    def test_legacy_migration_is_non_destructive_and_blocked_on_conflicts(self):
        self.legacy()
        jobs_file = self.folder / "jobs.yaml"
        jobs = yaml.safe_load(jobs_file.read_text(encoding="utf-8"))
        jobs.update(version=8, annotation="保留旧版本的例外")
        jobs["decisions"][1]["why"]["goal"] = "另一个目标"
        jobs_file.write_text(registry.dump(jobs), encoding="utf-8")
        before = {p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}
        report = json.loads(self.run_cli("migrate", "--json"))
        self.assertTrue(report["preview"])
        self.assertIn("旧 jobs.yaml 版本 8", report["report"])
        self.assertEqual({p: p.read_bytes() for p in self.folder.rglob("*") if p.is_file()}, before)
        target = self.folder / "v2"
        self.run_cli("migrate", "--out", str(target))
        review = yaml.safe_load((target / "review.yaml").read_text(encoding="utf-8"))
        self.assertEqual(review["inputs"]["jobs"], jobs)
        self.assertIn("另一个目标", (target / "methods/power-check.md").read_text(encoding="utf-8"))
        self.assertIn("默认能利旧就利旧", (target / "methods/cabinet-reuse.md").read_text(encoding="utf-8"))
        self.assertIn("室外柜", str(review["confirmed"]))
        onto = yaml.safe_load((target / "ontology.yaml").read_text(encoding="utf-8"))
        self.assertNotIn("project", [f["level"] for f in onto["functions"]])
        self.assertIn("逐路核对", (target / "project-notes.md").read_text(encoding="utf-8"))
        fixed = next(f for f in onto["functions"] if f["source"]["verdict"] == "fixed")
        for key in ("was", "ref", "note", "card", "revision", "item", "confirmed_by", "confirmed_on"):
            self.assertTrue(fixed["source"][key])
        self.assertIn("8 年", fixed["source"]["was"])
        self.assertIn("5 年", fixed["statement"])
        for path in ("ontology.yaml", "methods/power-check.md"):
            with self.assertRaisesRegex(ValueError, "review_required"):
                registry.publish(self.folder, target / path, "1.0.0", "reviewer")
        self.assertTrue(all(p.read_bytes() == content for p, content in before.items()))

    def test_old_export_stays_available_and_no_card_migration_preserves_old_text(self):
        self.legacy()
        self.run_cli("merge")
        self.assertTrue((self.folder / "jobs.draft.yaml").is_file())
        shutil.rmtree(self.folder / "cards")
        files = acquisition.propose(self.folder)
        self.assertIn("空开分配表", files["methods/cabinet-reuse.md"])
        self.assertIn("只有旧定义", files["report.md"])
        self.assertIn("review_required", files["ontology.yaml"])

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
