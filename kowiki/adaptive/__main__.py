"""Command line for local, resumable, empty learning."""

from __future__ import annotations

import argparse
import json
import os
import tempfile
from pathlib import Path

from .. import registry, sources
from .._files import publish_directory
from ..agent import dsh, host
from ..agent.authoring import interview, parallel, pipeline
from ..agent.authoring import review as feedback
from ..agent.authoring.session import Session, save, start
from ..ontology import require
from ..workspace import deck, model
from ..workspace.store import Store
from . import author, briefing, cases, execution, exhibit, field_review, pages, planning


def arguments(argv):
    top = argparse.ArgumentParser(description="从空白业务定义学习历史交付")
    top.add_argument("--dir", type=Path, required=True, help="独立的本机学习目录")
    ops = top.add_subparsers(dest="op", required=True)
    setup = ops.add_parser("init", help="登记获准学习的材料，不调用模型")
    setup.add_argument("--goal", required=True)
    setup.add_argument("--users", default="", help="交付对象")
    setup.add_argument("--criteria", default="", help="验收要求")
    setup.add_argument("--boundary", default="", help="使用边界")
    setup.add_argument("--expression", default="", help="可选的表达偏好")
    setup.add_argument(
        "--format",
        action="append",
        choices=briefing.FORMATS,
        default=[],
        help="本版本每次交付的文件格式，可重复",
    )
    setup.add_argument("--input", type=Path, action="append", required=True)
    setup.add_argument("--history", type=Path, action="append", required=True)
    setup.add_argument("--reference", type=Path, action="append", default=[])
    setup.add_argument(
        "--hold", action="append", default=[], help="对学习隔离指定原件位置，例如 out1@1/slide:2"
    )
    ops.add_parser("status")
    study = ops.add_parser("study-unit", help="从可见的同类样例归纳同页交付要求，不直接采纳")
    study.add_argument("--page", action="append", required=True, help="原始页键，如 out1@1/slide:2")
    study.add_argument("--out", type=Path, required=True)
    host.options(study)
    audit = ops.add_parser("check-units", help="按独立交付说明检查实际 PPTX，不调用模型")
    audit.add_argument("--units", type=Path, required=True)
    audit.add_argument("--pptx", type=Path, required=True)
    audit.add_argument("--instances", type=Path, help="本次应交实例与独立验收事实清单")
    audit.add_argument("--images", type=Path, help="同份成品的本地逐页 PNG，按 1.png、2.png 编号")
    audit.add_argument(
        "--look", type=Path, action="append", help="同类画面示例，可重复提供 2 至 12 张 PNG 或 JPEG"
    )
    audit.add_argument("--out", type=Path, required=True)
    regions = ops.add_parser("regions", help="本机预览正式模板区域和候选结果，不调用模型")
    fill = ops.add_parser("fill", help="按逐项核准的区域映射导出模板和血缘，不调用模型")
    for op in (regions, fill):
        op.add_argument("--template", type=Path, required=True)
        op.add_argument("--out", type=Path, required=True)
    fill.add_argument("--mapping", type=Path, required=True)
    fill.add_argument("--by", required=True)
    review = ops.add_parser("reply")
    review.add_argument("--decision", required=True)
    review.add_argument("--field", choices=[interview.NOTE, *interview.DIMENSIONS], default=interview.NOTE)
    review.add_argument("--by", required=True)
    review.add_argument("--file", required=True, type=Path)
    review.add_argument("--simulated", action="store_true")
    review.add_argument("--trial-only", action="store_true", help="答复仅授权本次试验")
    review.add_argument("--follow-up", action="store_true", help="答复试做后的补访")
    run = ops.add_parser("learn", help="从上次检查点继续，遇到访谈暂停")
    run.add_argument("--step", action="store_true")
    run.add_argument("--allow-images", action="store_true", help="首次学习时允许所选宿主读取获准材料的图像和局部放大图")
    write = ops.add_parser("replay", help="在只包含输入的独立工程试做候选")
    write.add_argument("--candidate", default="revised")
    write.add_argument("--out", type=Path, required=True)
    reflect = ops.add_parser("reflect", help="审阅已完成的试做，按需补访。按原命令继续至二次候选")
    case = ops.add_parser("case", help="按真实标识独立核对一个实例")
    case.add_argument("--candidate", default="revised")
    case.add_argument("--entity", required=True)
    case.add_argument("--match", type=Path, help="可选，评审人提供的表名到主键列的 JSON 映射")
    case.add_argument("--out", type=Path, required=True)
    case.add_argument("--direct", action="store_true", help="直接出图表，不先按候选逐项试算")
    for op in (write, case, reflect):
        op.add_argument("--units", type=Path, help="经选择的交付说明，只用于本次试做")
        op.add_argument(
            "--input", action="append", type=Path, help="完整替换本次输入。可重复，未提供才沿用原始输入"
        )
        op.add_argument("--run", help="独立运行名，相同选项和名称可断点续跑")
        op.add_argument("--request", default="", help="仅本次交付说明，不改变候选")
        op.add_argument("--style", type=Path, help="已获准的风格参考 PPTX，只读取安全样式")
        op.add_argument(
            "--format", action="append", choices=briefing.FORMATS, default=[], help="点名交付格式，可重复"
        )
    for op in (run, write, reflect, case):
        host.options(op)
    return top.parse_args(argv)


def _unit_list(path):
    from ..agent.artifacts.units import selected

    items = json.loads(path.read_text(encoding="utf8"))
    if isinstance(items, dict):
        items = items.get("units", [items.get("unit", items)])
    require(items, "请提供至少一份交付说明")
    return selected(items)


def _prepare(session, args):
    inputs = [(f.name, f.read_bytes()) for f in args.input] if args.input else None
    sample = briefing.reference(args.style.read_bytes()) if args.style else None
    contract = dict(session.manifest.get("contract", {}))
    if args.units:
        contract["units"] = _unit_list(args.units)
    preferences = briefing.options(contract, request=args.request, sample=sample, required=args.format)
    root, project = author.replay(
        session,
        getattr(args, "candidate", "revised"),
        files=inputs,
        preferences=preferences,
        run_id=args.run,
        completed=args.op == "reflect",
    )
    return root, project, preferences


def main(argv=None):
    args = arguments(argv)
    folder = args.dir.expanduser().resolve()
    if args.op == "check-units":
        from ..agent.artifacts import units

        require(not args.out.exists(), "请另存核查结果")
        instances = json.loads(args.instances.read_text(encoding="utf8")) if args.instances else None
        if args.instances:
            require(isinstance(instances, dict), "请提供独立实例清单")
        renders = None
        if args.images:
            count = len(list(args.images.glob("*.png")))
            require(0 < count <= 220, "请提供完整的逐页 PNG")
            renders = [(args.images / f"{n}.png").read_bytes() for n in range(1, count + 1)]
        if args.look:
            require(2 <= len(args.look) <= 12, "请提供 2 至 12 张同类画面样例")
        looks = [f.read_bytes() for f in args.look] if args.look else None
        report = units.audit(
            args.pptx.read_bytes(), _unit_list(args.units), instances=instances, renders=renders, looks=looks
        )
        registry.write_once(args.out, json.dumps(report, ensure_ascii=False, indent=2) + "\n")
        print(
            json.dumps(
                {
                    "state": report["state"],
                    "scope": report["scope"],
                    "blockers": report["blockers"],
                    "appearanceNeedsReview": report.get("appearance", {}).get("needsReview"),
                },
                ensure_ascii=False,
            )
        )
        if report["blockers"]:
            raise SystemExit(2)
        if report.get("appearance", {}).get("needsReview"):
            raise SystemExit(3)
        return
    if args.op in ("regions", "fill"):
        from ..agent.authoring.session import load
        from . import office_template, template_export

        raw = args.template.read_bytes()
        ext = args.template.suffix.lower()
        project = load(folder / "project.json")
        info = template_export.verify_layout(project, raw, ext)
        if args.op == "regions":
            info.update(
                choices=office_template.choices(project),
                revision=project["rev"],
                project=sources.fingerprint(project),
                approved=False,
                fixed=[],
                bindings={},
            )
            registry.write_once(args.out, json.dumps(info, ensure_ascii=False, indent=2) + "\n")
        else:
            spec = load(args.mapping)
            require(
                spec.get("project") == sources.fingerprint(project) and args.by.strip(),
                "请核对项目版本和签认人",
            )
            registry.write_once(args.out, template_export.bundle(project, raw, ext, spec, actor=args.by))
        return
    if args.op == "init":
        require(all(v.suffix.lower() in sources.FORMATS for v in args.input), "历史输入格式不受支持")
        require(
            all(v.suffix.lower() in sources.FORMATS for v in args.history + args.reference),
            "交付件与参考请选受支持的表格、演示文稿或文档",
        )
        contract = {
            k: v.strip()
            for k, v in {"users": args.users, "criteria": args.criteria, "boundary": args.boundary}.items()
            if v.strip()
        }
        contract.update(briefing.policy({"formats": args.format, "expression": args.expression}))
        start(
            folder,
            args.goal,
            args.input,
            args.history,
            hold=args.hold,
            references=args.reference,
            contract=contract,
        )
        print("已登记，预置业务定义 0 项")
        return
    invoke = None
    if args.op in ("learn", "replay", "reflect", "case", "study-unit"):
        invoke = host.select(args)
        if invoke is None:
            require(dsh.configured() and dsh.available(), "请配置 KOWIKI_MODEL_PROVIDER=dsh 并检查 Flash 可用性")
    session = Session(folder, invoke=invoke)
    if invoke:
        with parallel.single_lane():
            _execute(session, args)
    else:
        _execute(session, args)


def _execute(session, args):
    folder = session.path

    def report(value):
        if session.hosted:
            host.emit({"done": True, "result": value})
        else:
            print(value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, indent=2))

    if args.op == "study-unit":
        from ..agent.authoring import unit_learning

        require(not args.out.exists(), "请另存交付说明草案，避免覆盖原有修订")
        key = "unit-" + sources.fingerprint(args.page)[:16]
        draft = unit_learning.study(session, args.page, key)
        proposal = unit_learning.revise(session, draft, key + "-review")
        registry.write_once(args.out, json.dumps(proposal, ensure_ascii=False, indent=2) + "\n")
        report(f"同组样例符合 {proposal['matched']}/{len(args.page)}。草案未经确认，尚未应用。")
        return
    if args.op == "reply":
        interview.record(
            feedback.workspace(session) if args.follow_up else session,
            args.decision,
            args.field,
            args.file.read_text(encoding="utf8"),
            by=args.by,
            simulated=args.simulated,
            trial_only=args.trial_only,
        )
        print("已保存答复，仍需评审")
        return
    if args.op == "reflect":
        clean, _, _ = _prepare(session, args)
        child = feedback.for_replay(session, clean)
        if not (child.path / "turns/interview.json").exists():
            feedback.challenge(session, clean)
        if pipeline.waiting(child):
            report(child.get("turns/interview"))
        else:
            feedback.finish(session)
            lines = ["补访后候选 reviewed 已冻结，仍需独立验证"]
            for packet in feedback.completed(session)["evolution"]:
                lines.append(f"补访本体提案 {packet['id']} · 请用 quality evolution list --reviewed 核对")
            report("\n".join(lines))
        return
    if args.op in ("replay", "case"):
        require(args.candidate in ("initial", "contrasted", "revised", "reviewed"), "请选择已有的候选版本")
        require(not args.out.expanduser().exists(), "输出目录已存在，请使用新目录保留上次试做")
        root, project, preferences = _prepare(session, args)
        store = Store(root.path / "studio")
        findings = None
        if args.op == "replay":
            author.produce(root, project, preferences=preferences)
            rendered = pages.attach(store, project, root)
        else:
            match = (
                json.loads(args.match.read_text(encoding="utf8"))
                if args.match
                else (
                    root.get("turns/survey")["match"] if (root.path / "turns/survey.json").is_file() else {}
                )
            )
            require(
                isinstance(match, dict)
                and match
                and all(col in root.inputs.profile[k]["columns"] for k, col in match.items()),
                "请提供有效的表名和标识列",
            )
            # Keep a targeted diagnosis out of the original autonomous run and its receipts.
            hints = {} if args.direct else field_review.for_case(root, match)
            key = [args.entity, match, args.direct, preferences]
            if hints:
                key.append(hints)
            branch = root.path / "cases" / sources.fingerprint(key)
            root = author.inputs_only(
                branch,
                root.goal,
                [(d["name"], root.source.blob(d["ref"])[1]) for d in root.manifest["files"]],
                invoke=root.invoke,
            )
            root.field_hints = hints
            store = Store(root.path / "studio")
            book = None
            if not args.direct:
                book = execution.case_book(root, project, args.entity, match)
                findings = list(book.values())
            answer = exhibit.explain(
                root,
                project,
                args.entity,
                match,
                "基于给定实例明细，独立形成完整典型场景方案和必要说明。" + args.request,
                findings=findings,
            )
            project["deliveryPlan"] = briefing.describe(
                root, {"boundary": "单独指定实例回放", "formats": ["pptx"]}, preferences
            )
            rendered = exhibit.attach(
                store, project, root, args.entity, match, answer, book=book, standalone=True
            )
        output = args.out.expanduser().resolve()
        require(not output.exists(), "输出目录已存在，请使用新目录保留上次试做")
        from ..agent.artifacts import output_review
        from . import companion

        root.put("project", project)
        requested = project["deliveryPlan"]["formats"]
        raw_files = {
            fmt: (deck.powerpoint(project, rendered) if fmt == "pptx" else companion.export(project, fmt))
            for fmt in requested
        }
        review = output_review.inspect_files(project, rendered, raw_files)
        root.put("output-review", review)
        output.parent.mkdir(parents=True, exist_ok=True)
        # Export atomically. An interrupted rendering never blocks a same-run retry.
        with tempfile.TemporaryDirectory(dir=output.parent) as temp:
            target = Path(temp) / "artifacts"
            target.mkdir(mode=0o700)
            if args.op == "replay":
                choices = cases.coverage(root)
                if choices:
                    choices["exampleUsage"] = planning.example_usage(choices, rendered)
                save(target / "case-review.json", choices)
            if findings is not None:
                save(target / "judgments.json", findings)
                save(target / "judgment-pages.json", planning.judgment_pages(rendered))
                if root.field_hints:
                    save(target / "field-guidance.json", root.field_hints)
            for fmt, raw in raw_files.items():
                (target / ("draft." + fmt)).write_bytes(raw)
            save(
                target / "delivery.json",
                {
                    "agent": sources.fingerprint(session.get("context-" + args.candidate)),
                    "candidate": args.candidate,
                    "selection": project["selection"],
                    "preset": session.manifest["preset"],
                    "inputs": root.manifest["files"],
                    "plan": project["deliveryPlan"],
                    "operation": args.op,
                    "coverage": project.get("deliveryCoverage", {}),
                    "exports": {k: registry.digest(v) for k, v in raw_files.items()},
                    "run": str(root.path.relative_to(session.path)),
                    "checked": review["ok"],
                    "simulated": bool(session.get(args.candidate).get("simulated")),
                    "calls": dict(sorted(root.accepted.items())),
                },
            )
            save(target / "output-review.json", review)
            save(target / "lineage.json", model.lineage(project, rendered))
            save(target / "project.json", project)
            require(not output.exists(), "请使用新的输出目录")
            publish_directory(target, output)
        require(review["ok"], "成品与工作稿核对有异常，已保存诊断文件 output-review.json，请勿作为正式交付")
        report(f"已生成 {'、'.join(requested)} 候选试做稿，工作稿共 {len(rendered['pages'])} 页，未经发布")
        return
    if args.op == "learn":
        status = pipeline.advance(session, once=args.step, allow_images=args.allow_images)
    elif (folder / "progress.json").exists():
        status = pipeline.describe(session, session.get("progress")["done"])
    else:
        status = {"done": [], "next": "discover"}
    report({k: v for k, v in status.items()
            if k in {"done", "next", "label", "nextLabel", "counts", "waiting", "interview", "version", "coverage", "vision", "evolution"}})


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (KeyError, ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
