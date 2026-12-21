"""Lightweight CLI registration. Load the web host only for a Studio command."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

DEMO_USERS = {"author": "演示设计人", "expert": "演示专家", "reviewer": "演示审核人", "viewer": "演示访客"}


def configure(sub):
    root = sub.add_parser("studio", help="可视化业务 Agent 工作台")
    cmd = root.add_subparsers(dest="studio", required=True)
    for name, label in [
        ("serve", "启动本机服务"),
        ("create", "初始化新项目"),
        ("import", "从已有项目导入"),
        ("bind", "按范围导入和绑定多表"),
        ("grant", "签发或轮换访问凭证"),
        ("evaluate", "离线双轨评测"),
        ("export", "导出可编辑交付包"),
        ("render", "登记逐页渲染图片"),
    ]:
        p = cmd.add_parser(name, help=label)
        p.add_argument("--dir", type=Path, required=True, help="Studio 工作区")
        p.set_defaults(func=command)
        if name == "serve":
            p.add_argument("--port", type=int, default=8765)
            p.add_argument("--demo", action="store_true", help="启用独立的合成体验项目")
            p.add_argument(
                "--render-local", action="store_true", help="允许审核人按需渲染本服务自身生成的工作稿"
            )
            p.add_argument("--builder-lab", action="store_true", help="在独立空目录启动仅限本机构建演练")
            p.add_argument("--origin", help="可信反向代理的 HTTPS 源")
        if name not in ("serve", "grant"):
            p.add_argument("--id", required=True)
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
        if name == "grant":
            p.add_argument("--user", required=True)
            p.add_argument("--role", choices=[*DEMO_USERS, "publisher"], required=True)
            p.add_argument("--project", action="append", required=True)
        if name in ("grant", "export", "evaluate"):
            p.add_argument("--out", type=Path, required=True)
        if name == "render":
            p.add_argument("--ref", default="current", help="current、gold、submission 或文稿版本代号")
            p.add_argument("--images", type=Path, help="已导出的页面图目录")
            p.add_argument("--trusted-local", action="store_true", help="在本机渲染已核查并信任的文稿")
        if name == "evaluate":
            for arg in ("rubric", "gold", "probes", "submission"):
                p.add_argument("--" + arg, type=Path)
            p.add_argument("--alignment", choices=("index", "content"), default="content")


def command(args):
    from ..ontology import require
    from ..registry import identifier, write_once
    from . import (
        applications,
        assessment,
        bindings,
        deck,
        files,
        model,
        projects,
        service,
        visual,
    )
    from .server import Server
    from .store import Actor, Store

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
            existing = {p["project"] for p in store.projects()}
            for app in applications.current().apps.values():
                if not app.demo or app.key in existing:
                    continue
                s = store.create(projects.new(store, app.key, app.demo, kind=app.key, demo=True))
                if args.render_local and visual.available():
                    try:
                        visual.render_generated(store, s)
                    except ValueError as exc:
                        print(f"示例页面图未生成，改用原生结构核对。{exc}", file=sys.stderr)
                service.assess(store, s, {"rev": s["rev"]}, Actor("示例基线", "reviewer", (app.key,)))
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
    if op == "grant":
        require(not args.out.exists(), "凭证文件已经存在，请指定新路径")
        token = store.grant(args.user, args.role, args.project)
        write_once(args.out, token + "\n")
        args.out.chmod(0o600)
        return {"ok": True, "credential": str(args.out)}
    pid = identifier(args.id)
    if op not in ("create", "import"):
        applications.for_state(store.get(pid))
    if op == "bind":
        require(args.profile.stat().st_size <= 256 * 1024, "映射方案太大")
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
        actor = Actor("本机导入", "author", (pid,))

        def load_inputs(s, db):
            applications.pin_for_write(s)
            for pair in args.input:
                alias, sep, name = pair.partition("=")
                require(
                    sep and name and alias in profile["inputs"], "请按方案中的输入别名指定 别名=文件路径"
                )
                path = Path(name)
                require(path.stat().st_size <= files.LIMIT, "输入文件太大")
                files.register(store, s, path.name, path.read_bytes(), "input", profile["inputs"][alias])
            rows = bindings.apply(store, s, profile, actor.name)
            model.resolve(s)
            return f"按范围导入并绑定 {len(rows)} 项"

        changed = store.mutate(pid, store.get(pid)["rev"], actor, load_inputs)
        return {"ok": True, "project": pid, "revision": changed["rev"], "bound": len(profile["rules"])}
    if op == "render":
        info = visual.install_cli(store, store.get(pid), args.ref, args.images, args.trusted_local)
        return {
            "ok": True,
            "document": info["digest"],
            "pages": len(info["pages"]),
            "engine": info["engine"],
        }
    if op == "create":
        store.create(projects.new(store, pid, args.name, kind=args.type))
    elif op == "import":
        require(bool(args.candidate) != bool(args.lock), "请选择一个候选或一个项目锁")
        s = projects.ingest(
            store,
            pid,
            args.name,
            args.from_project,
            candidate=args.candidate,
            lock=args.lock,
            registry_path=args.registry,
            case=args.case,
        )
        store.create(s)
    elif op == "export":
        write_once(args.out, deck.package(store.get(pid)))
    elif op == "evaluate":
        s = store.get(pid)
        submission = None
        for role in ("rubric", "gold", "probes", "submission"):
            path = getattr(args, role)
            if path:
                require(path.stat().st_size <= files.LIMIT, "验收文件过大")
                d = files.register(store, s, path.name, path.read_bytes(), role)
                assessment.install(store, s, d)
                if role == "submission":
                    submission = d["ref"]
        report = assessment.score(store, s, submission=submission, alignment=args.alignment)
        write_once(args.out, json.dumps(report, ensure_ascii=False, indent=2))
        return {
            "ok": True,
            "delivery": report["delivery"]["state"],
            "ontology": report["ontology"]["state"],
        }
    return {"ok": True, "project": pid}
