"""Take back a PPT edited in Office. Synthetic decks, edited through OOXML. No model or Office is started."""

from __future__ import annotations

import base64
import copy
import json
import os
import subprocess
import sys
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.util import Emu

from kowiki.agent import canvas, cli
from kowiki.agent.artifacts import figures, returned, scene
from kowiki.agent.runtime import Run
from kowiki.tests import wiki_fixture as demo
from kowiki.tests.test_wiki_revisions import inland_group
from kowiki.workspace import deck, model, service
from kowiki.workspace.store import Conflict


def fact(label, value, parents=(), **extra):
    return {"label": label, "value": value, "kind": "input", "parents": list(parents), "scope": "A站", "object": None,
            "verified": True, "pending": False, "logic": "核对", "unit": "根",
            "evidence": [{"ref": "in1@1", "name": "勘测.csv", "location": "T1!B2"}], **extra}


def draft():
    records = {
        "site": fact("站点", "A站"), "need": fact("需求", 6), "old": fact("现有", 4),
        "usable": fact("利旧", 4, ["old"]), "inc": fact("新增", 2, ["need", "usable"], formula="need-usable"),
        "need2": fact("B站需求", 9), "usable2": fact("B站利旧", 7),
        "inc2": fact("B站新增", 2, ["need2", "usable2"], formula="need2-usable2"),
    }
    pages = canvas.draw({"pages": [
        {"title": "电源线改造方案", "items": [
            {"kind": "text", "id": "note", "label": "工程量", "box": [60, 110, 1120, 60],
             "text": "利旧 {{usable}} 根，新增 {{inc}} 根", "refs": ["usable", "inc"]},
            {"kind": "text", "id": "reason", "label": "理由", "box": [60, 250, 560, 170], "refs": ["usable"],
             "text": "经现场核对，现有电源线的技术状况合格，客户书面许可全部利旧并确认无需另行留备。"
                     "施工前应再次核对端子型号，涉及断电的步骤须提前与客户约定时间窗口。"},
            {"kind": "box", "id": "a", "label": "电源柜", "box": [700, 280, 180, 80], "text": "电源柜", "refs": ["site"]},
            {"kind": "ellipse", "id": "b", "label": "设备", "box": [1000, 280, 180, 80], "text": "设备 {{need}}", "refs": ["need"]},
            {"kind": "line", "id": "ab", "label": "供电", "from": "a", "to": "b", "refs": ["need"]}]},
        {"title": "工程量明细", "items": [
            {"kind": "table", "id": "detail", "box": [60, 140, 1100, 240],
             "rows": [["站点", "需求", "利旧", "新增"], ["{{site}}", "{{need}} 根", "{{usable}} 根", "{{inc}} 根"],
                      ["B站", "{{need2}} 根", "{{usable2}} 根", "{{inc2}} 根"]], "refs": ["need", "usable", "inc"]}]},
        {"title": "数量对比", "items": [
            {"kind": "chart", "id": "bar", "label": "数量", "box": [60, 140, 1100, 400],
             "refs": ["need", "usable", "inc"], "unit": "根"},
            {"kind": "text", "id": "end", "label": "合计", "box": [60, 600, 1100, 50], "text": "合计新增 {{inc}} 根",
             "refs": ["inc"]}]},
    ]}, records, {})
    project = {"id": "demo", "name": "A站方案", "rev": 3, "kind": "generic", "records": records, "pages": pages,
               "deliveryPlan": {"formats": ["pptx"]}}
    view = canvas.resolve(project)
    return view, scene.powerpoint(project, view)


VIEW, ISSUED = draft()


def named(slide, token):
    return next(s for s in slide.shapes if s.name == "kw:" + token)


def write(shape, text):
    frame = shape.text_frame
    for extra in frame.paragraphs[1:]:
        extra._p.getparent().remove(extra._p)
    frame.paragraphs[0].runs[0].text = text


def edited(change, raw=ISSUED):
    work = Presentation(BytesIO(raw))
    change(work)
    work.core_properties.last_modified_by = "另一位编辑"
    result = BytesIO()
    work.save(result)
    return result.getvalue()


def cells(table, texts):
    for (r, c), text in texts.items():
        table.cell(r, c).text_frame.paragraphs[0].runs[0].text = text


def move_column(table, source, target):
    """Drag a whole column, with its figures, in front of another one."""
    for row in table._tbl.tr_lst:
        cell, before = row.tc_lst[source], row.tc_lst[target]
        before.addprevious(cell)


def add_row(table, texts, source=1):
    """Copy a row to the end the way Office does, without our cell marks."""
    rows = table._tbl.tr_lst
    row = copy.deepcopy(rows[source])
    rows[-1].addnext(row)
    for node in row.xpath(".//a:tc/a:extLst"):
        node.getparent().remove(node)
    for cell, text in zip(row.tc_lst, texts):
        if text is not None:
            cell.xpath(".//a:t")[0].text = text


def add_column(table, texts, source):
    for row, text in zip(table._tbl.tr_lst, texts):
        cell = copy.deepcopy(row.tc_lst[source])
        row.tc_lst[-1].addnext(cell)
        for node in cell.xpath("./a:extLst"):
            node.getparent().remove(node)
        if text is not None:
            cell.xpath(".//a:t")[0].text = text
    table._tbl.tblGrid.append(copy.deepcopy(table._tbl.tblGrid.gridCol_lst[-1]))


def copy_page(work, index):
    source = work.slides[index]
    page = work.slides.add_slide(source.slide_layout)
    for node in list(page.shapes._spTree)[2:]:
        page.shapes._spTree.remove(node)
    for node in list(source.shapes._spTree)[2:]:
        page.shapes._spTree.append(copy.deepcopy(node))
    return page


class ReturnedDeck(unittest.TestCase):
    def compare(self, change):
        result = returned.compare(ISSUED, VIEW, edited(change))
        issued = returned.read(ISSUED)
        total = sum(returned._size(s) for p in issued["pages"] for s in p["shapes"])
        kept = result["elements"]
        # Every issued element is accounted for, whatever happened to it.
        if not any(c.get("copy") or c["kind"] == "pageCopied" for c in result["changes"]):
            self.assertEqual(kept.get("same", 0) + kept.get("changed", 0) + kept.get("removed", 0), total, kept)
        return result

    def only(self, result, kind, **expected):
        rows = [c for c in result["changes"] if c["kind"] == kind]
        self.assertEqual(len(rows), 1, result["changes"])
        for k, v in expected.items():
            self.assertEqual(rows[0][k], v)
        return rows[0]

    def test_a_resaved_file_without_edits_reports_nothing(self):
        result = self.compare(lambda work: None)
        self.assertEqual((result["changes"], result["conflicts"]), ([], []))
        with self.assertRaisesRegex(ValueError, "没有改动"):
            returned.compare(ISSUED, VIEW, ISSUED)

    def test_wording_is_compared_without_our_own_line_breaks(self):
        def change(work):
            run = named(work.slides[0], "p1/reason").text_frame.paragraphs[0].runs[0]
            run.text = run.text.replace("现有", "在用")
        result = self.compare(change)
        self.assertGreater(len(named(Presentation(BytesIO(ISSUED)).slides[0], "p1/reason").text_frame.paragraphs), 1)
        row = self.only(result, "text", token="p1/reason", basePage=1)
        self.assertEqual(row["after"], row["before"].replace("现有", "在用"))
        self.assertEqual(result["conflicts"], [])

    def test_one_edited_figure_conflicts_with_the_untouched_detail(self):
        result = self.compare(lambda work: write(named(work.slides[0], "p1/note"), "利旧 4 根，新增 3 根"))
        self.assertEqual(result["changes"][0]["figures"], [{"fact": "inc", "before": "2", "value": "3"}])
        found, = result["conflicts"]
        self.assertEqual((found["kind"], found["fact"], found["record"]), ("inconsistent", "inc", "2"))
        self.assertEqual({(p["place"]["page"], p["value"]) for p in found["places"]}, {(1, "3"), (2, "2"), (3, "2")})

    def everywhere(self, usable, increment):
        def change(work):
            write(named(work.slides[0], "p1/note"), f"利旧 {usable} 根，新增 {increment} 根")
            table = named(work.slides[1], "p2/detail").table
            table.cell(1, 2).text_frame.paragraphs[0].runs[0].text = f"{usable} 根"
            table.cell(1, 3).text_frame.paragraphs[0].runs[0].text = f"{increment} 根"
            data = CategoryChartData()
            data.categories = ["需求", "利旧", "新增"]
            data.add_series("根", [6, usable, increment])
            named(work.slides[2], "p3/bar").chart.replace_data(data)
            write(named(work.slides[2], "p3/end"), f"合计新增 {increment} 根")
        return self.compare(change)

    def test_formula_is_recounted_from_the_figures_on_the_page(self):
        # 6 - 3 = 3 explains the new total. Only the changed input needs a reason.
        found, = self.everywhere(3, 3)["conflicts"]
        self.assertEqual((found["kind"], found["fact"]), ("record", "usable"))
        kinds = {(c["kind"], c["fact"]) for c in self.everywhere(3, 2)["conflicts"]}
        self.assertEqual(kinds, {("record", "usable"), ("formula", "inc")})
        self.assertEqual(self.everywhere(4, 2)["conflicts"], [])

    def test_ranges_multiples_and_lost_figures_are_never_read_as_the_old_value(self):
        trace, facts = VIEW["trace"]["p1/note"], VIEW["facts"]
        for text, expected in {
            "利旧 4 根，新增 2-3 根": ("4", "2-3"), "利旧4根，新增 2 万根": ("4", "2 万"),
            "利旧 4 根，新增 12 根": ("4", "12"), "新增 2 根，利旧 4 根": ("4", "2"),
            "利旧 4 根，无需新增": ("4", None), "利旧 4 根": ("4", ""), "利旧 ４ 根，新增 2 根": ("4", "2"),
        }.items():
            with self.subTest(text=text):
                found, _ = figures.read(trace, facts, text)
                self.assertEqual(tuple(r["value"] for r in found), expected)
        for value, ok in (("2", True), ("2.0", True), ("2-3", False), ("2 万", False), ("-2", False), ("2%", False)):
            self.assertEqual(figures.same("2", value, facts["inc"]), ok, value)

    def test_moves_deletions_and_additions_are_all_listed(self):
        def change(work):
            slide = work.slides[0]
            named(slide, "p1/a").left += Emu(500000)
            gone = named(slide, "p1/note")._element
            gone.getparent().remove(gone)
            box = slide.shapes.add_textbox(100000, 4000000, 5000000, 400000)
            box.text_frame.text = "另需新增 5 根备用线"
        result = self.compare(change)
        self.only(result, "move", token="p1/a")
        self.only(result, "removed", token="p1/note", before="利旧 4 根，新增 2 根", facts=["usable", "inc"])
        self.only(result, "added", after="另需新增 5 根备用线", newNumbers=["5"])
        self.assertEqual(result["counts"]["unmatched"], 2)
        found, = result["conflicts"]
        self.assertEqual((found["kind"], found["fact"]), ("unbacked", "inc"))

    def test_a_copied_page_keeps_its_evidence(self):
        def change(work):
            write(named(copy_page(work, 0), "p1/note"), "利旧 1 根，新增 9 根")
        result = self.compare(change)
        self.only(result, "pageCopied", page=4, basePage=1)
        self.only(result, "text", token="p1/note", page=4, copy=True)
        self.assertEqual({c["fact"] for c in result["conflicts"]}, {"usable", "inc"})

    def test_page_removed_reordered_added_and_hidden(self):
        def change(work):
            work.slides.add_slide(work.slide_layouts[5]).shapes.title.text = "现场照片"
            ids = work.slides._sldIdLst
            work.slides[1]._element.set("show", "0")
            last, first = ids[2], ids[0]
            ids.remove(last)
            ids.insert(0, last)
            work.part.drop_rel(first.rId)
            ids.remove(first)
        result = self.compare(change)
        self.only(result, "pageRemoved", basePage=1)
        self.only(result, "pageMoved", page=1, basePage=3)
        self.only(result, "pageHidden", basePage=2)
        self.only(result, "pageAdded", after="现场照片")

    def test_table_rows_and_columns(self):
        def insert(work):
            table = named(work.slides[1], "p2/detail").table._tbl
            row = copy.deepcopy(table.tr_lst[2])
            row.xpath(".//a:t")[0].text = "C站"
            table.tr_lst[1].addprevious(row)
        result = self.compare(insert)
        self.only(result, "rows", after="C站 | 9 根 | 7 根 | 2 根", before="")
        self.assertFalse([c for c in result["changes"] if c["kind"] == "text"])

        def remove(work):
            table = named(work.slides[1], "p2/detail").table._tbl
            table.remove(table.tr_lst[2])
            for row in table.tr_lst:
                row.remove(row.tc_lst[1])
            table.tblGrid.remove(table.tblGrid.gridCol_lst[1])
        result = self.compare(remove)
        self.only(result, "rows", before="B站 | 9 根 | 7 根 | 2 根", after="")
        self.assertIn("需求", self.only(result, "columns", after="")["before"])

    def test_cell_identity_survives_without_our_metadata(self):
        def change(work):
            table = named(work.slides[1], "p2/detail").table
            for node in table._tbl.xpath(".//a:tc/a:extLst"):
                node.getparent().remove(node)
            table.cell(1, 3).text_frame.paragraphs[0].runs[0].text = "5 根"
        result = self.compare(change)
        self.only(result, "text", token="p2/detailr1c3", before="2 根", after="5 根")
        self.assertEqual({c["fact"] for c in result["conflicts"]}, {"inc"})

    def test_lost_names_fall_back_to_wording_and_position(self):
        def change(work):
            for shape in work.slides[0].shapes:
                shape.name = f"文本框 {shape.shape_id}"
            write(work.slides[0].shapes[1], "利旧 4 根，新增 7 根")
        result = self.compare(change)
        self.only(result, "pageMatched", basePage=1)
        self.only(result, "text", token="p1/note", how="content")
        # A connector has neither wording nor a unique place. Both sides are listed.
        self.only(result, "added", shape="line")
        self.only(result, "removed", token="p1/ab")
        self.assertEqual(result["conflicts"][0]["fact"], "inc")

    def test_grouped_duplicated_and_relocated_shapes(self):
        def change(work):
            first, last = work.slides[0], work.slides[2]
            node = named(first, "p1/note")._element
            twin = copy.deepcopy(node)
            twin.xpath(".//a:off")[0].set("y", "5000000")
            node.addnext(twin)
            moved = named(first, "p1/reason")._element
            moved.getparent().remove(moved)
            last.shapes._spTree.append(moved)
            first.shapes.add_group_shape([named(first, "p1/a")])
        result = self.compare(change)
        self.only(result, "copied", token="p1/note", after="利旧 4 根，新增 2 根")
        self.only(result, "moved", token="p1/reason", page=3, basePage=1)
        self.assertEqual({c["kind"] for c in result["changes"]}, {"copied", "moved"})

    def test_visible_formatting_notes_and_unreadable_objects(self):
        from lxml import etree

        def change(work):
            run = named(work.slides[0], "p1/reason").text_frame.paragraphs[0].runs[0]
            run._r.rPr.set("strike", "sngStrike")
            work.slides[0].notes_slide.notes_text_frame.text += "\n汇报时强调许可"
            work.slides[2].shapes._spTree.append(etree.fromstring(
                '<mc:AlternateContent xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006">'
                '<mc:Choice Requires="x"/></mc:AlternateContent>'))
        result = self.compare(change)
        self.assertTrue(self.only(result, "style", token="p1/reason", after="删除线")["content"])
        self.only(result, "notes", after="汇报时强调许可", before="")
        self.only(result, "unknown", page=3)

    def test_figures_typed_in_the_workbench_keep_their_evidence(self):
        project = {"id": "demo", "name": "A站方案", "rev": 4, "kind": "generic", "records": VIEW["facts"],
                   "pages": [{k: v for k, v in p.items() if k != "number"} for p in copy.deepcopy(VIEW["pages"])],
                   "deliveryPlan": {"formats": ["pptx"]}}
        for page in project["pages"]:
            page["items"] = [{k: v for k, v in i.items() if k not in ("token", "value", "lines", "fit", "overflow", "status", "points")}
                             for i in page["items"]]
        self.assertEqual(figures.drafted(canvas.resolve(project), VIEW), [])
        item = scene.get_shape(project["pages"][0], "note")
        for text, prior in (("利旧 4 根，新增 8 根", item["text"]), ("利旧 4 根，新增 3 根", "利旧 4 根，新增 8 根")):
            item.update(text=text, origin={"type": "manual", "by": "甲", "prior": prior, "priorKeys": ["usable", "inc"]})
        view = canvas.resolve(project)
        found, = figures.drafted(view, VIEW)
        self.assertEqual((found["kind"], found["fact"]), ("inconsistent", "inc"))
        # Correcting it in Office removes the conflict. Leaving it there does not hide it.
        issued = scene.powerpoint(project, view)
        fixed = edited(lambda work: write(named(work.slides[0], "p1/note"), "利旧 4 根，新增 2 根"), issued)
        self.assertEqual(returned.compare(issued, view, fixed, drafted=VIEW)["conflicts"], [])
        other = edited(lambda work: write(named(work.slides[2], "p3/end"), "新增合计 2 根"), issued)
        self.assertEqual([c["fact"] for c in returned.compare(issued, view, other, drafted=VIEW)["conflicts"]], ["inc"])

    def chart(self, series, names=("需求", "利旧", "新增"), title=None):
        """Rewrite the chart data the way Office does, with its cached points."""
        def change(work):
            graph = named(work.slides[2], "p3/bar").chart
            data = CategoryChartData()
            data.categories = names
            for label, values in series:
                data.add_series(label, values)
            graph.replace_data(data)
            if title:
                graph.has_title = True
                graph.chart_title.text_frame.text = title
        return self.compare(change)

    def test_chart_titles_and_every_series_are_listed(self):
        result = self.chart([("根", [6, 4, 2])], title="预计新增 8 根")
        row = self.only(result, "chart", token="p3/bar", detail="标题改为“预计新增 8 根”")
        self.assertIn("预计新增 8 根", row["after"])
        found, = result["conflicts"]
        self.assertEqual((found["kind"], found["fact"], found["places"][0]["value"]), ("unbacked", "inc", "新增 8"))
        self.assertEqual(self.chart([("根", [6, 4, 2])], title="预计新增 2 根")["conflicts"], [])

        result = self.chart([("根", [6, 4, 2]), ("最终工程量", [6, 4, 9])])
        row = self.only(result, "chart", detail="新增系列“最终工程量”")
        self.assertIn("最终工程量", row["after"])
        self.assertIn("新增  9", row["after"])
        self.assertNotIn("9", row["before"])
        self.assertEqual([(c["kind"], c["fact"]) for c in result["conflicts"]], [("unbacked", "inc")])

        # The issued series stays the reference, wherever Office puts the new one.
        result = self.chart([("最终工程量", [6, 4, 2]), ("根", [6, 4, 7])])
        self.assertEqual([(c["fact"], c["kind"]) for c in result["conflicts"]], [("inc", "inconsistent")])

    def test_a_renamed_chart_category_cannot_vouch_for_its_figure(self):
        for name in ("新增数量 8", "拆除"):
            with self.subTest(name=name):
                result = self.chart([("根", [6, 4, 2])], names=("需求", "利旧", name))
                self.only(result, "chart", detail=f"类别“新增”改为“{name}”")
                found, = result["conflicts"]
                self.assertEqual((found["kind"], found["fact"]), ("unclear", "inc"))
                self.assertIn(name, found["text"])
        # Reordered categories keep their figures. A removed one is listed and makes no claim.
        result = self.chart([("根", [2, 6, 4])], names=("新增", "需求", "利旧"))
        self.only(result, "chart")
        self.assertEqual(result["conflicts"], [])
        result = self.chart([("根", [6, 4])], names=("需求", "利旧"))
        self.only(result, "chart", detail="删除类别“新增”")
        self.assertEqual(result["conflicts"], [])

    def test_an_empty_chart_point_keeps_its_place(self):
        result = self.chart([("根", [6, None, 2])])
        row = self.only(result, "chart", before="需求  6\n利旧  4\n新增  2", after="需求  6\n利旧  （空）\n新增  2")
        self.assertEqual(row["detail"], "“利旧”的数值被清空")
        # The remaining figures are not shifted. The emptied one is still named, without its value.
        self.assertEqual([(c["kind"], c["fact"]) for c in result["conflicts"]], [("unclear", "usable")])
        self.assertEqual([c["fact"] for c in self.chart([("根", [6, None, 9])])["conflicts"]], ["inc", "usable"])

    def test_text_typed_onto_a_chart_is_listed(self):
        def change(work):
            graph = named(work.slides[2], "p3/bar").chart
            graph.plots[0].series[0].points[2].data_label.text_frame.text = "9"
            graph.value_axis.axis_title.text_frame.text = "单位：万根"
        self.assertEqual(self.compare(lambda work: None)["changes"], [])
        result = self.compare(change)
        self.only(result, "chart", detail="“新增”的数据标签改为“9”；坐标轴标题改为“单位：万根”")
        self.assertEqual([(c["kind"], c["fact"]) for c in result["conflicts"]], [("inconsistent", "inc")])

    def test_a_rescaled_chart_no_longer_confirms_its_figures(self):
        def change(work):
            labels = named(work.slides[2], "p3/bar").chart.plots[0].data_labels
            labels.number_format, labels.number_format_is_linked = '0"万根"', False
        result = self.compare(change)
        self.only(result, "chart", detail="数值的显示单位或格式有变化")
        for text, changed in (("General", False), ("#,##0.00", False), ('_ * #,##0_ ;_ * "-"??_ ;_ @_ ', False), ('0"根"', False),
                              ("0%", True), ("0.0,", True), ('0"K"', True)):
            self.assertEqual(bool(returned._RESCALED.search(text)), changed, text)
        found, = result["conflicts"]
        self.assertEqual((found["kind"], [p["value"] for p in found["places"]]), ("unclear", ["6", "4", "2"]))
        self.assertEqual(found["text"], "图表的显示单位或格式改了，无法确认这些数字还对得上：需求 6、利旧 4、新增 2")
        # The bound series is named after its unit. Another name can mean another figure.
        for name in ("%", "去年"):
            found, = self.chart([(name, [6, 4, 2])])["conflicts"]
            self.assertEqual((found["kind"], len(found["places"])), ("unclear", 3))
            self.assertIn(f"图表系列“根”改名为“{name}”", found["text"])

    def test_a_figure_drawn_next_to_a_record_of_words(self):
        view = copy.deepcopy(VIEW)
        view["facts"]["need"]["value"] = "以签收单为准"

        def compare(value):
            def change(work):
                data = CategoryChartData()
                data.categories = ["需求", "利旧", "新增"]
                data.add_series("根", [value, 4, 2])
                named(work.slides[2], "p3/bar").chart.replace_data(data)
            return returned.compare(ISSUED, view, edited(change))["conflicts"]
        self.assertEqual(compare(6), [])
        found, = compare(7)
        self.assertEqual((found["kind"], found["fact"]), ("unclear", "need"))
        self.assertIn("在图表里从 6 改成了 7", found["text"])

    def test_a_copied_chart_is_compared_with_its_original(self):
        def change(work):
            data = CategoryChartData()
            data.categories = ["需求", "利旧", "新增"]
            data.add_series("根", [6, 4, 7])
            shape = named(work.slides[2], "p3/bar")
            twin = work.slides[2].shapes.add_chart(shape.chart.chart_type, 0, 0, shape.width, shape.height, data)
            twin.name = "kw:p3/bar"
        result = self.compare(change)
        self.only(result, "copied", token="p3/bar", shape="chart")
        self.only(result, "chart", token="p3/bar", copy=True)
        self.assertEqual([(c["kind"], c["fact"]) for c in result["conflicts"]], [("inconsistent", "inc")])

    def duplicate(self, change=None, token="p2/detail", index=1):
        def edit(work):
            slide = work.slides[index]
            node = named(slide, token)._element
            twin = copy.deepcopy(node)
            twin.xpath(".//a:off")[0].set("y", "4600000")
            node.addnext(twin)
            if change:
                change(next(s for s in slide.shapes if s._element is twin))
        return self.compare(edit)

    def test_a_copied_table_is_checked_cell_by_cell(self):
        result = self.duplicate()
        self.only(result, "copied", token="p2/detail", shape="table")
        self.assertEqual((len(result["changes"]), result["conflicts"]), (1, []))

        def cell(shape):
            shape.table.cell(1, 3).text_frame.paragraphs[0].runs[0].text = "5 根"
        result = self.duplicate(cell)
        self.only(result, "copied", token="p2/detail")
        self.only(result, "text", token="p2/detailr1c3", before="2 根", after="5 根", copy=True)
        found, = result["conflicts"]
        self.assertEqual((found["kind"], found["fact"]), ("inconsistent", "inc"))
        # The other station owns its own figure.
        def other(shape):
            shape.table.cell(2, 3).text_frame.paragraphs[0].runs[0].text = "5 根"
        self.assertEqual([c["fact"] for c in self.duplicate(other)["conflicts"]], ["inc2"])

    def detail(self, change):
        return self.compare(lambda work: change(named(work.slides[1], "p2/detail").table))

    def told(self, result):
        return {(c["kind"], c["fact"], p["place"]["label"], p["value"]) for c in result["conflicts"] for p in c["places"]
                if p["place"]["page"] == 2}

    def test_a_figure_follows_the_heading_above_it(self):
        def headings(table):
            cells(table, {(0, 2): "新增", (0, 3): "利旧"})

        # Only the headings are swapped. The numbers stay, so they now belong to the other record.
        result = self.detail(headings)
        self.assertEqual([(c["kind"], c["token"]) for c in result["changes"]], [("text", "p2/detailr0c2"), ("text", "p2/detailr0c3")])
        self.assertEqual(self.told(result), {
            ("inconsistent", "usable", "表格 · A站 · 利旧", "2"), ("inconsistent", "inc", "表格 · A站 · 新增", "4"),
            ("record", "usable2", "表格 · B站 · 利旧", "2")})
        # The copy of a table is judged the same way.
        copied = self.duplicate(lambda shape: headings(shape.table))
        self.assertEqual({c["fact"] for c in copied["conflicts"]}, {"usable", "inc", "usable2", "inc2"})
        # Heading and figures typed over together say the same as before.
        result = self.detail(lambda table: (headings(table), cells(table, {
            (1, 2): "2 根", (1, 3): "4 根", (2, 2): "2 根", (2, 3): "7 根"})))
        self.assertEqual((len(result["changes"]), result["conflicts"]), (6, []))

    def test_a_figure_follows_the_name_of_its_row(self):
        result = self.detail(lambda table: cells(table, {(1, 0): "B站", (2, 0): "A站"}))
        self.assertEqual({c["fact"] for c in result["conflicts"]}, {"need", "usable", "need2", "usable2"})
        self.assertIn(("inconsistent", "usable", "表格 · A站 · 利旧", "7"), self.told(result))

    def test_an_unknown_heading_needs_one_reason_for_all_its_figures(self):
        def without_head(table):
            table._tbl.remove(table._tbl.tr_lst[0])
        for change, told, count in (
            (lambda table: cells(table, {(0, 2): "拆除"}), "表头或行名“利旧”改成了“拆除”，无法确认这些数字还对得上：利旧 4、B站利旧 7", 1),
            (lambda table: cells(table, {(0, 2): ""}), "表头或行名“利旧”被清空", 1),
            (lambda table: cells(table, {(2, 0): "C站"}), "表头或行名“B站”改成了“C站”", 1),
            (without_head, "表头或行名“新增”被删除", 3),
        ):
            with self.subTest(told=told):
                found = self.detail(change)["conflicts"]
                self.assertEqual({c["kind"] for c in found}, {"unclear"})
                self.assertEqual(len(found), count)
                self.assertIn(told, "\n".join(c["text"] for c in found))
        # The name of the column that lists the stations says nothing about a figure.
        self.assertEqual(self.detail(lambda table: cells(table, {(0, 0): "局点"}))["conflicts"], [])

    def test_a_column_or_row_moved_with_its_figures_is_not_a_contradiction(self):
        def plain_column(table):
            for node in table._tbl.xpath(".//a:tc/a:extLst"):
                node.getparent().remove(node)
            move_column(table, 3, 1)

        def row(table):
            table._tbl.tr_lst[1].addprevious(table._tbl.tr_lst[2])
        for name, change, kind in (("column", lambda table: move_column(table, 3, 1), "columnOrder"),
                                   ("column without our marks", plain_column, "columnOrder"), ("row", row, "rowOrder")):
            with self.subTest(name=name):
                result = self.detail(change)
                self.only(result, kind, token="p2/detail")
                self.assertEqual((len(result["changes"]), result["conflicts"]), (1, []))
        # A figure changed after the move is still found under its own heading.
        result = self.detail(lambda table: (move_column(table, 3, 1), cells(table, {(1, 1): "5 根"})))
        self.only(result, "text", token="p2/detailr1c3", before="2 根", after="5 根")
        self.assertEqual([c["fact"] for c in result["conflicts"]], ["inc"])

    def test_the_name_of_a_figure_in_a_box_of_its_own(self):
        records = {"old": fact("利旧", 4), "inc": fact("新增", 2)}
        pages = canvas.draw({"pages": [{"title": "数量", "items": [
            {"kind": "text", "id": name, "label": "卡片", "box": [x, y, 200, 60], "text": text, "refs": [ref]}
            for name, x, y, text, ref in (("n1", 60, 110, "利旧", "old"), ("v1", 60, 180, "{{old}} 根", "old"),
                                          ("n2", 400, 110, "新增", "inc"), ("v2", 400, 180, "{{inc}} 根", "inc"))]}]}, records, {})
        project = {"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages}
        view = canvas.resolve(project)
        issued = scene.powerpoint(project, view)

        def compare(texts):
            def change(work):
                for token, text in texts.items():
                    write(named(work.slides[0], token), text)
            return returned.compare(issued, view, edited(change, issued))["conflicts"]
        found = compare({"p1/n1": "新增", "p1/n2": "利旧"})
        self.assertEqual({(c["kind"], c["fact"]) for c in found}, {("unclear", "old"), ("unclear", "inc")})
        self.assertEqual(compare({"p1/n1": "利旧：", "p1/v1": "4根"}), [])

    def test_numbering_and_merged_names_are_not_mistaken_for_figures(self):
        records = {"old": fact("利旧", 4), "inc": fact("新增", 2)}
        pages = canvas.draw({"pages": [{"title": "清单", "items": [
            {"kind": "table", "id": "list", "box": [60, 140, 1100, 240], "refs": ["old", "inc"],
             "rows": [["序号", "站点", "名称", "数量", "备注"], ["1", "A站", "利旧", "{{old}} 根", "原有"],
                      ["2", "A站", "新增", "{{inc}} 根", "采购"]]}]}]}, records, {})
        project = {"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages}
        view = canvas.resolve(project)
        issued = scene.powerpoint(project, view)

        def compare(change):
            return returned.compare(issued, view, edited(lambda work: change(named(work.slides[0], "p1/list").table), issued))["conflicts"]

        def moved(table):
            table._tbl.tr_lst[1].addprevious(table._tbl.tr_lst[2])
            cells(table, {(1, 0): "1", (2, 0): "2"})
        # The names of the rows still count behind a column of numbers.
        self.assertEqual({(c["kind"], c["fact"]) for c in compare(lambda t: cells(t, {(1, 2): "新增", (2, 2): "利旧"}))},
                         {("record", "old"), ("record", "inc")})
        for change in (moved, lambda t: cells(t, {(1, 4): "检测合格"}), lambda t: t.cell(1, 1).merge(t.cell(2, 1))):
            self.assertEqual(compare(change), [])

    def test_a_new_table_is_read_by_rows(self):
        def change(work):
            table = work.slides[0].shapes.add_table(2, 2, 100000, 4000000, 4000000, 800000).table
            for (r, c), text in {(0, 0): "站点", (0, 1): "新增", (1, 0): "C站", (1, 1): "6 根"}.items():
                table.cell(r, c).text = text
        result = self.compare(change)
        self.only(result, "added", shape="table")
        self.assertEqual(result["conflicts"], [])

        def fresh(rows):
            def change(work):
                table = work.slides[0].shapes.add_table(len(rows), len(rows[0]), 100000, 4000000, 4000000, 800000).table
                for r, row in enumerate(rows):
                    for c, text in enumerate(row):
                        table.cell(r, c).text = text
            return [(c["fact"], c["places"][-1]["place"]["label"]) for c in self.compare(change)["conflicts"]]
        for rows, expected in (
            ([["站点", "新增"], ["A站", "2 根"]], []), ([["站点", "新增"], ["A站", "9 根"]], [("inc", "表格 · A站 · 新增")]),
            ([["站点", "新增"], ["B站", "9 根"]], [("inc2", "表格 · B站 · 新增")]),
            ([["项目", "A站", "C站"], ["新增", "9 根", "6 根"]], [("inc", "表格 · 新增 · A站")]),
            ([["项目", "规格", "数量"], ["新增", "35mm²", "9 根"], ["利旧", "35mm²", "4 根"]], [("inc", "表格 · 新增 · 35mm² · 数量")]),
            ([["新增", "9 根"], ["利旧", "4 根"]], [("inc", "表格 · 新增")]), ([["阶段", "日期"], ["新增", "2026年5月"]], []),
        ):
            with self.subTest(rows=rows):
                self.assertEqual(fresh(rows), expected)
        # A remark next to the figure does not hide it, and a figure that cannot be read alone needs a reason.
        for text in ("9 根（已核）", "9根(已核)", "9（已核）", "9 根 已核", "已核 9 根", "已核：9 根", "暂定9根", "本站新增 9 根", "9 根（原 2 根）", "2 根（改为 9 根）",
                     "2 根 + 7 根", "2 根至 9 根", "2 根以上", "9 根/站", "9 箱（已核）", "2 000 根（已核）"):
            with self.subTest(text=text):
                self.assertEqual({key for key, _ in fresh([["站点", "新增"], ["A站", text]])}, {"inc"})
                self.assertEqual({key for key, _ in fresh([["新增"], [text]])}, {"inc"})
        for text in ("2 根（已核）", "已核 2 根", "2（已核）", "2 根（占 33%）", "2 根（2026 年 5 月已核）", "2 根（3 号柜）", "2 根（含备用 1 根）",
                     "2026年5月", "2026-05-01", "5月1日", "9号柜", "第 9 批", "DN200", "A-1024", "待核"):
            with self.subTest(text=text):
                self.assertEqual(fresh([["站点", "新增"], ["A站", text]]), [])
        for rows in ([["站点", "新增"], ["C站", "9 根（已核）"]], [["站点", "新增", "日期"], ["A站", "2 根（已核）", "2026年5月"]],
                     [["项目", "设备编号", "数量"], ["新增", "1024", "2 根（已核）"]], [["站点", "新增"], ["110kV城南站", "9 根"]],
                     [["站点", "新增（9 月）"], ["A站", "2 根（已核）"]]):
            with self.subTest(rows=rows):
                self.assertEqual(fresh(rows), [])

    def test_a_new_heading_may_say_more_than_the_name(self):
        def fresh(rows):
            def change(work):
                table = work.slides[0].shapes.add_table(len(rows), len(rows[0]), 100000, 4000000, 4000000, 800000).table
                for r, row in enumerate(rows):
                    for c, text in enumerate(row):
                        table.cell(r, c).text = text
            return [c["fact"] for c in self.compare(change)["conflicts"]]
        for head in ("新增（根）", "新增(根)", "新增/根", "新增数量", "新增量", "本期新增", "新增电源线", "新增合计", "新增（9 月）"):
            with self.subTest(head=head):
                self.assertEqual(fresh([["站点", head], ["A站", "9"]]), ["inc"])
                self.assertEqual(fresh([["站点", head], ["A站", "2"]]), [])
                self.assertEqual(fresh([["站点", head], ["C站", "9"]]), [])
        for rows, expected in (
            ([["站点", "新增"], ["A站（主）", "9 根"]], ["inc"]), ([["站点", "新增"], ["本站", "9 根"]], ["inc"]),
            ([["项目", "数量（根）"], ["新增", "9"]], ["inc"]), ([["项目", "数量"], ["A站新增", "9 根"]], ["inc"]),
            ([["项目", "数量"], ["新增（A站）", "9 根"]], ["inc"]), ([["项目", "数量"], ["B站新增（根）", "9"]], ["inc2"]),
            ([["项目", "A站", "C站"], ["新增（根）", "9", "6"]], ["inc"]), ([["新增（根）", "9"]], ["inc"]),
            ([["站点", "新增（箱）"], ["A站", "2"]], ["inc"]), ([["阶段", "新增"], ["二期", "9 根"]], ["inc"]),
            # Another site, a total or another measure repeats no record.
            ([["站点", "新增"], ["深圳", "9 根"]], []), ([["站点", "新增"], ["合计", "9 根"]], []), ([["项目", "数量"], ["C站新增", "9 根"]], []),
            ([["站点", "新增费用（万元）"], ["A站", "9"]], []), ([["站点", "新增占比"], ["A站", "33%"]], []),
            ([["项目", "单价", "数量"], ["新增", "500 元", "2 根"]], []), ([["阶段", "工期"], ["新增", "9 天"]], []),
        ):
            with self.subTest(rows=rows):
                self.assertEqual(fresh(rows), expected)

    def test_a_record_is_known_by_the_words_the_pages_print(self):
        records = {"reuse": fact("哪些电源线可以利旧", 4, unit=""), "inc": fact("新增", 2), "more": fact("待采购线缆总量", 6, unit="")}
        pages = canvas.draw({"pages": [{"title": "清单", "items": [
            {"kind": "text", "id": "note", "box": [60, 60, 800, 40], "text": "确认利旧 {{reuse}} 根，新增 {{inc}} 根"},
            {"kind": "table", "id": "list", "box": [60, 140, 1100, 240], "refs": ["reuse", "more"],
             "rows": [["站点", "利旧", "采购"], ["A站", "{{reuse}} 根", "{{more}} 根"]]}]}]}, records, {})
        view = canvas.resolve({"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages})
        known = figures.spoken(view, figures.bindings(view))
        self.assertEqual({k: f["spoken"] for k, f in known.items()}, {"reuse": ["利旧", "确认利旧"], "inc": ["新增"], "more": ["采购"]})
        for text, expected in (("本项目利旧 9 根", ["reuse"]), ("本项目利旧 4 根", []), ("采购 9 根", ["more"]), ("采购 6 根，利旧 4 根", []),
                               ("A站 9 根", []), ("其中 9 根", [])):
            with self.subTest(text=text):
                rows = [{**c, "place": {}} for c in figures.claims(known, text)]
                self.assertEqual([c["fact"] for c in figures.conflicts([], known, rows)], expected)

    def test_a_number_nobody_explains_needs_a_reason(self):
        known = figures.spoken(VIEW, figures.bindings(VIEW))

        def found(text):
            return [(c["kind"], c["fact"]) for c in figures.conflicts([], known, [{**c, "place": {}} for c in figures.claims(known, text)])]
        for text in ("A站 9 根新增", "A站九根新增", "共 9 根为新增", "新增（仅统计已复核站点，不含备件）9 根", "新增电源线经现场复核后确认数量为 9 根",
                     "新增电源线，经复核共 9 根", "新增电源线，由施工单位确认，共计 9 根", "新增电源线经现场复核后共计 9 根", "新增 2 根，复核后为 9 根", "新增 2 根（复核后为 9 根）", "新增 2 根（复核后为九根）"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [("unclear", "inc")])
        for text in ("新增九根", "新增十几根", "新增数十根", "新增两三根", "新增二十根"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [("unbacked", "inc")])
        for text in ("2 根新增，4 根利旧", "新增两根", "新增 2 根（复核后仍为 2 根）", "新增 2 根，每一根都已检测", "合计 6 根，新增 2 根", "新增 2 根，合计 6 根", "新增 2 根，共 6 根电源线合计", "新增 2 根，拆除 1 根",
                     "新增 2 根（含备用 1 根）", "新增第三批", "本期完成 9 根检测"):
            with self.subTest(text=text):
                self.assertEqual(found(text), [])
        for text, number in (("九根", "9根"), ("十根", "10根"), ("二十三根", "23根"), ("一百零二根", "102根"), ("一万二千根", "12000根"),
                             ("两三根", "2~3根"), ("九十余根", "90+根"), ("九箱", "九箱"), ("同一根", "同一根"), ("2 万根", "2 万根")):
            with self.subTest(text=text):
                self.assertEqual(figures.amounts.arabic(text, {"根"}), number)

    def test_a_remark_in_a_table_cell_does_not_hide_its_figure(self):
        def found(change):
            return [(c["kind"], c["fact"]) for c in self.detail(change)["conflicts"]]
        for text, kind in (("9 根（已核）", "inconsistent"), ("9 根（原 2 根）", "unclear"), ("2 根（原 9 根）", "unclear"), ("2 根 + 3 根", "unclear")):
            with self.subTest(text=text):
                self.assertEqual(found(lambda t: cells(t, {(1, 3): text})), [(kind, "inc")])
                self.assertEqual(found(lambda t: add_row(t, (None, None, None, text))), [(kind, "inc")])
        for text in ("2 根（已核）", "已核 2 根", "2 根（2026年5月）", "3 号柜 2 根"):
            with self.subTest(text=text):
                self.assertEqual(found(lambda t: cells(t, {(1, 3): text})), [])
                self.assertEqual(found(lambda t: add_row(t, (None, None, None, text))), [])
        # 质保 3 年 is a figure in a deck that counts in 年, although 2026年 never is.
        for text, units, expected in (("3 年", (), None), ("3 年", {"年"}, "3 年"), ("2026年", {"年"}, None), ("UPS9台", (), None),
                                      ("UPS9台", {"台"}, "9台"), ("2000.50 m", (), "2000.50 m"), ("2 x10^3", (), "2 x10^3")):
            with self.subTest(text=text, units=units):
                self.assertEqual(figures.amounts.spot(text, units), expected)

    def test_a_new_row_or_column_is_read_under_its_headings(self):
        def found(change):
            return [(c["kind"], c["fact"]) for c in self.detail(change)["conflicts"]]
        # The same station twice with two numbers. The other station keeps its own figures.
        self.assertEqual(found(lambda t: add_row(t, (None, None, None, "9 根"))), [("inconsistent", "inc")])
        self.assertEqual(found(lambda t: add_row(t, ("B站", "9 根", "7 根", "5 根"))), [("inconsistent", "inc2")])
        self.assertEqual(found(lambda t: add_row(t, (None, None, None, "9 根（备用）"))), [("inconsistent", "inc")])
        self.assertEqual(found(lambda t: add_column(t, ("新增", "9 根", "2 根"), 3)), [("inconsistent", "inc")])
        for change in (lambda t: add_row(t, ("C站", "9 根", "3 根", "6 根")), lambda t: add_row(t, ("合计", "15 根", "11 根", "4 根")),
                       lambda t: add_row(t, (None,) * 4), lambda t: add_column(t, ("备注", "2026年5月", "无"), 3),
                       lambda t: add_column(t, ("已有", "4 根", "7 根"), 3)):
            self.assertEqual(found(change), [])
        # A row or column without a name leaves its numbers without an owner. One reason covers them.
        for change, text in ((lambda t: add_row(t, ("", "9 根", "7 根", "5 根")), "第 4 行没有写全行名，无法确认这些数字属于哪项记录：9 根、7 根、5 根"),
                             (lambda t: add_column(t, ("", "9 根", "2 根"), 3), "第 5 列没有写全表头，无法确认这些数字属于哪项记录：9 根、2 根")):
            row, = self.detail(change)["conflicts"]
            self.assertEqual((row["kind"], row["fact"], row["label"]), ("unclear", None, ""))
            self.assertIn(text, row["text"])
        # A new row follows headings that were swapped in the same edit.
        both = self.detail(lambda t: (cells(t, {(0, 2): "新增", (0, 3): "利旧"}), add_row(t, (None, None, "2 根", "4 根"))))
        self.assertEqual({p["value"] for c in both["conflicts"] if c["fact"] == "inc" for p in c["places"]}, {"2", "4"})
        # The copy of a table is no exception.
        self.assertEqual([c["fact"] for c in self.duplicate(lambda shape: add_row(shape.table, (None, None, None, "9 根")))["conflicts"]], ["inc"])

    def test_a_new_row_between_rows_of_the_same_name(self):
        records = {"a": fact("一期新增", 2), "b": fact("二期新增", 5)}
        pages = canvas.draw({"pages": [{"title": "清单", "items": [
            {"kind": "table", "id": "list", "box": [60, 140, 1100, 240], "refs": ["a", "b"],
             "rows": [["名称", "数量"], ["新增", "{{a}} 根"], ["新增", "{{b}} 根"]]}]}]}, records, {})
        project = {"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages}
        view = canvas.resolve(project)
        issued = scene.powerpoint(project, view)
        raw = edited(lambda work: add_row(named(work.slides[0], "p1/list").table, (None, "5 根")), issued)
        row, = returned.compare(issued, view, raw)["conflicts"]
        self.assertEqual(row["text"], "新写的“新增 · 数量”和原有多处同名，无法确认这些数字属于哪项记录：5 根")

    def test_new_wording_is_compared_with_its_sign_and_scale(self):
        facts = VIEW["facts"]
        def claims(text):
            return [(c["fact"], c["value"]) for c in figures.conflicts([], facts, [{**c, "place": {}} for c in figures.claims(facts, text)])
                    for c in [{"fact": c["fact"], "value": c["places"][0]["value"]}]]
        for text in ("新增 2 根", "新增：2 根", "新增 ２ 根", "新增 2.0 根", "本次新增2根", "新增 0.0002 万根", "B站新增 2 根",
                     "1. 需求\n2. 利旧\n3. 新增", "新增\n2 根", "新增 2 根（2026 年）"):
            with self.subTest(text=text):
                self.assertEqual(claims(text), [])
        for text, value in {
            "新增 2 万根": "新增 2 万", "新增 -2 根": "新增 -2", "新增 −2 根": "新增 −2", "新增负 2 根": "新增负 2",
            "新增 –2 根": "新增 –2", "新增 2 千根": "新增 2 千", "新增 2-3 根": "新增 2-3", "新增 2 至 3 根": "新增 2 至 3",
            "新增 2 亿": "新增 2 亿", "新增\n9 根": "新增\n9", "共新增 1,002 根": "新增 1,002",
        }.items():
            with self.subTest(text=text):
                self.assertEqual(claims(text), [("inc", value)])
        # The nearest record name owns the figure.
        self.assertEqual(claims("B站新增 9 根"), [("inc2", "B站新增 9")])
        # A unit that already carries the scale is not a second multiplication.
        paid = {"cost": {**facts["inc"], "label": "投资", "unit": "万元"}}
        row, = figures.claims(paid, "投资 2 万元")
        self.assertEqual(figures.conflicts([], paid, [{**row, "place": {}}]), [])
        for text, count in (("投资 2 亿元", 1), ("投资 2 元", 1), ("投资 20000 元", 0), ("投资 2-3 元", 1), ("投资 2", 0)):
            row, = figures.claims(paid, text)
            self.assertEqual(len(figures.conflicts([], paid, [{**row, "place": {}}])), count, text)

    def test_a_figure_is_read_to_its_end(self):
        """Grouping, powers and operators belong to the figure. The 2 in front must not stand in for it."""
        def say(token, text):
            """The rules of `returned` and `drafted` without a file. The complete routes are tested below."""
            sightings, loose = [], []
            for key, trace in VIEW["trace"].items():
                place = {"page": trace["page"], "token": key, "label": trace["label"]}
                rows, claimed = figures.heard(VIEW["trace"], VIEW["facts"], key, text if key == token else trace["value"], place)
                sightings += rows
                loose += claimed
            return figures.conflicts(sightings, VIEW["facts"], loose)

        def note(text):
            return say("p1/note", "利旧 4 根，新增 " + text)

        def head(text):
            return say("p1/head", "本项目共新增 " + text)
        for text in ("2 000 根", "2\u00a0000 根", "2\u2009000 根", "2'000 根", "2 000 000 根", "2e3 根", "2E3根", "2 × 10³ 根", "2×10³根",
                     "2 x 10^3 根", "2*10^3 根", "2·10³ 根", "2 × 103 根", "2k 根", "10³ 根", "2² 根", "2 × 10⁻³ 根", "2e99999999 根", "2 × 十 根"):
            with self.subTest(text=text):
                self.assertEqual([(c["kind"], c["fact"]) for c in note(text)], [("inconsistent", "inc")])
                self.assertEqual([(c["kind"], c["fact"]) for c in head(text)], [("unbacked", "inc")])
        # What cannot be read as one amount is never taken for the number at its start.
        for text in ("2 0000 根", "2 00 根", "2/3 根", "½ 根", "2 1/2 根", "2 根 × 3 处", "2+1 根", "≥2 根", "不足 2 根", "2 箱", "2w 根",
                     "2 千米", "2 余根"):
            with self.subTest(text=text):
                self.assertEqual([(c["kind"], c["fact"]) for c in note(text)], [("unclear", "inc")])
                self.assertEqual([(c["kind"], c["fact"]) for c in head(text)], [("unbacked", "inc")])
        for text in ("2 根", "2", "0.2 × 10 根", "2 × 10⁰ 根", "0.2e1 根", "2 根，占 33%", "2 根（占 33 %）", "2 根，预留 3 000 元", "2 根 35mm² 电缆",
                     "2 根 2026 年完成"):
            with self.subTest(text=text):
                self.assertEqual((note(text), head(text)), ([], []))
        for text in ("利旧 4，新增 2", "利旧 4 新增 2", "新增 2\n3. 利旧 4", "新增 2 根、利旧 4 根"):
            with self.subTest(text=text):
                self.assertEqual(say("p1/note", text), [])
        # The unit behind the first figure does not end a sum, a range or a correction.
        for text in ("2 根 + 3 根", "2 根+3根", "2 根至 9 根", "2 根到 9 根", "2 根~9 根", "2 根-9 根", "2 根—9 根", "2 根至9", "2 根或 3 根", "2 根和 3 根",
                     "2 根、3 根", "2 根加 3 根", "2 根减 1 根", "2 根，另加 3 根", "2 根（另加 3 根）", "2 根（改为 9 根）", "2 根，改为 9 根", "2 根→9 根",
                     "2 根，实际 9 根", "2 根以上", "2 根/站", "2 根每站", "2 根/3 根", "2 根乘 3", "2 根 3 根", "2 根 +\n3 根"):
            with self.subTest(text=text):
                self.assertEqual([(c["kind"], c["fact"]) for c in note(text)], [("unclear", "inc")])
                self.assertEqual([(c["kind"], c["fact"]) for c in head(text)], [("unbacked", "inc")])
        self.assertEqual([c["fact"] for c in (*note("9 根（原 2 根）"), *head("9 根（原 2 根）"))], ["inc", "inc"])
        # Two statements stay two statements.
        for text in ("2 根，占 33%", "2 根（占 33%）", "2 根，33%", "2 根，共 3 站", "2 根，需求 6 根", "2 根，合计 6 根", "2 根，原有 4 根", "2 根，其中 1 根备用",
                     "2 根（含备用 1 根）", "2 根至 5 月完成", "2 根，2026 年 5 月完成", "2 根，3 天完成", "2 根（3 号柜）", "2 根（见第 3 页）",
                     "2 根和 3 个接头", "2 根。3 根另议", "2 根\n3 根另议"):
            with self.subTest(text=text):
                self.assertEqual((note(text), head(text)), ([], []))
        for text in ("4 根利旧，2 根新增", "利旧 4 根 + 新增 2 根", "新增 2 根、利旧 4 根", "新增 2 根和利旧 4 根"):
            with self.subTest(text=text):
                self.assertEqual(say("p1/note", text), [])
        many = {"n": fact("数量", 2000)}
        for text, ok in (("2 000", True), ("2,000", True), ("2 × 10³", True), ("2e3", True), ("0.2 万", True), ("2 千", True), ("2", False), ("2 00", False)):
            self.assertEqual(figures.same("2000", text, many["n"]), ok, text)

    def test_a_share_is_never_a_count_however_it_is_spaced(self):
        facts = {**VIEW["facts"], "rate": fact("占比", 33, unit="%"), "ratio": fact("折扣", 0.33, unit=""),
                 "typed": fact("费率", "33%", unit="")}

        def agree(text):
            rows = [{**c, "place": {}} for c in figures.claims(facts, text)]
            self.assertEqual(len(rows), 1, text)
            return not figures.conflicts([], facts, rows)
        shares = ("2%", "2 %", "2  %", "2％", "2 ％", "2\u00a0%", "2\u202f%", "2‰", "2 ‰", "2 个百分点", "2 成", "2倍", "2 倍",
                  "200%", "200 %")
        for text in (*("新增 " + s for s in shares), "新增百分之 2", "新增百分之2"):
            with self.subTest(text=text):
                self.assertFalse(agree(text))
        for text in ("新增 2 根，占 33 %", "新增 2 根（33%）", "新增 2 根成套设备",
                     *(f"{name} {value}" for name in ("占比", "折扣", "费率") for value in ("33%", "33 %", "33 ％"))):
            with self.subTest(text=text):
                self.assertTrue(agree(text))
        for text in ("占比 34 %", "折扣 34 %", "费率 34 %", "占比 33 % ~ 40 %"):
            with self.subTest(text=text):
                self.assertFalse(agree(text))
        # The same rule in wording that is bound to its record, in cells and around a printed sign.
        for text in ("利旧 4 根，新增 2%", "利旧 4 根，新增 2 %", "利旧 4 根，新增 2 ‰"):
            found, = self.compare(lambda work, text=text: write(named(work.slides[0], "p1/note"), text))["conflicts"]
            self.assertEqual((found["kind"], found["fact"]), ("inconsistent", "inc"))
        for text in ("2%", "2 %"):
            self.assertEqual([c["fact"] for c in self.detail(lambda table, text=text: cells(table, {(1, 3): text}))["conflicts"]], ["inc"])
        records = {k: facts[k] for k in ("rate", "typed")}
        pages = canvas.draw({"pages": [{"title": "占比", "items": [
            {"kind": "text", "id": key, "label": "占比", "box": [60, y, 1120, 60], "text": text, "refs": [key]}
            for key, y, text in (("rate", 110, "占比 {{rate}}%"), ("typed", 210, "费率 {{typed}}"))]}]}, records, {})
        view = canvas.resolve({"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages})
        for key, text, ok in (("rate", "占比 33%", True), ("rate", "占比 33 %", True), ("rate", "占比 34 %", False), ("rate", "占比 33 根", False),
                              ("typed", "费率 33 %", True), ("typed", "费率 33 根", False), ("typed", "费率 34 %", False)):
            with self.subTest(text=text):
                (row,), _ = figures.read(view["trace"]["p1/" + key], view["facts"], text)
                self.assertEqual(bool(row["value"]) and figures.same(str(facts[key]["value"]), row["value"], facts[key]), ok)

    def test_edited_wording_is_checked_beyond_its_own_records(self):
        def note(text, token="p1/note"):
            return self.compare(lambda work: write(named(work.slides[0], token), text))["conflicts"]
        # Bound figures are judged once. Added claims are judged on their own.
        self.assertEqual([c["kind"] for c in note("利旧 4 根，新增 9 根")], ["inconsistent"])
        found, = note("利旧 4 根，新增 2 根，需求 9 根")
        self.assertEqual((found["kind"], found["fact"]), ("unbacked", "need"))
        # A kept number under another record's name is a new claim.
        found, = note("需求 4 根，新增 2 根")
        self.assertEqual((found["kind"], found["fact"]), ("unbacked", "need"))
        self.assertEqual([c["fact"] for c in note("本项目共新增 9 根", "p1/head")], ["inc"])
        self.assertEqual(note("本项目共新增 2 根", "p1/head"), [])

    def test_scale_next_to_a_bound_figure_is_part_of_it(self):
        records = {"cost": fact("投资", 2, unit="万元"), "low": fact("下限", -2)}
        pages = canvas.draw({"pages": [{"title": "投资", "items": [
            {"kind": "text", "id": "cost", "label": "投资", "box": [60, 110, 1120, 60], "text": "投资 {{cost}} 万元", "refs": ["cost"]},
            {"kind": "text", "id": "low", "label": "下限", "box": [60, 210, 1120, 60], "text": "下限 {{low}} 根", "refs": ["low"]},
        ]}]}, records, {})
        view = canvas.resolve({"id": "demo", "name": "x", "rev": 1, "kind": "generic", "records": records, "pages": pages})
        for token, text, expected in (
            ("p1/cost", "投资 2 万元", "2"), ("p1/cost", "投资 3 万元", "3"), ("p1/cost", "合计：投资 2 万元（含税）", "2"),
            ("p1/cost", "投资 2 亿元", None), ("p1/cost", "投资 2 元", None),
            ("p1/low", "下限 -2 根", "-2"), ("p1/low", "下限 2 根", "2"), ("p1/low", "下限 -2 万根", "-2 万"),
        ):
            with self.subTest(text=text):
                (row,), _ = figures.read(view["trace"][token], view["facts"], text)
                self.assertEqual(row["value"], expected)

    def test_untrusted_files_are_refused(self):
        for raw in (b"", b"not a deck", ISSUED[:2000]):
            with self.assertRaises(ValueError):
                returned.compare(ISSUED, VIEW, raw)
        self.assertEqual(returned.stamp(ISSUED), {"project": "demo", "rev": 3})
        self.assertIsNone(returned.stamp(edited(lambda work: setattr(work.core_properties, "keywords", ""))))


class ReturnToProject(unittest.TestCase):
    """The complete route on one formal project. Only the model transport is scripted."""

    @classmethod
    def setUpClass(cls):
        cls.x = x = demo.Workshop()
        cls.addClassCleanup(x.doCleanups)
        x.setUp()
        x.wiki()
        x.build()
        x.release()

    def setUp(self):
        self.ready("A站方案 " + self.id().rpartition(".")[2][:40])

    def ready(self, name):
        self.open(name)
        candidate = self.modify("chat", model=True, text="按本次补证修改工作稿", authorizedFacts=True,
                                supplements=[{"name": "补证.txt", "data": demo.encoded(demo.PROOF)}])
        self.modify("accept", turn=candidate["messages"][-1]["id"], replace=True)

    def open(self, name):
        self.pid = self.x.project(name=name)
        self.actor = self.x.store.session_actor(self.x.user_session)

    def modify(self, kind, **body):
        rev = self.x.store.get(self.pid)["rev"]
        return service.modify(self.x.store, self.pid, {"kind": kind, "rev": rev, **body}, self.actor)

    def download(self, what="pptx"):
        return service.download(self.x.store, self.x.store.get(self.pid), self.actor, {"what": what})[1]

    def send(self, change, **body):
        raw = edited(change, self.download())
        return raw, self.modify("officeReturn", name="客户改稿.pptx", base64=base64.b64encode(raw).decode(), **body)

    def rewrite(self, text, token="p1/note"):
        return lambda work: write(named(work.slides[0], token), text)

    def test_returned_file_is_reviewed_then_becomes_the_deliverable(self):
        before = self.x.store.get(self.pid)
        raw, view = self.send(self.rewrite("已核对技术合格证明与客户书面许可", "p1/reason"))
        state = view["projectDelivery"]["returned"]
        self.assertEqual((state["disabled"], state["stamped"], state["conflicts"]), ("", True, []))
        self.assertEqual([(c["kind"], c["token"]) for c in state["changes"]], [("text", "p1/reason")])
        after = self.x.store.get(self.pid)
        for key in ("pages", "records", "agentRun", "selection", "docs"):
            self.assertEqual(after[key], before[key])
        with self.assertRaisesRegex(ValueError, "确认"):
            self.modify("finalize", returned=state["id"])
        done = self.modify("finalize", checked=True, returned=state["id"])["projectDelivery"]
        self.assertEqual(done["final"]["office"], "客户改稿.pptx")
        self.assertTrue(done["returned"]["done"])
        self.assertEqual(self.download("finalPptx"), raw)
        with self.assertRaisesRegex(ValueError, "已定稿"):
            self.modify("finalize", checked=True, returned=state["id"])
        # The draft itself can still be confirmed instead, and that replaces the choice.
        self.assertEqual(done["disabled"], "")
        plain = self.modify("finalize", checked=True)["projectDelivery"]
        self.assertIsNone(plain["final"]["office"])
        self.assertEqual([state["waiting"], done["returned"]["waiting"], plain["returned"]["waiting"]], [True, False, False])
        self.assertNotEqual(self.download("finalPptx"), raw)

    def test_contradicting_figure_needs_a_correction_or_a_reason(self):
        raw, view = self.send(self.rewrite("利旧 4 根，新增 3 根"))
        state = view["projectDelivery"]["returned"]
        found, = state["conflicts"]
        self.assertEqual((found["label"], found["kind"]), ("新增", "inconsistent"))
        for answers in ({}, {"figures": []}, {"figures": [{"id": found["id"], "why": " "}]},
                        {"figures": [{"id": "other", "why": "已核对"}]}):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                self.modify("finalize", checked=True, returned=state["id"], **answers)
        self.assertIsNone(service.state(self.x.store, self.x.store.get(self.pid), self.actor)["projectDelivery"]["final"])
        done = self.modify("finalize", checked=True, returned=state["id"],
                           figures=[{"id": found["id"], "why": "客户要求多备 1 根，明细按合同另行更新"}])
        self.assertEqual(done["projectDelivery"]["final"]["figures"][0]["why"], "客户要求多备 1 根，明细按合同另行更新")
        self.assertEqual(self.download("finalPptx"), raw)
        # Returning the corrected file offers the earlier reason only while the same conflict remains.
        _, view = self.send(self.rewrite("利旧 4 根，新增 3 根，另核"))
        self.assertEqual(view["projectDelivery"]["returned"]["conflicts"][0]["previous"], "客户要求多备 1 根，明细按合同另行更新")
        _, view = self.send(self.rewrite("利旧 4 根，新增 2 根，已核"))
        self.assertEqual(view["projectDelivery"]["returned"]["conflicts"], [])

    def settle(self, change, correct, labels=("新增",)):
        """No reason, no delivery. A reason or a corrected file is delivered byte for byte."""
        before = self.x.store.get(self.pid)["pages"]
        raw, view = self.send(change)
        state = view["projectDelivery"]["returned"]
        self.assertEqual(sorted(c["label"] for c in state["conflicts"]), sorted(labels))
        reasons = [{"id": c["id"], "why": "客户要求，合同另行更新"} for c in state["conflicts"]]
        for figures_ in (None, [], [*reasons[1:], {**reasons[0], "why": " "}], *([reasons[1:]] if reasons[1:] else [])):
            with self.subTest(figures=figures_), self.assertRaises(ValueError):
                self.modify("finalize", checked=True, returned=state["id"], **({} if figures_ is None else {"figures": figures_}))
        self.assertIsNone(service.state(self.x.store, self.x.store.get(self.pid), self.actor)["projectDelivery"]["final"])
        done = self.modify("finalize", checked=True, returned=state["id"], figures=reasons)["projectDelivery"]["final"]
        self.assertEqual([row["why"] for row in done["figures"]], [row["why"] for row in reasons])
        self.assertEqual(self.download("finalPptx"), raw)
        raw, view = self.send(correct)
        state = view["projectDelivery"]["returned"]
        self.assertEqual(state["conflicts"], [])
        self.modify("finalize", checked=True, returned=state["id"])
        self.assertEqual(self.download("finalPptx"), raw)
        self.assertEqual(self.x.store.get(self.pid)["pages"], before)

    def test_figure_added_to_an_issued_title_needs_a_correction_or_a_reason(self):
        self.settle(self.rewrite("本项目共新增 9 根", "p1/head"), self.rewrite("本项目共新增 2 根", "p1/head"))

    def test_scale_and_sign_in_a_new_text_box_are_not_dropped(self):
        def box(text):
            def change(work):
                work.slides[0].shapes.add_textbox(100000, 5000000, 5000000, 400000).text_frame.text = text
            return change
        for text in ("新增 2 万根", "新增 -2 根"):
            with self.subTest(text=text):
                self.ready("新文字框 " + text)
                self.settle(box(text), box("新增 2 根"))

    def test_swapped_table_headings_need_a_correction_or_a_reason(self):
        def table(change):
            return lambda work: change(named(work.slides[3], "p4/detail").table)
        # The summary says 利旧 4 根，新增 2 根. The numbers stay where they are.
        self.settle(table(lambda t: cells(t, {(0, 1): "新增", (0, 2): "利旧"})), table(lambda t: move_column(t, 2, 1)),
                    ("哪些电源线可以利旧", "新增"))

    def test_a_share_needs_a_correction_or_a_reason_however_it_is_spaced(self):
        ids = []
        for text in ("新增 2%", "新增 2 %"):
            with self.subTest(text=text):
                _, view = self.send(self.rewrite("本项目共" + text, "p1/head"))
                state = view["projectDelivery"]["returned"]
                ids.append([(c["kind"], c["label"]) for c in state["conflicts"]])
                with self.assertRaisesRegex(ValueError, "对不上"):
                    self.modify("finalize", checked=True, returned=state["id"])
                self.modify("officeReturn", drop=state["id"])
        self.assertEqual(ids, [[("unbacked", "新增")]] * 2)
        self.settle(self.rewrite("本项目共新增 2 %", "p1/head"), self.rewrite("本项目共新增 2 根", "p1/head"))

    def test_a_copied_row_with_another_number_needs_a_correction_or_a_reason(self):
        def table(texts):
            return lambda work: add_row(named(work.slides[3], "p4/detail").table, texts)
        self.settle(table((None, None, "9 根")), table(("C站", None, "9 根")))

    def test_grouped_and_scientific_figures_need_a_correction_or_a_reason(self):
        for text in ("2 000 根", "2e3 根"):
            with self.subTest(text=text):
                _, view = self.send(self.rewrite("利旧 4 根，新增 " + text))
                state = view["projectDelivery"]["returned"]
                with self.assertRaisesRegex(ValueError, "对不上"):
                    self.modify("finalize", checked=True, returned=state["id"])
                self.modify("officeReturn", drop=state["id"])
        self.settle(self.rewrite("利旧 4 根，新增 2 × 10³ 根"), self.rewrite("利旧 4 根，新增 2 根，占 33%"))

    def test_a_remark_in_a_new_table_does_not_hide_its_figure(self):
        def table(text):
            def change(work):
                grid = work.slides[0].shapes.add_table(2, 2, 100000, 5000000, 4000000, 600000).table
                for (r, c), value in {(0, 0): "站点", (0, 1): "新增", (1, 0): "A站", (1, 1): text}.items():
                    grid.cell(r, c).text = value
            return change
        self.settle(table("9 根（已核）"), table("2 根（已核）"))

    def test_the_agreed_samples_cannot_be_delivered_unread(self):
        """Seven files agreed in the review of the pull request. The record says A站新增 2 根. One place differs in each."""
        def summary(text):
            return self.rewrite("利旧 4 根，新增 " + text)

        def issued(text):
            return lambda work: cells(named(work.slides[3], "p4/detail").table, {(1, 2): text})

        def table(text):
            def change(work):
                grid = work.slides[0].shapes.add_table(2, 2, 100000, 5000000, 4000000, 600000).table
                for (r, c), value in {(0, 0): "站点", (0, 1): "新增", (1, 0): "A站", (1, 1): text}.items():
                    grid.cell(r, c).text = value
            return change

        def box(text):
            def change(work):
                work.slides[0].shapes.add_textbox(100000, 5000000, 5000000, 400000).text_frame.text = text
            return change
        twice = "2 根（复核后为 9 根）"
        for name, change, correct, page in (
            ("摘要", summary(twice), summary("2 根（已核）"), 1), ("原明细", issued(twice), issued("2 根（已核）"), 4),
            ("新表", table(twice), table("2 根（已核）"), 1), ("数在名前", box("A站 9 根新增"), box("A站 2 根新增"), 1),
            ("隔着说明", box("A站 新增（仅统计已复核站点）9 根"), box("A站 新增（仅统计已复核站点）2 根"), 1),
            ("汉字", box("A站 新增九根"), box("A站 新增两根"), 1), ("新表汉字", table("九根"), table("两根"), 1),
        ):
            with self.subTest(sample=name):
                self.ready("验收样本 " + name)
                _, view = self.send(change)
                state = view["projectDelivery"]["returned"]
                found, = state["conflicts"]
                self.assertIn(page, [p["place"]["page"] for p in found["places"]])
                with self.assertRaisesRegex(ValueError, "对不上"):
                    self.modify("finalize", checked=True, returned=state["id"])
                self.settle(change, correct)
        for name, change in (("摘要", summary("2 根，占 33%")), ("原明细", issued("2 根，占 33%")), ("新表", table("2 根，占 33%")),
                             ("文字框", box("A站 新增 2 根，占 33%")), ("已核", box("A站 新增 2 根（已核）"))):
            with self.subTest(control=name):
                self.assertEqual(self.send(change)[1]["projectDelivery"]["returned"]["conflicts"], [])

    def test_the_word_on_the_page_counts_when_the_record_has_another_name(self):
        # The record is called 哪些电源线可以利旧. The pages only say 利旧.
        self.settle(self.rewrite("本项目共利旧 9 根", "p1/head"), self.rewrite("本项目共利旧 4 根", "p1/head"), ("哪些电源线可以利旧",))

    def test_a_sum_or_range_with_repeated_units_needs_a_correction_or_a_reason(self):
        for text in ("2 根至 9 根", "2 根 + 3 根"):
            with self.subTest(text=text):
                _, view = self.send(self.rewrite("本项目共新增 " + text, "p1/head"))
                state = view["projectDelivery"]["returned"]
                self.assertEqual([c["label"] for c in state["conflicts"]], ["新增"])
                self.modify("officeReturn", drop=state["id"])
        self.settle(self.rewrite("利旧 4 根，新增 2 根 + 3 根"), self.rewrite("利旧 4 根，新增 2 根，占 33%"))

    def test_workbench_shares_and_headings_follow_the_same_rules(self):
        def edit(page, **texts):
            key = self.x.store.get(self.pid)["pages"][page]["id"]
            for item, text in texts.items():
                self.modify("deck", op="edit", page=key, item=item, props={"text": text})
            return self.modify("agentCheck")["projectDelivery"]["conflicts"]
        issued = self.x.store.get(self.pid)["rev"]
        for page, texts, labels in ((0, {"head": "本项目共新增 2%"}, ["新增"]), (0, {"head": "本项目共新增 2 %"}, ["新增"]),
                                    (0, {"note": "利旧 4 根，新增 2 000 根"}, ["新增"]), (0, {"note": "利旧 4 根，新增 2 × 10³ 根"}, ["新增"]),
                                    (0, {"note": "利旧 4 根，新增 2 根 + 3 根"}, ["新增"]), (0, {"note": "利旧 4 根，新增 2 根至 9 根"}, ["新增"]),
                                    (0, {"head": "本项目共新增 2 根至 9 根"}, ["新增"]), (3, {"detailr1c2": "9 根（已核）"}, ["新增"]),
                                    (0, {"head": "本项目共利旧 9 根"}, ["哪些电源线可以利旧"]),
                                    (0, {"note": "利旧 4 根，新增 2 根（复核后为 9 根）"}, ["新增"]), (0, {"head": "A站 9 根新增"}, ["新增"]),
                                    (0, {"head": "A站 新增（仅统计已复核站点）9 根"}, ["新增"]), (0, {"head": "A站 新增九根"}, ["新增"]),
                                    (3, {"detailr1c2": "2 根（复核后为 9 根）"}, ["新增"]), (3, {"detailr1c2": "九根"}, ["新增"]),
                                    (3, {"detailr0c1": "新增", "detailr0c2": "利旧"}, ["哪些电源线可以利旧", "新增"])):
            with self.subTest(texts=texts):
                found = edit(page, **texts)
                self.assertEqual(sorted(c["label"] for c in found), labels)
                with self.assertRaisesRegex(ValueError, "对不上"):
                    self.modify("finalize", checked=True)
                # Downloading the draft and returning it does not launder the edit either.
                _, view = self.send(self.rewrite("已核对技术合格证明与客户书面许可", "p1/reason"))
                self.assertEqual(sorted(c["label"] for c in view["projectDelivery"]["returned"]["conflicts"]), labels)
                self.modify("officeReturn", drop=view["projectDelivery"]["returned"]["id"])
                self.modify("restore", revision=issued)
        self.assertEqual(edit(3, detailr0c0="局点"), [])
        self.assertEqual(edit(0, note="利旧 4 根，新增 2 根，占 33%"), [])

    def test_title_typed_in_the_workbench_is_checked_like_the_returned_file(self):
        page = self.x.store.get(self.pid)["pages"][0]["id"]
        self.modify("deck", op="edit", page=page, item="head", props={"text": "本项目共新增 9 根"})
        found, = self.modify("agentCheck")["projectDelivery"]["conflicts"]
        self.assertEqual((found["label"], found["kind"]), ("新增", "unbacked"))
        for answers in ({}, {"figures": []}, {"figures": [{"id": found["id"], "why": " "}]}):
            with self.subTest(answers=answers), self.assertRaises(ValueError):
                self.modify("finalize", checked=True, **answers)
        # Downloading it does not launder the figure. Office lists it again until it is corrected.
        raw, view = self.send(self.rewrite("已核对技术合格证明与客户书面许可", "p1/reason"))
        self.assertEqual([c["fact"] for c in view["projectDelivery"]["returned"]["conflicts"]], [found["fact"]])
        self.modify("officeReturn", drop=view["projectDelivery"]["returned"]["id"])
        checked = self.download()
        self.modify("finalize", checked=True, figures=[{"id": found["id"], "why": "客户要求，合同另行更新"}])
        self.assertEqual(self.download("finalPptx"), checked)
        self.modify("deck", op="edit", page=page, item="head", props={"text": "本项目共新增 2 根"})
        self.assertEqual(self.modify("agentCheck")["projectDelivery"]["conflicts"], [])
        self.modify("finalize", checked=True)

    def test_workbench_edits_cannot_hide_a_contradiction_either(self):
        page = self.x.store.get(self.pid)["pages"][0]["id"]
        self.modify("deck", op="edit", page=page, item="note", props={"text": "利旧 4 根，新增 5 根"})
        view = self.modify("agentCheck")
        found, = view["projectDelivery"]["conflicts"]
        with self.assertRaisesRegex(ValueError, "对不上"):
            self.modify("finalize", checked=True)
        self.modify("finalize", checked=True, figures=[{"id": found["id"], "why": "现场多备 3 根"}])

    def test_file_must_match_the_current_draft_of_this_project(self):
        raw = edited(self.rewrite("利旧 4 根，新增 2 根，已核"), self.download())
        body = {"name": "改稿.pptx", "base64": base64.b64encode(raw).decode()}
        page = self.x.store.get(self.pid)["pages"][0]["id"]
        rev = self.x.store.get(self.pid)["rev"]
        self.modify("deck", op="edit", page=page, item="head", props={"text": "新标题"})
        with self.assertRaisesRegex(ValueError, f"下载自 r{rev}"):
            self.modify("officeReturn", **body)
        self.modify("restore", revision=rev)
        view = self.modify("officeReturn", **body)
        key = view["projectDelivery"]["returned"]["id"]
        # A later change to the draft invalidates the listing the person reviewed.
        self.modify("deck", op="edit", page=page, item="head", props={"text": "另一个标题"})
        view = self.modify("agentCheck")
        self.assertIn("又改过", view["projectDelivery"]["returned"]["disabled"])
        with self.assertRaisesRegex(ValueError, "又改过"):
            self.modify("finalize", checked=True, returned=key)
        view = self.modify("officeReturn", drop=key)
        self.assertIsNone(view["projectDelivery"]["returned"])
        own = self.pid
        self.open("另一个项目")
        foreign, self.pid = self.download(), own
        with self.assertRaisesRegex(ValueError, "另一个项目"):
            self.modify("officeReturn", name="改稿.pptx", base64=base64.b64encode(foreign).decode())
        with self.assertRaises(ValueError):
            self.modify("officeReturn", name="改稿.docx", base64=body["base64"])
        with self.assertRaises(Conflict):
            service.modify(self.x.store, self.pid, {"kind": "officeReturn", "rev": 1, **body}, self.actor)

    def test_pending_draft_cannot_be_completed_by_typing_in_office(self):
        self.open("待核项目")
        _, view = self.send(self.rewrite("利旧 4 根，新增 2 根"))
        state = view["projectDelivery"]["returned"]
        self.assertIn("待核", state["disabled"])
        with self.assertRaisesRegex(ValueError, "待核"):
            self.modify("finalize", checked=True, returned=state["id"],
                        figures=[{"id": c["id"], "why": "已核对"} for c in state["conflicts"]])

    def test_unmarked_file_is_compared_with_the_current_draft(self):
        raw = edited(lambda work: (self.rewrite("利旧 4 根，新增 2 根，已核")(work),
                                   setattr(work.core_properties, "subject", "")), self.download())
        view = self.modify("officeReturn", name="改稿.pptx", base64=base64.b64encode(raw).decode())
        self.assertFalse(view["projectDelivery"]["returned"]["stamped"])
        blank = Presentation()
        blank.slides.add_slide(blank.slide_layouts[5]).shapes.title.text = "无关内容"
        out = BytesIO()
        blank.save(out)
        with self.assertRaisesRegex(ValueError, "对不上任何一页"):
            self.modify("officeReturn", name="别的.pptx", base64=base64.b64encode(out.getvalue()).decode())

    def test_settled_scope_is_kept_for_a_file_of_the_same_draft(self):
        self.pid, self.actor = inland_group(self.x), self.x.store.session_actor(self.x.user_session)
        reviews = service.state(self.x.store, self.x.store.get(self.pid), self.actor)["wikiTrace"]["reviews"]
        change = self.rewrite("客户改过的标题", "p1/head")
        key = self.send(change)[1]["projectDelivery"]["returned"]["id"]
        with self.assertRaisesRegex(ValueError, "适用范围"):
            self.modify("finalize", checked=True, returned=key)
        answers = [{"id": q["id"], "choice": "none", "why": "已核对通用手册"} for q in reviews]
        self.modify("finalize", checked=True, wikiDecisions=answers)
        self.modify("finalize", checked=True, returned=key)
        final = self.x.store.get(self.pid)["finalization"]
        self.assertEqual((final["office"]["id"], [d["why"] for d in final["wikiDecisions"]]),
                         (key, ["已核对通用手册"] * len(reviews)))

    def test_standalone_agent_lists_the_same_changes(self):
        spec = json.loads(self.x.download_agent("agentJson"))
        run = Run(spec, [("勘测.csv", demo.INPUT.encode())], "A站", pin=spec["digest"])
        with tempfile.TemporaryDirectory() as temp:
            home = Path(temp)
            with ZipFile(BytesIO(self.x.download_agent("agentZip"))) as archive:
                archive.extractall(home)
            cli._save(run.drive(lambda prompt: self.x.runner(prompt, timeout=180)), home / "result")
            env = {k: v for k, v in os.environ.items() if not k.startswith(("KOWIKI", "PYTHONPATH", "PYTHONHOME"))}

            def ask(raw):
                (home / "改稿.pptx").write_bytes(raw)
                return subprocess.run(
                    [sys.executable, "-B", "-m", "kowiki.agent", "returned", "--agent", "agent.json", "--pin", spec["digest"],
                     "--dir", "result", "--file", "改稿.pptx"],
                    cwd=home, env={**env, "PYTHONUTF8": "1"}, capture_output=True, encoding="utf-8", timeout=60)

            source = (home / "result/delivery.pptx").read_bytes()
            done = ask(edited(self.rewrite("改后的标题", "p1/head"), source))
            self.assertEqual(done.returncode, 0, done.stderr)
            report = json.loads(done.stdout)
            self.assertEqual((report["stamped"], [c["after"] for c in report["changes"]]), (True, ["改后的标题"]))
            foreign = ask(self.download())
            self.assertEqual(foreign.returncode, 2)
            self.assertIn("不是由本次交付", foreign.stderr)

    def test_exported_file_matches_the_download(self):
        s = self.x.store.get(self.pid)
        self.assertEqual(deck.powerpoint(s), self.download())
        self.assertEqual(returned.stamp(self.download()), {"project": self.pid, "rev": s["rev"]})
        self.assertEqual(figures.drafted(model.resolve(s), model.resolve(s)), [])


if __name__ == "__main__":
    unittest.main()
