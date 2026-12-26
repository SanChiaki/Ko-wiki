"""One identity from Harness registration through private trials and the editable handoff."""
import base64
import io
import os
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from zipfile import ZipFile

from kowiki.agent import dsh
from kowiki.agent.authoring import checkpoint_store, collection, selection
from kowiki.agent.authoring.session import Session, load, save
from kowiki.builder import handoff, repository, service
from kowiki.tests import test_study_checkpoints as checkpoints
from kowiki.tests import test_unified_study as unified
from kowiki.workspace.store import Actor, Forbidden, Store

TEAM = "team-harness"
FRESH = "租约,借出,归还\nA88,9,7\n".encode()


class LiveStudy(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.fx.mock.side_effect = self.model = checkpoints.Revisions()
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="3",
                                     KOWIKI_STUDY_CHECKPOINT_SECONDS="600", KOWIKI_STUDY_WORKERS="1",
                                     KOWIKI_BUILDER_MODEL_TEAMS=TEAM))
        self.study = self.root = self.fx.study
        self.store = Store(self.fx.tmp / "work")
        self.actor = Actor("开发甲", "developer", (TEAM,))
        self.fx.pair()
        self.fx.put("C.txt", checkpoints.OLD)
        self.fx.put("D.txt", checkpoints.NEW)
        self.agent = self.fx.register("--agent-name", "借还核对")["agent"]
        self.key = self.agent["id"]
        self.plan = handoff.Study(self.root, TEAM)

    def open(self, plan=None):
        return (plan or self.plan).open(self.store, self.actor, False, lambda: self.actor)

    def write(self, op="syncStudy", **b):
        return service.write(self.store, {"id": self.key, "op": op, **b}, self.actor, False, lambda: self.actor)

    def read(self, op="detail", **b):
        return service.get(self.store, {"id": self.key, "op": op, **b}, self.actor, False)

    def send(self, trial, raw=FRESH):
        return self.write("conversation", **trial, text="请按本次输入完成归还核对", action="send", authorized=True,
                          inputs=[{"name": "新项目.csv", "data": base64.b64encode(raw).decode()}], formats=["pptx"])

    def test_registration_is_idempotent_scoped_and_locked(self):
        self.assertEqual(self.agent, self.fx.call("status", "--summary")["agent"])
        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(lambda _: self.open(handoff.Study(self.root, TEAM)), range(5))),
                             [self.key] * 5)
        self.assertEqual(self.read()["learning"]["state"], "registered")
        self.assertEqual(self.write()["learning"]["total"], 4)
        self.assertEqual(self.read("list")["agents"][0]["rev"], 1)
        self.assertEqual(self.store.projects(), [])
        self.assertEqual(self.read("list")["releases"], [])
        self.assertNotIn(str(self.root), str(self.read()))
        with self.assertRaisesRegex(ValueError, "Harness 正在学习"):
            self.write("contract", rev=1, deliver="改动")
        for who in (Actor("乙", "user", (TEAM,)), Actor("丙", "developer", ("team-other",))):
            with self.assertRaises(Forbidden):
                self.plan.open(self.store, who, False, lambda: who)
            with self.assertRaises(Forbidden):
                service.write(self.store, {"op": "syncStudy", "id": self.key}, who, False, lambda: who)
        self.fx.mock.assert_not_called()

    def test_first_trial_before_last_file_then_final_on_same_agent(self):
        self.open()
        pause = threading.Event()

        def wait(prompt, **kw):
            if selection.READ in prompt and checkpoints.NEW in prompt:
                self.assertTrue(pause.wait(20))
            return self.model(prompt, **kw)

        self.fx.mock.side_effect = wait
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, Session(self.root), allow_images=True)
            try:
                checkpoints.Checkpoints.wait(self, future, 3, trial=True)
                view = self.write()
                self.assertEqual((view["id"], view["rev"], view["learning"]["checkpoint"]["covered"]),
                                 (self.key, 2, 3))
                self.assertFalse((self.root / "ability").exists())
                row, = view["learning"]["trials"]
                trial = {"version": "checkpoint-2-" + row["case"], "rev": 2}
                self.assertTrue(self.read("conversation", **trial)["canStart"])
                with self.assertRaises(ValueError):
                    self.send(trial, (self.fx.root / "D.txt").read_bytes())
                result = self.send(trial)
                pinned = {**trial, "thread": result["thread"]}
                t = self.read("conversation", **pinned)["thread"]
                self.assertEqual(t["project"]["run"]["agent"]["digest"], row["digest"])
                self.assertEqual(t["project"]["run"]["agent"]["id"], self.key)
                self.assertEqual(checkpoints.try_project(self.fx, "cli")["agentDigest"], row["digest"])
                self.assertEqual(self.write()["rev"], 2)
            finally:
                pause.set()
            self.assertEqual(future.result()["status"], "waiting")
        self.fx.mock.reset_mock()
        self.assertIsNone(self.write()["learning"])
        self.assertEqual(self.open(handoff.Study(self.root, TEAM)), self.key)
        self.assertEqual(self.read()["rev"], 3)
        self.assertEqual(len(self.read()["docs"]), 4)
        self.assertEqual(self.read()["growth"]["next"], "distill")
        self.assertEqual(self.read()["harnessCheckpoint"]["stage"], "trial")
        self.assertEqual(len(self.read("list")["agents"]), 1)
        self.assertEqual(self.store.projects(), [])
        final, = checkpoint_store.Archive(Session(self.root)).drafts
        self.assertEqual(checkpoint_store.agent(Session(self.root), final)["id"], self.key)
        self.assertNotEqual(final["digest"], row["digest"])
        self.assertTrue(self.read("conversation", **pinned)["thread"]["stale"])
        with self.assertRaises(ValueError):
            self.send(trial)
        _, artifact = service.download(self.store, {"id": self.key, "what": "conversation", **pinned,
                                     "serial": t["serial"], "format": "pptx"}, self.actor, False)
        with ZipFile(io.BytesIO(artifact)) as deck:
            self.assertIn("30 天", deck.read("ppt/slides/slide1.xml").decode())
        self.fx.mock.assert_not_called()

    def pause_after_pair(self):
        self.open()
        def stop(prompt, **kw):
            if selection.READ in prompt and checkpoints.NEW in prompt:
                raise ValueError("模拟暂停最后一份")
            return self.model(prompt, **kw)
        with patch.object(dsh, "run", side_effect=stop), self.assertRaisesRegex(ValueError, "模拟暂停"):
            self.fx.learn()
        view = self.write()
        self.assertEqual(view["learning"]["state"], "paused")
        row, = view["learning"]["trials"]
        return {"version": "checkpoint-2-" + row["case"], "rev": 2}

    def test_already_running_trial_retains_pinned_bytes_when_superseded(self):
        trial = self.pause_after_pair()
        entered, release = threading.Event(), threading.Event()

        def wait(prompt, **kw):
            if checkpoints.agent_fixture.MARK in prompt and not entered.is_set():
                entered.set()
                self.assertTrue(release.wait(20))
            return self.model(prompt, **kw)

        with patch.object(dsh, "run", side_effect=wait), ThreadPoolExecutor(1) as pool:
            future = pool.submit(self.send, trial)
            try:
                self.assertTrue(entered.wait(8))
                self.assertEqual(self.fx.learn()["status"], "waiting")
                self.assertIsNone(self.write()["learning"])
            finally:
                release.set()
            result = future.result()
        thread = result["thread"]
        old = self.read("conversation", **trial, thread=thread)["thread"]
        self.assertTrue(old["stale"])
        self.assertFalse(old["canWrite"] or old["canRepeat"])
        self.assertIn("30 天", str(old["project"]["pages"]))
        with self.assertRaises(ValueError):
            self.send(trial)
        private, = self.read("conversation")["previousTrials"]
        self.assertEqual((private["id"], private["version"]), (thread, trial["version"]))
        other = Actor("开发乙", "developer", (TEAM,))
        self.assertEqual(service.get(self.store, {"op":"conversation", "id":self.key}, other, False)["previousTrials"], [])
        with self.assertRaises((ValueError, Forbidden)):
            service.get(self.store, {"op":"conversation", "id":self.key, **trial, "thread":thread}, other, False)

    def test_recheck_suspends_outdated_trial_before_new_candidate(self):
        trial = self.pause_after_pair()
        def stop(prompt, **kw):
            if "归纳需要业务权衡" in prompt:
                raise ValueError("暂停重核")
            return self.model(prompt, **kw)
        with patch.object(dsh, "run", side_effect=stop), self.assertRaisesRegex(ValueError, "暂停重核"):
            self.fx.learn()
        self.fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "未开放"):
            self.send(trial)  # A stale tab must recheck even if the progress page is closed.
        self.fx.mock.assert_not_called()
        suspended = self.write()
        self.assertEqual(suspended["rev"], 3)
        self.assertEqual(suspended["learning"]["trials"], [])
        self.assertEqual(suspended["learning"]["checkpoint"]["training"], 1)
        self.assertEqual(self.fx.learn()["status"], "waiting")
        self.assertEqual(self.write()["rev"], 4)
        self.assertEqual(len(self.read("list")["agents"]), 1)

    def test_verified_sync_rejects_rollback_substitution_and_wrong_team(self):
        from shutil import copytree

        trial = self.pause_after_pair()
        folder = self.root / checkpoint_store.ROOT
        head = load(folder / "head.json")
        book = checkpoint_store.Archive(Session(self.root))
        save(folder / "head.json", {"digest": book.history[0]["digest"]})
        with self.assertRaisesRegex(ValueError, "回退"):
            self.write()
        save(folder / "head.json", head)
        copy = self.fx.tmp / "substitute"
        copytree(self.root, copy)
        with self.assertRaisesRegex(ValueError, "已绑定"):
            self.open(handoff.Study(copy, TEAM))
        plan = handoff.Study(self.root, "team-other")
        both = Actor("双团队", "developer", (TEAM, "team-other"))
        with self.assertRaisesRegex(ValueError, "已绑定"):
            plan.open(self.store, both, False, lambda: both)
        with self.assertRaises(Forbidden):
            service.write(self.store, {"op":"syncStudy", "id":self.key}, self.actor, False, lambda: both)
        data = load(self.root / "intake.json")
        save(self.root / "intake.json", {**data, "files":data["files"][:-1]})
        self.fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "登记已改变"):
            self.send(trial)
        self.assertEqual(self.read("list")["agents"][0]["rev"], 2)
        self.fx.mock.assert_not_called()

    def test_no_team_dsh_authorization_never_enables_trial(self):
        trial = self.pause_after_pair()
        self.fx.mock.reset_mock()
        for limit in ({"KOWIKI_BUILDER_MODEL_TEAMS": "team-other"}, {"KOWIKI_MODEL_PROVIDER": ""}):
            with self.subTest(limit=limit), patch.dict(os.environ, limit):
                self.assertFalse(self.write()["learning"]["enabled"])
                self.assertFalse(self.read("conversation", **trial)["canStart"])
                with self.assertRaises(ValueError):
                    self.send(trial)
        self.fx.mock.assert_not_called()

    def test_final_copy_is_atomic_and_stops_at_first_human_change(self):
        self.open()
        self.fx.learn()
        self.fx.mock.reset_mock()
        from kowiki import _files
        publish = _files.publish_directory
        def fail_assets(src, dest):
            if dest == self.store.folder(self.key):
                raise OSError("模拟磁盘写入失败")
            return publish(src, dest)
        with patch.object(_files, "publish_directory", fail_assets), self.assertRaises(OSError):
            self.write()
        self.assertFalse(self.store.folder(self.key).exists())
        self.assertEqual(self.read()["rev"], 1)
        self.assertEqual(self.write()["rev"], 2)
        self.write("replyGrowth", rev=2, key="chase", fields={k:"仅供模拟的答复" for k in "DORA"})
        self.assertTrue(self.write()["detached"])
        self.assertEqual(self.open(), self.key)
        self.assertEqual(self.read()["rev"], 3)
        self.assertFalse(self.read()["growth"]["waiting"])
        self.fx.mock.assert_not_called()

    def test_named_build_without_a_pair_and_knowledge_only_intake(self):
        self.fx.put("B.txt", "只有一本手册")
        for option in (("--mode","ability"), ("--goal","复核")):
            root = self.fx.tmp / option[0]
            item = self.fx.register(*option, folder=root)
            plan = handoff.Study(root, TEAM)
            self.key = item["agent"]["id"]
            self.assertEqual(self.open(plan), self.key)
            self.assertEqual(self.fx.learn(folder=root)["status"], "needs_examples")
            self.assertEqual(self.write()["learning"]["state"], "needs_examples")
            self.assertFalse(self.read()["learning"]["trials"])
        pure = self.fx.tmp / "knowledge"
        with self.assertRaisesRegex(ValueError, "仅知识"):
            self.fx.register("--mode", "knowledge", "--agent-name", "不应创建", folder=pure)
        self.assertNotIn("agent", self.fx.register("--mode", "knowledge", folder=pure))
        self.assertNotIn("agent", self.fx.register(folder=self.fx.tmp / "auto"))

    def test_later_harness_interview_updates_the_same_unedited_workspace(self):
        self.open()
        initial = self.fx.learn()
        self.assertEqual(self.write()["rev"], 2)
        self.assertEqual(self.fx.call("checkpoint")["agent"], self.agent)
        for dim in "DORA":
            self.fx.call("answer", "--decision", "chase", "--field", dim, "--by", "演练",
                         "--simulated", stdin="合成答复，需要核实期限。")
        done = self.fx.learn()
        self.assertEqual(done["status"], "complete")
        self.assertNotEqual(initial["checkpoint"]["digest"], done["checkpoint"]["digest"])
        self.assertEqual(done["agent"], self.agent)
        self.fx.mock.reset_mock()
        with ThreadPoolExecutor(3) as pool:
            self.assertEqual([r["rev"] for r in pool.map(lambda _: self.write(), range(3))], [3, 3, 3])
        entry = self.read()
        self.assertEqual(entry["id"], self.key)
        self.assertEqual(entry["growth"]["version"], "revised")
        self.assertTrue(entry["simulationOnly"])
        self.assertEqual(entry["harnessCheckpoint"], done["checkpoint"])
        self.assertEqual(self.read("list")["releases"], [])
        self.fx.mock.assert_not_called()

    def test_explicit_pair_gets_same_workspace_registration(self):
        from kowiki.tests.test_complete_study import Reader
        from kowiki.tests import test_growth as growth

        given, past = self.fx.put("input.csv", growth.TABLE), self.fx.put("history.txt", growth.HISTORY)
        root = self.fx.tmp / "paired"
        result = self.fx.call("init", "--goal", "归还复核", "--agent-name", "显式配对",
                              "--input", given, "--history", past, folder=root)
        self.key = result["agent"]["id"]
        self.assertEqual(self.open(handoff.Study(root, TEAM)), self.key)
        self.assertEqual(self.write()["learning"]["total"], 2)
        self.fx.mock.side_effect = Reader()
        finished = self.fx.call("learn", "--allow-dsh", "--summary", folder=root)
        self.assertEqual(finished["agent"]["id"], self.key)
        self.assertEqual(self.write()["rev"], 2)
        self.assertEqual(self.read()["harnessCheckpoint"]["id"], finished["checkpoint"]["id"])

    def test_reject_bad_checkpoint_and_recover_same_revision_after_repair(self):
        self.pause_after_pair()
        self.fx.learn()
        s = Session(self.root)
        book = checkpoint_store.Archive(s)
        pin = book.drafts[0]["object"]
        file = book.root / "agents" / (pin + ".json")
        spec = load(file)
        save(file, {**spec, "name":"替换"})
        with self.assertRaisesRegex(ValueError, "检查点记录已改变"):
            self.write()
        self.assertEqual(self.read("list")["agents"][0]["rev"], 2)
        save(file, spec)
        self.assertEqual(self.write()["rev"], 3)

    def test_progress_uses_the_writer_lock_and_never_counts_image_calls_as_materials(self):
        self.open()
        session = Session(self.root)
        activity = {"phase":"streaming", "files":4, "documents":{"ready":1}, "workers":8,
                    "inFlight":{"total":5}, "images":{"enabled":True, "completed":3737, "total":4353}}
        save(self.root / "reading-progress.json", activity)
        with checkpoint_store.writer(session):
            reading = self.write()["learning"]
            self.assertEqual((reading["state"], reading["ready"], reading["inFlight"]), ("learning", 1, 5))
            self.assertEqual(reading["images"]["completed"], 3737)
        (self.root / ".learning").write_bytes(b"checkpoint-writer-v1")
        paused = self.write()["learning"]
        self.assertEqual((paused["state"], paused["inFlight"]), ("paused", 0))
        self.assertEqual(self.write()["rev"], 1)

    def test_external_registration_is_visible_without_a_project_and_protected_on_first_login(self):
        from kowiki.workspace import commands, projects_cli
        other = Actor("其他人", "developer", ("team-else",))
        for _ in range(2):
            self.assertEqual(projects_cli.link_study(self.store, self.plan)["id"], self.key)
        self.assertNotIn("learningAgent", commands.directory([], other, store=self.store))
        self.assertEqual(commands.directory([], self.actor, store=self.store)["learningAgent"], self.key)
        self.assertEqual(len(self.read("list")["agents"]), 1)
        self.assertEqual(self.read("list")["agents"][0]["rev"], 0)
        with self.assertRaises(Forbidden):
            service.write(self.store, {"op":"syncStudy", "id":self.key}, self.actor, False, lambda:other)
        self.assertEqual(self.read("list")["agents"][0]["rev"], 0)
        self.assertEqual(self.write()["rev"], 1)
        self.store = Store(self.store.root)
        self.assertEqual(commands.directory([], self.actor, store=self.store)["learningAgent"], self.key)
        self.assertEqual(self.write()["rev"], 1)
        self.assertEqual(self.store.projects(), [])
        self.assertEqual(len(self.read("list")["agents"]), 1)
        self.fx.mock.assert_not_called()
