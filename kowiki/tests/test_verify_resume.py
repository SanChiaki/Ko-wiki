"""No live model calls. Failures never publish a partially checked copy."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from kowiki import sources
from kowiki.agent import dsh, host
from kowiki.agent.authoring import verify_resume as audit
from kowiki.agent.authoring import collection, vision
from kowiki.agent.authoring.session import Session, load, save
from kowiki.tests import test_unified_study as fxlib


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.fx = fxlib.UnifiedStudy()
        self.fx.setUp()
        self.addCleanup(self.fx.doCleanups)
        self.fx.put("a.png", fxlib.bitmap())
        self.fx.put("b.md", "参考一")
        self.fx.register()
        self.src = self.fx.study
        self.dst = self.fx.tmp / "新引擎"
        self.args = SimpleNamespace(source=self.src, copy_to=self.dst, min_receipts=1, expect_materials=2)
        s = Session(self.src)
        s.put("batch", {"images": True, "scope": sources.fingerprint(s.manifest)})
        with (
            patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1", KOWIKI_STUDY_VISION_CALLS="1"),
            self.assertRaises(vision.BudgetReached),
        ):
            vision.prepare(s, authorized=True)
        self.initial = next((self.src / "vision").glob("*.json"))
        self.png = next((self.src / "vision").glob("*.png"))
        self.assertEqual(self.fx.mock.call_count, 1)
        self.fx.mock.reset_mock()

    def check_rejected(self, error=audit.Stop):
        with self.assertRaises(error):
            audit.check(self.args)
        self.assertFalse(self.dst.exists())
        self.fx.mock.assert_not_called()

    def test_only_zoom_needed_then_pinned_report(self):
        old = audit.inventory(self.src)
        result = audit.check(self.args)
        self.assertEqual(old, audit.inventory(self.src))
        self.assertEqual(result["receipts"]["matched"], 1)
        self.assertEqual(result["imageTasks"]["needsZoomOnly"], 1)
        self.assertEqual(result["imageTasks"]["needsOriginal"], 0)
        self.assertEqual(result["minimumNewImageCalls"], 1)
        self.assertTrue(result["copyCreated"])
        self.fx.mock.assert_not_called()
        self.assertEqual(self.fx.learn(folder=self.dst)["status"], "complete")
        images = [len(c.kwargs["images"]) for c in self.fx.mock.call_args_list if "images" in c.kwargs]
        self.assertEqual(images, [2])
        self.fx.mock.reset_mock()
        before = audit.inventory(self.dst)
        result = audit.check(
            SimpleNamespace(source=self.dst, copy_to=None, min_receipts=2, expect_materials=2)
        )
        self.assertTrue(result["pinnedVisionReport"])
        self.assertEqual(result["receipts"]["matched"], 2)
        self.assertEqual(result["minimumNewImageCalls"], 0)
        self.assertEqual(before, audit.inventory(self.dst))
        self.assertEqual(old, audit.inventory(self.src))
        self.fx.mock.assert_not_called()

    def test_switch_to_current_agent_preserves_and_checks_unsealed_legacy_receipts(self):
        self.assertTrue(audit.check(self.args)["ok"])

        def exchange(prompt, images, timeout):
            kwargs = {"images": images} if images else {}
            return self.fx.transport(prompt, timeout=timeout, **kwargs)[0].encode()

        with (patch.object(host, "_files", exchange), patch.object(dsh, "available", return_value=False)):
            reply = self.fx.call("learn", "--host", "--allow-images", "--summary", folder=self.dst)
            self.assertEqual(reply["result"]["status"], "complete")
            self.assertEqual(reply["result"]["vision"]["model"], "host")
            self.args.source, self.args.copy_to = self.dst, self.fx.tmp / "再次复制"
            verified = audit.check(self.args)
        self.fx.mock.assert_not_called()
        self.assertTrue(verified["copyCreated"])
        counts = verified["receipts"]
        self.assertEqual((counts["matched"], counts["historical"], counts["unmatched"]), (2, 1, 0))
        self.assertFalse(audit.audit(self.dst, 2, 3)["ok"])
        legacy = self.dst / "vision" / self.initial.name
        item = load(legacy)
        item["answer"] += "!"
        save(legacy, item)
        with self.assertRaises(audit.ReceiptError):
            audit.audit(self.dst, 2, 2)

    def test_new_agent_via_official_registration(self):
        self.args.new_ability_agent = "具名接续"
        old = audit.inventory(self.src)
        result = audit.check(self.args)
        self.assertTrue(result["agentRegistered"])
        self.assertEqual(result["newMode"], "ability")
        self.assertEqual(result["imageTasks"]["needsZoomOnly"], 1)
        files = Session(self.src).manifest["files"]
        self.assertTrue(all("relativePath" in f and f.get("catalogue") for f in files))
        self.assertEqual(Session(self.dst).manifest["files"], files)
        self.assertNotIn("agent", load(self.src / "intake.json"))
        self.assertFalse((self.dst / "batch.json").exists())
        self.assertEqual(old, audit.inventory(self.src))
        self.fx.mock.assert_not_called()
        answer = self.fx.learn(folder=self.dst)
        self.assertEqual(answer["status"], "needs_examples")
        self.assertEqual(answer["agent"]["name"], "具名接续")
        self.assertEqual(
            [len(c.kwargs["images"]) for c in self.fx.mock.call_args_list if "images" in c.kwargs], [2]
        )
        self.assertEqual(old, audit.inventory(self.src))

    def test_legacy_enrollment_preserves_the_original_decoder_and_receipts(self):
        legacy = self.fx.tmp / "旧版批次"
        collection.register(legacy, [self.fx.root / "a.png", self.fx.root / "b.md"], catalogue=False)
        s = Session(legacy)
        self.assertTrue(all("relativePath" not in f and "catalogue" not in f for f in s.manifest["files"]))
        s.put("batch", {"images": True, "scope": sources.fingerprint(s.manifest)})
        with (
            patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1", KOWIKI_STUDY_VISION_CALLS="1"),
            self.assertRaises(vision.BudgetReached),
        ):
            vision.prepare(s, authorized=True)
        self.fx.mock.reset_mock()
        self.args.source = legacy
        self.args.new_ability_agent = "旧版接续"
        before = audit.inventory(legacy)
        result = audit.check(self.args)
        self.assertEqual(result["receipts"]["matched"], 1)
        self.assertEqual(Session(self.dst).manifest["files"], s.manifest["files"])
        self.assertEqual(audit.inventory(legacy), before)
        self.fx.mock.assert_not_called()

    def test_invalid_relative_path_cannot_be_enrolled(self):
        self.args.new_ability_agent = "不可重建"
        m = load(self.src / "intake.json")
        m["files"][0]["relativePath"] = "../a.png"
        save(self.src / "intake.json", m)
        save(self.src / "batch.json", {"scope": sources.fingerprint(m), "images": True})
        self.check_rejected(ValueError)

    def test_existing_id_is_preserved_by_copy_and_never_reissued(self):
        self.args.new_ability_agent = "首次登记"
        audit.check(self.args)
        self.fx.learn(folder=self.dst)
        self.fx.mock.reset_mock()
        self.src, self.dst = self.dst, self.fx.tmp / "第三份"
        self.args.source, self.args.copy_to = self.src, self.dst
        self.check_rejected()
        self.args.new_ability_agent = None
        self.assertTrue(audit.check(self.args)["agentRegistered"])
        self.assertEqual(Session(self.src).manifest["agent"], Session(self.dst).manifest["agent"])
        self.fx.mock.assert_not_called()

    def test_no_new_agent_after_progress(self):
        self.args.new_ability_agent = "不可重建"
        (self.src / "calls").mkdir()
        self.check_rejected()

    def test_no_new_agent_from_knowledge_only(self):
        self.args.new_ability_agent = "不可重建"
        m = load(self.src / "intake.json")
        m["collection"]["mode"] = "knowledge"
        save(self.src / "intake.json", m)
        save(self.src / "batch.json", {"scope": sources.fingerprint(m), "images": True})
        self.check_rejected()

    def test_no_different_goal(self):
        self.args.new_ability_agent = "不可重建"
        (self.src / "project.yaml").write_text("project: collection\ngoal: 不同目标\n", encoding="utf8")
        self.check_rejected(ValueError)

    def test_missing_png(self):
        self.png.unlink()
        self.check_rejected(FileNotFoundError)

    def test_damaged_png(self):
        self.png.write_bytes(b"not the PNG")
        self.check_rejected(ValueError)

    def test_wrong_answer(self):
        value = load(self.initial)
        value["answer"] += "!"
        save(self.initial, value)
        self.check_rejected(ValueError)

    def test_missing_json(self):
        self.initial.unlink()
        self.check_rejected(audit.Rejected)

    def test_different_dsh_config(self):
        with patch.object(dsh, "image_config", return_value="d" * 64):
            self.check_rejected(audit.Rejected)

    def test_changed_prompt(self):
        with patch.object(vision, "READ", vision.READ + "2"):
            self.check_rejected(audit.Rejected)

    def test_changed_scope(self):
        value = load(self.src / "intake.json")
        value["collection"]["mode"] = "ability"
        save(self.src / "intake.json", value)
        self.check_rejected()

    def test_changed_snapshot(self):
        next((self.src / "sources/blobs").iterdir()).write_bytes(b"changed")
        self.check_rejected(ValueError)

    def test_no_lock_cleanup(self):
        marker = self.src / ".learning"
        marker.write_bytes(b"")
        self.check_rejected()
        self.assertTrue(marker.exists())

    def test_already_existing(self):
        self.dst.mkdir()
        with self.assertRaises(audit.Stop):
            audit.check(self.args)
        self.assertTrue(self.dst.is_dir())
        self.fx.mock.assert_not_called()

    def test_wrong_count(self):
        self.args.expect_materials = 3
        self.check_rejected()

    def test_source_changed_during_check(self):
        original = audit.audit

        def changed(*args):
            result = original(*args)
            (self.src / "new-marker").write_text("change", encoding="utf8")
            return result

        with patch.object(audit, "audit", side_effect=changed):
            self.check_rejected()

    def test_nested_destination(self):
        self.args.copy_to = self.src / "nested"
        self.check_rejected()
        self.assertFalse(self.args.copy_to.exists())

    def test_command_reports_only_counts_and_never_invokes_dsh(self):
        args = ["--source", str(self.src), "--expect-materials", "2", "--min-receipts", "1"]
        before = audit.inventory(self.src)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(audit.main(args), 0)
        self.assertEqual(json.loads(out.getvalue())["receipts"]["matched"], 1)
        self.assertNotIn(str(self.src), out.getvalue())
        self.assertNotIn(load(self.initial)["answer"], out.getvalue())
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(audit.main([*args, "--copy-to", str(self.dst), "--min-receipts", "2"]), 2)
        self.assertFalse(json.loads(out.getvalue())["ok"])
        self.assertFalse(self.dst.exists())
        self.assertEqual(before, audit.inventory(self.src))
        self.fx.mock.assert_not_called()

    def test_read_only_mode(self):
        before = audit.inventory(self.src)
        self.args.copy_to = None
        self.assertTrue(audit.check(self.args)["ok"])
        self.assertEqual(before, audit.inventory(self.src))
        self.fx.mock.assert_not_called()


if __name__ == "__main__":
    unittest.main(verbosity=2)
