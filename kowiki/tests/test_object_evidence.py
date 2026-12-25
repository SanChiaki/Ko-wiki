"""Attribute bindings, decision context and instance membership have separate evidence."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from openpyxl import Workbook

from kowiki.agent import decision_review, definition, instances
from kowiki.agent.evidence import Inputs
from kowiki.agent.runtime import Run
from kowiki.agent.tools import Ledger
from kowiki.builder import graph, service
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import population


class ObjectRecords(unittest.TestCase):
    def setUp(self):
        book = Workbook()
        book.active.append(["租约", "件数", "已归还", "日期"])
        book.active.append(["R1", 0, False, None])
        book.active.append(["R2", 4, True, "本周"])
        data = BytesIO()
        book.save(data)
        book.close()
        files = definition.Files([("合成.xlsx", data.getvalue())], [])
        objects = {"loans.entry": {"fields": {
            "qty": {"type": "integer", "unit": "件"},
            "done": {"type": "boolean"}, "due": {"type": "string"},
        }}}
        self.ledger = Ledger(files, {"objects": objects, "decisions": {}}, "盘点")

    def test_explicit_bindings_retain_zero_false_pending_and_source(self):
        items = [
            {"id": "n", "cell": "T1!B2", "field": "loans.entry.qty", "scope": "R1"},
            {"id": "returned", "cell": "T1!C2", "field": "loans.entry.done"},
            {"id": "date", "cell": "T1!D2", "field": "loans.entry.due"},
            {"id": "other", "sql": "SELECT B FROM T1 WHERE _row=3", "field": "loans.entry.qty"},
            {"id": "total", "formula": "n+other", "field": "loans.entry.qty"},
            {"id": "free", "cell": "T1!B2", "label": "loans.entry.qty"},
        ]
        self.ledger.record(items)
        facts = self.ledger.facts
        self.assertEqual(facts["n"]["object"], "loans.entry")
        self.assertEqual(facts["n"]["evidence"][0]["address"], "B2")
        self.assertEqual((facts["n"]["field"], facts["n"]["scope"]), ("qty", "R1"))
        self.assertEqual((facts["n"]["value"], facts["n"]["unit"]), (0, "件"))
        self.assertIs(facts["returned"]["value"], False)
        self.assertTrue(facts["date"]["pending"])
        self.assertEqual(facts["total"]["value"], 4)
        self.assertIsNone(facts["free"]["object"])

    def test_bad_bindings_reject_whole_batch_without_linking_a_label(self):
        for bad in (
            {"cell": "T1!C2", "field": "loans.entry.qty"},
            {"cell": "T1!B2", "field": "loans.entry.qty", "unit": "米"},
            {"cell": "T1!B2", "field": "other.qty"},
            {"cell": "T1!B2", "field": "loans.entry.unknown"},
            {"cell": "T1!A1", "field": "loans.entry.due"},
            {"sql": "SELECT B FROM T1", "field": "loans.entry.qty"},
            {"statement": "无单值", "why": "待核", "state": "pending", "field": "loans.entry.due"},
        ):
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "整批未采用"):
                self.ledger.record([{"id": "a", "cell": "T1!B2"}, {"id": "b", **bad}])
            self.assertFalse(self.ledger.facts)

    def test_read_trail_requires_an_actual_parent_and_matching_physical_column(self):
        docs = {"i1": {"sha": "current"}}
        sheets = {"i1": {"data": [["租约", "件数", "缺项", "缺项"], ["R1", 0, 1, 2]]}}
        def query(*columns, sha="current"):
            return {"evidence": [{"ref": "i1", "sha": sha, "location": "data", "columns": columns}]}

        facts = {
            "alias": query("件数"), "pos": query("B"), "never_used": query("B"), "upstream": query("B"),
            "same_name": query("缺项"), "all": query("*", "_row"), "old": query("B", sha="older"),
            "other": {"judgment": {"decision": "other"}, "parents": ["upstream"]},
            "diff": {"parents": ["alias", "pos"]},
            "judge": {"judgment": {"decision": "judge"}, "parents": ["diff", "same_name", "old", "all", "other"]},
        }
        trail = graph._read_trail(facts, docs, sheets)
        indexed = {"loan": {"related": ["judge"]}}
        graph._related_reads(facts, indexed, {("loan", "judge"): {("i1", "data", "B")}}, trail)
        self.assertEqual(indexed["loan"]["reads"], ["alias", "pos"])
        self.assertFalse(any(trail.get(k) for k in ("same_name", "all", "old")))
        self.assertEqual(graph._example(sheets["i1"]["data"], "i1", "data", "B", "件数")["value"], 0)
        self.assertIsNone(graph._example([["数量"], [None], ["  "]], "i1", "data", "A", "数量"))

    def test_unassigned_scope_stays_out_of_members_even_if_it_names_one(self):
        raw = "租约,数量\n" + "".join(f"R{i},{i}\n" for i in range(42))
        files = definition.Files([("合成.csv", raw.encode())], [])
        plan = {"object": "loan", "table": "T1", "key": "A", "fields": {}, "views": []}
        objects = {"loan": {"label": "租约"}, "unrelated": {"label": "租约"}}
        idx = instances.build(Inputs(files), {"objects": objects}, plan)
        ids = list(idx["entities"])
        facts = {str(i): {
            "label": "复核", "object": "review", "scope": "项目汇总，示例 R2",
            "judgment": {"decision": "review", "inputs": ["loan"], "outputs": ["loan"],
                         "targets": [ids[i]] if i < 8 else [], "outcome": "核对凭证"},
        } for i in range(47)}
        before = deepcopy(facts)
        evidence = decision_review.object_evidence(objects, {"review": {}}, facts, plan)
        self.assertEqual(evidence, {"loan": {"related": list(facts), "indexed": True}})
        selection = population.selection(idx, {"limit": 100}, facts)
        self.assertEqual(selection["association"]["linked"], 8)
        self.assertEqual(selection["association"]["unlinked"], 34)
        self.assertEqual(selection["unassigned"]["total"], 39)
        self.assertEqual([len(r["decisions"]) for r in selection["rows"]], [1]*8 + [0]*34)
        self.assertEqual(facts, before)


class SameEdition(unittest.TestCase):
    def setUp(self):
        x = self.x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.approve_definition()

    def test_legacy_trial_examples_use_only_same_input_and_header_without_rewriting_facts(self):
        x = self.x
        x.edit("trial", scope="合成回放", consent=True)
        state = x.load()
        trial = state["attempts"][-1]
        before = x.store.blob(state["id"], trial["rendered"])
        def get(ref):
            return service.get(x.store, {"id": state["id"], "op": "graph", "ref": ref}, x.expert, False)
        live = get(trial["id"])
        self.assertNotIn("objectEvidence", get(""))
        self.assertFalse(live["hasPopulation"])
        self.assertEqual(live["facts"], json.loads(before)["facts"])
        self.assertIsNone(live["facts"]["lent"]["object"])
        self.assertEqual(live["objectEvidence"]["business.memo"], {"related": ["audit"]})
        self.assertEqual(live["objectEvidence"]["business.loan"]["reads"], ["lent"])
        sample = live["objectEvidence"]["business.loan"]["examples"][0]
        self.assertEqual((sample["value"], sample["location"], sample["header"]), ("8", "data!B2", "借出"))
        self.assertEqual(live["docs"][sample["ref"]]["sha"], trial["inputs"][0]["sha"])
        self.assertEqual(x.load()["rev"], state["rev"])
        reviews = live["reading"]["reviews"]
        different = {k: {**doc, "sha": "0"*64} for k, doc in live["docs"].items()}
        evidence = {}
        with patch.object(x.store, "blob", side_effect=AssertionError("不能打开同名异版输入")):
            graph._input_examples(x.store, state, different, reviews, live["graph"]["objects"], evidence, live["facts"])
        with patch.object(graph.materials, "read", return_value={"tables": {"data": [["编号", "其他"], ["R1", 5]]}}):
            graph._input_examples(x.store, state, live["docs"], reviews, live["graph"]["objects"], evidence, live["facts"])
        self.assertFalse(evidence)
        with patch.object(graph.materials, "read", side_effect=FileNotFoundError):
            archived = get(trial["id"])
        self.assertEqual(archived["facts"], live["facts"])
        self.assertEqual(archived["objectEvidence"]["business.loan"], {"related": ["audit"]})

    def test_portable_instance_lookup_and_bound_input_are_not_decision_records(self):
        spec = json.loads(self.x.download_agent("trialJson"))
        run = Run(spec, [("租约.csv", fixture.history.fixture.TABLE.encode())], "合成",
                  pin=spec["digest"], allow_trial=True)
        def submit(**msg):
            event = run.accept(json.dumps(msg))
            self.assertTrue(event["ok"], event)
            return event["result"]
        submit(tool="instances", plan={"object": "business.loan", "table": "T1", "key": "A",
                                       "fields": {}, "views": []})
        picked = submit(tool="inspect", instance="R2")
        self.assertEqual(picked["total"], 1)
        row = picked["rows"][0]
        self.assertEqual(row["key"], "R2")
        submit(tool="record", items=[
            {"id": "n", "field": "business.loan.qty", "scope": "R2",
             "sql": "SELECT CAST(B AS INTEGER) FROM T1 WHERE _row=3"},
            {"id": "j", "decision": "business.chase", "refs": ["n"], "targets": [row["id"]],
             "value": "待核", "state": "pending", "why": "缺日期"},
        ])
        self.assertIsNone(run._index()["n"].get("decision"))
        self.assertEqual(run._index()["n"]["field"], "business.loan.qty")
        self.assertEqual(run.context()["instanceReview"]["recordsWithoutTargets"], 0)
        selection = population.selection(run.ledger.instances, {}, run.ledger.facts)
        self.assertEqual([len(r["decisions"]) for r in selection["rows"]], [0, 1])
