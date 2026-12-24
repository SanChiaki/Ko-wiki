"""Synthetic cross-host decision tests. No model service or private fixtures."""

from __future__ import annotations

import base64
import json
import os
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation

from kowiki.agent import dsh
from kowiki.agent.authoring import decisions, exercise
from kowiki.agent.authoring.session import Session, start
from kowiki.agent.decision_review import verify_review
from kowiki.builder import bridge, repository, runs, service
from kowiki.quality import cli, decision_cases, historical
from kowiki.sources import fingerprint
from kowiki.tests.test_growth import HISTORY, QUERY, TABLE, TEAM, Fake
from kowiki.tests.test_native_inputs import binary, grid, page
from kowiki.workspace import agent_host, applications
from kowiki.workspace.store import Actor, Store

KEY = "business.chase"
TITLE = "1-1 月末盘点"
BLOCK = "存量共8件，归还5件，待核3件"
CASE = {"source": "out2@1/slide:1", "title": TITLE, "block": BLOCK,
        "expected": {"O1": {"value": 5, "quote": "归还5件"}, "O2": {"value": 3, "quote": "待核3件"}},
        "constraints": [{"op": "sum", "terms": ["O1", "O2"], "value": 8,
                         "quote": "存量共8件", "why": "同一归还期，已归还和待核覆盖全部借出件。"}]}
FIELDS = decision_cases._fields(KEY, {"results": {
    k: {"label": k, "type": "integer", "unit": "件"} for k in ("returned", "missing")
}})


def fact(n):
    return {"value": n, "status": "fact", "condition": ""}


class Reader(Fake):
    def answer(self, p):
        if "你只负责从历史成品" in p:
            return {"cases": [CASE], "gaps": []}
        if "只回放一项决策" in p:
            return {"queries": [QUERY]}
        if "逐个范围给出可复核" in p:
            return {"answers": {"C1": {"used": ["summary"], "reason": "核对借出和归还。",
                                       "values": {"O1": fact(4), "O2": fact(4)}}}}
        reply = super().answer(p)
        if "归纳需要业务权衡" in p:
            reply["decisions"][0]["fields"] = {"returned": ["归还", "integer", "件"],
                                                "missing": ["待核", "integer", "件"]}
        if "专家审阅索引" in p:
            review = reply["reviews"][0]
            review["elements"] = [{"name": "跟进", "group": "归还管理",
                                   "results": ["O1", "O2"],
                                   "groupSource": "ref1@1/line:1", "source": "ref1@1/line:2"},
                                  {"name": "待核登记", "group": "归还管理", "results": ["O2"]}]
            review["logic"]["L1"].update(writes=["O1", "O2"])
        return reply


class Comparison(unittest.TestCase):
    def parse(self, row, **kwargs):
        page = TITLE + "\n" + kwargs.get("block", BLOCK)
        return historical.parse({"cases": [row], "gaps": []}, {CASE["source"]: page},
                                kwargs.get("limits", {}), kwargs.get("fields", FIELDS))[0][0]

    def test_native_headers_and_limits_exclude_checklist_and_held_out_pages(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        slides = Presentation()
        grid(page(slides), [["单号", "借出"], ["L1", "4"]])
        source = root / "清单.pptx"
        source.write_bytes(binary(slides))
        out, ref, topics = root / "成品.txt", root / "要求.txt", root / "关注项.txt"
        out.write_text("月末盘点\n未开放的历史答案\n")
        ref.write_text("本期最多6件")
        topics.write_text("示范字段：最多100件")
        folder = root / "learn"
        start(folder, "核对库存", [source], [out], references=[ref], elements=[topics], hold=["out1@1/line:2"])
        session = Session(folder)
        _, index = decisions.evidence_index(session)
        header = next(v for v in index.values() if v["quote"] == "借出")
        self.assertRegex(header["location"], r"^slide:1/table:\d+/R1C2$")
        self.assertEqual(header["present"], 1)
        self.assertNotIn("未开放", str(index))
        self.assertNotIn("示范字段", str(index))
        _, _, history, limits = decision_cases._select(session, None)
        self.assertEqual(limits, {"ref1@1/line:1": "本期最多6件"})
        self.assertEqual(history, {"out1@1/line:1": "月末盘点"})

    def test_independent_totals_and_bounds(self):
        fields = {k: {**spec, "unit": ""} for k, spec in FIELDS.items()}
        with self.assertRaisesRegex(ValueError, "计量单位"):
            self.parse(CASE, fields=fields)
        v = deepcopy(CASE)
        v["constraints"].append({"op": "atMost", "terms": ["O1"], "value": 6, "source": "ref2@1/line:1",
                                 "quote": "最多6件", "why": "适用本次盘点"})
        parsed = self.parse(v, limits={"ref2@1/line:1": "本期最多6件"})
        parsed.update(scope="C1")
        rows, stats = decision_cases.compare([parsed], {"C1": {"values": {"O1": fact(7), "O2": fact(1)}}})
        self.assertEqual(stats["history"]["mismatch"], 2)
        self.assertEqual([v["status"] for v in rows[0]["constraints"]], ["match", "mismatch"])
        for bad in ("不到6件", "至少6件", "最多60件"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.parse(v, limits={"ref2@1/line:1": bad})
        v["constraints"][-1]["quote"] = "核实可用6"
        self.parse(v, limits={"ref2@1/line:1": "已核实可用6件"})
        for bad in ("尚未核实可用6件", "待核实可用6件", "已核实可用6%", "核实可用6,000件", "核实可用6e2件"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.parse(v, limits={"ref2@1/line:1": bad})

    def test_query_planning_focus_keeps_unbound_checks_and_scoped_rules(self):
        row = {
            "functions": [{"kind": "logic", "statement": "先核实。核对归还。登记遗失。"}],
            "review": {"rules": {
                fingerprint("核对归还。"): {"writes": [FIELDS["O1"]["field"]]},
                fingerprint("登记遗失。"): {"writes": [FIELDS["O2"]["field"]]},
            }},
        }
        self.assertEqual(exercise._logic(row, {"O1": FIELDS["O1"]}), ["先核实。", "核对归还。"])
        self.assertEqual(exercise._logic(row, FIELDS), ["先核实。", "核对归还。", "登记遗失。"])

    def test_complete_grouped_queries_fit_and_larger_previews_disclose_truncation(self):
        row = {"purpose": "按条件汇总", "sql": "SELECT state FROM T1",
               "columns": ["state"], "rows": [[n] for n in range(70)], "complete": True}
        facts = exercise.visible_facts({"q": row})["q"]
        self.assertEqual(facts["rows"][-1], [69])
        self.assertFalse(facts["truncated"])
        row["rows"] = [["x" * 5000]] * 70
        facts = exercise.visible_facts({"q": row})["q"]
        self.assertLess(len(facts["rows"]), 70)
        self.assertTrue(facts["truncated"])

    def test_missing_conditional_and_clashing_history_are_not_matches(self):
        a = self.parse(CASE)
        b = deepcopy(a)
        b.update(title="1-2 月末盘点", source="out2@1/slide:2")
        b["expected"]["O1"]["value"] = 4
        self.assertEqual(decision_cases._scopes([a, b]), {"C1": "月末盘点"})
        maybe = {**fact(3), "status": "conditional", "condition": "未到期件除外"}
        _, stats = decision_cases.compare([a, b], {"C1": {"values": {"O2": maybe}}})
        self.assertEqual(stats["history"], {"total": 4, "conditionalMatch": 2, "conflict": 2})
        self.assertEqual(stats["constraints"], {"total": 2, "unknown": 2})

    def test_total_heading_not_a_standalone_answer(self):
        fields = {**FIELDS, "O3": {"label": "状态", "type": "string", "unit": ""}}
        v = deepcopy(CASE)
        v["expected"]["O3"] = {"value": "存量", "quote": "存量共8件"}
        result = self.parse(v, fields=fields)
        self.assertEqual(set(result["expected"]), {"O1", "O2"})
        self.assertEqual(result["contextOnly"], [{"key": "O3", "quote": "存量共8件"}])
        v["expected"]["O3"]["value"] = "全部已还"
        with self.assertRaises(ValueError):
            self.parse(v, fields=fields)
        v["expected"]["O3"] = {"value": "归还", "quote": "归还5件"}
        self.assertEqual(set(self.parse(v, fields=fields)["expected"]), {"O1", "O2"})
        v["expected"]["O3"] = {"value": "尚未结案", "quote": "尚未结案"}
        v["block"] = BLOCK + "，尚未结案"
        self.assertIn("O3", self.parse(v, block=v["block"], fields=fields)["expected"])

    def test_bad_sources_total_from_result_mixed_units_and_fabricated_values(self):
        for kind in ("source", "units", "terms", "value", "leak", "circular", "quote", "truncated", "calculated"):
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                row, fields = deepcopy(CASE), deepcopy(FIELDS)
                rule = row["constraints"][0]
                if kind == "source":
                    row["source"] = "out2@1/slide:2"
                if kind == "units":
                    fields["O2"]["unit"] = "箱"
                if kind == "terms":
                    rule["terms"] = ["O1", "O1"]
                if kind == "value":
                    row["expected"]["O1"]["value"] = 1
                if kind == "leak":
                    row["title"] = BLOCK
                if kind == "circular":
                    rule.update(value=5, quote="归还5件")
                if kind == "quote":
                    rule["quote"] = "总数8"
                if kind == "calculated":
                    rule.update(value=8, quote="归还5件，待核3件")
                self.parse(row, block=BLOCK.replace("8", "80") if kind == "truncated" else BLOCK, fields=fields)


class DecisionHosts(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.store = Store(self.root / "workspace")
        self.person = Actor("甲", "developer", (TEAM,))
        self.enterContext(applications.Registry(examples=False).activate())
        self.enterContext(patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM}))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.fake = Reader()
        self.enterContext(patch.object(dsh, "run", self.fake))
        self.meta = {}
        self.post("create", mode="grow", team=TEAM, name="借还")
        self.post("contract", deliver="租约核对")
        doc = Presentation()
        page(doc, TITLE + "\n" + BLOCK)
        for name, use, raw in [("清单.csv", "pastIn", TABLE.encode()), ("承诺.txt", "pastOut", HISTORY.encode()),
                               ("盘点.pptx", "pastOut", binary(doc)), ("范围.txt", "elements", "归还管理\n跟进".encode())]:
            self.post("upload", name=name, use=use, case="A", scope="全体", authorized=True, edition="v1",
                      data=base64.b64encode(raw).decode())
        for _ in range(7):
            self.post("grow", authorized=True)

    def post(self, op, **kw):
        result = service.write(self.store, {**self.meta, "op": op, **kw}, self.person, False, lambda: self.person)
        self.meta = {k: result[k] for k in ("id", "rev")}

    def get(self, op="detail", **kw):
        return service.get(self.store, {"op": op, **self.meta, **kw}, self.person, False)

    def state(self):
        with self.store.connection() as db:
            return repository.load(db, self.meta["id"], self.person, False)

    def test_sources_in_review_and_same_report_in_both_hosts(self):
        graph = self.get("graph")
        view = graph["reading"]["reviews"][KEY]
        self.assertEqual(view["elements"][0]["sources"][1]["location"], "line:2")
        self.assertEqual(view["inputs"][0]["sources"][0]["quote"], "借出")
        origin = view["inputs"][0]["sources"][0]
        doc = self.get()["growth"]["references"][origin["ref"]]
        row = self.get("source", key=doc, query="错误位置", location=origin["location"])
        self.assertEqual([r["where"] for r in row["rows"]], [origin["location"]])
        self.assertEqual(row["rows"][0]["value"], origin["quote"])
        self.assertEqual(view["logic"][0]["sources"][0]["kind"], "history")
        self.assertEqual({k["field"] for k in view["outputs"]}, set(view["logic"][0]["writes"]))
        s = self.state()
        self.assertTrue(s["growth"]["waiting"])
        source = bridge._session(self.store, s)
        with self.assertRaises(ValueError):
            decisions._elements(source, [{"name": "杜撰", "group": "归还", "source": "ref1@1/line:2"}])
        with self.assertRaises(ValueError):
            decisions._elements(source, [{"name": "跟进", "group": "归还"}] * 2)
        self.assertFalse(view["elements"][1]["listed"])
        self.assertEqual(view["elements"][1]["results"], [KEY + ".missing"])
        bundle = agent_host._package_for(self.store, runs.snapshot(s))
        for raw in (BLOCK, "封存金标", "ref1@1", "out2@1", "承诺.txt"):
            self.assertNotIn(raw, json.dumps(bundle, ensure_ascii=False))
        target = self.root / "trial.json"
        target.write_text(json.dumps(bundle))
        report = self.root / "result.json"
        args = cli.arguments().parse_args(["decision", "--dir", str(source.path), "--trial", "--agent", str(target),
                                           "--out", str(report), "--pin", bundle["digest"], "--decision", KEY,
                                           "--case", "A", "--element", "跟进", "--allow-dsh"])
        self.fake.prompts.clear()
        cli.execute(args)
        self.assertEqual(len(self.fake.prompts), 3)
        extract, ask, answer = self.fake.prompts
        self.assertNotIn("证据不足时待核", extract)
        self.assertNotIn("归还管理", extract)
        survey = json.loads(ask.split("\n材料\n", 1)[1])
        self.assertEqual(survey["subject"], "跟进")
        self.assertEqual(survey["scopes"], {"C1": "月末盘点"})
        self.assertNotIn("definitions", survey)
        self.assertNotIn("guidance", survey)
        for prompt in (ask, answer):
            self.assertIn("月末盘点", prompt)
            self.assertIn("证据不足时待核", prompt)
            for raw in ("存量共8件", "封存金标", "out2@1", "1-1 月末盘点", "expected", "constraints"):
                self.assertNotIn(raw, prompt)
        self.post("decisionBenchmark", decision=KEY, case="A", element="跟进", authorized=True)
        updated = self.get()
        self.assertEqual(s["growth"]["waiting"], updated["growth"]["waiting"])
        self.assertFalse(updated.get("validation"))
        key = updated["decisionReports"][0]["id"]
        web = self.get("decisionReport", key=key)
        self.assertEqual(json.loads(report.read_text()), web)
        self.assertFalse(web["businessAccepted"])
        self.assertEqual(web["summary"]["history"]["mismatch"], 2)
        self.assertEqual(web["summary"]["constraints"]["match"], 1)
        card = next(v for v in updated["items"].values() if v.get("functionKind") == "logic")
        self.post("change", key=card["id"], title=card["title"], editAs="wording",
                  body="先核对到期日。", why="补充到期条件")
        self.post("review", key=next(iter(self.get()["changes"])), outcome="merge", why="已核实")
        self.assertFalse(self.get()["decisionReports"][0]["current"])
        with self.assertRaises(ValueError):
            self.get("decisionReport", key=key)
        edited = self.get("graph")["reading"]["reviews"][KEY]
        self.assertEqual(edited["logic"][0]["sources"][0]["kind"], "edit")
        self.assertFalse(edited["logic"][0]["writes"])

    def test_protection(self):
        for decision, case, authorized in [(KEY, "A", False), ("unknown", "A", True), (KEY, "other", True)]:
            with self.assertRaises(ValueError):
                self.post("decisionBenchmark", decision=decision, case=case, authorized=authorized)
        with patch.object(dsh, "run", side_effect=ValueError("模型离线")), self.assertRaisesRegex(ValueError, "模型离线"):
            self.post("decisionBenchmark", decision=KEY, case="A", authorized=True)
        self.assertFalse(self.state().get("decisionReports"))

    def test_empty_reference_does_not_manufacture_answers(self):
        self.fake.prompts.clear()
        with patch.object(self.fake, "answer", return_value={"cases": [], "gaps": ["没有可独立核验的标题"]}):
            self.post("decisionBenchmark", decision=KEY, case="A", authorized=True)
        self.assertEqual(len(self.fake.prompts), 1)
        report = self.get("decisionReport", key=self.get()["decisionReports"][0]["id"])
        self.assertFalse(report["businessAccepted"])
        self.assertEqual(report["summary"]["history"], {"total": 0})
        self.assertEqual(report["summary"]["constraints"], {"total": 0})
        self.assertEqual(report["answers"], {})
        self.assertIn("没有可独立核验的标题", report["gaps"])

    def test_portable_review_cannot_claim_other_results_or_embed_private_passages(self):
        graph = agent_host._package_for(self.store, runs.snapshot(self.state()))["graph"]
        verify_review(graph)
        for bad in ("private", "foreign", "unbound"):
            changed = deepcopy(graph)
            review = changed["decisions"][KEY]["review"]
            if bad == "private":
                review["elements"][0]["sources"] = [BLOCK]
            if bad == "foreign":
                review["elements"][0]["results"].append("other.decision.amount")
            if bad == "unbound":
                next(iter(review["rules"].values()))["reads"].append("other.subject.amount")
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                verify_review(changed)
