"""Run a candidate from the approved projection and *only* the work order's evidence."""

from __future__ import annotations

import json
from pathlib import Path

from .. import learning, registry, sources
from ..agent.authoring.induction import methods
from ..agent.authoring.session import QUERY, Session, check_queries, save, staging
from ..agent.authoring.trial import compact_results, query_batch
from ..agent.projection import project
from ..ontology import require, text
from ..workspace import model
from . import briefing, planning


def inputs_only(path, goal, inputs, *, invoke=None):
    """Create a different Ko-wiki project so neither references nor history are reachable."""
    path = Path(path)
    if not (path / "intake.json").exists():
        with staging(path) as dest:
            learning.init(dest, "delivery", goal)
            src = sources.Sources(dest)
            files = []
            for n, (name, raw) in enumerate(inputs, 1):
                ext = Path(name).suffix.lower()
                require(ext in sources.FORMATS, "请选择支持的项目资料格式")
                sources.inspect_package(raw, ext)
                files.append({**src._register(lambda raw=raw: raw, ext, f"in{n}@1", "input"), "name": name})
            save(dest / "intake.json", {"goal": goal, "files": files, "hold": [], "preset": 0})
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


def replay(source, version, *, case=None, files=None, preferences=None, run_id=None, completed=False):
    ctx = source.get("context-" + version)
    current = learning.select(source.path, candidate=version).context()
    require(
        {k: v for k, v in ctx.items() if k != "methods"}
        == {k: v for k, v in current.items() if k != "methods"},
        "候选已发生变化",
    )
    groups = source.manifest.get("groups", {})
    inputs = [d for d in source.manifest["files"] if d["role"] == "input"]
    cases = {groups.get(d["ref"], {}).get("case") for d in inputs}
    root = source.path / "runs" / version
    if files is None and len(cases) > 1:
        require(case in cases, "请选择一个历史项目试做")
        root = root / sources.fingerprint([case])
        inputs = [d for d in inputs if groups[d["ref"]]["case"] == case]
    alternate = files is not None
    if not alternate:
        files = [(d["name"], source.source.blob(d["ref"])[1]) for d in inputs]
    require(files, "请提供本次出稿所需的项目资料")
    if alternate or preferences or run_id:
        snapshots = [(name, registry.digest(raw)) for name, raw in files]
        blocked = {d["sha256"] for d in source.manifest["files"] if d["role"] != "input"}
        if (preferences or {}).get("reference"):
            blocked.add(preferences["reference"]["source"])
        require(not any(sha in blocked for _, sha in snapshots), "历史交付、通用参考或样式稿不能当成本次事实")
        root = root / "deliveries" / sources.fingerprint([ctx["selection"], snapshots, preferences, run_id])
    if completed:
        require(
            (root / "project.json").is_file() and (root / "output-review.json").is_file(),
            "未找到这组设置的完整试做。请使用与 replay 相同的运行名、输入、请求、格式和样式",
        )
    clean = inputs_only(root, source.goal, files, invoke=source.invoke)
    from ..builder.materials import input_signature

    # The default historical replay needs the same template exclusion list as
    # replacement inputs. Only hashes cross into the delivery project.
    private = [
        {"sha": d["sha256"], **input_signature(source.source.get(d["ref"])[1])}
        for d in source.manifest["files"]
        if d["role"] != "input"
    ]
    if guard := (preferences or {}).get("reference", {}).get("guard"):
        private.append(guard)
    briefing.isolated(clean.source, private)
    p = model.empty("candidate", "试做")
    if private:
        p["deliveryGuards"] = private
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
        "判断逻辑不属于这次候选",
    )
    p["guidance"] = candidate["guidance"]
    model.separate_decisions(p)
    return clean, p


def survey(s, brief):
    require(all(f["role"] == "input" for f in s.manifest["files"]), "出稿工程必须与学习资料隔离")

    from . import scope

    def check(r):
        check_queries(r["queries"], 80)
        scope.audit_registers(r.get("registers", []))
        require(
            not {j["id"] for j in r.get("registers", [])}.intersection(q["id"] for q in r["queries"]),
            "逐项清单与其他查询请使用不同 id",
        )
        require(isinstance(r["match"], dict), "match 请按表号和标识列填写")
        for k, v in r["match"].items():
            require(v in s.inputs.profile[k]["columns"], "按表号和列字母给出关联方案")

    overlaps = s.put("identityCandidates", scope.identities(s.inputs))
    plan = s.call(
        "survey",
        QUERY
        + """
仅用本次输入与候选定义执行任务。输出 {"queries":[...],"match":{"表号":"列字母"},"identityReason":"选择依据、竞争解释、还需核实的边界","registers":[]}。按内容决定读表、检索文档、回看原文或联合取证。有明确文档依据时可直接读取，无需编造表格。match 表示可按同一主体对齐的列，可留空。只写实际表号、列字母。
identities 是只按值相交的可能关联，供发现别名、多对多和范围差异。若两列都像标识，核对交集、多重性、相关属性和业务含义，在统计中同时保留可改变结论的备选口径。不要把匹配成功当纳入范围。涉及总量、分组和排除状态时，分别校验全量与可核子集，按主体先核算再汇总，标注未纳入原因。按材料选择少量必要查询，涉及案例时找同一主体的多个条件、现状与目标、上下游记录与例外。
有明细表时优先查询联合维度及分组计数，保留主键与 _row。考虑 intent 的业务成果。多行明细中区分记录数量与符合某种用途、连接或状态条件的数量。避免 SELECT * 和超宽结果，必要时用 ROW_NUMBER 分组抽样。字符数字与真实数值不能直接混算。
仅在交付明确要求逐项清单或有 register 级要求时创建 registers。每个条目形如 {"id":"独立于查询的英文短名","purpose":"核对目的","title":"清单名","condition":"适用条件和未核状态","scope":"业务总体范围","key":"唯一标识列的输出名","sql":"完整 SELECT","population":"可选，另查纳入范围的单列 SELECT，返回同一组唯一标识","needs":["对应的交付要求id"]}。给出有意义的列名，保留标识、证据、状态及不能核定的空值。基于实际业务范围全量取数，禁止按准备上稿的示例截取，范围不确定只给带条件的可核子集。没有依据则留空并在正文说明。
""",
        {**s.inputs.overview(), "definition": brief, "identities": overlaps},
        check=check,
    )
    out = query_batch(s, "survey", plan["queries"])
    scope.registers(s, plan, out, needs=brief.get("intent", {}).get("needs", {}))
    valid = {k: v for k, v in out.items() if not v.get("error")}
    if not any(v["rows"] for v in valid.values()) and s.inputs.documents:
        # An unsuccessful search is not evidence of absence. Reopen a real location if possible.
        jobs = [
            {
                "id": "sourcePreview" + str(n),
                "purpose": "核实当前文档的内容与适用范围",
                "ref": ref,
                "location": doc["preview"][0]["location"],
            }
            for n, (ref, doc) in enumerate(s.inputs.documents.items())
            if doc["preview"]
        ]
        if jobs:
            more = query_batch(s, "input-preview", jobs[:25])
            valid.update({k: v for k, v in more.items() if not v.get("error")})
            out.update(more)
    require(
        any(v["rows"] for v in valid.values()),
        "暂无可核对的输入证据。请检查查询范围，图片或扫描件需补充文字或原生图表。",
    )
    s.put("facts", out)
    return valid


def collect(s, tag, instruction, data, check, facts, *, rounds=2):
    """Let the author reopen an input or test an alternative before committing an answer.

    Return additional results separately to the caller. Each set has isolated IDs
    so simultaneous sections cannot overwrite a source or another writer's proof.
    """
    extra = {}
    for i in range(rounds + 1):

        def validate(reply, last=i == rounds):
            if not last and "readMore" in reply:
                check_queries(reply["readMore"], 12)
                require(
                    not {j["id"] for j in reply["readMore"]}.intersection(facts.keys() | extra.keys()),
                    "请使用新的查询名",
                )
                return
            check(reply, extra)

        prompt = instruction
        if i < rounds:
            prompt += (
                """
如确需回看原件、补算或查反例，可暂不出稿，只输出 {"readMore":[新的查询]}。宿主会只读核实后交回补充依据；已有足够信息请直接完成。
"""
                + QUERY
            )
        payload = {**data, **({"additionalEvidence": compact_results(extra, 24)} if extra else {})}
        answer = s.call(tag if not i else f"{tag}-read-{i}", prompt, payload, check=validate)
        if "readMore" not in answer or i == rounds:
            if i:
                s.put("turns/" + tag, answer)
            return answer, extra
        batch = query_batch(s, f"{tag}-extra-{i + 1}", answer["readMore"])
        extra.update({k: v for k, v in batch.items() if not v.get("error")})
        data = {**data, "failed": {k: v.get("error") for k, v in batch.items() if v.get("error")}}
    raise ValueError("请复核输入资料")


def keyed(inputs, match):
    from openpyxl.utils import column_index_from_string

    index = {}
    for key, letter in match.items():
        pos = column_index_from_string(letter) - 1
        for i, r in enumerate(inputs.tables[key][1:], 2):
            if pos < len(r) and r[pos] is not None and str(r[pos]).strip():
                index.setdefault(str(r[pos]).strip(), {}).setdefault(key, []).append(i)
    return index


def scope_details(inputs, index, key):
    """Exact same-key records. Distinguish a bounded display from missing evidence."""
    result = {}
    for table, nums in index.get(key, {}).items():
        source = inputs.tables[table]
        shown = {}
        budget = 32768
        for n in nums[:96]:
            row = {sources.column(i + 1): v for i, v in enumerate(source[n - 1]) if v is not None}
            budget -= len(json.dumps(row, ensure_ascii=False).encode("utf8"))
            if budget < 0 and shown:
                break
            shown[str(n)] = row
        info = {"count": len(nums), "rows": shown}
        if len(shown) < len(nums):
            info.update(
                truncated=True,
                shown=len(shown),
                omitted=len(nums) - len(shown),
                note="count 是数据库查到的实际总行数。因上下文长度仅展示部分明细。未展示的行真实存在，不能解释为缺行、源表矛盾或用样本外推总量。",
            )
        result[table] = info
    return result


def outline(s, brief, facts):
    from .cases import propose

    match = s.get("turns/survey")["match"]
    keys = keyed(s.inputs, match)
    pool = propose(s, brief, keys, match)
    choices = {v["entity"] for v in pool.get("pool", [])}

    def check(result, more):
        require(
            text(result["title"]) and text(result["subtitle"]) and 1 <= len(result["pages"]) <= 160,
            "请给出标题、范围和可呈现的篇章",
        )
        briefing.formats(result.get("formats", []))
        require(
            isinstance(result.get("work", []), list) and len(result.get("work", [])) <= 160,
            "逐项清单请用全量查询",
        )
        for unit in result.get("work", []):
            require(
                set(unit["decisions"]) <= brief["decisions"].keys()
                and (not unit.get("entity") or str(unit["entity"]) in keys),
                "工作范围必须能追到输入对象和适用决策",
            )
        valid = facts.keys() | more.keys()
        require(isinstance(result["pages"], list), "请提供按顺序排列的内容单元")
        for page in result["pages"]:
            require(
                text(page["topic"]) and text(page["goal"]) and text(page["section"]),
                "每页须有业务主题、目标和章节",
            )
            require(page["type"] in ("analysis", "case"), "页面类型无效")
            page["entity"] = str(page.get("entity") or "")
            page.setdefault("decisions", [])
            page.setdefault("queries", [])
            require(
                isinstance(page["queries"], list) and set(page["queries"]) <= valid,
                "只可引用已读的有效查询 id",
            )
            require(page["queries"] or page["entity"] or page["decisions"], "请注明取证依据或待核的判断")
            require(set(page["decisions"]) <= brief["decisions"].keys(), "按提供的完整决策 id 关联")
            if choices and page["type"] == "case":
                require(
                    str(page["entity"]) in choices
                    or (page["entity"] in keys and page["queries"] and text(page.get("reason"))),
                    "可选择候选外的真实主键，但须填写 reason 说明选例理由，引用本次已读查询",
                )
            require(
                isinstance(page.get("needs", []), list)
                and set(page.get("needs", [])) <= brief["intent"]["needs"].keys(),
                "按 intent.needs 的原始 id 说明本单元对应的交付要求",
            )
            require(not page["entity"] or str(page["entity"]) in keys, "实体标识必须是输入的真实关联键或留空")

    registers = s.get("registers")
    answer, extra = collect(
        s,
        "outline",
        """
你正在用当前输入和本次交付要求创作。先规划各页。选择适合读者的表达与文件组合，并用 work 标明独立于篇幅、须实际核实的对象与决定。整批清单在 registers 另算，不得用代表案例的合计替代。若有不可覆盖的总体或要求，需报告缺口。后续将按给定范围调取同一主体资料。覆盖所有交付要求与关键决策。让目录由实际业务决定。不同条件会改变业务结论的组合要分别形成有代表性的完整案例，少数反例也要交代。
以 intent.needs 中的业务成果为检查项，优先使用能解释来源、用途和上下游影响的实际组合。每例应列出实际需要的全部决策。
带 compareTo 的维度只是另一来源的同名观测，用于寻找反例，不能根据列名直接判定等价或用它覆盖原列。若提供 joint.criteria，它给出了从函数逻辑中独立核实的选例条件。优先组合 primary 的不同取值。joint.groups 是有实际来源的主要组合示例，count 是观察到的标识数，entity 是可查明细的代表。尽量覆盖不同主要组合，尤其是同类有不同组成的分支，不重复选同一组合而遗漏另一组。若无法覆盖，请在相关页目标中说明未核范围，不能推断其做法。
如果提供 joint.pool，请按 joint.dimensions 逐列解释 features。这里全部是输入表同一标识的真实取值，coverage 指关联表数，overlap 指选定核心表中的覆盖数，# 为行数。共同覆盖不保证记录正确。请在这个池里选择有区分度且有代表性的完整组合，优先覆盖不同的主要条件和不同配量，不能只挑数据缺失和边界；以资料中的不同组合和读者需要决定个案数量。覆盖出现在实际明细中的主要分支；数量相同但构成、环境不同的情况也可能改变方案，不宜合并。补充字段用表名标出；空白和错误值在候选池统一显示为空，须在最终明细核对原值。不要将缺失当作完整案例。每个 case 使用一条真实主键，如实际证据或用户要求给出池外主键，可写 reason 和支撑查询后使用，注明现状、目标、要联动的判断，体现几个案例之间的差异。不要用无标识假设页代替。没有池时按实际证据选择，可不出个案。analysis 页通常不填实体。
queries 一律填写 evidence 中出现的有效查询 id，不可用表代号。实体 case 后续单独给同一标识原始明细。避免照抄标识当标题。
只输出 {"title":"短标题","subtitle":"交付范围","formats":["pptx 或 docx 或 xlsx，可组合"],"status":"适合受众的稿件名","boundary":"适用范围和未决限制","work":[{"entity":"需单独核实的输入主键，整体用空串","decisions":["完整决策id"]}],"pages":[{"section":"短章节名","topic":"本页主题","goal":"具体交付内容，不猜数字","type":"analysis或case","entity":"可查证的实体主键或空串","needs":["本单元所回应的完整交付要求id"],"queries":["最相关的查询id"],"decisions":["涉及的完整决策id"]}]}。
不要为凑篇幅、历史页数或排版臆造分项。按业务与受众决定内容多少和顺序，案例的处置、条件、前后图可以在同一页。适合并列的内容可合并，一页放不下才续页。封面由宿主生成。文件格式遵守用户点名的要求，未点名才自行选择；每个 page 表示一个完整的交付单元，可同时成为文稿小节或表格。""",
        {
            "definition": brief,
            "evidence": compact_results(facts, 30),
            "joint": pool,
            "registers": [
                {k: v for k, v in x.items() if k not in ("rows", "query")} for x in registers["items"]
            ],
            "gaps": registers["gaps"],
            **s.inputs.overview(),
        },
        check,
        facts,
    )
    if pool:
        from .cases import include_choices

        include_choices(s, keys, pool, answer)
    if extra:
        facts.update(extra)
        s.put("facts", {**s.get("facts"), **extra})
    return answer


def compose(s, brief, facts, plan, *, workers=2):
    from .writing import compose as write

    return write(s, brief, facts, plan, workers=workers)


def produce(s, p, *, scope="", preferences=None):
    brief = project(p, s)
    preferences = preferences or {}
    if scope:
        brief["request"] = scope
    if preferences:
        brief["delivery"] = briefing.direction(preferences)
    brief["intent"] = planning.intent(s, brief)
    s.put("brief", brief)
    facts = survey(s, brief)
    planning.sample_mappings(s, s.get("turns/survey")["match"], brief["intent"])
    plan = outline(s, brief, facts)
    from . import execution

    execution.run(s, p, brief, facts, plan)
    p["deliveryPlan"] = s.put("deliveryPlan", briefing.describe(s, plan, preferences))
    p["deliveryCoverage"] = s.get("workScopes")
    return compose(s, brief, facts, plan)
