"""A Harness study opens the same independent Agent without creating a delivery project."""

import json
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stderr
from io import StringIO
from unittest.mock import patch

from kowiki import _files, cli
from kowiki.agent import definition, dsh, host
from kowiki.agent.authoring import __main__ as author
from kowiki.agent.authoring import collection
from kowiki.agent.authoring.session import Session, load, save
from kowiki.builder import bridge, gates, handoff, repository, runs, service, study
from kowiki.tests import test_unified_study as fixtures
from kowiki.tests.test_growth import TABLE
from kowiki.tests.test_multimodal_study import bitmap
from kowiki.workspace import agent_host, projects
from kowiki.workspace.store import Actor, Forbidden, Store

TEAM = "team-harness"


class Handoff(unittest.TestCase):
    def setUp(self):
        self.fx = fixtures.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.enterContext(patch.dict(os.environ, KOWIKI_BUILDER_MODEL_TEAMS=TEAM))
        self.store = Store(self.fx.tmp / "work")
        self.actor = Actor("测试开发者", "developer", (TEAM,))
        self.fx.pair()
        self.root = self.fx.study
        self.child = self.root / "ability"

    def learn(self):
        self.fx.register()
        result = self.fx.learn()
        self.assertEqual(result["route"]["mode"], "ability")
        self.fx.mock.reset_mock()

    def plan(self):
        return handoff.Study(self.root, TEAM, "借还核对")

    def open(self, plan=None):
        return (plan or self.plan()).open(self.store, self.actor, False, lambda: self.actor)

    def read(self, key):
        with self.store.connection() as db:
            return repository.load(db, key, self.actor, False)

    def count(self):
        repository.initialize(self.store)
        with self.store.connection() as db:
            return db.execute("SELECT count(*) FROM builds").fetchone()[0]

    def test_current_session_owns_learning_trial_and_handoff_without_dsh(self):
        from kowiki.tests.test_study_checkpoints import Revisions

        model = Revisions()

        def exchange(prompt, images, timeout):
            raw, _ = model(prompt, timeout=timeout, **({"images": images} if images else {}))
            return raw.encode()

        self.fx.register()
        with (patch.object(dsh, "available", return_value=False),
              patch.object(host, "_files", exchange),
              patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="2")):
            state = self.fx.call("learn", "--host", "--summary")["result"]
            self.assertEqual(state["status"], "waiting")
            self.assertTrue(model.blind)
            self.assertNotIn("三件未归还", str(model.blind))
            self.assertTrue(self.fx.call("checkpoint")["trials"])
            for path in self.root.rglob("receipts/*.json"):
                self.assertEqual(load(path)["receipt"]["driver"], "host")
            fresh, out = self.fx.tmp / "新输入.csv", self.fx.tmp / "结果"
            fresh.write_text("租约,借出,归还\nA88,9,7\n", encoding="utf-8")
            result = self.fx.call("trial", "--host", "--input", fresh, "--scope", "本期",
                                  "--out", out, "--format", "pptx")
            self.assertTrue(result["ok"])
            self.assertEqual(load(out / "checkpoint.json")["checkpoint"], state["checkpoint"]["id"])
            self.assertEqual({r["receipt"]["driver"] for r in load(out / "run.json")["steps"]}, {"host"})
            for decision, field in state["waiting"]:
                self.fx.call("answer", "--decision", decision, "--field", field, "--by", "演练",
                             "--simulated", stdin="模拟答复：需要核实期限。")
            revised = self.fx.call("learn", "--host", "--summary")["result"]
            self.assertEqual(revised["version"], "revised")
            agent = self.read(self.open())
            self.assertTrue(agent["simulationOnly"])
            self.assertEqual(agent["growth"]["model"], "host")
            self.assertEqual({r["receipt"]["model"] for r in agent["studies"].values()}, {"host"})
            self.fx.mock.assert_not_called()

    def test_full_study_to_agent_preserves_evidence_interview_and_trial(self):
        self.fx.put("D.png", bitmap())
        self.learn()
        plan = self.plan()
        active = collection.ability(Session(self.root))
        before = load(self.child / "progress.json")
        key = self.open(plan)
        s = self.read(key)
        self.assertEqual((s["status"], s["rev"], s["runtime"]), ("draft", 1, definition.FORMAT))
        self.assertTrue(gates.runnable(s))
        self.assertEqual(self.store.projects(), [])
        index = service.get(self.store, {"op": "list"}, self.actor, False)
        self.assertEqual([a["id"] for a in index["agents"]], [key])
        self.assertEqual(index["releases"], [])
        self.assertTrue(index["agents"][0]["canConverse"])
        self.assertFalse(set(s) & {"approval", "ack", "proof", "published", "validation"})
        self.assertEqual(s["growth"]["next"], "distill")
        self.assertEqual(len(s["growth"]["waiting"]), 4)
        self.assertEqual(s["growth"]["vision"]["zoomed"], 1)
        self.assertEqual(s["growth"]["coverage"]["digest"], before["readingDigest"])
        folder = bridge.folder_for(self.store, s)
        self.assertTrue(bridge._session(self.store, s).visual)
        for name in ("knowledge", "calls", "receipts", "benchmarks"):
            self.assertFalse((folder / name).exists())
        for ref, doc in s["growth"]["references"].items():
            self.assertEqual(s["docs"][doc]["studyRef"], ref)
            self.assertEqual(self.store.blob(key, s["docs"][doc]["sha"]), active.source.blob(ref)[1])
            self.assertGreater(bridge.study_findings(self.store, s, doc, 0)["total"], 0)
        expected = author.candidate(active, name=s["name"], agent_id=key, version=s["version"], preview=True)
        bundle = agent_host._package_for(self.store, runs.snapshot(s))
        self.assertEqual(bundle["status"], "trial")
        self.assertEqual(bundle["guards"], expected["guards"])
        self.assertEqual(bundle["delivery"], expected["delivery"])
        # Studio gives the candidate methods the new draft version; empty field descriptions
        # are explicit in the editor. Compare every other graph value without modification.
        def graph(value):
            if isinstance(value, list):
                return [graph(item) for item in value]
            if isinstance(value, dict):
                return {k: s["version"] if k == "version" and v == "candidate" else graph(v)
                        for k, v in value.items() if (k, v) != ("description", "")}
            return value

        self.assertEqual(graph(bundle["graph"]), graph(expected["graph"]))
        self.assertNotIn(str(self.root), json.dumps(s, ensure_ascii=False))
        self.fx.mock.assert_not_called()
        # Continue in the workspace without consuming or editing the original study.
        def post(op, rev, **kwargs):
            return service.write(self.store, dict(id=key, rev=rev, op=op, **kwargs),
                                 self.actor, False, lambda: self.actor)

        post("replyGrowth", 1, key="chase", fields={d: "合成案例核对" for d in "DORA"})
        self.assertEqual(self.open(), key)
        self.assertFalse(self.read(key)["growth"]["waiting"])
        self.assertEqual(self.count(), 2)
        self.fx.mock.assert_not_called()
        post("grow", 2, authorized=True)
        self.assertEqual(self.read(key)["growth"]["version"], "revised")
        self.assertEqual(load(self.child / "progress.json"), before)
        self.assertFalse((self.child / "responses.json").exists())

    def test_completed_study_keeps_simulation_flag_and_no_release(self):
        self.learn()
        for dim in "DORA":
            self.fx.call("answer", "--decision", "chase", "--field", dim, "--by", "演练",
                         "--simulated", stdin="模拟回答，核实期限。")
        self.fx.learn()
        self.fx.mock.reset_mock()
        s = self.read(self.open())
        self.assertTrue(s["simulationOnly"])
        self.assertFalse(s["growth"]["waiting"])
        self.assertEqual(len(s["growth"]["answers"]), 4)
        self.assertEqual(s["growth"]["version"], "revised")
        self.assertEqual(s["status"], "draft")
        self.fx.mock.assert_not_called()

    def test_two_cases_remain_separate_without_team_model_access(self):
        self.fx.transport.projects = ["枫林007", "平湖438"]
        self.fx.put("A.csv", TABLE.replace("R1", "枫林007"))
        self.fx.put("B.txt", "历史承诺平湖438三件未归还")
        self.fx.put("C.csv", TABLE.replace("R1", "平湖438"))
        self.fx.put("D.txt", "历史承诺枫林007三件未归还")
        self.learn()
        with patch.dict(os.environ, KOWIKI_BUILDER_MODEL_TEAMS=""):
            key = self.open()
            s = self.read(key)
            docs = {d["name"]: d for d in s["docs"].values()}
            self.assertEqual(docs["A.csv"]["case"], docs["D.txt"]["case"])
            self.assertEqual(docs["C.csv"]["case"], docs["B.txt"]["case"])
            self.assertNotEqual(docs["A.csv"]["case"], docs["C.csv"]["case"])
            self.assertFalse(docs["C.txt"]["case"])
            self.assertEqual(len(bridge.validate_sources(s)), 2)
            index = service.get(self.store, {"op": "list"}, self.actor, False)
            self.assertFalse(index["agents"][0]["canConverse"])
            with self.assertRaisesRegex(ValueError, "dsh Flash"):
                bridge.build(self.store, s, self.actor)
        self.fx.mock.assert_not_called()

    def test_concurrent_open_and_restart_do_not_replace_existing_projects_or_drafts(self):
        self.learn()
        self.store.create(projects.new(self.store, "existing", "已有项目", kind="generic"))
        first, second = self.plan(), self.plan()
        with ThreadPoolExecutor(max_workers=3) as pool:
            ids = list(pool.map(self.open, [first, second, first]))
        self.assertEqual(len(set(ids)), 1)
        self.assertEqual(self.count(), 1)
        self.assertEqual(self.store.get("existing")["rev"], 1)
        self.store = Store(self.store.root)
        self.assertEqual(self.open(), ids[0])
        self.assertEqual(self.count(), 1)
        self.fx.mock.assert_not_called()

    def test_same_name_references_remain_distinct_until_team_resolves_scope(self):
        self.fx.put("补充/C.txt", "第二份说明适用范围待核。")
        self.learn()
        key = self.open()
        s = self.read(key)
        self.assertEqual(len(s["growth"]["references"]), 4)
        conflict, = study.outstanding(s)
        self.assertEqual(len(conflict["ids"]), 2)
        with self.assertRaisesRegex(ValueError, "冲突版本"):
            bridge.validate_sources(s)
        service.write(self.store, dict(id=key, rev=1, op="editions", key=conflict["key"], why="两版仅用于各自的合成案例"),
                      self.actor, False, lambda: self.actor)
        self.assertTrue(bridge.validate_sources(self.read(key)))
        self.fx.mock.assert_not_called()

    def test_team_and_identity_checked_before_read_and_at_commit(self):
        self.learn()
        plan = self.plan()
        for other in (Actor("同事", "user", (TEAM,)), Actor("外部", "developer", ("*", "team-other"))):
            self.assertFalse(plan.permitted(other))
            with self.assertRaises(Forbidden):
                plan.open(self.store, other, False, lambda: other)
        auth = iter([self.actor, Actor("其他", "developer", (TEAM,))])
        with self.assertRaises(Forbidden):
            plan.open(self.store, self.actor, False, lambda: next(auth))
        self.assertEqual(self.count(), 0)
        self.assertFalse((self.store.root / "projects").exists())
        self.assertFalse((self.store.root / "growth").exists())

    def test_unauthorized_files_and_stale_checkpoints_fail_closed(self):
        self.learn()
        plan = self.plan()
        save(self.child / "responses.json", [])
        with self.assertRaisesRegex(ValueError, "已改变"):
            self.open(plan)
        ref = load(self.child / "intake.json")["files"][1]
        blob = self.child / "sources/blobs" / ref["sha256"]
        blob.write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "快照已变化"):
            self.open()
        self.assertEqual(self.count(), 0)
        self.assertEqual(self.store.projects(), [])
        self.fx.mock.assert_not_called()

    def test_changed_candidate_and_linked_sources_cannot_be_imported(self):
        self.learn()
        path = self.child / "contrasted.json"
        candidate = load(path)
        candidate["decisions"][0]["method"] = "未写入冻结版本的修改"
        save(path, candidate)
        with self.assertRaisesRegex(ValueError, "另存候选版本"):
            self.open()
        if os.name != "nt":
            (self.child / "responses.json").symlink_to(self.fx.root / "C.txt")
            with self.assertRaisesRegex(ValueError, "链接"):
                self.plan()
        self.assertEqual(self.count(), 0)
        self.fx.mock.assert_not_called()

    def test_mid_commit_failure_rolls_back_staged_files_and_database(self):
        self.learn()
        publish = _files.publish_directory

        def fail_growth(src, dest):
            if "growth" in dest.parts:
                raise OSError("simulated disk error")
            publish(src, dest)

        with patch.object(_files, "publish_directory", side_effect=fail_growth):
            with self.assertRaisesRegex(OSError, "disk error"):
                self.open()
        self.assertEqual(self.count(), 0)
        self.assertFalse(list(self.store.root.glob("projects/*/assets/*")))
        self.assertFalse(list(self.store.root.glob("growth/*/*/intake.json")))
        self.assertTrue(self.open())

    def test_knowledge_only_incomplete_and_invalid_cli_leave_workspace_untouched(self):
        self.fx.register("--mode", "knowledge")
        self.fx.learn()
        with self.assertRaisesRegex(ValueError, "尚无能力"):
            self.plan()
        self.root = self.fx.tmp / "other"
        self.fx.register(folder=self.root)
        for _ in range(3):
            self.fx.learn("--once", folder=self.root)
        with self.assertRaisesRegex(ValueError, "对照修订"):
            self.plan()
        dest = self.fx.tmp / "not-created"
        folder = self.fx.tmp / "package"
        folder.mkdir()
        (folder / "agent.json").write_text("{}", encoding="utf-8")
        common = ["studio", "serve", "--dir", str(dest)]
        options = ["--from-study", str(self.root), "--team", TEAM, "--name", "核对"]
        for args, message in (
            (common + options[:-2], "--name"),
            (common + options + ["--builder-lab"], "team-studio"),
            (common + ["--from-study", str(folder)] + options[2:], "intake.json"),
            (common + ["--dir", str(self.root / "inside")] + options, "学习目录之外"),
        ):
            with redirect_stderr(StringIO()) as stderr:
                self.assertEqual(cli.main(args), 2)
            self.assertIn(message, stderr.getvalue())
        self.assertFalse(dest.exists())
        self.assertFalse((self.root / "inside").exists())
