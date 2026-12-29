"""Read actual choices, selected instances and native audits without granting acceptance."""

from copy import deepcopy
import unittest

from kowiki.agent import review
from kowiki.agent.runtime import Run
from kowiki.quality import business, layers
from kowiki.tests.test_alternatives import (
    CHECK, EXTRA, advance, ask, begin, close, count, submit, trial, try_one,
)
from kowiki.tests.test_bound_delivery import COMPUTE, INPUT, RECORD, TOOLS, compute, edit, full, runner


def check(name, path, expected, *, choices=False):
    return {"kind": "business", "label": name,
            "axis": "decision" if path[0] in ("action", "choices") else "calculation",
            "path": ["facts", *path], "op": "oneOf" if choices else "eq", "expected": expected}


def example():
    r = begin(trial(use="proposal"))
    first, last = try_one(r, ask(EXTRA)), try_one(r, ask())
    submit(r, first)
    submit(r, first)
    submit(r, last)
    return close(r)


def observation(*, pause=False):
    b = trial(use="proposal")
    r = Run(b, INPUT, "试做", pin=b["digest"], allow_trial=True, result_tools={TOOLS: compute},
            stop_at_selection=True)
    advance(r, RECORD)
    key = try_one(r, ask())
    if pause:
        advance(r, {"tool": "defer", "gap": "缺少独立盘点记录"})
    else:
        submit(r, key)
    return r.finish(), b["delivery"]["binding"]


class LayerReview(unittest.TestCase):
    def test_choices_keep_exploration_retries_and_final_result_separate(self):
        result = example()
        before = deepcopy(result)
        summary = layers.observe(result, checks=[
            check("本次允许的口径", ["choices", 0, "answers", "measure"], ["仅现存", "其他口径"], choices=True),
            check("单件余量", ["instances", 0, "lots", "007", "数量"], 38),
            check("空日期", ["instances", 0, "lots", "002", "入库日"], None),
            check("零值", ["instances", 0, "lots", "002", "数量"], 0),
            check("原表标识", ["origins", 0, "lots", "007", "key"], "007"),
        ])
        self.assertEqual(result, before)
        self.assertFalse(summary["businessAccepted"])
        a, b, c = summary["layers"]
        self.assertEqual((a["state"], b["state"], c["state"]), ("checked", "checked", "matched"))
        self.assertTrue(any(row["state"] == "equivalent" for row in a["rows"]))
        self.assertIn("首选", str(a))
        self.assertIn("重复", str(a))
        self.assertIn("改选", str(a))
        self.assertIn("data!B3", str(b))
        self.assertIn("回读", str(c))
        self.assertEqual(summary["firstDifference"], "")
        self.assertEqual(summary["result"], result["run"]["resultDigest"])

    def test_wrong_business_answer_does_not_turn_faithful_files_into_errors(self):
        result = example()
        wrong = check("只接受预报", ["choices", 0, "answers", "measure"], EXTRA)
        missing = check("未记录的字段", ["instances", 0, "lots", "007", "缺失"], 1)
        report = layers.observe(result, checks=[wrong, missing])
        self.assertEqual([r["state"] for r in report["layers"]], ["different", "missing", "matched"])
        self.assertEqual(report["firstDifference"], "L1")
        report = layers.observe(result, checks=[check("库存量", ["instances", 0, "lots", "007", "数量"], 39)])
        self.assertEqual(report["firstDifference"], "L2")
        self.assertIn("L1", report["gaps"])

    def test_pause_or_observation_never_claims_final_files(self):
        for pause in (True, False):
            result, binding = observation(pause=pause)
            summary = layers.observe(result, binding=binding)
            self.assertEqual(summary["stage"], "clarification" if pause else "selection")
            self.assertEqual(summary["layers"][2]["state"], "skipped")
            self.assertEqual(summary["layers"][1]["state"], "skipped" if pause else "pending")
            self.assertEqual(summary["layers"][0]["state"], "pending")
            if pause:
                self.assertIn("缺少独立盘点记录", str(summary))
                self.assertNotIn("007", str(summary["layers"][1]))
                self.assertEqual(layers.observe(result, checks=[check("应暂停", ["action"], "pause")])
                                 ["layers"][0]["state"], "checked")

    def test_runtime_adoption_is_not_an_independent_verdict(self):
        r = begin(trial(use="baseline", check=CHECK), checker=count)
        picked = try_one(r, ask())
        try_one(r, ask(EXTRA))
        submit(r, picked)
        report = layers.observe(close(r))
        self.assertIn("未采用", str(report["layers"][0]))
        self.assertIn("与清点逐项一致", str(report))
        self.assertEqual([r["state"] for r in report["layers"]], ["pending", "pending", "matched"])

    def test_internally_consistent_wrong_files_and_absent_evidence(self):
        result = full(runner())
        raw = result["files"]["docx"]
        changed = edit(raw, "word/document.xml", b">38<", b">39<")
        audited = review.report(result["project"], {}, exports={**result["files"], "docx": changed})[0]
        report = layers.observe({**result, "review": audited})
        self.assertEqual(report["firstDifference"], "L3")
        self.assertIn("R3C3", str(report))
        for key in ("alignment", "files", "ok"):
            partial = deepcopy(result["review"])
            del partial["fileCheck"][key]
            self.assertEqual(layers.observe({**result, "review": partial})["layers"][2]["state"], "missing")
        partial = deepcopy(result["review"])
        partial["fileCheck"]["alignment"]["matchesResult"] = False
        self.assertEqual(layers.observe({**result, "review": partial})["firstDifference"], "L3")
        partial = deepcopy(result["review"])
        partial["fileCheck"]["alignment"]["resultDigest"] = "a" * 64
        self.assertEqual(layers.observe({**result, "review": partial})["firstDifference"], "L3")

    def test_old_and_stale_reports_never_borrow_live_records(self):
        self.assertEqual([x["state"] for x in layers.project({})["layers"]], ["missing"] * 3)
        result = full(runner())
        p = {**result["project"], "agentRun": result["run"], "agentReview": result["review"]}
        previous = layers.project(p, current=False)
        self.assertEqual([row["state"] for row in previous["layers"]], ["stale"] * 3)
        self.assertNotIn("007", str(previous))
        self.assertEqual(layers.project(p), layers.observe(result))

    def test_only_checks_targeting_actual_judgments_and_values_are_projected(self):
        facts = {"x": {"label": "盘点", "value": 3, "kind": "input"},
                 "choice": {"label": "决策", "kind": "decision", "value": "等待", "object": "audit",
                            "judgment": {"decision": "audit", "status": "unknown"}}}
        p = {"agentRun": {"kind": "delivery"}, "agentReview": {"active": list(facts)}, "records": facts}
        rows = [check("实物数", ["x"], 3),
                {**check("判断", ["@decision", "audit", "value"], "继续"), "axis": "decision"},
                {**check("不是判断", ["x"], 5), "axis": "decision"}]
        checked = business.from_delivery({"facts": facts}, [], rows, trusted=True)
        summary = layers.project(p, comparison=checked)
        self.assertEqual([r["state"] for r in summary["layers"]], ["different", "checked", "missing"])
        self.assertNotIn("不是判断", str(summary))
        self.assertEqual(layers.project(p)["layers"][0]["state"], "pending")

    def test_result_fields_use_l2_even_on_decision_axis_and_metadata_does_not_vote(self):
        facts = {"choice": {"label": "决策", "kind": "decision", "value": "等待", "object": "audit",
                            "pending": True, "scope": "S", "judgment": {
                                "decision": "audit", "status": "unknown", "results": {"剩余": 4}}}}
        p = {"agentRun": {"kind": "delivery"}, "agentReview": {"active": list(facts)}, "records": facts}
        rows = [{**check(label, path, expected), "axis": "decision"}
                for label, path, expected in [
                    ("不是取舍", ["@decision", "audit", "status"], "unknown"),
                    ("待核标记", ["@scope", "S", "audit", "pending"], True),
                    ("金额", ["@decision", "audit", "results", "剩余"], 5),
                    ("分项目金额", ["@scope", "S", "audit", "results", "剩余"], 4)]]
        def report():
            checked = business.from_delivery({"facts": facts}, [], rows, trusted=True)
            return layers.project(p, comparison=checked)

        result = report()
        self.assertEqual(result["firstDifference"], "L2")
        self.assertEqual(result["layers"][0]["state"], "pending")
        self.assertNotIn("不是取舍", str(result))
        self.assertNotIn("待核标记", str(result))
        self.assertIn("分项目金额", str(result["layers"][1]))
        rows.append({**check("实际结论", ["@scope", "S", "audit", "value"], "等待"), "axis": "decision"})
        self.assertEqual(report()["layers"][0]["state"], "checked")
        facts["other"] = deepcopy(facts["choice"])
        self.assertEqual(report()["layers"][0]["state"], "missing")

    def test_repeated_trial_and_reordered_choice_are_preserved(self):
        direct = runner()
        advance(direct, COMPUTE)
        a = layers.observe(full(direct))["layers"][0]
        self.assertIn("2 次试算", a["summary"])
        self.assertEqual(a["state"], "missing")
        self.assertEqual(str(a).count("同版试算"), 2)
        r = begin(trial(use="compare", vary=["measure"]))
        first, last = try_one(r, ask()), try_one(r, ask(EXTRA))
        submit(r, first, last)
        submit(r, first, last)
        submit(r, last, first)
        result = close(r)
        a = layers.observe(result, checks=[
            check("第一项", ["choices", 0, "answers", "measure"], EXTRA),
            check("第二项", ["choices", 1, "answers", "measure"], "仅现存"),
        ])["layers"][0]
        self.assertEqual(a["state"], "checked")
        self.assertIn("2 次试算 · 3 次选案", a["note"])
        self.assertIn("换序", str(a))
        self.assertIn("重复采用", str(a))

    def test_preview_retains_a_gap_after_eighty_mismatches(self):
        result, binding = observation()
        rows = [check(str(i), ["instances", 0, "lots", "007", "数量"], i + 500) for i in range(layers.LIMIT)]
        rows.append(check("未指定", ["origins", 0, "lots", "008", "location"], "data!A3"))
        report = layers.observe(result, binding=binding, checks=rows)
        self.assertEqual(report["firstDifference"], "L2")
        self.assertIn("L2", report["gaps"])
        self.assertEqual(len(report["layers"][1]["rows"]), layers.LIMIT)
        self.assertGreater(report["layers"][1]["omitted"], 0)
        with self.assertRaises(ValueError):
            layers.observe(result, binding=binding, checks=[check("错误路径", ["action", "status"], 4)])
        with self.assertRaises(ValueError):
            layers.observe(result)

    def test_incomplete_native_check_never_becomes_a_match(self):
        result = example()
        for patch in ({"shared": 0, "equal": 0}, {"equal": None}, {"formats": ["docx", "xlsx"]}):
            partial = deepcopy(result)
            partial["review"]["fileCheck"]["alignment"]["pairs"][0].update(patch)
            report = layers.observe(partial)
            self.assertEqual([x["state"] for x in report["layers"]], ["pending", "pending", "missing"])
        changed = deepcopy(result)
        changed["review"]["fileCheck"]["files"]["docx"]["sha256"] = "f" * 64
        self.assertEqual(layers.observe(changed)["firstDifference"], "L3")
        p = {**result["project"], "agentRun": result["run"], "agentReview": result["review"]}
        self.assertEqual(layers.project(p, submitted={"docx": "f" * 64})["layers"][2]["state"], "missing")

    def test_unreadable_file_never_claims_zero_matching_fields(self):
        result = full(runner())
        for broken in ({"docx"}, set(result["files"])):
            with self.subTest(broken=sorted(broken)):
                files = {name: b"not an office file" if name in broken else data
                         for name, data in result["files"].items()}
                audited = review.report(result["project"], {}, exports=files)[0]
                report = layers.observe({**result, "review": audited})
                self.assertEqual(report["firstDifference"], "L3")
                self.assertIn("L3", report["gaps"])
                pairs = [r for r in report["layers"][2]["rows"] if " ↔ " in r["label"]]
                self.assertEqual(len(pairs), 3)
                for row in pairs:
                    if broken.intersection(row["label"].lower().split(" ↔ ")):
                        self.assertEqual(row["state"], "missing")
                        self.assertIn("缺少可比较的回读证据", row["actual"])
                        self.assertNotIn("处相同", row["actual"])
                    else:
                        self.assertEqual(row["state"], "matched")

    def test_frozen_business_rows_are_indexed_once_by_subject_not_regraded(self):
        from unittest.mock import patch

        facts = {
            "qty": {"value": 9}, "a": {"value": 3}, "b": {"value": 6}, "limit": {"value": 8},
            "order": {"value": "乙", "object": "allocate", "scope": "S",
                      "judgment": {"decision": "allocate", "results": {"日期": "2026-05-01"}}},
            "unused": {"value": 0, "pending": True},
        }
        p = {"agentRun": {"kind": "delivery"}, "agentReview": {"active": list(facts)[:-1]}, "records": facts}
        rows = [
            {"kind": "business", "axis": "calculation", "label": "合计", "op": "sum",
             "path": ["facts", "qty"], "terms": [["facts", "a"], ["facts", "b"]]},
            {"kind": "business", "axis": "constraint", "label": "库存上限", "op": "le",
             "path": ["facts", "qty"], "other": ["facts", "limit"]},
            {"kind": "business", "axis": "constraint", "label": "允许方案", "op": "notIn",
             "path": ["facts", "order"], "expected": ["丙"]},
            {"kind": "business", "axis": "constraint", "label": "窗口", "op": "ge",
             "path": ["facts", "@scope", "S", "allocate", "results", "日期"], "expected": "2026-04-30"},
            {**check("选择", ["@decision", "allocate", "value"], ["甲", "乙"], choices=True), "axis": "decision"},
            {"kind": "business", "axis": "consistency", "label": "最终表格", "op": "text",
             "path": ["facts", "qty"], "other": ["delivery", "count"]},
            check("该记录本稿未引用", ["unused"], 1),
        ]
        comparison = business.from_delivery({"facts": facts}, [{"items": [{"id": "count", "text": "9"}]}],
                                            rows, trusted=True)
        frozen = deepcopy(comparison)
        with patch.object(business, "evaluate", side_effect=AssertionError("不得发起另一次验收")):
            summary = layers.project(p, comparison=comparison)
        self.assertEqual(frozen, comparison)
        self.assertEqual([v["state"] for v in summary["layers"]], ["checked", "different", "missing"])
        self.assertEqual(summary["firstDifference"], "L2")
        self.assertEqual(summary["gaps"], ["L3"])  # One matching cell does not replace a file audit.
        refs = [[r["check"] for r in v["rows"] if "check" in r] for v in summary["layers"]]
        self.assertCountEqual(refs[0], [["decision", 0], ["constraint", 1]])
        self.assertCountEqual(refs[1], [["calculation", 0], ["constraint", 0], ["constraint", 2]])
        self.assertEqual(refs[2], [["consistency", 0]])
        self.assertNotIn("该记录本稿未引用", str(summary))
        self.assertEqual(comparison["axes"]["calculation"]["failed"], 1)
        self.assertNotIn("2026-04-30", str(summary))
        self.assertNotIn("丙", str(summary))

    def test_delivery_comparison_and_native_audit_preserve_conflicts_and_gaps(self):
        facts = {"key": {"value": "R1"}}
        view = {"trace": {"t": {"path": ["key"]}}, "facts": facts}
        from kowiki.registry import digest

        files = {"pptx": b"synthetic"}
        audit = {"ok": True, "formats": ["pptx"],
                 "files": {"pptx": {"ok": True, "sha256": digest(files["pptx"])}}}
        check_row = {"kind": "business", "axis": "consistency", "label": "表头", "op": "eq",
                     "path": ["facts", "key"], "other": ["delivery", "title"]}
        for actual, expected in [("R2", "different"), (None, "missing"), ("R1", "matched")]:
            items = [] if actual is None else [{"id": "title", "text": actual}]
            compared = business.from_delivery(view, [{"items": items}], [check_row], trusted=True, artifacts=files)
            result = layers.assessment("S", {}, view, files, audit, compared)
            file = result["layers"][2]
            self.assertEqual(file["state"], expected)
            self.assertEqual(file["rows"][0]["check"], ["consistency", 0])
            self.assertEqual(file["rows"][-1]["state"], "matched")
            self.assertEqual(result["firstDifference"], "L3" if actual == "R2" else "")
            self.assertEqual("L3" in result["gaps"], actual is None)
        conflict = {**audit, "ok": False, "errors": ["原件核对失败"]}
        self.assertEqual(layers.assessment("S", {}, view, files, conflict, compared)["firstDifference"], "L3")
        # The business comparison belongs to another file. Do not borrow a single verdict.
        foreign = layers.assessment("S", {}, view, {"pptx": b"different"}, audit, compared)
        self.assertNotIn("表头", str(foreign))
        self.assertEqual(foreign["layers"][2]["state"], "different")
