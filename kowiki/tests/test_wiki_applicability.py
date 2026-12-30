"""Fictional projects. Exercise the actual authoring, run, adoption and finalization gates."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from functools import partial
from io import BytesIO
from unittest.mock import patch

from pptx import Presentation

from kowiki.agent.authoring.session import InvalidTurn
from kowiki.agent.runtime import Run
from kowiki.agent.wiki import Lookup
from kowiki.builder import harness_changes, service as builder
from kowiki.tests import wiki_fixture as demo
from kowiki.tests.test_wiki_revisions import scripted
from kowiki.workspace import knowledge, project_delivery, service


class WikiCase(unittest.TestCase):
    def setUp(self):
        self.x = demo.Workshop()
        self.addCleanup(self.x.doCleanups)
        self.x.setUp()
        self.store = self.x.store


class TermReview(WikiCase):
    def test_both_learning_steps_retry_a_missing_term_before_confirmation(self):
        original = demo.learn
        for step in ("专家审阅索引", "仅将本次 DORA"):
            with self.subTest(step=step):
                self.x.wiki()
                self.x.runner.prompts.clear()
                attempts = []

                def learn(prompt):
                    answer = original(prompt)
                    if step in prompt:
                        term = "技术合格" if attempts else "技术合格性"
                        attempts.append(term)
                        if "reviews" in answer:
                            answer["reviews"][0]["wikiNeeds"] = {"terms": [term], "fields": []}
                        else:
                            rule = answer["patches"][0]
                            rule["method"] = rule["method"].replace("检测", term)
                            rule["wikiNeeds"]["terms"][-1] = term
                    return answer

                with patch.object(demo, "learn", learn):
                    self.x.build()
                self.assertEqual(attempts, ["技术合格性", "技术合格"])
                self.assertFalse(any("海桐" in p for p in self.x.runner.prompts))
                self.x.approve_definition()
                self.x.edit("trial", scope="试做", consent=True)
                self.x.edit("proof", why="已核验试做")

    def test_unauthorized_runtime_page_cannot_supply_a_team_requirement(self):
        self.x.wiki()
        self.x.runner.prompts.clear()
        self.x.post({**self.x.edition, "op": "wikiAccess", "page": self.x.appendix, "checked": True,
                   "before": "team", "audience": "developers"})
        with self.assertRaisesRegex(InvalidTurn, "检测"):
            self.x.build()
        self.assertFalse(self.x.load().get("ack"))
        self.assertNotIn("海桐", str(self.x.runner.prompts))

    def change_word(self):
        self.x.wiki()
        self.x.build()
        item = next(v for v in self.x.load()["items"].values() if v["kind"] == "method")
        self.x.edit("change", key=item["id"], title=item["title"], editAs="wording",
                  body=item["body"].replace("检测", "检验"), why="统一措辞")
        c = next(iter(self.x.load()["changes"].values()))
        self.assertEqual([v["term"] for v in c["wikiImpact"]["terms"] if v["stale"]], ["检测"])
        return {"key": c["id"], "outcome": "merge", "why": "对照规范已核实"}

    def test_wording_change_binds_the_old_source_term_in_the_same_review(self):
        action = self.change_word()
        original = self.x.load()
        legacy = deepcopy(original)
        affected = legacy["changes"][action["key"]].pop("wikiImpact")
        public = builder._public_cards(legacy)["changes"][action["key"]]
        self.assertEqual(public["wikiImpact"], affected)
        self.assertNotIn("wikiImpact", legacy["changes"][action["key"]])
        with self.assertRaisesRegex(ValueError, "检测"):
            self.x.edit("review", **action)
        terms = [{"original": "客户许可", "term": "客户许可", "wording": "客户许可"},
                 {"original": "检测", "term": "检验", "wording": "检验"}]
        with self.assertRaisesRegex(ValueError, "未查到必查词"):
            self.x.edit("review", wikiTerms=terms, **action)
        self.assertEqual(self.x.load(), original)
        terms[1]["term"] = "检测"
        self.x.edit("review", wikiTerms=terms, **action)
        self.x.release()
        saved = json.loads(self.x.download_agent("agentJson"))["graph"]["decisions"][demo.DECISION]
        self.assertEqual(saved["review"]["wikiNeeds"]["aliases"], {"检测": "检验"})
        self.assertIn("检验", str(saved["functions"]))

    def test_learning_again_preserves_wording_and_terms_together_or_reopens_the_proposal(self):
        action = self.change_word()
        original = self.x.load()["items"]
        terms = [{"original": "客户许可", "term": "客户许可", "wording": "客户许可"},
                 {"original": "检测", "term": "检测", "wording": "检验"}]
        self.x.edit("review", wikiTerms=terms, **action)
        reviewed = self.x.load()
        change = reviewed["changes"][action["key"]]
        decision, method = change["wikiImpact"]["item"], change["item"]
        refreshed = {"items": deepcopy(original)}
        harness_changes.preserve(reviewed, refreshed, self.x.expert)
        self.assertEqual(refreshed["items"][method], change["after"])
        self.assertEqual(refreshed["items"][decision]["review"], reviewed["items"][decision]["review"])
        self.assertEqual(len(reviewed["changes"]), 1)

        updated = {"items": deepcopy(original)}
        updated["items"][decision]["review"]["wikiNeeds"]["terms"] = ["客户许可"]
        harness_changes.preserve(reviewed, updated, self.x.expert)
        self.assertEqual(updated["items"][method], change["before"])
        self.assertEqual(updated["items"][decision]["review"]["wikiNeeds"]["terms"], ["客户许可"])
        pending, = [c for c in reviewed["changes"].values() if c["status"] == "pending"]
        self.assertEqual(pending["rebasedFrom"], action["key"])

    def test_explicit_removal_preserves_the_field_lookup_and_other_terms(self):
        action = self.change_word()
        action["why"] = "检验仅为特定环境的附加要求，按现场环境另查"
        terms = [{"original": "客户许可", "term": "客户许可", "wording": "客户许可"},
                 {"original": "检测", "remove": True}]
        with self.assertRaisesRegex(ValueError, "逐项核对"):
            self.x.edit("review", wikiTerms=[], **action)
        self.x.edit("review", wikiTerms=terms, **action)
        self.x.approve_definition()
        self.x.edit("trial", scope="试做", consent=True)
        self.x.edit("proof", why="核实现场例外")
        item = next(v for v in self.x.load()["items"].values() if v["kind"] == "decision")
        self.assertEqual(item["review"]["wikiNeeds"], {"terms": ["客户许可"], "fields": ["business.site.place"]})


class Applicability(WikiCase):
    def build_project(self, *, extra=None):
        if extra:
            preview = self.x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "示例知识库", "authorized": True,
                                 "analyze": True, "sources": [*demo.manual(), demo.source("园林.txt", extra)]})
            self.x.manual, self.x.appendix, self.other = [d["id"] for d in preview["sources"]]
            self.x.edition = self.x.post({"op": "wikiPublish", "token": preview["token"], "checked": True})
        else:
            self.x.wiki()
        self.x.build()
        self.x.release()
        self.spec = json.loads(self.x.download_agent("agentJson"))

    @property
    def actor(self):
        return self.store.session_actor(self.x.user_session)

    def modify(self, pid, kind, **body):
        return service.modify(self.store, pid, {"kind": kind, "rev": self.store.get(pid)["rev"], **body}, self.actor)

    def supplement(self, pid):
        proposal = self.modify(pid, "chat", model=True, text="按本次补证核算", authorizedFacts=True,
                               supplements=[{"name": "现场证明.txt", "data": demo.encoded(demo.PROOF)}])
        return self.modify(pid, "accept", turn=proposal["messages"][-1]["id"], replace=True)

    def working_draft(self, place):
        pid = self.x.project(demo.INPUT.replace("沿海", place))
        with patch.object(demo, "task", partial(demo.task, check_scope=True)):
            updated = self.supplement(pid)
        self.assertFalse(updated["agentReview"]["pending"])
        self.assertTrue(updated["agentRun"]["incomplete"])
        self.assertEqual(updated["agentRun"]["wikiReview"], ["usable"])
        self.assertEqual(updated["reviewLabel"], "适用范围待确认")
        self.assertFalse(updated["projectDelivery"]["disabled"])
        question, = updated["wikiTrace"]["reviews"]
        self.assertTrue(question["available"])
        self.assertEqual(question["condition"], "环境 · " + place)
        return pid, question

    def final(self, pid, *decisions):
        return self.modify(pid, "finalize", checked=True, wikiDecisions=list(decisions))

    def test_exact_miss_requires_a_local_decision_and_keeps_both_ppt_quantities(self):
        self.build_project()
        for value in ("内陆", "沿海地区", "沿海 地区", "滨海"):
            with self.subTest(value=value):
                pid, q = self.working_draft(value)
                self.assertEqual(q["kind"], "missing")
                self.assertNotIn("海桐", str(self.store.get(pid)))
                with self.assertRaisesRegex(ValueError, "确认本项目"):
                    self.final(pid)
                if value == "内陆":
                    self.assertFalse(q["options"])
                    choice = "none"
                    why = "本次选址无附加要求，已核对手册和现场证明"
                elif value == "滨海":
                    self.assertFalse(q["options"])
                    choice, = [w["ref"] for w in self.store.get(pid)["records"]["usable"]["wikiRefs"]
                               if w["page"] == self.x.appendix]
                    self.assertIn(choice, q["otherRefs"])
                    why = "勘测中的滨海指沿海站点，已核对防腐检测报告"
                else:
                    option, = q["options"]
                    self.assertTrue(option["cited"])
                    self.assertEqual(option["quote"], demo.APPENDIX)
                    choice, why = option["ref"], "沿海地区适用这份沿海附录，已核对检测报告"
                answer = {"id": q["id"], "choice": choice, "why": why}
                for invalid in ({"choice": "fabricated"}, {"why": " "}, {"id": "another-project"}):
                    with self.assertRaises(ValueError):
                        self.final(pid, {**answer, **invalid})
                self.assertTrue(self.final(pid, answer)["projectDelivery"]["current"])
                saved = self.store.get(pid)
                self.assertNotIn("海桐", str(saved))
                reopened = service.state(self.store, saved, self.actor)
                self.assertEqual(reopened["reviewLabel"], "适用范围已确认")
                recorded = reopened["wikiTrace"]["reviews"][0]["confirmed"]
                self.assertEqual((recorded["choice"], recorded["why"]), (choice, why))
                ppt = Presentation(BytesIO(project_delivery.download(self.store, saved)[1]))
                self.assertIn("利旧 4 根，新增 2 根", [t.text for t in ppt.slides[0].shapes if t.has_text_frame])
                detail = next(t.table for t in ppt.slides[3].shapes if t.has_table)
                self.assertEqual([c.text for c in detail.rows[1].cells], ["A站", "4 根", "2 根"])
        other, q = self.working_draft("滨海")
        with self.assertRaisesRegex(ValueError, "重新核对"):
            self.final(other, answer)

    def test_an_inland_site_can_use_the_common_manual_without_citing_the_coastal_exception(self):
        original = demo.learn

        def learn(prompt):
            answer = original(prompt)
            if "仅将本次 DORA" in prompt:
                rule = answer["patches"][0]
                rule["method"] = rule["method"].replace("检测", "技术合格")
                rule["wikiNeeds"]["terms"][-1] = "技术合格"
            return answer

        with patch.object(demo, "learn", learn):
            self.build_project()
        pid, q = self.working_draft("内陆")
        self.assertFalse(q["options"])
        answer = {"id": q["id"], "choice": "none", "why": "已核对手册和本次选址，无额外要求"}
        self.assertTrue(self.final(pid, answer)["projectDelivery"]["current"])
        cited = self.store.get(pid)["records"]["usable"]["wikiRefs"]
        self.assertEqual([w["page"] for w in cited], [self.x.manual])
        other, q = self.working_draft("沿海地区")
        option, = q["options"]
        self.assertFalse(option["cited"])
        with self.assertRaisesRegex(ValueError, "未引用的候选"):
            self.final(other, {"id": q["id"], "choice": option["ref"], "why": "需要先在本判断引用"})

    def test_title_edits_retain_sources_but_cannot_reuse_a_confirmation_from_another_revision(self):
        self.build_project()
        pid, q = self.working_draft("内陆")
        answer = {"id": q["id"], "choice": "none", "why": "已核对现有站点及手册"}
        self.final(pid, answer)
        before = self.store.get(pid)
        with scripted([{"tool": "edit", "changes": [{"token": "p1/head", "text": "电源线改造明细"}]},
                       {"tool": "finish", "message": "仅修改标题。"}]):
            draft = self.modify(pid, "chat", model=True, text="只改标题")
            adopted = self.modify(pid, "accept", turn=draft["messages"][-1]["id"], replace=True)
        self.assertEqual(before["records"], self.store.get(pid)["records"])
        self.assertFalse(any("wiki" in step for step in adopted["agentRun"]["steps"]))
        current, = adopted["wikiTrace"]["reviews"]
        self.assertNotIn("confirmed", current)
        self.assertNotEqual(q["id"], current["id"])
        with self.assertRaisesRegex(ValueError, "重新核对"):
            self.final(pid, answer)
        self.assertTrue(self.final(pid, {**answer, "id": current["id"]})["projectDelivery"]["current"])

    def test_a_miss_cannot_be_confirmed_after_the_search_scope_is_restricted(self):
        self.build_project(extra="园林选种需核实土壤。")
        def incomplete_reader(lock, _query):
            return {"digest": lock["digest"], "hits": []}

        lookup = Lookup(self.spec["wiki"], incomplete_reader)
        self.assertEqual(lookup.query({"query": "内陆", "purpose": "外部宿主未表明授权范围"})["status"], "unavailable")
        pid, q = self.working_draft("内陆")
        self.x.post({**self.x.edition, "op": "wikiAccess", "page": self.other, "checked": True,
                   "before": "team", "audience": "off"})
        view = service.state(self.store, self.store.get(pid), self.actor)
        self.assertTrue(view["wikiTrace"]["gap"])
        self.assertFalse(view["wikiTrace"]["reviews"][0]["available"])
        self.assertTrue(view["projectDelivery"]["disabled"])
        with self.assertRaisesRegex(ValueError, "授权"):
            self.final(pid, {"id": q["id"], "choice": "none", "why": "已核实"})
        self.assertNotIn("finalization", self.store.get(pid))
        restricted = self.x.project(demo.INPUT.replace("沿海", "内陆"))
        with patch.object(demo, "task", partial(demo.task, check_scope=True)):
            result = self.supplement(restricted)
        self.assertFalse(result["wikiTrace"]["reviews"])
        self.assertTrue(result["agentReview"]["pending"])
        with self.assertRaisesRegex(ValueError, "待核"):
            self.final(restricted)

    def test_coincidental_words_never_replace_a_lookup_and_competing_hits_need_review(self):
        self.build_project(extra="沿海园林选种需先检测土壤。")
        self.x.project()
        reader = knowledge.reader(self.store, self.actor, demo.TEAM, False, self.spec["wiki"])
        run = Run(self.spec, [("勘测.csv", demo.INPUT.encode())], "A站", pin=self.spec["digest"], wiki_reader=reader)
        self.assertTrue(run.accept({"tool": "record", "items": [
            {"id": "place", "cell": "T1!D2", "field": "business.site.place"}]})["ok"])

        def search(text):
            return run.accept({"tool": "wiki", "query": text, "purpose": "核实条件"})["result"]["hits"]

        refs = [search(t)[0]["ref"] for t in ("客户许可", "园林")]
        judgment = {"id": "usable", "decision": demo.DECISION, "value": "建议利旧", "why": "试图仅以同词为依据",
                    "refs": ["place"], "wikiRefs": refs, "wikiChecks": [{"review": "missing"}]}
        rejected = run.accept({"tool": "record", "items": [judgment]})
        self.assertFalse(rejected["ok"])
        self.assertIn("business.site.place", str(rejected))
        self.assertEqual(len(search("沿海 园林")), 1)
        self.assertFalse(run.accept({"tool": "record", "items": [judgment]})["ok"])
        self.assertEqual(len(search("沿海")), 2)
        self.assertTrue(run.accept({"tool": "record", "items": [judgment]})["ok"])
        self.assertEqual(run.ledger.facts["usable"]["wikiChecks"][-1]["review"], "multiple")
        pid, q = self.working_draft("沿海")
        self.assertEqual(q["kind"], "multiple")
        self.assertEqual({o["page"] for o in q["options"]}, {self.x.appendix, self.other})
        with self.assertRaises(ValueError):
            self.final(pid)
        with self.assertRaises(ValueError):
            self.final(pid, {"id": q["id"], "choice": "none", "why": "不适用"})
        proper = next(h["ref"] for h in q["options"] if h["page"] == self.x.appendix)
        self.assertTrue(self.final(pid, {"id": q["id"], "choice": proper,
                                         "why": "核对电源线附录，园林资料无关"})["projectDelivery"]["current"])
