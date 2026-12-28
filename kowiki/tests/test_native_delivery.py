"""Synthetic, fully local tests of adaptive Office export and its evidence bindings."""

from __future__ import annotations

import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

from lxml import etree
from openpyxl import load_workbook
from pptx import Presentation
from pptx.util import Inches

from kowiki import learning, registry, sources
from kowiki.adaptive import companion, pages
from kowiki.agent.artifacts import fidelity, native
from kowiki.agent.evidence import Inputs
from kowiki.workspace import deck, model
from kowiki.workspace.store import Store


def sample(count=4, **attributes):
    project = model.empty("sample", "借还核对")
    rows, keys = [], []
    for n in range(1, count + 1):
        key = f"entry{n}"
        row = {"label": f"借用组 {n}", "result": f"在外 {n} 件", "why": "以签收单为准", "state": "pending"}
        project["records"][key] = {
            "label": row["label"],
            "kind": "proposal",
            "value": row["result"],
            "parents": [],
            "scope": "场馆",
            "object": None,
            "verified": False,
            "pending": True,
            "logic": row["why"],
            "evidence": [{"ref": "in1@1", "name": "借用清单.xlsx", "location": "明细!B" + str(n + 1)}],
        }
        rows.append(row)
        keys.append(key)
    page = {
        "title": "轮转器材",
        "summary": "仅在审批通过后调拨",
        "scope": "场馆",
        "rows": rows,
        "layout": "auto",
        **attributes,
    }
    pages._layout(project, page, {"type": "case", "section": "库存", "entity": "G1"}, 1, keys)
    project["layoutReview"] = native.review_scene(model.resolve(project))
    return project


class NativeDelivery(unittest.TestCase):
    def test_requested_bundle_formats_only_and_real_digests(self):
        project = sample()
        for formats in (None, ["xlsx"], ["docx"], ["xlsx", "docx"], ["pptx", "docx", "xlsx"]):
            with self.subTest(formats=formats):
                if formats:
                    project["deliveryPlan"] = {"formats": formats}
                with ZipFile(BytesIO(deck.package(project))) as bundle:
                    expected = formats or ["pptx"]
                    self.assertCountEqual(
                        bundle.namelist(),
                        [
                            "lineage.html",
                            "lineage.json",
                            "evidence.csv",
                            *("delivery." + k for k in expected),
                        ],
                    )
                    manifest = json.loads(bundle.read("lineage.json"))
                    for ext in ("pptx", "docx", "xlsx"):
                        if ext not in expected:
                            self.assertNotIn(ext + "_sha256", manifest)
                            continue
                        raw = bundle.read("delivery." + ext)
                        self.assertEqual(manifest[ext + "_sha256"], registry.digest(raw))
                        sources.inspect_package(raw, "." + ext)
                    if "pptx" not in expected:
                        self.assertNotIn("PPT 备注", bundle.read("lineage.html").decode())
        project["deliveryPlan"] = {"formats": ["../other"]}
        with self.assertRaises(ValueError):
            deck.package(project)

    def test_wide_sheet_and_excel_limit_do_not_truncate_annotation(self):
        project = sample()
        text = "应核对原始签收时间。" * 4500
        labels = [f"字段{i}" for i in range(75)]
        row = [123456789012345678, *range(73), text]
        project["registers"] = [{"title": "长文本", "columns": labels, "rows": [row]}]
        wb = load_workbook(BytesIO(companion.export(project, "xlsx")))
        main = wb.worksheets[0]
        self.assertEqual(main.max_column, len(labels))
        self.assertGreater(main.page_setup.fitToWidth, 1)
        self.assertEqual(main.cell(main.max_row, 1).value, str(row[0]))
        self.assertIn("长文本", main.cell(main.max_row, len(labels)).value)
        self.assertEqual("".join(v[2] for v in list(wb["长文本"].values)[1:]), text)

    def test_editable_table_and_directed_links_keep_individual_citations(self):
        project = sample(
            layout="compare",
            limits=["以签收为准，未批准不能转交"],
            before=[{"start": "东库", "via": "已借 1 件", "end": "甲组", "rows": [1]}],
            after=[{"start": "甲组", "via": "拟归还 1 件", "end": "东库", "rows": [2, 3]}],
        )
        view = model.resolve(project)
        raw = deck.powerpoint(project)
        report = deck.inspect_pptx(raw, view)
        self.assertTrue(report["ok"], report["errors"])
        self.assertEqual([report[v] for v in ("pages", "tables", "connectors")], [1, 1, 2])
        items = fidelity.extract(raw)[0]["items"]
        table = next(i for i in items if i["kind"] == "table")
        self.assertEqual(len(table["cells"]), 20)
        cell = next(c for c in table["cells"] if c["id"].endswith("/r2c1"))
        self.assertEqual(cell["text"], "在外 2 件")
        self.assertEqual(view["trace"][cell["id"]]["direct"], ["entry2"])
        wire = next(i for i in items if i["id"].endswith("/after1link"))
        self.assertEqual(wire["ends"], ["part1-1/after1start", "part1-1/after1end"])
        self.assertEqual(view["trace"][wire["id"]]["direct"], ["entry2", "entry3"])
        self.assertIn("未批准不能转交", " ".join(i["text"] for i in items))
        # Connecting a table cell in the editor needs an independently addressable shape.
        deck.edit(project, {"op": "connect", "page": "part1-1", "start": "r1c0", "end": "r2c0"}, "编辑人")
        checked = deck.inspect_pptx(deck.powerpoint(project), model.resolve(project))
        self.assertTrue(checked["ok"], checked["errors"])
        self.assertEqual((checked["tables"], checked["connectors"]), (0, 3))

    def test_native_chart_is_literal_editable_and_repeatable(self):
        project = sample(
            layout="chart",
            chart={
                "title": "材料差额",
                "unit": "件",
                "points": [
                    {"label": "=2+3", "value": -6.5, "row": 1},
                    {"label": "借入", "value": 0, "row": 2},
                    {"label": "调入", "value": 8, "row": 4},
                ],
            },
        )
        raw = deck.powerpoint(project)
        self.assertEqual(raw, deck.powerpoint(project))
        view = model.resolve(project)
        self.assertEqual(view["trace"]["part1-1/chart"]["direct"], ["entry1", "entry2", "entry4"])
        self.assertEqual(deck.inspect_pptx(raw, view)["charts"], 1)
        slide = Presentation(BytesIO(raw)).slides[0]
        series = next(s.chart.series[0] for s in slide.shapes if s.has_chart)
        self.assertEqual(series.values, (-6.5, 0, 8))
        self.assertFalse(series.invert_if_negative)
        with ZipFile(BytesIO(raw)) as package:
            book = load_workbook(
                BytesIO(package.read(next(p for p in package.namelist() if p.endswith(".xlsx"))))
            )
        self.assertEqual((book.active["A2"].data_type, book.active["A2"].value), ("s", "=2+3"))
        self.assertEqual(book.active["B2"].value, -6.5)
        self.assertEqual(book.active["A1"].value, "项目")
        self.assertEqual(book.active["B1"].value, "件")
        self.assertIn("entry1、entry2、entry4", book.active["A6"].value)
        self.assertEqual(book.active["B2"].font.name, "Arial")
        with ZipFile(BytesIO(raw)) as package:
            tree = etree.fromstring(package.read("ppt/slides/slide1.xml"))
            sizes = tree.xpath("//*[local-name()='rPr']/@sz")
            self.assertTrue(sizes and all(int(v) % 50 == 0 for v in sizes))
        with self.assertRaises(ValueError):
            sample(chart={"points": [{"label": "越界", "row": 9, "value": 1}]})

    def test_dense_authoring_preserves_rows_and_moves_whole_statements(self):
        prose = "批准后才可移交。请以接收人的签收日期作为归还日。" * 65
        links = [
            {"start": f"库区 {n}", "via": "拟调拨 1 件", "end": "收货组", "rows": [20 + n]} for n in range(5)
        ]
        project = sample(24, layout="compare", before=links, after=links, summary=prose, limits=["逐件复核"])
        view = model.resolve(project)
        self.assertGreater(len(view["pages"]), 1)
        self.assertTrue(project["layoutReview"]["ok"], project["layoutReview"])
        self.assertIn("entry24", [i.get("entry") for i in view["pages"][0]["items"]])
        items = [i for pg in view["pages"] for i in pg["items"]]
        self.assertEqual("".join(i["value"] for i in items if i["id"] == "narrative"), prose)
        self.assertCountEqual(
            [i["entry"] for i in items if i.get("field") == "result"], project["records"].keys()
        )
        self.assertEqual(sum(i["kind"] == "line" for i in items), 10)
        self.assertTrue(deck.inspect_pptx(deck.powerpoint(project), view)["ok"])
        changed = model.resolve(project)
        changed["pages"][0]["items"][0]["overflow"] = True
        self.assertFalse(deck.inspect_pptx(deck.powerpoint(project), changed)["ok"])

    def test_illustrated_page_keeps_its_references_and_shares_unlinked_rows(self):
        project = sample(
            17,
            layout="chart",
            chart={
                "title": "借出",
                "unit": "件",
                "points": [{"label": "甲", "value": 1, "row": 1}, {"label": "乙", "value": 2, "row": 17}],
            },
        )
        first, rest = [
            [it["entry"] for it in page["items"] if it.get("field") == "result"]
            for page in project["pages"]
        ]
        self.assertTrue({"entry1", "entry17"}.issubset(first))
        self.assertLessEqual(abs(len(first) - len(rest)), 1)
        self.assertCountEqual(first + rest, project["records"].keys())
        self.assertTrue(deck.inspect_pptx(deck.powerpoint(project), model.resolve(project))["ok"])

    def test_mixed_script_width_and_narrow_compound_designations(self):
        box = {"kind": "text", "keepWords": True, "w": 67, "h": 110, "size": 13}
        mixed = {**box, "scriptSpacing": True}
        self.assertEqual(deck.wrap("BOX-13×3", mixed)[0], ["BOX-13", "×3"])
        lines, _, overflow = deck.wrap("补ABC/2000支持", mixed)
        self.assertIn("2000", lines[1])
        self.assertFalse(overflow)
        listing = {**mixed, "size": 17, "w": 213}
        self.assertEqual(deck.wrap("AAA、BBB、CCC、DDD", listing)[0], ["AAA、BBB、", "CCC、DDD"])
        sentence = "批次A11（柜一）"
        self.assertEqual(deck.wrap(sentence, {**box, "w": 95})[0][0], "批次A11（")
        self.assertEqual(deck.wrap(sentence, {**mixed, "w": 95})[0][0], "批次A11")
        for word in ["A/B-017×3", "BOX-13×3", "L-31+Y_17", "合并∩调查=115"]:
            lines, _, _ = deck.wrap(word, mixed)
            self.assertEqual("".join(lines), word)

    def test_narrow_caption_breaks_before_the_unit_if_both_lines_fit(self):
        box = dict(kind="box", keepWords=True, scriptSpacing=True, textPadding=12,
                   w=144, h=50, size=19)
        title = "每组物料总量（件）"
        lines, size, overflow = deck.wrap(title, box)
        self.assertEqual(lines, ["每组物料总量", "（件）"])
        self.assertFalse(overflow)
        self.assertGreaterEqual(size, 17)
        self.assertEqual(deck.wrap(title, dict(box, w=240))[0], [title])
        self.assertEqual("".join(deck.wrap(title, dict(box, w=89))[0]), title)

    def test_many_conditions_flow_to_measured_pages_with_sources(self):
        from kowiki.adaptive import writing

        limits = [f"第 {n} 项。" + "核实归还日期和收据。" * (2 + n % 10) for n in range(17)]
        writing._visual({"rows": [{}], "limits": limits})
        project = sample(2, layout="table", limits=limits)
        view = model.resolve(project)
        self.assertTrue(project["layoutReview"]["ok"], project["layoutReview"])
        continued = [pg for pg in view["pages"] if pg.get("layout") == "limits"]
        self.assertGreater(len(continued), 1)
        rows = [i for pg in continued for i in pg["items"] if i["id"].startswith("limit")]
        self.assertEqual([r["value"] for r in rows], limits)
        self.assertTrue(all(set(i["deps"]) == {"entry1", "entry2"} for i in rows))
        self.assertTrue(deck.inspect_pptx(deck.powerpoint(project), view)["ok"])

    def test_word_and_excel_use_edits_with_independent_complete_registers(self):
        project = sample(layout="table", limits=["等待签收"])
        deck.edit(
            project,
            {"op": "edit", "page": "part1-1", "item": "r1c1", "props": {"text": "已归还 1 件"}},
            "编辑人",
        )
        cols = ["编号", "数量", "说明", "关系"]
        rows = [[f"A{i}", 0 if i == 0 else None, "=2+3", "https://example.invalid/"] for i in range(130)]
        reg = {
            "id": "stock",
            "title": "借用/全部",
            "scope": "全部记录",
            "condition": "待签收",
            "columns": cols,
            "rows": rows,
            "digest": sources.fingerprint([cols, rows]),
            "record": "entry1",
        }
        project["registers"] = [reg, {**reg, "id": "other", "title": "借用?全部"}]
        xlsx = companion.export(project, "xlsx")
        wb = load_workbook(BytesIO(xlsx))
        self.assertEqual(wb.sheetnames[:2], ["借用 全部", "借用 全部 (2)"])
        self.assertEqual(wb["交付明细"]["H2"].value, "已归还 1 件")
        for sheet in wb.worksheets[:2]:
            self.assertEqual([list(r) for r in sheet.values][-130:], rows)
            self.assertFalse(any(c.data_type == "f" or c.hyperlink for row in sheet for c in row))
        self.assertIn("借用清单.xlsx 明细!B2", wb["清单来源"]["F2"].value)
        docx = companion.export(project, "docx")
        for ext, data in (("xlsx", xlsx), ("docx", docx)):
            self.assertEqual(data, companion.export(project, ext))
            sources.inspect_package(data, "." + ext)
        with ZipFile(BytesIO(docx)) as package:
            xml = etree.fromstring(package.read("word/document.xml"))
            self.assertTrue(xml.findall(".//{*}tbl"))
            story = "".join(xml.itertext())
            for text in ("已归还 1 件", "等待签收", "借用清单.xlsx 明细!B2"):
                self.assertIn(text, story)
        rows[0][1] = 9
        with self.assertRaisesRegex(ValueError, "清单"):
            companion.export(project, "xlsx")

    def test_current_ppt_cells_queries_and_editable_output(self):
        with tempfile.TemporaryDirectory() as d:
            folder = Path(d)
            learning.init(folder / "work", "intake", "本次借用")
            src = sources.Sources(folder / "work")
            pres = Presentation()
            slide = pres.slides.add_slide(pres.slide_layouts[6])
            slide.shapes.add_textbox(0, 0, Inches(6), Inches(1)).text = "仅核对东库"
            frame = slide.shapes.add_table(3, 2, 0, Inches(1), Inches(6), Inches(2))
            for r, values in enumerate([["编号", "件数"], ["R1", "5"], ["R2", "11"]]):
                for c, value in enumerate(values):
                    frame.table.cell(r, c).text = value
            path = folder / "本期资料.pptx"
            pres.save(str(path))
            meta = src.add(path, "in1@1", "input")
            inputs = Inputs(src)
            facts = inputs.run(
                [
                    {"id": "all", "purpose": "汇总", "sql": "SELECT SUM(CAST(B AS INTEGER)) AS n FROM T1"},
                    {"id": "doc", "purpose": "查原文", "ref": "in1@1", "search": "东库"},
                ]
            )
            self.assertTrue(all(not v.get("error") for v in facts.values()), facts)
            row = {
                "label": "件数",
                "result": "5 件",
                "why": "借用单",
                "state": "fact",
                "queries": ["all", "doc"],
                "decision": "",
                "evidence": [inputs.origin("T1", 2, "B")],
            }
            data = {
                "facts": facts,
                "decisionBook": {},
                "mappingReview": {"needs": {}},
                "turns/survey": {"match": {"T1": "A"}},
                "turns/outline": {"pages": [{"section": "借用范围", "entity": "R1", "type": "case"}]},
                "content": {
                    "title": "库存",
                    "subtitle": "东库",
                    "style": {"palette": {"accent": "#845522"}},
                    "pages": [{"title": "借用明细", "scope": "R1", "summary": "本次核对", "rows": [row]}],
                },
            }
            session = SimpleNamespace(
                source=src,
                path=folder,
                manifest={"files": [{**meta, "name": path.name}]},
                inputs=inputs,
                get=data.__getitem__,
            )
            project = model.empty("native-r9", "库存")
            view = pages.attach(Store(folder / "studio"), project, session)
            self.assertEqual(view["pages"][1]["style"]["accent"], "#845522")
            loc = f"slide:1/table:{frame.shape_id}/R2C2"
            direct = project["records"]["p1r1"]["evidence"]
            self.assertEqual([r["location"] for r in direct], [loc])
            self.assertEqual(direct[0]["sha"], meta["sha256"])
            self.assertIn(loc, view["facts"]["query1"]["evidence"][0]["sampleLocations"])
            self.assertIn("东库", view["facts"]["query2"]["evidence"][0]["quote"])
            self.assertTrue(deck.inspect_pptx(deck.powerpoint(project), view)["ok"])
