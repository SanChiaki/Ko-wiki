"""Exercise both learning pilots without a Studio, real files, or a network provider."""
from __future__ import annotations

import io
import json
import os
import sqlite3
import unittest
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from openpyxl import Workbook

from kowiki import sources
from kowiki.agent.authoring import checkpoint_store, collection, pages, pilot_reading, reading, selection, study_inbox
from kowiki.agent.authoring.session import InvalidTurn, Session, load, save
from kowiki.tests import test_study_checkpoints as checkpoints
from kowiki.tests import test_unified_study as unified
from kowiki.tests.test_complete_study import answer


QUESTION = "在责任人裁定之前，能否发出通知？"


def observations(prompt):
    head, data = prompt.split("\n材料\n", 1)
    if pilot_reading.GRID not in head and pilot_reading.PASSAGES not in head:
        return None
    data = json.JSONDecoder().raw_decode(data)[0]
    if "grid" in data:
        rows = list(pilot_reading.unpack(data["grid"]))
        key = rows[0]["source"].rsplit("!", 1)[-1]
    else:
        rows = list(data["passages"].values())
        key = 1
    ref = rows[0]["source"].split("/", 1)[0]
    return ref, rows, {
        "summary": "按原件保留这项观察。", "role": "input", "reason": "项目原文", "credibility": "high",
        "points": [{"id": key, "key": "P3", "quote": rows[0]["text"][:27],
                    "finding": "这项事实仅适用于当前记录。", "kind": "fact"}],
        "basis": "P3", "topics": [],
    }


def question(value):
    value["ask"] = {"focus": QUESTION, "impact": "通知时机", "basis": "P3"}


def focused(prompt, fallback, **kw):
    if "为每项访谈设计" in prompt.split("\n材料\n", 1)[0]:
        # This pilot asks when to notify. The reply does not define numerical
        # behavior that could distinguish the two candidate decisions.
        return answer(prompt, {"rules": [{"decision": "chase", "pending": "缺少两种处理时机的明确判据"}]})
    if "你负责向专家请教" in prompt:
        return answer(prompt, {"sessions": [{"decision": "chase", "case": "两次记录中的处理不一致。",
                                             "impact": "影响发通知的时机。", "focus": QUESTION}], "pending": []})
    return fallback(prompt, **kw)


def large_table(rows=4000):
    return "编号,描述,数量\n" + "".join(f"{i},原文仍须逐字可查,{i % 9}\n" for i in range(rows))


class ReadingPilot(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.study = self.fx.study
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_WORKERS="1",
                                     KOWIKI_STUDY_CHECKPOINT_FILES="50", KOWIKI_STUDY_CHECKPOINT_SECONDS="600"))
        self.fx.mock.side_effect = self.model
        self.seen, self.calls = defaultdict(list), []
        self.inspect = lambda *args: None

    def model(self, prompt, **kw):
        entry = observations(prompt)
        if not entry:
            return self.fx.transport(prompt, **kw)
        ref, rows, value = entry
        self.seen[ref].extend(rows)
        self.calls.append(ref)
        self.inspect(ref, rows, value)
        return answer(prompt, value)

    def init(self, *args):
        return self.fx.register("--pilot", "reading", "--early-input", "doc1@1", *args)

    def test_current_agent_handles_interleaved_reading_and_questions(self):
        from kowiki.agent import host

        self.fx.put("A.csv", checkpoints.growth.TABLE)
        self.fx.put("B.txt", "供核对的参考")
        self.init("--pilot", "questions")

        def exchange(prompt, images, timeout):
            return self.model(prompt, timeout=timeout)[0].encode()

        with patch.object(host, "_files", exchange), patch.dict(os.environ, KOWIKI_STUDY_WORKERS="8"):
            result = self.fx.call("learn", "--host", "--summary")
        self.assertTrue(result["done"])
        self.assertIn("inbox", result["result"])
        self.assertEqual(result["result"]["coverage"]["workers"], 1)
        self.fx.mock.assert_not_called()

    def test_retry_guidance_cannot_be_added_to_an_unregistered_projection(self):
        self.fx.pair()
        self.fx.register()
        self.fx.learn()
        parent = Session(self.study)
        child = collection.ability(parent)
        self.assertFalse(child.pilot_feedback)
        self.assertNotIn("pilotFeedback", child.manifest)
        save(child.path / "intake.json", {**child.manifest, "pilotFeedback": True})
        with self.assertRaisesRegex(ValueError, "校验反馈"):
            collection.ability(parent)
        save(self.study / "intake.json", {**parent.manifest, "pilotFeedback": True})
        with self.assertRaisesRegex(ValueError, "校验反馈"):
            Session(self.study)

    def test_blind_role_then_goal_sensitive_question_without_keyword_filters(self):
        path = self.fx.put("A.csv", checkpoints.growth.TABLE)
        self.inspect = lambda ref, rows, value: question(value)
        decisions = {"只核实数量，今天不用问我": "omit", "请和我确认每项通知授权": "ask"}
        neutral, scopes = [], []

        def respond(prompt, **kw):
            if pilot_reading.FOCUS in prompt:
                task = json.loads(prompt.split("\n材料\n", 1)[1])
                scopes.append(task["goal"])
                self.assertEqual(task["proposal"]["focus"], QUESTION)
                self.assertEqual(task["point"]["source"], "doc1@1/data!A1")
                return answer(prompt, {"action": decisions[task["goal"]], "reason": "按本次委托判断。"})
            neutral.append(prompt)
            return self.model(prompt, **kw)

        self.fx.mock.side_effect = respond
        for i, (goal, action) in enumerate(decisions.items()):
            folder = self.fx.tmp / str(i)
            self.fx.call("init", "--materials", path, "--goal", goal, "--pilot", "reading",
                         "--pilot", "questions", "--early-input", "doc1@1", folder=folder)
            result = self.fx.call("learn", "--allow-dsh", folder=folder)
            self.assertEqual(result["inbox"]["open"], int(action == "ask"))
        self.assertEqual(scopes, list(decisions))
        self.assertEqual(len(neutral), 2)
        self.assertEqual(neutral[0], neutral[1])
        self.assertFalse(any(goal in neutral[0] for goal in decisions))

    def test_a_registered_reference_cannot_become_blind_input_at_any_checkpoint(self):
        self.fx.pair()
        self.fx.put("A.csv", "租约,借出,归还,样例答案\nR1,8,5,已处理-H7823\nR2,3,3,待核\n")
        self.fx.put("C.txt", checkpoints.OLD)
        self.fx.put("D.txt", "交接前核对签章。")
        self.fx.register("--pilot", "reading", "--pilot", "questions", "--early-reference", "doc1@1")
        model = checkpoints.Revisions()

        def respond(prompt, **kw):
            if entry := observations(prompt):
                ref, _, value = entry
                value.update(project="", role={"doc1@1": "input", "doc2@1": "history"}.get(ref, "reference"))
                return answer(prompt, value)
            return focused(prompt, model, **kw)

        self.fx.mock.side_effect = respond
        with patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="2"):
            result = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(result["route"]["mode"], "knowledge")
        self.assertEqual(result["route"]["roles"]["doc1@1"], "unclear")
        self.assertIn("doc1@1", result["route"]["reason"])
        self.assertFalse(model.blind)
        self.assertEqual(result["checkpoint"]["trials"], 0)
        self.assertFalse((self.study / "ability").exists())

    def test_early_evidence_and_one_worker_take_the_short_document_before_the_tail(self):
        self.fx.put("A.csv", large_table(6300))
        self.fx.put("B.txt", "短说明提供另一项证明")
        self.init("--pilot", "questions")
        s = Session(self.study)

        def check(ref, rows, value):
            if len(self.calls) == 1:
                question(value)
            if ref == "doc2@1":
                self.assertTrue(checkpoint_store.running(s.path))
                view = self.fx.call("notes", "--ref", "doc1@1")
                self.assertTrue(view["partial"] and view["provisional"])
                self.assertEqual((view["completedBlocks"], view["rows"][0]["source"]), (1, "doc1@1/data!A1"))
                self.assertEqual(self.fx.call("pages")["rows"], [])
                item, = self.fx.call("inbox")["items"]
                self.assertEqual(item["focus"], QUESTION)
                self.assertFalse(item["delivered"])
                ack = self.fx.call("inbox", "--by", "接收端", "--ack", item["id"])
                self.assertTrue(ack["items"][0]["delivered"])
                value["role"] = "reference"
            if len(self.calls) == 3:
                self.assertEqual(self.fx.call("pages")["rows"][0]["ref"], "doc2@1")
                self.assertEqual(self.fx.call("inbox")["open"], 1)

        self.inspect = check
        result = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(self.calls[:3], ["doc1@1", "doc2@1", "doc1@1"])
        self.assertEqual(result["status"], "complete")
        self.assertEqual(result["inbox"]["open"], 1)
        self.assertNotIn("partial", self.fx.call("notes", "--ref", "doc1@1"))
        self.assertEqual(result["coverage"]["files"][0]["locations"], 6301 * 3)
        self.assertEqual(len(self.seen["doc1@1"]), 6301 * 3)
        self.assertEqual([r["source"].split("/")[1] for r in self.seen["doc1@1"]],
                         [k for k, _ in sources.native_units(s.source.get("doc1@1")[1])])
        self.fx.mock.reset_mock()
        self.fx.call("learn", "--allow-dsh")
        self.fx.mock.assert_not_called()
        self.assertEqual(len(self.fx.call("inbox")["items"]), 1)

    def test_transport_preserves_every_offset_and_coordinate_including_fallbacks(self):
        book = Workbook()
        sheet = book.active
        sheet.title = "现场!表"
        sheet.append(["代号", "数量", "有无", "原文"])
        sheet.append([None, 0, False, "    "])
        sheet.append([None, None, None, None])
        sheet.append(["L1", -2.7, True, "长" * 21000])
        sheet.append(["尾", 2.3, False, "下一行"])
        book.create_sheet("另一页").append(["另一个值"])
        data = io.BytesIO()
        book.save(data)
        self.fx.put("A.xlsx", data.getvalue())
        self.fx.put("B.md", "代表\n" + "可恢复" * 23000)
        self.init()
        s = Session(self.study)
        for n, meta in enumerate(s.manifest["files"], 1):
            files = reading.file_counts(meta, [])
            ref = meta["ref"]
            raw = list(reading._entries(s, meta, []))
            expected, actual = defaultdict(str), defaultdict(str)
            for row in raw:
                expected[row["source"]] += row["text"]
            for _, _, block in reading.jobs_for(s, n, meta, [], files):
                for row in (pilot_reading.unpack(block) if isinstance(block, dict) else block):
                    self.assertEqual(len(actual[row["source"]]), row["offset"])
                    actual[row["source"]] += row["text"]
            self.assertEqual(actual, expected)
            self.assertEqual(files["locations"], len(expected))
            self.assertEqual(files["characters"], sum(map(len, expected.values())))
        self.fx.call("learn", "--allow-dsh", "--once")
        self.assertTrue(any(row["text"] == "False" for row in self.seen["doc1@1"]))
        self.assertTrue(any(row["text"] == "0" for row in self.seen["doc1@1"]))
        self.assertNotIn("doc1@1/现场!表!A3", str(self.seen))

    def test_four_workers_do_not_starve_a_later_file_and_completion_order_is_stable(self):
        for k in "ABCD":
            self.fx.put(k + ".csv", large_table(4800))
        self.fx.put("E.txt", "短文")
        self.init()
        with patch.dict(os.environ, KOWIKI_STUDY_WORKERS="4"):
            self.fx.call("learn", "--allow-dsh", "--once")
        self.assertLess(self.calls.index("doc5@1"), len(self.calls) - 1)
        s = Session(self.study)
        record = s.get("reading-" + s.get("batch")["reading"])
        self.assertEqual([n["ref"] for n in record["notes"]], sorted(self.calls))
        for ref, rows in self.seen.items():
            self.assertEqual(len({r["source"] for r in rows}), len(rows))

    def test_no_disclosure_for_unknown_or_contradicted_role_including_restart(self):
        self.fx.put("A.csv", large_table())
        self.fx.put("B.md", "另一项未授权原文")
        self.init("--pilot", "questions")
        s = Session(self.study)

        def change(ref, rows, value):
            if len(self.calls) == 1:
                question(value)
            if ref == "doc1@1" and len(self.calls) > 1:
                value["role"] = "holdout"

        self.inspect = change
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "隔离"):
                self.fx.call("learn", "--allow-dsh")
            self.assertFalse((s.path / "early-findings/doc2@1.json").exists())
            self.assertFalse((s.path / "knowledge").exists())
            self.assertEqual(study_inbox.snapshot(s)["items"], [])
            with self.assertRaises(ValueError):
                pages.findings(s, "doc1@1", 0)

    def test_no_topics_still_require_valid_basis_quote_and_nonempty_point(self):
        self.fx.put("A.csv", "列一,列二\n值一,值二")
        self.init()
        s = Session(self.study)
        meta = s.manifest["files"][0]
        job = next(reading.jobs_for(s, 1, meta, [], reading.file_counts(meta, [])))
        for n, mutate in enumerate((lambda r: r.update(basis="P7"),
                                    lambda r: r["points"][0].update(quote="伪造"),
                                    lambda r: r["points"][0].update(id="ZZ99"),
                                    lambda r: r.update(points=[]), question)):
            self.inspect = lambda _, rows, value: mutate(value)
            with self.assertRaises(ValueError):
                reading._read(s, ("bad-" + str(n), *job[1:]))
        self.inspect = lambda *args: None
        self.assertEqual(reading._read(s, job)["topics"], [])

    def test_on_interruption_no_double_delivery_and_stale_authorization_is_refused(self):
        self.fx.put("A.csv", large_table(5100))
        self.init("--pilot", "questions")

        def pause(ref, rows, value):
            if len(self.calls) == 1:
                question(value)
            if len(self.calls) > 1:
                raise ValueError("中途停止")

        self.inspect = pause
        with self.assertRaisesRegex(ValueError, "中途停止"):
            self.fx.call("learn", "--allow-dsh")
        item, = self.fx.call("inbox")["items"]
        self.assertEqual(self.fx.call("notes", "--ref", "doc1@1")["completedBlocks"], 1)
        self.inspect = lambda *args: None
        self.fx.call("learn", "--allow-dsh")
        item2, = self.fx.call("inbox")["items"]
        self.assertEqual(item, item2)
        self.assertEqual(sum(row["source"].endswith("!A1") for row in self.seen["doc1@1"]), 1)
        path = self.study / "early-findings/doc1@1.json"
        save(path, {**load(path), "role": "history"})
        self.assertEqual(self.fx.call("inbox")["items"], [])
        with self.assertRaises(ValueError):
            self.fx.call("inbox", "--ack", item["id"], "--by", "甲")
        with self.assertRaises(ValueError):
            self.fx.learn()

    def test_registration_does_not_enlarge_scope(self):
        self.fx.put("A.txt", "一般材料")
        for bad in (("--pilot", "reading", "--early-input", "doc3@1"),
                    ("--pilot", "questions", "--early-input", "doc1@1"),
                    ("--pilot", "reading", "--early-input", "doc1@1", "--early-reference", "doc1@1"),
                    ("--pilot", "questions", "--pilot-team", "team-nobody")):
            with self.assertRaises(ValueError):
                self.fx.register(*bad)
        self.fx.register()
        self.assertNotIn("pilot", Session(self.study).manifest)
        with self.assertRaises(ValueError):
            self.fx.call("inbox")

    def test_a_bad_model_result_keeps_its_file_incomplete_but_not_the_rest(self):
        self.fx.put("A.md", "引文有问题的资料")
        self.fx.put("B.md", "可独立处理的证据")
        self.init()

        def bad(ref, rows, value):
            if ref == "doc1@1":
                value["points"][0]["quote"] = "杜撰"

        self.inspect = bad
        with self.assertRaisesRegex(ValueError, "未通过校验"):
            self.fx.call("learn", "--allow-dsh")
        self.assertEqual([x["ref"] for x in self.fx.call("pages")["rows"]], ["doc2@1"])
        self.assertNotIn("reading", load(self.study / "batch.json"))
        self.inspect = lambda *args: None
        self.assertEqual(self.fx.call("learn", "--allow-dsh")["status"], "complete")
        self.assertEqual(self.calls.count("doc2@1"), 1)

    def test_held_cells_use_lossless_passages_without_a_header_copy(self):
        self.fx.put("A.csv", "编号,封存表头\nR1,隐藏对照\nR2,10\n")
        self.init()
        s = Session(self.study)
        s.manifest["hold"] = ["doc1@1/data!B1", "doc1@1/data!B2"]
        meta = s.manifest["files"][0]
        items = list(reading.jobs_for(s, 1, meta, [], reading.file_counts(meta, [])))
        self.assertTrue(all(isinstance(job[2], list) for job in items))
        for job in items:
            reading._read(s, job)
        sent = str(self.fx.mock.call_args_list)
        self.assertNotIn("封存表头", sent)
        self.assertNotIn("隐藏对照", sent)
        self.assertIn("R2", sent)

    def test_damaged_inbox_is_not_reinitialized_as_a_new_empty_inbox(self):
        self.fx.put("A.md", "现场记录")
        self.init("--pilot", "questions")
        (self.study / study_inbox.NAME).write_bytes(b"bad data" * 300)
        with self.assertRaisesRegex(ValueError, "学习问题"):
            self.fx.call("inbox")
        self.assertEqual((self.study / study_inbox.NAME).read_bytes(), b"bad data" * 300)

    def test_question_content_is_bound_to_its_scope_and_auditable(self):
        self.fx.put("A.md", "一个尚无定论的现场分歧")
        self.init("--pilot", "questions")
        self.inspect = lambda ref, rows, value: question(value)
        self.fx.call("learn", "--allow-dsh")
        item, = self.fx.call("inbox")["items"]
        self.fx.call("reply", "--by", "专家", "--question", item["id"], "--request", "1", stdin="暂缓")
        db = sqlite3.connect(self.study / study_inbox.NAME)
        try:
            with db:
                db.execute("UPDATE events SET body=replace(body,'暂缓','执行') WHERE kind='reply'")
        finally:
            db.close()
        with self.assertRaisesRegex(ValueError, "答复已改变"):
            self.fx.call("inbox")


class QuestionPilot(unittest.TestCase):
    def setUp(self):
        t = checkpoints.Checkpoints()
        self.addCleanup(t.doCleanups)
        t.setUp()
        self.fx, self.model = t.fx, t.model
        self.fx.pair()
        self.fx.put("C.txt", checkpoints.OLD)
        for name in "DEFG":
            self.fx.put(name + ".txt", "归档时核对收件人和日期，附件" + name)
        self.fx.register("--pilot", "questions", "--agent-name", "审核助手")
        self.s = Session(self.fx.study)
        self.visited = []
        self.fx.mock.side_effect = self.respond
        self.interact = lambda item: None

    def respond(self, prompt, **kw):
        if selection.READ in prompt:
            self.visited.append(prompt)
            if len(self.visited) == 4:
                self.assertTrue(checkpoint_store.running(self.s.path))
                self.assertFalse((self.s.path / "ability").exists())
                self.item, = study_inbox.snapshot(self.s)["items"]
                self.assertEqual(self.item["focus"], QUESTION)
                self.interact(self.item)
        return focused(prompt, self.model, **kw)

    def _retry_checkpoint(self, step):
        attempts, reads = [], []

        def reject(prompt, **kw):
            head = prompt.split("\n材料\n", 1)[0]
            if selection.READ in head:
                reads.append(prompt)
            if step in head:
                attempts.append(len(reads))
                return answer(prompt, {"invalid": True})
            return focused(prompt, self.model, **kw)

        self.fx.mock.side_effect = reject
        with self.assertRaises(InvalidTurn):
            collection.advance(self.s, allow_images=True)
        self.assertEqual(set(attempts), {3})
        self.assertEqual(len(reads), 7)
        self.assertTrue(pages.findings(self.s, "doc7@1", 0)["rows"])
        self.assertNotIn("reading", self.s.get("batch"))
        self.assertFalse(study_inbox.snapshot(self.s)["items"])
        self.assertFalse((self.s.path / "ability").exists())
        self.fx.mock.side_effect = self.respond
        restored = self.fx.learn()
        self.assertFalse(self.visited)
        self.assertEqual(restored["status"], "waiting")
        self.assertEqual(restored["waiting"][0][0], "chase")
        entry, = study_inbox.snapshot(self.s)["items"]
        self.assertEqual(entry["focus"], QUESTION)

    def test_invalid_interview_does_not_strand_other_materials_or_ask_a_bad_question(self):
        self._retry_checkpoint("你负责向专家请教")

    def test_invalid_checkpoint_does_not_strand_other_materials_or_repeat_reads(self):
        self._retry_checkpoint("你是知识库编辑")

    def test_interview_retry_identifies_the_duplicate_and_unknown_decision(self):
        repairs = []

        def retry(prompt, **kw):
            original = self.respond(prompt, **kw)
            if "你负责向专家请教" not in prompt.split("\n材料\n", 1)[0]:
                return original
            raw = json.loads(original[0])
            row, = raw["sessions"]
            if "上次输出有误" not in prompt:
                raw["sessions"].append(dict(row, focus="还有别的疑问吗？"))
            elif "第 2 项重复使用判断 'chase'" in prompt:
                repairs.append("duplicate")
                row["decision"] = "unknown"
            else:
                self.assertIn("第 1 项未找到判断 'unknown'", prompt)
                repairs.append("unknown")
            return answer(prompt, raw)

        self.fx.mock.side_effect = retry
        result = self.fx.learn()
        self.assertEqual(repairs, ["duplicate", "unknown"] * 2)
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(len(result["waiting"]), 1)
        self.assertEqual(self.item["focus"], QUESTION)

    def test_preview_and_full_study_can_repair_unusable_source_keys(self):
        hints = []

        def retry(prompt, **kw):
            original = self.respond(prompt, **kw)
            if "你从空白开始" not in prompt.split("\n材料\n", 1)[0]:
                return original
            raw = json.loads(original[0])
            row = raw["requirements"][0]
            repair = "上次输出有误" in prompt
            if repair:
                self.assertIn("第 1 项 sources", prompt)
                self.assertIn("doc1@1/T1", prompt)
                self.assertIn("doc1@1:T1.A", prompt)
                hints.append(prompt)
            row["sources"] = ["doc1@1:T1.B"] if repair else ["doc1@1/data!B2"]
            return answer(prompt, raw)

        self.fx.mock.side_effect = retry
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.assertGreaterEqual(len(hints), 2)
        discovery = collection.ability(self.s).verified_turn("discover")
        self.assertEqual(discovery["requirements"][0]["sources"], ["doc1@1:T1.B"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.fx.mock.assert_not_called()

    def test_questions_only_receives_specific_feedback_on_invalid_links(self):
        repairs = []

        def retry(prompt, **kw):
            original = self.respond(prompt, **kw)
            if "你是知识库编辑" not in prompt.split("\n材料\n", 1)[0] or repairs:
                return original
            if "上次输出有误" in prompt:
                self.assertIn("1→2(", prompt)
                repairs.append(prompt)
                return original
            raw = json.loads(original[0])
            raw["links"] = [{"from": 1, "to": 2, "relation": "unknown", "reason": "待核对的关系"}]
            return answer(prompt, raw)

        self.fx.mock.side_effect = retry
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.assertEqual(len(repairs), 1)

    def test_unanswered_question_does_not_hold_a_worker_or_bypass_final_gate(self):
        def confirm(item):
            self.assertFalse(item["delivered"])
            after = self.fx.call("inbox", "--ack", item["id"], "--by", "接收端")
            self.assertTrue(after["items"][0]["delivered"])
            self.assertEqual(after["open"], 1)

        self.interact = confirm
        result = self.fx.learn()
        self.assertEqual(len(self.visited), 7)
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(result["waiting"][0][0], "chase")
        self.assertTrue(result["inbox"]["plan"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.fx.mock.assert_not_called()
        with self.assertRaisesRegex(ValueError, "问题已更新"):
            self.fx.call("reply", "--question", self.item["id"], "--by", "乙", "--request", "new", stdin="迟到")
        self.assertNotIn("revised", result["done"])

    def test_concurrent_retry_unknown_and_human_confirm_are_separate(self):
        def submit(item):
            key = item["id"]
            before = study_inbox.snapshot(self.s, team=True)
            args = {"reply": "此句仅私下记录", "request": "1"}
            with ThreadPoolExecutor(5) as pool:
                saved = list(pool.map(lambda _: study_inbox.receive(self.s, key, "甲", **args), range(10)))
            self.assertEqual(len({r["id"] for r in saved}), 1)
            self.assertEqual(study_inbox.snapshot(self.s, team=True), before)
            with self.assertRaisesRegex(ValueError, "同一请求编号"):
                study_inbox.receive(self.s, key, "甲", **{**args, "reply": "不同内容"})
            self.private = saved[0]["id"]
            self.unknown = study_inbox.receive(self.s, key, "乙", reply="暂时未知", request="2", unknown=True,
                                               shared=True)["id"]
            self.assertEqual(study_inbox.snapshot(self.s, team=True)["items"][0]["state"], "unsure")
            self.shared = self.fx.call("reply", "--question", key, "--by", "乙", "--request", "3",
                                       "--share", "--simulated", stdin="暂缓发送，待复点后再处理。")["id"]
            study_inbox.receive(self.s, key, "丙", reply="立即发送。", request="4", shared=True)
            self.assertEqual(study_inbox.snapshot(self.s, team=True)["items"][0]["state"], "conflict")

        self.interact = submit
        result = self.fx.learn()
        self.assertEqual(result["status"], "waiting")
        self.assertEqual(len(self.visited), 7)
        self.assertNotIn("此句仅私下记录", str(self.fx.mock.call_args_list))
        self.assertNotIn("暂缓发送，待复点后再处理", str(self.fx.mock.call_args_list))
        cmd = ("answer", "--decision", "chase", "--by", "复核员", "--from-reply")
        auth = ("--plan", result["inbox"]["plan"], "--confirm-use")
        for bad in ((self.shared,), (self.unknown, *auth), (self.private, *auth),
                    (self.shared, "--plan", "wrong", "--confirm-use")):
            with self.assertRaises(ValueError):
                self.fx.call(*cmd, *bad)
        for _ in range(2):
            self.assertFalse(self.fx.call(*cmd, self.shared, *auth, "--trial-only")["waiting"])
        with self.assertRaisesRegex(ValueError, "试验范围"):
            self.fx.call(*cmd, self.shared, *auth)
        entry, = load(self.s.path / "ability/responses.json")
        self.assertTrue(entry["trialOnly"])
        self.assertTrue(entry["simulated"])
        self.assertEqual(entry["origin"]["reply"], self.shared)
        self.assertEqual(entry["origin"]["by"], "乙")
        self.assertEqual(self.fx.learn()["status"], "complete")
        self.assertTrue(load(self.s.path / "ability/revised.json")["simulated"])
        follow = load(self.s.path / "ability/corrections.json")
        self.assertTrue(follow["simulated"] and follow["trialOnly"])
        self.assertIn("pending", follow["rules"][0])

    def test_restart_reconciles_a_committed_question_before_issuing_new_calls(self):
        original = study_inbox.reconcile

        def crash(archive):
            if archive.drafts:
                raise RuntimeError("模拟提交后进程中断")
            return original(archive)

        with patch.object(study_inbox, "reconcile", side_effect=crash):
            with self.assertRaisesRegex(RuntimeError, "进程中断"):
                collection.advance(self.s, allow_images=True)
        self.assertEqual(len(self.visited), 3)
        self.assertEqual(study_inbox.snapshot(self.s)["open"], 0)
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.assertEqual(self.item["state"], "open")
        self.assertEqual(len(self.visited), 7)



class ExplicitPair(unittest.TestCase):
    """The pre-labelled CLI entry must honor the same permissions as Studio."""
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="3", KOWIKI_STUDY_WORKERS="1"))
        self.reader = checkpoints.Reader()
        self.args = ["init", "--input", self.fx.put("input.csv", checkpoints.growth.TABLE),
                     "--history", self.fx.put("past.txt", checkpoints.growth.HISTORY),
                     "--hold", "out1@1/line:2", "--goal", "核对借还记录"]
        for k in "ABC":
            self.args.extend(["--reference", self.fx.put(k + ".md", "交接记录" + k)])
        self.fx.mock.side_effect = self.respond
        self.received = []
        self.blind = []

    def respond(self, prompt, **kw):
        if "images" in kw:
            return checkpoints.flash(prompt, **kw)
        self.assertNotIn("封存金标", prompt)
        if "还没有任何本体" in prompt or "你是出稿人" in prompt:
            self.blind.append(prompt)
        if reading.READ in prompt and "交接记录B" in prompt:
            for item in self.fx.call("inbox")["items"]:
                if item["origin"] == "preview":
                    reply = self.fx.call("reply", "--question", item["id"], "--request", "m1", "--by", "乙",
                                         "--share", "--simulated", stdin="应先核对复点单。")
                    self.received.append(reply["id"])
        if entry := observations(prompt):
            question(entry[2])
            return answer(prompt, entry[2])
        return focused(prompt, self.reader, **kw)

    def test_ambiguous_input_never_reaches_blind_trials_while_independent_files_finish(self):
        self.fx.put("input.csv", "租约,借出,归还,原审批结论\nR1,8,5,暂停追收-X723\nR2,3,3,待定\n")

        def ambiguous(prompt, **kw):
            if entry := observations(prompt):
                return answer(prompt, {**entry[2], "role": "unclear", "reason": "混合输入和历史答案"})
            return self.respond(prompt, **kw)

        self.fx.mock.side_effect = ambiguous
        self.fx.call(*self.args, "--pilot", "reading", "--pilot", "questions", "--early-input", "in1@1")
        for _ in range(2):
            with self.assertRaisesRegex(ValueError, "暂停试做"):
                self.fx.call("learn", "--allow-dsh")
            self.assertFalse(self.blind)
            self.assertFalse((self.fx.study / "progress.json").exists())
            self.assertTrue((self.fx.study / "working-notes/ref3@1.json").exists())
            self.assertFalse(self.fx.call("inbox")["items"])

    def test_paired_cli_can_continue_and_confirm_only_after_final_review(self):
        self.fx.call(*self.args, "--pilot", "reading", "--pilot", "questions", "--early-input", "in1@1")
        result = self.fx.call("learn", "--allow-dsh")
        self.assertTrue(result["waiting"])
        self.assertEqual(len(self.received), 1)
        self.assertTrue(self.blind)
        self.assertNotIn(QUESTION, str(self.blind))
        self.assertNotIn("应先核对复点单", str(self.fx.mock.call_args_list))
        self.assertEqual(result["inbox"]["open"], 1)
        self.assertEqual(result["inbox"]["plan"], self.fx.call("status", "--summary")["inbox"]["plan"])
        self.fx.call("answer", "--decision", "chase", "--by", "复核人", "--plan", result["inbox"]["plan"],
                     "--from-reply", self.received[0], "--confirm-use")
        self.assertEqual(self.fx.call("learn", "--allow-dsh")["next"], None)
        self.assertTrue(load(self.fx.study / "revised.json")["simulated"])

    def test_paired_registration_checks_roles_and_consent_on_resume(self):
        for option, ref in [("--early-input", "out1@1"), ("--early-input", "ref1@1"),
                            ("--early-reference", "out1@1"), ("--early-reference", "in1@1")]:
            with self.assertRaisesRegex(ValueError, "用途"):
                self.fx.call(*self.args, "--pilot", "reading", option, ref)
        self.args.extend(("--reference", self.fx.put("image.png", checkpoints.bitmap())))
        self.fx.call(*self.args, "--pilot", "reading", "--pilot", "questions", "--early-input", "in1@1")
        one = self.fx.call("learn", "--allow-dsh", "--allow-images", "--once")
        self.assertEqual(one["done"], ["discover"])
        self.assertEqual(one["inbox"]["open"], 1)
        self.assertEqual(one["vision"]["read"], 1)
        with self.assertRaisesRegex(ValueError, "授权"):
            self.fx.call("learn", "--allow-dsh")
        resumed = self.fx.call("learn", "--allow-dsh", "--allow-images")
        self.assertTrue(resumed["waiting"])
        self.assertEqual(resumed["checkpoint"]["trials"], 1)
        self.assertEqual(resumed["inbox"]["open"], 1)
