"""Round-trip synthetic drawing commands and verify targeted repair feedback."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from pptx import Presentation

from kowiki.agent import canvas, review
from kowiki.agent.artifacts import scene
from kowiki.tests import agent_fixture, test_host_contract
from kowiki.workspace import deck


class CanvasFeedback(unittest.TestCase):
    def setUp(self):
        doc = {"name": "盘点.csv", "sha": "e" * 64}
        self.facts = {
            "qty": {
                "label": "库存",
                "value": 4,
                "verified": True,
                "evidence": [{**doc, "ref": "src", "location": "T1!A2"}],
            },
            "check": {
                "label": "复核",
                "value": "核对库存",
                "parents": ["qty"],
                "kind": "decision",
                "object": "review_stock",
            },
        }
        self.project = {
            "kind": "agent",
            "id": "stock",
            "name": "合成盘点",
            "rev": 1,
            "docs": {"src": doc},
            "records": self.facts,
            "deliveryPlan": {"formats": ["pptx"]},
        }
        self.graph = {"decisions": {"review_stock": {"label": "复核"}}}
        self.note = {
            "id": "note",
            "text": "{{qty}} 件",
            "box": [90, 130, 220, 60],
            "size": 11.5,
        }
        self.panel = {
            "id": "bg",
            "kind": "box",
            "box": [48, 100, 1100, 500],
            "fill": "#F1F5FB",
        }

    def draw(self, *items):
        self.project["pages"] = canvas.draw(
            {"pages": [{"title": "库存", "items": list(items)}]}, self.facts, {}
        )

    def check(self, **kwargs):
        return review.report(self.project, self.graph, render_check=False, **kwargs)

    def test_decorations_under_native_table_and_readback_rejects_reordering(self):
        self.draw(
            self.note,
            {
                "id": "stock",
                "kind": "table",
                "rows": [["数量"], ["{{qty}}"]],
                "box": [80, 200, 680, 128],
                "size": 10.5,
            },
            self.panel,
            {"id": "dot", "kind": "ellipse", "text": " ", "box": [70, 110, 40, 40]},
        )
        report, files, view = self.check()
        self.assertEqual(report["counts"]["error"], 0)
        self.assertTrue(report["fileCheck"]["ok"])
        self.assertEqual(view["trace"]["p1/bg"]["status"], "template")
        self.assertEqual(view["trace"]["p1/stockr1c0"]["direct"], ["qty"])
        self.assertEqual(view["trace"]["p1/note"]["direct"], ["qty"])
        self.assertEqual(report["fileCheck"]["traceability"]["linked"], 2)
        self.assertTrue(
            any("字号偏小" in text for text in report["layout"]["warnings"])
        )
        deck = Presentation(BytesIO(files["pptx"]))
        slide = deck.slides[0]
        self.assertEqual([s.name for s in slide.shapes][:2], ["kw:p1/bg", "kw:p1/dot"])
        self.assertTrue(slide.shapes[2].has_table)
        self.assertEqual(slide.shapes[2].table.cell(1, 0).text, "4")
        panel = slide.shapes[0]._element
        panel.getparent().append(panel)
        raw = BytesIO()
        deck.save(raw)
        tampered, _, _ = self.check(exports={"pptx": raw.getvalue()})
        self.assertEqual(tampered["status"], "blocked")
        self.assertIn("装饰背景未置底", str(tampered["fileCheck"]["errors"]))

    def test_real_content_cannot_opt_out_of_collision_checks(self):
        self.draw(self.note, {**self.panel, "refs": ["qty"], "decoration": True})
        report, _, view = self.check()
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(view["trace"]["p1/bg"]["value"], "4")
        self.assertIn("内容重叠", report["layout"]["errors"][0])
        self.draw(self.note, self.panel)
        self.project["pages"] = canvas.revise(
            self.project["pages"], [{"token": "p1/bg", "text": "{{qty}}"}], self.facts
        )
        self.assertEqual(self.check()[0]["status"], "blocked")

    def test_workbench_text_edit_turns_background_into_checked_content(self):
        self.draw(self.note, self.panel)
        self.project.update(fields={}, agentRun={"kind": "delivery"})
        deck.edit(
            self.project,
            {"op": "edit", "page": "p1", "item": "bg", "props": {"text": "{{qty}}"}},
            "reviewer",
        )
        report, _, view = self.check()
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(view["trace"]["p1/bg"]["direct"], ["qty"])
        self.assertEqual(view["trace"]["p1/bg"]["status"], "edited")
        self.assertNotIn("decoration", view["pages"][0]["items"][-1])

    def test_oversized_feedback_is_bounded_but_complete_audit_remains(self):
        self.draw(*[{**self.note, "id": f"n{i}"} for i in range(12)])
        report, _, view = self.check()
        feedback = review.summary(report, view=view)
        self.assertEqual(len(feedback["repairTargets"]), 10)
        self.assertEqual(feedback["repairTargetsOmitted"], 2)
        self.assertEqual(len(report["layout"]["errors"]), 66)
        self.assertEqual(feedback["counts"]["error"], 66)
        self.assertEqual(feedback["status"], "blocked")

    def test_edit_reasons_distinguish_unverified_facts_and_real_endpoint_changes(self):
        self.facts["qty"]["verified"] = False
        self.draw(
            {**self.note, "id": "left"},
            {**self.note, "id": "right", "box": [940, 130, 220, 60]},
            {"id": "link", "kind": "line", "from": "left", "to": "right"},
        )
        view = scene.resolve(self.project, self.facts)
        trace = deepcopy(view["trace"])
        reasons = scene.edit_reasons(view)
        for token in ("p1/left", "p1/right", "p1/link"):
            self.assertEqual(trace[token]["status"], "edited")
            self.assertEqual(reasons[token], "unverified")
        self.assertEqual(view["trace"], trace)
        del view["trace"]["p1/left"]["origin"]
        self.assertNotIn("p1/link", scene.edit_reasons(view))
        for item in self.project["pages"][0]["items"]:
            if item["id"] == "left":
                item["origin"] = {"type": "manual"}
        reasons = scene.edit_reasons(scene.resolve(self.project, self.facts))
        self.assertEqual(reasons["p1/left"], "modified")
        self.assertEqual(reasons["p1/link"], "modified")
        self.assertEqual(reasons["p1/right"], "unverified")

    def test_crossing_reports_line_endpoints_and_obstructing_element(self):
        self.draw(
            {**self.note, "id": "left", "box": [48, 160, 128, 42]},
            {**self.note, "id": "right", "box": [1000, 160, 128, 42]},
            {**self.note, "id": "mid", "box": [400, 160, 128, 42]},
            {"id": "link", "kind": "line", "from": "left", "to": "right"},
        )
        report, _, view = self.check()
        feedback = review.summary(report, view=view)
        targets = {t["token"]: t for t in feedback["repairTargets"]}
        self.assertEqual(set(targets), {"p1/link", "p1/mid"})
        self.assertTrue(targets["p1/link"]["requiresDraft"])
        self.assertEqual(targets["p1/link"]["endpoints"], ["p1/left", "p1/right"])
        self.assertEqual(targets["p1/link"]["box"], [176, 181, 824, 0])
        self.assertEqual(targets["p1/link"]["related"], ["p1/mid"])
        self.assertEqual(targets["p1/mid"]["box"], [400, 160, 128, 42])

    def test_fractional_size_tries_lower_bound_and_reports_real_overflow(self):
        item = {"size": 13.6, "kind": "text", "h": 16.8, "w": 120}
        self.assertEqual(scene.wrap("核对", item), (["核对"], 13, False))
        self.assertEqual(scene.wrap("核对", {**item, "h": 14}), (["核对"], 13, True))
        self.assertEqual(scene.wrap("核对", {**item, "size": 11.5})[1], 11.5)

    def test_batch_diagnostics_are_local_and_rejected_edits_are_atomic(self):
        with self.assertRaises(ValueError) as err:
            self.draw(
                {**self.note, "id": "head"},
                {**self.note, "id": "font", "size": 9.9},
                {**self.note, "id": "data", "text": "{{unknown}}"},
                {**self.note, "id": "origin", "refs": ["absent"]},
            )
        for hit in ("header:false", "p1/font", "字号", "p1/data", "unknown", "absent"):
            self.assertIn(hit, str(err.exception))
        for size in (True, 90.1, float("nan"), float("inf"), "12"):
            with self.subTest(size=size), self.assertRaises(ValueError):
                self.draw({**self.note, "size": size})
        self.draw(self.note, self.panel)
        before = deepcopy(self.project["pages"])
        with self.assertRaisesRegex(ValueError, "p1/bg.*p1/note"):
            canvas.revise(
                self.project["pages"],
                [
                    {"token": "p1/head", "text": "不应保存"},
                    {"token": "p1/bg", "refs": ["qty"]},
                    {"token": "p1/note", "size": -10},
                ],
                self.facts,
            )
        self.assertEqual(self.project["pages"], before)

    def test_feedback_pairs_exact_tokens_and_clears_after_repair(self):
        self.draw(
            {**self.note, "id": "t"},
            {**self.note, "id": "title", "box": [80, 29, 430, 55]},
            self.panel,
        )
        self.project["pages"] = canvas.revise(
            self.project["pages"],
            [{"token": "p1/head", "text": "复核工作稿"}],
            self.facts,
        )
        report, _, view = self.check()
        summary = review.summary(report, view=view)
        self.assertEqual(summary["unlinkedDecisions"], ["check"])
        targets = {row["token"]: row for row in summary["repairTargets"]}
        self.assertEqual(set(targets), {"p1/head", "p1/title"})
        self.assertTrue(targets["p1/head"]["missingSource"])
        self.assertEqual(targets["p1/title"]["related"], ["p1/head"])
        self.assertEqual(targets["p1/title"]["text"], "{{qty}} 件")
        self.assertEqual(targets["p1/title"]["box"], [80, 29, 430, 55])
        self.assertNotIn("repairTargets", review.summary(report))
        self.project["pages"] = canvas.revise(
            self.project["pages"],
            [
                {"token": "p1/head", "refs": ["check"]},
                {"token": "p1/title", "box": [84, 214, 430, 55]},
            ],
            self.facts,
        )
        report, _, view = self.check()
        summary = review.summary(report, view=view)
        self.assertEqual(summary["repairTargets"], [])
        self.assertEqual(summary["unlinkedDecisions"], [])
        self.assertEqual(summary["linked"], summary["elements"])
        self.assertEqual(summary["counts"]["error"], 0)
        self.assertFalse(report["businessAccepted"])


class FeedbackParity(unittest.TestCase):
    def test_portable_and_workspace_repair_the_same_draft_without_inspect(self):
        host = test_host_contract.HostContract()
        self.addCleanup(host.doCleanups)
        host.setUp()
        original = agent_fixture.task

        def task(prompt):
            request = original(prompt)
            if request["tool"] == "draft":
                items = request["pages"][0]["items"]
                items[0].update(box=[48, 38, 1150, 62], size=27.5)
                items.append({"id": "panel", "kind": "box", "box": [40, 96, 1200, 550]})
            if request["tool"] == "finish":
                ctx = json.loads(prompt.split(agent_fixture.MARK, 1)[1])
                event = ctx["events"][-1]
                feedback = event["result"]["preview"]
                if event["tool"] == "draft":
                    self.assertEqual(feedback["status"], "blocked")
                    targets = {row["token"]: row for row in feedback["repairTargets"]}
                    self.assertEqual(set(targets), {"p1/head", "p1/note"})
                    self.assertEqual(targets["p1/note"]["refs"], ["audit"])
                    return {
                        "tool": "edit",
                        "changes": [{"token": "p1/note", "box": [48, 105, 1150, 62]}],
                    }
                self.assertEqual(event["tool"], "edit")
                self.assertEqual(feedback["counts"]["error"], 0)
                self.assertEqual(feedback["repairTargets"], [])
            return request

        with patch.object(agent_fixture, "task", task):
            standalone, workspace = host.standalone(), host.workspace()
        self.assertEqual(len(standalone[2]), 4)
        self.assertEqual(standalone, workspace)
