"""One materialized judgment per scope and decision. A sentence isn't a new business fact."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

from ..agent.authoring.trial import compact_results
from ..ontology import require, text
from ..sources import fingerprint
from . import judgments, planning


def aggregate(s, brief, facts, active):
    """Project-level judgements are scoped to real query results, never to a sampled entity."""

    def check(answer):
        require(set(answer["results"]) == set(active), "各项目级决策须恰好回答一次")
        for name, row in answer["results"].items():
            require(
                row["status"] in ("conditional", "unknown", "outside", "fact")
                and all(text(row[k]) for k in ("outcome", "effect", "premises")),
                name + " 缺少范围、条件或影响",
            )
            require(
                isinstance(row["queries"], list)
                and set(row["queries"]) <= facts.keys()
                and (row["status"] != "fact" or row["queries"]),
                "事实必须引用有效查询",
            )
            for op in row["checks"]:
                judgments.arithmetic(op)

    result = s.call(
        "project-judgments",
        """
对项目级要求逐项形成可复用的判断。只使用实际输入的查询结果，按 dependencies 先后处理，明确来源口径和覆盖范围。查询截取不能推算全量。不能从示例外推总体。政策与许可缺失时输出 unknown 或 conditional，不能作无条件承诺。决定发生在具体实例时写出项目约束，不把个别情况推广。复查上游、单位、分母和主要矛盾。
输出 {"results":{"每个完整决策id":{"outcome":"简明结论或待核条件","premises":"前提及边界","effect":"对交付的影响","status":"fact或conditional或unknown或outside","queries":["有效查询id"],"checks":[{"a":数,"b":数,"op":"+或-或*或min或max","value":结果,"meaning":"核算含义","unit":"单位"}]}}}。只给能严格复算的计算，其他 checks 留空。""",
        {
            "decisions": {k: brief["decisions"][k] for k in active},
            "dependencies": active,
            **getattr(s, "field_hints", {}),
            "scope": brief.get("request", "本次项目输入"),
            "facts": compact_results(facts, 20),
            "guidance": brief["guidance"],
        },
        check=check,
    )
    return [
        {
            "decision": k,
            "cells": [],
            **{
                name: result["results"][k][name]
                for name in ("checks", "premises", "status", "outcome", "effect", "queries")
            },
        }
        for k in active
    ]


def key(scope, decision):
    return "judgment" + fingerprint([scope, decision])[:20]


def sample_warnings(s, match, scope):
    """A partial table is never sufficient for an unconditional entity-wide claim."""
    from .author import keyed, scope_details

    if not scope:
        return []
    detail = scope_details(s.inputs, keyed(s.inputs, match), scope)
    return [
        f"{k} 同一标识共 {v['count']} 行，模型仅见 {v['shown']} 行。其余为未展示明细，须核对完整范围"
        for k, v in detail.items()
        if v.get("truncated")
    ]


def _evaluate(s, p, brief, scope, requested, match, snapshot, facts):
    active, cycles = planning.order(brief["decisions"], requested)
    if not active:
        return []
    if not scope:
        rows = aggregate(s, brief, facts, active)
    else:
        initial = judgments.resolve(s, p, scope, match, active=active)
        checked = judgments.verify(s, match, scope, initial)
        rows = judgments.reconcile(s, p, match, scope, checked)
    partial = sample_warnings(s, match, scope)
    answer = {r["decision"]: r for r in rows}
    recorded = {}
    for name in active:
        spec = brief["decisions"][name]
        value = deepcopy(answer[name])
        needs = spec["depends"]
        warnings = list(partial)
        if name in cycles:
            warnings.append("上游判断存在循环，不能据此确认下游结果")
        uncertain = [
            v for v in needs if recorded.get(v, {}).get("status") in (None, "conditional", "unknown")
        ]
        if uncertain:
            warnings.append("存在未确认的上游判断")
        if (
            value["status"] == "fact"
            and not any(c.get("value", c.get("quote")) is not None for c in value["cells"])
            and scope
        ):
            warnings.append("所引单元格均缺值")
        if warnings and value["status"] not in ("unknown", "outside"):
            value.update(
                sourceStatus=value["status"],
                status="unknown" if name in cycles else "conditional",
            )
        ref = key(scope, name)
        recorded[name] = dict(
            value,
            id=ref,
            entity=scope,
            title=spec["label"],
            warnings=warnings,
            snapshot=snapshot,
            depends=needs,
            inputs=spec["inputs"],
            outputs=spec["outputs"],
            parents=[
                key(scope, t) for t in needs if t in recorded and t not in cycles and name not in cycles
            ],
            methodRefs=spec["methodRefs"],
            approved=False,
        )
    return list(recorded.values())


def case_book(s, p, scope, match, *, requested=None):
    """Use the same scoped checks for an isolated case without replacing the full trial."""
    from .author import project

    require(text(scope), "请指定非空实例标识")
    brief = project(p, s)
    if requested is None:
        requested = brief["decisions"]
    sources = {d["ref"]: d["sha256"] for d in s.manifest["files"]}
    snapshot = fingerprint([sources, match])
    rows = _evaluate(s, p, brief, scope, requested, match, snapshot, {})
    return {row["id"]: row for row in rows}


def run(s, p, brief, facts, plan, *, workers=2):
    from .scope import snapshot

    allocated = snapshot(s, plan, brief.get("intent", {}).get("needs", {}))
    selected = {o["entity"]: o["decisions"] for o in allocated["scopes"]}
    match = s.get("turns/survey")["match"]
    mapper = s.get("mappingReview")

    def evaluate(pair):
        scope, requested = pair
        return _evaluate(s, p, brief, scope, requested, match, mapper["snapshot"], facts)

    with ThreadPoolExecutor(max_workers=1 if s.hosted else max(1, min(workers, 3))) as pool:
        rows = [v for group in pool.map(evaluate, selected.items()) for v in group]
    require(len(rows) == len({q["id"] for q in rows}), "判断标识冲突")
    return s.put("decisionBook", {r["id"]: r for r in rows})


def context(book, subjects):
    """Use the same immutable judgment in every section for that scope."""
    return [
        {k: r[k] for k in ("entity", "decision", "status", "outcome", "premises", "effect", "warnings")}
        for r in book.values()
        if r["entity"] in subjects or not r["entity"]
    ]


def apply_state(row, scope, book):
    if not row.get("decision"):
        return
    j = key(scope, row["decision"])
    require(j in book, "该范围没有对应的判断记录，选择本页允许的决策或清空决策 id")
    choice = book[j]
    row["judgment"] = j
    if choice["status"] in ("unknown", "outside"):
        row["state"] = "pending"
    elif choice["status"] == "conditional" and row["state"] == "fact":
        row["state"] = "proposal"


def attach(p, book, query_ids):
    for k, r in book.items():
        require(k == key(r["entity"], r["decision"]) and r["approved"] is False, "判断记录失效")
        ev = [
            {
                **c,
                "location": c.get("location") or c["sheet"] + "!" + c["address"],
                "sha": p["docs"][c["ref"]]["sha"],
                "name": p["docs"][c["ref"]]["name"],
            }
            for c in r["cells"]
        ]
        p["records"][k] = {
            "label": r["title"],
            "kind": "decision",
            "object": r["decision"],
            "parents": r["parents"] + [query_ids[q] for q in dict.fromkeys(r.get("queries", []))],
            "logic": r["premises"] + " · " + r["effect"],
            "scope": r["entity"] or p["name"],
            "value": r["outcome"],
            "verified": False,
            "pending": r["status"] != "fact",
            "origin": "model",
            "claim": r["status"],
            "evidence": ev,
            "judgment": deepcopy(r),
        }
