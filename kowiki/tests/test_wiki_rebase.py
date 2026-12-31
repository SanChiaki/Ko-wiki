"""A finished draft moves to another knowledge edition. Fictional manuals and scripted replies only."""

from __future__ import annotations

import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from kowiki.builder import bridge, dispositions, recheck, runs, service, wiki, wiki_update
from kowiki.quality import cli, editions
from kowiki.sources import fingerprint
from kowiki.tests import wiki_fixture as demo
from kowiki.tests.test_manual_catalog import pdf
from kowiki.tests.test_multimodal_study import bitmap
from kowiki.wiki import revision

FIRST = "第4条 使用不超过 36 个月、技术合格且得到客户许可后方可利旧。"
SPARE = "第5条 每站备用电源线按现场走线长度预留。"
RADIO = "第6条 射频线缆由另一专业核定。"
LABEL = "第7条 完工后张贴标签。"
OTHER = "business.spare"


def text(*lines):
    return "\n".join(lines) + "\n"


NAMES = " ".join(f'xmlns:{k}="http://schemas.openxmlformats.org/{v}"' for k, v in {
    "w": "wordprocessingml/2006/main", "a": "drawingml/2006/main", "r": "officeDocument/2006/relationships",
    "m": "officeDocument/2006/math"}.items())


def package(body, parts=(), media=()):
    """A minimal Word file. `parts` are (relationship id, type, name, xml) and `media` are pictures by their id."""
    out = BytesIO()
    with ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NAMES}><w:body>{body}</w:body></w:document>")
        rows = [(i, kind, name) for i, kind, name, _ in parts] + [(i, "image", f"media/{i}.png") for i, _ in media]
        z.writestr("word/_rels/document.xml.rels", "<Relationships>" + "".join(
            f'<Relationship Id="{i}" Type="r/{kind}" Target="{name}"/>' for i, kind, name in rows) + "</Relationships>")
        for _, _, name, xml in parts:
            z.writestr("word/" + name, xml)
        for i, color in media:
            z.writestr(f"word/media/{i}.png", bitmap(color=color))
    return out.getvalue()


def line(value="", extra=""):
    return f"<w:p>{extra}<w:r><w:t>{value}</w:t></w:r></w:p>"


def word(color, *lines, note=""):
    """A manual whose drawing carries a requirement of its own, and so can a footnote."""
    body = "".join(line(v) for v in lines) + '<w:p><w:r><a:blip r:embed="a"/></w:r></w:p>'
    if not note:
        return package(body, media=[("a", color)])
    return package(body + line("见注", '<w:r><w:footnoteReference w:id="1"/></w:r>'), media=[("a", color)], parts=[
        ("n", "footnotes", "footnotes.xml", f'<w:footnotes {NAMES}><w:footnote w:id="1">{line(note)}</w:footnote></w:footnotes>')])


def sections(*rows, tail=""):
    """One Word section for each (header, lines). An empty header continues the one before it."""
    body, parts = "", []
    for n, (header, lines) in enumerate(rows, 1):
        ref = ""
        if header:
            ref = f'<w:headerReference w:type="default" r:id="h{n}"/>'
            parts.append((f"h{n}", "header", f"header{n}.xml", f"<w:hdr {NAMES}>{line(header)}{tail}</w:hdr>"))
        end = f"<w:sectPr>{ref}</w:sectPr>"
        body += "".join(map(line, lines)) + (f"<w:p><w:pPr>{end}</w:pPr></w:p>" if n < len(rows) else end)
    return package(body, parts)


class Rebased(unittest.TestCase):
    def setUp(self):
        self.x = demo.Workshop()
        self.addCleanup(self.x.doCleanups)
        self.x.setUp()

    def publish(self, *files, base=None):
        body = {"op": "wikiPreview", "team": demo.TEAM, "name": "线缆知识库", "authorized": True, "analyze": True,
                "sources": [demo.source(name, body) for name, body in files]}
        if base:
            body.update(base=base, keep=[])
        preview = self.x.post(body)
        edition = self.x.post({"op": "wikiPublish", "token": preview["token"], "checked": True})
        return edition, {v["name"]: v["id"] for v in preview["sources"]}

    def first(self, *lines, appendix=demo.APPENDIX):
        x = self.x
        x.edition, ids = self.publish(("手册.txt", text(*lines or (FIRST, SPARE, RADIO, LABEL))), ("附录.txt", appendix))
        self.newest = x.edition
        x.manual, x.appendix = ids["手册.txt"], ids["附录.txt"]
        return x.edition

    def second(self, *lines, appendix=demo.APPENDIX, names=("手册.txt",), extra=()):
        edition, ids = self.publish(("手册.txt", text(*lines)), ("附录.txt", appendix), *extra, base=self.newest["digest"])
        self.newest = edition
        return {"digest": edition["digest"], "sources": [ids[n] for n in names], "authorized": True}

    def rebase(self, *lines, **options):
        self.x.edit("rebaseWiki", **self.second(*lines, **options))
        return self.view()["wikiRebase"]

    def view(self):
        return service.get(self.x.store, {"op": "detail", "id": self.x.meta["id"]}, self.x.expert, False)

    def files(self):
        root = bridge.folder_for(self.x.store, self.x.load())
        return {str(p.relative_to(root)): fingerprint(p.read_bytes().hex()) for p in root.rglob("*") if p.is_file()}


class Command(unittest.TestCase):
    def test_two_editions_can_be_compared_without_a_draft_or_model(self):
        with TemporaryDirectory() as tmp:
            old, new, out = (Path(tmp)/name for name in ("手册一.txt", "手册二.txt", "report.json"))
            old.write_text(text(FIRST, SPARE, RADIO, LABEL), encoding="utf-8")
            new.write_text(text(FIRST.replace("36", "24"), RADIO.replace("第6条", "第5条"), LABEL.replace("第7条", "第6条")),
                           encoding="utf-8")
            args = cli.arguments().parse_args(["revision", "--before", str(old), "--after", str(new), "--out", str(out)])
            result = cli.execute(args)
            self.assertEqual({k: result[k] for k in ("changed", "removed", "added", "renumbered")},
                             {"changed": 1, "removed": 1, "added": 0, "renumbered": 2})
            report = json.loads(out.read_text(encoding="utf-8"))
            self.assertEqual(report["changes"][0]["after"]["text"], FIRST.replace("36", "24"))

    def test_a_changed_drawing_is_reported_although_the_text_is_equal(self):
        with TemporaryDirectory() as tmp:
            for color in ("blue", "red"):
                (Path(tmp)/f"{color}.docx").write_bytes(word(color, FIRST, SPARE))
            (Path(tmp)/"again.docx").write_bytes(word("blue", "手册", FIRST, SPARE))
            self.assertEqual(editions.compare([f"{tmp}/blue.docx"], [f"{tmp}/red.docx"])["figures"], ["red.docx"])
            for months in ("36", "24"):
                (Path(tmp)/f"{months}.docx").write_bytes(word("blue", FIRST, SPARE, note=f"不超过 {months} 个月"))
            self.assertEqual(editions.compare([f"{tmp}/36.docx"], [f"{tmp}/24.docx"])["figures"], ["24.docx"])
            report = editions.compare([f"{tmp}/blue.docx"], [f"{tmp}/again.docx"])
            self.assertEqual((report["figures"], report["summary"]["added"]), ([], 1))

    def test_equal_headers_notes_and_drawings_in_another_place_are_reported(self):
        """The whole file still holds the same words and pictures, only for other clauses."""
        eight, two = "每站最多利旧 8 根。", "每站最多利旧 2 根。"
        first, second = (eight, ["甲类总则", "甲类明细"]), (two, ["乙类总则", "乙类明细"])

        def notes(*order):
            ref = '<w:r><w:footnoteReference w:id="{}"/></w:r>'
            return package("".join(line(v, ref.format(i)) for v, i in zip(("甲类站点", "乙类站点"), order, strict=True)), [
                ("n", "footnotes", "footnotes.xml", f'<w:footnotes {NAMES}><w:footnote w:id="1">{line(eight)}</w:footnote>'
                 f'<w:footnote w:id="2">{line(two)}</w:footnote></w:footnotes>')])

        def drawings(*order):
            return package("".join(line(v) + f'<w:p><w:r><a:blip r:embed="{i}"/></w:r></w:p>' for v, i in
                                   zip(("甲类站点", "乙类站点"), order, strict=True)), media=[("a", "red"), ("b", "blue")])

        def page(number):
            field = '<w:fldChar w:fldCharType="{}"/>'
            return ("<w:p>" + "".join(f"<w:r>{v}</w:r>" for v in (field.format("begin"), "<w:instrText> PAGE </w:instrText>",
                    field.format("separate"), f"<w:t>{number}</w:t>", field.format("end"))) + "</w:p>")

        old = sections(first, second)
        cases = {
            "the limits of two sections are swapped": (old, sections((two, first[1]), (eight, second[1])), 2),
            "a section starts later": (old, sections((first[0], [*first[1], second[1][0]]), (second[0], second[1][1:])), 1),
            "the second header is gone": (old, sections(first, ("", second[1])), 1),
            "the notes are swapped": (notes(1, 2), notes(2, 1), 2),
            "the drawings are swapped": (drawings("a", "b"), drawings("b", "a"), 2),
            "a formula changed": (package(line("比例") + "<w:p><m:oMath><m:t>2/5</m:t></m:oMath></w:p>"),
                                  package(line("比例") + "<w:p><m:oMath><m:t>2/6</m:t></m:oMath></w:p>"), 1),
            "only a clause was added": (old, sections((first[0], ["甲类总则", "甲类补充", "甲类明细"]), second), 0),
            "Word counted the pages again": (sections(first, second, tail=page(1)), sections(first, second, tail=page(12)), 0),
        }
        with TemporaryDirectory() as tmp:
            for name, (before, after, count) in cases.items():
                with self.subTest(name):
                    paths = [Path(tmp)/v for v in ("旧.docx", "新.docx")]
                    for path, raw in zip(paths, (before, after), strict=True):
                        path.write_bytes(raw)
                    report = editions.compare(paths[:1], paths[1:])
                    self.assertEqual(len(report["beside"].get("新.docx", ())), count)
                    self.assertEqual(report["figures"], ["新.docx"] if count else [])
                    self.assertEqual(len(report["changes"]), 1 if name.startswith("only") else 0)


class Relations(Rebased):
    """Spike S1. Which judgments a new edition puts back on the table."""

    def setUp(self):
        super().setUp()
        self.first()
        self.x.build()
        s = self.s = self.x.load()
        # A second judgment that rests on another clause of the same manual.
        s["items"]["decision-" + OTHER] = {
            "id": "decision-" + OTHER, "kind": "decision", "key": OTHER, "title": "备用线预留", "body": "核定预留长度",
            "origin": "learned", "identity": "", "properties": [], "review": {"elements": [], "reads": [], "rules": {}}}
        s["growth"]["decisionSources"][OTHER] = {"elements": [], "inputs": {}, "logic": {"rule": [
            {"ref": "ref1@1", "location": "line:2", "quote": SPARE, "kind": "reference"}]}}

    def rows(self, *lines, **options):
        prepared = wiki_update.prepare(self.x.store, self.s, self.second(*lines, **options), self.x.expert)
        return prepared["rows"], prepared

    def test_four_kinds_of_change_reach_the_right_judgment(self):
        value = FIRST.replace("36", "24")
        term = FIRST.replace("客户许可", "业主书面同意")
        extra = "第8条 海上平台禁止利旧。"
        cases = {
            "value": ((value, SPARE, RADIO, LABEL), "changed", {demo.DECISION}),
            "removed": ((SPARE, RADIO, LABEL), "removed", {demo.DECISION}),
            "term": ((term, SPARE, RADIO, LABEL), "changed", {demo.DECISION}),
            "added": ((FIRST, SPARE, RADIO, LABEL, extra), "added", set()),
            "unused": ((FIRST, SPARE, RADIO, LABEL.replace("标签", "二维码标签")), "changed", set()),
        }
        for name, (lines, kind, touched) in cases.items():
            with self.subTest(name):
                rows, _ = self.rows(*lines)
                texts = [r for r in rows if r["kind"] != "term"]
                self.assertEqual([r["kind"] for r in texts], [kind])
                self.assertEqual({v["key"] for v in texts[0]["subjects"]}, touched)
                self.assertNotIn(OTHER, json.dumps(rows))
                missing = {r["term"] for r in rows if r["kind"] == "term"}
                self.assertEqual(missing, {"客户许可"} if name in ("removed", "term") else set())
        self.assertIn(extra, json.dumps(self.rows(*cases["added"][0])[0], ensure_ascii=False))

    def test_numbering_wrapping_and_order_alone_do_not_reopen_a_judgment(self):
        moved = "第5条 新增要求另行通知。"
        rows, prepared = self.rows(FIRST, moved, SPARE.replace("第5条", "第6条"), RADIO.replace("第6条", "第7条"),
                                   LABEL.replace("第7条", "第8条"))
        # The numbers alone take one look for the whole manual, because one of them could be an amount.
        self.assertEqual([(r["kind"], r["subjects"], r.get("count")) for r in rows], [("added", [], None), ("renumbered", [], 3)])
        self.assertEqual(prepared["renumbered"], 3)
        self.assertIn([{"page": prepared["wiki"]["sources"][0], "location": "line:3",
                        "quote": SPARE.replace("第5条", "第6条")}], list(prepared["positions"].values()))
        # A definition that names the old clause number has to be looked at.
        self.s["items"]["decision-" + OTHER]["body"] = "按手册第5条核定预留长度"
        rows, _ = self.rows(FIRST, moved, SPARE.replace("第5条", "第6条"), RADIO, LABEL)
        self.assertEqual([[v["key"] for v in r["subjects"]] for r in rows if r["kind"] == "renumbered"], [[OTHER]])

    @staticmethod
    def compare(old, new, place="line"):
        docs = [{"id": f"d{i}", "name": "规范.txt", "edition": "v", "scope": "全体", "passages": [
            {"location": f"{place}:{n}", "text": line} for n, line in enumerate(lines, 1)]}
            for i, lines in enumerate((old, new))]
        return revision.Comparison(docs[:1], docs[1:])

    def test_a_leading_quantity_is_content_and_not_a_clause_number(self):
        compare = self.compare
        clauses = [f"{n} 条款{chr(0x4e00 + n)}的要求。" for n in range(1, 33)]
        for old, new in (
            (["30 工作日内须完成整改。"], ["15 工作日内须完成整改。"]),
            (["1.5 倍安全系数。"], ["1.2 倍安全系数。"]),
            (["整改要求如下。30 工作日内须完成整改。"], ["整改要求如下。15 工作日内须完成整改。"]),
            # Unknown words, among real clauses of the same numbers.
            ([*clauses, "30 班次内须完成整改。"], [*clauses, "15 班次内须完成整改。"]),
            (["第3条件下须停机。"], ["第4条件下须停机。"]),
            (["第3节点须停机。"], ["第4节点须停机。"]),
            (["一、三级负荷须双路供电。"], ["二、三级负荷须双路供电。"]),
            # A run of amounts or of numbered things looks like a list as well.
            (["10 万元以上须报审。", "11 万元以上须复核。"], ["20 万元以上须报审。", "21 万元以上须复核。"]),
            (["10 班次内须答复。", "11 班次内须关闭。"], ["20 班次内须答复。", "21 班次内须关闭。"]),
            (["1 类站点双路供电。", "2 类站点单路供电。"], ["2 类站点双路供电。", "3 类站点单路供电。"]),
            (["第2条线路禁止利旧。"], ["第3条线路禁止利旧。"]),
            (["第2条 线路禁止利旧。"], ["第3条 线路禁止利旧。"]),
            (["第2项工程须报审。"], ["第3项工程须报审。"]),
            (["（30）日内须完成整改。"], ["（15）日内须完成整改。"]),
            (["2025.6.1 前完成整改。"], ["2025.9.1 前完成整改。"]),
            (["# 10 万元以上"], ["# 20 万元以上"]),
        ):
            with self.subTest(new=new[-1]):
                result = compare(old, new)
                self.assertEqual([c["kind"] for c in result.changes], ["changed"] * len(old if len(old) < 9 else old[:1]))
                self.assertFalse(result.renumbered)
        # Neighbours make these likely clause numbers, but nothing proves it. A person checks them.
        for old, new, count in (
            (["1 班次内答复。", "2 班次内关闭。", "3 班次内归档。"],
             ["1 班次内通知。", "2 班次内答复。", "3 班次内关闭。", "4 班次内归档。"], 3),
            (["第1条甲方须留档。", "第2条乙方须留档。"], ["第1条监理须留档。", "第2条甲方须留档。", "第3条乙方须留档。"], 2),
        ):
            with self.subTest(doubtful=new[-1]):
                result = compare(old, new)
                self.assertEqual(sorted(c["kind"] for c in result.changes), ["added"] + ["number"] * count)
                self.assertFalse(result.renumbered)
        # Two lines compete for one number, so neither is trusted. Noise is fine, a lost deadline is not.
        result = compare(["1 总则", "2 班次内答复。", "2 范围"], ["1 总则", "3 班次内答复。", "2 范围"])
        self.assertIn("3 班次内答复。", [c["after"]["text"] for c in result.changes])
        for old, new in (
            (["1 总则", "2 范围", "3 术语"], ["1 总则", "2 引用文件", "3 范围", "4 术语"]),
            (["3 验收", "3.1 外观完好。", "3.2 接线牢固。"], ["4 验收", "4.1 外观完好。", "4.2 接线牢固。"]),
            (["第5条 外观完好。", "（1）接线牢固。"], ["第6条 外观完好。", "（2）接线牢固。"]),
            (["1. 外观完好。", "2. 接线牢固。"], ["2. 外观完好。", "3. 接线牢固。"]),
            # Clauses that start with a word that could be a unit, in a complete list.
            (["1. 天线安装。", "2. 接地。", "3. 分类。"], ["1. 总则。", "2. 天线安装。", "3. 接地。", "4. 分类。"]),
            (["第一章 总则", "第一条 目的。", "第二条 范围。"], ["第一章 总则", "第一条 依据。", "第二条 目的。", "第三条 范围。"]),
            (["3.1.1 接口要求。", "3.1.2 路由要求。"], ["3.2.1 接口要求。", "3.2.2 路由要求。"]),
        ):
            with self.subTest(renumbered=new[-1]):
                result = compare(old, new)
                self.assertLessEqual({c["kind"] for c in result.changes}, {"added"})
                self.assertGreaterEqual(len(result.renumbered), 2)

    def test_equal_sentences_in_another_place_or_order_are_listed(self):
        ban, allow = "一、禁止利旧", "二、允许利旧"
        for old, new in (
            ([ban, "甲类线缆。", "乙类线缆。", allow, "丙类线缆。"], [ban, "甲类线缆。", allow, "乙类线缆。", "丙类线缆。"]),
            (["以下情形禁止：", "沿海站点", "以下情形允许：", "内陆站点"], ["以下情形禁止：", "内陆站点", "以下情形允许：", "沿海站点"]),
            (["（1）断电。", "（2）拆线。", "（3）测试。"], ["（1）拆线。", "（2）断电。", "（3）测试。"]),
            (["3.1 断电。", "3.2 拆线。"], ["3.2 拆线。", "3.1 断电。"]),
        ):
            with self.subTest(new=new):
                self.assertIn("moved", {c["kind"] for c in self.compare(old, new).changes})
        # A chapter that moved as a whole is one entry, not one for each of its sentences.
        chapters = ["第一章 供电", "第1条 甲。", "第2条 乙。", "第二章 接地", "第3条 丙。", "第4条 丁。", "第5条 戊。"]
        self.assertEqual([c["kind"] for c in self.compare(chapters, chapters[3:] + chapters[:3]).changes], ["moved"])
        # Values of neighbouring cells are not one wrapped number.
        self.assertTrue(self.compare(["数量", "1", "12"], ["数量", "11", "2"]).changes)
        self.assertTrue(self.compare(["36", "1 总则", "2 范围", "3 术语"], ["36", "1", "1 总则", "2 范围", "3 术语"]).changes)

    def test_a_lone_number_on_a_page_is_a_value_unless_the_pages_count_on(self):
        for old, new, kinds in (
            (["质保月数\n36"], ["质保月数\n24"], ["changed"]),
            (["质保月数\n36\n以合同为准。\n1"], ["质保月数\n24\n以合同为准。\n1"], ["changed"]),
            (["甲类。\n10", "乙类。\n11"], ["甲类。\n20", "乙类。\n21"], ["changed", "changed"]),
            (["甲类。\n1", "乙类。\n2"], ["总则。\n1", "甲类。\n2", "乙类。\n3"], ["added"]),
            (["甲类。\n第 11 页 共 20 页"], ["甲类。\n第 12 页 共 21 页"], []),
            # A fraction, a page limit or a negative value in the place of a page number.
            (["比例上限\n1/2"], ["比例上限\n1/3"], ["changed"]),
            (["比例上限\n1/2", "乙类。"], ["比例上限\n1/3", "乙类。", "丙类。"], ["changed", "added"]),
            (["投标文件篇幅上限\n30 页"], ["投标文件篇幅上限\n20 页"], ["changed"]),
            (["温度下限\n-5"], ["温度下限\n-15"], ["changed"]),
            (["甲类。\n1/2", "乙类。\n2/2"], ["总则。\n1/3", "甲类。\n2/3", "乙类。\n3/3"], ["added"]),
            # Three limits that happen to count on. Nothing tells them from page numbers, so they stay visible.
            (["甲类。\n2/5", "乙类。\n3/5", "丙类。\n4/5"], ["甲类。\n2/6", "乙类。\n3/6", "丙类。\n4/6"], ["changed"] * 3),
            (["甲类。\n2", "乙类。\n3", "丙类。\n4"], ["甲类。\n3", "乙类。\n4", "丙类。\n5"], ["changed"] * 3),
            (["甲类。\n1", "乙类。\n2", "丙类。\n3"], ["甲类。\n2", "乙类。\n3", "丙类。\n4"], ["changed"] * 3),
            # Pages that are counted alike, or that got a cover in front of the same numbers.
            (["甲类。\n2", "乙类。\n3", "丙类。\n4"], ["甲类。\n2", "补充。乙类。\n3", "丙类。\n4", "丁类。\n5"], ["added", "added"]),
            (["甲类。\n1/3", "乙类。\n2/3", "丙类。\n3/3"], ["封面。", "甲类。\n1/3", "乙类。\n2/3", "丙类。\n3/3"], ["added"]),
            (["甲类。\n- 1 -", "乙类。\n- 2 -"], ["总则。\n- 1 -", "甲类。\n- 2 -", "乙类。\n- 3 -"], ["added"]),
        ):
            with self.subTest(new=new):
                self.assertEqual([c["kind"] for c in self.compare(old, new, "page").changes], kinds)

    def test_changed_amounts_and_line_numbers_cannot_be_released_with_the_old_ones(self):
        x, old = self.x, ("10 万元以上须报审。", "11 万元以上须复核。", "第2条线路禁止利旧。")
        new = ("20 万元以上须报审。", "21 万元以上须复核。", "第3条线路禁止利旧。")
        x.edit("rebaseWiki", **self.second(FIRST, SPARE, RADIO, LABEL, *old))
        method = next(v for v in x.load()["items"].values() if v["kind"] == "method")
        x.edit("change", key=method["id"], title=method["title"], editAs="wording", why="补充审批要求",
               body=method["body"] + "。10 万元以上须报审，11 万元以上须复核，第2条线路不得利旧")
        x.edit("review", key=list(x.load()["changes"])[-1], outcome="merge", why="已复核")
        rows = self.view()["wikiRebase"]["rows"]
        for row in rows:
            x.edit("settleWiki", rows=[row["id"]], outcome="keep", why="已写入判断", confirmed=True)
        state = self.rebase(FIRST, SPARE, RADIO, LABEL, *new)
        self.assertEqual((state["renumbered"], state["open"]), (0, 3))
        for row, before, after in zip(state["rows"], old, new, strict=True):
            self.assertEqual((row["before"]["text"], row["after"]["text"]), (before, after))
            self.assertEqual({v["key"]: v["how"] for v in row["subjects"]}[demo.DECISION], ["写有原数值"])
        with self.assertRaisesRegex(ValueError, "3 处变化"):
            x.approve_definition()

    def test_doubtful_numbers_form_one_row_and_name_the_judgment_that_uses_them(self):
        lines = ("第1条甲线须停用。", "第2条乙线须停用。", "第3条丁线须停用。")
        self.x.edit("rebaseWiki", **self.second(FIRST, SPARE, RADIO, LABEL, *lines))
        for row in self.view()["wikiRebase"]["rows"]:
            self.x.edit("settleWiki", rows=[row["id"]], outcome="keep", why="由另一流程跟踪", confirmed=True)
        self.s = self.x.load()
        next(v for v in self.s["items"].values() if v["kind"] == "method")["body"] += "。第2条乙线停用后重新核定"
        moved = ("第1条丙线须停用。", "第2条甲线须停用。", "第3条乙线须停用。", "第4条丁线须停用。")
        rows, prepared = self.rows(FIRST, SPARE, RADIO, LABEL, *moved)
        self.assertEqual(prepared["renumbered"], 0)
        named = next(r for r in rows if r["kind"] == "number" and r["subjects"])
        self.assertEqual((named["before"]["text"], [v["key"] for v in named["subjects"]]), (lines[1], [demo.DECISION]))
        grouped = next(r for r in rows if r["kind"] == "number" and not r["subjects"])
        self.assertEqual((grouped["count"], [p["before"] for p in grouped["parts"]]), (2, [lines[0], lines[2]]))
        self.assertEqual(sorted(r["kind"] for r in rows), ["added", "number", "number"])

    def test_a_shortened_deadline_is_listed_for_the_draft(self):
        deadline = "30 工作日内须完成整改。"
        self.x.edit("rebaseWiki", **self.second(FIRST, SPARE, RADIO, LABEL, deadline))
        for row in self.view()["wikiRebase"]["rows"]:
            self.x.edit("settleWiki", rows=[row["id"]], outcome="keep", why="由另一流程跟踪", confirmed=True)
        row, = self.rebase(FIRST, SPARE, RADIO, LABEL, deadline.replace("30", "15"))["rows"]
        self.assertEqual((row["before"]["text"], row["after"]["text"]), (deadline, deadline.replace("30", "15")))

    def test_uncited_wording_in_a_definition_is_still_found(self):
        self.s["items"]["decision-" + OTHER]["body"] = "射频线缆由另一专业核定，不计入预留"
        rows, _ = self.rows(FIRST, SPARE, "第6条 射频线缆由总包单位统筹。", LABEL)
        self.assertEqual([[(v["key"], v["how"]) for v in r["subjects"]] for r in rows], [[(OTHER, ["沿用原用语"])]])
        self.s["items"]["decision-" + OTHER]["body"] = "使用满 36 个月的不作备用"
        rows, _ = self.rows(FIRST.replace("36", "24"), SPARE, RADIO, LABEL)
        self.assertEqual({v["key"]: v["how"] for v in rows[0]["subjects"]}[OTHER], ["写有原数值"])

    def test_a_cited_manual_cannot_be_left_out(self):
        with self.assertRaisesRegex(ValueError, "手册.txt.*一并选为"):
            self.rows(FIRST, SPARE, RADIO, LABEL.replace("张贴", "粘贴"), names=("附录.txt",))

    def test_a_cited_manual_stays_selected_when_only_another_one_changed(self):
        lines = (FIRST, SPARE, RADIO, LABEL)
        body = self.second(*lines, appendix=demo.APPENDIX + "\n内陆站点另行核定。", names=("附录.txt",))
        with self.assertRaisesRegex(ValueError, "手册.txt.*一并选为"):
            self.x.edit("rebaseWiki", **body)
        before = wiki.needs(self.x.load())
        body["sources"] = [self.x.manual, *body["sources"]]
        self.x.edit("rebaseWiki", **body)
        self.assertEqual(before, wiki.needs(self.x.load()))
        self.assertTrue(before[0]["sources"])

    def test_many_new_clauses_are_grouped_and_every_sentence_is_kept(self):
        added = [f"第{n}条 新增要求{n}须单独核对。" for n in range(20, 30)]
        guide = [f"{n}. 施工步骤{n}说明。" for n in range(1, 8)]
        rows, prepared = self.rows(FIRST, SPARE, RADIO, LABEL, *added, extra=(("施工.txt", text(*guide)),))
        self.assertEqual([(r["kind"], r["count"]) for r in rows], [("added", 10), ("document", 7)])
        report = runs.get_json(self.x.store, self.s, prepared["asset"])
        self.assertEqual(sum(c["kind"] == "added" for c in report["changes"]), 17)

    def test_the_new_edition_must_differ_and_be_authorized(self):
        body = {"digest": self.x.edition["digest"], "sources": [self.x.manual], "authorized": True}
        with self.assertRaisesRegex(ValueError, "已经使用"):
            wiki_update.prepare(self.x.store, self.s, body, self.x.expert)
        with self.assertRaisesRegex(ValueError, "允许"):
            wiki_update.prepare(self.x.store, self.s, {**body, "authorized": False}, self.x.expert)


class Journey(Rebased):
    def settle(self, rows, outcome="keep", **options):
        self.x.edit("settleWiki", rows=[r["id"] for r in rows], outcome=outcome, confirmed=True, **options)

    def reword(self, old, new, terms=()):
        method = next(v for v in self.x.load()["items"].values() if v["kind"] == "method")
        self.x.edit("change", key=method["id"], title=method["title"], editAs="wording",
                    body=method["body"].replace(old, new), why="按新版规范")
        key = list(self.x.load()["changes"])[-1]
        self.x.edit("review", key=key, outcome="merge", why="已对照新版", **({"wikiTerms": list(terms)} if terms else {}))
        return key

    def test_the_draft_keeps_its_definitions_and_every_change_needs_an_account(self):
        x = self.x
        self.first()
        x.build()
        before, files = x.load(), self.files()
        state = self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL, "第8条 海上平台禁止利旧。")
        after = x.load()
        for key in ("items", "growth", "changes"):
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(files, self.files())
        self.assertEqual(bridge.source_key(before), bridge.source_key(after))
        self.assertEqual((state["from"]["version"], state["to"]["version"], state["open"]), (1, 2, 2))
        listed = {r["title"]: r["fields"][0] for r in recheck.changes(before, after)}["知识库版本"]
        self.assertEqual((listed["before"], listed["after"]), ("K1 · 1 份规范", "K2 · 1 份规范"))
        old, = [d for d in after["docs"].values() if d.get("superseded")]
        new, = [d for d in after["docs"].values() if d.get("added")]
        self.assertEqual((old["superseded"]["version"], new["added"]), (2, {"wiki": 2}))
        need, = wiki.needs(after)
        self.assertEqual(need["sources"], [{"page": new["wikiSource"], "location": "line:1"}])
        changed, added = state["rows"]
        self.assertEqual([changed["before"]["text"], changed["after"]["text"]], [FIRST, FIRST.replace("36", "24")])
        with self.assertRaisesRegex(ValueError, "2 处变化"):
            x.approve_definition()
        for body, message in (
            ({"rows": [changed["id"], added["id"]], "outcome": "keep", "why": "都不影响"}, "逐条"),
            ({"rows": [changed["id"]], "outcome": "keep"}, "为什么"),
            ({"rows": [changed["id"]], "outcome": "revised", "changes": []}, "修改"),
        ):
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                x.edit("settleWiki", confirmed=True, **body)
        change = self.reword("核实环境", "核实使用不超过 24 个月、环境")
        row = self.view()["wikiRebase"]["rows"][0]
        self.assertEqual([c["id"] for c in row["candidates"]], [change])
        self.settle([changed], "revised", changes=[change])
        self.settle([added], why="本 Agent 不处理海上平台")
        self.assertEqual(self.view()["wikiRebase"]["open"], 0)
        x.release()
        package = json.loads(x.download_agent("agentJson"))
        self.assertEqual(package["wiki"]["version"], 2)
        self.assertIn("24 个月", str(package["graph"]["decisions"][demo.DECISION]))
        self.assertTrue(x.project())

    def test_a_changed_drawing_reopens_the_judgments_that_cite_the_manual(self):
        x = self.x
        lines = (FIRST, SPARE, RADIO, LABEL)
        x.edition, ids = self.publish(("手册.docx", word("blue", *lines)), ("附录.txt", demo.APPENDIX))
        x.manual = ids["手册.docx"]
        x.build()
        edition, ids = self.publish(("手册.docx", word("red", *lines)), ("附录.txt", demo.APPENDIX), base=x.edition["digest"])
        x.edit("rebaseWiki", digest=edition["digest"], sources=[ids["手册.docx"]], authorized=True)
        row, = self.view()["wikiRebase"]["rows"]
        self.assertEqual((row["kind"], [v["key"] for v in row["subjects"]]), ("figure", [demo.DECISION]))
        self.settle([row], why="新图只换了颜色")
        self.assertEqual(self.view()["wikiRebase"]["open"], 0)

    def test_the_whole_wording_behind_a_grouped_row_can_be_read(self):
        x = self.x
        self.first()
        x.build()
        long = "第20条 " + "新增要求须单独核对" * 40 + "。"
        state = self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL.replace("第7条", "第9条"), long, *[f"第{n}条 要求{n}单独核对。" for n in range(21, 30)])

        def read(row):
            return service.get(x.store, {"op": "wikiChange", "id": x.meta["id"], "key": row["id"]}, x.expert, False)["changes"]

        changed, added, numbers = state["rows"]
        self.assertEqual((numbers["kind"], [c["before"]["text"] for c in read(numbers)]), ("renumbered", [LABEL]))
        self.assertEqual(added["count"], 10)
        self.assertNotIn(long, str(added["parts"]))
        self.assertEqual([len(read(added)), read(added)[0]["after"]["text"]], [10, long])
        self.assertEqual([c["before"]["text"] for c in read(changed)], [FIRST])
        self.assertEqual((state["renumbered"], [c["before"]["text"] for c in read({"id": "renumbered"})]), (1, [LABEL]))
        with self.assertRaisesRegex(ValueError, "没有找到"):
            read({"id": "unknown"})

    def test_a_row_whose_judgment_was_merged_away_accepts_the_change_that_did_it(self):
        def change(key):
            return {"status": "merge", "why": "合并", "after": {"kind": "decision", "key": key, "title": key},
                    "review": {"time": "2026-01-01"}}

        draft = {"items": {"d": {"kind": "decision", "key": "business.new"}}, "changes": {"c1": change("business.new")}}
        row = {"id": "r", "status": "open", "subjects": [{"key": "business.old", "title": "旧判断"}]}
        self.assertEqual([c["id"] for c in dispositions.candidates(draft, row, [])], ["c1"])
        draft["items"]["o"] = {"kind": "decision", "key": "business.old"}
        self.assertEqual(dispositions.candidates(draft, row, []), [])

    def test_a_published_agent_stays_on_its_edition_and_the_next_draft_moves(self):
        x = self.x
        self.first()
        x.build()
        x.release()
        released = x.download_agent("agentJson")
        project = x.store.get(x.project())
        self.assertFalse(self.view()["canRebaseWiki"])
        body = self.second(FIRST.replace("36", "24"), SPARE, RADIO, LABEL)
        with self.assertRaises(ValueError):
            x.edit("rebaseWiki", **body)
        x.edit("fork", version="1.1.0")
        self.assertTrue(self.view()["canRebaseWiki"])
        x.edit("rebaseWiki", **body)
        self.assertEqual(released, x.download_agent("agentJson"))
        self.assertEqual(x.store.get(project["id"])["selection"], project["selection"])
        self.assertEqual(self.view()["wikiRebase"]["open"], 1)

    def test_a_vanished_search_term_is_settled_by_changing_the_judgment(self):
        x = self.x
        self.first(appendix="沿海站点须核实防腐检测报告。")
        x.build()
        state = self.rebase(FIRST.replace("客户许可", "业主书面同意"), SPARE, RADIO, LABEL,
                            appendix="沿海站点须核实防腐试验报告。")
        terms = [r for r in state["rows"] if r["kind"] == "term"]
        self.assertEqual({r["term"] for r in terms}, {"客户许可", "检测"})
        with self.assertRaisesRegex(ValueError, "必查词"):
            self.settle(terms[:1], why="不影响")
        change = self.reword("检测和客户许可", "试验和业主书面同意", [
            {"original": "客户许可", "term": "业主书面同意", "wording": "业主书面同意"},
            {"original": "检测", "term": "试验", "wording": "试验"}])
        state = self.view()["wikiRebase"]
        self.assertEqual({r["status"] for r in state["rows"] if r["kind"] == "term"}, {"revised"})
        for row in [r for r in state["rows"] if r["status"] == "open"]:
            self.settle([row], "revised", changes=[change])
        x.approve_definition()

    def test_undo_restores_the_earlier_state_until_a_definition_was_revised(self):
        x = self.x
        self.first()
        x.build()
        x.approve_definition()
        x.edit("trial", scope="试做", consent=True)
        before = x.load()
        self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL)
        self.assertIn("1 处变化", str(self.view()["gates"]["steps"][2]["missing"]))
        x.edit("undoWiki")
        after = x.load()
        for key in ("wiki", "docs", "items", "growth", "studies", "wikiGuards", "ack", "attempts"):
            self.assertEqual(before[key], after[key], key)
        self.assertNotIn("wikiRebase", after)
        self.assertEqual(runs.definition(before), runs.definition(after))
        with self.assertRaises(ValueError):
            x.edit("undoWiki")
        state = self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL + "并拍照。")
        change = self.reword("核实环境", "核实使用不超过 24 个月、环境")
        self.settle([state["rows"][0]], "revised", changes=[change])
        with self.assertRaisesRegex(ValueError, "不能撤回"):
            x.edit("undoWiki")

    def test_an_unfinished_switch_continues_to_a_later_edition(self):
        x = self.x
        self.first()
        x.build()
        state = self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL, "第8条 海上平台禁止利旧。")
        self.settle([state["rows"][1]], why="不处理海上平台")
        state = self.rebase(FIRST.replace("36", "12"), SPARE, RADIO, LABEL, "第8条 海上平台禁止利旧。")
        self.assertEqual((state["from"]["version"], state["to"]["version"]), (2, 3))
        first, second = state["rows"]
        self.assertIn("36 个月", first["before"]["text"])
        self.assertIn("12 个月", first["after"]["text"])
        self.assertEqual((first["status"], second["status"], second["why"]), ("open", "keep", "不处理海上平台"))
        self.settle([first], why="由另一流程核对年限")
        state = self.rebase(FIRST.replace("36", "12"), SPARE, RADIO, LABEL.replace("标签", "铭牌"))
        self.assertEqual([r["kind"] for r in state["rows"]], ["changed", "removed"])
        self.assertIn("标签", state["rows"][0]["before"]["text"])
        need, = wiki.needs(x.load())
        self.assertEqual([p["location"] for p in need["sources"]], ["line:1"])
        active = [d for d in x.load()["docs"].values() if d.get("wikiSource") and not d.get("superseded")]
        self.assertEqual([d["wikiSource"] for d in active], x.load()["wiki"]["sources"])

    def test_a_definition_already_moved_to_an_unfinished_edition_is_checked_again(self):
        x = self.x
        self.first()
        x.build()
        state = self.rebase(FIRST.replace("36", "24"), SPARE, RADIO, LABEL, "第8条 海上平台禁止利旧。")
        changed, added = state["rows"]
        change = self.reword("核实环境", "核实使用不超过 24 个月、环境")
        back = self.second(FIRST, SPARE, RADIO, LABEL)
        # Merged but not yet settled, then settled with one clause still open.
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "先处理完"):
                x.edit("rebaseWiki", **back)
            if self.view()["wikiRebase"]["open"] == 2:
                self.settle([changed], "revised", changes=[change])
        self.assertFalse(self.view()["wikiRebase"]["canUndo"])
        self.settle([added], why="本 Agent 不处理海上平台")
        x.edit("rebaseWiki", **back)
        state = self.view()["wikiRebase"]
        self.assertEqual([r["kind"] for r in state["rows"]], ["changed", "removed"])
        row = state["rows"][0]
        self.assertEqual([row["before"]["text"], row["after"]["text"]], [FIRST.replace("36", "24"), FIRST])
        self.assertEqual([v["key"] for v in row["subjects"]], [demo.DECISION])
        with self.assertRaisesRegex(ValueError, "2 处变化"):
            x.approve_definition()
        # Released only after the judgment went back as well.
        change = self.reword("不超过 24 个月", "不超过 36 个月")
        self.settle([row], "revised", changes=[change])
        self.settle([state["rows"][1]], why="本 Agent 不处理海上平台")
        x.release()
        package = json.loads(x.download_agent("agentJson"))
        decision = str(package["graph"]["decisions"][demo.DECISION])
        self.assertEqual((package["wiki"]["version"], "36 个月" in decision, "24 个月" in decision), (3, True, False))

    def test_a_ratio_on_a_single_pdf_page_is_checked_before_a_release(self):
        x, title = self.x, "通过检测后可利旧线缆占原配置的比例上限"
        lines, names = (FIRST, SPARE, RADIO, LABEL), ("手册.txt", "比例.pdf")
        self.first()
        x.build()
        x.edit("rebaseWiki", **self.second(*lines, names=names, extra=(("比例.pdf", pdf(title + "\n1/2")),)))
        change = self.reword("核实环境", "核实利旧线缆不超过原配置的 1/2、环境")
        for row in self.view()["wikiRebase"]["rows"]:
            self.settle([row], "revised", changes=[change])
        state = self.rebase(*lines, names=names, extra=(("比例.pdf", pdf(title + "\n1/3")),))
        row = next(r for r in state["rows"] if r["kind"] == "changed")
        self.assertEqual((row["before"]["text"], row["after"]["text"]), (title + "\n1/2", title + "\n1/3"))
        self.assertEqual([v["key"] for v in row["subjects"]], [demo.DECISION])
        with self.assertRaisesRegex(ValueError, "处变化"):
            x.approve_definition()

    def test_limits_on_pages_and_in_section_headers_are_settled_before_a_release(self):
        title = "通过检测后可利旧线缆占原配置的比例上限"
        kinds, clauses = ("甲类站点", "乙类站点", "丙类站点"), (FIRST, SPARE, RADIO, LABEL)

        def pages(total):
            return pdf(*(f"{kind}\n{title}\n{n}/{total}" for n, kind in enumerate(kinds, 2)))

        def headers(first, second):
            """Each header limits the sites its section names. The words of the whole file stay the same."""
            return sections((f"每站最多利旧 {first} 根。", ["甲类站点按本节执行"]),
                            (f"每站最多利旧 {second} 根。", ["乙类站点按本节执行"]))

        for name, before, after, shown in (
            ("比例.pdf", pages(5), pages(6), [(f"{title}\n{n}/5", f"{title}\n{n}/6") for n in (2, 3, 4)]),
            ("根数.docx", headers(8, 2), headers(2, 8), [
                ("页眉页脚，从“甲类站点按本节执行”起：每站最多利旧 8 根。",
                 "页眉页脚，从“甲类站点按本节执行”起：每站最多利旧 2 根。"),
                ("页眉页脚，从“乙类站点按本节执行”起：每站最多利旧 2 根。",
                 "页眉页脚，从“乙类站点按本节执行”起：每站最多利旧 8 根。")]),
        ):
            with self.subTest(name):
                self.setUp()
                x, names = self.x, ("手册.txt", name)
                self.first()
                x.build()
                x.edit("rebaseWiki", **self.second(*clauses, names=names, extra=((name, before),)))
                change = self.reword("核实环境", "核实甲类站点不超过原配置的 2/5、每站不超过 8 根、环境")
                for row in self.view()["wikiRebase"]["rows"]:
                    self.settle([row], "revised", changes=[change])
                x.approve_definition()
                kept, files = x.load(), self.files()
                state = self.rebase(*clauses, names=names, extra=((name, after),))
                rows = state["rows"]
                if name.endswith("pdf"):
                    self.assertEqual([(r["before"]["text"], r["after"]["text"]) for r in rows], shown)
                    self.assertEqual({v["key"]: v["how"] for v in rows[0]["subjects"]}[demo.DECISION][-1], "写有原数值")
                else:
                    self.assertEqual([[(p["before"], p["after"]) for p in r["parts"]] for r in rows], [shown])
                    originals = {d.get("wikiSource") for d in x.load()["docs"].values()}
                    self.assertLessEqual({rows[0][k]["page"] for k in ("before", "after")}, originals)
                for left in range(len(rows), 0, -1):
                    for blocked in (x.approve_definition, x.release):
                        with self.assertRaisesRegex(ValueError, f"{left} 处变化"):
                            blocked()
                    self.settle([rows[-left]], why="已打开两版原件核对，限值另行维护")
                for key in ("items", "growth", "changes"):
                    self.assertEqual(kept[key], x.load()[key], key)
                self.assertEqual(files, self.files())
                x.release()
                self.assertEqual(json.loads(x.download_agent("agentJson"))["wiki"]["version"], 3)

    def test_a_draft_learned_from_its_own_manual_can_bind_later(self):
        x = self.x
        self.first(FIRST.replace("36", "24"), SPARE, RADIO, LABEL)
        x.meta = x.post({"op": "create", "mode": "grow", "name": "方案智能体", "team": demo.TEAM})
        x.edit("contract", deliver="电源线改造方案")
        x.edit("upload", name="自带手册.txt", use="standard", scope="站点改造", edition="2025", authorized=True,
               data=demo.encoded(text(FIRST, SPARE, RADIO, LABEL)))
        with patched_needs():
            x.study()
        before = x.load()
        self.assertNotIn("wiki", before)
        x.edit("rebaseWiki", digest=x.edition["digest"], sources=[x.manual], authorized=True)
        state = self.view()["wikiRebase"]
        self.assertIsNone(state["from"])
        changed, *rest = state["rows"]
        self.assertEqual((changed["before"]["name"], changed["after"]["name"]), ("自带手册.txt", "手册.txt"))
        self.assertEqual([v["key"] for v in changed["subjects"]], [demo.DECISION])
        self.assertEqual([r["kind"] for r in rest], ["added"])
        self.assertEqual(before["items"], x.load()["items"])
        for row in state["rows"]:
            self.settle([row], why="已核对")
        x.release()
        self.assertEqual(json.loads(x.download_agent("agentJson"))["wiki"]["version"], 1)


def patched_needs():
    """Without an edition the interview has no source terms to propose."""
    original = demo.learn

    def learn(prompt):
        answer = original(prompt)
        for row in answer.get("patches", ()) if isinstance(answer, dict) else ():
            row.pop("wikiNeeds", None)
        return answer

    return patch.object(demo, "learn", learn)


if __name__ == "__main__":
    unittest.main()
