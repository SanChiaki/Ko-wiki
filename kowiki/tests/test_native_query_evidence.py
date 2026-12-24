"""Native table lineage must follow actual SQLite reads, including generated header aliases."""

from copy import deepcopy
from types import SimpleNamespace
from unittest import TestCase

from pptx import Presentation

from kowiki import sources
from kowiki.adaptive import pages
from kowiki.agent.evidence import Inputs
from kowiki.registry import digest
from kowiki.tests.test_native_inputs import binary, grid, page, question


class NativeQueryEvidence(TestCase):
    def load(self, *tables):
        deck = Presentation()
        self.frames = [grid(page(deck), rows).shape_id for rows in tables]
        raw = binary(deck)
        self.data = sources._decode(raw, ".pptx")
        ref = "in1@1"
        self.project = {"docs": {ref: {"role": "input", "sha": digest(raw), "name": "合成表.pptx"}}}
        self.inputs = Inputs(
            SimpleNamespace(
                refs=lambda: [ref],
                metadata=lambda key: self.project["docs"][key],
                get=lambda key, runtime: ({"format": ".pptx"}, self.data),
            )
        )

    def query(self, sql):
        result = self.inputs.run([question("read", sql=sql)])["read"]
        self.assertNotIn("error", result)
        original = deepcopy(result)
        [evidence] = pages._query_evidence(self.project, self.inputs, result)
        self.assertEqual(result, original)
        self.assertEqual(evidence["query"], sql)
        self.assertEqual(evidence["resultSha"], result["digest"])
        self.assertEqual(evidence["columns"], [col for _, col in result["reads"]])
        return result["rows"], evidence

    def test_header_and_letter_follow_the_reordered_second_band_across_pages(self):
        self.load(
            [["编号", "单价", "仓"], ["A", "1", "甲"], ["B", "7", "乙"]],
            [["编号", "数量"], ["C", "3"]],
            [["编号", "单价", "仓"], ["C", "6", "丙"]],
            [["编号", "数量"], ["B", "9"], ["A", "5"]],
        )
        expected = [f"slide:4/table:{self.frames[3]}/R3C2", f"slide:2/table:{self.frames[1]}/R2C2"]
        for sql, values in [
            ("SELECT [数量] FROM T1 ORDER BY _row", [["5"], ["9"], ["3"]]),
            ("SELECT D FROM T1 ORDER BY _row", [["5"], ["9"], ["3"]]),
            ("SELECT SUM(CAST([数量] AS INTEGER)) AS 总量 FROM T1", [[17]]),
            ("SELECT SUM([数量]), SUM(D) FROM T1", [[17, 17]]),
        ]:
            with self.subTest(sql=sql):
                rows, ev = self.query(sql)
                self.assertEqual(rows, values)
                self.assertEqual(ev["sampleLocations"], expected)
                self.assertEqual(
                    [sources.locate(self.data, loc) for loc in ev["sampleLocations"]],
                    [("5", "数量"), ("3", "数量")],
                )

    def test_reserved_duplicate_and_output_aliases_never_borrow_a_column(self):
        self.load([["编号", "Amount", "AMOUNT", "A", '附"注'], ["K", "4", "5", "6", "备注"]])
        bad = self.inputs.run([question("q", sql="SELECT [Amount] FROM T1")])["q"]
        self.assertIn("error", bad)
        self.assertEqual(self.inputs.read_columns("T1", ["Amount", "AMOUNT", "不存在"]), [])
        for sql, value, col in [
            ("SELECT A AS Amount FROM T1", "K", 1),
            ("SELECT C AS 编号 FROM T1", "5", 3),
            ('SELECT [附"注] AS A FROM T1', "备注", 5),
        ]:
            with self.subTest(sql=sql):
                rows, ev = self.query(sql)
                self.assertEqual(rows, [[value]])
                self.assertEqual(ev["sampleLocations"], [f"slide:1/table:{self.frames[0]}/R2C{col}"])

    def test_columnless_reads_have_a_table_span_but_no_sample_cells(self):
        self.load([["编号", "单价", "仓"], ["A", "1", "甲"], ["B", "7", "乙"]])
        for sql in ("SELECT COUNT(*) FROM T1", "SELECT MAX(_row) FROM T1"):
            with self.subTest(sql=sql):
                _, ev = self.query(sql)
                self.assertEqual(ev["location"], f"slide:1/table:{self.frames[0]}")
                self.assertNotIn("sampleLocations", ev)
