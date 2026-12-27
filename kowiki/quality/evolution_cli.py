"""Offline review of learning proposals. Trials and evidence stay separate, the original study stays intact."""

from __future__ import annotations

from datetime import datetime, timezone

from ..agent import definition, projection
from ..agent.authoring import cards, checkpoint_store, collection, evolution, pipeline, review
from ..agent.authoring.candidate import candidate
from ..agent.authoring.evolution import learning
from ..agent.authoring.session import Session, load, save
from ..ontology import require, text
from ..registry import write_once
from ..sources import fingerprint
from . import ontology_replay


def arguments(modes, path):
    sub = modes.add_parser("evolution", help="独立查看、提议、复验并确认学习本体的新版本")
    sub.add_argument("step", choices=("list", "propose", "replay", "cases", "approve", "reject", "export"))
    sub.add_argument("--dir", type=path, required=True, help="原学习目录，包括自动配对的能力学习目录")
    sub.add_argument("--reviewed", action="store_true", help="使用复盘补访后的候选，单独记录本分支的复核结论")
    sub.add_argument("--proposal", help="学习产生的本体提案摘要")
    sub.add_argument("--replay", help="查看案例或确认时须指定回放摘要")
    sub.add_argument("--run", type=int, help="查看 runs 中第几组案例，从 1 开始")
    sub.add_argument("--allow-dsh", action="store_true", help="授权 dsh 复查学习材料或对照历史输入")
    sub.add_argument("--confirmed", action="store_true", help="已核对本次全部操作、依赖迁移和回放范围")
    sub.add_argument("--by", help="复核人")
    sub.add_argument("--reason", help="确认或拒绝的依据")
    sub.add_argument("--out", type=path, help="仅导出已确认的试做定义，禁止覆盖现有文件")


def _compile(project, initial, items, number):
    version = f"1.0.{number}"
    p = cards.materialize(project, items, version)
    return definition.seal(agent_id=initial["id"], edition=version, name=initial["name"], goal=initial["goal"],
                           graph=projection.portable_graph(p), ontology=p["modules"], guards=initial["guards"],
                           delivery=initial["delivery"])


def _paths(root):
    state = root / "head.json"
    require(not root.is_symlink() and not state.is_symlink(), "演进目录不能是链接")
    if state.is_file():
        pin = load(state)["pin"]
        return pin, checkpoint_store._read(root, "revisions", pin)
    return "", {}


def _open(parent, root, *, reviewed=False):
    session = collection.ability(parent) if parent.manifest.get("collection") else parent
    progress = session.get("progress")["done"]
    require(progress and "interview" in progress, "请先完成初次本体归纳与访谈计划")
    status = pipeline.describe(session, progress)
    if reviewed:
        extra = review.completed(session)
        status["version"] = "reviewed"
        status["answers"] = status.get("answers", []) + extra["answers"]
        status["evolution"] = status.get("evolution", []) + extra["evolution"]
    project = pipeline.projection(session, status["version"])
    items = cards.from_project(project)
    scope = fingerprint([parent.manifest, session.manifest, progress, items, status.get("answers", []),
                         status.get("decisionSources", {}), status.get("evolution", [])])
    prior, state = _paths(root)
    if not state:
        state = {"scope": scope, "items": items, "sources": status.get("decisionSources", {}), "origins": {},
                 "number": 0, "history": [], "proposals": {p["id"]: p for p in status.get("evolution", [])},
                 "replays": {}}
    require(state["scope"] == scope, "学习版本或原件已变化，请核对原学习目录")
    return session, status, project, prior, state


def _save(root, prior, state):
    state["previous"] = prior
    pin = checkpoint_store._store(root, "revisions", state)
    save(root / "head.json", {"pin": pin})
    return pin


def _list(root, state, key):
    proposals = []
    current = fingerprint(state["items"])
    resolved = {r["proposal"]: r["step"] for r in state["history"]}
    for ident, p in state["proposals"].items():
        if key and ident != key:
            continue
        status = resolved.get(ident, "pending" if p["base"] == current else "stale")
        entry = {"proposal": p, "status": status}
        if ident not in resolved:
            entry["preview"] = evolution.preview(state["items"], p, sources=state["sources"], origins=state["origins"])
        if pin := state["replays"].get(ident):
            entry["replay"] = checkpoint_store._read(root, "replays", pin)["summary"]
        proposals.append(entry)
    require(not key or proposals, "本次学习没有该提案")
    counts = {status: evolution.counts(row["proposal"] for row in proposals if row["status"] == status)
              for status in ("pending", "approve")}
    return {"version": state["number"], "proposals": proposals, "history": state["history"], "counts": counts,
            "origins": state["origins"], "lastScan": state.get("scan")}


def execute(args):
    parent = Session(args.dir)
    root = parent.path / ("evolution-reviewed" if args.reviewed else "evolution")
    if args.step in ("list", "cases"):
        _, status, _, _, state = _open(parent, root, reviewed=args.reviewed)
        if args.step == "cases":
            pin = state["replays"].get(args.proposal)
            require(pin and args.replay, "须提供已回放的提案和回放摘要")
            return ontology_replay.inspect_run(checkpoint_store._read(root, "replays", pin), args.replay, args.run)
        return {"ready": not status["next"], "base": status["version"], **_list(root, state, args.proposal)}
    with checkpoint_store.writer(parent):
        session, status, project, prior, state = _open(parent, root, reviewed=args.reviewed)
        require(not status["next"], "请先完成访谈和学习，再复查或确认本体")
        if args.step in ("propose", "replay"):
            require(args.allow_dsh is True, "请明确授权本次 dsh 复查或回放")
        items = state["items"]
        if args.step == "propose":
            scan = learning.scan(session, root / "study", items, learning.evidence(session, status.get("answers", [])),
                                 previous=state.get("scan"))
            reviewed = {r["proposal"] for r in state["history"]}
            packets = [p for p in scan.pop("evolution") if p["id"] not in reviewed]
            state["proposals"].update((p["id"], p) for p in packets)
            state["scan"] = scan
            _save(root, prior, state)
            return {**scan, "proposals": [p["id"] for p in packets]}
        if args.step == "export":
            require(args.out and state.get("bundle"), "请先确认一个新版本，并提供 --out")
            bundle = state["bundle"]
            definition.verify(bundle, allow_trial=True)
            write_once(args.out, definition.encode(bundle))
            return {"status": "trial", "digest": bundle["digest"], "version": bundle["version"]}
        packet = state["proposals"].get(args.proposal)
        require(packet and not any(r["proposal"] == packet["id"] for r in state["history"]),
                "提案不存在或已有复核结论")
        if args.step in ("approve", "reject"):
            require(args.confirmed is True and text(args.reason) and text(args.by), "请核对并提供复核人、理由及明确确认")
            record = {"step": args.step, "by": args.by, "reason": args.reason, "proposal": packet["id"],
                      "time": datetime.now(timezone.utc).isoformat()}
            if args.step == "reject":
                state["history"].append(record)
                return {**record, "revision": _save(root, prior, state)}
        plan = evolution.plan(items, packet, sources=state["sources"], origins=state["origins"])
        identity = parent.manifest.get("agent") or {"name": "学习候选", "id": "study-agent"}
        initial = candidate(session, agent_id=identity["id"], name=identity["name"], version="1.0.0",
                            reviewed=args.reviewed)
        before = state.get("bundle", initial)
        after = _compile(project, initial, plan["items"], state["number"] + 1)
        if args.step == "replay":
            result = ontology_replay.run(before, after, plan, session, root / "runs" / plan["digest"])
            state["replays"][packet["id"]] = checkpoint_store._store(root, "replays", result)
            _save(root, prior, state)
            return result["summary"]
        require(args.step == "approve" and args.replay and packet["id"] in state["replays"], "须先回放并核对摘要")
        report = checkpoint_store._read(root, "replays", state["replays"][packet["id"]])
        ontology_replay.verify(report, before, after, plan, session, args.replay)
        record.update(replay=args.replay, before=before["digest"], digest=after["digest"], status="trial",
                      version=after["version"], changes=plan["changes"], migrations=plan["migrations"])
        state["history"].append(record)
        state.update(items=plan["items"], sources=plan["decisionSources"], origins=plan["origins"],
                     bundle=after, number=state["number"] + 1)
        if args.out:
            write_once(args.out, definition.encode(after))
        return {**record, "revision": _save(root, prior, state)}
