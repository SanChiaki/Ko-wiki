"""The core tools an embedded conversation may call. No transport, model or host code here.

A grant binds one person, one Agent and one subject. Every call checks the account
again and goes through the same service as the browser. Nothing here can merge a
change, record an expert's answer, publish a version or open held-out material.
"""

from __future__ import annotations

import threading
import time
from contextvars import copy_context

from ..agent.authoring import evolution, interview
from ..agent.authoring.evolution.operations import KINDS, OPS, TYPES
from ..agent.authoring.session import while_permitted
from ..ontology import require
from ..sources import fingerprint
from ..workspace.store import Conflict, Forbidden
from . import change_replay, citations, service

HOLD = 40  # A status call waits here, below the 60 s limit of the DSH tool client.
SECONDS = 8 * 60 * 60
PAGE = 16_000
EDITABLE = {"decision": "决策说明", "action": "动作", "function": "判断逻辑", "method": "判断逻辑"}
TEXT = {"type": "string"}
IDS = {"type": "array", "items": TEXT}


def _object(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


def _spec(description, properties=None, required=()):
    return {"description": description, "inputSchema": _object(properties or {}, required)}


def _basis(origins):
    names = {"source": "source 原文", "expert": "expert 专家在对话中的原话", "report": "report 评测里的原句"}
    return {"type": "array", "minItems": 1, "maxItems": citations.LIMIT, "description": "可以核对的依据", "items": _object({
        "from": {"type": "string", "enum": list(origins), "description": "，".join(names[k] for k in origins)},
        "quote": {**TEXT, "description": "逐字摘录"},
        "document": {**TEXT, "description": "from 为 source 时填写"},
        "location": {**TEXT, "description": "from 为 source 时填写"}}, ("from", "quote"))}


_TARGET = {"type": "object", "required": ["id"], "description": "只写要改的字段。新定义写 label 和 description",
           "additionalProperties": False, "properties": {
    "id": {**TEXT, "description": "原标识。新定义用 +1、+2 这样的临时编号，可以互相引用"},
    "label": TEXT, "description": TEXT, "identity": {**TEXT, "description": "对象：同一实例由什么标识"},
    "owner": {**TEXT, "description": "属性：所属对象或决策"}, "type": {"type": "string", "enum": list(TYPES)}, "unit": TEXT,
    "start": {**TEXT, "description": "关系起点"}, "target": {**TEXT, "description": "关系终点，或规则、动作所属的对象或决策"},
    "role": {"type": "string", "enum": ["relation", "input", "output"],
             "description": "对象之间为 relation，决策到输入或上游为 input，决策到输出对象为 output"},
    "functionKind": {"type": "string", "enum": ["logic", "check", "calculation"]},
    "reads": {**IDS, "description": "完整属性标识"}, "writes": IDS, "outputs": IDS,
    "bindings": {"type": "array", "description": "logic 逐句的读写", "items": _object({"reads": IDS, "writes": IDS}, ("reads", "writes"))}}}

TOOLS = {
    "read_definition": _spec("读取当前草稿里这项决策的说明、判断逻辑和动作，以及本次对话提出的修改。提修改前先读一次。"),
    "read_difference": _spec("读取这份决策评测的差异。逐个案例列出历史结果、试答、约束和待核项。"),
    "read_source": _spec(
        "查阅已授权学习的原文。先不填参数列出文档，再按文档和关键词查找，或按位置读取一处。",
        {"document": {**TEXT, "description": "文档编号"}, "query": {**TEXT, "description": "要查找的词"},
         "location": {**TEXT, "description": "查找结果里的 where"}}),
    "propose_change": _spec(
        "提出一条文字修改，等专家复核，不会生效。只改一处说明，不动字段和关联。再次提出会取代本次对话的上一版。",
        {"item": {**TEXT, "description": "read_definition 给出的 id"},
         "body": {**TEXT, "description": "修改后的完整说明，写成通用规则，不写本案例的数字和答案"},
         "why": {**TEXT, "description": "为什么要改"}, "basis": _basis(citations.FROM)},
        ("item", "body", "why", "basis")),
    "read_ontology": _spec(
        "读取本体。不填参数列出全部对象、关系和决策。填 id 查看一项的属性、关系和引用它的规则。改本体前先查看涉及的每一项。",
        {"id": {**TEXT, "description": "对象、属性、关系或决策的标识"}}),
    "propose_ontology": _spec(
        "提出一组对象、属性或关系的修改，等专家整组复核，不会生效。引用处要在同一组里改完，做不到时会退回并说明原因。"
        "没有依据不要提。再次提出会取代本次对话的上一版。",
        {"operations": {"type": "array", "minItems": 1, "maxItems": 64, "items": _object({
            "op": {"type": "string", "enum": list(OPS),
                   "description": "add 新增，modify 修改，delete 删除，merge 多个合成一个，split 一个拆成多个"},
            "kind": {"type": "string", "enum": list(KINDS)},
            "from": {**IDS, "description": "原标识，新增时为空数组"},
            "to": {"type": "array", "items": _TARGET, "description": "结果，删除时为空数组"},
            "why": {**TEXT, "description": "证据如何改变口径及其边界"},
            "test": {**TEXT, "description": "怎样复验，预期什么结果"},
            "evidence": {"type": "array", "items": {"type": "integer"}, "description": "用到 basis 的第几条，从 1 开始"},
            "routes": {"type": "object", "description": "仅拆分使用。原引用方标识到去向标识"},
        }, ("op", "kind", "from", "to", "why", "test", "evidence"))}, "basis": _basis(("source", "expert"))},
        ("operations", "basis")),
    "start_replay": _spec("按刚提出的修改重跑历史案例，草稿不变。立即返回，用 replay_status 查进度。"),
    "replay_status": _spec("查询重跑进度。运行中会等一会儿再返回。完成后给出前后对比和变差项。"),
    "learning_status": _spec("查看资料是否齐全、学到哪一步、正在进行的进度、还有哪些访谈要请教专家。运行中会等一会儿再返回。"),
    "continue_learning": _spec("继续学习，一直推进到需要专家答复或学完为止。立即返回，用 learning_status 查进度。"),
    "compare_case": _spec(
        "用现有定义对照一个学完之后追加的历史项目，定义不变。立即返回，用 learning_status 查进度和差异。",
        {"case": {**TEXT, "description": "learning_status 里 added 给出的 id"}}, ("case",)),
    "draft_answer": _spec(
        "把专家在对话里的答复整理成一项访谈的纪要，交给专家核对。专家确认之前不会记录。",
        {"decision": {**TEXT, "description": "learning_status 给出的访谈 id"},
         "answers": {"type": "array", "minItems": 1, "maxItems": 4, "items": _object(
             {"field": {**TEXT, "description": "这一问的编号"}, "text": {**TEXT, "description": "纪要，保留适用边界和不确定的地方"}},
             ("field", "text"))},
         "quotes": {**IDS, "minItems": 1, "description": "专家原话，逐字摘录"}},
        ("decision", "answers", "quotes")),
}
_ONTOLOGY = ("read_ontology", "read_source", "propose_ontology", "start_replay", "replay_status")
KINDS_OF_TALK = {
    "report": ("read_definition", "read_difference", "propose_change", *_ONTOLOGY),
    "ontology": _ONTOLOGY,
    "learning": ("learning_status", "continue_learning", "draft_answer", "compare_case", "read_source"),
}


def interviews(growth):
    """What still waits for the expert, with a mark of the learning run and the exact questions asked."""
    waiting = {k for k, _ in growth.get("waiting", [])}
    plan = growth.get("followUp") if growth.get("next") == "improve" else growth.get("interview")
    rows = {}
    for row in (plan or {}).get("sessions", []):
        if row["decision"] in waiting:
            focus = row.get("focus")
            asked = [{"field": k, "question": focus if focus else row["questions"][k]} for k in interview.fields(row)]
            rows[row["decision"]] = {"id": row["decision"], "case": row["case"], "impact": row["impact"], "questions": asked,
                                     "plan": fingerprint([growth.get("source"), growth["next"], row["case"], asked])}
    return rows


class Grant:
    """In-memory authority for one conversation. Revoking it also blocks work already in flight."""

    def __init__(self, store, actor, lab, agent, conversation, *, kind="report", report=None, standing, quotes,
                 seconds=SECONDS, note=None):
        self.store, self.actor, self.lab = store, actor, lab
        self.agent, self.kind, self.report, self.conversation = agent, kind, report, conversation
        self.names = KINDS_OF_TALK[kind]
        self.standing, self.quotes, self.note = standing, quotes, note or (lambda *a, **kw: None)
        self.expires = time.monotonic() + seconds
        self.revoked = threading.Event()
        self.lock = threading.RLock()
        self.rev = None
        self.asked = {}  # The interview questions this process has read.
        self.job = None
        # Tools run on the endpoint's threads. They must see the same installed extensions as the browser request.
        self.context = copy_context()

    def check(self):
        if self.revoked.is_set():
            raise Forbidden("对话已停止，不再执行新的操作")
        if time.monotonic() >= self.expires:
            raise Forbidden("本次授权已过期，请回到 Studio 重新发起")
        if self.standing() != self.actor:
            raise Forbidden("账号或团队授权已变化，请重新登录后发起")
        return self.actor

    def revoke(self):
        self.revoked.set()

    def tools(self):
        return {name: TOOLS[name] for name in self.names}

    def _get(self, op, **kw):
        return service.get(self.store, {"id": self.agent, "op": op, **kw}, self.check(), self.lab)

    def _write(self, op, rev, **kw):
        with while_permitted(self.check):
            return service.write(self.store, {"id": self.agent, "op": op, "rev": rev, **kw}, self.check(), self.lab,
                                 self.check)

    def call(self, name, args):
        self.check()
        require(name in self.names and isinstance(args, dict), "没有这个工具")
        fields = TOOLS[name]["inputSchema"]
        require(not args.keys() - fields["properties"].keys() and not set(fields["required"]) - args.keys(),
                "工具参数不符合说明")
        try:
            result = self.context.copy().run(getattr(self, "_" + name), **args)
        except Exception as exc:
            self.note("tool", name, ok=False)
            if isinstance(exc, change_replay.Expired):
                self.revoke()
                self.note("expired", str(exc))
            raise
        self.note("tool", name, ok=True)
        return result

    # Long work

    def busy(self):
        return bool(self.job and self.job["thread"].is_alive())

    def _launch(self, label, target, failure, work):
        """A tool call may last a minute. The work itself keeps this grant and reports through the status tool."""
        job = self.job = {"label": label, "target": target, "error": None, "seen": False}
        context = copy_context()

        def run():
            try:
                context.run(work)
            except ValueError as exc:
                job["error"] = str(exc)[:400] or failure
            except Exception:  # noqa: BLE001 - the model only needs to know that nothing was recorded
                job["error"] = failure
                raise
            finally:
                self.note("finished", target, ok=not job["error"], label=label, error=job["error"])

        job["thread"] = threading.Thread(target=run, name="ko-talk-" + label, daemon=True)
        self.note("started", target, label=label)
        job["thread"].start()

    def _wait(self):
        deadline = time.monotonic() + HOLD
        while self.busy() and time.monotonic() < deadline and not self.revoked.wait(0.1):
            pass
        if running := self.busy():
            return running
        if self.job:
            self.job["seen"] = True
        return False

    # Reads

    def _record(self, detail):
        record = change_replay.latest(detail.get("decisionReports", []), self.report)
        if not record or not record["current"]:
            raise change_replay.Expired(change_replay.EXPIRED)
        return record

    def _draft(self):
        """The draft a tool works from. A conversation about a report ends once that result is obsolete."""
        detail = self._get("detail")
        if self.kind == "report":
            self._record(detail)
        return detail

    def _cards(self, detail):
        key = self._record(detail)["decision"]
        return [v for v in detail["items"].values() if v["kind"] in EDITABLE
                and (v["key"] == key if v["kind"] == "decision" else v.get("target") == key)
                and (v["kind"] != "function" or v.get("functionKind") == "logic")]

    def _pending(self, detail):
        """At most one open proposal belongs to a conversation, whichever kind it is."""
        change = next((c for c in detail["changes"].values() if c["status"] == "pending"
                       and c.get("via", {}).get("conversation") == self.conversation), None)
        if change:
            return "change", change["id"]
        packet = next((p for p in detail.get("evolution", {}).get("proposals", []) if p["status"] == "pending"
                       and p.get("via", {}).get("conversation") == self.conversation), None)
        return ("ontology", packet["id"]) if packet else (None, None)

    def _read_definition(self):
        detail = self._draft()
        cards = self._cards(detail)
        self.rev = detail["rev"]
        kind, key = self._pending(detail)
        change = detail["changes"][key] if kind == "change" else None
        return {
            "cards": [{"id": v["id"], "kind": EDITABLE[v["kind"]], "title": v["title"], "body": v["body"]} for v in cards],
            "proposal": {"item": change["item"], "body": change["after"]["body"], "why": change["why"]} if change else None,
        }

    def _read_difference(self):
        record = self._record(self._get("detail"))
        report = self._get("decisionReport", key=record["id"])
        names = {k: v["label"] + (f"（{v['unit']}）" if v["unit"] else "") for k, v in report["outputs"].items()}
        cases = []
        for row in report["cases"]:
            cases.append({
                "title": row["title"], "source": row["source"], "original": row["block"],
                "results": [{"name": names[v["key"]], "history": v["value"], "quote": v["quote"],
                             "answer": v["actual"]["value"], "condition": v["actual"]["condition"], "check": v["status"]}
                            for v in row["expected"]],
                "limits": [{"names": [names[k] for k in v["terms"]], "kind": change_replay.LIMITS[v["op"]],
                            "value": v["value"], "quote": v["quote"], "check": v["status"]} for v in row["constraints"]],
                "reason": report["answers"].get(row["scope"], {}).get("reason", ""),
            })
        return {"decision": report["name"], "element": report["element"], "project": report["case"],
                "summary": report["summary"], "cases": cases, "gaps": report["gaps"],
                "review": [{k: f[k] for k in ("title", "why", "question")} for f in
                           record.get("reflection", {}).get("findings", [])]}

    def _read_source(self, document="", query="", location=""):
        # Sealed files are absent from this view, so a guessed id fails like any unknown one.
        detail = self._draft()
        documents = {k: d for k, d in detail["docs"].items() if k in detail["knowledgeSources"]}
        if not document:
            uses = service.docs.USES
            return {"documents": [{"id": k, "name": d["name"], "use": uses[d["use"]]} for k, d in documents.items()]}
        require(document in documents, "这份资料不在本次授权范围")
        found = self._get("source", key=document, query=query, **({"location": location} if location else {}))
        rows, size = [], 0
        for row in found["rows"]:
            size += len(str(row["value"]))
            if rows and size > PAGE:
                break
            rows.append(row)
        return {"name": documents[document]["name"], "rows": rows,
                "more": bool(found["more"] or found.get("textNext") or len(rows) < len(found["rows"]))}

    def _read_ontology(self, id=""):  # noqa: A002 - the argument name is part of the tool
        detail = self._draft()
        nodes = evolution.inventory(detail["items"])
        self.rev = detail["rev"]
        if not id:
            return {name: [{"id": k, "label": v["label"], **({"from": v["start"], "to": v["target"]} if kind == "relation" else {})}
                           for k, v in nodes.items() if v["kind"] == kind]
                    for name, kind in (("objects", "object"), ("relations", "relation"), ("decisions", "decision"))}
        require(id in nodes, "本体里没有这一项，请先列出全部")
        owned = {id, *(k for k, v in nodes.items() if v.get("owner") == id)}

        def touches(row):
            links = {row.get("owner"), row.get("start"), row.get("target"), *row.get("reads", []), *row.get("writes", [])}
            links.update(k for b in row.get("bindings", []) for side in b.values() for k in side)
            return links & owned

        return {"id": id, **nodes[id], "related": [{"id": k, **v} for k, v in nodes.items() if k != id and touches(v)]}

    # A proposal and its replay

    def _cited(self, basis):
        """Only this conversation knows what the expert said. Everything else is re-read by the draft service."""
        require(isinstance(basis, list), "请给出依据")
        rows = []
        for row in basis:
            require(isinstance(row, dict) and isinstance(row.get("quote"), str), "依据需要逐字摘录")
            if row.get("from") == "expert":
                citations.within(row["quote"], self.quotes())
            rows.append({**row, "report": self._record(self._get("detail"))["id"]} if row.get("from") == "report" else row)
        return {"host": "dsh", "conversation": self.conversation, **({"report": self.report} if self.report else {})}, rows

    def withdraw(self, why):
        """Take back this conversation's own open proposal. Other people's work is never a target."""
        detail = self._get("detail")
        kind, key = self._pending(detail)
        if kind == "change":
            return self._write("review", detail["rev"], key=key, outcome="cancel", why=why)["rev"]
        if kind:
            return self._write("reviewEvolution", detail["rev"], key=key, outcome="dismiss", confirmed=True, why=why)["rev"]
        return detail["rev"]

    def _submit(self, op, detail, kind, **kw):
        _, key = self._pending(detail)
        try:
            reply = self._write(op, self.rev, **kw, **({"replaces": key} if key else {}))
        except Conflict:
            raise Conflict("定义刚被改过，或已有别人提交的待复核修改。请重新读取后告诉专家") from None
        detail = self._get("detail")
        self.rev, self.job = detail["rev"], None
        self.note("proposal", self._pending(detail)[1], label=kind)
        return {"message": reply["message"], "state": "等专家复核，草稿未变"}

    def _propose_change(self, item, body, why, basis):
        with self.lock:
            require(self.rev, "请先读取当前定义")
            require(not self.busy(), "上一版还在重跑，请等它结束")
            detail = self._draft()
            card = next((v for v in self._cards(detail) if v["id"] == item), None)
            require(card, "只能修改这项决策的说明、判断逻辑或动作")
            via, rows = self._cited(basis)
            return self._submit("change", detail, "change", key=item, editAs="wording", title=card["title"], body=body,
                                why=why, via={**via, "basis": rows})

    def _propose_ontology(self, operations, basis):
        with self.lock:
            require(self.rev, "请先读取本体")
            require(not self.busy(), "上一版还在重跑，请等它结束")
            via, rows = self._cited(basis)
            reply = self._submit("draftEvolution", self._draft(), "ontology", operations=operations, basis=rows, via=via)
            if blocked := self._refused():
                return {**reply, "state": "涉及共用本体，不能在这个草稿里重跑或合入。请专家打开这条提案，提给维护人", "reason": blocked}
            return reply

    def _refused(self):
        """A shared definition belongs to its maintainer. Only the expert may pass the proposal on, from the page."""
        kind, key = self._pending(self._get("detail"))
        preview = self._get("evolution", key=key)["preview"] if kind == "ontology" else {}
        return preview["blocked"] if preview.get("shared") else None

    def _start_replay(self):
        with self.lock:
            require(not self.busy(), "正在重跑，请查询进度")
            detail = self._draft()
            kind, key = self._pending(detail)
            require(key, "请先提出一处修改")
            require(not self._refused(), "这组修改涉及共用本体，请专家在页面提给维护人")
            op = change_replay.ACTION if kind == "change" else "replayEvolution"
            self._launch("replay", key, "重跑中断，草稿未变，可以再试一次",
                         lambda: self._write(op, detail["rev"], key=key, authorized=True))
            self.job["kind"] = kind
        return {"state": "running"}

    def _replay_status(self):
        job = self.job
        require(job, "还没有开始重跑")
        if self._wait():
            return {"state": "running"}
        if job["error"]:
            return {"state": "failed", "error": job["error"]}
        end = "向专家解释变化和变差项。合入只能由专家在 Studio 里确认。"
        if job["kind"] == "ontology":
            view = self._get("evolution", key=job["target"])
            name = view["names"].get
            replay = view["replay"]
            return {"state": "done", "result": replay["status"], "current": view["replayCurrent"], "issues": replay["issues"],
                    "uncovered": [name(k, k) for k in replay["unsupported"]],
                    "rows": [{**{k: r[k] for k in ("case", "name", "element", "compared", "gaps")},
                              "changes": [{k: c[k] for k in ("case", "key", "before", "after", "old", "new")} for c in r["changes"]]}
                             for r in replay["runs"]], "next": end}
        view = self._get("changeReplay", key=job["target"])["replay"]
        if view["conditions"]:
            end = "有些结果只改了成立条件或待核原因，程序看不出意思是否相反。把前后两句原样念给专家比对。" + end
        return {"state": "done", **{k: view[k] for k in ("number", "changed", "conditions", "regressions", "uncovered", "current")},
                "rows": [{k: row[k] for k in ("name", "case", "changed", "regressions")} for row in view["rows"]], "next": end}

    # Learning

    def _learning_status(self):
        running = self._wait()
        detail = self._get("detail")
        growth = detail.get("growth") or {}
        projects, general = {}, []
        for doc in detail["docs"].values():
            if doc["use"] in ("pastIn", "pastOut"):
                row = projects.setdefault(doc["case"], {"name": doc["case"], "inputs": [], "deliveries": []})
                row["inputs" if doc["use"] == "pastIn" else "deliveries"].append(doc["name"])
            elif doc["use"] in service.docs.GENERAL:
                general.append(doc["name"])
        result = {
            "goal": (detail.get("contract") or {}).get("deliver", ""),
            "projects": [{**r, "complete": bool(r["inputs"] and r["deliveries"])} for r in projects.values()],
            "materials": general, "running": running,
            "done": [growth["steps"][k] for k in growth.get("done", [])], "next": growth.get("nextLabel") or "",
            "finished": bool(growth and not growth.get("next")),
        }
        self.asked = interviews(growth)
        result["interviews"] = [{k: v for k, v in row.items() if k != "plan"} for row in self.asked.values()]
        if added := detail.get("addedCases"):
            result["added"] = [self._added(c) for c in added]
        if self.job and self.job["error"]:
            result["error"] = self.job["error"]
        if running:
            activity = self._get("studyProgress")
            result["progress"] = {k: activity[k] for k in ("phase", "completed", "files") if k in activity}
        return result

    def _added(self, case):
        """What a later project shows. How each row is settled stays with the expert, on the page."""
        rows = [{"kind": {"difference": "结果不同", "unchecked": "没有对照", "uncovered": "定义没有提到"}[r["kind"]],
                 "title": r["title"], "settled": r["status"] != "open", "reason": r.get("reason", ""),
                 "results": [{k: d[k] for k in ("label", "unit", "condition", "expected", "actual", "given", "quote", "note") if k in d}
                             for d in r.get("differences", [])],
                 **({"quote": r["quote"]} if "quote" in r else {})} for r in case["rows"]]
        return {"id": case["id"], "case": case["case"], "compared": bool(case["compared"]), "stale": case["stale"],
                "done": case["done"], "total": case.get("total"), "same": case["same"], "failed": len(case["failed"]), "rows": rows[:PAGE // 400],
                "more": max(0, len(rows) - PAGE // 400)}

    def _compare_case(self, case):
        with self.lock:
            require(not self.busy(), "后台还有工作在进行，请查询进度")
            row = self._later(case)
            require(not row["compared"] or row["stale"] or row["failed"], "这个项目已经按当前定义对照完")
            self._launch("compare", case, "对照中断，已完成的判断保留，可以继续", lambda: self._compare(case))
        return {"state": "running"}

    def _later(self, case):
        row = next((c for c in self._get("detail").get("addedCases", []) if c["id"] == case), None)
        require(row, "没有这个追加的项目，请重新查看状态")
        return row

    def _compare(self, case):
        """One decision per step, so a stopped comparison keeps what it finished."""
        def step(**kw):
            self._write("compareCase", self._get("detail")["rev"], key=case, authorized=True, **kw)

        row = self._later(case)
        if row["stale"]:
            step(again=True)
        elif row["compared"]:
            for key in row["failed"]:
                step(retry=key)
        while not self._later(case)["compared"]:
            step()

    def _continue_learning(self):
        with self.lock:
            require(not self.busy(), "正在学习，请查询进度")
            growth = self._get("detail").get("growth") or {}
            require(not growth or growth.get("next"), "这一版已经学完")
            require(not growth.get("waiting"), "还有访谈等专家答复")
            self._launch("learning", self.agent, "学习中断，已完成的步骤保留，可以继续", self._learn)
        return {"state": "running"}

    def _learn(self):
        while True:
            detail = self._get("detail")
            growth = detail.get("growth") or {}
            if growth and (not growth.get("next") or growth.get("waiting")):
                return
            self._write("grow", detail["rev"], authorized=True)

    def _draft_answer(self, decision, answers, quotes):
        row = interviews(self._get("detail").get("growth") or {}).get(decision)
        require(row and row == self.asked.get(decision), "这项访谈已答复，或问题已更新，请重新查看状态")
        require(isinstance(quotes, list) and quotes and all(isinstance(q, str) and len(q.strip()) >= 2 for q in quotes),
                "请附上专家原话")
        for quote in quotes:
            citations.within(quote, self.quotes())
        fields = {a.get("field"): a.get("text") for a in answers if isinstance(a, dict)}
        wanted = [q["field"] for q in row["questions"]]
        require(list(fields) == wanted and all(isinstance(v, str) and 0 < len(v.strip()) <= 4000 for v in fields.values()),
                "请按顺序答完这项访谈的每一问：" + "、".join(wanted))
        self.note("answer", decision, fields=fields, quotes=quotes, plan=row["plan"],
                  questions={q["field"]: q["question"] for q in row["questions"]})
        return {"state": "等专家核对确认，尚未记录"}
