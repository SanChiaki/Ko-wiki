"""Authorize a use of one or more read-only results, independently of how they were found."""

from __future__ import annotations

import re
from copy import deepcopy

from ..ontology import require
from ..sources import fingerprint
from . import choices

FORMAT = "ko-selection/1"
USES = {
    "proposal": "试算建议，待复核",
    "baseline": "拟采用方案，供复核",
    "compare": "方案比较，不作承诺",
    "conditional": "条件对照，基线待确认",
}


def settings(source):
    return (choices.stated(source) or {}).get("adoption")


def schema(source):
    spec = choices.stated(source)
    cfg, qs = spec["adoption"], spec["questions"]
    require(type(cfg) is dict and cfg.keys() - {"requiredTrials", "passage"} == {
        "agent", "context", "use", "method", "vary", "question", "check", "advice",
    } and all(choices._digest(cfg[k]) for k in ("agent", "context"))
        and type(cfg["use"]) is str and cfg["use"] in USES
        and "policy" not in spec, "须单独登记本次采用条件，不能改写原有绑定")
    method, vary, question = cfg["method"], cfg["vary"], cfg["question"]
    require(type(method) is dict and method.keys() <= qs.keys()
            and all(v in qs[k]["answers"] for k, v in method.items()), "采用条件须引用明确的业务选项")
    if "requiredTrials" in cfg:
        trials = cfg["requiredTrials"]
        require(type(trials) is list and trials and all(
            type(row) is dict and row and row.keys() <= qs.keys()
            and all(v in qs[k]["answers"] for k, v in row.items()) for row in trials
        ) and len(set(map(fingerprint, trials))) == len(trials), "明确要求的试算须逐项声明不同的业务假设")
    require(type(vary) is list and all(type(k) is str and k in qs for k in vary) and len(set(vary)) == len(vary)
            and method.keys().isdisjoint(vary), "对照项须各不相同且不能同时固定")
    comparing = cfg["use"] in ("compare", "conditional")
    require(not vary or comparing, "单案不能指定对照项")
    require(choices._phrase(question, 120) if cfg["use"] == "conditional" else question is None,
            "仅条件对照须列明待确认的问题")
    multiple = False
    for rows in spec["effects"].values():
        valid = [row for row in rows.values() if all(method.get(k, v) == v for k, v in row.items())]
        if not valid and cfg["use"] == "baseline":
            # A known but unsupported mandate is a reason to withhold adoption,
            # not a reason to prevent evidence gathering or a read-only trial.
            continue
        require(valid, "没有能同时满足这些方法条件的选项")
        multiple |= len(valid) > 1
        require(all(len({row[q] for row in valid}) > 1 for q in vary if q in valid[0]),
                "指定对照在当前方法条件下不可区分")
    require(not comparing or multiple, "无法比较两种不同的工具行为")
    guard = cfg["check"]
    if guard is not None:
        require(type(guard) is dict and set(guard) == {"id", "sha256", "description"}
                and isinstance(guard["id"], str) and re.fullmatch("[a-z][a-zA-Z0-9_]{0,39}", guard["id"])
                and choices._digest(guard["sha256"]) and choices._phrase(guard["description"], 360),
                "采用检查须明确能力、版本与检查目标")
    require(cfg["use"] != "baseline" or method or guard, "采用基线须有明确的检查目标或指定方法")
    if "passage" in cfg:
        info = cfg["passage"]
        require(cfg["advice"] is None and type(info) is dict and info.keys() - {"interpretation"} == {"study", "display"}
                and info.get("interpretation", True) is True
                and all(choices._digest(info[k]) for k in ("study", "display")), "只读参考不能兼作可执行的建议")
    if cfg["advice"] is not None:
        advice = cfg["advice"]
        choices.check_study(source, advice)
        require(advice["trialOnly"] and advice["agent"] == cfg["agent"] and advice["context"] == cfg["context"],
                "建议与试做版本或委托不符")


def selection(cfg, items):
    """Only the approved use can determine cardinality, method and required differences."""
    multi = cfg["use"] in ("compare", "conditional")
    require(len(items) >= 2 if multi else len(items) == 1, "请按委托选择多个不同方案" if multi else "本次只能采用一个方案")
    require(len({fingerprint(x["options"]) for x in items}) == len(items), "重复计算同一策略不能代替不同方案")
    answers = [x["decision"]["answers"] for x in items]
    for key, wanted in cfg["method"].items():
        require(all(row[key] == wanted for row in answers), f"所选方案不符合本次指定方法，请核对 {key} 的“{wanted}”")
    for key in cfg["vary"]:
        require(len({row[key] for row in answers}) > 1, f"所选方案没有对比 {key}，请另选或试算其他方案")


def _verdict(answer):
    require(type(answer) is dict and set(answer) == {"status", "detail"}
            and answer["status"] in ("satisfied", "rejected", "unproven")
            and choices._phrase(answer["detail"], 240), "采用检查未返回可核对的结论")


def _request(cfg, ids):
    return fingerprint({"adoption": fingerprint(cfg), "results": ids})


def coverage(cfg, candidates):
    """Cover explicitly requested observations. One result may cover several conditions in any order."""
    witnesses, missing = [], []
    for required in cfg.get("requiredTrials", ()):
        match = next((s for s in candidates if required.items() <= s["decision"]["answers"].items()), None)
        if match is None:
            missing.append(required)
        else:
            witnesses.append(match["digest"])
    return witnesses, missing


def evidence(cfg, candidates):
    witnesses, missing = coverage(cfg, candidates)
    require(not missing, f"本次委托明确要求的试算尚缺 {missing}。可补算后选回已有方案，无须按固定顺序操作。")
    return witnesses


def receipt(cfg, items, audit, *, witnesses=None):
    """A receipt is verifiable offline against a separately saved host pin. It is not an approval."""
    selection(cfg, items)
    ids = [s["digest"] for s in items]
    if cfg["check"]:
        require(type(audit) is dict and set(audit) == {"request", "verdict"}
                and audit["request"] == _request(cfg, ids), "缺少对应所选结果及委托的采用检查")
        _verdict(audit["verdict"])
        require(audit["verdict"]["status"] == "satisfied", "未通过本次采用检查")
    else:
        require(audit is None, "不接受未登记的采用检查")
    result = {"use": cfg["use"], "context": cfg["context"], "selected": ids, "assessment": deepcopy(audit)}
    if trials := cfg.get("requiredTrials"):
        require(type(witnesses) is list and len(witnesses) == len(trials) and all(map(choices._digest, witnesses)),
                "缺少指定假设的试算回执")
        result["witnesses"] = list(witnesses)
    return result


class Declined(ValueError):
    """A well-formed verdict about this selection. Other choices remain open."""

    def __init__(self, verdict):
        self.verdict = verdict
        reason = "尚无充分依据" if verdict["status"] == "unproven" else "所选结果未满足要求"
        super().__init__(f"{reason}。{verdict['detail']}。可改选、继续试算或 defer。")


def pack(source, items, checker, *, candidates):
    """Only invoked by draft. Computing a candidate never silently picks it for delivery."""
    cfg = settings(source)
    selection(cfg, items)
    witnesses = evidence(cfg, candidates)
    audit = None
    if cfg["check"]:
        require(callable(checker), "宿主未授权匹配本版的只读采用检查，保留试算。可用 defer 只传 gap 说明缺口。")
        payload = {"context": cfg["context"], "use": cfg["use"], "goal": cfg["check"]["description"],
                   "selected": [s["digest"] for s in items],
                   "inputs": {k: v["rows"] for k, v in items[0]["sources"].items()},
                   "candidates": [{k: item[k] for k in ("options", "datasets")} for item in items]}
        try:
            verdict = deepcopy(checker(deepcopy(payload)))
        except Exception as exc:
            raise ValueError("采用检查不可用，保留试算，暂不出稿。可用 defer 只传 gap 说明缺口。") from exc
        _verdict(verdict)
        if verdict["status"] != "satisfied":
            raise Declined(verdict)
        audit = {"request": _request(cfg, [s["digest"] for s in items]), "verdict": verdict}
    chosen = receipt(cfg, items, audit, witnesses=witnesses)
    body = {"format": FORMAT, "schema": fingerprint(source), "sources": items[0]["sources"],
            "results": [{k: s[k] for k in ("digest", "decision", "options", "datasets")} for s in items],
            "adoption": chosen}
    return deepcopy({**body, "digest": fingerprint(body)})


def unpack(snapshot):
    return [{"format": "ko-result/1", "schema": snapshot["schema"], "sources": snapshot["sources"], **r}
            for r in snapshot["results"]]


def validate(snapshot, source, docs):
    from . import results

    cfg = settings(source)
    require(type(snapshot) is dict and set(snapshot) == {"format", "schema", "sources", "results", "adoption", "digest"}
            and snapshot["format"] == FORMAT and snapshot["schema"] == fingerprint(source)
            and snapshot["digest"] == fingerprint({k: v for k, v in snapshot.items() if k != "digest"}),
            "请核对所选方案、用途和结果摘要")
    rows = snapshot["results"]
    require(type(rows) is list and 1 <= len(rows) <= 80 and all(
        type(r) is dict and set(r) == {"digest", "decision", "options", "datasets"} for r in rows
    ), "选定方案结构不符")
    for result in unpack(snapshot):
        results.check(result, source, docs)
    check = snapshot["adoption"]
    require(type(check) is dict and check == receipt(cfg, rows, check.get("assessment"),
                                                    witnesses=check.get("witnesses")), "采用回执与选择不符")


def disposition(snapshot, cfg, *, incomplete):
    return {"use": cfg["use"], "selected": snapshot["adoption"]["selected"],
            "question": cfg["question"], "baseline": cfg["use"] == "baseline" and not incomplete}


def page(item, dataset, offset):
    from .definition import encode

    require(type(dataset) is str and dataset in item["datasets"], "请指定此方案已有的结果集")
    rows = item["datasets"][dataset]
    require(type(offset) is int and 0 <= offset < len(rows), "请指定方案内有效的起始行")
    end, space = offset, 32000
    for row in rows[offset:offset + 50]:
        space -= len(encode(row).encode())
        if space < 0 and end > offset:
            break
        end += 1
    return {"candidate": item["digest"], "dataset": dataset, "offset": offset, "end": end,
            "total": len(rows), "rows": deepcopy(rows[offset:end])}


class Pool:
    """Run-local candidates. More observations of the same inputs do not erase earlier calculations."""

    def __init__(self, source, checks):
        self.source = source
        self.cfg = settings(source)
        spec = choices.stated(source)
        self.method_gap = choices.unavailable(spec, self.cfg["method"])
        self.trial_gaps = [{"trial": row, "questions": missing} for row in self.cfg.get("requiredTrials", ())
                           if (missing := choices.unavailable(spec, row))]
        guard = self.cfg["check"]
        self.checker = (checks or {}).get((guard["id"], guard["sha256"])) if guard else None
        self.items = {}
        self.summaries = {}
        self.declined = {}
        self.observations = {}

    def unavailable(self, last):
        """Keep a mandatory observation distinct from an imposed method."""
        if self.trial_gaps:
            questions = sorted(set(self.method_gap).union(*(x["questions"] for x in self.trial_gaps)))
            return {"source": "指定方法和必需试算" if self.method_gap else "必需试算",
                    "questions": questions, "methodQuestions": list(self.method_gap),
                    "trials": deepcopy(self.trial_gaps), "clarify": {"tool": "defer", "questions": list(questions)}}
        if questions := self.method_gap or last:
            return {"source": "指定方法" if self.method_gap else "上次选择",
                    "questions": list(questions), "clarify": {"tool": "defer", "questions": list(questions)}}
        return None

    def clear(self):
        self.items.clear()
        self.summaries.clear()
        self.declined.clear()
        self.observations.clear()

    def feedback(self):
        """Report recent observations. Never infer a veto on an item from a failed combination."""
        feedback = {"recentChecks": deepcopy(list(self.declined.values())[-6:])}
        if any(item["status"] == "unproven" for item in feedback["recentChecks"]):
            feedback["missingEvidence"] = "证据不足时可补证再检。若缺口与选项无关，可用 defer 只传 gap 说明缺口。"
        unseen = []
        for group in choices.behaviors(self.source):
            remaining = [row["answers"] for row in group if not any(
                row["answers"].items() <= s["answers"].items() for s in self.summaries.values()
            )]
            if remaining:
                unseen.append(remaining)
        if unseen:
            feedback["untriedByGroup"] = unseen
        return feedback

    def add(self, snapshot, statement):
        key = snapshot["digest"][:16]
        require(key not in self.items, "结果标识重复，请重新核对")
        observed = fingerprint({k: snapshot[k] for k in ("sources", "options", "datasets")})
        first = self.observations.setdefault(observed, key)
        self.items[key] = snapshot
        self.summaries[key] = {"answers": deepcopy(snapshot["decision"]["answers"]), "statement": statement}
        if first != key:
            self.summaries[key]["sameCalculationAs"] = first

    def inspect(self, msg):
        key = msg["result"]
        require(type(key) is str and key in self.items, "请引用本轮有效的试算标识")
        return page(self.items[key], msg.get("dataset"), msg.get("offset", 0))

    def choose(self, msg, ledger):
        from . import results

        if self.trial_gaps:
            raise ValueError("当前工具无法实现委托要求的试算，见 unavailable.trials。"
                             "可试算其他假设或用 defer 说明缺口，不能用近似方案替代。")
        if self.method_gap:
            raise choices.UnavailableChoice(self.method_gap)
        require(("results" in msg) != ("result" in msg), "请用 result 或 results 明确选择本次交付依据")
        keys = msg["results"] if "results" in msg else [msg["result"]]
        require(type(keys) is list and keys and all(type(k) is str and k in self.items for k in keys)
                and len(set(keys)) == len(keys), "请引用本轮不同的试算结果标识")
        items = [self.items[key] for key in keys]
        sources = results._capture(ledger, self.source["inputs"])
        for item in self.items.values() if self.cfg.get("requiredTrials") else items:
            require(fingerprint(item["sources"]) == fingerprint(sources), "选中方案使用的原表不一致")
            results.check(item, self.source, ledger.files.docs)
        selection_id = tuple(keys)
        try:
            snapshot = pack(self.source, items, self.checker, candidates=self.items.values())
        except Declined as exc:
            # This is a memory for the agent, never a result cache. A new request
            # always reaches the authorized checker, even for an identical selection.
            previous = self.declined.pop(selection_id, {})
            self.declined[selection_id] = {"results": list(keys), **exc.verdict, "attempts": previous.get("attempts", 0) + 1}
            raise
        self.declined.pop(selection_id, None)
        return snapshot
