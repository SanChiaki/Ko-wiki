"""Exercise real filesystem semantics on each runner using synthetic data only."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest

from kowiki import registry
from kowiki.agent.authoring.session import Session, inputs_only, staging


class Publication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_publish_once_leaves_only_the_complete_file(self):
        path = self.root / "资料.yaml"
        registry.write_once(path, "版本: 1\n")
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            registry.write_once(path, b"another version")
        self.assertEqual(path.read_bytes(), "版本: 1\n".encode())
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_parallel_publishers_never_replace_a_winner(self):
        path = self.root / "snapshot"
        barrier = Barrier(4)

        def publish(i):
            payload = bytes([i]) * 100_000
            barrier.wait(timeout=10)
            try:
                registry.write_once(path, payload)
            except ValueError:
                return None
            return payload

        with ThreadPoolExecutor(max_workers=4) as pool:
            winners = [v for v in pool.map(publish, range(4)) if v is not None]
        self.assertEqual(winners, [path.read_bytes()])
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_stage_to_preexisting_empty_directory(self):
        path = self.root / "已建空目录"
        path.mkdir()
        with staging(path) as draft:
            draft.mkdir()
            (draft / "one").write_bytes(b"1")
            (draft / "two").write_bytes(b"2")
            self.assertEqual(list(path.iterdir()), [])
        self.assertEqual(sorted(p.name for p in path.iterdir()), ["one", "two"])
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_inputs_only_predict_and_resume(self):
        inputs = [("清单.csv", "编号,数量\nA,2\n".encode())]
        for already_exists in (False, True):
            with self.subTest(empty=already_exists):
                predict = self.root / str(already_exists) / "predict"
                if already_exists:
                    predict.mkdir(parents=True)
                result = inputs_only(predict, "核对清单", inputs)
                self.assertEqual(result.manifest, Session(predict).manifest)
                self.assertEqual(inputs_only(predict, "核对清单", inputs).manifest, result.manifest)
                self.assertEqual(result.source.blob("in1@1")[1], inputs[0][1])
                with self.assertRaises(ValueError):
                    inputs_only(predict, "核对清单", [("清单.csv", b"changed")])
