"""CLI for the same resumable learning and DORA checkpoints as the graphical host."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from ...ontology import require
from ...registry import write_once
from .. import briefing, definition, projection, separation
from . import interview, pipeline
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


def main():
    parser = argparse.ArgumentParser(
        prog="python -m kowiki.agent.authoring",
        description="独立学习历史项目，访谈、复核并导出试做定义",
    )
    parser.add_argument("--dir", type=Path, required=True)
    sub = parser.add_subparsers(dest="action", required=True)
    init = sub.add_parser("init", help="登记一组历史项目和可选通用资料")
    init.add_argument("--goal", required=True)
    init.add_argument("--elements", action="append", type=Path, default=[], help="专家要素表，仅用于引导学习范围")
    for role in ("input", "history", "reference"):
        init.add_argument(
            "--" + role,
            action="append",
            type=Path,
            required=role != "reference",
            default=[],
        )
    init.add_argument("--criteria", default="")
    init.add_argument("--format", action="append", choices=briefing.FORMATS, default=[])
    learn = sub.add_parser(
        "learn", help="让 dsh 根据所选资料归纳候选，有待访谈项时暂停"
    )
    learn.add_argument("--allow-dsh", action="store_true", required=True)
    learn.add_argument("--once", action="store_true")
    sub.add_parser("status")
    reply = sub.add_parser("answer", help="逐项记录专家原话，模拟访谈须显式标记")
    reply.add_argument("--decision", required=True)
    reply.add_argument("--field", choices=[interview.NOTE, *interview.DIMENSIONS], default=interview.NOTE)
    reply.add_argument("--by", required=True)
    reply.add_argument("--simulated", action="store_true")
    export = sub.add_parser("export", help="只可导出试做候选，无发布权限")
    export.add_argument("--id", required=True)
    export.add_argument("--name", required=True)
    export.add_argument("--version", default="1.0.0")
    export.add_argument("--out", type=Path, required=True)
    export.add_argument("--preview", action="store_true", help="允许试评已对照、尚未完成访谈的草稿")
    a = parser.parse_args()
    if a.action == "init":
        start(
            a.dir,
            a.goal,
            a.input,
            a.history,
            references=a.reference,
            elements=a.elements,
            contract={"deliver": a.goal, "criteria": a.criteria, "formats": a.format},
        )
        return {"status": "registered"}
    session = Session(a.dir)
    if a.action == "export":
        result = candidate(session, name=a.name, agent_id=a.id, version=a.version, preview=a.preview)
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
    if a.action == "learn":
        return pipeline.advance(session, once=a.once)
    if not (session.path / "progress.json").is_file():
        return {"status": "registered"}
    return pipeline.describe(session, session.get("progress")["done"])


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(definition.encode(main()))
    except (OSError, ValueError) as exc:
        sys.exit(str(exc))
