"""Run a candidate from the approved projection and *only* the work order's input tables."""

from __future__ import annotations

import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ... import learning, sources
from ...ontology import require, text
from .. import model
from .induction import methods
from .session import QUERY, Session, save
from .trial import compact_results, query_batch


def inputs_only(path, goal, inputs, *, invoke=None):
    """Create a different Ko-wiki project so neither references nor history are reachable."""
    path = Path(path)
    if not (path / "intake.json").exists():
        learning.init(path, "delivery", goal)
        src = sources.Sources(path)
        files = []
        for n, (name, raw) in enumerate(inputs, 1):
            ext = Path(name).suffix.lower()
            require(ext in (".xlsx", ".csv"), "出稿仅接受新的表格输入")
            sources.inspect_package(raw, ext)
            files.append({**src._register(lambda raw=raw: raw, ext, f"in{n}@1", "input"), "name": name})
        save(path / "intake.json", {"goal": goal, "files": files, "hold": [], "preset": 0})
    session = Session(path, invoke=invoke)
    require(
        session.goal == goal
        and len(session.manifest["files"]) == len(inputs)
        and all(
            f["role"] == "input" and name == f["name"] and session.source.blob(f["ref"])[1] == raw
            for f, (name, raw) in zip(session.manifest["files"], inputs, strict=True)
        ),
        "请使用新的独立出稿目录，不可混入历史资料或替换输入",
    )
    return session


def replay(source, version):
    ctx = source.get("context-" + version)
    current = learning.select(source.path, candidate=version).context()
    require(
        {k: v for k, v in ctx.items() if k != "methods"}
        == {k: v for k, v in current.items() if k != "methods"},
        "候选已发生变化",
    )
    files = [
        (d["name"], source.source.blob(d["ref"])[1]) for d in source.manifest["files"] if d["role"] == "input"
    ]
    clean = inputs_only(source.path / "runs" / version, source.goal, files, invoke=source.invoke)
    p = model.empty("candidate", "试做")
    p["modules"] = ctx["ontology"]
    p["methods"] = ctx["methods"]
    p["guidance"] = ctx["guidance"]
    p["selection"] = ctx["selection"]
    p["questions"] = {
        "business." + k: {**v, **({"object": "business." + v["object"]} if "object" in v else {})}
        for k, v in ctx["questions"].items()
    }
    candidate = source.get(version)
    expected = methods(candidate, version)
    combined = "\n\n".join(
        [candidate["guidance"]] + [m["title"] + "\n" + m["body"] for m in expected.values()]
    )
    require(
        combined == current["guidance"]
        and expected == p["methods"]
        and all(
            current["ontology"]["business"]["objects"][m["id"].removesuffix("-method")].get("role")
            == "decision"
            and current["ontology"]["business"]["objects"][m["id"].removesuffix("-method")]["label"]
            == m["title"]
            for m in expected.values()
        ),
        "方法不属于这次候选",
    )
    p["guidance"] = candidate["guidance"]
    model.separate_decisions(p)
    return clean, p


def project(p):
    graph, agent = model.definition_views(p)
    return {
        "objects": {
            k: {
                "label": o["label"],
                "identity": o.get("identity"),
                "properties": {f: v.get("label", f) for f, v in o["properties"].items()},
            }
            for k, o in graph["objects"].items()
        },
        "relations": [[v["from"], v.get("label", v["name"]), v["to"]] for v in graph["links"].values()],
        "decisions": {
            k: {
                "label": d["label"],
                "goal": d.get("description", ""),
                "inputs": [
                    e["to"] for e in agent["dependencies"].values() if e["from"] == k and e["role"] == "input"
                ],
                "outputs": [
                    e["to"]
                    for e in agent["dependencies"].values()
                    if e["from"] == k and e["role"] == "output"
                ],
                "methods": [a["body"] for a in graph["methods"].values() if k in a.get("decisions", [])],
                "functions": [graph["functions"][f]["statement"] for f in d.get("functions", [])],
                "actions": [graph["actions"][a]["does"] for a in d.get("actions", [])],
            }
            for k, d in agent["decisions"].items()
        },
        "requirements": {k: v for k, v in agent["questions"].items() if not v.get("decisionRef")},
        "guidance": p["guidance"],
    }


def survey(s, brief):
    require(all(f["role"] == "input" for f in s.manifest["files"]), "出稿工程必须与学习资料隔离")

    def check(r):
        require(1 <= len(r["queries"]) <= 18, "请给出不超过 12 条简洁的关键查询")
        for job in r["queries"]:
            require(
                text(job["purpose"])
                and text(job["sql"])
                and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,39}", job["id"]),
                "检查查询 id",
            )
        require(len({j["id"] for j in r["queries"]}) == len(r["queries"]), "查询标识必须唯一")
        for k, v in r["match"].items():
            require(v in s.inputs.profile[k]["columns"], "按表名和列字母给出关联方案")

    plan = s.call(
        "survey",
        QUERY
        + """
仅用本次输入与候选定义执行任务。输出 {"queries":[...],"match":{"表号":"列字母"}}。match 只是格式举例，自主决定哪些表应按什么列做实体对齐。
严格控制在 8 至 12 条紧凑查询，按业务材料选择。对需要分别处理的案例，必须查询同一对象的多个条件、现状与目标、有关联的资源和前后关系。
优先写一条综合明细 SELECT 给出全套核心维度。保留主键、_row 及分组计数等。真实组合较多时用 ROW_NUMBER 分组代表抽样并覆盖主要分叉，不要用聚合掩盖少数情形。
再单独查询各表范围、数据版本和例外。避免 SELECT * 及超宽结果，避免别名与表名同名。不得把未查证的数字写死。""",
        {"tables": s.inputs.profile, "definition": brief},
        check=check,
    )
    out = query_batch(s, "survey", plan["queries"])
    valid = {k: v for k, v in out.items() if not v.get("error")}
    require(any(v["rows"] for v in valid.values()), "缺少有效的数据证据，需要重新试做")
    s.put("facts", out)
    return valid


def keyed(inputs, match):
    from openpyxl.utils import column_index_from_string

    index = {}
    for key, letter in match.items():
        pos = column_index_from_string(letter) - 1
        for i, r in enumerate(inputs.tables[key][1:], 2):
            if pos < len(r) and r[pos] is not None and str(r[pos]).strip():
                index.setdefault(str(r[pos]), {}).setdefault(key, []).append(i)
    return index


def scope_details(inputs, index, key):
    """Exact same-key records, with source rows, including the other sides of one-to-many joins."""
    result = {}
    for table, nums in index.get(key, {}).items():
        rows = inputs.tables[table]
        result[table] = {
            "count": len(nums),
            "rows": {
                str(n): {sources.column(i + 1): v for i, v in enumerate(rows[n - 1]) if v is not None}
                for n in nums[:30]
            },
        }
    return result


def outline(s, brief, facts):
    from .cases import propose

    match = s.get("turns/survey")["match"]
    keys = keyed(s.inputs, match)
    pool = propose(s, brief, keys, match)
    choices = {v["entity"] for v in pool.get("pool", [])}

    def check(result):
        require(text(result["title"]) and 1 <= len(result["pages"]) <= 40, "页数不合理")
        cases = [p for p in result["pages"] if p["type"] == "case"]
        if pool:
            require(
                len({str(p["entity"]) for p in cases} & choices) >= min(4, pool["suggested"]),
                "请从共同明细中选出足够的独立案例，每个案例必须使用池中的真实标识",
            )
        for page in result["pages"]:
            require(
                text(page["topic"]) and text(page["goal"]) and text(page["section"]),
                "每页须有业务主题、目标和章节",
            )
            require(page["type"] in ("analysis", "case"), "页面类型无效")
            require(page["queries"] and set(page["queries"]) <= facts.keys(), "只可引用有效查询 id")
            require(set(page["decisions"]) <= brief["decisions"].keys(), "按提供的完整决策 id 关联")
            if choices and page["type"] == "case":
                require(str(page["entity"]) in choices, "请从池中选择有联合明细的案例")
            require(not page["entity"] or str(page["entity"]) in keys, "实体标识必须是输入的真实关联键或留空")

    answer = s.call(
        "outline",
        """
你正在用当前输入创建完整的技术交付稿。先规划各页，后续将按你给出的每页范围调取全部同一实体资料。覆盖所有交付要求与关键决策。让目录由实际业务决定。不同条件会改变业务结论的组合要分别形成有代表性的完整案例，少数反例也要交代。
如果提供 joint.pool，请按 joint.dimensions 逐列解释 features。这里全部是输入表同一标识的真实取值，coverage 指关联表数，overlap 指选定核心表中的覆盖数，# 为行数。共同覆盖不保证记录正确。请在这个池里选择有区分度且有代表性的完整组合，优先覆盖不同的主要条件和不同配量，不能只挑数据缺失和边界；若有足够实例，至少选取四个，尽量按建议数量。补充字段用表名标出；空白和错误值在候选池统一显示为空，须在最终明细核对原值。不要将缺失当作完整案例。每个 case 限池内一条真实主键，注明现状、目标、要联动的判断，体现几个案例之间的差异。不要用无标识假设页代替。没有池时按实际证据选择，可不出个案。analysis 页通常不填实体。
queries 一律填写 evidence 中出现的有效查询 id，不可用表代号。实体 case 后续单独给同一标识原始明细。避免照抄标识当标题。
只输出 {"title":"短标题","subtitle":"评审范围","pages":[{"section":"短章节名","topic":"本页主题","goal":"具体交付内容，不猜数字","type":"analysis或case","entity":"可查证的实体主键或空串","queries":["最相关的查询id"],"decisions":["涉及的完整决策id"]}]}。
请简洁，正文一般用 12 到 25 页，按任务复杂性选择，不要写封面、目录或致谢页。""",
        {"definition": brief, "evidence": compact_results(facts, 30), "joint": pool},
        check=check,
    )
    return answer


def compose(s, brief, facts, plan, *, workers=2):
    index = keyed(s.inputs, s.get("turns/survey")["match"])
    pages = plan["pages"]

    def chunk(start):
        assigned = {str(j + 1): pages[j] for j in range(start, min(start + 4, len(pages)))}
        subjects = {str(page["entity"]) for page in assigned.values() if page["entity"]}
        selections = sorted({q for page in assigned.values() for q in page["queries"]})
        detail = {k: scope_details(s.inputs, index, k) for k in sorted(subjects)}

        def check(d):
            require(set(d["pages"]) == assigned.keys(), "请按分配的编号完成全部页面")
            for number, pg in d["pages"].items():
                require(
                    text(pg["title"]) and text(pg["summary"]) and 1 <= len(pg["rows"]) <= 12, "主题或行数异常"
                )
                require(text(pg["scope"]), "逐页写清范围")
                for r in pg["rows"]:
                    require(
                        all(text(r[k]) for k in ("label", "result", "why"))
                        and r["state"] in ("fact", "proposal", "pending"),
                        "结果或状态无效",
                    )
                    require(
                        isinstance(r["queries"], list) and set(r["queries"]) <= set(selections),
                        "只能引用本批查询 " + ", ".join(selections),
                    )
                    require(
                        r["queries"]
                        or assigned[number]["entity"]
                        or (r["decision"] and r["state"] != "fact"),
                        f"第 {number} 页 {r['label']} 需要原始明细、查询或建议依据，事实须有数据",
                    )
                    require(not r["decision"] or r["decision"] in brief["decisions"], "关联决策 id 必须完整")
                    require(
                        len(r["label"]) <= 16 and len(r["result"]) <= 68 and len(r["why"]) <= 84,
                        "压缩长句。列名至多16字，结论68字，依据84字",
                    )
                require(len(pg.get("connections", [])) <= 3, "每页最多三组关联")
                for line in pg.get("connections", []):
                    require(
                        isinstance(line, list)
                        and len(line) == 3
                        and all(text(x) and len(x) <= 34 for x in line),
                        "连接关系用三个短文本，各不超过34字",
                    )

        data = {
            "definition": brief,
            "pages": assigned,
            "facts": compact_results({k: v for k, v in facts.items() if k in selections}, 25),
            "tables": s.inputs.profile,
            "sameKey": detail,
        }
        d = s.call(
            f"write-{start + 1}",
            """
逐页完成分配的业务交付。只根据本次数据、所给通用定义和业务方法，不知道的不要猜。
优先核对 sameKey 同一实体原始明细，行号为 Excel 实际行号。按原始表头与用途区分不同数量。缺少关键参数时给清楚的条件分支及各自影响；不要把条件估算写成实测。
每个案例都要从同一主体的上游现状和目标配置开始，一次交代关键领域，避免只围绕标题中的一个差异写孤立分析。按业务方法把需要的总量、现有量、符合条件的量、补足量和用途分清，出现无法定论时，尽量用已知量给出条件计算，注明假设。不能将行数直接等同合格数量。
案例必须是一整套同范围可执行的评审方案，同一实体的条件、现状、目标、各相关动作、物料数量、前后依赖与连接结果应当放在一起，重要联动不要丢。若前提不满足给备选，列明须补何证。区分未记录、零值和不适用。
每页一般 4 至 8 行，有必要可到 12 行。压缩语句供投影。写给方案评审人，不讲生成过程，不要出现 SQL、查询名、表代号、文件名或内部决策 id。注意用词自然，避免口号。标题至多 26 字，无句号。summary 一句提炼结论或条件，最多 56 字。
输出 {"pages":{"分配的页编号":{"title":"业务标题","scope":"条件或对象标识","summary":"一句结论","rows":[{"label":"项目名至多12字","result":"结论及数量，尽量24字内","why":"依据、条件或风险，尽量36字内","state":"fact或proposal或pending","decision":"完整决策id或空串","queries":["依据的查询id"]}],"connections":[["起点","关系或数量","终点"]]}}}。
可追溯的判断必须关联完整决策id。直接输入才是 fact；建议为 proposal；证据缺失影响结论用 pending。只有存在连接关系时填写 connections，最多三条，须说明假设。禁止输出占位符。""",
            data,
            check=check,
        )
        return [d["pages"][key] for key in assigned]

    with ThreadPoolExecutor(max_workers=max(1, min(workers, 3))) as pool:
        result = [row for part in pool.map(chunk, range(0, len(pages), 4)) for row in part]
    return s.put("content", {"title": plan["title"], "subtitle": plan["subtitle"], "pages": result})


def produce(s, p, *, scope=""):
    brief = project(p)
    if scope:
        brief["request"] = scope
    s.put("brief", brief)
    facts = survey(s, brief)
    plan = outline(s, brief, facts)
    return compose(s, brief, facts, plan)
