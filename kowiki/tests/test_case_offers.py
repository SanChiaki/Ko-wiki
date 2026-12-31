"""A confirmed project is offered by its owner and handled by a developer. Synthetic data only."""

from __future__ import annotations

import base64
import unittest
from io import BytesIO

from pptx import Presentation

from kowiki.builder import materials, repository, service as building
from kowiki.registry import digest
from kowiki.tests import test_acceptance as exam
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

    def office(self, **texts):
        """Return the current draft with other wording and confirm that file, with a reason for every contradiction."""
        deck = Presentation(BytesIO(service.download(self.x.store, self.x.store.get(self.pid), self.actor, {"what": "pptx"})[1]))
        for shape in deck.slides[0].shapes:
            if text := texts.get(shape.name.removeprefix("kw:p1/")):
                shape.text_frame.paragraphs[0].runs[0].text = text
        out = BytesIO()
        deck.save(out)
        returned = self.modify("officeReturn", name="客户改稿.pptx",
                               base64=base64.b64encode(out.getvalue()).decode())["projectDelivery"]["returned"]
        self.modify("finalize", checked=True, returned=returned["id"],
                    figures=[{"id": c["id"], "why": "客户要求多备 1 根"} for c in returned["conflicts"]])
        return out.getvalue()

    def test_consent_can_be_taken_back_after_the_draft_was_edited(self):
        self.modify("finalize", checked=True)
        self.assertEqual(self.waiting(), [])
        key = self.share()["id"]
        row, = self.inbox()
        self.modify("deck", op="edit", page="p1", item="head", props={"text": "定稿之后的标题"})
        view = service.state(self.x.store, self.x.store.get(self.pid), self.actor)["projectDelivery"]
        self.assertFalse(view["current"])
        # Nothing new can be offered, while the earlier consent still stands and names its file.
        self.assertEqual((view["offer"]["package"], view["offer"]["disabled"]), (None, "请先把当前稿件定稿"))
        self.assertEqual([view["offer"]["latest"][k] for k in ("id", "status", "file", "current")],
                         [key, "offered", row["output"]["name"], False])
        self.assertEqual(([r["id"] for r in self.inbox()], self.waiting()), ([key], ["runtime"]))
        self.modify("withdrawCase", key=key)
        self.assertEqual((self.offer["latest"]["status"], self.inbox(), self.waiting()), ("withdrawn", [], []))
        # A page the developer left open can neither read nor receive it any more.
        for use in (lambda: self.read(row, "output"), lambda: self.read(row, row["inputs"][0]["sha"]),
                    lambda: self.x.edit("receiveCase", key=key)):
            with self.assertRaisesRegex(ValueError, "已有处理结果"):
                use()

    def test_a_received_project_cannot_be_held_out_under_either_name(self):
        self.office(note="利旧 4 根，新增 3 根")
        key, name = self.share()["id"], self.x.store.get(self.pid)["name"]
        self.x.edit("receiveCase", key=key, case="历史案例甲")
        case = self.draft()["addedCases"][-1]
        self.assertEqual(case["case"], "历史案例甲")
        # What the owner explained stays with the case, next to how much people changed.
        self.assertEqual((case["origin"]["written"]["office"]["changed"], [f["why"] for f in case["origin"]["figures"]]),
                         (1, ["客户要求多备 1 根"]))
        updated = {"name": "勘测更新.csv", "data": demo.encoded("站点,需求根数,现有根数,环境,备注\nA站,6,4,沿海,已复核\n")}
        for state in ("接收后", "撤下后"):
            if state == "撤下后":
                self.x.edit("dropCase", key=case["id"], why="登记错了批次")
            before = self.draft()
            for taken in (name, " " + name.replace("方案", " 方案"), "历史案例甲"):
                for op, body in (("upload", {"use": "blind", "case": taken, **updated}),
                                 ("exam", exam.Acceptance.exam(self, case=taken, inputs=[updated]))):
                    with self.subTest(state=state, taken=taken, op=op), self.assertRaisesRegex(ValueError, "不能与学习或试做范围相同"):
                        self.x.audit(op, **body)
            self.assertEqual(self.draft(), before)
        # Another project is still accepted as independent.
        self.x.audit("exam", **exam.Acceptance.exam(self, case="独立项目丁"))
        held = [k for k, d in self.draft()["docs"].items() if d["use"] in materials.SEALED]
        self.assertEqual(len(held), 4)
        for doc in held:
            self.x.audit("retire", key=doc, why="测试结束")

    def test_a_long_project_name_is_recognised_after_the_form_cut_it(self):
        s = {"docs": {}, "attempts": [], "retired": [{"use": "pastIn", "case": "甲", "project": "长" * 96}]}
        self.assertEqual([materials.overlap(s, "长" * n) for n in (96, 90, 89)], [True, True, False])
        self.assertFalse(materials.overlap({**s, "retired": [{"use": "pastIn", "case": "甲"}]}, "乙"))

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
        # The draft is shared, and another test receives the same deliverable.
        self.addCleanup(self.x.edit, "dropCase", key=case["id"], why="测试结束")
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
