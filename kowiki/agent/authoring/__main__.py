"""CLI for the same resumable learning and DORA checkpoints as the graphical host."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ...ontology import require
from ...registry import write_once
from .. import briefing, definition, projection, separation
from . import intake, interview, pipeline
from .session import Session, start


def candidate(session, *, name, agent_id, version, preview=False):
    require((session.path / "progress.json").is_file(), "请先执行 learn 形成候选")
    stages = list(pipeline.STAGES)
    done = session.get("progress")["done"]
    require(
        done == stages or (preview and "reconcile" in done and done == stages[:len(done)]),
        "完成学习并核对 DORA 答复后方可导出候选，原件对照后可用 --preview 试评",
    )
    draft = pipeline.projection(session, "revised" if done == stages else "contrasted")
    graph = projection.portable_graph(draft)
    guards = []
    for meta in session.manifest["files"]:
        if meta["role"] != "input":
            data = session.source.get(meta["ref"])[1]
            guards.append({"sha": meta["sha256"], "purpose": "study", **separation.input_signature(data)})
    return definition.seal(
        agent_id=agent_id,
        edition=version,
        name=name,
        goal=session.goal,
        graph=graph,
        delivery=briefing.options(session.manifest.get("contract", {})),
        ontology=draft["modules"],
        guards=guards,
    )


def summary(session, result):
    """Small enough for a Harness tool turn. The full report and evidence stay in the study."""
    files = session.manifest["files"]
    compact = {
        "goal": session.goal,
        "registered": {
            role: sum(f["role"] == role for f in files) for role in ("input", "history", "reference")
        },
        "held": len(session.manifest["hold"]),
        **{
            k: result[k]
            for k in ("status", "activity", "done", "next", "version", "counts", "waiting", "interview")
            if k in result
        },
    }
    if result.get("status") == "registered":
        compact["consent"] = (
            "仅完成本地登记。若用户尚未明确同意把本批文字和图片发给 dsh，请停在这里询问。"
            "仅提供学习请求或文件路径不代表同意发送。"
        )
    if "coverage" in result:
        coverage = result["coverage"]
        rows = coverage["files"]
        compact["coverage"] = {
            **{k: coverage[k] for k in ("version", "mode", "workers")},
            "files": len(rows),
            "withContent": sum(bool(r["blocks"]) for r in rows),
            **{k: sum(r.get(k, 0) for r in rows) for k in ("locations", "characters", "blocks", "cautions")},
        }
    if "vision" in result:
        # "pending" in the full report includes both unread AND read-but-uncertain images.
        compact["vision"] = {
            k: result["vision"][k] for k in ("model", "read", "zoomed", "unread", "uncertain")
        }
    if session.manifest.get("collection"):
        from . import collection

        compact.update(collection.compact(session, result))
        if result.get("status") == "needs_examples":
            compact["nextAction"] = "保留本批知识和原目录。待用户补充同一项目的配对案例后另建新一轮，禁止删除、重置或重跑登记。"
    return compact


def main():
    parser = argparse.ArgumentParser(
        prog="python -m kowiki.agent.authoring",
        description="用 dsh 通读图文、整理知识、判断案例能否重做，并导出试做定义或目录",
    )
    parser.add_argument("--dir", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="登记一组历史项目和可选通用资料")
    init.add_argument("--goal", help="期望学会的交付目标，--materials 不指定时从资料内容判断")
    init.add_argument("--materials", type=Path, action="append", default=[],
                      help="自动通读未标注用途的文件或目录，可重复；独立验收件须另存")
    init.add_argument("--mode", choices=("auto", "knowledge", "ability"),
                      help="--materials 默认自动判断；仅知识或希望学会交付也须核对内容")
    init.add_argument("--base-wiki", type=Path, help="只读复制明确选定的已有知识库，在本轮内续写")
    init.add_argument("--wiki-ref", action="append", default=[], metavar="ID",
                      help="允许逐块学习 --base-wiki 中选定的页面，只用作参考。可重复")
    init.add_argument("--folder", type=Path, help="递归登记同一项目的历史输入、历史交付和可选通用参考目录")
    init.add_argument("--elements", action="append", type=Path, default=[], help="专家要素表，仅用于引导学习范围")
    for role in ("input", "history", "reference"):
        init.add_argument(
            "--" + role,
            action="append",
            type=Path,
            help="指定文件或按用途分开的目录，可重复",
            default=[],
        )
    init.add_argument("--hold", action="append", default=[], help="隔离原件位置及所含图像，如 out1@1/slide:2")
    init.add_argument("--criteria", default="")
    init.add_argument("--format", action="append", choices=briefing.FORMATS, default=[])
    learn = sub.add_parser(
        "learn", help="让 dsh 根据所选资料归纳候选，有待访谈项时暂停"
    )
    learn.add_argument("--allow-dsh", action="store_true", required=True)
    learn.add_argument("--allow-images", action="store_true",
                       help="首次学习时，另行授权 dsh Flash 按需读取获准资料中的图片和局部放大图")
    learn.add_argument("--once", action="store_true")
    status = sub.add_parser("status")
    impact = sub.add_parser("impact", help="按原件或 Wiki 页反查直接引用、下游判断和版本差异")
    impact.add_argument("--wiki", type=Path, help="可选，和另一份授权的 Wiki 快照只读对比")
    notes = sub.add_parser("notes", help="查看指定资料在汇总前的分块笔记和原始位置")
    notes.add_argument("--ref", required=True)
    notes.add_argument("--start", type=int, default=0)
    reply = sub.add_parser("answer", help="逐项记录专家原话，模拟访谈须显式标记")
    reply.add_argument("--decision", required=True)
    reply.add_argument("--field", choices=[interview.NOTE, *interview.DIMENSIONS], default=interview.NOTE)
    reply.add_argument("--by", required=True)
    reply.add_argument("--simulated", action="store_true")
    for command in (init, learn, status, reply):
        command.add_argument("--summary", action="store_true", help="只返回登记数量、通读及读图统计、阶段和待访谈问题")
    export = sub.add_parser("export", help="只可导出试做候选，无发布权限")
    export.add_argument("--id", required=True)
    export.add_argument("--name", required=True)
    export.add_argument("--version", default="1.0.0")
    target = export.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="单独保存试做定义 JSON")
    target.add_argument("--out-dir", type=Path, help="另存完整试做目录，包括定义、作业说明、运行时和清单")
    export.add_argument("--preview", action="store_true", help="允许试评已对照、尚未完成访谈的草稿")
    a = parser.parse_args()
    if a.action == "init" and a.materials:
        from . import collection

        require(not (a.input or a.history or a.folder or a.reference or a.elements
                     or a.hold or a.criteria or a.format), "自动学习与已指定角色或隔离位置不能混用，请单独登记")
        collection.register(a.dir, a.materials, goal=a.goal, mode=a.mode or "auto",
                            base_wiki=a.base_wiki, wiki_refs=a.wiki_ref)
    elif a.action == "init":
        require(a.goal and not a.mode and not a.base_wiki and not a.wiki_ref,
                "自由资料请使用 --materials。显式配对模式需要 --goal，不能设置 --mode 或 --base-wiki")
        group = intake.resolve(
            a.dir, a.folder, inputs=a.input, history=a.history, references=a.reference, elements=a.elements
        )
        start(
            a.dir,
            a.goal,
            group["input"],
            group["history"],
            references=group["reference"],
            hold=a.hold,
            elements=group["elements"],
            contract={"deliver": a.goal, "criteria": a.criteria, "formats": a.format},
        )
        if not a.summary:
            return {"status": "registered"}
    session = Session(a.dir)
    batch = session if session.manifest.get("collection") else None
    if batch:
        from . import collection

        if a.action == "impact":
            return collection.impact(batch, a.wiki)
        if a.action in ("init", "learn", "status"):
            if a.action == "learn":
                result = collection.advance(batch, once=a.once, allow_images=a.allow_images)
            else:
                result = collection.describe(batch)
            return summary(batch, result) if a.summary else result
        if a.action == "notes":
            from . import reading

            require((batch.path / "batch.json").exists(), "请先完成逐块通读")
            return reading.findings(batch.path, batch.get("batch").get("reading"), a.ref, a.start)
        session = collection.ability(batch)
    require(a.action != "impact", "仅 --materials 学习目录支持反查知识引用")
    if a.action == "notes":
        from . import reading

        require((session.path / "progress.json").is_file(), "请先完成逐块通读")
        return reading.findings(session.path, session.get("progress").get("readingDigest"), a.ref, a.start)
    if a.action == "export":
        result = candidate(session, name=a.name, agent_id=a.id, version=a.version, preview=a.preview)
        if a.out_dir:
            from .. import package
            from .session import staging

            with staging(a.out_dir) as dest:
                for name, content in package.entries(result).items():
                    write_once(dest / name, content)
            return {"status": "trial", "digest": result["digest"], "entry": "agent.json", "manifest": "manifest.json"}
        write_once(a.out, definition.encode(result))
        return {"status": "trial", "digest": result["digest"]}
    if a.action == "answer":
        require(
            (session.path / "turns/interview.json").is_file()
            and not (session.path / "revised.json").exists(),
            "当前没有可答复的访谈",
        )
        interview.record(
            session,
            a.decision,
            a.field,
            sys.stdin.read(4001),
            simulated=a.simulated,
            by=a.by,
        )
    if batch:
        report = collection.describe(batch)
        return summary(batch, report) if a.summary else report
    if a.action == "learn":
        result = pipeline.advance(session, once=a.once, allow_images=a.allow_images)
    elif (session.path / "progress.json").is_file():
        result = pipeline.describe(session, session.get("progress")["done"])
    elif (session.path / "reading-progress.json").is_file():
        result = {"status": "incomplete", "activity": session.get("reading-progress")}
    else:
        result = {"status": "registered"}
    return summary(session, result) if a.summary else result


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(definition.encode(main()))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
