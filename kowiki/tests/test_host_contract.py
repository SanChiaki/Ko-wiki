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

    def test_object_field_and_target_survive_both_hosts(self):
        original = fixture.task

        def indexed(prompt):
            events = json.loads(prompt.split(fixture.MARK, 1)[1])["events"]
            if not events:
                return {"tool": "instances", "plan": {"object": "business.loan", "table": "T1", "key": "A"}}
            if events[-1]["tool"] == "instances":
                return {"tool": "inspect", "instance": "R1"}
            reply = original(prompt)
            if reply["tool"] == "record":
                row, = events[-1]["result"]["rows"]
                self.assertEqual((row["key"], row["rows"]), ("R1", [2]))
                items = {item["id"]: item for item in reply["items"]}
                items["lent"].pop("cell")
                items["lent"].update(sql="SELECT CAST(B AS INTEGER) FROM T1 WHERE _row=2",
                                     field="business.loan.qty", scope="R1")
                items["audit"]["targets"] = [row["id"]]
            return reply

        with patch.object(fixture, "task", indexed):
            original_run, hosted = self.standalone(), self.workspace()
        for name, expected, observed in zip(CHECKS, original_run, hosted, strict=True):
            with self.subTest(dimension=name):
                self.assertEqual(observed, expected, name)
        facts = hosted[3]
        self.assertEqual((facts["lent"]["object"], facts["lent"]["field"], facts["lent"]["value"]),
                         ("business.loan", "qty", 8))
        self.assertEqual(len(facts["audit"]["judgment"]["targets"]), 1)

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
