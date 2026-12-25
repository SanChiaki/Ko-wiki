"""Synthetic images and geometry, no network, desktop renderer or local vision service."""

import base64
import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook
from openpyxl.drawing.image import Image as ExcelImage
from PIL import Image
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR

from kowiki import learning, sources
from kowiki.agent import dsh
from kowiki.agent.authoring import figures, knowledge, pipeline, trial, vision
from kowiki.agent.authoring.session import Session, encode, start
from kowiki.builder import materials, service
from kowiki.registry import digest
from kowiki.tests import test_growth as growth
from kowiki.tests.test_native_inputs import binary, page
from kowiki.workspace import applications
from kowiki.workspace.store import Actor, Store


def bitmap(fmt="PNG", color="blue"):
    im = Image.new("RGB", (320, 120), color)
    im.paste((255, 0, 0), (0, 0, 160, 120))
    stream = BytesIO()
    im.save(stream, fmt)
    return stream.getvalue()


def slide_image():
    doc = Presentation()
    for n in (1, 2):
        slide = page(doc, "登记说明" if n == 1 else "隔离历史标记")
        picture = slide.shapes.add_picture(BytesIO(bitmap()), 0, 0)
        picture.crop_left = 0.5
        edge = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 500000, 1000000, 5400000, 1000000)
        edge.begin_connect(slide.shapes[0], 3)
        edge.end_connect(picture, 1)
    return binary(doc)


def word_image():
    data = BytesIO()
    with ZipFile(data, "w") as z:
        z.writestr(
            "word/document.xml",
            """<w:document
        xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
        xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"
        xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
        <w:body><w:p><w:r><w:t>签收</w:t><a:blip r:embed="a"/></w:r></w:p>
        <w:p><w:r><a:blip r:link="b"/></w:r></w:p>
        <w:p><w:del><w:r><a:blip r:embed="a"/></w:r></w:del></w:p></w:body></w:document>""",
        )
        z.writestr(
            "word/_rels/document.xml.rels",
            """<Relationships>
        <Relationship Id="a" Type="r/image" Target="media/a.png"/>
        <Relationship Id="b" Type="r/image" TargetMode="External" Target="https://example.invalid/x"/>
        </Relationships>""",
        )
        z.writestr("word/media/a.png", bitmap())
        z.writestr("word/media/unreferenced.png", bitmap(color="green"))
    return data.getvalue()


def xlsx_image(color="blue"):
    book = Workbook()
    for sheet in (book.active, book.create_sheet("Hidden")):
        sheet["B1"] = "签收"
        sheet.add_image(ExcelImage(BytesIO(bitmap(color=color))), "C4")
    book["Hidden"].sheet_state = "hidden"
    return binary(book)


def flash(prompt, *, timeout, images):
    role = json.loads(prompt.splitlines()[-1])["role"]
    observation = {
        "history": "图上记录三件未归还",
        "reference": "图片仅供参考，须核对签收凭证",
        "input": "当前输入画面有现场编号",
    }[role]
    raw = encode(
        {
            "observation": observation,
            "uncertain": "未见日期",
            "zoom": [500, 0, 1000, 1000] if len(images) == 1 else [],
        }
    )
    return raw, {
        "driver": "dsh",
        "model": dsh.MODEL,
        "provider": dsh.PROVIDER,
        "input_sha256": digest(prompt.encode()),
        "output_sha256": digest(raw.encode()),
        "image_sha256": [digest(p) for p in images],
        "image_config": dsh.image_config(),
    }


class Reader(growth.Fake):
    def __init__(self):
        super().__init__()
        self.images = []

    def __call__(self, prompt, **kwargs):
        if kwargs.get("images"):
            self.images.append((prompt, kwargs["images"]))
            return flash(prompt, **kwargs)
        if prompt.startswith(knowledge.INSTRUCTIONS):
            from kowiki.tests.test_knowledge import reply

            self.prompts.append(prompt)
            return reply(prompt, **kwargs)
        return super().__call__(prompt, **kwargs)

    def answer(self, p):
        result = super().answer(p)
        if "专家审阅索引" in p:
            result["reviews"][0]["logic"]["L1"].update(sources=["V1"], basis="stated")
        return json.loads(encode(result).replace(growth.LOC, "out1@1/visual:1"))


class Multimodal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": growth.TEAM}
            )
        )
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.reader = Reader()

    def session(self):
        source = self.root / "input.csv"
        source.write_text(growth.TABLE, encoding="utf-8")
        history = self.root / "history.png"
        history.write_bytes(bitmap())
        dest = self.root / "study"
        start(dest, "逐笔核查", [source], [history])
        return Session(dest, invoke=self.reader)

    def test_docx_does_not_follow_links_deleted_runs_or_unreferenced_media(self):
        raw = word_image()
        parsed = sources._decode(raw, ".docx")
        items = figures.inventory(raw, ".docx", parsed)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["part"], "word/media/a.png")
        self.assertIn("blocked", items[1])
        rows = vision.Study(self.root, "核实", authorized=True, invoke=self.reader).document(
            "ref1@1", "reference", raw, ".docx", parsed
        )
        self.assertEqual([r["state"] for r in rows], ["read", "pending"])
        self.assertEqual(len(self.reader.images), 2)
        self.assertNotIn("example.invalid", str(self.reader.images))

    def test_same_words_different_pictures_preserved_without_loosening_sealed_isolation(self):
        from kowiki.agent.separation import input_signature
        from kowiki.registry import digest

        def doc(name, color):
            raw = xlsx_image(color)
            data = sources._decode(raw, ".xlsx")
            views = figures.inventory(raw, ".xlsx", data)
            return {
                "name": name,
                "edition": "1",
                "case": "",
                "scope": "所有库房",
                "use": "guide",
                "sha": digest(raw),
                **input_signature(data),
                "visualKey": figures.content_key(raw, ".xlsx", data, views),
            }

        first = doc("仓库甲.xlsx", "blue")
        state = {"docs": {"one": first}, "retired": []}
        second = doc("仓库乙.xlsx", "green")
        self.assertEqual(first["content"], second["content"])
        materials.validate(state, second)
        with self.assertRaisesRegex(ValueError, "相同资料"):
            materials.validate(state, doc("仓库甲副本.xlsx", "blue"))
        state["docs"]["one"] = {**first, "use": "blind"}
        with self.assertRaisesRegex(ValueError, "独立验收"):
            materials.validate(state, second)

    def test_native_excel_chart_is_flagged_for_review(self):
        from openpyxl.chart import BarChart, Reference

        book = Workbook()
        sheet = book.active
        sheet["A1"], sheet["A2"] = 71, 23
        chart = BarChart()
        chart.add_data(Reference(sheet, min_col=1, min_row=1, max_row=2))
        sheet.add_chart(chart, "C2")
        raw = binary(book)
        views = figures.inventory(raw, ".xlsx", sources._decode(raw, ".xlsx"))
        self.assertEqual(len(views), 1)
        self.assertIn("图表", views[0]["blocked"])
        self.assertIn("!C2", views[0]["where"])

    def test_visible_sheet_and_embedded_image_only(self):
        raw = xlsx_image()
        parsed = sources._decode(raw, ".xlsx")
        items = figures.inventory(raw, ".xlsx", parsed)
        self.assertEqual([r["where"] for r in items], ["Sheet!C4"])
        self.assertEqual(figures.render(raw, items[0]).size, (320, 120))
        self.assertFalse(figures.inventory(raw, ".xlsx", parsed, held=["Sheet!B1"]))

    def test_image_only_pdf_and_scoped_crop_of_pptx(self):
        pdf = bitmap("PDF")
        parsed = sources._decode(pdf, ".pdf")
        items = figures.inventory(pdf, ".pdf", parsed)
        self.assertEqual(items[0]["where"], "page:1")
        self.assertTrue(figures.render(pdf, items[0]).width)
        self.assertFalse(figures.inventory(pdf, ".pdf", parsed, held=["page:1"]))
        raw = slide_image()
        parsed = sources._decode(raw, ".pptx")
        items = figures.inventory(raw, ".pptx", parsed, held=["slide:2"])
        self.assertEqual([r["kind"] for r in items], ["picture", "layout"])
        image = figures.render(raw, items[0])
        self.assertEqual(image.size, (160, 120))
        self.assertEqual(image.getpixel((0, 0)), (0, 0, 255))
        self.assertTrue(figures.render(raw, items[1]).info["legend"])
        rows = vision.Study(self.root, "核实", authorized=True, invoke=self.reader).document(
            "out1@1", "history", raw, ".pptx", parsed, held=["slide:2"]
        )
        self.assertEqual([r["where"] for r in rows], ["slide:1", "slide:1"])
        self.assertNotIn("隔离历史标记", str(self.reader.images))
        self.assertIn("原生图元示意", str(self.reader.images))

    def test_image_only_reference_cannot_silently_disappear_among_text_files(self):
        src, past, png = [self.root / f for f in ("batch.csv", "result.txt", "reference.png")]
        src.write_text(growth.TABLE, encoding="utf8")
        past.write_text(growth.HISTORY, encoding="utf8")
        png.write_bytes(bitmap())
        folder = self.root / "mixed"
        start(folder, "核实", [src], [past], references=[png])
        with self.assertRaisesRegex(ValueError, "reference.png.*授权"):
            pipeline.advance(Session(folder, invoke=self.reader), once=True)
        self.assertEqual(self.reader.images, [])
        self.assertFalse((folder / "progress.json").exists())
        with self.assertRaisesRegex(ValueError, "隔离位置无效"):
            start(self.root / "held", "核实", [png], [past], hold=["in1@1/image:1"])
        held = self.root / "allowed"
        start(held, "核实", [src], [past], references=[png], hold=["ref1@1/image:1"])
        result = pipeline.advance(Session(held, invoke=growth.Fake()), once=True)
        self.assertEqual(result["coverage"]["files"][-1]["blocks"], 0)

    def test_explicit_dsh_consent_no_fallback_or_silent_receipt_mismatch(self):
        for invalid in (False, 1, "true"):
            with self.assertRaises(ValueError):
                vision.Study(self.root, "核实", authorized=invalid, invoke=self.reader)
        with patch.object(dsh, "available", return_value=False), self.assertRaises(ValueError):
            vision.Study(self.root, "核实", authorized=True, invoke=self.reader)
        with patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "other"}), self.assertRaises(ValueError):
            vision.Study(self.root, "核实", authorized=True, invoke=self.reader)
        self.assertEqual(self.reader.images, [])
        for key in ("image_sha256", "input_sha256", "output_sha256", "provider", "driver", "image_config"):

            def fake(prompt, key=key, **options):
                raw, receipt = flash(prompt, **options)
                receipt[key] = "wrong"
                return raw, receipt

            with self.assertRaisesRegex(ValueError, "回执"):
                vision.Study(self.root, "核实", authorized=True, invoke=fake).document(
                    "out1@1", "history", bitmap(), ".png", {}
                )
        self.assertFalse(list(self.root.glob("*.json")))

    def test_crop_budget_resume_digest_and_no_out_of_bounds_requests(self):
        with patch.dict(os.environ, {"KOWIKI_STUDY_VISION_CALLS": "1"}):

            def run():
                return vision.Study(self.root, "检查", authorized=True, invoke=self.reader).document(
                    "ref1@1", "reference", bitmap(), ".png", {}
                )

            with self.assertRaises(vision.BudgetReached):
                run()
            (row,) = run()
            self.assertEqual(len(self.reader.images), 2)
            self.assertEqual(len(self.reader.images[1][1]), 2)
            self.assertEqual(Image.open(BytesIO(vision.image(self.root, row["crop"]))).size, (160, 120))
            self.assertEqual([row], run())
            self.assertEqual(len(self.reader.images), 2)
            (self.root / (row["image"] + ".png")).write_bytes(b"bad")
            with self.assertRaisesRegex(ValueError, "不一致"):
                run()
        for box in ([True, 0, 300, 100], [-4, 0, 200, 100], [4, 0, 24, 150], [0, 1, 1001, 300], "a.png"):
            self.assertFalse(figures.valid_box(box))

    def test_nested_dsh_regions_do_not_bypass_the_bounds_or_discard_details(self):
        def bounds(value):
            return vision._reading(encode({"observation": "页脚小字", "uncertain": "位置", "zoom": value}))[
                "zoom"
            ]

        self.assertEqual(bounds([[675, 795, 975, 925]]), [675, 795, 975, 925])
        self.assertEqual(bounds([[50, 0, 150, 100], [680, 800, 940, 980]]), [50, 0, 940, 980])
        with self.assertRaisesRegex(ValueError, "无效"):
            bounds([[0, 0, 50, 100], [900, 1, 1001, 1000]])

    def test_pinned_visual_hypothesis_stays_out_of_blind_trial(self):
        s = self.session()
        with self.assertRaisesRegex(ValueError, "授权"):
            pipeline.advance(s)
        self.assertFalse(self.reader.images)
        result = pipeline.advance(s, allow_images=True)
        self.assertEqual(result["vision"]["read"], 1)
        self.assertEqual(result["vision"]["zoomed"], 1)
        self.assertNotIn("calls", result["vision"]["rows"][0])
        self.assertTrue(any("三件未归还" in p for p in self.reader.prompts))
        for p in self.reader.prompts:
            if "你是出稿人" in p or "还没有任何本体" in p:
                self.assertNotIn("三件未归还", p)
        draft = s.get("contrasted-draft")
        citation = draft["findings"][0]["evidence"][0]
        self.assertEqual(citation["visualDigest"], result["vision"]["digest"])
        rules = s.get("contrasted")["decisionNotes"]["business.chase"]["rules"]
        self.assertEqual(next(iter(rules.values()))["basis"], "inferred")
        self.assertNotIn("三件未归还", encode(pipeline.projection(s, "contrasted")["modules"]))
        path = s.path / "edited.json"
        for field, value in (("location", "visual:2"), ("quote", "伪造原话")):
            changed = json.loads(encode(draft))
            changed["findings"][0]["evidence"][0][field] = value
            path.write_text(encode(changed))
            with self.assertRaisesRegex(ValueError, "未命中"):
                learning.inspect_draft(s.path, source=path)
        draft["findings"][0]["basis"] = "observed"
        path.write_text(encode(draft))
        with self.assertRaisesRegex(ValueError, "假设"):
            learning.inspect_draft(s.path, source=path)
        resume = Session(s.path, invoke=self.reader)
        self.assertEqual(pipeline.advance(resume)["vision"], result["vision"])
        self.assertEqual(len(self.reader.images), 2)

    def test_image_only_input_is_readable_inside_trial_without_answers(self):
        s = self.session()
        s.visual = vision.report(
            [
                {
                    "role": role,
                    "ref": ref,
                    "source": ref + "/visual:1",
                    "state": "read",
                    "observation": role,
                    "uncertain": "",
                }
                for role, ref in (("history", "out1@1"), ("input", "in1@1"), ("reference", "ref1@1"))
            ]
        )
        queries = [
            {"id": f"p{i}", "ref": ref, "location": "visual:1", "purpose": "核查"}
            for i, ref in enumerate(["out1@1", "in1@1", "ref1@1"])
        ]
        result = trial._investigate(s, queries, ())
        self.assertIn("error", result["p0"])
        self.assertIn("error", result["p2"])
        self.assertEqual(result["p1"]["rows"][0][2], "input")
        self.assertEqual(result["p1"]["role"], "visual-input")

    def test_studio_and_standalone_share_image_citations_with_access_checks(self):
        self.enterContext(applications.Registry(examples=False).activate())
        self.enterContext(patch.object(dsh, "run", self.reader))
        store = Store(self.root / "studio")
        actor = Actor("开发者", "developer", (growth.TEAM,))
        meta = {}

        def post(op, **kw):
            reply = service.write(store, {**meta, "op": op, **kw}, actor, False, lambda: actor)
            meta.update(id=reply["id"], rev=reply["rev"])
            return reply

        def get(op, **kw):
            return service.get(store, {**meta, "op": op, **kw}, actor, False)

        post("create", mode="grow", name="核实", team=growth.TEAM)
        post("contract", deliver="逐笔核查")
        packet = {
            "name": "原件.png",
            "data": base64.b64encode(bitmap()).decode(),
            "authorized": True,
            "edition": "1",
        }
        with self.assertRaisesRegex(ValueError, "授权"):
            post("addKnowledge", **packet)
        key = post("addKnowledge", **packet, allowImages=True)["document"]
        data = get("detail")
        batch = data["supplements"][key]
        self.assertEqual(batch["state"], "ready")
        self.assertEqual(batch["suggestions"][0]["evidence"][0]["kind"], "visual")
        standalone = knowledge.learn(
            data["contract"], data["items"], data["docs"][key], [], invoke=self.reader, visual=batch["vision"]
        )
        self.assertEqual(batch["suggestions"][0]["evidence"], standalone["suggestions"][0]["evidence"])
        pics = get("visualEvidence", key=key, location="visual:1")
        self.assertEqual(base64.b64decode(pics["crop"].partition(",")[2]), self.reader.images[-1][1][1])
        for loc in ("../../private", "visual:2", "visual:1.jpg"):
            with self.assertRaises(ValueError):
                get("visualEvidence", key=key, location=loc)
        self.assertEqual(len(self.reader.images), 2)
