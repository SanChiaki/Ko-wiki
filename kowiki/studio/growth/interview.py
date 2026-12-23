"""DORA sessions are scoped revisions, never approvals or new production rules."""

from copy import deepcopy

from ...ontology import require, text
from ...sources import fingerprint
from .induction import catalog, evidence_context
from .trial import requirements

DIMENSIONS = "DORA"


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
        for row in resp["sessions"]:
            require(
                row["decision"] in known - used and text(row["case"]) and text(row["impact"]),
                "访谈须对应已有且不重复的判断",
            )
            require(all(text(row["questions"][k]) for k in DIMENSIONS), "D、O、R、A 各需一句问题")
            used.add(row["decision"])

    return s.call(
        "interview",
        """
你负责向专家请教。请先核对历史差异、第一次试做与反证查询。能从数据复算的自己解决；某个现场缺值列为补证。
只对多个解释仍成立、重大取舍或适用边界不明且实质影响结果的决策发起 DORA。优先问具体反例和牵动多个下游的关键冲突。
优先对照实例组中相同条件导致不同输出的问题，除非尚无此类反例。不要让统计口径问题挤掉实际业务分歧。
每次只谈一个决策，最多四个高价值访谈；没有必要时留空。对每个判断给出已有假设及四个可逐一请专家校正的简短问题。
输出 {"sessions":[{"decision":"候选决策id","case":"两个具体证据之间的分歧或反例，写出所在位置和初步假设","impact":"不同答案影响什么","questions":{"D":"要做什么决定","O":"需要哪些证据，范围如何","R":"依据、取舍、反例和例外","A":"影响哪些输出及待核操作"}}],"pending":["应该补取而不是请专家编造的数据"]}。
""",
        {"candidate": initial, "history": s.history, **evidence_context(s), **extra},
        check=check,
    )


def record(s, key, dim, reply, *, simulated, by):
    plan = s.get("turns/interview")
    row = next((x for x in plan["sessions"] if x["decision"] == key), None)
    require(
        row and dim in list(DIMENSIONS) and text(reply) and len(reply) <= 4000 and text(by),
        "请核对访谈、维度和答复",
    )
    entries = s.get("responses") if (s.path / "responses.json").exists() else []
    previous = [r["field"] for r in entries if r["decision"] == key]
    require(
        len(previous) < 4 and dim == DIMENSIONS[len(previous)], "请按 D、O、R、A 顺序校正，每一项只答一次"
    )
    entries.append(
        {
            "decision": key,
            "field": dim,
            "question": row["questions"][dim],
            "answer": reply.strip(),
            "simulated": simulated,
            "by": by,
            "plan": fingerprint(plan),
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
    for k in keys:
        group = [r for r in records if r["decision"] == k and r["plan"] == fingerprint(plan)]
        require([r["field"] for r in group] == list(DIMENSIONS), "尚有访谈未回答")
    result["simulated"] = any(r["simulated"] for r in records)

    def change(answer):
        revised = deepcopy(result)
        names = {r["id"] for r in revised["base"]["objects"]}
        ds = {r["id"]: r for r in revised["decisions"]}
        require({p["id"] for p in answer["patches"]} == keys, "逐项更新本次访谈涉及的判断，保留其余函数定义")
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
新函数逻辑应自足，足以在新场景中解释不同输入为什么得到不同结果。不要泄露项目答案、站名、编号、引用位置、一次性数字及型号、客户限制。保留上游与下游联动。
只输出 {"patches":[{"id":"受访决策id","method":"完整替换的新函数逻辑，约200字","change":"本次修正与保留的分歧","inputs":["需要追加的对象id"],"outputs":["追加的受影响对象id"],"depends":["新增上游决策id"]}],
"addFields":[{"object":"已有对象id","key":"新属性英文标识","spec":["中文名","string或boolean或number或integer","单位或空串"]}],"unresolved":["仍需核实的具体事项"]}。无需追加则留空数组。
""",
        {"original": result, "interviews": plan, "answers": records},
        check=change,
    )
    return s.put("revised", change(patch))
