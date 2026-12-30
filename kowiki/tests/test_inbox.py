"""Every missing release item is in the inbox, and it leaves once the cause is settled."""

import unittest

from kowiki.builder import gates, inbox, runs, service
from kowiki.tests import wiki_fixture as fixture
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_recheck import Recheck


class Inbox(fixture.Workshop):
    signed_trial, signed_draft = Recheck.signed_trial, Recheck.signed_draft
    sign, reword, rerun, state = Recheck.sign, Recheck.reword, Recheck.rerun, Recheck.state

    def listed(self, actor=None):
        rows = service.get(self.store, {"op": "inbox"}, actor or self.expert, False)["drafts"]
        return next((r for r in rows if r["id"] == self.meta["id"]), None)

    def covered(self):
        """Compare the inbox with the release checks themselves, item by item."""
        row = self.listed()
        items = [i for i in row["now"] + row["later"]]
        shown = [t for i in items for t in (i["title"], *i["detail"].split("；"))]
        for step in gates.statuses(self.load())["steps"]:
            for text in step["missing"]:
                self.assertIn(text, shown, f"{step['title']} 的缺项没有出现在待办里")
        self.assertTrue(row["now"], "有缺项时至少有一件现在能做的事")
        return row

    def acts(self):
        return [i["act"] for i in self.covered()["now"]]

    def test_every_missing_item_is_listed_until_the_release(self):
        self.wiki()
        self.build()
        self.assertEqual(self.acts(), ["k-confirm"])
        self.approve_definition()
        self.assertEqual([(i["act"], i["arg"]) for i in self.covered()["now"]], [("workPane", "verify")])
        self.edit("trial", scope="合成试做", consent=True)
        self.assertEqual(self.acts(), ["proof"])
        self.edit("proof", why="检查演示稿的判断与来源")
        self.assertEqual(self.acts(), ["exam"])
        self.assessment_inputs()
        self.assertEqual(self.acts(), ["validate"])
        self.audit("validate", scope="V", independent=True, consent=True)
        self.assertEqual(self.acts(), ["signSheet"])
        self.sign()
        self.assertEqual(self.covered()["now"][0]["title"], "请提交定稿")
        base_rev = self.load()["rev"]
        self.edit("submit", why="固定合成版本")
        self.assertEqual(self.covered()["now"][0]["title"], "请审核适用范围和脱敏情况")
        self.audit("approve", checked=True, why="仅限合成验证")
        self.assertEqual(self.covered()["now"][0]["title"], "审核已通过，请确认发布给团队")
        self.post({**self.meta, "op": "publish", "version": "1.0.0", "team": fixture.TEAM, "why": "合成发布"}, self.publisher)
        self.assertGreater(self.load()["rev"], base_rev)
        self.assertIsNone(self.listed())

    def test_a_deck_without_page_images_says_so_instead_of_asking_for_a_signature(self):
        self.signed_trial()
        self.assessment_inputs()
        self.audit("validate", scope="V", independent=True, consent=True, deliveryMode="autonomous")
        self.assertEqual(self.state()["recheck"]["next"], "images")
        first = self.covered()["now"][0]
        self.assertEqual((first["title"], first["act"]), ("独立验收还缺成品页图", "validate"))

    def test_an_edit_becomes_one_item_that_covers_the_whole_rerun(self):
        self.signed_draft()
        key = next(k for k, v in self.load()["items"].items() if v["kind"] == "action")
        self.edit("change", key=key, editAs="wording", title="核实", body="核定可以利旧的数量", why="说清楚")
        self.assertEqual(self.acts()[0], "reviews")
        change = next(k for k, c in self.load()["changes"].items() if c["status"] == "pending")
        self.edit("review", key=change, outcome="merge", why="同意")
        row = self.covered()
        self.assertEqual([i["act"] for i in row["now"]], ["recheck"])
        self.assertIn("本版或对照已变化，需重新验收", row["now"][0]["detail"])
        self.rerun()
        self.assertEqual(self.acts(), ["recheckExam"])
        self.edit("recheck", stage="validate", consent=True)
        self.assertEqual(self.acts(), ["signSheet"])

    def test_a_rerun_someone_else_was_given_stays_theirs(self):
        self.signed_draft()
        account(self.store, self.assessor.name, "developer", [fixture.TEAM])
        self.reword()
        self.edit("assign", key="validation", name=self.assessor.name, why="请负责验收")
        # The edit is still anyone's to rerun. The acceptance after it is not folded into that item.
        row = self.covered()
        self.assertEqual([(i["act"], i.get("owner")) for i in row["now"]], [("recheck", None)])
        later = next(i for i in row["later"] if i["title"] == "本版或对照已变化，需重新验收")
        self.assertEqual(later["owner"], self.assessor.name)
        self.rerun()
        for act in ("recheckExam", "signSheet"):
            if act == "signSheet":
                self.edit("recheck", stage="validate", consent=True)
            with self.subTest(act):
                self.assertEqual([(i["act"], i.get("owner")) for i in self.covered()["now"]], [(act, self.assessor.name)])
                self.assertEqual([(i["act"], i.get("owner")) for i in self.listed(self.assessor)["now"]], [(act, None)])

    def test_work_outside_the_release_checks_is_listed_too(self):
        self.wiki()
        self.build()
        self.release()
        self.assertIsNone(self.listed())
        with self.store.connection(write=True) as db:
            s = self.load()
            db.execute("INSERT INTO agent_feedback VALUES(?,?,?,?,?,?,?,?,?,?,?,?,NULL,NULL)",
                       ("feedback-1", s["id"], s["team"], s["lab"], "1.0.0", "project-1", 1, "2026-01-01T00:00:00+00:00",
                        "请确认环境限制", None, None, "method"))
        self.assertEqual([(i["act"], i["detail"]) for i in self.listed()["now"]], [("runtime", "请确认环境限制")])

    def test_assigned_work_is_kept_apart_and_users_see_no_drafts(self):
        self.signed_trial()
        account(self.store, self.assessor.name, "developer", [fixture.TEAM])
        self.edit("assign", key="validation", name=self.assessor.name, why="请准备独立项目")
        item = self.covered()["now"][0]
        self.assertEqual(item["owner"], self.assessor.name)
        self.assertNotIn("owner", self.listed(self.assessor)["now"][0])
        user = self.store.session_actor(self.user_session)
        self.assertEqual(service.get(self.store, {"op": "inbox"}, user, False), {"drafts": []})

    def held(self):
        """Which of the three signatures still count for the current draft."""
        s = self.load()
        return gates.prepared(s), s.get("proof", {}).get("id") == (runs.trial_now(s) or {}).get("id"), gates.ready(s)

    def handed(self, act, arg):
        """The item is listed for whoever holds the definition, and opens at the same place for both."""
        account(self.store, self.assessor.name, "developer", [fixture.TEAM])
        self.assertEqual([(i["act"], i["arg"], i.get("owner")) for i in self.covered()["now"][:1]], [(act, arg, None)])
        self.edit("assign", key="definition", name=self.assessor.name, why="请逐条核对")
        for actor, owner in ((self.expert, self.assessor.name), (self.assessor, None)):
            self.assertIn((act, arg, owner), [(i["act"], i["arg"], i.get("owner")) for i in self.listed(actor)["now"]])

    def test_a_new_knowledge_edition_ends_every_signature_until_its_rows_are_settled(self):
        self.signed_draft()
        self.assertEqual(self.held(), (True, True, True))
        preview = self.post({"op": "wikiPreview", "team": fixture.TEAM, "name": "线缆知识库", "authorized": True,
                             "analyze": True, "base": self.edition["digest"], "keep": [], "sources": [
                                 fixture.source("手册.txt", fixture.RULE + "\n第9条 拆下的线缆须留存记录。"),
                                 fixture.source("附录.txt", fixture.APPENDIX)]})
        newer = self.post({"op": "wikiPublish", "token": preview["token"], "checked": True})
        self.assertEqual(self.held(), (True, True, True))
        self.assertIn("知识 K2 已发布，请决定是否换用", [i["title"] for i in self.listed()["now"]])
        self.edit("rebaseWiki", digest=newer["digest"], sources=[preview["sources"][0]["id"]], authorized=True)
        self.assertEqual(self.held(), (False, False, False))
        self.assertNotIn("知识 K2 已发布，请决定是否换用", [i["title"] for i in self.listed()["now"]])
        self.handed("library", "edition")
        with self.assertRaisesRegex(ValueError, "处变化"):
            self.approve_definition()
        rows = [r["id"] for r in self.state()["wikiRebase"]["rows"]]
        self.edit("settleWiki", rows=rows, outcome="keep", why="已对照新版", confirmed=True)
        self.assertEqual(self.held(), (False, False, False))
        # What remains is the one confirmation of everything that changed, and the rerun after it.
        self.assertEqual([(i["act"], i["arg"]) for i in self.covered()["now"]], [("recheck", "")])
        self.assertIn("知识库版本", [c["title"] for c in self.state()["recheck"]["changes"]])
        self.rerun()
        self.assertTrue(gates.prepared(self.load()))
        self.assertFalse(gates.ready(self.load()))

    def test_an_added_project_is_listed_until_it_is_compared_or_withdrawn(self):
        self.signed_draft()
        self.edit("addCase", case="B", edition="v1", authorized=True,
                  inputs=[{"name": "清单B.csv", "data": fixture.encoded("站点,需求根数,现有根数,环境\nB站,7,2,沿海\n")}],
                  outputs=[{"name": "成品B.pptx", "data": fixture.encoded(fixture.reference(True, fixture.PARTS))}])
        case, = self.state()["addedCases"]
        # Nothing in the definition changed, so what was signed still holds. The release waits for the comparison.
        self.assertEqual(self.held(), (True, True, True))
        self.handed("library", "case/" + case["id"])
        with self.assertRaisesRegex(ValueError, "还没有对照完"):
            self.edit("submit", why="固定合成版本")
        self.edit("dropCase", key=case["id"], why="登记错了")
        self.assertEqual(self.held(), (True, True, True))
        self.assertNotIn("library", [i["act"] for i in self.covered()["now"]])

    def test_another_line_can_register_its_own_work(self):
        self.signed_draft()
        inbox.SOURCES.append(lambda db, s, actor: [inbox.todo("合成待办", "library")])
        self.addCleanup(inbox.SOURCES.pop)
        self.assertIn("合成待办", [i["title"] for i in self.listed()["now"]])


def load_tests(loader, _tests, _pattern):
    """The fixture carries tests of its own. Run only the ones defined here."""
    return unittest.TestSuite(Inbox(name) for name in vars(Inbox) if name.startswith("test_"))
