"""Run an isolated post-freeze probe. The assessment key never enters this API."""

from ...ontology import require, text
from ...sources import fingerprint
from .author import keyed, project, scope_details


def context(s, p):
    require(all(d["role"] == "input" for d in s.manifest["files"]), "独立探针只接收出稿输入")
    return project(p, s)


def sample(s, p, match, identity):
    """An evaluator supplies a subject ID, not the hidden outputs or their order."""
    brief = context(s, p)
    scope = scope_details(s.inputs, keyed(s.inputs, match), identity)
    require(scope, "输入中没有要求复核的实例")

    def check(r):
        require(text(r["title"]) and text(r["condition"]) and r["items"], "实例须有条件和结论")
        for item in r["items"]:
            require(
                all(text(item[k]) for k in ("label", "result", "basis", "ifChanged"))
                and item["state"] in ("fact", "proposal", "pending"),
                "逐项区分事实、条件建议和待核",
            )
            require(set(item["decisions"]) <= brief["decisions"].keys(), "检查决策 id")
            for addr in item["sources"]:
                require(
                    addr["table"] in scope and str(addr["row"]) in scope[addr["table"]]["rows"],
                    "来源必须是本次提供的同一实例明细行",
                )
        for line in r["connections"]:
            require(
                line["phase"] in ("before", "after") and all(text(line[k]) for k in ("from", "to", "via")),
                "请标明前后关联",
            )

    data = {
        "definition": brief,
        "subject": identity,
        "source": scope,
        "tables": {
            t: {
                "name": s.inputs.profile[t]["sheet"],
                "headers": {k: v[0] for k, v in s.inputs.profile[t]["columns"].items()},
            }
            for t in scope
        },
    }
    return s.call(
        "sample-" + fingerprint([match, identity])[:12],
        """
受托为给定一个实例提供可直接评审的完整典型场景方案。自主决定影响结果的维度和需要一起说明的内容，不要泛讲流程或编造缺项。
请用出稿输入的同一标识明细、定义和函数逻辑，列出依据、现状、目标、变更、具体数量和条件例外；不确定时给出有依据的分支，指出缺什么证据及变化后有什么影响。若有连接或依赖，请区分前后关系。回答精炼。
只输出 {"title":"场景名","condition":"案例适用前提","items":[{"label":"项目","result":"结果与数量","state":"fact或proposal或pending","basis":"依据","ifChanged":"例外或补证","decisions":["完整决策id"],"sources":[{"table":"表号","row":原始行号}]}],"connections":[{"phase":"before或after","from":"起点","via":"条件和关系","to":"终点"}]}。""",
        data,
        check=check,
    )


def variations(s, p, inputs):
    """Synthetic counterfactuals are never candidate sources or independent project evidence."""
    brief = context(s, p)
    require(
        isinstance(inputs, dict) and 0 < len(inputs) <= 16 and all(text(v) for v in inputs.values()),
        "请提供对照情形",
    )

    def check(answer):
        require(set(answer["results"]) == inputs.keys(), "请逐个回答，不可合并")
        for row in answer["results"].values():
            require(
                text(row["reason"])
                and text(row["conclusion"])
                and row["certainty"] in ("confirmed", "conditional", "unknown"),
                "请说明结论和适用条件",
            )
            require(set(row["decisions"]) <= brief["decisions"].keys(), "检查决策 id")

    return s.call(
        "variants-" + fingerprint(inputs)[:12],
        """
用所给候选判断逻辑逐一处理假设变更，说明哪些结论会变化，哪些不会，缺什么会影响计算。各例独立，不能把一例取值带入其他例；只用各例给出的事实与定义。
只输出 {"results":{"例子编号":{"conclusion":"直接回答问题，能计算时列出具体结果","reason":"依据、取舍和影响","decisions":["使用的完整决策id"],"certainty":"confirmed或conditional或unknown"}}}。""",
        {"definition": brief, "scenarios": inputs},
        check=check,
    )
