"""Synthetic, cross-domain regression cases. No external processes or historical data."""

from __future__ import annotations

import base64
import json
import os
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, patch

from PIL import Image, ImageDraw

from kowiki.adaptive import briefing
from kowiki.agent.artifacts import fidelity, unit_review, units
from kowiki.agent.artifacts.output_review import inspect_files
from kowiki.agent.authoring import unit_learning
from kowiki.builder import repository, service
from kowiki.quality import visual
from kowiki.tests.test_native_delivery import sample
from kowiki.workspace import deck, model
from kowiki.workspace.store import Actor, Store


def definition():
    return {
        "name": "轮转清单",
        "purpose": "保管人逐项核对归还进度。",
        "repeat": "每个场馆一份。",
        "parts": [
            {
                "name": "范围",
                "kind": "text",
                "box": [0, 0, 100, 18],
                "anchors": ["轮转器材"],
            },
            {
                "name": "明细",
                "kind": "table",
                "box": [0, 18, 100, 82],
                "columns": ["状态", "项目", "处置与结果", "依据与适用条件/说明"],
                "subjects": ["待核"],
            },
        ],
        "ties": ["明细与登记一致。"],
        "reject": ["仅给说明，未列明细。"],
    }


def native():
    project = sample(layout="table")
    project["deliveryPlan"] = {"formats": ["pptx"]}
    project["docs"]["in1@1"] = {
        "ref": "in1@1",
        "name": "借用清单.xlsx",
        "sha": "abc",
        "role": "input",
    }
    for fact in project["records"].values():
        fact["evidence"][0]["sha"] = "abc"
        fact["claim"] = "pending"
    view = model.resolve(project)
    return project, view, deck.powerpoint(project, view)


def mark(x, y, w, h, text="", kind="shape"):
    return {
        "kind": kind,
        "text": text,
        "box": [x, y, w, h],
        "color": "222",
        "cells": [],
        "graphic": "",
    }


class DeliveryUnits(unittest.TestCase):
    def test_repair_points_to_the_list_that_exceeded_the_limit(self):
        for field in ("ties", "reject"):
            with self.assertRaisesRegex(ValueError, field + ".*18.*16"):
                units.unit({**definition(), field: ["示例"] * 18})

    def test_required_values_and_multiple_identifying_columns(self):
        spec = definition()
        spec["parts"][1].update(filled=["说明"], uniqueBy=["状态", "项目"])
        part = units.unit(spec)["parts"][1]
        self.assertEqual(part["filled"], ["依据与适用条件/说明"])
        rows = [
            ["状态", "项目", "处置与结果", "说明"],
            ["待核", "1", "未还", "记录"],
            ["待核", "2", "在库", "缺确认"],
        ]

        def issues():
            return [label for label, ok in unit_review._table_checks(part, rows) if not ok]

        self.assertEqual(issues(), [])
        rows[-1][-1] = "   "
        self.assertIn("每行必填", issues()[0])
        rows[-1][1] = "1"
        self.assertIn("唯一", issues()[-1])
        for wrong in (["未知"], ["说明", "依据与适用条件"]):
            spec["parts"][1]["filled"] = wrong
            with self.assertRaises(ValueError):
                units.unit(spec)

    def test_unlabelled_ledger_and_distributed_labels(self):
        part = {"name": "器材明细", "kind": "table", "subjects": ["A", "B"]}
        grid = units.unit({**definition(), "parts": [part]})["parts"][0]
        self.assertTrue(all(ok for _, ok in unit_review._table_checks(grid, [["A", "甲"], ["B", "乙"]])))
        diagram = {
            "name": "借还关系",
            "kind": "diagram",
            "anchors": ["外借", "在库", "归还"],
        }
        marks = [
            mark(0.1, 0.1, 0.5, 0.05, "外借"),
            mark(0.15, 0.35, 0.3, 0.1, "在库"),
            mark(0.4, 0.7, 0.3, 0.1, "归还"),
        ]
        marks.extend(
            [
                mark(0.2, 0.2, 0.2, 0.08),
                mark(0.6, 0.6, 0.2, 0.05),
                mark(0.7, 0.4, 0.1, 0.04),
            ]
        )
        pg = {"items": marks, "number": 1}
        spec = {**definition(), "parts": [diagram]}
        self.assertEqual(unit_learning.calibrate(spec, {"a": pg})["matched"], 0)
        p = unit_learning.propose(spec, {"a": pg, "b": pg})
        self.assertTrue(p["interpretation"])
        self.assertEqual(p["matched"], 2)
        self.assertNotIn("singleDiagram", diagram)
        diagram["singleDiagram"] = False
        self.assertEqual(unit_learning.propose(spec, {"a": pg, "b": pg})["matched"], 0)

    def test_stacked_symbols_are_not_independent(self):
        item = {**mark(0.1, 0.2, 0.05, 0.1, kind="picture"), "graphic": "a" * 20}
        obs = {"items": [item, dict(item)]}
        rule = {"symbol": "a" * 20, "count": 2}
        self.assertFalse(unit_review._fact(obs, {}, rule))
        obs["items"][1]["box"] = [0.25, 0.2, 0.05, 0.1]
        self.assertTrue(unit_review._fact(obs, {}, rule))

    def test_hidden_table_value_and_duplicate_tables(self):
        _, _, raw = native()
        spec = units.unit(definition())
        page = fidelity.extract(raw)[0]
        frame = next(i for i in page["items"] if i["kind"] == "table")
        where = unit_review._cell_positions(frame)
        self.assertGreater(len(where), 4)
        rows = unit_review._native_table(frame)
        facts = [
            {
                "part": "明细",
                "label": "检查单元格",
                "row": {rows[0][1]: rows[1][1], rows[0][2]: rows[1][2]},
            }
        ]
        canvas = Image.new("RGB", (1200, 800), "white")
        draw = ImageDraw.Draw(canvas)
        for x, y, w, h in where.values():
            draw.rectangle((x * 12, y * 8, (x + w) * 12, (y + h) * 8), outline="black", width=1)

        def paint(n):
            x, y, w, h = where[1, n]
            draw.rectangle(
                (
                    (x + 0.3 * w) * 12,
                    (y + 0.3 * h) * 8,
                    (x + 0.6 * w) * 12,
                    (y + 0.7 * h) * 8,
                ),
                fill="black",
            )

        def grade():
            buf = BytesIO()
            canvas.save(buf, format="PNG")
            return unit_review.page_checks(page, spec, facts=facts, rendered=buf.getvalue())

        paint(1)
        self.assertIn("渲染可见性", grade()["missing"][0])
        paint(2)
        self.assertEqual(grade()["missing"], [])
        a, b = deepcopy(frame), deepcopy(frame)
        b["cells"][0]["text"] = "不同表头"
        for c in a["cells"]:
            if c["text"] == rows[1][1]:
                c["text"] = "无关"
        split = {
            **page,
            "items": [i for i in page["items"] if i["kind"] != "table"] + [a, b],
        }
        self.assertTrue(unit_review.page_checks(split, spec, facts=facts)["missing"])

    def test_appearance_finds_unpaired_candidate_but_never_rescues_missing_checks(self):
        def png(at):
            frame = Image.new("RGB", (500, 240), "white")
            ImageDraw.Draw(frame).rectangle((at, 40, at + 110, 180), fill="navy")
            buf = BytesIO()
            frame.save(buf, format="PNG")
            return buf.getvalue()

        a, b, other = png(18), png(20), png(355)
        blank = [{"page": None, "missing": ["未定位"]}]
        result = unit_review.appearance([a, b], [other, a], blank)
        self.assertEqual(result["closest"], 2)
        self.assertTrue(result["needsReview"])
        self.assertEqual(result["lowerBound"], visual.similarity(a, b)["score"])
        match = [{"page": 1, "missing": []}]
        self.assertTrue(unit_review.appearance([a, b], [other, a], match)["needsReview"])
        self.assertFalse(unit_review.appearance([a, b], [a, other], match)["needsReview"])
        for refs in ([a], [a, a], [a, b"not a photo"]):
            with self.assertRaises(ValueError):
                unit_review.appearance(refs, [a], match)
        _, _, raw = native()
        report = units.audit(raw, [definition()], renders=[other], looks=[a, b])
        self.assertTrue(report["appearance"]["needsReview"])
        with self.assertRaises(ValueError):
            units.audit(raw, [definition()], looks=[a, b])

    def test_bad_selected_rule_does_not_turn_consistent_file_into_a_pass(self):
        project, view, raw = native()
        project["deliveryPlan"]["units"] = [{}]
        result = inspect_files(project, view, {"pptx": raw})
        self.assertTrue(result["fileConsistent"])
        self.assertFalse(result["ok"])
        self.assertIn("单元", result["errors"][-1])

    def test_selected_only_and_no_proposal_evidence(self):
        item = {
            **definition(),
            "examples": ["excluded"],
            "support": ["excluded"],
            "file": "excluded",
        }
        self.assertEqual(briefing.policy({"deliveryExamples": [item]}), {})
        active = briefing.policy({"units": [item], "formats": ["xlsx"]})
        self.assertEqual(active["formats"], ["xlsx", "pptx"])
        prefs = briefing.options(active)
        stage = briefing.describe(SimpleNamespace(goal="核对"), {}, prefs)
        self.assertIn("units", briefing.direction(prefs))
        self.assertNotIn("excluded", json.dumps(stage))
        changed = deepcopy(active)
        changed["units"][0]["parts"][1]["columns"].append("备注")
        self.assertNotEqual(
            stage["revision"],
            briefing.describe(SimpleNamespace(goal="核对"), {}, briefing.options(changed))["revision"],
        )

    def test_malformed_scope_and_literals(self):
        for box in (
            [-1, 0, 10, 10],
            [0, 0, 120, 12],
            [0, 0, 0, 2],
            [0, 0, True, 100],
            [0, 0, float("nan"), 1],
        ):
            spec = definition()
            spec["parts"][0]["box"] = box
            with self.assertRaises(ValueError):
                units.unit(spec)
        with self.assertRaisesRegex(ValueError, "名称重复"):
            units.selected([definition(), definition()])
        for aliases in ([" ", "A"], ["A/"], ["数量/量", "量"]):
            spec = definition()
            spec["parts"][1]["columns"] = aliases
            with self.assertRaises(ValueError):
                units.unit(spec)
        for spec in (
            {"name": "范围", "kind": "text", "conditional": True},
            {"name": "范围", "kind": "text", "show": "若有订单", "conditional": True},
        ):
            with self.assertRaises(ValueError):
                units.unit({**definition(), "parts": [spec]})

    def test_same_draft_fails_after_adding_column(self):
        project, view, raw = native()
        spec = definition()
        project["deliveryPlan"]["units"] = [spec]
        report = inspect_files(project, view, {"pptx": raw})
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["unitReview"]["scope"], "presence")
        self.assertFalse(report["unitReview"]["checkedRenders"])
        spec["parts"][1]["columns"].append("备注")
        changed = inspect_files(project, view, {"pptx": raw})
        self.assertTrue(changed["fileConsistent"])
        self.assertFalse(changed["ok"])
        self.assertIn("备注", changed["errors"][0])
        self.assertNotEqual(changed["unitReview"]["definition"], report["unitReview"]["definition"])
        missing = inspect_files(project, view, {})
        self.assertFalse(missing["ok"])
        self.assertNotIn("unitReview", missing)

    def test_one_row_must_simultaneously_match(self):
        _, _, raw = native()
        rule = {
            "part": "明细",
            "label": "首组借用",
            "row": {"项目": "借用组 1", "处置与结果": "在外 1 件"},
        }
        manifest = {"轮转清单": [{"id": "轮转器材", "facts": [rule]}]}
        self.assertEqual(units.audit(raw, [definition()], instances=manifest)["state"], "matched")
        rule["row"]["处置与结果"] = "在外 2 件"
        blocked = units.audit(raw, [definition()], instances=manifest)
        self.assertEqual(blocked["state"], "blocked")
        self.assertIn("首组借用", blocked["blockers"][0])
        rule["row"]["处置与结果"] = "在外 *1 件"
        self.assertTrue(units.audit(raw, [definition()], instances=manifest)["blockers"])

    def test_batch_and_ambiguous_identity(self):
        _, _, raw = native()
        pg = fidelity.extract(raw)[0]
        item = units.unit(definition())
        one = {**pg, "title": "轮转器材 A-1"}
        ten = {**pg, "number": 2, "title": "轮转器材 A-10"}
        manifest = {"轮转清单": ["A-1", "A-10"]}

        def grade(pages):
            return unit_review.examine(pages, [item], instances=manifest)

        self.assertEqual(grade([one, ten])["state"], "matched")
        self.assertEqual(grade([ten])["rows"][0]["page"], None)
        self.assertIn("多页", grade([one, one, ten])["blockers"][0])
        self.assertEqual(grade([{**ten, "title": "A-1 / A-10"}])["state"], "blocked")
        for cases in (
            {},
            {"轮转清单": []},
            {"轮转清单": ["A-1", "A-1"]},
            {"轮转清单": [{"id": "A-1", "facts": [{"part": "未知"}]}]},
        ):
            with self.assertRaises(ValueError):
                unit_review.examine([pg], [item], instances=cases)

    def test_table_must_not_be_pieced_together_across_pages(self):
        _, _, raw = native()
        pg = fidelity.extract(raw)[0]
        spec = units.unit(definition())
        pages = [
            {
                **pg,
                "items": [it for it in pg["items"] if (it["kind"] == "table") == which],
            }
            for which in (True, False)
        ]
        self.assertEqual(unit_review.examine(pages, [spec])["state"], "blocked")
        text = mark(0.1, 0.2, 0.8, 0.3, "状态 项目 处置与结果 依据与适用条件 待核", "text")
        self.assertTrue(unit_review.page_checks({**pg, "items": [text]}, spec)["missing"])

    def test_unmeasured_conditional_and_blank_actual_render(self):
        _, _, raw = native()
        buf = BytesIO()
        Image.new("RGB", (300, 200), "white").save(buf, format="PNG")
        report = units.audit(raw, [definition()], renders=[buf.getvalue()])
        self.assertIn("渲染", report["blockers"][0])
        with self.assertRaises(ValueError):
            units.audit(raw, [definition()], renders=[])
        spec = definition()
        spec["parts"].append(
            {
                "name": "退件",
                "kind": "image",
                "conditional": True,
                "show": "有退件才附照片",
            }
        )
        review = units.audit(raw, [spec])
        self.assertEqual(review["rows"][0]["conditional"], ["退件"])
        rule = {"part": "退件", "label": "退件凭证", "symbol": "0" * 20, "count": 1}
        result = units.audit(raw, [spec], instances={"轮转清单": [{"id": "轮转器材", "facts": [rule]}]})
        self.assertTrue(result["blockers"])

    def test_paired_diagrams_must_both_exist_in_order(self):
        part = units.unit(
            {
                **definition(),
                "parts": [{"name": "流程", "kind": "diagram", "anchors": ["借出", "归还"]}],
            }
        )["parts"][0]

        def side(start, text):
            return [
                mark(start, 0.1, 0.36, 0.08, text),
                mark(start, 0.4, 0.06, 0.06),
                mark(start + 0.3, 0.4, 0.06, 0.06),
                mark(start + 0.2, 0.6, 0.05, 0.05),
            ]

        def valid(a, b):
            return all(
                ok for _, ok in unit_review.inspect_part(unit_review.observe({"items": a + b}, part), part)
            )

        self.assertTrue(valid(side(0.1, "借出"), side(0.6, "归还")))
        self.assertFalse(valid(side(0.1, "借出"), side(0.6, "归还")[:1]))
        self.assertFalse(valid(side(0.1, "归还"), side(0.6, "借出")))

    def test_vector_cells_and_unfilled_row(self):
        marks = []
        for y, values in zip([0.2, 0.4, 0.6], [("项目", "进度"), ("一", "完成"), ("二", "待核")]):
            for i, text in enumerate(values):
                x = 0.1 + 0.3 * i
                if y < 0.6:
                    marks.append(mark(x, y, 0.3, 0.2))
                marks.append(mark(x + 0.01, y + 0.06, 0.2, 0.08, text, "text"))
        for x in (0.1, 0.4, 0.7):
            marks.append(mark(x, 0.2, 0, 0.6))
        for y in (0.2, 0.4, 0.6, 0.8):
            marks.append(mark(0.1, y, 0.6, 0))
        spec = {
            **definition(),
            "parts": [
                {
                    "name": "项目",
                    "kind": "table",
                    "columns": ["项目", "进度"],
                    "subjects": ["一", "二"],
                }
            ],
        }
        result = unit_learning.calibrate(spec, {"A": {"number": 1, "items": marks}})
        self.assertEqual(result["matched"], 1)
        failed = {**spec, "parts": [{**spec["parts"][0], "columns": ["项目", "意见"]}]}
        result = unit_learning.calibrate(failed, {"A": {"number": 1, "items": marks}})
        self.assertEqual(result["matched"], 0)
        self.assertEqual(result["support"][0]["checks"][-3]["exceptions"], ["A"])

    def test_hidden_sample_never_sent(self):
        _, _, raw = native()
        fake = SimpleNamespace(
            examples={"a/slide:1": "", "b/slide:1": ""},
            source=Mock(),
            call=Mock(return_value=definition()),
        )
        fake.source.blob.return_value = (None, raw)
        with self.assertRaises(ValueError):
            unit_learning.study(fake, ["a/slide:1", "b/slide:2"], "read")
        fake.call.assert_not_called()
        result = unit_learning.study(fake, list(fake.examples), "read")
        self.assertEqual(result["matched"], 2)
        self.assertEqual(set(fake.call.call_args.args[2]["pages"]), set(fake.examples))
        unit_learning.revise(fake, result, "second")
        self.assertEqual(fake.call.call_count, 1)

    def test_preview_does_not_register_files_or_change_version(self):
        _, _, raw = native()
        with (
            TemporaryDirectory() as d,
            patch.dict(os.environ, {"KOWIKI_BUILDER_MODEL_TEAMS": "team-qa"}),
            patch("kowiki.builder.bridge.enabled", return_value=True),
        ):
            store = Store(Path(d))
            actor = Actor("开发", "developer", ("team-qa",))
            create = service.write(
                store,
                {"op": "create", "team": "team-qa", "mode": "grow", "name": "测试"},
                actor,
                False,
                lambda: actor,
            )
            data = {
                **create,
                "op": "previewUnits",
                "units": [definition()],
                "file": base64.b64encode(raw).decode(),
            }
            report = service.write(store, data, actor, False, lambda: actor)
            self.assertEqual(report["state"], "matched")
            with store.connection() as db:
                stored = repository.load(db, create["id"], actor, False)
            self.assertEqual(stored["rev"], create["rev"])
            self.assertEqual(stored["docs"], {})
            with self.assertRaisesRegex(ValueError, "复查"):
                service.write(
                    store,
                    {**create, "op": "reviewUnit", "group": 1},
                    actor,
                    False,
                    lambda: actor,
                )
