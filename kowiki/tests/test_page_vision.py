"""No live model or Office needed. The same page goes through the builder and headless review."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image

from kowiki.agent import dsh
from kowiki.builder import service
from kowiki.quality import page_review, vision_model, windows_render
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import projects
from kowiki.workspace import service as workspace
from kowiki.workspace.store import Actor, Forbidden, Store


def flash(prompt, *, images, timeout):
    """Return the non-sensitive fields of a synthetic dsh image receipt."""
    if len(images) == 2:
        text = json.dumps({"reference": "数量 2", "actual": "数量 1", "verdict": "不一致", "reason": "数字不同"})
    else:
        text = "合成图 · 已检查文字和图形"
    return text, {
        "driver": "dsh", "provider": dsh.PROVIDER, "model": dsh.MODEL, "image_config": dsh.image_config(),
        "input_sha256": digest(prompt.encode()), "output_sha256": digest(text.encode()),
        "image_sha256": [digest(raw) for raw in images],
    }


def export(root, **kwargs):
    Image.new("RGB", (1280, 720), "#d2edf5").save(root / "page-1.png")


class TrialPages(unittest.TestCase):
    def setUp(self):
        x = self.x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.approve_definition()
        x.edit("trial", scope="合成页面", consent=True)
        state = x.load()
        trial = state["attempts"][-1]
        self.scope = {"id": state["id"], "rev": state["rev"], "key": trial["id"]}
        self.raw = x.store.blob(state["id"], trial["deck"])
        self.enterContext(patch.dict(os.environ, KOWIKI_VISION_PROVIDER=""))
        self.enterContext(patch.object(windows_render, "engines", return_value=windows_render._PROGRAMS[:1]))
        self.renderer = self.enterContext(patch.object(windows_render, "export", side_effect=export))
        self.model = self.enterContext(patch.object(dsh, "run", side_effect=flash))

    def get(self, render=True):
        return service.get(self.x.store, {**self.scope, "op": "trialPages"},
                           self.x.expert, False, render_local=render)

    def post(self, op="trialVision", *, render=True, actor=None, **extras):
        actor = actor or self.x.expert
        args = {**self.scope, "op": op, "confirm": True, **extras}
        return service.write(self.x.store, args, actor, False, lambda: actor, render_local=render)

    def test_preview_independent_then_dsh_reads_exact_png_once(self):
        before = self.get()
        self.assertTrue(before["canRender"] and before["enabled"])
        self.assertEqual(before["vision"]["label"], "dsh Flash")
        self.renderer.assert_not_called()
        self.model.assert_not_called()
        with patch.dict(os.environ, KOWIKI_MODEL_PROVIDER="", KOWIKI_VISION_MODEL=""):
            rendered = self.post("trialRender")
            self.assertFalse(rendered["enabled"])
            self.assertEqual(rendered["rendering"]["actual"], "Microsoft PowerPoint")
            self.assertFalse(rendered["canRender"])
        self.model.assert_not_called()
        checked = self.post(allowDsh=True, render=False)
        self.assertIsNone(checked["score"])
        self.assertEqual(checked["modelPages"], 1)
        self.assertEqual(checked["comparisons"], 0)
        row = checked["pages"][0]
        self.assertEqual(row["multimodal"]["verdict"], "unpaired")
        self.assertEqual(row["multimodal"]["model"]["engine"], "dsh")
        self.assertEqual(row["multimodal"]["receipts"][0]["image_sha256"], [row["actual"]["image"]])
        standalone = page_review.compare(self.x.store, self.scope["id"], None, self.raw, run=True)
        self.assertEqual(row["multimodal"], standalone["pages"][0]["multimodal"])
        self.assertEqual(self.post(allowDsh=True)["pages"], checked["pages"])
        self.assertEqual(self.get()["pages"], checked["pages"])
        self.assertEqual(self.x.load()["rev"], self.scope["rev"])
        self.renderer.assert_called_once()
        self.model.assert_called_once()
        self.assertNotIn(self.scope["id"], self.model.call_args.args[0])
        self.assertEqual(len(self.model.call_args.kwargs["images"]), 1)

    def test_visual_quality_reads_only_actual_and_reuses_headless_advice(self):
        from kowiki.builder import runs
        from kowiki.quality import visual_quality
        from kowiki.tests.test_visual_quality import flash as quality_flash

        self.assertTrue(self.get()["canCheckQuality"])
        self.assertEqual(self.get()["visualQuality"]["state"], "unmeasured")
        with self.assertRaisesRegex(ValueError, "发送"):
            self.post("trialQuality")
        with self.assertRaisesRegex(ValueError, "render-local"):
            self.post("trialQuality", allowDsh=True, render=False)
        with self.assertRaises(Forbidden):
            self.post("trialQuality", allowDsh=True, actor=Actor("读者", "user", (fixture.history.TEAM,)))
        with self.assertRaisesRegex(ValueError, "重新选择"):
            self.post("trialQuality", rev=-1, allowDsh=True)
        self.renderer.assert_not_called()
        self.model.assert_not_called()
        # The old single-page prose reply is not acceptable as a structured quality result.
        with self.assertRaisesRegex(ValueError, "判读答复"):
            self.post("trialQuality", allowDsh=True)
        self.assertFalse(self.get()["visualQuality"]["modelReview"]["complete"])
        self.model.side_effect = quality_flash
        q = self.post("trialQuality", allowDsh=True)["visualQuality"]
        self.assertTrue(q["modelReview"]["complete"])
        self.assertEqual(q["state"], "review")
        self.assertEqual(q["modelReview"]["pages"][0]["receipts"][0]["image_sha256"], q["images"])
        state = self.x.load()
        trial = state["attempts"][-1]
        data = runs.get_json(self.x.store, state, trial["rendered"])
        direct = visual_quality.inspect(self.x.store, state["id"], self.raw, data=data, run=True)
        self.assertEqual(q, direct)
        self.assertEqual(self.get()["visualQuality"], direct)
        self.assertEqual(self.get()["modelPages"], 0)
        self.assertEqual(self.x.load()["rev"], self.scope["rev"])
        self.assertEqual(self.model.call_count, 2)
        self.renderer.assert_called_once()
        self.assertNotIn(self.scope["id"], self.model.call_args.args[0])
        self.assertEqual(len(self.model.call_args.kwargs["images"]), 1)

    def test_disabled_render_denied_grant_old_client_and_stale_selection(self):
        self.assertIn("--render-local", self.get(render=False)["renderReason"])
        with self.assertRaisesRegex(ValueError, "render-local"):
            self.post(render=False, allowDsh=True)
        with self.assertRaisesRegex(ValueError, "发送"):
            self.post()
        with self.assertRaisesRegex(ValueError, "确认"):
            self.post("trialRender", confirm=False)
        with self.assertRaisesRegex(ValueError, "重新选择"):
            self.post("trialRender", rev=0)
        with self.assertRaises(Forbidden):
            self.post("trialRender", actor=Actor("读者", "user", (fixture.history.TEAM,)))
        with patch.dict(os.environ, KOWIKI_BUILDER_MODEL_TEAMS="team-other"):
            self.assertFalse(self.get()["enabled"])
            with self.assertRaisesRegex(ValueError, "未获准"):
                self.post(allowDsh=True)
        self.renderer.assert_not_called()
        self.model.assert_not_called()

    def test_render_and_read_rejects_wrong_receipt_and_retries_without_rerender(self):
        def bad(*args, **kwargs):
            text, receipt = flash(*args, **kwargs)
            receipt["image_sha256"] = []
            return text, receipt
        self.model.side_effect = bad
        with self.assertRaisesRegex(ValueError, "回执不符"):
            self.post(allowDsh=True)
        self.assertEqual(self.get()["modelPages"], 0)
        self.model.side_effect = flash
        self.assertEqual(self.post(allowDsh=True)["modelPages"], 1)
        self.renderer.assert_called_once()


class VisionAdapter(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, KOWIKI_MODEL_PROVIDER="dsh", KOWIKI_VISION_PROVIDER=""))
        self.enterContext(patch.object(dsh, "available", return_value=True))

    @unittest.skipUnless(shutil.which("node"), "需要 Node 运行 dsh 附件适配器")
    def test_image_plugin_only_dispatches_ordered_attached_pages_without_tools(self):
        # Use the real module from a temporary location, including a non-ASCII path.
        folder = self.root / "页面 图片"
        folder.mkdir()
        plugin = folder / dsh.IMAGE_PLUGIN.name
        plugin.write_bytes(dsh.IMAGE_PLUGIN.read_bytes())
        hashes = []
        for i, color in enumerate(("red", "blue")):
            file = folder / f"{i}.png"
            Image.new("RGB", (32, 16), color).save(file)
            hashes.append(digest(file.read_bytes()))
        harness = r"""
import assert from 'node:assert/strict';
const {apply} = await import(process.argv[1]);
const hooks = {};
const services = {
  llm: {resolveModelInfo: async () => ({inputModalities:['image']})},
  attachments: {saveImages: async images => images.map((im,i) => {
    assert.equal(im.mediaType, 'image/png');
    return {attachmentId:String(i)};
  })},
};
apply({on:(key,fn) => hooks[key]=fn, get:key => services[key]});
const modelSelection = {provider:'deepseek-official', model:'deepseek-flash'};
const user = {source:{kind:'user'}, content:[{type:'text',text:'review'}]};
const {messages} = await hooks['agent/pre-step']({step:1,modelSelection},
    async () => ({kind:'enter', messages:[user]}));
const stream = hooks['llm/stream'];
const request = {...modelSelection,messages};
assert.equal(stream(request, () => 'sent'), 'sent');
const [text, left, right] = messages[0].content;
for (const change of [{model:'other'}, {tools:[{}]},
    {messages:[{content:[text,right,left]}]},
    {messages:[{content:[text,left,{...right,offloaded:true}]}]}]) {
  assert.throws(() => stream({...request,...change}, () => 'sent'), /Unexpected page request/);
}
"""
        result = subprocess.run(["node", "--input-type=module", "-e", harness, plugin.as_uri()],
                                cwd=self.root, stdout=subprocess.PIPE, check=True, timeout=15)
        self.assertEqual(json.loads(result.stdout), {"type": "kowiki-images", "hashes": hashes})

    def test_no_success_without_matching_attachment_event(self):
        final = b'{"type":"final","reason":{"kind":"completed"},"text":"ok"}'
        images = b'{"type":"kowiki-images","hashes":["ref","cur"]}\n'
        self.assertEqual(dsh._events(images + final, images=["ref", "cur"]), ("ok", {}))
        for data, hashes in [(final, ["ref"]), (images + final, ["cur", "ref"]),
                             (images + final, []), (final + b"\n" + images, ["ref", "cur"])]:
            with self.subTest(hashes=hashes), self.assertRaises(ValueError):
                dsh._events(data, images=hashes)

    def test_explicit_offline_choice_and_unavailable_dsh_never_fall_through(self):
        with patch.object(vision_model, "_mlx_settings", return_value=("python", self.root)):
            self.assertEqual(vision_model.identity()["engine"], "dsh")
            with patch.object(dsh, "available", return_value=False):
                self.assertIsNone(vision_model.identity())
            with patch.dict(os.environ, KOWIKI_VISION_PROVIDER="mlx"):
                (self.root / "config.json").write_text("{}")
                self.assertEqual(vision_model.identity()["engine"], "mlx-vlm")
                self.assertFalse(vision_model.status(False)["remote"])

    def test_project_rechecks_scope_and_consent_even_if_browser_requests_model(self):
        store = Store(self.root)
        s = store.create(projects.new(store, "check", "合成项目", kind="generic"))
        actor = Actor("评审", "developer", ("check",))
        body = {"rev": s["rev"], "multimodal": True}
        with patch.dict(os.environ, KOWIKI_DSH_PROJECTS="other"), patch.object(dsh, "run") as run:
            self.assertFalse(workspace.state(store, s, actor)["vision"]["enabled"])
            with self.assertRaisesRegex(ValueError, "未获准"):
                workspace.assess(store, s, {**body, "allowDsh": True}, actor)
            with patch.dict(os.environ, KOWIKI_DSH_PROJECTS="check"):
                self.assertTrue(workspace.state(store, s, actor)["vision"]["enabled"])
                with self.assertRaisesRegex(ValueError, "发送"):
                    workspace.assess(store, s, body, actor)
            run.assert_not_called()

    def test_pair_receipts_and_interrupted_batch_keep_independent_evidence(self):
        store = Store(self.root)
        def picture(color):
            data = BytesIO()
            Image.new("RGB", (260, 160), color).save(data, format="PNG")
            return store.put("test", data.getvalue())
        a, b, c = map(picture, ("red", "blue", "green"))
        rows = [{"gold": {"image": a}, "actual": {"image": x}} for x in [b, c]]
        with patch.object(dsh, "run") as run:
            # Preserve the first receipt if the second call is interrupted.
            def answer(*args, **kwargs):
                if run.call_count == 2:
                    raise ValueError("未连接")
                return flash(*args, **kwargs)
            run.side_effect = answer
            with self.assertRaisesRegex(ValueError, "未连接"):
                page_review.execute(store, "test", rows)
            page_review.execute(store, "test", rows)
            self.assertEqual(run.call_count, 3)
        for row, x in zip(rows, (b, c)):
            saved = page_review._read(store, "test", row, vision_model.identity())
            self.assertEqual(saved["verdict"], "different")
            self.assertEqual(saved["receipts"][0]["image_sha256"], [a, x])
            self.assertEqual(len(saved["receipts"]), 1)
