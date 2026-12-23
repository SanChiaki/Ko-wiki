"""Try making a deliverable while there is still no ontology. Contrast *after* the attempt."""

from ...ontology import require, text
from .session import QUERY, validated_sources


def requirements(s):
    return [
        {"id": f"need-{i}", "title": r["title"], "acceptance": r["acceptance"]}
        for i, r in enumerate(s.get("turns/discover")["requirements"], 1)
    ]


def compact_results(data, count=12):
    def small(value):
        if "error" in value:
            return value
        return {
            "purpose": value["purpose"],
            "sql": value["sql"],
            "columns": value["columns"],
            "rows": value["rows"][:count],
            "truncated": not value["complete"] or len(value["rows"]) > count,
        }

    return {k: small(v) for k, v in data.items()}


def query_batch(s, tag, queries):
    require(isinstance(queries, list) and len(queries) <= 80, "一次最多 80 条查询，请分主题试做")
    outcome = {}
    for i in range(0, len(queries), 25):
        group = s.inputs.run(queries[i : i + 25])
        require(not set(group) & set(outcome), "查询 id 重复")
        outcome.update(group)
    for generation in range(1, 3):
        broken = {k: v for k, v in outcome.items() if v.get("error")}
        if not broken:
            break
        s.put(tag + "-failed-" + str(generation), broken)

        def check(fix, broken=broken):
            require({row["id"] for row in fix["queries"]} <= broken.keys(), "只能修复失败查询，保持原 id")

        fix = s.call(
            tag + "-repair-" + str(generation),
            QUERY
            + """
只修复提供的失败查询。保持 id 与口径，保持简洁。SQLite 不区分大小写，公共表表达式别名不要与任何表名重复。
禁止访问元数据、写入或扩展。将冗长的 UNION 合并为简洁的分类统计。不能修复可省略。只输出 {"queries":[...]}。""",
            {"failed": broken, "tables": s.inputs.profile},
            check=check,
        )
        if not fix["queries"]:
            break
        outcome.update(s.inputs.run(fix["queries"]))
    return outcome


def read_queries(s, prefix, context):
    def check(obj):
        require(
            isinstance(obj["queries"], list) and 0 < len(obj["queries"]) <= 80, "请先给出 5 到 12 条主要查询"
        )

    first = s.call(
        prefix + "-queries",
        QUERY
        + """
你是出稿人，无法访问历史原答。为交付选择可复算的真实事实。先独立设计查询，优先找出范围及版本冲突、覆盖差异、同一标识跨表细节、分别会改变结果的具体组合及反例。
同主题中若需交付多种情况，须能追到同一个案的原始数量和明细，不只列孤立统计。对于重复记录以含义、端点、用途等实际维度分组，禁止每表随便抽一行拼合。
只输出 {"queries":[...]}，查询可使用 SELECT 分组、JOIN 和 WITH，注意用单引号包值，用表别名消除同名列。""",
        {"tables": s.inputs.profile, "assignment": context},
        check=check,
    )
    results = query_batch(s, prefix, first["queries"])
    require(any(v.get("rows") for v in results.values()), "没有成功读取任何输入")
    return s.put(prefix + "-facts", results)


def attempt(s):
    needs = requirements(s)
    results = read_queries(s, "trial", needs)

    def check(answer):
        ids = {r["id"] for r in needs}
        require(ids <= {r["id"] for r in answer["sections"]}, "须逐项试做全部需求")
        for row in answer["sections"] + answer["examples"]:
            require(
                text(row["draft"])
                and text(row["scope"])
                and isinstance(row["queries"], list)
                and set(row["queries"]) <= results.keys(),
                "有结果缺失，queries 只使用查询 id",
            )
        require(isinstance(answer["limits"], list), "需标明不确定性")

    return s.call(
        "trial",
        """
还没有任何本体。请先试做业务交付的第一稿。只采用这些输入，按要求逐项给出实际初稿而非大纲。区别拟议和已核实，保留不能从输入确定的结论。
对反复出现的组合，从多个可追溯范围选出会产生不同处理的实例，每个实例内容要完整，写出支持结果的数量、关系、依据和待确认项。
只输出 {"sections":[{"id":"need-1","scope":"范围","draft":"具体结论及理由","queries":["查询id"]}],
"examples":[{"scope":"对象标识、实例范围","draft":"基于同一实例的综合试做","queries":[]}],"limits":["具体受阻原因"]}。
""",
        {
            "requirements": needs,
            "facts": compact_results({k: v for k, v in results.items() if "error" not in v}, 12),
        },
        check=check,
    )


def compare(s):
    def check(obj):
        obj["rejectedSources"] = validated_sources(s, obj["contrasts"])
        for r in obj["contrasts"]:
            require(text(r["difference"]), "须写明差异")
        require(obj["contrasts"] and isinstance(obj["queries"], list), "需提供差异")
        require(len(obj["queries"]) <= 25, "请选取最具区分度的 5 到 10 条查询")

    obj = s.call(
        "compare",
        QUERY
        + """
评审第一次试做。只比较业务含义。对照历史交付，找出遗漏的组合、不同条件下的方案、相同前提不同输出、单位口径冲突、证据缺口、文档自身的冲突及可能的错误。
尝试推翻最有诱惑力的简单解释。逐一检查重复出现的案例，不要把看似吻合的历史结果当作正确性证明。自主设计不超过 8 条额外查询区分解释，寻找同一对象的跨表反证与局部明细。没有证据时保留分歧。
只输出 {"contrasts":[{"difference":"差异、竞争解释和影响","sources":["给定原始位置键"],"next":"能否自行解决、需补数据或咨询专家"}],"queries":[...]}。""",
        {
            "tables": s.inputs.profile,
            "materials": s.history,
            "trial": s.get("turns/trial"),
            "investigation": compact_results(s.get("research"), 6),
            "trialEvidence": compact_results(s.get("trial-facts"), 5),
        },
        check=check,
    )
    return s.put("counterexamples", query_batch(s, "contrast", obj["queries"]))
