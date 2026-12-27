"""Exercise the commands used by kowiki-learn without a provider account or Studio."""

import io
import json
import os
import shlex
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kowiki.agent import dsh, host
from kowiki.agent.authoring import __main__ as author
from kowiki.tests import test_growth as fx
from kowiki.tests.test_mixed_study import Capture
from kowiki.tests.test_multimodal_study import bitmap, flash


class StudySkill(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.materials = self.root / "合成 案例"
        self.study = self.root / "工作区" / "case"
        self.input = self.write("历史输入/输入.csv", fx.TABLE)
        self.history = self.write("历史交付/历史.txt", fx.HISTORY)
        self.enterContext(patch.dict(os.environ, KOWIKI_MODEL_PROVIDER="dsh", KOWIKI_STUDY_VISION_CALLS="0"))
        os.environ.pop("KOWIKI_STUDY_WORKERS", None)
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.driver = self.enterContext(patch.object(dsh, "run", side_effect=AssertionError("未获准的调用")))

    def write(self, name, body):
        p = self.materials / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
        return p

    def cli(self, *args, target=None):
        argv = ["authoring", "--dir", str(target or self.study), *map(str, args)]
        with patch.object(sys, "argv", argv), redirect_stderr(io.StringIO()):
            return author.main()

    def register(self, *args, **kwargs):
        return self.cli(
            "init", "--goal", "逐一核对借还凭证", "--folder", self.materials, "--summary", *args, **kwargs
        )

    def test_commands_shipped_to_harness_drive_real_checkpoints(self):
        # Run the published CLI recipe with a synthetic transport, including the default image flags.
        recipe = Path(__file__).resolve().parents[1] / "skills/kowiki-learn/SKILL.md"
        values = {
            "<学习目录>": str(self.study),
            "<资料根目录>": str(self.materials),
            "<交付目标>": "核对归还",
        }
        self.write("通用参考/图片.png", bitmap())
        fake = fx.Fake()

        def current_agent(prompt, images, timeout):
            raw, _ = (flash(prompt, images=images, timeout=timeout) if images else fake(prompt, timeout=timeout))
            return raw.encode()

        self.enterContext(patch.object(host, "_files", current_agent))
        self.enterContext(patch.object(dsh, "available", return_value=False))
        results = []
        for line in recipe.read_text(encoding="utf-8").splitlines():
            line = line.strip("`")
            # Replay the explicitly paired recipe here. The automatic intake is exercised separately.
            if not line.startswith(".venv/bin/python ") or " init --materials " in line:
                continue
            argv = [values.get(arg, arg) for arg in shlex.split(line)]
            self.assertEqual(argv[1:3], ["-m", "kowiki.agent.authoring"])
            with patch.object(sys, "argv", argv[2:]), redirect_stderr(io.StringIO()):
                results.append(author.main())
        registration, single_step, learned, status = results
        self.driver.assert_not_called()
        self.assertTrue(single_step["done"] and learned["done"])
        single_step, learned = single_step["result"], learned["result"]
        self.assertEqual(single_step["vision"]["model"], "host")
        self.assertEqual(registration["status"], "registered")
        self.assertEqual(single_step["done"], ["discover"])
        self.assertEqual(single_step["next"], "attempt")
        self.assertEqual(single_step["vision"]["read"], 1)
        self.assertEqual(learned, status)
        self.assertEqual(status["coverage"]["withContent"], 3)
        self.assertEqual(status["vision"]["read"], 1)
        self.assertTrue(status["waiting"])

    def test_folder_to_engine_default_parallelism_multimodal_and_complete_blocks(self):
        long_line = "检查签收凭证" * 6000 + "如遇临时封存则暂停" + "逐项核实" * 6200
        self.write("通用参考/01 说明/同名.TXT", long_line)
        for i in range(293):
            self.write(f"通用参考/02 细则/{i:03d}/同名.txt", f"第{i}条规则，核实归还记录。")
        for i in range(4):
            self.write(f"通用参考/03 图片/图{i}.PNG", bitmap())
        self.write("历史交付/.DS_Store", b"metadata")
        receipt = self.register("--hold", "out1@1/line:2")
        self.assertEqual(receipt["registered"], {"input": 1, "history": 1, "reference": 298})
        self.assertEqual(receipt["held"], 1)
        self.assertEqual(self.cli("status", "--summary"), receipt)
        self.driver.assert_not_called()
        transport = Capture()
        self.driver.side_effect = transport
        result = self.cli("learn", "--allow-dsh", "--allow-images", "--once", "--summary")
        self.assertEqual(result["done"], ["discover"])
        self.assertEqual(transport.peak, 4)
        self.assertEqual(result["coverage"]["workers"], 4)
        self.assertEqual(result["coverage"]["files"], 300)
        self.assertEqual(result["coverage"]["withContent"], 300)
        self.assertEqual(result["coverage"]["blocks"], len(transport.chunks))
        self.assertEqual(result["vision"]["zoomed"], 4)
        self.assertEqual(result["vision"]["read"], 4)
        self.assertEqual(result["vision"]["unread"], 0)
        self.assertEqual(result["vision"]["uncertain"], 4)
        self.assertNotIn("pending", result["vision"])
        self.assertNotIn("rows", result["vision"])
        rows = [r for chunk in transport.chunks for r in chunk["passages"].values()]
        pieces = sorted((r["offset"], r["text"]) for r in rows if r["source"] == "ref1@1/line:1")
        self.assertEqual("".join(piece for _, piece in pieces), long_line)
        self.assertFalse(any(r["source"] == "out1@1/line:2" for r in rows))
        self.assertTrue(self.cli("notes", "--ref", "ref1@1")["rows"])
        self.assertEqual(self.cli("status", "--summary"), result)
        self.assertEqual(len(self.cli("status")["coverage"]["files"]), 300)

    def test_custom_folders_auth_and_interview_resume(self):
        self.write("历史输入/子目录/另一个文件.csv", "租约,借出,归还\nR3,2,2\n")
        entry = self.cli(
            "init",
            "--goal",
            "逐一核对借还凭证",
            "--input",
            self.input.parent,
            "--history",
            self.history,
            "--summary",
        )
        self.assertEqual(entry["registered"]["input"], 2)
        with self.assertRaises(SystemExit):
            self.cli("learn", "--allow-images")
        self.driver.assert_not_called()
        self.driver.side_effect = fx.Fake()
        state = self.cli("learn", "--allow-dsh", "--allow-images", "--summary")
        self.assertTrue(state["waiting"])
        self.assertTrue(state["interview"]["sessions"])
        self.assertEqual(state["coverage"]["mode"], "inline")
        self.assertEqual(state["vision"]["read"], 0)
        self.assertFalse((self.study / "responses.json").exists())
        self.driver.reset_mock()
        self.assertEqual(self.cli("learn", "--allow-dsh", "--allow-images", "--summary"), state)
        self.assertEqual(self.cli("status", "--summary"), state)
        self.driver.assert_not_called()

    def test_unrecognized_suffix_and_opaque_document_are_both_registered(self):
        self.write("历史交付/报告.xls", b"\xd0\xcf\x11\xe0")
        self.write("通用参考/核对.log", "需要核实状态".encode())
        self.register()
        from kowiki.agent.authoring.session import Session

        study = Session(self.study)
        contents = {item["name"]: study.source.get(item["ref"])[1] for item in study.manifest["files"]}
        self.assertIn("unreadable", contents["报告.xls"])
        self.assertEqual(contents["核对.log"], {"lines": ["需要核实状态"]})
        self.driver.assert_not_called()

    def test_reject_ambiguous_missing_or_hidden_inputs_before_registration(self):
        for name in (
            "独立验收/对照.txt",
            "散落文件.txt",
            "历史交付/参考答案.xlsx",
            "通用参考/.私有/资料.txt",
            "历史交付/~$文稿.docx",
        ):
            with self.subTest(name=name):
                file = self.write(name, b"x")
                with self.assertRaises(ValueError):
                    self.register()
                self.assertFalse(self.study.exists())
                file.unlink()
                if file.parent.name in ("独立验收", ".私有"):
                    file.parent.rmdir()
        with self.assertRaisesRegex(ValueError, "不能混用"):
            self.register("--input", self.input)
        with self.assertRaisesRegex(ValueError, "目录之外"):
            self.register(target=self.materials / "临时学习")
        with self.assertRaisesRegex(ValueError, "重复"):
            self.cli(
                "init",
                "--goal",
                "检查",
                "--input",
                self.input.parent,
                "--input",
                self.input,
                "--history",
                self.history,
            )
        self.history.unlink()
        with self.assertRaisesRegex(ValueError, "各需至少"):
            self.register()
        self.driver.assert_not_called()

    def test_no_image_fallback_or_reinitialization(self):
        self.write("通用参考/图片.png", bitmap())
        self.register()
        with self.assertRaisesRegex(ValueError, "空目录"):
            self.register()
        with (
            patch.object(dsh, "available", return_value=False),
            self.assertRaisesRegex(ValueError, "附件组件"),
        ):
            self.cli("learn", "--allow-dsh", "--allow-images")
        with self.assertRaisesRegex(ValueError, "只有图像"):
            self.cli("learn", "--allow-dsh")
        self.assertFalse((self.study / "progress.json").exists())
        self.driver.assert_not_called()

    @unittest.skipIf(os.name == "nt", "Windows 创建符号链接需要单独权限")
    def test_no_linked_sources(self):
        for destination in (self.history, self.history.parent, self.materials):
            with self.subTest(destination=destination):
                linked = self.input.parent / "alias"
                linked.symlink_to(destination)
                with self.assertRaisesRegex(ValueError, "链接"):
                    self.register()
                linked.unlink()
        self.driver.assert_not_called()

    def test_nested_harness_keeps_private_state_local_to_the_turn(self):
        with patch.dict(os.environ, clear=True):
            account = str(self.root / "dsh home")
            env = {"DSH_HOME": account}
            self.assertEqual(dsh._nested_profile(env, self.root), [])
            os.environ["DSH_SESSION_ID"] = "test"
            flag, overlay = dsh._nested_profile(env, self.root)
            self.assertEqual(flag, "--patch")
            self.assertEqual(Path(env["DSH_HOME"]), self.root / "harness")
            self.assertEqual(
                json.loads(Path(overlay).read_text()), [{"id": "credentials", "config": {"dshHome": account}}]
            )
            self.assertFalse(Path(account).exists())
            self.assertNotIn("DSH_SESSION_ID", dsh._env(str(self.root)))
