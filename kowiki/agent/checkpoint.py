"""Optional host-owned continuation for ordinary creation. Never a delivery or an authorization.

Keep the last inspected scene and bytes immutable, independently of newer evidence. Readers
must use a trusted private directory. Checksums detect damage, not the identity of the writer.
"""

from __future__ import annotations

import json
import os
from contextlib import contextmanager
from pathlib import Path
from threading import Lock

from .. import _files
from ..ontology import require
from ..registry import digest
from ..source_catalog import check_link
from ..sources import fingerprint
from . import attributes, briefing, instances, recording, review
from .definition import encode

FORMAT = "ko-delivery-checkpoint/1"
_MAX_STATE = 256 * 1024**2


def _write(path, data, *, replace=False):
    with _files.writer(path, replace=replace) as out:
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    if os.name == "posix" and hasattr(os, "O_DIRECTORY"):
        directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)


def _read(path, limit):
    check_link(path)
    require(path.is_file() and path.stat().st_size <= limit, "出稿检查点缺失或过大")
    return _files.read_bytes(path)


def _key(run, owner):
    reader = run.explorer.reader
    return fingerprint({
        "owner": owner, "definition": run.bundle["digest"], "scope": run.scope,
        "project": run.base, "inputs": list(run.files.docs.values()), "preferences": run.preferences,
        "guards": run.files._guards, "renderCheck": run.render_check, "history": run.job.get("history", []),
        "images": ("host" if reader.callback else "dsh") if reader else None,
        "tools": {k: v[0] for k, v in run.ledger.capabilities.items()},
        # Preserve the original key of checkpoints made without a shared catalog.
        **({"catalog": run.catalog.lock} if run.catalog else {}),
    })


def _artifact(root, fmt, sha):
    require(fmt in briefing.FORMATS and isinstance(sha, str) and len(sha) == 64
            and all(c in "0123456789abcdef" for c in sha), "检查点的成品标识无效")
    return root / f"draft-{sha}.{fmt}"


def _save(run, root, key):
    for fmt, data in run.outputs.items():
        pin = digest(data)
        require(pin == run.checked["artifacts"][fmt]["sha256"], "已回读成品被修改")
        path = _artifact(root, fmt, pin)
        check_link(path)
        if path.exists():
            require(digest(_read(path, len(data))) == pin, "检查点内的成品被修改")
        else:
            _write(path, data)
    index = run.ledger.instances
    if index and not run.instance_receipt:
        run.instance_receipt = attributes.receipt(index)
    ticket = run.repair
    body = {
        "format": FORMAT, "key": key, "budget": run.max_turns, "steps": run.steps,
        "timings": run.timings, "interruptions": run.interruptions, "result": run.result,
        "memory": run.memory[-10:], "focus": run.focus, "remaining": run.remaining,
        "opened": run.ledger.inputs.opened, "selected": run.explorer.focus,
        "scanned": sorted(run.explorer.scanned), "unreadable": list(run.files.errors),
        "inventory": list(run.explorer.inventory),
        "visual": [[ref, loc, row] for (ref, loc), row in run.ledger.visual.items()],
        "images": run.explorer.reader.receipts if run.explorer.reader else {},
        "index": {"plan": index["plan"], "receipt": run.instance_receipt,
                  "inputs": run.instance_inputs} if index else None,
        "required": run.instance_required,
        "facts": run.ledger.facts, "project": run.project, "review": run.checked,
        **({"catalogGaps": list(run.catalog.gaps.values())} if run.catalog else {}),
        "repair": [ticket.items, ticket.turn, ticket.notice["issues"]] if ticket else None,
    }
    raw = encode({"id": digest(encode(body).encode()), "state": body}).encode()
    require(len(raw) <= _MAX_STATE, "出稿检查点过大，已保留上一次保存")
    # Publish the head last. Interrupted writes may leave unreferenced files, never a mixed head.
    _write(root / "state.json", raw, replace=True)


def _candidate(run, root, body):
    project, checked = body["project"], body["review"]
    if not project:
        require(checked is None, "检查点的回读记录缺少工作稿")
        return
    require(project["docs"] == run.files.docs and review.revision(project) == checked["basis"]
            and all(run.ledger.facts.get(k) == v for k, v in project["records"].items()),
            "检查点的工作稿、输入或核对依据不一致")
    plan = project["deliveryPlan"]
    require(plan.get("catalog") == (run.catalog.lock if run.catalog else None), "工作稿锁定的共享目录不一致")
    require(not plan.get("binding") and not plan.get("worksheet"), "不能恢复其他交付模式")
    if plan.get("instanceData"):
        require(run.ledger.instances and run.instance_receipt == plan["instanceData"]
                and run.ledger.instances["plan"] == plan["instancePlan"], "工作稿实例与本次索引不一致")
    files = {}
    for fmt in briefing.formats(plan["formats"]):
        meta = checked["artifacts"][fmt]
        path = _artifact(root, fmt, meta["sha256"])
        data = _read(path, meta["bytes"])
        require(digest(data) == meta["sha256"], "检查点成品摘要不符")
        files[fmt] = data
    # Never open stored bytes in Office, regenerate, or perform a business action.
    report, _, view = review.report(project, run.graph, exports=files, render_check=False)
    require(report["artifacts"] == checked["artifacts"], "成品与最后一次回读不符")
    run.project, run.view, run.checked, run.outputs = project, view, checked, files


def _restore(run, root, key, *, keep_budget):
    saved = json.loads(_read(root / "state.json", _MAX_STATE))
    body = saved["state"]
    require(saved["id"] == digest(encode(body).encode()) and body["format"] == FORMAT and body["key"] == key,
            "检查点已变化，或定义、输入顺序、授权宿主、范围、共享目录及交付要求不一致")
    steps = body["steps"]
    if keep_budget:
        run.max_turns = body["budget"]
    require(type(run.max_turns) is int and len(steps) <= run.max_turns <= 80 and
            len(steps) == len(body["timings"]) and all(step["step"] == i for i, step in enumerate(steps, 1)),
            "请核对原始记录和总轮次预算")
    result = body["result"]
    if not result:
        require(run.max_turns > len(steps), "已用尽回合；继续时用 --turns 明确增加总轮数，原轮次仍计入")
    elif result.get("stopReason") == "turn_limit" and run.max_turns > len(steps):
        result = None
    for item in run.files.items.values():
        item.verify()
    if state := body["index"]:
        for ref in state["inputs"]:
            run.ledger.inputs.open(ref)
        run._after_open()
        require(run.ledger.inputs.opened == state["inputs"], "建立索引时的原件顺序与上次不同")
        index = attributes.collect(run.ledger.inputs, run.input_graph, state["plan"], run.files.docs.values(),
                                   required=body["required"])
        require(attributes.receipt(index) == state["receipt"], "恢复后实例、属性或物理行与保存记录不符")
        run.instance_receipt, run.instance_inputs = state["receipt"], state["inputs"]
        run.ledger.instances = index
        run.job.pop("suggestedInstancePlan", None)
        run.job["population"] = instances.summary(index)
    for ref in body["opened"]:
        run.ledger.inputs.open(ref)
    require(run.ledger.inputs.opened == body["opened"], "输入打开顺序与上次不同")
    for ref in body["unreadable"]:
        run.files.get(ref, runtime=True)
    require(set(run.files.errors) == set(body["unreadable"]), "原件可读状态发生变化")
    for ref in body["inventory"]:
        run.explorer.execute({"action": "figures", "ref": ref})
    if run.explorer.reader:
        run.explorer.reader.receipts.update(body["images"])
        run.ledger.visual.update({(ref, loc): row for ref, loc, row in body["visual"]})
    run.explorer.focus, run.explorer.scanned = body["selected"], set(body["scanned"])
    run._refresh_inputs()
    run._after_open()
    require(run.instance_required == body["required"], "实例要求与中断前不一致")
    run.ledger.facts = body["facts"]
    if run.wiki:
        run.wiki.log = [step["wiki"] for step in steps if "wiki" in step]
        run.wiki.verify()
        if body["project"]:
            require(body["project"]["deliveryPlan"].get("wiki") == run.wiki.lock, "知识版本已变化")
    if run.catalog:
        run.catalog.verify_records(run.ledger)
        for gap in body["catalogGaps"]:
            run.catalog.gaps[gap["table"], gap["row"], gap["field"]] = gap
    else:
        require("catalogGaps" not in body and not any("catalog" in v for v in run.ledger.facts.values()),
                "检查点包含未授权的共享目录记录")
    _candidate(run, root, body)
    run.focus = body["focus"]
    run.job["definition"] = run.definitions.select(run.focus)
    run.repair = recording.Repair(*body["repair"]) if body["repair"] else None
    run.steps, run.timings, run.interruptions = steps, body["timings"], body["interruptions"]
    run.memory, run.remaining, run.result = body["memory"], body["remaining"], result
    for step in reversed(steps):
        if step["ok"]:
            break
        run.failures += 1


@contextmanager
def session(run, path, *, owner, resume=False, keep_budget=True):
    """The authorized host supplies a fresh Run and invokes drive(on_step=save) inside the lock."""
    require(not run.chat and not run.current and not run.bound and not run.tabular,
            "出稿检查点仅适用于普通新稿。对话、逐行核算和多件绑定请沿用相应入口")
    require(not run.steps and isinstance(owner, str) and owner.strip(), "请用新的运行实例并指定授权宿主")
    root = Path(path)
    check_link(root)
    if not resume:
        root.mkdir(mode=0o700, parents=True)
    require(root.is_dir(), "未找到出稿检查点目录")
    lock = root / ".writer"
    check_link(lock)
    with lock.open("a+b") as handle:
        try:
            _files.lock_handle(handle)
        except OSError as exc:
            raise FileExistsError("已有进程正在使用该出稿检查点") from exc
        key = _key(run, owner)
        if resume:
            _restore(run, root, key, keep_budget=keep_budget)
        else:
            _save(run, root, key)

        active = True
        guard = Lock()

        def save(step):
            with guard:
                require(active and run.steps and step == run.steps[-1], "保存会话已结束或当前回合已变化")
                _save(run, root, key)

        failures = len(run.interruptions)
        try:
            yield save
        finally:
            with guard:
                active = False
                if len(run.interruptions) != failures:
                    _save(run, root, key)
