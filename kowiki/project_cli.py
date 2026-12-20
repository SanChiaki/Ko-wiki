"""Project commands never resolve or upgrade the user's global Wiki."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import yaml

from . import registry


def configure(sub):
    ontology = sub.add_parser("ontology", help="发布本体模块和 Method，锁定项目版本，查询决策上下文")
    commands = ontology.add_subparsers(dest="operation", required=True)
    publish = commands.add_parser("publish", help="发布经人审核的本体 YAML 或 Method Markdown")
    publish.add_argument("source", type=Path)
    publish.add_argument("--version", required=True)
    publish.add_argument("--approved-by", required=True)
    lock = commands.add_parser("lock", help="创建只写一次的项目版本锁")
    lock.add_argument("modules", nargs="+", metavar="module@x.y.z")
    lock.add_argument("--method", action="append", default=[], metavar="module.id@x.y.z")
    context = commands.add_parser("context", help="按对象或输出件查找上下文")
    source = context.add_mutually_exclusive_group(required=True)
    source.add_argument("--object")
    source.add_argument("--output")
    compare = commands.add_parser("compare", help="列出候选复用对象供人复核")
    compare.add_argument("source", type=Path)
    for parser in (publish, lock, context, compare):
        parser.add_argument("--registry", type=Path, required=True, help="已发布版本目录")
        if parser != publish:
            parser.add_argument("--dir", type=Path, default=Path("dora"))
            parser.add_argument("--lock", required=True, help="项目的版本锁名称")
    ontology.set_defaults(func=run)


def execute(args):
    if args.operation == "publish":
        target = registry.publish(args.registry, args.source, args.version, args.approved_by)
        return {"published": str(target)}
    if args.operation == "lock":
        target = registry.lock_project(args.dir, args.registry, args.lock, args.modules, args.method)
        return {"locked": str(target)}
    catalog = registry.load_lock(args.dir, args.registry, args.lock)
    if args.operation == "compare":
        data, _ = registry.parse_document(args.source.read_text(encoding="utf-8"), False)
        return {"candidates": catalog.candidates(data)}
    if args.object:
        return catalog.context(args.object)
    return {"output": args.output, "decisions": catalog.discover(args.output)}


def run(args):
    try:
        print(json.dumps(execute(args), ensure_ascii=False, indent=2, default=str))
        return 0
    except (ValueError, OSError, yaml.YAMLError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
