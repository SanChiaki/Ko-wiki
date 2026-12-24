"""Two developers can independently answer one synthetic DORA plan. No external model calls."""

import base64
import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from tempfile import TemporaryDirectory
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.builder import gates, repository, service, workflow
from kowiki.sources import fingerprint
from kowiki.tests.test_growth import HISTORY, TABLE, TEAM, Fake
from kowiki.workspace import applications
from kowiki.workspace.store import Actor, Conflict, Forbidden, Store


class TwoRounds(Fake):
    """Two distinct judgments per round, with no duplicated decisions between rounds."""

    initial = ("chase", "receipt")
    follow_up = ("stock", "deposit")
    active = initial

    def answer(self, p):
        data = super().answer(p)
        if "专家审阅索引" in p:
            data["reviews"] = [{**data["reviews"][0], "id": key} for key in self.initial + self.follow_up]
        if "归纳需要业务权衡" in p:
            for key, label in (("receipt", "签收"), ("stock", "入库"), ("deposit", "押金")):
                data["decisions"].append(
                    {**data["decisions"][0], "id": key, "label": label, "functions": [], "actions": []}
                )
        if "你负责向专家请教" in p or "你正在审阅一份" in p:
            self.active = self.follow_up if "你正在审阅一份" in p else self.initial
            data["sessions"] = [
                {
                    "decision": key,
                    "case": "合成差异",
                    "impact": "影响核对单",
                    "questions": {dim: f"{key} 如何核对 {dim}？" for dim in "DORA"},
                }
                for key in self.active
            ]
        if "仅将本次 DORA" in p:
            data["patches"] = [
                {"id": key, "method": "先核对日期和该笔记录。", "change": "按记录核对"} for key in self.active
            ]
            data["addFields"] = []
        return data


class GrowthCollaboration(TestCase):
    one = Actor("甲", "developer", (TEAM,))
    two = Actor("乙", "developer", (TEAM,))

    def start(self, lab=False):
        self.lab = lab
        self.store = Store(self.enterContext(TemporaryDirectory()))
        self.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        self.enterContext(
            patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM})
        )
        self.enterContext(patch.object(dsh, "run", TwoRounds()))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.meta = self.post({"op": "create", "mode": "grow", "runtime": "adaptive-delivery/1", "name": "合成复核", "team": TEAM})
        self.edit("contract", deliver="租借核对")
        for name, use, raw in [("表.csv", "pastIn", TABLE), ("单.txt", "pastOut", HISTORY)]:
            self.edit(
                "upload",
                name=name,
                use=use,
                case="S1",
                edition="v1",
                authorized=True,
                data=base64.b64encode(raw.encode()).decode(),
            )
        for _ in range(7):
            self.edit("grow", authorized=True)

    def post(self, body, actor=None):
        actor = actor or self.one
        return service.write(self.store, body, actor, self.lab, lambda: actor)

    def edit(self, op, **kwargs):
        self.meta.update(self.post({**self.meta, "op": op, **kwargs}))

    def load(self, rev=None):
        with self.store.connection() as db:
            return repository.load(db, self.meta["id"], self.one, self.lab, rev)

    def form(self, key, who):
        return {
            "id": self.meta["id"],
            "rev": self.meta["rev"],
            "key": key,
            "op": "replyGrowth",
            "fields": {dim: who.name + key + dim for dim in "DORA"},
        }

    def simultaneous(self, keys):
        # Both requests must pass the first revision check before either acquires the write lock.
        ready = Barrier(2, timeout=6)
        prepare = workflow.prepare

        def sync(*args):
            prepared = prepare(*args)
            ready.wait()
            return prepared

        with patch.object(workflow, "prepare", sync), ThreadPoolExecutor(max_workers=2) as pool:
            return [
                pool.submit(self.post, self.form(key, who), who)
                for key, who in zip(keys, (self.one, self.two), strict=True)
            ]

    def check_round(self, keys, plan):
        rev = self.meta["rev"]
        replies = [f.result() for f in self.simultaneous(keys)]
        self.assertEqual(sorted(r["updated"] for r in replies), [False, True])
        state = self.load()
        self.meta["rev"] = state["rev"]
        self.assertEqual(state["rev"], rev + 2)
        self.assertEqual(state["status"], "draft")
        self.assertEqual(len(self.load(rev)["growth"]["waiting"]), 8)
        g = state["growth"]
        self.assertEqual(g["waiting"], [])
        for key, who in zip(keys, (self.one, self.two), strict=True):
            rows = [a for a in g["answers"] if a["decision"] == key]
            self.assertEqual([a["field"] for a in rows], list("DORA"))
            self.assertTrue(all(a["by"] == who.name and a["plan"] == fingerprint(g[plan]) for a in rows))
            self.assertTrue(all(a["answer"] == who.name + key + a["field"] for a in rows))
        self.edit("grow", authorized=True)

    def test_independent_decisions_merge_in_first_and_followup_interviews(self):
        self.start()
        self.check_round(TwoRounds.initial, "interview")
        self.assertEqual(self.load()["growth"]["version"], "revised")
        self.edit("trial", scope="S1", consent=True)
        self.edit("reflectGrowth", authorized=True)
        self.check_round(TwoRounds.follow_up, "followUp")
        state = self.load()
        self.assertEqual(state["growth"]["version"], "reviewed")
        self.assertEqual(len(state["growth"]["answers"]), 16)
        self.assertFalse(state["simulationOnly"])
        self.assertNotIn("approval", state)

    def test_same_decision_conflicts_even_on_retry_and_leaves_original_author(self):
        self.start()
        results = self.simultaneous(("chase", "chase"))
        self.assertEqual(sum(f.exception() is None for f in results), 1)
        self.assertEqual(sum(isinstance(f.exception(), Conflict) for f in results), 1)
        state = self.load()
        rows = state["growth"]["answers"]
        self.assertEqual(len(rows), 4)
        self.assertEqual(len({a["by"] for a in rows}), 1)
        self.assertEqual(len(state["growth"]["waiting"]), 4)
        self.meta["rev"] = state["rev"]
        with self.assertRaises(Conflict):
            self.post(self.form("chase", self.two), self.two)
        self.assertEqual(self.load(), state)

    def test_stale_questions_reset_and_approval_never_rebase(self):
        self.start()
        before = self.load()
        form = self.form("chase", self.two)
        for key, value in [
            ("status", "review"),
            ("status", "published"),
            ("simulationOnly", True),
            ("componentHash", "other"),
            ("resetAt", 999),
            ("version", "2.0.0"),
        ]:
            with self.subTest(key=key), self.assertRaises(Conflict):
                workflow.check_revision(before, {**before, "rev": before["rev"] + 1, key: value}, form)
        for change in ({"source": "different"}, {"next": "improve"}, {"interview": {"sessions": []}}):
            after = deepcopy(before)
            after["rev"] += 1
            after["growth"].update(change)
            with self.subTest(change=change), self.assertRaises(Conflict):
                workflow.check_revision(before, after, form)
        self.edit("resetGrowth", why="重学")
        with self.assertRaises(Conflict):
            self.post(form, self.two)

    def test_round_is_atomic_and_users_cannot_answer_for_developers(self):
        self.start()
        before = self.load()
        form = self.form("chase", self.one)
        with self.assertRaises(Forbidden):
            self.post(form, Actor("试用者", "user", (TEAM,)))
        with self.assertRaises(Forbidden):
            self.post(form, Actor("其他人", "developer", ("team-other",)))
        for invalid in (
            {"simulated": True},
            {"fields": {"D": "部分答复"}},
            {"fields": {**form["fields"], "A": " "}},
            {"fields": {**form["fields"], "by": "乙"}},
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.post({**form, **invalid})
        self.assertEqual(self.load(), before)

    def test_simulation_identity_and_approval_cannot_be_overridden(self):
        self.start(lab=True)
        for key, actor in zip(TwoRounds.initial, (self.one, self.two), strict=True):
            self.post(
                {**self.form(key, actor), "by": "其他人", "simulated": False, "status": "approved"}, actor
            )
        self.meta["rev"] = self.load()["rev"]
        self.edit("grow", authorized=True)
        state = self.load()
        self.assertEqual(state["status"], "draft")
        self.assertTrue(state["simulationOnly"])
        self.assertEqual({r["by"] for r in state["growth"]["answers"]}, {"甲", "乙"})
        self.assertTrue(all(r["simulated"] for r in state["growth"]["answers"]))
        self.assertIn("模拟访谈", str(gates.statuses(state)["steps"][4]["missing"]))
        with self.assertRaises(ValueError):
            self.edit("submit", why="不应放行")
