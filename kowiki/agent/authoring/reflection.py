"""A decision can question its own evidence, but cannot set the benchmark or approve a change."""

from __future__ import annotations

import re

from ...ontology import require, text
from ...sources import fingerprint
from ..decision_review import detail
from . import exercise, trial
from .session import QUERY, check_queries

INVESTIGATE = """
你是本次评测后的主动复盘人。独立审查正在使用的定义和本次作答，找到会影响交付的真实问题。
从原文和实际取证还原每个关键结论的推导，逐项核查，不要只看分数或只研究扣分项。历史做法也可能有局限。
优先设计能区分不同解释、推翻自己判断的核查。可利用下面的只读取证能力自行查证本项目的输入和可见历史原件。
只输出 {"leads":["准备核查的疑点及理由"],"queries":[...]}。可不查询，至多 16 条。没有根据时可留空。
"""

DIAGNOSE = """
完成评测复盘。基于原始定义、证据、试答、对照以及补查结果独立作出判断。核查每条线索，也可发现新问题。
交代事实、你的推断、对结论的具体影响及反例，明确哪些因果尚不能证明。逐项考虑包括数字吻合的答复。
同一原因影响多个实例请合并，证据不足不要猜或凑数。查询错误或截断不代表没有记录。
只返回 {"summary":"复盘结论","findings":[{"title":"分歧","why":"具体事实与推断","impact":"会改变什么",
"refs":["证据编号"],"kind":"ask 或 evidence 或 revise","next":"具体建议或需要补什么材料","question":""}]}。
refs 只用给定的证据编号。I 为输入，L 为逻辑，O 为结果，C 为回放范围，Q 为实际查询，V 为补查，N 为已确认纪要。
材料能够判明的修订建议用 revise。缺少某份项目事实用 evidence。存在会改变业务处理方式、须专家取舍的
分歧用 ask，主动发起 DORA，在 question 中用业务语言提出首个能区分做法的具体问题，给出情境，
只问一句并以问号结尾，不抛出内部编号、字段路径或问卷。其他类型 question 留空。按处理优先级排序。
既有纪要只在其适用范围内使用，有新反例可追问。既往复盘的描述只是线索，须独立查证，不能当成本次证据。
不得代答、评定新分数、决定发布或把观察直接写成规范。
"""


def project_evidence(source, case, key, evidence):
    """Keep the original provenance at rest. Share only this case's excerpts and common guidance."""
    groups = source.manifest.get("groups", {})
    allowed = {row["ref"] for row in source.manifest["files"]
               if groups.get(row["ref"], {}).get("case", "") in ("", case)}
    proof = evidence.get(key, {})

    def visible(rows):
        result = []
        for citation in rows:
            if citation.get("ref") and citation["ref"] not in allowed:
                continue
            if citation.get("audit"):
                # Local query ids start at one in each audit. A prior V1 is not the new V1.
                if citation.get("case") != case:
                    continue
                quote = re.sub(r"(?<![A-Za-z0-9_])[ICLOQVN]\d+(?![A-Za-z0-9_])", "〔原编号〕", citation["quote"])
                citation = {"kind": "edit", "by": "既往复盘，待独立核验", "quote": quote}
            result.append(citation)
        return result

    return {key: {**{k: {target: visible(rows) for target, rows in proof.get(k, {}).items()}
                     for k in ("inputs", "logic")},
                  "elements": [visible(rows) for rows in proof.get("elements", [])]}}


def describe(graph, key, sources):
    row = graph["decisions"][key]
    review = detail(key, row, {**graph["objects"], **graph["decisions"]}, {}, sources, {})
    return {
        "goal": row["goal"], "elements": review["elements"],
        "inputs": {f"I{i}": v for i, v in enumerate(review["inputs"], 1)},
        "logic": {f"L{i}": v for i, v in enumerate(review["logic"], 1)},
        "functions": [v for v in row["functions"] if v["kind"] != "logic"],
        "actions": row["actions"],
    }


def _check(obj, keys, prior=None):
    expected = {"summary", "findings", "recheck"} if prior else {"summary", "findings"}
    require(set(obj) == expected and text(obj["summary"]) and len(obj["summary"]) <= 2000,
            "请给出简短复盘结论")
    if prior:
        require(type(obj["recheck"]) is dict and set(obj["recheck"]) == set(prior), "请逐条复核原分歧")
        for row in obj["recheck"].values():
            require(set(row) == {"state", "why", "refs"} and row["state"] in ("supported", "remains", "open")
                    and text(row["why"]) and len(row["why"]) <= 800 and type(row["refs"]) is list
                    and row["refs"] and set(row["refs"]) <= keys, "请列出原分歧的状态、本轮依据和限制")
    rows = obj["findings"]
    require(isinstance(rows, list) and len(rows) <= 30, "请合并同源问题")
    for row in rows:
        require(set(row) - {"question"} == {"title", "why", "impact", "refs", "kind", "next"}
                and row["kind"] in ("ask", "evidence", "revise"), "请给出完整的复盘建议")
        for k, n in (("title", 150), ("why", 1400), ("impact", 650), ("next", 650)):
            require(text(row[k]) and len(row[k]) <= n, f"请简短填写 {k}")
        require(isinstance(row["refs"], list) and row["refs"] and set(row["refs"]) <= keys,
                f"请引用有效证据编号。可用 {sorted(keys)}")
        q = row.get("question", "")
        require(isinstance(q, str), "访谈问题应为一句话")
        if row["kind"] == "ask":
            require(len(q) <= 480 and q.endswith(("?", "？")) and "\n" not in q and
                    q.count("?") + q.count("？") == 1, "每个分歧只问一个简短问题")
        else:
            require(q == "", "仅需专家取舍时发起提问")


def run(session, graph, report, sources, notes, *, prior_findings=()):
    """The caller supplies a project-only input session and one completed evaluation."""
    require(not session.history and all(f["role"] == "input" for f in session.manifest["files"]),
            "复盘仅允许当前输入和显式选定的原件")
    subject = describe(graph, report["decision"], sources)
    context = {k: report[k] for k in ("element", "name", "outputs", "summary", "cases", "answers", "gaps")}
    used = {f"Q{i}": {"id": k, **v} for i, (k, v) in enumerate(report["evidence"]["queries"].items(), 1)}
    prior = {f"N{i}": {k: n[k] for k in ("answer", "simulated")} for i, n in enumerate(notes, 1)}
    data = {**context, "definition": subject, "queries": used, "notes": prior}
    overview = {**session.inputs.overview(), "exhibits": sorted({k.partition("/")[0] for k in session.examples})}

    def check_plan(obj):
        check_queries(obj["queries"], 16, required=False)
        require(isinstance(obj["leads"], list) and all(text(item) for item in obj["leads"]), "请简述补查理由")

    plan = session.call("audit-plan", INVESTIGATE + QUERY, {**data, **overview}, check=check_plan)
    rows = trial.query_batch(session, "audit", plan["queries"], exhibits=tuple(session.examples))
    session.put("audit-facts", rows)
    valid = {k: v for k, v in rows.items() if "error" not in v}
    facts = {f"V{i}": {"id": k, **v} for i, (k, v) in enumerate(exercise.visible_facts(valid).items(), 1)}
    keys = set().union(subject["inputs"], subject["logic"], used, facts, prior, report["outputs"], report["answers"])
    failed = {k: v["error"] for k, v in rows.items() if "error" in v}
    # Only after planning and evidence collection. Never feed old issues into the independent trial.
    prior_issues = {f"P{i}": {k: v[k] for k in ("title", "impact", "question") if k in v}
                    for i, v in enumerate(prior_findings, 1)}
    instruction = DIAGNOSE
    if prior_issues:
        instruction += """
这是修订后的复测。priorIssues 是原复盘提出的待证问题，不能当成本次事实。另在顶层返回
"recheck":{"P1":{"state":"supported 或 remains 或 open","why":"本轮表现、依据和局限","refs":["本轮证据编号"]}}。
逐一覆盖原问题。仅当本轮取证和作答能直接证明改善时用 supported。问题仍可观察用 remains。
条件变化、没有作答或不足以验证用 open。修订说明本身不能证明效果，不能决定关闭问题。
"""
        data["priorIssues"] = prior_issues
    response = session.call("audit-findings", instruction, {
        **data, **overview, "leads": plan["leads"], "verified": facts, "failed": failed,
    }, check=lambda obj: _check(obj, keys, prior_issues))
    for key in session.accepted:
        session.verified_turn(key)
    record = {
        **response, "report": fingerprint(report), "agent": report["agent"], "baseline": report["baseline"],
        "definition": subject, "notes": prior, "queries": used, "plan": plan, "verified": facts,
        "failed": failed, "receipts": session.accepted, "approved": False,
    }
    if prior_issues:
        record["priorIssues"] = prior_issues
    return {**record, "digest": fingerprint(record)}
