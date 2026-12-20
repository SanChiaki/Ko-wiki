import tempfile
import unittest
from pathlib import Path

from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from kowiki import learning, registry
from kowiki.sources import Sources, compare_keys, query, same


class SourceTests(unittest.TestCase):
    def setUp(self):
        base = tempfile.TemporaryDirectory()
        self.addCleanup(base.cleanup)
        self.root = Path(base.name)
        self.folder = self.root / "sample"
        learning.init(self.folder, "P", "核实库存")
        book = Workbook()
        ws = book.active
        ws.title = "清单"
        for row in (["批次", "编号", "件数", "有效"], ["A", "a", 5, True], ["B", "a", 0, False],
                    ["B", "b", None, True], ["C", None, 2, True], ["D", "x", "=1+1", False]):
            ws.append(row)
        book.create_sheet("多列").append(["编号", "编号"])
        self.source = self.root / "scan.xlsx"
        book.save(self.source)
        self.src = Sources(self.folder)
        self.scan = self.src.add(self.source, "scan@2", "input")
        self.csv = self.root / "stock.csv"
        self.csv.write_text("编号,备注\na,一\nc,二\n,缺号\n", encoding="utf-8-sig")
        self.src.add(self.csv, "stock@1", "reference")
        note = self.root / "report.md"
        note.write_text("过往报告\n两 件物品\n", encoding="utf-8")
        self.src.add(note, "report@1", "history")

    def query(self, **changes):
        spec = {"input": "current", "sheet": "清单", **changes}
        return query(self.src, {"current": "scan@2"}, spec, "B")

    def test_original_change_does_not_change_blob_but_mutating_blob_fails(self):
        self.source.write_bytes(b"new")
        self.assertEqual(self.src.inspect("scan@2")["tables"]["清单"]["headers"]["B"], "编号")
        path = self.folder / "sources" / "blobs" / self.scan["sha256"]
        path.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            Sources(self.folder).get("scan@2")

    def test_source_ref_is_immutable_versioned_and_local(self):
        for name in ("scan@2", "../escape@1", "unversioned", "file@../z", "a@"):
            with self.subTest(ref=name), self.assertRaises(ValueError):
                self.src.add(self.csv, name, "input")
        meta = self.folder / "sources" / "scan@2.yaml"
        meta.write_text(registry.dump({**self.scan, "project": "another"}))
        with self.assertRaises(ValueError):
            self.src.inspect("scan@2")

    def test_original_value_header_coordinates_and_history_filter(self):
        cite = {"ref": "scan@2", "location": "清单!C3", "value": 0, "header": "件数"}
        self.assertEqual(self.src.verify(cite)["sha256"], self.scan["sha256"])
        for change in ({"value": False}, {"value": None}, {"header": "编号"}, {"location": "清单!A0"},
                       {"location": "清单!Z7"}, {"location": "line:3"}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.src.verify({**cite, **change})
        note = {"ref": "report@1", "location": "line:2", "quote": "两件物品"}
        self.src.verify(note)
        with self.assertRaisesRegex(ValueError, "历史"):
            self.src.verify(note, runtime=True)
        with self.assertRaises(ValueError):
            self.src.verify({**note, "quote": "三件"})
        self.assertFalse(same({"n": [0]}, {"n": [False]}))

    def test_ppt_text_table_and_page_are_checked_together(self):
        p = Presentation()
        first = p.slides.add_slide(p.slide_layouts[6])
        first.shapes.add_textbox(0, 0, Inches(4), Inches(1)).text = "历史交付"
        second = p.slides.add_slide(p.slide_layouts[6])
        second.shapes.add_table(1, 1, 0, 0, Inches(3), Inches(2)).table.cell(0, 0).text = "未确认 3 项"
        path = self.root / "report.pptx"
        p.save(path)
        self.src.add(path, "report@2", "history")
        ref = {"ref": "report@2", "location": "slide:2", "quote": "未确认3项"}
        self.src.verify(ref)
        for page in ("slide:1", "slide:3", "slide:0"):
            with self.assertRaises(ValueError):
                self.src.verify(dict(ref, location=page))

    def test_match_and_compare_report_ambiguity(self):
        hits = self.src.match(["a", "b"])["candidates"]
        self.assertEqual((hits[0]["sheet"], hits[0]["column"], hits[0]["rows"]), ("清单", "B", 3))
        report = compare_keys(self.src, ("scan@2", "清单", "编号"), ("stock@1", "data", "编号"))
        self.assertEqual(report["matched"], 1)
        self.assertEqual(report["left"]["duplicates"], [[2, 3]])
        self.assertEqual(report["left"]["missing"], [5])
        self.assertEqual(report["right_only_rows"], [3])
        with self.assertRaises(ValueError):
            self.src.match(["a"], ["report@1"])

    def test_exact_filters_and_replay(self):
        self.assertEqual(self.query(op="count", where={"批次": "$scope"})["rows"], [3, 4])
        self.assertEqual(self.query(op="sum", field="件数", where={"编号": "a"})["value"], 5)
        self.assertEqual(self.query(op="histogram", field="编号", where={"批次": "B"})["value"], {"a": 1, "b": 1})
        self.assertEqual(self.query(op="single", field="件数", where={"件数": 0})["value"], 0)
        self.assertEqual(self.query(op="distinct", field="编号", where={"编号": "a"})["value"], 1)
        with self.assertRaisesRegex(ValueError, "类型不符"):
            self.query(op="count", where={"件数": "5"})
        with self.assertRaisesRegex(ValueError, "类型不符"):
            self.query(op="count", where={"有效": 0})

    def test_missing_and_uncached_formula_are_not_zero(self):
        for op in ("distinct", "sum"):
            stats = self.query(op=op, field="件数")
            self.assertIsNone(stats["value"])
            self.assertEqual(stats["missing"], [4, 6])
        self.assertIsNone(self.query(op="single", field="件数", where={"批次": "D"})["value"])
        self.assertIsNone(self.query(op="single", field="件数", where={"批次": "E"})["value"])

    def test_invalid_or_ambiguous_mapping_fails_closed(self):
        for spec in ({"op": "count", "field": "编号"}, {"op": "sum", "field": "编号"},
                     {"op": "single", "field": "编号"}, {"op": "distinct", "sheet": "多列", "field": "编号"},
                     {"op": "sum", "field": "旧列"}, {"op": "eval"}, {"op": "count", "filters": {}}):
            with self.subTest(spec=spec), self.assertRaises(ValueError):
                self.query(**spec)
