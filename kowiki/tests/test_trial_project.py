"""Private trial projects exercise the real workspace without creating a release."""

from __future__ import annotations

import base64
import json
import os
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from kowiki import builder
from kowiki.agent import cli
from kowiki.builder import repository, runs, service
from kowiki.sources import fingerprint
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host, providers
from kowiki.workspace.store import Forbidden


def sandbox():
    class _Laboratory(fixture.Sandbox):
        def post(self, b, actor=None):
            if b["op"] == "create":
                builder.laboratory(self.store, True)
                self.expert = self.store.prepare_lab_user(
                    "林悦", "developer", [fixture.history.TEAM]
                )
            actor = actor or self.expert
            return service.write(self.store, b, actor, True, lambda: actor)

        def load(self):
            with self.store.connection() as db:
                return repository.load(db, self.meta["id"], self.expert, True)

    return _Laboratory()


class DeveloperPreview(unittest.TestCase):
    def setUp(self):
        self.x = x = sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.enterContext(
            patch.dict(os.environ, {"KOWIKI_AGENT_TRIAL_TEAMS": fixture.history.TEAM})
        )
        self.job = {
            "op": "useTrial",
            "name": "仅演练",
            "scope": "R1",
            "inputs": [
                {
                    "name": "归还.csv",
                    "data": base64.b64encode(
                        fixture.history.fixture.TABLE.encode()
                    ).decode(),
                }
            ],
        }

    def test_download_trial_receipt_retains_numeric_types_and_rejects_mismatch(self):
        x = self.x
        x.approve_definition()
        x.edit("trial", scope="R1", consent=True)
        s = x.load()
        t = s["attempts"][-1]
        request = {**x.meta, "what": "trialReview", "key": t["id"]}
        before = len(x.runner.prompts)
        name, content = service.download(x.store, request, x.expert, True)
        self.assertTrue(name.endswith("-review.json"))
        actual = json.loads(content)
        self.assertEqual(actual, {"run": t["agentRun"], "review": t["agentReview"]})
        self.assertEqual(len(x.runner.prompts), before)
        self.assertEqual(
            actual["run"]["evaluationDigest"], fingerprint(actual["review"])
        )
        spec = json.loads(
            service.download(x.store, {**x.meta, "what": "trialJson"}, x.expert, True)[
                1
            ]
        )
        _, archive = service.download(
            x.store, {**request, "what": "trialResult"}, x.expert, True
        )
        with TemporaryDirectory() as folder, ZipFile(BytesIO(archive)) as packed:
            self.assertEqual(
                set(packed.namelist()),
                {
                    "scene.json",
                    "run.json",
                    "lineage.json",
                    "delivery.pptx",
                    "evaluation.json",
                },
            )
            packed.extractall(folder)
            path = Path(folder)
            state, replay, saved, files, _, changed = cli.read_result(path, spec)
            self.assertFalse(changed)
            self.assertEqual(replay, actual["run"])
            self.assertEqual(saved, actual["review"])
            self.assertEqual(files["pptx"], x.store.blob(s["id"], t["deck"]))
            trace = json.loads((path / "lineage.json").read_bytes())
            self.assertEqual(state["records"], trace["facts"])
            self.assertEqual(trace, runs.get_json(x.store, s, t["rendered"]))
        self.assertEqual(len(x.runner.prompts), before)
        with self.assertRaisesRegex(ValueError, "原始工作稿"):
            runs.trial_receipt(
                x.store, s, {**t, "originalScene": t["lineage"]}, archive=True
            )
        with self.assertRaisesRegex(ValueError, "未保留"):
            runs.trial_receipt(x.store, s, {**t, "originalScene": None}, archive=True)
        for wrong in ({"key": "missing"}, {"variant": "other"}):
            with self.assertRaises(ValueError):
                service.download(x.store, {**request, **wrong}, x.expert, True)
        with self.assertRaises(Forbidden):
            service.download(
                x.store,
                request,
                fixture.history.sdk.Actor("用户", "user", (fixture.history.TEAM,)),
                True,
            )
        with self.assertRaisesRegex(ValueError, "PPT"):
            runs.trial_receipt(x.store, s, {**t, "deck": t["lineage"]})
        review, run = t["agentReview"], t["agentRun"]
        review["renderCheck"]["drift"] = [{"offset": 13.0}]
        run["evaluationDigest"] = fingerprint(review)
        run["id"] = fingerprint({k: v for k, v in run.items() if k != "id"})
        original = json.loads(runs.trial_receipt(x.store, s, t))
        self.assertIs(
            type(original["review"]["renderCheck"]["drift"][0]["offset"]), float
        )
        review["renderCheck"]["drift"][0]["offset"] = 13
        with self.assertRaisesRegex(ValueError, "原始评测"):
            runs.trial_receipt(x.store, s, t)

    def test_private_trial_is_not_a_release(self):
        x = self.x

        def view():
            return service.get(x.store, {**x.meta, "op": "detail"}, x.expert, True)

        self.assertFalse(view()["gates"]["canExportTrial"])
        self.assertFalse(view()["canTryProject"])
        with self.assertRaisesRegex(ValueError, "确认"):
            x.post({**self.job, **x.meta})
        x.approve_definition()
        self.assertTrue(view()["gates"]["canExportTrial"])
        self.assertTrue(view()["canTryProject"])
        self.assertTrue(x.load()["simulationOnly"])
        packet = {**self.job, **x.meta}
        actual = x.post(packet)
        p = x.store.get(actual["project"])
        self.assertTrue(providers.available(p))
        self.assertNotIn("releaseHash", p["selection"])
        self.assertNotIn("ontology", p["selection"])
        self.assertEqual(p["selection"]["trialRev"], packet["rev"])
        with x.store.connection() as db:
            self.assertFalse(db.execute("SELECT 1 FROM editions").fetchone())
            self.assertFalse(db.execute("SELECT 1 FROM ontology_versions").fetchone())
        spec = json.loads(
            service.download(x.store, {**x.meta, "what": "trialJson"}, x.expert, True)[
                1
            ]
        )
        self.assertEqual(spec["digest"], p["selection"]["agentDigest"])
        self.assertEqual(spec["status"], "trial")
        self.assertEqual(
            agent_host.check(x.store, p)["status"], p["agentReview"]["status"]
        )
        self.assertTrue(
            agent_host.chat(x.store, p, {"text": "说明差额"}, x.expert)[1]["run"]
        )
        with patch.dict(os.environ, {"KOWIKI_AGENT_TRIAL_TEAMS": ""}):
            self.assertFalse(providers.available(p))
            with self.assertRaisesRegex(ValueError, "未授权"):
                x.post(packet)
            with self.assertRaisesRegex(ValueError, "未授权"):
                agent_host.chat(x.store, p, {"text": "说明差额"}, x.expert)
        with self.assertRaisesRegex(ValueError, "演练工作区"):
            service.write(x.store, packet, x.expert, False, lambda: x.expert)
        with self.assertRaises(Forbidden):
            x.post(
                packet,
                fixture.history.sdk.Actor("用户", "user", (fixture.history.TEAM,)),
            )
        with self.assertRaisesRegex(ValueError, "确认"):
            x.post({**packet, "rev": packet["rev"] - 1})
        self.assertEqual(len(list(x.store.projects())), 1)
