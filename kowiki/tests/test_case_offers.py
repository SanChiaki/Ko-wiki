"""A confirmed project is offered by its owner and handled by a developer. Synthetic data only."""

from __future__ import annotations

import base64
import unittest
from io import BytesIO

from pptx import Presentation

from kowiki.builder import repository, service as building
from kowiki.registry import digest
from kowiki.tests import wiki_fixture as demo
from kowiki.workspace import service
from kowiki.workspace.store import Forbidden


class OfferedCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x = x = demo.Workshop()
        cls.addClassCleanup(x.doCleanups)
        x.setUp()
        x.wiki()
        x.build()
        x.release()
        x.edit("fork", version="1.1.0")

    def setUp(self):
        self.pid = self.x.project(name="A站方案 " + self.id().rpartition(".")[2][:30])
        self.actor = self.x.store.session_actor(self.x.user_session)
        proposal = self.modify("chat", model=True, text="按本次补证修改工作稿", authorizedFacts=True,
                               supplements=[{"name": "补证.txt", "data": demo.encoded(demo.PROOF)}])
        self.modify("accept", turn=proposal["messages"][-1]["id"], replace=True)

    def modify(self, kind, **body):
        return service.modify(self.x.store, self.pid, {"kind": kind, "rev": self.x.store.get(self.pid)["rev"], **body}, self.actor)

    @property
    def offer(self):
        return service.state(self.x.store, self.x.store.get(self.pid), self.actor)["projectDelivery"]["offer"]

    def share(self):
        return self.modify("offerCase", share=True, package=self.offer["package"]["digest"])["projectDelivery"]["offer"]["latest"]

    def inbox(self):
        rows = building.get(self.x.store, {"op": "detail", "id": self.x.meta["id"]}, self.x.expert, False)["caseInbox"]
        return [r for r in rows if r["project"]["id"] == self.pid]

    def waiting(self, actor=None):
        """What the home page lists while this project is the newest one offered. The draft is shared by the tests."""
        rows = building.get(self.x.store, {"op": "inbox"}, actor or self.x.expert, False)["drafts"]
        name = self.x.store.get(self.pid)["name"]
        return [i["act"] for r in rows if r["id"] == self.x.meta["id"] for i in r["now"] if i["detail"] == name]

    def read(self, row, name, actor=None):
        return building.download(self.x.store, {**self.x.meta, "what": "caseFile", "key": row["id"], "variant": name},
                                 actor or self.x.expert, False)

    def test_only_a_confirmed_project_with_consent_is_offered(self):
        with self.assertRaisesRegex(ValueError, "先把当前稿件定稿"):
            self.modify("offerCase", share=True, package="")
        offer = self.modify("finalize", checked=True)["projectDelivery"]["offer"]
        self.assertEqual((offer["disabled"], offer["latest"]), ("", None))
        self.assertEqual([(d["name"], d["supplement"]) for d in offer["package"]["inputs"]],
                         [("勘测.csv", False), ("补证.txt", True)])
        self.assertEqual((self.inbox(), self.waiting()), ([], []))
        for body in ({"package": offer["package"]["digest"]}, {"share": True, "package": "0" * 64}):
            with self.subTest(body=body), self.assertRaises(ValueError):
                self.modify("offerCase", **body)
        self.assertEqual(self.share()["status"], "offered")
        self.assertEqual(self.waiting(), ["runtime"])
        self.assertEqual(self.waiting(self.actor), [])
        row, = self.inbox()
        self.assertEqual((row["actor"], row["scope"], row["agent"]["version"], row["wiki"], row["written"]["by"]),
                         (self.actor.name, "A站", "1.0.0", 1, "agent"))
        with self.assertRaisesRegex(ValueError, "等待开发者"):
            self.share()

    def test_the_shared_bytes_are_the_confirmed_ones(self):
        raw = service.download(self.x.store, self.x.store.get(self.pid), self.actor, {"what": "pptx"})[1]
        deck = Presentation(BytesIO(raw))
        next(s for s in deck.slides[0].shapes if s.name == "kw:p1/head").text_frame.paragraphs[0].runs[0].text = "客户版标题"
        out = BytesIO()
        deck.save(out)
        view = self.modify("officeReturn", name="客户改稿.pptx", base64=base64.b64encode(out.getvalue()).decode())
        self.modify("finalize", checked=True, returned=view["projectDelivery"]["returned"]["id"])
        self.share()
        # A new deliverable afterwards does not change what was agreed.
        self.modify("finalize", checked=True)
        row, = self.inbox()
        self.assertEqual((row["output"]["name"], row["written"]["office"]["changed"]), ("客户改稿.pptx", 1))
        self.assertEqual(self.read(row, "output"), ("客户改稿.pptx", out.getvalue()))
        self.assertEqual(self.read(row, row["inputs"][0]["sha"]), ("勘测.csv", demo.INPUT.encode()))
        with self.assertRaises(ValueError):
            self.read(row, "0" * 64)
        with self.assertRaises(Forbidden):
            self.read(row, "output", self.actor)
        self.assertFalse(self.offer["latest"]["current"])
        # Offering the new deliverable replaces the earlier consent.
        self.share()
        self.assertEqual([r["output"]["name"] for r in self.inbox()], [self.x.store.get(self.pid)["name"] + "-定稿.pptx"])

    def draft(self):
        with self.x.store.connection() as db:
            return repository.load(db, self.x.meta["id"], self.x.expert, False)

    def test_a_received_case_joins_the_draft_and_leaves_acceptance(self):
        self.modify("finalize", checked=True)
        key, name = self.share()["id"], self.x.store.get(self.pid)["name"]
        final = service.download(self.x.store, self.x.store.get(self.pid), self.actor, {"what": "finalPptx"})[1]
        before, kept = self.draft(), self.x.store.get(self.pid)
        self.x.edit("receiveCase", key=key)
        after = self.draft()
        for part in ("items", "growth", "studies", "changes"):
            self.assertEqual(before.get(part), after.get(part), part)
        case = after["addedCases"][-1]
        docs = [after["docs"][k] for k in case["docs"]]
        self.assertEqual([(d["use"], d["name"]) for d in docs],
                         [("pastIn", "勘测.csv"), ("pastIn", "补证.txt"), ("pastOut", name + "-定稿.pptx")])
        self.assertEqual(docs[-1]["sha"], digest(final))
        self.assertEqual((case["case"], case["origin"]["project"]["id"], case["origin"]["consent"]["actor"]),
                         (name, self.pid, self.actor.name))
        self.assertIn("不能当作独立证据", case["origin"]["label"])
        # The project keeps its deliverable. Consent has been used and cannot be taken back.
        self.assertEqual(self.x.store.get(self.pid)["finalization"], kept["finalization"])
        self.assertEqual(self.offer["latest"]["status"], "received")
        self.assertIn("已被接收", self.offer["disabled"])
        self.assertEqual((self.inbox(), self.waiting()), ([], []))
        with self.assertRaisesRegex(ValueError, "已有处理结果"):
            self.modify("withdrawCase", key=key)
        with self.assertRaisesRegex(ValueError, "已有处理结果"):
            self.x.edit("receiveCase", key=key)
        # Neither its name nor its files can serve as an independent acceptance project.
        for body in ({"case": name, "data": demo.encoded("站点,需求\nZ站,3")}, {"case": "另一个名字", "data": demo.encoded(demo.INPUT)}):
            with self.subTest(case=body["case"]), self.assertRaises(ValueError):
                self.x.edit("upload", name="独立.csv", use="blind", scope="Z", edition="v1", **body)

    def test_an_acceptance_project_is_never_received(self):
        self.modify("finalize", checked=True)
        key, name = self.share()["id"], self.x.store.get(self.pid)["name"]
        self.x.edit("upload", name="独立.csv", use="blind", case=name, scope=name, edition="v1",
                    data=demo.encoded("站点,需求\nZ站,3"))
        try:
            for case in (None, "换个名字"):
                with self.subTest(case=case), self.assertRaisesRegex(ValueError, "独立验收"):
                    self.x.edit("receiveCase", key=key, case=case)
            # A refused case leaves the offer open and the draft unchanged.
            self.assertEqual([r["id"] for r in self.inbox()], [key])
        finally:
            blind = next(k for k, d in self.draft()["docs"].items() if d["use"] == "blind")
            self.x.edit("retire", key=blind, why="测试结束")

    def test_withdrawn_or_declined_offers_leave_the_inbox(self):
        self.modify("finalize", checked=True)
        key = self.share()["id"]
        final = self.x.store.get(self.pid)["finalization"]
        self.assertEqual(self.modify("withdrawCase", key=key)["projectDelivery"]["offer"]["latest"]["status"], "withdrawn")
        self.assertEqual(self.x.store.get(self.pid)["finalization"], final)
        self.assertEqual(self.inbox(), [])
        with self.assertRaisesRegex(ValueError, "已有处理结果"):
            self.x.edit("declineCase", key=key, why="重复")
        key = self.share()["id"]
        with self.assertRaises(ValueError):
            self.x.edit("declineCase", key=key, why=" ")
        self.x.edit("declineCase", key=key, why="已有同类案例")
        self.assertEqual([self.offer["latest"][k] for k in ("status", "reason")], ["declined", "已有同类案例"])
        self.assertEqual(self.offer["disabled"], "")
        with self.assertRaisesRegex(ValueError, "已有处理结果"):
            self.modify("withdrawCase", key=key)


if __name__ == "__main__":
    unittest.main()
