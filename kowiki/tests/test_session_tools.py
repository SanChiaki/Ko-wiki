"""What an embedded conversation can reach, over the real tool endpoint. Scripted model, no DSH process."""

from __future__ import annotations

import http.client
import json
import unittest
from unittest.mock import patch

from kowiki.builder import service, session_tools
from kowiki.builder.session_mcp import Endpoint
from kowiki.builder.session_tools import Grant
from kowiki.tests import test_added_cases as added
from kowiki.tests import test_change_replay as replay
from kowiki.tests import test_decision_cases as cases
from kowiki.tests.test_evolution import edit, entity, new_field
from kowiki.tests.test_evolution_learning import Learner
from kowiki.tests.wiki_fixture import TEAM
from kowiki.workspace.store import Actor

STRICT = replay.STRICT


class Hosts(replay.ChangeHosts):
    """Every call goes through HTTP and JSON, as DSH would send it."""

    kind = "report"

    def setUp(self):
        super().setUp()
        self.endpoint, self.said, self.notes = Endpoint(), ["只有口头清点不算数，没有盘点记录都写待核"], []
        self.grant, self.url, self.token = self.admit("talk-1")

    def admit(self, conversation, person=None, **kw):
        person = person or self.person
        options = {"kind": self.kind, "standing": lambda: person, "quotes": lambda: self.said,
                   "note": lambda *a, **k: self.notes.append((*a, k)), **kw}
        if options["kind"] == "report":
            options.setdefault("report", self.get()["decisionReports"][-1]["id"])
        grant = Grant(self.store, person, False, self.meta["id"], conversation, **options)
        url, token = self.endpoint.admit(grant)
        self.addCleanup(self.endpoint.dismiss, token)
        return grant, url, token

    def rpc(self, method, params=None, *, token=None, headers=None):
        port = int(self.url.split(":")[2].split("/")[0])
        link = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
        self.addCleanup(link.close)
        link.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}),
                     {"Authorization": "Bearer " + (token or self.token), "Content-Type": "application/json", **(headers or {})})
        response = link.getresponse()
        return response.status, json.loads(response.read() or b"{}")

    def tool(self, name, *, token=None, **args):
        status, body = self.rpc("tools/call", {"name": name, "arguments": args}, token=token)
        self.assertEqual(status, 200)
        value = json.loads(body["result"]["content"][0]["text"])
        return (value, "error") if body["result"]["isError"] else value

    def fails(self, pattern, name, **args):
        value, kind = self.tool(name, **args)
        self.assertEqual(kind, "error")
        self.assertRegex(value, pattern)

    def finish(self, name="replay_status"):
        while (result := self.tool(name)).get("state") == "running" or result.get("running"):
            pass
        return result


for name in [n for n in dir(cases.DecisionHosts) if n.startswith("test_")]:
    setattr(Hosts, name, None)

EXPERT = [{"from": "expert", "quote": "没有盘点记录都写待核"}]


class Tools(Hosts):
    def test_a_conversation_proposes_and_replays_but_only_a_person_merges(self):
        names = [t["name"] for t in self.rpc("tools/list")[1]["result"]["tools"]]
        self.assertEqual(names, list(session_tools.KINDS_OF_TALK["report"]))
        before = self.state()["items"]
        self.fails("先读取", "propose_change", item=replay.METHOD, body=STRICT, why="x", basis=EXPERT)
        read = self.tool("read_definition")
        self.assertIn(replay.METHOD, [c["id"] for c in read["cards"]])
        difference = self.tool("read_difference")
        self.assertEqual({r["check"] for r in difference["cases"][0]["results"]}, {"mismatch"})
        self.fails("先提出", "start_replay")
        self.fails("与来源不符", "propose_change", item=replay.METHOD, body=STRICT, why="x",
                   basis=[{"from": "expert", "quote": "专家没有说过"}])
        documents = {d["name"]: d["id"] for d in self.tool("read_source")["documents"]}
        found = self.tool("read_source", document=documents["承诺.txt"])["rows"][0]
        source = {"from": "source", "document": documents["承诺.txt"], "location": found["where"]}
        self.fails("与来源不符", "propose_change", item=replay.METHOD, body=STRICT, why="x",
                   basis=[{**source, "quote": "原文没有这一句"}])
        self.fails("只能修改", "propose_change", item="object-business.loan", body=STRICT, why="x", basis=EXPERT)
        self.assertEqual(self.state()["changes"], {})
        self.tool("propose_change", item=replay.METHOD, body="先看盘点记录。", why="第一版", basis=EXPERT)
        self.tool("propose_change", item=replay.METHOD, body=STRICT, why="口头不算",
                  basis=[*EXPERT, {**source, "quote": found["value"]},
                         {"from": "report", "quote": difference["cases"][0]["results"][0]["quote"]}])
        first, second = self.state()["changes"].values()
        self.assertEqual((first["status"], second["status"]), ("cancel", "pending"))
        self.assertEqual([r["from"] for r in second["via"]["basis"]], ["expert", "source", "report"])
        self.assertEqual(self.state()["items"], before)
        self.assertEqual(self.tool("start_replay"), {"state": "running"})
        done = self.finish()
        self.assertEqual((done["state"], done["changed"], done["regressions"]), ("done", 2, 0))
        self.assertEqual(self.state()["items"], before)
        for name in ("review", "merge", "publish", "bash"):
            self.fails("没有这个工具", name, outcome="merge")
        self.meta["rev"] = self.state()["rev"]
        self.post("review", key=second["id"], outcome="merge", why="已核对", replay=self.state()["changes"][second["id"]]["replay"]["id"])
        # The same conversation now reads the merged result.
        self.assertEqual({r["check"] for r in self.tool("read_difference")["cases"][0]["results"]}, {"match"})

    def test_stop_expiry_account_and_other_people(self):
        self.tool("read_definition")
        other = Actor("乙", "developer", ("team-other",))
        _, _, token = self.admit("talk-2", other, report="x")
        self.assertEqual(self.tool("read_definition", token=token)[1], "error")
        _, _, expired = self.admit("talk-3", seconds=-1)
        self.assertRegex(self.tool("read_definition", token=expired)[0], "过期")
        current = [self.person]
        _, _, held = self.admit("talk-4", standing=lambda: current[0])
        self.tool("read_definition", token=held)
        current[0] = Actor("甲", "user", (TEAM,))
        self.assertRegex(self.tool("read_definition", token=held)[0], "授权已变化")
        for headers in ({"Origin": "http://evil.test"}, {"Host": "evil.test"}, {"Authorization": "Bearer nope"}):
            self.assertEqual(self.rpc("tools/list", headers=headers)[0], 401)
        self.grant.revoke()
        self.fails("已停止", "propose_change", item=replay.METHOD, body=STRICT, why="x", basis=EXPERT)
        self.assertEqual(self.state()["changes"], {})

    def test_stopping_a_replay_sends_no_more_requests_and_records_nothing(self):
        self.tool("read_definition")
        self.tool("propose_change", item=replay.METHOD, body=STRICT, why="口头不算", basis=EXPERT)
        original, sent = cases.dsh.run, []

        def last(prompt, **kw):
            sent.append(prompt)
            self.grant.revoke()
            return original(prompt, **kw)

        with patch.object(cases.dsh, "run", last):
            self.tool("start_replay")
            self.grant.job["thread"].join(30)
        self.assertEqual(len(sent), 1)
        change, = self.state()["changes"].values()
        self.assertNotIn("replay", change)
        self.assertRegex(self.grant.job["error"], "已停止")

    def test_two_conversations_keep_their_own_proposals(self):
        _, _, token = self.admit("talk-2")
        self.tool("read_definition")
        self.tool("read_definition", token=token)
        self.tool("propose_change", item=replay.METHOD, body=STRICT, why="口头不算", basis=EXPERT)
        message, kind = self.tool("propose_change", token=token, item=replay.METHOD, body="另一种写法。", why="x", basis=EXPERT)
        self.assertEqual(kind, "error")
        self.assertIn("别人提交", message)
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["pending"])
        self.assertIsNone(self.tool("read_definition", token=token)["proposal"])


class Ontology(Hosts):
    """Five structural edits agreed in a conversation, against a finished synthetic study."""

    kind = "ontology"

    def setUp(self):
        with patch.object(cases, "Reader", Learner):
            cases.DecisionHosts.setUp(self)
        self.fake.next_values = None
        self.post("replyGrowth", key="chase", fields={k: "签收凭证必须留存" for k in "DORA"})
        self.post("grow", authorized=True)
        self.endpoint, self.said, self.notes = Endpoint(), ["借据和合同是两样东西，要分开登记"], []
        self.grant, self.url, self.token = self.admit("talk-1")

    def propose(self, *operations, quote="要分开登记", **kw):
        return self.tool("propose_ontology", operations=list(operations),
                         basis=[{"from": "expert", "quote": quote}], **kw)

    def refused(self, pattern, *operations, **kw):
        before = self.state()
        value, kind = self.propose(*operations, **kw)
        self.assertEqual(kind, "error")
        self.assertRegex(value, pattern)
        self.assertEqual(self.state(), before)

    def packets(self):
        return {p["id"]: p for p in self.get()["evolution"]["proposals"] if p.get("via")}

    def test_every_operation_reaches_review_and_broken_ones_come_back_with_a_reason(self):
        listed = self.tool("read_ontology")
        self.assertIn("business.loan", [r["id"] for r in listed["objects"]])
        loan = self.tool("read_ontology", id="business.loan")
        self.assertTrue(any(r["kind"] == "property" for r in loan["related"]))
        self.fails("没有这一项", "read_ontology", id="business.nope")
        items = self.state()["items"]
        rename = edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "借用合同"})
        self.refused("与来源不符", rename, quote="专家没有说过")
        self.refused("标识|不存在|未知", edit("modify", "object", ["business.nope"], {"id": "business.nope", "label": "x"}))
        self.refused("临时编号", edit("add", "object", [], entity("business.new", "x")))
        self.refused("原文序号", edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "y"}, evidence=[2]))
        self.refused(".", edit("delete", "object", ["business.loan"]))
        good = {
            "add": (edit("add", "object", [], entity("+1", "盘点单")),),
            "modify": (rename,),
            "merge": (edit("add", "object", [], entity("+1", "盘点单")),
                      edit("add", "property", [], new_field("+2", "+1", "盘点数量"))),
            "delete": (edit("delete", "relation", [listed["relations"][0]["id"]]),),
            "split": (edit("split", "object", ["business.loan"], entity("+1", "合同"), entity("+2", "借据"),
                           routes={"business.loan.qty": "+1", "business.loan.due": "+2", "relation-business.1": "+1"}),
                      edit("delete", "relation", ["relation-business.0"])),
        }
        for name, operations in good.items():
            with self.subTest(name):
                self.assertEqual(self.propose(*operations)["state"], "等专家复核，草稿未变")
        self.assertEqual(self.state()["items"], items)
        rows = self.packets()
        self.assertEqual([p["status"] for p in rows.values()], ["dismiss"] * 4 + ["pending"])
        self.assertEqual({p["source"] for p in rows.values()}, {"网页对话"})
        self.assertRegex(self.propose(*good["split"])[0], "已经提过")

    def shared(self, *objects):
        """Publish these objects for other Agents, and let this draft refer to them."""
        agent = {"id": self.meta["id"], "rev": self.state()["rev"], "objects": list(objects)}
        preview = self.center("ontologyPreview", team=TEAM, name="租借记录", agent=agent)
        ref = self.center("ontologyPublish", token=preview["token"], checked=True)
        plan = self.get("ontologyPlan", book=ref["book"], version=ref["version"])["plan"]
        self.meta["rev"] = self.state()["rev"]
        self.post("bindOntology", book=ref["book"], version=ref["version"], plan=plan["digest"], checked=True, why="核对后引用")

    def center(self, op, **kw):
        return service.write(self.store, {"op": op, **kw}, self.person, False, lambda: self.person)

    def test_a_shared_definition_is_left_to_its_maintainer(self):
        self.shared("loan", "memo")
        self.tool("read_ontology")
        reply = self.propose(edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "借用合同"}))
        self.assertIn("提给维护人", reply["state"])
        self.assertIn("已改变", reply["reason"])
        self.fails("提给维护人", "start_replay")
        self.assertIsNone(self.grant.job)
        key, = self.packets()
        done = self.center("suggestOntology", id=self.meta["id"], why="专家确认了叫法", evolution=key,
                           base=self.state()["ontologyRef"]["digest"])
        self.assertEqual([c["after"]["label"] for c in done["changes"]], ["借用合同"])
        # Another turn renames the shared relation. The maintainer receives one rename, not a deletion.
        link, = self.tool("read_ontology")["relations"]
        self.propose(edit("modify", "relation", [link["id"]], {"id": link["id"], "label": "核对依据"}))
        self.assertEqual([p["status"] for p in self.packets().values()], ["dismiss", "pending"])
        done = self.center("suggestOntology", id=self.meta["id"], why="专家确认了叫法", evolution=[*self.packets()][-1],
                           base=self.state()["ontologyRef"]["digest"])
        self.assertEqual([(c["op"], c["before"]["label"], c["after"]["label"]) for c in done["changes"]],
                         [("modify", link["label"], "核对依据")])

    def test_words_from_two_messages_never_join_into_one_quote(self):
        rename = edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "盘点单"})
        self.tool("read_ontology")
        for said in (["不能采用口头清点", "可以采用盘点单"], ["不能采用口头清点\n可以采用盘点单"]):
            self.said[:] = said
            self.refused("同一处", rename, quote="口头清点可以采用")
            self.refused("同一处", rename, quote="不能采用口头清点可以采用盘点单")
        self.said[:] = ["不能采用口头清点", "可以采用\n  盘点单"]
        self.assertEqual(self.propose(rename, quote="可以采用 盘点单")["state"], "等专家复核，草稿未变")

    def test_a_refused_replacement_leaves_the_earlier_proposal_and_its_replay(self):
        self.post("decisionBenchmark", decision=cases.KEY, case="A", element="跟进", authorized=True)
        self.grant, self.url, self.token = self.admit("talk-2", kind="report")
        self.said[:] = ["没有盘点记录都写待核", "租约叫借用合同"]
        self.tool("read_definition")
        wording = {"item": replay.METHOD, "body": STRICT, "why": "口头不算", "basis": EXPERT}
        self.tool("propose_change", **wording)
        self.tool("start_replay")
        self.assertEqual(self.finish()["state"], "done")
        rename = edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "借用合同"})
        self.tool("read_ontology")
        self.refused("标识|不存在|未知", edit("modify", "object", ["business.nope"], {"id": "business.nope", "label": "x"}),
                     quote="租约叫借用合同")
        change, = self.get()["changes"].values()
        self.assertEqual((change["status"], change["replay"]["current"]), ("pending", True))
        # A valid one takes its place in one revision, and the same holds the other way round.
        rev = self.state()["rev"]
        self.propose(rename, quote="租约叫借用合同")
        self.assertEqual(self.state()["rev"], rev + 1)
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["cancel"])
        packet, = self.packets().values()
        self.assertEqual(packet["status"], "pending")
        self.fails("与来源不符", "propose_change", **{**wording, "basis": [{"from": "expert", "quote": "没有说过"}]})
        self.assertEqual([p["status"] for p in self.packets().values()], ["pending"])
        self.tool("propose_change", **wording)
        self.assertEqual(self.state()["rev"], rev + 2)
        self.assertEqual([p["status"] for p in self.packets().values()], ["dismiss"])
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["cancel", "pending"])

    def test_replay_then_a_person_merges_the_group(self):
        self.tool("read_ontology")
        self.propose(edit("split", "object", ["business.loan"], entity("+1", "合同"), entity("+2", "借据"),
                          routes={"business.loan.qty": "+1", "business.loan.due": "+2", "relation-business.1": "+1"}),
                     edit("delete", "relation", ["relation-business.0"]))
        key, = self.packets()
        self.meta["rev"] = self.state()["rev"]
        with self.assertRaisesRegex(ValueError, "先按当前版本回放"):
            self.post("reviewEvolution", key=key, confirmed=True, outcome="merge", why="已核对")
        self.tool("start_replay")
        done = self.finish()
        self.assertEqual((done["state"], done["result"], done["current"]), ("done", "passed", True), done)
        self.fails("没有这个工具", "propose_change", item="x")
        self.meta["rev"] = self.state()["rev"]
        self.post("reviewEvolution", key=key, replay=self.get("evolution", key=key)["replay"]["id"], confirmed=True,
                  outcome="merge", why="已核对")
        names = {v["label"] for v in self.get("graph")["graph"]["objects"].values()}
        self.assertLessEqual({"合同", "借据"}, names)
        self.assertNotIn("business.loan", {r["id"] for r in self.tool("read_ontology")["objects"]})


class LaterProject(Hosts):
    """A project added after learning is compared from the conversation and settled by the expert only."""

    kind = "learning"

    def setUp(self):
        self.added = added.Finished()
        self.addCleanup(self.added.doCleanups)
        self.added.setUp()
        f = self.added.f
        self.store, self.person, self.meta, self.fake = f.store, f.person, f.meta, f.fake
        self.endpoint, self.said, self.notes = Endpoint(), [], []
        self.grant, self.url, self.token = self.admit("talk-1")

    def test_compares_explains_and_replays_a_change_on_both_projects(self):
        self.assertNotIn("added", self.tool("learning_status"))
        self.post("decisionBenchmark", decision=cases.KEY, case="A", element="跟进", authorized=True)
        study = self.added.study_files()
        case = self.added.add()
        self.fails("没有这个追加的项目", "compare_case", case="case-other")
        items = self.state()["items"]
        self.tool("compare_case", case=case["id"])
        view, = self.finish("learning_status")["added"]
        self.assertEqual((view["compared"], view["case"]), (True, "B"))
        self.assertEqual({r["kind"] for r in view["rows"]}, {"结果不同", "定义没有提到"})
        self.assertIn((4, 5), {(d["expected"], d["actual"]) for r in view["rows"] for d in r["results"]})
        self.fails("已经按当前定义对照完", "compare_case", case=case["id"])
        self.assertEqual(self.state()["items"], items)
        self.assertEqual({r["status"] for r in self.get()["addedCases"][0]["rows"]}, {"open"})
        report = next(r["report"] for r in self.get()["addedCases"][0]["rows"] if r["kind"] == "difference")
        self.grant, self.url, self.token = self.admit("talk-2", kind="report", report=report)
        self.said.append("第二批按盘点数核对")
        logic = next(c for c in self.tool("read_definition")["cards"] if c["kind"] == "判断逻辑")
        self.tool("propose_change", item=logic["id"], body=logic["body"] + "第二批按盘点数核对。", why="第二个项目按盘点数",
                  basis=[{"from": "expert", "quote": "第二批按盘点数核对"}])
        self.tool("start_replay")
        done = self.finish()
        self.assertEqual((done["state"], done["current"]), ("done", True), done)
        self.assertEqual({r["case"] for r in done["rows"]}, {"A", "B"})
        # Receipts of the replay belong beside the later originals, never in the study itself.
        self.assertEqual(self.added.study_files(), study)
        self.assertEqual({p.relative_to(self.store.root).parts[0] for p in self.store.root.rglob("change-replays")},
                         {"growth-replay"})
        change, = (c for c in self.state()["changes"].values() if c["status"] == "pending")
        # The expert's page lines both projects up before and after the change.
        shown = {r["case"]: r for r in self.get("changeReplay", key=change["id"])["replay"]["rows"]}
        self.assertEqual(set(shown), {"A", "B"})
        for row in shown.values():
            self.assertTrue(row["before"]["cases"] and row["before"]["cases"] == row["after"]["cases"], row)
        self.meta["rev"] = self.state()["rev"]
        accept = {"acceptRegressions": True, "regressionWhy": "已逐项核对"} if done["regressions"] else {}
        self.post("review", key=change["id"], outcome="merge", why="两个项目都已核对", replay=change["replay"]["id"], **accept)
        self.assertEqual({r["case"] for r in self.get()["decisionReports"] if r["current"]}, {"A", "B"})

    def test_asking_again_repeats_only_what_did_not_finish(self):
        case = self.added.add()
        with patch("kowiki.builder.added_cases.decision_cases.run", side_effect=ValueError("模型暂时不可用")):
            self.tool("compare_case", case=case["id"])
            view, = self.finish("learning_status")["added"]
        self.assertEqual((view["compared"], view["failed"]), (True, 1))
        self.assertIn("模型暂时不可用", [r["reason"] for r in view["rows"]])
        self.tool("compare_case", case=case["id"])
        view, = self.finish("learning_status")["added"]
        self.assertEqual(view["failed"], 0)
        self.assertIn("结果不同", [r["kind"] for r in view["rows"]])


class Learning(Hosts):
    """A study driven from the conversation. Slow work outlives a call, a stop and a restart."""

    kind = "learning"

    def setUp(self):
        self.early = True
        cases.DecisionHosts.setUp(self)
        self.early = False
        self.endpoint, self.said, self.notes = Endpoint(), ["签收凭证必须留存，没有就写待核"], []
        self.grant, self.url, self.token = self.admit("talk-1")

    def post(self, op, **kw):
        if op != "grow" or not self.early:
            super().post(op, **kw)

    def test_learns_until_an_interview_and_records_nothing_the_expert_has_not_confirmed(self):
        status = self.tool("learning_status")
        self.assertEqual((status["projects"][0]["complete"], status["running"], status["finished"]), (True, False, False))
        self.tool("continue_learning")
        status = self.finish("learning_status")
        self.assertNotIn("error", status)
        question, = status["interviews"]
        self.assertEqual(question["id"], "chase")
        self.fails("等专家答复", "continue_learning")
        fields = [{"field": q["field"], "text": "签收凭证必须留存"} for q in question["questions"]]
        self.fails("与来源不符", "draft_answer", decision="chase", answers=fields, quotes=["专家没有说过"])
        self.fails("每一问", "draft_answer", decision="chase", answers=fields[:-1], quotes=["签收凭证必须留存"])
        kept, self.said[:] = list(self.said), ["不能采用口头清点", "可以采用盘点单"]
        self.fails("同一处", "draft_answer", decision="chase", answers=fields, quotes=["口头清点可以采用"])
        self.said[:] = kept
        self.tool("draft_answer", decision="chase", answers=fields, quotes=["签收凭证必须留存"])
        self.assertTrue(self.state()["growth"]["waiting"])
        draft = next(n[-1] for n in self.notes if n[0] == "answer")
        self.meta["rev"] = self.state()["rev"]
        self.post("replyGrowth", key="chase", fields=draft["fields"])
        self.tool("continue_learning")
        status = self.finish("learning_status")
        self.assertEqual((status["finished"], status["interviews"]), (True, []))
        self.fails("已经学完", "continue_learning")

    def test_a_stopped_study_resumes_without_asking_the_model_again(self):
        original, sent = cases.dsh.run, []

        def limited(prompt, **kw):
            sent.append(prompt)
            if len(sent) == 5:
                self.grant.revoke()
            return original(prompt, **kw)

        with patch.object(cases.dsh, "run", limited):
            self.tool("continue_learning")
            self.grant.job["thread"].join(60)
        self.assertEqual(len(sent), 5)
        self.assertRegex(self.grant.job["error"], "已停止")
        kept = self.state()
        self.grant, self.url, self.token = self.admit("talk-1")
        self.fake.prompts.clear()
        self.tool("continue_learning")
        status = self.finish("learning_status")
        self.assertTrue(status["interviews"])
        self.assertGreater(self.state()["rev"], kept["rev"])
        self.assertEqual(set(self.fake.prompts) & set(sent), set())


if __name__ == "__main__":
    unittest.main()
