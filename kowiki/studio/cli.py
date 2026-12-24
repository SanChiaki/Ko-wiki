"""Lightweight CLI registration. Load the web host only for a Studio command."""

from __future__ import annotations

import getpass
import sys
import warnings
from pathlib import Path
from urllib.parse import urlsplit

from ..workspace import ROLES

DEMO_USERS = {role: "演示" + label for role, label in ROLES.items()}


def configure(sub):
    root = sub.add_parser("studio", help="可视化业务 Agent 工作台")
    cmd = root.add_subparsers(dest="studio", required=True)
    for name, label in [
        ("serve", "启动本机服务"),
        ("create", "初始化新项目"),
        ("import", "从已有项目导入"),
        ("bind", "按范围导入和绑定多表"),
        ("account", "设置账号、密码与授权范围，注销原有会话"),
        ("evaluate", "离线双轨评测"),
        ("export", "导出可编辑交付包"),
        ("render", "登记逐页渲染图片"),
    ]:
        p = cmd.add_parser(name, help=label, allow_abbrev=name != "account")
        p.add_argument("--dir", type=Path, required=True, help="Studio 工作区")
        p.set_defaults(func=command)
        if name == "serve":
            p.add_argument("--port", type=int, default=8765)
            p.add_argument("--demo", action="store_true", help="启用独立的合成体验项目")
            p.add_argument(
                "--render-local", action="store_true", help="允许开发者按需渲染本服务自身生成的工作稿"
            )
            p.add_argument("--builder-lab", action="store_true", help="在独立空目录启动仅限本机构建演练")
            p.add_argument("--origin", help="可信反向代理的 HTTPS 源")
        if name not in ("serve", "account"):
            p.add_argument("--id", required=True, help="项目标识。新建和导入时不能以 team- 开头")
        if name in ("create", "import"):
            p.add_argument("--name", required=True)
        if name == "create":
            p.add_argument("--type", help="已注册应用标识或 generic", default="generic")
        if name == "import":
            p.add_argument("--from-project", type=Path, required=True)
            p.add_argument("--candidate")
            p.add_argument("--lock")
            p.add_argument("--registry", type=Path)
            p.add_argument("--case", type=Path)
        if name == "bind":
            p.add_argument("--profile", type=Path, required=True)
            p.add_argument("--input", action="append", default=[], help="资料别名=本地文件路径，可重复")
        if name == "account":
            p.add_argument("--user", required=True)
            p.add_argument("--role", choices=ROLES, required=True, help="开发者 developer 或用户 user")
            p.add_argument(
                "--password-stdin", action="store_true", help="从标准输入读取一行密码，不在命令行中填写"
            )
            scope = p.add_mutually_exclusive_group(required=True)
            scope.add_argument("--project", action="append", help="授权团队或项目，可重复指定")
            scope.add_argument(
                "--keep-projects", action="store_true", help="为同名账号设置密码，沿用原有团队及项目授权范围"
            )
        if name in ("export", "evaluate"):
            p.add_argument("--out", type=Path, required=True)
        if name == "render":
            p.add_argument("--ref", default="current", help="current、gold、submission 或文稿版本代号")
            p.add_argument("--images", type=Path, help="已导出的页面图目录")
            p.add_argument("--trusted-local", action="store_true", help="在本机渲染已核查并信任的文稿")
        if name == "evaluate":
            for arg in ("rubric", "gold", "probes", "submission"):
                p.add_argument("--" + arg, type=Path)
            p.add_argument("--alignment", choices=("index", "content", "definition"), default="content")


def _read_password(from_stdin):
    if from_stdin:
        return sys.stdin.readline(259).removesuffix("\n").removesuffix("\r")
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass("新密码（15 至 256 个字符）　")
            if password != getpass.getpass("再次输入新密码　"):
                raise ValueError("两次输入的密码不一致")
            return password
    except (EOFError, getpass.GetPassWarning) as exc:
        raise ValueError("无法安全读取密码。请使用交互终端，或通过 --password-stdin 从标准输入读取。") from exc


def command(args):
    from ..ontology import require
    from ..workspace import projects_cli
    from ..workspace.store import Store
    from .server import Server

    store = Store(args.dir)
    op = args.studio
    if (store.root / ".builder-lab").exists():
        require(op == "serve" and args.builder_lab, "演练工作区只用于本机构建演练，请使用独立目录")
    if op == "serve":
        require(not args.builder_lab or not (args.demo or args.origin), "构建演练请使用单独的本机服务")
        if args.origin:
            require(
                urlsplit(args.origin).scheme == "https"
                and urlsplit(args.origin).netloc
                and not urlsplit(args.origin).path
                and not args.demo,
                "共享部署请使用无路径 HTTPS 源并禁用演示模式",
            )
        if args.demo:
            projects_cli.populate_examples(store, render_local=args.render_local)
        with Server(
            store,
            args.port,
            demo=args.demo,
            origin=args.origin,
            render_local=args.render_local,
            builder_lab=args.builder_lab,
        ) as http:
            landing = "builder.html" if args.builder_lab else ""
            print(f"Ko-wiki Studio  http://127.0.0.1:{http.server_port}/{landing}", flush=True)
            try:
                http.serve_forever()
            except KeyboardInterrupt:
                pass
        return {"ok": True}
    if op == "account":
        store.set_password(
            args.user,
            _read_password(args.password_stdin),
            args.role,
            args.project,
            keep_projects=args.keep_projects,
        )
        return {"ok": True, "user": args.user.strip(), "role": args.role}
    return projects_cli.command(store, args)
