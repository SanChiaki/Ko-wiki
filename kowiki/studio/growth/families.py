"""Contrast recurrent exhibits separately so a long document cannot crowd out short counterexamples."""

from itertools import combinations

from ...ontology import require, text
from ...sources import compact
from .session import QUERY
from .trial import query_batch


def groups(history):
    diagrams = {}
    for key, value in history.items():
        if "/slide:" not in key:
            continue
        normalized = compact(value).casefold()[:8000]
        if len(normalized) >= 75:
            diagrams[key] = {normalized[i : i + 3] for i in range(len(normalized) - 2)}
    require(len(diagrams) <= 500, "请将历史演示文稿按业务主题拆分")
    clusters = {k: {k} for k in diagrams}
    for a, b in combinations(diagrams, 2):
        x, y = diagrams[a], diagrams[b]
        if clusters[a] is clusters[b] or len(x & y) / len(x | y) < 0.43:
            continue
        together = clusters[a] | clusters[b]
        for key in together:
            clusters[key] = together
    seen = set()
    for key in diagrams:
        if key not in seen and len(clusters[key]) >= 2:
            seen.update(clusters[key])
            yield [k for k in diagrams if k in clusters[key]]


def investigate(s):
    history = s.history
    records = []
    for n, group in enumerate(groups(history), 1):

        def check(o, group=group):
            require(
                len(o["cases"]) == len(group) and {r["key"] for r in o["cases"]} == set(group),
                "请逐页对齐组内实际位置",
            )
            require(
                text(o["pattern"]) and text(o["contract"]) and len(o["queries"]) <= 4,
                "请说明共性，查询限制四条",
            )
            for case in o["cases"]:
                require(text(case["when"]) and text(case["then"]), "保留每页条件与结果")

        tag = "family-" + str(n)
        observations = s.call(
            tag,
            QUERY
            + """
这组历史材料的表达相似。请把每页当成完整实例，逐页对照同一范围内输入条件、各项动作、数量和上下游变化。
从差异自己归纳哪些维度需要共同区分，哪些输出一变，其他结果也随之变；举出能推翻简单规则的反例。内容雷同或标题条件相同但结论不同也要查。历史件可能出错。
输出 {"pattern":"这一组交付了什么","cases":[{"key":"给定原始位置键","when":"本例条件或前提","then":"本例结果，保留关键差异与数量"}],
"exceptions":["具体反例或矛盾及待核的依据，注明材料位置"],"contract":"跨项目复用的交付方法。说明如何从输入中找出所有需分别处理的组合，同一范围必须一起说明哪些项以及为何联动。禁止复制历史答案、具体数字、地名、型号及页码。","queries":[...]}。
只需最多 4 条简洁查询。主动查询能复核同一实例关键条件的联合明细，优先提供可追溯的主键及原始行号。不得为了复现结果任意对齐，不要用聚合值编造实例。""",
            {"exhibits": {k: history[k] for k in group}, "tables": s.inputs.profile},
            check=check,
        )
        outcome = query_batch(s, tag, observations["queries"])
        s.put(tag + "-facts", outcome)
        records.append({k: v for k, v in observations.items() if k != "queries"})
    return s.put("families", records)


def reconcile(s):
    """Ask for changes tied to evidence, without any default decisions, outputs or example fields."""
    from copy import deepcopy

    from .evidence import extract
    from .induction import catalog
    from .trial import compact_results

    original = s.get("initial")
    families = s.get("families")
    if not families:
        return s.put("contrasted", original)
    history = s.history

    def apply(answer):
        b = deepcopy(original)
        index = {d["id"]: d for d in b["decisions"]}
        objs = {o["id"]: o for o in b["base"]["objects"]}
        for item in answer["records"]:
            require(text(item["label"]) and text(item["description"]), "记录须有明确含义")
            target = objs[item["id"]]
            target.update(label=item["label"], description=item["description"])
        b["base"]["objects"].extend(answer["objects"])
        b["base"]["relations"].extend(answer["relations"])
        for patch in answer["changes"]:
            d = index[patch["id"]]
            require(text(patch["reason"]) and text(patch["method"]), "说明对照后为什么改变判断")
            d["method"] = patch["method"]
            for k in ("inputs", "outputs", "depends"):
                d[k] = list(dict.fromkeys([*d[k], *patch.get(k, [])]))
            for ev in patch.get("evidence", []):
                if ev not in d["evidence"]:
                    d["evidence"].append(ev)
        b["decisions"].extend(answer["add"])
        for d in b["decisions"]:
            require(d["evidence"], "新增决策须可追溯")
            for ev in d["evidence"]:
                extract(history, ev["source"], ev["quote"])
        catalog(b["base"], b["decisions"])
        b["guidance"] = "\n".join(
            x.strip()
            for v in [b["guidance"]] + [f["contract"] for f in families]
            for x in v.splitlines()
            if x.strip()
        )
        return b

    updated = s.call(
        "reconcile",
        """
逐组检查重复交付案例的条件、结果和反例，找出现有定义没有办法解释或无法同时交付的重要差异。用业务语言做必要的增量修正。
判断动作与记录分开。如果对象名称像判断过程，只有在它确为可追踪的实例时，将其明确成结果记录并说明边界。保留真正的物理对象。若一种独立的权衡有自己的依据和后果且尚未覆盖，补为决策；已覆盖的只修改原判断逻辑。说明怎样从输入推到结果，如何计算；区分必要与充分条件，不能根据相关性硬推。不要把所有分支塞进一个总括决策。
对象类型、属性、函数中禁止放历史数量、具体组合、型号、客户、项目、页码、表号或站名。只在证据中保留原文。原文引用用给定材料位置键与逐字连续的极短原文。新增项用原候选格式，已有修改只能用给定 id。不足时留待访谈。精简输出。
只输出 {"records":[{"id":"需澄清的已有记录对象id","label":"结果记录中文名","description":"稳定含义"}],"objects":[新增必要对象，结构同 candidate.base.objects],"relations":[["对象id","关系名","对象id"]],
"changes":[{"id":"原决策id","reason":"补齐什么","method":"替换后的完整函数逻辑","inputs":["仅新增的对象id"],"outputs":["仅新增的对象id"],"depends":["新增的前置决策id"],"evidence":[{"source":"给定位置键","quote":"连续极短原文"}]}],
"add":[新增决策，结构严格同candidate.decisions，fields、functions、actions 允许为空字典或数组，每项 evidence 必填],"unknown":["关键反例还有哪些解释未排除"]}。无变化的数组留空。""",
        {
            "candidate": original,
            "comparisons": families,
            "materials": {
                case["key"]: history[case["key"]] for family in families for case in family["cases"]
            },
            "checks": [compact_results(s.get(f"family-{n}-facts"), 4) for n in range(1, len(families) + 1)],
        },
        check=apply,
    )
    return s.put("contrasted", apply(updated))
