"""Only synthetic native documents. No external templates or model services."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

from lxml import etree
from openpyxl import Workbook, load_workbook
from openpyxl.comments import Comment
from openpyxl.styles import Font, PatternFill
from pptx import Presentation
from pptx.util import Inches, Pt

from kowiki.adaptive import office_template as forms
from kowiki.adaptive import template_export
from kowiki.agent.artifacts import word
from kowiki.registry import digest
from kowiki.source_documents import W
from kowiki.workspace import model


def binary(doc):
    buf = BytesIO()
    doc.save(buf)
    return buf.getvalue()


def payload(raw):
    with ZipFile(BytesIO(raw)) as z:
        return b"\n".join(z.read(name) for name in z.namelist())


def revise(raw, path, change):
    result = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(result, "w") as target:
        for name in source.namelist():
            value = source.read(name)
            if name == path:
                root = etree.fromstring(value)
                change(root)
                value = etree.tostring(root)
            target.writestr(name, value)
    return result.getvalue()


def slides():
    deck = Presentation()
    page = deck.slides.add_slide(deck.slide_layouts[6])
    page.shapes.add_textbox(0, 0, Inches(6), Inches(1)).text = "固定标题"
    group = page.shapes.add_group_shape()
    field = group.shapes.add_textbox(Inches(1), Inches(2), Inches(4), Inches(1))
    field.text = "旧例文"
    field.name = "旧图名"
    field.text_frame.paragraphs[0].runs[0].font.size = Pt(27)
    field.text_frame.paragraphs[0].add_run().text = "旧金额"
    field.text_frame.add_paragraph().text = "旧注解"
    table = page.shapes.add_table(2, 2, 0, Inches(4), Inches(5), Inches(2)).table
    table.cell(0, 0).text = "金额"
    table.cell(1, 1).text = "旧明细"
    page.notes_slide.notes_text_frame.text = "旧演讲稿"
    deck.core_properties.author = "旧作者"
    deck.slide_master.shapes[0].text = "旧母版"
    return binary(deck)


def document():
    doc = etree.Element(W + "document", nsmap={"w": W[1:-1]})
    body = word._node(doc, "body")
    word._paragraph(body, "固定标题", bold=True)
    para = word._paragraph(body, "旧段落", bold=True, size=26)
    word._node(word._node(para, "r"), "t").text = "旧片段"
    word._table(body, ["金额"], [["旧数值"]], [1])
    word._paragraph(body, "旧正文")
    footer = etree.Element(W + "ftr", nsmap={"w": W[1:-1]})
    word._paragraph(footer, "旧页脚")
    return word._package(doc, footer)


def spreadsheet():
    book = Workbook()
    ws = book.active
    ws.title = "旧单位"
    ws.append(["固定标题", "旧金额", "旧说明", "旧状态", "旧备注", "旧值", "旧公式"])
    ws["A1"].comment = Comment("旧批注", "旧作者")
    ws["B1"].font = Font(name="Arial", bold=True)
    ws["B1"].fill = PatternFill("solid", fgColor="FF0055AA")
    ws.column_dimensions["B"].width = 33
    ws.row_dimensions[1].height = 36
    ws.merge_cells("A2:D2")
    ws["A2"] = "旧合并"
    return book


def project():
    p = model.empty("synth", "合成模板测试")
    for key, val in {
        "answer": "本次结果",
        "zero": 0,
        "no": False,
        "missing": None,
        "empty": "",
        "formula": "=3*8",
    }.items():
        p["records"][key] = {
            "label": "可重名",
            "scope": "本次盘点",
            "value": val,
            "kind": "record",
            "verified": True,
            "parents": ["zero"] if key == "answer" else [],
            "pending": False,
            "evidence": [],
        }
    p["records"]["aggregate"] = {**p["records"]["answer"], "kind": "mapping"}
    return p


def plan(raw, ext, bindings, fixed=None):
    meta = forms.inspect(raw, ext)
    keys = [r["id"] for r in meta["regions"]]
    return {
        "sha": meta["sha"],
        "approved": True,
        "bindings": {keys[i]: k for i, k in bindings.items()},
        "fixed": [keys[i] for i in fixed or []],
    }


class OfficeForms(unittest.TestCase):
    def test_form_bundle_uses_current_result_ancestry_and_rejects_known_references(self):
        raw = document()
        p = project()
        spec = plan(raw, "docx", {1: "answer"}, [0])
        buf = template_export.bundle(p, raw, "docx", spec, actor="合成测试")
        with ZipFile(BytesIO(buf)) as z:
            data = z.read("delivery.docx")
            trace = json.loads(z.read("region-lineage.json"))
            self.assertEqual(trace["outputSha"], digest(data))
            self.assertEqual(trace["approvedBy"], "合成测试")
            self.assertEqual(trace["revision"], p["rev"])
            self.assertEqual(trace["selection"], p["selection"])
            self.assertEqual(set(trace["sources"]), {"zero", "answer"})
            self.assertEqual(trace["sources"]["zero"]["value"], 0)
            self.assertNotIn("旧".encode(), payload(data))
            for stale in ("旧段落", "旧片段", "旧数值", "旧正文", "旧页脚"):
                self.assertNotIn(stale, json.dumps(trace, ensure_ascii=False))
        # A layout-only edit changes the raw digest without making a reference an eligible form.
        updated = revise(raw, "word/document.xml", lambda root: root.find(f".//{W}sz").set(W + "val", "27"))
        self.assertNotEqual(digest(raw), digest(updated))
        signature = template_export.input_signature(template_export.sources._decode(raw, ".docx"))
        with self.assertRaises(ValueError):
            template_export.verify_layout(p, updated, "docx", [signature])
        p["docs"]["reference"] = {"sha": digest(raw)}
        with self.assertRaises(ValueError):
            template_export.verify_layout(p, raw, "docx")

    def test_unapproved_or_ambiguous_sources_and_stale_regions_fail_closed(self):
        raw = document()
        p = project()
        spec = plan(raw, "docx", {1: "answer"}, [0])
        for patch in [
            {"approved": False},
            {"approved": "yes"},
            {"sha": "stale"},
            {"fixed": ["paragraph:2"]},
            {"fixed": ["paragraph:1"] * 2},
            {"bindings": {"paragraph:3": "可重名"}},
            {"bindings": {"paragraph:2": "aggregate"}},
            {"bindings": {"other": "answer"}},
            {"bindings": {}},
            {"bindings": {"paragraph:2": {"value": "输入覆盖"}}},
        ]:
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                forms.render(raw, ".docx", p, {**spec, **patch})
        with self.assertRaises(ValueError):
            forms.render(raw, "docx", p, {"source": digest(raw), "style": {}})
        p["fields"]["answer"] = {"value": "重复"}
        with self.assertRaisesRegex(ValueError, "重复"):
            forms.choices(p)

    def test_ppt_visible_group_native_cells_master_notes_and_metadata(self):
        raw = slides()
        p = project()
        original = deepcopy(p)
        meta = forms.inspect(raw, "pptx")
        self.assertNotIn("旧母版", json.dumps(meta, ensure_ascii=False))
        self.assertNotIn("旧演讲稿", json.dumps(meta, ensure_ascii=False))
        self.assertTrue(meta["regions"][1]["id"].startswith("slide:1/shape:"))
        self.assertTrue(meta["regions"][-1]["id"].endswith("/R2C2"))
        spec = plan(raw, "pptx", {1: "answer", 5: "zero"}, [0, 2])
        out, report = forms.render(raw, "pptx", p, spec)
        self.assertEqual(p, original)
        self.assertEqual(report["sha"], digest(raw))
        self.assertEqual(report["outputSha"], digest(out))
        self.assertEqual(report["trace"][0]["path"], ["zero", "answer"])
        self.assertNotIn("旧".encode(), payload(out))
        slide = Presentation(BytesIO(out)).slides[0]
        self.assertFalse(slide.has_notes_slide)
        self.assertEqual(slide.shapes[0].text, "固定标题")
        field = slide.shapes[1].shapes[0]
        self.assertEqual(field.text, "本次结果")
        self.assertEqual(field.left, Inches(1))
        self.assertEqual(field.text_frame.paragraphs[0].runs[0].font.size.pt, 27)
        self.assertEqual(slide.shapes[2].table.cell(1, 1).text, "0")
        self.assertEqual(slide.shapes[2].table.cell(0, 0).text, "金额")

    def test_only_transition_choices_are_supported(self):
        compat = "{http://schemas.openxmlformats.org/markup-compatibility/2006}"

        def alternative(tag):
            def create(root):
                wrapper = etree.SubElement(root, compat + "AlternateContent")
                choice = etree.SubElement(wrapper, compat + "Choice")
                etree.SubElement(choice, forms.P + tag)
                etree.SubElement(wrapper, compat + "Fallback")

            return create

        raw = slides()
        path = "ppt/slides/slide1.xml"
        safe = revise(raw, path, alternative("transition"))
        out, _ = forms.render(safe, "pptx", project(), plan(safe, "pptx", {1: "answer"}))
        self.assertNotIn(b"AlternateContent", payload(out))
        with self.assertRaisesRegex(ValueError, "隐藏"):
            forms.inspect(revise(raw, path, alternative("sp")), "pptx")

    def test_word_native_paragraph_table_and_repeated_binding_keep_styles(self):
        raw = document()
        p = project()
        p["records"]["answer"]["value"] = "第一行\n第二行"
        spec = plan(raw, "docx", {1: "answer", 3: "answer"}, [0, 2])
        out, report = forms.render(raw, ".docx", p, spec)
        parsed = forms.inspect(out, "docx")
        self.assertEqual(parsed["regions"][3]["kind"], "cell")
        self.assertEqual(
            [r["text"] for r in parsed["regions"]],
            ["固定标题", "第一行\n第二行", "金额", "第一行\n第二行", ""],
        )
        self.assertEqual(report["cleared"], ["paragraph:5"])
        self.assertNotIn("旧".encode(), payload(out))
        with ZipFile(BytesIO(out)) as z:
            root = etree.fromstring(z.read("word/document.xml"))
            second = list(root.iter(W + "p"))[1]
            self.assertIsNotNone(second.find(f".//{W}b"))
            self.assertEqual(second.find(f".//{W}sz").get(W + "val"), "26")

    def test_word_page_break_is_preserved_and_not_a_body_value(self):
        def page_break(doc):
            run = list(doc.iter(W + "p"))[1].find(W + "r")
            etree.SubElement(run, W + "br").set(W + "type", "page")
            etree.SubElement(run.find(W + "rPr"), W + "vanish").set(W + "val", "0")

        raw = revise(document(), "word/document.xml", page_break)
        out, _ = forms.render(raw, "docx", project(), plan(raw, "docx", {1: "answer"}))
        self.assertEqual(forms.inspect(out, "docx")["regions"][1]["text"], "本次结果")
        with ZipFile(BytesIO(out)) as z:
            root = etree.fromstring(z.read("word/document.xml"))
            self.assertEqual(root.find(f".//{W}br").get(W + "type"), "page")

    def test_excel_preserves_false_zero_missing_blank_and_treats_expression_as_text(self):
        raw = binary(spreadsheet())
        p = project()
        spec = plan(
            raw, "xlsx", {1: "zero", 2: "no", 3: "missing", 4: "empty", 6: "formula", 7: "answer"}, [0]
        )
        out, report = forms.render(raw, ".xlsx", p, spec)
        self.assertEqual(forms.render(raw, "xlsx", p, spec)[0], out)
        cells = load_workbook(BytesIO(out), data_only=False).active
        self.assertEqual(cells.title, "Sheet1")
        self.assertIsNone(cells["A1"].comment)
        self.assertTrue(cells["B1"].font.bold)
        self.assertEqual(cells["B1"].fill.fgColor.rgb, "FF0055AA")
        self.assertEqual(cells.column_dimensions["B"].width, 33)
        self.assertEqual(cells.row_dimensions[1].height, 36)
        self.assertIn("A2:D2", cells.merged_cells)
        self.assertEqual(cells["A2"].value, "本次结果")
        self.assertEqual((cells["B1"].value, cells["B1"].data_type), (0, "n"))
        self.assertIs(cells["C1"].value, False)
        self.assertEqual(cells["D1"].value, "待核")
        self.assertIsNone(cells["E1"].value)
        self.assertIsNone(cells["F1"].value)
        self.assertEqual((cells["G1"].value, cells["G1"].data_type), ("=3*8", "s"))
        statuses = {row["key"]: row["status"] for row in report["trace"]}
        self.assertEqual(statuses["missing"], "pending")
        self.assertEqual(statuses["empty"], "empty")
        self.assertEqual(report["cleared"], ["sheet:1/cell:F1"])

    def test_hidden_connections_and_unsafe_components_rejected(self):
        raw = slides()

        def link(root):
            etree.SubElement(
                root,
                forms._REL + "Relationship",
                Id="rId900",
                TargetMode="External",
                Type=forms.R[1:-1] + "/image",
                Target="https://invalid.example/asset",
            )

        def hidden(root):
            root.find(f".//{forms.P}cNvPr").set("hidden", "1")

        with self.assertRaisesRegex(ValueError, "外部"):
            forms.inspect(revise(raw, "ppt/_rels/presentation.xml.rels", link), "pptx")
        with self.assertRaisesRegex(ValueError, "隐藏"):
            forms.inspect(revise(raw, "ppt/slideMasters/slideMaster1.xml", hidden), "pptx")
        with self.assertRaisesRegex(ValueError, "隐藏"):
            forms.inspect(revise(raw, "ppt/slides/slide1.xml", lambda s: s.set("show", "0")), "pptx")
        with self.assertRaisesRegex(ValueError, "隐藏"):
            forms.inspect(
                revise(
                    document(),
                    "word/document.xml",
                    lambda doc: etree.SubElement(doc.find(f".//{W}rPr"), W + "vanish"),
                ),
                "docx",
            )
        temp = BytesIO(document())
        with ZipFile(temp, "a") as z:
            numbering = etree.Element(W + "numbering")
            etree.SubElement(numbering, W + "lvlText").set(W + "val", "旧金额 %1.")
            z.writestr("word/numbering.xml", etree.tostring(numbering))
        with self.assertRaisesRegex(ValueError, "自定义编号"):
            forms.inspect(temp.getvalue(), "docx")
        for path in ["ppt/media/image.png", "ppt/vbaProject.bin", "ppt/embeddings/object.bin"]:
            temp = BytesIO(raw)
            with ZipFile(temp, "a") as z:
                z.writestr(path, b"untrusted")
            with self.subTest(path=path), self.assertRaises(ValueError):
                forms.inspect(temp.getvalue(), "pptx")

    def test_hidden_sheet_or_formula_is_not_part_of_an_approved_form(self):
        book = spreadsheet()
        book.create_sheet("隐藏").sheet_state = "hidden"
        with self.assertRaisesRegex(ValueError, "隐藏"):
            forms.inspect(binary(book), "xlsx")
        for change in ("formula", "hidden", "mask"):
            book = spreadsheet()
            if change == "formula":
                book.active["C1"] = "=1+1"
            if change == "hidden":
                book.active.column_dimensions["C"].hidden = True
            if change == "mask":
                book.active["C1"].number_format = ";;;"
            with self.subTest(change=change), self.assertRaises(ValueError):
                forms.inspect(binary(book), "xlsx")
