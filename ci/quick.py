"""按本地改动选择回归。完整验证仍由 GitHub CI 执行。"""

from __future__ import annotations

import argparse
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check

# First matching prefix per file. Keep integration paths that have no namesake test here.
PYTHON = [
    (("studio/server.py",), ("session_http", "studio.TestServer")),
    (("samples/stock.py", "tests/stock_fixture.py"), ("studio", "business", "visual_quality")),
    (("workspace/applications.py",), ("studio_sdk", "studio_delivery", "project_changes", "session_http")),
    (("builder/wiki_update", "wiki/revision", "quality/editions"), ("wiki_rebase",)),
    (("builder/added_cases", "quality/added_case"), ("added_cases",)),
    (("builder/dispositions",), ("wiki_rebase", "added_cases")),
    (("builder/applicability.py",), ("wiki_applicability.ReleaseApplicability",)),
    (("agent/wiki_review",), ("wiki_applicability.TermReview",)),
    (("agent/artifacts/returned", "agent/artifacts/figures", "agent/artifacts/headings", "agent/artifacts/amounts",
      "workspace/office_return"), ("office_return",)),
    (("workspace/project_delivery",), ("office_return", "wiki_applicability", "wiki_revisions", "wiki_journey")),
    (("agent/wiki", "workspace/knowledge", "builder/wiki",
      "tests/wiki_fixture"), ("wiki_applicability", "wiki_revisions", "wiki_journey")),
    (("agent/authoring/ontology_share", "workspace/ontologies", "builder/ontology_ref",
      "tests/shared_ontology_fixture"), ("ontology_share", "shared_ontology")),
    (("workspace/center",), ("shared_ontology", "wiki_journey")),
    (("wiki/editions",), ("wiki_journey",)),
    (("wiki/", "tests/fixtures/mini/"), ("wiki",)),
    (("builder/live_study",), ("live_study",)),
    (("builder/harness", "workspace/conversation"), ("harness",)),
    (("quality/stability",), ("stability", "recheck")),
    (("builder/recheck",), ("stability", "recheck", "inbox")),
    (("builder/gates",), ("builder", "inbox")),
    (("builder/evolution", "agent/authoring/evolution"), ("evolution", "evolution_builder")),
    (("builder/embedded", "builder/talks", "agent/dsh_session", "agent/dsh-session", "requirements-dsh",
      "tests/scripted_provider"), ("embedded",)),
    (("builder/session_tools", "builder/session_mcp"), ("session_tools", "embedded")),
    (("builder/change_replay", "builder/citations"), ("change_replay", "session_tools")),
    (("agent/authoring/session",), ("session_tools", "evolution_learning")),
    (("workspace/catalog", "agent/catalog", "builder/manuals"), ("catalog_workspace", "shared_catalog")),
    (("workspace/accounts", "studio/accounts"), ("studio_accounts",)),
    (("builder/workflow", "builder/runs"), ("builder", "wiki_applicability.ReleaseApplicability")),
]
FALLBACK = [
    (("agent/",), ("host_contract", "portable_agent")),
    (("builder/",), ("builder",)),
    (("quality/",), ("quality_cli",)),
    (("workspace/",), ("project_changes", "session_http")),
    (("studio/",), ("studio",)),
    (("viewer/",), ("viewer",)),
    (("batch/",), ("batch",)),
]
WEB = [
    (("start.js", "account.", "session.js", "index.html", "builder.html", "app.js", "builder.js"), "session"),
    (("build-recheck", "build-acceptance", "build-criteria", "todo-inbox"), "recheck"),
    (("office-return", "case-"), "office_return"),
    (("wiki-", "centers.", "knowledge", "project-delivery", "build-knowledge",
      "build-verification", "workspace-shell"), "wiki"),
    (("live-study", "study-inbox"), "live_study"),
    (("draft-updates",), "draft_updates"),
    (("harness",), "harness"),
    (("ontology-center", "ontology-reference"), "shared_ontology"),
    (("ontology-evolution",), "evolution"),
    (("talk.", "change-replay"), "talk"),
    (("build-catalog", "build-manual"), "catalog"),
    (("build-study", "study-progress"), "study"),
    (("decision-",), "decision"),
    (("correction-",), "correction"),
]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=check.ROOT)


def changes(base):
    ref = git("merge-base", "--", "HEAD", base).decode().strip() if base else "HEAD"
    # Disabling rename detection includes both sides of a move, even across modules.
    tracked = git("diff", "--no-renames", "--name-only", "-z", ref, "--")
    new = git("ls-files", "--others", "--exclude-standard", "-z")
    return ref, sorted(os.fsdecode(p) for p in (tracked + new).split(b"\0") if p)


def browser_id(case):
    _, path, *args = case.command
    key = Path(path).stem.removesuffix("_browser")
    if case.document:
        return key + ":document"
    return key + "".join(":" + arg.removeprefix("--") for arg in args)


def unit(name):
    return check.Case(name, [*check.PYTHON, "-m", "unittest", "-fv", "kowiki.tests." + name], "OK")


def select(paths):
    python = web = tools = False
    tests, browsers, unknown = set(), set(), []
    for path in paths:
        if path.startswith(("ci/", ".github/workflows/", "deploy/offline/assemble.py")):
            tools = True
            continue
        if path.startswith("docs/") or path in ("README.md", "AGENTS.md", "CLAUDE.md", ".github/PULL_REQUEST_TEMPLATE.md"):
            continue
        if not path.startswith("kowiki/"):
            unknown.append(path)
            continue
        name = path.removeprefix("kowiki/")
        if name.startswith("studio/web/"):
            web = True
            file = name.removeprefix("studio/web/")
            browsers.add(next((key for prefixes, key in WEB if file.startswith(prefixes)), "agent"))
        elif name.startswith("tests/") and name.endswith("_browser.cjs"):
            browsers.add(Path(name).stem.removesuffix("_browser"))
        elif name == "tests/browser_accounts.cjs":
            browsers.update(("session", "live_study"))
        elif re.fullmatch(r"tests/test_\w+\.py", name) and (check.ROOT / path).is_file():
            tests.add(Path(name).stem)
        else:
            python = True
            targets = next((t for prefixes, t in PYTHON if name.startswith(prefixes)), ())
            if not targets:
                stem = Path(name).stem
                if name.endswith(".py") and (check.ROOT / f"kowiki/tests/test_{stem}.py").is_file():
                    targets = (stem,)
                else:
                    targets = next((t for prefixes, t in FALLBACK if name.startswith(prefixes)), ())
            if "studio" in targets:
                browsers.add("studio")
            if not targets:
                unknown.append(path)
            tests.update("test_" + t for t in targets)

    py, rules, js = check.boundaries()
    cases = [case for case, needed in ((py, python or tools), (rules, tools), (js, web or tools)) if needed]
    for test in sorted(tests):
        if "." not in test or test.split(".")[0] not in tests:
            cases.append(unit(test))
    found = set()
    for case in check.browsers():
        family = browser_id(case).split(":")[0]
        if family in browsers:
            cases.append(case)
            found.add(family)
    unknown.extend(f"未登记的浏览器场景 {key}" for key in sorted(browsers - found))
    return cases, unknown


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="只列出将执行的检查")
    target = parser.add_mutually_exclusive_group()
    target.add_argument("--base", help="从与指定提交的共同祖先开始，包括当前工作区")
    target.add_argument("--test", help="仅跑一个 Python 测试模块、类或方法，例如 test_wiki_applicability.ReleaseApplicability")
    available = {browser_id(case): case for case in check.browsers()}
    target.add_argument("--browser", choices=available, help="仅跑指定的浏览器场景")
    args = parser.parse_args(argv)
    if args.test:
        if not re.fullmatch(r"test_\w+(?:\.\w+)*", args.test):
            parser.error("请指定 test_模块名[.类名[.方法名]]")
        cases = [unit(args.test)]
    elif args.browser:
        cases = [available[args.browser]]
    else:
        try:
            ref, paths = changes(args.base)
        except (OSError, subprocess.CalledProcessError) as exc:
            parser.error(f"无法获取 Git 差异，请检查基线或指定单项：{exc}")
        if not paths:
            print("没有检测到改动。检查已提交的分支可用 --base origin/main。")
            return 0
        cases, unknown = select(paths)
        cases.insert(0, check.Case("Git 差异格式", ["git", "diff", "--check", ref, "--"], ""))
        for path in unknown:
            print(f"未匹配专项回归，请补选测试或在 CI 核对：{path}")
    print(f"本地选中 {len(cases)} 项，完整结果以同一提交的 GitHub CI 为准。")
    for case in cases:
        key = browser_id(case) if check.is_browser(case.command) else ""
        print(f"  {case.name}" + (f"  (--browser {key})" if key else ""))
    if not args.list:
        for case in cases:
            if not case.run()["ok"]:
                return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
