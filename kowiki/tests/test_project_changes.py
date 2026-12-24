"""Semantic editing stays inside the checked scope and the selected revision."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from kowiki.tasks import reasoning
from kowiki.workspace import deck, model, service
from kowiki.workspace.store import Actor, Store


class Changes(TestCase):
    def setUp(self):
        self.store = Store(Path(self.enterContext(TemporaryDirectory())))
        self.pid = "missing-items"
        self.author = Actor("张", "user", (self.pid,))
        self.reviewer = Actor("黄", "developer", (self.pid,))
        s = model.empty(self.pid, "图书借阅复验")
        for k, scope, kind, val in [
            ("arrange", "C1", "decision", "直接交给申请人"),
            ("alt", "C2", "decision", "其他馆专有"),
            ("items", "C1", "record", 19),
            ("dependent", "C1", "decision", "默认开放领取"),
        ]:
            s["records"][k] = {
                "scope": scope,
                "label": k,
                "kind": kind,
                "value": val,
                "pending": False,
                "verified": True,
                "object": None,
                "parents": ["arrange"] if k == "dependent" else [],
                "logic": "登记资料",
                "evidence": [],
            }
        source = deck.page("one", "现状")
        source["entity"] = "C1"

        def add(pg, key, v, y, **opts):
            deck.add(pg, key, key, v, 50, y, 890, 63, size=18, **opts)

        add(source, "goal", "交给申请人即可。", 50, deps=["dependent"])
        add(source, "count", "已到馆 {{items}} 本。", 180)
        add(source, "manual", "手工备注，请保留。", 290, origin={"type": "manual", "by": "业务人员"})
        add(source, "other", "无需证件。", 400)
        other = deck.page("two", "其他范围")
        other["entity"] = "C2"
        add(other, "secret", "其他馆专有，不能送入模型。", 40, deps=["alt"])
        add(other, "loose", "其他馆自由编辑区域。", 180)
        s["pages"] = [source, other]
        s["messages"] = [{"text": "对话专有"}]
        s["checks"] = {"probes": {"rows": [{"text": "封存答案"}]}}
        s["docs"] = {"hidden@1": {"role": "history"}, "truth@1": {"role": "gold"}}
        self.store.create(s)
        self.edits = [
            self.row("goal", "由登记的代收人领取。"),
            self.row("other", "代收须出示证明。", "代收凭证"),
        ]
        self.prompts = []
        self.enterContext(patch.object(reasoning.assistant, "available", return_value=True))
        self.enterContext(patch.object(reasoning.dsh, "configured", return_value=True))
        self.enterContext(patch.object(reasoning.dsh, "run", side_effect=self.answer))

    def answer(self, prompt, timeout):
        self.prompts.append(prompt)
        return json.dumps({"items": self.edits}, ensure_ascii=False), {
            "model": "fixture",
            "driver": "fixture",
        }

    def row(self, key, after, missing=""):
        return {"token": "one/" + key, "reason": "领取人变化", "after": after, "missing": missing}

    def get(self):
        return self.store.get(self.pid)

    def mutate(self, kind, who=None, **data):
        return service.modify(
            self.store, self.pid, dict(rev=self.get()["rev"], kind=kind, **data), who or self.author
        )

    def analyze(self, mode="premise", **kw):
        self.mutate(
            "analyzeImpact",
            key="arrange",
            change="C1 允许由登记代收人领取，查验凭证",
            mode=mode,
            authorized=True,
            **kw,
        )
        return self.get()["impactPlans"][-1]

    def review(self, p, tokens, actor=None):
        return self.mutate(
            "reviewImpact", actor or self.reviewer, id=p["id"], tokens=tokens, why="独立复核，仅供评审"
        )

    def test_review_across_explicit_and_unbound_paragraphs(self):
        old = self.get()
        plan = self.analyze()
        self.assertEqual(len(self.prompts), 2)
        self.assertIn("独立复核", self.prompts[-1])
        self.assertEqual(plan["dependencies"], ["one/goal"])
        self.assertEqual(plan["excluded"], 2)
        self.assertEqual(self.get()["records"], old["records"])
        self.assertEqual(self.get()["pages"], old["pages"])
        for hidden in ("其他馆专有", "自由编辑区域", "对话专有", "封存答案"):
            self.assertNotIn(hidden, " ".join(self.prompts))
        eligible = ["one/goal", "one/other"]
        with self.assertRaises(ValueError):
            self.review(plan, eligible, self.author)
        with self.assertRaises(ValueError):
            self.review(plan, ["two/secret"])
        state = self.review(plan, eligible)
        prior = model.resolve(old)
        diff = {k for k, v in state["trace"].items() if prior["trace"][k]["value"] != v["value"]}
        self.assertEqual(diff, set(eligible))
        self.assertEqual(state["trace"]["one/count"]["value"], "已到馆 19 本。")
        self.assertIn("待核", state["trace"]["one/other"]["value"])
        self.assertIn(plan["id"], state["trace"]["one/goal"]["path"])
        self.assertTrue(state["facts"]["dependent"]["pending"])
        self.assertNotIn("dependent", state["changeRoots"])
        self.assertEqual(old, self.store.get(self.pid, 1))
        self.assertEqual(old["selection"], self.get()["selection"])
        self.assertTrue(deck.powerpoint(self.get()))
        self.assertEqual(
            model.lineage(self.get(), model.resolve(self.get()))["revisions"][0]["review"]["by"], "黄"
        )
        with self.assertRaises(ValueError):
            self.review(plan, eligible)

    def test_developer_can_review_own_plan_but_must_confirm_the_selected_tokens(self):
        self.author = self.reviewer
        plan = self.analyze()
        self.assertEqual(plan["by"], self.reviewer.name)
        with self.assertRaises(ValueError):
            self.review(plan, ["two/secret"])
        changed = self.review(plan, ["one/goal"])
        self.assertEqual(changed["impactPlans"][-1]["review"]["by"], self.reviewer.name)

    def test_manual_expression_and_new_quantities_are_read_only(self):
        self.edits += [self.row("manual", "由专人复核"), self.row("count", "已到馆 19 本")]
        self.edits[1]["after"] = "新增 6 名代收人"
        p = self.analyze()
        self.assertEqual(sum(bool(v["protect"]) for v in p["items"]), 3)
        for tok in ("one/other", "one/count", "one/manual"):
            with self.assertRaises(ValueError):
                self.review(p, [tok])
        self.review(p, ["one/goal"])
        self.assertEqual(self.get()["impactPlans"][-1]["review"]["tokens"], ["one/goal"])

    def test_explicit_rows_cannot_disappear_and_other_project_is_forbidden(self):
        for wrong in (
            [],
            [{**self.edits[0], "token": "two/secret"}],
            [{**self.edits[0], "after": "{{alt}}"}],
            self.edits + [self.edits[0]],
        ):
            with self.subTest(wrong=wrong):
                with patch.object(self, "edits", wrong), self.assertRaises(ValueError):
                    self.analyze()
                self.assertEqual(self.get()["rev"], 1)
        with self.assertRaises(ValueError):
            self.analyze(ref="truth@1", location="slide:1")
        with self.assertRaises(ValueError):
            self.analyze(ref="hidden@1", location="line:1")
        self.edits = [self.row("goal", "交给申请人即可。")]
        p = self.analyze()
        self.assertEqual(len(p["kept"]), 1)
        original = self.get()
        self.review(p, [])
        self.assertEqual(self.get()["records"], original["records"])

    def test_when_no_evidence_claims_must_be_conditional(self):
        p = self.analyze("constraint")
        self.assertTrue(all(v["after"].startswith("待核") for v in p["items"]))
        self.store.mutate(self.pid, self.get()["rev"], self.author, lambda s, db: "并发修订")
        with self.assertRaises(ValueError):
            self.review(p, ["one/goal"])
        self.review(p, [])
        self.assertEqual(self.get()["impactPlans"][0]["state"], "dismissed")
