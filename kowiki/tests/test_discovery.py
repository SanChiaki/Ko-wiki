"""Synthetic blind trial, investigation, open DORA and reviewed draft merge."""
import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.agent.authoring import discovery
from kowiki.agent.prompt_view import EXPERIENCE
from kowiki.builder import runs, service
from kowiki.builder.discovery import exhibits
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace.agent_host import _package_for
from kowiki.workspace.store import Forbidden


def answer(prompt, obj):
    raw = json.dumps(obj, ensure_ascii=False)
    return raw, {"driver": "fixture", "model": "synthetic", "input_sha256": digest(prompt.encode()),
                 "output_sha256": digest(raw.encode())}


FINDING = {"title": "凭证有无会影响归还判断", "why": "流水与实物可能不一致", "impact": "影响结清",
           "decisions": [], "kind": "ask", "next": "补充凭证核对", "test": "有凭证才可结清", "refs": ["P1", "Q1"],
           "question": "只有流水时能否结清？"}


class Investigation(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.prompts = []
        self.model_offline = False

        def invoke(prompt, *, timeout):
            if discovery.BRIEF in prompt:
                if self.model_offline:
                    raise ValueError("模型离线")
                self.prompts.append(prompt)
                context = json.loads(prompt.split("\n材料\n", 1)[1])
                if not context["steps"]:
                    return answer(prompt, {"why": "抽查输入数量", "read": ["R1" if "R1" in context["catalog"] else "P1"], "queries": [
                        {"id": "sample", "purpose": "核对记录", "sql": "SELECT count(*) FROM T1"}]})
                return answer(prompt, {"summary": "一处边界需要确认", "findings": [FINDING]})
            if discovery.OPEN_TOPIC in prompt:
                data = json.loads(prompt.splitlines()[-1])
                if not data["conversation"]:
                    return answer(prompt, {"question": "需要核对签收人还是签收凭证？"})
                if len(data["conversation"]) == 2:
                    return answer(prompt, {"question": "如果只有扫描凭证呢？"})
                return answer(prompt, {"finding": "归还需核对签收凭证", "pending": [], "changes": [
                    {"target": "newDecision", "title": "签收凭证核实", "body": "核实凭证，没有实物签收先待核。",
                     "evidence": [2, 4], "why": "受访者明确签收优先", "test": "没有凭证时不结清",
                     "shape": {"inputs": ["O1"], "outputs": [], "results": [
                         {"label": "签收状态", "type": "string", "unit": ""}]}}]})
            return x.runner(prompt, timeout=timeout)

        self.enterContext(patch.object(dsh, "run", invoke))

    def talk(self, action, *, prior=None, **kw):
        x = self.x
        details = {"thread": prior["id"], "serial": prior["serial"]} if prior else {}
        result = x.post({"id": x.meta["id"], "rev": x.load()["rev"], "op": "conversation", "action": action,
                         "version": "", "authorized": True, **details, **kw})
        return service.get(x.store, {"id": x.meta["id"], "thread": result["thread"], "op": "conversation"},
                           x.expert, False)["thread"]

    def assert_job(self, scope, request=""):
        self.assertTrue(self.prompts)
        for p in self.prompts:
            data = json.loads(p.split("\n材料\n", 1)[1])
            self.assertEqual(data["job"], {"scope": scope, "request": request})

    def test_portable_investigation_rejects_substitutions(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from kowiki.agent import cli, runtime

        self.x.approve_definition()
        spec = json.loads(self.x.download_agent("trialJson"))
        with TemporaryDirectory() as tmp:
            folder = Path(tmp)
            source = folder / "case.csv"
            original = fixture.history.fixture.TABLE.encode()
            source.write_bytes(original)
            agent = folder / "definition.json"
            agent.write_text(json.dumps(spec))
            work = runtime.Run(spec, [(source.name, original)], "R1", pin=spec["digest"], allow_trial=True,
                               instruction="只核对当前租约")
            cli._save(work.drive_flash(), folder / "work")
            opts = cli.parser().parse_args([
                "investigate", "--allow-dsh", "--trial", "--agent", str(agent), "--pin", spec["digest"],
                "--dir", str(folder / "work"), "--input", str(source), "--out", str(folder / "audit")
            ])
            source.write_bytes(original + b"\n")
            with self.assertRaises(ValueError):
                cli.execute(opts)
            self.assertFalse(self.prompts)
            source.write_bytes(original)
            receipt = cli.execute(opts)
            report = json.loads((folder / "audit" / "investigation.json").read_text())
            self.assertEqual(receipt["digest"], report["digest"])
            self.assert_job("R1", "只核对当前租约")
            self.assertEqual(report["findings"], [FINDING])
            opts.out = folder / "another"
            (folder / "work" / "delivery.pptx").write_bytes(b"stale")
            with self.assertRaises((ValueError, OSError)):
                cli.execute(opts)
            self.assertEqual(len(self.prompts), 2)

    def test_project_discovery_is_private_and_shares_only_confirmed_description(self):
        from kowiki.workspace import conversation
        from kowiki.workspace import service as workspace

        x = self.x
        x.approve_definition()
        x.seal_fixture("1.0.0")
        key = x.use(investigate=True)
        actor = x.store.session_actor(x.user_session)
        p = x.store.get(key)
        with x.store.connection() as db:
            user = conversation.view(db, p, actor)
            other = conversation.view(db, p, x.expert)
        a = user["observation"]
        self.assertTrue(a, user.get("observationError"))
        self.assertEqual(a["findings"], [FINDING])
        self.assertIsNone(other["observation"])
        self.assertNotIn("R1", a["evidence"])
        self.assertIn(EXPERIENCE, self.prompts[0])
        self.assert_job("R1")
        self.assertNotIn("历史输入", self.prompts[0])
        with self.assertRaises(ValueError):
            conversation.update(x.store, p, actor, dict(action="investigate", rev=p["rev"], serial=user["serial"],
                                                       authorized=True), lambda: actor)
        payload = dict(kind="agentFeedback", rev=p["rev"], cause="function", why="请明确签收要求", share=True)
        with self.assertRaises(ValueError):
            workspace.modify(x.store, key, dict(**payload, observation=dict(index=0, digest="fake")), actor)
        workspace.modify(x.store, key, dict(**payload, observation=dict(index=0, digest=a["digest"])), actor)
        inbox = service.get(x.store, {"id": x.meta["id"], "op": "detail"}, x.expert, False)["feedbackInbox"]
        self.assertEqual(inbox[0]["decisions"], [])
        self.assertNotIn(FINDING["why"], str(inbox))
        self.assertNotIn(key, str(inbox))
        x.edit("takeFeedback", key=inbox[0]["id"])
        target = next(iter(x.load()["issues"]))
        t = self.talk("interview", feedback=target)
        self.assertEqual(t["dora"]["feedback"], target)
        self.assertEqual(t["dora"]["decisions"], [])
        self.assertTrue(t["messages"][0]["text"])

    def test_project_recovery_uses_the_frozen_draft_without_generating_again(self):
        from kowiki.workspace import conversation

        x = self.x
        x.approve_definition()
        x.seal_fixture("1.0.0")
        self.model_offline = True
        key = x.use(investigate=True)
        p = x.store.get(key)
        actor = x.store.session_actor(x.user_session)
        with x.store.connection() as db:
            info = conversation.view(db, p, actor)
        self.assertTrue(info["observationError"])
        body = dict(action="investigate", rev=p["rev"], serial=info["serial"])
        with self.assertRaises(ValueError):
            conversation.update(x.store, p, actor, body, lambda: actor)
        self.model_offline = False
        info = conversation.update(x.store, p, actor, {**body, "authorized": True}, lambda: actor)
        self.assertTrue(info["observation"]["current"])
        self.assertEqual(x.store.get(key)["agentRun"]["id"], p["agentRun"]["id"])
        with self.assertRaises(ValueError):
            conversation.update(x.store, p, actor, {**body, "authorized": True}, lambda: actor)

    def test_investigate_merge_and_retest(self):
        x = self.x
        start = x.load()
        x.edit("trial", scope="合成试做", request="核对所有租约", consent=True, investigate=True)
        s = x.load()
        self.assertEqual(runs.definition(start), runs.definition(s))
        audit = s["investigations"][0]
        self.assert_job("合成试做", "核对所有租约")
        self.assertEqual(audit["findings"], [FINDING])
        self.assertEqual(len(self.prompts), 2)
        self.assertFalse(s["issues"])
        req = {"op": "investigation", "key": audit["id"], "id": s["id"]}
        r = service.get(x.store, req, x.expert, False)
        self.assertEqual(r["evidence"]["Q1"]["source"], "核对记录")
        with self.assertRaises(Forbidden):
            service.get(x.store, req, x.store.session_actor(x.user_session), False)
        with self.assertRaises(ValueError):
            x.edit("investigate", key=s["attempts"][-1]["id"], authorized=True)
        t = self.talk("interview", investigation=audit["id"], finding=0)
        self.assertEqual(t["messages"][0]["text"], FINDING["question"])
        self.assertFalse(t["dora"]["decision"])
        t = self.talk("send", prior=t, text="要有签收凭证才可结清")
        self.assertIn("扫描", t["messages"][-1]["text"])
        t = self.talk("send", prior=t, text="扫描件也必须核实实物签收")
        change, = t["suggestions"]
        accept = dict(confirmed=True, selected=[{"id": change["id"], "body": change["body"]}])
        with self.assertRaises(ValueError):
            self.talk("merge", prior=t, **accept)
        t = self.talk("confirmInterview", prior=t, finding=t["dora"]["finding"], confirmed=True)
        self.assertEqual(runs.definition(s), runs.definition(x.load()))
        self.talk("merge", prior=t, **accept)
        after = x.load()
        self.assertNotEqual(runs.definition(after), runs.definition(s))
        self.assertIsNone(runs.trial_now(after))
        package = _package_for(x.store, runs.snapshot(after))
        new, = [v for v in package["graph"]["decisions"].values() if v["label"] == "签收凭证核实"]
        self.assertTrue(new["inputs"])
        self.assertEqual(list(new["results"].values())[0]["label"], "签收状态")
        self.assertFalse(service.get(x.store, req, x.expert, False)["current"])
        self.assertEqual(after["attempts"], s["attempts"])
        with self.assertRaises(ValueError):
            self.talk("interview", investigation=audit["id"], finding=0)
        x.meta["rev"] = after["rev"]
        with self.assertRaises(ValueError):
            x.edit("trial", retestInvestigation=audit["id"])
        x.edit("trial", retestInvestigation=audit["id"], request="禁止新增的提示", consent=True, investigate=True)
        original, updated = x.load()["attempts"]
        self.assertEqual(updated["request"], original["request"])
        self.assertEqual(updated["retestOf"], original["id"])
        self.assertEqual(len(x.load()["investigations"]), 2)
        def read(op, **args):
            return service.get(x.store, {"op": op, "id": s["id"], **args}, x.expert, False)

        self.assertEqual(read("trialOverview", key=original["id"])["retest"], [])
        overview = read("trialOverview", key=updated["id"])
        change, = overview["retest"]
        self.assertEqual(change["title"], FINDING["title"])
        self.assertEqual(len(change["decisions"]), 1)
        self.assertEqual(change["edits"][0]["label"], "签收凭证核实")
        self.assertIn("实物签收", change["edits"][0]["after"])
        self.assertNotIn(t["messages"][1]["text"], str(change))
        with self.assertRaises(ValueError):
            read("knowledgeInventory", rev=s["rev"])
        inventory = read("knowledgeInventory", rev=x.load()["rev"])
        self.assertEqual(inventory["total"], overview["catalog"]["total"])

    def test_optional_failure_never_loses_a_trial(self):
        x = self.x
        self.model_offline = True
        x.edit("trial", scope="试做", consent=True, investigate=True)
        s = x.load()
        trial = runs.trial_now(s)
        self.assertIn("中断", trial["investigationError"])
        self.assertFalse(s.get("investigations"))
        self.assertTrue(trial["deck"])
        self.model_offline = False
        with self.assertRaises(ValueError):
            x.edit("investigate", key=trial["id"])
        x.edit("investigate", key=trial["id"], authorized=True)
        self.assertEqual(len(x.load()["attempts"]), 1)

    def test_verification_keeps_evidence_and_definition_frozen(self):
        x = self.x
        x.edit("trial", scope="合成试做", consent=True, investigate=True)
        old = x.load()
        audit, = old["investigations"]
        args = dict(step=1, why="不能用总量证明明细相符", investigation=audit["id"], finding=0,
                    digest=audit["digest"])
        for wrong in ({"finding": -1}, {"finding": False}, {"digest": "expired"}):
            with self.assertRaises(ValueError):
                x.edit("note", **{**args, **wrong})
        x.edit("note", **args)
        current = x.load()
        self.assertEqual(old["investigations"], current["investigations"])
        self.assertEqual(runs.definition(current), runs.definition(old))
        self.assertEqual(runs.trial_now(current), runs.trial_now(old))
        self.assertFalse(current["issues"])
        self.assertEqual(current["notes"][-1]["investigation"], audit["id"])

    def test_only_visible_same_case(self):
        class Source:
            manifest = {"files": [{"ref": k, "role": role, "name": k} for k, role in
                                  [("s", "history"), ("other", "history"), ("r", "reference"), ("z", "reference"),
                                   ("gold", "sealed")]],
                        "groups": {"s": {"case": "A"}, "other": {"case": "B"}, "z": {"case": "B"}}}
            history = {k + "/x": k for k in ["s", "other", "r", "z", "gold"]}
        self.assertEqual(set(exhibits(Source(), "A")), {"s/x", "r/x"})
        self.assertEqual(set(exhibits(Source(), "")), {"r/x"})

    def test_unbound_and_multi_decision_selectors(self):
        found = deepcopy(FINDING)
        obj = {"summary": "测试", "findings": [found]}
        index = dict.fromkeys(["P1", "Q1", "D1", "D2"])
        discovery._validate(obj, index, True)
        found["decisions"] = ["D1", "D2"]
        discovery._validate(obj, index, True)
        for key, wrong in (("refs", ["Q99"]), ("decisions", ["P1"]), ("question", "问题？多个？")):
            with self.assertRaises(ValueError):
                discovery._validate({**obj, "findings": [{**found, key: wrong}]}, index, True)

    def test_open_interview_rejects_unbound_objects_and_uncited_edits(self):
        fields = [{"label": "实物凭证", "type": "string", "unit": ""}]
        binding = {"inputs": ["O1"], "outputs": [], "results": fields}
        candidate = {"target": "newDecision", "title": "核实签收", "body": "只有签收后才结清",
                     "why": "需要签收", "test": "无签收时待核", "evidence": [2], "shape": binding}
        turns = [{"role":"assistant", "text":"可否结清？", "id":"q"},
                 {"role":"user", "text":"签收才可结清", "id":"a"}]
        objects = {"O1": {"key": "receipt", "title": "凭证"}}
        for patch in ({"shape": None}, {"shape": {**binding, "outputs": ["O2"]}},
                      {"shape": {**binding, "inputs": [[]]}}, {"shape": {**binding, "results": [None]}},
                      {"shape": {**binding, "results": 2*fields}}, {"evidence": [1]}, {"target": "new"}):
            with self.subTest(data=patch), self.assertRaises(ValueError):
                discovery.interpret_changes([{**candidate, **patch}], {}, objects, "签收", turns)
