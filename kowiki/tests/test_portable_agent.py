"""Same version on the command line, an external JSONL model host, and Studio."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import unittest
from copy import deepcopy
from io import BytesIO, StringIO
from unittest.mock import patch
from zipfile import ZipFile

from examples.jsonl_host import run_agent
from kowiki import sdk
from kowiki.adaptive import assistant, planning
from kowiki.agent import definition, dsh, review
from kowiki.agent.artifacts import render_check
from kowiki.agent.authoring import __main__ as author
from kowiki.agent.authoring.induction import _decision_evidence, catalog
from kowiki.agent.prompt_view import EXPERIENCE, OBSERVATION, RESULT_SCOPE
from kowiki.agent.runtime import Run
from kowiki.builder import service as builder
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host, deck, service, versions
from kowiki.workspace.store import Forbidden

INPUTS = [("归还.csv", fixture.history.fixture.TABLE.encode())]


class PortableAgent(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.assertEqual(x.load()["runtime"], definition.FORMAT)

    def trial(self):
        self.x.approve_definition()
        return json.loads(self.x.download_agent("trialJson"))

    def test_learning_and_import_reject_unfulfillable_prerequisites(self):
        from kowiki.sources import fingerprint

        rows = [
            {"id": "stock", "label": "核对库存", "depends": ["gap"]},
            {"id": "gap", "label": "核对缺口", "depends": ["stock"]},
        ]
        with self.assertRaisesRegex(ValueError, "前置判断形成循环.*核对库存.*核对缺口"):
            catalog({"objects": []}, rows)

        spec = self.trial()
        decisions = spec["graph"]["decisions"]
        decisions.update({r["id"]: r for r in rows})

        def verify():
            spec.pop("digest")
            spec["digest"] = fingerprint(spec)
            definition.verify(spec, pin=spec["digest"], allow_trial=True)

        with self.assertRaisesRegex(ValueError, "前置判断形成循环"):
            verify()
        decisions["stock"]["depends"] = ["unknown"]
        with self.assertRaisesRegex(ValueError, "前置判断不存在"):
            verify()
        decisions["stock"]["depends"] = []
        verify()

    def test_cycle_blocks_confirmation_but_feedback_and_object_pairs_are_valid(self):
        from kowiki.builder import gates

        draft = self.x.load()
        items = draft["items"]
        parent = next(i["key"] for i in items.values() if i["kind"] == "decision")
        other = next(i["key"] for i in items.values() if i["kind"] == "object")
        items["review"] = {"kind": "decision", "key": "review", "title": "复查"}
        for name, a, b in (
            ("input", "review", parent), ("loop", parent, "review"),
            ("related", other, "review"), ("object", "review", other),
        ):
            items[name] = {"kind": "relation", "start": a, "target": b, "role": "input"}
        self.assertFalse(gates.statuses(draft)["confirmable"])
        with self.assertRaisesRegex(ValueError, "前置判断形成循环.*复查"):
            gates.can_ack(draft)
        for role in ("context", "output", ""):
            items["loop"]["role"] = role
            self.assertTrue(gates.statuses(draft)["confirmable"])
            gates.can_ack(draft)

    def test_decision_evidence_reports_bad_locations_together(self):
        sources = {"source@1/line:1": "归还前先检查外观"}
        item = {"id": "survey", "evidence": [{"source": "source@1/line:1", "quote": "检查外观"}]}
        _decision_evidence(sources, [item])
        for location in ("need-1", "step-2"):
            item["evidence"].append({"source": location, "quote": "检查外观"})
        with self.assertRaisesRegex(ValueError, "共 2 处.*need-1.*step-2"):
            _decision_evidence(sources, [item])
        item["evidence"] = [{"source": "source@1/line:1", "quote": "补充记录"}]
        with self.assertRaisesRegex(ValueError, "共 1 处"):
            _decision_evidence(sources, [item])
        item["evidence"] = [None]
        with self.assertRaisesRegex(ValueError, "引文"):
            _decision_evidence(sources, [item])

    def test_headless_learning_pauses_for_dora_and_exports_only_a_trial(self):
        root = self.x.root
        inp, history, out = (
            root / "in.csv",
            root / "history.txt",
            root / "candidate.json",
        )
        inp.write_bytes(INPUTS[0][1])
        history.write_text(fixture.history.fixture.HISTORY)

        def call(*args, text=""):
            argv = ["agent.authoring", "--dir", str(root / "training"), *map(str, args)]
            with (
                patch.object(sys, "argv", argv),
                patch.object(sys, "stdin", StringIO(text)),
            ):
                return author.main()

        export = ["export", "--id", "test-model", "--name", "合成试做", "--out", out]
        model = fixture.history.fixture.Fake()
        with patch.object(dsh, "run", model):
            call("init", "--goal", "租借实物复核", "--input", inp, "--history", history)
            self.assertEqual(call("status")["status"], "registered")
            with self.assertRaises(ValueError):
                call(*export)
            state = call("learn", "--allow-dsh")
            self.assertEqual(state["next"], "distill")
            self.assertEqual(len(state["waiting"]), 4)
            with self.assertRaises(ValueError):
                call(*export)
            preview = root / "preview.json"
            self.assertEqual(call(*export[:-1], preview, "--preview")["status"], "trial")
            view = json.loads(preview.read_text())["graph"]["decisions"]["business.chase"]
            self.assertEqual(view["review"]["elements"][0]["name"], "归还")
            candidate = json.loads(preview.read_text())
            run = Run(candidate, INPUTS, "R1", pin=candidate["digest"], allow_trial=True)
            self.assertIn(RESULT_SCOPE, run.instructions)
            self.assertIn("review.elements", run.instructions)
            self.assertEqual(call("status")["waiting"], state["waiting"])
            for decision, field in state["waiting"]:
                call(
                    "answer",
                    "--field",
                    field,
                    "--decision",
                    decision,
                    "--simulated",
                    "--by",
                    "演练人",
                    text="待验时间口径",
                )
            self.assertIsNone(call("learn", "--allow-dsh")["next"])
            issued = call(*export)
        spec = json.loads(out.read_text())
        self.assertEqual(issued["status"], "trial")
        self.assertEqual(issued["digest"], spec["digest"])
        self.assertEqual({g["purpose"] for g in spec["guards"]}, {"study"})
        self.assertNotIn("演练人", definition.encode(spec))
        self.assertNotIn("封存金标", definition.encode(spec))
        self.assertIn("business.chase", spec["graph"]["decisions"])
        with self.assertRaises(ValueError):
            definition.verify(spec)
        with self.assertRaises(ValueError):
            Run(
                spec,
                [(history.name, history.read_bytes())],
                "R1",
                pin=spec["digest"],
                allow_trial=True,
            )

    def test_only_explicitly_pinned_read_only_skills_are_available(self):
        spec = self.trial()
        spec.pop("digest")
        pin = {"name": "double", "version": "2.0.0"}
        spec["graph"]["capabilities"] = {"double": pin}
        from kowiki.sources import fingerprint

        spec["digest"] = fingerprint(spec)

        def invoke(fields):
            return int(fields["quantity"]) * 2

        def load(requested):
            return Run(
                spec,
                INPUTS,
                "R1",
                pin=spec["digest"],
                allow_trial=True,
                capabilities={"double": (requested, invoke)},
            )

        probe = {
            "tool": "record",
            "items": [
                {"id": "quantity", "cell": "T1!B2", "label": "数量"},
                {
                    "id": "total",
                    "label": "加倍",
                    "skill": "double",
                    "refs": ["quantity"],
                },
            ],
        }
        wrong = load({"name": "double", "version": "1.0.0"})
        self.assertFalse(wrong.accept(probe)["ok"])
        self.assertFalse(wrong.ledger.facts)
        ready = load(pin)
        self.assertTrue(ready.accept(probe)["ok"])
        self.assertEqual(ready.ledger.facts["total"]["toolPin"], pin)
        self.assertEqual(int(ready.ledger.facts["total"]["value"]), 16)

    def project(self):
        x = self.x
        self.trial()
        x.seal_fixture("1.0.0")
        self.pid = x.use()
        self.actor = x.store.session_actor(x.user_session)
        return x.store.get(self.pid)

    def op(self, kind, **kwargs):
        store = self.x.store
        return service.modify(
            store,
            self.pid,
            dict(kind=kind, rev=store.get(self.pid)["rev"], **kwargs),
            self.actor,
        )

    def test_gates_isolation_and_frozen_independent_regrading(self):
        x = self.x
        with ZipFile(BytesIO(x.download_agent("trialZip"))) as z:
            trial = json.loads(z.read("agent.json"))
        self.assertEqual(trial["status"], "trial")
        with self.assertRaises(ValueError):
            Run(trial, INPUTS, "未授权的正式运行", pin=trial["digest"])
        report = fixture.trial_and_validate(x)
        self.assertEqual(report["ontology"]["state"], "pass")
        self.assertEqual(report["delivery"]["state"], "pass")
        fixture.publish(x)
        n = len(x.runner.prompts)
        pid = x.use()
        issued = x.store.get(pid)
        spec = json.loads(x.download_agent("agentJson"))
        self.assertEqual(issued["selection"]["agentDigest"], spec["digest"])
        for raw in [definition.encode(spec), *x.runner.prompts[n:]]:
            for forbidden in (
                "R9",
                "独立核对.pptx",
                "封存金标",
                "合成演练",
                "独立输入.csv",
                "独立判读",
            ):
                self.assertNotIn(forbidden, raw)
        with self.assertRaises(Forbidden):
            x.download_agent("agentJson", actor=x.store.session_actor(x.user_session))
        with self.assertRaises(Forbidden):
            x.download_agent(
                "agentZip", actor=sdk.Actor("他组", "developer", ("team-other",))
            )
        with self.assertRaises(ValueError):
            Run(
                spec,
                [("改名.txt", fixture.history.fixture.HISTORY.encode())],
                "T",
                pin=spec["digest"],
            )

    def test_extract_and_drive_via_pipes_without_studio_or_repository(self):
        x = self.x
        s = self.trial()
        pin = s["digest"]
        archive = x.download_agent("trialZip")
        self.assertEqual(archive, x.download_agent("trialZip"))
        folder = x.root / "external"
        with ZipFile(BytesIO(archive)) as z:
            self.assertFalse(
                any(
                    "/studio/" in k or k.endswith((".sqlite", ".csv", ".pptx"))
                    for k in z.namelist()
                )
            )
            z.extractall(folder)
        manifest = json.loads((folder / "manifest.json").read_text())
        guide = (folder / "AGENTS.md").read_text(encoding="utf-8")
        self.assertIn("AGENTS.md", manifest["files"])
        self.assertIn("kowiki/agent/host.py", manifest["files"])
        self.assertIn("--host", guide)
        for commands in (manifest, manifest["investigate"]):
            self.assertEqual(commands["host"], [*commands["stdio"][:-1], "--host"])
            self.assertNotIn("--allow-dsh", commands["host"])
        self.assertIn("slide:1/shape:12", guide)
        self.assertIn(OBSERVATION, guide)
        self.assertIn(EXPERIENCE, guide)
        for term in ("observations.jsonl", "fact", "decision", "reference"):
            self.assertIn(term, guide)
        for key, value in manifest["files"].items():
            self.assertEqual(digest((folder / key).read_bytes()), value)
        self.assertEqual(json.loads((folder / "agent.json").read_text()), s)
        self.assertEqual(manifest["agentDigest"], pin)
        (folder / "in.csv").write_bytes(INPUTS[0][1])
        env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith(("KOWIKI", "PYTHONPATH", "PYTHONHOME"))
        }
        # Do not accidentally import a Studio code path from another installation.
        code = "import sys,runpy;sys.modules['kowiki.studio']=None;runpy.run_module('kowiki.agent',run_name='__main__')"
        base = [sys.executable, "-B", "-c", code]
        cmd = (
            base
            + manifest["stdio"][3:]
            + ["--scope", "R1", "--input", "in.csv", "--out", "draft"]
        )
        run = Run(s, [("in.csv", INPUTS[0][1])], "R1", pin=pin, allow_trial=True)
        self.assertIn(OBSERVATION, run.prompt())
        self.assertNotIn("observations.jsonl", run.prompt())
        requests = []
        while not run.result:
            task = fixture.task(run.prompt())
            requests.append(definition.encode(task) + "\n")
            self.assertTrue(run.accept(task)["ok"])

        def launch(args, stdin=""):
            return subprocess.run(
                args,
                cwd=folder,
                env=env,
                text=True,
                input=stdin,
                capture_output=True,
                timeout=45,
                check=False,
            )

        p = launch(cmd, "".join(requests))
        self.assertEqual(p.returncode, 0, p.stderr)
        records = [json.loads(v) for v in p.stdout.splitlines()]
        self.assertTrue(records[-1]["done"])
        self.assertEqual(len(records), 4)
        self.assertEqual(
            json.loads((folder / "draft/run.json").read_text())["agent"]["digest"], pin
        )
        self.assertEqual(
            (folder / "draft/delivery.pptx").read_bytes(), run.finish()["files"]["pptx"]
        )
        self.assertEqual(launch(cmd, "".join(requests)).returncode, 2)
        check = base + [
            "verify",
            "--agent",
            "agent.json",
            "--dir",
            "draft",
            "--trial",
            "--pin",
            pin,
        ]
        self.assertEqual(launch(check).returncode, 0)
        investigate = base + manifest["investigate"]["stdio"][3:] + [
            "--dir", "draft", "--input", "in.csv", "--out", "audit"
        ]
        prompt = definition.encode({"read": ["P1"], "queries": [], "why": "核实原文"})
        answer = definition.encode({"summary": "还需核实签收时间", "findings": []})
        audited = launch(investigate, prompt + "\n" + answer + "\n")
        self.assertEqual(audited.returncode, 0, audited.stderr)
        steps = [json.loads(v) for v in audited.stdout.splitlines()]
        self.assertEqual(len(steps), 3)
        self.assertIn("核实原文", steps[1]["prompt"])
        report = json.loads((folder / "audit/investigation.json").read_text())
        self.assertEqual(report["digest"], steps[-1]["digest"])
        self.assertEqual(report["run"], json.loads((folder / "draft/run.json").read_text())["id"])
        self.assertEqual(report["agent"], pin)
        self.assertEqual(report["findings"], [])
        self.assertEqual(launch(investigate, answer + "\n").returncode, 2)
        host = run_agent(
            folder,
            pin=pin,
            scope="R1",
            inputs=[folder / "in.csv"],
            out=folder / "host",
            call_model=lambda prompt: json.dumps(fixture.task(prompt), indent=2),
            trial=True,
            previous=folder / "draft",
            ask="这页的依据是什么？",
        )
        self.assertTrue(host["ok"])
        self.assertEqual(host["citations"][0]["calculation"], "8-5")
        self.assertEqual(host["citations"][0]["locationCount"], 2)
        self.assertFalse((folder / "host/delivery.pptx").exists())
        follow = cmd[:-1] + [
            "follow",
            "--from-run",
            "draft",
            "--ask",
            "当前页的依据是什么",
        ]
        answered = launch(
            follow,
            definition.encode(
                {"tool": "answer", "message": "请提供补充资料", "unreferencedReason": "尚需确认问题范围"}
            )
            + "\n",
        )
        self.assertEqual(answered.returncode, 0, answered.stderr)
        response = json.loads(answered.stdout.splitlines()[-1])
        self.assertEqual(response["unreferencedReason"], "尚需确认问题范围")
        self.assertEqual(response["citations"], [])
        question = json.loads(answered.stdout.splitlines()[0])["prompt"]
        self.assertIn('"visiblePage"', question)
        self.assertIn('"previousEvaluation"', question)
        self.assertTrue((folder / "follow/run.json").is_file())
        self.assertFalse((folder / "follow/delivery.pptx").exists())
        ev = folder / "draft/evaluation.json"
        evaluation = ev.read_bytes()
        ev.write_text("{}")
        self.assertNotEqual(launch(check).returncode, 0)
        ev.write_bytes(evaluation)
        (folder / "draft/delivery.pptx").write_bytes(b"changed")
        self.assertNotEqual(launch(check).returncode, 0)

    def test_pin_trial_atomicity_and_bounded_tools(self):
        s = self.trial()

        def load(pin=s["digest"], **kw):
            return Run(s, INPUTS, "R1", pin=pin, **kw)

        with self.assertRaises(ValueError):
            load()
        with self.assertRaises(ValueError):
            load("0" * 64, allow_trial=True)
        r = load(allow_trial=True)
        for row in [
            {"id": "bad", "formula": "x.__class__"},
            {"id": "bad", "cell": "T9!A1"},
            {
                "id": "bad",
                "decision": "business.chase",
                "value": "!",
                "why": "?",
                "functions": ["x"],
                "refs": ["x"],
            },
            {
                "id": "bad",
                "decision": "business.chase",
                "value": "!",
                "why": "?",
                "covers": ["not-a-requirement"],
                "refs": ["x"],
            },
            {"id": "bad", "skill": "any", "refs": ["x"]},
        ]:
            self.assertFalse(
                r.accept(
                    {"tool": "record", "items": [{"id": "x", "cell": "T1!B2"}, row]}
                )["ok"]
            )
            self.assertEqual(r.ledger.facts, {})
        for request in [
            {"tool": "publish"},
            {"tool": "answer", "message": "完毕"},
            {"tool": "finish", "message": "自评通过"},
        ]:
            self.assertFalse(r.accept(request)["ok"])
        with self.assertRaises(ValueError):
            r.finish()
        s["graph"]["decisions"]["business.chase"]["label"] = "被改动"
        with self.assertRaises(ValueError):
            load(allow_trial=True)

    def test_citations_and_native_files_are_checked_together(self):
        s = self.trial()
        r = Run(
            s,
            INPUTS,
            "R1",
            pin=s["digest"],
            allow_trial=True,
            formats=["pptx", "docx", "xlsx"],
        )
        data = r.drive(fixture.task)
        self.assertEqual(set(data["files"]), {"pptx", "docx", "xlsx"})
        audit = data["review"]
        self.assertFalse(audit["businessAccepted"])
        self.assertEqual(audit["decisions"][0]["status"], "pending")
        self.assertTrue(audit["fileCheck"]["ok"])
        self.assertEqual(audit["requirements"][0]["pages"], [1])
        self.assertEqual(audit["requirements"][0]["directPages"], [1])
        self.assertTrue(audit["requirements"][0]["pending"])
        self.assertTrue(audit["decisions"][0]["records"])
        follow = Run(
            s,
            INPUTS,
            "R1",
            pin=s["digest"],
            allow_trial=True,
            current=data["project"],
            question="数量依据",
        )
        self.assertFalse(
            follow.accept(
                {"tool": "answer", "message": "虚构引用", "refs": ["unknown"]}
            )["ok"]
        )
        self.assertIsNone(follow.result)
        self.assertFalse(follow.accept({"tool": "answer", "message": "未附依据"})["ok"])
        self.assertIsNone(follow.result)
        self.assertTrue(
            follow.accept({"tool": "answer", "message": "核对差额", "refs": ["delta"]})[
                "ok"
            ]
        )
        self.assertEqual(follow.finish()["run"]["citations"][0]["calculation"], "8-5")
        inconsistent = deepcopy(data["project"])
        entry = inconsistent["records"]["audit"]
        entry.update(pending=False, value="日期待确认")
        check, _, _ = review.report(inconsistent, s["graph"])
        self.assertEqual(check["wordingReview"], {"audit": "待确认"})
        self.assertFalse(entry["pending"])
        self.assertTrue(check["decisions"][0]["wordingReview"])
        self.assertTrue(
            any(
                i["kind"] == "qualification" and i["severity"] == "review"
                for i in check["issues"]
            )
        )
        self.assertTrue(data["view"]["facts"]["audit"]["judgment"]["functions"])
        self.assertEqual(data["view"]["facts"]["delta"]["value"], 3)
        damaged = deepcopy(data["project"])
        damaged["records"]["audit"]["judgment"]["covers"] = []
        reviewed, _, _ = review.report(damaged, s["graph"])
        self.assertTrue(any(i["kind"] == "coverage" for i in reviewed["issues"]))
        self.assertNotEqual(reviewed["basis"], audit["basis"])

    def test_chat_no_fallback_two_phase_apply_restore_and_recheck(self):
        p = self.project()
        with patch.dict(
            os.environ,
            {
                "KOWIKI_AGENT_RUN_TEAMS": "",
                "KOWIKI_DSH_RELEASES": "",
                "KOWIKI_DSH_PROJECTS": "",
            },
        ):
            self.assertFalse(assistant.available(p))
            with self.assertRaises(ValueError):
                self.op("chat", text="帮我改标题", model=True)
        with self.assertRaises(ValueError):
            self.op("chat", text="本地问答", model=False)
        self.assertEqual(p, self.x.store.get(self.pid))
        with (
            patch.object(dsh, "run", side_effect=ValueError("模型中断")),
            self.assertRaisesRegex(ValueError, "模型中断"),
        ):
            self.op("chat", text="计划", model=True)
        self.assertEqual(p, self.x.store.get(self.pid))
        first = self.op("chat", text="询问依据", model=True, page="p1")
        self.assertIsNone(first["messages"][-1]["proposal"])
        cited = first["messages"][-1]["run"]["citations"][0]
        self.assertEqual(cited["label"], "剩余")
        self.assertEqual(cited["calculation"], "8-5")
        self.assertEqual(cited["locationCount"], 2)
        preview = self.op("chat", text="帮我改标题", model=True, page="p1")
        self.assertEqual(p["pages"], self.x.store.get(self.pid)["pages"])
        turn = preview["messages"][-1]["id"]
        other = sdk.Actor("另一位", "developer", (self.pid,))
        with self.assertRaises(ValueError):
            agent_host.proposal(self.x.store, self.x.store.get(self.pid), turn, other)
        candidate = agent_host.proposal(
            self.x.store, self.x.store.get(self.pid), turn, self.actor
        )
        count = len(self.x.runner.prompts)
        applied = self.op("accept", turn=turn)
        self.assertEqual(applied["pages"], candidate["pages"])
        self.assertEqual(applied["pages"][0]["title"], "实物归还复查")
        self.assertEqual(len(self.x.runner.prompts), count)
        self.assertTrue(applied["reviewCurrent"])
        self.assertEqual(applied["initialAgentRun"]["id"], p["agentRun"]["id"])
        with self.assertRaises(ValueError):
            self.op("accept", turn=turn)
        edited = self.op("deck", op="page", title="手工补充")
        self.assertFalse(edited["reviewCurrent"])
        checked = self.op("agentCheck")
        self.assertTrue(checked["reviewCurrent"])
        self.assertEqual(checked["agentReview"]["layout"]["pages"], 2)
        restored = self.op("restore", revision=1)
        self.assertEqual(restored["agentRun"], p["agentRun"])
        self.assertEqual(self.x.store.get(self.pid)["pages"], p["pages"])
        self.assertEqual(len(self.x.runner.prompts), count)
        with ZipFile(BytesIO(deck.package(self.x.store.get(self.pid)))) as files:
            receipt = json.loads(files.read("evaluation.json"))
            self.assertEqual(
                receipt["artifacts"]["pptx"]["sha256"],
                digest(files.read("delivery.pptx")),
            )
            self.assertEqual(
                json.loads(files.read("run.json"))["id"], p["agentRun"]["id"]
            )

    def test_feedback_without_private_files_reaches_developer_then_closes(self):
        self.project()
        x = self.x
        payload = {"why": "明确截止时间", "cause": "function", "token": "p1/note"}
        with self.assertRaises(ValueError):
            self.op("agentFeedback", **payload)
        info = self.op("agentFeedback", share=True, **payload)
        self.assertEqual(info["agentFeedback"][0]["status"], "submitted")

        def inbox():
            return builder.get(
                x.store, {"op": "detail", "id": x.meta["id"]}, x.expert, False
            )["feedbackInbox"]

        entry = inbox()[0]
        self.assertEqual(entry["decision"], "business.chase")
        self.assertEqual(entry["decisions"], ["business.chase"])
        self.assertEqual(
            set(entry),
            {"id", "version", "submitted", "message", "decision", "decisions", "page", "category"},
        )
        x.edit("takeFeedback", key=entry["id"])
        self.assertFalse(inbox())
        issue = next(iter(x.load()["issues"]))
        with self.assertRaises(ValueError):
            x.edit("close", key=issue, why="漏复验")
        x.edit("respond", key=issue, why="补查期限")
        x.edit("close", key=issue, why="复核来源")
        state = service.state(x.store, x.store.get(self.pid), self.actor)
        self.assertEqual(state["agentFeedback"][0]["status"], "closed")

    def test_upgrading_consumes_preview_without_a_second_model_call(self):
        old = self.project()
        x = self.x
        x.seal_fixture("1.1.0")
        actor = self.actor
        body = {"mode": "preview", "version": "1.1.0", "rev": 1}

        def upgrade():
            return versions.upgrade(x.store, self.pid, body, actor, lambda: actor)

        preview = upgrade()
        body.update(mode="create", checked=True, proof="wrong")
        with self.assertRaises(ValueError):
            upgrade()
        body.update(proof=preview["proof"])
        with patch.object(
            dsh, "run", side_effect=AssertionError("confirmed preview reran")
        ):
            result = upgrade()
        self.assertEqual(x.store.get(self.pid), old)
        fresh = x.store.get(result["project"])
        self.assertNotEqual(
            fresh["selection"]["agentDigest"], old["selection"]["agentDigest"]
        )
        self.assertEqual(fresh["agentRun"]["agent"]["version"], "1.1.0")
        with self.assertRaises(ValueError):
            upgrade()

    def test_stale_turn_or_an_uncited_record_cannot_prove_a_path(self):
        p = self.project()
        out = self.op("chat", text="改标题", model=True)
        turn = out["messages"][-1]["id"]
        self.op("deck", op="page", title="人工修改")
        with self.assertRaises(ValueError):
            self.op("accept", turn=turn)
        self.assertEqual(
            planning.trace_question(p, "business.need-1")["business.chase"], [1]
        )
        p["records"]["audit"]["judgment"]["covers"] = []
        self.assertFalse(planning.trace_question(p, "business.need-1"))

    def test_rendered_cell_drift_is_detected_even_when_file_structure_matches(self):
        rendered = {
            "pages": [
                {
                    "number": 1,
                    "items": [
                        {
                            "value": "目标内容",
                            "cell": {"group": "tab"},
                            "x": 0,
                            "y": 0,
                            "w": 80,
                            "h": 20,
                            "token": "p/a",
                        }
                    ],
                }
            ]
        }
        sample = '<html><page width="1280" height="720"><word xMin="10" xMax="60" yMin="25" yMax="40">目标内容</word></page></html>'
        check = render_check.measure(sample, rendered)
        self.assertEqual(check["drift"], [{"page": 1, "token": "p/a", "offset": 12.5}])
        self.assertFalse(
            render_check.measure(
                sample.replace('"25"', '"2"').replace('"40"', '"16"'), rendered
            )["drift"]
        )
