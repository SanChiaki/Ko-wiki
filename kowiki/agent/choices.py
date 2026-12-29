"""Resolve business answers to a unique, predeclared operation. No domain-specific defaults."""

from __future__ import annotations

import re
from copy import deepcopy

from ..ontology import require
from ..sources import column, fingerprint
from .evidence import sql_columns


def stated(source):
    return source.get("operation", {}).get("decision")


def context(scope, request):
    return fingerprint({"scope": scope, "request": request})


def subject(source):
    """Identify the inputs, result types, executable pin and option semantics before rule attachment."""
    unbound = deepcopy(source)
    unbound["operation"]["decision"].pop("policy", None)
    unbound["operation"]["decision"].pop("adoption", None)
    return fingerprint(unbound)


def _digest(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _phrase(value, size):
    return type(value) is str and value.strip() == value and value.isprintable() and 0 < len(value) <= size


def schema(source):
    op = source["operation"]
    spec = op["decision"]
    require(type(spec) is dict and spec.keys() - {"policy", "adoption"} == {"questions", "effects"},
            "选参须声明区分问题和各选项的作用")
    questions, effects = spec["questions"], spec["effects"]
    require(type(questions) is dict and 1 <= len(questions) <= 32 and type(effects) is dict
            and effects.keys() == op["options"].keys(), "问题或工具选项覆盖不全")
    for key, item in questions.items():
        require(isinstance(key, str) and re.fullmatch("[a-z][a-zA-Z0-9_]{0,39}", key)
                and type(item) is dict and set(item) == {"prompt", "answers"} and _phrase(item["prompt"], 360),
                "请用问题描述不同选择会导致的业务差异")
        items = item["answers"]
        require(type(items) is list and 2 <= len(items) <= 32 and all(_phrase(a, 80) for a in items)
                and len(set(items)) == len(items), "问题须提供互不重复的业务选项")
    assigned = set()
    for name, variants in op["options"].items():
        rows = effects[name]
        require(type(rows) is dict and rows.keys() == variants.keys()
                and all(type(row) is dict for row in rows.values()), "每个工具枚举须列明对应的业务答案")
        ids = set(next(iter(rows.values())))
        require(ids <= questions.keys() and not ids & assigned and all(r.keys() == ids for r in rows.values()),
                "同一参数的选项须回答相同问题，每题只决定一个参数")
        for key in ids:
            require(all(type(r[key]) is str for r in rows.values())
                    and {r[key] for r in rows.values()} == set(questions[key]["answers"]),
                    "答案须完整对应实际选项")
        require(len({fingerprint(r) for r in rows.values()}) == len(rows), "存在无法用业务答案区分的工具选项")
        assigned.update(ids)
    require(assigned == questions.keys(), "问题未关联工具选项")
    if "policy" in spec:
        check_study(source, spec["policy"])
    if "adoption" in spec:
        from . import adoption

        adoption.schema(source)


def check_study(source, policy):
    spec = stated(source)
    require(type(policy) is dict and set(policy) == {
        "context", "subject", "agent", "record", "study", "rules", "pending", "trialOnly",
    } and type(policy["trialOnly"]) is bool and policy["subject"] == subject(source)
        and all(_digest(policy[k]) for k in ("agent", "study", "record", "context")),
        "选参依据与当前来源、工具或版本不符")
    questions = spec["questions"]
    rules, pending = policy["rules"], policy["pending"]
    require(type(rules) is dict and rules.keys() <= questions.keys() and type(pending) is list
            and pending == sorted(questions.keys() - rules.keys())
            and all(v in questions[k]["answers"] for k, v in rules.items()), "规则与待核问题须完整且互不重叠")
    for rows in spec["effects"].values():
        ids = next(iter(rows.values())).keys()
        require(ids <= rules.keys() or ids.isdisjoint(rules), "同一参数的判断须一起确认或留待核对")
        require(any(all(k not in rules or rules[k] == v for k, v in r.items()) for r in rows.values()),
                "已绑定的规则无法由这个工具组合实现")
    require(policy["record"] == fingerprint({k: v for k, v in policy.items() if k != "record"}),
            "选参规则与核对回执不符，请从原始审阅记录重新封装")


def check_bundle(body):
    source = body["delivery"]["binding"]["source"]
    spec = stated(source)
    if spec and (cfg := spec.get("adoption")):
        require(body["status"] == "trial" or not (cfg["advice"] or "passage" in cfg),
                "含试做建议或历史参考的版本不能直接发布")
        original = deepcopy(body)
        stated(original["delivery"]["binding"]["source"]).pop("adoption")
        require(cfg["agent"] == fingerprint(original), "定义已变更，请重新核对采用条件")
    if spec and (policy := spec.get("policy")):
        require(body["status"] == "trial" or not (policy["trialOnly"] or policy["pending"]),
                "试做或待核的选参依据不能直接发布")
        original = deepcopy(body)
        stated(original["delivery"]["binding"]["source"]).pop("policy")
        require(policy["agent"] == fingerprint(original), "业务定义已变更，请重新核对选参依据")


def check_context(source, identity):
    spec = stated(source)
    if spec and (policy := spec.get("policy") or spec.get("adoption")):
        require(policy["context"] == identity, "本次范围或委托已变化，请重新核对选参依据")


def behaviors(source, *, reverse=False):
    """Show the joint effect of a choice without exposing its wire name or insertion order."""
    op = source["operation"]
    groups = []
    for name, rows in stated(source)["effects"].items():
        ids = sorted(next(iter(rows.values())), reverse=reverse)
        if not ids:
            continue
        profiles = [{"meaning": op["options"][name][opt], "answers": {key: row[key] for key in ids}}
                    for opt, row in rows.items()]
        groups.append(sorted(profiles, key=lambda p: fingerprint(p["answers"]), reverse=reverse))
    return sorted(groups, key=lambda group: sorted(group[0]["answers"]), reverse=reverse)


def profiles(source, answers):
    """Describe whole decisions, including conditions which reverse the apparent preference."""
    return [profile for group in behaviors(source) for profile in group
            if all(answers.get(k) == v for k, v in profile["answers"].items())]


def proposal(spec, message):
    """Keep declared terms for rejected attempts without recording arbitrary model text."""
    answers = message.get("answers")
    if type(answers) is not dict:
        return {}
    return {key: answers[key] for key, item in spec["questions"].items()
            if answers.get(key) in item["answers"]}


def unavailable(spec, answers):
    """Return only conflicting answers from a (possibly partial) known method.

    Within each effect group, shrink a contradiction until no more keys can be
    dropped. Do not suggest a replacement or disable any other behavior.
    """
    missing = []
    for rows in spec["effects"].values():
        keys = next(iter(rows.values())).keys() & answers.keys()

        def fits(subset):
            return any(all(row[k] == answers[k] for k in subset) for row in rows.values())

        if not fits(keys):
            for key in sorted(keys):
                if not fits(keys - {key}):
                    keys.remove(key)
            missing.extend(keys)
    return sorted(missing)


class UnavailableChoice(ValueError):
    def __init__(self, questions):
        self.questions = questions
        super().__init__(f"本工具没有同时实现这些判断的选项 {questions}。重复同一选择无效。"
                         "若是委托必须的方法，请 defer 列明缺口。若只是假设，可另选行为继续试算。")


def resolve(source, answers):
    """All checks precede the host call. Never pick by order, similarity or an enum-name default."""
    spec = stated(source)
    questions = spec["questions"]
    policy = spec.get("policy", {})
    require(not policy.get("pending"), "选参依据仍有待核问题，请 defer 交回确认")
    if "adoption" in spec and type(answers) is dict and (missing := questions.keys() - answers.keys()):
        raise ValueError(f"本次 decide 的 answers 缺少 {sorted(missing)}，请对全部问题逐题选择。"
                         "待试算的假设可能只涉及部分问题，其他答案仍由你决定。")
    require(type(answers) is dict and answers.keys() == questions.keys()
            and all(type(v) is str and v in questions[k]["answers"] for k, v in answers.items()),
            "请用 answers 逐题选择所列业务原词，不填工具参数")
    conflicts = {k: v for k, v in policy.get("rules", {}).items() if answers[k] != v}
    require(not conflicts, f"与本范围绑定的判断不符，请核对 {conflicts}。条件不适用时 defer，不得跳过")
    options = {}
    for name, rows in spec["effects"].items():
        matches = [opt for opt, row in rows.items() if all(answers[k] == v for k, v in row.items())]
        if not matches and "adoption" in spec:
            raise UnavailableChoice(unavailable(spec, answers))
        require(len(matches) == 1, f"此组答案不能同时实现，请复核相关问题 {list(next(iter(rows.values())))}")
        options[name] = matches[0]
    return options


def _present(value):
    return value is not None and (not isinstance(value, str) or bool(value.strip()))


def _shown(table, names, reply):
    """Corroborate a displayed value. SQLite's read trail includes WHERE and ORDER BY."""
    if not table or not names or not reply.get("rows"):
        return False
    columns = sql_columns(table[0])
    positions = {column(i + 1): i for i in range(len(table[0]))}
    clipped = {tuple(cell) for cell in reply.get("shortenedCells", [])}
    for index, name in enumerate(reply["columns"]):
        if name not in names or name not in columns or index in reply.get("shortenedColumns", []):
            continue
        pos = positions[columns[name]]
        seen = {r[index] for i, r in enumerate(reply["rows"]) if (i, index) not in clipped and _present(r[index])}
        if seen and any(pos < len(row) and row[pos] in seen for row in table[1:]):
            return True
    return False


def reads(ledger, replies):
    """Count visible source observations, without storing query text or result data here."""
    tables = {(meta["ref"], meta["sheet"]): ledger.inputs.tables[t]
              for t, meta in ledger.inputs.profile.items()}
    observed = []
    for reply in replies:
        key = reply["id"]
        fact = ledger.facts[key]
        if fact["pending"]:
            continue
        origins = []
        for ev in fact["evidence"]:
            sheet = ev.get("sheet", ev["location"])
            if "address" in ev:
                if re.fullmatch(r"[A-Z]+1", ev["address"]) or not _present(reply["value"]):
                    continue
            elif not _shown(tables.get((ev["ref"], sheet)), ev.get("columns"), reply):
                continue
            origins.append({"ref": ev["ref"], "sha": ev["sha"], "sheet": sheet})
        if origins:
            observed.append({"id": key, "sources": origins, "digest": fingerprint(fact)})
    return observed


def evidence_pin(ids, observed, sources):
    """Identify the latest batch, including its pending IDs. At least one real read is required."""
    require(type(ids) is list and all(type(k) is str for k in ids) and len(set(ids)) == len(ids)
            and type(observed) is list and observed, "请先用 record 查询本轮原表的非空数据")
    available = [{k: s[k] for k in ("ref", "sha", "sheet")} for s in sources.values()]
    remaining = iter(ids)
    for row in observed:
        require(type(row) is dict and set(row) == {"id", "sources", "digest"} and row["id"] in remaining
                and _digest(row["digest"]) and type(row["sources"]) is list and row["sources"]
                and all(origin in available for origin in row["sources"]), "取证记录与本轮原表不符")
    return fingerprint({"records": ids, "reads": observed})


def select(source, sources, identity, answers, *, evidence, mode, purpose=None, turn=None):
    require(_digest(identity), "缺少本次范围与委托")
    require(_digest(evidence), "缺少本次选参的取证回执")
    check_context(source, identity)
    options = resolve(source, answers)
    spec = stated(source)
    rules = spec.get("policy", {}).get("rules", {})
    cfg = spec.get("adoption")
    require(mode == "answers" or (mode == "policy" and rules == answers)
            or (mode == "advice" and cfg and cfg["advice"] and cfg["advice"]["rules"] == answers),
            "业务判断必须注明逐题作答或引用已绑定的完整选择")
    body = {"source": fingerprint(source), "inputs": fingerprint(sources), "context": identity,
            "answers": deepcopy(answers), "options": options, "unbound": sorted(answers.keys() - rules.keys()),
            "evidence": evidence, "mode": mode}
    if cfg:
        require(purpose in ("candidate", "explore") and type(turn) is int and turn > 0,
                "须登记试算目的和实际回合")
        body.update(purpose=purpose, turn=turn)
    else:
        require(purpose is None and turn is None, "本版未开启备选试算")
    return {**body, "digest": fingerprint(body)}


def validate(source, sources, options, choice):
    if not stated(source):
        require(choice is None, "当前工具未声明业务判断")
        return
    require(type(choice) is dict and _digest(choice.get("context")), "缺少本轮业务判断")
    expected = select(source, sources, choice["context"], choice.get("answers"),
                      evidence=choice.get("evidence"), mode=choice.get("mode"),
                      purpose=choice.get("purpose"), turn=choice.get("turn"))
    require(choice == expected and options == expected["options"], "业务判断与输入、工具或执行参数不一致")


def check_steps(run, plan):
    """Replay every successful choice and its single use, including superseded calculations."""
    from . import adoption

    snapshot = plan["snapshot"]
    source = plan["binding"]["source"]
    cfg = adoption.settings(source)
    identity = context(plan["scope"], plan["instruction"])
    require(run["scope"] == plan["scope"] and (cfg or snapshot["decision"])["context"] == identity,
            "所选判断与本次委托不符")
    pool = {}
    if cfg:
        require(run.get("adoption") == adoption.disposition(snapshot, cfg, incomplete=run["incomplete"]),
                "交付用途或待核项不符")
    active = None
    computed = False
    recorded = None
    for index, s in enumerate(run["steps"], 1):
        require(s["step"] == index and type(s["ok"]) is bool, "选参与计算回合不连续")
        tool = s["tool"]
        if s.get("invalidRequest"):
            require(not s["ok"], "无效请求不能成功")
            active, computed = None, False
            continue
        if "unavailable" in s:
            require(cfg and not s["ok"] and tool == "decide" and s.get("proposed")
                    and s["unavailable"] == unavailable(stated(source), s["proposed"]), "不支持的试算条件与原答不符")
        if s["ok"] and tool in ("finish", "defer"):
            require(tool == "finish" and index == len(run["steps"]), "待核或结束后不能继续交付")
        if tool in ("record", "decide", "defer") or (tool == "explore" and s.get("action") == "open"):
            active = None
            computed = False
            if tool in ("record", "explore"):
                recorded = s if tool == "record" and s["ok"] and s.get("reads") else None
                if tool == "explore":
                    pool.clear()
            if tool == "decide" and s["ok"]:
                require(recorded, "选参前缺少本次取证")
                evidence = evidence_pin(recorded.get("records"), recorded["reads"], snapshot["sources"])
                active = select(source, snapshot["sources"], identity, s.get("answers"),
                                evidence=evidence, mode=s.get("decisionMode"),
                                purpose=s.get("purpose"), turn=index if cfg else None)
                require(s.get("decisionDigest") == active["digest"], "业务判断与取证、答案或选择方式不符")
        if tool == "compute":
            computed = False
            if s["ok"]:
                require(active and active["digest"] == s.get("decisionDigest")
                        and active["options"] == s.get("options") and _digest(s.get("resultDigest")),
                        "计算未引用最近通过的业务判断")
                if cfg:
                    key = s["resultDigest"]
                    require(key not in pool, "不能重复登记同一次计算")
                    pool[key] = {"digest": key, "options": s["options"], "decision": active, "rows": s["rows"]}
                elif s["resultDigest"] == snapshot["digest"]:
                    require(active == snapshot["decision"], "提交的业务判断与计算回执不符")
                    computed = True
            active = None
        if cfg and tool == "inspect" and s["ok"] and "candidate" in s:
            key, name = s["candidate"], s.get("dataset")
            require(_digest(key) and key in pool and type(name) is str and name in pool[key]["rows"]
                    and not {"file", "fileDigest"}.intersection(s)
                    and type(s.get("offset")) is int and type(s.get("end")) is int
                    and 0 <= s["offset"] < s["end"] <= pool[key]["rows"][name]
                    and _digest(s.get("resultDigest")), "试算查阅记录不符")
            for item in snapshot["results"]:
                if key == item["digest"]:
                    page = adoption.page(item, name, s["offset"])
                    require(s["resultDigest"] == fingerprint(page) and s["end"] == page["end"], "试算明细不符")
        if cfg and tool == "draft":
            active, computed = None, False
            if s["ok"]:
                record = s["adoption"]
                keys = record["selected"]
                require(type(keys) is list and keys and all(k in pool for k in keys), "选中的方案缺少计算记录")
                items = [pool[k] for k in keys]
                witnesses = adoption.evidence(cfg, pool.values())
                require(_digest(s.get("resultDigest")) and record == adoption.receipt(
                    cfg, items, record["assessment"], witnesses=witnesses),
                        "采用记录与检查不符")
                if s["resultDigest"] == snapshot["digest"]:
                    require(record == snapshot["adoption"], "出稿方案与选取顺序不符")
                    for actual, observed in zip(snapshot["results"], items, strict=True):
                        require(actual["decision"] == observed["decision"] and
                                {k: len(v) for k, v in actual["datasets"].items()} == observed["rows"],
                                "所选策略、结果或行数与计算记录不符")
                    computed = True
    require(computed, "缺少有效的选参与计算回执")
