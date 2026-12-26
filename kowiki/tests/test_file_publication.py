"""Exercise real filesystem semantics on each runner using synthetic data only."""

import errno
import io
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import NamedTemporaryFile, TemporaryDirectory
from threading import Barrier
from unittest.mock import patch

from kowiki import _files, registry
from kowiki.agent.authoring.session import Session, inputs_only, load, save, staging


def denial(code):
    exc = PermissionError("simulated file in use")
    exc.winerror = code
    return exc


class Publication(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))

    def test_marker_survives_a_competing_writer_and_releases_on_error(self):
        marker = self.root / ".writing"
        with self.assertRaisesRegex(ValueError, "rejected"):
            with _files.exclusive_marker(marker):
                with self.assertRaises(FileExistsError):
                    with _files.exclusive_marker(marker):
                        self.fail("both writers entered")
                self.assertTrue(marker.is_file())
                raise ValueError("rejected")
        self.assertFalse(marker.exists())
        with _files.exclusive_marker(marker):
            self.assertTrue(marker.is_file())
        self.assertFalse(marker.exists())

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

    def test_failed_serialization_or_replace_preserves_previous_record(self):
        path = self.root / "intake.json"
        save(path, {"original": 1})
        with self.assertRaises(ValueError):
            save(path, {"partial": float("nan")})
        with patch.object(Path, "replace", side_effect=denial(32)), patch.object(_files, "sleep") as pause:
            with self.assertRaises(PermissionError) as error:
                save(path, {"changed": 2})
        self.assertEqual(error.exception.winerror, 32)
        self.assertGreater(pause.call_count, 0)
        self.assertLess(sum(call.args[0] for call in pause.call_args_list), 2)
        self.assertEqual(load(path), {"original": 1})
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_read_progress_during_replace_retries_only_the_read(self):
        path = self.root / "reading-progress.json"
        # Windows open() may surface only errno 13, with no native winerror.
        for error in (PermissionError(errno.EACCES, "busy"), denial(5), denial(32), denial(33)):
            with (
                self.subTest(error=error),
                patch.object(_files, "_WINDOWS", True),
                patch.object(Path, "open", side_effect=[error, io.BytesIO(b'{"completed": 1}')]) as opened,
                patch.object(_files, "sleep") as pause,
            ):
                self.assertEqual(load(path), {"completed": 1})
                pause.assert_called_once()
                self.assertEqual(opened.call_count, 2)

    def test_read_failure_is_bounded_and_unrelated_errors_are_not_retried(self):
        path = self.root / "reading-progress.json"
        error = PermissionError(errno.EACCES, "denied")
        for windows, exc, transient in (
            (True, error, True), (False, error, False),
            (True, FileNotFoundError(), False), (True, denial(17), False),
        ):
            with (
                self.subTest(windows=windows, exc=exc),
                patch.object(_files, "_WINDOWS", windows),
                patch.object(Path, "open", side_effect=exc),
                patch.object(_files, "sleep") as pause,
            ):
                with self.assertRaises(type(exc)) as raised:
                    load(path)
                self.assertIs(raised.exception, exc)
                self.assertEqual(pause.called, transient)
                self.assertLess(sum(call.args[0] for call in pause.call_args_list), 2)

    @unittest.skipUnless(os.name == "nt", "requires Windows file sharing")
    def test_windows_read_waits_for_release_then_reads_the_new_record(self):
        # The default delete-on-close Windows handle prevents an ordinary open.
        with NamedTemporaryFile(dir=self.root) as held:
            path = Path(held.name)

            def release(_):
                held.close()
                save(path, {"completed": 2})

            with patch.object(_files, "sleep", side_effect=release) as pause:
                self.assertEqual(load(path), {"completed": 2})
                pause.assert_called_once()

    def test_retry_only_the_final_rename_on_windows_sharing_errors(self):
        rename = Path.rename
        for code in (5, 32, 33):
            path = self.root / str(code)
            attempts = []
            builds = []

            def locked(source, dest):
                self.assertFalse(path.exists())
                attempts.append(source)
                if len(attempts) < 3:
                    raise denial(code)
                return rename(source, dest)

            with self.subTest(winerror=code), patch.object(Path, "rename", locked), patch.object(_files, "sleep"):
                with staging(path) as draft:
                    builds.append(draft)
                    draft.mkdir()
                    (draft / "complete").write_bytes(b"ready")
                self.assertEqual(attempts, builds * 3)
                self.assertEqual(len(builds), 1)
                self.assertEqual((path / "complete").read_bytes(), b"ready")

    def test_keep_original_empty_folder_and_do_not_retry_other_errors(self):
        path = self.root / "empty"
        path.mkdir()
        with patch.object(_files, "_WINDOWS", True), patch.object(_files, "sleep") as pause:
            with patch.object(Path, "rename", side_effect=denial(17)), self.assertRaises(PermissionError):
                with staging(path) as draft:
                    draft.mkdir()
            pause.assert_not_called()
        self.assertEqual(list(path.iterdir()), [])
        self.assertEqual(list(self.root.iterdir()), [path])

    def test_never_remove_files_added_by_a_competing_import(self):
        path = self.root / "concurrent"
        path.mkdir()
        with patch.object(_files, "_WINDOWS", True), self.assertRaises(OSError):
            with staging(path) as draft:
                draft.mkdir()
                (draft / "incoming").write_bytes(b"1")
                (path / "winner").write_bytes(b"2")
        self.assertEqual(list(path.iterdir()), [path / "winner"])
        self.assertEqual((path / "winner").read_bytes(), b"2")

    @unittest.skipUnless(os.name == "nt", "requires Windows file sharing")
    def test_real_windows_reader_releases_between_attempts(self):
        path = self.root / "state.json"
        save(path, {"version": 1})
        with path.open("rb") as reader:
            def release(_):
                self.assertEqual(load(path), {"version": 1})
                reader.close()

            with patch.object(_files, "sleep", side_effect=release) as pause:
                save(path, {"version": 2})
                pause.assert_called()
        self.assertEqual(load(path), {"version": 2})
        self.assertEqual(list(self.root.iterdir()), [path])
