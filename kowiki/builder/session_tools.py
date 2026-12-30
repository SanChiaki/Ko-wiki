"""The six core tools an embedded conversation may call. No transport, model or host code here.

A grant binds one person, one Agent and one decision report. Every call checks the
account again and goes through the same service as the browser. Nothing here can
merge a change, publish a version or open held-out material.
"""

from __future__ import annotations

import re
import threading
import time

from ..ontology import require
from ..workspace.store import Conflict, Forbidden
from . import change_replay, service

HOLD = 40  # A status call waits here, below the 60 s limit of the DSH tool client.
SECONDS = 8 * 60 * 60
EDITABLE = ("decision", "action", "method", "function")
TEXT = {"type": "string"}


def _spec(description, properties=None, required=()):
    return {"description": description, "inputSchema": {
        "type": "object", "properties": properties or {}, "required": list(required), "additionalProperties": False}}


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
         "why": {**TEXT, "description": "为什么要改"},
         "basis": {"type": "array", "minItems": 1, "maxItems": 6, "description": "可以核对的依据", "items": {
             "type": "object", "required": ["from", "quote"], "additionalProperties": False, "properties": {
                 "from": {"type": "string", "enum": ["source", "expert", "report"],
                          "description": "source 原文，expert 专家在对话中的原话，report 评测里的原句"},
                 "quote": {**TEXT, "description": "逐字摘录"},
                 "document": {**TEXT, "description": "from 为 source 时填写"},
                 "location": {**TEXT, "description": "from 为 source 时填写"}}}}},
        ("item", "body", "why", "basis")),
    "start_replay": _spec("按刚提出的修改重跑历史案例，草稿不变。立即返回，用 replay_status 查进度。"),
    "replay_status": _spec("查询重跑进度。运行中会等一会儿再返回。完成后给出前后对比和变差项。"),
}


def _plain(text):
    return re.sub(r"\s+", "", text)


class Grant:
    """In-memory authority for one conversation. Revoking it also blocks work already in flight."""

    def __init__(self, store, actor, lab, agent, report, conversation, *, standing, quotes, seconds=SECONDS, note=None):
        self.store, self.actor, self.lab = store, actor, lab
        self.agent, self.report, self.conversation = agent, report, conversation
        self.standing, self.quotes, self.note = standing, quotes, note or (lambda *a, **kw: None)
        self.expires = time.monotonic() + seconds
        self.revoked = threading.Event()
        self.lock = threading.RLock()
        self.rev = None
        self.change = None
        self.job = None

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

    def _get(self, op, **kw):
        return service.get(self.store, {"id": self.agent, "op": op, **kw}, self.check(), self.lab)

    def _write(self, op, rev, **kw):
        return service.write(self.store, {"id": self.agent, "op": op, "rev": rev, **kw}, self.check(), self.lab, self.check)

    def call(self, name, args):
        self.check()
        spec = TOOLS.get(name)
        require(spec and isinstance(args, dict), "没有这个工具")
        fields = spec["inputSchema"]
        require(not args.keys() - fields["properties"].keys() and not set(fields["required"]) - args.keys(),
                "工具参数不符合说明")
        try:
            result = getattr(self, "_" + name)(**args)
        except Exception:
            self.note("tool", name, ok=False)
            raise
        self.note("tool", name, ok=True)
        return result

    # Reads

    def _record(self, detail):
        record = next((r for r in detail.get("decisionReports", []) if r["id"] == self.report), None)
        require(record, "找不到这次对话对应的评测")
        return record

    def _cards(self, detail):
        key = self._record(detail)["decision"]
        return [v for v in detail["items"].values() if v["kind"] in EDITABLE
                and (v["key"] == key if v["kind"] == "decision" else v.get("target") == key)
                and (v["kind"] != "function" or v.get("functionKind") == "logic")]

    def _pending(self, detail):
        return next((c for c in detail["changes"].values() if c["status"] == "pending"
                     and c.get("via", {}).get("conversation") == self.conversation), None)

    def _read_definition(self):
        detail = self._get("detail")
        cards = self._cards(detail)
        self.rev = detail["rev"]
        change = self._pending(detail)
        self.change = change and change["id"]
        kinds = {"decision": "决策说明", "action": "动作", "function": "判断逻辑", "method": "判断逻辑"}
        return {
            "cards": [{"id": v["id"], "kind": kinds[v["kind"]], "title": v["title"], "body": v["body"]} for v in cards],
            "proposal": {"item": change["item"], "body": change["after"]["body"], "why": change["why"]} if change else None,
        }

    def _read_difference(self):
        detail = self._get("detail")
        record = self._record(detail)
        # The report stays readable after the merge it led to, without reopening a stale benchmark elsewhere.
        report = self._get("decisionReport", key=self.report)
        names = {k: v["label"] + (f"（{v['unit']}）" if v["unit"] else "") for k, v in report["outputs"].items()}
        cases = []
        for row in report["cases"]:
            answer = report["answers"].get(row["scope"], {})
            cases.append({
                "title": row["title"], "source": row["source"], "original": row["block"],
                "results": [{"name": names[v["key"]], "history": v["value"], "quote": v["quote"],
                             "answer": v["actual"]["value"], "condition": v["actual"]["condition"], "check": v["status"]}
                            for v in row["expected"]],
                "limits": [{"names": [names[k] for k in v["terms"]], "kind": change_replay.LIMITS[v["op"]],
                            "value": v["value"], "quote": v["quote"], "check": v["status"]} for v in row["constraints"]],
                "reason": answer.get("reason", ""),
            })
        return {"decision": report["name"], "element": report["element"], "project": report["case"],
                "summary": report["summary"], "cases": cases, "gaps": report["gaps"],
                "review": [{k: f[k] for k in ("title", "why", "question")} for f in
                           record.get("reflection", {}).get("findings", [])]}

    def _documents(self, detail):
        # Sealed files are absent from this view, so a guessed id fails like any unknown one.
        return {k: d for k, d in detail["docs"].items() if k in detail["knowledgeSources"]}

    def _read_source(self, document="", query="", location=""):
        documents = self._documents(self._get("detail"))
        if not document:
            uses = service.docs.USES
            return {"documents": [{"id": k, "name": d["name"], "use": uses[d["use"]]} for k, d in documents.items()]}
        require(document in documents, "这份资料不在本次授权范围")
        found = self._get("source", key=document, query=query, **({"location": location} if location else {}))
        rows, size = [], 0
        for row in found["rows"]:
            size += len(str(row["value"]))
            if rows and size > 16_000:
                break
            rows.append(row)
        return {"name": documents[document]["name"], "rows": rows,
                "more": bool(found["more"] or found.get("textNext") or len(rows) < len(found["rows"]))}

    # A proposal and its replay

    def _verify(self, detail, basis):
        require(isinstance(basis, list) and 1 <= len(basis) <= 6, "请给出一至六条依据")
        verified = []
        for row in basis:
            require(isinstance(row, dict) and isinstance(row.get("quote"), str) and 2 <= len(row["quote"].strip()) <= 1200,
                    "依据需要逐字摘录")
            quote, origin = row["quote"].strip(), row.get("from")
            entry = {"from": origin, "quote": quote}
            if origin == "source":
                documents = self._documents(detail)
                require(row.get("document") in documents and isinstance(row.get("location"), str) and row["location"],
                        "引用原文时请注明文档和位置")
                text = "".join(str(v["value"]) for v in
                               self._get("source", key=row["document"], location=row["location"])["rows"])
                entry.update(document=row["document"], name=documents[row["document"]]["name"], location=row["location"])
            elif origin == "expert":
                text = "\n".join(self.quotes())
            else:
                require(origin == "report", "依据来源请选择原文、专家原话或评测")
                text = "\n".join(_texts(self._get("decisionReport", key=self.report)))
            require(_plain(quote) in _plain(text), "依据“" + quote[:40] + "”与来源不符，请逐字摘录后重提")
            verified.append(entry)
        return verified

    def _propose_change(self, item, body, why, basis):
        with self.lock:
            require(self.rev, "请先读取当前定义")
            require(not self._running(), "上一版还在重跑，请等它结束")
            detail = self._get("detail")
            card = next((v for v in self._cards(detail) if v["id"] == item), None)
            require(card, "只能修改这项决策的说明、判断逻辑或动作")
            via = {"host": "dsh", "conversation": self.conversation, "basis": self._verify(detail, basis)}
            prior = self._pending(detail)
            try:
                reply = self._write("change", self.rev, key=item, editAs="wording", title=card["title"], body=body,
                                    why=why, via=via, **({"replaces": prior["id"]} if prior else {}))
            except Conflict:
                raise Conflict("这项定义刚被改过，或已有别人提交的待复核修改。请重新读取定义后告诉专家") from None
            detail = self._get("detail")
            self.rev, self.change, self.job = detail["rev"], self._pending(detail)["id"], None
            self.note("change", self.change)
            return {"message": reply["message"], "state": "等专家复核，草稿未变"}

    def _running(self):
        return bool(self.job and self.job["thread"].is_alive())

    def _start_replay(self):
        with self.lock:
            require(self.change, "请先提出一条修改")
            require(not self._running(), "正在重跑，请查询进度")
            job = self.job = {"change": self.change, "error": None}

            def work():
                try:
                    rev = self._get("detail")["rev"]
                    self._write(change_replay.ACTION, rev, key=job["change"], authorized=True)
                except ValueError as exc:
                    job["error"] = str(exc)[:400] or "重跑未完成"
                except Exception:  # noqa: BLE001 - the model only needs to know that nothing was recorded
                    job["error"] = "重跑中断，草稿未变，可以再试一次"
                    raise
                finally:
                    self.note("replay", job["change"], ok=not job["error"])

            job["thread"] = threading.Thread(target=work, name="ko-change-replay", daemon=True)
            self.note("replaying", job["change"])
            job["thread"].start()
        return {"state": "running"}

    def _replay_status(self):
        job = self.job
        require(job, "还没有开始重跑")
        deadline = time.monotonic() + HOLD
        while job["thread"].is_alive() and time.monotonic() < deadline and not self.revoked.wait(0.1):
            pass
        if job["thread"].is_alive():
            return {"state": "running"}
        if job["error"]:
            return {"state": "failed", "error": job["error"]}
        view = self._get("changeReplay", key=job["change"])["replay"]
        return {"state": "done", **{k: view[k] for k in ("number", "changed", "regressions", "uncovered", "current")},
                "rows": [{k: row[k] for k in ("name", "case", "changed", "regressions")} for row in view["rows"]],
                "next": "向专家解释变化和变差项。合入只能由专家在 Studio 里确认。"}


def _texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from _texts(v)
    elif isinstance(value, list):
        for v in value:
            yield from _texts(v)
