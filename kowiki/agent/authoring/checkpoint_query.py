"""Read one committed version or run its pinned trial without modifying the study."""
from __future__ import annotations

from pathlib import Path

from ...ontology import require
from .. import briefing
from . import checkpoint_store as store
from .session import load, save, staging


def commands(sub):
    query = sub.add_parser("checkpoint", help="查看学习检查点、可试做的 Agent 和可追溯的结论")
    query.add_argument("--at", help="固定版本，例如 CP-0001，默认最新已提交版本")
    mode = query.add_mutually_exclusive_group()
    mode.add_argument("--list", action="store_true", help="按顺序列出检查点")
    mode.add_argument("--query", default="", help="检索主题名称、当前结论、依据和引文")
    mode.add_argument("--topic", help="精确选择主题 ID")
    mode.add_argument("--case", help="查看指定试做候选的决策、依赖与原件依据")
    query.add_argument("--history", action="store_true", help="包含旧版结论及每次修订的证据")
    query.add_argument("--start", type=int, default=0)
    trial = sub.add_parser("trial", help="用新的项目输入试做一次，保留版本和作业轨迹")
    trial.add_argument("--at", help="默认本次请求开始时已提交的最新检查点")
    trial.add_argument("--case", help="有多个试做候选时选择其中一个")
    trial.add_argument("--allow-dsh", action="store_true", required=True)
    trial.add_argument("--input", type=Path, action="append", required=True, help="本次项目输入的文件或目录，可重复")
    trial.add_argument("--allow-images", action="store_true", help="授权按需读取本次输入图片")
    trial.add_argument("--scope", required=True)
    trial.add_argument("--request", default="")
    trial.add_argument("--format", choices=briefing.FORMATS, action="append", default=[])
    trial.add_argument("--out", type=Path, required=True, help="学习目录外的新目录")


def _rows(book, a):
    if a.list:
        yield from book.history
        return
    if a.case:
        draft = next((d for d in book.drafts if d["case"] == a.case), None)
        require(draft, "此版本没有对应的试做候选")
        store.agent(book.s, draft)
        yield from store._read(book.root, "decisions", draft["decisions"])
        return
    if a.history:
        candidates = ({**row, "version": entry["id"]} for entry in book.entries()
                      for part in entry["sections"] for row in part["updates"])
    else:
        candidates = book.current.values()
    term = a.query.casefold()
    for row in candidates:
        if a.topic and row["topic"] != a.topic:
            continue
        if term and not (any(term in row[k].casefold() for k in ("title", "claim", "reason", "topic"))
                         or any(term in point["quote"].casefold() for point in row["evidence"])):
            continue
        yield row


def query(s, a):
    require(a.start >= 0 and not ((a.list or a.case) and a.history), "请核对起始位置和检索方式")
    book = store.Archive(s, at=a.at)
    if not book.history:
        return {"status": "waiting", "checkpoint": None, "trials": [], "rows": [], "total": 0,
                "message": "首个检查点尚未提交。已读资料可用 notes 查看，自动学习也可用 pages。"}
    rows = list(_rows(book, a))
    end = a.start + (50 if a.list else 10)
    trials = [{**{k: d[k] for k in ("case", "digest", "goal", "version", "questions", "topics")},
               "materials": len(d["refs"]), "status": "trial"} for d in book.drafts]
    proposals = next((store._read(book.root, "evolution", d["evolution"])
                      for d in book.drafts if a.case == d["case"] and d.get("evolution")), None)
    return {"status": "available", "checkpoint": book.history[-1], "trials": trials,
            **({"evolution": proposals} if proposals else {}),
            "rows": rows[a.start:end], "total": len(rows), "next": end if end < len(rows) else None}


def trial(s, a):
    from .. import cli

    book = store.Archive(s, at=a.at)
    candidates = [d for d in book.drafts if a.case is None or d["case"] == a.case]
    require(candidates, "该检查点尚无对应的试做候选，请用 checkpoint 查看配对和待核情况")
    require(len(candidates) == 1, "有多个可试做候选，请用 --case 选择项目")
    draft, = candidates
    store.agent(s, draft)
    require(a.allow_dsh and not a.out.resolve().is_relative_to(s.path.resolve())
            and all(not p.resolve().is_relative_to(s.path.resolve())
                    and not s.path.resolve().is_relative_to(p.resolve())
                    and not a.out.resolve().is_relative_to(p.resolve()) for p in a.input),
            "试做须授权 dsh，请使用学习目录外的新输入和输出目录")
    with staging(a.out) as dest:
        params = ["run", "--agent", str(store._path(book.root, "agents", draft["object"])),
                  "--trial", "--pin", draft["digest"], "--allow-dsh", "--scope", a.scope,
                  "--request", a.request, "--out", str(dest)]
        if a.allow_images:
            params.append("--allow-images")
        for path in a.input:
            params.extend(["--input", str(path)])
        for fmt in a.format:
            params.extend(["--format", fmt])
        args = cli.parser().parse_args(params)
        result = cli.execute(args, blocked=[{"sha": f["sha256"]} for f in s.manifest["files"]])
        trace = {"status": "trial", "checkpoint": book.history[-1]["id"], "digest": book.pin,
                 "case": draft["case"], "agentVersion": draft["version"], "agentDigest": draft["digest"],
                 "run": load(dest / "run.json")["id"]}
        save(dest / "checkpoint.json", trace)
    return {**result, "out": str(a.out), **trace}
