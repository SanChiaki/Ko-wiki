"""Replay one fixed model transcript in a portable process and an authorized workspace."""

from __future__ import annotations

import json
import os
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from examples.jsonl_host import run_agent
from kowiki.agent import dsh
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import commands, model

CHECKS = (
    "定义版本",
    "输入",
    "模型请求",
    "决策与事实",
    "交付要求",
    "页面结构",
    "成品幻灯片",
    "页面与事实血缘",
    "技术评测",
)


def slides(raw):
    # A title and revision in package metadata belong to the project.
    with ZipFile(BytesIO(raw)) as archive:
        return {
            key: archive.read(key)
            for key in archive.namelist()
            if key.startswith(
                ("ppt/slides/", "ppt/media/", "ppt/charts/", "ppt/embeddings/")
            )
        }


def verdict(report):
    keys = (
        "status",
        "counts",
        "issues",
        "decisions",
        "requirements",
        "pending",
        "businessAccepted",
    )
    return {k: report[k] for k in keys}


class HostContract(unittest.TestCase):
    def setUp(self):
        self.enterContext(patch.dict(os.environ, {"KOWIKI_AGENT_RENDER_CHECK": "0"}))
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        fixture.trial_and_validate(x)
        fixture.publish(x)

    def standalone(self):
        x = self.x
        home = x.root / "standalone"
        with ZipFile(BytesIO(x.download_agent("agentZip"))) as archive:
            self.assertFalse(any("/studio/" in k for k in archive.namelist()))
            archive.extractall(home)
        pin = json.loads(x.download_agent("agentJson"))["digest"]
        path = x.root / "归还.csv"
        # Match Sandbox.use() byte for byte, including line endings on Windows.
        path.write_bytes(fixture.history.fixture.TABLE.encode("utf-8"))
        destination = x.root / "result"
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return fixture.task(prompt)

        done = run_agent(
            home, pin=pin, scope="R1", inputs=[path], out=destination, call_model=answer
        )
        self.assertTrue(done["ok"])

        def load(file):
            return json.loads((destination / file).read_text(encoding="utf-8"))

        run, scene = load("run.json"), load("scene.json")
        self.assertEqual(run["agent"]["digest"], pin)
        if scene["deliveryPlan"].get("instanceData"):
            self.standalone_index = load("instance-values.json")
        return (
            pin,
            run["inputDigest"],
            prompts,
            scene["records"],
            scene["deliveryPlan"],
            scene["pages"],
            slides((destination / "delivery.pptx").read_bytes()),
            (load("lineage.json")["trace"], load("lineage.json")["facts"]),
            verdict(load("evaluation.json")),
        )

    def workspace(self):
        x = self.x
        start = len(x.runner.prompts)
        pid = x.use()
        p = x.store.get(pid)
        actor = x.store.session_actor(x.user_session)
        if receipt := p["deliveryPlan"].get("instanceData"):
            self.host_index = json.loads(x.store.blob(p["id"], receipt["sha"]))
            self.host_member = commands.project(
                x.store, actor, pid, "instances", {"rev":p["rev"], "query":"R2", "compare":"business.loan.qty"},
                write=False, reauthorize=None,
            )["rows"][0]

        def download(what):
            return commands.project(
                x.store,
                actor,
                pid,
                "file",
                {"what": what},
                write=False,
                reauthorize=None,
            ).data

        report = json.loads(download("agentReview"))
        lineage = json.loads(download("lineage"))
        view = model.resolve(p)
        self.assertEqual(view["facts"], p["records"])
        self.assertEqual(lineage["facts"], view["facts"])
        self.assertEqual(lineage["elements"], view["trace"])
        self.assertEqual(report["run"], p["agentRun"])
        self.assertEqual(verdict(report["review"]), verdict(p["agentReview"]))
        self.assertEqual(
            p["agentRun"]["agent"]["digest"], p["selection"]["agentDigest"]
        )
        return (
            p["selection"]["agentDigest"],
            p["agentRun"]["inputDigest"],
            x.runner.prompts[start:],
            p["records"],
            p["deliveryPlan"],
            p["pages"],
            slides(download("pptx")),
            (lineage["elements"], lineage["facts"]),
            verdict(p["agentReview"]),
        )

    def test_exact_host_parity(self):
        original, hosted = self.standalone(), self.workspace()
        for name, expected, observed in zip(CHECKS, original, hosted, strict=True):
            with self.subTest(dimension=name):
                self.assertTrue(expected, "没有可比证据")
                self.assertEqual(observed, expected, name)
        # Same visible slides can conceal changes to the effect or the question sent to a model.
        changed = deepcopy(hosted)
        changed[2][0] = "附加规则\n" + changed[2][0]
        changed[3]["audit"]["effect"] = "擅自修改后果"
        self.assertEqual(
            [
                name
                for name, a, b in zip(CHECKS, original, changed, strict=True)
                if a != b
            ],
            ["模型请求", "决策与事实"],
        )

    def test_repaired_batch_and_reopened_sql_have_identical_receipts(self):
        original = fixture.task

        def corrected(prompt):
            data = json.loads(prompt.split(fixture.MARK, 1)[1])
            events = data["events"]
            if not events:
                request = original(prompt)
                request["items"].insert(0, {"id": "rows", "sql": "SELECT _row,A,B FROM T1 ORDER BY _row"})
                request["items"][1]["cell"] = "T9!A2"
                return request
            last = events[-1]
            if not last["ok"]:
                self.assertEqual(last["result"]["issues"], [2])
                self.assertEqual(data["records"], {})
                return {"tool": "record", "repair": last["result"]["repair"]["id"],
                        "replace": {"2": {"id": "ticket", "label": "租约", "cell": "T1!A2"}}}
            if last["tool"] == "record":
                return {"tool": "inspect", "record": "rows", "offset": 0}
            if last["tool"] == "inspect":
                self.assertTrue(last["result"]["rows"]["window"]["rows"])
                return original(fixture.MARK + json.dumps({**data, "events": events[:-1]}))
            return original(prompt)

        with patch.object(fixture, "task", corrected):
            standalone, workspace = self.standalone(), self.workspace()
        for name, expected, observed in zip(CHECKS, standalone, workspace, strict=True):
            with self.subTest(dimension=name):
                self.assertEqual(observed, expected, name)
        self.assertEqual(standalone[3]["rows"]["queryBasis"], "columnsRead")

    def test_directory_and_selected_evidence_survive_export_and_project_reload(self):
        import base64
        from kowiki.agent import cli
        from kowiki.source_catalog import attachments

        x = self.x
        before = x.load()
        root = x.root / "当期输入"
        selected = root / "材料"
        selected.mkdir(parents=True)
        for n in range(48):
            (selected / f"{n:02}.cfg").write_bytes(b"PRIVATE_UNOPENED_FILE")
        doc = selected / "归还.tsv"
        doc.write_bytes(fixture.history.fixture.TABLE.replace(",", "\t").encode())
        home = x.root / "runtime"
        with ZipFile(BytesIO(x.download_agent("agentZip"))) as archive:
            archive.extractall(home)
        spec = json.loads(x.download_agent("agentJson"))
        pin = spec["digest"]
        dest = x.root / "delivered"
        prompts = []

        def respond(prompt):
            self.assertNotIn("PRIVATE_UNOPENED_FILE", prompt)
            self.assertNotIn(str(root), prompt)
            prompts.append(prompt)
            return fixture.task(prompt)

        result = run_agent(home, pin=pin, scope="R1", inputs=root, out=dest, call_model=respond)
        self.assertTrue(result["ok"])
        scene, run, _, _, _, changed = cli.read_result(dest, spec)
        self.assertFalse(changed)
        self.assertEqual(run["inputCoverage"]["opened"], ["in49@1"])
        self.assertEqual(run["inputCoverage"]["unexamined"], 48)
        self.assertEqual(scene["deliveryPlan"]["inputSelection"], ["in49@1"])
        self.assertNotIn("knowledge", {p.name for p in dest.iterdir()})
        self.assertFalse(any((dest / k).exists() for k in ("intake.json", "sources", "wiki")))
        start = len(x.runner.prompts)
        actor = x.store.session_actor(x.user_session)
        pid = x.post({"op": "use", "id": x.meta["id"], "version": "1.0.0", "scope": "R1",
                      "name": "合成项目", "inputs": [
                          {"name": item.name, "data": base64.b64encode(item.read()).decode()}
                          for item in attachments(root)]}, actor)["project"]
        project = x.store.get(pid)
        self.assertEqual(prompts, x.runner.prompts[start:])
        self.assertEqual(project["agentRun"]["inputDigest"], run["inputDigest"])
        self.assertEqual(project["agentRun"]["inputCoverage"], run["inputCoverage"])
        self.assertEqual(project["records"], scene["records"])
        self.assertEqual(project["pages"], scene["pages"])
        self.assertEqual(before, x.load())
        self.assertEqual(x.store.blob(pid, project["docs"]["in1@1"]["sha"]), b"PRIVATE_UNOPENED_FILE")
        result = run_agent(home, pin=pin, scope="R1", inputs=root, out=x.root / "answer",
                           previous=dest, ask="请说明依据", call_model=respond)
        self.assertTrue(result["ok"])
        self.assertEqual(json.loads((x.root / "answer" / "run.json").read_text("utf-8"))["inputCoverage"]["opened"],
                         ["in49@1"])
        self.assertEqual(x.download_agent("agentJson"), (home / "agent.json").read_bytes())

    def test_object_field_and_target_survive_both_hosts(self):
        original = fixture.task

        def indexed(prompt):
            events = json.loads(prompt.split(fixture.MARK, 1)[1])["events"]
            if not events:
                return {"tool": "instances", "plan": {"object": "business.loan", "table": "T1", "key": "A",
                                                        "bindings": {"business.loan.qty": "B"}}}
            if events[-1]["tool"] == "instances":
                return {"tool": "inspect", "instance": "R1"}
            reply = original(prompt)
            if reply["tool"] == "record":
                row, = events[-1]["result"]["rows"]
                self.assertEqual((row["key"], row["rows"]), ("R1", [2]))
                items = {item["id"]: item for item in reply["items"]}
                items["lent"].update(field="business.loan.qty", scope="R1", targets=[row["id"]])
                items["audit"]["targets"] = [row["id"]]
            return reply

        with patch.object(fixture, "task", indexed):
            original_run, hosted = self.standalone(), self.workspace()
        for name, expected, observed in zip(CHECKS, original_run, hosted, strict=True):
            with self.subTest(dimension=name):
                self.assertEqual(observed, expected, name)
        self.assertEqual(self.standalone_index,self.host_index)
        self.assertEqual(self.host_member["comparison"]["value"], 3)
        self.assertFalse(self.host_member["decisions"])
        facts = hosted[3]
        self.assertEqual((facts["lent"]["object"], facts["lent"]["field"], facts["lent"]["value"]),
                         ("business.loan", "qty", 8))
        self.assertEqual(len(facts["audit"]["judgment"]["targets"]), 1)
        self.assertEqual(facts["lent"]["instance"], facts["audit"]["judgment"]["targets"][0])

    def test_model_request_or_reply_drift_is_rejected_before_persistence(self):
        x = self.x
        before = list(x.store.projects())

        def extra(prompt, *, timeout):
            return x.runner("附加业务要求\n" + prompt, timeout=timeout)

        def rewrite(prompt, *, timeout):
            text, receipt = x.runner(prompt, timeout=timeout)
            return text.replace("请人工复核", "自动通过"), receipt

        for attack, error in [(extra, "模型请求"), (rewrite, "模型答复")]:
            with self.subTest(attack=attack.__name__), patch.object(dsh, "run", attack):
                with self.assertRaisesRegex(ValueError, error):
                    x.use()
                self.assertEqual(before, list(x.store.projects()))
