"""Feedback for a rejected batch. No model calls and no sample-specific rules."""

from __future__ import annotations

from copy import deepcopy
from unittest import TestCase

from kowiki.agent import definition
from kowiki.agent.runtime import Run


def decide(name, subject, *refs, **options):
    return {
        "id": name,
        "decision": subject,
        "refs": list(refs),
        "why": "核对登记",
        "value": "人工复查",
        **options,
    }


class UpstreamFeedback(TestCase):
    def setUp(self):
        spec = definition.seal(
            agent_id="inventory",
            edition="1.0.0",
            name="归还",
            goal="复核登记",
            graph={
                "objects": {},
                "relations": [],
                "decisions": {
                    "source": {"label": "核对来源"},
                    "status": {"label": "当前状态", "depends": ["source"]},
                    "release": {"label": "解除占用", "depends": ["status"]},
                    "other": {"label": "独立判断"},
                },
            },
            delivery={},
            ontology={},
            released=True,
        )
        self.run = Run(
            spec, [("登记.csv", "编号\nA1\n".encode())], "本批", pin=spec["digest"]
        )
        self.assertTrue(self.submit({"id": "ticket", "cell": "T1!A2"})["ok"])

    def submit(self, *items):
        return self.run.accept({"tool": "record", "items": list(items)})

    def test_only_missing_branch_is_explained_without_relaxing_or_mutating(self):
        current = decide("final", "release", "ticket")
        before = deepcopy(self.run.ledger.facts)
        failure = self.submit(current)
        self.assertFalse(failure["ok"])
        error = failure["result"]["error"]
        self.assertIn("决策 release 的记录 final", error)
        self.assertLess(error.index("source"), error.index("status"))
        self.assertNotIn("other", error)
        self.assertIn("refs 填上游记录 id", error)
        self.assertEqual(self.run.ledger.facts, before)
        self.assertEqual(current["refs"], ["ticket"])
        self.assertEqual(len(self.run.steps), 2)
        self.assertEqual(self.run.context()["events"][-1]["result"]["error"], error)

    def test_distinguish_committed_candidates_from_rolled_back_records(self):
        self.assertTrue(
            self.submit(
                decide("origin", "source", "ticket"),
                decide("foreign", "status", "origin", scope="别批"),
                decide("unresolved", "status", "ticket", state="pending"),
                decide("unrelated", "other", "ticket"),
            )["ok"]
        )
        status = decide("verified", "status", "origin")
        final = decide("final", "release", "ticket")
        before = deepcopy(self.run.ledger.facts)
        hint = self.submit(final)["result"]["error"]
        self.assertIn("已存 origin", hint)
        for unrelated in ("foreign", "unresolved", "unrelated"):
            self.assertNotIn(unrelated, hint)
        failure = self.submit(status, final)
        self.assertIn("第 2 条", failure["result"]["error"])
        self.assertIn("同批未保存 verified", failure["result"]["error"])
        self.assertIn("整批重提", failure["result"]["error"])
        self.assertEqual(self.run.ledger.facts, before)
        self.assertTrue(
            self.submit(status, {**final, "refs": ["ticket", "verified"]})["ok"]
        )
        self.assertEqual(
            self.run.ledger.facts["final"]["parents"], ["ticket", "verified"]
        )
        self.assertIn(
            "已存 verified",
            self.submit(decide("again", "release", "ticket"))["result"]["error"],
        )

    def test_transitive_evidence_still_works_and_unresolved_stays_unresolved(self):
        answer = self.submit(
            decide("origin", "source", "ticket"),
            decide("checked", "status", "origin"),
            {
                "id": "note",
                "statement": "另行复查",
                "why": "重复登记",
                "refs": ["checked"],
            },
            decide("answer", "release", "note"),
            decide("pending", "release", "ticket", state="pending"),
        )
        self.assertTrue(answer["ok"])
        self.assertEqual(self.run.ledger.facts["answer"]["parents"], ["note"])
        self.assertTrue(self.run.ledger.facts["pending"]["pending"])
        self.assertEqual(len(self.run.steps), 2)
