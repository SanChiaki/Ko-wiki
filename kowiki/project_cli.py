"""Project commands never resolve or upgrade the user's global Wiki."""
from __future__ import annotations

from pathlib import Path

from . import decisions, registry
from .ontology import require


def configure(sub):
    ontology = sub.add_parser("ontology", help="版本发布、锁定、决策上下文与本体可视化")
    commands = ontology.add_subparsers(dest="operation", required=True)
    view = commands.add_parser("view", help="生成可离线打开的本体图谱与决策流")
    select = view.add_mutually_exclusive_group(required=True)
    select.add_argument("--candidate", help="仅展示候选中允许复用的内容")
    select.add_argument("--lock", help="从项目的版本锁读取定义")
    view.add_argument("--dir", type=Path, default=Path("."))
    view.add_argument("--registry", type=Path, help="有模块依赖或版本锁时需提供")
    show = view.add_mutually_exclusive_group()
    show.add_argument("--project", help="显式包含此项目在所选版本锁下的决策记录及证据")
    show.add_argument("--run", help="显式包含本项目一次回放的评审稿，不包含对照答案")
    view.add_argument("--out", type=Path, required=True, help="新的 .html 路径")
    publish = commands.add_parser("publish", help="发布经人审核的本体 YAML 或 Method Markdown")
    publish.add_argument("source", type=Path)
    publish.add_argument("--version", required=True)
    publish.add_argument("--approved-by", required=True)
    publish.add_argument("--module", help="绑定已有 Wiki method 页面时指定模块")
    publish.add_argument("--applies-to", action="append", help="已有 Wiki method 页面的适用对象，可多次指定")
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
            parser.add_argument("--dir", type=Path, default=Path("."))
            parser.add_argument("--lock", required=True, help="项目的版本锁名称")
    ontology.set_defaults(func=execute)

    decision = sub.add_parser("decision", help="检查、提出、追溯或导出项目决策")
    ops = decision.add_subparsers(dest="operation", required=True)
    check = ops.add_parser("check", help="严格检查项目记录和版本锁")
    show = ops.add_parser("show", help="查看某一历史版本及其引用")
    show.add_argument("--id", required=True)
    impact = ops.add_parser("impact", help="列出需要复核的记录")
    target = impact.add_mutually_exclusive_group(required=True)
    target.add_argument("--id")
    target.add_argument("--source")
    export = ops.add_parser("export", help="按交付目标获取当前有效的同一份结论")
    export.add_argument("--scope", required=True, metavar="kind:id")
    export.add_argument("--output", required=True)
    export.add_argument("--lock", required=True)
    propose = ops.add_parser("propose", help="追加一份草稿")
    propose.add_argument("source", type=Path)
    for parser in (check, show, impact, export, propose):
        parser.add_argument("--dir", type=Path, default=Path("."))
        parser.add_argument("--registry", type=Path, required=True)
        parser.add_argument("--project", required=parser != check)
    decision.set_defaults(func=execute)


def decision_data(args):
    if args.operation == "propose":
        row = registry.read_yaml(args.source.read_text(encoding="utf-8"))
        require(isinstance(row, dict) and row.get("status") == "draft", "propose 只能提交 draft")
        return {"draft": str(decisions.append(args.dir, args.registry, args.project, row))}
    require((args.dir / "records").is_dir(), f"找不到 {args.dir / 'records'}")
    book = decisions.Book(args.dir, args.registry, project=args.project)
    if args.operation == "check":
        require(book.rows or book.problems, "没有项目记录")
        return {"ok": not any(p.level == "error" for p in book.problems), "records": len(book.rows),
                "problems": [p.as_dict() for p in book.problems]}
    if args.operation == "impact":
        ids = book.affected(args.project, record=args.id, source=args.source)
        return {"affected": [book.describe((args.project, rid)) for rid in ids]}
    if args.operation == "show":
        key = args.project, args.id
        data = book.describe(key)
        if key in book.catalogs and book.rows[key].get("decision") in book.catalogs[key].objects:
            data["context"] = book.catalogs[key].context(book.rows[key]["decision"])
        data["problems"] = [p.as_dict() for p in book.problems if p.where == book.paths[key]]
        return data
    kind, _, ident = args.scope.partition(":")
    require(kind and ident, "请指定 kind:id")
    return book.export(args.project, args.lock, (kind, ident), args.output)


def execute(args):
    if args.command == "decision":
        return decision_data(args)
    if args.operation == "view":
        from .viewer import project_view, write

        data = project_view(args.dir, args.registry, lock=args.lock, candidate=args.candidate,
                            project=args.project, run=args.run)
        return write(args.out, data)
    if args.operation == "publish":
        target = registry.publish(args.registry, args.source, args.version, args.approved_by,
                                  module=args.module, applies_to=args.applies_to)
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
    return {"output": args.output, "contributors": catalog.contributors(args.output)}
