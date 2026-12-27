"""A reference-only tool sequence for a group of deliverables."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from . import bindings, choices, results
from .definition import encode

_READ = '先核对本轮原始资料。目录输入可用 explore 打开。取证示例 {"tool":"record","items":[{"id":"raw","label":"查原行","sql":"SELECT * FROM T1"}]}。可一次查询多张表，每项 id 不同。'
_SUBMIT = """
按下一步提示逐份回读文件，发 {"tool":"inspect","file":"文件格式","offset":0}，核对各项口径、对象、空值、承诺和差异。offset 为该文件尚未展示的首行序号，从零开始。
文件一致不保证业务正确。如需改动，从 compute 重做全套。不能逐件改值或改写标题和说明。
全部读完且无阻断才发 {"tool":"finish","summary":"bound"}。保留人工复核。无法完成可在出稿后用 {"tool":"finish","incomplete":true,"message":"缺口"}。不抄写结果。
""".strip()
GUIDE = "\n".join(["本版用同一份结构化结果生成全部交付件。job.producer 说明只读工具的输入和可选参数，job.outputs 是每份实物的内容。",
                   _READ, """
按本轮要求与适用的定义决定选择。发 {"tool":"compute","options":{}}，options 中每个参数填写一个枚举标识。工具从原表读取全部行，不接受手填项目数据。若无可选项传空对象。
核对结果，改变决定须重新 compute。确认后只发 {"tool":"draft","result":"本轮返回的 result 标识"}，系统引用所选版本并实际导出全部文件。
""".strip(), _SUBMIT])


def _decision_guide(action):
    return "\n".join(["本版用同一份结构化结果生成全部交付件。job.producer 为原表及业务问题，job.outputs 为交付件。",
                      _READ, action.strip(), """
decide 通过后核对返回的答案，再发送 {"tool":"compute","decision":"返回的 decision 标识"}。本轮只读工具按这些判断读取原表。核对结果后发 {"tool":"draft","result":"返回的 result 标识"}，系统实际出稿。
""".strip(), _SUBMIT.replace("从 compute", "从 decide")])


DECISION_GUIDE = _decision_guide("""
取证后先核对业务取舍。questions 是用来区分规则的假设情境，不能把情境当成本次事实。behaviors 每组列出能够执行的完整策略。请按本轮要求与适用定义，每组选择一项策略，把所选各组的 answers 合在一起，发送 {"tool":"decide","answers":{"问题标识":"答案原词"}}。不要跨策略拼接同组答案。不要输出推理或工具参数。
这些问题由你在本次委托内作出暂定判断，仍待业务复核。若资料与规则冲突且不能解决或确需确认，发送 {"tool":"defer","questions":["问题标识"]}，停止出稿。
""")
POLICY_GUIDE = _decision_guide("""
取证后核对 job.producer.applicable 中本范围已绑定的业务策略是否适用。questions 描述假设情境，不能当成本次事实。策略是试做依据，需核对本次要求和输入。
如 pending 非空，或策略不适用、与本次要求冲突，发送 {"tool":"defer","questions":["问题标识"]}，列全待核问题并停止出稿。
策略完整且适用时，发送 {"tool":"decide","use":"policy"} 引用整套策略。无需重填答案，不要提供工具参数。
""")

_ALLOWED = {
    "record": {"items"},
    "explore": {"action", "name", "offset", "ext", "state", "folder", "query", "ref", "refs", "start", "column"},
    "compute": {"options"},
    "decide": {"answers", "use"},
    "defer": {"questions"},
    "draft": {"result"},
    "inspect": {"file", "offset"},
    "finish": {"summary", "incomplete", "message"},
}


def change(msg, *, decisions=False):
    tool = msg.get("tool")
    if tool not in _ALLOWED or (not decisions and tool in ("decide", "defer")):
        return "invalid"
    keys = {"decision"} if decisions and tool == "compute" else _ALLOWED[tool]
    if not msg.keys() <= keys | {"tool", "focus"}:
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
    return tool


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
    text = (model["title"] + "。 " + model["statement"] + "  " + model["version"] + "。已回读 "
            + "、".join(f.upper() for f in plan["formats"]) + "，业务结论待复核。")
    if decision := snapshot.get("decision"):
        if decision["unbound"]:
            selected = choices.profiles(plan["binding"]["source"], decision["answers"])
            for profile in selected:
                answers = profile["answers"]
                if not answers.keys().isdisjoint(decision["unbound"]):
                    meaning = profile["meaning"] if len(answers) > 1 else next(iter(answers.values()))
                    text += f"暂定采用“{meaning}”，需复核。"
    return text


class Session:
    def __init__(self, binding, tools, scope, request):
        self.binding = binding
        self.source = binding["source"]
        self.fn = results.provider(self.source, tools)
        self.spec = choices.stated(self.source)
        self.policy = self.spec.get("policy") if self.spec else None
        self.identity = choices.context(scope, request)
        choices.check_context(self.source, self.identity)
        self.recorded = None
        self.selection = None
        self.snapshot = None
        self.read = None

    def invalidate(self, action):
        self.read = None
        if action not in ("draft", "compute"):
            self.selection = None
        if action in ("record", "explore"):
            self.recorded = None
        if action != "draft":
            self.snapshot = None

    def guide(self):
        producer = {"inputs": self.source["inputs"]}
        if self.spec:
            producer["questions"] = self.spec["questions"]
            if self.policy:
                producer["applicable"] = choices.profiles(self.source, self.policy["rules"])
                producer["pending"] = self.policy["pending"]
                return POLICY_GUIDE, producer
            return DECISION_GUIDE, {**producer, "behaviors": choices.behaviors(self.source)}
        return GUIDE, {**producer, "options": self.source.get("operation", {}).get("options", {})}

    def defer(self, msg):
        ids = msg.get("questions")
        require(type(ids) is list and ids and all(type(k) is str and k in self.spec["questions"] for k in ids)
                and len(ids) == len(set(ids)), "请明确待核的业务问题")
        require(set(self.spec.get("policy", {}).get("pending", ())) <= set(ids), "请列全未决问题")
        return {"kind": "clarification", "questions": ids, "incomplete": True,
                "message": "需确认后再计算。" + " ".join(self.spec["questions"][k]["prompt"] for k in ids)}

    def decide(self, ledger, msg):
        require(self.recorded, "先用 record 核对本轮原表，直接读取有值的原列或单元格")
        if "use" in msg:
            require(msg["use"] == "policy" and "answers" not in msg and self.policy
                    and not self.policy["pending"], "只能单独引用本范围已完整绑定的策略，有未决请 defer")
            answers = self.policy["rules"]
        else:
            answers = msg.get("answers")
        selected = results.decide(ledger, self.source, self.identity, answers,
                                  mode="policy" if "use" in msg else "answers", **self.recorded)
        self.selection = selected
        return {"decision": selected["digest"][:16], "digest": selected["digest"],
                "answers": deepcopy(selected["answers"]), "unbound": selected["unbound"]}

    def compute(self, ledger, msg):
        selected, self.selection = self.selection, None
        if self.spec:
            require(selected and msg.get("decision") == selected["digest"][:16],
                    "请先 decide，再引用刚返回的 decision 标识计算")
        options = selected["options"] if selected else msg.get("options")
        snapshot = results.compute(ledger, self.source, options, self.fn, decision=selected)
        model = bindings.project(self.binding, snapshot)
        data = snapshot["datasets"]
        self.snapshot = snapshot
        details = {"decision": selected["digest"], "answers": selected["answers"]} if selected else {"options": options}
        return {"result": snapshot["digest"][:16], "digest": snapshot["digest"], **details,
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
        if self.spec:
            # Keep the authoritative pin on the run. It is irrelevant to a business judgment.
            job = context["job"]
            context["job"] = {**job, "edition": {k: v for k, v in job["edition"].items() if k != "digest"}}
        for key in ("draftContent", "recordGuide"):
            context.pop(key, None)
        context["records"] = {}
        info = context["deliveryProgress"] = {}
        if self.snapshot is None:
            if not self.spec:
                info["next"] = "核对原始记录，选择适用的 options 并 compute"
            elif self.selection:
                info["next"] = {"tool": "compute", "decision": self.selection["digest"][:16]}
            elif pending := self.spec.get("policy", {}).get("pending"):
                info["next"] = {"tool": "defer", "questions": pending}
            elif self.policy and self.recorded:
                info["next"] = {"tool": "decide", "use": "policy"}
            else:
                info["next"] = ("逐题选择业务答案并 decide" if self.recorded else "先 record 核对本次原表")
            return
        info["result"] = self.snapshot["digest"][:16]
        if self.spec:
            info["answers"] = self.snapshot["decision"]["answers"]
        else:
            info["options"] = self.snapshot["options"]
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
    if "decision" in plan["snapshot"]:
        choices.check_steps(run, plan)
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
        if step.get("invalidRequest") or name not in _ALLOWED or name in ("record", "compute", "decide", "defer") or (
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
