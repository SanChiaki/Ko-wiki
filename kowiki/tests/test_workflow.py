import contextlib
import io
import json
import subprocess
import sys
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from examples.delivery import FIXTURE, run
from kowiki import delivery, evaluation, learning, registry
from kowiki.cli import main
from kowiki.decisions import append
from kowiki.runtime import Host
from kowiki.sources import Sources, read_mapping


class Project(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.folder, self.repo = self.root / "study", self.root / "published"
        learning.init(self.folder, "sample", "核对清单", "stock")
        self.src = Sources(self.folder)
        self.src.add(FIXTURE / "before.csv", "scan@1", "input")
        self.src.add(FIXTURE / "history.txt", "report@1", "history")
        self.draft = read_mapping(FIXTURE / "draft.yaml")
        self.case = read_mapping(FIXTURE / "case.yaml")
        self.expected = read_mapping(FIXTURE / "expected.yaml")

    def freeze(self, name="v1"):
        (self.folder / "draft.yaml").write_text(registry.dump(self.draft), encoding="utf-8")
        result = learning.check(self.folder, self.repo, freeze=name)
        self.app = learning.select(self.folder, self.repo, candidate=name)
        return result

    def new_input(self):
        self.src.add(FIXTURE / "after.csv", "scan@2", "input")

    def assess(self, name="test", against=None):
        return evaluation.evaluate(self.folder, self.repo, self.app, self.case, self.expected, "offline/1",
                                   save=name, against=against)

    def publish(self, name="test", candidate="v1", version="1.0.0"):
        return learning.publish(self.folder, self.repo, candidate, name, version, "test-fixture")

    def lock(self, version="1.0.0", name="base"):
        registry.lock_project(self.folder, self.repo, name, ["stock@" + version], [])
        self.app = learning.select(self.folder, self.repo, lock=name)

    def view(self, **options):
        return delivery.apply(self.folder, self.repo, self.app, self.case, **options)

    def cli(self, *args, code=0):
        stdout, stderr = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            status = main([str(arg) for arg in args])
        self.assertEqual(status, code, stderr.getvalue())
        return json.loads(stdout.getvalue()) if stdout.getvalue() else stderr.getvalue()


class LearningTests(Project):
    def test_init_is_blank_and_brief_discloses_no_answers(self):
        result = learning.check(self.folder)
        self.assertFalse(result["complete"])
        self.assertEqual(result["questions"], 0)
        task = learning.brief(self.folder)
        self.assertIn("核对清单", task)
        self.assertIn("report@1", task)
        self.assertNotIn("2 件", task)
        self.assertNotIn("电源线", task)
        with self.assertRaises(ValueError):
            learning.init(self.folder, "P", "another")
        with self.assertRaises(ValueError):
            learning.check(self.folder, freeze="empty")
        self.assertFalse((self.folder / "candidates").exists())

    def test_default_route_does_not_load_wiki_or_dora(self):
        script = """import sys
from kowiki.cli import main
main(['init', sys.argv[1], '--project', 'other', '--goal', 'new'])
assert not any(k.startswith('kowiki.wiki') or k.startswith('kowiki.dora') for k in sys.modules)
"""
        path = self.root / "other"
        subprocess.run([sys.executable, "-c", script, str(path)], capture_output=True, check=True)
        self.assertEqual({f.name for f in path.iterdir()}, {"project.yaml", "draft.yaml"})

    def test_evidence_is_checked_including_disconfirming_examples(self):
        self.draft["findings"][0]["counterevidence"][0]["value"] = "wrong"
        with self.assertRaisesRegex(ValueError, "原值不一致"):
            self.freeze()
        self.assertFalse((self.folder / "candidates").exists())

    def test_unknowns_allow_trials_but_cannot_be_published(self):
        self.draft["findings"][0]["basis"] = "hypothesis"
        report = self.freeze()
        self.assertTrue(report["complete"])
        self.assertIn("hypothesis", report["release_blockers"][0])
        self.new_input()
        self.assertTrue(self.assess()["ok"])
        with self.assertRaisesRegex(ValueError, "hypothesis"):
            self.publish()

    def test_wrong_role_and_bad_query_create_specific_diagnostics(self):
        self.draft["ontology"]["objects"]["Batch"]["properties"]["total"]["role"] = "decision"
        self.draft["mappings"]["total"]["where"] = {"批次": 123}
        report = self.freeze()
        self.assertEqual(len(report["release_blockers"]), 2)
        self.assertIn("类型不符", report["mapping_checks"]["total"]["error"])
        self.assertIn("属性", report["release_blockers"][0])

    def test_guard_missing_questions_bad_bindings_types_and_unit(self):
        start = deepcopy(self.draft)
        for key, change in [("findings", []), ("questions", {}), ("guidance", {"rules": []})]:
            self.draft = {**start, key: change}
            with self.subTest(key=key), self.assertRaises(ValueError):
                self.freeze()
        for change in ({"object": "Unknown"}, {"mapping": "unknown"}, {"answer": "incorrect"}):
            self.draft = deepcopy(start)
            self.draft["questions"]["counted"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.freeze()
        self.draft = deepcopy(start)
        self.draft["mappings"]["total"]["unit"] = "箱"
        with self.assertRaisesRegex(ValueError, "单位"):
            self.freeze()

    def test_immutable_candidate_pins_import_and_hides_project_evidence(self):
        dep = self.root / "dep.yaml"
        dep.write_text("module: shared\nobjects: {Identity: {}}")
        path = registry.publish(self.repo, dep, "1.0.0", "R")
        self.draft["ontology"]["imports"] = {"shared": "1.0.0"}
        self.draft["ontology"]["objects"]["Batch"]["is_a"] = "shared.Identity"
        self.freeze()
        self.assertNotIn("report@1", str(self.app.context()))
        self.assertNotIn("findings", self.app.context())
        self.assertIn("shared", self.app.context()["ontology"])
        with self.assertRaises(ValueError):
            self.freeze()
        path.write_text(path.read_text() + "\n")
        with self.assertRaisesRegex(ValueError, "依赖"):
            learning.select(self.folder, self.repo, candidate="v1")

    def test_tampering_with_candidate_or_historical_evidence_stops_release(self):
        self.freeze()
        self.new_input()
        self.assess()
        original = self.src.metadata("report@1")
        path = self.folder / "sources/blobs" / original["sha256"]
        path.write_text("changed")
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            self.publish()
        path = self.folder / "candidates/v1.yaml"
        path.write_text(path.read_text().replace("InventoryReport", "X"))
        with self.assertRaisesRegex(ValueError, "候选快照"):
            learning.select(self.folder, candidate="v1")


class DeliveryTests(Project):
    def setUp(self):
        super().setUp()
        self.freeze()
        self.new_input()

    def test_try_without_lock_and_reuse_one_result(self):
        draft = self.view()
        self.assertFalse(draft["ready"])
        with self.assertRaises(ValueError):
            self.view(strict=True)
        self.assertEqual(draft["items"]["first"]["trace"]["column"], "B")
        self.assertEqual(draft["items"]["second"]["value"], 3)
        self.assertEqual(delivery.markdown(draft, self.app).count("1件"), 2)
        self.assertTrue(self.assess()["ok"])
        release = self.publish()
        self.assertFalse((self.folder / "locks").exists())
        self.assertNotIn("report@1", release.read_text())
        self.assertNotIn("A01", release.read_text())
        self.assertNotIn("findings", release.read_text())
        self.lock()
        self.assertTrue(self.view(strict=True)["ready"])
        with self.assertRaisesRegex(ValueError, "learn publish"):
            registry.publish(self.repo, release, "1.0.1", "R")

    def test_wrong_scope_mapping_history_and_duplicate_are_rejected(self):
        original = deepcopy(self.case)
        for change in ({"scope": "project:wrong"}, {"scope": "batch:B"}, {"question": "unknown"},
                       {"mapping": "missing"}, {"proposal": 22}, {"manual_override": 10}):
            self.case = deepcopy(original)
            self.case["items"]["first"].update(change)
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.view()
        self.case = deepcopy(original)
        self.case["inputs"]["extra"] = "report@1"
        with self.assertRaisesRegex(ValueError, "历史"):
            self.view()
        self.case = deepcopy(original)
        self.case["sections"] = {"仅一项": ["first"]}
        with self.assertRaisesRegex(ValueError, "未引用"):
            self.view()

    def test_pending_is_testable_and_blocks_publication(self):
        self.case["items"]["first"] = {"question": "counted", "scope": "batch:A", "pending": "缺少身份信息"}
        self.expected["items"]["first"] = {"question": "counted", "scope": "batch:A", "pending": True}
        results = self.assess()
        self.assertTrue(results["ok"])
        self.assertEqual(results["pending"], ["first"])
        with self.assertRaisesRegex(ValueError, "待核"):
            self.publish()

    def test_missing_or_extraneous_results_and_false_instead_of_one(self):
        self.expected["items"]["first"]["value"] = True
        self.expected["items"]["extra"] = self.expected["items"].pop("second")
        result = self.assess()
        self.assertFalse(result["ok"])
        self.assertEqual(result["problems"], {"first": ["value"], "extra": ["missing"], "second": ["unexpected"]})
        with self.assertRaisesRegex(ValueError, "回放"):
            self.publish()
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            self.assess()

    def test_comparison_tracks_changed_evidence_in_every_section(self):
        self.assess()
        self.case["inputs"]["scan"] = "scan@1"
        diff = self.assess("different", against="test")
        self.assertFalse(diff["ok"])
        self.assertEqual(set(diff["changes"]["affected_sections"]), {"盘点概览", "复核清单"})
        self.assertEqual(diff["changes"]["items"]["first"], ["trace", "value"])
        self.assertIn("scan", diff["changes"]["inputs"])

    def test_proof_is_bound_to_candidate_inputs_and_untested_mappings(self):
        self.assess()
        self.draft["mappings"]["unused"] = self.draft["mappings"]["total"]
        self.freeze("v2")
        with self.assertRaisesRegex(ValueError, "这个候选"):
            self.publish(candidate="v2")
        result = self.assess("v2-test")
        self.assertTrue(result["ok"])
        self.assertEqual(result["untested_mappings"], ["unused"])
        with self.assertRaisesRegex(ValueError, "尚未回放"):
            self.publish("v2-test", candidate="v2")
        target = self.folder / "sources/blobs" / self.src.metadata("scan@2")["sha256"]
        target.write_text("changed")
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            self.publish()

    def test_cannot_rewrite_a_report_or_pass_after_editing_the_view(self):
        self.assess()
        path = self.folder / "runs/test.yaml"
        original = read_mapping(path)
        original["run"]["view"]["items"]["first"]["value"] = 17
        path.write_text(registry.dump(original))
        with self.assertRaisesRegex(ValueError, "快照"):
            self.publish()
        from kowiki.sources import fingerprint
        original["sha256"] = fingerprint(original["run"])
        path.write_text(registry.dump(original))
        with self.assertRaisesRegex(ValueError, "回放与冻结"):
            self.publish()

    def test_new_release_never_silently_moves_a_project(self):
        self.assess()
        self.publish()
        self.lock()
        old = self.app.context()
        self.draft["guidance"] = "更新说明"
        self.freeze("v2")
        self.assess("new")
        self.publish("new", "v2", "1.1.0")
        self.assertEqual(old, learning.select(self.folder, self.repo, lock="base").context())
        self.lock("1.1.0", "update")
        self.assertEqual(self.app.context()["guidance"], "更新说明")

    def test_clean_handoff_to_different_project(self):
        result = run(self.root / "demo")
        self.assertTrue(result["ready"])
        self.assertEqual(result["counts"], {"first": 1, "second": 3})
        self.assertNotIn("scan@1", result["review"])
        self.assertNotIn("report@1", result["review"])

    def test_historical_probe_must_match_original_even_after_new_input(self):
        self.draft["mappings"]["total"]["where"] = {"状态": "已确认"}
        # Bind the probe to a unique historical input and replay against a different one.
        self.src.add(FIXTURE / "before.csv", "sample@1", "input")
        self.draft["mappings"]["total"]["input"] = "sample"
        self.freeze("base")
        self.case["inputs"] = {"sample": "scan@2"}
        for row in self.expected["items"].values():
            row["value"] = 4
        self.assertTrue(self.assess()["ok"])
        path = self.folder / "sources/sample@1.yaml"
        path.write_text(path.read_text().replace("role: input", "role: history"))
        with self.assertRaisesRegex(ValueError, "原资料已变化"):
            self.publish(candidate="base")

    def test_cli_end_to_end(self):
        path = self.root / "copy.md"
        common = ["--dir", self.folder, "--candidate", "v1"]
        self.assertIn("guidance", self.cli("learn", "context", *common))
        args = [*common, "--case", FIXTURE / "case.yaml"]
        self.assertFalse(self.cli("apply", *args, "--out", path)["ready"])
        self.assertTrue(path.is_file())
        self.assertIn("不能覆盖", self.cli("apply", *args, "--out", path, code=2))
        result = self.cli("evaluate", *args, "--expected", FIXTURE / "expected.yaml",
                          "--save", "cli", "--model", "fixture")
        self.assertTrue(result["ok"])
        self.cli("learn", "publish", *common, "--registry", self.repo, "--evaluation", "cli",
                 "--approved-by", "test", "--version", "1.0.0")
        self.cli("ontology", "lock", "stock@1.0.0", "--lock", "selected", "--dir", self.folder, "--registry", self.repo)
        report = self.cli("apply", "--case", FIXTURE / "case.yaml", "--dir", self.folder,
                          "--lock", "selected", "--registry", self.repo, "--strict")
        self.assertTrue(report["ready"])


class MixedResultsTests(Project):
    def setUp(self):
        super().setUp()
        self.draft["ontology"]["objects"]["Review"] = {
            "role": "decision", "properties": {"choice": {"type": "string", "required": True}}}
        self.draft["questions"]["review"] = {"question": "是否补查？", "acceptance": "明确理由",
                                             "object": "Review", "scope": "project"}
        self.draft["findings"].append({"question": "review", "basis": "observed", "answer": "按编号核对",
                                      "evidence": [{"ref": "report@1", "location": "line:2", "quote": "编号"}]})
        self.freeze()
        self.new_input()
        self.cite = {"ref": "scan", "location": "data!A3", "header": "状态", "value": "待核"}
        self.question = {"question": "review", "scope": "project:sample"}
        self.case["items"]["review"] = {**self.question, "proposal": {"choice": "补查"},
                                        "rationale": "有待核项目", "evidence": [self.cite]}
        self.case["sections"]["复核清单"].append("review")
        self.expected["items"]["review"] = {**self.question, "value": {"choice": "补查"}}

    def test_replay_compares_proposals_without_approving_them(self):
        self.assertEqual(self.assess()["proposals"], ["review"])
        self.publish()
        self.lock()
        self.assertFalse(self.view()["ready"])
        with self.assertRaisesRegex(ValueError, "严格检查"):
            self.view(strict=True)

    def test_report_all_wrong_cell_types_without_auto_conversion(self):
        self.case["items"]["review"]["evidence"] = [
            {"ref": "scan", "location": "data!A3", "value": 0},
            {"ref": "scan", "location": "data!B2", "value": None}]
        with self.assertRaises(ValueError) as failure:
            self.view()
        self.assertIn("data!A3", str(failure.exception))
        self.assertIn("data!B2", str(failure.exception))
        self.assertIn("NoneType", str(failure.exception))

    def test_support_change_identifies_conclusion_and_other_section(self):
        self.case["items"]["support"] = {**self.question, "fact": self.cite, "supports": "review"}
        self.case["sections"]["证据"] = ["support"]
        self.expected["items"]["support"] = {**self.question, "supports": "review", "value": "待核"}
        self.assess()
        self.case["items"]["support"]["fact"] = {**self.cite, "location": "data!A2", "value": "已确认"}
        diff = self.assess("changes", "test")["changes"]
        self.assertEqual(diff["review"], ["review"])
        self.assertEqual(set(diff["affected_sections"]), {"复核清单", "证据"})
        self.assertNotIn("review", diff["items"])

    def test_pinned_alias_does_not_permit_other_versions_or_history(self):
        ref = self.view()["items"]["review"]["evidence"][0]
        self.assertEqual(ref["ref"], "scan@2")
        self.assertEqual(ref["sha256"], self.src.metadata("scan@2")["sha256"])
        for wrong in ("report@1", "scan@1", "other"):
            self.cite["ref"] = wrong
            with self.assertRaisesRegex(ValueError, "未绑定"):
                self.view()

    def test_supporting_facts_cannot_replace_a_decision(self):
        fact = {**self.question, "fact": self.cite}
        self.case["items"]["check"] = fact
        self.case["sections"]["复核清单"].append("check")
        fact["scope"] = "source:current"
        with self.assertRaises(ValueError):
            self.view()
        fact["supports"] = "review"
        result = self.view()
        self.assertEqual(result["items"]["check"]["value"], "待核")
        fact["supports"] = "first"
        with self.assertRaisesRegex(ValueError, "同一问题"):
            self.view()
        self.case["items"].pop("check")
        self.case["items"]["review"] = {**self.question, "fact": self.cite}
        with self.assertRaisesRegex(ValueError, "决策不可"):
            self.view()

    def test_confirmed_decision_and_multiple_scopes_use_current_revision(self):
        self.assess()
        self.publish()
        self.lock()
        host = Host(authorize=lambda actor, op, project, row: actor == "R", verify=lambda p, row: True)
        row = {"id": "verified", "decision": "stock.Review", "lock": "base", "status": "confirmed",
               "scope": {"kind": "project", "id": "sample"}, "reviewed_by": "R", "rationale": "查明缺失",
               "result": {"choice": "补查"}, "evidence": [{"source": "scan", "version": "2", "location": "data!A3",
                                                          "header": "状态", "value": "待核"}]}
        append(self.folder, self.repo, "sample", row, host=host, actor="R")
        self.case["items"]["review"] = {**self.question, "record": "verified"}
        result = self.view(strict=True)
        self.assertEqual(result["items"]["review"]["value"], {"choice": "补查"})
        self.assertEqual(result["items"]["second"]["value"], 3)
        self.case["inputs"]["scan"] = "scan@1"
        with self.assertRaisesRegex(ValueError, "未绑定"):
            self.view(strict=True)
        self.case["inputs"]["scan"] = "scan@2"
        revised = dict(row, id="new", supersedes="verified", result={"choice": "复查整批"})
        append(self.folder, self.repo, "sample", revised, host=host, actor="R")
        with self.assertRaisesRegex(ValueError, "有效"):
            self.view(strict=True)
        self.case["items"]["review"]["record"] = "new"
        self.assertEqual(self.view(strict=True)["items"]["review"]["value"]["choice"], "复查整批")

    def test_two_projects_cannot_cross_reference_a_result(self):
        self.case["project"] = "elsewhere"
        with self.assertRaisesRegex(ValueError, "项目不符"):
            self.view()
