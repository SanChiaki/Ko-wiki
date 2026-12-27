"""Host tests exercise the very same reading and question ledgers as the CLI tests."""
from __future__ import annotations

import base64
import json
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from kowiki.agent.authoring import collection, interview, ontology_scope, reading, selection, study_inbox, study_inquiry
from kowiki.agent.authoring.session import Session, load, save
from kowiki.builder import bridge, handoff, service
from kowiki.tests import test_growth as growth
from kowiki.tests import test_ontology_study as ontology
from kowiki.tests import test_study_checkpoints as checkpoints
from kowiki.tests import test_study_pilots as pilots
from kowiki.tests import test_unified_study as unified
from kowiki.tests.test_complete_study import Reader, answer
from kowiki.workspace import applications
from kowiki.workspace.store import Actor, Forbidden, Store

TEAM = "team-pilot"


class PilotHost(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.enterContext(patch.dict(os.environ, KOWIKI_BUILDER_MODEL_TEAMS=TEAM,
                                     KOWIKI_STUDY_WORKERS="1", KOWIKI_STUDY_CHECKPOINT_FILES="3",
                                     KOWIKI_STUDY_CHECKPOINT_SECONDS="600"))
        self.store = Store(self.fx.tmp / "workspace")
        self.actor = Actor("开发甲", "developer", (TEAM,))
        self.model = checkpoints.Revisions()
        self.release, self.entered = threading.Event(), threading.Event()
        self.addCleanup(self.release.set)
        self.after = None

    def write(self, op, *, actor=None, auth=None, **body):
        actor = actor or self.actor
        return service.write(self.store, {"id": self.key, "op": op, **body}, actor, False, auth or (lambda: actor))

    def read(self, op="detail"):
        return service.get(self.store, {"id": self.key, "op": op}, self.actor, False)

    def linked(self, *, team=TEAM, both=False):
        self.fx.pair()
        self.fx.put("C.txt", checkpoints.OLD)
        self.fx.put("D.txt", "移交时须有签字原件。")
        self.fx.put("E.txt", "检查归档日期。")
        options = ["--pilot", "reading", "--early-input", "doc1@1", "--early-reference", "doc3@1"] if both else []
        result = self.fx.register("--agent-name", "过程复核", "--pilot", "questions", "--pilot-team", team, *options)
        self.key = result["agent"]["id"]
        self.s = Session(self.fx.study)
        self.link = handoff.Study(self.s.path, TEAM)
        self.link.open(self.store, self.actor, False, lambda: self.actor)

        def respond(prompt, **kw):
            if both and study_inquiry.PROMPT in prompt:
                self.assertNotIn("历史承诺", prompt)
                return answer(prompt, {"findings": [{"text": checkpoints.OLD, "support": ["E2"]}],
                                       "pending": ["尚缺复点时间。"]})
            if both and (entry := pilots.observations(prompt)):
                ref, rows, value = entry
                value.update(project="", role={"doc1@1": "input", "doc2@1": "history"}.get(ref, "reference"))
                if ref == "doc1@1":
                    pilots.question(value)
                    value["ask"]["focus"] = "本批复点时间应如何安排？"
                    value["investigate"] = "还有哪些复核期限？"
                value["topics"] = [{"title": "归还核对", "type": "method", "body": "保留原文。",
                                   "support": ["P3"]}]
                return answer(prompt, value)
            if selection.READ in prompt and "移交时须有签字原件" in prompt:
                self.entered.set()
                self.assertTrue(self.release.wait(40))
            if selection.READ in prompt and "检查归档日期" in prompt and self.after:
                self.after()
            return pilots.focused(prompt, self.model, **kw)

        self.fx.mock.side_effect = respond

    def create_direct(self, content=growth.TABLE, *, investigate=False):
        self.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        self.key = ""
        base = self.write("create", mode="grow", runtime="adaptive-delivery/1", name="归还复核", team=TEAM)
        self.key = base["id"]
        self.write("contract", rev=base["rev"], deliver="核对租借登记")
        for name, use, raw in (("表.csv", "pastIn", content), ("交付.txt", "pastOut", growth.HISTORY),
                               ("通用说明.txt", "guide", "操作时先检查版本。")):
            self.write("upload", rev=self.read()["rev"], name=name, use=use, case="S1", scope="本批",
                       edition="v1", authorized=True, data=base64.b64encode(raw.encode()).decode())
        self.reader = Reader()
        self.called = 0

        def respond(prompt, **kw):
            if study_inquiry.PROMPT in prompt:
                if '"R1":' not in prompt:
                    return answer(prompt, {"queries": [{"id": "difference", "purpose": "核对借还数量不符的租约",
                                   "sql": "SELECT [A], [B], [C] FROM T1 WHERE [B] != [C]"}]})
                return answer(prompt, {"findings": [{"text": "租约 R1 借出 8 件，已还 5 件，数量差为 3 件。",
                                                      "support": ["R1"]}], "pending": ["是否通知须另行核对。"],
                                       "asks": [{"focus": "谁负责复点？", "impact": "复点安排", "basis": "R1"}]})
            entry = pilots.observations(prompt)
            if entry:
                ref, rows, value = entry
                if ref == "in1@1" and not self.called:
                    pilots.question(value)
                    if investigate:
                        value["points"][0].update(id="A2", quote="R1", kind="exception",
                                                  finding="租约 R1 的借出件数和已还件数不符，需进一步核实。")
                        value["investigate"] = "检查是否还有其他借还不一致的租约。"
                        value["ask"]["focus"] = "在责任人裁定之前，能否对租约 R1 发出通知？"
                if ref == "ref1@1":
                    value["role"] = "reference"
                self.called += 1
                return answer(prompt, value)
            if reading.READ in prompt:
                self.entered.set()
                self.assertTrue(self.release.wait(40))
            return self.reader(prompt, **kw)

        self.fx.mock.side_effect = respond

    def test_live_questions_require_a_bound_developer_and_survive_handoff(self):
        self.linked()
        independent = []
        self.after = lambda: independent.append(study_inbox.snapshot(self.s)["items"][0]["delivered"])
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, self.s, allow_images=False)
            try:
                self.assertTrue(self.entered.wait(10))
                first = self.write("syncStudy")
                item, = first["learning"]["inbox"]["items"]
                self.assertFalse(item["delivered"])
                self.assertNotIn(str(self.s.path), str(first))
                key = item["id"]
                self.write("receiveStudy", question=key)
                self.assertTrue(self.read()["learning"]["inbox"]["items"][0]["delivered"])
                q = dict(question=key, answer="现场同意复点。", request="n-2")
                for who in (Actor("成员", "user", (TEAM,)), Actor("成员", "developer", ("team-else",))):
                    with self.assertRaises(Forbidden):
                        self.write("replyStudy", actor=who, **q, share=True)
                with self.assertRaises(ValueError):
                    self.write("replyStudy", **q)
                # Permission revoked after a request started must roll back the event.
                choices = iter([self.actor, self.actor, Actor("开发甲", "user", (TEAM,))])
                with self.assertRaises(Forbidden):
                    self.write("replyStudy", auth=lambda: next(choices), **q, share=True)
                self.assertFalse(study_inbox.snapshot(self.s)["items"][0]["replies"])
                self.assertFalse(self.write("replyStudy", **q, share=True)["applied"])
                study_inbox.receive(self.s, key, "专家乙", reply="个人情况，私下备忘", request="p")
                self.assertNotIn("个人情况", str(self.read()))
                self.assertEqual(self.read()["rev"], first["rev"])
            finally:
                self.release.set()
            self.assertEqual(future.result()["status"], "waiting")
        self.assertEqual(independent, [True])
        self.assertIsNone(self.write("syncStudy")["learning"])
        draft = self.read()
        item, = draft["studyReplies"]
        self.assertEqual(item["replies"][0]["text"], "现场同意复点。")
        self.assertNotIn("个人情况", str(draft))
        self.assertTrue(draft["growth"]["waiting"])
        self.assertNotIn("现场同意复点", str(draft["growth"]))
        self.assertNotIn("现场同意复点", str(self.fx.mock.call_args_list))
        self.assertNotIn("现场同意复点", str(self.model.blind))
        with self.assertRaises(ValueError):
            self.write("replyStudy", **q, share=True)

    def test_combined_handoff_and_late_local_note_stay_outside_the_editable_draft(self):
        self.linked(both=True)
        self.assertEqual(collection.advance(self.s, allow_images=False)["status"], "waiting")
        self.assertIsNone(self.write("syncStudy")["learning"])
        initial = self.read()
        item, = initial["studyPending"]
        self.assertEqual(item["focus"], "本批复点时间应如何安排？")
        self.assertEqual(initial["studyReview"]["evidence"]["E2"]["quote"], checkpoints.OLD)
        self.assertFalse(initial["studyReplies"])
        self.assertFalse(initial.get("studyLater"))
        self.assertNotIn(item["focus"], str(self.model.blind))
        study_inbox.receive(self.s, item["id"], "甲", reply="本机私有", request="late")
        self.assertNotIn("本机私有", str(self.read()))
        study_inbox.receive(self.s, item["id"], "乙", reply="另议复点时间", request="shared", shared=True)
        updated = self.read()
        self.assertEqual(updated["studyLater"][0]["replies"][0]["text"], "另议复点时间")
        self.assertEqual(updated["rev"], initial["rev"])
        self.assertFalse(updated["studyReplies"])
        self.assertNotIn("另议复点时间", str(updated["growth"]))
        self.assertNotIn("本机私有", str(updated))
        self.assertEqual(initial["growth"], updated["growth"])
        self.assertNotIn("studyLater", service.get(self.store, {"op": "detail", "section": "validation",
                                                               "id": self.key}, self.actor, False))
        self.s.path.rename(self.s.path.with_name("offline"))
        self.assertTrue(self.read()["studyOffline"])
        self.assertEqual(self.read()["studyReview"], initial["studyReview"])

    def test_early_handoff_preserves_retry_guidance_without_copying_pilot_permissions(self):
        self.linked(team="team-other")
        self.release.set()
        for _ in range(18):
            step = collection.advance(Session(self.s.path), once=True, allow_images=False)
            if step.get("next") == "interview":
                break
        self.assertEqual(step["next"], "interview")
        self.assertIsNone(self.write("syncStudy")["learning"])
        draft = self.read()
        self.assertNotIn("studyReplies", draft)
        self.assertNotIn("studyPanel", draft)
        copied = Session(bridge.folder_for(self.store, draft))
        self.assertNotIn("pilot", copied.manifest)
        self.assertNotIn("team-other", str(copied.manifest))
        original = self.fx.mock.side_effect
        repairs = []

        def reject(prompt, **kw):
            result = original(prompt, **kw)
            if "你负责向专家请教" not in prompt.split("\n材料\n", 1)[0]:
                return result
            if "上次输出有误" in prompt:
                repairs.append(prompt)
                return result
            planned = json.loads(result[0])
            planned["sessions"].append(dict(planned["sessions"][0], focus="重复判断"))
            return answer(prompt, planned)

        self.fx.mock.side_effect = reject
        self.write("grow", rev=draft["rev"], authorized=True)
        retry, = repairs
        self.assertIn("第 2 项重复使用判断 'chase'", retry)
        self.assertTrue(self.read()["growth"]["waiting"])
        self.assertNotIn("studyReplies", self.read())

    def test_link_does_not_itself_grant_sharing(self):
        self.linked(team="team-other")
        self.assertNotIn("inbox", self.read()["learning"])
        with self.assertRaises(ValueError):
            self.write("receiveStudy", question="missing")

    def inventory(self, *, declared=False, paired=False):
        if paired:
            self.fx.pair()
        self.fx.put("C.txt", checkpoints.OLD)
        sheet = self.fx.put("D.xlsx", ontology.workbook(True))
        self.model = ontology.Model()
        options = ["--elements", sheet] if declared else []
        start = self.fx.register("--agent-name", "期限核实", "--pilot-team", TEAM, "--pilot", "reading",
                                 "--pilot", "questions", "--early-reference", "doc3@1" if paired else "doc1@1",
                                 "--early-reference", "doc4@1" if paired else "doc2@1", *options)
        self.key = start["agent"]["id"]
        self.s = Session(self.fx.study)
        handoff.Study(self.s.path, TEAM).open(self.store, self.actor, False, lambda: self.actor)

        def inspect(prompt, **kw):
            if not (part := pilots.observations(prompt)):
                return pilots.focused(prompt, self.model, **kw)
            self.assertIn(selection.INVENTORY, prompt)
            ref, rows, value = part
            first = rows[0]["text"]
            if first == "阅读范围":
                value.update(role="reference", inventory=not declared)
                return answer(prompt, value)
            if first == checkpoints.OLD:
                value["role"] = "reference"
                value["points"][0].update(kind="rule", quote=first)
                pilots.question(value)
            else:
                value["role"] = "input" if ref == "doc1@1" else "history"
            value["topics"] = [{"title": "归还核对", "type": "method", "body": "核实归还日期。",
                                "support": ["P3"]}]
            return answer(prompt, value)

        self.fx.mock.side_effect = inspect
        return collection.advance(self.s, allow_images=False)

    def test_questions_and_inferred_ontology_are_both_visible_and_reusable(self):
        result = self.inventory()
        self.assertEqual(result["status"], "needs_examples")
        view = self.write("syncStudy")["learning"]
        self.assertEqual(view["ontology"]["digest"], result["ontology"]["digest"])
        self.assertIn(checkpoints.OLD, view["ontology"]["items"][0]["rules"])
        question, = view["inbox"]["items"]
        self.assertEqual(question["focus"], pilots.QUESTION)
        self.write("replyStudy", question=question["id"], request="one", answer="另行复核。", share=True)
        later = self.read()["learning"]
        self.assertEqual(later["ontology"], view["ontology"])
        self.assertNotIn("另行复核", str(later["ontology"]))
        self.assertEqual(later["inbox"]["toReview"], 1)
        self.fx.mock.reset_mock()
        resumed = collection.advance(self.s, allow_images=False)
        self.assertEqual(resumed["ontology"], result["ontology"])
        self.fx.mock.assert_not_called()

    def test_explicit_inventory_is_not_a_query_input_or_blind_answer(self):
        result = self.inventory(declared=True, paired=True)
        self.assertEqual(result["status"], "waiting")
        child = collection.ability(self.s)
        self.assertEqual(child.manifest["elementRefs"], ["doc4@1"])
        self.assertTrue(child.manifest["checkpointOntology"]["items"])
        self.assertTrue(self.model.blind)
        self.assertNotIn("复核期限", str(self.model.blind))
        self.assertNotIn(pilots.QUESTION, str(self.model.blind))
        self.assertNotIn("doc4@1", str(child.citable))
        self.assertTrue(study_inbox.snapshot(self.s)["open"])

    def test_incompatible_inventory_enrollment_is_refused_before_model_calls(self):
        sheet = self.fx.put("A.xlsx", ontology.workbook())
        with self.assertRaisesRegex(ValueError, "要素范围"):
            self.fx.call("init", "--elements", sheet, "--pilot", "reading", "--early-input", "doc1@1")
        with self.assertRaisesRegex(ValueError, "Agent"):
            self.fx.call("init", "--elements", sheet, "--mode", "knowledge", "--pilot", "questions",
                         "--pilot-team", TEAM)
        self.fx.mock.assert_not_called()

    def test_inferred_inventory_cannot_repurpose_an_approved_input(self):
        self.fx.put("A.xlsx", ontology.workbook())
        self.fx.register("--pilot", "reading", "--pilot", "questions", "--early-input", "doc1@1")

        def reconsider(prompt, **kw):
            if entry := pilots.observations(prompt):
                return answer(prompt, {**entry[2], "role": "reference", "inventory": True})
            self.assertNotIn(ontology_scope.SCOPE, prompt)
            return self.model(prompt, **kw)

        self.fx.mock.side_effect = reconsider
        report = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(report["route"]["roles"]["doc1@1"], "unclear")
        self.assertNotIn("ontology", report)
        self.assertFalse(self.fx.call("inbox")["items"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.fx.call("learn", "--allow-dsh")["route"], report["route"])
        self.fx.mock.assert_not_called()

    def named_lists(self, *, single=False, agree=False, team=TEAM):
        base = "阅读范围\n归还\n复核期限\n凭证\n出借\n凭证"
        files = [] if single else [self.fx.put("A.txt", base)]
        files.append(self.fx.put("B.txt", base + "\n借用条款"))
        self.fx.put("C.txt", checkpoints.OLD)
        options = ["--pilot", "reading", "--pilot-team", team]
        for number, path in enumerate(files, 1):
            options.extend(["--elements", path, "--early-reference", f"doc{number}@1"])
        self.key = self.fx.register("--agent-name", "核对要素", *options)["agent"]["id"]
        self.s = Session(self.fx.study)
        handoff.Study(self.s.path, TEAM).open(self.store, self.actor, False, lambda: self.actor)
        self.model = ontology.Model()

        def inspect(prompt, **kw):
            if not (part := pilots.observations(prompt)):
                return self.model(prompt, **kw)
            ref, rows, value = part
            value["role"] = "unclear" if not agree and ref == f"doc{len(files)}@1" else "reference"
            if rows[0]["text"] == checkpoints.OLD:
                value["points"][0].update(kind="rule", quote=checkpoints.OLD)
                value["topics"] = [{"title": "归还核对", "type": "method", "body": "核实归还日期。",
                                    "support": ["P3"]}]
            return answer(prompt, value)

        self.fx.mock.side_effect = inspect
        return files

    def test_unconfirmed_list_does_not_define_partial_scope_or_prevent_independent_knowledge(self):
        files = self.named_lists()
        result = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(result["status"], "complete_with_gaps")
        self.assertEqual(result["route"]["unconfirmedElements"], ["doc2@1"])
        self.assertNotIn("ontology", result)
        self.assertFalse(self.model.inventories)
        self.assertEqual(result["wiki"]["topics"], 1)
        overview = (self.s.path / result["wiki"]["overview"]).read_text(encoding="utf-8")
        self.assertIn("未建立本体范围", overview)
        detail = self.write("syncStudy")["learning"]
        self.assertEqual(detail["state"], "needs_review")
        self.assertEqual(detail["reviewReason"], result["route"]["reason"])
        self.assertNotIn("ontology", detail)
        self.fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "用途待核"):
            self.fx.call("learn", "--allow-dsh", "--elements", files[0])
        resumed = self.fx.call("learn", "--allow-dsh", "--summary")
        self.assertEqual(resumed["nextAction"], detail["reviewReason"])
        self.assertNotIn("ontology", resumed)
        self.fx.mock.assert_not_called()

    def test_single_list_conflict_is_not_an_empty_file_and_details_require_sharing(self):
        self.named_lists(single=True, team="team-other")
        self.fx.call("learn", "--allow-dsh", "--once")
        result = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(result["route"]["unconfirmedElements"], ["doc1@1"])
        self.assertTrue((self.s.path / result["wiki"]["overview"]).is_file())
        detail = self.write("syncStudy")["learning"]
        self.assertEqual(detail["state"], "needs_review")
        self.assertNotIn("reviewReason", detail)
        self.assertNotIn("doc1@1", str(detail))

    def test_both_agreed_lists_define_one_complete_scope(self):
        self.named_lists(agree=True)
        result = self.fx.call("learn", "--allow-dsh")
        self.assertEqual(result["ontology"]["elements"], 4)
        detail = self.write("syncStudy")["learning"]
        self.assertIn("借用条款", str(detail["ontology"]))
        self.assertNotIn("reviewReason", detail)

    def query_question(self, *, unavailable=False):
        self.linked(both=True)
        original = self.fx.mock.side_effect

        def investigate(prompt, **kw):
            if study_inquiry.PROMPT not in prompt:
                return original(prompt, **kw)
            if unavailable:
                return answer(prompt, {"open": "doc4@1"})
            if '"R1":' not in prompt:
                return answer(prompt, {"queries": [
                    {"id": "one", "purpose": "核实差额", "sql": "SELECT A,B,C FROM T1 WHERE B>C"},
                    {"id": "two", "purpose": "调查登记数量", "sql": "SELECT COUNT(*) FROM T1"},
                ]})
            return answer(prompt, {"findings": [], "pending": [], "asks": [
                {"focus": "这笔差额交给谁？", "impact": "复点安排", "basis": "R1"}]})

        self.fx.mock.side_effect = investigate
        self.assertEqual(collection.advance(self.s, allow_images=False)["status"], "waiting")
        if unavailable:
            self.assertIsNone(self.write("syncStudy")["learning"])
            draft = self.read()
            self.assertEqual(draft["studyReview"]["status"], "failed")
            unavailable = False
            self.assertEqual(collection.advance(self.s, allow_images=False)["status"], "waiting")
            return draft

    def test_query_only_proof_survives_handoff_without_other_query_results(self):
        self.query_question()
        box = self.read()["learning"]["inbox"]
        q, = (item for item in box["items"] if item["origin"] == "inquiry")
        self.assertFalse(box["inquiry"]["findings"])
        self.assertEqual(set(box["inquiry"]["evidence"]), {"R1"})
        self.assertEqual(box["inquiry"]["evidence"][q["support"]]["rows"], [["R1", "8", "5"]])
        self.assertEqual(box["inquiry"]["digest"], q["basis"])
        self.assertIsNone(self.write("syncStudy")["learning"])
        draft = self.read()
        self.assertIn(q, draft["studyPending"])
        self.assertEqual(draft["studyReview"], box["inquiry"])
        self.assertNotIn("调查登记数量", str(draft["studyReview"]))

    def test_retry_after_handoff_exposes_new_question_and_proof_read_only_until_edit(self):
        self.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        before = self.query_question(unavailable=True)
        draft = self.read()
        q, = draft["studyLater"]
        self.assertEqual(q["focus"], "这笔差额交给谁？")
        view = draft["studyLaterReview"]
        self.assertEqual(q["basis"], view["digest"])
        self.assertEqual(list(view["evidence"]), ["R1"])
        self.assertEqual(view["evidence"][q["support"]]["rows"], [["R1", "8", "5"]])
        self.assertEqual({k: v for k, v in draft.items() if not k.startswith("studyLater")}, before)
        with self.assertRaises(ValueError):
            self.write("replyStudy", question=q["id"], answer="直接接管", request="reply", share=True)
        stored, = (row for row in study_inbox.snapshot(self.s)["items"] if row["id"] == q["id"])
        self.assertFalse(stored["delivered"])
        study_inbox.receive(self.s, q["id"], "甲", reply="私下沟通", request="private")
        self.assertEqual(self.read()["studyLater"], [q])
        self.write("replyGrowth", rev=draft["rev"], key="chase", fields={interview.NOTE: "复点后通知。"})
        edited = self.read()
        self.assertNotIn("studyLater", edited)
        self.assertNotIn("studyLaterReview", edited)
        self.assertEqual(edited["studyReview"], before["studyReview"])

    def paired_handoff(self, *team):
        self.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        fx = self.fx
        fx.call("init", "--input", fx.put("input.csv", growth.TABLE),
                "--history", fx.put("history.txt", growth.HISTORY.splitlines()[0]),
                "--goal", "核对借还", "--agent-name", "复查", "--pilot", "reading", "--pilot", "questions",
                "--early-input", "in1@1", *team)
        source = Session(fx.study)
        self.key = source.manifest["agent"]["id"]
        reader = Reader()

        def respond(prompt, **kw):
            if entry := pilots.observations(prompt):
                return answer(prompt, entry[2])
            return pilots.focused(prompt, reader, **kw)

        fx.mock.side_effect = respond
        handoff.Study(source.path, TEAM).open(self.store, self.actor, False, lambda: self.actor)
        self.assertTrue(fx.call("learn", "--allow-dsh")["waiting"])
        self.assertIsNone(self.write("syncStudy")["learning"])
        draft = self.read()
        self.assertEqual("studyReplies" in draft, bool(team))
        self.assertNotIn("studyPanel", draft)
        self.write("replyGrowth", rev=draft["rev"], key="chase", fields={interview.NOTE: "记录实际复点结果。"})
        draft = self.read()
        self.assertFalse(draft["growth"]["waiting"])
        copy = bridge.folder_for(self.store, draft) / "intake.json"
        saved = load(copy)
        save(copy, {**saved, "pilot": {**saved["pilot"], "early": {}}})
        with self.assertRaisesRegex(ValueError, "交接范围"):
            self.write("grow", rev=draft["rev"], authorized=True)
        save(copy, saved)
        self.write("grow", rev=draft["rev"], authorized=True)
        self.assertEqual(self.read()["growth"]["version"], "revised")
        checks = self.read()["correctionChecks"]
        self.assertFalse(checks["passed"])
        self.assertEqual(checks["rounds"]["corrections"]["summary"]["pending"], 1)

    def test_paired_cli_handoff_continues_without_early_sharing(self):
        self.paired_handoff()

    def test_paired_cli_handoff_continues_with_early_sharing(self):
        self.paired_handoff("--pilot-team", TEAM)

    def test_direct_studio_keeps_its_own_binding_through_revision(self):
        self.create_direct()
        self.release.set()
        self.write("grow", rev=self.read()["rev"], studyPilot=True, authorized=True)
        draft = self.read()
        intake = bridge.folder_for(self.store, draft) / "intake.json"
        manifest = load(intake)
        save(intake, {**manifest, "pilotSource": "wrong"})
        self.assertNotIn("studyPanel", self.read())
        with self.assertRaisesRegex(ValueError, "试点范围"):
            self.write("grow", rev=draft["rev"], authorized=True)
        save(intake, manifest)
        for _ in range(6):
            self.write("grow", rev=self.read()["rev"], authorized=True)
        waiting = self.read()["growth"]["waiting"]
        self.assertTrue(waiting)
        self.write("replyGrowth", rev=self.read()["rev"], key="chase",
                   fields={dim: "正式确认复点。" for key, dim in waiting if key == "chase"})
        self.write("grow", rev=self.read()["rev"], authorized=True)
        revised = self.read()
        self.assertEqual(revised["growth"]["version"], "revised")
        self.assertEqual(revised["studyPanel"]["inbox"]["open"], 1)

    def test_direct_build_and_cli_share_the_same_evidence_boundary(self):
        self.create_direct(pilots.large_table())
        rev = self.read()["rev"]
        with self.assertRaises(ValueError):
            self.write("grow", rev=rev, studyPilot=True)
        self.fx.mock.assert_not_called()
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.write, "grow", rev=rev, authorized=True, studyPilot=True)
            try:
                self.assertTrue(self.entered.wait(10))
                data = self.read("studyProgress")["studyPanel"]
                self.assertEqual(data["findings"][0]["point"]["source"], "in1@1/data!A1")
                self.assertNotIn("历史承诺", str(data))
                q, = data["inbox"]["items"]
                self.assertEqual(q["focus"], pilots.QUESTION)
                self.write("receiveStudy", question=q["id"])
                self.write("replyStudy", question=q["id"], request="r1", share=True, answer="先记录，未批准")
                self.assertEqual(self.read()["rev"], rev)
            finally:
                self.release.set()
            future.result()
        current = self.read()
        self.assertFalse(current["studyPanel"]["findings"])
        self.assertEqual(current["studyPanel"]["inbox"]["toReview"], 1)
        self.assertNotIn("先记录，未批准", str(current["growth"]))
        self.assertNotIn("先记录，未批准", str(self.fx.mock.call_args_list))
        self.assertNotIn(pilots.QUESTION, str(self.reader.prompts))
        self.write("resetGrowth", rev=current["rev"], why="改变资料范围")
        self.assertNotIn("studyPanel", self.read())
        with self.assertRaises(ValueError):
            self.write("receiveStudy", question=q["id"])

    def test_direct_model_failure_keeps_the_shared_inbox_and_pinned_mode(self):
        self.create_direct()
        rev = self.read()["rev"]
        original = self.fx.mock.side_effect

        def fail(prompt, **kw):
            if reading.READ in prompt:
                raise ValueError("模拟模型不可用")
            return original(prompt, **kw)

        self.fx.mock.side_effect = fail
        with self.assertRaisesRegex(ValueError, "模拟模型不可用"):
            self.write("grow", rev=rev, authorized=True, studyPilot=True)
        item, = self.read()["studyPanel"]["inbox"]["items"]
        self.write("replyStudy", question=item["id"], share=True, answer="待核", unknown=True, request="r1")
        with self.assertRaisesRegex(ValueError, "不能切换"):
            self.write("grow", rev=rev, authorized=True)
        self.release.set()
        self.fx.mock.side_effect = original
        self.write("grow", rev=rev, authorized=True, studyPilot=True)
        self.assertEqual(self.read()["studyPanel"]["inbox"]["items"][0]["state"], "unsure")
        self.assertEqual(self.called, 2)
