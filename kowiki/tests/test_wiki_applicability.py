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

    def test_term_only_change_uses_the_normal_review_without_rewriting_the_method(self):
        x = self.x
        x.wiki()
        x.build()
        x.approve_definition()
        old = x.load()
        card = next(c for c in old["items"].values() if c["kind"] == "method")
        published = builder._public_cards(old)["items"][card["id"]]
        terms = [{"original": t["term"], "term": t["term"], "wording": t["wording"]}
                 for t in published["wikiImpact"]["terms"]]
        action = {"key": card["id"], "why": "只核对手册原词", "editAs": "wikiTerms"}
        with self.assertRaisesRegex(ValueError, "先修改"):
            x.edit("change", wikiTerms=terms, **action)
        with self.assertRaisesRegex(ValueError, "未查到必查词"):
            x.edit("change", wikiTerms=[terms[0], {**terms[1], "term": "未经登记的术语"}], **action)
        with self.assertRaisesRegex(ValueError, "不能同时改动"):
            x.edit("change", wikiTerms=terms, body="改逻辑", **action)
        self.assertEqual(old, x.load())
        terms[1]["term"] = "防腐检测"
        x.edit("change", wikiTerms=terms, **action)
        pending = x.load()
        self.assertEqual(old["items"], pending["items"])
        self.assertNotIn("ack", pending)
        change, = pending["changes"].values()
        self.assertEqual(change["status"], "pending")
        self.assertEqual(change["proposedTerms"], terms)
        merge = {"key": change["id"], "outcome": "merge", "why": "原文确为防腐检测"}
        with self.assertRaisesRegex(ValueError, "提案已变化"):
            x.edit("review", wikiTerms=[terms[0], {"original": "检测", "remove": True}], **merge)
        x.audit("review", **merge)
        updated = x.load()
        self.assertEqual(card, updated["items"][card["id"]])
        item = change["wikiImpact"]["item"]
        rule = updated["items"][item]["review"]["wikiNeeds"]
        self.assertEqual(rule, {"terms": ["客户许可", "防腐检测"], "fields": ["business.site.place"],
                                "aliases": {"防腐检测": "检测"}})
        refreshed = {"items": deepcopy(old["items"])}
        harness_changes.preserve(updated, refreshed, x.expert)
        self.assertEqual(refreshed["items"], updated["items"])
        newer = {"items": deepcopy(old["items"])}
        method = newer["items"][card["id"]]
        method["body"] += "按站点分别报告。"
        harness_changes.preserve(updated, newer, x.expert)
        reopened, = [c for c in updated["changes"].values() if c["status"] == "pending"]
        self.assertEqual(reopened["after"], method)
        self.assertIn("必查词", reopened["why"])
        x.release()
        agent = json.loads(x.download_agent("agentJson"))
        self.assertEqual(agent["graph"]["decisions"][demo.DECISION]["review"]["wikiNeeds"], rule)


class ReleaseApplicability(WikiCase):
    def setUp(self):
        super().setUp()
        self.enterContext(patch.object(demo, "task", partial(demo.task, check_scope=True)))
        self.x.wiki()

    def trial(self, place):
        self.x.build(place)
        self.x.approve_definition()
        self.x.edit("trial", scope="合成试做", consent=True)
        return self.x.load()["attempts"][-1]

    def get(self, op, actor, **args):
        return builder.get(self.store, {"op": op, "id": self.x.meta["id"], **args}, actor, False)

    def answer(self, view):
        q, = view["wikiTrace"]["reviews"]
        self.assertTrue(q["available"])
        self.assertTrue(q["pending"])
        self.assertEqual((q["condition"], q["kind"]), ("环境 · 内陆", "missing"))
        return {"id": q["id"], "choice": "none", "why": "本案例无环境附加条款，仍须补证"}

    def validate(self, **args):
        self.x.audit("validate", scope="V", independent=True, consent=True, **args)
        return self.x.latest()

    @staticmethod
    def support(report):
        return {k: {"hash": v["hash"], "checked": True, "reason": "缺证明应保留待核"}
                for k, v in report["sourceReview"].items()}

    def publish(self):
        self.assertTrue(self.x.load()["validation"]["passed"], self.x.latest()["delivery"]["blockers"])
        demo.base.publish(self.x)
        package = self.x.download_agent("agentJson").decode()
        for private in ("内陆", "本案例无环境附加条款", "wikiDecisions", "scopeReceipt"):
            self.assertNotIn(private, package)

    def test_trial_can_confirm_a_strict_miss_without_promoting_the_pending_judgment(self):
        trial = self.trial("内陆")
        answer = self.answer(self.get("attempt", self.x.expert, key=trial["id"]))
        with self.assertRaisesRegex(ValueError, "适用范围"):
            self.x.edit("proof", why="未确认范围")
        with self.assertRaisesRegex(ValueError, "重新核对"):
            self.x.edit("proof", why="确认", wikiDecisions=[{**answer, "id": "另一稿"}])
        self.x.edit("proof", why="检查试做", wikiDecisions=[answer])
        self.assertEqual(self.x.load()["proof"]["wikiDecisions"][0]["why"], answer["why"])
        self.x.assessment_inputs()
        report = self.validate()
        self.validate(validation=report["id"], support=self.support(report))
        self.publish()
        pid = self.x.project(demo.INPUT.replace("沿海", "内陆"))
        actor = self.store.session_actor(self.x.user_session)
        project = self.store.get(pid)
        q, = service.state(self.store, project, actor)["wikiTrace"]["reviews"]
        self.assertTrue(q["pending"])
        with self.assertRaisesRegex(ValueError, "待核"):
            service.modify(self.store, pid, {"kind": "finalize", "rev": project["rev"], "checked": True,
                           "wikiDecisions": [{**answer, "id": q["id"]}]}, actor)

    def test_independent_case_can_confirm_a_strict_miss_only_on_the_frozen_delivery(self):
        self.trial("沿海")
        self.x.edit("proof", why="检查试做")
        self.x.assessment_inputs("内陆")
        report = self.validate()
        calls = len([p for p in self.x.runner.prompts if demo.base.MARK in p])
        self.assertIn("适用范围", str(report["delivery"]["blockers"]))
        self.assertFalse(self.x.load()["validation"]["passed"])
        answer = self.answer(self.get("reportReview", self.x.assessor, key=report["id"]))
        votes = self.support(report)
        with self.assertRaises(ValueError):
            self.x.audit("attest", checked=True, why="未复核适用范围")
        with self.assertRaises(ValueError):
            self.validate(wikiDecisions=[answer])
        with self.assertRaises(ValueError):
            self.validate(validation=report["id"], support=votes, wikiDecisions=[{**answer, "id": "另一稿"}])
        # A source signature alone is not an applicability choice.
        supported = self.validate(validation=report["id"], support=votes)
        self.assertFalse(self.x.load()["validation"]["passed"])
        self.assertIn("适用范围", str(supported["delivery"]["blockers"]))
        with self.assertRaisesRegex(ValueError, "最新"):
            self.validate(validation=report["id"], support=votes, wikiDecisions=[answer])
        result = self.validate(validation=supported["id"], wikiDecisions=[answer])
        self.assertEqual(result["wikiDecisions"][0]["why"], answer["why"])
        self.assertEqual(calls, len([p for p in self.x.runner.prompts if demo.base.MARK in p]))
        self.assertNotIn("内陆", str(self.get("detail", self.x.expert)))
        self.publish()

    def test_explicitly_partial_submissions_are_never_eligible_for_scope_confirmation(self):
        original = demo.task

        def partial_draft(data):
            msg = original(data)
            if msg["tool"] == "finish":
                msg.update(incomplete=True, message="缺少一页交付内容")
            return msg

        with patch.object(demo, "task", partial_draft):
            trial = self.trial("内陆")
        self.assertTrue(trial["agentRun"]["incomplete"])
        self.assertNotIn("wikiReview", trial["agentRun"])
        self.assertFalse(self.get("detail", self.x.expert)["gates"]["canConfirmTrial"])
        with self.assertRaisesRegex(ValueError, "防错检查"):
            self.x.edit("proof", why="工作稿")
        self.x.edit("trial", scope="再次试做", consent=True)
        latest = self.x.load()["attempts"][-1]
        answer = self.answer(self.get("attempt", self.x.expert, key=latest["id"]))
        self.x.edit("proof", why="补全交付内容", wikiDecisions=[answer])
        self.x.assessment_inputs("内陆")
        with patch.object(demo, "task", partial_draft), self.assertRaisesRegex(ValueError, "独立交付未完成"):
            self.validate()
        self.assertFalse(self.x.load().get("validation"))

    def test_confirming_the_range_cannot_override_a_failed_critical_pending_check(self):
        self.trial("沿海")
        self.x.edit("proof", why="检查试做")
        self.x.assessment_inputs("内陆")
        original = demo.task

        def premature_decision(data):
            msg = original(data)
            if msg["tool"] == "record" and "decision" in msg["items"][0]:
                msg["items"][0].update(state="proposal", value="5", why="未提供许可仍直接判断")
            if msg["tool"] == "draft":
                msg["pages"][0]["items"][1]["text"] = "利旧 {{waiting}} 根"
            return msg

        with patch.object(demo, "task", premature_decision):
            report = self.validate()
        q, = self.get("reportReview", self.x.assessor, key=report["id"])["wikiTrace"]["reviews"]
        self.assertFalse(q["pending"])
        result = self.validate(validation=report["id"], wikiDecisions=[
            {"id": q["id"], "choice": "none", "why": "无环境例外，客户许可仍缺"}])
        self.assertTrue(result["wikiDecisions"])
        self.assertFalse(self.x.load()["validation"]["passed"])
        critical, = [r for r in result["delivery"]["elements"]["rows"] if r["op"] == "pending"]
        self.assertFalse(critical["pass"])
        with self.assertRaises(ValueError):
            self.x.audit("attest", checked=True, why="关键项没有通过")

    def test_recheck_full_search_rights_at_trial_assessment_and_release(self):
        x = self.x
        preview = x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "合成规范", "authorized": True,
                          "analyze": True, "sources": [*demo.manual(), demo.source("其他.txt", "园林选种需考虑土壤")]})
        x.manual, x.appendix, other = [d["id"] for d in preview["sources"]]
        x.edition = x.post({"op": "wikiPublish", "token": preview["token"], "checked": True})

        def restrict(flag):
            x.post({**x.edition, "op": "wikiAccess", "page": other, "checked": True,
                    "before": "team" if flag else "off", "audience": "off" if flag else "team"})

        trial = self.trial("内陆")
        answer = self.answer(self.get("attempt", x.expert, key=trial["id"]))
        restrict(True)
        self.assertTrue(self.get("attempt", x.expert, key=trial["id"])["wikiTrace"]["gap"])
        with self.assertRaisesRegex(ValueError, "授权"):
            x.edit("proof", why="已撤权", wikiDecisions=[answer])
        restrict(False)
        x.edit("proof", why="原文和权限正常", wikiDecisions=[answer])
        x.assessment_inputs("内陆")
        report = self.validate()
        independent = self.answer(self.get("reportReview", x.assessor, key=report["id"]))
        args = {"validation": report["id"], "support": self.support(report)}
        with self.assertRaisesRegex(ValueError, "重新核对"):
            self.validate(**args, wikiDecisions=[answer])
        restrict(True)
        with self.assertRaisesRegex(ValueError, "授权"):
            self.validate(**args, wikiDecisions=[independent])
        restrict(False)
        self.validate(**args, wikiDecisions=[independent])
        self.assertTrue(x.load()["validation"]["passed"])
        x.audit("attest", checked=True, why="确认独立项目")
        x.edit("submit", why="仅测试流程")
        x.audit("approve", checked=True, why="合成审批")
        restrict(True)
        with self.assertRaisesRegex(ValueError, "授权"):
            x.audit("publish", team=demo.TEAM, version=x.load()["version"], actor=x.publisher, why="授权已变化")
        self.assertEqual(x.load()["status"], "approved")
        restrict(False)
        x.audit("publish", team=demo.TEAM, version=x.load()["version"], actor=x.publisher, why="完整授权")
        self.assertEqual(x.load()["status"], "published")


class Applicability(WikiCase):
    def build_project(self, *, extra=None, choose=None):
        if extra:
            preview = self.x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "示例知识库", "authorized": True,
                                 "analyze": True, "sources": [*demo.manual(), demo.source("园林.txt", extra)]})
            self.x.manual, self.x.appendix, self.other = [d["id"] for d in preview["sources"]]
            self.x.edition = self.x.post({"op": "wikiPublish", "token": preview["token"], "checked": True})
        else:
            self.x.wiki()
        self.x.build()
        self.x.release(choose)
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
        self.assertEqual(current["previous"], {"choice": answer["choice"], "why": answer["why"]})
        self.assertNotEqual(q["id"], current["id"])
        with self.assertRaisesRegex(ValueError, "重新核对"):
            self.final(pid, answer)
        self.assertTrue(self.final(pid, {**answer, "id": current["id"]})["projectDelivery"]["current"])
        self.modify(pid, "deck", op="edit", page="p1", item="head", props={"text": "手工核对后的方案标题"})
        manual = self.modify(pid, "agentCheck")
        suggestion, = manual["wikiTrace"]["reviews"]
        self.assertEqual(suggestion["previous"], current["previous"])
        self.assertNotIn("confirmed", suggestion)
        other = knowledge.trace(self.store, self.x.assessor, self.store.get(pid))
        self.assertNotIn("previous", other["reviews"][0])
        self.assertNotEqual(current["id"], suggestion["id"])
        self.final(pid, {**answer, "id": suggestion["id"]})
        with scripted([{"tool": "edit", "changes": [{"token": "p1/reason", "text": "需要重新确认客户许可"}]},
                       {"tool": "finish", "message": "修改依据。"}]):
            draft = self.modify(pid, "chat", model=True, text="修改判断依据")
            changed = self.modify(pid, "accept", turn=draft["messages"][-1]["id"], replace=True)
        self.assertNotIn("previous", changed["wikiTrace"]["reviews"][0])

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
        def cable_only(op, key, actor):
            view = builder.get(self.store, {"op": op, "id": self.x.meta["id"], "key": key}, actor, False)
            q, = view["wikiTrace"]["reviews"]
            self.assertEqual(q["kind"], "multiple")
            self.assertTrue(q["pending"])
            choice, = [h["ref"] for h in q["options"] if h["page"] == self.x.appendix and h["cited"]]
            return {"wikiDecisions": [{"id": q["id"], "choice": choice, "why": "线缆附录适用，园林资料不适用"}]}

        self.build_project(extra="沿海园林选种需先检测土壤。", choose=cable_only)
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
        self.assertIn("单独按完整取值再查一次", str(rejected))
        self.assertEqual(len(search("沿海 防腐检测")), 1)
        combined = run.accept({"tool": "record", "items": [judgment]})
        self.assertFalse(combined["ok"])
        self.assertIn("单独按完整取值再查一次", str(combined))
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
