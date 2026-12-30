"""DORA sessions are scoped revisions, never approvals or new production rules."""

import re
from copy import deepcopy

from ...ontology import require, text
from ...sources import fingerprint
from ..decision_review import check_needs
from . import corrections, ontology_share
from .evolution import learning
from .induction import catalog, evidence_context
from .trial import requirements

DIMENSIONS = "DORA"
NOTE = "dialogue"


def fields(row):
    """New plans have one open issue. Frozen four-part plans remain readable."""
    if text(row.get("focus")):
        return [NOTE]
    questions = row.get("questions")
    require(isinstance(questions, dict) and all(text(questions.get(k)) for k in DIMENSIONS), "缺少访谈分歧")
    return list(DIMENSIONS)


def recorded(row, entries, plan):
    matches = [
        r for r in entries if r["decision"] == row["decision"] and r["plan"] == fingerprint(plan)
    ]
    if not matches:
        return []
    keys = [r["field"] for r in matches]
    require(all(text(r.get("answer")) and text(r.get("by")) for r in matches), "缺少访谈结论或记录人")
    if keys == [NOTE]:
        # A confirmed conversational finding can also resolve an old learning plan.
        return fields(row)
    require(keys == fields(row)[:len(keys)], "访谈记录与本轮分歧不一致")
    return keys


def baseline(s):
    return s.get("contrasted" if (s.path / "contrasted.json").is_file() else "initial")


def prepare(s):
    initial = baseline(s)
    extra = {}
    if (s.path / "turns/reconcile.json").is_file():
        extra = {
            "counterexamples": [f["exceptions"] for f in s.get("families")],
            "unknown": s.get("turns/reconcile")["unknown"],
        }
    known = {d["id"] for d in initial["decisions"]}
    from . import record_learning

    if report := record_learning.read(s, "contrasted"):
        extra["recordReplay"] = {
            "coverage": record_learning.public(report),
            "alternatives": report.get("sensitivity", {}).get("examples", []),
            "decisions": sorted(known),
            "instruction": ("每个 decision 最多一次。相同判断的疑问合并为一条。"
                            "已逐条复算的假设可能有多种解释，优先问能区分它们的条件组合或适用范围。"
                            "alternatives 仅是假想的分歧，没有已确认的答案。旧试做记录不替代当前候选。"),
        }

    cards = learning.candidate_cards(s, initial)
    points = learning.window(s)
    context = learning.context(cards)

    def check(resp):
        learning.packet(cards, resp, points if "ontology" in context else {})
        used = set()
        for index, row in enumerate(resp["sessions"], 1):
            key = row["decision"]
            if s.pilot_feedback and (key in used or key not in known):
                issue = "重复使用" if key in used else "未找到"
                raise ValueError(f"访谈第 {index} 项{issue}判断 {key!r}。请核对 candidate.decisions 中的 id。"
                                 "每个判断只提一个分歧，自行选择仍需请教的问题。")
            require(
                key in known - used and text(row["case"]) and text(row["impact"]),
                "访谈须对应已有且不重复的判断" + (
                    f"。本项为 {str(row.get('decision'))[:60]}，重复项请合并。尚可选 {sorted(known - used)}"
                    if report else ""
                ),
            )
            fields(row)
            used.add(key)

    reply = s.study(
        "interview",
        """
你负责向专家请教。请先核对历史差异、第一次试做与反证查询。能从数据复算的自己解决；某个现场缺值列为补证。
只对多个解释仍成立、重大取舍或适用边界不明且实质影响结果的决策发起 DORA。优先问具体反例和牵动多个下游的关键冲突。
如果对同一案例有两套都能解释原稿的算法，追问能把它们区分开的反例，确认结果按什么对象和口径验收、哪些要保留为可复算字段。优先对照实例组中相同条件导致不同输出的问题，除非尚无此类反例。不要让统计口径问题挤掉实际业务分歧。
最多推荐四个优先访谈的决策。没有必要时留空。每项只提出一个需要弄清的分歧，追问留给实际交流。
输出 {"sessions":[{"decision":"候选决策id","case":"两个具体证据之间的分歧或反例，写出所在位置和初步假设","impact":"不同答案影响什么","focus":"一条最可能改变行动的具体疑问"}],"pending":["应该补取而不是请专家编造的数据"]}。
""" + learning.INSTRUCTION,
        {**context, "evolutionEvidence": points, "candidate": initial, "history": s.examples, **evidence_context(s), **extra},
        check=check,
    )
    learning.bind(s, "interview", reply, cards, points)
    return reply


def record(s, key, dim, reply, *, simulated, by, origin=None, trial_only=False):
    plan = s.get("turns/interview")
    row = next((x for x in plan["sessions"] if x["decision"] == key), None)
    require(
        type(simulated) is bool and type(trial_only) is bool and row and (dim == NOTE or dim in fields(row)) and text(reply) and len(reply) <= 4000 and text(by),
        "请核对访谈、维度和答复",
    )
    entries = s.get("responses") if (s.path / "responses.json").exists() else []
    previous = recorded(row, entries, plan)
    expected = [NOTE] if dim == NOTE else fields(row)
    require(
        len(previous) < len(expected) and dim == expected[len(previous)], "已有访谈结论或答复顺序不匹配"
    )
    entries.append(
        {
            "decision": key,
            "field": dim,
            "question": (row.get("focus") or row["case"]) if dim == NOTE else row["questions"][dim],
            "answer": reply.strip(),
            "simulated": simulated,
            **({"trialOnly": True} if trial_only else {}),
            "by": by,
            "plan": fingerprint(plan),
            **({"origin": origin} if origin else {}),
        }
    )
    return s.put("responses", entries)


def refine(s, *, follow_up=False):
    plan = s.get("turns/interview")
    from . import record_learning

    result = deepcopy(baseline(s))
    presented = learning.candidate_cards(s, result) if plan["sessions"] else None
    if not plan["sessions"]:
        if follow_up:
            result["guidance"] += "\n" + plan["guidance"]
        result.setdefault("requirements", requirements(s))
        return s.put("revised", result)
    result = record_learning.base_for_revision(s, result)
    if follow_up:
        result["guidance"] += "\n" + plan["guidance"]
    result["requirements"] = requirements(s)
    records = s.get("responses")
    keys = {i["decision"] for i in plan["sessions"]}
    for row in plan["sessions"]:
        require(recorded(row, records, plan) == fields(row), "尚有访谈未回答")
    require(all(type(r.get("simulated")) is bool and type(r.get("trialOnly", False)) is bool
                and r["plan"] == fingerprint(plan) and r["decision"] in keys for r in records), "请核对答复身份与本轮访谈范围")
    result["simulated"] = bool(result.get("simulated") or any(r["simulated"] for r in records))
    # Legacy four-part frozen plans have no focus and retain their original call sequence.
    contract = corrections.propose(s, result, records, plan) if any(text(r.get("focus")) for r in plan["sessions"]) else None
    protected = corrections.clauses(contract) if contract else {}
    simulated = {r["decision"] for r in records if r["simulated"]}

    # Follow-up interviews concern a single project. The answer alone is available for attribution.
    points = dict(enumerate(learning.answers(records), 1)) if follow_up else learning.window(s, records)
    context = learning.context(presented)

    def change(answer):
        revised = deepcopy(result)
        names = {r["id"] for r in revised["base"]["objects"]}
        ds = {r["id"]: r for r in revised["decisions"]}
        require(len(answer["patches"]) == len(keys) and {p["id"] for p in answer["patches"]} == keys, "逐项更新本次访谈涉及的判断，保留其余规则定义")
        for item in answer["patches"]:
            decision = ds[item["id"]]
            require(text(item["method"]) and text(item["change"]), "缺少新判断逻辑或变更理由")
            if item["id"] not in simulated:
                require(not re.search(r"模拟(?:回答|答复|访谈|专家)", item["change"] + item["method"]),
                        "这项答复来自人工记录，不能写成模拟答复。按记录的适用范围保留判断。")
            prefix = protected.get(item["id"], "")
            method = item["method"].strip()
            decision["method"] = (prefix + "\n" + method) if prefix and prefix not in method else method
            for field in ("inputs", "outputs", "depends"):
                for dep in item.get(field, []):
                    if dep not in decision[field]:
                        decision[field].append(dep)
        for item in answer.get("addFields", []):
            key = item["object"]
            require(
                key in names
                and item["key"]
                not in next(o for o in revised["base"]["objects"] if o["id"] == key)["fields"],
                "新增属性应属于已有对象且名称不能重复",
            )
            next(o for o in revised["base"]["objects"] if o["id"] == key)["fields"][item["key"]] = item[
                "spec"
            ]
        for item in answer["patches"]:
            note = revised.get("decisionNotes", {}).get("business." + item["id"])
            if "wikiNeeds" not in item and not (note and note.get("wikiNeeds")):
                continue
            require(note, "请先建立本判断的专家审阅索引")
            decision = ds[item["id"]]
            fields = {"business." + obj["id"] + "." + k for obj in revised["base"]["objects"]
                      if obj["id"] in decision["inputs"] for k, spec in obj["fields"].items()
                      if type(spec) is list and len(spec) >= 2 and spec[1] == "string"}
            needs = item.get("wikiNeeds", note.get("wikiNeeds"))
            if "wikiNeeds" in item:
                require(type(needs) is dict and set(needs) == {"terms", "fields"}, "请核对知识需求清单")
            check_needs(needs, [decision["method"]], fields, lookup=getattr(s, "wiki_terms", None))
            note["wikiNeeds"] = deepcopy(needs)
            note["reads"] = list(dict.fromkeys([*note["reads"], *needs["fields"]]))
        if contract:
            corrections.bind(revised, contract)
        if shared := ontology_share.registered(s.manifest):
            ontology_share.guard(revised["base"], shared)
        catalog(revised["base"], revised["decisions"])
        if answer.get("evolution", []) != []:
            learning.packet(learning.candidate_cards(s, revised), answer, points if "ontology" in context else {},
                            presented=presented)
        return revised

    patch = s.call(
        "distill",
        """
仅将本次 DORA 带来的可复用判断整理为待审修订。针对各个决策解释修改理由，呈现条件和例外，保留不确定性。模拟回答的内容不得升格为已验证的事实或企业规范。
simulated=false 是人工登记的答复，必须在其明确的适用范围内采用，禁止改称模拟。人工登记不等于生产审批。
如有 scopedRules，系统会将这些适用范围与规则原样写入相应 method 的开头。不要重复它们。删除冲突的旧默认和已回答的待核要求。仅将未覆盖的范围保留为待核。
新规则逻辑应自足，足以在新场景中解释不同输入为什么得到不同结果。不要泄露项目答案、站名、编号、引用位置、一次性数字及型号、客户限制。保留上游与下游联动。
depends 只追加本判断成立前必须已有结论的上游决策。与原依赖合并后不能形成循环。反馈、背景信息与结果变化后的复核写进 method。
有通用规范且必须逐字核实条款时，已有 review 的判断可在 patch 中补充或更新 wikiNeeds。
terms 只列新 method 和获准规范原文中都逐字出现、各项目均须查证的术语（每项 2 至 60 字）。只在特定取值下生效的
例外不要列为通用必查词。fields 数组只列要按本项目实际分类值核实例外的
文本型输入属性完整路径（business.对象id.属性id，可含本轮新增属性）。合计一至八项。不填历史取值或项目答案，省略沿用原清单。
只输出 {"patches":[{"id":"受访决策id","method":"完整替换的新规则逻辑，约200字","change":"本次修正与保留的分歧","inputs":["需要追加的对象id"],"outputs":["追加的受影响对象id"],"depends":["新增上游决策id"]}],
"addFields":[{"object":"已有对象id","key":"新属性英文标识","spec":["中文名","string或boolean或number或integer","单位或空串"]}],"unresolved":["仍需核实的具体事项"]}。无需追加则留空数组。
""" + learning.INSTRUCTION + "演进提案只引用所给 ontology 中的原标识，宿主会迁移本次追加依赖导致的位置变化。结构修订优先写入 evolution，避免和 addFields 重复。",
        {**context, "evolutionEvidence": points, "original": result, "interviews": plan, "answers": records,
         "scopedRules": protected},
        check=change,
    )
    if contract:
        s.put("corrections", contract)
    revised = record_learning.revisit(s, change(patch), contract)
    if patch.get("evolution"):
        learning.bind(s, "distill", patch, learning.candidate_cards(s, revised), points, presented=presented)
    return s.put("revised", revised)
