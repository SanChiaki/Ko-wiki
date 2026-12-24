"""Production dependency boundaries. Parse code without importing the modules under test."""

from __future__ import annotations

import ast
import importlib.util
import re
from collections import deque
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# These are the complete Python entry points of the HTTP adapter. The old SDK
# import paths only re-export canonical owners, including for enterprise hosts.
EXPORTS = {
    "__init__.py": {
        "adaptive": {"assistant", "narrative"},
        "agent": {"dsh"},
        "agent.artifacts": {"design", "fidelity"},
        "quality": {"assessment", "composition", "reports", "rubric", "visual"},
        "workspace": {
            "ROLES",
            "applications",
            "bindings",
            "deck",
            "files",
            "interviews",
            "model",
            "projects",
            "publication",
            "scenarios",
            "service",
        },
    },
    "store.py": {
        "workspace.store": {"Actor", "Conflict", "Forbidden", "Store", "encode"}
    },
    "tasks/__init__.py": {"tasks": {"reasoning"}},
    "growth/__init__.py": {},
}
ROUTES = {
    "server.py": {
        "builder",
        "builder.service",
        "ontology.require",
        "studio.cli.DEMO_USERS",
        "workspace.applications",
        "workspace.commands",
        "workspace.files",
        "workspace.store.Actor",
        "workspace.store.Conflict",
        "workspace.store.Forbidden",
        "workspace.store.encode",
    },
    "cli.py": {
        "workspace.ROLES",
        "workspace.projects_cli",
        "workspace.store.Store",
        "studio.server.Server",
        "ontology.require",
    },
    "growth/__main__.py": {"adaptive.__main__.main"},
    "sdk.py": {"sdk", "sdk.*", "cli.main"},
}
STDLIB = {
    "__future__",
    "urllib.parse",
    "pathlib",
    "json",
    "sys",
    "getpass",
    "warnings",
    "http.cookies",
    "http.server",
    "traceback",
    "os",
}
PROTECTED = {
    "judgment",
    "effect",
    "outcome",
    "premises",
    "agentReview",
    "agentRun",
    "score",
    "deduction",
    "threshold",
    "scoringPolicy",
    "reviewChoices",
    "records",
    "deliveryPlan",
    "pages",
    "facts",
    "inputDigest",
    "businessAccepted",
    "formula",
    "evidence",
    "canPublish",
    "canConfirmTrial",
    "canRunTrial",
    "canExportTrial",
    "canReviewReport",
    "canAttestReport",
    "needsReading",
    "releaseActions",
    "trialSources",
    "materialOptions",
    "canResetGrowth",
    "openTasks",
    "signable",
    "gates",
    "passed",
    "validation",
    "pending",
    "releaseHash",
}
REQUEST = {
    "request",
    "text",
    "instruction",
    "instructions",
    "scope",
    "files",
    "input",
    "prompt",
}
DYNAMIC = {
    "__import__",
    "import_module",
    "exec",
    "eval",
    "run_module",
    "run_path",
    "exec_module",
}
BUSINESS = re.compile(
    r"^(?:system|prompt|instructions|decide|derive|calculate|score|grade|generate|fallback|infer)(?:_|$)",
    re.IGNORECASE,
)
HIGHER = (
    "kowiki.studio",
    "kowiki.viewer",
    "kowiki.workspace",
    "kowiki.builder",
    "kowiki.quality",
    "kowiki.adaptive",
    "kowiki.tasks",
    "kowiki.samples",
    "kowiki.tests",
    "kowiki.sdk",
)


def module(path):
    return ".".join(path.with_suffix("").parts).removesuffix(".__init__")


def imports(node, path):
    if isinstance(node, ast.Import):
        for alias in node.names:
            yield alias.name, alias.name
    if isinstance(node, ast.ImportFrom):
        package = ".".join(path.parts[:-1])
        prefix = importlib.util.resolve_name(
            "." * node.level + (node.module or ""), package
        )
        for alias in node.names:
            yield prefix, prefix + "." + alias.name


def in_package(name, root):
    return name == root or name.startswith(root + ".")


def keys(target):
    if isinstance(target, (ast.Tuple, ast.List)):
        for v in target.elts:
            yield from keys(v)
    elif isinstance(target, ast.Name):
        yield target.id
    elif isinstance(target, ast.Attribute):
        yield target.attr
    elif isinstance(target, ast.Subscript) and isinstance(target.slice, ast.Constant):
        yield str(target.slice.value)
    if isinstance(target, (ast.Subscript, ast.Attribute)):
        yield from keys(target.value)


def inspect_source(path, source, defined, graph):
    errors = []
    name = module(path)
    tree = ast.parse(source, filename=str(path))
    studio = in_package(name, "kowiki.studio")
    file = "/".join(path.parts[2:])
    adapter = name in {"kowiki.workspace.agent_host", "kowiki.workspace.commands"}

    def error(node, rule, reason):
        errors.append(f"{path}:{getattr(node, 'lineno', 1)} [{rule}] {reason}")

    if studio and file not in EXPORTS and file not in ROUTES:
        error(tree, "HTTP_SURFACE", "新增宿主模块需要说明职责，并接受架构评审")
    if studio and file in EXPORTS:
        for item in tree.body:
            if isinstance(item, ast.ImportFrom):
                for prefix, target in imports(item, path):
                    names = EXPORTS[file].get(prefix.removeprefix("kowiki."), set())
                    if (
                        not prefix.startswith("kowiki.")
                        or target.rsplit(".", 1)[-1] not in names
                    ):
                        error(item, "REEXPORT", f"兼容入口不得引入新的依赖 {target}")
                if any(alias.asname not in (None, alias.name) for alias in item.names):
                    error(item, "REEXPORT", "兼容入口不能重命名服务")
                continue
            if isinstance(item, ast.Expr) and isinstance(item.value, ast.Constant):
                continue
            if (
                isinstance(item, ast.Assign)
                and len(item.targets) == 1
                and isinstance(item.targets[0], ast.Name)
                and item.targets[0].id == "__all__"
                and isinstance(item.value, (ast.List, ast.Tuple))
                and all(
                    isinstance(x, ast.Constant) and isinstance(x.value, str)
                    for x in item.value.elts
                )
            ):
                continue
            error(item, "REEXPORT", "兼容入口只允许导入和再导出")

    for node in ast.walk(tree):
        for prefix, target in imports(node, path):
            if target.rsplit(".", 1)[-1] in DYNAMIC:
                error(node, "DYNAMIC", "不得以别名引入动态加载函数")
            if in_package(name, "kowiki.quality") and in_package(
                target, "kowiki.builder"
            ):
                error(node, "INDEPENDENT", f"评测器反向依赖构建流程 {target}")
            if (
                not in_package(name, "kowiki.samples")
                and in_package(target, "kowiki.samples")
                and name != "kowiki.workspace.applications"
            ):
                error(node, "EXAMPLE", "示例只能通过应用注册入口显式装载")
            if (
                not studio
                and in_package(target, "kowiki.studio")
                and not (name == "kowiki.cli" and target == "kowiki.studio.cli")
            ):
                error(node, "NO_STUDIO", f"非宿主模块反向依赖 {target}")
            if studio and file in ROUTES:
                local = target.removeprefix("kowiki.")
                if prefix not in STDLIB and (
                    not target.startswith("kowiki.") or local not in ROUTES[file]
                ):
                    error(
                        node,
                        "HTTP_IMPORT",
                        f"HTTP 入口越界调用 {target}，请通过公共服务",
                    )
            if in_package(name, "kowiki.agent") and any(
                in_package(target, p) for p in HIGHER
            ):
                error(node, "PORTABLE", f"便携引擎引入了 {target}")
            if adapter and target in (
                "kowiki.agent.dsh.run",
                "kowiki.agent.runtime.INSTRUCTIONS",
            ):
                error(node, "MODEL_CHANNEL", f"项目适配器不能直接使用 {target}")
            for dep in (prefix, target):
                if dep in defined:
                    graph.setdefault(name, set()).add(dep)

        if isinstance(node, ast.Call):
            fun = node.func
            fn = getattr(fun, "id", getattr(fun, "attr", ""))
            if fn in DYNAMIC:
                error(
                    node,
                    "DYNAMIC",
                    "动态加载会绕过依赖检查，请显式导入或由外部宿主注册",
                )
            if (adapter or studio) and fn in {
                "run",
                "drive",
                "prompt",
                "complete",
                "http_text",
                "accept",
                "Popen",
                "system",
                "urlopen",
            }:
                error(node, "MODEL_CHANNEL", f"宿主不能自行执行 {fn}，请走共享运行协议")
            if studio and fn in {"update", "setdefault", "pop", "__setitem__"}:
                for arg in node.args:
                    entries = arg.keys if isinstance(arg, ast.Dict) else [arg]
                    for value in entries:
                        if (
                            isinstance(value, ast.Constant)
                            and value.value in PROTECTED | REQUEST
                        ):
                            error(node, "HOST_WRITE", f"宿主修改了 {value.value}")
                for arg in node.keywords:
                    if arg.arg in PROTECTED | REQUEST:
                        error(node, "HOST_WRITE", f"宿主修改了 {arg.arg}")
            if (
                studio
                and isinstance(fun, ast.Attribute)
                and fn
                in {
                    "clear",
                    "append",
                    "extend",
                    "remove",
                    "insert",
                    "sort",
                    "update",
                    "pop",
                }
            ) and (PROTECTED | REQUEST).intersection(keys(fun.value)):
                error(node, "HOST_WRITE", f"宿主通过 {fn} 修改了业务结果")
        if not (studio or adapter):
            continue
        if isinstance(
            node, (ast.Assign, ast.AnnAssign, ast.AugAssign, ast.NamedExpr, ast.Delete)
        ):
            targets = node.targets if hasattr(node, "targets") else [node.target]
            for t in targets:
                for key in keys(t):
                    if studio and key in PROTECTED:
                        error(node, "HOST_WRITE", f"宿主修改了 {key}")
                    if (
                        studio
                        and isinstance(t, (ast.Subscript, ast.Attribute))
                        and key in REQUEST
                    ):
                        error(node, "HOST_WRITE", f"宿主修改了请求字段 {key}")
                    if BUSINESS.match(key.lstrip("_")):
                        error(
                            node,
                            "HOST_POLICY",
                            f"业务规则或提示词 {key} 应属于独立模块",
                        )
        if (
            isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and studio
            and BUSINESS.match(node.name.lstrip("_"))
        ):
            error(node, "HOST_POLICY", f"{node.name} 应放到可独立调用的模块")
        if (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and re.search(
                r"只(?:能)?(?:输出|返回)\s*JSON|你是.{0,20}(助手|专家|智能体)|/chat/completions|DEEPSEEK_API_KEY|KOWIKI_MODEL_URL",
                node.value,
            )
        ):
            error(node, "PROMPT", "宿主含模型指令或连接配置")
    return errors


def check(root=ROOT):
    files = sorted(
        p
        for p in (root / "kowiki").rglob("*.py")
        if not p.is_relative_to(root / "kowiki" / "tests")
    )
    defined = {module(p.relative_to(root)) for p in files}
    graph, errors = {}, []
    if not files:
        errors.append("[EMPTY] 没有生产源码，无法检查")
    for p in files:
        rel = p.relative_to(root)
        if p.is_symlink():
            errors.append(f"{rel}:1 [SYMLINK] 源码检查不接受符号链接")
            continue
        errors.extend(
            inspect_source(rel, p.read_text(encoding="utf-8"), defined, graph)
        )
    # Follow local imports as well. A new helper in the root package must not
    # become an indirect path back to a host or an evaluator.
    pending = deque(
        [[name] for name in sorted(defined) if in_package(name, "kowiki.agent")]
    )
    visited = set()
    while pending:
        path = pending.popleft()
        if path[-1] in visited:
            continue
        visited.add(path[-1])
        for child in sorted(graph.get(path[-1], set())):
            if any(in_package(child, p) for p in HIGHER):
                errors.append("[TRANSITIVE] " + " → ".join(path + [child]))
            elif child not in visited:
                pending.append(path + [child])
    return errors, len(files)


if __name__ == "__main__":
    problems, count = check()
    print(f"Python 依赖和宿主边界 · {count} 个文件 · {len(problems)} 项违规")
    for issue in problems:
        print(issue)
    raise SystemExit(bool(problems))
