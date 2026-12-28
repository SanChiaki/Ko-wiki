"""Synthetic records. Exercise the learner and both hosts without a remote provider."""

import json
import re
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kowiki import registry
from kowiki.agent.authoring import (
    interview,
    ledger,
    pipeline,
    record_alignment,
    record_challenge,
    record_check,
    record_effect,
    record_learning,
    record_rules,
    record_table,
    record_targets,
)
from kowiki.agent.authoring.candidate import candidate
from kowiki.agent.authoring.session import Session, start
from kowiki.tests import test_corrections as fixtures

INPUT = "租约,借出,归还,轮次\nR01,8,5,甲\nR02,3,3,乙\nR03,7,6,甲\nR04,5,4,乙\n"
HISTORY = "R01　余3　三件未归还\nR03　余1　一件未归还\nR02　余0　已归还\nR04　余1　一件未归还"
TARGETS = {
    "targets": [
        {
            "slot": 1,
            "name": "缺口",
            "type": "number",
            "prefix": "余",
            "suffix": "",
            "unknown": [],
        }
    ]
}
FORMULA = {"steps": [{"name": "缺口", "expr": ["-", "$借出", "$归还"]}]}
CLEAN = {
    "guidance": "按原约逐项列明缺口。",
    "acceptance": ["逐约核实差额和状态。"],
    "decisions": [
        {
            "id": "chase",
            "goal": "判定是否追查。",
            "method": "从借出中扣除归还。",
            "checks": ["核对同一凭据的数量。"],
            "actions": ["在核对单登记。"],
        }
    ],
}


class PairedFake(fixtures.CorrectionFake):
    def __call__(self, prompt, *, timeout):
        if "专家审阅索引" not in prompt.split("\n材料\n")[0]:
            return super().__call__(prompt, timeout=timeout)
        self.prompts.append(prompt)
        answer = self.answer(prompt.split("\n材料\n")[0])
        review = answer["reviews"][0]
        review["logic"] = {k: review["logic"]["L1"] for k in re.findall(r'"(L[0-9]+)":', prompt)}
        raw = json.dumps(answer, ensure_ascii=False)
        return raw, {
            "input_sha256": registry.digest(prompt.encode()),
            "output_sha256": registry.digest(raw.encode()),
        }

    def answer(self, p):
        if "从成品 y 的重复位置" in p:
            return TARGETS
        if "只用下列数据结构" in p:
            return FORMULA
        if "逐条复算过的试用推导" in p:
            return CLEAN
        return super().answer(p)


def builder():
    """Use the same synthetic Store transport as the existing correction tests."""
    b = fixtures.BuilderTest()
    with patch.multiple(fixtures, CorrectionFake=PairedFake, TABLE=INPUT, HISTORY=HISTORY):
        b.setUp()
    return b


def row_calls():
    from kowiki.tests.test_tabular_delivery import DONE, SOURCE, host

    return host([SOURCE, {"tool": "derive", "use": "trial", "key": "租约", "table": "T1"},
                 {"tool": "draft", "sheet": {"title": "交接复核"}}, DONE])


class Records(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.fake = PairedFake()

    def session(self, name="study", table=INPUT, history=HISTORY, **kwargs):
        a, b = self.root / "借出.csv", self.root / "清单.txt"
        a.write_text(table, encoding="utf8")
        b.write_text(history, encoding="utf8")
        folder = self.root / name
        start(folder, "租借核对", [a], [b], **kwargs)
        return Session(folder, invoke=self.fake)

    def test_exact_keys_or_skip(self):
        study = self.session()
        panel = ledger.collect(study)
        self.assertEqual([v["y"][0] for v in panel["rows"]], ["余3", "余0", "余1", "余1"])
        self.assertNotIn("R01", json.dumps(panel["rows"]))
        for i, bad in enumerate(
            (
                HISTORY.replace("R02", "R01"),
                HISTORY + "\nR05　余0　已归还",
                HISTORY.replace("R04", "R99"),
            )
        ):
            self.assertIsNone(ledger.collect(self.session("bad" + str(i), history=bad)))
        self.assertIsNone(ledger.collect(self.session("held", hold=("out1@1/line:3",))))
        study.manifest["groups"] = {"in1@1": {"case": "甲"}, "out1@1": {"case": "乙"}}
        self.assertIsNone(ledger.collect(study))
        study.manifest["groups"]["out1@1"] = {"case": "甲", "edition": "old"}
        self.assertIsNone(ledger.collect(study))
        study.manifest.pop("groups")
        study.manifest.pop("recordStudy")
        self.assertIsNone(record_learning.eligible(study))

    def test_late_cell_is_not_a_counterexample_to_ignore(self):
        s = self.session()
        panel = ledger.collect(s)
        data = record_targets.examples(panel, TARGETS)
        self.assertEqual(record_rules.replay(data, FORMULA)["matchedCells"], 4)
        self.assertEqual(len(record_challenge.changes(data)), 4)
        data["records"][-1]["y"]["缺口"] = 8
        with self.assertRaisesRegex(ValueError, "第 4 条"):
            record_rules.replay(data, FORMULA)
        for bad in (
            {"prefix": "余3"},
            {"unknown": ["0"]},
            {"slot": False},
            {"name": "租约"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                record_targets.examples(panel, {"targets": [{**TARGETS["targets"][0], **bad}]})

    def test_typed_null_algebra_and_no_external_references(self):
        panel = ledger.collect(self.session())
        data = record_targets.examples(panel, TARGETS)
        for exp in (
            "$R01",
            "$缺口",
            ["eval", "$借出"],
            3,
            True,
            ["if", True, 1, ["=", "$轮次", "甲"]],
            ["+", "$借出", "$轮次"],
            ["and", 0, True],
            ["if", True, 1, ["io", "file"]],
        ):
            with self.subTest(exp=exp), self.assertRaises(ValueError):
                record_rules.replay(data, {"steps": [{"name": "缺口", "expr": exp}]})
        row = {**data["records"][0]["x"], "归还": None}
        self.assertIsNone(record_rules.predict(data, FORMULA, row)["缺口"])
        row["归还"] = 0
        self.assertEqual(record_rules.predict(data, FORMULA, row)["缺口"], 8)
        expr = ["if", ["or", ["=", "$归还", 0], ["=", "$轮次", "甲"]], 0, 1]
        logic = {"steps": [{"name": "缺口", "expr": expr}]}
        self.assertEqual(record_rules.predict(data, logic, {**row, "轮次": None})["缺口"], 0)
        self.assertIsNone(record_rules.predict(data, logic, {**row, "轮次": None, "归还": 3})["缺口"])
        with self.assertRaisesRegex(ValueError, "简化推导"):
            deep = "$借出"
            for _ in range(20):
                deep = ["+", deep, 0]
            record_rules.replay(data, {"steps": [{"name": "缺口", "expr": deep}]})

    def test_counterfactual_tie_requires_every_output(self):
        data = {
            "inputs": {"分发": "text"},
            "outputs": {"数量": "number", "状态": "text"},
            "records": [
                {"x": {"分发": v}, "y": {"数量": 0, "状态": state}}
                for v, state in zip(("拆分", "合并", "未知"), ("齐全", "齐全", "缺证"), strict=True)
            ],
        }
        guards = [{"field": "分发", "open": "未知", "closed": ["合并", "拆分"]}]
        p = {
            "steps": [
                {"name": "数量", "expr": 0},
                {
                    "name": "状态",
                    "expr": ["if", ["=", "$分发", "未知"], "缺证", "齐全"],
                },
            ]
        }
        cases = [{"x": {"分发": "未知"}, "field": "分发"}]
        self.assertEqual(len(record_effect.probes(data, p, guards, cases)), 1)
        p["steps"][-1]["expr"] = ["if", ["=", "$分发", "拆分"], "齐全", "缺证"]
        self.assertFalse(record_effect.probes(data, p, guards, cases))

    def test_retained_clauses_and_import(self):
        from kowiki.builder import handoff

        s = self.session()
        result = pipeline.advance(s)
        report = result["recordLearning"]["contrasted"]
        self.assertEqual(report["matchedRows"], 4)
        self.assertNotIn("R01", str(report))
        c = pipeline.projection(s, "contrasted")
        self.assertIn("借出-归还", c["guidance"])
        self.assertNotIn("R01", str(c))
        self.assertNotIn(fixtures.PRIVATE, str(c))
        interview.record(
            s,
            "chase",
            interview.NOTE,
            fixtures.PRIVATE + "。按三件分界。",
            by="甲",
            simulated=False,
            trial_only=True,
        )
        after = pipeline.advance(s)
        self.assertEqual(after["recordLearning"]["revised"]["matchedCells"], 4)
        self.assertTrue(after["corrections"]["trialOnly"])
        self.assertEqual(c, pipeline.projection(s, "contrasted"))
        d = pipeline.projection(s, "revised")
        self.assertIn(fixtures.RULE, d["guidance"])
        self.assertIn("本轮", d["guidance"])
        self.assertNotIn(fixtures.PRIVATE, str(d))
        pack = candidate(s, name="租借核对", agent_id="sample", version="1.0.0", preview=True)
        self.assertNotIn("R01", str(pack))
        dest = self.root / "copy"
        dest.mkdir()
        handoff._records(s, dest)
        self.assertFalse((dest / "calls").exists())
        restored = Session(dest)
        status = pipeline.describe(restored, restored.get("progress")["done"], verified_import=True)
        self.assertEqual(after["recordLearning"], status["recordLearning"])
        self.assertEqual(d, pipeline.projection(restored, "revised"))
        self.assertEqual(
            record_check.spec(s, "revised"), record_check.spec(restored, "revised", verified_import=True)
        )
        s.put("turns/record-law", {})
        with self.assertRaises(ValueError):
            handoff._records(s)
        with self.assertRaises(ValueError):
            candidate(s, name="复核", agent_id="sample", version="1.0.0", preview=True)

    def test_invalid_alignment_never_changes_a_checkpoint(self):
        s = self.session()
        pipeline.advance(s)
        base = s.get("contrasted")
        raw = deepcopy(CLEAN)
        raw["decisions"][0]["checks"] = []
        with self.assertRaises(ValueError):
            record_alignment.apply(base, FORMULA, raw, [], base["requirements"])
        with self.assertRaises(ValueError):
            record_alignment.apply(
                base,
                FORMULA,
                {**CLEAN, "guidance": "只看 R03"},
                ["R03"],
                base["requirements"],
            )
        self.assertEqual(base, s.get("contrasted"))
        report = s.get("records-contrasted")
        report["replay"]["matchedRows"] += 1
        s.put("records-contrasted", report)
        with self.assertRaisesRegex(ValueError, "复算记录"):
            pipeline.advance(s)

    def test_skipped_hypothesis_never_adopts_a_simulated_reply(self):
        s = self.session()
        pipeline.advance(s)
        interview.record(s, "chase", interview.NOTE, "按三件分界。", by="模型", simulated=True)
        result = pipeline.advance(s)
        self.assertTrue(result["corrections"]["simulated"])
        self.assertFalse(result["recordLearning"]["revised"]["applied"])
        self.assertNotIn("借出-归还", s.get("revised")["guidance"])

    def test_studio_same_study_and_outage(self):
        from kowiki.agent import dsh
        from kowiki.builder import bridge

        s = self.session()
        expected = pipeline.advance(s)
        b = builder()
        self.addCleanup(b.doCleanups)
        draft = b.load()
        self.assertEqual(expected["recordLearning"], draft["growth"]["recordLearning"])
        other = bridge._session(b.store, draft)
        self.assertEqual(
            pipeline.projection(s, "contrasted"),
            pipeline.projection(other, "contrasted"),
        )
        b.answer(trial=True)
        before = b.load()

        def outage(prompt, *, timeout):
            if "只用下列数据结构" in prompt:
                raise ValueError("连接中断")
            return b.fake(prompt, timeout=timeout)

        with (
            patch.object(dsh, "run", outage),
            self.assertRaisesRegex(ValueError, "连接中断"),
        ):
            b.edit("grow", authorized=True)
        self.assertEqual(before["learned"], b.load()["learned"])
        self.assertEqual(before["growth"]["version"], "contrasted")
        b.edit("grow", authorized=True)
        self.assertTrue(b.load()["growth"]["recordLearning"]["revised"]["applied"])
        self.assertEqual(
            b.load()["learned"]["guidance"],
            bridge._session(b.store, b.load()).get("revised")["guidance"],
        )

    def test_row_study_is_opt_in_pinned_and_private(self):
        from base64 import b64encode
        from kowiki.agent import dsh
        from kowiki.agent.runtime import Run
        from kowiki.builder import bridge, harness, service
        from kowiki.workspace.store import Forbidden

        x = builder()
        self.addCleanup(x.doCleanups)
        draft = x.load()
        offer = bridge.row_offer(draft)
        study = bridge._session(x.store, draft)
        args = dict(name=draft["name"], agent_id=draft["id"], version=draft["version"], preview=True)
        self.assertNotIn("rowPlan", candidate(study, **args)["graph"])
        trial = candidate(study, bind_rows=True, **args)
        self.assertEqual(trial, bridge.row_trial(x.store, draft, offer["pin"]))
        plan = trial["graph"]["rowPlan"]
        self.assertEqual(plan["steps"], FORMULA["steps"])
        self.assertEqual(plan["study"], record_check.spec(study, "contrasted")["pin"])
        self.assertNotIn("R01", str(plan))
        data = "租约,借出,归还,轮次\nP91,9,2,乙\nP92,7,7,甲".encode()
        params = dict(id=draft["id"], op="conversation", rev=draft["rev"], authorized=True,
                      action="send", rowStudy=offer["pin"], text="按约计算", name="试算",
                      inputs=[{"name": "当期.csv", "data": b64encode(data).decode()}], columns=["租约", "缺口"])

        def send(**changes):
            return service.write(x.store, {**params, **changes}, x.actor, False, lambda: x.actor)

        for invalid in ({"rowStudy": "0" * 64}, {"case": "S1"}, {"inputs": []},
                        {"inputs": [{"name": "旧.txt", "data": b64encode(HISTORY.encode()).decode()}]}):
            with patch.object(dsh, "run", side_effect=AssertionError("invalid")), self.assertRaises(ValueError):
                send(**invalid)
        with patch.object(dsh, "run", side_effect=ValueError("服务不可用")), self.assertRaisesRegex(ValueError, "服务不可用"):
            send()
        with patch.object(dsh, "run", row_calls()):
            result = send()
        self.assertEqual(x.load(), draft)
        scope = {"id": draft["id"], "op": "conversation", "thread": result["thread"]}
        t = service.get(x.store, scope, x.actor, False)["thread"]
        self.assertFalse(t["canWrite"])
        self.assertTrue(t["canRepeat"])
        self.assertNotIn("trialOffer", t)
        self.assertEqual(t["rowStudy"], offer)
        access = t["runAccess"]
        self.assertFalse(access["canShare"])
        self.assertNotIn("offer", access)
        query = {"id": draft["id"], "key": access["id"]}
        other = x.actor._replace(name="同组开发者")
        history = dict(id=draft["id"], op="runHistory")
        self.assertEqual([r["id"] for r in service.get(x.store, history, x.actor, False)["entries"]],
                         [access["id"]])
        detail = dict(query, op="runDetail")
        observed = service.get(x.store, detail, x.actor, False)
        self.assertEqual(observed["entry"]["actions"], access)
        self.assertEqual(observed["project"]["trace"], t["project"]["trace"])
        with self.assertRaisesRegex(Forbidden, "逐行试算"):
            service.write(x.store, dict(query, op="shareRun", confirmed=True), x.actor, False, lambda: x.actor)
        with self.assertRaisesRegex(ValueError, "锁定"):
            service.write(x.store, dict(scope, rev=draft["rev"], action="recordTrial", key=access["id"],
                                        serial=t["serial"], confirmed=True), x.actor, False, lambda: x.actor)
        self.assertEqual(service.get(x.store, history, other, False)["entries"], [])
        with self.assertRaises(Forbidden):
            service.get(x.store, detail, other, False)
        for what in ("runFile", "runLineage"):
            with self.assertRaises(Forbidden):
                service.download(x.store, dict(query, what=what, variant="xlsx"), other, False)
        self.assertEqual(x.load(), draft)
        with x.store.connection() as db:
            _, downloaded = harness.download(x.store, db, {**scope, "serial": t["serial"], "format": "xlsx"},
                                             x.actor, False)
        same = Run(trial, [("当期.csv", data)], "试算", pin=trial["digest"], allow_trial=True, instruction="按约计算",
                   columns=params["columns"]).drive(row_calls())
        self.assertEqual(downloaded, same["files"]["xlsx"])
        self.assertEqual(service.download(x.store, dict(query, what="runFile", variant="xlsx"),
                                          x.actor, False)[1], downloaded)
        _, lineage = service.download(x.store, dict(query, what="runLineage"), x.actor, False)
        self.assertEqual(json.loads(lineage)["elements"], t["project"]["trace"])
        self.assertEqual(same["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"], [["P91", 7], ["P92", 0]])
        x.answer(trial=True)
        x.edit("grow", authorized=True)
        self.assertFalse(service.get(x.store, scope, x.actor, False)["thread"]["canRepeat"])
        self.assertFalse(service.get(x.store, detail, x.actor, False)["entry"]["actions"]["canShare"])
        with self.assertRaisesRegex(ValueError, "更新"):
            send(rev=x.load()["rev"])
        with self.assertRaisesRegex(ValueError, "锁定"):
            service.write(x.store, {**scope, "rev": x.load()["rev"], "action": "repeat", "authorized": True,
                                    "serial": t["serial"]}, x.actor, False, lambda: x.actor)

    def test_expanded_table_preserves_every_computed_output_and_null(self):
        data = {
            "inputs": {"类型": "text", "箱数": "number", "破损": "number"},
            "outputs": {"实收": "number", "缺口": "number", "结论": "text"},
            "records": [],
        }
        plan = {
            "steps": [
                {"name": "待点验", "expr": ["=", "$类型", "预告"]},
                {"name": "无货", "expr": ["=", "$箱数", 0]},
                {"name": "未清点", "expr": ["and", "$待点验", ["not", "$无货"]]},
                {
                    "name": "实收",
                    "expr": ["if", "$未清点", None, ["-", "$箱数", "$破损"]],
                },
                {
                    "name": "缺口",
                    "expr": ["if", ["isNull", "$实收"], None, ["-", "$箱数", "$实收"]],
                },
                {"name": "结论", "expr": ["if", "$未清点", "待核", "完成"]},
            ]
        }
        for typ in ("预告", "入库"):
            for n, loss in ((0, 0), (4, 0), (8, 2)):
                settled = typ != "预告" or n == 0
                data["records"].append(
                    {
                        "x": {"类型": typ, "箱数": n, "破损": loss},
                        "y": {
                            "实收": n - loss if settled else None,
                            "缺口": loss if settled else None,
                            "结论": "完成" if settled else "待核",
                        },
                    }
                )
        self.assertEqual(record_rules.replay(data, plan)["matchedCells"], 18)
        view = record_table.table(data, plan)
        self.assertEqual(view["branches"], 4)
        self.assertIn("实收＝空值(null)，缺口＝空值(null)", view["text"])
        self.assertNotIn("8", view["text"])
        self.assertTrue(view["lines"] < view["branches"])
        # A category with missing values cannot be represented by a binary test.
        data["records"][0]["x"]["类型"] = None
        self.assertEqual(record_table.table(data, plan), {})

    def test_grid_match_and_no_numeric_column_suppression(self):
        data = "缺口,租约,计划\n0,R02,3\n1,R03,7\n1,R04,5\n3,R01,8\n"
        a, b = self.root / "借出.csv", self.root / "清单.csv"
        a.write_text(INPUT, encoding="utf8")
        b.write_text(data, encoding="utf8")
        start(self.root / "sheets", "核对", [a], [b])
        study = Session(self.root / "sheets", invoke=self.fake)
        panel = ledger.collect(study)
        self.assertEqual(panel["shape"]["outputs"], ["缺口", "计划"])
        self.assertEqual([str(r["y"][0]) for r in panel["rows"]], ["3", "0", "1", "1"])
        one = deepcopy(TARGETS)
        one["targets"][0]["prefix"] = ""
        with self.assertRaisesRegex(ValueError, "第 2 列"):
            record_targets.examples(panel, one)
        one["targets"].append({**one["targets"][0], "slot": 2, "name": "计划"})
        self.assertEqual(
            record_targets.examples(panel, one)["records"][0]["y"],
            {"缺口": 3, "计划": 8},
        )

    def test_incomplete_evidence_or_unavailable_provider(self):
        study = self.session()
        for _ in range(5):
            pipeline.advance(study, once=True)
        anchor = study.get("initial")
        with (
            patch.object(study, "invoke", side_effect=ValueError("服务不可用")),
            self.assertRaisesRegex(ValueError, "不可用"),
        ):
            pipeline.advance(study, once=True)
        self.assertEqual(study.get("initial"), anchor)
        self.assertEqual(study.get("progress")["done"][-1], "families")
        self.assertFalse((study.path / "context-contrasted.json").exists())
        original = self.fake.answer

        def pending(p):
            if "从成品 y 的重复位置" in p:
                return {"pending": "来源维度无法核实"}
            return original(p)

        with patch.object(self.fake, "answer", pending):
            status = pipeline.advance(study, once=True)
        self.assertFalse(status["recordLearning"]["contrasted"]["applied"])
        self.assertEqual(study.get("contrasted")["guidance"], anchor["guidance"])
        self.assertFalse((study.path / "turns/record-law.json").exists())

    def test_refuse_a_rewritten_verified_hypothesis(self):
        from kowiki.sources import fingerprint

        s = self.session()
        pipeline.advance(s)
        report = s.get("records-contrasted")
        report["proposal"]["steps"][0]["expr"] = ["+", ["-", "$借出", "$归还"], 0]
        s.put("records-contrasted", report)
        progress = s.get("progress")
        progress["recordStudies"]["contrasted"] = fingerprint(report)
        s.put("progress", progress)
        with self.assertRaisesRegex(ValueError, "原始答复"):
            record_learning.read(s, "contrasted", receipts=True)

    def test_pending_distinct_decision_does_not_become_an_answer(self):
        s = self.session()
        pipeline.advance(s)
        base = s.get("contrasted")
        trial = deepcopy(base)
        other = {
            **deepcopy(trial["decisions"][0]),
            "id": "other",
            "method": "按独立范围待核。",
        }
        trial["decisions"].append(other)
        update = deepcopy(CLEAN)
        update["decisions"].append({**update["decisions"][0], "id": "other", "method": "不应生效"})
        contract = {
            "rules": [
                fixtures.proposal(),
                {"decision": "other", "pending": "证据不足"},
            ],
            "trialOnly": True,
            "simulated": False,
        }
        got = record_alignment.apply(trial, FORMULA, update, [], trial["requirements"], contract)
        self.assertEqual(got["decisions"][1], other)
        self.assertIn(fixtures.RULE, got["decisions"][0]["method"])
        self.assertNotIn("不应生效", str(got))
        contract["rules"].append({**fixtures.proposal(), "decision": "other"})
        mixed = record_alignment.apply(trial, FORMULA, update, [], trial["requirements"], contract)
        self.assertEqual(mixed["decisions"][1], other)
        self.assertNotIn("不应生效", str(mixed))
        review = record_check._review({"untested": ["other"], "draft": trial}, mixed)
        self.assertEqual([d["id"] for d in review["decisions"] if d["pending"]], ["other"])
        self.assertIn("方法", review["decisions"][0]["changed"])
        self.assertEqual(review["decisions"][1]["changed"], [])
        self.assertNotIn(fixtures.PRIVATE, str(review))

    def test_scope_requires_literal_evidence(self):
        s = self.session()
        rows = [{"x": {"类别": t}, "y": {"结果": 0}} for t in ("按月", "按年", "不明")]
        data = {
            "inputs": {"类别": "text"},
            "outputs": {"结果": "number"},
            "records": rows,
        }
        proposal = {"guards": [{"field": "类别", "open": "不明", "basis": "这里是假造的适用范围"}]}
        with (
            patch.object(self.fake, "answer", return_value=proposal),
            self.assertRaisesRegex(ValueError, "连续引用"),
        ):
            record_effect.scope(s, data, [{"answer": "仅在明确改变数量时处理。"}])

    def test_check_one_trial_without_scoring_or_writing(self):
        s = self.session()
        pipeline.advance(s)
        version = "contrasted"
        spec = record_check.spec(s, version)
        before = {p: p.read_bytes() for p in s.path.rglob("*") if p.is_file()}
        inputs = "租约,借出,归还,轮次\nC30,7,3,甲\nC51,7,7,乙\nK21,9,1,丙"
        delivered = [
            {"租约": "C51", "剩余": 0},
            {"租约": "K21", "剩余": 8},
            {"租约": "C30", "剩余": 3, "注释": "待核"},
        ]
        mapping = '{"缺口":"剩余"}'

        def run(**edits):
            args = dict(
                source=inputs,
                delivery=json.dumps(delivered),
                mapping=mapping,
                pin=spec["pin"],
            )
            return record_check.compare(s, version, **{**args, **edits})

        report = run()
        self.assertEqual(
            [report[k] for k in ("rows", "different", "matched", "uncovered")],
            [3, 1, 1, 1],
        )
        self.assertEqual(report["uncheckedColumns"], ["注释"])
        self.assertFalse(report["businessAccepted"])
        self.assertFalse(report["consistent"])
        self.assertEqual(report["differences"][0]["key"], "C30")
        self.assertEqual(report["differences"][0]["differences"][0]["proposed"], 4)
        self.assertEqual(report["unmatched"], [{"key": "K21", "fields": ["轮次"]}])
        delivered[-1]["剩余"] = 4
        good = run(source=inputs.replace("丙", "甲"))
        self.assertTrue(good["consistent"])
        self.assertFalse(good["businessAccepted"])
        for bad in (
            {"pin": "other"},
            {"mapping": "{}"},
            {"mapping": '{"缺口":"剩余","缺口":"剩余"}'},
            {"delivery": "[]"},
            {"delivery": json.dumps(delivered + [delivered[0]])},
            {"delivery": json.dumps(delivered[:2])},
            {"source": inputs.replace("C30", "C51")},
            {"source": inputs.replace("轮次", "归还")},
            {"delivery": '{"rows":[{"租约":NaN}]}'},
            {"delivery": json.dumps([{**r, "剩余": False} for r in delivered])},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                run(**bad)
        self.assertEqual(before, {p: p.read_bytes() for p in s.path.rglob("*") if p.is_file()})

    def test_reject_rounded_numbers_and_rebound_snapshots(self):
        from kowiki.builder import bridge, service
        from kowiki.sources import fingerprint

        for v in ("1.000000000000000001", "1.0e-999", "1.9e999"):
            with self.assertRaisesRegex(ValueError, "精确核对"):
                record_check._read('{"value":' + v + "}")
        self.assertEqual(record_check._read('{"value":1.25}')["value"], 1.25)
        data = {"inputs": {"借出": "number", "归还": "number"}, "outputs": {"缺口": "number"}, "records": []}
        self.assertEqual(record_check._trial(data, FORMULA, {"借出": 0.3, "归还": 0.1}), {"缺口": 0.2})
        with self.assertRaisesRegex(ValueError, "精确核对"):
            record_check._trial(data, FORMULA, {"借出": 987654321012345, "归还": 0.01})
        b = builder()
        self.addCleanup(b.doCleanups)
        before = b.load()
        other = bridge._session(b.store, before)
        r = other.get("records-contrasted")
        r["links"][0]["identity"] = "changed"
        other.put("records-contrasted", r)
        progress = other.get("progress")
        progress["recordStudies"]["contrasted"] = fingerprint(r)
        other.put("progress", progress)
        with self.assertRaisesRegex(ValueError, "构建版本不一致"):
            service.write(b.store, {**b.meta, "op": "recordSpec"}, b.actor, False, lambda: b.actor)

    def test_check_cli_and_studio_are_identical_and_pinned(self):
        import sys

        from kowiki.agent.authoring.__main__ import main
        from kowiki.builder import service
        from kowiki.workspace.store import Forbidden

        s = self.session()
        pipeline.advance(s)
        b = builder()
        self.addCleanup(b.doCleanups)
        before = b.load()

        def ask(op, *, reauthorize=lambda: b.actor, **params):
            return service.write(b.store, {**b.meta, "op": op, **params}, b.actor, False, reauthorize)

        args = [
            "learn",
            "--dir",
            str(s.path),
            "check-records",
            "--version",
            "contrasted",
        ]
        with patch.object(sys, "argv", args):
            cli = main()
        studio = ask("recordSpec")
        # Studio keeps its own grouped source manifest. The rules agree,
        # but the source evidence belongs to a different study.
        self.assertNotEqual(studio["pin"], cli["pin"])
        self.assertEqual({**studio, "pin": cli["pin"]}, cli)
        self.assertIn("借出-归还", cli["method"])
        self.assertNotIn("R01", cli["method"])
        payload = {
            "mapping": json.dumps(cli["mapping"]),
            "source": "租约,借出,归还,轮次\nB19,10,6,乙",
            "delivery": '{"rows":[{"租约":"B19","缺口":4}]}',
        }
        for key, val in payload.items():
            path = self.root / key
            path.write_text(val, encoding="utf8")
            args.extend(["--" + key, str(path)])
        with patch.object(sys, "argv", args + ["--pin", cli["pin"]]):
            expected = main()
        self.assertEqual(ask("checkRecords", pin=studio["pin"], **payload), {**expected, "pin": studio["pin"]})
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            ask("checkRecords", pin=cli["pin"], **payload)
        self.assertEqual(b.load()["rev"], before["rev"])
        with self.assertRaises(ValueError):
            ask("checkRecords", pin="stale", **payload)
        with self.assertRaises(ValueError):
            ask("recordSpec", rev=b.meta["rev"] + 1)
        with self.assertRaises(Forbidden):
            ask("recordSpec", reauthorize=lambda: None)

    def test_blank_cells_are_not_removed_and_unequal_rows_never_replay(self):
        history = "R01\t3\t8\nR02\t\t0\nR03\t1\t7\nR04\t1\t5"
        first = {**TARGETS["targets"][0], "prefix": ""}
        second = {**first, "name": "原值", "slot": 2}
        for i, sep in enumerate(("\t", "|", "　", "  ")):
            body = history.replace("\t", sep)
            if sep == "|":
                body = "\n".join("|" + r + "|" for r in body.splitlines())
            panel = ledger.collect(self.session("blank" + str(i), history=body))
            self.assertEqual(panel["rows"][1]["y"], [None, "0"])
            with self.assertRaisesRegex(ValueError, "第 2 列"):
                record_targets.examples(panel, {"targets": [first]})
            data = record_targets.examples(panel, {"targets": [first, second]})
            self.assertEqual(data["records"][1]["y"], {"缺口": None, "原值": 0})
            with self.assertRaisesRegex(ValueError, "第 2 条"):
                record_rules.replay(data, {"steps": FORMULA["steps"] + [{"name": "原值", "expr": "$借出"}]})
            panel["rows"][1]["y"].pop()
            with self.assertRaisesRegex(ValueError, "列数不一致"):
                record_targets.examples(panel, {"targets": [first]})
        self.assertEqual(ledger._text_cells("键　说明|附注　"), ["键", "说明|附注", None])
        self.assertIsNone(ledger.collect(self.session("short", history=history.replace("\t\t", "\t"))))

    def test_coincidentally_unique_amount_cannot_override_other_identity(self):
        a, b = self.root / "借出.csv", self.root / "清单.csv"
        a.write_text("租约,借出,归还\n甲,8,3\n甲,3,0\n丙,7,1\n丁,5,1", encoding="utf8")
        b.write_text("租约,借出,回收\n甲,8,3\n丙,3,0\n丁,7,1\n戊,5,1", encoding="utf8")
        start(self.root / "identity", "核对", [a], [b])
        self.assertIsNone(ledger.collect(Session(self.root / "identity", invoke=self.fake)))

    def test_nullable_comparison_is_not_a_two_way_switch(self):
        data = {
            "inputs": {"类别": "text", "数量": "number", "返还": "number"},
            "outputs": {"结果": "number"},
            "records": [
                {"x": {"类别": a, "数量": q, "返还": r}, "y": {"结果": y}}
                for a, q, r, y in [("甲", 5, None, None), ("甲", 3, 1, 3), ("乙", 4, 1, 0), ("乙", 6, 0, 1)]
            ],
        }
        plan = {
            "steps": [
                {"name": "有返还", "expr": [">", "$返还", 0]},
                {"name": "甲组", "expr": ["=", "$类别", "甲"]},
                {
                    "name": "结果",
                    "expr": ["if", "$有返还", ["if", "$甲组", "$数量", 0], ["if", "$甲组", "$数量", 1]],
                },
            ]
        }
        self.assertEqual(record_rules.replay(data, plan)["matchedRows"], 4)
        self.assertIsNone(record_rules.predict(data, plan, data["records"][0]["x"])["结果"])
        self.assertEqual(record_table.table(data, plan), {})
        plan["steps"][0]["expr"][1] = "$有效"
        plan["steps"].insert(0, {"name": "有效", "expr": ["if", ["isNull", "$返还"], 0, "$返还"]})
        data["records"][0]["y"]["结果"] = 5
        self.assertEqual(record_rules.replay(data, plan)["matchedRows"], 4)
        self.assertTrue(record_table.table(data, plan))

    def test_partial_answer_is_not_full_evidence_for_one_decision(self):
        s = self.session()
        pipeline.advance(s)
        self.fake.plan.append({"decision": "chase", "pending": "具体日期待定"})
        interview.record(
            s,
            "chase",
            interview.NOTE,
            fixtures.PRIVATE + "。按三件分界。",
            by="合成甲",
            simulated=False,
            trial_only=True,
        )
        report = pipeline.advance(s)["recordLearning"]["revised"]
        self.assertEqual(report["untested"], 1)
        self.assertFalse(report["applied"])
        self.assertIn(fixtures.RULE, str(s.get("revised")))
        with self.assertRaisesRegex(ValueError, "未合入"):
            record_check.spec(s, "revised")

    def test_no_interview_can_check_the_same_snapshot_in_both_hosts(self):
        from kowiki.builder import service

        original = PairedFake.answer

        def no_questions(fake, p):
            if "你负责向专家请教" in p:
                return {"sessions": [], "pending": []}
            return original(fake, p)

        with patch.object(PairedFake, "answer", no_questions):
            s = self.session()
            pipeline.advance(s)
            self.assertEqual(record_check.spec(s, "revised"), record_check.spec(s, "contrasted"))
            b = builder()
            self.addCleanup(b.doCleanups)
            b.edit("grow", authorized=True)
            status = b.load()["growth"]
            self.assertEqual(status["version"], "revised")
            self.assertEqual(status["recordCheckVersion"], "contrasted")
            spec = service.write(b.store, {**b.meta, "op": "recordSpec"}, b.actor, False, lambda: b.actor)
            self.assertEqual(spec["version"], "contrasted")
            view = service.write(
                b.store,
                {
                    **b.meta,
                    "op": "checkRecords",
                    "pin": spec["pin"],
                    "source": "租约,借出,归还,轮次\nB19,10,6,乙",
                    "delivery": '[{"租约":"B19","缺口":4}]',
                    "mapping": json.dumps(spec["mapping"]),
                },
                b.actor,
                False,
                lambda: b.actor,
            )
            self.assertTrue(view["consistent"])
        s.put("revised", {**s.get("revised"), "guidance": "已改动"})
        with self.assertRaisesRegex(ValueError, "未合入"):
            record_check.spec(s, "revised")

    def test_matching_candidates_do_not_share_pins_across_domains(self):
        a = self.session()
        b = self.session("different", table=INPUT.replace("甲", "丙").replace("乙", "丁"))
        version = "contrasted"
        for s in a, b:
            pipeline.advance(s)
        self.assertEqual(a.get(version), b.get(version))
        pins = [record_check.spec(s, version)["pin"] for s in (a, b)]
        self.assertNotEqual(*pins)
        self.assertEqual(pins, [s.get("progress")["recordStudies"][version] for s in (a, b)])
        args = {
            "source": "租约,借出,归还,轮次\nX,10,1,丙",
            "delivery": '[{"租约":"X","缺口":9}]',
            "mapping": '{"缺口":"缺口"}',
        }
        self.assertEqual(record_check.compare(a, version, pin=pins[0], **args)["uncovered"], 1)
        self.assertTrue(record_check.compare(b, version, pin=pins[1], **args)["consistent"])
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            record_check.compare(b, version, pin=pins[0], **args)
