"""Thin shell for agent tools. Project operations do not import the Wiki."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

import yaml

from . import project_cli
from .ontology import require


def dora_command(args):
    from . import acquisition, dora

    folder = args.dir
    require((folder / "cards").is_dir(), "请指定含 cards/ 的访谈目录")
    problems, cards = dora.check(folder)
    if args.operation == "check":
        return {"ok": not any(p.level == "error" for p in problems),
                "cards": cards, "problems": [p.as_dict() for p in problems]}
    errors = [str(p) for p in problems if p.level == "error"]
    require(not errors, "\n".join(errors))
    files = acquisition.propose(folder, args.module)
    output = args.out or folder / "proposal"
    acquisition.write_proposal(output, files)
    return {"path": str(output), "files": list(files), "report": files["report.md"]}


def build_parser(*, studio=False):
    from . import app_cli
    from .batch import cli as batch_cli

    parser = argparse.ArgumentParser(prog="kowiki", description="从交付问题学习业务，在隔离项目里试用和回放")
    sub = parser.add_subparsers(dest="command", required=True)
    app_cli.configure(sub)
    project_cli.configure(sub)
    batch_cli.configure(sub)
    if studio:
        from .studio import cli as studio_cli
        studio_cli.configure(sub)
    else:
        sub.add_parser("studio", help="可视化工作台，使用 studio --help 查看")
    sub.add_parser("quality", help="独立检查冻结的运行成品与业务对照，使用 quality --help 查看")
    dora = sub.add_parser("dora", help="可选的专家访谈卡校验与提案")
    dora.add_argument("operation", choices=["check", "merge"])
    dora.add_argument("--dir", type=Path, default=Path("."))
    dora.add_argument("--module")
    dora.add_argument("--out", type=Path)
    dora.add_argument("--json", action="store_true", help=argparse.SUPPRESS)
    dora.set_defaults(func=dora_command)
    sub.add_parser("wiki", help="可选的 Markdown 知识库，单独使用 wiki --help 查看")
    sub.add_parser("agent", help="独立运行 Agent、对话和核对成品，使用 agent --help 查看")
    return parser


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["agent"]:
        from .agent.cli import main as agent_main

        return agent_main(args[1:])
    if args[:1] == ["wiki"]:
        from .wiki.cli import main as wiki_main

        return wiki_main(args[1:])
    if args[:1] == ["quality"]:
        from .quality.cli import main as evaluate
        return evaluate(args[1:])
    parsed = build_parser(studio=args[:1] == ["studio"]).parse_args(args)
    try:
        result = parsed.func(parsed)
        if isinstance(result, str):
            print(result)
            return 0
        if getattr(parsed, "studio", None) == "evaluate" and (parsed.host or parsed.stdio):
            from .agent import host

            host.emit({**result, "done": True})
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False, default=str))
        return 1 if result.get("ok") is False else 0
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
