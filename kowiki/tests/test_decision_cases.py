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
from kowiki.agent.authoring import decisions, exercise, reflection, remediation
from kowiki.agent.authoring.session import Session, start
from kowiki.agent.decision_review import verify_review
from kowiki.builder import bridge, decision_loop, repository, runs, service
from kowiki.quality import cli, decision_cases, historical, reassessment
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
        if "本次评测后的主动复盘人" in p:
            return {"leads": ["核对归还和待核的口径"], "queries": [
                QUERY, {"id": "check", "purpose": "复查成品", "ref": "out2@1", "location": "slide:1"}]}
        if "完成评测复盘" in p:
            outcome = {"summary": "仍需确认签收时点", "findings": [
                {"kind": "ask", "title": "归还按哪一天记", "why": "合计一致，归还分配有差异。",
                 "impact": "会影响追查。", "refs": ["C1", "I1", "L1", "V2"],
                 "next": "核对签收时点。", "question": "已发出但尚未签收的物品算归还吗？"},
                {"kind": "revise", "title": "核对凭证", "why": "凭证数量不同。", "impact": "明细差异。",
                 "refs": ["C1"], "next": "核对归还凭证。", "question": ""}]}
            if "priorIssues" in p:
                outcome["recheck"] = {ref: {"state": "remains", "why": "分项仍然有差异", "refs": ["C1"]}
                                      for ref in ("P1", "P2")}
            return outcome
        if "你正在主持一次 DORA" in p:
            data = json.loads(p.splitlines()[-1])
            if data["mode"] != "review" and len(data["conversation"]) == 2:
                return {"question": "如果只有口头签收，还需要补凭证吗？"}
            return {"finding": "只有签收凭证齐全才计入归还。", "pending": ["核对签收日期"], "changes": []}
        if "最小的通用修订" in p:
            return {"summary": "补齐凭证", "pending": [],
                    "fields": [{"owner": "B1", "id": "N1", "type": "string", "unit": "",
                                "label": "签收记录", "description": "实际签收的凭证。"}],
                    "bindings": {"I1": ["H3"], "N1": []},
                    "edits": {
                        "L1": {"text": "只有签收凭证齐全才计入归还。", "reads": ["I1", "N1"],
                               "writes": ["O1", "O2"], "basis": ["E1"]},
                        "A1": {"text": "缺签收凭证时标记待核。", "reads": ["N1"],
                               "writes": ["O2"], "basis": ["E1"]}}}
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

    def test_element_source_confirmation_keeps_purpose_scope_and_delivery(self):
        before = self.state()
        current = self.get()
        sheet = next(v for v in current["docs"].values() if v["use"] == "elements")
        self.assertEqual(sheet["sourceTag"], "")
        self.assertEqual(current["sizes"]["unclassified"], 1)
        self.post("tagKnowledge", key=sheet["id"], tag="历史方案")
        after = self.get()
        self.assertEqual(after["sizes"]["unclassified"], 0)
        self.assertEqual(after["sizes"]["tags"]["历史方案"], current["sizes"]["tags"]["历史方案"] + 1)
        self.assertEqual(after["docs"][sheet["id"]]["use"], "elements")
        self.assertEqual(after["docs"][sheet["id"]]["tagReview"]["by"], self.person.name)
        self.assertEqual(runs.snapshot(before), runs.snapshot(self.state()))
        self.assertEqual(bridge.source_key(before), bridge.source_key(self.state()))
        sources = self.get("graph")["reading"]["reviews"][KEY]["elements"][0]["sources"]
        self.assertIn("历史方案", [v.get("sourceTag") for v in sources])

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
        from kowiki.agent import host

        args.allow_dsh, args.host = False, True
        args.out = self.root / "host.json"
        def exchange(prompt, images, timeout):
            return self.fake(prompt, timeout=timeout)[0].encode()

        with (patch.object(host, "_files", exchange),
              patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter"))):
            cli.execute(args)
        current = json.loads(args.out.read_text())
        self.assertEqual(current["summary"], web["summary"])
        self.assertTrue(all(turn["receipt"]["driver"] == "host"
                            for phase in current["receipts"].values() for turn in phase.values()))
        self.assertEqual(updated["decisionReports"][0]["sourceTags"]["in1@1"], "一线输入")
        prior = self.get("overview")
        self.post("tagKnowledge", key=updated["growth"]["references"]["in1@1"], tag="产品文档")
        self.assertEqual(self.get()["decisionReports"][0]["sourceTags"]["in1@1"], "一线输入")
        self.assertEqual(self.get("overview")["series"], prior["series"])
        self.assertEqual(self.get("decisionReport", key=key), web)
        dashboard = self.get(section="validation")
        self.assertEqual(dashboard["replayOverview"], {"id": key, "prior": None})
        self.assertIsNone(dashboard["scorecard"]["total"])
        self.assertNotIn("replayOverview", updated)
        self.assertFalse(web["businessAccepted"])
        self.assertEqual(web["summary"]["history"]["mismatch"], 2)
        self.assertEqual(web["summary"]["constraints"]["match"], 1)
        card = next(v for v in updated["items"].values() if v.get("functionKind") == "logic")
        self.post("change", key=card["id"], title=card["title"], editAs="wording",
                  body="先核对到期日。", why="补充到期条件")
        self.post("review", key=next(iter(self.get()["changes"])), outcome="merge", why="已核实")
        self.assertFalse(self.get()["decisionReports"][0]["current"])
        self.assertNotIn("replayOverview", self.get(section="validation"))
        with self.assertRaises(ValueError):
            self.get("decisionReport", key=key)
        edited = self.get("graph")["reading"]["reviews"][KEY]
        self.assertEqual(edited["logic"][0]["sources"][0]["kind"], "edit")
        self.assertFalse(edited["logic"][0]["writes"])

    def test_legacy_replay_recovers_baseline_only_from_its_report(self):
        self.post("decisionBenchmark", decision=KEY, case="A", element="跟进", authorized=True)
        expected = self.get("overview")
        state = self.state()
        entry = state["decisionReports"][0]
        report = runs.get_json(self.store, state, entry["report"])
        baseline = entry.pop("baseline")
        score = entry.pop("scopeMetrics")
        entry.pop("measurement")
        report.pop("scopeMetrics", None)

        def save_legacy():
            entry["report"] = runs.put_json(self.store, state, report)
            with self.store.connection() as db:
                repository.save(db, state, self.person, "旧回放摘要")
            self.meta["rev"] = state["rev"]

        save_legacy()
        self.assertEqual(self.get("overview")["series"], expected["series"])
        old = self.get(section="validation")["decisionReports"][0]
        self.assertEqual((old["baseline"], old["scopeMetrics"]), (baseline, score))
        self.assertNotIn("baseline", self.state()["decisionReports"][0])

        report.pop("baseline")
        save_legacy()
        overview = self.get("overview")
        self.assertEqual((overview["series"], overview["missing"]), ([], 1))
        self.assertEqual(self.get(section="validation")["decisionReports"][0]["scopeMetrics"], score)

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

    def assessed(self):
        self.post("decisionBenchmark", decision=KEY, case="A", element="跟进", authorized=True)
        return self.get()["decisionReports"][-1]["id"]

    def talk(self, action, last=None, **data):
        options = {"thread": last["id"], "serial": last["serial"]} if last else {}
        result = service.write(self.store, {**self.meta, **options, "op": "conversation", "action": action,
                                            "authorized": True, **data}, self.person, False, lambda: self.person)
        self.meta["rev"] = result["rev"]
        return self.get("conversation", thread=result["thread"])["thread"]

    def reviewed(self, key, *, answer="只有签收凭证齐全才计入归还。"):
        n = len(self.fake.prompts)
        t = self.talk("interview", focus="decision-" + KEY, benchmark=key, finding=0)
        self.assertEqual(len(self.fake.prompts), n)
        self.assertFalse(t["dora"]["planned"])
        self.assertEqual(t["messages"][0]["text"], "已发出但尚未签收的物品算归还吗？")
        self.assertEqual(self.get()["interviews"][0]["benchmark"], key)
        t = self.talk("send", t, text="要等签收，私人细节不对团队公开。")
        self.assertIn("口头签收", t["messages"][-1]["text"])
        t = self.talk("send", t, text="还要补凭证。")
        self.assertTrue(t["dora"]["finding"])
        self.assertNotIn("私人细节", str(self.get()))
        with self.assertRaises(ValueError):
            self.talk("confirmInterview", t, confirmed=True, finding=answer, resolve=True)
        self.talk("confirmInterview", t, confirmed=True, finding=answer)
        self.assertNotIn("私人细节", str(self.get()))
        self.assertFalse(self.get()["assessmentQuestions"])

    def test_autonomous_investigation_dora_draft_and_pinned_retest(self):
        previous = self.state()
        before = runs.definition(previous)
        self.fake.prompts.clear()
        key = self.assessed()
        original = self.get("decisionReport", key=key)
        audit = self.get("decisionInvestigation", key=key)
        self.assertNotIn("asset", self.get()["decisionReports"][0]["reflection"])
        self.assertEqual(self.get()["assessmentQuestions"][0]["question"], audit["findings"][0]["question"])
        self.assertEqual(audit["verified"]["V2"]["id"], "check")
        self.assertEqual(audit["notes"], {})
        self.assertNotIn("已发出但尚未签收", self.fake.prompts[-1])
        with self.assertRaises(ValueError):
            self.talk("interview", focus="decision-" + KEY, benchmark=key, finding=1)
        with self.assertRaises(ValueError):
            self.post("decisionPropose", authorized=True, key=key)
        self.reviewed(key)
        self.assertEqual(runs.definition(self.state()), before)
        with self.assertRaises(ValueError):
            self.post("decisionPropose", authorized=True, key=key, selected=[0])
        self.post("decisionPropose", key=key, authorized=True)
        first = self.get()["decisionReports"][0]["proposal"]
        sources = self.get("decisionProposalSources", key=key, proposal=first["id"])
        self.assertIn("只有签收凭证齐全", sources["E1"]["quote"])
        self.assertNotIn("私人细节", str(sources))
        self.assertNotIn("thread", sources["E1"])
        self.assertEqual(runs.definition(self.state()), before)
        self.assertNotIn(BLOCK, self.fake.prompts[-1])
        self.assertNotIn("私人细节", self.fake.prompts[-1])
        self.post("decisionReject", key=key, proposal=first["id"], reason="核对签收日期")
        with self.assertRaises(ValueError):
            self.get("decisionProposalSources", key=key, proposal=first["id"])
        self.post("decisionPropose", key=key, authorized=True)
        self.assertIn("核对签收日期", self.fake.prompts[-1])
        approval = self.get()["decisionReports"][0]["proposal"]
        params = {"authorized": True, "confirmed": True, "key": key, "proposal": approval["id"]}
        for changed in ({"confirmed": False}, {"authorized": False}, {"proposal": first["id"]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                self.post("decisionAccept", **{**params, **changed})
        self.assertEqual(runs.definition(self.state()), before)
        with patch.object(dsh, "run", side_effect=ValueError("断线")), self.assertRaisesRegex(ValueError, "断线"):
            self.post("decisionAccept", **params)
        self.assertEqual(runs.definition(self.state()), before)
        self.assertEqual(self.get("decisionReport", key=key), original)
        self.fake.prompts.clear()
        self.post("decisionAccept", **params)
        self.assertNotEqual(runs.definition(self.state()), before)
        detail = self.get()
        self.assertEqual(detail["growth"]["waiting"], previous["growth"]["waiting"])
        self.assertFalse(detail.get("validation"))
        self.assertFalse(detail["decisionReports"][0]["current"])
        self.assertEqual(len(detail["decisionReports"]), 2)
        successor = detail["decisionReports"][-1]
        dashboard = self.get(section="validation")
        self.assertEqual(dashboard["replayOverview"], {"id": successor["id"], "prior": original["scopeMetrics"]})
        self.assertIsNone(dashboard["scorecard"]["decisions"]["coverage"])
        comparison = self.get("decisionComparison", key=successor["id"])
        after = self.get("decisionReport", key=successor["id"])
        review = self.get("decisionInvestigation", key=successor["id"])
        self.assertEqual(review["recheck"]["P1"]["state"], "remains")
        self.assertEqual(review["priorIssues"]["P1"]["question"], audit["findings"][0]["question"])
        self.assertEqual(comparison["unlinked"], [])
        self.assertEqual(comparison["sources"], sources)
        self.assertEqual(original, comparison["prior"])
        self.assertEqual(original["baseline"], after["baseline"])
        self.assertEqual(original["inputs"], after["inputs"])
        self.assertEqual(original["receipts"]["extract"], after["receipts"]["extract"])
        self.assertFalse(after["businessAccepted"])
        self.assertNotEqual(original["agent"], after["agent"])
        self.assertEqual(after["agent"], approval["agent"])
        self.assertIn("签收凭证", self.fake.prompts[0])
        for prompt in self.fake.prompts[:2]:
            for hidden in (BLOCK, "out2@1", "私人细节", "已发出但尚未签收", "expected", "constraints"):
                self.assertNotIn(hidden, prompt)
        self.assertIn("只有签收凭证齐全", self.fake.prompts[-1])
        view = self.get("graph")["reading"]["reviews"][KEY]
        self.assertEqual(view["logic"][0]["sources"][0]["kind"], "interview")
        self.assertEqual(view["inputs"][0]["sources"][0]["quote"], "归还")
        self.assertIn("签收记录", str(view["inputs"]))
        package = agent_host._package_for(self.store, runs.snapshot(self.state()))
        self.assertIn("签收记录", str(package["graph"]))
        self.assertNotIn("out2@1", str(package))
        self.assertNotIn("thread", str(package))
        self.assertEqual(len(detail["assessmentQuestions"]), 1)
        with self.assertRaises(ValueError):
            self.post("decisionAccept", **params)

    def test_reassessment_is_independent_and_matches_command_line(self):
        key = self.assessed()
        s = self.state()
        source = bridge._session(self.store, s)
        bundle = agent_host._package_for(self.store, runs.snapshot(s))
        original = self.get("decisionReport", key=key)
        path = self.root / "candidate.json"
        path.write_text(json.dumps(bundle))
        args = ["decision", "--dir", str(source.path), "--trial", "--agent", str(path),
                "--pin", bundle["digest"], "--decision", KEY, "--case", "A", "--element", "跟进", "--allow-dsh"]
        prior = self.root / "report.json"
        audit = self.root / "audit.json"
        cli.execute(cli.arguments().parse_args([*args, "--out", str(prior), "--reflection-out", str(audit)]))
        self.assertEqual(json.loads(prior.read_text()), original)
        self.assertEqual(json.loads(audit.read_text()), self.get("decisionInvestigation", key=key))
        target = self.root / "retest.json"
        self.fake.prompts.clear()
        cli.execute(cli.arguments().parse_args([*args, "--out", str(target), "--retest-from", str(prior)]))
        self.assertEqual(len(self.fake.prompts), 2)
        result = json.loads(target.read_text())
        self.assertEqual(reassessment.changes(original, result)["changed"], [])
        for changed in ("value", "inputs", "sources", "answer"):
            altered = deepcopy(original)
            if changed == "value":
                altered["cases"][0]["expected"][0]["value"] += 1
            elif changed == "answer":
                altered["answers"]["C1"]["values"]["O1"]["value"] += 1
            else:
                altered[changed] = {}
            with self.subTest(kind=changed), self.assertRaises(ValueError):
                reassessment.replay(bundle, source, altered, self.root / "tamper")
        self.assertEqual(len(self.fake.prompts), 2)

        another = self.root / "second-review.json"
        control = self.root / "fixed.json"
        self.fake.prompts.clear()
        cli.execute(cli.arguments().parse_args([*args, "--out", str(control), "--retest-from", str(prior),
                                                "--fixed-evidence", "--prior-reflection", str(audit),
                                                "--reflection-out", str(another)]))
        self.assertTrue(json.loads(control.read_text())["fixedEvidence"])
        self.assertEqual(json.loads(another.read_text())["recheck"]["P1"]["state"], "remains")
        self.assertEqual(len(self.fake.prompts), 3)
        self.assertNotIn("priorIssues", self.fake.prompts[0])
        self.assertNotIn("priorIssues", self.fake.prompts[1])
        self.assertIn("priorIssues", self.fake.prompts[2])
        interrupted = self.root / "interrupted.json"
        with (patch.object(reassessment, "investigate", side_effect=ValueError("复盘中断")),
              self.assertRaisesRegex(ValueError, "复盘中断")):
            cli.execute(cli.arguments().parse_args([*args, "--out", str(interrupted),
                                                    "--reflection-out", str(self.root / "missing.json")]))
        self.assertEqual(json.loads(interrupted.read_text()), original)
        self.assertFalse((self.root / "missing.json").exists())

    def test_stale_proposal_does_not_overwrite_another_expert(self):
        key = self.assessed()
        self.reviewed(key)
        self.post("decisionPropose", key=key, authorized=True)
        proposal = self.get()["decisionReports"][0]["proposal"]["id"]
        self.reviewed(key, answer="签收凭证应能关联借出单。")
        self.assertTrue(self.get()["decisionReports"][0]["proposal"]["stale"])
        with self.assertRaises(ValueError):
            self.post("decisionAccept", key=key, proposal=proposal, confirmed=True, authorized=True)

    def test_two_experts_can_answer_one_question_without_sharing_transcripts(self):
        key = self.assessed()
        other = Actor("乙", "developer", (TEAM,))
        with patch.object(self, "person", other):
            second = self.talk("interview", focus="decision-" + KEY, benchmark=key, finding=0)
            second = self.talk("send", second, text="乙的私人备注。")
        self.assertFalse(self.get()["interviews"])
        self.reviewed(key)
        self.post("decisionPropose", key=key, authorized=True)
        with patch.object(self, "person", other):
            second = self.talk("send", second, text="需要代签人确认。")
            self.talk("confirmInterview", second, confirmed=True, finding="代签人也可出具凭证。")
        detail = self.get()
        self.assertEqual({n["by"] for n in detail["interviewNotes"]}, {"甲", "乙"})
        self.assertNotIn("乙的私人备注", str(detail))
        self.assertTrue(detail["decisionReports"][0]["proposal"]["stale"])
        self.assertFalse(detail["assessmentQuestions"])
        self.post("decisionPropose", key=key, authorized=True)
        self.assertIn("代签人也可出具凭证", self.fake.prompts[-1])
        self.assertNotIn("乙的私人备注", self.fake.prompts[-1])
        self.assertEqual(self.get()["decisionReports"][0]["proposal"]["unusedNotes"], ["代签人也可出具凭证。"])

    def test_structured_changes_and_evidence_survive_compatible_learning_only(self):
        key = self.assessed()
        self.reviewed(key)
        self.post("decisionPropose", key=key, authorized=True)
        prior = self.state()
        edit = prior["decisionReports"][-1]["proposal"]
        self.post("decisionAccept", key=key, proposal=edit["id"], confirmed=True, authorized=True)
        revised = self.state()
        prepared = deepcopy(prior)
        decision_loop.preserve(revised, prepared)
        self.assertEqual(prepared["items"], revised["items"])
        self.assertEqual(prepared["growth"]["decisionSources"], revised["growth"]["decisionSources"])
        divergence = deepcopy(prior)
        ident = "decision-" + KEY
        divergence["items"][ident]["body"] = "改用月初库存。"
        original = deepcopy(divergence)
        decision_loop.preserve(revised, divergence)
        self.assertEqual(divergence, original)
        self.assertTrue(revised["impacts"][ident]["assessment"])
        self.assertNotIn("why", revised["impacts"][ident])

    def test_reviewed_object_and_relationship_compile_into_the_same_portable_version(self):
        key = self.assessed()
        self.reviewed(key, answer="签收单用单号识别，签收记录须与对应借出单相连。")
        answer = self.fake.answer

        def respond(prompt):
            data = answer(prompt)
            if "最小的通用修订" in prompt:
                data["objects"] = [{"id": "X1", "label": "签收单", "description": "收到物品的凭证。",
                                    "identity": "签收单号", "basis": ["E1"]}]
                data["relations"] = [{"from": "X1", "to": "B1", "label": "核销",
                                      "description": "单据核对一致时核销。", "basis": ["E1"]}]
                data["fields"][0]["owner"] = "X1"
            return data

        with patch.object(self.fake, "answer", side_effect=respond):
            self.post("decisionPropose", key=key, authorized=True)
        p = self.get()["decisionReports"][0]["proposal"]
        self.assertEqual([v["kind"] for v in p["preview"][:2]], ["输入对象", "关系"])
        self.post("decisionAccept", key=key, proposal=p["id"], authorized=True, confirmed=True)
        spec = agent_host._package_for(self.store, runs.snapshot(self.state()))
        self.assertEqual(p["agent"], spec["digest"])
        target = next(k for k, v in spec["graph"]["objects"].items() if v["label"] == "签收单")
        self.assertIn(target, spec["graph"]["decisions"][KEY]["inputs"])
        self.assertIn([target, "核销", "business.loan"], spec["graph"]["relations"])
        self.assertTrue(any(path.startswith(target + ".") for path in
                            spec["graph"]["decisions"][KEY]["review"]["reads"]))
        self.assertNotIn("conversation-", str(spec))
        self.assertTrue(self.get()["decisionReports"][-1]["current"])

    def test_unanswered_trial_preserved_with_one_independent_supplement(self):
        answer = self.fake.answer
        count = 0

        def respond(prompt):
            nonlocal count
            if "上一轮在所有范围" in prompt:
                return {"queries": [{**QUERY, "id": "extra"}], "reason": "补查归还凭证"}
            response = answer(prompt)
            if "逐个范围给出可复核" in prompt:
                count += 1
                if count == 1:
                    response["answers"]["C1"]["values"] = {
                        k: {"value": None, "status": "unknown", "condition": "尚未查询"} for k in ("O1", "O2")}
            return response

        with patch.object(self.fake, "answer", side_effect=respond):
            key = self.assessed()
        before = self.get("decisionReport", key=key)
        after = self.get("decisionSupplement", key=key)
        self.assertEqual(count, 2)
        self.assertTrue(reassessment.inconclusive(before))
        self.assertFalse(reassessment.inconclusive(after))
        self.assertEqual(after["previous"], fingerprint(before))
        self.assertEqual(after["baseline"], before["baseline"])
        self.assertTrue(self.get()["decisionReports"][0]["hasSupplement"])
        for prompt in self.fake.prompts[-2:]:
            for forbidden in ("priorIssues", "findings", BLOCK, "constraints", "expected", "out2@1"):
                self.assertNotIn(forbidden, prompt)
        with self.assertRaises(ValueError):
            self.post("decisionSupplement", key=key, authorized=True)

    def test_recheck_and_preserved_evidence_fail_closed(self):
        key = self.assessed()
        s = self.state()
        report = self.get("decisionReport", key=key)
        audit = self.get("decisionInvestigation", key=key)
        draft = agent_host._package_for(self.store, runs.snapshot(s))
        source = bridge._session(self.store, s)
        altered = deepcopy(report)
        altered["evidence"]["queries"]["summary"]["sql"] = "SELECT [A] FROM T1"
        with self.assertRaisesRegex(ValueError, "无法复现"):
            reassessment.replay(draft, source, altered, self.root / "mutated", fixed_evidence=True)
        with self.assertRaises(ValueError):
            reassessment.replay(draft, source, report, self.root / "again", supplement=True)
        with self.assertRaises(ValueError):
            reflection._check({"summary": "复核", "findings": [], "recheck": {}}, {"C1"}, {"P1": {}})
        evidence = {"E1": {"kind": "interview", "quote": "凭证齐全才算。"}}
        proposal = self.fake.answer("最小的通用修订")
        proposal["edits"]["L1"]["writes"] = ["O1"]
        proposal["edits"]["A1"]["writes"] = ["O1", "O2"]
        with self.assertRaisesRegex(ValueError, "失去全部判断依据"):
            remediation.project(s["items"], draft["graph"], KEY, audit, s["growth"]["decisionSources"][KEY],
                                evidence, remediation.headers(source, "A"), proposal)
        empty = deepcopy(audit)
        empty["definition"]["logic"] = {}
        self.assertCountEqual(reassessment.unlinked(audit, empty, report["outputs"]), ["归还", "待核"])

    def test_provenance_is_scoped_and_never_wipes_another_project(self):
        key = self.assessed()
        s = self.state()
        audit = self.get("decisionInvestigation", key=key)
        src = bridge._session(self.store, s)
        graph = agent_host._package_for(self.store, runs.snapshot(s))["graph"]
        evidence = {"E1": {"kind": "interview", "quote": "要凭证。"}}
        path = audit["definition"]["inputs"]["I1"]["field"]
        proof = s["growth"]["decisionSources"][KEY]
        unrelated = {"ref": "in8@1", "quote": "另一个项目"}
        proof["inputs"][path].append(unrelated)
        self.assertFalse(decision_loop.current(s, s["decisionReports"][0]))
        proof["logic"]["prior"] = [{"audit": "old", "case": "A", "quote": "原复盘 V9，尚无证据。"}]
        scoped = reflection.project_evidence(src, "A", KEY, {KEY: proof})
        self.assertNotIn("另一个项目", str(scoped))
        self.assertNotIn("V9", str(scoped))
        proposal = self.fake.answer("最小的通用修订")
        edited = remediation.project(s["items"], graph, KEY, audit, proof, evidence, remediation.headers(src, "A"),
                                     proposal, input_refs={"in1@1"})
        self.assertIn(unrelated, edited["proof"]["inputs"][path])
        self.assertNotIn("另一个项目", str(edited["preview"]))

    def test_audit_cannot_change_scores_or_invent_a_source(self):
        key = self.assessed()
        audit = self.get("decisionInvestigation", key=key)
        for change in ({"refs": ["V98"]}, {"kind": "score"}, {"question": "第一个？第二个？"}):
            row = {**audit["findings"][0], **change}
            with self.subTest(change=change), self.assertRaises(ValueError):
                reflection._check({"summary": "测试", "findings": [row]}, {"I1", "C1", "L1", "V2"})
        with self.assertRaises(ValueError):
            remediation.support({**audit, "summary": "改了"}, [], [1])
        with self.assertRaises(ValueError):
            self.post("decisionReflect", key=key, authorized=True)

    def test_failed_audit_keeps_result_and_can_resume_without_new_grading(self):
        answer = self.fake.answer
        def fail(prompt):
            if "本次评测后的主动复盘人" in prompt:
                raise ValueError("复盘不可用")
            return answer(prompt)
        with patch.object(self.fake, "answer", side_effect=fail):
            key = self.assessed()
        before = self.get("decisionReport", key=key)
        self.assertEqual(self.get()["decisionReports"][0]["reflection"]["state"], "failed")
        self.assertFalse(self.get()["assessmentQuestions"])
        self.fake.prompts.clear()
        self.post("decisionReflect", key=key, authorized=True)
        self.assertEqual(len(self.fake.prompts), 2)
        self.assertEqual(before, self.get("decisionReport", key=key))
        self.assertEqual(len(self.get()["assessmentQuestions"]), 1)
