"""Drive real learning turns from the caller, without any installed model executable."""

import base64
import io
import json
import os
import subprocess
import sys
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
from unittest.mock import patch

from kowiki.agent import dsh, host
from kowiki.agent.authoring import verify_resume, vision
from kowiki.agent.authoring.session import load, save
from kowiki.tests import test_growth as growth
from kowiki.tests import test_unified_study as fixtures
from kowiki.tests.test_multimodal_study import bitmap


class CurrentHost(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.folder = self.root / "study"
        self.command = [sys.executable, "-B", "-m", "kowiki.agent.authoring", "--dir", str(self.folder)]
        self.env = dict(os.environ, PATH=str(self.root), KOWIKI_MODEL_PROVIDER="dsh",
                        KOWIKI_STUDY_WORKERS="8", KOWIKI_STUDY_VISION_CALLS="0")
        self.model = fixtures.Transcript()

    def cli(self, *args, data=b"", ok=True):
        p = subprocess.run([*self.command, *args], env=self.env, input=data, capture_output=True, timeout=30)
        self.assertEqual(p.returncode == 0, ok, p.stderr.decode())
        return p

    def test_shell_and_jsonl_share_visual_evidence_without_a_provider(self):
        (self.root / "a.txt").write_text("核对到期记录。", encoding="utf-8")
        (self.root / "b.png").write_bytes(bitmap())
        self.cli("init", "--materials", str(self.root / "a.txt"), "--materials", str(self.root / "b.png"))
        # Neither an environment setting nor declining one transport can authorize another.
        self.cli("learn", "--host", "--allow-dsh", ok=False)
        self.cli("learn", "--host", "--stdio", ok=False)
        args = ["learn", "--allow-images", "--summary"]
        stopped = self.cli(*args, "--stdio", ok=False)
        self.assertIn("断开", stopped.stderr.decode())
        self.assertFalse((self.folder / ".learning").exists())

        def drive(mode, *extra):
            cmd = [*self.command, *args, mode, *extra]
            with subprocess.Popen(cmd, env=self.env, stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE) as p:
                try:
                    for line in p.stdout:
                        request = json.loads(line)
                        if request["done"]:
                            self.assertEqual(p.wait(timeout=15), 0)
                            return request["result"]
                        if mode == "--host":
                            path = Path(request["promptFile"])
                            prompt = path.read_text(encoding="utf-8")
                            images = [Path(f).read_bytes() for f in request["images"]]
                            reply = Path(request["replyFile"])
                            self.assertEqual(reply.parent, path.parent)
                            self.assertFalse(reply.exists())
                        else:
                            prompt = request["prompt"]
                            images = [base64.b64decode(f, validate=True) for f in request.get("images", [])]
                        answer, _ = self.model(prompt, timeout=180, **({"images": images} if images else {}))
                        if mode == "--host":
                            tmp = reply.with_suffix(".tmp")
                            tmp.write_text(answer, encoding="utf-8")
                            tmp.rename(reply)
                        else:
                            p.stdin.write(answer.encode() + b"\n")
                            p.stdin.flush()
                    self.fail(p.stderr.read().decode())
                finally:
                    if p.poll() is None:
                        p.kill()

        # Windows pipes may inherit a non-UTF-8 code page even in a Unicode workspace.
        temp = self.root / "交接目录"
        temp.mkdir()
        self.env.update(PYTHONIOENCODING="cp1252", TMPDIR=str(temp))
        first = drive("--host", "--once")
        self.assertEqual(first["vision"]["model"], "host")
        self.assertEqual(first["vision"]["zoomed"], 1)
        self.assertEqual(first["coverage"]["workers"], 1)
        self.assertEqual(len(self.model.chunks), 2)
        self.env["PYTHONIOENCODING"] = "gbk"
        result = drive("--stdio")
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["checkpoint"]["covered"], 2)
        self.assertEqual(self.model.images, 2)
        self.assertEqual(len(self.model.chunks), 2)
        self.assertEqual(json.loads(self.cli("status", "--summary").stdout), result)
        self.assertEqual(json.loads(self.cli(*args, "--stdio").stdout)["result"], result)
        receipts = [load(p)["receipt"] for p in self.folder.rglob("receipts/*.json")]
        self.assertEqual({r["driver"] for r in receipts}, {"host", "stdio"})
        with patch.object(dsh, "available", return_value=False):
            self.assertEqual(verify_resume.audit(self.folder, 2, 2)["receipts"]["matched"], 2)
            folder = self.folder / "vision"
            report = load(next(folder.glob("*.report.json")))
            row, = report["rows"]
            file = folder / (row["calls"][1] + ".json")
            event = load(file)
            event["receipt"]["image_sha256"].reverse()
            save(file, event)
            with self.assertRaisesRegex(ValueError, "回执"):
                vision.verify_calls(folder, row, row["role"], [])

    def test_resume_only_requests_the_outstanding_zoom(self):
        picture = self.root / "a.png"
        picture.write_bytes(bitmap())
        self.cli("init", "--materials", str(picture))
        args = ["learn", "--stdio", "--allow-images", "--once"]
        answer = {"observation": "图中有字", "uncertain": "需放大", "zoom": [50, 100, 900, 900]}
        first = self.cli(*args, data=(json.dumps(answer) + "\n").encode(), ok=False)
        original, zoom = map(json.loads, first.stdout.splitlines())
        self.assertEqual(len(original["images"]), 1)
        self.assertEqual(len(zoom["images"]), 2)
        with patch.object(dsh, "available", return_value=False):
            report = verify_resume.audit(self.folder, 1, 1)
        self.assertTrue(report["ok"])
        self.assertEqual(report["imageTasks"]["needsZoomOnly"], 1)
        retry = self.cli(*args, ok=False)
        self.assertEqual(json.loads(retry.stdout), zoom)

    def test_legacy_learning_repairs_in_the_same_session(self):
        source, history = self.root / "a.csv", self.root / "b.txt"
        source.write_text(growth.TABLE, encoding="utf-8")
        history.write_text(growth.HISTORY, encoding="utf-8")
        self.command[3] = "kowiki.adaptive"
        self.cli("init", "--goal", "核对租约", "--input", str(source), "--history", str(history))
        answer = json.dumps(growth.Fake().answer("你从空白开始"))
        proc = self.cli("learn", "--step", "--stdio", data=("{ }\n" + answer + "\n").encode())
        first, retry, final = map(json.loads, proc.stdout.splitlines())
        self.assertIn("你从空白开始", first["prompt"])
        self.assertIn("上次输出有误", retry["prompt"])
        self.assertTrue(final["done"])
        self.assertEqual(final["result"]["done"], ["discover"])

    def test_stdio_attachments_and_disconnect_do_not_fall_back(self):
        page = bitmap()
        channel = host.Host("stdio")
        with (patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter")),
              redirect_stdout(io.StringIO()) as output,
              patch.object(sys, "stdin", io.TextIOWrapper(io.BytesIO(b'{"a":1}\n')))):
            raw, receipt = channel("check", images=[page])
            self.assertEqual(raw, '{"a":1}')
            self.assertEqual(receipt["driver"], "stdio")
            self.assertEqual(base64.b64decode(json.loads(output.getvalue())["images"][0]), page)
            with self.assertRaisesRegex(host.ChannelError, "断开"):
                channel("next")

    def test_host_drives_row_calculation_and_bound_outputs(self):
        from kowiki.agent import cli, definition
        from kowiki.tests import test_bound_delivery as bound, test_tabular_delivery as rows

        def deliver(bundle, source, scope, replies, options):
            name, data = source
            path = self.root / name
            path.write_bytes(data)
            folder = self.root / bundle["id"]
            agent = folder.with_suffix(".json")
            agent.write_text(definition.encode(bundle), encoding="utf-8")
            args = cli.parser().parse_args([
                "run", "--agent", str(agent), "--pin", bundle["digest"], "--input", str(path),
                "--scope", scope, "--out", str(folder), "--trial", "--host", *options,
            ])
            messages = iter(replies)

            def respond(event):
                self.assertFalse(event["done"])
                self.assertNotIn("operation", event)
                self.assertTrue(Path(event["promptFile"]).read_text(encoding="utf-8"))
                reply = Path(event["replyFile"])
                tmp = reply.with_suffix(".tmp")
                tmp.write_text(definition.encode(next(messages)), encoding="utf-8")
                tmp.rename(reply)

            with patch.object(dsh, "run", side_effect=AssertionError), patch.object(host, "emit", respond):
                result = cli.execute(args)
            self.assertTrue(result["done"] and result["ok"])
            _, run, _, files, checked, changed = cli.read_result(folder, bundle)
            self.assertFalse(changed or run["incomplete"])
            self.assertEqual([s["receipt"]["driver"] for s in run["steps"]], ["host"] * len(replies))
            return set(files), checked

        columns = [x for name in rows.COLUMNS for x in ("--column", name)]
        files, _ = deliver(rows.bundle(), rows.inputs()[0], "核对范围",
                           [rows.SOURCE, rows.TRIAL, rows.DRAFT, rows.DONE], ["--tabular", *columns])
        self.assertEqual(files, {"xlsx"})
        files, checked = deliver(bound.bundle(), bound.INPUT[0], "试做",
                                 [bound.RECORD, bound.COMPUTE, bound.draft(bound.runner()), *bound.INSPECT, bound.DONE], [])
        self.assertEqual(files, {"xlsx", "docx", "pptx"})
        self.assertTrue(checked["fileCheck"]["alignment"]["matchesResult"])

    def test_pinned_operation_never_becomes_a_model_prompt(self):
        from kowiki.agent import cli, package
        from kowiki.tests import test_bound_delivery as bound

        spec = bound.bundle(bound.host_spec())
        manifest = json.loads(package.entries(spec)["manifest.json"])
        self.assertNotIn("host", manifest)
        self.assertNotIn("dsh", manifest)
        self.assertEqual(manifest["requiredOperation"]["id"], bound.TOOLS[0])
        pin = "@".join(bound.TOOLS)
        channel = host.Host("stdio")
        for invoke, key in ((host.Host("host"), pin), (None, pin), (channel, pin + "0")):
            with self.assertRaisesRegex(ValueError, "只读工具"):
                cli._result_tools(spec, key, invoke)
        operation = cli._result_tools(spec, pin, channel)[bound.TOOLS]
        with redirect_stdout(io.StringIO()) as output, patch.object(sys, "stdin", io.StringIO("")):
            with self.assertRaisesRegex(host.ChannelError, "断开"):
                operation({"inputs": {}, "options": {}})
            with self.assertRaisesRegex(host.ChannelError, "关闭"):
                channel("next")
        frame = json.loads(output.getvalue())
        self.assertEqual(set(frame), {"done", "operation", "request"})
        self.assertEqual(frame["operation"]["id"], bound.TOOLS[0])

    def test_one_exchange_at_a_time_even_across_worker_pools(self):
        first_sent, second_started, second_sent, release = Event(), Event(), Event(), Event()
        channel = host.Host("host")

        def exchange(prompt, images, timeout):
            if prompt == "first":
                first_sent.set()
                self.assertTrue(release.wait(5))
            else:
                second_sent.set()
            return json.dumps({"id": prompt}).encode()

        def submit():
            second_started.set()
            return channel("second")

        with patch.object(host, "_files", exchange), ThreadPoolExecutor(2) as pool:
            first = pool.submit(channel, "first")
            self.assertTrue(first_sent.wait(5))
            second = pool.submit(submit)
            try:
                self.assertTrue(second_started.wait(5))
                self.assertFalse(second_sent.wait(0.15))
            finally:
                release.set()
            self.assertEqual([json.loads(f.result()[0])["id"] for f in (first, second)], ["first", "second"])

    def test_modified_attachment_and_timeout_leave_no_valid_reply(self):
        def tamper(event):
            Path(event["images"][0]).write_bytes(bitmap(color="green"))
            Path(event["replyFile"]).write_bytes(b"{}")

        channel = host.Host("host")
        with patch.object(host, "emit", tamper), self.assertRaisesRegex(host.ChannelError, "图片已改变"):
            channel("read", images=[bitmap()])
        with redirect_stdout(io.StringIO()) as event, self.assertRaisesRegex(host.ChannelError, "超时"):
            host.Host("host")("read", timeout=0)
        self.assertFalse(Path(json.loads(event.getvalue())["promptFile"]).exists())
