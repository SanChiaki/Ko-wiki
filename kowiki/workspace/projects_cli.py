"""Local project commands shared by the standalone and historical Studio CLIs."""

import json
import sys
from pathlib import Path

from ..ontology import require
from ..quality import assessment, policy, vision_model, visual
from ..registry import identifier, write_once
from . import applications, bindings, deck, files, model, projects, providers, service
from .store import Actor


def evaluation_options(parser, *, standalone=False):
    if not standalone:
        parser.add_argument("--delivery-mode", choices=policy.DELIVERY_MODES,
                            help="自主出稿 autonomous（默认）或指定模板还原 template。与页面对齐方式分开选择")
    parser.add_argument("--visual-profile", choices=policy.PROFILES, default="general",
                        help="通用演示 general、投屏汇报 briefing、技术详读 technical")
    parser.add_argument("--visual-goal", default="", help="仅写读者与展示用途，启用视觉模型时随成品页图发送")
    parser.add_argument("--visual-quality", action="store_true", help="用视觉模型判读成品各页和整稿，无需参考 PPT")
    parser.add_argument("--allow-dsh", action="store_true", help="允许将所选评测的图片及视觉用途发送给 dsh Flash")


def startup_study(args):
    """Resolve an explicit handoff before creating any files in the Studio workspace."""
    if args.from_study is None and args.team is None and args.name is None:
        return None
    from ..builder.handoff import Study

    require(args.from_study and args.team, "接续 Agent 需指定 --from-study、--team，旧学习记录另需 --name")
    require(not getattr(args, "demo", False), "演示项目不能接收学习资料")
    require(not getattr(args, "builder_lab", False) or args.team == "team-studio", "构建演练仅支持 team-studio 的合成资料")
    require(not args.dir.resolve().is_relative_to(args.from_study.resolve()), "Studio 工作区须在学习目录之外")
    return Study(args.from_study, args.team, args.name)


def link_study(store, study):
    from ..builder import study_entry

    require(study.live and not store.root.is_relative_to(study.root), "请核对学习目录和工作区")
    require(not (store.root / ".builder-lab").exists(), "演练工作区不可关联团队学习目录")
    return study_entry.register(store, study)


def populate_examples(store, *, render_local=False):
    existing = {p["project"] for p in store.projects()}
    for app in applications.current().apps.values():
        if not app.demo or app.key in existing:
            continue
        s = store.create(projects.new(store, app.key, app.demo, kind=app.key, demo=True))
        if render_local and visual.available():
            try:
                visual.render_generated(store, s)
            except ValueError as exc:
                print(f"示例页面图未生成，改用原生结构核对。{exc}", file=sys.stderr)
        service.assess(store, s, {"rev": s["rev"]}, Actor("示例基线", "developer", (app.key,)))


def command(store, args):
    op = args.studio
    pid = identifier(args.id)
    if op not in ("create", "import"):
        applications.for_state(store.get(pid))
    if op == "bind":
        require(args.profile.stat().st_size <= 256 * 1024, "映射方案太大")
        profile = json.loads(args.profile.read_text(encoding="utf-8-sig"))
        actor = Actor("本机导入", "user", (pid,))

        def load_inputs(s, db):
            applications.pin_for_write(s)
            for pair in args.input:
                alias, sep, name = pair.partition("=")
                require(sep and name and alias in profile["inputs"], "请按方案中的输入别名指定 别名=文件路径")
                path = Path(name)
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
        write_once(args.out, deck.package(store.get(pid), store=store))
    elif op == "evaluate":
        s = store.get(pid)
        submission = None
        for role in ("rubric", "gold", "probes", "submission"):
            path = getattr(args, role)
            if path:
                d = files.register(store, s, path.name, path.read_bytes(), role)
                assessment.install(store, s, d)
                if role == "submission":
                    submission = d["ref"]
        if args.visual_quality:
            vision_model.authorize(vision_model.status(providers.available(s)), args.allow_dsh)
        report = assessment.score(store, s, submission=submission, alignment=args.alignment,
                                  delivery_mode=args.delivery_mode, visual_profile=args.visual_profile,
                                  visual_goal=args.visual_goal, run_visual=args.visual_quality)
        write_once(args.out, json.dumps(report, ensure_ascii=False, indent=2))
        return {
            "ok": True,
            "delivery": report["delivery"]["state"],
            **({"business": report["business"]["state"]} if "business" in report else {}),
            "ontology": report["ontology"]["state"],
        }
    return {"ok": True, "project": pid}
