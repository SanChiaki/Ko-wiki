"""The whole independent project goes in with one form. Its questions carry no suggested answers."""

import json
import unittest
from unittest.mock import patch

from kowiki.builder import service, session_tools
from kowiki.quality import rubric
from kowiki.tests import wiki_fixture as fixture
from kowiki.tests import test_recheck as signing

INPUT = "站点,需求根数,现有根数,环境\nV站,9,5,沿海\n"
RUBRIC = [
    {"page": "1", "element": "note", "op": "pending", "critical": True, "label": "缺证明不能断定数量"},
    {"page": "1", "op": "contains", "expected": "需求 9 根", "label": "需求数量"},
]
PROBES = [
    {"label": "站点", "kind": "object", "object": "business.site"},
    {"label": "读取站点", "kind": "link", "start": fixture.DECISION, "end": "business.site", "role": "input"},
    {"label": "问题归属", "kind": "question", "question": "business.need-1", "object": fixture.DECISION},
    *({"label": "回放" + str(v), "kind": "behavior", "object": fixture.DECISION, "input": {"business.site.qty": v},
       "result": fixture.DECISION + "/state", "expected": e} for v, e in [(9, "有条件"), (None, "待补证")]),
]


class Acceptance(fixture.Workshop):
    ready, sign = signing.Recheck.signed_trial, signing.Recheck.sign

    def exam(self, **changed):
        return {"case": "V", "inputs": [{"name": "独立输入.csv", "data": fixture.encoded(INPUT)}],
                "reference": {"name": "独立预期.pptx", "data": fixture.encoded(fixture.reference())},
                "rubric": RUBRIC, "probes": PROBES, **changed}

    def outline(self):
        return service.get(self.store, {"op": "exam", "id": self.meta["id"]}, self.assessor, False)

    def test_one_form_registers_everything_and_reaches_the_same_gate(self):
        self.ready()
        self.assertEqual(self.outline()["have"], {"blind": [], "gold": [], "rubric": [], "probes": []})
        self.audit("exam", **self.exam())
        s = self.load()
        self.assertEqual(sorted(d["use"] for d in s["docs"].values() if d["use"] in ("blind", "gold", "rubric", "probes")),
                         ["blind", "gold", "probes", "rubric"])
        self.audit("validate", scope="V", independent=True, consent=True)
        self.assertFalse(self.load()["validation"]["passed"])
        self.sign()
        self.assertEqual(self.load()["witness"]["by"], self.assessor.name)

    def test_the_outline_offers_every_object_and_no_current_answer(self):
        self.ready()
        outline = self.outline()
        self.assertEqual({o["id"] for o in outline["objects"]}, {"business.site", "business.plan"})
        self.assertEqual(outline["questions"], [{"id": "business.need-1", "label": "电源线改造"}])
        text = json.dumps(outline, ensure_ascii=False)
        for answer in ("缺检测、许可或适用依据", "利旧待核", "需求 8 根"):
            self.assertNotIn(answer, text)
        self.audit("exam", **self.exam())
        text = json.dumps(self.outline(), ensure_ascii=False)
        self.assertNotIn("需求 9 根", text)
        self.assertIn("独立预期.pptx", text)

    def test_a_conversation_tool_never_reaches_what_one_form_sealed(self):
        self.ready()
        self.audit("exam", **self.exam())
        self.audit("validate", scope="V", independent=True, consent=True)
        self.sign()
        docs = self.load()["docs"]
        sealed = {k for k, d in docs.items() if d["use"] in ("blind", "gold", "rubric", "probes")}
        self.assertEqual(len(sealed), 4)
        secrets = {*sealed, *(docs[k]["name"] for k in sealed), "需求 9 根", "缺证明不能断定数量", "回放None"}
        for kind in ("ontology", "learning"):
            grant = session_tools.Grant(self.store, self.expert, False, self.meta["id"], "talk-1", kind=kind,
                                        standing=lambda: self.expert, quotes=list)
            shown = [grant.call(name, {}) for name in grant.names if name.startswith("read_") or name == "learning_status"]
            shown += [grant.call("read_source", {"document": d["id"]}) for d in grant.call("read_source", {})["documents"]]
            text = json.dumps(shown, ensure_ascii=False)
            self.assertIn("需求 8 根", text)
            for secret in secrets:
                self.assertNotIn(secret, text)
            for key in sealed:
                with self.subTest(kind=kind, use=docs[key]["use"]), self.assertRaisesRegex(ValueError, "不在本次授权范围"):
                    grant.call("read_source", {"document": key})

    def test_a_rejected_part_leaves_nothing_behind(self):
        self.ready()
        before = self.load()
        for words, changed in [
            ("还缺：参考交付件", {"reference": None}),
            ("还缺：本体验收用例", {"probes": []}),
            ("请至少指定一项交付关键项", {"rubric": [{**r, "critical": False} for r in RUBRIC]}),
            ("请至少指定一项交付关键项", {"rubric": {"name": "要素表.xlsx", "data": fixture.encoded(
                rubric.workbook(rubric.parse_rows({"tables": {"要素表": [rubric.COLUMNS, *[
                    [{**r, "critical": "否"}.get(k) for k in rubric.FIELDS] for r in RUBRIC]]}})))}}),
            ("用例不得指定判读记录", {"probes": [{**PROBES[0], "pass": True}]}),
            ("独立项目不能与学习或试做范围相同", {"case": next(d["case"] for d in before["docs"].values() if d["case"])}),
        ]:
            with self.subTest(words), self.assertRaisesRegex(ValueError, words), patch.object(
                    fixture, "task", side_effect=AssertionError("登记时不能调用模型")):
                self.audit("exam", **self.exam(**changed))
            self.assertEqual(self.load(), before)

    def test_an_exam_without_a_key_item_is_refused_before_the_model_runs(self):
        """The four files can still be registered one by one, so the assessment checks them first as well."""
        self.ready()
        self.assessment_inputs()
        s = self.load()
        old = next(d["id"] for d in s["docs"].values() if d["use"] == "rubric")
        self.audit("retire", key=old, why="换一份")
        self.audit("criteria", use="rubric", rows=[{**r, "critical": False} for r in RUBRIC])
        with self.assertRaisesRegex(ValueError, "请至少指定一项交付关键项"), patch.object(
                fixture, "task", side_effect=AssertionError("检查资料时不能调用模型")):
            self.audit("validate", scope="V", independent=True, consent=True)

    def test_only_the_missing_part_is_needed_later(self):
        self.ready()
        self.audit("upload", use="gold", name="独立预期.pptx", data=fixture.encoded(fixture.reference()))
        with self.assertRaisesRegex(ValueError, "已登记"):
            self.audit("exam", **self.exam())
        self.audit("exam", **self.exam(reference=None))
        self.audit("exam", rubric=RUBRIC[:1])
        self.assertEqual(self.outline()["have"]["rubric"], ["交付要素表 · 网页编制.xlsx"])

    def history(self, case="B", text="站点,需求根数,现有根数,环境\nB站,7,2,沿海\n"):
        return {"case": case, "edition": "v1", "authorized": True,
                "inputs": [{"name": "追加清单.csv", "data": fixture.encoded(text)}],
                "outputs": [{"name": "追加成品.pptx", "data": fixture.encoded(fixture.reference(parts=fixture.PARTS))}]}

    def test_a_project_held_out_with_one_form_cannot_be_taught_afterwards(self):
        self.ready()
        page = self.history(case="V-2", text="站点,需求根数,现有根数,环境\nV-2,7,2,沿海\n")
        self.audit("exam", **self.exam(case="V-2"))
        before = self.load()
        for words, body in [("已用作独立验收", page), ("出现了独立验收项目的编号", {**page, "case": "B"})]:
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                self.edit("addCase", **body)
        self.assertEqual(self.load(), before)

    def test_a_taught_project_cannot_be_held_out_with_one_form(self):
        self.ready()
        self.edit("addCase", **self.history(case="B", text="站点,需求根数,现有根数,环境\nV-2,7,2,沿海\n"))
        before = self.load()
        for words, case in [("不能与学习或试做范围相同", "B"), ("已出现在历史输入、历史交付件或试做资料中", "V-2")]:
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                self.audit("exam", **self.exam(case=case))
        self.assertEqual(self.load(), before)


def load_tests(loader, _tests, _pattern):
    """The fixture carries tests of its own. Run only the ones defined here."""
    return unittest.TestSuite(Acceptance(name) for name in vars(Acceptance) if name.startswith("test_"))
