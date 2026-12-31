"""Studio conversations end to end, below the page. The scripts stand in for DSH and for the model."""

from __future__ import annotations

import http.client
import json
import os
import signal
import subprocess
import threading
import time
import unittest
import warnings
from unittest.mock import patch

from kowiki.agent import dsh_session
from kowiki.builder import embedded, service
from kowiki.tests import test_change_replay as replay
from kowiki.tests import test_decision_cases as cases
from kowiki.tests.scripted_provider import Provider
from kowiki.tests.test_evolution import edit
from kowiki.tests.wiki_fixture import TEAM
from kowiki.workspace.store import Actor, Forbidden

PASSWORD = "a long test password"
OPTION = "没有盘点记录都写待核"
ASK = [{"id": "permit", "header": "清点依据", "question": "只有口头清点算不算数？",
        "options": [{"label": OPTION, "description": "更严"}, {"label": "口头也算", "description": "注明口头"}]}]


class Script:
    """Plays DSH's part for one message and calls the real tool endpoint, like its MCP client."""

    play = None
    log = []

    def __init__(self, folder, conversation, *, url, token, instructions, on_question, on_text, on_beat):
        self.folder, self.url, self.token, self.instructions = folder, url, token, instructions
        self.on_question, self.say, self.beat = on_question, on_text, on_beat
        self.closed = threading.Event()

    def run(self, words, *, resume, speaker):
        type(self).log.append((speaker, words, resume))
        try:
            type(self).play(self, words)
        finally:
            self.closed.set()

    def close(self):
        self.closed.set()

    def ask(self, questions=ASK):
        return self.on_question("ask-" + str(len(self.log)), questions, self.closed)

    def names(self):
        return [t["name"] for t in self.rpc("tools/list", {})["tools"]]

    def tool(self, name, **args):
        reply = self.rpc("tools/call", {"name": name, "arguments": args})
        if not isinstance(reply, dict):
            return reply
        value = json.loads(reply["content"][0]["text"])
        return "错误：" + value if reply["isError"] else value

    def rpc(self, method, params):
        link = http.client.HTTPConnection("127.0.0.1", int(self.url.split(":")[2].split("/")[0]), timeout=60)
        try:
            link.request("POST", "/mcp", json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}),
                         {"Authorization": "Bearer " + self.token})
            response = link.getresponse()
            body = json.loads(response.read())
        finally:
            link.close()
        return body["result"] if response.status == 200 else "HTTP " + str(response.status)


class Talks(replay.ChangeHosts):
    """One learned synthetic Agent, one report and one signed-in developer."""

    def setUp(self):
        super().setUp()
        self.enterContext(patch.dict(os.environ, {"KOWIKI_EMBEDDED_DSH_TEAMS": TEAM}))
        self.stand_in()
        self.account(self.person)
        self.report = self.get()["decisionReports"][-1]["id"]
        self.addCleanup(self.halt)

    def stand_in(self):
        self.enterContext(patch.object(dsh_session, "installed", return_value=True))
        self.enterContext(patch.object(dsh_session, "Turn", Script))
        Script.log = []

    def account(self, person):
        self.store.set_password(person.name, PASSWORD, person.role, list(person.projects))

    def halt(self):
        for live in list(embedded._live.values()):
            live.stop("stopped", "")
            live.ended.wait(15)

    def send(self, op, *, person=None, **kw):
        person = person or self.person
        return service.write(self.store, {"id": self.meta["id"], "op": op, **kw}, person, False, lambda: person)

    def start(self, text="为什么这里算成了利旧", *, person=None, **kw):
        kw = {"kind": "report", "report": self.report, "authorized": True, **kw}
        return self.send("talkStart", text=text, person=person, **kw)["talk"]

    def talk(self, key, after=0, person=None):
        return service.get(self.store, {"id": self.meta["id"], "op": "talk", "talk": key, "after": after},
                           person or self.person, False)

    def until(self, key, *states, person=None, seconds=60):
        deadline = time.monotonic() + seconds
        while (view := self.talk(key, person=person))["state"] not in states:
            self.assertFalse(view["state"] in ("failed", "stopped", "idle") or time.monotonic() > deadline, view)
            time.sleep(0.05)
        return view

    def kinds(self, view):
        return [e["kind"] for e in view["events"]]

    def listed(self, person=None):
        rows = service.get(self.store, {"op": "inbox"}, person or self.person, False)["drafts"]
        return [(i["title"], i["arg"], i["detail"]) for r in rows if r["id"] == self.meta["id"] and r["mine"]
                for i in r["now"] if i["act"] == "talkOpen"]


for name in [n for n in dir(cases.DecisionHosts) if n.startswith("test_")]:
    setattr(Talks, name, None)


def propose(turn, body=replay.STRICT, quote=OPTION):
    turn.tool("read_definition")
    return turn.tool("propose_change", item=replay.METHOD, body=body, why="口头清点不算数",
                     basis=[{"from": "expert", "quote": quote}])


class Waiting(Talks):
    def test_a_question_is_on_the_first_page_of_its_owner_until_it_is_answered(self):
        Script.play = lambda turn, words: turn.say("收到") if "我的答复是" in words else turn.ask()
        self.assertEqual(self.listed(), [])
        key = self.start()
        view = self.until(key, "asking")
        other = Actor("旁人", "developer", (TEAM,))
        self.account(other)
        self.assertEqual(self.listed(), [("DSH 在对话里问了你一个问题", key, ASK[0]["question"])])
        self.assertEqual(self.listed(other), [])
        with patch.dict(os.environ, {"KOWIKI_EMBEDDED_DSH_TEAMS": ""}):
            self.assertEqual(self.listed(), [])
        self.send("talkAnswer", talk=key, request=view["question"]["request"],
                  answers=[{"id": "permit", "selected": [OPTION]}])
        self.until(key, "idle")
        self.assertEqual(self.listed(), [])

    def test_a_dropped_conversation_asks_for_nothing(self):
        Script.play = lambda turn, words: turn.ask()
        key = self.start()
        self.until(key, "asking")
        self.send("talkDrop", talk=key)
        self.assertEqual(self.listed(), [])


class Conversation(Talks):
    def test_from_a_difference_to_a_replayed_proposal_that_only_the_person_merges(self):
        def play(turn, words):
            if words.startswith("后台工作"):
                result = turn.tool("replay_status")
                return turn.say(f"变化 {result['changed']} 处，变差 {result['regressions']} 处")
            turn.tool("read_difference")
            picked = turn.ask()[0]["selected"][0]
            self.assertIn("等专家复核", propose(turn, quote=picked)["state"])
            turn.tool("start_replay")
            turn.say("正在重跑，完成后告诉你")

        Script.play = play
        before = self.state()["items"]
        key = self.start()
        view = self.until(key, "asking")
        self.assertEqual(view["question"]["questions"][0]["options"][0]["label"], OPTION)
        with self.assertRaisesRegex(ValueError, "正在等你回答"):
            self.send("talkSend", talk=key, text="先等等")
        request = view["question"]["request"]
        for bad, why in ((None, "回答每一个"), ([{"id": "permit"}], "选择一项"),
                         ([{"id": "permit", "selected": ["别的"]}], "给出的选项"),
                         ([{"id": "permit", "selected": [OPTION, "口头也算"]}], "给出的选项")):
            with self.assertRaisesRegex(ValueError, why):
                self.send("talkAnswer", talk=key, request=request, answers=bad)
        self.send("talkAnswer", talk=key, request=request, answers=[{"id": "permit", "selected": [OPTION]}])
        with self.assertRaisesRegex(ValueError, "已经回答过"):
            self.send("talkAnswer", talk=key, request=request, answers=[{"id": "permit", "selected": [OPTION]}])
        view = self.until(key, "idle")
        self.assertEqual(self.kinds(view), [
            "user", "step", "question", "answer", "step", "proposal", "step", "work", "step", "assistant", "work", "step",
            "assistant"], view["events"])
        self.assertEqual(view["events"][-1]["text"], "变化 2 处，变差 0 处")
        self.assertEqual([(s, r) for s, _, r in Script.log], [("专家", False), ("Studio ", True)])
        self.assertEqual(self.talk(key, after=view["last"])["events"], [])
        self.assertEqual(self.state()["items"], before)
        change, = self.state()["changes"].values()
        self.assertEqual((change["status"], change["by"], change["via"]["conversation"]), ("pending", self.person.name, key))
        self.assertEqual(change["via"]["basis"][0]["quote"], OPTION)
        self.assertEqual(self.get("talks")["talks"][0]["title"], "为什么这里算成了利旧")
        self.assertEqual(embedded._live, {})
        self.assertIsNone(embedded._endpoint._server)

    def test_a_stop_blocks_everything_that_finishes_late_and_the_talk_can_continue(self):
        late, seen = threading.Event(), []

        def play(turn, words):
            if words == "接着谈":
                return turn.say("接上了")
            turn.tool("read_definition")
            turn.say("我先想想")
            turn.closed.wait(30)
            seen.append(propose(turn))
            late.set()
            raise dsh_session.Stopped("closed")

        Script.play = play
        key = self.start()
        while "assistant" not in self.kinds(self.talk(key)):
            time.sleep(0.05)
        with self.assertRaisesRegex(ValueError, "正在处理上一句"):
            self.send("talkSend", talk=key, text="还有一件事")
        before = self.state()
        self.send("talkStop", talk=key)
        view = self.talk(key)
        self.assertEqual(view["state"], "stopped")
        self.assertIn("已停止", view["reason"])
        self.assertTrue(late.wait(10))
        self.assertRegex(str(seen[0]), "已停止|HTTP 401")
        self.assertEqual(self.state(), before)
        self.send("talkSend", talk=key, text="接着谈")
        view = self.until(key, "idle")
        self.assertEqual(view["events"][-1]["text"], "接上了")
        self.assertEqual(Script.log[-1], ("专家", "接着谈", True))

    def test_a_crash_or_silence_shows_the_reason_and_keeps_the_proposal(self):
        def crash(turn, words):
            propose(turn, quote="口头清点不算数")
            raise ValueError("DSH 未能启动或中途退出，请检查账号、额度和网络后重试")

        Script.play = crash
        key = self.start("口头清点不算数，请改")
        view = self.until(key, "failed")
        self.assertRegex(view["reason"], "请检查账号")
        self.assertIn("proposal", self.kinds(view))
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["pending"])

        def hang(turn, words):
            turn.closed.wait(30)
            raise dsh_session.Stopped("closed")

        Script.play = hang
        with patch.object(embedded, "IDLE", 0.5):
            self.send("talkSend", talk=key, text="还在吗")
            view = self.until(key, "failed", seconds=10)
        self.assertRegex(view["reason"], "长时间没有响应")
        Script.play = lambda turn, words: 1 / 0
        self.send("talkSend", talk=key, text="再试一次")
        with patch("traceback.print_exc"):
            self.assertRegex(self.until(key, "failed")["reason"], "意外中断")
        # Dropping withdraws what was not merged. The record stays readable, and nothing more can be said in it.
        self.send("talkDrop", talk=key)
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["cancel"])
        self.assertEqual(self.talk(key)["state"], "dropped")
        self.assertFalse((self.store.root / "talks" / key).exists())
        with self.assertRaisesRegex(ValueError, "已放弃"):
            self.send("talkSend", talk=key, text="回来")

    def test_a_question_outlives_its_process_and_a_restart_reads_as_interrupted(self):
        def play(turn, words):
            if "我的答复是" in words:
                return turn.say("收到：" + propose(turn)["state"])
            turn.ask()

        Script.play = play
        key = self.start()
        with patch.object(embedded, "PATIENCE", 0.3):
            view = self.until(key, "idle")
        self.assertTrue(view["question"])
        with embedded.repo.Store(self.store.root).connection(write=True) as db:
            embedded.talks.mark(db, key, "running")  # What a killed server leaves behind.
        view = self.talk(key)
        self.assertEqual((view["state"], view["reason"]), ("failed", embedded.INTERRUPTED))
        self.send("talkAnswer", talk=key, request=view["question"]["request"],
                  answers=[{"id": "permit", "selected": [], "custom": OPTION + "，除非有照片"}])
        view = self.until(key, "idle")
        self.assertIsNone(view["question"])
        self.assertIn("等专家复核", view["events"][-1]["text"])
        self.assertIn("只有口头清点算不算数？", Script.log[-1][1])

    def test_a_report_lost_to_a_new_study_closes_the_talk_but_keeps_its_record(self):
        Script.play = lambda turn, words: turn.say("在")
        key = self.start()
        view = self.until(key, "idle")
        self.assertEqual((view["available"], view["closed"]), (True, ""))
        self.meta["rev"] = self.state()["rev"]
        self.post("resetGrowth", why="资料要换")
        closed = self.talk(key)
        self.assertFalse(closed["available"])
        self.assertRegex(closed["closed"], "先完成学习")
        self.assertEqual(closed["events"], view["events"])
        with self.assertRaisesRegex(ValueError, "先完成学习"):
            self.send("talkSend", talk=key, text="还在吗")
        for _ in range(7):
            self.post("grow", authorized=True)
        self.assertRegex(self.talk(key)["closed"], "评测已经失效")
        for attempt in (lambda: self.send("talkSend", talk=key, text="还在吗"), self.start):
            with self.assertRaisesRegex(ValueError, "评测"):
                attempt()
        self.assertEqual(self.talk(key)["events"], view["events"])
        self.send("talkDrop", talk=key)

    def test_a_definition_changed_elsewhere_closes_a_talk_about_the_old_result(self):
        def play(turn, words):
            turn.ask()

        Script.play = play
        key = self.start()
        view = self.until(key, "asking")
        self.meta["rev"] = self.state()["rev"]
        change = super().propose(via=None)
        self.post("review", key=change, outcome="merge", why="已核对")
        with self.assertRaisesRegex(ValueError, "评测已经失效"):
            self.send("talkAnswer", talk=key, request=view["question"]["request"], answers=[{"id": "permit", "selected": [OPTION]}])
        # Nobody has to press stop: the turn ends by itself and says why.
        view = self.until(key, "stopped", seconds=15)
        self.assertRegex(view["reason"], "评测已经失效")
        self.assertEqual(view["closed"], view["reason"])

    def merged_elsewhere(self, body):
        """Another page changes the same judgement while a turn is under way."""
        self.meta["rev"] = self.state()["rev"]
        self.post("review", key=super().propose(body, via=None), outcome="merge", why="换一种写法")
        return self.state()

    def test_a_turn_under_way_stops_at_its_next_step_once_the_report_is_obsolete(self):
        seen = []

        def play(turn, words):
            turn.tool("read_difference")
            turn.tool("read_definition")
            turn.say("我先想想")
            merged.wait(30)
            seen.extend(turn.tool(name, **args) for name, args in steps)
            raise dsh_session.Stopped("closed")

        wording = {"item": replay.METHOD, "body": replay.STRICT, "why": "口头清点不算数",
                   "basis": [{"from": "expert", "quote": "口头清点不算数"}]}
        for body, steps in {"另一种写法。": [("read_definition", {}), ("propose_change", wording)],
                            "再换一种写法。": [("propose_change", wording)],
                            "还有一种写法。": [("read_ontology", {})], "最后一种写法。": [("start_replay", {})]}.items():
            with self.subTest(steps[0][0]):
                merged, Script.play = threading.Event(), play
                seen.clear()
                self.meta["rev"] = self.state()["rev"]
                self.post("decisionBenchmark", decision=cases.KEY, case="A", element="跟进", authorized=True)
                self.report = self.get()["decisionReports"][-1]["id"]
                with patch.object(embedded._Live, "_watch"):  # The tool itself must refuse, not only the watcher.
                    key = self.start("口头清点不算数")
                    while "assistant" not in self.kinds(self.talk(key)):
                        time.sleep(0.05)
                    before = self.merged_elsewhere(body)
                    merged.set()
                    view = self.until(key, "stopped")
                self.assertRegex(seen[0], "评测已经失效")
                self.assertTrue(all("失效" in v or "401" in v or "已停止" in v for v in seen), seen)
                self.assertRegex(view["reason"], "评测已经失效")
                self.assertIn("我先想想", [e.get("text") for e in view["events"]])
                self.assertEqual(self.state(), before)

    def test_only_the_owner_with_a_standing_account_and_an_open_switch(self):
        colleague, outsider = Actor("乙", "developer", (TEAM,)), Actor("丙", "developer", ("team-other",))
        reader = Actor("丁", "user", (TEAM,))
        for person in (colleague, outsider, reader):
            self.account(person)

        def play(turn, words):
            turn.say("在")
            turn.closed.wait(30)
            raise dsh_session.Stopped("closed")

        Script.play = play
        with self.assertRaisesRegex(ValueError, "授权 DeepSeek"):
            self.start(authorized=False)
        with self.assertRaisesRegex(ValueError, "评测差异"):
            self.start(report="nope")
        for person in (outsider, reader):
            with self.assertRaises(Forbidden):
                self.start(person=person)
        with patch.dict(os.environ, {"KOWIKI_EMBEDDED_DSH_TEAMS": "team-other"}):
            self.assertFalse(self.get()["embeddedDsh"])
            with self.assertRaisesRegex(ValueError, "没有开放"):
                self.start()
        self.assertTrue(self.get()["embeddedDsh"])
        mine, theirs = self.start(), self.start(person=colleague)
        for person, key in ((colleague, mine), (self.person, theirs), (outsider, mine), (reader, mine)):
            with self.assertRaises(Forbidden):
                self.talk(key, person=person)
            for op in ("talkStop", "talkDrop"):
                with self.assertRaises(Forbidden):
                    self.send(op, talk=key, person=person)
        with patch.object(embedded, "PROCESSES", 2), self.assertRaisesRegex(ValueError, "已满"):
            self.start()
        self.assertEqual(len(self.get("talks")["talks"]), 1)
        # A reset account ends its own work even while no page is open. The other conversation goes on.
        self.account(self.person)
        self.assertRegex(self.until(mine, "stopped", seconds=20)["reason"], "账号")
        self.assertEqual(self.talk(theirs, person=colleague)["state"], "running")
        self.send("talkStop", talk=theirs, person=colleague)


def learn(turn, words):
    """Studies until an interview is due, and later rephrases one object."""
    if "propose_ontology" in turn.names():
        if words.startswith("后台工作"):
            return turn.say("本体修改可以复核了" if turn.tool("replay_status")["state"] == "done" else "重跑没有完成")
        turn.tool("read_ontology", id="business.loan")
        turn.tool("propose_ontology", basis=[{"from": "expert", "quote": words}], operations=[
            edit("modify", "object", ["business.loan"], {"id": "business.loan", "label": "借用合同"})])
        turn.tool("start_replay")
        return turn.say("已经提出，正在重跑")
    status = turn.tool("learning_status")
    if status["interviews"]:
        question, = status["interviews"]
        if "签收凭证" not in words:
            return turn.say(question["questions"][0]["question"])
        return turn.say(turn.tool("draft_answer", decision=question["id"], quotes=["签收凭证必须留存"], answers=[
            {"field": q["field"], "text": "签收凭证必须留存"} for q in question["questions"]])["state"])
    if status["finished"]:
        return turn.say("学完了")
    turn.tool("continue_learning")
    return turn.say("开始学习，需要你时再问")


class FromScratch(Talks):
    """Learning runs behind the conversation for as long as it needs, and only a click records an answer."""

    def setUp(self):
        self.early = True
        super().setUp()

    def post(self, op, **kw):
        if op not in ("grow", "decisionBenchmark") or not self.early:
            super().post(op, **kw)

    def get(self, op="detail", **kw):
        view = super().get(op, **kw)
        return {"decisionReports": [{"id": None}], **view} if self.early else view

    def test_notes_are_listed_until_the_expert_confirms_them(self):
        self.early = False
        Script.play = learn
        key = self.start("帮我从这个项目学一个", kind="learning", report=None)
        self.until(key, "working")
        self.until(key, "idle")
        self.assertEqual(self.listed(), [])
        self.send("talkSend", talk=key, text="签收凭证必须留存，没有就写待核")
        view = self.until(key, "idle")
        self.assertEqual([row[:2] for row in self.listed()], [("DSH 整理了 1 份访谈纪要，等你核对", key)])
        draft = next(e for e in view["events"] if e["kind"] == "draft")
        self.send("talkConfirm", talk=key, decision=draft["decision"], draft=draft["n"], fields=draft["fields"])
        self.assertEqual(self.listed(), [])

    def test_learning_continues_in_the_background_and_the_expert_confirms_each_answer(self):
        self.early = False

        Script.play = learn
        with self.assertRaisesRegex(ValueError, "先完成学习"):
            self.start(kind="ontology", report=None)
        key = self.start("帮我从这个项目学一个", kind="learning", report=None)
        self.until(key, "working")
        view = self.until(key, "idle")
        self.assertTrue(self.state()["growth"]["waiting"])
        with self.assertRaisesRegex(ValueError, "还没有整理"):
            self.send("talkConfirm", talk=key, decision="chase", fields={})
        self.send("talkSend", talk=key, text="签收凭证必须留存，没有就写待核")
        view = self.until(key, "idle")
        draft = next(e for e in view["events"] if e["kind"] == "draft")
        self.assertTrue(self.state()["growth"]["waiting"])
        confirm = {"talk": key, "decision": draft["decision"], "draft": draft["n"],
                   "fields": {**draft["fields"], "D": "签收凭证必须留存，缺失时写待核"}}
        self.send("talkConfirm", **confirm)
        self.assertEqual(self.state()["growth"]["waiting"], [])
        self.assertEqual({a["field"]: a["answer"] for a in self.state()["growth"]["answers"]}, confirm["fields"])
        with self.assertRaises(ValueError):
            self.send("talkConfirm", **confirm)
        self.send("talkSend", talk=key, text="继续")
        view = self.until(key, "idle")
        self.assertEqual(view["events"][-1]["text"], "学完了")
        self.assertIsNone(self.state()["growth"]["next"])
        self.assertEqual(self.kinds(view).count("confirmed"), 1)

    def test_notes_drafted_before_a_new_study_never_answer_its_questions(self):
        self.early = False
        Script.play = learn
        key = self.start("帮我从这个项目学一个", kind="learning", report=None)
        self.until(key, "idle")
        self.send("talkSend", talk=key, text="签收凭证必须留存，没有就写待核")
        view = self.until(key, "idle")
        draft = next(e for e in view["events"] if e["kind"] == "draft")
        self.assertEqual(draft["questions"]["D"], "决定？")
        self.assertEqual(view["interviews"], {"chase": draft["plan"]})
        confirm = {"talk": key, "decision": "chase", "draft": draft["n"], "fields": draft["fields"]}
        original = self.fake.answer

        def asks_something_else(p):
            result = original(p)
            if "你负责向专家请教" in p:
                result["sessions"][0]["questions"]["D"] = "缺口数量采用哪个阈值？"
            return result

        # Even the same question belongs to a new study once the old one was reset.
        for answer in (original, asks_something_else):
            with patch.object(self.fake, "answer", answer):
                self.meta["rev"] = self.state()["rev"]
                self.post("resetGrowth", why="重新学习")
                with self.assertRaisesRegex(ValueError, "问题已更新"):
                    self.send("talkConfirm", **confirm)
                self.send("talkSend", talk=key, text="继续")
                self.until(key, "idle")
            before = self.state()
            self.assertTrue(before["growth"]["waiting"])
            with self.assertRaisesRegex(ValueError, "问题已更新"):
                self.send("talkConfirm", **confirm)
            self.assertEqual(self.state(), before)
            self.assertNotEqual(self.talk(key)["interviews"], {"chase": draft["plan"]})
        self.send("talkSend", talk=key, text="签收凭证必须留存，阈值是 1 件")
        view = self.until(key, "idle")
        draft = [e for e in view["events"] if e["kind"] == "draft"][-1]
        self.assertEqual(draft["questions"]["D"], "缺口数量采用哪个阈值？")
        # A page left open still shows the first notes. A newer draft must not vouch for them.
        before = self.state()
        for stale in (confirm, {k: v for k, v in confirm.items() if k != "draft"}):
            with self.assertRaisesRegex(ValueError, "已有更新的纪要"):
                self.send("talkConfirm", **stale)
        self.assertEqual(self.state(), before)
        latest = {**confirm, "draft": draft["n"], "fields": {**draft["fields"], "D": "阈值是 1 件"}}
        self.send("talkConfirm", **latest)
        self.assertEqual(self.state()["growth"]["waiting"], [])
        self.assertEqual({a["field"]: a["answer"] for a in self.state()["growth"]["answers"]}, latest["fields"])

    def test_notes_that_arrive_during_the_write_are_not_overtaken_by_the_older_ones(self):
        self.early = False
        Script.play = learn
        key = self.start("帮我从这个项目学一个", kind="learning", report=None)
        self.until(key, "idle")
        self.send("talkSend", talk=key, text="签收凭证必须留存，没有就写待核")
        draft = next(e for e in self.until(key, "idle")["events"] if e["kind"] == "draft")
        original, before = service.write, self.state()

        def slow(store, b, *args):
            if b["op"] == "replyGrowth":
                with store.connection(write=True) as db:
                    embedded.talks.add(db, key, "draft", **{k: v for k, v in draft.items() if k not in ("n", "time", "kind")})
            return original(store, b, *args)

        with patch.object(service, "write", slow), self.assertRaisesRegex(ValueError, "已有更新的纪要"):
            self.send("talkConfirm", talk=key, decision="chase", draft=draft["n"], fields=draft["fields"])
        self.assertEqual(self.state(), before)


@unittest.skipUnless(dsh_session.installed(), "需要 kowiki/requirements-dsh.txt")
class RealProcess(Talks):
    """The same conversations through the real SDK and runtime. Only the provider is scripted."""

    def stand_in(self):
        warnings.filterwarnings("ignore", category=ResourceWarning, module="deepseek_harness")
        self.provider = Provider(lambda words, results, body: self.play(words, results, body))
        self.addCleanup(self.provider.close)
        self.enterContext(patch.object(dsh_session, "BASE_URL", self.provider.url))
        account = self.root / "account"
        account.mkdir()
        self.enterContext(patch.dict(os.environ, {
            "DSH_HOME": str(account), "DEEPSEEK_API_KEY": "sk-synthetic", "UNRELATED_SECRET": "must-not-travel"}))

    def play(self, words, results, body):
        return "text", "在"

    def processes(self):
        """Runtime processes this test started, found by the private folder on their command line."""
        command = ["ps", "-axww", "-o", "pid=,command="] if os.name != "nt" else [
            "powershell", "-NoProfile", "-Command",
            "Get-CimInstance Win32_Process | ForEach-Object { \"$($_.ProcessId) $($_.CommandLine)\" }"]
        rows = subprocess.run(command, capture_output=True, check=True).stdout.decode(errors="replace").splitlines()
        return [int(row.split()[0]) for row in rows
                if str(self.store.root) in row and "--dump-config" not in row and "Get-CimInstance" not in row]

    def test_asks_proposes_replays_and_reports_with_only_the_listed_tools(self):
        def play(words, results, body):
            if words.startswith("后台工作"):
                if not results:
                    return "tool", "mcp__ko__replay_status", {}
                return "text", "重跑完成，变化 " + str(json.loads(results[0])["changed"]) + " 处"
            steps = [
                ("mcp__ko__read_definition", {}), ("ask_user_question", {"questions": ASK}),
                ("mcp__ko__propose_change", {"item": replay.METHOD, "body": replay.STRICT, "why": "口头清点不算数",
                                             "basis": [{"from": "expert", "quote": OPTION}]}),
                ("mcp__ko__review", {"outcome": "merge"}), ("bash", {"command": "id", "description": "x"}),
                ("mcp__ko__start_replay", {})]
            return ("tool", *steps[len(results)]) if len(results) < len(steps) else ("text", "正在重跑")

        self.play = play
        before = self.state()["items"]
        key = self.start("/clear 为什么这里算成了利旧")
        view = self.until(key, "asking")
        self.send("talkAnswer", talk=key, request=view["question"]["request"],
                  answers=[{"id": "permit", "selected": [OPTION]}])
        view = self.until(key, "idle")
        self.assertEqual(view["events"][-1]["text"], "重跑完成，变化 2 处")
        self.assertEqual(self.state()["items"], before)
        self.assertEqual([c["status"] for c in self.state()["changes"].values()], ["pending"])
        offered = {t["name"] for body in self.provider.bodies for t in body.get("tools", [])}
        self.assertEqual(offered, {"ask_user_question", *("mcp__ko__" + n for n in embedded.session_tools.KINDS_OF_TALK["report"])})
        sent = json.dumps(self.provider.bodies, ensure_ascii=False)
        self.assertIn(embedded.COMMON.splitlines()[0], sent)
        self.assertNotIn("must-not-travel", sent)
        kept = b"".join(p.read_bytes() for p in (self.store.root / "talks").rglob("*") if p.is_file())
        self.assertNotIn(b"Bearer ey", kept)
        self.assertNotIn(b"sk-synthetic", kept)
        self.assertEqual(self.processes(), [])
        self.play = lambda words, results, body: ("text", "记得：" + str(sum(
            "为什么这里算成了利旧" in json.dumps(m, ensure_ascii=False) for m in body["messages"])))
        self.send("talkSend", talk=key, text="接着谈")
        self.assertEqual(self.until(key, "idle")["events"][-1]["text"], "记得：1")

    def test_a_killed_process_a_silent_provider_and_a_stop_all_leave_a_readable_record(self):
        waiting = threading.Event()

        def silent(words, results, body):
            if not results:
                return "tool", "mcp__ko__read_definition", {}
            waiting.set()
            time.sleep(20)

        self.play = silent
        key = self.start()
        self.assertTrue(waiting.wait(30))
        pid, = self.processes()
        os.kill(pid, getattr(signal, "SIGKILL", signal.SIGTERM))
        self.assertRegex(self.until(key, "failed")["reason"], "中途退出")
        waiting.clear()
        with patch.object(embedded, "IDLE", 3):
            self.send("talkSend", talk=key, text="还在吗")
            self.assertRegex(self.until(key, "failed")["reason"], "长时间没有响应")
        waiting.clear()
        self.send("talkSend", talk=key, text="再来")
        self.assertTrue(waiting.wait(30))
        self.send("talkStop", talk=key)
        self.assertEqual(self.talk(key)["state"], "stopped")
        self.assertEqual(self.processes(), [])
        self.play = lambda *a: ("text", "接上了")
        self.send("talkSend", talk=key, text="接着谈")
        view = self.until(key, "idle")
        self.assertEqual(view["events"][-1]["text"], "接上了")
        self.assertEqual([e["text"] for e in view["events"] if e["kind"] == "user"][1:], ["还在吗", "再来", "接着谈"])

    def test_an_obsolete_report_ends_the_running_process(self):
        reading, merged = threading.Event(), threading.Event()

        def play(words, results, body):
            if results:
                reading.set()
                merged.wait(30)
            return "tool", "mcp__ko__read_definition", {}

        self.play = play
        with patch.object(embedded._Live, "_watch"):
            key = self.start()
            self.assertTrue(reading.wait(30))
            self.meta["rev"] = self.state()["rev"]
            self.post("review", key=self.propose(via=None), outcome="merge", why="已核对")
            merged.set()
            self.assertRegex(self.until(key, "stopped")["reason"], "评测已经失效")
        self.assertEqual(self.processes(), [])

    def test_two_people_at_once_keep_their_own_words_and_unreviewed_components_send_nothing(self):
        colleague = Actor("乙", "developer", (TEAM,))
        self.account(colleague)
        both = threading.Barrier(2, timeout=40)

        def play(words, results, body):
            both.wait()
            return "text", "收到：" + words

        self.play = play
        mine, theirs = self.start("甲的话"), self.start("乙的话", person=colleague)
        self.assertEqual(self.until(mine, "idle")["events"][-1]["text"], "收到：甲的话")
        self.assertEqual(self.until(theirs, "idle", person=colleague)["events"][-1]["text"], "收到：乙的话")
        self.provider.bodies.clear()
        reviewed = dsh_session.plan()
        reviewed["keep"].remove("web-search-deepseek")
        with patch.object(dsh_session, "plan", return_value=reviewed):
            self.assertRegex(self.until(self.start(), "failed")["reason"], "未核对的组件 web-search-deepseek")
        self.assertEqual(self.provider.bodies, [])


if __name__ == "__main__":
    unittest.main()
