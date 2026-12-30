"""CLI for the same resumable learning and DORA checkpoints as the graphical host."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ...ontology import require
from ...registry import write_once
from .. import briefing, definition, host
from . import (
    cards,
    checkpoint_query,
    evolution,
    intake,
    interview,
    ontology_share,
    parallel,
    pilots,
    pipeline,
    study_inbox,
)
from .candidate import candidate
from .session import Session, start


def report(session, result, compact):
    if "agent" in session.manifest:
        result = {**result, "agent": session.manifest["agent"]}
    if pilots.active(session, "questions") and ("status" in result or "done" in result):
        state = study_inbox.snapshot(session, full=not compact)
        result = {**result, "inbox": {k: state[k] for k in ("cursor", "open", "toReview")}}
        if state.get("inquiry"):
            result["inbox"]["inquiry"] = state["inquiry"]
        if result.get("interview"):
            from ...sources import fingerprint

            result["inbox"]["plan"] = fingerprint(result["interview"])
    return summary(session, result) if compact else result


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
            for k in ("agent", "status", "inbox", "activity", "checkpoint", "done", "next", "version",
                      "counts", "waiting", "interview", "recordLearning")
            if k in result
        },
    }
    if result.get("corrections"):
        pack = result["corrections"]
        compact["corrections"] = {
            "cases": sum(len(r.get("examples", [])) for r in pack["rules"]),
            "pending": sum("pending" in r for r in pack["rules"]),
            "trialOnly": pack["trialOnly"], "simulated": pack["simulated"],
            "recorded": bool(result.get("correctionReplay")),
            "nextAction": "用 kowiki quality corrections 离线核对两版盲测结果，再由专家逐项核对预期。试做定义不代表已验证。",
        }
    if result.get("evolution"):
        if "interview" in compact:
            compact["interview"] = {k: v for k, v in compact["interview"].items() if k != "evolution"}
        compact["evolutionCounts"] = evolution.counts(result["evolution"])
        compact["evolution"] = [{"id": p["id"], "operations": [v["op"] for v in p["operations"]]}
                                for p in result["evolution"]]
    if result.get("status") == "registered":
        compact["consent"] = (
            "仅完成本地登记。请按用户授权的范围在当前会话学习，读图需另行授权。"
            "登记不会启动其他模型或发送资料。"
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
        if result.get("route", {}).get("unconfirmedRoles"):
            compact["nextAction"] = result["route"]["reason"]
        elif result.get("status") == "needs_examples":
            compact["nextAction"] = ("要素本体已可查询，使用 ontology 查看依据和待核项。"
                                     if result.get("ontology") else "") + (
                "保留本批知识和原目录。交付试做还需要同一项目的配对案例，请另建新一轮，禁止删除、重置或重跑登记。")
    return compact


def learn_study(session, args):
    from . import checkpoint_store, checkpoints, collection

    if args.elements:
        from . import ontology_study

        require(session.manifest.get("collection") and not args.once,
                "补接要素请使用已建库的自动学习目录，无需 --once")
        result = ontology_study.attach(session, args.elements)
    elif session.manifest.get("collection"):
        result = collection.advance(session, once=args.once, allow_images=args.allow_images)
    else:
        result = checkpoints.paired(session, once=args.once, allow_images=args.allow_images)
        if snapshot := checkpoint_store.latest(session):
            result["checkpoint"] = snapshot
    return report(session, result, args.summary)


def main():
    parser = argparse.ArgumentParser(
        prog="python -m kowiki.agent.authoring",
        description="由当前宿主通读图文、整理知识、判断案例能否重做，并导出试做定义或目录",
    )
    parser.add_argument("--dir", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="登记一组历史项目和可选通用资料")
    init.add_argument("--agent-name", help="一键构建时登记 Agent 名称和固定 ID，后续沿用同一 Agent")
    init.add_argument("--goal", help="期望学会的交付目标，--materials 不指定时从资料内容判断")
    init.add_argument("--materials", type=Path, action="append", default=[],
                      help="自动通读未标注用途的文件或目录，可重复；独立验收件须另存")
    init.add_argument("--mode", choices=("auto", "knowledge", "ability"),
                      help="--materials 默认自动判断；仅知识或希望学会交付也须核对内容")
    init.add_argument("--pilot", choices=pilots.MODES, action="append", default=[],
                      help="新建任务时试用学习中提问或片段阅读，可重复")
    init.add_argument("--early-input", action="append", default=[], metavar="REF",
                      help="已核实用途、允许提前显示的项目输入，如 doc1@1。双开时可只读查询并显示核查依据")
    init.add_argument("--early-reference", action="append", default=[], metavar="REF",
                      help="已核实用途、允许提前显示的通用参考。未知或混合材料请勿选择")
    init.add_argument("--pilot-team", help="允许已关联 Studio 的指定开发团队查看片段、问题和核查依据，提交共享纪要")
    init.add_argument("--base-wiki", type=Path, help="只读复制明确选定的已有知识库，在本轮内续写")
    init.add_argument("--wiki-ref", action="append", default=[], metavar="ID",
                      help="允许逐块学习 --base-wiki 中选定的页面，只用作参考。可重复")
    init.add_argument("--folder", type=Path, help="递归登记同一项目的历史输入、历史交付和可选通用参考目录")
    init.add_argument("--elements", action="append", type=Path, default=[], help="请 Agent 核实要素范围，可单独提供或与 --materials 合用")
    for role in ("input", "history", "reference"):
        init.add_argument(
            "--" + role,
            action="append",
            type=Path,
            help="指定文件或按用途分开的目录，可重复",
            default=[],
        )
    init.add_argument("--ontology", type=Path, help="引用一份共用本体 JSON，只在显式配对学习中可用")
    init.add_argument("--hold", action="append", default=[], help="隔离原件位置及所含图像，如 out1@1/slide:2")
    init.add_argument("--criteria", default="")
    init.add_argument("--format", action="append", choices=briefing.FORMATS, default=[])
    share = sub.add_parser("share", help="从学成的候选提取共用本体，或核对换用一份共用本体的影响")
    share.add_argument("--object", action="append", default=[], metavar="ID", help="只取这些对象，可重复，默认全部")
    target = share.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="另存共用本体 JSON，不覆盖现有文件")
    target.add_argument("--against", type=Path, help="只读比较，列出变化和需要重新核对的判断")
    learn = sub.add_parser(
        "learn", help="根据所选资料归纳候选，有待访谈项时暂停"
    )
    host.options(learn)
    learn.add_argument("--allow-images", action="store_true",
                       help="首次学习时，另行授权所选宿主按需读取获准资料中的图片和局部放大图")
    learn.add_argument("--once", action="store_true")
    learn.add_argument("--elements", type=Path, action="append", default=[],
                       help="为已完成知识整理的批次补接要素清单，复用通读和读图结果")
    status = sub.add_parser("status")
    ontology = sub.add_parser("ontology", help="查看当前或指定版本的要素、判断依据与缺口")
    ontology.add_argument("--at", help="学习检查点，如 CP-0001")
    ontology.add_argument("--element", help="要素名、要素 ID 或判断 ID")
    ontology.add_argument("--start", type=int, default=0)
    ontology.add_argument("--graph", action="store_true", help="包含本体草稿全图")
    impact = sub.add_parser("impact", help="按原件或 Wiki 页反查直接引用、下游判断和版本差异")
    impact.add_argument("--wiki", type=Path, help="可选，和另一份授权的 Wiki 快照只读对比")
    notes = sub.add_parser("notes", help="查看指定资料在汇总前的分块笔记和原始位置")
    notes.add_argument("--ref", required=True)
    notes.add_argument("--start", type=int, default=0)
    pages = sub.add_parser("pages", help="列出已完成的单份知识页，整批通读期间也可查")
    pages.add_argument("--query", default="", help="在单份知识页中查找文字")
    pages.add_argument("--start", type=int, default=0)
    checkpoint_query.commands(sub)
    inbox = sub.add_parser("inbox", help="查看阶段问题。界面收到后可凭编号确认送达")
    inbox.add_argument("--ack", metavar="QUESTION")
    inbox.add_argument("--by")
    respond = sub.add_parser("reply", help="学习中也可从标准输入提交答复，先保留供复核，不自动用于学习")
    respond.add_argument("--question", required=True)
    respond.add_argument("--request", required=True, help="本次提交的独立编号，重试时复用")
    respond.add_argument("--by", required=True)
    respond.add_argument("--unknown", action="store_true", help="这次未能确定，保留补答入口")
    respond.add_argument("--share", action="store_true", help="允许在项目内共享本次纪要")
    respond.add_argument("--simulated", action="store_true")
    reply = sub.add_parser("answer", help="逐项记录专家原话，模拟访谈须显式标记")
    reply.add_argument("--decision", required=True)
    reply.add_argument("--field", choices=[interview.NOTE, *interview.DIMENSIONS], default=interview.NOTE)
    reply.add_argument("--by", required=True)
    reply.add_argument("--simulated", action="store_true")
    reply.add_argument("--from-reply", help="复核适用性后把一条共享的阶段访谈答复确认为本轮纪要")
    reply.add_argument("--plan", help="正式访谈版本，见 status 中的 inbox.plan")
    reply.add_argument("--confirm-use", action="store_true", help="确认该纪要适用，允许在后续获准的学习中送模")
    reply.add_argument("--trial-only", action="store_true", help="真人答复只适用于本次试验，不能据此发布")
    for command in (init, learn, status, reply):
        command.add_argument("--summary", action="store_true", help="只返回登记数量、通读及读图统计、阶段和待访谈问题")
    export = sub.add_parser("export", help="只可导出试做候选，无发布权限")
    export.add_argument("--id", required=True)
    export.add_argument("--name", required=True)
    export.add_argument("--version", default="1.0.0")
    target = export.add_mutually_exclusive_group(required=True)
    target.add_argument("--out", type=Path, help="单独保存试做定义 JSON")
    target.add_argument("--out-dir", type=Path, help="另存完整试做目录，包括定义、作业说明、运行时和清单")
    delivery = export.add_mutually_exclusive_group()
    delivery.add_argument("--bind-rows", action="store_true", help="将本版已复算推导绑定到逐行 XLSX 试做，保留待核限制")
    delivery.add_argument("--binding", type=Path, help="审核过的结果来源和交付视图 JSON，不能含程序")
    export.add_argument("--preview", action="store_true", help="允许试评已对照、尚未完成访谈的草稿")
    inspect = sub.add_parser("check-records", help="离线核对一次成品与学习快照的一致性，不写入候选")
    inspect.add_argument("--version", choices=("contrasted", "revised"), required=True)
    inspect.add_argument("--pin", help="不带文件运行时返回的学习快照摘要")
    inspect.add_argument("--source", type=Path, help="获准核对的输入 CSV")
    inspect.add_argument("--delivery", type=Path, help="实际成品 JSON")
    inspect.add_argument("--mapping", type=Path, help="复算名到成品列名的 JSON 对象")
    consider = sub.add_parser("consider", help="按授权只读本目录的 packet.json，提出私有建议或核查一个问题")
    consider.add_argument("--pin", required=True, help="宿主独立保存的请求摘要")
    channel = consider.add_mutually_exclusive_group(required=True)
    channel.add_argument("--host", action="store_true", help="由当前会话作答")
    channel.add_argument("--stdio", action="store_true", help="由当前宿主通过 JSONL 作答")
    a = parser.parse_args()
    if a.action == "consider":
        import json

        from . import progressive
        from .option_study import _unique

        path = a.dir / "packet.json"
        require(path.stat().st_size <= 1_000_000, "学习请求过大，请按完整片段分批")
        packet = json.loads(path.read_text("utf8"), object_pairs_hook=_unique)
        return {"done": True, "result": progressive.consider(
            packet, pin=a.pin, invoke=host.Host("host" if a.host else "stdio"))}
    if a.action == "init" and (a.materials or (a.elements and not (a.input or a.history or a.folder))):
        from . import collection

        require(not (a.input or a.history or a.folder or a.reference
                     or a.hold or a.criteria or a.format or a.ontology), "自动学习与已指定角色或隔离位置不能混用，请单独登记")
        collection.register(a.dir, a.materials, goal=a.goal, mode=a.mode or "auto",
                            base_wiki=a.base_wiki, wiki_refs=a.wiki_ref, agent_name=a.agent_name, elements=a.elements,
                            pilots=a.pilot, early_inputs=a.early_input, early_references=a.early_reference,
                            pilot_team=a.pilot_team)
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
            elements=group["elements"], agent_name=a.agent_name,
            pilots=a.pilot, early_inputs=a.early_input, early_references=a.early_reference, pilot_team=a.pilot_team,
            ontology=ontology_share.read(a.ontology) if a.ontology else None,
            contract={"deliver": a.goal, "criteria": a.criteria, "formats": a.format},
        )
        if not a.summary and a.agent_name is None:
            return {"status": "registered"}
    if a.action == "learn":
        invoke = host.select(a)
        session = Session(a.dir, invoke=invoke)
        if invoke:
            # One outstanding turn per conversation, including streaming intake and nested trials.
            with parallel.single_lane():
                return {"done": True, "result": learn_study(session, a)}
        return learn_study(session, a)
    session = Session(a.dir)
    batch = session if session.manifest.get("collection") else None
    if a.action == "ontology":
        from . import ontology_draft

        require(batch, "请在自动学习目录中查看要素本体")
        return report(batch, ontology_draft.query(batch, at=a.at, element=a.element,
                                                  start=a.start, full=a.graph), False)
    if a.action == "inbox":
        if a.ack:
            study_inbox.receive(session, a.ack, a.by)
        return study_inbox.snapshot(session, evidence=True)
    if a.action == "reply":
        return study_inbox.receive(session, a.question, a.by, reply=sys.stdin.read(4001), request=a.request,
                                   shared=a.share, unknown=a.unknown, simulated=a.simulated)
    if a.action == "checkpoint":
        return report(session, checkpoint_query.query(session, a), False)
    if a.action == "trial":
        return report(session, checkpoint_query.trial(session, a), False)
    if a.action in ("notes", "pages"):
        from . import pages as working

        if a.action == "pages":
            require(batch, "仅 --materials 学习目录支持单份知识页")
            return working.search(batch, a.query, a.start)
        return working.findings(session, a.ref, a.start)
    if batch:
        from . import collection

        if a.action == "impact":
            return collection.impact(batch, a.wiki)
        if a.action in ("init", "status"):
            return report(batch, collection.describe(batch), a.summary)
        session = collection.ability(batch)
    require(a.action != "impact", "仅 --materials 学习目录支持反查知识引用")
    if a.action == "check-records":
        from . import record_check
        files = (a.source, a.delivery, a.mapping)
        if not any(files) and not a.pin:
            return record_check.spec(session, a.version)
        require(all(files) and a.pin, "请同时提供 --source、--delivery、--mapping 和 --pin")
        require(all(p.stat().st_size <= record_check.LIMIT for p in files), "单份材料不能超过 2 MB")
        return record_check.compare(session, a.version, pin=a.pin, source=a.source.read_text(encoding="utf-8-sig"),
                                    delivery=a.delivery.read_text(encoding="utf-8-sig"),
                                    mapping=a.mapping.read_text(encoding="utf-8-sig"))
    if a.action == "share":
        progress = session.get("progress")["done"]
        state = pipeline.describe(session, progress)
        require(not state["next"], "请先完成访谈和学习，再提取或换用共用本体")
        items = cards.from_project(pipeline.projection(session, state["version"]))
        if a.against:
            return ontology_share.preview(items, ontology_share.registered(session.manifest), ontology_share.read(a.against),
                                          sources=state.get("decisionSources"))
        data = ontology_share.extract(items, a.object or None)
        write_once(a.out, definition.encode(data))
        return {"digest": ontology_share.digest(data), "objects": len(data["objects"]), "relations": len(data["relations"])}
    if a.action == "export":
        binding = None
        if a.binding:
            from .session import load

            require(a.binding.is_file() and a.binding.stat().st_size <= 256_000, "交付定义不存在或过大")
            binding = load(a.binding)
            require(type(binding) is dict, "请使用 JSON 对象定义交付视图")
        result = candidate(session, name=a.name, agent_id=a.id, version=a.version, preview=a.preview,
                           bind_rows=a.bind_rows, binding=binding)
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
        from contextlib import nullcontext
        from . import checkpoint_store

        answer = None if a.from_reply else sys.stdin.read(4001)
        owner = batch or session
        lock = checkpoint_store.writer(owner) if pilots.active(owner, "questions") else nullcontext()
        with lock:
            require((session.path / "turns/interview.json").is_file()
                    and not (session.path / "revised.json").exists(), "当前没有可答复的访谈")
            if a.from_reply:
                require(a.confirm_use and a.plan and a.field == interview.NOTE and not a.simulated,
                        "请核对本轮计划和送模授权，演练标记从原记录继承")
                study_inbox.confirm(owner, session, a.decision, a.from_reply, a.plan, a.by,
                                    trial_only=a.trial_only)
            else:
                require(not (a.plan or a.confirm_use), "引用阶段纪要须指定 --from-reply")
                interview.record(session, a.decision, a.field, answer, simulated=a.simulated, by=a.by,
                                 trial_only=a.trial_only)
    if batch:
        return report(batch, collection.describe(batch), a.summary)
    from . import checkpoint_store

    if (session.path / "progress.json").is_file():
        result = pipeline.describe(session, session.get("progress")["done"])
    elif (session.path / "reading-progress.json").is_file():
        result = {"status": "incomplete", "activity": session.get("reading-progress")}
    else:
        result = {"status": "registered"}
    if snapshot := checkpoint_store.latest(session):
        result["checkpoint"] = snapshot
    return report(session, result, a.summary)


if __name__ == "__main__":
    os.umask(0o077)
    try:
        result = main()
        host.emit(result)
        if isinstance(result, dict) and result.get("format") == "trial-check/1" and result.get("consistent") is False:
            sys.exit(2)
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
