"""Offline business comparisons. Never load an HTTP host or send the oracle to the generator."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from ..agent import canvas, cli, definition, dsh, review
from ..ontology import require
from ..registry import digest, write_once
from ..sources import fingerprint, same
from ..workspace import files, projects_cli
from ..workspace.store import Store
from . import (
    assessment,
    element_review,
    hosts,
    policy,
    rubric,
    validation,
    vision_model,
    visual,
)


def arguments():
    p = argparse.ArgumentParser(
        prog="kowiki quality", description="离线复核已冻结的运行记录、项目或规则"
    )
    modes = p.add_subparsers(dest="action", required=True)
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
            sub.add_argument("--allow-dsh", action="store_true", required=True,
                             help="授权本机 dsh Flash 分别提取原件基准和回放历史输入")
            continue
        if action != "exercise":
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
            sub.add_argument("--multimodal", action="store_true", help="使用已配置的视觉模型逐页核查实际画面")
            sub.add_argument("--allow-dsh", action="store_true", help="允许将评测页图交给 dsh Flash 判读")
            sub.add_argument("--gold-images", type=Path, help="参考稿逐页 PNG 或 JPEG")
            sub.add_argument("--actual-images", type=Path, help="成品逐页 PNG 或 JPEG")
        else:
            sub.add_argument("--cases", type=Path, required=True)
            sub.add_argument(
                "--allow-dsh",
                action="store_true",
                required=True,
                help="授权本机 dsh Flash 读取规则定义和用例的输入",
            )
    return p


def read_file(path):
    require(
        path.is_file() and path.stat().st_size <= files.LIMIT,
        "资料不存在或超过文件上限",
    )
    return path.read_bytes()


def compare(bundle, args, store):
    require(args.gold or args.rubric, "请提供独立参考稿或要素表")
    require(
        bool(args.actual_images) == bool(args.gold_images)
        and (not args.actual_images or args.gold),
        "请一起提供两组逐页图片及参考稿",
    )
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
    if args.gold_images:
        visual.attach(
            store,
            s["id"],
            store.blob(s["id"], s["checks"]["gold"]["sha"]),
            args.gold_images,
        )
        visual.attach(store, s["id"], raw, args.actual_images)
    if getattr(args, "multimodal", False):
        vision_model.authorize(vision_model.status(True), getattr(args, "allow_dsh", False))
    delivery, _, _ = assessment.delivery_score(
        store, s, data, raw, trusted=True, alignment=args.alignment,
        multimodal=getattr(args, "multimodal", False)
    )
    sources = {k: v["sha"] for k, v in s["checks"].items()}
    return {
        "engine": assessment.VERSION,
        "agent": bundle["digest"],
        "run": run["id"],
        "trial": bundle["status"] == "trial",
        "inputDigest": run["inputDigest"],
        "fileDigest": digest(raw),
        "sources": sources,
        "policy": policy.describe(),
        "recordedStatus": saved["status"],
        "technical": review.summary(reread),
        "incomplete": run["incomplete"],
        "execution": element_review.report(bundle["graph"], data, run=run["id"], scope=run["scope"]),
        "delivery": delivery,
        "businessAccepted": False,
        "ontology": {"state": "unmeasured"},
        "scope": "离线交付对照。仅核实文件、记录和血缘的一致性。独立性与业务正确性须另行确认。",
    }


def exercise(bundle, args, folder):
    require(dsh.configured() and dsh.available(), "请配置可用的本机 dsh Flash")
    raw = read_file(args.cases)
    cases = rubric.parse_probes(raw)
    require(
        all(c["kind"] == "behavior" for c in cases), "独立规则回放只接受 behavior 用例"
    )
    results = validation.exercises(bundle["graph"], cases, folder)
    rows = []
    for index, case in enumerate(cases):
        response = results[index]
        rows.append(
            {
                **case,
                "actual": response,
                "pass": "error" not in response
                and same(response["value"], case["expected"]),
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
        elif args.action == "decision":
            from ..agent.authoring.session import Session
            from . import decision_cases, reassessment

            require(dsh.configured() and dsh.available(), "请配置可用的本机 dsh Flash")
            source = Session(args.dir)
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
        result = execute(arguments().parse_args(argv))
        print(json.dumps(result, ensure_ascii=False))
        if result.get("bothComplete") is False:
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
