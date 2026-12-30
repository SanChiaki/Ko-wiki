"""Contrast recurrent exhibits separately so a long document cannot crowd out short counterexamples."""

from collections import Counter, defaultdict

from ...ontology import require, text
from ...sources import compact
from . import parallel, unit_learning, vision
from .session import DECISION_STUDY, QUERY, encode
from .trial import query_batch


def groups(history):
    """Exact Jaccard join. Only pairs sharing a prefix token can reach the threshold."""
    diagrams = {}
    counts = Counter()
    for key, value in history.items():
        if "/slide:" not in key:
            continue
        normalized = compact(value).casefold()
        if len(normalized) >= 75:
            tokens = {normalized[i:i+3] for i in range(len(normalized)-2)}
            counts.update(tokens)
            diagrams[key] = tokens
    parent = {key:key for key in diagrams}

    def find(key):
        while parent[key] != key:
            parent[key] = parent[parent[key]]
            key = parent[key]
        return key

    postings = defaultdict(list)
    for key, x in diagrams.items():
        # Prefix filtering in a common ordering cannot discard a qualifying pair:
        # intersection must have at least ceil(0.43 * max(size)) common tokens.
        width = len(x) - (43 * len(x) + 99) // 100 + 1
        prefix = sorted(x, key=lambda word:(counts[word], word))[:width]
        matches = dict.fromkeys(k for token in prefix for k in postings[token])
        for other in matches:
            y = diagrams[other]
            if find(key) == find(other) or 100*min(len(x),len(y)) < 43*max(len(x),len(y)):
                continue
            common = len(x & y)
            if 100*common >= 43*(len(x)+len(y)-common):
                parent[find(key)] = find(other)
        for token in prefix:
            postings[token].append(key)
    clusters = defaultdict(list)
    for key in diagrams:
        clusters[find(key)].append(key)
    for keys in clusters.values():
        if len(keys) >= 2:
            yield keys


def batches(history):
    """Keep complete cases together. Balance batch sizes to avoid a one-page tail."""
    for group in groups(history):
        count = (len(group) + 11) // 12
        for i in range(count):
            yield group[i*len(group)//count:(i+1)*len(group)//count]


def investigate(s):
    history = s.examples
    per_page = defaultdict(list)
    for row in vision.observations(s.visual, ("history",)):
        ref = row["source"].partition("/")[0]
        per_page[ref + "/" + row["where"]].append(row)

    def compare(job):
        n, group = job
        pages = unit_learning.group_pages(s, group)
        diagrams = unit_learning.sketches(pages)
        images = [row for page in group for row in per_page.get(page, ())]
        request = ""
        if diagrams:
            request = (
                "\n同时在同一个 JSON 对象中增加 unit 字段，作为交付说明草案。"
                "另附本组全部页面的布局 sketches。若无法提炼可重复结构，unit 填 null。"
                + unit_learning.INSTRUCTION
            )

        def check(o, group=group):
            require(
                len(o["cases"]) == len(group) and {r["key"] for r in o["cases"]} == set(group),
                "请逐页对齐组内实际位置",
            )
            require(
                text(o["pattern"]) and text(o["contract"]) and len(o["queries"]) <= 4,
                "请说明共性，查询限制四条",
            )
            for label in ("distinguish", "together"):
                require(
                    isinstance(o.get(label, []), list)
                    and all(text(v) and len(v) <= 90 for v in o.get(label, [])),
                    "用通用短语描述分组条件和须共同核实的内容",
                )
            for case in o["cases"]:
                require(text(case["when"]) and text(case["then"]), "保留每页条件与结果")

        tag = "family-" + str(n)
        observations = s.call(
            tag,
            QUERY
            + """
这组历史材料的表达相似。请把每页当成完整实例，逐页对照同一范围内输入条件、各项动作、数量和上下游变化。
presentation 的 xyText 为原页文字片段的横坐标、纵坐标、原文。用位置恢复同一行或同一区域的逻辑，不能把图元接近当作物理连接的证据。contract 要说明用什么图文对照、逐项列出哪些类别、哪些结果应共用一个依据。不要把页码与原件页数当要求。从差异自己归纳哪些维度需要共同区分，哪些输出一变，其他结果也随之变；举出能推翻简单规则的反例。内容雷同或标题条件相同但结论不同也要查。历史件可能出错。
输出 {"pattern":"这一组交付了什么","cases":[{"key":"给定原始位置键","when":"本例条件或前提","then":"本例结果，保留关键差异与数量"}],
"exceptions":["具体反例或矛盾及待核的依据，注明材料位置"],
"distinguish":["从多个实例反推出用来区分组合的原子条件名，尤其是标题中变化的维度，逐一列出，不含历史具体取值"],
"together":["要在同一实例中一起交付的分项或图文关系，保留数量、去向、动作和例外等语义，不含历史具体结论"],
"contract":"跨项目复用的交付方法。说明如何从输入中找出所有需分别处理的组合，同一范围必须一起说明哪些项以及为何联动。禁止复制历史答案、具体数字、地名、型号及页码。","queries":[...]}。
只需最多 4 条简洁查询。主动查询能复核同一实例关键条件的联合明细，优先提供可追溯的主键及原始行号。不得为了复现结果任意对齐，不要用聚合值编造实例。"""
            + request + ("\n" + vision.NOTE if images else ""),
            {
                "exhibits": {k: history[k] for k in group},
                "presentation": s.layouts(group),
                **({"visualReadings": images} if images else {}),
                **({"sketches": diagrams} if diagrams else {}),
                **s.inputs.overview(),
            },
            check=check,
        )
        outcome = query_batch(s, tag, observations["queries"], exhibits=group)
        s.put(tag + "-facts", outcome)
        # Keep evidence and unconfirmed output requirements out of the released ontology.
        record = {k: v for k, v in observations.items() if k not in ("queries", "unit")}
        proposal = None
        if pages and observations.get("unit"):
            try:
                calibrated = unit_learning.propose(observations["unit"], pages)
            except ValueError as exc:
                # A malformed optional draft must not invalidate the evidence comparison.
                calibrated = {"error": str(exc)[:220]}
            proposal = {"group": n, "total": len(group), **calibrated}
        return record, proposal

    s.progress("families")
    results = parallel.ordered(compare, enumerate(batches(history), 1),
                               progress=lambda n:s.progress("families", n))
    s.put("delivery-examples", [item for _, item in results if item])
    return s.put("families", [record for record, _ in results])


def delivery_guidance(family):
    """Only the transferable guidance is included in a candidate, never its examples."""
    lines = [family["contract"]]
    if family.get("distinguish"):
        lines.append(
            "区分重复交付单元时，按本次适用的以下条件组合核对，不能用总量代替组成。"
            + "、".join(family["distinguish"])
        )
    if family.get("together"):
        lines.append(
            "同一实例需要联动核对的内容包括" + "、".join(family["together"]) + "。不适用或缺失时注明。"
        )
    return "\n".join(lines)


def reconcile(s):
    """Ask for changes tied to evidence, without any default decisions, outputs or example fields."""
    from .trial import compact_results

    s.progress("reconcile")
    original = s.get("initial")
    history = s.citable
    batch, checks, used, step = [], [], 0, 0
    for n, family in enumerate(s.get("families"), 1):
        facts = compact_results(s.get(f"family-{n}-facts"), 4)
        content = [history[row["key"]] for row in family["cases"]]
        amount = len(encode([family, facts, content]).encode())
        if batch and used + amount > 220_000:
            original = _reconcile(s, original, history, batch, checks, step)
            batch, checks, used, step = [], [], 0, step + 1
        batch.append(family)
        checks.append(facts)
        used += amount
    if batch:
        original = _reconcile(s, original, history, batch, checks, step)
    return s.put("contrasted", original)


def _reconcile(s, original, history, families, checks, step):
    from copy import deepcopy

    from ..evidence import extract
    from . import ontology_share
    from .induction import catalog

    shared = ontology_share.registered(s.manifest)
    review = s.manifest.get("decisionStudy") == DECISION_STUDY
    fields = """
逐项核对同一范围内经常同时出现的分项数量、总量、条件和业务结论。已有决策只记录笼统建议、缺少可分别核验的分项时，
为原决策补足必要的独立结果字段，由原决策直接给出。实际观测和前提字段可补在相关的输入对象上。
当同一行同时给出了总量、多个不同处置的分量，须能逐项核验各分量，不能用“状态”或中间缺口代替最终数量。
检查其上游输入是否明确区分目标、现有观测、经核实可用的量以及限制条件。如果缺字段，补在对应的业务对象上，
不要只写进说明文字。相邻的不同业务要素需能分别追溯。修订 method 时明确对应的读写口径及无法判断的条件。
数值要用 integer 或 number 并标明单位。补字段只新增，不生成原件取值，不要加入项目特定分类。
在顶层另加 "addFields":[{"owner":"已有决策或对象的id","key":"新属性英文标识","spec":["中文名","类型","单位或空串"]}]，无变化填 []。
""" if review else ""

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
        if review:
            owners = {**objs, **index}
            for item in answer.get("addFields", []):
                props = owners[item["owner"]]["fields"]
                require(item["key"] not in props, "补充字段不应替换已有定义")
                props[item["key"]] = item["spec"]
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
        if shared:
            ontology_share.guard(b["base"], shared)
        catalog(b["base"], b["decisions"])
        b["guidance"] = "\n".join(
            x.strip()
            for v in [b["guidance"]] + [delivery_guidance(f) for f in families]
            for x in v.splitlines()
            if x.strip()
        )
        return b

    updated = s.study(
        "reconcile" if step == 0 else f"reconcile-{step+1}",
        """
逐组检查重复交付案例的条件、结果和反例，找出现有定义没有办法解释或无法同时交付的重要差异。用业务语言做必要的增量修正。
判断动作与记录分开。如果对象名称像判断过程，只有在它确为可追踪的实例时，将其明确成结果记录并说明边界。保留真正的物理对象。若一种独立的权衡有自己的依据和后果且尚未覆盖，补为决策；已覆盖的只修改原判断逻辑。说明怎样从输入推到结果，如何计算；区分必要与充分条件，不能根据相关性硬推。不要把所有分支塞进一个总括决策。
对象、属性、规则中禁止放历史数量、具体组合、型号、客户、项目、页码、表号或站名。只在证据中保留原文。原文引用用给定材料位置键与逐字连续的极短原文。新增项用原候选格式，已有修改只能用给定 id。不足时留待访谈。精简输出。
只输出 {"records":[{"id":"需澄清的已有记录对象id","label":"结果记录中文名","description":"稳定含义"}],"objects":[新增必要对象，结构同 candidate.base.objects],"relations":[["对象id","关系名","对象id"]],
"changes":[{"id":"原决策id","reason":"补齐什么","method":"替换后的完整规则逻辑","inputs":["仅新增的对象id"],"outputs":["仅新增的对象id"],"depends":["新增的前置决策id"],"evidence":[{"source":"给定位置键","quote":"连续极短原文"}]}],
"add":[新增决策，结构严格同candidate.decisions，fields、functions、actions 允许为空字典或数组，每项 evidence 必填],"unknown":["关键反例还有哪些解释未排除"]}。无变化的数组留空。""" + fields
        + (ontology_share.KEEP + "、".join(shared["objects"]) if shared else ""),
        {
            "candidate": original,
            "comparisons": families,
            "materials": {
                case["key"]: history[case["key"]] for family in families for case in family["cases"]
            },
            "checks": checks,
        },
        check=apply,
    )
    return apply(updated)
