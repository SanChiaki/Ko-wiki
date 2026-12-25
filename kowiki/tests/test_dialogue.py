"""The headless interview and both authorized Harness roles share the same scoped prompts."""

import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.agent.authoring import dialogue, interview
from kowiki.agent.prompt_view import EXPERIENCE
from kowiki.builder import harness_changes, repository, runs, service
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host
from kowiki.workspace.store import Conflict, Forbidden


class Interview(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.dev = x.expert
        self.user = x.store.session_actor(x.user_session)
        self.key = x.meta["id"]
        self.decision = "decision-business.chase"
        self.action = next(
            i for i, r in x.load()["items"].items() if r["kind"] == "action"
        )
        self.version = ""
        self.actor = self.dev

    def before(self, *, new=False):
        x = self.x
        with x.store.connection(write=True) as db:
            early = repository.load(db, self.key, self.dev, False, x.meta["rev"] - 2)
            early["rev"] = x.meta["rev"]
            if new:
                g = early["growth"]
                r = g["interview"]["sessions"][0]
                r.pop("questions", None)
                r["focus"] = "何时需要补证？"
                g["waiting"] = [[r["decision"], interview.NOTE]]
            repository.save(db, early, self.dev, "合成待访谈候选")
            x.meta["rev"] = early["rev"]
        return early

    def read(self, tid=""):
        return service.get(
            self.x.store,
            {
                "op": "conversation",
                "id": self.key,
                "thread": tid,
                "version": self.version,
            },
            self.actor,
            False,
        )

    def talk(self, action="send", t=None, **kwargs):
        b = {
            "op": "conversation",
            "id": self.key,
            "rev": self.read()["rev"],
            "action": action,
            "version": self.version,
            "authorized": True,
        }
        if t:
            b.update(thread=t["id"], serial=t["serial"])
        res = self.x.post({**b, **kwargs}, self.actor)
        return self.read(res["thread"])["thread"]

    def approved(self, t):
        return {
            "confirmed": True,
            "selected": [{"id": r["id"], "body": r["body"]} for r in t["suggestions"]],
        }

    def test_distinct_questions_and_headless_parity(self):
        s = self.before()
        topic = dialogue.context(s["items"], self.action)
        asked = []

        def invoke(prompt, *, timeout):
            asked.append(prompt)
            return self.x.runner(prompt, timeout=timeout)

        with patch.object(dsh, "run", invoke):
            t = self.talk("interview", focus=self.action)
            self.assertTrue(t["dora"]["planned"])
            self.assertEqual(len(t["messages"]), 1)
            a = self.talk(t=t, text="按实际归还时间")
            self.assertIn("按实际归还时间", a["messages"][-1]["text"])
            self.assertEqual(2, len(asked))
            self.assertIn(EXPERIENCE, asked[0])
            agenda = json.loads(asked[0].splitlines()[-1])["agenda"]
            self.assertNotIn("questions", agenda)
            out = dialogue.turn(
                s["contract"]["deliver"], topic, a["messages"][:-1], agenda=agenda
            )
            self.assertEqual(a["messages"][-1]["text"], out["reply"])
            self.assertEqual(asked[1], asked[2])
        self.assertEqual(self.x.load()["rev"], s["rev"])
        self.assertTrue(self.x.load()["growth"]["waiting"])
        with self.assertRaises(ValueError):
            self.talk("confirmInterview", a, confirmed=True, finding="伪造纪要")
        with self.assertRaises(ValueError):
            self.talk(t=t, text="过期窗口")
        with self.assertRaises(ValueError):
            self.talk(t=a, text="换稿", case="S1")
        t = self.talk(t=a, text="缺凭证只标待核")
        self.assertTrue(t["dora"]["finding"])
        self.assertEqual(t["suggestions"][0]["target"], self.action)
        with self.assertRaises(ValueError):
            self.talk("merge", t, **self.approved(t))
        done = self.talk(
            "confirmInterview",
            t,
            confirmed=True,
            resolve=True,
            finding="专家核定的归还口径",
        )
        s2 = self.x.load()
        self.assertEqual(s2["items"], s["items"])
        self.assertFalse(s2["growth"]["waiting"])
        self.assertEqual(len(s2["growth"]["answers"]), 1)
        row = s2["growth"]["answers"][0]
        self.assertEqual(row["answer"], "专家核定的归还口径")
        self.assertEqual(row["field"], interview.NOTE)
        self.assertNotIn("按实际归还时间", str(s2["interviewNotes"]))
        self.assertTrue(done["dora"]["confirmed"])
        merged = self.talk("merge", done, **self.approved(done))
        self.assertTrue(merged["merged"])
        self.x.meta["rev"] = merged["mergedAt"]
        expected = done["suggestions"][0]["body"]
        self.assertEqual(self.x.load()["items"][self.action]["body"], expected)
        self.x.edit("grow", authorized=True)
        spec = agent_host._package_for(self.x.store, runs.snapshot(self.x.load()))
        self.assertIn(expected, str(spec["graph"]["actions"]))
        self.assertNotIn("专家核定的归还口径", str(spec))

    def test_trial_links_are_private_and_only_the_approved_wording_reaches_the_run(
        self,
    ):
        old = self.talk(text="给我一页复核稿", case="S1")
        iv = self.talk(
            "interview",
            focus=self.action,
            correction="个人原话不应进入出稿，缺凭证需核对",
        )
        iv = self.talk(
            "confirmInterview", iv, confirmed=True, finding="内部纪要不能带入试做"
        )

        def enter():
            return service.get(
                self.x.store,
                {"op": "conversation", "id": self.key, "trialOf": iv["id"]},
                self.actor,
                False,
            )

        with self.assertRaises(ValueError):
            enter()
        with self.assertRaises(ValueError):
            self.talk(case="S1", text="不应执行", trialOf=iv["id"])
        merged = self.talk("merge", iv, **self.approved(iv))
        self.assertTrue(enter()["trialOf"]["unchanged"])
        with self.assertRaises(ValueError):
            self.talk(text="没有输入", trialOf=iv["id"])
        with self.assertRaises(ValueError):
            self.talk("repeat", old, trialOf=old["id"])
        calls = []

        def invoke(prompt, *, timeout):
            calls.append(prompt)
            return self.x.runner(prompt, timeout=timeout)

        with patch.object(dsh, "run", invoke):
            new = self.talk("repeat", old, trialOf=iv["id"])
            fresh = self.talk(case="S1", text="只核对借出的实物", trialOf=iv["id"])
        self.assertEqual(new["repeatFrom"], old["id"])
        self.assertEqual(
            new["project"]["run"]["inputDigest"], old["project"]["run"]["inputDigest"]
        )
        self.assertNotEqual(
            new["project"]["run"]["agent"]["digest"],
            old["project"]["run"]["agent"]["digest"],
        )
        self.assertNotIn("个人原话不应进入出稿", str(calls))
        self.assertNotIn("内部纪要不能带入试做", str(calls))
        self.assertNotIn(iv["id"], str(calls))
        self.assertIn(merged["merged"][0]["applied"], str(calls))
        self.assertIsNone(self.read(old["id"])["trialOf"])
        for trial in (new, fresh):
            source = self.read(trial["id"])["trialOf"]
            self.assertEqual(source["id"], iv["id"])
            self.assertEqual(source["mergedAt"], merged["mergedAt"])
        linked = {
            r["id"] for r in self.read(iv["id"])["threads"] if r["trialOf"] == iv["id"]
        }
        self.assertEqual(linked, {new["id"], fresh["id"]})
        self.actor = self.x.assessor
        self.assertEqual(self.read()["threads"], [])
        with self.assertRaises(Forbidden):
            enter()
        with self.assertRaises(Forbidden):
            self.talk(text="不应执行", case="S1", trialOf=iv["id"])

    def test_other_speaker_and_new_plan(self):
        self.before(new=True)
        a = self.talk("interview", focus=self.decision)
        self.actor = self.x.assessor
        self.assertEqual(self.read()["myTalks"], [])
        with self.assertRaises(Forbidden):
            self.read(a["id"])
        b = self.talk("interview", focus=self.decision)
        b = self.talk(t=b, text="先查凭证")
        b = self.talk("summarize", b)
        self.talk(
            "confirmInterview", b, confirmed=True, resolve=True, finding="有凭证再判断"
        )
        self.actor = self.dev
        with self.assertRaises(Conflict):
            self.talk(t=a, text="不能覆盖已有结论")
        self.assertEqual(
            self.x.load()["growth"]["answers"][0]["by"], self.x.assessor.name
        )

    def test_private_preview_and_explicit_share(self):
        s = self.before()
        self.version = self.x.post(
            {
                "op": "previewAccess",
                "id": self.key,
                "action": "invite",
                "member": self.user.name,
                "rev": s["rev"],
                "confirmed": True,
            }
        )["key"]
        self.actor = self.user
        t = self.talk("interview", focus=self.action)
        self.assertFalse(t["dora"]["planned"])
        self.assertFalse(t["dora"]["agenda"])
        self.assertFalse(t["dora"]["evidence"])
        t = self.talk(t=t, text="个人项目细节不分享")
        t = self.talk("summarize", t)
        t = self.talk("confirmInterview", t, confirmed=True, finding="个人纪要不外发")
        with self.assertRaises(Forbidden):
            self.talk("merge", t, **self.approved(t))
        self.assertEqual(s, self.x.load())
        self.talk("share", t, share=True, **self.approved(t))
        with self.x.store.connection() as db:
            inbox = harness_changes.inbox(db, self.x.load())
        self.assertNotIn("不分享", str(inbox))
        self.assertNotIn("不外发", str(inbox))
        self.assertEqual(len(inbox), 1)
        self.x.post(
            {
                "op": "decideSuggestion",
                "id": self.key,
                "rev": s["rev"],
                "key": inbox[0]["id"],
                "outcome": "merge",
                "confirmed": True,
                "body": inbox[0]["body"],
            }
        )
        nxt = self.x.load()
        self.assertEqual(nxt["items"][self.action]["body"], inbox[0]["body"])
        self.assertEqual(nxt["growth"], s["growth"])

    def test_manual_wording_before_distill_and_protected_structure(self):
        s = self.before()
        action = s["items"][self.action]
        self.assertEqual(action["reads"], ["loan.qty"])
        self.assertEqual(action["result_fields"], ["memo.state"])
        for key in [self.action, self.decision]:
            card = s["items"][key]
            body = card["title"] + "仅合成说明"
            request = {
                "key": key,
                "editAs": "wording",
                "title": card["title"],
                "body": body,
                "why": "核对范围",
            }
            with self.assertRaises(ValueError):
                self.x.edit("change", **request, properties=[])
            with self.assertRaises(ValueError):
                self.x.edit("change", **request, result_fields=[])
            self.x.edit("change", **request)
            pending = next(
                c["id"]
                for c in self.x.load()["changes"].values()
                if c["status"] == "pending"
            )
            with self.assertRaises(ValueError):
                self.x.edit("grow", authorized=True)
            self.x.edit("review", key=pending, outcome="merge", why="明确采用")
            self.assertEqual(self.x.load()["items"][key], {**card, "body": body})
        self.x.edit("replyGrowth", key="chase", fields={k: "合成口径" for k in "DORA"})
        self.x.edit("grow", authorized=True)
        for key in [self.action, self.decision]:
            self.assertIn("仅合成说明", self.x.load()["items"][key]["body"])
        for key in ("reads", "result_fields"):
            self.assertEqual(self.x.load()["items"][self.action][key], action[key])

    def test_unplanned_does_not_touch_definition_or_publish(self):
        s = self.x.load()
        t = self.talk("interview", focus=self.decision)
        self.assertFalse(t["dora"]["planned"])
        with patch.object(dsh, "run", side_effect=ValueError("服务不可用")):
            t = self.talk(t=t, text="核对归还时间")
        self.assertIn("服务不可用", t["problem"])
        self.assertEqual(t["messages"][-1]["text"], "核对归还时间")
        t = self.talk("retryInterview", t)
        t = self.talk("summarize", t)
        self.talk("confirmInterview", t, confirmed=True, finding="核实时间")
        self.assertEqual(s["growth"], self.x.load()["growth"])
        self.assertEqual(s["items"], self.x.load()["items"])
        self.assertEqual("draft", self.x.load()["status"])

    def test_note_only_keeps_pending_and_reviewer_can_answer_later(self):
        s = self.before(new=True)
        t = self.talk(
            "interview",
            focus=self.action,
            correction="只确认归还时间，尚不确定逾期口径",
        )
        self.assertEqual(t["messages"][0]["role"], "user")
        self.assertTrue(t["dora"]["finding"])
        t = self.talk("confirmInterview", t, confirmed=True, finding="有待补证")
        self.assertFalse(t["dora"]["resolved"])
        self.assertEqual(s["growth"], self.x.load()["growth"])
        self.assertNotIn("尚不确定逾期口径", str(self.x.load()["interviewNotes"]))
        self.assertEqual(s["items"], self.x.load()["items"])
        self.actor = self.x.assessor
        t = self.talk(
            "interview", focus=self.decision, correction="无归还凭证时保留待核"
        )
        self.talk(
            "confirmInterview",
            t,
            confirmed=True,
            resolve=True,
            finding="先核对实物和凭证",
        )
        state = self.x.load()
        self.assertEqual(len(state["interviewNotes"]), 2)
        self.assertFalse(state["growth"]["waiting"])
        self.assertEqual(state["growth"]["answers"][0]["answer"], "先核对实物和凭证")

    def test_unrelated_collaboration_does_not_lose_an_answer(self):
        s = self.before()
        t = self.talk("interview", focus=self.action)

        def concurrent(prompt, *, timeout):
            with self.x.store.connection(write=True) as db:
                active = repository.load(db, self.key, self.x.assessor, False)
                repository.save(db, active, self.x.assessor, "协作留言")
            return self.x.runner(prompt, timeout=timeout)

        with patch.object(dsh, "run", concurrent):
            t = self.talk(t=t, text="先核对归还时间")
        self.assertIn("先核对归还时间", t["messages"][-1]["text"])
        t = self.talk("summarize", t, rev=s["rev"])
        self.assertTrue(t["dora"]["finding"])
        with self.x.store.connection(write=True) as db:
            active = repository.load(db, self.key, self.x.assessor, False)
            active["items"][self.action]["body"] = "已被其他开发者更改"
            repository.save(db, active, self.x.assessor, "复核")
        with self.assertRaises(Conflict):
            self.talk(
                "confirmInterview",
                t,
                confirmed=True,
                resolve=True,
                finding="采用旧结论",
                rev=s["rev"],
            )
        self.assertTrue(self.x.load()["growth"]["waiting"])
        self.assertFalse(self.read(t["id"])["thread"]["canWrite"])

    def test_short_form_legacy_adapter_records_one_finding(self):
        self.before(new=True)
        self.x.edit("replyGrowth", key="chase", fields={"dialogue": "缺凭证列待核"})
        state = self.x.load()["growth"]
        self.assertEqual([r["field"] for r in state["answers"]], [interview.NOTE])
        self.assertFalse(state["waiting"])

    def test_untrusted_model_cannot_claim_evidence_or_approve(self):
        topic = dialogue.context(self.x.load()["items"], self.action)
        msgs = [
            {"id": "first", "role": "assistant", "text": "提问"},
            {"id": "user", "role": "user", "text": "原话"},
        ]
        change = {
            "target": "1",
            "body": "说明",
            "why": "依据",
            "test": "验证",
            "evidence": [2],
        }
        tests = [
            {"question": "一？二？"},
            {"question": "不当指令。"},
            {"question": "只补发B-A件吗？"},
        ]
        tests.append(
            {
                "finding": "核对",
                "pending": [],
                "changes": [{**change, "body": "需补B-A件"}],
            }
        )
        for bad in (
            {"target": "new"},
            {"evidence": [1]},
            {"approve": True},
            {"target": 90},
        ):
            tests.append(
                {"finding": "内容", "pending": [], "changes": [{**change, **bad}]}
            )
        for reply in tests:

            def invoke(prompt, *, timeout, reply=reply):
                raw = json.dumps(reply)
                return raw, {
                    "input_sha256": digest(prompt.encode()),
                    "output_sha256": digest(raw.encode()),
                }

            with self.assertRaises(ValueError):
                dialogue.turn("目标", deepcopy(topic), msgs, invoke=invoke)
