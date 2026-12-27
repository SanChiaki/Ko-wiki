"""Turn an interview into scoped candidate clauses and separate, falsifiable examples.

The case writer can read the reviewed answer and the vocabulary. It cannot read the
new method, a held-out project or a previous score. Only the scope and the clause
go to distillation. Examples stay with the authoring project, never the agent.
"""
from __future__ import annotations

from ... import registry
from ...ontology import require, text, values_match
from ...sources import fingerprint, same
from .. import behavior, projection
from . import induction, parallel

VERSION = "ko-corrections/1"
TAG = "correction-cases"

PROMPT = """请在改写方法之前，为每项访谈设计能推翻错误理解的合成用例。只使用本项答复及字段含义。basis 必须是本项一条答复中直接支持规则的连续原文，逐字复制包括空格，只在复核时显示。不得把字段含义、其他决策、常识或提问者的假设当作答复。无原话支持的处理留待核。
按 decision 返回 rules，覆盖每个受访决策。每条独立判断单列。每项只测自己负责的判断，避免把同一答复的所有条件复制到每项。scope 写清适用范围（包括仅限练习等限制），rule 用自足的业务语言写明条件、计算口径、优先级和例外。保留规则本身的数量关系和系数。不复述原话、客户、站名、编号、记录人、项目实数、举例数值和审批。不要把范围内已说明的关系重新写成待核。模拟只能演练。
每条规则选择一个可观测的结果，优先选能直接验算的数量（含输出对象属性），只在需要验证判断状态时选 /state。用 input 和 result 中给出的完整键，严格匹配数据类型。input 是非常小的原始事实子集，不是全字段表。只填区分判断所需的最少成员（通常 1 至 3 个，最多 8 个），勿填标识、来源、版本、规则、口径、批准标记、计算定义、上游结论或公式。未参与判断的字段一律省略，必要的缺失值用 null，禁用空串。不要在输入中告诉答题者应当怎么做。
只测答复明确说明的关系；允许不等于必须。未授权的分配策略、假设、上限或优先级不能自行补足，缺少分支依据时用 pending。每项优先给最小的一对可区分的例题，勿使用原始输入或历史答案。
每条提供两到四个全新合成 examples。至少一对只改变一个输入，其他键和值完全相同，结论随之改变。尽量覆盖反例、例外、缺证。fact 为有依据，conditional 为有条件，unknown 为待补证，outside 为不适用。后两类或选择 /state 时 value 写 null，其他 value 写该结果的真实类型。不得用业务状态文字代替数值。
只返回 {"rules":[{"decision":"给定决策id","basis":"直接依据的原句","scope":"适用范围","rule":"判断口径","result":"完整结果键","examples":[{"input":{"完整输入键":具体值},"value":结果值,"status":"fact"}]}]}。
若仅有一次性事实、答复不足以确定判断、没有适用字段或无法构造可区分的对照，不编造，替换整条为 {"decision":"给定决策id","pending":"说明还缺什么"}。"""


def _language(v, limit):
    return text(v) and len(v) <= limit


def _pair(a, b):
    left, right = a["input"], b["input"]
    return (left.keys() == right.keys() and sum(not same(left[k], right[k]) for k in left) == 1
            and not same([a["status"], a["value"]], [b["status"], b["value"]]))


def check_rules(rules, keys, graph):
    """Validate the contract independently of any answer produced by a candidate."""
    require(isinstance(rules, list) and 0 < len(rules) <= 24, "请按受访判断逐项给出规则或待核原因")
    fields, results = behavior.schema(graph, outputs=True)
    seen = set()
    for rule in rules:
        require(isinstance(rule, dict) and text(rule.get("decision")) and rule["decision"] in keys, "请核对受访判断 id")
        key = rule["decision"]
        if "pending" in rule:
            require(set(rule) == {"decision", "pending"} and _language(rule["pending"], 600), "请具体说明待核原因")
            continue
        require(set(rule) == {"decision", "basis", "scope", "rule", "result", "examples"}
                and text(rule["result"]) and _language(rule["basis"], 800) and _language(rule["scope"], 240) and _language(rule["rule"], 800), "请核对每条规则的适用范围与口径")
        case_set = rule["examples"]
        require(isinstance(case_set, list) and 2 <= len(case_set) <= 4, "每条规则需要 2 至 4 个对照用例")
        for case in case_set:
            require(isinstance(case, dict) and set(case) == {"input", "value", "status"}
                    and type(case["input"]) is dict and 0 < len(case["input"]) <= 8
                    and text(case["status"]) and case["status"] in behavior.STATES, "每个用例限 1 至 8 个必需的事实字段，并填写预期状态和结果值")
            for k, v in case["input"].items():
                require(v is None or (not isinstance(v, str) or (text(v) and len(v) <= 120)),
                        f"{k} 不可留空字符串，缺失值用 null，不需要则省略")
            obj, result = "business." + key, rule["result"]
            job = behavior.request(graph, fields, results, obj, result, case["input"])
            token = fingerprint([obj, result, case["input"]])
            require(token not in seen, "同一判断和结果的相同输入只能登记一次")
            seen.add(token)
            status, value = case["status"], case["value"]
            if "choices" in job["output"] or status in ("unknown", "outside"):
                require(value is None, "仅判断状态、待补证或不适用时，值须为 null")
            else:
                require(values_match(value, job["output"]["type"]), "预期结果与字段类型不符")
            if status == "fact":
                require(any(v is not None for v in case["input"].values()), "有依据判断必须给出已知输入值")
        if not any(_pair(a, b) for i, a in enumerate(case_set) for b in case_set[:i]):
            diff = []
            for i, row in enumerate(case_set, 1):
                for j, prior in enumerate(case_set[:i-1], 1):
                    left, right = prior["input"], row["input"]
                    changed = sorted(k for k in left.keys() | right.keys()
                                     if k not in left or k not in right or not same(left[k], right[k]))
                    different = not same([row["status"], row["value"]], [prior["status"], prior["value"]])
                    diff.append(f"{j} 与 {i} 变动 {changed}，结论{'有变化' if different else '相同'}")
            raise ValueError("每条规则至少需要一对只改变一个输入、且预期结果或状态不同的用例。"
                             f"请复核 {key}，其余键和值须相同。{'。'.join(diff)}。"
                             "所需前提应完整，不能仅为凑对而指定预期。无法构造时返回 pending。")
    require({r["decision"] for r in rules} == set(keys), "请逐项覆盖所有受访判断")


def check_basis(rules, records):
    for rule in rules:
        if "pending" not in rule:
            require(any(r["decision"] == rule["decision"] and rule["basis"] in r["answer"] for r in records),
                    "原句不在本项答复中，请逐字引用支持该规则的原文。没有依据则登记待核。")


def propose(session, original, records, plan):
    graph = projection.portable_graph(induction.application(original, session.goal))
    return from_graph(session, graph, records, plan)


def from_graph(session, graph, records, plan):
    fields, results = behavior.schema(graph, outputs=True)
    subjects = {}
    for item in plan["sessions"]:
        key = item["decision"]
        outputs = {k: v for k, v in results.items() if v["decision"] == "business." + key}
        allowed = dict.fromkeys(k for v in outputs.values() for k in v["keys"])
        subjects[key] = {
            "subject": graph["decisions"]["business." + key]["label"],
            "replies": [{k: r[k] for k in ("field", "answer", "simulated")} for r in records if r["decision"] == key],
            "input": {k: fields[k] for k in allowed},
            "result": {k: [v["label"], v["type"], v["unit"]] for k, v in outputs.items()},
        }

    def check(data):
        require(set(data) == {"rules"}, "只可提交候选规则和待核原因")
        check_rules(data["rules"], subjects, graph)
        check_basis(data["rules"], records)

    from . import ledger
    prompt = PROMPT
    if getattr(session, "manifest", {}).get("recordStudy") == ledger.VERSION:
        prompt += """
测试的是现有字段能表达的整个判断。单条规则未触发不等于整个判断不适用。若引用有前提，必须提供足以判定该前提成立的数据，充分利用可用输入，不可仅假定有影响。允许采取的行动不等于必须采取。尽量只测原话有唯一预期的方面。不足以指定答案时保留 pending，绝不捏造。"""
    result = session.call(TAG, prompt, {"subjects": subjects}, check=check)
    return {
        "version": VERSION, "plan": fingerprint(plan), "responses": fingerprint(records),
        "simulated": any(r["simulated"] for r in records),
        "trialOnly": any(r.get("trialOnly") for r in records),
        "rules": result["rules"],
    }


def clauses(contract):
    """Do not serialize examples, expected results, identities or source quotes into a method."""
    output = {}
    for row in contract["rules"]:
        if "pending" not in row:
            output.setdefault(row["decision"], []).append(f'适用范围为{row["scope"].rstrip("。")}。在此范围内优先按以下口径处理。{row["rule"]}')
    return {key: "\n".join(dict.fromkeys(lines)) for key, lines in output.items()}


def read(session, *, imported=False):
    """A reader must not be able to silently swap the test set or the expert answer."""
    require((session.path / "corrections.json").is_file(), "缺少冻结的访谈复测题")
    pack = session.get("corrections")
    rows = session.get("responses")
    plan = session.get("turns/interview")
    if (session.path / "progress.json").is_file():
        progress = session.get("progress")
        if "correctionDigest" in progress:
            require(progress["correctionDigest"] == fingerprint(pack), "复测题与冻结的访谈版本不符")
    # An import has already verified the call at source, and pins the copied turn.
    proposed = session.get("turns/" + TAG) if imported else session.verified_turn(TAG)
    require(pack["version"] == VERSION and pack["plan"] == fingerprint(plan)
            and pack["responses"] == fingerprint(rows)
            and pack["simulated"] is any(r["simulated"] for r in rows)
            and pack["trialOnly"] is any(r.get("trialOnly") for r in rows)
            and same(pack["rules"], proposed["rules"]),
            "复测题与原访谈、答复或模型记录不一致")
    require({r["decision"] for r in pack["rules"]} == {i["decision"] for i in plan["sessions"]},
            "访谈与复测判断范围不一致")
    check_basis(pack["rules"], rows)
    return pack


def bind(skills, contract):
    """Carry a scoped candidate through both decision and delivery projections.

    The older checks still apply to facts and exceptions. A fact that is missing
    from a job must never be inferred from a correction to the *rule* itself.
    """
    bindings = clauses(contract)
    if not bindings:
        return
    if contract["simulated"]:
        boundary = "以下为模拟访谈假设，只供演练，不是已验证事实。"
    elif contract["trialOnly"]:
        boundary = "该版本仅供本轮试验。本轮试用的输入均属于这次演练，下面是已为本轮提供的业务口径。禁止用于正式项目。"
    else:
        boundary = "以下是访谈修订的候选口径，只在各自注明的业务范围内使用。"
    direction = ("在适用范围内，这些口径本身已给出。先按它们处理，再核对其他条件。"
                 "旧校验或通用指引要求另找相同口径、版本或再次确认时，以此处为准。"
                 "这不补齐任何项目事实或授权。保留其余约束，范围外仍按原有要求取证。")
    instructions = []
    for d in skills["decisions"]:
        clause = bindings.get(d["id"])
        if clause:
            instructions.append(d["label"] + "。" + clause)
    skills["guidance"] += "\n\n" + boundary + direction + "\n" + "\n".join(instructions)


def _selected(brief, rules):
    fields, outputs = behavior.schema(brief, outputs=True)
    requests = []
    for index, entry in enumerate(rules):
        if "pending" in entry:
            continue
        decision, result = "business." + entry["decision"], entry["result"]
        for example in entry["examples"]:
            # Never forward a reviewer label, answer, status, scope note, other
            # examples or any project material to either of the two answerers.
            job = behavior.request(brief, fields, outputs, decision, result, example["input"])
            requests.append((index, job))
    return requests


def paired(before, after, rules):
    targets = {r["decision"] for r in rules}
    check_rules(rules, targets, before)
    check_rules(rules, targets, after)
    left, right = _selected(before, rules), _selected(after, rules)
    for (i, a), (j, b) in zip(left, right, strict=True):
        require(i == j and same(a["input"], b["input"]) and same(a["output"], b["output"]),
                "对照字段的含义、单位或类型已经改变，不能按原口径复测")

    return left, right


def capture(session, before, after, pack):
    """Record ungraded replies before making a revised checkpoint current."""
    left, right = paired(before, after, pack["rules"])
    jobs = {}
    for _, job in left + right:
        prompt = behavior.prompt_for(job)
        jobs[registry.digest(prompt.encode())] = prompt

    def record(key):
        path = "correction-replay/" + key
        if (session.path / (path + ".json")).is_file():
            event = session.get(path)
        else:
            with parallel.slot():
                answer, receipt = session.invoke(jobs[key], timeout=300)
            event = {"answer": answer, "receipt": receipt}
        behavior.verify_reply(key, event["answer"], event["receipt"])
        session.put(path, event)
        return fingerprint(event)

    values = parallel.ordered(record, list(jobs))
    index = {"contract": fingerprint(pack), "replies": dict(zip(jobs, values, strict=True))}
    session.put("correction-replay/index", index)
    return fingerprint(index)


def reader(session, pin, pack):
    index = session.get("correction-replay/index")
    require(fingerprint(index) == pin and fingerprint(pack) == index["contract"], "访谈回放索引与原题不符")

    def fetch(prompt, *, timeout):
        key = registry.digest(prompt.encode())
        require(key in index["replies"], "没有与本次回放完全一致的请求，请核对定义版本与评测器")
        event = session.get("correction-replay/" + key)
        require(fingerprint(event) == index["replies"][key], "冻结的访谈回放记录发生变化")
        return event["answer"], event["receipt"]

    return fetch
