"""The learner is free to stop, seek evidence, change methods, or leave a gap."""
from __future__ import annotations

import json
import os
import sqlite3
import unittest
from unittest.mock import patch

from kowiki.agent.authoring import pilot_reading, study_inquiry, study_inbox
from kowiki.agent.authoring.session import Session, load, save
from kowiki.tests import test_study_pilots as pilots
from kowiki.tests import test_unified_study as unified
from kowiki.tests.test_complete_study import answer

RULE = "已签批，复点前暂停通知。"
OTHER = "另一项目的资料不属于此次调查范围。"


class Inquiry(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1"))
        self.fx.put("A.csv", "登记,实发,点收\n" + "".join(
            f"J{i},{i+1},{i+1-int(i == 84)}\n" for i in range(100)
        ))
        self.fx.put("B.md", RULE)
        self.fx.put("C.md", OTHER)
        self.fx.register("--pilot", "reading", "--pilot", "questions",
                         "--early-input", "doc1@1", "--early-reference", "doc2@1",
                         "--goal", "核实移交与通知的依据")
        self.s = Session(self.fx.study)
        self.fx.mock.side_effect = self.respond
        self.turns = []
        self.action = lambda data: {"findings": [], "pending": ["缺少本次适用范围。"]}
        self.investigate = True

    def respond(self, prompt, **kwargs):
        if pilot_reading.FOCUS in prompt:
            return answer(prompt, {"action": "ask", "reason": "本次委托明确涉及通知。"})
        if study_inquiry.PROMPT in prompt:
            self.assertNotIn(OTHER, prompt)
            self.assertNotIn("非公开", prompt)
            data = json.JSONDecoder().raw_decode(prompt.split("\n材料\n", 1)[1])[0]
            self.assertEqual(study_inquiry.TABLE_HELP in prompt, bool((data["input"] or {}).get("tables")))
            self.turns.append(data)
            return answer(prompt, self.action(data))
        item = pilots.observations(prompt)
        if not item:
            return self.fx.transport(prompt, **kwargs)
        ref, rows, value = item
        if ref == "doc1@1":
            pilots.question(value)
            if self.investigate:
                value["investigate"] = "核算交接数量，并检查其他依据是否已说明如何处理。"
        else:
            value["role"] = "reference"
        return answer(prompt, value)

    def learn(self):
        return self.fx.call("learn", "--allow-dsh")

    def test_no_required_action_or_extra_turn(self):
        self.investigate = False
        status = self.learn()
        self.assertEqual(status["inbox"]["open"], 1)
        self.assertNotIn("inquiry", status["inbox"])
        self.assertFalse(self.turns)

    def test_optional_question_outage_defers_to_a_goal_aware_review(self):
        self.investigate = False
        original = self.fx.mock.side_effect

        def unavailable(prompt, **kwargs):
            if pilot_reading.FOCUS in prompt:
                raise ValueError("暂时无法核对问题")
            return original(prompt, **kwargs)

        self.fx.mock.side_effect = unavailable
        status = self.learn()
        self.assertEqual(status["wiki"]["sources"], 3)
        self.assertEqual(status["inbox"]["open"], 0)
        turn, = self.turns
        self.assertEqual(turn["goal"], self.s.goal)
        self.assertEqual(turn["questions"], {})
        self.assertIn(pilots.QUESTION, str(turn["checks"]))
        self.assertIn(RULE, str(turn["notes"]))
        self.fx.mock.reset_mock()
        self.assertEqual(self.learn()["inbox"], status["inbox"])
        self.fx.mock.assert_not_called()

    def test_a_bad_receipt_is_not_an_optional_question_failure(self):
        original = self.fx.mock.side_effect

        def mismatch(prompt, **kwargs):
            raw, receipt = original(prompt, **kwargs)
            if pilot_reading.FOCUS in prompt:
                receipt["output_sha256"] = "0" * 64
            return raw, receipt

        self.fx.mock.side_effect = mismatch
        with self.assertRaisesRegex(ValueError, "回执"):
            self.learn()
        self.assertFalse(self.turns)
        self.assertFalse(self.fx.call("inbox")["items"])
        self.assertFalse((self.s.path / "deferred").exists())
        self.fx.mock.side_effect = original
        self.assertEqual(self.learn()["inbox"]["open"], 1)

    def test_agent_can_check_again_after_an_incomplete_and_a_successful_result(self):
        def ask(data):
            self.assertEqual(list(data["available"]), ["doc1@1"])
            self.assertEqual(list(data["input"]["tables"]), ["T1"])
            self.assertEqual(data["input"]["tables"]["T1"]["rows"], 100)
            if len(self.turns) == 1:
                return {"queries": [
                    {"id": "rows", "sql": "SELECT [A] FROM T1", "purpose": "取得原名册"},
                    {"id": "totals", "sql": "SELECT sum([B]-[C]) FROM T1", "purpose": "核算差额"},
                    {"id": "invalid", "sql": "SELECT [A] FROM T2", "purpose": "核实另一张表"},
                ]}
            result = data["results"]
            self.assertFalse(result["R1"]["complete"])
            self.assertTrue(result["R2"]["complete"])
            self.assertEqual(result["R2"]["rows"], [[1]])
            self.assertIn("error", result["R3"])
            if len(self.turns) == 2:
                return {"queries": [{"id": "check", "sql": "SELECT [A],_row FROM T1 WHERE [B] != [C]",
                                     "purpose": "检验是否有正负抵消"}]}
            self.assertEqual(result["R4"]["rows"], [["J84", 86]])
            return {"findings": [
                {"text": "登记 J84 差一件。", "support": ["R2", "R4"]},
                {"text": "本批说明要求复点前暂停通知。", "support": ["E2"], "clarifies": ["Q1"]},
            ], "pending": ["尚缺实际复点日期。"]}

        self.action = ask
        result = self.learn()
        self.assertEqual(result["status"], "needs_examples")
        self.assertEqual(len(self.turns), 3)
        investigation = result["inbox"]["inquiry"]
        self.assertEqual(investigation["notes"]["E2"]["quote"], RULE)
        self.assertEqual(investigation["results"]["R4"]["rows"], [["J84", 86]])
        self.assertEqual(investigation["pending"], ["尚缺实际复点日期。"])
        overview = (self.s.path / result["wiki"]["overview"]).read_text(encoding="utf8")
        self.assertIn("登记 J84 差一件。", overview)
        self.assertIn("doc2@1/line:1", overview)
        self.assertIn("尚缺实际复点日期。", overview)
        inbox = self.fx.call("inbox")
        self.assertEqual((inbox["open"], inbox["toReview"]), (0, 1))
        self.assertEqual(inbox["items"][0]["state"], "evidence")
        self.assertFalse(inbox["items"][0]["replies"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.learn()["inbox"], result["inbox"])
        self.fx.mock.assert_not_called()
        saved = self.s.path / "study-inquiry.json"
        save(saved, {**load(saved), "findings": []})
        with self.assertRaisesRegex(ValueError, "复查记录"):
            self.fx.call("status")

    def test_table_help_describes_the_runtime_without_rewriting_queries(self):
        from kowiki.agent.evidence import SQL_FUNCTIONS

        self.assertIn("SQLite", study_inquiry.TABLE_HELP)
        self.assertIn(", ".join(sorted(SQL_FUNCTIONS)), study_inquiry.TABLE_HELP)
        pattern = "SELECT COUNT(*) FROM T1 WHERE [A] GLOB 'J[0-9][0-9]'"

        def check(data):
            if not data["results"]:
                return {"queries": [
                    {"id": "codes", "purpose": "核实两位编号", "sql": pattern},
                    {"id": "other", "purpose": "检查编码", "sql": "SELECT hex([A]) FROM T1"},
                ]}
            self.assertEqual(data["results"]["R1"]["sql"], pattern)
            self.assertEqual(data["results"]["R1"]["rows"], [[90]])
            self.assertFalse(data["results"]["R2"]["complete"])
            return {"findings": [{"text": "两位编号有九十条。", "support": ["R1"]}], "pending": []}

        self.action = check
        result = self.learn()["inbox"]["inquiry"]
        self.assertEqual(result["status"], "review")
        self.assertEqual(len(self.turns), 2)

    def test_database_setup_failure_cannot_block_pages_or_supply_proof(self):
        def choose(data):
            if not data["results"]:
                return {"queries": [{"id": "q", "purpose": "核实登记数", "sql": "SELECT COUNT(*) FROM T1"}]}
            result = data["results"]["R1"]
            self.assertFalse(result["complete"])
            self.assertIn("error", result)
            if forged:
                return {"findings": [{"text": "已检查完毕。", "support": ["R1"]}], "pending": []}
            return {"findings": [], "pending": ["工具无法核实登记数。"]}

        self.action = choose
        with patch.object(study_inquiry.Inputs, "db", side_effect=sqlite3.OperationalError("too many columns")):
            forged = True
            failed = self.learn()
            self.assertTrue((self.s.path / failed["wiki"]["overview"]).is_file())
            self.assertEqual(failed["inbox"]["inquiry"]["status"], "failed")
            forged = False
            retry = self.learn()
        check = retry["inbox"]["inquiry"]
        self.assertEqual(check["pending"], ["工具无法核实登记数。"])
        self.assertFalse(check["findings"])
        self.assertFalse(check["results"]["R1"]["complete"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.learn()["inbox"], retry["inbox"])
        self.fx.mock.assert_not_called()

    def test_agent_can_finish_with_a_quote_without_querying(self):
        self.action = lambda data: {"findings": [{"text": RULE, "support": ["E2"], "clarifies": ["Q1"]}],
                                    "pending": []}
        status = self.learn()
        self.assertEqual(status["inbox"]["inquiry"]["results"], {})
        self.assertEqual(len(self.turns), 1)

    def test_user_note_and_independent_evidence_can_arrive_in_either_order(self):
        def investigate(data):
            item, = study_inbox.snapshot(self.s)["items"]
            self.key = item["id"]
            study_inbox.receive(self.s, self.key, "专家", request="1", reply="尚无结论", unknown=True, shared=True)
            return {"findings": [{"text": RULE, "support": ["E2"], "clarifies": ["Q1"]}], "pending": []}

        self.action = investigate
        self.learn()
        box = study_inbox.snapshot(self.s, team=True)
        item, = box["items"]
        self.assertEqual(item["state"], "evidence")
        self.assertTrue(item["replies"][0]["unknown"])
        study_inbox.receive(self.s, self.key, "专家", request="2", reply="立即通知", shared=True)
        item, = study_inbox.snapshot(self.s, team=True)["items"]
        self.assertEqual(item["state"], "review")
        self.assertTrue(item["hasEvidence"])
        self.assertEqual(len(item["replies"]), 2)
        self.assertNotIn("立即通知", str(self.fx.mock.call_args_list))
        self.assertEqual(study_inquiry.read(self.s)["findings"][0]["text"], RULE)

    def test_a_rejected_source_leaves_a_visible_scope_gap_before_any_claims(self):
        previous = self.fx.mock.side_effect

        def reject_rule(prompt, **kw):
            item = pilots.observations(prompt)
            if item and item[0] == "doc2@1":
                return answer(prompt, {**item[2], "role": "unclear"})
            return previous(prompt, **kw)

        self.fx.mock.side_effect = reject_rule

        def inspect(data):
            self.assertEqual(data["unavailable"], ["doc2@1"])
            self.assertNotIn(RULE, str(data))
            return {"findings": [{"text": "原件有登记编号。", "support": ["E1"]}], "pending": []}

        self.action = inspect
        result = self.learn()
        view = study_inbox.snapshot(self.s, team=True)["inquiry"]
        self.assertEqual(view["unavailable"], ["doc2@1"])
        self.assertNotIn(RULE, str(view))
        overview = (self.s.path / result["wiki"]["overview"]).read_text(encoding="utf8")
        self.assertLess(overview.index("核查范围不完整"), overview.index("原件有登记编号"))

    def test_an_unreadable_authorized_document_is_an_explicit_gap(self):
        folder = self.fx.tmp / "partial"
        path = self.fx.put("A.csv", "编号,出库\nJ1,3\n")
        empty = self.fx.put("B.md", "  \n")
        self.fx.call("init", "--materials", path, "--materials", empty, "--pilot", "reading",
                     "--pilot", "questions", "--early-input", "doc1@1", "--early-reference", "doc2@1",
                     folder=folder)
        result = self.fx.call("learn", "--allow-dsh", folder=folder)
        self.assertEqual(result["wiki"]["unread"], 1)
        self.assertEqual(self.turns[0]["unavailable"], ["doc2@1"])
        self.assertEqual(self.turns[0]["missingFragments"], ["doc2@1"])
        view = study_inbox.snapshot(Session(folder), team=True)["inquiry"]
        self.assertEqual(view["missingFragments"], ["doc2@1"])
        self.assertIn("没有可复查的文字引文", str(view["pending"]))
        self.assertNotIn("用途待核", str(view["pending"]))

    def test_provisional_drafts_during_tool_use_do_not_become_claims_or_requests(self):
        def respond(data):
            if not data["results"]:
                return {"queries": [{"id": "all", "purpose": "核对接收", "sql": "SELECT COUNT(*) FROM T1"}],
                        "findings": [{"text": "草拟的猜测"}], "asks": [{"focus": "尚未核实"}]}
            return {"findings": [], "pending": [], "asks": [
                {"focus": "是否启用补充约定？", "impact": "复点的适用范围", "basis": "R1"}]}

        self.action = respond
        self.learn()
        box = self.fx.call("inbox")
        self.assertEqual(len(self.turns), 2)
        self.assertNotIn("尚未核实", str(box))
        self.assertNotIn("草拟的猜测", str(box))
        q, = (item for item in box["items"] if item["origin"] == "inquiry")
        self.assertEqual(q["focus"], "是否启用补充约定？")
        self.assertIn("doc1@1", q["case"])
        team = study_inbox.snapshot(self.s, team=True)
        self.assertEqual(team["inquiry"]["evidence"][q["support"]]["rows"], [[100]])
        study_inbox.receive(self.s, q["id"], "专家", reply="现场另定", request="test")
        self.learn()
        self.assertEqual(self.fx.call("inbox")["toReview"], 1)
        self.assertEqual(len(self.turns), 2)

    def test_unapproved_source_or_forged_result_is_not_a_resolution(self):
        self.action = lambda data: {"open": "doc3@1"}
        status = self.learn()
        self.assertEqual(status["inbox"]["inquiry"]["status"], "failed")
        self.assertEqual(status["inbox"]["open"], 1)
        self.assertTrue(status["wiki"])
        item, = self.fx.call("inbox")["items"]
        study_inbox.receive(self.s, item["id"], "甲", request="a", reply="非公开")
        self.action = lambda data: {"findings": [{"text": "虚假结论", "support": ["R42"], "clarifies": ["Q1"]}],
                                    "pending": []}
        self.assertEqual(self.learn()["inbox"]["inquiry"]["status"], "failed")
        self.action = lambda data: {"findings": [], "pending": ["未解决"]}
        self.assertEqual(self.learn()["inbox"]["inquiry"]["status"], "review")
        self.assertEqual(self.fx.call("inbox")["items"][0]["replies"][0]["text"], "非公开")

    def test_new_review_after_failure_preserves_readers_edits_and_is_idempotent(self):
        self.action = lambda data: {"open": "doc3@1"}
        first = self.learn()
        original = self.s.path / first["wiki"]["overview"]
        edited = original.read_text(encoding="utf-8") + "\n\n人工备注，等待交接。\n"
        original.write_text(edited, encoding="utf-8")
        self.fx.mock.reset_mock()
        self.action = lambda data: {"findings": [{"text": RULE, "support": ["E2"], "clarifies": ["Q1"]}],
                                    "pending": []}
        latest = self.learn()
        self.assertTrue(all(study_inquiry.PROMPT in c.args[0] for c in self.fx.mock.call_args_list))
        self.assertEqual(first["wiki"]["overview"], latest["wiki"]["archivedOverview"])
        update = self.s.path / latest["wiki"]["overview"]
        self.assertIn(RULE, update.read_text(encoding="utf-8"))
        self.assertIn(latest["inbox"]["inquiry"]["digest"], update.read_text(encoding="utf-8"))
        self.fx.mock.reset_mock()
        self.assertEqual(self.learn()["wiki"], latest["wiki"])
        self.assertEqual(self.fx.call("status", "--summary")["wiki"], latest["wiki"])
        self.fx.mock.assert_not_called()
        self.assertEqual(original.read_text(encoding="utf-8"), edited)
        self.assertEqual(list(self.s.path.glob("study-overview-*.md")), [update])

    def test_a_prior_wiki_without_new_topics_cannot_mask_a_correction(self):
        self.action = lambda data: {"findings": [{"text": RULE, "support": ["E2"]}], "pending": []}
        base = self.s.path / self.learn()["wiki"]["root"]
        corrected = "本次勘误，复点前可以通知。"
        folder = self.fx.tmp / "later"
        new = self.fx.put("notice.md", corrected)
        self.fx.call("init", "--materials", new, "--base-wiki", base, "--pilot", "reading", "--pilot",
                     "questions", "--early-reference", "doc1@1", folder=folder)

        def respond(prompt, **kwargs):
            if item := pilots.observations(prompt):
                return answer(prompt, {**item[2], "role": "reference", "investigate": "核对最新授权。"})
            return self.respond(prompt, **kwargs)

        self.fx.mock.side_effect = respond
        self.action = lambda data: {"findings": [{"text": corrected, "support": ["E1"]}], "pending": []}
        latest = self.fx.call("learn", "--allow-dsh", folder=folder)["wiki"]
        self.assertEqual(latest["topics"], 0)
        self.assertIn(RULE, (folder / latest["archivedOverview"]).read_text(encoding="utf-8"))
        content = (folder / latest["overview"]).read_text(encoding="utf-8")
        self.assertIn(corrected, content)
        self.assertIn("历史总览", content)
        self.assertNotIn(RULE, content)
        self.fx.mock.reset_mock()
        self.assertEqual(self.fx.call("learn", "--allow-dsh", folder=folder)["wiki"], latest)
        self.fx.mock.assert_not_called()

    def test_large_note_set_allows_the_learner_to_change_the_fragments_in_view(self):
        def choose(data):
            self.assertEqual(set(data["parts"].values()), {"doc1@1", "doc2@1"})
            if len(self.turns) == 1:
                self.assertEqual(data["notes"], {})
                return {"readParts": ["read-file-1-1"]}
            if len(self.turns) == 2:
                self.assertEqual(list(data["notes"]), ["E1"])
                return {"readParts": ["read-file-2-1"]}
            self.assertEqual(list(data["notes"]), ["E2"])
            self.assertEqual(data["notes"]["E2"]["quote"], RULE)
            return {"findings": [{"text": RULE, "support": ["E2"], "clarifies": ["Q1"]}], "pending": []}

        self.action = choose
        with patch.object(study_inquiry, "INLINE_NOTES", 260):
            review = self.learn()["inbox"]["inquiry"]
        self.assertEqual(review["status"], "review")
        self.assertEqual(len(self.turns), 3)
        self.assertEqual(list(review["notes"]), ["E2"])
        self.assertEqual(self.fx.call("inbox")["items"][0]["state"], "evidence")

    def test_out_of_scope_fragment_or_a_hidden_quote_cannot_be_used(self):
        for response in ({"readParts": ["read-file-3-1"]},
                         {"findings": [{"text": "猜测", "support": ["E2"]}], "pending": []}):
            self.action = lambda data: response
            with patch.object(study_inquiry, "INLINE_NOTES", 260):
                result = self.learn()["inbox"]
            self.assertEqual(result["inquiry"]["status"], "failed")
            self.assertEqual(result["open"], 1)

    def test_budget_is_a_gap_not_an_inferred_decision(self):
        self.action = lambda data: {"queries": [{"id": "q", "purpose": "核对总行数",
                                                  "sql": "SELECT COUNT(*) FROM T1"}]}
        with patch.object(study_inquiry, "TURN_BUDGET", 1):
            status = self.learn()
        self.assertEqual(status["inbox"]["inquiry"]["status"], "incomplete")
        self.assertEqual(status["inbox"]["open"], 1)
        self.assertFalse(status["inbox"]["inquiry"]["findings"])
        self.assertEqual(len(self.turns), 1)
