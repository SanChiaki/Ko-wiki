"""Native CLI for isolated, multi-project learning. Network access is explicit."""

import os
import re
from pathlib import Path

from .. import learning, registry
from ..ontology import require
from ..sources import fingerprint
from .corpus import (
    build_plan,
    check_split,
    collect,
    combine,
    freeze,
    inventory,
    prepare,
    require_external,
    save,
)


def gateway(parser):
    parser.add_argument(
        "--origin",
        required=True,
        help="仅发送至与模型地址完全一致的批准来源，例如 https://ai.example.invalid",
    )
    parser.add_argument("--rounds", type=int, default=10)
    parser.add_argument("--timeout", type=int, default=180)
    parser.add_argument(
        "--max-bytes", type=int, default=180000, help="每次请求字节上限，依据企业模型容量设置"
    )


def configure(sub):
    cli = sub.add_parser(
        "batch",
        help="批量学习、训练与验收查重、跨项目归并",
        description="从空白项目批量学习。只有 learn 和 propose 会调用指定推理网关。",
    )
    subs = cli.add_subparsers(required=True, dest="cmd")
    p = subs.add_parser("new", help="建立单个没有预装定义的项目")
    p.add_argument("folder", type=Path)
    p.add_argument("--project", required=True)
    p.add_argument("--goal", required=True)
    p = subs.add_parser(
        "check-split", help="由评测管理员本地检查训练与验收的编号和整文件重复。只输出数量"
    )
    p.add_argument("--train", type=Path, required=True)
    p.add_argument("--holdout", type=Path, required=True)
    p = subs.add_parser("prepare", help="从明确的训练目录登记逐项目工作区")
    p.add_argument("--train", type=Path, required=True)
    p.add_argument("--goal", required=True)
    p.add_argument("--out", type=Path, required=True)
    for cmd, helptext in [
        ("learn", "按项目独立调用内网模型生成草稿"),
        ("freeze", "校验证据，按项目冻结候选，支持断点继续"),
        ("index", "输出跨项目问题索引和空归并计划"),
        ("propose", "调用内网模型建议跨项目分组"),
        ("combine", "从登记证据构造不可直接发布的汇总候选"),
    ]:
        p = subs.add_parser(cmd, help=helptext)
        p.add_argument("batch", type=Path)
        if cmd in ("learn", "freeze"):
            p.add_argument("--draft", default="agent.json")
        if cmd != "learn":
            p.add_argument("--tag", default="first")
        if cmd == "learn":
            p.add_argument("--only", action="append", help="只处理指定项目，允许重复参数")
        if cmd in ("learn", "propose"):
            gateway(p)
        if cmd in ("index", "propose", "combine"):
            p.add_argument("--out", type=Path, required=True)
        if cmd == "combine":
            p.add_argument("--plan", type=Path, required=True)
            p.add_argument("--name", default="joint-v1")
    cli.set_defaults(func=command)


def command(args):
    previous = os.umask(0o077)
    try:
        return run(args)
    finally:
        os.umask(previous)


def run(a):
    if a.cmd == "new":
        return learning.init(require_external(a.folder), registry.identifier(a.project), a.goal)
    if a.cmd == "check-split":
        return check_split(a.train, a.holdout)
    if a.cmd == "prepare":
        return prepare(a.train, a.out, a.goal)
    root = require_external(a.batch)
    if a.cmd in ("learn", "propose"):
        from .agent import learn_one, propose

        require(
            0 < a.timeout <= 1800 and 0 < a.rounds <= 100 and 3000 <= a.max_bytes <= 8000000,
            "请核对字节和超时参数",
        )
    if a.cmd == "learn":
        require(
            re.fullmatch(r"[a-z0-9][a-z0-9._-]*\.json", a.draft)
            and not a.draft.endswith(".receipt.json"),
            "模型草稿请选择项目内的 JSON 文件名",
        )
        info = inventory(root)
        requested = set(a.only or [])
        require(requested <= {c["id"] for c in info["cases"]}, "--only 包含未知项目")
        cases = []
        for item in info["cases"]:
            name = item["id"]
            if requested and name not in requested:
                continue
            try:
                outcome = learn_one(root / "studies" / name, a)
            except Exception as exc:
                outcome = {"failed": True, "error": str(exc)[:260]}
            cases.append({"case": name, **outcome})
        return {"ok": not any(c.get("failed") for c in cases), "cases": cases}
    if a.cmd == "freeze":
        return freeze(root, a.tag, a.draft)
    to = require_external(a.out)
    require(not to.exists() and not to.is_relative_to(root), "请在批次之外使用新路径保留历史")
    if a.cmd == "combine":
        return combine(root, a.tag, a.plan, to, candidate=a.name)
    idx = collect(root, a.tag)
    if a.cmd == "index":
        to.mkdir(parents=True)
        save(to / "index.json", idx)
        save(to / "plan.json", {"index_sha256": fingerprint(idx), "plan": build_plan(idx)})
        return {
            "projects": len(idx["cases"]),
            "questions": sum(len(x["issues"]) for x in idx["cases"]),
            "overlap": idx["shared_history_groups"],
        }
    draft = propose(idx, a)
    save(to, draft)
    return {"proposal": str(to), "groups": len(draft["plan"]["groups"]), "published": False}
