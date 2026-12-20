"""Small, file-based interface for a model or an application host."""
from __future__ import annotations

from pathlib import Path

from . import delivery, evaluation, learning, registry
from .ontology import require
from .sources import ROLES, Sources, compare_keys, query, read_mapping


def configure(sub):
    init = sub.add_parser("init", help="从交付目标和空目录启动")
    init.add_argument("folder", type=Path)
    init.add_argument("--project", required=True)
    init.add_argument("--goal", required=True)
    init.add_argument("--module", default="business")
    init.set_defaults(func=lambda a: learning.init(a.folder, a.project, a.goal, a.module))

    def project(parser, *, select=False, registry_option=False):
        parser.add_argument("--dir", type=Path, default=Path("."), help="项目目录")
        if registry_option or select:
            parser.add_argument("--registry", type=Path, help="已发布模块目录，使用锁或导入时必填")
        if select:
            group = parser.add_mutually_exclusive_group(required=True)
            group.add_argument("--candidate")
            group.add_argument("--lock")
        return parser

    source = sub.add_parser("source", help="登记、定位和复算项目资料")
    source.set_defaults(func=source_command)
    ops = source.add_subparsers(dest="operation", required=True)
    add = project(ops.add_parser("add", help="登记只写一次的项目快照"))
    add.add_argument("path", type=Path)
    add.add_argument("--ref", required=True, metavar="id@版本")
    add.add_argument("--role", choices=ROLES, required=True)
    inspect = project(ops.add_parser("inspect", help="列出资料或查看表头、逐页文字"))
    inspect.add_argument("--ref")
    inspect.add_argument("--location", help="原值位置，需配合 --ref")
    match = project(ops.add_parser("match", help="按候选文本寻找来源列"))
    match.add_argument("--values", type=Path, required=True, help="YAML 或 JSON 文字列表")
    match.add_argument("--ref", action="append")
    compare = project(ops.add_parser("compare", help="比较主键的覆盖、空值和重复"))
    for side in ("left", "right"):
        compare.add_argument("--" + side, nargs=3, required=True, metavar=("REF", "SHEET", "FIELD"))
    calc = project(ops.add_parser("query", help="在一个指定版本上复算表格映射"))
    calc.add_argument("--spec", type=Path, required=True)
    calc.add_argument("--ref", required=True)
    calc.add_argument("--scope")

    learn = sub.add_parser("learn", help="从历史交付学习、冻结候选、导出上下文和审核发布")
    learn.set_defaults(func=learn_command)
    ops = learn.add_subparsers(dest="operation", required=True)
    project(ops.add_parser("brief", help="给空白学习会话的任务说明"))
    for op in ("check", "freeze"):
        parser = project(ops.add_parser(op), registry_option=True)
        parser.add_argument("--source", type=Path, help="默认读取项目下的 draft.yaml")
        if op == "freeze":
            parser.add_argument("--name", required=True)
    project(ops.add_parser("context", help="提取可复用内容，不导出项目历史发现"), select=True)
    publish = project(ops.add_parser("publish", help="重跑已验收候选并登记审核发布"))
    publish.add_argument("--registry", type=Path, required=True)
    for arg in ("candidate", "evaluation", "version", "approved-by"):
        publish.add_argument("--" + arg, required=True)

    apply = project(sub.add_parser("apply", help="核对结果引用并组装交付评审稿"), select=True)
    evaluate = project(sub.add_parser("evaluate", help="隔离对照、保存回放并比较差异"), select=True)
    for parser in (apply, evaluate):
        parser.add_argument("--case", type=Path, required=True)
        parser.set_defaults(func=application_command)
    apply.add_argument("--strict", action="store_true", help="仅允许已锁定且无待核、无未审批建议的结果")
    apply.add_argument("--out", type=Path, help="另存 Markdown 评审稿")
    evaluate.add_argument("--expected", type=Path, required=True)
    evaluate.add_argument("--model", required=True, help="记录模型、版本及配置标识")
    evaluate.add_argument("--save", help="将本次输入、结果和对照保存为指定名称")
    evaluate.add_argument("--against", help="与指定回放比较")


def source_command(args):
    from .sources import locate

    src = Sources(args.dir)
    if args.operation == "add":
        return src.add(args.path, args.ref, args.role)
    if args.operation == "inspect":
        if args.location:
            require(args.ref, "请配合 --ref 指定资料")
            meta, data = src.get(args.ref)
            value, header = locate(data, args.location)
            return {**meta, "location": args.location, "header": header, "value": value}
        return src.inspect(args.ref) if args.ref else {"sources": [src.metadata(r) for r in src.refs()]}
    if args.operation == "match":
        return src.match(registry.read_yaml(args.values.read_text(encoding="utf-8")), args.ref)
    if args.operation == "compare":
        return compare_keys(src, args.left, args.right)
    spec = read_mapping(args.spec)
    return query(src, {registry.identifier(spec.get("input")): args.ref}, spec, args.scope)


def selection(args):
    return learning.select(args.dir, args.registry, candidate=args.candidate, lock=args.lock)


def learn_command(args):
    if args.operation == "brief":
        return learning.brief(args.dir)
    if args.operation == "context":
        return selection(args).context()
    if args.operation == "publish":
        path = learning.publish(args.dir, args.registry, args.candidate, args.evaluation, args.version, args.approved_by)
        return {"published": str(path)}
    return learning.check(args.dir, args.registry, source=args.source, freeze=getattr(args, "name", None))


def application_command(args):
    app, case = selection(args), read_mapping(args.case)
    if args.command == "evaluate":
        return evaluation.evaluate(args.dir, args.registry, app, case, read_mapping(args.expected), args.model,
                                   save=args.save, against=args.against)
    view = delivery.apply(args.dir, args.registry, app, case, strict=args.strict)
    if args.out:
        registry.write_once(args.out, delivery.markdown(view, app))
    return view
