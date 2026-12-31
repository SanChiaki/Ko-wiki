"""Check local selection and timeout handling without running the product suites."""

import io
import subprocess
from contextlib import redirect_stdout
from unittest import TestCase
from unittest.mock import patch

import check
import quick


def completed(status, output):
    return subprocess.CompletedProcess([], status, stdout=output)


# The server may also report an assertion when the timed-out client closes stdin.
TIMEOUT = """locator.fill: Timeout 30000ms exceeded.
Call log:
  - waiting for login
    at signIn (browser_accounts.cjs:12:14) {
  name: 'TimeoutError'
}
Traceback (most recent call last):
AssertionError
"""


class Retry(TestCase):
    def setUp(self):
        self.case = next(c for c in check.browsers() if c.document)
        self.log = io.StringIO()
        output = patch("sys.stdout", self.log)
        output.start()
        self.addCleanup(output.stop)

    def test_only_failed_variant_restarts_with_same_marker_env_and_timeout(self):
        previous = check.browsers()[0]
        following = check.browsers()[1]
        with patch.object(subprocess, "run", side_effect=[
            completed(0, previous.marker), completed(1, TIMEOUT),
            completed(0, self.case.marker), completed(0, following.marker),
        ]) as invoke:
            results = [case.run() for case in (previous, self.case, following)]
        self.assertTrue(all(row["ok"] for row in results))
        self.assertEqual([r["attempts"] for r in results], [1, 2, 1])
        calls = invoke.call_args_list
        self.assertEqual(calls[1], calls[2])
        self.assertEqual(calls[1].kwargs["env"]["KO_TEST_DOCUMENT"], "1")
        self.assertEqual(calls[1].kwargs["timeout"], self.case.timeout)
        self.assertIn("Timeout 30000ms", self.log.getvalue())

    def test_process_timeout_is_bounded_and_cannot_hide_missing_marker(self):
        first = subprocess.TimeoutExpired(self.case.command, self.case.timeout, output=b"partial")
        for second in (first, completed(0, ""), completed(1, TIMEOUT)):
            with self.subTest(second=second), patch.object(subprocess, "run", side_effect=[first, second]) as invoke:
                self.assertFalse(self.case.run()["ok"])
                self.assertEqual(invoke.call_count, 2)
        self.assertIn("partial", self.log.getvalue())

    def test_assertion_missing_marker_and_infrastructure_errors_do_not_retry(self):
        for failure in (completed(1, "AssertionError: expected timeout\n" + TIMEOUT),
                        completed(1, "Error: Timeout"), completed(0, TIMEOUT), FileNotFoundError()):
            with self.subTest(failure=failure), patch.object(subprocess, "run", side_effect=[failure]) as invoke:
                self.assertFalse(self.case.run()["ok"])
                self.assertEqual(invoke.call_count, 1)

    def test_process_deadline_after_an_assertion_is_not_a_retryable_timeout(self):
        error = subprocess.TimeoutExpired(self.case.command, 1, output="AssertionError: incorrect result")
        with patch.object(subprocess, "run", side_effect=error) as invoke:
            self.assertFalse(self.case.run()["ok"])
            self.assertEqual(invoke.call_count, 1)

    def test_no_tests_is_not_a_pass(self):
        with patch.object(subprocess, "run", return_value=completed(0, "Ran 0 tests in 0s\nOK")):
            self.assertFalse(quick.unit("test_studio.Workspace").run()["ok"])

    def test_never_repeat_a_python_suite(self):
        with patch.object(subprocess, "run", side_effect=subprocess.TimeoutExpired([], 1)) as invoke:
            self.assertFalse(check.boundaries()[1].run()["ok"])
            self.assertEqual(invoke.call_count, 1)


class Selection(TestCase):
    def test_local_change_and_full_module_do_not_duplicate_a_class(self):
        paths = ["kowiki/builder/applicability.py"]
        selected, unknown = quick.select(paths)
        self.assertFalse(unknown)
        self.assertEqual(selected, [check.boundaries()[0], quick.unit("test_wiki_applicability.ReleaseApplicability")])
        selected, _ = quick.select(paths + ["kowiki/tests/test_wiki_applicability.py"])
        self.assertEqual(selected, [check.boundaries()[0], quick.unit("test_wiki_applicability")])

    def test_wiki_uses_integration_tests_before_namesake_and_deduplicates_browser(self):
        selected, unknown = quick.select([
            "kowiki/workspace/knowledge.py", "kowiki/studio/web/knowledge-center.js",
            "kowiki/studio/web/wiki-scope.js", "kowiki/tests/wiki_browser.cjs",
        ])
        self.assertFalse(unknown)
        self.assertIn(quick.unit("test_wiki_journey"), selected)
        self.assertEqual([quick.browser_id(c) for c in selected if c in check.browsers()], ["wiki"])

    def test_stock_fixture_runs_project_checks_and_authenticated_browser(self):
        selected, unknown = quick.select(["kowiki/tests/stock_fixture.py", "kowiki/samples/stock.py"])
        self.assertFalse(unknown)
        for name in ("studio", "business", "visual_quality"):
            self.assertIn(quick.unit("test_" + name), selected)
        self.assertEqual([quick.browser_id(c) for c in selected if c in check.browsers()], ["studio"])

    def test_docs_tools_and_unmatched_files(self):
        self.assertEqual(quick.select(["README.md", "docs/architecture.md"]), ([], []))
        self.assertEqual(quick.select(["ci/check.py"]), (check.boundaries(), []))
        self.assertEqual(quick.select(["other.py"]), ([], ["other.py"]))
        self.assertTrue(quick.select(["kowiki/tests/unregistered_browser.cjs"])[1])

    def test_all_routes_resolve_and_each_browser_variant_is_distinct(self):
        for _, targets in quick.PYTHON + quick.FALLBACK:
            for target in targets:
                path = check.ROOT / "kowiki/tests" / ("test_" + target.split(".")[0] + ".py")
                self.assertTrue(path.is_file(), path)
        keys = {quick.browser_id(c) for c in check.browsers()}
        self.assertEqual(len(keys), len(check.browsers()))
        self.assertTrue(all(key in keys for _, key in quick.WEB))
        cases, _ = quick.select(["kowiki/tests/learning_browser.cjs"])
        self.assertEqual({quick.browser_id(c) for c in cases}, {"learning", "learning:document", "learning:archived"})

    def test_branch_and_untracked_files_including_non_ascii_paths(self):
        with patch.object(quick, "git", side_effect=[b"abc\n", b"old\0new\0", "新 文件\0".encode()]) as git:
            self.assertEqual(quick.changes("origin/main"), ("abc", ["new", "old", "新 文件"]))
            self.assertEqual(git.call_args_list[0].args, ("merge-base", "--", "HEAD", "origin/main"))
            self.assertIn("--no-renames", git.call_args_list[1].args)
            self.assertIn("abc", git.call_args_list[1].args)
            self.assertIn("--exclude-standard", git.call_args_list[2].args)

    def test_list_is_dry_and_explicit_targets_need_no_git(self):
        with patch.object(quick, "git", side_effect=AssertionError), redirect_stdout(io.StringIO()):
            with patch.object(check.Case, "run", return_value={"ok": False}) as run:
                self.assertEqual(quick.main(["--list", "--browser", "catalog:versioned"]), 0)
                run.assert_not_called()
                self.assertEqual(quick.main(["--test", "test_session_http.SessionHTTP"]), 1)
                run.assert_called_once()

    def test_quick_stops_on_first_failure(self):
        with patch.object(quick, "changes", return_value=("HEAD", ["ci/check.py"])), redirect_stdout(io.StringIO()):
            with patch.object(check.Case, "run", side_effect=[{"ok": True}, {"ok": False}]) as run:
                self.assertEqual(quick.main([]), 1)
                self.assertEqual(run.call_count, 2)
