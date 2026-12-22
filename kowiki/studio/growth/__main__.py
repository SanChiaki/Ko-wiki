"""Command line for local, resumable, empty learning."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from ...ontology import require
from .. import deck, dsh, model
from ..store import Store
from . import author, cases, exhibit, interview, judgments, pages, pipeline
from . import review as feedback
from .session import Session, save, start


def arguments(argv):
    top = argparse.ArgumentParser(description="从空白业务定义学习历史交付，使用本机 dsh Flash")
    top.add_argument("--dir", type=Path, required=True, help="独立的本机学习目录")
    ops = top.add_subparsers(dest="op", required=True)
    setup = ops.add_parser("init", help="登记获准学习的材料，不调用模型")
    setup.add_argument("--goal", required=True)
    setup.add_argument("--input", type=Path, action="append", required=True)
    setup.add_argument("--history", type=Path, action="append", required=True)
    setup.add_argument("--reference", type=Path, action="append", default=[])
    setup.add_argument(
        "--hold", action="append", default=[], help="对学习隔离指定原件位置，例如 out1@1/slide:2"
    )
    ops.add_parser("status")
    review = ops.add_parser("reply")
    review.add_argument("--decision", required=True)
    review.add_argument("--field", choices=list(interview.DIMENSIONS), required=True)
    review.add_argument("--by", required=True)
    review.add_argument("--file", required=True, type=Path)
    review.add_argument("--simulated", action="store_true")
    review.add_argument("--follow-up", action="store_true", help="答复试做后的补访")
    run = ops.add_parser("learn", help="从上次检查点继续，遇到访谈暂停")
    run.add_argument("--step", action="store_true")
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
    for op in (run, write, reflect, case):
        op.add_argument(
            "--allow-dsh", action="store_true", required=True, help="已获准交给 dsh 连接的模型服务处理"
        )
    return top.parse_args(argv)


def main(argv=None):
    args = arguments(argv)
    folder = args.dir.expanduser().resolve()
    if args.op == "init":
        require(all(v.suffix.lower() in (".csv", ".xlsx") for v in args.input), "历史输入请选择表格")
        require(
            all(v.suffix.lower() in (".pptx", ".txt", ".md") for v in args.history + args.reference),
            "交付件与参考请选演示文稿或文本",
        )
        start(folder, args.goal, args.input, args.history, hold=args.hold, references=args.reference)
        print("已登记，预置业务定义 0 项")
        return
    session = Session(folder)
    if args.op in ("learn", "replay", "reflect", "case"):
        require(dsh.configured() and dsh.available(), "请配置 KOWIKI_MODEL_PROVIDER=dsh 并检查 Flash 可用性")
    if args.op == "reply":
        interview.record(
            feedback.workspace(session) if args.follow_up else session,
            args.decision,
            args.field,
            args.file.read_text(encoding="utf8"),
            by=args.by,
            simulated=args.simulated,
        )
        print("已保存答复，仍需评审")
        return
    if args.op == "reflect":
        child = feedback.workspace(session)
        if not (child.path / "turns/interview.json").exists():
            clean, _ = author.replay(session, "revised")
            feedback.challenge(session, clean)
        if pipeline.waiting(child):
            print(json.dumps(child.get("turns/interview"), ensure_ascii=False, indent=2))
        else:
            feedback.finish(session)
            print("补访后候选 reviewed 已冻结，仍需独立验证")
        return
    if args.op in ("replay", "case"):
        require(args.candidate in ("initial", "contrasted", "revised", "reviewed"), "请选择已有的候选版本")
        require(not args.out.expanduser().exists(), "输出目录已存在，请使用新目录保留上次试做")
        root, project = author.replay(session, args.candidate)
        store = Store(root.path / "studio")
        findings = None
        if args.op == "replay":
            author.produce(root, project)
            rendered = pages.attach(store, project, root)
            root.put("project", project)
        else:
            match = (
                json.loads(args.match.read_text(encoding="utf8"))
                if args.match
                else root.get("turns/survey")["match"]
            )
            require(
                isinstance(match, dict)
                and match
                and all(col in root.inputs.profile[k]["columns"] for k, col in match.items()),
                "请提供有效的表名和标识列",
            )
            if not args.direct:
                decisions = judgments.resolve(root, project, args.entity, match)
                rows = judgments.verify(root, match, args.entity, decisions)
                findings = judgments.reconcile(root, project, match, args.entity, rows)
            answer = exhibit.explain(
                root,
                project,
                args.entity,
                match,
                "基于给定实例明细，独立形成一页完整典型场景方案和必要说明。",
                findings=findings,
            )
            rendered = exhibit.attach(store, project, root, args.entity, match, answer)
        output = args.out.expanduser().resolve()
        require(not output.exists(), "输出目录已存在，请使用新目录保留上次试做")
        output.mkdir(mode=0o700, parents=True)
        if args.op == "replay":
            save(output / "case-review.json", cases.coverage(root))
        if findings is not None:
            save(output / "judgments.json", findings)
        (output / "draft.pptx").write_bytes(deck.powerpoint(project, rendered))
        save(output / "lineage.json", model.lineage(project, rendered))
        save(output / "project.json", project)
        print(f"已生成 {len(rendered['pages'])} 页候选试做稿，未经发布")
        return
    if args.op == "learn":
        status = pipeline.advance(session, once=args.step)
    elif (folder / "progress.json").exists():
        status = pipeline.describe(session, session.get("progress")["done"])
    else:
        status = {"done": [], "next": "discover"}
    print(
        json.dumps(
            {
                k: v
                for k, v in status.items()
                if k in {"done", "next", "label", "nextLabel", "counts", "waiting", "interview", "version"}
            },
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    try:
        main()
    except (KeyError, ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
