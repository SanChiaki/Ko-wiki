"""Recover ordinary work from an explicitly selected private store without replaying model calls."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from kowiki.agent import cli
from kowiki.tests.test_delivery_budget import DRAFT, FINISH, RECORD, example, run
from kowiki.tests.test_delivery_diagnostics import arguments, execute
from kowiki.tests.test_delivery_evidence import FILES, INDEX, REFRESH
from kowiki.tests.test_instance_attributes import engine, source


MORE = {"tool": "record", "items": [{"id": "s", "cell": "T1!A2"}]}


class DeliveryCheckpoint(TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.path = self.root / "private"
        self.start = arguments(self.root) + ["--checkpoint", str(self.path)]
        self.again = arguments(self.root) + ["--resume-checkpoint", str(self.path)]

    def test_eof_after_more_evidence_keeps_original_draft_and_unpreviewed_records_separate(self):
        code, _, _ = execute(self.start, RECORD, DRAFT, MORE)
        self.assertEqual(code, 2)
        self.assertFalse((self.root / "out").exists())
        self.assertTrue((self.path / "state.json").is_file())
        audit = self.root / "audit"
        code, frames, error = execute(self.again + ["--diagnostics", str(audit)], REFRESH, FINISH)
        self.assertEqual(code, 0, error)
        self.assertEqual(len(frames), 3)
        self.assertIn("requiredBeforeFinish", frames[0]["prompt"])
        self.assertIn('"turnsLeft":3', frames[0]["prompt"])
        folder = self.root / "out"
        scene, receipt, *_ = cli.read_result(folder, example())
        self.assertEqual(list(scene["records"]), ["n", "s"])
        self.assertEqual([s["tool"] for s in receipt["steps"]], ["record", "draft", "record", "edit", "finish"])
        self.assertEqual(len(json.loads(audit.read_text())["interruptions"]), 1)
        self.assertNotIn("state.json", {p.name for p in folder.iterdir()})

    def test_preserves_exact_preview_bytes_across_disconnect(self):
        self.assertEqual(execute(self.start, RECORD, DRAFT)[0], 2)
        original, = self.path.glob("*.pptx")
        with patch("kowiki.agent.review.serialize", side_effect=AssertionError("unexpected regeneration")):
            code, frames, error = execute(self.again, FINISH)
        self.assertEqual(code, 0, error)
        self.assertEqual(len(frames), 2)
        self.assertEqual(original.read_bytes(), (self.root / "out" / "delivery.pptx").read_bytes())

    def test_resume_rejects_changed_context_before_any_host_call(self):
        self.assertEqual(execute(self.start, RECORD)[0], 2)
        before = (self.path / "state.json").read_bytes()
        for modified in (self.start, self.again + ["--scope", "new"], self.again + ["--request", "other"],
                         self.again + ["--format", "docx"], self.again + ["--allow-images"]):
            code, frames, _ = execute(modified, DRAFT, FINISH)
            self.assertEqual((code, frames), (2, []))
        (self.root / "材料.csv").write_bytes(b"secret,qty\nprivate_value,6\n")
        self.assertEqual(execute(self.again, DRAFT, FINISH)[:2], (2, []))
        self.assertEqual(before, (self.path / "state.json").read_bytes())

    def test_changed_candidate_or_damaged_head_is_never_continued(self):
        self.assertEqual(execute(self.start, RECORD, DRAFT)[0], 2)
        draft, = self.path.glob("*.pptx")
        raw = draft.read_bytes()
        draft.write_bytes(raw[:-1])
        self.assertEqual(execute(self.again, FINISH)[:2], (2, []))
        draft.write_bytes(raw)
        head = self.path / "state.json"
        head.write_text(head.read_text().replace("private_value", "test").replace("登记复核", "改稿"))
        self.assertEqual(execute(self.again, FINISH)[:2], (2, []))

    def test_explicit_budget_extension_never_resets_consumed_turns(self):
        for drafted in (True, False):
            with self.subTest(drafted=drafted), TemporaryDirectory() as folder:
                path = str(Path(folder) / "checkpoint")
                start = arguments(folder, turns=3) + ["--checkpoint", path]
                more = arguments(folder, name="other", turns=3) + ["--resume-checkpoint", path]
                code, _, _ = execute(start, RECORD, DRAFT if drafted else "malformed", MORE)
                self.assertEqual(code, 1 if drafted else 2)
                if drafted:
                    exported = arguments(folder, name="copy", turns=3) + ["--resume-checkpoint", path]
                    code, frames, err = execute(exported)
                    self.assertEqual((code, len(frames)), (1, 1), err)
                    self.assertTrue(frames[0]["done"])
                    scene, receipt, *_ = cli.read_result(Path(folder) / "copy", example())
                    self.assertEqual(receipt["stopReason"], "turn_limit")
                    self.assertNotIn("s", scene["records"])
                    self.assertEqual(receipt["unpreviewedRecords"], ["s"])
                else:
                    self.assertEqual(execute(more, FINISH)[:2], (2, []))
                code, frames, error = execute(more + ["--turns", "5"], REFRESH if drafted else DRAFT, FINISH)
                self.assertEqual(code, 0, error)
                self.assertIn('"turnsLeft":2', frames[0]["prompt"])
                scene, receipt, *_ = cli.read_result(Path(folder) / "other", example())
                self.assertFalse(receipt["incomplete"])
                self.assertEqual(len(receipt["steps"]), 5)
                self.assertIn("s", scene["records"])

    def test_interrupted_before_first_draft_restores_repair_and_focus(self):
        bad = {"tool": "record", "items": [{"id": "n", "cell": "T1!Z2"}]}
        self.assertEqual(execute(self.start, {"tool": "inspect", "focus": ["audit"]}, bad)[0], 2)
        probe = execute(self.again)
        self.assertEqual(probe[0], 2)
        context = json.loads(probe[1][0]["prompt"].rsplit("\n", 1)[1])
        self.assertIn("audit", context["job"]["definition"]["expanded"])
        repair = context["events"][-1]["result"]["repair"]
        change = {"tool": "record", "repair": repair["id"], "replace": {"1": RECORD["items"][0]}}
        code, frames, err = execute(self.again, change, DRAFT, FINISH)
        self.assertEqual(code, 0, err)
        self.assertEqual(len(frames), 4)

    def test_store_rejects_concurrent_writers_and_preserves_previous_state_on_io_error(self):
        from kowiki.agent.checkpoint import session

        first = run(example())
        with session(first, self.path, owner="host") as save:
            self.assertTrue(first.accept(RECORD)["ok"])
            save(first.steps[-1])
            with self.assertRaises((OSError, ValueError)):
                with session(run(example()), self.path, owner="host", resume=True):
                    self.fail()
            self.assertTrue(first.accept(MORE)["ok"])
            with patch("kowiki.agent.checkpoint._write", side_effect=OSError("disk full")):
                with self.assertRaises(OSError):
                    save(first.steps[-1])
        with self.assertRaises(ValueError):
            with session(run(example()), self.path, owner="different", resume=True):
                self.fail()
        restored = run(example())
        with session(restored, self.path, owner="host", resume=True):
            self.assertEqual(list(restored.ledger.facts), ["n"])
            self.assertEqual(len(restored.steps), 1)

    def test_directory_order_and_late_index_survive_a_restart(self):
        from kowiki.agent.checkpoint import session

        before = engine(FILES)
        with session(before, self.path, owner="local") as save:
            for request in (
                {"tool": "explore", "action": "open", "ref": "in1@1"},
                {"tool": "record", "items": RECORD["items"]}, DRAFT,
                {"tool": "explore", "action": "open", "ref": "in2@1"}, INDEX
            ):
                self.assertTrue(before.accept(request)["ok"])
                save(before.steps[-1])
        after = engine(FILES)
        with session(after, self.path, owner="local", resume=True):
            self.assertEqual(after.prompt(), before.prompt())
            self.assertFalse(after.accept(FINISH)["ok"])
            self.assertTrue(after.accept(REFRESH)["ok"])
            self.assertTrue(after.accept(FINISH)["ok"])
            self.assertIn("instanceData", after.finish())

    def test_real_drive_with_late_index_reproduces_the_pending_request_byte_for_byte(self):
        from kowiki.agent.checkpoint import session

        before = engine(FILES)
        calls = iter([
            {"tool": "explore", "action": "open", "ref": "in1@1"},
            {"tool": "record", "items": RECORD["items"]}, DRAFT,
            {"tool": "explore", "action": "open", "ref": "in2@1"}, INDEX, REFRESH,
        ])
        sent = []

        def ask(prompt):
            sent.append(prompt)
            return next(calls)

        with session(before, self.path, owner="local") as save, self.assertRaises(StopIteration):
            before.drive(ask, on_step=save)
        after = engine(FILES)
        with session(after, self.path, owner="local", resume=True):
            self.assertTrue(all(s["ok"] for s in after.steps))
            self.assertEqual(after.prompt(), sent[-1])

    def test_resume_keeps_original_budget_and_suggested_index_without_reordering_prompt(self):
        from kowiki.agent.checkpoint import session

        files = source()
        original = engine(files, max_turns=3)
        with session(original, self.path, owner="host") as save:
            self.assertIn("suggestedInstancePlan", original.job)
            self.assertTrue(original.accept({"tool": "record", "items": RECORD["items"]})["ok"])
            save(original.steps[-1])
        restored = engine(files)
        with session(restored, self.path, owner="host", resume=True):
            self.assertEqual(restored.max_turns, 3)
            self.assertEqual(restored.prompt(), original.prompt())
        extended = engine(files, max_turns=5)
        with session(extended, self.path, owner="host", resume=True, keep_budget=False):
            self.assertEqual(extended.max_turns, 5)

    def test_new_candidate_key_after_an_unidentified_table_has_stable_prompt_order(self):
        from kowiki.agent.checkpoint import session

        files = [("input/1.csv", b"code,n\na,1\nb,2"), FILES[1]]
        before = engine(files)
        with session(before, self.path, owner="local") as save:
            for ref in ("in1@1", "in2@1"):
                before.prompt()
                self.assertTrue(before.accept({"tool": "explore", "action": "open", "ref": ref})["ok"])
                save(before.steps[-1])
        after = engine(files)
        with session(after, self.path, owner="local", resume=True):
            self.assertIn("suggestedInstancePlan", before.job)
            self.assertEqual(after.prompt(), before.prompt())

    def test_checkpoint_is_separate_from_input_and_output_and_optional(self):
        args = self.start[:-1] + [str(self.root / "out" / "checkpoint")]
        self.assertEqual(execute(args)[:2], (2, []))
        self.assertFalse((self.root / "out").exists())
        self.assertEqual(execute(self.start[:-2], RECORD, DRAFT, FINISH)[0], 0)
        self.assertFalse(self.path.exists())


    def test_early_optional_index_keeps_its_original_open_input_set(self):
        from kowiki.agent.checkpoint import session

        r = engine(FILES)
        with session(r, self.path, owner="test") as save:
            for req in [
                {"tool": "explore", "action": "open", "ref": "in1@1"},
                {"tool": "instances", "plan": {"object": "asset", "table": "T1", "key": "A"}},
                {"tool": "explore", "action": "open", "ref": "in2@1"},
            ]:
                event = r.accept(req)
                self.assertTrue(event["ok"], event)
                save(r.steps[-1])
        restored = engine(FILES)
        with session(restored, self.path, owner="test", resume=True):
            self.assertEqual(restored.prompt(), r.prompt())
            self.assertEqual(restored.ledger.instances, r.ledger.instances)

    def test_existing_session_is_neither_reset_nor_converted_to_a_different_protocol(self):
        self.assertEqual(execute(self.start, RECORD)[0], 2)
        head = (self.path / "state.json").read_bytes()
        self.assertEqual(execute(self.again + ["--tabular"])[:2], (2, []))
        self.assertEqual(execute(["--host" if x == "--stdio" else x for x in self.again])[:2], (2, []))
        self.assertEqual((self.path / "state.json").read_bytes(), head)

    def test_completed_checkpoint_reexports_after_failure_to_publish_without_new_model_turn(self):
        with patch("kowiki.agent.cli._save", side_effect=OSError("storage unavailable")):
            code, _, _ = execute(self.start, RECORD, DRAFT, {**FINISH, "incomplete": True})
        self.assertEqual(code, 2)
        code, frames, err = execute(self.again)
        self.assertEqual(code, 1, err)
        self.assertEqual(len(frames), 1)
        self.assertTrue(frames[0]["done"])
        self.assertFalse(frames[0]["ok"])
        self.assertEqual(len(cli.read_result(self.root / "out", example())[1]["steps"]), 3)

    def test_invalid_storage_paths_cannot_redirect_a_snapshot(self):
        self.assertEqual(execute(self.start, RECORD)[0], 2)
        head = self.path / "state.json"
        other = self.root / "moved"
        head.rename(other)
        try:
            head.symlink_to(other)
        except OSError:
            self.skipTest("host cannot create symlinks")
        self.assertEqual(execute(self.again, DRAFT, FINISH)[:2], (2, []))

    def test_resume_preserves_the_actual_history_and_authorized_image_channel(self):
        from kowiki.agent.checkpoint import session

        spec = example()
        reader = lambda prompt, images: None
        options = {"history": ["initial"], "allow_images": True, "image_reader": reader}
        start = run(spec, **options)
        with session(start, self.path, owner="local") as save:
            self.assertTrue(start.accept(RECORD)["ok"])
            save(start.steps[-1])
        for changed in [{"history": ["new request"]}, {"image_reader": None}]:
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                with session(run(spec, **{**options, **changed}), self.path, owner="local", resume=True):
                    self.fail("the changed channel or history was accepted")
        authorized = run(spec, **{**options, "image_reader": lambda prompt, images: None})
        with session(authorized, self.path, owner="local", resume=True):
            self.assertEqual(authorized.prompt(), start.prompt())

    def test_expired_save_callback_cannot_rewind_another_active_writer(self):
        from kowiki.agent.checkpoint import session

        first = run(example())
        with session(first, self.path, owner="local") as old:
            first.accept(RECORD)
            old(first.steps[-1])
        second = run(example())
        with session(second, self.path, owner="local", resume=True) as new:
            second.accept(MORE)
            new(second.steps[-1])
            with self.assertRaises(ValueError):
                old(first.steps[-1])
        third = run(example())
        with session(third, self.path, owner="local", resume=True):
            self.assertEqual(list(third.ledger.facts), ["n", "s"])

    def test_ceiling_does_not_prevent_zero_call_export_after_publication_failure(self):
        args = self.start + ["--turns", "80"]
        with patch("kowiki.agent.cli._save", side_effect=OSError("out unavailable")):
            code, _, _ = execute(args, RECORD, DRAFT, *([{"tool": "inspect", "record": "n"}] * 78))
        self.assertEqual(code, 2)
        code, frames, err = execute(self.again + ["--turns", "80"])
        self.assertEqual((code, len(frames)), (1, 1), err)
        self.assertTrue(frames[0]["done"])
        saved = json.loads((self.root / "out/run.json").read_text(encoding="utf8"))
        self.assertEqual(saved["stopReason"], "turn_limit")
        self.assertTrue(saved["incomplete"])
