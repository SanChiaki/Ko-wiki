"""DORA sessions are scoped revisions, never approvals or new production rules."""

from copy import deepcopy

from ...ontology import require, text
from ...sources import fingerprint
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

    def check(resp):
        used = set()
        for index, row in enumerate(resp["sessions"], 1):
            key = row["decision"]
            if s.pilot_feedback and (key in used or key not in known):
                issue = "重复使用" if key in used else "未找到"
                raise ValueError(f"访谈第 {index} 项{issue}判断 {key!r}。请核对 candidate.decisions 中的 id。"
                                 "每个判断只提一个分歧，自行选择仍需请教的问题。")
            require(
                key in known - used and text(row["case"]) and text(row["impact"]),
                "访谈须对应已有且不重复的判断",
            )
            fields(row)
            used.add(key)

    return s.study(
        "interview",
        """
你负责向专家请教。请先核对历史差异、第一次试做与反证查询。能从数据复算的自己解决；某个现场缺值列为补证。
只对多个解释仍成立、重大取舍或适用边界不明且实质影响结果的决策发起 DORA。优先问具体反例和牵动多个下游的关键冲突。
如果对同一案例有两套都能解释原稿的算法，追问能把它们区分开的反例，确认结果按什么对象和口径验收、哪些要保留为可复算字段。优先对照实例组中相同条件导致不同输出的问题，除非尚无此类反例。不要让统计口径问题挤掉实际业务分歧。
最多推荐四个优先访谈的决策。没有必要时留空。每项只提出一个需要弄清的分歧，追问留给实际交流。
输出 {"sessions":[{"decision":"候选决策id","case":"两个具体证据之间的分歧或反例，写出所在位置和初步假设","impact":"不同答案影响什么","focus":"一条最可能改变行动的具体疑问"}],"pending":["应该补取而不是请专家编造的数据"]}。
""",
        {"candidate": initial, "history": s.examples, **evidence_context(s), **extra},
        check=check,
    )


def record(s, key, dim, reply, *, simulated, by, origin=None):
    plan = s.get("turns/interview")
    row = next((x for x in plan["sessions"] if x["decision"] == key), None)
    require(
        row and (dim == NOTE or dim in fields(row)) and text(reply) and len(reply) <= 4000 and text(by),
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
            "by": by,
            "plan": fingerprint(plan),
            **({"origin": origin} if origin else {}),
        }
    )
    return s.put("responses", entries)


def refine(s):
    plan = s.get("turns/interview")
    result = deepcopy(baseline(s))
    result["requirements"] = requirements(s)
    if not plan["sessions"]:
        return s.put("revised", result)
    records = s.get("responses")
    keys = {i["decision"] for i in plan["sessions"]}
    for row in plan["sessions"]:
        require(recorded(row, records, plan) == fields(row), "尚有访谈未回答")
    result["simulated"] = any(r["simulated"] for r in records)

    def change(answer):
        revised = deepcopy(result)
        names = {r["id"] for r in revised["base"]["objects"]}
        ds = {r["id"]: r for r in revised["decisions"]}
        require({p["id"] for p in answer["patches"]} == keys, "逐项更新本次访谈涉及的判断，保留其余规则定义")
        for item in answer["patches"]:
            decision = ds[item["id"]]
            require(text(item["method"]) and text(item["change"]), "缺少新判断逻辑或变更理由")
            decision["method"] = item["method"]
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
        catalog(revised["base"], revised["decisions"])
        return revised

    patch = s.call(
        "distill",
        """
仅将本次 DORA 带来的可复用判断整理为待审修订。针对各个决策解释修改理由，呈现条件和例外，保留不确定性。模拟回答的内容不得升格为已验证的事实或企业规范。
新规则逻辑应自足，足以在新场景中解释不同输入为什么得到不同结果。不要泄露项目答案、站名、编号、引用位置、一次性数字及型号、客户限制。保留上游与下游联动。
depends 只追加本判断成立前必须已有结论的上游决策。与原依赖合并后不能形成循环。反馈、背景信息与结果变化后的复核写进 method。
只输出 {"patches":[{"id":"受访决策id","method":"完整替换的新规则逻辑，约200字","change":"本次修正与保留的分歧","inputs":["需要追加的对象id"],"outputs":["追加的受影响对象id"],"depends":["新增上游决策id"]}],
"addFields":[{"object":"已有对象id","key":"新属性英文标识","spec":["中文名","string或boolean或number或integer","单位或空串"]}],"unresolved":["仍需核实的具体事项"]}。无需追加则留空数组。
""",
        {"original": result, "interviews": plan, "answers": records},
        check=change,
    )
    return s.put("revised", change(patch))
