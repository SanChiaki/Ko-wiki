"""Offline business comparisons. Never load an HTTP host or send the oracle to the generator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..agent import canvas, cli, definition, dsh, host, review
from ..ontology import require
from ..registry import digest, write_once
from ..sources import fingerprint
from ..workspace import files, projects_cli
from ..workspace.store import Store
from . import (
    assessment,
    business,
    element_review,
    hosts,
    layers,
    policy,
    rubric,
    validation,
    vision_model,
    visual,
    visual_quality,
)


def _image_options(parser):
    parser.add_argument("--cache-dir", type=Path, help="当前项目专用的本地页图和判读缓存目录")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--actual-images", type=Path, help="成品逐页 PNG 或 JPEG")
    source.add_argument("--trusted-local", action="store_true", help="仅对已核实可信的成品 PPTX 启动本机渲染器")


def arguments():
    p = argparse.ArgumentParser(
        prog="kowiki quality", description="离线复核已冻结的运行记录、项目或规则"
    )
    modes = p.add_subparsers(dest="action", required=True)
    check = modes.add_parser("visual", help="单独检查成品 PPT 排版和视觉质量，不能代替业务验收")
    check.add_argument("--pptx", required=True, type=Path, help="待评测的 PPTX")
    check.add_argument("--out", required=True, type=Path)
    _image_options(check)
    projects_cli.evaluation_options(check, standalone=True)
    biz = modes.add_parser("business", help="用独立判据核对计算、约束、决策和交付")
    biz.add_argument("--actual", type=Path, required=True, help="冻结的事实与交付提取值 JSON")
    biz.add_argument("--checks", type=Path, required=True, help="独立业务核对项 JSON")
    biz.add_argument("--out", type=Path, required=True)
    changes = modes.add_parser("corrections", help="对同一组访谈用例盲测修订前后的判断")
    changes.add_argument("--dir", type=Path, required=True, help="已完成访谈修订的配对学习目录")
    changes.add_argument("--follow-up", action="store_true", help="改为比较补访前后")
    host.options(changes, required=False)
    changes.add_argument("--out", type=Path, required=True)
    editions = modes.add_parser("revision", help="逐句对照新旧两版规范，不需要 Agent 和模型")
    editions.add_argument("--before", type=Path, nargs="+", required=True, help="旧版规范原件，可列多份")
    editions.add_argument("--after", type=Path, nargs="+", required=True, help="新版规范原件，可列多份")
    editions.add_argument("--out", type=Path, required=True)
    from . import evolution_cli

    evolution_cli.arguments(modes, Path)
    trace = modes.add_parser("trace-directory", help="只读核对作业目录中的 PPT、判断与原表")
    trace.add_argument("--dir", required=True, type=Path, help="作业根目录")
    trace.add_argument("--pptx", required=True, help="相对作业目录的 PPTX 路径")
    trace.add_argument("--observations", help="选用一份 JSONL，默认使用 PPT 同目录的 observations.jsonl")
    images = modes.add_parser("attach-images", help="为本地 Agent 或项目已保存的 PPTX 登记逐页图片")
    images.add_argument("--dir", required=True, type=Path, help="本机工作区")
    images.add_argument("--id", required=True, help="Agent 或项目标识")
    images.add_argument("--pptx", required=True, type=Path, help="该工作区中已登记的原始文件")
    images.add_argument("--images", required=True, type=Path, help="与文件对应的连续编号 PNG 或 JPEG")
    for action, title in (
        ("run", "用独立要素表和参考稿对照便携运行的 PPT"),
        ("hosts", "核对独立运行和网页下载的模型回执、输入与 PPT"),
        ("project", "核对本地项目的交付稿与本体"),
        ("exercise", "按独立用例回放指定决策，不向模型提供预期结果"),
        ("decision", "从历史案例和明示约束核对一项决策"),
        ("added-case", "用现有定义对照一个新增的历史项目，列出差异和没有覆盖的内容"),
    ):
        sub = modes.add_parser(action, help=title)
        sub.add_argument("--out", type=Path, required=True)
        if action != "project":
            sub.add_argument("--agent", type=Path, required=True)
            sub.add_argument("--pin", required=True)
            sub.add_argument(
                "--trial", action="store_true", help="允许未发布的试做定义"
            )
        if action == "hosts":
            sub.add_argument("--dir", type=Path, required=True)
            sub.add_argument("--web-report", type=Path, required=True)
            sub.add_argument("--web-pptx", type=Path, required=True)
            sub.add_argument(
                "--dsh-flash",
                action="store_true",
                help="要求两个入口分别使用当前配置的 Flash",
            )
            continue
        if action == "added-case":
            sub.add_argument("--dir", type=Path, required=True, help="只登记了新增历史项目的输入与交付的目录")
            sub.add_argument("--case", help="目录里有多个历史项目时选择其中一个")
            host.options(sub)
            continue
        if action == "decision":
            sub.add_argument("--dir", type=Path, required=True, help="有成组输入与历史交付的学习目录")
            sub.add_argument("--decision", required=True, help="已选版本中的决策标识")
            sub.add_argument("--element", help="仅核对这项决策中的指定要素")
            sub.add_argument("--case", help="有多个历史项目时选择其中一个")
            sub.add_argument("--retest-from", type=Path, help="复用已核对的原评测基准，禁止重新摘取答案")
            evidence = sub.add_mutually_exclusive_group()
            evidence.add_argument("--fixed-evidence", action="store_true", help="按原报告重新取证，校验一致后只对比判断")
            evidence.add_argument("--supplement", action="store_true", help="原试答全部待核时仅用同一输入补查一次")
            sub.add_argument("--prior-reflection", type=Path, help="在复测作答完成后，按原复盘逐条核对变化")
            sub.add_argument("--reflection-out", type=Path, help="另存评测后 Agent 的自主补查、分歧和访谈问题")
            host.options(sub)
            continue
        if action != "exercise":
            projects_cli.evaluation_options(sub)
            sub.add_argument("--dir", type=Path, required=True)
            sub.add_argument("--gold", type=Path)
            sub.add_argument("--rubric", type=Path)
            modes_ = ["content", "index"] + (
                ["definition"] if action == "project" else []
            )
            sub.add_argument("--alignment", choices=modes_, default="content")
        if action == "project":
            sub.add_argument("--id", required=True)
            sub.add_argument("--probes", type=Path)
            sub.add_argument("--submission", type=Path)
            sub.set_defaults(studio="evaluate")
        elif action == "run":
            sub.add_argument("--business", type=Path, help="独立业务核对项 JSON，按实际 PPT 文本复核")
            sub.add_argument("--multimodal", action="store_true", help="双图核对参考稿与成品，单稿质量请用 --visual-quality")
            _image_options(sub)
            sub.add_argument("--gold-images", type=Path, help="参考稿逐页 PNG 或 JPEG")
        else:
            sub.add_argument("--cases", type=Path, required=True)
            host.options(sub)
    return p


def read_file(path):
    require(path.is_file(), "找不到指定资料")
    return path.read_bytes()


def _prepare_images(store, pid, raw, args):
    invoke = vision_model.select_cli(args)
    if args.actual_images:
        visual.attach(store, pid, raw, args.actual_images)
    elif args.trusted_local:
        visual.render_trusted(store, pid, raw)
    return invoke


def compare(bundle, args, store):
    actual = args.actual_images or args.trusted_local
    require(args.gold or args.rubric or getattr(args, 'business', None) or actual or args.visual_quality or args.delivery_mode == "autonomous",
            "请提供独立参考稿、要素表或成品页图。仅检查自主出稿可用 --delivery-mode autonomous")
    require(not args.gold_images or (args.gold and actual), "双图对照请提供两组逐页图片及参考稿")
    require(not args.multimodal or (args.gold and args.gold_images and actual),
            "双图判读需要参考稿和两侧页图。单稿请用 --visual-quality")
    state, run, saved, native, reread, changed = cli.read_result(args.dir, bundle)
    require(not changed, "成品与冻结评测记录不符，请核对版本")
    require("pptx" in native, "本轮未交付 PPT")
    data = canvas.resolve(state)
    require(
        fingerprint(data) == fingerprint(cli._json(args.dir / "lineage.json")),
        "血缘文件与冻结的工作稿不符",
    )
    # Only the derived view and original input digests enter the comparison.
    # Do not trust paths, project metadata or an evaluator supplied by the artifact.
    s = {
        "id": "comparison", "checks": {}, "baseline": {},
        "docs": dict(state["docs"]), "deliveryGuards": bundle["guards"],
    }
    style = bundle["delivery"].get("reference")
    if style:
        s["styleSources"] = [style["source"]]
    raw = native["pptx"]
    for name in ("gold", "rubric"):
        path = getattr(args, name)
        if path:
            content = read_file(path)
            require(name != "gold" or content != raw, "不能以成品自身作为独立参考")
            assessment.install(
                store, s, files.register(store, s, path.name, content, name)
            )
    # Keep the sealed rubric and PPTX bytes in the temporary store, even with a persistent image cache.
    cache = Store(args.cache_dir) if args.cache_dir else store
    invoke = _prepare_images(cache, "visual", raw, args)
    if args.gold_images:
        visual.attach(
            cache,
            "visual",
            store.blob(s["id"], s["checks"]["gold"]["sha"]),
            args.gold_images,
        )
    delivery, pages, _ = assessment.delivery_score(
        store, s, data, raw, trusted=True, alignment=args.alignment,
        multimodal=args.multimodal, delivery_mode=args.delivery_mode, run_visual=args.visual_quality,
        visual_profile=args.visual_profile, visual_goal=args.visual_goal, image_store=cache, visual_pid="visual",
        image_host=invoke,
    )
    sources = {k: v["sha"] for k, v in s["checks"].items()}
    checked = {}
    if getattr(args, "business", None):
        spec = read_file(args.business)
        sources["business"] = digest(spec)
        checked["business"] = assessment.business_score(data, pages, business.decode(spec), delivery,
                                                         trusted=True, artifacts=native)
    execution = element_review.report(bundle["graph"], data, run=run["id"], scope=run["scope"])
    delivery["dimensions"] = assessment.dimensions(delivery, execution=execution)
    return {
        **checked,
        "engine": assessment.VERSION,
        "agent": bundle["digest"],
        "run": run["id"],
        "trial": bundle["status"] == "trial",
        "inputDigest": run["inputDigest"],
        "fileDigest": digest(raw),
        "sources": sources,
        "policy": policy.describe(mode=delivery["deliveryMode"]),
        "recordedStatus": saved["status"],
        "technical": review.summary(reread),
        "layerReview": layers.project({**state, "agentRun": run, "agentReview": reread},
                                      facts=data["facts"], comparison=checked.get("business"),
                                      submitted={fmt: digest(raw) for fmt, raw in native.items()}),
        "incomplete": run["incomplete"],
        "execution": execution,
        "delivery": delivery,
        "businessAccepted": False,
        "ontology": {"state": "unmeasured"},
        "scope": "离线交付对照。仅核实文件、记录和血缘的一致性。独立性与业务正确性须另行确认。",
    }


def _model(args):
    invoke = host.select(args)
    if invoke is None:
        require(dsh.configured() and dsh.available(), "请配置可用的本机 dsh Flash")
    return invoke


def exercise(bundle, args, folder):
    invoke = _model(args)
    raw = read_file(args.cases)
    cases = rubric.parse_probes(raw)
    require(
        all(c["kind"] == "behavior" for c in cases), "独立规则回放只接受 behavior 用例"
    )
    results = validation.exercises(bundle["graph"], cases, folder, invoke=invoke)
    rows = []
    for index, case in enumerate(cases):
        response = results[index]
        rows.append(
            {
                **case,
                "actual": response,
                "pass": "error" not in response
                and rubric.matches_replay(response, case),
            }
        )
    return {
        "engine": assessment.VERSION,
        "agent": bundle["digest"],
        "trial": bundle["status"] == "trial",
        "cases": digest(raw),
        "exercises": assessment.summary(rows),
        "businessAccepted": False,
        "scope": "仅回放所选决策，不能替代整体验收。",
    }


def execute(args):
    if args.action == "evolution":
        from . import evolution_cli

        return evolution_cli.execute(args)
    if args.action == "trace-directory":
        from .job_trace import directory

        return directory(args.dir, pptx=args.pptx, log=args.observations)
    if args.action == "attach-images":
        require((args.dir / "studio.sqlite").is_file(), "未找到本地工作区")
        store = Store(args.dir)
        raw = read_file(args.pptx)
        sha = digest(raw)
        require(args.pptx.suffix.lower() == ".pptx" and (store.folder(args.id)/"assets"/sha).is_file(),
                "该 Agent 或项目中没有完全相同的 PPTX")
        saved = visual.attach(store, args.id, store.blob(args.id, sha), args.images)
        return {"document": sha, "pages": len(saved["pages"]), "engine": saved["engine"]}
    require(not args.out.exists() and not args.out.is_symlink(), "报告路径已存在")
    if args.action == "visual":
        with TemporaryDirectory() as tmp:
            store, pid = Store(args.cache_dir or tmp), "visual"
            raw = read_file(args.pptx)
            from ..sources import inspect_package

            inspect_package(raw, ".pptx")
            invoke = _prepare_images(store, pid, raw, args)
            quality = visual_quality.inspect(store, pid, raw, run=args.visual_quality, image_host=invoke,
                                             profile=args.visual_profile, goal=args.visual_goal)
            report = {"engine": assessment.VERSION, "visualQuality": quality, "businessAccepted": False}
            write_once(args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
            return {"written": True, "report": str(args.out), "businessAccepted": False,
                    "pages": quality["total"], "nativeFindings": quality["native"]["total"],
                    "modelPages": quality["modelReview"]["read"], "state": quality["state"]}
    if args.action == "business":
        report = business.evaluate(business.decode(read_file(args.actual)), business.decode(read_file(args.checks)))
        write_once(args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
        return {"written": True, "report": str(args.out), "businessAccepted": False,
                "passed": report["passed"], "state": report["state"],
                "axes": {k: v["state"] for k, v in report["axes"].items()}}
    if args.action == "revision":
        from . import editions

        report = editions.compare(args.before, args.after)
        write_once(args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
        return {"written": True, "report": str(args.out), "businessAccepted": False, **report["summary"]}
    if args.action == "corrections":
        from ..agent.authoring.session import Session
        from . import corrections

        live = host.calling(args) or args.allow_dsh
        session = Session(args.dir, invoke=_model(args) if live else None)
        if session.manifest.get("collection"):
            from ..agent.authoring.collection import ability

            session = ability(session)
        with TemporaryDirectory() as tmp:
            report = corrections.study(session, Path(tmp), follow_up=args.follow_up, allow_model=live)
        write_once(args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
        return {"written": True, "report": str(args.out), "businessAccepted": False, **report["summary"]}
    if args.action == "project":
        require((args.dir / "studio.sqlite").is_file(), "未找到本地工作区")
        return projects_cli.command(Store(args.dir), args)
    bundle = cli._json(args.agent, 4_000_000)
    definition.verify(bundle, pin=args.pin, allow_trial=args.trial)
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        if args.action == "hosts":
            _, run, saved, native, _, changed = cli.read_result(args.dir, bundle)
            require(not changed and "pptx" in native, "请核对独立交付的 PPT")
            web = cli._json(args.web_report)
            report = hosts.compare(
                bundle,
                (run, saved, native["pptx"]),
                (web["run"], web["review"], read_file(args.web_pptx)),
                flash=args.dsh_flash,
            )
            summary = {
                k: report[k]
                for k in ("conditionsMatch", "bothComplete", "flashChecked")
            }
        elif args.action == "exercise":
            report = exercise(bundle, args, folder)
            summary = {
                "passed": report["exercises"]["passed"],
                "total": report["exercises"]["total"],
            }
        elif args.action == "added-case":
            from ..agent.authoring.session import Session
            from . import added_case

            report = added_case.run(bundle, Session(args.dir, invoke=_model(args)), args.case, folder)
            states = [row["state"] for row in report["decisions"]]
            summary = {"decisions": len(states), **{k: states.count(k) for k in ("same", "different", "empty", "failed")},
                       "uncomparable": len(report["uncomparable"]), "uncovered": len(report["coverage"]["missing"])}
        elif args.action == "decision":
            from ..agent.authoring.session import Session
            from . import decision_cases, reassessment

            source = Session(args.dir, invoke=_model(args))
            require(not (args.fixed_evidence or args.supplement or args.prior_reflection) or args.retest_from,
                    "补查或对照须关联原评测")
            require(not args.prior_reflection or args.reflection_out, "请指定复测复盘输出")
            previous = ()
            if args.reflection_out:
                require(not args.reflection_out.exists() and not args.reflection_out.is_symlink()
                        and args.reflection_out.resolve() != args.out.resolve(), "请为复盘选择新的独立路径")
            if args.retest_from:
                before = cli._json(args.retest_from)
                require(before["decision"] == args.decision and (not args.case or args.case == before["case"])
                        and (not args.element or args.element == before["element"]), "请核对复测决策、项目与要素")
                if args.prior_reflection:
                    prior = cli._json(args.prior_reflection)
                    require(prior["report"] == fingerprint(before)
                            and prior["digest"] == fingerprint({k: v for k, v in prior.items() if k != "digest"}),
                            "复盘记录与原报告不一致")
                    previous = prior["findings"]
                report = reassessment.replay(bundle, source, before, folder / "predict",
                                             fixed_evidence=args.fixed_evidence, supplement=args.supplement)
            else:
                report = decision_cases.run(bundle, source, args.decision, folder, case=args.case,
                                            element=args.element)
            summary = report["summary"]
            if args.reflection_out and report["cases"]:
                # The primary score must survive even if the optional model review is interrupted.
                write_once(args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2))
                origins = source.get("decision-sources") if (source.path / "decision-sources.json").exists() else {}
                audit = reassessment.investigate(bundle, source, report, folder / "review", evidence=origins,
                                                 prior_findings=previous)
                write_once(args.reflection_out, json.dumps(audit, ensure_ascii=False, allow_nan=False, indent=2))
                return {"written": True, "report": str(args.out), "businessAccepted": False,
                        **summary, "reflection": str(args.reflection_out)}
        else:
            report = compare(bundle, args, Store(folder))
            summary = {
                "delivery": report["delivery"]["state"],
                **({"business": report["business"]["state"]} if "business" in report else {}),
                "technical": report["technical"]["status"],
                "incomplete": report["incomplete"],
            }
    write_once(
        args.out, json.dumps(report, ensure_ascii=False, allow_nan=False, indent=2)
    )
    return {
        "written": True,
        "report": str(args.out),
        "businessAccepted": False,
        **summary,
    }


def main(argv=None):
    try:
        args = arguments().parse_args(argv)
        result = execute(args)
        if host.calling(args):
            host.emit({**result, "done": True})
        else:
            print(json.dumps(result, ensure_ascii=False))
        if result.get("bothComplete") is False or result.get("passed") is False or result.get("business") in ("failed", "incomplete"):
            return 2
        return 0
    except (
        OSError,
        TypeError,
        KeyError,
        ValueError,
        IndexError,
        AttributeError,
    ) as exc:
        print(f"无法复核，{exc}", file=sys.stderr)
        return 1
