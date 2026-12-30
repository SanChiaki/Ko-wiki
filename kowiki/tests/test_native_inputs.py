"""Synthetic current-project inputs. No external files, services or model calls."""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from contextlib import closing
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook
from pptx import Presentation
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.util import Inches

from kowiki import learning, sources
from kowiki.adaptive import case_audit, judgments
from kowiki.agent.evidence import Inputs, visible
from kowiki.builder import materials, runs
from kowiki.workspace.store import Actor, Store


def binary(doc):
    stream = BytesIO()
    doc.save(stream)
    return stream.getvalue()


def page(deck, title="库存清点"):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    if title:
        slide.shapes.add_textbox(0, 0, Inches(5), Inches(1)).text = title
    return slide


def grid(slide, rows):
    frame = slide.shapes.add_table(len(rows), len(rows[0]), 0, Inches(1), Inches(6), Inches(3))
    for i, row in enumerate(rows):
        for j, value in enumerate(row):
            if value is not None:
                frame.table.cell(i, j).text = value
    return frame


def question(name, **kw):
    return {"id": name, "purpose": "核实原文", **kw}


class NativeInputs(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.home = Path(temp.name)
        learning.init(self.home / "work", "intake", "核实本次盘点")
        self.src = sources.Sources(self.home / "work")

    def add(self, ref, ext, raw, role="input"):
        path = self.home / (ref + ext)
        path.write_bytes(raw)
        self.src.add(path, ref, role)

    def test_bands_reordered_rows_nulls_and_auditable_cross_format_query(self):
        deck = Presentation()
        # Different row order AND page breaks in the second band.
        grid(page(deck), [["编号", "数量", "仓"], ["001", "3", "甲"], ["002", None, "乙"]])
        grid(page(deck), [["编号", "备注", "待核"], ["003", "X", None]])
        grid(page(deck), [["编号", "数量", "仓"], ["003", "0", "丙"]])
        last = grid(page(deck), [["编号", "备注", "待核"], ["002", "Y", None], ["001", "Á β\n", None]])
        self.add("in1@1", ".pptx", binary(deck))
        book = Workbook()
        book.active.title = "合同"
        book.active.append(["编号", "上限"])
        book.active.append(["001", 9])
        self.add("in2@1", ".xlsx", binary(book))
        inputs = Inputs(self.src)
        self.assertEqual(list(inputs.tables), ["T1", "T2"])
        self.assertEqual(
            inputs.tables["T1"],
            [
                ["编号", "数量", "仓", "备注", "待核"],
                ["001", "3", "甲", "Á β\n", None],
                ["002", None, "乙", "Y", None],
                ["003", "0", "丙", "X", None],
            ],
        )
        self.assertEqual(inputs.profile["T1"]["native"]["bands"], 2)
        self.assertEqual(inputs.profile["T1"]["native"]["parts"], 4)
        self.assertEqual(inputs.profile["T1"]["columns"]["E"][1], 0)
        self.assertEqual(inputs.documents["in1@1"]["tables"], ["T1"])
        self.assertEqual(inputs.origin("T2", 2, "B")["location"], "合同!B2")
        ev = inputs.origin("T1", 2, "D")
        self.assertEqual(ev["location"], f"slide:4/table:{last.shape_id}/R3C2")
        self.assertEqual(ev["header"], "备注")
        self.assertEqual(inputs.read(ev["ref"], ev["location"])["text"], ev["value"])
        self.assertEqual(inputs.excerpts("001", ["T1"]), {})
        for row in range(1, 5):
            for col in "ABCDE":
                item = inputs.origin("T1", row, col)
                self.src.verify(item, runtime=True)
                self.assertEqual(item["value"], inputs.tables["T1"][row - 1]["ABCDE".index(col)])
        with self.assertRaises(ValueError):
            self.src.verify({**ev, "value": "Y"}, runtime=True)
        with self.assertRaises(ValueError):
            inputs.origin("T1", 99, "B")
        with self.assertRaises(ValueError):
            inputs.read(ev["ref"], ev["location"] + "7")
        result = inputs.run(
            [
                question("sum", sql="SELECT SUM(B), count(B), count(*) FROM T1"),
                question("detail", sql='SELECT t._row, t.A, t."备注", u.B FROM T1 t JOIN T2 u ON u.A=t.A'),
                question("original", ref=ev["ref"], location=ev["location"]),
            ]
        )
        self.assertEqual(result["sum"]["rows"], [[3, 2, 3]])
        self.assertEqual(result["detail"]["rows"], [[2, "001", "Á β\n", 9]])
        self.assertEqual(result["original"]["evidence"][0]["quote"], ev["value"])
        self.assertEqual(inputs.search("Á β")[0]["location"], ev["location"])
        self.assertEqual(self.src.match(["Y"])["candidates"][0]["column"], "D")
        pick = {
            "input": "items",
            "sheet": "库存清点",
            "field": "备注",
            "where": {"编号": "001"},
            "op": "single",
        }
        self.assertEqual(sources.query(self.src, {"items": ev["ref"]}, pick)["value"], ev["value"])
        verified = judgments.verify(
            SimpleNamespace(inputs=inputs),
            {"T1": "A"},
            "001",
            {"results": {"memo": {"evidence": [{"table": "T1", "row": 2, "column": "D"}], "checks": []}}},
        )
        self.assertEqual(verified[0]["cells"], [ev])

    def test_read_trails_belong_to_the_query_and_unlabelled_cells_remain_verifiable(self):
        for n in range(2):
            self.add(f"list{n}@1", ".csv", f"编号,,说明\n{n},0,样本".encode())
        inputs = Inputs(self.src)
        ev = inputs.origin("T1", 2, "B")
        self.assertIsNone(ev["header"])
        self.src.verify(ev, runtime=True)
        left, right = set(), set()
        with closing(inputs.db(left)) as first, closing(inputs.db(right)) as second:
            first.execute("SELECT A FROM T1").fetchall()
            second.execute("SELECT B FROM T2").fetchall()
        self.assertEqual(left, {("T1", "A")})
        self.assertEqual(right, {("T2", "B")})

    def test_full_register_values_are_host_only_and_byte_bounded(self):
        note = "长文本" * 100
        self.add("stock@1", ".csv", f"编号,说明\n一,{note}\n二,补录".encode())
        inputs = Inputs(self.src)
        query = question("items", sql="SELECT A,B FROM T1 ORDER BY _row", full=True)
        preview = inputs.run([query])["items"]
        self.assertNotEqual(preview["rows"][0][1], note)
        full = inputs.run([query], full=True)["items"]
        self.assertEqual(full["rows"][0][1], note)
        self.assertTrue(full["complete"])
        self.assertFalse(inputs.run([query], full=True, limit=1)["items"]["complete"])
        with patch("kowiki.agent.evidence.FULL_RESULT_BYTES", 1200):
            batch = inputs.run([query, {**query, "id": "other"}], full=True)
        self.assertEqual(batch["items"]["rows"][0][1], note)
        self.assertIn("分批导出", batch["other"]["error"])
        self.assertNotIn("rows", batch["other"])

    def test_no_implicit_dedup_or_ambiguous_joins(self):
        first = [["编号", "仓", "件数"], ["A", "一", "3"], ["B", "二", "2"]]
        for title, rows in [
            ("异名", [["编号", "状态"], ["A", "清"], ["B", "清"]]),
            ("库存清点", [["编号", "状态"], ["A", "清"]]),
            ("库存清点", [["编号", "状态"], ["A", "清"], ["A", "待核"]]),
            ("库存清点", [["编号", "状态"], ["A", "清"], [None, "待核"]]),
            ("库存清点", [["编号", "仓", "状态"], ["A", "二", "清"], ["B", "一", "清"]]),
        ]:
            with self.subTest(rows=rows):
                deck = Presentation()
                grid(page(deck), first)
                grid(page(deck, title), rows)
                data = sources._decode(binary(deck), ".pptx")
                self.assertEqual(list(sources.tables(data).values()), [first, rows])
        deck = Presentation()
        grid(page(deck), first)
        grid(page(deck), first)
        data = sources._decode(binary(deck), ".pptx")
        self.assertEqual(sources.tables(data)["库存清点"], first + first[1:])
        deck = Presentation()
        grid(page(deck, None), first)
        grid(page(deck, None), first)
        self.assertEqual(len(sources.tables(sources._decode(binary(deck), ".pptx"))), 2)

    def test_merged_cells_stay_native_and_no_implied_rows(self):
        deck = Presentation()
        t = grid(page(deck), [["合并标题", None], ["库存", "3"]])
        t.table.cell(0, 0).merge(t.table.cell(0, 1))
        self.add("notes@1", ".pptx", binary(deck))
        inputs = Inputs(self.src)
        self.assertFalse(inputs.tables)
        items = inputs.read("notes@1", "slide:1")["shapes"]
        self.assertTrue(items[-1]["merged"])
        hit = inputs.search("库存", ref="notes@1")[-1]
        self.assertEqual(hit["location"], f"slide:1/table:{t.shape_id}/R2C1")
        self.src.verify(hit, runtime=True)

    def test_text_deck_slide_order_groups_and_explicit_connectors_only(self):
        deck = Presentation()
        page(deck, "说明页")
        slide = page(deck, "库位示意")
        group = slide.shapes.add_group_shape()
        left = group.shapes.add_textbox(0, 0, Inches(1), Inches(1))
        left.text = "甲库"
        right = group.shapes.add_textbox(Inches(2), 0, Inches(1), Inches(1))
        right.text = "乙库"
        attached = group.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, Inches(2), 0)
        attached.begin_connect(left, 0)
        attached.end_connect(right, 1)
        group.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, 0, 0, Inches(2), 0)
        order = deck.slides._sldIdLst
        order.insert(0, order[-1])
        self.add("in@1", ".pptx", binary(deck))
        self.add("past@1", ".md", "保密原答\n其他页".encode(), "history")
        self.add("spec@1", ".txt", "不可作运行输入".encode(), "reference")
        inputs = Inputs(self.src)
        self.assertFalse(inputs.tables)
        self.assertEqual(set(inputs.documents), {"in@1"})
        self.assertEqual(inputs.documents["in@1"]["pages"], 2)
        slide = inputs.read("in@1", "slide:1")
        self.assertIn("库位示意", slide["text"])
        self.assertIn("说明页", inputs.read("in@1", "slide:2")["text"])
        by_id = {item["id"]: item for item in slide["shapes"]}
        self.assertEqual(by_id[left.shape_id]["parent"], by_id[group.shape_id]["location"])
        self.assertIn("off", by_id[left.shape_id]["transform"])
        links = [item for item in slide["shapes"] if item["kind"] == "connector"]
        self.assertEqual([item["linked"] for item in links], [True, False])
        self.assertEqual([links[0]["start"], links[0]["end"]], [left.shape_id, right.shape_id])
        query = question("read", ref="in@1", location="slide:1")
        result = inputs.run([query, question("find", search="乙库")])
        self.assertEqual(result["read"], inputs.run([query])["read"])
        self.assertTrue(result["read"]["complete"])
        self.assertFalse(inputs.run([query], limit=2)["read"]["complete"])
        self.assertTrue(any(row[3].get("linked") for row in result["read"]["rows"]))
        native = [ev for ev in result["read"]["evidence"] if "value" in ev]
        self.assertEqual([ev["value"]["linked"] for ev in native], [True, False])
        for ev in native:
            self.src.verify(ev, runtime=True)
            self.assertEqual(inputs.read("in@1", ev["location"])["structure"], ev["value"])
        with self.assertRaises(ValueError):
            self.src.verify({**native[1], "value": native[0]["value"]}, runtime=True)
        quote = result["find"]["evidence"][0]
        self.assertEqual(quote["location"], f"slide:1/shape:{right.shape_id}")
        self.src.verify(quote, runtime=True)
        self.assertNotIn("past@1/line:1", visible(self.src, {"past@1/line:1"}))
        for ref in ("past@1", "spec@1"):
            with self.assertRaises(ValueError):
                inputs.read(ref, "line:1")
            self.assertIn("error", inputs.run([question("bad", search="原答", ref=ref)])["bad"])
        self.assertFalse(inputs.search("原答"))
        self.assertFalse(inputs.search("甲库乙库"))

    def test_case_scoped_text_excerpts_in_mixed_judgments(self):
        self.add("in@1", ".csv", "编号,数量\nX1,3\nX2,4".encode())
        self.add("memo@1", ".md", "X10 已核\nX1 尚待核查".encode())
        self.add("other@1", ".txt", "X1 异项目记录".encode())
        groups = {"in@1": {"case": "a"}, "memo@1": {"case": "a"}, "other@1": {"case": "b"}}
        inputs = Inputs(self.src, groups)
        with self.assertRaisesRegex(ValueError, "跨项目"):
            inputs.search("X1")
        notes = inputs.excerpts("X1", ["T1"])
        self.assertEqual(notes, {"d1": {"ref": "memo@1", "location": "line:2", "quote": "X1 尚待核查"}})
        self.assertEqual(inputs.read("memo@1", "line:2")["text"], notes["d1"]["quote"])
        self.src.verify(notes["d1"], runtime=True)
        ev = [{"table": "T1", "row": 2, "column": "B"}, {"document": "d1"}]
        answer = {"results": {"review": {"status": "conditional", "evidence": ev, "checks": []}}}
        session = SimpleNamespace(inputs=inputs)
        self.assertEqual(judgments.verify(session, {"T1": "A"}, "X1", answer)[0]["cells"][1], notes["d1"])
        with self.assertRaisesRegex(ValueError, "主体"):
            judgments.verify(session, {"T1": "A"}, "X2", answer)
        ev[1]["document"] = "d9"
        with self.assertRaisesRegex(ValueError, "摘录"):
            judgments.verify(session, {"T1": "A"}, "X1", answer)

    def test_word_paragraphs_and_opt_in_pdf(self):
        raw = BytesIO()
        with ZipFile(raw, "w") as z:
            z.writestr(
                "word/document.xml",
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>
                <w:p><w:r><w:t>清点</w:t></w:r><w:r><w:t>说明</w:t></w:r></w:p>
                <w:p><w:r><w:t>逐项复核</w:t></w:r></w:p></w:body></w:document>""",
            )
        self.add("note@1", ".docx", raw.getvalue())
        inputs = Inputs(self.src)
        self.assertEqual(inputs.search("复核")[0]["location"], "paragraph:2")
        self.assertEqual(inputs.read("note@1", "paragraph:1")["text"], "清点说明")
        with (
            patch.dict(os.environ, {"KOWIKI_BUILDER_PDF": "0"}),
            self.assertRaisesRegex(ValueError, "未开启"),
        ):
            sources._decode(b"%PDF-1.4", ".pdf")
        with (
            patch.dict(os.environ, {"KOWIKI_BUILDER_PDF": "1"}),
            patch("kowiki.source_documents.shutil.which", return_value="pdftotext"),
            patch(
                "kowiki.source_documents.subprocess.run",
                return_value=SimpleNamespace(stdout="第一页\f说明\f".encode()),
            ),
        ):
            self.add("pdf@1", ".pdf", b"%PDF-1.4")
            inputs = Inputs(self.src)
            self.assertEqual(inputs.read("pdf@1", "page:2")["text"], "说明")
            self.src.verify(inputs.search("说明", ref="pdf@1")[0], runtime=True)

    def test_untrusted_document_is_rejected_before_parsing(self):
        raw = BytesIO()
        with ZipFile(raw, "w") as z:
            z.writestr("word/document.xml", "<!DOCTYPE x><x/>")
        with self.assertRaisesRegex(ValueError, "自定义实体"):
            self.add("bad@1", ".docx", raw.getvalue())
        self.assertFalse(self.src.refs())


class EvidenceBoundaries(unittest.TestCase):
    def setUp(self):
        self.store = Store(Path(self.enterContext(tempfile.TemporaryDirectory())))
        self.state = {"id": "guard", "mode": "grow", "docs": {}, "retired": [], "attempts": []}
        self.actor = Actor("甲", "developer")

    def prepare(self, use, filename, raw, case=""):
        return materials.prepare(
            self.store,
            self.state,
            {"name": filename, "use": use, "case": case, "edition": "v1"},
            self.actor,
            raw=raw,
        )

    def register(self, *args):
        doc = self.prepare(*args)
        materials.validate(self.state, doc)
        self.state["docs"][doc["id"]] = doc
        return doc

    def test_rewrapped_training_input_allowed_as_trial_but_not_independent(self):
        book = Workbook()
        for row in (["货号", "库存", "预留"], ["001", 8, None], ["002", 3, 0]):
            book.active.append(row)
        old = self.register("pastIn", "仓库.xlsx", binary(book), "甲")
        deck = Presentation()
        grid(page(deck), [["货号", "预留"], ["002", "0"], ["001", None]])
        grid(page(deck), [["货号", "库存"], ["001", "8"], ["002", "3"]])
        raw = binary(deck)
        trial = self.register("trial", "更名.pptx", raw, "甲")
        self.assertNotEqual(old["content"], trial["content"])
        self.assertTrue(materials.equivalent(old, trial))
        with self.assertRaisesRegex(ValueError, "独立验收"):
            self.register("blind", "另一个名称.pptx", raw, "乙")
        self.state["retired"] = [old]
        self.state["docs"] = {}
        with self.assertRaisesRegex(ValueError, "独立验收"):
            self.register("blind", "另一个名称.pptx", raw, "乙")
        del old["equivalents"]  # Same check for an immutable build created before native import.
        with self.assertRaisesRegex(ValueError, "独立验收"):
            self.prepare("blind", "另一个名称.pptx", raw, "乙")
        self.register("trial", "再次试做.pptx", raw, "甲")
        different = self.prepare("blind", "新项目.csv", "货号,库存,预留\n1,8,\n2,3,0\n".encode(), "丙")
        self.assertFalse(materials.equivalent(trial, different))

    def test_same_text_restyled_or_converted_cannot_reenter_as_input(self):
        deck = Presentation()
        slide = page(deck, "交付样稿")
        old = self.register("pastOut", "原件.pptx", binary(deck), "甲")
        self.assertEqual(old["content"], sources.fingerprint({"slides": ["交付样稿"]}))
        slide.shapes[0].left = Inches(2)
        moved = self.prepare("trial", "新版.pptx", binary(deck))
        self.assertNotEqual(moved["sha"], old["sha"])
        with self.assertRaisesRegex(ValueError, "不能作为"):
            materials.validate(self.state, moved)
        renamed = self.prepare("trial", "提取.md", "交付 样稿".encode())
        with self.assertRaisesRegex(ValueError, "不能作为"):
            materials.validate(self.state, renamed)
        self.state["docs"] = {}
        self.state["retired"] = [{**old, "use": "template"}]
        with self.assertRaisesRegex(ValueError, "版式样本"):
            materials.validate(self.state, renamed)
        self.state["retired"] = [{**old, "use": "gold"}]
        with self.assertRaisesRegex(ValueError, "不能作为"):
            self.register("blind", "伪装.txt", "交付样稿".encode(), "乙")

    def test_sealed_scope_searches_native_and_unstructured_inputs_including_retired(self):
        deck = Presentation()
        grid(page(deck), [["编号", "状态"], ["A-009", "核清"]])
        old = self.register("pastIn", "清单.pptx", binary(deck), "甲")
        notes = self.register("trial", "补录.md", "对照表\n批次：Ｂ－００９ 已登记".encode(), "甲")
        for previous, scope in [(old, "A-009"), (notes, "B-009")]:
            data = materials.read(self.store, self.state, previous)
            self.assertTrue(materials.mentions_scope(data, scope))
            self.assertFalse(materials.mentions_scope(data, scope[:-1]))
            del self.state["docs"][previous["id"]]
            sealed = self.register("blind", "独立记录.csv", "编号,件数\n新,5".encode(), scope)
            self.state["retired"].append(previous)
            # Registered first, the project is still refused before generation.
            with patch.object(runs, "generate") as generate, self.assertRaisesRegex(ValueError, "编号已出现"):
                runs._sealed_inputs(self.store, self.state, scope, self.actor)
            generate.assert_not_called()
            self.state["docs"].pop(sealed["id"])
            with self.assertRaisesRegex(ValueError, "编号已出现"):
                self.register("blind", "独立记录.csv", "编号,件数\n新,5".encode(), scope)

    def test_case_audit_uses_actual_native_cell_for_peer_and_subject(self):
        deck = Presentation()
        grid(page(deck), [["编号", "品类"], ["X1", "李"], ["X2", "李"]])
        second = grid(page(deck), [["编号", "数量"], ["X2", "4"], ["X1", "5"]])
        folder = self.store.root / "isolated"
        learning.init(folder, "observe", "查库存")
        src = sources.Sources(folder)
        src._register(lambda: binary(deck), ".pptx", "in@1", "input")
        session = SimpleNamespace(
            inputs=Inputs(src),
            get={"turns/survey": {"match": {"T1": "A"}}, "turns/dimensions": {"core": ["T1"]}}.__getitem__,
        )
        pool = {
            "pool": [{"entity": "X2"}],
            "groups": [{"entity": "X2", "count": 2}],
            "dimensions": [
                {"table": "T1", "column": "B", "criterion": "primary", "label": "品类"},
                {"table": "T1", "column": "C", "label": "数量"},
            ],
        }
        index = {}
        case_audit.measure(session, pool, {"X2": ["对照"]}, index)
        sha = self.store.put("guard", json.dumps(index).encode())
        found = case_audit.find(self.store, "guard", sha, "X1")
        expected = f"slide:2/table:{second.shape_id}"
        self.assertEqual(found["observations"][1]["addresses"], [expected + "/R3C2"])
        self.assertEqual(found["selection"]["group"]["splits"][0]["addresses"], [expected + "/R2C2"])
