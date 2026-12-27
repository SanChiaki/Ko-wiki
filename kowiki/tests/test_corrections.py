"""A corrected decision has to change the right observation on a new, frozen pair."""
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from kowiki import registry
from kowiki.agent.authoring import interview, pipeline
from kowiki.agent.authoring.session import Session, start
from kowiki.tests.test_growth import Fake, HISTORY, TABLE

RULE = "凡租约数量超过三件时登记追查，否则免查。"
PRIVATE = "私有纪要编号仅由记录人保管"
TARGET = "business.chase/output/business.memo.state"


def proposal():
    return {"decision": "chase", "basis": "按三件分界", "scope": "合成租借练习", "rule": RULE,
            "result": TARGET, "examples": [
                {"input": {"business.loan.qty": n}, "status": "fact", "value": v}
                for n, v in ((3, "免查"), (4, "追查"))
            ]}


class CorrectionFake(Fake):
    def __init__(self):
        super().__init__()
        self.plan = [proposal()]
        self.patch = {"id": "chase", "method": "原有定义不明时待核。", "change": "已核对数量适用范围"}

    def answer(self, prompt):
        if "为每项访谈设计" in prompt:
            return {"rules": self.plan}
        if "你负责向专家请教" in prompt:
            return {"sessions": [{"decision": "chase", "case": "历史阈值有冲突", "impact": "登记",
                                   "focus": "何时需要追查？"}], "pending": []}
        if "仅将本次 DORA" in prompt:
            return {"patches": [self.patch], "unresolved": []}
        return super().answer(prompt)

    def __call__(self, prompt, *, timeout):
        if "独立回放一个业务判断" not in prompt:
            return super().__call__(prompt, timeout=timeout)
        self.prompts.append(prompt)
        amount = json.loads(prompt.split("\n材料\n")[-1])["input"]["business.loan.qty"]["value"]
        raw = json.dumps({"value": "追查" if RULE in prompt and amount > 3 else "免查",
                          "reason": "按门槛判断", "status": "fact", "used": ["business.loan.qty"]})
        return raw, {"input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}


class CorrectionTest(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        a, b = self.root / "借出.csv", self.root / "借出.txt"
        a.write_text(TABLE, encoding="utf8")
        b.write_text(HISTORY, encoding="utf8")
        start(self.root / "study", "租借复核", [a], [b])
        self.fake = CorrectionFake()
        self.s = Session(self.root / "study", invoke=self.fake)
        pipeline.advance(self.s)
        interview.record(self.s, "chase", interview.NOTE, PRIVATE + "。按三件分界。", by="合成甲", simulated=False)

    def test_change_reason_is_not_a_rule(self):
        self.fake.patch["change"] = "只把模拟回答写入修改说明。"
        with self.assertRaisesRegex(ValueError, "模拟"):
            pipeline.advance(self.s)
        self.assertNotIn("distill", self.s.get("progress")["done"])
        self.assertFalse((self.s.path / "revised.json").exists())

    def test_candidate_and_cases_are_separate(self):
        result = pipeline.advance(self.s)
        self.assertIn(RULE, self.s.get("revised")["decisions"][0]["method"])
        self.assertNotIn(RULE, str(self.s.get("contrasted")))
        self.assertNotIn(PRIVATE, str(pipeline.projection(self.s, "revised")))
        self.assertNotIn("examples", str(pipeline.projection(self.s, "revised")))
        self.assertEqual(result["corrections"]["rules"], self.fake.plan)
        distill = next(p for p in self.fake.prompts if "仅将本次 DORA" in p)
        self.assertNotIn('"value":"免查"', distill)

    def test_compare_actual_definition_blind_and_tamper_evident(self):
        from kowiki.quality import corrections
        pipeline.advance(self.s)
        folder = self.root / "paired"
        report = corrections.study(self.s, folder)
        self.assertEqual((report["summary"]["fixed"], report["summary"]["maintained"]), (1, 1))
        self.assertTrue(report["summary"]["passed"])
        self.assertFalse(report["independent"])
        self.assertFalse(report["businessAccepted"])
        replay = [p for p in self.fake.prompts if "独立回放一个业务判断" in p]
        self.assertEqual(len(replay), 4)
        for p in replay:
            self.assertNotIn(PRIVATE, p)
            self.assertNotIn('"examples"', p)
            self.assertNotIn('"expected"', p)
        self.assertEqual(corrections.study(self.s, folder), report)
        self.assertEqual(len(replay), len([p for p in self.fake.prompts if "独立回放一个业务判断" in p]))
        path = next(folder.glob("*.json"))
        row = json.loads(path.read_text(encoding="utf8"))
        row["answer"] += " "
        path.write_text(json.dumps(row), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "回执"):
            corrections.study(self.s, folder)
        pack = self.s.get("corrections")
        pack["rules"][0]["examples"][0]["value"] = "伪造"
        self.s.put("corrections", pack)
        with self.assertRaisesRegex(ValueError, "复测题"):
            pipeline.describe(self.s, self.s.get("progress")["done"])

    def test_invalid_record_cannot_hide_behind_a_valid_local_cache(self):
        from kowiki.quality import corrections

        pipeline.advance(self.s)
        folder = self.root / "trusted"
        corrections.study(self.s, folder)
        key = next(iter(self.s.get("correction-replay/index")["replies"]))
        event = self.s.get("correction-replay/" + key)
        event["receipt"]["elapsed"] = 1000
        self.s.put("correction-replay/" + key, event)
        with self.assertRaisesRegex(ValueError, "冻结"):
            corrections.study(self.s, folder)

    def test_authoring_collects_paired_replies_once_and_quality_reads_offline(self):
        from kowiki.agent import dsh
        from kowiki.quality import cli
        from unittest.mock import patch

        pipeline.advance(self.s)
        self.assertEqual(sum("独立回放一个业务判断" in p for p in self.fake.prompts), 4)
        out = self.root / "report.json"
        args = cli.arguments().parse_args(["corrections", "--dir", str(self.s.path), "--out", str(out)])
        with patch.object(dsh, "run", side_effect=AssertionError("只读复测不得重新答题")):
            self.assertTrue(cli.execute(args)["passed"])
        self.assertEqual(json.loads(out.read_text("utf8"))["summary"]["fixed"], 1)
        self.s.put("correction-replay/index", {"replies": {}})
        args.out = self.root / "bad.json"
        with self.assertRaisesRegex(ValueError, "索引"):
            cli.execute(args)
        self.assertFalse(args.out.exists())

    def test_explicit_live_correction_replay_uses_current_session(self):
        from unittest.mock import patch
        from kowiki.agent import dsh, host
        from kowiki.quality import cli

        pipeline.advance(self.s)
        out = self.root / "host.json"
        args = cli.arguments().parse_args(["corrections", "--dir", str(self.s.path), "--out", str(out), "--host"])

        def exchange(prompt, images, timeout):
            self.assertNotIn(PRIVATE, prompt)
            return self.fake(prompt, timeout=timeout)[0].encode()

        with (patch.object(host, "_files", exchange),
              patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter"))):
            self.assertTrue(cli.execute(args)["passed"])
        report = json.loads(out.read_bytes())
        self.assertFalse(report["independent"])
        self.assertEqual({r[k]["receipt"]["driver"] for r in report["rows"] for k in ("before", "after")}, {"host"})

    def test_follow_up_freezes_a_separate_replay_for_offline_review(self):
        from kowiki.agent.authoring import review
        from kowiki.quality import corrections

        pipeline.advance(self.s)
        first = self.s.get("progress")
        rect = review.workspace(self.s)
        rect.put("initial", self.s.get("revised"))
        rect.put("turns/discover", self.s.get("turns/discover"))
        rect.put("turns/interview", {**self.s.get("turns/interview"), "guidance": "补访限制仅作练习"})
        interview.record(rect, "chase", interview.NOTE, "按三件分界。", by="甲", simulated=False, trial_only=True)
        review.finish(self.s)
        self.assertEqual(first, self.s.get("progress"))
        self.s.invoke = lambda *a, **kw: self.fail("只读复测不应重新调用模型")
        report = corrections.study(self.s, self.root / "feedback-offline", follow_up=True)
        self.assertTrue(report["trialOnly"])
        self.assertEqual(report["summary"]["maintained"], 2)
        self.assertNotEqual(report["before"], report["after"])

    def test_pending_and_invalid_never_pass(self):
        from kowiki.quality import corrections
        self.fake.plan.append({"decision": "chase", "pending": "具体日期尚未确定"})
        pipeline.advance(self.s)
        def bad(prompt, *, timeout):
            raw = '{"value":null}'
            return raw, {"input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}
        self.s.invoke = bad
        result = corrections.study(self.s, self.root / "bad", allow_model=True)
        self.assertFalse(result["summary"]["passed"])
        self.assertEqual(result["summary"]["invalid"], 2)
        self.assertEqual(result["summary"]["pending"], 1)

    def test_reject_biased_or_unfounded_questions(self):
        from kowiki.agent.authoring import corrections
        from kowiki.agent import projection
        g = projection.portable_graph(pipeline.projection(self.s, "contrasted"))
        for k, v in [("result", "wrong"), ("examples", [proposal()["examples"][0]] * 2),
                     ("pass", True), ("examples", [{**ex, "value": "一样"} for ex in proposal()["examples"]])]:
            with self.subTest(key=k), self.assertRaises(ValueError):
                corrections.check_rules([{**proposal(), k: v}], {"chase"}, g)
        with self.assertRaises(ValueError):
            corrections.check_basis([{**proposal(), "basis": "自称原句"}], self.s.get("responses"))


class BuilderTest(unittest.TestCase):
    def setUp(self):
        import base64
        import os
        from unittest.mock import patch
        from kowiki.agent import dsh
        from kowiki.workspace import applications
        from kowiki.tests.test_growth import TEAM
        from kowiki.workspace.store import Store, Actor

        self.fake = CorrectionFake()
        self.store = Store(self.enterContext(TemporaryDirectory()))
        self.actor = Actor("合成复核", "developer", (TEAM,))
        self.enterContext(applications.Registry(examples=False).activate())
        self.enterContext(patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM}))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.enterContext(patch.object(dsh, "run", self.fake))
        self.meta = {}
        self.edit("create", mode="grow", name="合成核对", team=TEAM)
        self.edit("contract", deliver="租借核对")
        for name, use, raw in [("借出.csv", "pastIn", TABLE), ("清单.txt", "pastOut", HISTORY)]:
            self.edit("upload", name=name, use=use, case="S1", scope="通用", edition="1",
                      authorized=True, data=base64.b64encode(raw.encode()).decode())
        for _ in range(7):
            self.edit("grow", authorized=True)

    def edit(self, op, **body):
        from kowiki.builder import service
        self.meta = service.write(self.store, {**self.meta, **body, "op": op}, self.actor, False, lambda: self.actor)

    def load(self):
        from kowiki.builder import repository
        with self.store.connection() as db:
            return repository.load(db, self.meta["id"], self.actor, False)

    def answer(self, *, trial=False):
        self.edit("replyGrowth", key="chase", fields={"dialogue": "按三件分界。" + PRIVATE}, trialOnly=trial)

    def test_live_draft_retest_and_signoff(self):
        from kowiki.builder import correction_checks, gates, runs
        self.answer()
        self.edit("grow", authorized=True)
        s = self.load()
        current = correction_checks.current(s)
        self.assertTrue(current["passed"])
        self.assertFalse(gates.statuses(s)["confirmable"])
        self.assertNotIn(PRIVATE, str(runs.snapshot(s)))
        self.assertNotIn("examples", str(runs.snapshot(s)))
        with self.assertRaises(ValueError):
            self.edit("reviewCorrections", report="not-current", confirmed=True, why="合成核对")
        self.edit("reviewCorrections", report=current["id"], confirmed=True, why="逐题核实")
        updated = self.load()
        self.assertFalse(correction_checks.blockers(updated))
        self.assertNotEqual(runs.validation_key(s), runs.validation_key(updated))
        next(row for row in updated["items"].values() if row["kind"] == "decision")["title"] = "新版"
        self.assertTrue(correction_checks.blockers(updated))
        with self.assertRaises(ValueError):
            self.edit("retestCorrections", authorized=False)

    def test_retry_only_the_invalid_reply(self):
        from unittest.mock import patch
        from kowiki.agent import dsh
        from kowiki.builder import correction_checks
        self.answer()
        def once(prompt, *, timeout):
            if "独立回放一个业务判断" in prompt and RULE in prompt and json.loads(prompt.split("\n材料\n")[-1])["input"]["business.loan.qty"]["value"] == 4:
                return "{}", {"input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(b"{}")}
            return self.fake(prompt, timeout=timeout)
        with patch.object(dsh, "run", once):
            self.edit("grow", authorized=True)
        bad = self.load()
        self.assertFalse(correction_checks.current(bad)["passed"])
        n = len(self.fake.prompts)
        self.edit("retestCorrections", authorized=True)
        self.assertEqual(len(self.fake.prompts), n + 1)
        self.assertTrue(correction_checks.current(self.load())["passed"])

    def test_preserve_current_revision_on_outage(self):
        from unittest.mock import patch
        from kowiki.agent import dsh
        self.answer()
        before = self.load()
        def offline(prompt, *, timeout):
            if "独立回放一个业务判断" in prompt:
                raise ValueError("暂不可用")
            return self.fake(prompt, timeout=timeout)
        with patch.object(dsh, "run", offline), self.assertRaisesRegex(ValueError, "暂不可用"):
            self.edit("grow", authorized=True)
        self.assertEqual(before, self.load())
        self.edit("grow", authorized=True)
        self.assertTrue(self.load()["correctionChecks"]["passed"])

    def test_expert_amendment_keeps_failed_inputs_and_prevents_signoff(self):
        from kowiki.builder import correction_checks, gates
        self.answer(trial=True)
        self.fake.plan[0]["examples"][0]["value"] = "错误的模型预期"
        self.edit("grow", authorized=True)
        s = self.load()
        report = correction_checks.current(s)
        self.assertFalse(report["passed"])
        with self.assertRaises(ValueError):
            self.edit("reviewCorrections", report=report["id"], confirmed=True, why="手动跳过")
        amended = {"report": report["id"], "round": "corrections", "confirmed": True, "why": "门槛当天无需追查"}
        changed = proposal()
        changed["examples"][0]["input"]["business.loan.qty"] = 2
        with self.assertRaisesRegex(ValueError, "输入"):
            self.edit("amendCorrections", rules=[changed], **amended)
        self.edit("amendCorrections", rules=[proposal()], **amended)
        self.assertFalse(correction_checks.current(self.load()))
        self.edit("retestCorrections", authorized=True)
        updated = self.load()
        self.assertIn("错误的模型预期", str(updated["growth"]["corrections"]))
        checked = correction_checks.current(updated)
        self.assertTrue(checked["passed"])
        self.assertNotEqual(report["id"], checked["id"])
        self.edit("reviewCorrections", report=checked["id"], confirmed=True, why="复核通过")
        self.assertTrue(correction_checks.trial_only(self.load()))
        self.assertFalse(gates.statuses(self.load())["canAttestReport"])


class InterviewPathTest(unittest.TestCase):
    def test_handoff_import_is_offline_and_must_be_rechecked(self):
        from unittest.mock import patch
        import os
        from kowiki.agent import dsh
        from kowiki.builder import bridge, correction_checks, handoff, repository, service
        from kowiki.tests.test_growth import TEAM
        from kowiki.workspace import applications
        from kowiki.workspace.store import Store, Actor

        fx = CorrectionTest()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        pipeline.advance(fx.s)
        actor = Actor("合成乙", "developer", (TEAM,))
        store = Store(fx.root / "workspace")
        self.enterContext(applications.Registry(examples=False).activate())
        self.enterContext(patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM}))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        with patch.object(dsh, "run", side_effect=AssertionError("导入期间不可调用模型")):
            key = handoff.Study(fx.s.path, TEAM, "合成核对").open(store, actor, False, lambda: actor)
        with store.connection() as db:
            first = repository.load(db, key, actor, False)
        self.assertTrue(correction_checks.blockers(first))
        self.assertFalse((bridge.folder_for(store, first) / "calls").exists())
        self.assertFalse((bridge.folder_for(store, first) / "correction-replay").exists())
        with patch.object(dsh, "run", fx.fake):
            service.write(store, {"op": "retestCorrections", "id": key, "rev": first["rev"], "authorized": True},
                          actor, False, lambda: actor)
        with store.connection() as db:
            updated = repository.load(db, key, actor, False)
        self.assertTrue(correction_checks.current(updated)["passed"])
        fx.s.put("turns/correction-cases", {"rules": []})
        with self.assertRaises(ValueError):
            handoff.Study(fx.s.path, TEAM, "新一版")

    def test_unplanned_expert_edit_requires_authorization_and_keeps_private_turns_local(self):
        from unittest.mock import patch
        from kowiki.agent import dsh
        from kowiki.builder import correction_checks, runs
        from kowiki.tests.test_dialogue import Interview

        user = Interview()
        self.addCleanup(user.doCleanups)
        user.setUp()
        note = user.talk("interview", focus=user.action, correction="私聊不外发，按三件分界并复核")
        note = user.talk("confirmInterview", note, confirmed=True, finding="按三件分界")
        fake = CorrectionFake()
        with patch.object(dsh, "run", fake):
            merged = user.talk("merge", note, **user.approved(note))
            user.x.meta["rev"] = merged["mergedAt"]
            draft = user.x.load()
            self.assertTrue(correction_checks.queued(draft))
            self.assertFalse(fake.prompts)
            self.assertTrue(correction_checks.blockers(draft))
            user.x.edit("retestCorrections", authorized=True)
        updated = user.x.load()
        self.assertFalse(correction_checks.queued(updated))
        self.assertTrue(correction_checks.current(updated))
        self.assertNotIn("私聊不外发", str(fake.prompts))
        self.assertNotIn("additionalChecks", str(runs.snapshot(updated)))
        self.assertNotIn("按三件分界", str(runs.snapshot(updated)))


class FrozenHistoryTest(unittest.TestCase):
    def test_same_score_can_hide_regression_on_two_pages_and_a_constraint(self):
        from kowiki.quality import decision_cases, reassessment
        from kowiki.sources import fingerprint

        outputs = {"a": {"label": "上界"}, "b": {"label": "下界"}}
        check = {"terms": ["a"], "op": "atMost", "value": 5}
        question = {"condition": "合成边界判断", "scope": "C1",
                    "expected": {"a": {"value": 5}, "b": {"value": 3}},
                    "constraints": [check]}
        pages = [dict(question, page=n) for n in (1, 2)]

        def snapshot(a, b):
            answers = {"C1": {"values": {"a": {"value": a, "status": "fact"}, "b": {"value": b, "status": "fact"}}}}
            cases, stats = decision_cases.compare(pages, answers)
            return {"engine": "ko-decision/1", "inputs": {}, "sources": {}, "outputs": outputs,
                    "baseline": fingerprint([outputs, pages]), "cases": cases, "answers": answers,
                    "summary": {**stats, "cases": 2, "scopes": 1}}

        original, updated = snapshot(5, 2), snapshot(6, 3)
        updated["previous"] = fingerprint(original)
        delta = reassessment.changes(original, updated)
        self.assertEqual(delta["before"]["history"], delta["after"]["history"])
        self.assertEqual(len(delta["regressions"]), 2)
        self.assertEqual({r["section"] for r in delta["regressions"]}, {"expected", "constraints"})
