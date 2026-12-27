"""Real workspace boundary, including a failed model, frozen retest and anonymous client edits."""

from __future__ import annotations

import base64
import json
import unittest
from unittest.mock import patch

from kowiki.agent import definition, dsh, projection
from kowiki.agent.authoring import cards, evolution, pipeline
from kowiki.builder import bridge, decision_loop, repository, runs, service
from kowiki.registry import digest
from kowiki.tests import test_decision_cases as decision
from kowiki.tests import test_knowledge as supplemental
from kowiki.tests.test_evolution import edit, entity
from kowiki.tests.test_evolution_learning import Learner
from kowiki.workspace import agent_host
from kowiki.workspace.store import Actor, Conflict, Forbidden


def supplement(operations):
    def read(prompt, **kw):
        answer, receipt = supplemental.reply(prompt, **kw)
        raw = json.dumps({**json.loads(answer), "evolution": operations}, ensure_ascii=False)
        return raw, {**receipt, "output_sha256": digest(raw.encode())}
    return read


class Builder(unittest.TestCase):
    def setUp(self):
        f = self.f = decision.DecisionHosts()
        self.addCleanup(f.doCleanups)
        with patch.object(decision, "Reader", Learner):
            f.setUp()
        self.assertFalse(f.get()["evolution"]["ready"])
        f.post("replyGrowth", key="chase", fields={k: "签收凭证必须留存" for k in "DORA"})
        f.post("grow", authorized=True)
        self.key = f.get()["evolution"]["proposals"][-1]["id"]

    def bundle(self):
        return agent_host._package_for(self.f.store, runs.snapshot(self.f.state()))

    def replay(self):
        self.f.post("replayEvolution", key=self.key, authorized=True)
        data = self.f.get("evolution", key=self.key)
        self.assertTrue(data["replayCurrent"])
        return data["replay"]

    def approve(self, pin, **other):
        self.f.post("reviewEvolution", key=self.key, replay=pin, confirmed=True, outcome="merge",
                    why="已经核实凭证", **other)

    def test_same_plan_as_independent_no_mutation_until_verified_and_confirmed(self):
        f = self.f
        old = f.state()
        source = bridge._session(f.store, old)
        state = pipeline.describe(source, old["growth"]["done"])
        initial = pipeline.projection(source, "revised")
        standalone = evolution.plan(cards.from_project(initial), state["evolution"][-1],
                                    sources=state["decisionSources"])
        report = self.replay()
        self.assertEqual(standalone["digest"], report["plan"])
        detail = f.get("evolutionCases", key=self.key, replay=report["id"], run="1")
        self.assertEqual(detail["cases"][0]["constraints"][0]["quote"], "存量共8件")
        self.assertEqual(detail["cases"][0]["expected"][0]["actual"], decision.fact(5))
        with self.assertRaisesRegex(ValueError, "摘要"):
            f.get("evolutionCases", key=self.key, replay="stale", run="1")
        self.assertEqual(runs.snapshot(old), runs.snapshot(f.state()))
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.approve("bogus")
        with self.assertRaisesRegex(ValueError, "确认"):
            f.post("reviewEvolution", key=self.key, replay=report["id"], outcome="merge")
        self.approve(report["id"], operations=[{"op": "delete"}], items={}, evidence=[{"quote": "伪造"}])
        after = f.state()
        self.assertEqual(after["items"], standalone["items"])
        self.assertNotEqual(runs.definition(after), runs.definition(old))
        self.assertEqual(self.bundle()["digest"], report["after"])
        graph = f.get("graph")
        self.assertEqual(graph["graph"]["objects"]["business.loan"]["label"], "合同凭证")
        self.assertIn("签收凭证必须留存", str(graph["ontologySources"]["business.loan"]))
        self.assertNotIn("签收凭证必须留存", str(self.bundle()))
        definition.verify(self.bundle(), allow_trial=True)
        projected = projection.portable_graph(cards.materialize(initial, standalone["items"], after["version"]))
        for key in ("objects", "relations", "questions", "guidance"):
            self.assertEqual(projected.get(key), self.bundle()["graph"].get(key))
        with f.store.connection() as db:
            self.assertEqual(repository.load(db, old["id"], f.person, False, old["rev"])["items"], old["items"])
        self.assertEqual(f.get()["evolution"]["proposals"][-1]["status"], "merge")
        with self.assertRaisesRegex(ValueError, "已处理"):
            self.approve(report["id"])

    def test_incremental_split_binds_guards_and_retired_edges_are_really_gone(self):
        f = self.f
        first = self.bundle()
        operations = [edit("split", "object", ["business.loan"], entity("+1", "合同"), entity("+2", "借据"),
                           routes={"business.loan.qty": "+1", "business.loan.due": "+2", "relation-business.1": "+1"}),
                      edit("delete", "relation", ["relation-business.0"])]
        with patch.object(dsh, "run", supplement(operations)):
            f.post("addKnowledge", **supplemental.material())
        doc, = f.state()["supplements"]
        self.key = f.get()["evolution"]["proposals"][-1]["id"]
        detail = f.get("evolution", key=self.key)
        left, right = detail["preview"]["migrations"]["business.loan"]
        self.assertEqual(first, self.bundle())
        report = self.replay()
        self.approve(report["id"])
        graph = f.get("graph")
        self.assertNotIn("business.loan", graph["graph"]["objects"])
        self.assertIn(left, graph["graph"]["objects"])
        self.assertIn(right, graph["graph"]["objects"])
        self.assertEqual(graph["itemIds"]["links"], {})
        self.assertEqual(set(graph["itemIds"]["dependencies"].values()),
                         {"relation-business.1", "relation-business.2"})
        self.assertEqual(self.bundle()["digest"], report["after"])
        self.assertIn(f.state()["docs"][doc]["sha"], {g["sha"] for g in self.bundle()["guards"]})
        self.assertEqual({v["subject"] for v in f.get()["readingIndex"] if v["document"] == doc}, {left, right})
        self.assertTrue(any(c["removed"] and c["item"] == "object-business.loan" for c in f.state()["changes"].values()))
        self.assertNotIn("business.loan", str(self.bundle()["graph"]))

    def test_rehash_learning_snapshot_and_supplement_before_approval(self):
        f = self.f
        with patch.object(dsh, "run", supplement([edit("add", "object", [], entity("+1", "签收单"))])):
            f.post("addKnowledge", **supplemental.material())
        self.key = f.get()["evolution"]["proposals"][-1]["id"]
        report = self.replay()
        state = f.state()
        source = bridge._session(f.store, state)
        history = next(d for d in source.manifest["files"] if d["role"] == "history")
        doc, = state["supplements"]
        for path in (source.source.folder / "blobs" / history["sha256"],
                     f.store.attachment(state["id"], state["docs"][doc]).source):
            original = path.read_bytes()
            path.write_bytes(b"damaged synthetic data")
            with self.assertRaisesRegex(ValueError, "快照不符"):
                self.approve(report["id"])
            self.assertEqual(f.state(), state)
            path.write_bytes(original)
        self.approve(report["id"])
        self.assertEqual(self.bundle()["digest"], report["after"])

    def test_baseline_reused_and_stale_after_new_examination(self):
        f = self.f
        f.post("decisionBenchmark", decision=decision.KEY, case="A", authorized=True)
        saved = f.state()["decisionReports"][-1]
        calls = len(f.fake.prompts)
        report = self.replay()
        self.assertEqual(report["runs"][0]["baseline"], saved["baseline"])
        self.assertFalse(any("你只负责从历史成品" in p for p in f.fake.prompts[calls:]))
        prior = dict(f.meta)
        f.post("decisionBenchmark", decision=decision.KEY, case="A", element="跟进", authorized=True)
        with self.assertRaises(Conflict):
            service.write(f.store, {**prior, "op": "reviewEvolution", "key": self.key, "replay": report["id"],
                          "confirmed": True, "outcome": "merge", "why": "不允许静默并发"},
                          f.person, False, lambda: f.person)
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.approve(report["id"])
        self.approve(self.replay()["id"])
        self.assertFalse(decision_loop.current(f.state(), saved))

    def test_new_input_guard_expires_replay_and_incompatible_benchmark(self):
        f = self.f
        f.post("decisionBenchmark", decision=decision.KEY, case="A", authorized=True)
        report = self.replay()
        gold = decision.Presentation()
        private = "独立保管的合成验收原件"
        decision.page(gold, private)
        f.post("upload", use="gold", name="验收.pptx", authorized=True,
               data=base64.b64encode(decision.binary(gold)).decode("ascii"))
        detail = f.get("evolution", key=self.key)
        self.assertFalse(detail["canMerge"])
        self.assertFalse(detail["replayCurrent"])
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.approve(report["id"])
        updated = self.replay()
        self.assertNotEqual(report["before"], updated["before"])
        f.post("decisionBenchmark", decision=decision.KEY, case="A", authorized=True)
        self.approve(self.replay()["id"])
        self.assertNotIn(private, str(f.fake.prompts))

    def test_confirmed_benchmark_note_can_suggest_migration_but_not_write_the_draft(self):
        f = self.f
        key = f.assessed()
        original = f.fake.answer

        def suggest(prompt):
            if "最小的通用修订" in prompt:
                return {"evolution": [edit("modify", "object", ["business.loan"],
                         dict(id="business.loan", label="签收借据"))]}
            return original(prompt)

        with patch.object(f.fake, "answer", suggest):
            # A model's own suggestion cannot substitute for a confirmed note.
            with self.assertRaises(ValueError):
                f.post("decisionPropose", key=key, authorized=True, selected=[1])
            f.reviewed(key)
            before = self.bundle()
            count = len(f.fake.prompts)
            f.post("decisionPropose", key=key, authorized=True)
        self.assertEqual(before, self.bundle())
        report = f.get()["decisionReports"][-1]
        self.key = report["evolution"]
        self.assertNotIn("proposal", report)
        item = f.get("evolution", key=self.key)
        self.assertIn("只有签收凭证齐全", item["proposal"]["evidence"][0]["quote"])
        self.assertFalse(item["canMerge"])
        self.assertNotIn("私人细节", str(f.fake.prompts[count:]))
        with self.assertRaises(ValueError):
            f.post("decisionAccept", key=key, proposal=self.key, authorized=True, confirmed=True)
        result = self.replay()
        self.approve(result["id"])
        self.assertEqual(self.bundle()["graph"]["objects"]["business.loan"]["label"], "签收借据")
        self.assertNotIn("私人细节", str(f.get()))

    def test_authorization_interruption_regression_and_reject(self):
        f = self.f
        old = f.state()
        with self.assertRaisesRegex(ValueError, "授权"):
            f.post("replayEvolution", key=self.key)
        user = Actor("乙", "user", (decision.TEAM,))
        with self.assertRaises(Forbidden):
            service.write(f.store, {**f.meta, "op": "proposeEvolution", "authorized": True}, user, False, lambda: user)
        with patch.object(dsh, "run", side_effect=TimeoutError("synthetic")), self.assertRaises((TimeoutError, ValueError)):
            self.replay()
        self.assertEqual(old, f.state())
        f.fake.next_values = [[5, 3], [6, 2]]
        failed = self.replay()
        self.assertEqual(failed["status"], "blocked")
        with self.assertRaisesRegex(ValueError, "未通过"):
            self.approve(failed["id"])
        f.post("reviewEvolution", key=self.key, confirmed=True, outcome="dismiss", why="范围不符")
        self.assertEqual(f.get()["evolution"]["proposals"][-1]["status"], "dismiss")
        self.assertEqual(runs.snapshot(old), runs.snapshot(f.state()))

    def test_rescan_then_apply_new_object_and_delete_unused_object_via_supplement(self):
        f = self.f
        f.post("proposeEvolution", authorized=True)
        self.key = f.get()["evolution"]["proposals"][-1]["id"]
        report = self.replay()
        self.assertEqual("structural", report["status"])
        self.approve(report["id"])
        key, = [k for k, v in self.bundle()["graph"]["objects"].items() if v["label"] == "签收回单"]
        with patch.object(dsh, "run", supplement([edit("delete", "object", [key])])):
            f.post("addKnowledge", **supplemental.material())
        self.key, = (v["id"] for v in f.get()["evolution"]["proposals"] if v["status"] == "pending")
        self.approve(self.replay()["id"])
        self.assertNotIn(key, self.bundle()["graph"]["objects"])
        self.assertNotIn(key, f.get("graph")["graph"]["objects"])


class Handoff(unittest.TestCase):
    def test_approved_source_copy_verifies_model_receipt_without_transferring_calls(self):
        from kowiki.tests import test_study_handoff as handoff

        fx = handoff.Handoff()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        original = fx.fx.transport.answer

        def learn(directive):
            result = original(directive)
            if "你负责向专家请教" in directive:
                result["evolution"] = [edit("add", "object", [], entity("+1", "签收回单"))]
            return result

        with patch.object(fx.fx.transport, "answer", learn):
            fx.learn()
            key = fx.open()
            state = fx.read(key)
            packet, = state["growth"]["evolution"]
            self.assertEqual(packet["operations"][0]["op"], "add")
            folder = bridge.folder_for(fx.store, state)
            self.assertFalse((folder / "calls").exists())
            self.assertFalse((folder / "receipts").exists())
            session = handoff.Session(fx.child)
            changed = session.get("receipts/interview")
            changed["receipt"]["output_sha256"] = "1"*64
            session.put("receipts/interview", changed)
            with self.assertRaises(ValueError):
                fx.plan()
            self.assertEqual(fx.read(key), state)
