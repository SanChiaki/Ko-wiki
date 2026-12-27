"""Score frozen output without Studio. Exercise cases send just the selected inputs."""

from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from kowiki import sources
from kowiki.agent import cli as engine
from kowiki.agent import definition, host, separation
from kowiki.agent.artifacts import native
from kowiki.agent.runtime import Run
from kowiki.quality import cli, policy, rubric, validation
from kowiki.sources import fingerprint
from kowiki.tests import agent_fixture as fixture


class ReviewPolicy(unittest.TestCase):
    def test_explicit_review_choices_round_trip_and_reject_coercion(self):
        policy_view = policy.describe()
        options = policy_view["reviewChoices"]
        self.assertEqual([policy.review_percent(p) for p, _ in options], [100, 50, 0])
        self.assertEqual(json.loads(json.dumps(options)), options)
        for wrong in (None, False, True, 0.0, 25, 101, "0", "", [], {}):
            with self.subTest(wrong=wrong), self.assertRaises(ValueError):
                policy.review_percent(wrong)
        options.clear()
        self.assertEqual(len(policy.describe()["reviewChoices"]), 3)


class ConnectorReview(unittest.TestCase):
    def test_detect_crossings_without_flagging_ports_or_decorations(self):
        def node(key, x, y, value="标签"):
            return {
                "id": key,
                "token": "p/" + key,
                "kind": "box",
                "value": value,
                "overflow": False,
                "fit": 18,
                "x": x,
                "y": y,
                "w": 20,
                "h": 20,
            }

        def crossings(points):
            wire = {
                "id": "edge",
                "token": "p/edge",
                "kind": "line",
                "start": "a",
                "end": "b",
                "points": points,
            }
            page = {
                "number": 2,
                "items": [
                    node("a", 0, 0),
                    node("b", 80, 0),
                    node("text", 40, 0),
                    node("paint", 20, 0, ""),
                    wire,
                ],
            }
            result = native.review_scene({"pages": [page]})
            self.assertTrue(result["ok"])  # human review, never infer a business error
            return result["crossings"]

        for points in ([10, 10, 90, 10], [90, 18, 10, 2], [50, 30, 50, -10]):
            self.assertEqual(
                crossings(points), [{"page": 2, "line": "p/edge", "through": "p/text"}]
            )
        for points in (
            [10, 0, 90, 0],
            [10, 10, 35, 10],
            [50, 30, 50, 30],
            [0, 50, 90, 50],
        ):
            self.assertEqual(crossings(points), [])


class OfflineQuality(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.approve_definition()
        self.root = x.root
        self.agent = self.root / "agent.json"
        raw = x.download_agent("trialJson")
        self.agent.write_bytes(raw)
        self.spec = json.loads(raw)
        self.dest = self.root / "result"
        self.out = self.root / "report.json"
        self.options = [
            "--agent",
            str(self.agent),
            "--trial",
            "--pin",
            self.spec["digest"],
            "--out",
            str(self.out),
        ]

    def run_agent(self):
        result = Run(
            self.spec,
            [("归还.csv", fixture.history.fixture.TABLE.encode())],
            "R1",
            pin=self.spec["digest"],
            allow_trial=True,
            render_check=False,
        ).drive_flash()
        engine._save(result, self.dest)

    def compare(self):
        args = [
            "run",
            *self.options,
            "--dir",
            str(self.dest),
            "--rubric",
            str(self.root / "standards.xlsx"),
            "--gold",
            str(self.root / "reference.pptx"),
        ]
        return cli.execute(cli.arguments().parse_args(args))

    def test_visual_quality_needs_no_reference_but_requires_explicit_remote_consent(self):
        from PIL import Image
        from kowiki.agent import dsh
        from kowiki.tests.test_visual_quality import flash

        self.run_agent()
        folder = self.root / "pages"
        folder.mkdir()
        Image.new("RGB", (320, 180), "black").save(folder / "page1.png")
        args = ["run", *self.options, "--dir", str(self.dest), "--actual-images", str(folder),
                "--visual-profile", "briefing", "--visual-quality", "--cache-dir", str(self.root / "cache")]
        with patch.dict(os.environ, KOWIKI_VISION_PROVIDER="dsh"), patch.object(dsh, "run", side_effect=flash) as reader:
            with self.assertRaisesRegex(ValueError, "发送"):
                cli.execute(cli.arguments().parse_args(args))
            reader.assert_not_called()
            self.assertFalse(self.out.exists())
            with self.assertRaisesRegex(ValueError, "双图"):
                cli.execute(cli.arguments().parse_args([*args, "--multimodal", "--allow-dsh"]))
            for _ in range(2):
                cli.execute(cli.arguments().parse_args([*args, "--allow-dsh"]))
                result = json.loads(self.out.read_bytes())
                self.assertFalse(result["businessAccepted"])
                delivery = result["delivery"]
                self.assertEqual(delivery["deliveryMode"], "autonomous")
                self.assertEqual([x["key"] for x in delivery["dimensions"]],
                                 ["elements", "decisions", "evidence", "visual", "fidelity"])
                self.assertIsNone(delivery["factors"]["fidelity"])
                quality = delivery["visualQuality"]
                self.assertEqual(quality["task"]["profile"], "briefing")
                self.assertEqual(quality["modelReview"]["pageMean"], 100)
                self.assertIsNone(quality["score"])
                self.assertNotEqual(delivery["state"], "pass")
                self.out.unlink()
            reader.assert_called_once()

    def test_host_comparison_checks_receipts_not_only_output_text(self):
        self.run_agent()
        initial = len(self.x.runner.prompts)
        report = self.root / "download.json"
        pptx = self.dest / "delivery.pptx"
        args = [
            "hosts",
            *self.options,
            "--dir",
            str(self.dest),
            "--web-report",
            str(report),
            "--web-pptx",
            str(pptx),
        ]
        run = json.loads((self.dest / "run.json").read_bytes())
        review = json.loads((self.dest / "evaluation.json").read_bytes())

        def compare(*extra):
            report.write_text(json.dumps({"run": run, "review": review}))
            return cli.execute(cli.arguments().parse_args(args + list(extra)))

        self.assertTrue(compare()["conditionsMatch"])
        data = json.loads(self.out.read_bytes())
        self.assertTrue(data["sameReceipt"])
        self.assertFalse(data["businessAccepted"])
        self.out.unlink()
        with self.assertRaisesRegex(ValueError, "dsh Flash"):
            compare("--dsh-flash")
        run["steps"][0]["receipt"]["input_sha256"] = "e" * 64
        with self.assertRaisesRegex(ValueError, "回执已变化"):
            compare()
        # A host can change a prompt and record a new internally consistent run.
        # A cross-host comparison must still catch that change.
        run["id"] = fingerprint({k: v for k, v in run.items() if k != "id"})
        with self.assertRaisesRegex(ValueError, "首轮模型请求"):
            compare()
        review["businessAccepted"] = True
        with self.assertRaisesRegex(ValueError, "原始评测"):
            compare()
        self.assertEqual(len(self.x.runner.prompts), initial)
        self.assertFalse(self.out.exists())

    def test_reference_is_not_independent_after_learning_or_unclassified_match(self):
        from kowiki.quality.assessment import _guard_match
        from kowiki.workspace import files
        from kowiki.workspace.store import Store

        store = Store(self.root / "check")
        state = {"id": "assessment", "docs": {}}
        raw = fixture.reference()
        gold = files.register(store, state, "renamed.pptx", raw, "gold")
        old = {"sha": gold["sha"]}
        sealed = {**old, "purpose": "sealed"}
        # A re-saved Office file can differ byte for byte and still match its content.
        learned = {
            "sha": "a" * 64,
            **separation.input_signature(sources._decode(raw, ".pptx")),
            "purpose": "study",
        }
        for expected, guards in (
            (None, []),
            ("sealed", [sealed]),
            ("unknown", [old]),
            ("unknown", [old, sealed]),
            ("study", [learned, sealed, old]),
        ):
            state["deliveryGuards"] = guards
            self.assertEqual(_guard_match(store, state, gold), expected)
        self.spec["guards"].append(learned)
        self.spec.pop("digest")
        self.spec["digest"] = fingerprint(self.spec)
        self.agent.write_text(definition.encode(self.spec))
        self.options[self.options.index("--pin") + 1] = self.spec["digest"]
        self.run_agent()
        self.assertFalse(any(learned["content"] in p for p in self.x.runner.prompts))
        (self.root / "reference.pptx").write_bytes(raw)
        (self.root / "standards.xlsx").write_bytes(
            rubric.workbook(
                [
                    {
                        "page": "1",
                        "label": "主标题",
                        "op": "contains",
                        "expected": "归还",
                        "critical": True,
                    }
                ]
            )
        )
        self.compare()
        report = json.loads(self.out.read_bytes())["delivery"]
        self.assertTrue(report["trainingOverlap"])
        self.assertEqual(report["referenceGuard"], "study")
        self.assertIn("回归", report["referenceCaution"])
        self.assertNotEqual(report["state"], "pass")

    def test_vision_requires_dsh_consent_and_keeps_image_order(self):
        from PIL import Image

        from kowiki.agent import dsh
        from kowiki.registry import digest
        from kowiki.tests.test_page_vision import flash

        self.run_agent()
        gold = self.root / "reference.pptx"
        gold.write_bytes(fixture.reference())
        args = ["run", *self.options, "--dir", str(self.dest), "--gold", str(gold), "--multimodal"]
        images = []
        for name, color in [("gold", "yellow"), ("actual", "blue")]:
            folder = self.root / name
            folder.mkdir()
            Image.new("RGB", (320, 180), color).save(folder / "1.png")
            images.append(digest((folder / "1.png").read_bytes()))
            args.extend(["--" + name + "-images", str(folder)])
        with patch.dict(os.environ, KOWIKI_VISION_PROVIDER="dsh"), patch.object(dsh, "run", side_effect=flash) as run:
            with self.assertRaisesRegex(ValueError, "发送"):
                cli.execute(cli.arguments().parse_args(args))
            run.assert_not_called()
            cli.execute(cli.arguments().parse_args([*args, "--allow-dsh"]))
            run.assert_called_once()
        report = json.loads(self.out.read_bytes())
        result = report["delivery"]["pages"][0]["multimodal"]
        self.assertEqual(result["receipts"][0]["image_sha256"], images)
        self.assertEqual(result["verdict"], "different")
        self.assertFalse(report["businessAccepted"])

        def exchange(prompt, images, timeout):
            return flash(prompt, images=images, timeout=timeout)[0].encode()

        self.out.unlink()
        with (patch.object(host, "_files", exchange),
              patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter"))):
            cli.execute(cli.arguments().parse_args([*args, "--host"]))
        current = json.loads(self.out.read_bytes())["delivery"]["pages"][0]["multimodal"]
        self.assertEqual(current["verdict"], result["verdict"])
        self.assertEqual(current["receipts"][0]["driver"], "host")
        self.assertEqual(current["receipts"][0]["image_sha256"], images)

    def test_trusted_render_and_reusable_cache_never_open_or_copy_the_reference(self):
        from kowiki.quality import visual
        from kowiki.registry import digest
        from kowiki.tests.test_page_vision import export

        self.run_agent()
        raw = (self.dest / "delivery.pptx").read_bytes()
        gold = self.root / "reference.pptx"
        gold.write_bytes(fixture.reference())
        cache = self.root / "images"
        args = ["run", *self.options, "--dir", str(self.dest), "--gold", str(gold),
                "--trusted-local", "--cache-dir", str(cache)]
        opened = []

        def render(root):
            opened.append((root / "draft.pptx").read_bytes())
            export(root)

        with patch.object(visual, "_renderers", return_value=[("合成渲染", render)]):
            for mode in ("autonomous", "template"):
                cli.execute(cli.arguments().parse_args([*args, "--delivery-mode", mode]))
                d = json.loads(self.out.read_bytes())["delivery"]
                self.assertEqual(d["deliveryMode"], mode)
                self.assertEqual(d["visualQuality"]["renderer"], "合成渲染")
                self.assertFalse(d["rendering"]["combined"])
                self.assertIsNotNone(d["factors"]["fidelity"])
                self.assertEqual("fidelity" in d["weights"], mode == "template")
                self.out.unlink()
        self.assertEqual(opened, [raw])
        self.assertFalse(list(cache.rglob(digest(gold.read_bytes()))))
        self.assertFalse(list(cache.rglob(digest(raw))))

    def test_actual_bytes_and_coverage(self):
        self.run_agent()
        baseline = len(self.x.runner.prompts)
        (self.root / "reference.pptx").write_bytes(fixture.reference())
        rules = [
            {
                "page": "1",
                "label": "独立故障",
                "op": "contains",
                "expected": "剩余 999 件",
                "critical": True,
            }
        ]
        (self.root / "standards.xlsx").write_bytes(rubric.workbook(rules))
        result = self.compare()
        self.assertEqual(result["delivery"], "blocked")
        self.assertEqual(len(self.x.runner.prompts), baseline)
        report = json.loads(self.out.read_bytes())
        self.assertEqual(report["policy"], policy.describe())
        self.assertFalse(report["businessAccepted"])
        self.assertEqual(report["ontology"]["state"], "unmeasured")
        self.assertIn("独立故障", report["delivery"]["blockers"])
        self.assertTrue(report["delivery"]["pages"])
        self.assertTrue(report["delivery"]["evidence"]["rows"])
        with self.assertRaisesRegex(ValueError, "已存在"):
            self.compare()
        self.out.unlink()
        path = self.dest / "lineage.json"
        old = path.read_bytes()
        path.write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "血缘"):
            self.compare()
        path.write_bytes(old)
        path = self.dest / "delivery.pptx"
        path.write_bytes(path.read_bytes() + b"changed")
        with self.assertRaisesRegex(ValueError, "成品"):
            self.compare()
        self.assertFalse(self.out.exists())

    def test_exercise_never_includes_expected_value(self):
        fields, results = validation.schema(self.spec["graph"])
        result = next(v for v in results.values() if v["keys"])
        key = result["keys"][0]
        value = 3 if fields[key]["type"] in ("integer", "number") else "R1"
        cases = self.root / "cases.json"
        cases.write_text(
            json.dumps(
                [
                    {
                        "kind": "behavior",
                        "label": "HELD_OUT_LABEL",
                        "object": result["decision"],
                        "result": result["id"],
                        "input": {key: value},
                        "expected": "NEVER_SEND_THIS",
                    }
                ]
            )
        )
        args = cli.arguments().parse_args(
            ["exercise", *self.options, "--cases", str(cases), "--allow-dsh"]
        )
        requests = []

        def respond(folder, job, invoke=None):
            requests.append(job)
            return {"status": "unknown", "value": None}

        with (
            patch.object(validation, "_run", respond),
            patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh"}),
        ):
            self.assertEqual(cli.execute(args)["passed"], 0)
        self.assertEqual(len(requests), 1)
        sent = json.dumps(requests)
        self.assertNotIn("NEVER_SEND_THIS", sent)
        self.assertNotIn("HELD_OUT_LABEL", sent)
        self.assertIn(key, requests[0]["input"])
        self.out.unlink()
        args = cli.arguments().parse_args(["exercise", *self.options, "--cases", str(cases), "--host"])
        answer = json.dumps({"status": "unknown", "value": None, "used": [], "reason": "资料不足"})
        with patch.object(host, "_files", return_value=answer.encode()) as call:
            self.assertEqual(cli.execute(args)["passed"], 0)
        call.assert_called_once()
        self.assertNotIn("NEVER_SEND_THIS", call.call_args.args[0])
        self.assertNotIn("HELD_OUT_LABEL", call.call_args.args[0])

        # A broken pipe must fail the operation instead of filing a failed grade.
        import io
        import sys
        from contextlib import redirect_stderr, redirect_stdout

        self.out.unlink()
        with (patch.object(sys, "stdin", io.StringIO()), redirect_stdout(io.StringIO()) as output,
              redirect_stderr(io.StringIO()) as error):
            code = cli.main(["exercise", *self.options, "--cases", str(cases), "--stdio"])
        self.assertNotEqual(code, 0)
        self.assertIn("断开", error.getvalue())
        self.assertFalse(json.loads(output.getvalue())["done"])
        self.assertFalse(self.out.exists())
