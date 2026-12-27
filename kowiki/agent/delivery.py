"""A reference-only tool sequence for a group of deliverables."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from . import bindings, results
from .definition import encode

GUIDE = """
本版用同一份结构化结果生成全部交付件。job.producer 说明只读工具的输入和可选参数，job.outputs 是每份实物的内容。
先核对本轮原始资料。目录输入可用 explore 打开。取证示例 {"tool":"record","items":[{"id":"raw","label":"查原行","sql":"SELECT * FROM T1"}]}。可一次查询多张表，每项 id 不同。
按本轮要求与适用的定义决定选择。发 {"tool":"compute","options":{}}，options 中每个参数填写一个枚举标识。工具从原表读取全部行，不接受手填项目数据。若无可选项传空对象。
核对结果，改变决定须重新 compute。确认后只发 {"tool":"draft","result":"本轮返回的 result 标识"}，系统引用所选版本并实际导出全部文件。
按下一步提示逐份回读文件，发 {"tool":"inspect","file":"文件格式","offset":0}，核对各项口径、对象、空值、承诺和差异。offset 为该文件尚未展示的首行序号，从零开始。
文件一致不保证业务正确。如需改动，从 compute 重做全套。不能逐件改值或改写标题和说明。
全部读完且无阻断才发 {"tool":"finish","summary":"bound"}。保留人工复核。无法完成可在出稿后用 {"tool":"finish","incomplete":true,"message":"缺口"}。不抄写结果。
""".strip()

_ALLOWED = {
    "record": {"items"},
    "explore": {"action", "name", "offset", "ext", "state", "folder", "query", "ref", "refs", "start", "column"},
    "compute": {"options"},
    "draft": {"result"},
    "inspect": {"file", "offset"},
    "finish": {"summary", "incomplete", "message"},
}


def change(msg):
    tool = msg.get("tool")
    if tool not in _ALLOWED or not msg.keys() <= _ALLOWED[tool] | {"tool", "focus"}:
        return "invalid"
    if tool == "explore":
        if msg.get("action", "list") not in ("list", "folders", "find", "open"):
            return "invalid"
        if msg.get("action") != "open":
            return None
    if tool == "draft":
        return "draft"
    if tool in ("inspect", "finish"):
        return None
    return "compute"


def _total(file):
    return sum(len(t["rows"]) for t in file["readback"])


def read_page(fmt, file, offset):
    require(type(offset) is int and 0 <= offset < _total(file), "请按未读起点核对文件")
    start, end, space, chunks = 0, offset, 32000, []
    for table in file["readback"]:
        part = max(0, offset - start)
        start += len(table["rows"])
        if part >= len(table["rows"]):
            continue
        block = {**table, "start": table["start"] + part, "rows": []}
        if "spans" in block:
            block["spans"] = []
        space -= len(encode(block).encode())
        for i, row in enumerate(table["rows"][part:], part):
            space -= len(encode(row).encode())
            if "spans" in block:
                space -= len(encode(table["spans"][i]).encode())
            if (space < 0 and end > offset) or end >= offset + 50:
                break
            block["rows"].append(row)
            if "spans" in block:
                block["spans"].append(table["spans"][i])
            end += 1
        if block["rows"]:
            chunks.append(block)
        if end < start or space <= 0 or end >= offset + 50:
            break
    return {"file": fmt, "fileDigest": file["sha256"], "offset": offset, "end": end,
            "total": _total(file), "tables": chunks}


def message(plan):
    snapshot = plan["snapshot"]
    model = bindings.project(plan["binding"], snapshot)
    return (model["title"] + "。 " + model["statement"] + "  " + model["version"] + "。已回读 "
            + "、".join(f.upper() for f in plan["formats"]) + "，业务结论待复核。")


class Session:
    def __init__(self, binding, tools):
        self.binding = binding
        self.source = binding["source"]
        self.fn = results.provider(self.source, tools)
        self.snapshot = None
        self.read = None

    def invalidate(self, action):
        self.read = None
        if action != "draft":
            self.snapshot = None

    def compute(self, ledger, options):
        snapshot = results.compute(ledger, self.source, options, self.fn)
        model = bindings.project(self.binding, snapshot)
        data = snapshot["datasets"]
        self.snapshot = snapshot
        return {"result": snapshot["digest"][:16], "digest": snapshot["digest"], "options": options,
                "statement": model["statement"], "rows": {k: len(v) for k, v in data.items()},
                "sample": {k: v[:12] for k, v in data.items()} if len(encode(data).encode()) <= 64000 else {}}

    def build(self, msg, docs):
        require(self.snapshot and msg.get("result") == self.snapshot["digest"][:16],
                "请先 compute 再用当前结果标识 draft，不能传其他值")
        return bindings.materialize(self.binding, self.snapshot, docs)

    def previewed(self, checked):
        self.read = {fmt: 0 for fmt in self.binding["outputs"]} if checked["status"] != "blocked" else None

    def pending(self, checked):
        if self.read is None:
            return None
        files = checked["fileCheck"]["files"]
        return {k: v for k, v in self.read.items() if v != _total(files[k])}

    def inspect(self, msg, checked, outputs):
        fmt = msg.get("file")
        require(self.read is not None and fmt in self.read, "请先完成出稿，再按选定的文件格式核对")
        file = checked["fileCheck"]["files"][fmt]
        require(digest(outputs[fmt]) == file["sha256"], "回读后文件已被更改")
        offset = msg.get("offset", self.read[fmt])
        require(offset == self.read[fmt], "请从本文件尚未展示的起点继续")
        page = read_page(fmt, file, offset)
        self.read[fmt] = page["end"]
        return page

    def finish(self, msg, checked, project):
        require(msg.get("summary") == "bound" and not {"message", "incomplete"} & msg.keys()
                and self.pending(checked) == {} and checked["status"] != "blocked",
                "请先逐份读完成品并排除阻断，再用 finish 的 summary:bound 完稿，不能另写说明")
        return message(project["deliveryPlan"])

    def focus(self, context, checked):
        for key in ("draftContent", "recordGuide"):
            context.pop(key, None)
        context["records"] = {}
        info = context["deliveryProgress"] = {}
        if self.snapshot is None:
            info["next"] = "核对原始记录，选择适用的 options 并 compute"
            return
        info.update(result=self.snapshot["digest"][:16], options=self.snapshot["options"])
        pending = self.pending(checked)
        if pending is None:
            info["next"] = {"tool": "draft", "result": info["result"]}
        elif pending:
            info["unread"] = pending
            fmt = next(iter(pending))
            info["next"] = {"tool": "inspect", "file": fmt, "offset": pending[fmt]}
        else:
            info["next"] = {"tool": "finish", "summary": "bound"}


def current_inputs(run, state):
    """Compare the portable manifest, excluding workspace metadata and non-input uploads."""
    fields = ("name", "ref", "role", "sha", "ext")
    manifest = {ref: {k: doc.get(k) for k in fields}
                for ref, doc in state["docs"].items() if doc.get("role") == "input"}
    return fingerprint(manifest) == run.get("inputDigest")


def check_handoff(run, state, checked, binding):
    """Reconstruct the last selection and every file read from the persisted tool receipts."""
    plan = state["deliveryPlan"]
    require(binding and "binding" in plan and "snapshot" in plan, "缺少对应版本的多件交付绑定")
    require(current_inputs(run, state), "输入清单已变化，请重新生成整组交付件")
    bindings.validate(state, binding)
    selected = plan["snapshot"]["digest"]
    require(run.get("resultDigest") == selected, "选择的结果版本不同")
    if run["incomplete"]:
        return
    audit = checked["fileCheck"]
    require(audit["alignment"]["definitionDigest"] == fingerprint(binding)
            and audit["alignment"]["resultDigest"] == selected and audit["alignment"]["matchesResult"]
            and checked["status"] != "blocked" and run["message"] == message(plan),
            "提交说明、回读或结果摘要不符")
    files = audit["files"]
    require(set(files) == set(checked["artifacts"]) == plan["binding"]["outputs"].keys()
            and all(checked["artifacts"][k]["sha256"] == v["sha256"] for k, v in files.items()),
            "回读文件与成品清单不符")
    current = progress = None
    for i, step in enumerate(run["steps"], 1):
        require(step["step"] == i, "交付回合顺序或范围不符")
        name = step["tool"]
        if step.get("invalidRequest") or name not in _ALLOWED or name in ("record", "compute") or (
            name == "explore" and step.get("action") == "open"
        ):
            current = progress = None
            if step["ok"] and name == "compute":
                current = step["resultDigest"]
                if current == selected:
                    snapshot = plan["snapshot"]
                    require(step["options"] == snapshot["options"]
                            and step["rows"] == {k: len(rows) for k, rows in snapshot["datasets"].items()},
                            "选定的工具参数或行数与计算回执不符")
        elif name == "draft":
            progress = ({k: 0 for k in files} if step["ok"] and current == selected
                        and step["preview"].get("alignment") == audit["alignment"] else None)
        elif name == "inspect" and step["ok"] and progress is not None:
            fmt = step["file"]
            page = read_page(fmt, files[fmt], progress[fmt])
            require(step["resultDigest"] == fingerprint(page) and step["fileDigest"] == page["fileDigest"]
                    and (step["offset"], step["end"]) == (page["offset"], page["end"]), "回读步骤不符")
            progress[fmt] = page["end"]
    require(progress == {k: _total(v) for k, v in files.items()}
            and run["steps"][-1]["tool"] == "finish" and run["steps"][-1]["ok"],
            "未在最近一次推导与出稿后读完全部实物")
