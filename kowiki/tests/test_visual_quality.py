"""A new layout must not count as a missing business page, and visual advice cannot sign off."""

from __future__ import annotations

import json
import unittest
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.util import Inches, Pt

from kowiki.quality import assessment, rubric, visual
from kowiki.workspace import files
from kowiki.workspace.store import Store

FACTS = ["东站 12 箱", "西站 18 箱", "合计 30 箱", "未签收 2 箱"]


def slides(*, cells=FACTS, columns=False, size=24, count=1, contrast=False):
    deck = Presentation()
    for _ in range(count):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        for n, value in enumerate(cells):
            x, y, w = (0.55 + 4.8 * (n % 2), 1 + 2.9 * (n // 2), 4.1) if columns else (1.1, 1.2 + n * 1.3, 7.8)
            shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(.8))
            shape.text = value
            shape.fill.solid()
            shape.fill.fore_color.rgb = RGBColor.from_string("FFFFFF")
            font = shape.text_frame.paragraphs[0].runs[0].font
            font.size = Pt(size)
            font.color.rgb = RGBColor.from_string("EEEEEE" if contrast else "123456")
    buf = BytesIO()
    deck.save(buf)
    return buf.getvalue()


def attach(store, pid, raw, colors):
    with TemporaryDirectory() as tmp:
        for n, color in enumerate(colors, 1):
            Image.new("RGB", (320, 180), color).save(Path(tmp) / f"{n}.png")
        return visual.attach(store, pid, raw, tmp)


class DeliveryMode(unittest.TestCase):
    def setUp(self):
        self.store = Store(self.enterContext(TemporaryDirectory()))
        self.s = {"id": "demo", "docs": {}, "checks": {}, "baseline": {}}
        self.gold(slides())
        rows = [["page", "label", "critical", "op", "expected"], *[[1, t, "是", "contains", t] for t in FACTS]]
        self.s["checks"]["rubric"] = {"rows": rubric.parse_rows({"tables": {"要素表": rows}})}

    def gold(self, raw):
        doc = files.register(self.store, self.s, "对照.pptx", raw, "gold")
        assessment.install(self.store, self.s, doc)

    def grade(self, raw, *, missing=False, **kw):
        from kowiki.agent.artifacts import fidelity

        pages = fidelity.extract(raw)
        trace = {row["id"]: dict(id=row["id"], page=p["number"], label=row["text"], status="linked")
                 for p in pages for row in p["items"]}
        if missing:
            next(iter(trace.values()))["status"] = "unbound"
        return assessment.delivery_score(self.store, self.s, {"pages": pages, "trace": trace}, raw,
                                         trusted=True, **kw)[0]

    def test_new_layout_is_diagnostic_and_unmeasured_visual_never_passes(self):
        raw = slides(columns=True)
        report = self.grade(raw)
        self.assertEqual(report["deliveryMode"], "autonomous")
        self.assertEqual(report["factors"]["elements"], 100)
        self.assertLess(report["factors"]["fidelity"], 85)
        self.assertNotIn("fidelity", report["weights"])
        self.assertNotIn("fidelity", report["below"])
        self.assertEqual(report["visualQuality"]["state"], "unmeasured")
        self.assertEqual(report["state"], "incomplete")
        self.assertEqual(report["coverage"], 75)
        self.assertEqual(self.grade(raw, delivery_mode="template")["state"], "failed")
        self.gold(slides(cells=["完全不同的旧版摘要"]))
        for alignment in ("content", "index"):
            with self.subTest(alignment=alignment):
                result = self.grade(raw, alignment=alignment)
                self.assertFalse(result["blockers"])
                self.assertEqual(result["state"], "incomplete")
        strict = self.grade(raw, delivery_mode="template")
        self.assertIn("存在缺失的参考页", strict["blockers"])
        self.assertEqual(strict["state"], "blocked")
        with self.assertRaises(ValueError):
            self.grade(raw, delivery_mode="skip")

    def test_template_card_keeps_missing_pages_and_semantic_blockers_above_threshold(self):
        self.gold(slides(count=8))
        shorter = slides(count=7)
        report = self.grade(shorter, delivery_mode="template")
        self.assertEqual(report["state"], "blocked")
        card = assessment.dimensions(report)[-1]
        self.assertEqual(card["score"], 87.5)
        self.assertEqual(card["state"], "failed")
        self.assertIn("缺少", card["detail"])
        self.assertEqual(assessment.dimensions(self.grade(shorter))[-1]["state"], "diagnostic")
        self.gold(slides())
        swapped = self.grade(slides(cells=["东站 18 箱", "西站 12 箱", *FACTS[2:]]),
                             delivery_mode="template")
        self.assertGreaterEqual(swapped["factors"]["fidelity"], 85)
        self.assertEqual(assessment.dimensions(swapped)[-1]["state"], "failed")
        index = self.grade(slides(), delivery_mode="template", alignment="index")
        self.assertEqual(assessment.dimensions(index)[-1]["state"], "diagnostic")
        correct = self.grade(slides(), delivery_mode="template")
        self.assertEqual(assessment.dimensions(correct)[-1]["state"], "pass")

    def test_correct_total_cannot_mask_swapped_values_or_missing_item(self):
        for cells in (["东站 18 箱", "西站 12 箱", *FACTS[2:]], FACTS[:-1]):
            for mode in ("autonomous", "template"):
                for how in ("index", "content"):
                    report = self.grade(slides(cells=cells), delivery_mode=mode, alignment=how)
                    self.assertEqual(report["state"], "blocked")
                    self.assertIn("未签收 2 箱" if len(cells) == 3 else "东站 12 箱", report["blockers"])
        self.assertNotEqual(self.grade(slides(), alignment="index", delivery_mode="template")["state"], "pass")

    def reviewed(self, raw, **kw):
        from kowiki.quality import visual_quality
        from kowiki.workspace.store import Actor

        attach(self.store, self.s["id"], raw, ["blue"])
        first = self.grade(raw, **kw)["visualQuality"]
        vote = visual_quality.vote(first, {"hash": first["hash"], "percent": 100,
            "reason": "已逐页核对合成示例"}, Actor("判读人", "developer", (self.s["id"],)))
        return self.grade(raw, frozen_visual=first, visual_review=vote, **kw)

    def test_checked_layout_change_can_pass_without_hiding_business_or_evidence_gaps(self):
        raw = slides(columns=True)
        self.gold(slides(cells=["完全不同的总览"]))
        independent = self.reviewed(raw)
        self.assertEqual(independent["state"], "pass")
        self.assertEqual(independent["score"], 100)
        self.assertEqual(independent["factors"]["fidelity"], 0)
        self.assertTrue(independent["referenceNotes"])
        self.assertEqual(self.reviewed(raw, alignment="index")["state"], "incomplete")
        self.s["checks"].pop("gold")
        self.assertEqual(self.reviewed(raw)["state"], "pass")
        bad = self.reviewed(raw, missing=True)
        self.assertEqual(bad["state"], "blocked")
        self.assertIn("依据尚待复核", " ".join(bad["blockers"]))
        dims = {x["key"]: x["state"] for x in assessment.dimensions(bad)}
        self.assertEqual(dims["evidence"], "failed")
        self.assertEqual(dims["decisions"], "unmeasured")
        self.s["checks"].pop("rubric")
        self.assertEqual(self.reviewed(raw)["state"], "incomplete")

    def test_total_only_rubric_does_not_clear_a_detected_quantity_swap(self):
        self.s["checks"]["rubric"]["rows"] = [
            r for r in self.s["checks"]["rubric"]["rows"] if r["label"] == "合计 30 箱"
        ]
        raw = slides(cells=["东站 18 箱", "西站 12 箱", *FACTS[2:]])
        report = self.reviewed(raw)
        self.assertEqual(report["score"], 100)
        self.assertEqual(report["state"], "incomplete")
        self.assertEqual(report["quantityReview"], [1])
        self.assertEqual(assessment.dimensions(report)[0]["state"], "review")

    def test_different_measurements_for_tiny_type_even_with_full_fidelity(self):
        small = self.grade(slides(size=6))
        self.assertEqual(small["factors"]["fidelity"], 100)
        notes = small["visualQuality"]["native"]["findings"]
        self.assertEqual([f["kind"] for f in notes].count("font"), 4)
        self.assertIn("contrast", {f["kind"] for f in self.grade(slides(contrast=True))["visualQuality"]["native"]["findings"]})
        self.s["checks"].pop("gold")
        other = self.grade(slides(size=6))
        self.assertIsNone(other["factors"]["fidelity"])
        self.assertEqual(other["visualQuality"]["native"], small["visualQuality"]["native"])
        self.assertEqual(self.grade(slides(), delivery_mode="template")["state"], "incomplete")


def response(prompt, *, unclear=False):
    from kowiki.quality import visual_reading

    keys = visual_reading.DECK if "各页主题按页序排列" in prompt else visual_reading.PAGE
    result = {"topic": "合成页面", "checks": {
        name: {"level": "ok", "where": "左上", "reason": "层次清楚", "fix": ""}
        for name in keys
    }}
    if unclear:
        result["checks"]["layout"].update(level="unclear", fix="放大检查")
        result["region"] = [100, 100, 300, 300]
    return json.dumps(result, ensure_ascii=False)


def flash(prompt, *, images, timeout):
    from kowiki.agent import dsh
    from kowiki.registry import digest

    answer = response(prompt)
    return answer, {
        "driver": "dsh", "provider": dsh.PROVIDER, "model": dsh.MODEL, "image_config": dsh.image_config(),
        "input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode()),
        "image_sha256": [digest(p) for p in images],
    }


class StructuredVisual(unittest.TestCase):
    def setUp(self):
        from kowiki.quality import vision_model

        self.store = Store(self.enterContext(TemporaryDirectory()))
        self.pid = "example"
        self.model = self.enterContext(patch.object(vision_model, "identity", return_value={"engine": "fixture"}))
        self.calls = []
        self.answer = lambda prompt: response(prompt)

        @contextmanager
        def reader():
            def ask(images, prompt, limit):
                self.calls.append((len(images), prompt))
                return self.answer(prompt)
            yield ask

        self.enterContext(patch.object(vision_model, "reader", reader))

    def grade(self, raw, **kw):
        from kowiki.quality import visual_quality

        return visual_quality.inspect(self.store, self.pid, raw, **kw)

    def test_reference_free_twenty_plus_one_and_no_implicit_score(self):
        raw = slides(count=20)
        with self.assertRaisesRegex(ValueError, "渲染图"):
            self.grade(raw, run=True)
        self.assertFalse(self.calls)
        attach(self.store, self.pid, raw, [(i, 40, 80) for i in range(20)])
        self.assertFalse(self.grade(raw)["modelReview"]["complete"])
        self.assertFalse(self.calls)
        first = self.grade(raw, run=True, profile="briefing", goal="现场演示")
        self.assertEqual(len(self.calls), 21)
        self.assertIn("各页主题按页序排列", self.calls[-1][1])
        self.assertTrue(all("现场演示" in prompt and "东站" not in prompt for _, prompt in self.calls))
        self.assertEqual(first["modelReview"]["read"], 20)
        self.assertEqual(first["modelReview"]["deckScore"], 100)
        self.assertEqual(first["modelReview"]["pageMean"], 100)
        self.assertIsNone(first["score"])
        self.assertEqual(first["state"], "review")
        self.assertEqual(first, self.grade(raw, run=True, profile="briefing", goal="现场演示"))
        self.assertEqual(len(self.calls), 21)
        self.assertEqual(self.grade(raw)["modelReview"]["read"], 0)
        self.model.return_value = {"engine": "changed"}
        self.assertEqual(self.grade(raw, profile="briefing", goal="现场演示")["modelReview"]["read"], 0)
        self.assertEqual(self.grade(raw, profile="briefing", goal="现场演示", frozen=first), first)
        with self.assertRaisesRegex(ValueError, "场景"):
            self.grade(raw, frozen=first)

    def test_resume_validation_failure_and_deck_order(self):
        raw = slides(count=2)
        attach(self.store, self.pid, raw, ["orange", "blue"])
        self.answer = lambda p: '{"checks":{}}' if len(self.calls) == 2 else response(p)
        with self.assertRaisesRegex(ValueError, "维度"):
            self.grade(raw, run=True)
        incomplete = self.grade(raw)
        self.assertEqual(incomplete["modelReview"]["read"], 1)
        self.assertIsNone(incomplete["modelReview"]["deck"])
        self.assertIsNone(incomplete["modelReview"]["pageMean"])
        self.answer = response
        first = self.grade(raw, run=True)
        self.assertEqual(len(self.calls), 4)
        alt = slides(count=2, columns=True)
        attach(self.store, self.pid, alt, ["blue", "orange"])
        second = self.grade(alt, run=True)
        self.assertEqual(len(self.calls), 5)
        self.assertNotEqual(first["hash"], second["hash"])
        self.model.return_value = None
        with self.assertRaisesRegex(ValueError, "视觉模型"):
            self.grade(raw, run=True)
        self.assertFalse(self.grade(raw)["modelReview"]["read"])

    def test_detail_only_for_unclear_region_and_no_automatic_approval(self):
        raw = slides()
        attach(self.store, self.pid, raw, ["red"])
        self.answer = lambda p: "仍需检查" if "局部放大图" in p else response(p, unclear=True)
        result = self.grade(raw, run=True)["modelReview"]
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(result["pages"][0]["detail"]["observation"], "仍需检查")
        self.assertIsNone(result["pageMean"])
        self.assertIsNone(result["deckScore"])
        self.assertEqual(result, self.grade(raw, run=True)["modelReview"])
        self.assertEqual(len(self.calls), 2)

    def test_failed_detail_can_resume_without_repeating_page_or_losing_prior_evidence(self):
        raw = slides()
        attach(self.store, self.pid, raw, ["red"])
        self.answer = lambda p: "" if "局部放大图" in p else response(p, unclear=True)
        with self.assertRaisesRegex(ValueError, "说明"):
            self.grade(raw, run=True)
        self.assertFalse(self.grade(raw)["modelReview"]["complete"])
        self.answer = lambda p: "局部文字不清"
        self.assertTrue(self.grade(raw, run=True)["modelReview"]["complete"])
        self.assertEqual(len(self.calls), 3)

    def test_native_geometry_checks_and_expert_signature_binding(self):
        from kowiki.quality import visual_quality
        from kowiki.workspace.store import Actor

        raw = slides()
        who = Actor("复核", "developer", (self.pid,))
        before = self.grade(raw)
        with self.assertRaisesRegex(ValueError, "页图"):
            visual_quality.vote(before, {"hash": before["hash"], "percent": 100, "reason": "已读"}, who)
        attach(self.store, self.pid, raw, ["green"])
        first = self.grade(raw)
        require_review = {"hash": first["hash"], "percent": 0, "reason": "页面无有效内容"}
        checked = visual_quality.vote(first, require_review, who)
        rejected = self.grade(raw, frozen=first, review=checked)
        self.assertEqual(rejected["score"], 0)
        self.assertEqual(rejected["state"], "failed")
        self.assertEqual(rejected["review"]["actor"], "复核")
        with self.assertRaisesRegex(ValueError, "版本"):
            visual_quality.vote(first, {**require_review, "hash": before["hash"]}, who)
        with self.assertRaises(ValueError):
            visual_quality.vote(first, {**require_review, "percent": True}, who)
        with self.assertRaises(ValueError):
            self.grade(slides(size=6), frozen=first, review=checked)
        from kowiki.agent.artifacts import fidelity
        from copy import deepcopy

        pages = deepcopy(fidelity.extract(raw))
        a, b, c, d = pages[0]["items"]
        a["box"][0] = -.01
        b["box"][1] = c["box"][1]
        d["box"][0] += .008
        native = visual_quality.native_checks(pages, {"pages": [
            {"number": 1, "items": [{"token": d["id"], "overflow": True}]}
        ]}, first["task"])
        self.assertEqual(set(native["counts"]), {"bounds", "overlap", "alignment", "overflow"})


class EvaluationEntrypoints(unittest.TestCase):
    def test_same_external_decks_and_missing_provenance_in_project_cli_and_workspace(self):
        from kowiki.quality import cli
        from kowiki.tests.stock_fixture import stock_project
        from kowiki.workspace import service
        from kowiki.workspace.store import Actor

        root = Path(self.enterContext(TemporaryDirectory()))
        store, pid = Store(root / "project"), "compare"
        store.create(stock_project(store, pid, "合成复核"))
        actor = Actor("评测人", "developer", (pid,))
        gold = root / "reference.pptx"
        gold.write_bytes(slides())
        standards = root / "criteria.xlsx"
        standards.write_bytes(rubric.workbook([
            {"page": "1", "label": t, "critical": True, "op": "contains", "expected": t} for t in FACTS
        ]))
        for case, raw, expected in (
            ("new-layout", slides(columns=True), 4),
            ("swapped", slides(cells=["东站 18 箱", "西站 12 箱", *FACTS[2:]]), 2),
            ("omission", slides(cells=FACTS[:-1]), 3),
            ("small", slides(size=6), 4),
        ):
            actual = root / (case + ".pptx")
            actual.write_bytes(raw)
            state = store.get(pid)
            args = ["project", "--id", pid, "--dir", str(store.root)]
            for role, path in (("rubric", standards), ("gold", gold), ("submission", actual)):
                doc = files.register(store, state, path.name, path.read_bytes(), role)
                assessment.install(store, state, doc)
                args.extend(["--" + role, str(path)])
            for mode in ("autonomous", "template"):
                with self.subTest(case=case, mode=mode):
                    out = root / f"{case}-{mode}.json"
                    cli.execute(cli.arguments().parse_args([*args, "--out", str(out), "--delivery-mode", mode]))
                    direct = json.loads(out.read_bytes())
                    hosted = service.assess(store, state, {
                        "rev": state["rev"], "submission": doc["ref"], "deliveryMode": mode,
                    }, actor)
                    d = direct["delivery"]
                    self.assertEqual(d, json.loads(json.dumps(hosted["delivery"])))
                    self.assertEqual(d["elements"]["passed"], expected)
                    self.assertEqual(d["evidence"]["total"], 0)
                    self.assertEqual(d["visualQuality"]["state"], "unmeasured")
                    self.assertEqual(d["state"], "blocked" if expected < 4 else "incomplete")
                    if case == "new-layout":
                        self.assertEqual("fidelity" in d["below"], mode == "template")
                    if case == "small":
                        self.assertEqual(d["visualQuality"]["native"]["counts"]["font"], 4)
                        self.assertEqual(d["factors"]["fidelity"], 100)

    def test_standalone_native_and_image_only_review(self):
        import os
        from kowiki.agent import dsh
        from kowiki.quality import cli

        root = Path(self.enterContext(TemporaryDirectory()))
        path = root / "draft.pptx"
        path.write_bytes(slides(size=16))
        folder = root / "pages"
        folder.mkdir()
        Image.new("RGB", (400, 225), "green").save(folder / "1.png")
        out = root / "report.json"
        args = ["visual", "--pptx", str(path), "--out", str(out), "--cache-dir", str(root / "private")]

        def run(*extra):
            cli.execute(cli.arguments().parse_args([*args, *extra]))
            result = json.loads(out.read_bytes())
            self.assertFalse(result["businessAccepted"])
            out.unlink()
            return result["visualQuality"]

        self.assertEqual(run()["state"], "unmeasured")
        self.assertEqual(run("--visual-profile", "briefing")["native"]["counts"]["font"], 4)
        self.assertEqual(run("--visual-profile", "technical")["native"]["total"], 0)
        with self.assertRaisesRegex(ValueError, "240"):
            run("--visual-goal", "a" * 241)
        with patch.dict(os.environ, KOWIKI_VISION_PROVIDER="dsh", KOWIKI_MODEL_PROVIDER="dsh"), \
                patch.object(dsh, "available", return_value=True), patch.object(dsh, "run", side_effect=flash) as reader:
            with self.assertRaisesRegex(ValueError, "发送"):
                run("--visual-quality", "--actual-images", str(folder))
            self.assertFalse(out.exists())
            reader.assert_not_called()
            args += ["--actual-images", str(folder), "--visual-goal", "现场说明"]
            first = run("--visual-quality", "--allow-dsh")
            self.assertEqual(first["modelReview"]["pageMean"], 100)
            self.assertEqual(first, run())
            self.assertEqual(first, run("--visual-quality", "--allow-dsh"))
            self.assertIsNone(first["score"])
            reader.assert_called_once()
            self.assertIn("现场说明", reader.call_args.args[0])
            self.assertNotIn(str(root), reader.call_args.args[0])

    def test_host_reviews_pages_detail_and_single_contact_sheet_without_a_provider(self):
        from kowiki.agent import dsh, host
        from kowiki.quality import cli, vision_model

        root = Path(self.enterContext(TemporaryDirectory()))
        pptx, images, out = root / "two.pptx", root / "pages", root / "result.json"
        pptx.write_bytes(slides(count=2))
        images.mkdir()
        for i, color in enumerate(("red", "green"), 1):
            Image.new("RGB", (400, 225), color).save(images / f"{i}.png")
        args = ["visual", "--pptx", str(pptx), "--out", str(out), "--actual-images", str(images),
                "--host", "--visual-quality"]
        requests = []

        def exchange(prompt, images, timeout):
            self.assertEqual(len(images), 1)
            requests.append(prompt)
            if "局部放大图" in prompt:
                self.assertIn('"text"', prompt)
                return json.dumps({"text": "需重核"}).encode()
            self.assertNotIn('{"text":"判读结果"}', prompt)
            return response(prompt, unclear=len(requests) == 1).encode()

        with (patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter")),
              patch.object(vision_model, "identity", side_effect=AssertionError("unexpected lookup")),
              patch.object(host, "_files", exchange)):
            self.assertEqual(cli.execute(cli.arguments().parse_args(args))["modelPages"], 2)
        review = json.loads(out.read_bytes())["visualQuality"]["modelReview"]
        self.assertEqual(review["pages"][0]["detail"]["observation"], "需重核")
        self.assertEqual(review["deckScore"], 100)
        self.assertIn("各页主题按页序排列", requests[-1])
        self.assertEqual(len(requests), 4)

    def test_workspace_cli_and_authorized_assessment_agree_for_both_modes(self):
        from kowiki.agent.artifacts import fidelity
        from kowiki.quality import cli
        from kowiki.tests.stock_fixture import stock_project
        from kowiki.workspace import deck, service
        from kowiki.workspace.store import Actor, Conflict, Forbidden

        root = Path(self.enterContext(TemporaryDirectory()))
        store, pid = Store(root / "data"), "demo"
        s = store.create(stock_project(store, pid, "合成仓库"))
        actor = Actor("评测人", "developer", (pid,))
        rev = s["rev"]
        raw = deck.powerpoint(s)
        cfg = {"rev": rev, "visualProfile": "technical", "visualGoal": "技术人员详读"}
        before = service.assess(store, s, cfg, actor)
        prior = before["delivery"]["visualQuality"]
        self.assertEqual(prior["state"], "unmeasured")

        def vote(report, sha, score=100, user=actor):
            return service.assess(store, s, {"rev": rev, "adjudicate": {"report": report["id"],
                "visual": {"hash": sha, "percent": score, "reason": "逐页检查结论及表格标注"}}}, user)

        with self.assertRaisesRegex(ValueError, "页图"):
            vote(before, prior["hash"])
        attach(store, pid, raw, [(n, 50, 80) for n in range(len(fidelity.extract(raw)))])
        results = {}
        for mode in ("autonomous", "template"):
            dest = root / (mode + ".json")
            args = ["project", "--dir", str(store.root), "--id", pid, "--out", str(dest),
                    "--visual-profile", cfg["visualProfile"], "--visual-goal", cfg["visualGoal"],
                    "--delivery-mode", mode]
            cli.execute(cli.arguments().parse_args(args))
            actual = service.assess(store, s, {**cfg, "deliveryMode": mode}, actor)
            results[mode] = actual
            direct = json.loads(dest.read_bytes())
            self.assertEqual(direct["basis"], actual["basis"])
            self.assertEqual(direct["delivery"], json.loads(json.dumps(actual["delivery"])))
            self.assertEqual(direct["delivery"]["visualQuality"]["state"], "review")
            self.assertEqual(visual.image(store, pid, direct, 0, "visual"),
                             store.blob(pid, direct["delivery"]["visualQuality"]["images"][0]))
        self.assertNotEqual(results["template"]["basis"], results["autonomous"]["basis"])
        report = results["autonomous"]
        key = report["delivery"]["visualQuality"]["hash"]
        with self.assertRaises(Forbidden):
            vote(report, key, user=Actor("查看", "viewer", (pid,)))
        with self.assertRaisesRegex(ValueError, "版本"):
            vote(report, prior["hash"])
        with self.assertRaisesRegex(ValueError, "自主出稿"):
            vote(results["template"], key)
        approved = vote(report, key)
        self.assertEqual(approved["basis"], report["basis"])
        self.assertEqual(approved["delivery"]["factors"]["visual"], 100)
        self.assertEqual(approved["delivery"]["visualQuality"]["review"]["actor"], actor.name)
        self.assertIsNone(store.report(pid, report["id"])["delivery"]["visualQuality"]["score"])
        with self.assertRaises(Conflict):
            vote(report, key, 50)
        negative = vote(approved, key, 0)
        self.assertEqual(negative["delivery"]["visualQuality"]["state"], "failed")
        self.assertIn("visual", negative["delivery"]["below"])

    def test_builder_respects_sealed_materials_and_independent_visual_verdict(self):
        from kowiki.builder import gates, service
        from kowiki.tests import agent_fixture as fixture

        x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        first = fixture.trial_and_validate(x)
        self.assertEqual(first["delivery"]["deliveryMode"], "template")
        checked = dict(scope="R9", independent=True, consent=True)
        with self.assertRaisesRegex(ValueError, "render-local"):
            x.audit("validate", **checked, deliveryMode="autonomous", render=True)
        x.audit("validate", **checked, deliveryMode="autonomous")
        report, s = x.latest(), x.load()
        self.assertEqual(report["delivery"]["visualQuality"]["state"], "unmeasured")
        self.assertFalse(gates.statuses(s)["canAttestReport"])
        self.assertEqual(report["fileDigest"], first["fileDigest"])
        raw = x.store.blob(s["id"], s["validation"]["deck"])
        attach(x.store, s["id"], raw, ["green"])
        with self.assertRaisesRegex(ValueError, "变化"):
            x.audit("validate", **checked, validation=report["id"])
        x.audit("validate", **checked, deliveryMode="autonomous", visualProfile="briefing")
        report = x.latest()
        q = report["delivery"]["visualQuality"]
        self.assertEqual(q["state"], "review")
        self.assertTrue(gates.statuses(x.load())["needsReading"])
        self.assertFalse(gates.statuses(x.load())["canAttestReport"])
        view = dict(id=s["id"], what="visualPage", reportId=report["id"], index="0", section="validation")
        data = service.download(x.store, view, x.assessor, False)[1]
        self.assertEqual(data, x.store.blob(s["id"], q["images"][0]))
        with self.assertRaisesRegex(ValueError, "独立验收"):
            service.download(x.store, {**view, "section": ""}, x.assessor, False)
        with self.assertRaisesRegex(ValueError, "更换"):
            x.audit("validate", **checked, validation=report["id"], deliveryMode="template")
        with self.assertRaisesRegex(ValueError, "更换"):
            x.audit("validate", **checked, validation=report["id"], visualProfile="technical")
        support = {k: {"hash": v["hash"], "checked": True, "reason": "已核实 R9 的数量及日期缺口"}
                   for k, v in report["sourceReview"].items()}
        x.audit("validate", **checked, validation=report["id"], support=support)
        current = x.latest()
        self.assertFalse(gates.statuses(x.load())["canAttestReport"])
        self.assertEqual(current["delivery"]["visualQuality"], q)
        vote = {"hash": q["hash"], "percent": 100, "reason": "已逐页核对可读性"}
        x.audit("validate", **checked, validation=current["id"], visualReview=vote)
        self.assertTrue(gates.statuses(x.load())["canAttestReport"])
        approved = x.latest()
        self.assertEqual(approved["fileDigest"], first["fileDigest"])
        self.assertEqual(approved["delivery"]["visualQuality"]["review"]["actor"], x.assessor.name)
        with self.assertRaisesRegex(ValueError, "更新"):
            service.download(x.store, view, x.assessor, False)
        with self.assertRaisesRegex(ValueError, "最新"):
            x.audit("validate", **checked, validation=current["id"], visualReview=vote)
