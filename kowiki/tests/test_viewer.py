"""Exercise the read-only explorer with the same fixtures as the host and CLI."""
import base64
import contextlib
import hashlib
import io
import json
import re
import tempfile
import unittest
from pathlib import Path

from examples import delivery, ontology_view, power_cable
from kowiki import decisions, evaluation, learning, registry, viewer
from kowiki.cli import main
from kowiki.sources import fingerprint, read_mapping


class ExplorerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def cable(self, **options):
        return viewer.project_view(self.root, self.root / "registry", lock="baseline", **options)

    def test_default_is_only_the_selected_definitions(self):
        power_cable.run(self.root)
        data = self.cable()
        self.assertFalse(data["records"])
        self.assertNotIn("project", data)
        self.assertNotIn("approved-2", viewer.render(data))
        self.assertNotIn("核实!D2", viewer.render(data))
        self.assertEqual(data["modules"], {"infrastructure": "1.0.0", "solution": "1.0.0"})
        self.assertEqual(data["objects"]["solution.CableReuseAssessment"]["label"], "电源线利旧评估")
        self.assertIn("solution.cable-reuse", data["methods"])
        fn = data["functions"]["solution.cable-reuse-gap"]
        self.assertEqual(fn["reads"], ["solution.SolutionItem.required_quantity",
                                        "solution.CableReuseAssessment.reuse_quantity"])
        self.assertEqual(fn["returns"], "solution.CableReuseAssessment.new_quantity")
        self.assertEqual(data["actions"]["solution.estimate"]["criteria"], ["solution.cable-reuse-quantity"])
        inputs = [l for l in data["links"].values() if l.get("role") == "input"]
        self.assertTrue(inputs)
        self.assertEqual({l["from"] for l in inputs}, {"solution.CableReuseAssessment"})

    def test_record_history_is_scoped_to_project_and_lock(self):
        power_cable.run(self.root)
        registry.lock_project(self.root, self.root / "registry", "other", ["solution@1.0.0"],
                              ["solution.cable-reuse@1.0.0"])
        draft = read_mapping(power_cable.EXAMPLE / "draft.yaml")
        for project, lock in [("OTHER", "baseline"), ("DEMO", "other")]:
            decisions.append(self.root, self.root / "registry", project,
                             dict(draft, id="private", lock=lock, rationale="never-in-this-view"))
        data = self.cable(project="DEMO")
        rows = {r["id"]: r for r in data["records"]}
        self.assertEqual(len(rows), 3)
        self.assertEqual(rows["approved-2"]["supersedes"], "approved-1")
        self.assertEqual(rows["approved-1"]["state"], "retired")
        self.assertEqual(rows["approved-2"]["state"], "current")
        self.assertEqual(rows["approved-2"]["evidence"][2]["location"], "核实!D2")
        self.assertEqual(rows["approved-2"]["action"], "solution.estimate")
        self.assertNotIn("never-in-this-view", viewer.render(data))
        with self.assertRaisesRegex(ValueError, "没有决策记录"):
            self.cable(project="missing")

    def test_stale_is_inspectable_but_never_reactivated(self):
        power_cable.run(self.root)
        draft = read_mapping(power_cable.EXAMPLE / "draft.yaml")
        child = dict(draft, id="child", scope={"kind": "scenario", "id": "T2"}, premises=["approved-1"])
        invalid = dict(child, id="malformed", evidence=[], rationale="bad-data")
        path = self.root / "records" / "dependencies.yaml"
        path.write_text(registry.dump({"project": "DEMO", "records": [child, invalid]}), encoding="utf-8")
        data = self.cable(project="DEMO")
        rows = {r["id"]: r for r in data["records"]}
        self.assertEqual(rows["child"]["state"], "stale")
        self.assertEqual(rows["child"]["premises"], ["approved-1"])
        self.assertNotIn("malformed", rows)
        self.assertNotIn("bad-data", viewer.render(data))
        self.assertTrue(data["warnings"])
        book = decisions.Book(self.root, self.root / "registry")
        self.assertFalse(book.current(("DEMO", "child")))
        self.assertIn(("DEMO", "child"), book.invalid)

    def test_cannot_show_history_or_answer_key_as_definitions(self):
        delivery.run(self.root)
        folder = self.root / "study"
        data = viewer.project_view(folder, candidate="first")
        rendered = viewer.render(data)
        self.assertNotIn("当时的 A 批次", rendered)
        self.assertNotIn("report@1", rendered)
        self.assertNotIn("scan@2", rendered)
        self.assertFalse(data["records"])
        self.assertEqual(data["questions"]["stock.counted"]["query"]["field"], "编号")
        with self.assertRaisesRegex(ValueError, "项目和版本锁"):
            viewer.project_view(folder, candidate="first", project="sample")
        app = learning.select(folder, candidate="first")
        case = read_mapping(delivery.FIXTURE / "case.yaml")
        expected = read_mapping(delivery.FIXTURE / "expected.yaml")
        expected["items"]["first"]["value"] = "answer-key-must-not-leak"
        evaluation.evaluate(folder, None, app, case, expected, "private-model-name", save="wrong")
        data = viewer.project_view(folder, candidate="first", run="wrong")
        rendered = viewer.render(data)
        self.assertNotIn("answer-key-must-not-leak", rendered)
        self.assertNotIn("private-model-name", rendered)
        first, second = data["records"]
        self.assertEqual(first["result"], {"本次结果": 1})
        self.assertEqual(first["sections"], ["盘点概览", "复核清单"])
        self.assertEqual(second["result"], {"本次结果": 3})
        evidence, = second["evidence"]
        self.assertEqual(evidence["matched"], 3)
        self.assertEqual(evidence["ref"], "scan@2")
        self.assertEqual(evidence["query"]["op"], "distinct")
        self.assertNotIn("rows", evidence)

    def test_replay_rechecks_source_bindings_and_selection(self):
        delivery.run(self.root)
        folder = self.root / "study"
        path = folder / "runs" / "holdout.yaml"
        envelope = read_mapping(path)
        run = envelope["run"]
        run["view"]["items"]["first"]["value"] = 99
        path.write_text(registry.dump(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已变化"):
            viewer.project_view(folder, candidate="first", run="holdout")
        envelope["sha256"] = fingerprint(run)
        path.write_text(registry.dump(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "依据或结果"):
            viewer.project_view(folder, candidate="first", run="holdout")
        run["view"]["selection"]["candidate"] = "different"
        envelope["sha256"] = fingerprint(run)
        path.write_text(registry.dump(envelope), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "当前选择"):
            viewer.project_view(folder, candidate="first", run="holdout")

    def test_supporting_amounts_keep_their_trace_and_pending_has_no_result(self):
        delivery.run(self.root)
        folder = self.root / "study"
        app = learning.select(folder, candidate="first")
        case = read_mapping(delivery.FIXTURE / "case.yaml")
        case["items"]["first"]["supports"] = "second"
        case["items"]["second"] = {"question": "counted", "scope": "batch:B", "pending": "范围未明确"}
        expected = read_mapping(delivery.FIXTURE / "expected.yaml")
        evaluation.evaluate(folder, None, app, case, expected, "test-only", save="support")
        data = viewer.project_view(folder, candidate="first", run="support")
        row, = data["records"]
        self.assertEqual(row["state"], "pending")
        self.assertEqual(row["rationale"], "范围未明确")
        self.assertNotIn("result", row)
        evidence, = row["evidence"]
        self.assertEqual(evidence["value"], 1)
        self.assertEqual(evidence["scope"], "batch:A")
        self.assertEqual(evidence["column"], "B")
        self.assertEqual(evidence["ref"], "scan@2")

    def test_generated_html_keeps_user_text_inert_and_renderer_hash_exact(self):
        payload = '</script><img src="file:///bad" onerror="alert(1)"> & \u2028'
        content = viewer.render({"title": payload})
        self.assertNotIn("<img", content)
        self.assertEqual(content.count("</script>"), 2)
        self.assertIn("default-src 'none'", content)
        data = re.search(r'id="snapshot">(.*?)</script>', content, re.DOTALL)[1]
        self.assertEqual(json.loads(data)["title"], payload)
        script = re.search(r"<script>(.*?)</script>", content, re.DOTALL)[1]
        sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        self.assertIn("script-src 'sha256-" + sha + "'", content)
        self.assertNotIn("unsafe-eval", content)
        self.assertNotIn("script src=", content)

    def test_cli_writes_once_and_requires_explicit_inputs(self):
        power_cable.run(self.root)
        destination = self.root / "out" / "browse.html"
        args = ["ontology", "view", "--dir", str(self.root), "--lock", "baseline",
                "--registry", str(self.root / "registry"), "--out", str(destination)]
        with contextlib.redirect_stdout(io.StringIO()) as output:
            self.assertEqual(main(args), 0)
        self.assertEqual(json.loads(output.getvalue())["records"], 0)
        first = destination.read_bytes()
        with contextlib.redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([*args, "--project", "DEMO"]), 2)
            self.assertIn("不能覆盖", err.getvalue())
            with self.assertRaises(SystemExit):
                main([*args, "--run", "holdout", "--project", "DEMO"])
        self.assertEqual(destination.read_bytes(), first)
        with self.assertRaisesRegex(ValueError, "html"):
            viewer.write(self.root / "bad.txt", self.cable())
        with self.assertRaisesRegex(ValueError, "registry"):
            viewer.project_view(self.root, lock="baseline")

    def test_demo_conditions_never_overwrite_the_snapshot(self):
        data = ontology_view.demo()
        current, = [r for r in data["records"] if r["state"] == "current"]
        reserve, denied, unknown = data["trials"]
        self.assertEqual(current["result"]["new_quantity"], 2)
        self.assertEqual(current["evidence"][-1]["value"], "允许")
        self.assertEqual(reserve["result"]["new_quantity"], 3)
        self.assertEqual(denied["result"]["new_quantity"], 6)
        self.assertFalse(unknown["result"])
        self.assertEqual(unknown["action"], "solution.request-review")
        self.assertNotIn("working", unknown)
        self.assertTrue(all(r["state"] == "trial" and "reviewed_by" not in r for r in data["trials"]))
