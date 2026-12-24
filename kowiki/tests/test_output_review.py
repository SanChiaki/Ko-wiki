"""Compare exported artifacts with governed synthetic data, including deliberate edits."""

from __future__ import annotations

import json
import unittest
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from openpyxl import load_workbook

from kowiki.agent.artifacts.output_review import inspect_files
from kowiki.sources import fingerprint
from kowiki.tests.test_native_delivery import sample
from kowiki.workspace import deck, model


def rewrite(raw, name, update):
    dest = BytesIO()
    changed = False
    with ZipFile(BytesIO(raw)) as src, ZipFile(dest, "w", ZIP_DEFLATED) as out:
        for key in src.namelist():
            before = src.read(key)
            after = update(before) if key == name else before
            changed |= after != before
            out.writestr(key, after)
    assert changed
    return dest.getvalue()


def replace(old, new):
    return lambda data: data.replace(old.encode(), new.encode())


def spreadsheet(raw, edit):
    book = load_workbook(BytesIO(raw))
    edit(book)
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def bundle(project):
    with ZipFile(BytesIO(deck.package(project))) as files:
        return {k: files.read(k) for k in files.namelist() if k.startswith("delivery.")}


class OutputReview(unittest.TestCase):
    def setUp(self):
        self.p = sample(
            layout="compare",
            limits=["仅在现场签收后确认"],
            before=[{"start": "甲方", "via": "已借 1 件", "end": "库房", "rows": [1]}],
            after=[{"start": "库房", "via": "待核 3 件", "end": "乙方", "rows": [3]}],
            chart={
                "title": "借用件数",
                "unit": "件",
                "points": [{"label": "甲方", "value": 1, "row": 1}, {"label": "乙方", "value": 3, "row": 3}],
            },
        )
        p = self.p
        p["deliveryPlan"] = {"formats": ["docx", "pptx", "xlsx"]}
        p["docs"]["in1@1"] = {"ref": "in1@1", "name": "借用清单.xlsx", "sha": "abc", "role": "input"}
        for fact in p["records"].values():
            fact["evidence"][0]["sha"] = "abc"
            fact["claim"] = "pending"
        columns = ["仓库编号", "数量", "补充说明"]
        rows = [["A001", 0, "=2+3"], ["A002", None, "缺少记录，需复核"], ["A003", 7, "提醒。" * 12000]]
        p["registers"] = [
            {
                "title": "库存/按批次",
                "id": "stock",
                "key": "仓库编号",
                "scope": "全部仓库",
                "condition": "截止交接日",
                "columns": columns,
                "rows": rows,
                "record": "entry1",
                "sourceDigest": {"in1@1": "abc"},
                "digest": fingerprint([columns, rows]),
            }
        ]
        self.view = model.resolve(p)
        self.data = bundle(p)

    def check(self, **changes):
        return inspect_files(self.p, self.view, {**self.data, **changes})

    def test_live_outputs_header_variation_and_non_blocking_layout_warning(self):
        result = self.check()
        self.assertTrue(result["ok"], result)
        self.assertTrue(json.dumps(result, ensure_ascii=False))
        self.assertEqual(result["files"]["xlsx"]["registers"][0]["checked"], 3)
        self.assertEqual(result["files"]["pptx"]["charts"], 1)
        self.assertGreater(result["files"]["docx"]["rowsChecked"], 5)
        self.view["pages"][0]["items"][0]["overflow"] = True
        self.data["delivery.docx"] = rewrite(
            self.data["delivery.docx"], "word/document.xml", replace("依据与适用条件", "条件")
        )

        def rename(wb):
            wb["交付明细"]["H1"] = "具体处理"
            wb["库存 按批次"]["B5"] = "实盘数量"

        self.data["delivery.xlsx"] = spreadsheet(self.data["delivery.xlsx"], rename)
        result = self.check()
        self.assertTrue(result["ok"], result)
        self.assertTrue(result["warnings"])

    def test_missing_and_broken_artifacts_do_not_skip_remaining_file(self):
        del self.data["delivery.docx"]
        self.data["delivery.pptx"] = b"broken"
        result = self.check()
        self.assertFalse(result["ok"])
        self.assertFalse(result["files"]["docx"]["ok"])
        self.assertFalse(result["files"]["pptx"]["ok"])
        self.assertTrue(result["files"]["xlsx"]["ok"])

    def test_mutated_conditions_ppt_source_and_xlsx_register(self):
        self.data["delivery.docx"] = rewrite(
            self.data["delivery.docx"], "word/document.xml", replace("仅在现场签收后确认", "确认无误")
        )
        self.data["delivery.pptx"] = rewrite(
            self.data["delivery.pptx"], "ppt/notesSlides/notesSlide1.xml", replace("明细!B2", "明细!B9")
        )
        self.data["delivery.xlsx"] = spreadsheet(
            self.data["delivery.xlsx"], lambda wb: wb["库存 按批次"].__setitem__("B7", 0)
        )
        result = self.check()
        for file in result["files"].values():
            self.assertFalse(file["ok"], result)
        self.assertIn("备注", "".join(result["errors"]))

    def test_tampered_chart_workbook_units_and_status(self):
        def changed(blob):
            return spreadsheet(blob, lambda wb: wb.active.__setitem__("B2", 17))

        self.data["delivery.pptx"] = rewrite(
            self.data["delivery.pptx"], "ppt/embeddings/Microsoft_Excel_Sheet1.xlsx", changed
        )
        self.data["delivery.docx"] = rewrite(
            self.data["delivery.docx"], "word/document.xml", replace("在外 2 件", "在外 2 箱")
        )
        self.data["delivery.xlsx"] = spreadsheet(
            self.data["delivery.xlsx"], lambda wb: wb["交付明细"].__setitem__("D2", "已审")
        )
        report = self.check()
        self.assertIn("图表原始数据", "".join(report["errors"]))
        self.assertTrue(all(not v["ok"] for v in report["files"].values()))

    def test_record_and_version_drift_even_before_reopening(self):
        self.p["records"]["entry1"]["value"] = "在外 7 件"
        self.p["docs"]["in1@1"]["sha"] = "new-hash"
        result = self.check()
        self.assertFalse(result["ok"])
        self.assertIn("记录 entry1", "".join(result["errors"]))
        self.assertIn("版本", "".join(result["errors"]))

    def test_pending_without_sources_is_visible_even_when_file_is_consistent(self):
        project = sample(2)
        project["records"]["entry1"]["evidence"] = []
        project["docs"]["in1@1"] = {"name": "借用清单.xlsx", "sha": "a" * 64}
        project["records"]["entry2"]["evidence"][0]["sha"] = "a" * 64
        view = model.resolve(project)
        report = inspect_files(project, view, {"pptx": deck.powerpoint(project, view)})
        self.assertTrue(report["ok"], report["errors"])
        info = report["traceability"]
        self.assertEqual(info["excludedTemplates"] + info["elements"], len(view["trace"]))
        self.assertGreater(info["linked"], 0)
        self.assertGreater(info["elements"], info["linked"])
        gaps = info["withoutSource"]
        self.assertEqual(info["elements"], info["linked"] + len(gaps))
        for row in gaps:
            self.assertEqual(row["status"], "pending")
            self.assertNotIn("entry2", view["trace"][row["token"]]["path"])
        self.assertTrue(any("未关联原始资料位置" in w for w in report["warnings"]))

    def test_only_requested_formats_and_manual_edits_are_used(self):
        self.p["deliveryPlan"]["formats"] = ["docx"]
        deck.edit(
            self.p, {"op": "edit", "page": "part1-1", "item": "r1c1", "props": {"text": "手工补充"}}, "编辑人"
        )
        self.view = model.resolve(self.p)
        self.data = bundle(self.p)
        report = self.check()
        self.assertTrue(report["ok"], report)
        self.assertEqual(list(report["files"]), ["docx"])
        self.assertEqual(report["edits"], 1)
        self.assertTrue(report["warnings"])
