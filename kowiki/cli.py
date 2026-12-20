"""Command line entry point: python3 -m kowiki <command>.

Exit codes: 0 = ok, 1 = problems found, 2 = refused or bad usage.
"""
from __future__ import annotations

import argparse
import json
import sys

import yaml
from pathlib import Path

from . import acquisition
from . import dashboard as dashboard_mod
from . import dora as dora_mod
from . import graph as graph_mod
from . import home as home_mod
from . import infer as infer_mod
from . import lint as lint_mod
from . import project_cli
from .core import KB
from .search import search
from .validate import has_errors, validate


def _emit(data) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _report(problems, as_json: bool, extra: dict | None = None) -> None:
    counts = {level: sum(p.level == level for p in problems) for level in ("error", "warning", "info")}
    if as_json:
        _emit({"ok": counts["error"] == 0, "counts": counts, "problems": [p.as_dict() for p in problems], **(extra or {})})
        return
    for p in problems:
        print(p)
    print(f"{counts['error']} 个错误，{counts['warning']} 个警告，{counts['info']} 条提示")


def _gate(kb: KB) -> bool:
    """Write operations refuse to run on an invalid knowledge base."""
    problems = [p for p in validate(kb) if p.level == "error"]
    if problems:
        for p in problems:
            print(p, file=sys.stderr)
        print("拒绝执行：请先修复上面的错误（python3 -m kowiki validate）", file=sys.stderr)
        return False
    return True


def cmd_validate(args) -> int:
    kb = KB(args.kb_root)
    problems = validate(kb)
    _report(problems, args.json, {"notes": len(kb.notes)})
    return 1 if has_errors(problems) else 0


def cmd_infer(args) -> int:
    kb = KB(args.kb_root)
    if not _gate(kb):
        return 2
    result = infer_mod.infer(kb)
    if args.check:
        current = infer_mod.is_current(kb, result)
        print("推理结果是最新的" if current else "推理结果已过期：请运行 python3 -m kowiki infer")
        return 0 if current else 1
    if args.dry_run:
        print(infer_mod.render(result), end="")
        return 0
    path = infer_mod.write(kb, result)
    print(f"已写入 {path}：{len(result['edges'])} 条推出的关系，{len(result['classes'])} 个定义类成员")
    return 0


def cmd_index(args) -> int:
    kb = KB(args.kb_root)
    if not _gate(kb):
        return 2
    if args.check:
        current = lint_mod.index_is_current(kb)
        print("索引是最新的" if current else "索引已过期：请运行 python3 -m kowiki index")
        return 0 if current else 1
    print(f"已写入 {lint_mod.write_index(kb)}：{len(kb.notes)} 篇笔记")
    dashboard_mod.record(kb)  # one growth snapshot per day, for the dashboard's curves
    print(f"已更新 {dashboard_mod.write(kb).relative_to(kb.root).as_posix()}")  # the page is regenerated with the index
    return 0


def cmd_dashboard(args) -> int:
    kb = KB(args.kb_root)
    if not _gate(kb):
        return 2
    if args.from_git:
        added = dashboard_mod.backfill_from_git(kb)
        print(f"从 git 历史补出 {added} 天的快照" if added else "没有从 git 历史补出快照（知识库不在 git 里，或那些天已经有快照）")
    if not args.no_record:
        dashboard_mod.record(kb)
    path = dashboard_mod.write(kb, args.output)
    print(f"已写入 {path}：{len(kb.notes)} 个页面，{len(dashboard_mod.read_history(kb))} 个快照。用浏览器打开即可，不需要联网")
    return 0


def cmd_lint(args) -> int:
    kb = KB(args.kb_root)
    if not _gate(kb):
        return 2
    problems, stats = lint_mod.lint(kb)
    # In an article-style wiki most [[links]] are plain mentions, so these hints are summarised unless asked for.
    untyped = [p for p in problems if p.code == "link-untyped"]
    shown = problems if (args.json or args.links) else [p for p in problems if p.code != "link-untyped"]
    _report(shown, args.json, {"stats": stats})
    if not args.json:
        if untyped and not args.links:
            print(f"另有 {len(untyped)} 处正文链接没有对应的类型关系（多数只是顺带提及）。加 --links 查看")
        print(f"笔记 {stats['notes']} 篇；人写关系 {stats['asserted_edges']} 条；推出关系 {stats['inferred_edges']} 条；定义类成员 {stats['class_members']} 个")
    return 1 if any(p.level in ("error", "warning") for p in problems) else 0


def cmd_graph(args) -> int:
    kb = KB(args.kb_root)
    if not _gate(kb):
        return 2
    data = graph_mod.build(kb, with_inferred=not args.no_inferred)
    if args.node:
        if args.node not in kb.notes:
            print(f"笔记 {args.node} 不存在", file=sys.stderr)
            return 2
        data = graph_mod.neighbourhood(data, args.node, args.depth)
    if args.format == "mermaid":
        text = graph_mod.to_mermaid(data)
    elif args.format == "dot":
        text = graph_mod.to_dot(data)
    else:
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(text)
        print(f"已写入 {args.output}：{len(data['nodes'])} 个节点，{len(data['edges'])} 条边")
    else:
        print(text, end="")
    return 0


def cmd_search(args) -> int:
    kb = KB(args.kb_root)
    hits = search(kb, " ".join(args.query), args.type, args.domain, args.limit)
    if args.json:
        _emit(hits)
    else:
        for h in hits:
            print(f"{h['id']}  [{h['type']}] {h['title']}  ({h['path']})\n    {h['snippet']}")
        if not hits:
            print("没有找到")
    return 0


def cmd_where(args) -> int:
    root, source = home_mod.resolve(args.root)
    if root is None:
        print(_NO_HOME, file=sys.stderr)
        return 2
    print(root.resolve())
    if not args.quiet:
        state = "" if home_mod.looks_like_kb(root) else "（这里还不是知识库，先运行 init）"
        print(f"来自：{source}{state}", file=sys.stderr)
    return 0


def cmd_init(args) -> int:
    target = home_mod.resolve(args.path or args.root)[0]
    if target is None:
        print("请给出知识库要放的目录：python3 -m kowiki init 路径", file=sys.stderr)
        return 2
    created = home_mod.init(target)
    kb = KB(target)
    if not [p for p in validate(kb) if p.level == "error"]:
        infer_mod.write(kb, infer_mod.infer(kb))
        lint_mod.write_index(kb)
    print(f"知识库目录：{target.resolve()}（新建 {len(created)} 个文件，已有的文件没有动）")
    if args.remember:
        print(f"已记住这个位置：{home_mod.remember(target)}")
    else:
        print(f"让工具以后自动找到它：设置环境变量 {home_mod.ENV_VAR}={target.resolve()}，或重新运行并加 --remember")
    return 0


def cmd_dora(args) -> int:
    folder = Path(args.dir)
    if not folder.is_dir():
        print(f"找不到项目目录 {folder}", file=sys.stderr)
        return 2
    if args.action == "migrate" or (args.action == "merge" and not args.legacy
                                     and not (folder / dora_mod.JOBS).exists()
                                     and not (folder / dora_mod.LEGACY_KNOWLEDGE).exists()):
        try:
            files = acquisition.propose(folder, args.module)
            output = args.out or (folder / "proposal" if args.action == "merge" else None)
            if output:
                acquisition.write_proposal(output, files)
            if args.json:
                _emit({"preview": output is None, "path": str(output) if output else None,
                       "files": list(files), "report": files["report.md"]})
            else:
                print(files["report.md"])
                print(f"已写入评审目录 {output}" if output else "只读预览。用 --out 指定新的评审目录。")
            return 0
        except (ValueError, yaml.YAMLError, OSError) as exc:
            print(str(exc), file=sys.stderr)
            return 2
    if args.action == "merge" and (args.module or args.out):
        print("旧项目请用 dora migrate --out 导出新的本体与 Method。", file=sys.stderr)
        return 2
    if not (folder / dora_mod.CARDS_DIR).is_dir() and not (args.action == "check" and (folder / "records").is_dir()):
        print(f"找不到 {folder / dora_mod.CARDS_DIR}：决策卡放在项目的 dora/cards/ 下，或用 --dir 指定。模板见 kowiki/dora/", file=sys.stderr)
        return 2
    problems, summary = dora_mod.check(folder, strict=args.strict, registry=args.registry)
    if args.action == "merge":
        if has_errors(problems):
            for p in problems:
                print(p, file=sys.stderr)
            print("拒绝合并：请先修复上面的错误（python3 -m kowiki dora check）", file=sys.stderr)
            return 2
        draft_paths, report_path, drafts, lines = dora_mod.write_merge(folder)
        print("\n".join(lines).rstrip())
        written = "、".join(str(p) for p in [*draft_paths, report_path])
        print(f"\n已写入 {written}。请把报告给人看，人批准后再把两份草稿改名为 {dora_mod.APPROVED} 和 {dora_mod.JOBS}")
        return 0
    if args.json:
        _emit({"ok": not has_errors(problems), "problems": [p.as_dict() for p in problems], "cards": summary})
        return 1 if has_errors(problems) else 0
    for p in problems:
        print(p)
    for name, row in summary.items():
        cats = "，".join(f"{dora_mod.CATEGORY_LABEL[k]} {v}" for k, v in row["categories"].items() if v)
        print(f"{name}  [{row['status']}]  {cats or '没有条目'}")
    errors = sum(p.level == "error" for p in problems)
    print(f"{errors} 个错误，{sum(p.level == 'warning' for p in problems)} 个警告，{len(summary)} 张卡片")
    return 1 if errors else 0


_NO_HOME = (
    "找不到知识库。按顺序查找：--root 参数、环境变量 KOWIKI_HOME、"
    f"{home_mod.config_file()} 里记住的路径、当前目录。\n"
    "还没有知识库就运行：python3 -m kowiki init 路径 --remember"
)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kowiki", description="Ko-wiki 知识库的确定性工具（不调用任何 LLM）")
    parser.add_argument("--root", help="知识库目录（含 schema/ 和 wiki/）。不给就依次看环境变量 KOWIKI_HOME、记住的路径、当前目录")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("init", help="新建一个知识库目录（从模板复制，不覆盖已有文件）")
    p.add_argument("path", nargs="?", help="知识库要放的目录")
    p.add_argument("--remember", action="store_true", help="把这个位置记到用户配置里，以后任何项目里都能找到")
    p.set_defaults(func=cmd_init)

    p = sub.add_parser("where", help="打印当前会使用的知识库目录")
    p.add_argument("--quiet", "-q", action="store_true")
    p.set_defaults(func=cmd_where)

    p = sub.add_parser("validate", help="按本体校验所有笔记")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("infer", help="跑推理规则，把推出的关系写到 derived/inferred.yaml")
    p.add_argument("--check", action="store_true", help="只检查 derived/inferred.yaml 是否最新")
    p.add_argument("--dry-run", action="store_true", help="只打印，不写文件")
    p.set_defaults(func=cmd_infer)

    p = sub.add_parser("index", help="生成 derived/index.md 目录页")
    p.add_argument("--check", action="store_true")
    p.set_defaults(func=cmd_index)

    p = sub.add_parser("lint", help="体检：孤立笔记、缺出处、过期文件、类型使用情况")
    p.add_argument("--json", action="store_true")
    p.add_argument("--links", action="store_true", help="逐条列出没有对应类型关系的正文链接")
    p.set_defaults(func=cmd_lint)

    p = sub.add_parser("graph", help="导出知识图谱")
    p.add_argument("--format", choices=["json", "mermaid", "dot"], default="json")
    p.add_argument("--node", help="只导出这篇笔记周围的子图")
    p.add_argument("--depth", type=int, default=1)
    p.add_argument("--no-inferred", action="store_true", help="不包含推出的关系")
    p.add_argument("--output", "-o")
    p.set_defaults(func=cmd_graph)

    p = sub.add_parser("dashboard", help="生成观测页 derived/dashboard.html：知识库和本体的增长、结构与健康")
    p.add_argument("--output", "-o", help="写到别的位置（默认 derived/dashboard.html）")
    p.add_argument("--from-git", action="store_true", help="知识库在 git 里时，从提交历史补出过去每天的快照")
    p.add_argument("--no-record", action="store_true", help="不把今天的快照写进 derived/history.jsonl")
    p.set_defaults(func=cmd_dashboard)

    p = sub.add_parser("dora", help="检查访谈卡片，生成本体与 Method 提案，预览旧项目迁移")
    p.add_argument("action", choices=["check", "merge", "migrate"])
    p.add_argument("--module", help="新模块名，默认取自 ontology.yaml 或 business")
    p.add_argument("--out", type=Path, help="评审目录，migrate 省略时只读预览")
    p.add_argument("--strict", action="store_true", help="严格检查项目作用域、来源、动作与前提")
    p.add_argument("--registry", type=Path, help="版本锁对应的本地发布目录")
    p.add_argument("--legacy", action="store_true", help="兼容导出旧双文件草稿")
    p.add_argument("--dir", default="dora", help="项目里放决策卡的目录（默认 ./dora，卡片在它的 cards/ 下）")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_dora)

    p = sub.add_parser("search", help="关键词搜索笔记")
    p.add_argument("query", nargs="+")
    p.add_argument("--type")
    p.add_argument("--domain")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_search)
    project_cli.configure(sub)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.func not in (cmd_init, cmd_where, cmd_dora, project_cli.run):  # dora works on the project's own folder, not the knowledge base
        root, _ = home_mod.resolve(args.root)
        if root is None:
            print(_NO_HOME, file=sys.stderr)
            return 2
        args.kb_root = root
        report = home_mod.upgrade_ontology(root)
        if report:
            print(report + "\n请运行 python3 -m kowiki validate 确认，并把这次更新告诉人。", file=sys.stderr)
    return args.func(args)
