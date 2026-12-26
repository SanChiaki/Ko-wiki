"""Headless collection scheduling and progress. All dsh requests use synthetic transcripts."""
from __future__ import annotations

import json
import os
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from kowiki import registry, sources
from kowiki.agent.authoring import collection, pages, reading, study_progress, vision
from kowiki.agent.authoring.session import Session, encode, load, save, start
from kowiki.tests import test_unified_study as unified
from kowiki.tests.test_multimodal_study import bitmap, slide_image, word_image


class StreamingStudy(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.study = self.fx.study

    def status(self):
        return self.fx.call("status", "--summary")

    def wait_for(self, future, check):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            if future.done():
                self.fail(f"学习意外结束 {future.result()['status']}")
            path = self.study / "reading-progress.json"
            if path.exists() and check(load(path)):
                return self.status()
            time.sleep(0.01)
        self.fail(str(self.status()))

    def test_slow_zoom_does_not_delay_text_other_images_or_evidence_access(self):
        fx = self.fx
        fx.put("A.pptx", slide_image())
        fx.put("B.png", bitmap())
        fx.put("C.md", "规则甲 <script> [外链](https://example.invalid)")
        fx.put("D.csv", "序号,说明\n4,规则乙")
        fx.register()
        release, zoom, inspect = threading.Event(), threading.Event(), threading.Event()
        full = threading.Event()
        gate = threading.Barrier(4, action=full.set)

        def invoke(prompt, **kwargs):
            if not full.is_set():
                gate.wait(10)
                self.assertTrue(inspect.wait(10))
            if len(kwargs.get("images", ())) == 2 and "第 1 页 · 图 1" in prompt:
                zoom.set()
                self.assertTrue(release.wait(15))
            return fx.transport(prompt, **kwargs)

        fx.mock.side_effect = invoke
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, Session(self.study), allow_images=True)
            try:
                self.assertTrue(full.wait(10))
                live = self.status()["activity"]
                self.assertEqual(live["workers"], 4)
                self.assertEqual(live["inFlight"]["total"], 4)
                self.assertGreater(live["inFlight"]["reading"], 0)
                self.assertGreater(live["inFlight"]["images"], 0)
                inspect.set()
                self.assertTrue(zoom.wait(10))
                result = self.wait_for(future, lambda p: p["documents"]["ready"] == 3 and p["images"]["completed"] == 4)
                self.assertEqual((result["status"], result["done"], result["next"]), ("incomplete", [], "read"))
                activity = result["activity"]
                self.assertEqual((activity["unit"], activity["completed"], activity["files"]), ("materials", 3, 4))
                self.assertEqual(activity["images"]["total"], 5)
                self.assertEqual(activity["images"]["remaining"], 1)
                self.assertIsNone(activity["images"]["etaSeconds"])
                self.assertEqual(activity["inFlight"], {"images": 1, "reading": 0, "total": 1})
                self.assertFalse((self.study / "knowledge").exists())
                self.assertFalse((self.study / "ability").exists())
                self.assertNotIn("doc1@1", str(fx.transport.chunks))
                self.assertEqual([m["ref"] for m in fx.call("pages")["rows"]], ["doc2@1", "doc3@1", "doc4@1"])
                row, = fx.call("pages", "--query", "规则甲")["rows"]
                body = (self.study / row["path"]).read_text(encoding="utf-8")
                self.assertIn("归还核对", body)
                self.assertNotIn("<script>", body)
                self.assertNotIn("[外链]", body)
                note = fx.call("notes", "--ref", "doc2@1")
                self.assertTrue(note["provisional"])
                self.assertEqual(note["rows"][0]["source"], "doc2@1/visual:1")
                with self.assertRaisesRegex(ValueError, "还没有"):
                    fx.call("notes", "--ref", "doc1@1")
                with self.assertRaises(FileExistsError):
                    fx.learn()
                self.assertTrue((self.study / ".learning").exists())
            finally:
                inspect.set()
                release.set()
            outcome = future.result(timeout=15)
        self.assertEqual(outcome["status"], "complete")
        self.assertEqual(outcome["vision"]["zoomed"], 5)
        session = Session(self.study)
        collection._restore(session, session.get("batch"))
        self.assertEqual([n["ref"] for n in session.reading["notes"]], [f"doc{i}@1" for i in range(1, 5)])
        self.assertEqual([r["source"] for r in session.visual["rows"]], [
            "doc1@1/visual:1", "doc1@1/visual:2", "doc1@1/visual:3", "doc1@1/visual:4", "doc2@1/visual:1"])
        self.assertEqual(len(fx.transport.chunks), 4)
        self.assertEqual(outcome["wiki"]["sources"], 4)
        self.assertNotIn("provisional", fx.call("notes", "--ref", "doc3@1"))

    def test_old_image_receipt_replay_and_incomplete_budget_recover_without_second_text_call(self):
        fx = self.fx
        fx.put("A.png", bitmap())
        fx.put("B.png", bitmap(color="green"))
        fx.put("C.md", "已登记的全部引用")
        fx.register()
        old = Session(self.study)
        old.put("batch", {"scope": sources.fingerprint(old.manifest), "images": True})
        with patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1", KOWIKI_STUDY_VISION_CALLS="2"):
            with self.assertRaises(vision.BudgetReached):
                vision.prepare(old, authorized=True)
            self.assertEqual(self.status()["activity"], {"phase": "images", "completed": 1, "files": 3,
                                                        "unit": "images"})
        with patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1", KOWIKI_STUDY_VISION_CALLS="1"):
            with self.assertRaises(vision.BudgetReached):
                fx.learn()
        p = self.status()["activity"]
        self.assertEqual(p["stream"], "paused")
        self.assertEqual(p["inFlight"]["total"], 0)
        self.assertEqual(p["documents"]["ready"], 2)
        self.assertEqual(p["images"]["cached"], 1)
        self.assertEqual(p["images"]["total"], 2)
        self.assertEqual(len(fx.transport.chunks), 2)
        self.assertEqual(fx.transport.images, 3)
        self.assertEqual(fx.call("notes", "--ref", "doc3@1")["rows"][0]["quote"], "已登记的全部引用")
        self.assertFalse((self.study / ".learning").exists())
        self.assertFalse((self.study / "knowledge").exists())
        with self.assertRaisesRegex(ValueError, "授权范围"):
            fx.call("learn", "--allow-dsh")
        result = fx.learn("--once")
        self.assertEqual(result["activity"]["blocks"]["cached"], 2)
        self.assertEqual(result["activity"]["calls"], {"images": 1, "reading": 1})
        self.assertEqual(result["activity"]["documents"]["ready"], 3)
        self.assertEqual(result["vision"]["read"], 2)
        self.assertEqual(len(fx.transport.chunks), 3)
        self.assertEqual(fx.transport.images, 4)
        self.assertEqual(fx.learn()["status"], "complete")
        fx.mock.reset_mock()
        self.assertEqual(fx.learn(), self.status())
        fx.mock.assert_not_called()

    def test_inventory_does_not_gate_pure_text_and_pages_can_be_traversed(self):
        fx = self.fx
        fx.put("A.png", bitmap())
        for i in range(26):
            fx.put(f"B{i:02d}.md", f"正文第{i}条")
        fx.register()
        original = vision.jobs_for
        release = threading.Event()

        def slow(*args):
            self.assertTrue(release.wait(15))
            yield from original(*args)

        with patch.object(vision, "jobs_for", slow), ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, Session(self.study), allow_images=True)
            try:
                report = self.wait_for(future, lambda p: p["documents"]["ready"] == 26)
                p = report["activity"]
                self.assertIsNone(p["images"]["total"])
                self.assertEqual(p["inventory"], {"completed": 0, "total": 1})
                first = fx.call("pages")
                second = fx.call("pages", "--start", first["next"])
                self.assertEqual([r["ref"] for r in first["rows"] + second["rows"]],
                                 [f"doc{i}@1" for i in range(2, 28)])
            finally:
                release.set()
            self.assertEqual(future.result()["wiki"]["sources"], 27)

    def test_old_complete_visual_checkpoint_and_block_receipts_are_byte_compatible(self):
        fx = self.fx
        fx.put("A.pptx", slide_image())
        fx.put("B.md", "一整行" * 15000)
        fx.put("C.docx", word_image())
        fx.register()
        old = Session(self.study)
        vision.prepare(old, authorized=True)
        old.put("batch", {"scope": sources.fingerprint(old.manifest), "images": True,
                          "vision": old.visual["digest"]})
        reading.prepare(old)
        fx.mock.reset_mock()
        result = fx.learn("--once")
        fx.mock.assert_not_called()
        self.assertEqual(load(self.study / "batch.json")["reading"], old.reading["digest"])
        self.assertEqual(result["activity"]["images"]["cached"], 5)
        self.assertEqual(result["activity"]["documents"]["readyWithImages"], 2)
        self.assertEqual(result["activity"]["completed"], 3)

    def test_paired_project_exposes_only_permitted_notes_without_a_wiki(self):
        fx = self.fx
        current = fx.put("input.csv", "编号,说明\n3,借出")
        history = fx.put("history.txt", "原始交付\n隔离标准")
        references = [fx.put("A.png", bitmap()), fx.put("B.md", "条件"), fx.put("C.md", "例外")]
        start(self.study, "核查", [current], [history], references=references, hold=["out1@1/line:2"])
        with patch.dict(os.environ, KOWIKI_STUDY_VISION_CALLS="1"):
            with self.assertRaises(vision.BudgetReached):
                fx.learn()
        self.assertEqual(self.status()["activity"]["documents"]["ready"], 4)
        item = fx.call("notes", "--ref", "out1@1")
        self.assertTrue(item["provisional"])
        self.assertEqual(item["rows"][0]["quote"], "原始交付")
        self.assertNotIn("隔离标准", str(fx.transport.chunks))
        with self.assertRaisesRegex(ValueError, "仅 --materials"):
            fx.call("pages")
        for name in ("batch.json", "knowledge", pages.ROOT):
            self.assertFalse((self.study / name).exists())

    def test_page_tampering_and_invalid_receipt_cannot_supply_final_knowledge(self):
        fx = self.fx
        fx.put("A.png", bitmap())
        fx.put("B.md", "逐字引用")
        fx.register()
        with patch.dict(os.environ, KOWIKI_STUDY_VISION_CALLS="1"):
            with self.assertRaises(vision.BudgetReached):
                fx.learn()
        row, = fx.call("pages")["rows"]
        with self.assertRaisesRegex(ValueError, "还没有"):
            fx.call("notes", "--ref", "../outside")
        with self.assertRaisesRegex(ValueError, "超出"):
            fx.call("notes", "--ref", row["ref"], "--start", 1)
        page = self.study / row["path"]
        page.write_text("伪造", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "已改变"):
            fx.call("pages")
        receipt, = (self.study / "vision").glob("*.json")
        original = load(receipt)
        save(receipt, {**original, "answer": "伪造"})
        with self.assertRaisesRegex(ValueError, "回执"):
            fx.learn()
        self.assertFalse((self.study / "knowledge").exists())
        save(receipt, original)
        self.assertEqual(fx.learn()["status"], "complete")
        self.assertNotIn("伪造", page.read_text(encoding="utf-8"))

    def test_no_visual_consent_no_calls_and_holdout_never_has_a_working_page(self):
        fx = self.fx
        fx.put("A.md", "教学材料")
        fx.put("B.png", bitmap())
        fx.register()
        with self.assertRaisesRegex(ValueError, "授权"):
            fx.call("learn", "--allow-dsh")
        fx.mock.assert_not_called()
        fx.transport.roles["教学材料"] = "holdout"
        new = fx.tmp / "new"
        fx.register(folder=new)
        with self.assertRaisesRegex(ValueError, "隔离"):
            fx.learn(folder=new)
        self.assertFalse((new / pages.ROOT / "doc1@1.json").exists())
        self.assertFalse((new / "knowledge").exists())
        self.assertFalse((new / "ability").exists())

    def test_pending_and_empty_are_not_reported_as_fully_read(self):
        fx = self.fx
        fx.put("A.docx", word_image())
        fx.put("B.md", "  \n")
        fx.put("C.md", "通用资料")
        fx.register()
        result = fx.learn("--once")
        p = result["activity"]
        self.assertEqual(p["documents"], {"total": 3, "processed": 3, "ready": 2, "readyWithImages": 1,
                                          "withGaps": 1, "uncertain": 1, "empty": 1, "blocked": 0})
        self.assertEqual([p["images"][k] for k in ("total", "read", "unread", "uncertain", "zoomed")],
                         [2, 1, 1, 1, 1])
        self.assertEqual(fx.call("pages")["rows"][0]["unread"], 1)
        self.assertEqual(fx.learn()["status"], "complete_with_gaps")

    def test_unreadable_image_keeps_its_own_gap_without_aborting_later_documents(self):
        fx = self.fx
        fx.put("A.png", bitmap())
        for i in range(8):
            fx.put(f"B{i}.md", f"第{i}条正文")
        fx.register()

        def unreadable(prompt, **kwargs):
            raw, receipt = fx.transport(prompt, **kwargs)
            if "images" in kwargs:
                raw = encode({**json.loads(raw), "observation": "", "uncertain": "模糊", "zoom": []})
                receipt["output_sha256"] = registry.digest(raw.encode())
            return raw, receipt

        fx.mock.side_effect = unreadable
        with patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1"):
            with self.assertRaisesRegex(ValueError, "可辨认"):
                fx.learn()
        p = self.status()["activity"]
        self.assertEqual((p["stream"], p["documents"]["blocked"], p["documents"]["ready"]), ("paused", 1, 8))
        self.assertEqual(p["images"]["unread"], 1)
        self.assertEqual(fx.call("notes", "--ref", "doc9@1")["rows"][0]["quote"], "第7条正文")
        self.assertFalse((self.study / "knowledge").exists())
        self.assertNotIn("reading", load(self.study / "batch.json"))

    def test_timing_uses_only_new_images_and_scanned_total_and_never_estimates_the_whole_study(self):
        fx = self.fx
        fx.put("one.txt", "资料")
        fx.register()
        meter = study_progress.Progress(Session(self.study), 8, 2)
        row = {"state": "read", "uncertain": "", "calls": ["receipt"]}
        meter.images["discovered"] = 100
        for _ in range(50):
            meter.image(row, False)
        self.assertIsNone(meter._timing("running")["perHour"])
        with patch.object(study_progress, "monotonic", side_effect=range(0, 66, 6)):
            for _ in range(11):
                meter.image(row, True)
        self.assertIsNone(meter._timing("running")["total"])
        self.assertIsNone(meter._timing("running")["etaSeconds"])
        meter.scanning["completed"] = 2
        self.assertEqual(meter._timing("running"), {"total": 100, "remaining": 39, "perHour": 600,
                                                   "etaSeconds": 234})
        self.assertIsNone(meter._timing("paused")["etaSeconds"])
