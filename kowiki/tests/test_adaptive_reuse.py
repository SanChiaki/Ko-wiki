"""A new adaptive run gets fresh inputs while the previous project remains intact."""

import base64
import json
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from io import BytesIO, StringIO
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import Workbook
from pptx import Presentation

from kowiki.adaptive import assistant
from kowiki.builder import runs
from kowiki.builder import service as builder
from kowiki.tests import test_learning_runtime as runtime
from kowiki.tests import test_office_template as templates
from kowiki.tests.test_native_inputs import binary, grid, page
from kowiki.workspace import bindings, projects, service
from kowiki.workspace.store import Actor


def encoded(raw):
    return base64.b64encode(raw).decode()


class AdaptiveReuse(unittest.TestCase):
    def setUp(self):
        self.enterContext(redirect_stdout(StringIO()))
        self.t = runtime.LearningRuntime()
        self.addCleanup(self.t.doCleanups)
        self.t.setUp()  # Isolated workspace, synthetic examples and injected responses.
        self.store = self.t.store
        self.t.edit("delivery", formats=["xlsx"])
        rows = [line.split(",") for line in runtime.fixture.TABLE.splitlines()]
        slides = Presentation()
        grid(page(slides, "租约"), rows)
        book = Workbook()
        book.active.title = "租约"
        for row in rows:
            book.active.append([int(v) if v.isdecimal() else v for v in row])
        self.inputs = {"xlsx": binary(book), "pptx": binary(slides)}

    def use(self, ext):
        pid = self.t.post(
            {
                "op": "use",
                "id": self.t.meta["id"],
                "version": "1.0.0",
                "scope": "实物租约",
                "name": "合成核对",
                "inputs": [{"name": "输入." + ext, "data": encoded(self.inputs[ext])}],
                "formats": ["docx"],
            },
            self.store.session_actor(self.t.user_session),
        )["project"]
        return self.store.get(pid), self.store.session_actor(self.t.user_session)

    def test_trial_signature_extra_files_and_incident_replay(self):
        t = self.t
        with self.assertRaisesRegex(ValueError, "格式无效"):
            t.edit("trial", scope="示例", consent=True, formats=["exe"])
        t.edit("trial", scope="示例", consent=True, formats=["docx", "docx"])
        first = t.load()
        attempt = runs.trial_now(first)
        self.assertEqual(attempt["requestedFormats"], ["docx"])
        self.assertEqual(attempt["deliveryPlan"]["formats"], ["xlsx", "docx"])
        self.assertEqual(attempt["outputReview"]["formats"], ["xlsx", "docx"])
        self.assertEqual(runs.snapshot(first)["outputPolicy"]["formats"], ["xlsx"])
        stale = deepcopy(first)
        stale["attempts"][-1]["requestedFormats"] = ["pptx"]
        self.assertIsNone(runs.trial_now(stale))
        self.assertNotEqual(runs.validation_key(first), runs.validation_key(stale))
        # Same sources and scope, different formats. The incident must use its original run options.
        token = next(iter(runs.get_json(self.store, first, attempt["rendered"])["trace"]))
        first["issues"]["example"] = {
            "id": "example",
            "origin": "trial",
            "attempt": attempt["id"],
            "token": token,
            "expected": "",
        }
        with patch.object(runs, "generate", wraps=runs.generate) as generate:
            runs.trial(self.store, first, {"scope": "示例", "formats": ["pptx"]}, t.expert)
            self.assertEqual(
                [call.kwargs["instructions"]["format"] for call in generate.call_args_list],
                [["pptx"], ["docx"]],
            )
        t.edit("proof", why="核对初始格式")
        t.edit("trial", scope="示例", consent=True, formats=["pptx"])
        updated = t.load()
        self.assertNotIn("proof", updated)
        self.assertNotEqual(attempt["basis"], runs.trial_now(updated)["basis"])
        t.edit("trial", scope="示例", consent=True)
        self.assertEqual(runs.trial_now(t.load())["deliveryPlan"]["formats"], ["xlsx"])

    def test_same_release_new_input_carrier_and_downloads(self):
        self.t.seal_fixture("1.0.0")
        a, first_user = self.use("xlsx")
        b, user = self.use("pptx")
        self.assertEqual(self.store.get(a["id"]), a)
        self.assertNotEqual(a["id"], b["id"])
        self.assertEqual(a["selection"], b["selection"])
        self.assertNotEqual(a["growthRun"], b["growthRun"])
        self.assertEqual(a["docs"]["in1@1"]["ext"], ".xlsx")
        self.assertEqual(b["docs"]["in1@1"]["ext"], ".pptx")
        self.assertIn("slide:1/table:", json.dumps(b["records"]))
        self.assertTrue(service.state(self.store, a, first_user)["canRepeatRelease"])
        other = Actor("仅获项目", "user", (b["id"], "team-another"))
        self.assertFalse(service.state(self.store, b, other)["canRepeatRelease"])
        self.assertEqual(builder.get(self.store, {"op": "list"}, other, False)["releases"], [])
        version = builder.get(self.store, {"op": "list"}, user, False)["releases"][0]
        self.assertEqual(version["requiredFormats"], ["xlsx"])
        self.assertEqual(version["hash"], b["selection"]["releaseHash"])
        for project in (a, b):
            self.assertEqual(project["deliveryPlan"]["formats"], ["xlsx", "docx"])
            _, raw = service.download(self.store, project, user, {"what": "bundle"})
            with ZipFile(BytesIO(raw)) as archive:
                self.assertIsNone(archive.testzip())
                self.assertEqual(
                    sorted(k for k in archive.namelist() if k.startswith("delivery.")),
                    ["delivery.docx", "delivery.xlsx"],
                )
        for ext, raw in (
            ("pptx", templates.slides()),
            ("docx", templates.document()),
            ("xlsx", templates.binary(templates.spreadsheet())),
        ):
            body = {"format": ext, "authorized": True, "data": encoded(raw), "rev": b["rev"]}
            info = service.office_export(self.store, b, user, dict(**body, op="inspect"))
            binding = {info["regions"][0]["id"]: info["choices"][0]["key"]}
            spec = {"approved": True, "sha": info["sha"], "fixed": [], "bindings": binding}
            result = service.office_export(self.store, b, user, dict(**body, op="export", spec=spec))
            with ZipFile(BytesIO(result)) as archive:
                self.assertIn("delivery." + ext, archive.namelist())
                receipt = json.loads(archive.read("region-lineage.json"))
                self.assertEqual(receipt["project"], b["id"])
                self.assertEqual(receipt["selection"], b["selection"])

    def test_supplemental_material_is_not_a_new_run(self):
        self.t.seal_fixture("1.0.0")
        original, actor = self.use("xlsx")
        pid = original["id"]

        def modify(kind, **args):
            body = dict(kind=kind, rev=self.store.get(pid)["rev"], **args)
            return service.modify(self.store, pid, body, actor)

        for reset in (False, True):
            with self.assertRaisesRegex(ValueError, "同一发布版"):
                modify("generate", reset=reset)
        self.assertEqual(self.store.get(pid), original)
        message = modify("chat", text="重新生成交付稿")["messages"][-1]
        self.assertIsNone(message["proposal"])
        self.assertIn("另建工作稿", message["text"])
        with (
            patch.object(assistant, "available", return_value=True),
            patch.object(assistant, "complete", return_value=("重新生成", {"kind": "generate"})),
        ):
            reply = modify("chat", text="换输入再出稿", model=True)["messages"][-1]
            self.assertIsNone(reply["proposal"])
            self.assertIn("另建工作稿", reply["text"])
        supplement = "编号,件数\n实物租约,5\n".encode()
        view = modify("upload", name="补充.csv", base64=encoded(supplement), role="input")
        profile = bindings.template(self.store.get(pid))
        profile["inputs"]["inventory"] = next(ref for ref in view["docs"] if ref != "in1@1")
        view = modify("profile", profile=profile)
        self.assertEqual(view["fields"]["itemCount"]["value"], 1)
        self.assertEqual(bindings.template(self.store.get(pid)), profile)
        for key in ("bindingProfile", "records", "pages", "deliveryPlan", "growthRun", "selection"):
            self.assertEqual(self.store.get(pid)[key], original[key], key)
        modify("restore", revision=1)
        self.assertEqual(self.store.get(pid)["bindingProfile"], original["bindingProfile"])
        self.assertFalse(self.store.get(pid)["supplementProfile"])
        candidate = deepcopy(original)
        candidate["selection"] = {"candidate": "revised"}
        with self.assertRaisesRegex(ValueError, "候选试做"):
            projects.regenerate(candidate, reset=True)
        with self.assertRaisesRegex(ValueError, "候选试做"):
            assistant.apply_proposal(candidate, {"kind": "generate"}, actor.name)
