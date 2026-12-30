"""The whole independent project goes in with one form. Its questions carry no suggested answers."""

import json
import unittest

from kowiki.builder import service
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

    def test_a_rejected_part_leaves_nothing_behind(self):
        self.ready()
        before = self.load()
        for words, changed in [
            ("还缺：参考交付件", {"reference": None}),
            ("还缺：本体验收用例", {"probes": []}),
            ("用例不得指定判读记录", {"probes": [{**PROBES[0], "pass": True}]}),
            ("独立项目不能与学习或试做范围相同", {"case": next(d["case"] for d in before["docs"].values() if d["case"])}),
        ]:
            with self.subTest(words), self.assertRaisesRegex(ValueError, words):
                self.audit("exam", **self.exam(**changed))
            self.assertEqual(self.load()["docs"], before["docs"])

    def test_only_the_missing_part_is_needed_later(self):
        self.ready()
        self.audit("upload", use="gold", name="独立预期.pptx", data=fixture.encoded(fixture.reference()))
        with self.assertRaisesRegex(ValueError, "已登记"):
            self.audit("exam", **self.exam())
        self.audit("exam", **self.exam(reference=None))
        self.audit("exam", rubric=RUBRIC[:1])
        self.assertEqual(self.outline()["have"]["rubric"], ["交付要素表 · 网页编制.xlsx"])


def load_tests(loader, _tests, _pattern):
    """The fixture carries tests of its own. Run only the ones defined here."""
    return unittest.TestSuite(Acceptance(name) for name in vars(Acceptance) if name.startswith("test_"))
