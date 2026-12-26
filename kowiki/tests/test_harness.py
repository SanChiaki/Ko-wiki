"""Draft and release share a chat protocol, never an implicit edit or an approval."""

import base64
import json
import os
import unittest
from copy import deepcopy
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.agent.authoring import refinement
from kowiki.agent.prompt_view import EXPERIENCE, OBSERVATION
from kowiki.builder import harness_changes, progress, repository, runs, service
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host, commands
from kowiki.workspace import service as projects
from kowiki.workspace.store import Forbidden

TEXT = "后续核对归还时，缺少到期日要单列待核，不能直接断言逾期。"
UPDATED = "缺少到期日时，单列待核并说明缺少依据，不得认定为逾期。"
SAMPLE = [
    {
        "name": "归还.csv",
        "data": base64.b64encode(fixture.history.fixture.TABLE.encode()).decode(),
    }
]


def receipt(prompt, reply):
    raw = json.dumps(reply, ensure_ascii=False)
    return raw, {
        "model": "fixture",
        "input_sha256": digest(prompt.encode()),
        "output_sha256": digest(raw.encode()),
    }


def suggest(prompt, *, timeout):
    payload = json.loads(prompt.split("\n")[-1])
    row = next(m for m in reversed(payload["conversation"]) if m["role"] == "user")
    change = {
        "target": "new",
        "title": "到期日缺失",
        "why": "合成项目原话仅自己可见",
        "test": "空日期时保持待核",
        "body": TEXT,
        "evidence": [row["index"]],
    }
    return receipt(prompt, {"reply": "请核对可复用的条件。", "changes": [change]})


class Conversations(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.user = x.store.session_actor(x.user_session)
        self.dev = x.expert
        self.ident = x.meta["id"]
        self.store = x.store
        self.calls = []

        def invoke(prompt, *, timeout):
            if prompt.startswith(refinement.INSTRUCTIONS):
                self.calls.append(prompt)
                return suggest(prompt, timeout=timeout)
            return x.runner(prompt, timeout=timeout)

        self.enterContext(patch.object(dsh, "run", invoke))

    def get(self, actor=None, **b):
        return service.get(
            self.store,
            {"id": self.ident, "op": "conversation", **b},
            actor or self.dev,
            False,
        )

    def do(self, actor=None, *, action="send", version="", **b):
        data = {
            "id": self.ident,
            "op": "conversation",
            "rev": 0 if version else self.x.load()["rev"],
            "action": action,
            "version": version,
            "authorized": True,
            "text": "请重新核对",
            "name": "试用样例",
            **b,
        }
        r = self.x.post(data, actor)
        return self.get(actor, version=version, thread=r["thread"])["thread"]

    @staticmethod
    def key(t):
        return {"thread": t["id"], "serial": t["serial"]}

    @staticmethod
    def approve(t):
        return {
            "selected": [{"id": t["suggestions"][0]["id"], "body": UPDATED}],
            "confirmed": True,
        }

    def test_directory_job_and_trial_do_not_enlarge_the_knowledge_library(self):
        detail = self.get(op="detail")
        self.assertEqual({detail["docs"][k]["use"] for k in detail["knowledgeSources"]},
                         {"pastIn", "pastOut"})
        self.assertTrue(all(detail["docs"][k]["learned"] for k in detail["knowledgeSources"]))
        before = self.x.load()
        table = "租约\t借出\t归还\nR77\t28\t5\n".encode()
        inputs = [{"name": f"本期/附件/{n}.log", "data": base64.b64encode(b"private").decode()}
                  for n in range(55)]
        inputs.append({"name": "本期/原表/归还.tsv", "data": base64.b64encode(table).decode()})
        t = self.do(inputs=inputs)
        project = t["project"]
        self.assertIn("R77", str(project["pages"]))
        self.assertEqual(project["run"]["inputCoverage"]["opened"], ["in56@1"])
        self.assertEqual(project["run"]["inputCoverage"]["unexamined"], 55)
        self.assertEqual(self.x.load(), before)
        self.assertEqual(self.get(op="detail")["sizes"], detail["sizes"])
        self.assertEqual(self.get(op="detail")["knowledgeSources"], detail["knowledgeSources"])
        # Registering trial material for the whole team stores it separately from private jobs.
        self.x.edit("upload", use="trial", authorized=True, **inputs[-1])
        refreshed = self.get(op="detail")
        trial = next(d for d in refreshed["docs"].values() if d["use"] == "trial")
        self.assertNotIn("learned", trial)
        self.assertNotIn(trial["id"], refreshed["knowledgeSources"])
        self.assertEqual(refreshed["sizes"], detail["sizes"])
        self.assertEqual(refreshed["readingIndex"], detail["readingIndex"])
        self.assertEqual(runs.definition(before), runs.definition(self.x.load()))

    def test_private_turns_first_approval_changes_only_the_copy_second_approval_changes_execution(
        self,
    ):
        original = self.x.load()
        self.assertTrue(self.get(op="detail")["gates"]["canRunTrial"])
        self.assertFalse(self.get(op="detail")["gates"]["prepared"])
        t = self.do(inputs=SAMPLE)
        self.assertEqual(t["project"]["pages"][0]["title"], "归还复核")
        self.assertEqual(self.x.load(), original)
        with self.assertRaises(Forbidden):
            self.get(self.x.assessor, thread=t["id"])
        with self.assertRaises(Forbidden):
            self.get(self.user, thread=t["id"])
        t1 = self.do(**self.key(t), text="把标题改成实物归还复查。以后缺日期保持待核")
        self.assertTrue(t1["messages"][-1]["canAccept"])
        self.assertNotIn("asset", t1["messages"][-1]["proposal"])
        turn = t1["messages"][-1]["id"]
        preview = self.get(**self.key(t1), op="conversationPreview", turn=turn)
        self.assertIn("实物归还复查", str(preview["pages"]))
        with self.assertRaises(ValueError):
            self.do(**self.key(t1), action="accept", turn=turn)
        t2 = self.do(**self.key(t1), action="accept", turn=turn, confirmed=True)
        self.assertIn("实物归还复查", str(t2["project"]["pages"]))
        self.assertEqual(original, self.x.load())
        with self.assertRaises(ValueError):
            self.do(**self.key(t1), action="merge", **self.approve(t1))
        with self.assertRaises(ValueError):
            self.do(
                **self.key(t2), action="merge", selected=self.approve(t2)["selected"]
            )
        with self.assertRaises(ValueError):
            self.do(
                **self.key(t2),
                action="merge",
                confirmed=True,
                selected=self.approve(t2)["selected"] * 2,
            )
        self.assertEqual(original, self.x.load())
        t3 = self.do(**self.key(t2), action="merge", **self.approve(t2))
        self.assertEqual(t3["merged"][0]["applied"], UPDATED)
        self.assertFalse(t3["canWrite"])
        current = self.x.load()
        self.assertEqual(current["rev"], original["rev"] + 1)
        self.assertEqual(current["attempts"], [])
        self.assertFalse(self.store.projects())
        self.assertNotIn("合成项目原话", str(current))
        with self.assertRaises(ValueError):
            self.do(**self.key(t3), action="merge", **self.approve(t2))
        again = self.do(**self.key(t3), action="repeat")
        self.assertNotEqual(
            t3["project"]["run"]["agent"]["digest"],
            again["project"]["run"]["agent"]["digest"],
        )
        self.assertEqual(
            t3["project"]["run"]["inputDigest"], again["project"]["run"]["inputDigest"]
        )
        self.assertIn(UPDATED, self.x.runner.prompts[-1])
        self.assertNotIn("改成实物归还复查", self.x.runner.prompts[-1])
        with self.assertRaises(Forbidden):
            service.download(
                self.store,
                dict(what="conversation", id=self.ident, format="pptx", **self.key(t3)),
                self.user,
                False,
            )
        self.assertTrue(
            service.download(
                self.store,
                dict(what="conversation", id=self.ident, format="pptx", **self.key(t3)),
                self.dev,
                False,
            )[1].startswith(b"PK")
        )

    def test_download_is_pinned_to_last_accepted_file_until_the_next_confirmation(self):
        def download(t):
            return service.download(
                self.store,
                dict(what="conversation", id=self.ident, format="pptx", **self.key(t)),
                self.dev,
                False,
            )

        first = self.do(inputs=SAMPLE)
        name, first_content = download(first)
        asked = self.do(**self.key(first), text="请核对本页依据")
        self.assertEqual(download(asked), (name, first_content))
        edited = self.do(**self.key(asked), text="改标题")
        self.assertEqual(download(edited), (name, first_content))
        applied = self.do(
            **self.key(edited),
            action="accept",
            turn=edited["messages"][-1]["id"],
            confirmed=True,
        )
        self.assertNotEqual(download(applied)[1], first_content)

    def test_feedback_observes_applied_copy_only_when_summarized_again(self):
        original = self.x.load()
        first = self.do(inputs=SAMPLE)
        self.assertIn(OBSERVATION, self.x.runner.prompts[-1])
        preview = self.do(**self.key(first), text="只改本稿标题")

        def last_edit():
            prompt = self.calls[-1]
            self.assertIn(EXPERIENCE, prompt)
            turns = json.loads(prompt.splitlines()[-1])["conversation"]
            return next(m for m in reversed(turns) if m.get("edits"))

        before = last_edit()
        self.assertFalse(before["appliedToThisCopy"])
        count = len(self.calls)
        copy = self.do(**self.key(preview), action="accept",
                       turn=preview["messages"][-1]["id"], confirmed=True)
        self.assertEqual(len(self.calls), count)
        self.do(**self.key(copy), action="summarize")
        after = last_edit()
        self.assertTrue(after["appliedToThisCopy"])
        self.assertEqual(before["edits"], after["edits"])
        self.assertTrue(all(set(edit) <= {"page", "label", "before", "after"}
                            for edit in after["edits"]))
        self.assertEqual(self.x.load(), original)
        self.assertFalse(self.get(op="detail")["suggestionInbox"])

    def _pending_interview(self):
        x = self.x
        with self.store.connection(write=True) as db:
            early = repository.load(db, self.ident, self.dev, False, x.meta["rev"] - 2)
            early["rev"] = x.meta["rev"]
            repository.save(db, early, self.dev, "合成待访谈草稿")
            x.meta["rev"] = early["rev"]
        self.assertTrue(early["growth"]["waiting"])
        return early

    def test_pre_interview_uses_private_copy_then_preserves_feedback(self):
        x = self.x
        early = self._pending_interview()
        progress = self.get(op="detail")["gates"]
        self.assertEqual(progress["steps"][3]["view"], "open")
        self.assertTrue(progress["canRunTrial"])
        self.assertTrue(progress["canEvaluate"])
        self.assertFalse(progress["prepared"])
        self.assertTrue(progress["canExportTrial"])
        spec = json.loads(x.download_agent("trialJson"))
        self.assertEqual(spec["status"], "trial")
        with self.assertRaises(Forbidden):
            x.download_agent("trialJson", actor=self.user)
        t = self.do(case="S1")
        self.assertEqual(t["project"]["files"], ["借出.csv"])
        self.assertEqual(t["project"]["run"]["agent"]["digest"], spec["digest"])
        self.assertEqual(x.load(), early)
        saved = self.do(**self.key(t), action="merge", **self.approve(t))
        self.assertEqual(x.load()["growth"]["waiting"], early["growth"]["waiting"])
        x.meta["rev"] = saved["mergedAt"]
        x.edit("replyGrowth", key="chase", fields={k: "合成答复" for k in "DORA"})
        x.edit("grow", authorized=True)
        self.assertIn(
            UPDATED,
            agent_host._package_for(self.store, runs.snapshot(x.load()))["graph"][
                "guidance"
            ],
        )
        self.assertTrue(self.get(op="detail")["gates"]["canRunTrial"])
        self.assertFalse(self.get(op="detail")["gates"]["prepared"])

    def test_offer_team_trial_keeps_exact_file_and_never_replays_or_shares_private_discussion(self):
        previous = self.x.load()
        private = self.do(inputs=SAMPLE)
        discussed = self.do(text="私人讨论")
        discussed = self.do(**self.key(discussed), case="S1")
        for t in (private, discussed):
            self.assertNotIn("trialOffer", t)
            with self.assertRaises(ValueError):
                self.do(**self.key(t), action="recordTrial", confirmed=True)
        t = self.do(case="S1", text="直接出稿")
        self.assertEqual(t["trialOffer"], {"case": "S1", "request": "直接出稿"})
        with self.assertRaises(ValueError):
            self.do(**self.key(t), action="recordTrial")
        self.assertEqual(self.x.load(), previous)
        with patch.object(dsh, "run", side_effect=AssertionError("登记已有工作稿不得再次调用模型")):
            saved = self.do(**self.key(t), action="recordTrial", confirmed=True)
        live = self.x.load()
        attempt = live["attempts"][-1]
        self.assertNotIn("trialOffer", saved)
        self.assertEqual(saved["recorded"], attempt["id"])
        self.assertEqual(attempt["deck"], attempt["agentReview"]["artifacts"]["pptx"]["sha256"])
        self.assertEqual(attempt["agentRun"]["id"], t["project"]["run"]["id"])
        self.assertTrue(runs.trial_receipt(self.store, live, attempt, archive=True))
        self.assertNotIn("私人讨论", str(live))
        self.assertNotIn("proof", live)
        with self.assertRaises(ValueError):
            self.do(**self.key(saved), action="recordTrial", confirmed=True)

    def test_inflight_progress_is_owner_scoped_content_free_and_removed_even_on_failure(self):
        token = "a7" * 16
        request = {"op": "conversationProgress", "progressId": token}
        updates = []
        original = dsh.run

        def observe(prompt, *, timeout):
            status = self.get(**request)
            updates.append(status)
            self.assertEqual(set(status) - {"step", "label", "ok", "records", "pages"}, set())
            self.assertNotIn("借出", str(status))
            self.assertEqual(self.get(**{**request, "progressId": "c1" * 16}), {})
            other = self.dev._replace(name="另一位开发者")
            self.assertEqual(progress.read(self.store, dict(request, id=self.ident), other, False), {})
            return original(prompt, timeout=timeout)

        with patch.object(dsh, "run", observe):
            self.do(case="S1", progressId=token)
        self.assertTrue(any(x["records"] == 5 for x in updates))
        self.assertTrue(any(x["pages"] == 1 for x in updates))
        self.assertEqual(self.get(**request), {})
        with (
            patch.object(dsh, "run", side_effect=ValueError("未返回结果")),
            self.assertRaisesRegex(ValueError, "未返回结果"),
        ):
            self.do(case="S1", progressId=token)
        self.assertEqual(self.get(**request), {})

    def test_unfinished_draft_can_be_downloaded_but_not_attested(self):
        early = self._pending_interview()
        # This fixture needs two delivery steps followed by an explicit finish.
        with patch("kowiki.agent.runtime.DELIVERY_TURNS", 2):
            t = self.do(case="S1")
            self.assertTrue(t["project"]["run"]["incomplete"])
            self.assertNotIn("trialOffer", t)
            _, raw = service.download(
                self.store,
                dict(what="conversation", id=self.ident, format="pptx", **self.key(t)),
                self.dev,
                False,
            )
            self.assertEqual(raw[:2], b"PK")
            with self.assertRaises(ValueError):
                self.do(**self.key(t), action="recordTrial", confirmed=True)
            self.assertEqual(self.x.load(), early)
            with self.assertRaisesRegex(ValueError, "独立交付未完成"):
                fixture.independent_review(self.x)
        self.assertFalse(self.get(op="detail")["gates"]["validation"])
        self.assertFalse(self.get(op="detail")["releaseActions"])

    def test_team_trial_before_interview_does_not_authorize_release(self):
        x = self.x
        early = self._pending_interview()
        with self.assertRaisesRegex(ValueError, "允许"):
            x.edit("trial", scope="R1")
        x.edit("trial", consent=True, scope="R1")
        draft = x.load()
        self.assertEqual(draft["growth"], early["growth"])
        self.assertNotIn("proof", draft)
        self.assertEqual(len(draft["attempts"]), 1)
        info = self.get(op="detail")
        self.assertTrue(info["gates"]["trial"])
        self.assertFalse(info["gates"]["canConfirmTrial"] or info["releaseActions"])
        for op in ("proof", "submit", "attest", "confirm"):
            with self.subTest(op), self.assertRaises(ValueError):
                x.edit(op, checked=True, why="尚未复核，不能签认")
        self.assertEqual(x.load(), draft)

    def test_independent_evaluation_without_trial_or_interview_is_readable_but_cannot_be_signed(self):
        early = self._pending_interview()
        self.assertEqual(self.get(op="criteria", use="rubric")["pages"], [])
        self.assertTrue(self.get(op="criteria", use="probes")["objects"])
        report = fixture.independent_review(self.x)
        status = self.get(op="detail")
        self.assertEqual(status["gates"]["validation"], report["id"])
        self.assertTrue(status["gates"]["canReviewReport"])
        self.assertFalse(status["gates"]["canAttestReport"] or status["releaseActions"])
        with self.assertRaises(ValueError):
            self.x.audit("attest", checked=True, why="还有未处理的访谈")
        self.assertEqual(early["growth"]["waiting"], self.x.load()["growth"]["waiting"])
        self.assertEqual(self.x.load()["attempts"], [])
        self.assertNotIn("独立输入.csv", str(self.get()["cases"]))
        sealed = [d for d in self.x.load()["docs"].values() if d["use"] == "blind"]
        with (
            patch.object(dsh, "run", side_effect=AssertionError("独立资料不得进入试做")),
            self.assertRaises(ValueError),
        ):
            self.do(inputs=[{
                "name": "私下改名.csv",
                "data": base64.b64encode(self.store.blob(self.ident, sealed[0]["sha"])).decode(),
            }])

    def test_private_text_and_failed_collection_do_not_require_artifact_or_change_draft(
        self,
    ):
        self.assertTrue(self.get()["canStart"])
        original = self.x.load()
        t = self.do(text="所有交付都要说明缺证")
        self.assertFalse("project" in t)
        self.assertEqual(t["messages"][1]["role"], "assistant")
        self.assertEqual(len(t["suggestions"]), 1)
        with patch.object(dsh, "run", side_effect=ValueError("模型不可用")):
            failed = self.do(**self.key(t), text="再核对一遍")
        self.assertTrue(failed["problem"])
        self.assertEqual(failed["messages"][-1]["text"], "再核对一遍")
        self.assertEqual(failed["suggestions"], [])
        self.assertEqual(self.x.load(), original)
        self.assertFalse(self.get(self.user, op="list")["agents"])
        with self.assertRaises(ValueError):
            self.do(authorized=False)
        with self.assertRaises(Forbidden):
            service.write(
                self.store,
                {
                    "op": "conversation",
                    "id": self.ident,
                    "rev": original["rev"],
                    "name": "权限",
                    "action": "send",
                    "authorized": True,
                    "text": "测试",
                },
                self.dev,
                False,
                lambda: self.x.assessor,
            )
        self.assertEqual(len(self.get()["threads"]), 1)

    def test_release_workspace_only_shows_own_pinned_context(self):
        params = {"op": "conversationContext", "version": "1.0.0"}
        with self.assertRaises(ValueError):
            self.get(op="conversationContext")
        self.x.approve_definition()
        self.x.seal_fixture("1.0.0")
        initial = self.get(self.user, **params)
        self.assertEqual(initial["kind"], "definition")
        self.assertFalse(initial["docs"] or initial["facts"])
        self.assertNotIn("items", initial)
        self.assertNotIn("growth", initial)
        t = self.do(self.user, version="1.0.0", inputs=SAMPLE)
        key = {**params, **self.key(t)}
        with self.assertRaises(Forbidden):
            self.get(self.dev, **key)
        with self.assertRaises(ValueError):
            self.get(self.user, **{**key, "serial": t["serial"] - 1})
        current = self.get(self.user, **key)
        self.assertEqual(current["kind"], "trial")
        self.assertEqual(current["docs"], {})
        self.assertEqual(current["sourceTags"], {"in1@1": "一线输入"})
        self.assertEqual(current["sourceTags"], t["project"]["sourceTags"])
        for kind in ("modules", "objects", "links", "functions", "actions"):
            self.assertEqual(current["graph"][kind], initial["graph"][kind])
        self.assertEqual(current["agent"]["decisions"], initial["agent"]["decisions"])
        self.assertTrue(current["facts"] and current["pages"])
        self.assertFalse(self.get(self.user, **params)["facts"])

    def test_release_feedback_explicit_sharing_no_private_content_or_silent_upgrade(
        self,
    ):
        x = self.x
        x.approve_definition()
        x.seal_fixture("1.0.0")
        before = x.load()
        user = self.user
        args = {"version": "1.0.0"}
        thread = self.do(
            user, **args, inputs=SAMPLE, text="私有编号不应共享，以后缺日期保持待核"
        )
        self.assertFalse(self.get(user, **args)["canMerge"])
        self.assertFalse(self.get(op="detail")["suggestionInbox"])
        with self.assertRaises(Forbidden):
            self.do(
                user, **args, **self.key(thread), action="merge", **self.approve(thread)
            )
        with self.assertRaises(ValueError):
            self.do(
                user, **args, **self.key(thread), action="share", **self.approve(thread)
            )
        shared = self.do(
            user,
            **args,
            **self.key(thread),
            action="share",
            share=True,
            **self.approve(thread),
        )
        inbox = self.get(op="detail")["suggestionInbox"]
        self.assertEqual(inbox[0]["body"], UPDATED)
        self.assertNotIn("私有编号", str(inbox))
        self.assertNotIn("合成项目原话", str(inbox))
        self.assertNotIn("evidence", inbox[0])
        self.assertEqual(x.load(), before)
        p = self.do(user, **args, **self.key(shared), action="save", confirmed=True)[
            "saved"
        ]
        self.assertEqual(
            self.store.get(p)["selection"]["agentDigest"],
            thread["project"]["run"]["agent"]["digest"],
        )
        locked = self.store.get(p)
        change = {
            "op": "decideSuggestion",
            "rev": before["rev"],
            "id": self.ident,
            "key": inbox[0]["id"],
            "confirmed": True,
            "body": UPDATED,
            "outcome": "merge",
        }
        with self.assertRaises(Forbidden):
            x.post(change, user)
        x.post(change)
        self.assertIn(
            UPDATED,
            agent_host._package_for(self.store, runs.snapshot(x.load()))["graph"][
                "guidance"
            ],
        )
        self.assertEqual(self.store.get(p), locked)
        self.assertNotIn(
            UPDATED, agent_host._pinned(self.store, locked)["graph"]["guidance"]
        )
        self.assertEqual(
            self.get(user, **args, thread=shared["id"])["thread"]["shared"][0][
                "status"
            ],
            "merge",
        )
        with self.assertRaises(ValueError):
            x.post({**change, "rev": x.load()["rev"]})

    def test_existing_projects_chat_can_offer_shared_rule_without_invalidating_slide_proposal(
        self,
    ):
        x = self.x
        x.approve_definition()
        x.seal_fixture("1.0.0")
        pid = x.use()
        actor = self.store.session_actor(x.user_session)
        result = projects.modify(
            self.store,
            pid,
            {
                "rev": 1,
                "kind": "chat",
                "text": "改标题，以后缺少日期要标待核",
                "model": True,
            },
            actor,
        )
        c = result["conversation"]
        self.assertEqual(len(c["suggestions"]), 1)
        body = {
            **self.approve(c),
            "action": "share",
            "share": True,
            "rev": 2,
            "serial": c["serial"],
        }
        commands.project(
            self.store,
            actor,
            pid,
            "conversation",
            body,
            write=True,
            reauthorize=lambda: actor,
        )
        accepted = projects.modify(
            self.store,
            pid,
            {"rev": 2, "kind": "accept", "turn": result["messages"][-1]["id"]},
            actor,
        )
        self.assertEqual(accepted["conversation"]["shared"][0]["status"], "pending")
        self.assertTrue(accepted["messages"][-1]["accepted"])

    def test_named_preview_is_a_fixed_revocable_user_conversation_only(self):
        x = self.x
        s = x.load()
        b = {
            "op": "previewAccess",
            "id": self.ident,
            "action": "invite",
            "member": self.user.name,
            "rev": s["rev"],
            "confirmed": True,
        }
        with self.assertRaises(Forbidden):
            x.post(b, self.user)
        with self.assertRaises(ValueError):
            x.post({**b, "member": "其他团队账号"})
        self.assertFalse(self.get(self.user, op="list")["previews"])
        key = x.post(b)["key"]
        self.assertEqual(self.get(self.user, op="list")["previews"][0]["version"], key)
        info = self.get(self.user, version=key)
        self.assertFalse(info["canMerge"])
        self.assertFalse(info["cases"])
        self.assertFalse(info["previewAccess"])
        self.assertTrue(info["canShare"])
        self.assertNotIn("pastIn", str(info))
        self.assertNotIn("interview", str(info))
        args = {"version": key, "rev": s["rev"]}
        with self.assertRaises(Forbidden):
            self.get(self.user._replace(name="同团队其他用户"), version=key)
        with self.assertRaises(Forbidden):
            self.get(self.user._replace(projects=("*",)), version=key)
        with self.assertRaises(ValueError):
            self.do(self.user, **args, case="S1")
        t = self.do(self.user, **args, inputs=SAMPLE)
        self.assertFalse(t["canSave"])
        self.assertEqual(t["project"]["run"]["agent"]["status"], "trial")
        self.assertNotIn("trialOffer", t)
        with self.assertRaises(Forbidden):
            self.do(self.user, action="recordTrial", confirmed=True, **args, **self.key(t))
        with self.assertRaises(ValueError):
            self.do(self.user, action="save", confirmed=True, **args, **self.key(t))
        with self.assertRaises(Forbidden):
            self.do(self.user, action="merge", **args, **self.key(t), **self.approve(t))
        revised = self.do(self.user, **args, **self.key(t), text="改标题")
        self.assertTrue(revised["messages"][-1]["canAccept"])
        shared = self.do(
            self.user,
            action="share",
            share=True,
            **args,
            **self.key(revised),
            **self.approve(revised),
        )
        self.assertEqual(shared["shared"][0]["status"], "pending")
        self.assertEqual(x.load(), s)
        self.assertFalse(self.store.projects())
        x.post({**b, "action": "revoke", "key": key})
        self.assertFalse(self.get(self.user, op="list")["previews"])
        with self.assertRaises(Forbidden):
            self.get(self.user, **args, thread=t["id"])
        with self.assertRaises(Forbidden):
            self.do(self.user, **args, **self.key(shared), text="继续")
        with self.assertRaises(Forbidden):
            service.download(
                self.store,
                {
                    "what": "conversation",
                    "id": self.ident,
                    "format": "pptx",
                    **args,
                    **self.key(shared),
                },
                self.user,
                False,
            )

    def test_initial_context_is_frozen_for_repeat_and_copy_adoption_can_come_last(self):
        t = self.do(text="首稿只看缺失日期的租约")
        t = self.do(**self.key(t), text="请出稿", inputs=SAMPLE, name="复查范围")
        self.assertEqual(t["name"], "复查范围")
        self.assertIn("首稿只看缺失日期的租约", self.x.runner.prompts[-1])
        t = self.do(**self.key(t), text="仅本稿改标题，其他改进也请列出")
        turn = t["messages"][-1]["id"]
        t = self.do(**self.key(t), action="merge", **self.approve(t))
        self.assertTrue(t["messages"][-1]["canAccept"])
        after = self.x.load()
        t = self.do(**self.key(t), action="accept", confirmed=True, turn=turn)
        self.assertTrue(t["messages"][-1]["accepted"])
        self.assertEqual(after, self.x.load())
        self.do(**self.key(t), action="repeat")
        self.assertIn("首稿只看缺失日期的租约", self.x.runner.prompts[-1])
        self.assertNotIn("仅本稿改标题", self.x.runner.prompts[-1])

    def test_custom_heading_preview_and_outline_show_real_bound_value(self):
        t = self.do(inputs=SAMPLE)
        with self.store.connection() as db:
            row = db.execute(
                "SELECT asset FROM build_conversations WHERE id=?", (t["id"],)
            ).fetchone()
        p = json.loads(self.store.blob(t["id"], row["asset"]))["project"]
        from kowiki.agent import canvas

        name = "归还复核 · {{delta}} 件"
        custom = {
            "id": "custom",
            "kind": "text",
            "label": "标题",
            "text": name,
            "box": [20, 30, 900, 70],
            "refs": ["delta"],
        }
        p["pages"] = canvas.draw(
            {"pages": [{"title": name, "items": [custom], "header": False}]},
            p["records"],
            {},
        )
        slide = p["pages"][0]
        legacy = deepcopy(p)
        del legacy["pages"][0]["titleSource"]
        self.assertEqual(canvas.resolve(legacy)["pages"][0]["title"], name)
        self.assertEqual(canvas.resolve(p)["pages"][0]["title"], "归还复核 · 3 件")
        changed = canvas.revise(
            p["pages"], [{"token": "p1/custom", "text": "核对登记"}], p["records"]
        )
        self.assertEqual(changed[0]["title"], "核对登记")
        self.assertEqual(slide["title"], "归还复核 · {{delta}} 件")

    def test_share_selected_only_and_conflict_when_original_target_changes(self):
        x = self.x
        s = x.load()
        key = x.post(
            {
                "op": "previewAccess",
                "id": self.ident,
                "action": "invite",
                "member": self.user.name,
                "rev": s["rev"],
                "confirmed": True,
            }
        )["key"]
        args = {"version": key, "rev": s["rev"]}

        def two(prompt, *, timeout):
            ctx = json.loads(prompt.splitlines()[-1])
            num = next(k for k, v in ctx["targets"].items() if v["kind"] == "action")
            action = {
                "target": num,
                "body": TEXT,
                "why": "归还复核",
                "test": "待核日期",
                "evidence": [1],
            }
            addition = {
                **action,
                "target": "new",
                "title": "个人未提交建议",
                "body": "资料缺少日期时请先交给登记员。",
            }
            return receipt(
                prompt, {"reply": "两项待选。", "changes": [action, addition]}
            )

        with patch.object(dsh, "run", two):
            t = self.do(self.user, **args, text="需修改两项说明")
        self.assertEqual(len(t["suggestions"]), 2)
        key = t["suggestions"][0]["target"]
        t = self.do(
            self.user,
            action="share",
            share=True,
            **args,
            **self.key(t),
            **self.approve(t),
        )
        self.assertEqual(len(t["suggestions"]), 1)
        self.assertEqual(t["suggestions"][0]["title"], "个人未提交建议")
        inbox = self.get(op="detail")["suggestionInbox"]
        self.assertEqual(len(inbox), 1)
        self.assertNotIn("个人未提交", str(inbox))
        self.assertTrue(inbox[0]["canMerge"])
        with self.store.connection(write=True) as db:
            s["items"][key]["title"] = "另一项安排"
            repository.save(db, s, self.dev, "修改动作")
        self.assertFalse(self.get(op="detail")["suggestionInbox"][0]["canMerge"])
        with self.assertRaisesRegex(ValueError, "原定义已变更"):
            x.post(
                {
                    "op": "decideSuggestion",
                    "id": self.ident,
                    "key": inbox[0]["id"],
                    "rev": s["rev"],
                    "body": UPDATED,
                    "confirmed": True,
                    "outcome": "merge",
                }
            )

    def test_release_runtime_needs_no_developer_permission_to_converse(self):
        self.x.approve_definition()
        self.x.seal_fixture("1.0.0")
        with patch.dict(os.environ, {"KOWIKI_BUILDER_MODEL_TEAMS": ""}):
            t = self.do(self.user, version="1.0.0", inputs=SAMPLE)
            self.assertTrue(t["canSave"])
            self.assertEqual(
                self.do(self.user, version="1.0.0", **self.key(t), text="改标题")[
                    "messages"
                ][-1]["proposal"]["count"],
                1,
            )

    def test_preserve_flags_changed_target(self):
        s = self.x.load()
        original = next(row for row in s["items"].values() if row["kind"] == "question")
        changed = {**original, "body": TEXT}
        s["changes"]["test"] = {
            "id": "test",
            "item": original["id"],
            "conversation": {"id": "a"},
            "before": original,
            "after": changed,
            "status": "merge",
        }
        incoming = deepcopy(s["items"])
        incoming[original["id"]]["body"] = "不同的新规则"
        s["items"][original["id"]] = changed
        harness_changes.preserve(s, {"items": incoming}, self.dev)
        pending = next(
            row for row in s["changes"].values() if row["status"] == "pending"
        )
        self.assertEqual(pending["before"]["body"], "不同的新规则")
        self.assertEqual(pending["after"]["body"], TEXT)
        self.assertNotEqual(incoming[original["id"]]["body"], TEXT)

    def test_untrusted_model_cannot_target_other_fields_or_cite_its_own_claims(self):
        rows = [
            {"role": "user", "id": "u", "text": "请说明修改"},
            {"role": "assistant", "id": "a", "text": "不能作证"},
        ]
        for invalid in (
            {"evidence": [2]},
            {"target": "admin"},
            {"code": "arbitrary"},
            {"body": "a = b+1"},
        ):

            def generate(prompt, *, timeout, invalid=invalid):
                return receipt(
                    prompt,
                    {
                        "reply": "不可采纳",
                        "changes": [
                            {
                                "target": "new",
                                "title": "建议",
                                "why": "检查",
                                "body": TEXT,
                                "test": "检查",
                                "evidence": [1],
                                **invalid,
                            }
                        ],
                    },
                )

            with self.assertRaises(ValueError):
                refinement.propose("目标", {}, rows, invoke=generate)
