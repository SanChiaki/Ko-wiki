"""A manual can explain a rule but does not define the shape of historical outputs."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR

from kowiki.adaptive import author
from kowiki.agent.authoring import families, interview, pipeline, references, trial
from kowiki.agent.authoring.session import Session, discover, start
from kowiki.tests.test_growth import HISTORY, TABLE, Fake
from kowiki.tests.test_native_inputs import binary, page


class Reader(Fake):
    def answer(self, instruction):
        payload = json.loads(self.prompts[-1].split("\n材料\n")[1])
        if "归纳需要业务权衡" in instruction:
            if not payload.get("referenceReads"):
                return {"readReferences": [{"ref": "ref1@1", "search": "展品例外"}]}
            original = super().answer(instruction)
            found = payload["referenceReads"][0]["items"][0]
            original["decisions"][0]["evidence"].append({"source": found["source"], "quote": "展品例外"})
            return original
        return super().answer(instruction)


class StudyReferences(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.book = self.root / "records.csv"
        self.book.write_text(TABLE)
        self.out = self.root / "history.txt"
        self.out.write_text(HISTORY)
        self.manual = self.root / "guidance.txt"
        self.manual.write_text("器材规则" * 10000 + "展品例外，另行核实。\n封存条款不公开\n")
        self.samples = self.root / "manual.pptx"
        doc = Presentation()
        for i in range(2):
            page(doc, "通用手册演示页" + "不能将示例当作租约" * 15 + str(i))
        self.samples.write_bytes(binary(doc))

    def session(self, hold=()):
        start(
            self.root / "study",
            "租约复查",
            [self.book],
            [self.out],
            references=[self.manual, self.samples],
            hold=hold,
        )
        return Session(self.root / "study", invoke=Reader())

    def test_expert_elements_are_study_guidance_only_in_cli(self):
        from kowiki.agent.authoring.__main__ import main

        sheet = self.root / "focus.txt"
        sheet.write_text("应关注归还方式\n不确定时应查凭证")
        folder = self.root / "guided"
        args = [
            "authoring", "--dir", str(folder), "init", "--goal", "租约复查",
            "--input", str(self.book), "--history", str(self.out),
            "--reference", str(self.samples), "--elements", str(sheet),
        ]
        with patch.object(sys, "argv", args):
            self.assertEqual(main(), {"status": "registered"})
        s = Session(folder, invoke=Fake())
        self.assertEqual(s.manifest["elementRefs"], ["ref2@1"])
        self.assertTrue(all(ref.startswith("out1@1/") for ref in s.examples))
        pipeline.advance(s)
        study = [p for p in s.invoke.prompts if "应关注归还方式" in p]
        self.assertTrue(study)
        for p in study:
            prompt, data = p.split("\n材料\n")
            index = json.loads(data)["referenceIndex"]
            self.assertEqual(index["ref2@1"]["use"], "elements")
            self.assertNotIn("use", index["ref1@1"])
            self.assertIn("不能据此推定", prompt)
        for tag in ("trial", "trial-queries", "decisions"):
            paths = list(folder.glob(f"calls/{tag}-1-*/call.json"))
            self.assertEqual(len(paths), 1, tag)
            prompt = json.loads(paths[0].read_text())["prompt"]
            if tag == "decisions":
                self.assertIn("动作说明写给业务专家", prompt)
                self.assertIn("result_fields", prompt)
            else:
                self.assertNotIn("动作说明写给业务专家", prompt)
                self.assertNotIn("应关注归还方式", prompt)
        for refs in (["in1@1"], ["out1@1"], ["ref2@1"] * 2, "ref2@1"):
            (folder / "intake.json").write_text(json.dumps({**s.manifest, "elementRefs": refs}))
            with self.assertRaisesRegex(ValueError, "专家要素表"):
                Session(folder)

    def test_older_studies_replay_the_original_action_instruction(self):
        folder = self.root / "semantic-v1"
        start(folder, "租约复查", [self.book], [self.out])
        path = folder / "intake.json"
        manifest = json.loads(path.read_text())
        manifest["actionStyle"] = "semantic-v1"
        path.write_text(json.dumps(manifest))
        old = Session(folder, invoke=Fake())
        pipeline.advance(old)
        old.verified_turn("decisions")
        self.assertTrue(any("动作说明写给业务专家" in p for p in old.invoke.prompts))
        self.assertFalse(any("result_fields" in p for p in old.invoke.prompts))

        folder = self.root / "earlier"
        start(folder, "租约复查", [self.book], [self.out])
        path = folder / "intake.json"
        manifest = json.loads(path.read_text())
        del manifest["actionStyle"]
        path.write_text(json.dumps(manifest))
        prior = Session(folder, invoke=Fake())
        pipeline.advance(prior)
        prior.verified_turn("decisions")
        self.assertTrue(prior.invoke.prompts)
        self.assertFalse(any("动作说明写给业务专家" in p for p in prior.invoke.prompts))

    def test_only_visible_history_can_be_inspected_during_contrast(self):
        doc = Presentation()
        slide = page(doc, "原件可见")
        first = slide.shapes[0]
        last = slide.shapes.add_textbox(6000000, 0, 1000000, 1000000)
        last.text = "归还"
        edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 5500000, 0)
        edge.begin_connect(first, 3)
        edge.end_connect(last, 1)
        slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, 5500000, 0)
        page(doc, "原件封存")
        page(doc, "原件另一组")
        history = self.root / "receipt.pptx"
        history.write_bytes(binary(doc))
        start(self.root / "exhibits", "核对原件", [self.book], [history],
              references=[self.manual], hold=["out1@1/slide:2"])
        s = Session(self.root / "exhibits")
        request = {"purpose": "对照原件", "ref": "out1@1"}
        jobs = [
            {**request, "id": "show", "location": "slide:1"},
            {**request, "id": "find", "search": "原件"},
            {"id": "count", "purpose": "统计输入", "sql": "SELECT COUNT(*) FROM T1"},
        ]
        evidence = trial.query_batch(s, "research", jobs, exhibits=["out1@1/slide:1"])
        view = trial.compact_results(evidence)
        self.assertEqual(view["show"]["role"], "history")
        marks = view["show"]["rows"][0][3]["marks"]
        links = [m[7:9] for m in marks if m[1] == "connector"]
        self.assertEqual(links, [[first.shape_id, last.shape_id], [None, None]])
        self.assertEqual(len(view["find"]["rows"]), 1)
        self.assertNotIn("另一组", str(view))
        self.assertNotIn("封存", str(view))
        self.assertTrue(view["count"]["rows"])
        self.assertEqual(s.layouts(["out1@1/slide:2"], marks=True), {})
        blocked = trial._investigate(s, [
            {**request, "id": "hidden", "location": "slide:2"},
            {**request, "id": "manual", "ref": "ref1@1", "location": "line:1"},
        ], [*s.examples, "out1@1/slide:2", "ref1@1/line:1"])
        self.assertTrue(all("error" in row for row in blocked.values()))
        # Without a grant the same request is blind, even with a known valid key.
        self.assertIn("error", trial._investigate(s, jobs[:1], ())["show"])
        self.assertIn("error", s.inputs.run(jobs[:1])["show"])

    def test_manual_is_searchable_only_during_study_never_a_delivery_example(self):
        s = self.session(["ref1@1/line:2", "out1@1/line:2"])
        self.assertTrue(list(families.groups(s.history)))
        self.assertFalse(list(families.groups(s.examples)))
        pipeline.advance(s)
        self.assertEqual(s.get("families"), [])
        self.assertFalse((s.path / "previews/references.json").exists())
        expected = self.manual.read_text().splitlines()[0]
        self.assertEqual(s.reading["files"][2]["characters"], len(expected))
        self.assertTrue(any(expected in prompt for prompt in s.invoke.prompts))
        self.assertFalse(any("referencePreview" in prompt for prompt in s.invoke.prompts))
        result = s.get("reference-reads/decisions-1")["results"][0]["items"][0]
        self.assertEqual(result["source"], "ref1@1/line:1")
        self.assertIn("展品例外", result["quote"])
        self.assertEqual(s.verified_turn("decisions")["decisions"][0]["evidence"][-1]["quote"], "展品例外")
        for stage in ("discover", "compare"):
            saved = s.verified_turn(stage)
            self.assertIn("rejectedSources", saved)
            s.put("turns/" + stage, {**saved, "rejectedSources": ["forged/source"]})
            with self.assertRaisesRegex(ValueError, "模型原始答复与记录不一致"):
                s.verified_turn(stage)
            s.put("turns/" + stage, saved)
        self.assertNotIn("封存条款", str(s.invoke.prompts))
        self.assertNotIn("封存金标", str(s.invoke.prompts))
        for prompt in s.invoke.prompts:
            if "你是出稿人" in prompt or "还没有任何本体" in prompt:
                self.assertNotIn("器材规则", prompt)
        for dim in "DORA":
            interview.record(s, "chase", dim, "待补证", by="测试", simulated=True)
        pipeline.advance(s)
        runtime, _ = author.replay(s, "revised")
        self.assertEqual(runtime.source.refs(), ["in1@1"])
        self.assertFalse(runtime.references)
        hit = runtime.inputs.run([{"id": "q", "purpose": "测试隔离", "ref": "ref1@1", "search": "展品例外"}])
        self.assertIn("error", hit["q"])

    def test_full_hold_cannot_be_substituted_with_a_manual(self):
        s = self.session(["out1@1/line:1", "out1@1/line:2"])
        with self.assertRaisesRegex(ValueError, "没有可学习的历史交付"):
            discover(s)
        self.assertEqual(s.invoke.prompts, [])

    def test_lookups_resume_at_the_visible_location_only(self):
        s = self.session(["ref1@1/line:2"])

        def run(**opts):
            return references.read(s.references, {"ref": "ref1@1", **opts})

        first = run(search="器材规则")
        second = run(**first["next"])
        self.assertEqual(second["next"]["offset"], 10)
        head = run(location="line:1")
        tail = run(**head["next"])
        self.assertEqual(tail["items"][0]["offset"], len(head["items"][0]["quote"]))
        self.assertFalse(run(search="封存条款")["items"])
        for query in (
            {"location": "line:2"},
            {"ref": "out1@1", "search": "答案"},
            {"ref": "in1@1", "location": "data!B2"},
            {"location": "line:1", "search": "器材"},
            {"search": "器材", "offset": -1},
        ):
            with self.assertRaises(ValueError):
                run(**query)
