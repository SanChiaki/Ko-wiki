"""Synthetic, directory-only tests. No Studio, provider, reference answers or Office process."""
from __future__ import annotations

import json
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from kowiki.agent import definition
from kowiki.quality import cli, job_trace

PPT = "成品/交付.pptx"
LOG = "成品/observations.jsonl"
SRC = "资料/库存.csv"


def encoded(value):
    return json.dumps(value, ensure_ascii=False).encode()


def example(value="7 个", *, duplicate=False, second=False):
    p = Presentation()
    s = p.slides.add_slide(p.slide_layouts[6])
    for i, name in enumerate(["结余" if duplicate else "旁注", "结余"]):
        label = s.shapes.add_textbox(Inches(1 + i * 4), Inches(1), Inches(3), Inches(1))
        label.name = name
        label.text = value if i else "7 个"
    if second:
        table = s.shapes.add_table(2, 2, Inches(1), Inches(3), Inches(6), Inches(1))
        table.name = "清单"
        table.table.cell(0, 1).text = "结余"
        table.table.cell(1, 1).text = value
        p.slides.add_slide(p.slide_layouts[6])
        order = p.slides._sldIdLst
        order.insert(0, order[-1])
    data = BytesIO()
    p.save(data)
    return data.getvalue()


def trial():
    graph = {"objects": {}, "relations": [], "decisions": {"business.stock": {
        "label": "核对库存", "goal": "按原表核对库存。", "inputs": [], "outputs": [], "depends": [],
        "functions": [], "actions": [], "results": {"left": {"label": "结余", "type": "integer", "unit": "个"}}}}}
    agent = definition.seal(agent_id="inventory", edition="1.0.0", name="盘点",
                            goal="逐项复核库存", graph=graph, delivery={"requirements": []}, ontology=graph)
    files = {PPT: example(), SRC: "编号,数量\nX-17,7\n".encode(), "agent.json": encoded(agent),
             "job.json": encoded({"scope": "X-17", "request": "只复核这一项", "agentDigest": agent["digest"]})}
    rows = [
        dict(type="fact", id="f", field="数量", subject="X-17", unit="个", value=7, source=SRC+"#B2"),
        dict(type="decision", id="d", subject="X-17", ontology="business.stock", inputs=["f"],
             reason="核对原表存量。", outputs={"left": 7}),
        dict(type="reference", id="p", decision="d", field="left", artifact=PPT, location="第1页/结余"),
    ]
    return files, rows


def write_case(root, files, rows):
    for k, data in {**files, LOG: b"\n".join(map(encoded, rows))}.items():
        path = root / k
        path.parent.mkdir(exist_ok=True, parents=True)
        path.write_bytes(data)


class DirectoryEvidence(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.base = trial()

    def setUp(self):
        self.files, self.rows = deepcopy(self.base)

    def read(self):
        data = {**self.files, LOG: b"\n".join(map(encoded, self.rows))}
        return job_trace.report(data, pptx=PPT, log=LOG)

    def test_cli_matches_byte_reader_without_writes(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            write_case(root, self.files, self.rows)
            (root / "出件.py").write_text("raise AssertionError()")
            def snapshot():
                return {p: p.read_bytes() for p in root.rglob("*") if p.is_file()}
            start = snapshot()
            args = cli.arguments().parse_args(["trace-directory", "--dir", temp, "--pptx", PPT])
            view = cli.execute(args)
            self.assertEqual(start, snapshot())
            self.assertEqual(view, self.read())
            self.assertEqual(view["job"]["scope"], "X-17")
            self.assertEqual(view["links"][0]["chain"], ["d", "f"])
            self.assertEqual(view["counts"], {"matched": 1})
            self.assertEqual(view["nodes"]["f"]["cell"]["context"][0]["value"], "X-17")
            self.assertNotIn("出件.py", view["digests"])
            self.assertEqual([o["links"] for o in view["pages"][0]["objects"]], [[], [0]])

    def test_original_order_and_native_table_cell(self):
        self.files[PPT] = example(second=True)
        self.rows[2]["location"] = "第2页/清单/R2C2"
        view = self.read()
        self.assertEqual(view["pages"][0]["objects"], [])
        link = view["links"][0]
        self.assertEqual(link["status"], "matched")
        self.assertRegex(link["native"], r"^slide:2/table:\d+/R2C2$")
        self.rows[2]["location"] = link["native"]
        self.assertEqual(self.read()["links"][0]["actual"], "7 个")

    def test_worksheet_identity_and_pending(self):
        book = Workbook()
        book.active.title = "留存"
        sheet = book.create_sheet("在库")
        sheet.append(["编号", "数量"])
        sheet.append(["X-17", 7])
        raw = BytesIO()
        book.save(raw)
        del self.files[SRC]
        self.files["核对.xlsx"] = raw.getvalue()
        self.rows[0]["source"] = "核对.xlsx#在库!B2"
        view = self.read()
        self.assertEqual(view["nodes"]["f"]["cell"]["value"], 7)
        self.assertEqual(view["counts"], {"matched": 1})
        self.rows[0]["source"] = "核对.xlsx#B2"
        self.assertEqual(self.read()["counts"], {"gap": 1})

    def test_missing_is_not_zero(self):
        self.files[SRC] = "编号,数量\nX-17,\n".encode()
        self.rows[0].update(value=None, state="pending")
        self.rows[1].update(outputs={"left": None}, state="pending")
        self.files[PPT] = example("待核")
        self.assertEqual(self.read()["counts"], {"pending": 1})
        self.files[PPT] = example("0 个")
        self.assertEqual(self.read()["counts"], {"conflict": 1})

    def test_different_failure_sites(self):
        self.files[PPT] = example("17 个")
        self.assertEqual(self.read()["counts"], {"conflict": 1})
        self.files[PPT] = example()
        self.files[SRC] = "编号,数量\nX-17,3\n".encode()
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertEqual(v["nodes"]["f"]["cell"]["value"], "3")
        self.assertEqual(v["nodes"]["f"]["value"], 7)
        del self.files[SRC]
        self.assertIn("未提供", self.read()["nodes"]["f"]["issue"])
        self.rows[1]["inputs"] = ["unknown"]
        self.assertIn("unknown", self.read()["links"][0]["message"])

    def test_numeric_formatting_and_compound_text(self):
        self.files[PPT] = example("7.00 个")
        self.assertEqual(self.read()["counts"], {"matched": 1})
        for value in ("7 箱", "7"):
            self.files[PPT] = example(value)
            self.assertEqual(self.read()["counts"], {"review": 1})
        self.files[PPT] = example("预计 7 个，还有 17 个待盘点")
        self.assertEqual(self.read()["counts"], {"review": 1})

    def test_same_value_on_another_row_does_not_confirm_the_subject(self):
        self.files[SRC] = "编号,数量,备注\nX-17,7,\nX-18,7,X-17\n".encode()
        self.rows[0]["source"] = SRC + "#B3"
        view = self.read()
        self.assertEqual(view["counts"], {"pending": 1})
        self.assertIn("对象", view["links"][0]["message"])
        self.assertEqual(view["nodes"]["f"]["cell"]["context"][0]["value"], "X-18")
        self.rows[0]["source"] = SRC + "#B2"
        self.assertEqual(self.read()["counts"], {"matched": 1})
        for csv in ("对象,数量\n,7\n", "仓库编号,数量,盘点编号\nX-17,7,X-18\n"):
            self.files[SRC] = csv.encode()
            self.assertEqual(self.read()["counts"], {"pending": 1})

    def test_excel_subject_column_can_be_outside_the_displayed_neighbors(self):
        book = Workbook()
        sheet = book.active
        sheet.append(["备注", "数量", "甲", "乙", "丙", "编号"])
        sheet.append(["X-17", 7, "", "", "", "X-18"])
        sheet.append(["X-18", 7, "", "", "", "X-17"])
        raw = BytesIO()
        book.save(raw)
        del self.files[SRC]
        self.files["原表.xlsx"] = raw.getvalue()
        self.rows[0]["source"] = "原表.xlsx#B2"
        view = self.read()
        self.assertEqual(view["counts"], {"pending": 1})
        self.assertEqual(view["nodes"]["f"]["cell"]["context"][-1]["value"], "X-18")
        self.rows[0]["source"] = "原表.xlsx#B3"
        self.assertEqual(self.read()["counts"], {"matched": 1})

    def test_result_must_match_declared_type_even_when_slide_agrees(self):
        for value in ("7 箱", "7", True, 7.5):
            with self.subTest(value=value):
                self.rows[1]["outputs"]["left"] = value
                self.files[PPT] = example("7 箱" if value == "7 箱" else f"{value} 个")
                view = self.read()
                self.assertEqual(view["counts"], {"review": 1})
                self.assertIn("类型", view["links"][0]["message"])
                self.assertEqual(view["links"][0]["expected"], value)
                self.assertEqual(view["links"][0]["chain"], ["d", "f"])

    def test_invalid_upstream_type_remains_visible(self):
        self.rows.append(dict(self.rows[1], id="up", outputs={"left": "7 箱"}))
        self.rows[1]["inputs"] = ["up"]
        view = self.read()
        self.assertEqual(view["counts"], {"review": 1})
        self.assertIn("整数", view["links"][0]["message"])
        self.assertEqual(view["nodes"]["up"]["outputs"]["left"], "7 箱")

    def test_only_the_selected_ppt_and_transitive_inputs_may_supply_tables(self):
        other = "资料/另一个任务.csv"
        self.files[other] = self.files[SRC]
        self.rows += [dict(self.rows[1], id="up"), dict(self.rows[0], id="other", source=other+"#B2"),
                      dict(self.rows[1], id="second", inputs=["other"]),
                      dict(self.rows[2], id="second_link", decision="second", artifact="成品/另一份.pptx")]
        self.rows[1]["inputs"] = ["up"]
        with TemporaryDirectory() as temp:
            root = Path(temp)
            write_case(root, self.files, self.rows)
            view = job_trace.directory(root, pptx=PPT)
            self.assertEqual(view["links"][0]["chain"], ["d", "up", "f"])
            self.assertEqual(set(view["nodes"]), {"d", "up", "f"})
            self.assertNotIn(other, view["digests"])
            with self.assertRaises(ValueError):
                self.read()
            del self.files[other]
            self.assertEqual(view, self.read())

    def test_one_wrong_column_does_not_hide_other_cells(self):
        self.rows.append(dict(self.rows[0], id="other", source=SRC+"#Z2"))
        self.rows[1]["inputs"].append("other")
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertIn("列范围", v["nodes"]["other"]["issue"])
        self.assertEqual(v["nodes"]["f"]["cell"]["address"], "B2")

    def test_unrelated_job_digest_is_not_accepted(self):
        self.files["job.json"] = encoded({"scope":"X-17", "agentDigest": "0"*64})
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertNotIn("rule", v["nodes"]["d"])
        self.assertTrue(any("版本" in note for note in v["warnings"]))

    def test_same_value_is_not_business_validation(self):
        self.files[PPT] = example("5 个")
        self.rows[1].update(outputs={"left": 5}, reason="已核对，结余五个。")
        v = self.read()
        self.assertEqual(v["counts"], {"matched": 1})
        self.assertEqual(v["nodes"]["f"]["cell"]["value"], "7")
        self.assertNotIn("approved", v)
        self.assertNotIn("businessAccepted", v)

    def test_only_native_text_is_reported_without_a_log(self):
        v = job_trace.report({PPT: self.files[PPT]}, pptx=PPT)
        self.assertTrue(v["pages"][0]["objects"])
        self.assertEqual(v["links"], [])
        self.assertEqual(v["nodes"], {})
        self.assertTrue(v["warnings"])

    def test_references_not_inferred_from_text(self):
        self.files[PPT] = example(duplicate=True)
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertNotIn("native", v["links"][0])
        self.rows[2]["artifact"] = "其他/交付.pptx"
        with self.assertRaises(ValueError):
            self.read()
        del self.files[SRC]
        v = self.read()
        self.assertEqual(v["links"], [])
        self.assertEqual(v["nodes"], {})
        self.assertTrue(v["warnings"])
        self.assertFalse(any(o["links"] for o in v["pages"][0]["objects"]))

    def test_no_accidental_merging_or_cycle(self):
        self.rows.append(dict(self.rows[1], id="up"))
        self.rows[1]["inputs"] = ["up"]
        self.assertEqual(self.read()["links"][0]["chain"], ["d", "up", "f"])
        self.rows[3]["inputs"] = ["d", "f"]
        self.assertIn("循环", self.read()["links"][0]["message"])
        self.rows.append(self.rows[3])
        del self.files[SRC]  # With both copies of the upstream ID excluded, no source is reachable.
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertNotIn("up", v["nodes"])

    def test_version_or_observation_problem_is_visible(self):
        agent = json.loads(self.files["agent.json"])
        agent["name"] = "替换后"
        self.files["agent.json"] = encoded(agent)
        v = self.read()
        self.assertEqual(v["counts"], {"gap": 1})
        self.assertIsNone(v["agent"])
        v = job_trace.report({PPT: self.files[PPT], LOG: b"{broken"}, pptx=PPT, log=LOG)
        self.assertEqual(v["links"], [])
        self.assertIn("第 1 行", v["warnings"][0])

    def test_cannot_read_siblings_or_use_unreferenced_files(self):
        self.rows[0]["source"] = "../私有.csv#A2"
        with self.assertRaises(ValueError):
            self.read()
        del self.files[SRC]
        self.assertEqual(self.read()["counts"], {"gap": 1})
        self.files["无关.csv"] = b"value"
        with self.assertRaises(ValueError):
            self.read()
        for path in ("../a.pptx", "/a.pptx", "C:\\a.pptx", "a/.data/a.pptx"):
            with self.assertRaises(ValueError):
                job_trace.report({path: self.files[PPT]}, pptx=path)

    def test_cli_ignores_unapproved_links(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            write_case(root, self.files, self.rows)
            link = root / "alias.pptx"
            try:
                link.symlink_to(root / PPT)
            except OSError:
                self.skipTest("系统没有创建链接的权限")
            with self.assertRaises(ValueError):
                job_trace.directory(root, pptx=link.name)
