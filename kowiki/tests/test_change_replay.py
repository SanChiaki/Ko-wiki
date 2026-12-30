"""Checked wording changes. Synthetic decisions and a scripted model, no provider or Studio."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from kowiki.builder import change_replay, runs
from kowiki.tests import test_decision_cases as cases
from kowiki.workspace.store import Conflict

KEY = cases.KEY

METHOD = "method-" + KEY + "-method"
STRICT = "没有盘点记录时一律待核。"
BASIS = [{"from": "expert", "quote": "口头清点不算数"}]


class Wording(cases.Reader):
    """The scripted answer depends on the wording under test, like a model would."""

    strict = STRICT
    wrong = False

    def __call__(self, p, **kw):
        self.hit = self.strict in p
        return super().__call__(p, **kw)

    def answer(self, p):
        result = super().answer(p)
        if "逐个范围给出可复核" in p and self.hit:
            values = result["answers"]["C1"]["values"]
            if self.wrong:
                values["O2"] = {"value": None, "status": "unknown", "condition": "缺盘点记录"}
            else:
                values["O1"]["value"], values["O2"]["value"] = 5, 3
        return result


class ChangeHosts(cases.DecisionHosts):
    """The learned synthetic Agent with one current report, shared by the core and conversation tests."""

    def setUp(self):
        super().setUp()
        self.fake.__class__ = Wording
        self.post("decisionBenchmark", decision=KEY, case="A", element="跟进", authorized=True)

    def propose(self, body=STRICT, *, via="talk-1", **kw):
        title = self.state()["items"][METHOD]["title"]
        extra = {"via": {"host": "dsh", "conversation": via, "basis": BASIS}} if via else {}
        self.post("change", key=METHOD, editAs="wording", title=title, body=body, why="口头清点不算数", **extra, **kw)
        return next(k for k, c in self.state()["changes"].items() if c["status"] == "pending")

    def replay(self, key):
        self.post("replayChange", key=key, authorized=True)
        return self.state()["changes"][key]["replay"]


# The inherited fixture tests already run in their own module.
for name in [n for n in dir(cases.DecisionHosts) if n.startswith("test_")]:
    setattr(ChangeHosts, name, None)


class ChangeReplay(ChangeHosts):
    def test_replay_keeps_the_draft_and_merge_shows_the_checked_report(self):
        before = self.state()
        key = self.propose()
        self.assertEqual(self.state()["items"], before["items"])
        with self.assertRaisesRegex(ValueError, "先按修改重跑"):
            self.post("review", key=key, outcome="merge", why="已核对")
        with self.assertRaisesRegex(ValueError, "授权"):
            self.post("replayChange", key=key)
        replay = self.replay(key)
        after = self.state()
        self.assertEqual(after["items"], before["items"])
        self.assertEqual(runs.definition(after), runs.definition(before))
        self.assertEqual((replay["number"], replay["changed"], replay["regressions"]), (1, 2, 0))
        shown = self.get("changeReplay", key=key)
        self.assertEqual((shown["before"], shown["after"]), ("证据不足时待核。", STRICT))
        self.assertEqual(shown["via"]["label"], "DSH")
        row = shown["replay"]["rows"][0]
        self.assertEqual([(d["name"], d["before"], d["after"]) for d in row["changed"]],
                         [("归还", "4 件", "5 件"), ("待核", "4 件", "3 件")])
        self.assertEqual((row["before"]["history"], row["after"]["history"]),
                         ({"total": 2, "mismatch": 2}, {"total": 2, "match": 2}))
        public = self.get()["changes"][key]["replay"]
        self.assertTrue(public["current"])
        self.assertFalse({"asset", "basis", "items"} & public.keys())
        with self.assertRaisesRegex(ValueError, "最近一次"):
            self.post("review", key=key, outcome="merge", why="已核对", replay="replay-other")
        self.fake.prompts.clear()
        self.post("review", key=key, outcome="merge", why="已核对", replay=replay["id"])
        self.assertEqual(self.fake.prompts, [])
        merged = self.get()
        self.assertEqual(merged["items"][METHOD]["body"], STRICT)
        old, new = merged["decisionReports"]
        self.assertEqual((old["current"], new["current"], new["change"]), (False, True, key))
        self.assertEqual(self.get("decisionReport", key=new["id"])["summary"]["history"], {"total": 2, "match": 2})
        self.assertEqual(self.get("changeReplay", key=key)["review"]["by"], self.person.name)

    def test_regressions_need_a_separate_confirmation_and_a_reason(self):
        self.fake.wrong = True
        key = self.propose()
        replay = self.replay(key)
        self.assertEqual(replay["regressions"], 1)
        row = self.get("changeReplay", key=key)["replay"]["rows"][0]
        self.assertEqual([r["name"] for r in row["regressions"]], ["归还、待核 合计 8"])
        self.assertEqual(row["changed"][0]["after"], "待核（缺盘点记录）")
        merge = {"key": key, "outcome": "merge", "why": "已核对", "replay": replay["id"]}
        for extra in ({}, {"acceptRegressions": "yes", "regressionWhy": "x"}, {"acceptRegressions": True}):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.post("review", **merge, **extra)
        self.assertEqual(self.state()["changes"][key]["status"], "pending")
        self.post("review", **merge, acceptRegressions=True, regressionWhy="合计口径本来就要补记录")
        review = self.state()["changes"][key]["review"]
        self.assertEqual((review["regressions"], review["regressionWhy"]), (1, "合计口径本来就要补记录"))

    def test_edited_draft_or_new_benchmark_invalidates_the_replay(self):
        key = self.propose()
        replay = self.replay(key)
        s = self.state()
        action = next(k for k, v in s["items"].items() if v["kind"] == "action")
        self.post("change", key=action, editAs="wording", title="标记", body="缺凭证时标记疑似缺口。", why="补充条件")
        other = next(k for k, c in self.state()["changes"].items() if c["status"] == "pending" and k != key)
        self.assertTrue(self.get()["changes"][key]["replay"]["current"])
        self.post("review", key=other, outcome="merge", why="已核对")
        self.assertFalse(self.get()["changes"][key]["replay"]["current"])
        with self.assertRaisesRegex(ValueError, "重新重跑"):
            self.post("review", key=key, outcome="merge", why="已核对", replay=replay["id"])
        with self.assertRaisesRegex(ValueError, "先回放决策"):
            self.post("replayChange", key=key, authorized=True)
        self.post("decisionBenchmark", decision=KEY, case="A", element="跟进", authorized=True)
        again = self.replay(key)
        self.assertEqual(again["number"], 2)
        self.assertEqual(self.get("changeReplay", key=key)["attempts"], 2)
        self.post("review", key=key, outcome="merge", why="已核对", replay=again["id"])

    def test_every_attempt_asks_the_model_again(self):
        key = self.propose()
        self.replay(key)
        self.fake.prompts.clear()
        self.replay(key)
        self.assertEqual(len(self.fake.prompts), 2)

    def test_a_conversation_replaces_only_its_own_pending_change(self):
        first = self.propose()
        with self.assertRaises(Conflict):
            self.propose("另一版说明。")
        with self.assertRaisesRegex(ValueError, "本次对话"):
            self.propose("另一版说明。", via="talk-2", replaces=first)
        second = self.propose("另一版说明。", replaces=first)
        changes = self.state()["changes"]
        self.assertEqual((changes[first]["status"], changes[second]["status"]), ("cancel", "pending"))
        for bad in ({"host": "other", "conversation": "t", "basis": BASIS}, {"host": "dsh", "conversation": "t", "basis": []}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                self.post("change", key="decision-" + KEY, editAs="wording", title="是否追查", body="判定缺口。", why="x", via=bad)

    def test_a_change_typed_in_studio_keeps_its_existing_review(self):
        key = self.propose(via=None)
        self.assertNotIn("via", self.state()["changes"][key])
        self.post("review", key=key, outcome="merge", why="已核对")
        self.assertEqual(self.state()["items"][METHOD]["body"], STRICT)

    def test_a_failed_replay_changes_nothing(self):
        key = self.propose()
        before = self.state()
        with patch.object(change_replay.reassessment, "replay", side_effect=ValueError("模型不可用")):
            with self.assertRaisesRegex(ValueError, "模型不可用"):
                self.post("replayChange", key=key, authorized=True)
        self.assertEqual(self.state(), before)


if __name__ == "__main__":
    unittest.main()
