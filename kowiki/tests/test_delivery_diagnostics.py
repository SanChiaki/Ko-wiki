"""Measurement must not expose project text or become another delivery condition."""

from io import BytesIO, StringIO
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from PIL import Image

from kowiki.agent import cli, definition, host
from kowiki.agent.runtime import Run
from kowiki.tests.test_delivery_budget import DRAFT, FINISH, RECORD, example, run


def arguments(root, *, name="out", turns=6):
    root = Path(root)
    bundle = example()
    if not (root / "spec.json").exists():
        (root / "spec.json").write_text(definition.encode(bundle), encoding="utf8")
        (root / "材料.csv").write_bytes(b"secret,qty\nprivate_value,5\n")
    return ["run", "--agent", str(root / "spec.json"), "--pin", bundle["digest"], "--stdio",
            "--scope", "受控范围", "--input", str(root / "材料.csv"), "--turns", str(turns),
            "--out", str(root / name)]


def execute(args, *requests):
    lines = [definition.encode(obj) if not isinstance(obj, str) else obj for obj in requests]
    stream = StringIO("".join(line + "\n" for line in lines))
    with patch("sys.stdin", stream), patch("sys.stdout", StringIO()) as out, patch("sys.stderr", StringIO()) as err:
        code = cli.main(args)
    return code, [json.loads(line) for line in out.getvalue().splitlines()], err.getvalue()


class DeliveryDiagnostics(TestCase):
    def test_host_disconnect_during_a_tool_is_not_an_invalid_turn(self):
        image = BytesIO()
        Image.new("RGB", (24, 24)).save(image, format="PNG")
        spec = example()

        def read(prompt, images):
            raise host.ChannelError("private")

        r = Run(spec, [("figure.png", image.getvalue())], "read", pin=spec["digest"],
                allow_images=True, image_reader=read)
        with self.assertRaises(host.ChannelError):
            r.drive(lambda _: {"tool": "explore", "action": "visual", "ref": "in1@1", "index": 1})
        report = r.diagnostics()
        self.assertEqual(report["stop"], "host_interrupted")
        self.assertEqual(report["turns"], [])
        self.assertEqual(report["interruptions"][0]["step"], 1)
        self.assertNotIn("private", definition.encode(report))

    def test_fixed_vocabulary_partial_timing_and_explicit_incomplete(self):
        r = run(example())
        r.accept({"tool": "隐私内容"}, {"provider": "个人地址", "usage": {"顾客名": 78, "outputTokens": 29}})
        r.accept("private-raw-input")
        r.accept(RECORD)
        r.accept(DRAFT)
        r.accept({**FINISH, "incomplete": True})
        report = r.diagnostics()
        self.assertEqual(report["stop"], "submitted_incomplete")
        self.assertEqual(report["failedTurns"], 2)
        self.assertEqual(report["firstPreview"], 4)
        self.assertEqual(report["turns"][0]["tool"], "unknown")
        self.assertEqual(report["turns"][0]["usage"], {"outputTokens": 29})
        self.assertIsNone(report["turns"][2]["hostSeconds"])
        self.assertIsNone(report["turns"][2]["attempts"])
        self.assertIsNone(report["failedHostSeconds"])
        for token in ("隐私内容", "个人地址", "顾客名", "private-raw-input", "登记复核", "租约"):
            self.assertNotIn(token, definition.encode(report))

    def test_tool_failure_and_host_interruptions_are_separate(self):
        r = run(example())
        replies = iter([("bad", {"attempts": 2}), (RECORD, {"attempts": 1})])

        def invoke(prompt):
            return next(replies)

        with self.assertRaises(StopIteration):
            r.drive(invoke)
        report = r.diagnostics()
        self.assertEqual(report["stop"], "host_interrupted")
        self.assertEqual(len(report["turns"]), 2)
        self.assertEqual(report["failedTurns"], 1)
        self.assertEqual(report["turns"][0]["attempts"], 2)
        self.assertEqual(report["interruptions"][0]["step"], 3)
        self.assertEqual(report["failedHostSeconds"], report["turns"][0]["hostSeconds"])
        self.assertEqual(report["turns"][1]["accepted"], 1)
        self.assertEqual(report["unpreviewedRecords"], 1)

    def test_opt_in_separate_file_after_eof_and_on_success(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            audit = root / "counts.json"
            args = arguments(folder) + ["--diagnostics", str(audit)]
            code, _, _ = execute(args, RECORD)
            self.assertEqual(code, 2)
            self.assertFalse((root / "out").exists())
            raw = audit.read_text(encoding="utf8")
            self.assertNotIn("受控范围", raw)
            self.assertNotIn("材料", raw)
            self.assertEqual(json.loads(raw)["stop"], "host_interrupted")
            code, frames, _ = execute(args, RECORD, DRAFT, FINISH)
            self.assertEqual(code, 2)
            self.assertFalse(frames)
            self.assertEqual(audit.read_text(encoding="utf8"), raw)
            code, _, _ = execute(args[:-1] + [str(root / "ok.json")], RECORD, DRAFT, FINISH)
            self.assertEqual(code, 0)
            self.assertEqual(json.loads((root / "ok.json").read_text(encoding="utf8"))["stop"], "submitted")
            self.assertFalse((root / "out" / "counts.json").exists())

    def test_diagnostic_write_failure_does_not_lose_a_finished_delivery(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            args = arguments(folder) + ["--diagnostics", str(root / "audit.json")]
            with patch("kowiki.agent.cli.writer", side_effect=OSError("disk busy")):
                code, frames, error = execute(args, RECORD, DRAFT, FINISH)
            self.assertEqual(code, 0)
            self.assertTrue(frames[-1]["ok"])
            self.assertIn("未能另存诊断", error)
            self.assertTrue((root / "out/run.json").is_file())

    def test_turn_limit_with_and_without_candidate(self):
        for create in (True, False):
            with TemporaryDirectory() as folder:
                path = Path(folder) / "audit"
                args = arguments(folder, turns=3) + ["--diagnostics", str(path)]
                code, _, _ = execute(args, RECORD, DRAFT if create else "malformed",
                                     {"tool": "record", "items": [{"id": "v", "cell": "T1!A2"}]})
                self.assertEqual(code, 1 if create else 2)
                report = json.loads(path.read_text(encoding="utf8"))
                self.assertEqual(report["stop"], "turn_limit")
                self.assertEqual(report["unpreviewedRecords"], 1 if create else 2)
                self.assertEqual(report["firstPreview"], 2 if create else None)
