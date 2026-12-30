"""End-to-end study of a 300-file archive. No credentials, real business data or model service."""

import json
import os
import threading
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation

from kowiki.agent import dsh
from kowiki.agent.authoring import pipeline
from kowiki.agent.authoring.session import Session, start
from kowiki.tests import test_growth as fx
from kowiki.tests.test_complete_study import Reader, answer
from kowiki.tests.test_multimodal_study import bitmap, flash, word_image, xlsx_image
from kowiki.tests.test_native_inputs import binary, page


def slides(n):
    deck = Presentation()
    for k in range(12):
        slide = page(
            deck,
            f"第{n}组材料第{k}期记录　三件未归还。"
            + "逐项检查签署时间、借出凭证和归还证明，在证据不全时保留争议，核对阈值和适用范围。" * 4,
        )
        if k % 4 == 0:
            slide.shapes.add_picture(BytesIO(bitmap()), 0, 0)
    return binary(deck)


class Capture(Reader):
    def __init__(self):
        super().__init__()
        self.lock = threading.Lock()
        self.peak = self.active = self.max_bytes = 0
        self.ready = threading.Event()

    def __call__(self, prompt, **kw):
        with self.lock:
            self.max_bytes = max(self.max_bytes, len(prompt.encode()))
            self.active += 1
            self.peak = max(self.peak, self.active)
            if self.peak == 4:
                self.ready.set()
        try:
            # Text answers are instant. Unless they wait too, the images only meet each other once
            # every text file is read, and a slow machine runs out of time before that.
            if not self.ready.wait(10):
                raise AssertionError("通读和读图未按配置并发")
            if "images" in kw:
                return flash(prompt, **kw)
            if "根据决策需要逐一核对本块" in prompt:
                seen = json.loads(prompt.split("\n材料\n")[1])["evidence"]
                keys = [
                    k
                    for k, v in seen.items()
                    if (k.startswith("H") and "借出" in v) or (k.startswith("P") and "三件未归还" in str(v))
                ]
                return answer(prompt, {"keep": keys[:35], "reason": "选取提供的直接相关依据并去重"})
            if "专家审阅索引" in prompt:
                data = json.loads(prompt.split("\n材料\n")[1])
                result = self.answer(prompt.split("\n材料\n")[0])
                review = result["reviews"][0]
                review["inputs"]["I1"] = [next(k for k in data["evidence"] if k.startswith("H"))]
                review["logic"]["L1"]["sources"] = [next(k for k in data["evidence"] if k.startswith("P"))]
                return answer(prompt, result)
            if "这组历史材料的表达相似" in prompt:
                data = json.loads(prompt.split("\n材料\n")[1])
                return answer(
                    prompt,
                    {
                        "cases": [{"key": key, "when": "未收齐", "then": "待核"} for key in data["exhibits"]],
                        "pattern": "凭证检查",
                        "contract": "按份核实",
                        "queries": [],
                        "exceptions": [],
                    },
                )
            if "逐组检查重复交付案例" in prompt:
                return answer(
                    prompt,
                    {
                        k: []
                        for k in ("records", "objects", "relations", "changes", "add", "unknown", "addFields")
                    },
                )
            return super().__call__(prompt, **kw)
        finally:
            with self.lock:
                self.active -= 1


class Archive(unittest.TestCase):
    def test_full_mixed_intake_up_to_human_review(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "KOWIKI_MODEL_PROVIDER": "dsh",
                    "KOWIKI_STUDY_WORKERS": "4",
                    "KOWIKI_STUDY_VISION_CALLS": "0",
                },
            )
        )
        self.enterContext(patch.object(fx, "LOC", "out1@1/slide:1"))
        self.enterContext(patch.object(dsh, "available", return_value=True))

        def put(name, data):
            path = root / name
            path.write_bytes(data if isinstance(data, bytes) else data.encode())
            return path

        sources = [put(f"in-{i}.csv", fx.TABLE.replace("R1", f"P{i}")) for i in range(50)]
        past = [put(f"out-{n}.pptx", slides(n)) for n in range(50)]
        refs = [
            put(
                f"handbook-{i}.txt",
                ("规定按期核查。" * 600) + f"第{i}份独有反例，批准展期的需排除。" + ("需要签收凭证。" * 700),
            )
            for i in range(120)
        ]
        for k, n, fn in [
            ("docx", 20, word_image),
            ("xlsx", 20, xlsx_image),
            ("pdf", 10, lambda: bitmap("PDF")),
            ("png", 30, bitmap),
        ]:
            for i in range(n):
                refs.append(put(f"ref-{i}." + k, fn()))

        session = root / "study"
        start(session, "逐一核对借还凭证和缺口", sources, past, references=refs)
        driver = Capture()
        result = pipeline.advance(Session(session, invoke=driver), allow_images=True)
        self.assertEqual(result["next"], "distill")
        self.assertTrue(result["waiting"])
        self.assertEqual(driver.peak, 4)
        self.assertLessEqual(driver.max_bytes, 1_200_000)
        files = result["coverage"]["files"]
        self.assertEqual(len(files), 300)
        self.assertGreater(sum(f["characters"] for f in files), 1_200_000)
        self.assertEqual(len(driver.chunks), sum(f["blocks"] for f in files))
        self.assertTrue(all(f["blocks"] for f in files))
        self.assertGreater(result["coverage"]["merges"], 0)
        for i in range(120):
            key = f"ref{i + 1}@1/line:1"
            pieces = sorted(
                (x["offset"], x["text"])
                for row in driver.chunks
                for x in row["passages"].values()
                if x["source"] == key
            )
            self.assertEqual("".join(v for k, v in pieces), refs[i].read_text(encoding="utf-8"))
        cases = [q["key"] for group in result["families"] for q in group["cases"]]
        expected = [f"out{i}@1/slide:{j}" for i in range(1, 51) for j in range(1, 13)]
        self.assertCountEqual(cases, expected)
        for key, value in {"read": 230, "zoomed": 230, "uncertain": 230, "unread": 20}.items():
            self.assertEqual(result["vision"][key], value)

        # Opening the archive as a draft must preserve every source, including distinct
        # registered copies of a common form. No model or Studio server is needed here.
        from kowiki.builder import bridge, handoff, repository
        from kowiki.workspace.store import Actor, Store

        store = Store(root / "work")
        actor = Actor("开发", "developer", ("team-archive",))
        with patch.object(dsh, "run", side_effect=AssertionError("unexpected inference")):
            plan = handoff.Study(session, "team-archive", "借还凭证")
            key = plan.open(store, actor, False, lambda: actor)
        with store.connection() as db:
            draft = repository.load(db, key, actor, False)
        self.assertFalse(store.projects())
        self.assertEqual(len(draft["docs"]), 300)
        self.assertEqual(set(draft["growth"]["references"].values()), set(draft["docs"]))
        for field in ("coverage", "vision"):
            self.assertEqual(draft["growth"][field], result[field])
        last = draft["growth"]["references"]["ref200@1"]
        self.assertGreater(bridge.study_findings(store, draft, last, 0)["total"], 0)
