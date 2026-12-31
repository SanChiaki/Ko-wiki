"""Run the exact host-independent and web contract used by required CI."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import NamedTuple

ROOT = Path(__file__).resolve().parents[1]
# The isolated (-I) checks ignore PYTHONUTF8. Their piped output is read as UTF-8.
PYTHON = [sys.executable, "-X", "utf8", "-B"]
AUTHORING = r"""
import importlib.util
from pathlib import Path
import sys

root = Path.cwd()
sys.path.insert(0, str(root))
import kowiki
assert Path(kowiki.__file__).resolve().parent == root / "kowiki"
for module in ("studio", "viewer", "workspace", "builder", "quality", "sdk", "adaptive", "samples"):
    assert importlib.util.find_spec("kowiki." + module) is None
from kowiki.agent.authoring.__main__ import main
from kowiki.agent.authoring.session import Session
from kowiki.agent.runtime import Run

Path("sample.csv").write_text("编号,数量\nE1,2\n", encoding="utf-8")
Path("prior.txt").write_text("E1 已归还 2 件，数量待复核。", encoding="utf-8")
Path("focus.txt").write_text("关注凭证和归还日期。", encoding="utf-8")
sys.argv = ["agent.authoring", "--dir", "session", "init", "--goal", "核对归还",
            "--input", "sample.csv", "--history", "prior.txt", "--elements", "focus.txt"]
assert main() == {"status": "registered"}
data = Session(Path("session"))
assert data.manifest["preset"] == 0
assert [f["role"] for f in data.manifest["files"]] == ["input", "history", "reference"]
assert data.manifest["elementRefs"] == ["ref1@1"]
assert set(data.references) == {"ref1@1"} and all(key.startswith("out1@1/") for key in data.examples)
for name, role in [("sample.csv", "历史输入"), ("prior.txt", "历史交付"), ("focus.txt", "通用参考")]:
    group = Path("materials", role, "子目录")
    group.mkdir(parents=True)
    Path(name).rename(group / name)
sys.argv = ["agent.authoring", "--dir", "from-folder", "init", "--goal", "核对归还",
            "--folder", "materials", "--summary"]
receipt = main()
assert receipt["registered"] == {"input": 1, "history": 1, "reference": 1}
sys.argv = ["agent.authoring", "--dir", "from-folder", "status", "--summary"]
assert main() == receipt and not Path("from-folder", "calls").exists()
print("独立登记完成")
"""
HEADLESS = """
import importlib.util
import pathlib
import sys
import unittest

root = pathlib.Path.cwd()
sys.path.insert(0,str(root))
import kowiki
assert pathlib.Path(kowiki.__file__).resolve().parent == root / "kowiki"
assert not (root / "kowiki" / "studio").exists()
assert importlib.util.find_spec("kowiki.studio") is None
assert importlib.util.find_spec("kowiki.viewer") is None

suite, = sys.argv[1:]
if suite == "conversation":
    from kowiki.tests import test_harness, test_dialogue, test_canvas_feedback
    modules = (test_harness, test_dialogue, test_canvas_feedback)
elif suite == "talk":
    from kowiki.tests import test_change_replay, test_session_tools, test_embedded
    modules = (test_change_replay, test_session_tools, test_embedded)
elif suite == "archive":
    from kowiki.tests import test_mixed_study
    modules = (test_mixed_study,)
elif suite == "study":
    from kowiki.tests import test_complete_study, test_multimodal_study, test_unified_study, test_streaming_study
    from kowiki.tests import test_study_checkpoints, test_verify_resume, test_ontology_study, test_record_learning
    from kowiki.tests import test_study_pilots, test_pilot_host, test_study_inquiry, test_current_host
    modules = (test_complete_study, test_multimodal_study, test_unified_study, test_streaming_study,
               test_study_checkpoints, test_verify_resume, test_ontology_study, test_record_learning,
               test_study_pilots, test_pilot_host, test_study_inquiry, test_current_host)
elif suite == "catalog":
    from kowiki.tests import test_manual_catalog, test_catalog_workspace, test_shared_catalog
    modules = (test_manual_catalog, test_catalog_workspace, test_shared_catalog)
elif suite == "wiki":
    from kowiki.tests import test_wiki_journey, test_wiki_revisions, test_wiki_applicability
    modules = (test_wiki_journey, test_wiki_revisions, test_wiki_applicability)
elif suite == "delivery":
    from kowiki.tests import test_case_offers, test_office_return
    modules = (test_office_return, test_case_offers)
elif suite == "knowledge":
    from kowiki.tests import (
        test_decision_cases, test_knowledge, test_live_study, test_reading, test_study_references,
        test_evolution, test_evolution_learning, test_evolution_builder, test_progressive, test_paired_evidence,
    )
    modules = (
        test_decision_cases, test_knowledge, test_live_study, test_reading, test_study_references,
        test_evolution, test_evolution_learning, test_evolution_builder, test_progressive, test_paired_evidence,
    )
else:
    assert suite == "contract"
    from kowiki.tests import (
        test_discovery, test_host_contract, test_portable_agent, test_trial_project,
        test_quality_cli, test_delivery_budget, test_visual_quality, test_tabular_delivery, test_bound_delivery,
        test_option_decisions, test_alternatives, test_historical_reference, test_delivery_context, test_light_study,
    )
    modules = (
        test_discovery, test_host_contract, test_portable_agent, test_trial_project,
        test_quality_cli, test_delivery_budget, test_visual_quality, test_tabular_delivery, test_bound_delivery,
        test_option_decisions, test_alternatives, test_historical_reference, test_delivery_context, test_light_study,
    )
loader = unittest.defaultTestLoader
tests = [loader.loadTestsFromModule(module) for module in modules]
assert all(t.countTestCases() for t in tests)
result = unittest.TextTestRunner(verbosity=2).run(unittest.TestSuite(tests))
assert not any(m == "kowiki.studio" or m.startswith("kowiki.studio.") for m in sys.modules)
if not result.wasSuccessful() or result.skipped or not result.testsRun:
    raise SystemExit(1)
print("完全移除 Studio 目录后通过", result.testsRun, "个测试")
if suite == "contract":
    print("逐项一致", "、".join(test_host_contract.CHECKS))
"""


def environment():
    # CI must never use local credentials or a real provider. Only explicit synthetic
    # fixtures in tests are allowed to supply a model.
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(
            (
                "KOWIKI_",
                "KO_TEST_",
                "DSH_",
                "DEEPSEEK_",
                "OPENAI_",
                "PYTHONPATH",
                "PYTHONOPTIMIZE",
            )
        )
    }
    env.update(
        PYTHON=sys.executable,
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONUTF8="1",
        NODE_PATH=str(ROOT / "ci/node_modules"),
    )
    return env


class Case(NamedTuple):
    name: str
    command: list[str]
    marker: str
    timeout: int = 200
    document: bool = False

    def run(self):
        return run(self.name, self.command, marker=self.marker, timeout=self.timeout, document=self.document)


FAILURE = re.compile(r"(?m)^\s*(?:\w*Error\b|Traceback |FAIL\b)")


def playwright_timeout(output):
    # A failed login can also produce a Python traceback during server teardown.
    # Only trust the original Playwright error, never a timeout quoted by an assertion.
    error = re.search(r"(?m)^(?:locator|page|frame|browserType)\.\w+: Timeout \d+ms exceeded\.", output)
    return bool(
        error
        and not FAILURE.search(output, 0, error.start())
        and re.search(r"(?m)^\s*name: 'TimeoutError'\s*$", output[error.end():])
    )


def attempt(command, cwd, marker, timeout, document):
    try:
        p = subprocess.run(
            command,
            check=False,
            cwd=cwd,
            env={**environment(), **({"KO_TEST_DOCUMENT": "1"} if document else {})},
            timeout=timeout,
            text=True,
            encoding="utf-8",
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output = p.stdout
        if "-m" in command and "unittest" in command and "Ran 0 tests" in output:
            print(output, flush=True)
            return "failed"
        if p.returncode == 0 and marker in output:
            print("\n".join(output.splitlines()[-4:]), flush=True)
            return "passed"
        print(output, flush=True)
        if marker and marker not in output:
            print(f"缺少完成标记 {marker}")
        if p.returncode != 0 and playwright_timeout(output):
            return "timeout"
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout or ""
        if isinstance(output, bytes):
            output = output.decode("utf-8", errors="replace")
        if output:
            print(output, flush=True)
        print(f"进程超过 {timeout} 秒", flush=True)
        if FAILURE.search(output) and not playwright_timeout(output):
            return "failed"
        return "timeout"
    except OSError as exc:
        print(str(exc), flush=True)
    return "failed"


def is_browser(command):
    return len(command) >= 2 and command[0] == "node" and command[1].endswith("_browser.cjs")


def run(label, command, *, cwd=ROOT, marker="", timeout=200, document=False):
    print(f"\n── {label} ──", flush=True)
    start = time.monotonic()
    status = attempt(command, cwd, marker, timeout, document)
    # A browser case owns its fixtures. Never replay a whole Python suite or a
    # partially populated authoring directory to recover one timed-out command.
    retry = status == "timeout" and is_browser(command)
    if retry:
        print(f"超时，仅重试一次：{label}", flush=True)
        status = attempt(command, cwd, marker, timeout, document)
    return {
        "name": label, "ok": status == "passed", "seconds": round(time.monotonic() - start, 2),
        "attempts": 2 if retry else 1,
    }


def isolated():
    with tempfile.TemporaryDirectory(prefix="ko-no-http-") as tmp:
        root = Path(tmp).resolve()
        # Neither a mocked import nor a special branch of the engine. Remove the host.
        for folder in ("kowiki", "examples"):
            shutil.copytree(
                ROOT / folder,
                root / folder,
                ignore=shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules"),
            )
        shutil.rmtree(root / "kowiki/studio")
        shutil.rmtree(root / "kowiki/viewer")
        # Keep the 200 s deadline per process. The catalog, Wiki and Office return workflows
        # each build and release Agents, so run them separately in the same host-free tree.
        checks = [
            run(label, [*PYTHON, "-I", "-c", HEADLESS, suite], cwd=root, marker=marker)
            for suite, label, marker in (
                ("contract", "移除 Studio 后构建、回放、运行、双入口逐项对照和独立评测", "逐项一致"),
                ("catalog", "移除 Studio 后验证手册、共享目录与项目授权", "完全移除 Studio 目录后通过"),
                ("wiki", "移除 Studio 后验证 Wiki 学习、按项目查证与定稿", "完全移除 Studio 目录后通过"),
                ("delivery", "移除 Studio 后验证传回 Office 改稿、数字核对与定稿", "完全移除 Studio 目录后通过"),
                ("knowledge", "移除 Studio 后验证知识引用、决策回放、学习进度和本体演进", "完全移除 Studio 目录后通过"),
                ("conversation", "移除 Studio 后验证对话、访谈与画布反馈", "完全移除 Studio 目录后通过"),
                ("talk", "移除 Studio 后合入前重跑、对话工具与 DSH 接续", "完全移除 Studio 目录后通过"),
                ("study", "移除 Studio 后图文通读、知识建库和能力分流", "完全移除 Studio 目录后通过"),
                ("archive", "移除 Studio 后 300 份混合资料学习至人工复核", "完全移除 Studio 目录后通过"),
            )
        ]
        package = root / "kowiki"
        for folder in package.iterdir():
            if folder.is_dir() and folder.name not in {"protocols", "agent"}:
                shutil.rmtree(folder)
        for filename in ("cli.py", "__main__.py", "sdk.py"):
            (package / filename).unlink()
        shutil.rmtree(root / "examples")
        checks.append(
            run(
                "移除工作区和构建服务后从零登记历史资料",
                [*PYTHON, "-I", "-c", AUTHORING],
                cwd=root,
                marker="独立登记完成",
            )
        )
        return checks


def boundaries():
    return [
        Case("Python 依赖与业务边界", [*PYTHON, "ci/boundaries.py"], marker="0 项违规"),
        Case(
            "反向依赖、提示词、结果改写等反例",
            [
                *PYTHON,
                "-m",
                "unittest",
                "discover",
                "-s",
                "ci",
                "-p",
                "test_*.py",
            ],
            marker="OK",
        ),
        Case(
            "网页脚本、模型通道与评分规则",
            ["node", "ci/web-boundaries.cjs"],
            marker="0 项违规",
        ),
    ]


def browsers():
    return [
        Case(
            "两个入口独立登录、加载失败恢复与跨标签退出",
            ["node", "kowiki/tests/session_browser.cjs"],
            marker="PASS · account switch, wrong password, change password, session revocation and tab sign-out",
            timeout=100,
        ),
        Case(
            "Agent 中心按账号、团队和构建权限显示入口",
            ["node", "kowiki/tests/builder_scopes_browser.cjs"],
            marker="PASS · user, project-only, disabled, team-scoped growth and component creation",
        ),
        Case(
            "Harness 一键学习后登录 Studio 接续 Agent 草稿",
            ["node", "kowiki/tests/study_handoff_browser.cjs"],
            marker="OK Harness study to one editable Agent",
            timeout=90,
        ),
        Case(
            "Harness 登记 Agent、学习中试用、证据修正与接续访谈",
            ["node", "kowiki/tests/live_study_browser.cjs"],
            marker="OK live Harness registration",
            timeout=100,
        ),
        Case(
            "知识批次形成要素本体，保留判断依据和配对缺口",
            ["node", "kowiki/tests/ontology_study_browser.cjs"],
            marker="OK read-only ontology checkpoint",
            timeout=90,
        ),
        Case(
            "学习试点、已核片段、提问送达和待答期间继续学习",
            ["node", "kowiki/tests/pilots_browser.cjs"],
            marker="OK learning pilots, visible delivery, continued work and authenticated replies",
            timeout=120,
        ),
        Case(
            "批量全量学习、图像授权、原图与局部回查",
            ["node", "kowiki/tests/study_browser.cjs"],
            marker="OK full study, approved image and crop, concurrent files",
            timeout=120,
        ),
        Case(
            "共用本体发布、两个 Agent 引用、修改建议与核对换版",
            ["node", "kowiki/tests/shared_ontology_browser.cjs"],
            marker="OK shared ontology published",
            timeout=100,
        ),
        Case(
            "本体演进提案、依赖迁移、回放与人工复核",
            ["node", "kowiki/tests/evolution_browser.cjs"],
            marker="OK ontology evolution draft",
            timeout=100,
        ),
        Case(
            "和 DSH 谈评测差异、提问、重跑对比、本人合入与停止",
            ["node", "kowiki/tests/talk_browser.cjs"],
            marker="OK conversation, question, replay, personal merge, stop and record",
            timeout=120,
        ),
        Case(
            "和 DSH 一起学习、确认访谈纪要、复核本体修改",
            ["node", "kowiki/tests/talk_browser.cjs", "--learning"],
            marker="OK learning conversation, confirmed interview, ontology group review",
            timeout=120,
        ),
        Case(
            "决策要素、输入输出与逻辑溯源、隔离回放与评测",
            ["node", "kowiki/tests/decision_browser.cjs"],
            marker="OK decision evidence",
            timeout=120,
        ),
        Case(
            "历史配对、复算与双版本学习进度",
            ["node", "kowiki/tests/record_browser.cjs"],
            marker="OK paired records, persisted trial only",
            timeout=120,
        ),
        Case(
            "访谈修订复测、人工更正与独立业务验收",
            ["node", "kowiki/tests/correction_browser.cjs"],
            marker="OK paired corrections, reviewed amendments, sealed business checks",
            timeout=120,
        ),
        Case(
            "桌面浏览器构建、发布、使用、改稿、评测及反馈",
            ["node", "kowiki/tests/agent_browser.cjs"],
            marker="OK release, portable bundle",
            timeout=300,
        ),
        Case(
            "独立知识库、构建引用、项目补查、补证、定稿与重开",
            ["node", "kowiki/tests/wiki_browser.cjs"],
            marker="OK Wiki edition, Agent references",
            timeout=120,
        ),
        Case(
            "待办首页、一页验收、改动后重跑与签认",
            ["node", "kowiki/tests/recheck_browser.cjs"],
            marker="OK 改动后一键重跑与签认单",
            timeout=120,
        ),
        Case(
            "重跑前列出的文件与模型实际读到的一致",
            ["node", "kowiki/tests/recheck_browser.cjs", "--inputs"],
            marker="OK 重跑前列出的文件与模型读到的一致",
            timeout=120,
        ),
        Case(
            "学完的草稿换知识版本、逐条处理和撤回",
            ["node", "kowiki/tests/draft_updates_browser.cjs"],
            marker="OK knowledge edition switched",
            timeout=120,
        ),
        Case(
            "学完的草稿追加历史项目、对照差异和撤下",
            ["node", "kowiki/tests/draft_updates_browser.cjs", "--projects"],
            marker="OK added project compared",
            timeout=120,
        ),
        Case(
            "传回 Office 改稿、逐处核对、定稿及同意作为团队案例",
            ["node", "kowiki/tests/office_return_browser.cjs"],
            marker="OK returned PPT listed",
            timeout=90,
        ),
        Case(
            "共享目录提取、授权、锁版和依据回查",
            ["node", "kowiki/tests/catalog_browser.cjs"],
            marker="项目选版、取值、回查与撤权通过",
            timeout=120,
        ),
        Case(
            "同一实例多配置审核、逐行取值和撤权",
            ["node", "kowiki/tests/catalog_browser.cjs", "--configured"],
            marker="同一属性多配置审核、自动选值与撤权通过",
            timeout=120,
        ),
        Case(
            "同系列版本范围授权、读取与撤权",
            ["node", "kowiki/tests/catalog_browser.cjs", "--versioned"],
            marker="同系列版本下限审核、取值与撤权通过",
            timeout=120,
        ),
        Case(
            "PDF 手册学习、候选复核和发布后引用",
            ["node", "kowiki/tests/catalog_browser.cjs", "--pdf"],
            marker="已学习 PDF 原页复核、审批、项目引用与撤权通过",
            timeout=120,
        ),
        Case(
            "同一对话入口、草稿与发布版、改稿和用户建议评审",
            ["node", "kowiki/tests/harness_browser.cjs"],
            marker="OK shared conversation, draft trial",
            timeout=240,
        ),
        Case(
            "作业区、要素资料、访谈前图谱和动作语义编辑",
            ["node", "kowiki/tests/growth_browser.cjs"],
            marker="OK empty registry, task, intake",
            timeout=300,
        ),
        Case(
            "桌面浏览器图谱、专家确认及独立访谈",
            ["node", "kowiki/tests/studio_browser.cjs"],
            marker="single-developer DORA",
            timeout=300,
        ),
        Case(
            "桌面浏览器自主出稿、实图判读与独立验收",
            ["node", "kowiki/tests/learning_browser.cjs"],
            marker="OK evidence review, single-developer release",
            timeout=300,
        ),
        Case(
            "桌面浏览器验收判读选项、文件对照和签认",
            ["node", "kowiki/tests/learning_browser.cjs"],
            marker="OK evidence review, single-developer release",
            timeout=300,
            document=True,
        ),
        Case(
            "桌面浏览器问题回流、旧报告留存与禁止重复签认",
            ["node", "kowiki/tests/learning_browser.cjs", "--archived"],
            marker="OK feedback preserves read-only evidence",
        ),
    ]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report", type=Path, help="另存机器可读的检查结果")
    args = parser.parse_args()
    checks = [
        *(case.run() for case in boundaries()),
        *isolated(),
        *(case.run() for case in browsers()),
    ]
    ok = all(row["ok"] for row in checks)
    md = ["## Agent 与 Studio 架构检查", "", "| 检查 | 结果 | 耗时 |", "|---|---|---:|"]
    for r in checks:
        result = "通过" if r["ok"] else "失败"
        if r["attempts"] > 1:
            result = "超时后重试" + result
        md.append(f"| {r['name']} | {result} | {r['seconds']} s |")
    md.extend(
        [
            "",
            "固定回执比对定义版本、输入、模型请求、决策与事实、交付要求、页面结构、成品幻灯片、页面与事实血缘及技术评测。",
            "本次使用合成资料与固定模型回执。真实模型效果、领域正确性和专家审批需分别验收。",
            "",
        ]
    )
    summary = "\n".join(md)
    print("\n" + summary)
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(
            json.dumps(
                {"ok": ok, "provider": "fixture", "checks": checks},
                ensure_ascii=False,
                indent=2,
            )
            + "\n",
            encoding="utf-8",
        )
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with Path(path).open("a", encoding="utf-8") as f:
            f.write(summary)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
