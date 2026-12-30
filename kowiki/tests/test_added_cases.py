"""A later historical project is compared with a finished study. Synthetic data and scripted replies only."""

from __future__ import annotations

import base64
import json
import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation

from kowiki.agent import host
from kowiki.agent.authoring.__main__ import main as authoring
from kowiki.builder import added_cases, bridge, definitions, materials, runs, service
from kowiki.quality import cli, reassessment
from kowiki.sources import fingerprint
from kowiki.tests import test_decision_cases as decision
from kowiki.tests.test_evolution_learning import Learner
from kowiki.tests.test_growth import TABLE
from kowiki.tests.test_native_inputs import binary, page
from kowiki.workspace import agent_host

LATER = "存量共6件，归还4件，待核2件"
SHORT = "存量共6件，归还4件"  # Says nothing about the open ones.
EXTRA = "逾期超过三十天的另发催收函"
AREAS = "甲乙丙丁戊己庚辛壬"


def encoded(raw):
    return base64.b64encode(raw).decode()


def delivery(block=LATER, extra=EXTRA):
    deck = Presentation()
    page(deck, decision.TITLE + "\n" + block + "\n" + extra)
    return binary(deck)


class Reader(Learner):
    """The second project is read from its own delivery, so its history differs from the first one."""

    uncovered = True
    results = (5, 3)
    values = None  # Complete answers by scope, for results that carry a condition.
    partial = False  # The delivery only states the first result.
    silent = False  # The delivery states none of them.
    repeated = 1
    queries = used = reason = None  # What a replay reads, which of it an answer cites, and how it is explained.

    def answer(self, p):
        if "你只负责从历史成品" in p:
            shown = json.loads(self.prompts[-1].split("\n材料\n")[1])["history"]
            source, text = next((k, v) for k, v in shown.items() if "存量共" in v)
            if AREAS[0] + "区盘点" in text:
                return {"cases": [{"source": source, "title": f"{a}区盘点", "block": f"{a}存量共6件，{a}归还4件，{a}待核2件",
                                   "expected": {"O1": {"value": 4, "quote": f"{a}归还4件"},
                                                "O2": {"value": 2, "quote": f"{a}待核2件"}},
                                   "constraints": [{**decision.CASE["constraints"][0], "value": 6,
                                                    "quote": f"{a}存量共6件"}]} for a in AREAS], "gaps": []}
            total, back, left = (6, 4, 2) if SHORT in text else (8, 5, 3)
            block = LATER if LATER in text else decision.BLOCK
            if self.silent:
                return {"cases": [], "gaps": ["没有写到这项判断的结果"]}
            if self.partial:
                return {"cases": [{**decision.CASE, "source": source, "constraints": [],
                                   "block": f"存量共{total}件，归还{back}件",
                                   "expected": {"O1": {"value": back, "quote": f"归还{back}件"}}}], "gaps": []}
            return {"cases": [{**decision.CASE, "source": source, "block": block,
                               "expected": {"O1": {"value": back, "quote": f"归还{back}件"},
                                            "O2": {"value": left, "quote": f"待核{left}件"}},
                               "constraints": [{**decision.CASE["constraints"][0], "value": total,
                                                "quote": f"存量共{total}件"}]}], "gaps": []}
        if "找出它写到了、而现有定义完全没有提到" in p:
            shown = json.loads(self.prompts[-1].split("\n材料\n")[1])["delivery"]
            hit = next((k for k, v in shown.items() if EXTRA in v), None)
            return {"missing": [{"kind": "rule", "title": "逾期催收的发函条件" + (str(n) if n else ""), "source": hit,
                                 "quote": EXTRA, "why": "现有判断没有提到催收函"} for n in range(self.repeated)]
                    if hit and self.uncovered else []}
        if "只回放一项决策" in p and self.queries:
            return {"queries": self.queries}
        reply = super().answer(p)
        if "本次评测后的主动复盘人" in p and (later := re.search(r"out[3-9]@1", self.prompts[-1])):
            reply["queries"][1]["ref"] = later[0]
        if "逐个范围给出可复核" in p:
            answer = reply["answers"]["C1"]
            answer.update({k: v for k, v in (("used", self.used), ("reason", self.reason)) if v})
            plain = {"C1": {f"O{i}": decision.fact(n) for i, n in enumerate(self.results, 1)}}
            reply["answers"] = {scope: {**answer, "values": v} for scope, v in (self.values or plain).items()}
        return reply


class Finished(unittest.TestCase):
    """A completed study with one project and one confirmed interview."""

    def setUp(self):
        f = self.f = decision.DecisionHosts()
        self.addCleanup(f.doCleanups)
        with patch.object(decision, "Reader", Reader):
            f.setUp()
        f.post("replyGrowth", key="chase", fields={k: "签收凭证必须留存" for k in "DORA"})
        f.post("grow", authorized=True)
        self.store = f.store

    def study_files(self):
        root = bridge.folder_for(self.store, self.f.state())
        return {str(p.relative_to(root)): fingerprint(p.read_bytes().hex()) for p in root.rglob("*") if p.is_file()}

    def add(self, case="B", **options):
        body = {"case": case, "edition": "v1", "scope": "第二批", "authorized": True,
                "inputs": [{"name": "清单B.csv", "data": encoded(TABLE.replace("R1", "K7").encode())}],
                "outputs": [{"name": "盘点B.pptx", "data": encoded(delivery())}], **options}
        self.f.post("addCase", **body)
        return self.f.get()["addedCases"][-1]

    def compare(self, case, **options):
        for _ in range(9):
            self.f.post("compareCase", key=case["id"], authorized=True, **options)
            options = {}
            case = next(c for c in self.f.get()["addedCases"] if c["id"] == case["id"])
            if case["compared"]:
                return case
        self.fail("对照没有结束")


class AddedCases(Finished):
    def test_second_project_yields_differences_without_touching_the_first_study(self):
        f = self.f
        before, files = f.state(), self.study_files()
        definition = agent_host._package_for(self.store, runs.snapshot(before))
        case = self.add()
        after = f.state()
        for key in ("items", "growth", "studies", "changes"):
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(bridge.source_key(before), bridge.source_key(after))
        self.assertEqual(runs.definition(before), runs.definition(after))
        self.assertEqual(runs.authoring(before), runs.authoring(after))
        self.assertIn("还没有对照完", str(f.get()["gates"]["steps"][2]["missing"]))
        self.assertTrue(f.get()["gates"]["canRunTrial"])
        case = self.compare(case)
        self.assertEqual({r["kind"] for r in case["rows"]}, {"difference", "uncovered"})
        diff = next(r for r in case["rows"] if r["kind"] == "difference")
        self.assertEqual({(d["expected"], d["actual"]) for d in diff["differences"] if d["kind"] == "result"},
                         {(4, 5), (2, 3)})
        gap = next(r for r in case["rows"] if r["kind"] == "uncovered")
        self.assertEqual((gap["quote"], f.state()["docs"][gap["document"]]["name"]), (EXTRA, "盘点B.pptx"))
        after = f.state()
        for key in ("items", "growth", "studies", "changes"):
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(files, self.study_files())
        package = agent_host._package_for(self.store, runs.snapshot(after))
        self.assertEqual(definition["graph"], package["graph"])
        for private in (LATER, EXTRA, "盘点B"):
            self.assertNotIn(private, json.dumps(package, ensure_ascii=False))
        # Only the delivered file joins the guards, so an old report still belongs to the same definition.
        self.assertNotEqual(definition["digest"], package["digest"])
        self.assertIn(definition["digest"], list(bridge.replayed_agents(self.store, after)))

    def test_never_shares_a_project_with_independent_acceptance(self):
        f = self.f
        blind = "租约,借出,归还\nZ1,7,2\n".encode()
        f.post("upload", name="独立.csv", use="blind", case="C", scope="C", edition="v1", data=encoded(blind))
        for options, message in (
            ({"case": "C"}, "独立验收"),
            ({"inputs": [{"name": "换名.csv", "data": encoded(blind)}]}, "独立验收"),
            ({"outputs": [{"name": "说明.txt", "data": encoded("C 项目借出7件".encode())}]}, "独立验收"),
            ({"case": "A"}, "同名"), ({"authorized": False}, "获准"), ({"inputs": []}, "原始输入"),
            ({"outputs": [{"name": "旧稿.pptx", "data": encoded(self.original())}]}, "已经登记"),
        ):
            with self.subTest(options=list(options)), self.assertRaisesRegex(ValueError, message):
                self.add(**options)
        self.assertNotIn("addedCases", f.state())
        case = self.add()
        for options in ({"use": "blind", "case": "B", "data": encoded(b"a,b\n1,2\n"), "name": "另一份.csv"},
                        {"use": "gold", "case": "C", "data": encoded(delivery()), "name": "预期.pptx"}):
            with self.subTest(options=options["use"]), self.assertRaises(ValueError):
                f.post("upload", scope="B", edition="v1", **options)
        f.post("dropCase", key=case["id"], why="登记错了批次")
        self.assertFalse(f.get().get("addedCases"))
        with self.assertRaises(ValueError):
            f.post("upload", name="预期.pptx", use="gold", case="C", scope="C", edition="v1", data=encoded(delivery()))

    def test_a_sealed_project_and_a_later_case_exclude_each_other_in_either_order(self):
        f = self.f
        blind = {"name": "独立.csv", "use": "blind", "case": "V", "scope": "V", "edition": "v1",
                 "data": encoded("租约,借出,归还\nZ1,7,2\n".encode())}
        case = {"case": "B", "edition": "v1", "scope": "第二批", "authorized": True,
                "inputs": [{"name": "清单B.csv", "data": encoded(TABLE.replace("R1", "K7").encode())}],
                "outputs": [{"name": "盘点B.pptx", "data": encoded(delivery(extra="V 项目有现有电源线 5 根"))}]}
        opened = dict(f.meta)

        def stale(op, **body):
            """Submit from a page that was opened before the other registration."""
            service.write(self.store, {**opened, "op": op, **body}, f.person, False, lambda: f.person)

        f.post("upload", **blind)
        prepared = added_cases.prepare(self.store, {**f.state(), "docs": {
            k: d for k, d in f.state()["docs"].items() if d["use"] != "blind"}}, case, f.person)
        with self.assertRaisesRegex(ValueError, "独立验收"):
            f.post("addCase", **case)
        with self.assertRaises(ValueError):
            stale("addCase", **case)
        with self.assertRaisesRegex(ValueError, "独立验收"):
            added_cases.apply(f.state(), prepared, f.person)
        self.assertFalse(f.get().get("addedCases"))

        key = next(d["id"] for d in f.state()["docs"].values() if d["use"] == "blind")
        f.post("retire", key=key, why="改用另一项目")
        with self.assertRaisesRegex(ValueError, "独立验收"):
            f.post("addCase", **case)

    def test_a_case_registered_first_keeps_the_project_it_names_out_of_acceptance(self):
        f = self.f
        opened = dict(f.meta)
        f.post("addCase", case="B", edition="v1", scope="第二批", authorized=True,
               inputs=[{"name": "清单B.csv", "data": encoded(TABLE.replace("R1", "K7").encode())}],
               outputs=[{"name": "盘点B.pptx", "data": encoded(delivery(extra="V 项目有现有电源线 5 根"))}])
        blind = {"op": "upload", "name": "独立.csv", "use": "blind", "scope": "V", "edition": "v1",
                 "data": encoded("租约,借出,归还\nZ1,7,2\n".encode())}
        for meta in (opened, f.meta):
            with self.subTest(rev=meta["rev"]), self.assertRaises(ValueError):
                service.write(self.store, {**meta, **blind, "case": "V"}, f.person, False, lambda: f.person)
        self.assertFalse([d for d in f.state()["docs"].values() if d["use"] == "blind"])
        # A draft that already holds both cannot start this acceptance either.
        f.post(**{**blind, "case": "W", "scope": "W"})
        both = f.state()
        next(d for d in both["docs"].values() if d["use"] == "blind")["case"] = "V"
        with self.assertRaisesRegex(ValueError, "历史交付件"):
            runs._sealed_inputs(self.store, both, "V", f.person)

    def original(self):
        s = self.f.state()
        doc = next(d for d in s["docs"].values() if d["use"] == "pastOut" and d["ext"] == ".pptx")
        return self.store.blob(s["id"], doc["sha"])

    def test_every_difference_needs_an_account_and_drafts_with_merged_changes_can_append(self):
        f = self.f
        logic = next(i for i in f.state()["items"].values() if definitions.is_logic(i))
        f.post("change", key=logic["id"], editAs="wording", title=logic["title"],
               body=logic["body"] + "先核对签收凭证。", why="补充取证顺序")
        change = next(iter(f.state()["changes"]))
        f.post("review", key=change, outcome="merge", why="已复核")
        self.assertFalse(f.get()["canResetGrowth"])
        case = self.compare(self.add())
        rows = {r["kind"]: r for r in case["rows"]}
        first, gap = rows["difference"]["id"], rows["uncovered"]["id"]
        self.assertEqual(rows["difference"]["candidates"], [])
        for body, message in (
            ({"rows": [first], "outcome": "keep"}, "为什么"),
            ({"rows": [first], "outcome": "revised", "changes": [change], "why": "旧修改"}, "此后合入"),
            ({"rows": [first, gap], "outcome": "keep", "why": "一起略过"}, "逐条"),
            ({"rows": ["none"], "outcome": "keep", "why": "x"}, "刷新"),
        ):
            with self.subTest(body=body), self.assertRaisesRegex(ValueError, message):
                f.post("settleCase", key=case["id"], confirmed=True, **body)
        with self.assertRaisesRegex(ValueError, "2 处差异"):
            f.post("confirm", checked=True, why="直接确认")
        body = f.state()["items"][logic["id"]]["body"]
        f.post("change", key=logic["id"], editAs="wording", title=logic["title"],
               body=body + "第二批按盘点数核对。", why="第二个项目按盘点数")
        later = list(f.state()["changes"])[-1]
        f.post("review", key=later, outcome="merge", why="已复核")
        case = f.get()["addedCases"][0]
        self.assertTrue(case["stale"])
        row = next(r for r in case["rows"] if r["id"] == first)
        self.assertEqual([c["id"] for c in row["candidates"]], [later])
        f.post("settleCase", key=case["id"], rows=[first], outcome="revised", changes=[later], confirmed=True)
        f.post("settleCase", key=case["id"], rows=[gap], outcome="keep", why="只适用于第二批", confirmed=True)
        self.assertNotIn("追加案例", str(f.get()["gates"]["steps"][2]["missing"]))
        f.fake.results = (4, 2)
        again = self.compare(case, again=True)
        self.assertEqual([(r["kind"], r["status"]) for r in again["rows"]], [("uncovered", "keep")])
        self.assertEqual(again["same"], 1)
        with self.assertRaisesRegex(ValueError, "对照完"):
            f.post("compareCase", key=case["id"], authorized=True)

    def test_a_revision_that_left_the_same_difference_does_not_settle_it(self):
        f = self.f
        case = self.compare(self.add())
        first, gap = ({r["kind"]: r["id"] for r in case["rows"]}[k] for k in ("difference", "uncovered"))
        logic = next(i for i in f.state()["items"].values() if definitions.is_logic(i))
        f.post("change", key=logic["id"], editAs="wording", title=logic["title"],
               body=logic["body"] + "第二批按盘点数核对。", why="第二个项目按盘点数")
        change = list(f.state()["changes"])[-1]
        f.post("review", key=change, outcome="merge", why="已复核")
        f.post("settleCase", key=case["id"], rows=[first], outcome="revised", changes=[change], confirmed=True)
        f.post("settleCase", key=case["id"], rows=[gap], outcome="keep", why="只适用于第二批", confirmed=True)
        again = self.compare(case, again=True)
        self.assertEqual({r["id"]: r["status"] for r in again["rows"]}, {first: "open", gap: "keep"})
        self.assertFalse(next(r for r in again["rows"] if r["id"] == first)["last"]["changed"])

    def revise(self, values):
        """The definition is revised for another reason, and the next replay may answer differently."""
        f = self.f
        logic = next(i for i in f.state()["items"].values() if definitions.is_logic(i))
        f.post("change", key=logic["id"], editAs="wording", title=logic["title"],
               body=logic["body"] + "先核对签收凭证。", why="补充取证顺序")
        f.post("review", key=list(f.state()["changes"])[-1], outcome="merge", why="已复核")
        f.fake.values = values

    def again(self, case, values, kind="difference"):
        self.revise(values)
        case = self.compare(case, again=True)
        return next(r for r in case["rows"] if r["kind"] == kind)

    def test_an_account_only_holds_while_the_complete_result_is_the_same(self):
        f = self.f
        f.fake.uncovered = False
        areas = {f"C{n}": {"O1": decision.fact(5), "O2": decision.fact(3)} for n in range(1, len(AREAS)+1)}
        last = {**areas, "C9": {**areas["C9"], "O1": decision.fact(9)}}
        given = {"value": 5, "status": "conditional", "condition": "签收凭证齐全时"}
        plain = {"C1": {"O1": given, "O2": decision.fact(3)}}
        block = "\n".join(f"{a}区盘点\n{a}存量共6件，{a}归还4件，{a}待核2件" for a in AREAS)
        for number, (name, block, first, later) in enumerate((
            ("beyond the listed rows", block, areas, last),
            ("the condition is reversed", LATER, plain, {"C1": {**plain["C1"], "O1": {**given, "condition": "签收凭证不齐全时"}}}),
            ("the open question is another one", LATER,
             {"C1": {**plain["C1"], "O2": {"value": None, "status": "unknown", "condition": "缺盘点表"}}},
             {"C1": {**plain["C1"], "O2": {"value": None, "status": "unknown", "condition": "缺签收日期"}}}),
        )):
            with self.subTest(name):
                f.fake.values = first
                case = self.compare(self.add(f"B{number}", outputs=[{"name": "盘点B.pptx", "data": encoded(delivery(block, name))}]))
                row, = case["rows"]
                f.post("settleCase", key=case["id"], rows=[row["id"]], outcome="keep", why="凭证齐全时可以接受", confirmed=True)
                same = self.again(case, first)
                self.assertEqual((same["status"], same["why"], same["count"]), ("keep", "凭证齐全时可以接受", row["count"]))
                changed = self.again(case, later)
                self.assertEqual((changed["status"], changed["count"]), ("open", row["count"]))
                self.assertNotIn("why", changed)
                self.assertEqual((changed["last"]["why"], changed["last"]["changed"]), ("凭证齐全时可以接受", True))
                if block == LATER:
                    self.assertLessEqual({v["condition"] for v in later["C1"].values() if v["condition"]},
                                         {part for d in changed["differences"] for part in (d["given"], *d["given"].split("："))})
                else:
                    self.assertEqual((changed["count"], changed["differences"]), (27, row["differences"]))
                with self.assertRaisesRegex(ValueError, "1 处差异"):
                    f.post("confirm", checked=True, why="直接确认")
                f.post("dropCase", key=case["id"], why="换下一组")

    def test_a_result_that_was_not_compared_is_never_counted_as_equal(self):
        f = self.f
        f.fake.partial, f.fake.repeated = True, 12
        f.fake.values = {"C1": {"O1": {"value": 4, "status": "conditional", "condition": "签收凭证齐全时"},
                                "O2": decision.fact(2)}}
        case = self.compare(self.add())
        self.assertEqual((case["same"], case["conditional"]), (1, 1))
        reasons = [r["reason"] for r in case["rows"] if r["kind"] == "unchecked"]
        self.assertEqual(len(reasons), 2)
        self.assertIn("待核", reasons[0])
        self.assertIn("可能还有没列出的", reasons[1])
        with self.assertRaisesRegex(ValueError, "14 处差异"):
            f.post("confirm", checked=True, why="直接确认")

    def test_the_same_number_from_another_column_needs_a_new_account(self):
        f = self.f
        f.fake.uncovered = False
        table = "租约,借出,签收件数,发出件数\nK7,8,5,5\n"

        def query(key, column, purpose, where=""):
            return {"id": key, "purpose": purpose, "sql": f"SELECT [A],[{column}] FROM T1{where}"}

        def answer(used, reason="按凭证核对。", queries=None):
            f.fake.queries = queries or [query("received", "C", "核对签收"), query("sent", "D", "核对发出")]
            f.fake.used, f.fake.reason = used, reason

        answer(["received"])
        case = self.compare(self.add(inputs=[{"name": "清单B.csv", "data": encoded(table.encode())}]))
        row, = case["rows"]
        self.assertEqual(row["grounds"][0]["places"], ["清单B.csv · data · A、C"])
        why = "只有取自签收件数的 5 件才认可，发出不能算归还"
        f.post("settleCase", key=case["id"], rows=[row["id"]], outcome="keep", why=why, confirmed=True)
        # Another explanation, other ids, another order and one more uncited query change nothing.
        for options in ((["received"], "换一种说法。"),
                        (["q2"], "按凭证核对。", [query("q1", "D", "发出"), query("q2", "C", "签收"), query("q3", "B", "借出")])):
            answer(*options)
            same = self.again(case, None)
            self.assertEqual((same["id"], same["status"], same["why"]), (row["id"], "keep", why))
        for name, options in {
            "another query is cited": (["sent"],),
            "the id is reused for another column": (["received"], "按凭证核对。", [query("received", "D", "核对签收")]),
            "both are cited": (["received", "sent"],),
            "the filter changed": (["received"], "按凭证核对。", [query("received", "C", "核对签收", " WHERE [B]>0")]),
        }.items():
            with self.subTest(name):
                answer(*options)
                changed = self.again(case, None)
                self.assertEqual([changed["differences"], changed["count"]], [row["differences"], row["count"]])
                self.assertEqual((changed["status"], changed["last"]["why"]), ("open", why))
                with self.assertRaisesRegex(ValueError, "1 处差异"):
                    f.post("confirm", checked=True, why="直接确认")
                answer(["received"])
                back = self.again(case, None)
                f.post("settleCase", key=case["id"], rows=[back["id"]], outcome="keep", why=why, confirmed=True)

    def test_a_result_without_a_delivered_value_is_checked_again_when_it_changes(self):
        f = self.f
        f.fake.uncovered, f.fake.partial = False, True
        table = "租约,借出,签收件数,发出件数\nK7,6,4,4\n"

        def result(left, column="C", reason="按凭证核对。", key="received"):
            f.fake.queries = [{"id": key, "purpose": "核对归还", "sql": f"SELECT [A],[{column}] FROM T1"}]
            f.fake.used, f.fake.reason = [key], reason
            return {"C1": {"O1": decision.fact(4), "O2": decision.fact(left)}}

        f.fake.values = result(2)
        case = self.compare(self.add(inputs=[{"name": "清单B.csv", "data": encoded(table.encode())}],
                                     outputs=[{"name": "盘点B.pptx", "data": encoded(delivery(SHORT))}]))
        row, = case["rows"]
        self.assertEqual((row["kind"], case["same"]), ("unchecked", 1))
        self.assertIn("待核", row["reason"])
        self.assertEqual([(d["label"], d["actual"]) for d in row["differences"]], [("待核", 2)])
        self.assertEqual(row["grounds"][0]["places"], ["清单B.csv · data · A、C"])
        why = "手工核实待核 2 件，取自签收件数"

        def keep(row):
            f.post("settleCase", key=case["id"], rows=[row["id"]], outcome="keep", why=why, confirmed=True)

        keep(row)
        f.post("confirm", checked=True, why="已核对")
        same = self.again(case, result(2, reason="换一种说法。", key="q2"), "unchecked")
        self.assertEqual((same["id"], same["status"], same["why"]), (row["id"], "keep", why))
        for name, values in (("another open count", (9,)), ("another column", (2, "D"))):
            with self.subTest(name):
                changed = self.again(case, result(*values), "unchecked")
                self.assertEqual((changed["status"], changed["reason"]), ("open", row["reason"]))
                self.assertEqual([d["actual"] for d in changed["differences"]], [values[0]])
                self.assertEqual((changed["last"]["why"], changed["last"]["changed"]), (why, True))
                with self.assertRaisesRegex(ValueError, "1 处差异"):
                    f.post("confirm", checked=True, why="直接确认")
                keep(changed)
                f.post("confirm", checked=True, why="已核对")
                keep(self.again(case, result(2), "unchecked"))

    def test_a_decision_without_any_delivered_result_is_checked_again_when_it_is_redefined(self):
        f = self.f
        f.fake.uncovered, f.fake.silent = False, True
        case = self.compare(self.add())
        row, = case["rows"]
        f.post("settleCase", key=case["id"], rows=[row["id"]], outcome="keep", why="这批没有写", confirmed=True)
        same, = self.compare(case, again=True)["rows"]
        self.assertEqual((same["status"], same["why"]), ("keep", "这批没有写"))
        changed = self.again(case, None, "unchecked")
        self.assertEqual((changed["status"], changed["last"]["why"]), ("open", "这批没有写"))

    def test_one_failed_judgment_can_be_retried_without_losing_the_other_accounts(self):
        f = self.f
        with patch("kowiki.quality.decision_cases.run", side_effect=ValueError("模型回复无法解析")):
            case = self.compare(self.add())
        self.assertEqual({r["kind"] for r in case["rows"]}, {"unchecked", "uncovered"})
        gap = next(r["id"] for r in case["rows"] if r["kind"] == "uncovered")
        f.post("settleCase", key=case["id"], rows=[gap], outcome="keep", why="只适用于第二批", confirmed=True)
        with self.assertRaisesRegex(ValueError, "没有跑完"):
            f.post("compareCase", key=case["id"], retry="business.other", authorized=True)
        f.post("compareCase", key=case["id"], retry=case["failed"][0], authorized=True)
        case = f.get()["addedCases"][0]
        self.assertEqual({r["kind"]: r["status"] for r in case["rows"]}, {"difference": "open", "uncovered": "keep"})
        self.assertFalse(case["failed"])

    def test_an_open_proposal_still_merges_after_a_project_was_added(self):
        f = self.f
        key = f.assessed()
        f.reviewed(key)
        f.post("decisionPropose", key=key, authorized=True)
        case = self.add()
        before = f.state()
        f.post("decisionReject", key=key, proposal=before["decisionReports"][0]["proposal"]["id"], reason="改用新说法")
        f.post("decisionPropose", key=key, authorized=True)
        params = {"key": key, "confirmed": True, "authorized": True}
        f.post("dropCase", key=case["id"], why="登记错了批次")
        self.add("C")
        f.post("decisionAccept", proposal=f.get()["decisionReports"][0]["proposal"]["id"], **params)
        after = f.state()
        self.assertNotEqual(before["items"], after["items"])
        self.assertEqual(bridge.source_key(before), bridge.source_key(after))
        self.assertTrue(self.compare(f.get()["addedCases"][0])["compared"])

    def test_an_earlier_report_and_the_later_case_are_replayed_together(self):
        """The study record stays as it was, and a proposal is checked against both projects."""
        f = self.f
        f.assessed()
        files = self.study_files()
        self.compare(self.add())
        self.assertEqual(files, self.study_files())
        s = f.state()
        reports = {r["case"]: runs.get_json(self.store, s, r["report"]) for r in s["decisionReports"]}
        self.assertEqual(set(reports), {"A", "B"})
        self.assertNotEqual(reports["A"]["agent"], reports["B"]["agent"])
        for name, report in reports.items():
            with self.subTest(case=name):
                bundle = bridge.replayed_bundle(self.store, s, report["agent"])
                folder = self.store.root / "again" / name
                again = reassessment.replay(bundle, bridge.replay_session(self.store, s), report, folder)
                self.assertEqual(again["cases"][0]["source"], report["cases"][0]["source"])
        key = f.get()["evolution"]["proposals"][-1]["id"]
        f.post("replayEvolution", key=key, authorized=True)
        replayed = f.get("evolution", key=key)["replay"]
        self.assertEqual({r["case"] for r in replayed["runs"]}, {"A", "B"})

    def test_the_same_comparison_runs_from_the_command_line_without_a_workspace(self):
        bundle = agent_host._package_for(self.store, runs.snapshot(self.f.state()))
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root/"agent.json").write_text(json.dumps(bundle, ensure_ascii=False), encoding="utf-8")
            (root/"清单B.csv").write_text(TABLE.replace("R1", "K7"), encoding="utf-8")
            (root/"盘点B.pptx").write_bytes(delivery())
            with patch("sys.argv", ["authoring", "--dir", str(root/"case"), "init", "--goal", "核对新项目",
                                    "--input", str(root/"清单B.csv"), "--history", str(root/"盘点B.pptx")]):
                authoring()

            def exchange(prompt, images, timeout):
                return self.f.fake(prompt, timeout=timeout)[0].encode()

            args = ["added-case", "--dir", str(root/"case"), "--agent", str(root/"agent.json"), "--pin", bundle["digest"],
                    "--trial", "--out", str(root/"report.json"), "--host"]
            with patch.object(host, "_files", exchange):
                result = cli.execute(cli.arguments().parse_args(args))
            self.assertEqual((result["different"], result["uncovered"]), (1, 1))
            report = json.loads((root/"report.json").read_text(encoding="utf-8"))
            self.assertEqual(report["coverage"]["missing"][0]["quote"], EXTRA)
            self.assertFalse(report["independent"])
            self.assertEqual(json.loads((root/"agent.json").read_text(encoding="utf-8")), bundle)


class Imported(unittest.TestCase):
    """An Agent learned in another harness is an ordinary draft once it was opened."""

    def test_an_agent_learned_outside_studio_takes_a_project_and_binds_knowledge(self):
        from kowiki.tests.test_study_handoff import TEAM, Handoff

        x = Handoff()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.learn()
        for field in "DORA":
            x.fx.call("answer", "--decision", "chase", "--field", field, "--by", "演练", "--simulated", stdin="核实期限")
        x.fx.learn()
        x.fx.mock.reset_mock()
        meta = {"id": x.open()}

        def post(op, **data):
            body = {"id": meta["id"], "rev": x.read(meta["id"])["rev"], "op": op, **data}
            return service.write(x.store, body, x.actor, False, lambda: x.actor)

        before = x.read(meta["id"])
        self.assertTrue(all(d["studyRef"] for d in before["docs"].values()))
        post("addCase", case="第二批", edition="v1", scope="第二批", authorized=True,
             inputs=[{"name": "清单B.csv", "data": encoded(TABLE.replace("R1", "K7").encode())}],
             outputs=[{"name": "盘点B.pptx", "data": encoded(delivery())}])
        manual, = [d for d in before["docs"].values() if d["use"] in materials.GENERAL]
        raw = x.store.blob(before["id"], manual["sha"]).decode()
        preview = post_team(x, {"op": "wikiPreview", "team": TEAM, "name": "借还规范", "authorized": True, "sources": [
            {"name": "规范.txt", "edition": "2027", "scope": "借还", "audience": "team",
             "data": encoded((raw.strip() + "\n第9条 逾期三十天须发催收函。\n").encode())}]})
        edition = post_team(x, {"op": "wikiPublish", "token": preview["token"], "checked": True})
        post("rebaseWiki", digest=edition["digest"], sources=[preview["sources"][0]["id"]], authorized=True)
        after = x.read(meta["id"])
        for key in ("items", "growth", "changes"):
            self.assertEqual(before[key], after[key], key)
        self.assertEqual(bridge.source_key(before), bridge.source_key(after))
        self.assertEqual([r["kind"] for r in after["wikiRebase"]["rows"]], ["added"])
        self.assertIn("superseded", after["docs"][manual["id"]])
        self.assertEqual(after["wiki"]["version"], 1)
        # Every replay from now on reads both projects and the new manual, never the replaced one.
        files = {f["name"] for f in bridge.replay_session(x.store, after).manifest["files"]}
        self.assertLessEqual({"清单B.csv", "盘点B.pptx", "规范.txt"}, files)
        self.assertNotIn(manual["name"], files)
        x.fx.mock.assert_not_called()


def post_team(x, body):
    return service.write(x.store, body, x.actor, False, lambda: x.actor)


if __name__ == "__main__":
    unittest.main()
