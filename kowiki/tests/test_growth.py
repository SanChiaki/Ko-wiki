"""Synthetic cross-domain regression tests for empty builds. No external process or private data."""

from __future__ import annotations

import base64
import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation

from kowiki import registry
from kowiki.adaptive import author, cases, execution, exhibit, judgments, planning
from kowiki.agent import dsh
from kowiki.agent.authoring import families, interview, pipeline
from kowiki.agent.authoring.session import Session, start
from kowiki.builder import service
from kowiki.workspace import applications, deck
from kowiki.workspace.store import Actor, Store

TABLE = "租约,借出,归还\nR1,8,5\nR2,3,3\n"
HISTORY = "历史承诺R1尚有三件未归还，标待核。\n封存金标R2无需跟进。"
QUERY = {"id": "summary", "purpose": "核对租约", "sql": "SELECT [A],[B]-[C],_row FROM T1 ORDER BY _row"}
LOC = "out1@1/line:1"
TEAM = "team-test"


class Fake:
    """A strict transcript double to test the transport and contracts, not the model's accuracy."""

    def __init__(self):
        self.prompts = []

    def __call__(self, prompt, *, timeout):
        self.prompts.append(prompt)
        directive = prompt.split("\n材料\n")[0]
        raw = json.dumps(self.answer(directive), ensure_ascii=False)
        return raw, {
            "driver": "fake",
            "model": "synthetic",
            "input_sha256": registry.digest(prompt.encode()),
            "output_sha256": registry.digest(raw.encode()),
        }

    def answer(self, p):
        if "专家审阅索引" in p:
            return {"reviews": [{
                "id": "chase", "elements": [{"group": "核查", "name": "归还"}],
                "inputs": {"I1": ["H2"]},
                "logic": {"L1": {"basis": "inferred", "reads": ["I1"], "writes": ["O1"], "sources": ["P1"]}},
            }]}
        if "你从空白开始" in p:
            return {
                "requirements": [{"title": "对账", "acceptance": "逐约说明缺口", "sources": [LOC]}],
                "queries": [QUERY],
                "observations": [],
            }
        if "你是出稿人" in p:
            return {"queries": [QUERY]}
        if "还没有任何本体" in p:
            return {
                "sections": [{"id": "need-1", "scope": "全部", "draft": "缺口待核", "queries": ["summary"]}],
                "examples": [],
                "limits": [],
            }
        if "评审第一次试做" in p:
            return {
                "contrasts": [{"difference": "历史曾经要求跟进", "sources": [LOC], "next": "问原因"}],
                "queries": [QUERY],
            }
        if "你已试做" in p:
            return {
                "objects": [
                    {
                        "id": "loan",
                        "label": "租约",
                        "description": "借出记录",
                        "identity": "编号",
                        "fields": {"qty": ["数量", "integer", "件"]},
                    },
                    {
                        "id": "memo",
                        "label": "核对单",
                        "description": "复核结果",
                        "identity": "单号",
                        "fields": {"state": ["追查状态", "string"]},
                    },
                ],
                "relations": [["memo", "关联", "loan"]],
            }
        if "归纳需要业务权衡" in p:
            action = {"label": "标记", "does": "证据不足时标记疑似缺口", "outputs": ["核对单"]}
            if "result_fields" in p:
                action.update(reads=["loan.qty"], result_fields=["memo.state"])
            return {
                "decisions": [
                    {
                        "id": "chase",
                        "label": "是否追查",
                        "goal": "判定实物缺口",
                        "fields": {},
                        "inputs": ["loan"],
                        "outputs": ["memo"],
                        "depends": [],
                        "method": "证据不足时待核。",
                        "functions": [
                            {"label": "核量", "kind": "check", "statement": "数量非负", "reads": ["loan.qty"]}
                        ],
                        "actions": [action],
                        "evidence": [{"source": LOC, "quote": "三件未归还"}],
                    }
                ],
                "guidance": "不更改合同",
            }
        if "你正在审阅一份" in p:
            return {
                "gaps": [{"miss": "缺口", "cause": "期限口径", "check": "补充到期时点"}],
                "guidance": "同一时点对照各项状态。",
                "sessions": [],
                "pending": [],
            }
        if "你负责向专家请教" in p:
            return {
                "sessions": [
                    {
                        "decision": "chase",
                        "case": "数量不一",
                        "impact": "跟进",
                        "questions": {"D": "决定？", "O": "依据？", "R": "条件？", "A": "结果？"},
                    }
                ],
                "pending": [],
            }
        if "仅将本次 DORA" in p:
            return {
                "patches": [
                    {"id": "chase", "method": "核对日期及实物，未到期不能视为逾期。", "change": "补充日期"}
                ],
                "addFields": [{"object": "loan", "key": "due", "spec": ["期限", "string", ""]}],
                "unresolved": [],
            }
        if "从交付要求反查实际" in p:
            return {
                "needs": {
                    "business.need-1": {
                        "result": "待查项",
                        "form": "清单",
                        "objects": ["business.loan"],
                        "decisions": ["business.chase"],
                        "missing": ["未到期"],
                    }
                },
                "fields": [
                    {
                        "property": "business.loan.qty",
                        "table": "T1",
                        "column": "B",
                        "grain": "逐租约",
                        "unit": "件",
                        "facet": False,
                    }
                ],
            }
        if "你对本次真实实例逐项" in p:
            return {
                "results": {
                    "business.chase": {
                        "outcome": "三件",
                        "premises": "到期未明",
                        "status": "conditional",
                        "effect": "先核实",
                        "checks": [],
                        "evidence": [{"table": "T1", "row": 2, "column": "B"}],
                    }
                }
            }
        if "你在出稿前独立检查" in p:
            return {
                "corrections": [
                    {
                        "decision": "business.chase",
                        "problem": "缺日期",
                        "outcome": "三件待核",
                        "premises": "是否到期未知",
                        "status": "unknown",
                        "effect": "核实",
                        "checks": [],
                        "evidence": [{"table": "T1", "row": 2, "column": "C"}],
                    }
                ]
            }
        if "仅用本次输入与候选" in p:
            return {"queries": [QUERY], "match": {"T1": "A"}}
        if "真实案例。有必要" in p:
            return {
                "needed": True,
                "reason": "实物有差异",
                "core": ["T1"],
                "dimensions": [{"table": "T1", "column": "B", "label": "借出"}],
                "examples": 1,
            }
        if "先从现有函数逻辑中摘出" in p:
            return {
                "axes": [
                    {"basis": "business.chase", "term": "核对日期", "role": "primary", "reason": "先确定期限"}
                ]
            }
        if "独立审查选例条件" in p:
            return {"mapping": {"1": {"table": "T1", "column": "B", "why": "按租约核对"}}}
        if "先规划各页" in p:
            return {
                "title": "租借核对",
                "subtitle": "实物复核",
                "pages": [
                    {
                        "section": "分项",
                        "topic": "租约",
                        "goal": "查数",
                        "type": "case",
                        "entity": "R1",
                        "queries": ["summary"],
                        "decisions": ["business.chase"],
                    }
                ],
            }
        item = {
            "label": "剩余",
            "result": "三件",
            "why": "核实实物",
            "state": "proposal",
            "queries": ["summary"],
            "decision": "business.chase",
        }
        if "逐页完成分配" in p:
            return {
                "pages": {
                    "1": {
                        "title": "租借实物复核",
                        "scope": "R1",
                        "summary": "需要补证",
                        "rows": [item],
                        "connections": [["借方", "归还", "库房"]],
                    }
                }
            }
        if "按给定编号的全部原始输入" in p:
            edge = {"start": "库房", "via": "移交", "end": "借方", "rows": [1]}
            return {
                "title": "租约变化",
                "scope": "R1",
                "summary": "去向待核",
                "rows": [{**item, "sources": [{"table": "T1", "row": 2}]}],
                "before": [edge],
                "after": [edge],
                "limits": ["期限未核实"],
            }
        raise AssertionError(p[:300])


class Growth(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.fake = Fake()

    def session(self):
        x = self.root / "intake.csv"
        x.write_text(TABLE, encoding="utf8")
        h = self.root / "history.txt"
        h.write_text(HISTORY, encoding="utf8")
        base = self.root / "learn"
        start(base, "租借实物复核", [x], [h], hold=["out1@1/line:2"])
        return Session(base, invoke=self.fake)

    def test_empty_trial_before_dora_and_isolated_replay(self):
        s = self.session()
        self.assertEqual(s.manifest["preset"], 0)
        status = pipeline.advance(s)
        self.assertEqual(status["next"], "distill")
        self.assertEqual(status["counts"]["initial"]["objects"], 2)
        self.assertEqual(len(status["waiting"]), 4)
        self.assertTrue(all("封存金标" not in x for x in self.fake.prompts))
        self.assertNotIn("三件未归还", next(x for x in self.fake.prompts if "还没有任何本体" in x))
        with self.assertRaises(ValueError):
            interview.record(s, "chase", "A", "跳步", by="甲", simulated=True)
        for c in "DORA":
            interview.record(s, "chase", c, "内部访谈原文", by="模拟甲", simulated=True)
        old = s.get("initial")
        self.assertIsNone(pipeline.advance(s)["next"])
        self.assertTrue(s.get("revised")["simulated"])
        self.assertNotIn("due", old["base"]["objects"][0]["fields"])
        self.assertEqual(s.get("initial"), old)
        before = len(self.fake.prompts)
        clean, p = author.replay(s, "revised")
        author.produce(clean, p)
        self.assertEqual(clean.source.refs(), ["in1@1"])
        book = clean.get("decisionBook")
        self.assertEqual(len(book), 1)
        decision = next(iter(book.values()))
        self.assertEqual(decision["status"], "unknown")
        self.assertEqual(decision["problem"], "缺日期")
        self.assertEqual(decision["beforeReview"]["outcome"], "三件")
        self.assertEqual(decision["beforeReview"]["status"], "conditional")
        self.assertEqual(decision["beforeReview"]["cells"][0]["address"], "B2")
        self.assertNotIn("beforeReview", execution.context(book, {"R1"})[0])
        self.assertEqual(decision["cells"][0]["address"], "C2")
        self.assertEqual(decision["cells"][0]["value"], "5")
        self.assertEqual(clean.get("content")["pages"][0]["rows"][0]["state"], "pending")
        self.assertEqual(clean.get("mappingReview")["fields"][0]["maxRows"], 1)
        selection = cases.coverage(clean)
        self.assertEqual(selection["picked"], 1)
        self.assertEqual([x["entity"] for x in selection["pool"] if x["topics"]], ["R1"])
        self.assertIn("借出", selection["dimensions"][0]["sources"][0])
        self.assertEqual(set(p["decisions"]), {"business.chase"})
        brief = author.project(p)
        self.assertEqual(len(brief["objects"]), 2)
        spec = brief["decisions"]["business.chase"]
        self.assertNotIn("methods", spec)
        self.assertEqual({f["kind"] for f in spec["functions"]}, {"logic", "check"})
        logic = next(f for f in spec["functions"] if f["kind"] == "logic")
        self.assertIn("未到期", logic["statement"])
        self.assertEqual(spec["methodRefs"], [{"key": logic["sourceRef"], "version": logic["version"]}])
        original = clean.get("brief")
        self.assertNotIn("methods", original["decisions"]["business.chase"])
        clean.put("brief", {"decisions": {"business.chase": {"methods": ["old content"]}}})
        legacy = author.project(p, clean)["decisions"]["business.chase"]
        self.assertEqual(legacy["methods"], [logic["statement"]])
        self.assertEqual([f["kind"] for f in legacy["functions"]], ["check"])
        clean.put("brief", original)
        check = exhibit.explain(clean, p, "R1", {"T1": "A"}, "变化")
        check["after"] = [
            {**check["after"][0], "start": "存放柜AB9876（有条件再次借出）", "end": "库位" * 9}
            for _ in range(5)
        ]
        p["deliveryPlan"] = {"style": {"style": {"palette": {"accent": "#004A70"}}}}
        delivery = exhibit.attach(Store(self.root / "studio"), p, clean, "R1", {"T1": "A"}, check)
        self.assertEqual(len(delivery["pages"]), 3)
        self.assertTrue(all(pg["style"]["accent"] == "#004A70" for pg in p["pages"]))
        self.assertFalse(any(i.get("overflow") for i in delivery["pages"][0]["items"]))
        raw = deck.powerpoint(p, delivery)
        self.assertEqual(deck.inspect_pptx(raw, delivery)["errors"], [])
        doc = Presentation(BytesIO(raw))
        tables = [shape.table for shape in doc.slides[0].shapes if shape.has_table]
        self.assertEqual(len(tables), 1)
        self.assertEqual(len(tables[0].columns), 3)
        self.assertEqual(tables[0].cell(1, 1).text.strip(), check["rows"][0]["result"])
        self.assertIn("contrast/item0c1", delivery["trace"])
        self.assertGreater(len(self.fake.prompts), before)
        for prompt in self.fake.prompts[before:]:
            for private in ["历史承诺", "封存金标", "内部访谈原文", "out1@1"]:
                self.assertNotIn(private, prompt)
        n = len(self.fake.prompts)
        clean2, p2 = author.replay(s, "revised")
        author.produce(clean2, p2)
        self.assertEqual(len(self.fake.prompts), n)
        ctx = s.get("context-revised")
        ctx["methods"]["business.chase-method"]["applies_to"] = ["business.loan"]
        s.put("context-revised", ctx)
        with self.assertRaises(ValueError):
            author.replay(s, "revised")

    def test_scoped_case_has_its_own_judgment_and_provenance(self):
        s = self.session()
        pipeline.advance(s)
        clean, p = author.replay(s, "initial")
        match = {"T1": "A"}
        clean.put("decisionBook", {"whole": "preserved"})
        decision = "business.chase"
        ref = execution.key("R1", decision)
        book = execution.case_book(clean, p, "R1", match, requested=[decision])
        self.assertEqual(clean.get("decisionBook"), {"whole": "preserved"})
        self.assertEqual(set(book), {ref})
        self.assertFalse(book[ref]["approved"])
        self.assertEqual(book[ref]["cells"][0]["value"], "5")
        self.assertEqual(book[ref]["status"], "unknown")
        findings = list(book.values())
        with self.assertRaisesRegex(ValueError, "当前实例"):
            exhibit.explain(clean, p, "R2", match, "变化", findings=findings)
        brief = author.project(p)
        brief["decisions"]["business.unused"] = {"label": "不应交给出稿人"}
        with patch.object(exhibit.probes, "context", return_value=brief):
            check = exhibit.explain(clean, p, "R1", match, "变化", findings=findings)
        self.assertNotIn("business.unused", self.fake.prompts[-1])
        self.assertIn("decisionReview", self.fake.prompts[-1])
        self.assertNotIn("beforeReview", self.fake.prompts[-1])
        store = Store(self.root / "studio")
        for change, expected in (
            ({"snapshot": "wrong"}, "资料快照"),
            ({"methodRefs": [{"key": "other", "version": "2"}]}, "当前函数"),
            ({"approved": True}, "审核状态"),
        ):
            with self.assertRaisesRegex(ValueError, expected):
                exhibit.attach(store, p, clean, "R1", match, check, book={ref: {**book[ref], **change}})
        check["rows"][0].update(judgment="forged", state="fact")
        delivery = exhibit.attach(store, p, clean, "R1", match, check, book=book, standalone=True)
        self.assertEqual(delivery["pages"][0]["id"], "cover")
        self.assertIn(ref, delivery["trace"]["cover/subtitle"]["path"])
        self.assertEqual(delivery["trace"]["contrast/folio"]["value"], "02")
        self.assertEqual(check["rows"][0]["judgment"], ref)
        self.assertTrue(p["records"]["item1"]["pending"])
        self.assertEqual(p["records"]["item1"]["parents"], [ref])
        self.assertIn(ref, delivery["trace"]["contrast/item0c1"]["path"])
        uses = planning.judgment_pages(delivery)
        self.assertIn(1, uses[ref]["context"])
        self.assertNotIn(1, uses[ref]["direct"])
        self.assertIn(2, uses[ref]["direct"])
        subjects = {"pool": [{"entity": "R1", "topics": ["变化"]}]}
        usage = planning.example_usage(subjects, delivery, uses)[0]
        self.assertEqual(usage["pages"], list(range(2, len(delivery["pages"]) + 1)))
        self.assertEqual(usage["judgments"][0]["usage"], "direct")
        self.assertEqual(p["records"][ref]["evidence"][0]["location"].split("!")[-1], "C2")

    def test_review_delta_keeps_unmatched_and_duplicate_arithmetic(self):
        before = {
            "status": "conditional",
            "outcome": "借还差额",
            "premises": "同批",
            "effect": "追踪",
            "cells": [],
        }
        op = {"meaning": "件数", "unit": "件", "a": 7, "b": 3, "op": "-", "value": 4}
        before["checks"] = [op, dict(op), {**op, "unit": "箱"}]
        after = {"checks": [{**op, "a": "7.00"}, {**op, "b": 2, "value": 5}]}
        change = judgments.review_delta(before, after)
        self.assertEqual(change["unmatchedChecks"], [1, 2])
        self.assertEqual(change["checks"], before["checks"])
        self.assertEqual(len(after["checks"]), 2)

    def test_checked_arithmetic(self):
        row = {"meaning": "数量", "unit": "件", "a": 7, "b": 3, "op": "-", "value": 4}
        judgments.arithmetic(row)
        for invalid in [
            {"op": "eval"},
            {"value": 0},
            {"b": "NaN"},
            {"a": "1e40000"},
            {"a": "非法"},
            {"unit": ""},
        ]:
            with self.assertRaises(ValueError):
                judgments.arithmetic({**row, **invalid})

    def test_sample_window_is_not_a_missing_row(self):
        from kowiki.adaptive.execution import sample_warnings

        s = self.session()
        match = {"T1": "A"}
        table = s.inputs.tables["T1"]
        table[1:] = [[" R1 ", n, 1] for n in range(31)]

        def extent():
            return author.scope_details(s.inputs, author.keyed(s.inputs, match), "R1")["T1"]

        complete = extent()
        self.assertEqual(len(complete["rows"]), 31)
        self.assertIn("32", complete["rows"])
        self.assertFalse(sample_warnings(s, match, "R1"))
        table.extend([["R1", n, 0] for n in range(1000)])
        window = extent()
        self.assertEqual(window["count"], 1031)
        self.assertEqual(window["shown"] + window["omitted"], 1031)
        self.assertTrue(window["truncated"])
        self.assertIn("1031", sample_warnings(s, match, "R1")[0])

    def test_coverage_uses_complete_values_even_when_previews_match(self):
        from kowiki.adaptive import criteria

        s = self.session()
        match = {"T1": "A"}
        table = s.inputs.tables["T1"]
        table[1:] = [
            ["r1", None, 0],
            ["r1", "", 0],
            ["r1", "#N/A", 0],
            *[["r1", n, 0] for n in "ABCDE"],
            *[["r2", n, 0] for n in "ABCDF"],
            *[["r3", n, 0] for n in "EDCBA"],
        ]
        spec = {
            "dimensions": [{"table": "T1", "column": "B", "criterion": "primary", "label": "属性"}],
            "core": ["T1"],
        }
        rows = list(cases.project_rows(s.inputs, author.keyed(s.inputs, match), spec, audit=True))
        self.assertEqual(rows[0]["features"], rows[1]["features"])
        self.assertEqual(rows[0]["locations"][0], [5, 6, 7])
        review = criteria.report(spec, {"r3": True}, rows)
        self.assertEqual((review["groupTotal"], review["groupHits"]), (2, 1))
        selected = next(g for g in review["groups"] if g["picked"])
        self.assertEqual(selected["count"], 2)
        self.assertEqual(selected["picked"], ["r3"])

    def test_explain_omitted_peer_from_frozen_unabridged_values(self):
        from kowiki.adaptive import case_audit

        s = self.session()
        s.put("turns/survey", {"match": {"T1": "A"}})
        s.put("turns/dimensions", {"core": ["T1"]})
        # The feature previews are identical. Only the fifth multi-valued observation differs.
        source = s.inputs
        source.tables["T1"][1:] = [
            *[["r1", x, 0] for x in "ABCDE"],
            *[["r2", x, 0] for x in "ABCDF"],
            *[["r3", None, 0] for _ in range(5)],
            ["r4", "X", None],
            *[["r5", x, "0"] for x in "ABCDE"],
        ]
        pool = {
            "pool": [{"entity": k} for k in ("r2", "r4")],
            "groups": [{"entity": "r2", "count": 3}],
            "dimensions": [
                {"table": "T1", "column": "C", "criterion": "primary", "label": "数量"},
                {"table": "T1", "column": "B", "label": "分类"},
            ],
        }
        data = {}
        case_audit.measure(s, pool, {"r2": ["案例"]}, data)
        # Match the persisted JSON boundary. The representative comes from the original pool.
        index = json.loads(json.dumps(data))
        left = case_audit.selection(index, "r1")
        self.assertIsNone(left["position"])
        g = left["group"]
        self.assertEqual((g["size"], g["candidates"], g["picked"], g["representative"]), (3, 1, 1, "r2"))
        (split,) = g["splits"]
        self.assertTrue(split["different"])
        self.assertEqual(split["other"], index["rows"]["r1"]["values"][1])
        self.assertEqual((split["remain"], split["missing"], split["locations"]), (1, 1, [7, 8, 9]))
        self.assertEqual(case_audit.selection(index, "r2")["position"], 1)
        self.assertNotIn("group", case_audit.selection(index, "r4"))
        self.assertEqual(case_audit.selection(index, "r5")["group"]["size"], 1)
        self.assertIsNone(case_audit.selection(index, "r5")["group"]["representative"])
        index["selection"]["representatives"]["r2"] = 2
        self.assertIsNone(case_audit.selection(index, "r1")["group"]["representative"])

    def test_dimension_budget_preserves_independent_facets(self):
        from types import SimpleNamespace

        fields = [{"table": "T1", "column": c, "label": c} for c in "BCDEFGHIJKLMNOPQRSTUV"]
        proposal = {"needed": True, "core": ["T1"], "reason": "用于选例", "dimensions": fields, "examples": 3}

        def answer(*args, check):
            check(proposal)
            return proposal

        inputs = SimpleNamespace(
            profile={"T1": {"columns": {f["column"]: [] for f in fields}}}, overview=dict
        )
        match = {"T1": "A"}
        selected = cases.dimensions(SimpleNamespace(call=answer, inputs=inputs), {}, {"x": {"T1": [2]}}, match)
        goal = {"fields": [{"table": "T1", "column": "W", "facet": True, "status": "candidate", "label": "批次"}]}
        facets = planning.facets(goal, match, selected)["dimensions"]
        self.assertEqual([d["column"] for d in facets], list("BCDEFGHIJKLMNOPQRSTUVW"))
        self.assertEqual(proposal["dimensions"], fields)

    def test_only_reads_and_real_addresses(self):
        s = self.session()
        for bad in (
            "DELETE FROM T1",
            "SELECT 1",
            "SELECT * FROM sqlite_master",
            "SELECT (SELECT COUNT(*) FROM sqlite_schema), A FROM T1",
            "WITH src AS (SELECT 1) SELECT COUNT(*) FROM src",
            "SELECT load_extension(A) FROM T1",
            "SELECT [A] FROM T1; UPDATE T1 SET [A]='x'",
            "SELECT * FROM T1 JOIN pragma_table_info('T1')",
        ):
            self.assertIn("error", s.inputs.run([{**QUERY, "sql": bad}])["summary"])
        results = s.inputs.run([{**QUERY, "sql": 'SELECT "租约",_row FROM T1'}])["summary"]
        self.assertEqual(results["rows"][0], ["R1", 2])
        self.assertTrue(results["reads"])
        sql = (
            "WITH grp AS (SELECT DISTINCT A FROM T1) "
            "SELECT (SELECT COUNT(*) FROM grp),(SELECT COUNT(*) FROM grp)"
        )
        grouped = s.inputs.run([{**QUERY, "sql": sql}])["summary"]
        self.assertEqual(grouped["reads"], [["T1", "A"]])
        self.assertEqual(grouped["rows"][0][0], grouped["rows"][0][1])
        self.assertEqual(s.inputs.run([QUERY])["summary"]["rows"][0], ["R1", 3, 2])
        match = {"T1": "A"}
        index = author.keyed(s.inputs, match)
        rows = list(
            cases.project_rows(
                s.inputs, index, {"dimensions": [{"table": "T1", "column": "#"}], "core": ["T1"]}
            )
        )
        self.assertEqual(cases.selected(rows, 1)[0]["features"], [1])
        self.assertNotIn("out1@1/line:2", s.history)
        shared = "每月出具实物清单，核对借出的数量和回收状态，差异需要提出复核。" * 4
        repeated = {"d/slide:1": shared + "甲", "d/slide:2": shared + "乙", "d/slide:3": "单独"}
        self.assertEqual(list(families.groups(repeated)), [["d/slide:1", "d/slide:2"]])

    def test_studio_no_registry_no_approval_no_answers_in_runtime(self):
        store = Store(self.root / "studio")
        one = Actor("甲", "developer", (TEAM,))
        two = Actor("乙", "developer", (TEAM,))
        self.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        self.enterContext(
            patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM})
        )
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.enterContext(patch.object(dsh, "run", self.fake))

        def post(b, who=one):
            return service.write(store, b, who, False, lambda: who)

        base = {"op": "create", "mode": "grow", "runtime": "adaptive-delivery/1", "name": "归还复核", "team": TEAM}
        with (
            patch.dict(os.environ, {"KOWIKI_BUILDER_MODEL_TEAMS": "team-other"}),
            self.assertRaises(ValueError),
        ):
            post(base)
        meta = post(base)

        def update(op, who=one, **payload):
            result = post({"op": op, "id": meta["id"], "rev": meta["rev"], **payload}, who)
            meta.update(result)

        def get(op="detail"):
            return service.get(store, {"op": op, "id": meta["id"]}, one, False)

        self.assertFalse(get()["items"])
        update("contract", deliver="租借核对")
        with self.assertRaises(ValueError):
            update("grow", authorized=True)
        for name, use, raw in [
            ("表.csv", "pastIn", TABLE),
            ("交付.txt", "pastOut", HISTORY),
            ("手册.txt", "guide", "通用手册内容"),
            ("清单.txt", "elements", "专家关注归还方式"),
        ]:
            update(
                "upload",
                name=name,
                use=use,
                case="S1",
                scope="通用",
                authorized=True,
                edition="v1",
                data=base64.b64encode(raw.encode()).decode(),
            )
        for forbidden in ("connect", "learn", "resolve", "grow"):
            with self.assertRaises(ValueError):
                update(forbidden)
        for _ in range(7):
            update("grow", authorized=True)
        self.assertTrue(get()["growth"]["waiting"])
        self.assertTrue(any("通用手册内容" in p for p in self.fake.prompts))
        self.assertTrue(any("专家关注归还方式" in p and "elements" in p for p in self.fake.prompts))
        self.assertTrue(any("动作说明写给业务专家" in p for p in self.fake.prompts))
        self.assertEqual(get()["gates"]["steps"][2]["view"], "preview")
        self.assertFalse(get()["gates"]["canRunTrial"])
        self.assertTrue(get("graph")["agent"]["decisions"])
        with self.assertRaisesRegex(ValueError, "本轮学习"):
            update("change", kind="object", title="不应落库", body="待访谈", why="预览")
        self.assertFalse(get()["changes"])
        with self.assertRaises(ValueError):
            update("grow", authorized=True)
        update("replyGrowth", two, key="chase", fields={x: "审阅记录原文" for x in "DORA"})
        update("grow", authorized=True)
        detail = get()
        self.assertFalse(detail["simulationOnly"])
        self.assertNotIn("learned", detail)
        self.assertEqual(detail["gates"]["step"], 3)
        graph = get("graph")
        self.assertEqual(len(graph["graph"]["objects"]), 2)
        self.assertIn("business.chase", graph["agent"]["decisions"])
        wording = graph["reading"]["reviews"]["business.chase"]["logic"][0]
        self.assertEqual(wording["text"], "核对日期及实物，未到期不能视为逾期。")
        self.assertEqual({v["kind"] for v in wording["sources"]}, {"interview"})
        self.assertEqual(wording["sources"][0]["quote"], "审阅记录原文")
        self.assertFalse(wording["writes"])
        with self.assertRaises(ValueError):
            update("trial", scope="范围")
        update("trial", scope="范围", consent=True)
        result = get()
        self.assertTrue(result["attempts"])
        self.assertNotIn("审阅记录原文", self.fake.prompts[-1])
        data = service.download(
            store, {"id": meta["id"], "what": "deck", "key": result["attempts"][0]["id"]}, one, False
        )
        self.assertTrue(any(isinstance(x, bytes) and len(Presentation(BytesIO(x)).slides) == 3 for x in data))
        with self.assertRaises(ValueError):
            update("submit")
        with self.assertRaises(ValueError):
            update("reflectGrowth")
        update("reflectGrowth", authorized=True)
        self.assertEqual(get()["growth"]["next"], "improve")
        update("grow", authorized=True)
        self.assertEqual(get()["growth"]["version"], "reviewed")
        self.assertFalse(get()["gates"]["trial"])
        self.assertEqual(get()["attempts"][0]["id"], result["attempts"][0]["id"])
        with self.assertRaises(ValueError):
            update("reflectGrowth", authorized=True)
