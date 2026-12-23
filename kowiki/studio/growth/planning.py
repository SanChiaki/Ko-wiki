"""Resolve deliverable prerequisites against the pinned vocabulary; never execute a model mapping."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from ...ontology import require, text
from ...sources import fingerprint
from .evidence import shorten


def order(decisions, requested):
    """Compute a deterministic dependency closure. Cycles stay explicit and cannot provide evidence."""
    done, active, cycles, result = set(), [], set(), []

    def visit(key):
        require(key in decisions, "所需判断未定义")
        if key in active:
            cycles.update(active[active.index(key) :])
            return
        if key in done:
            return
        active.append(key)
        for other in decisions[key].get("depends", []):
            visit(other)
        active.pop()
        done.add(key)
        result.append(key)

    for key in requested:
        visit(key)
    return result, sorted(cycles)


def intent(session, brief):
    """A question can be answered directly or need multiple judgements, evidence and outputs."""
    needs = brief["requirements"] or {"goal": {"question": session.goal, "acceptance": "符合任务范围"}}
    objects = brief["objects"]
    decisions = brief["decisions"]
    profile = session.inputs.profile

    def check(reply):
        require(set(reply["needs"]) == set(needs), "每项交付要求应恰好出现一次")
        for k, row in reply["needs"].items():
            require(
                text(row["result"])
                and text(row["form"])
                and isinstance(row["missing"], list)
                and all(text(v) for v in row["missing"]),
                "写清成果、形式与证据缺口",
            )
            require(
                isinstance(row["decisions"], list)
                and set(row["decisions"]) <= decisions.keys()
                and isinstance(row["objects"], list)
                and set(row["objects"]) <= objects.keys(),
                k + " 只能引用完整对象及决策 id",
            )
        require(isinstance(reply["fields"], list) and len(reply["fields"]) <= 36, "选取关键映射，最多36项")
        for v in reply["fields"]:
            obj, _, attr = v["property"].rpartition(".")
            require(obj in objects and attr in objects[obj]["properties"], "定义中缺少属性 " + v["property"])
            require(
                v["table"] in profile
                and v["column"] in profile[v["table"]]["columns"]
                and text(v["grain"])
                and isinstance(v["unit"], str),
                "映射要有真实列、单位或空串和业务粒度",
            )
            require(type(v["facet"]) is bool, "明确该列是否改变案例选择")

    data = session.call(
        "intent",
        """
从交付要求反查实际所需成果，暂不选样、不写提纲。针对 needs 的每一个键，列出业务成果、呈现方式、必要对象与判断。按证据识别缺事实、缺决策或缺工具，列在 missing。不要为直接字段照录捏造判断。
结合本体属性和各来源字段，找出真正影响取数、选择分支和验证的少数关键映射（最多36项）。标明单位、每行的含义。映射是待核建议，不可假装已确认。要保留多行对象的组成而非仅计数。在会改变动作、数量或关系的分类字段上标 facet=true，优先覆盖能区分不同处置的条件，不选主键或空列。没有依据时 fields 可留空。
输出 {"needs":{"交付要求id":{"result":"具体成果","form":"呈现方式","objects":["完整对象id"],"decisions":["完整决策id"],"missing":["缺口"]}},"fields":[{"property":"模块.对象.属性","table":"表号","column":"列字母","grain":"行粒度","unit":"原始单位或空串","facet":false}]}。""",
        {"request": brief.get("request", session.goal), "needs": needs, "business": brief, "tables": profile},
        check=check,
    )
    result = deepcopy(data)
    for key, need in result["needs"].items():
        need["order"], need["cycles"] = order(decisions, need["decisions"])
        need["question"] = needs[key]["question"]
        need["acceptance"] = needs[key].get("acceptance", "")
        need["capabilities"] = [
            name for name, link in brief.get("capabilities", {}).items() if link["question"] == key
        ]
    for field in result["fields"]:
        table = profile[field["table"]]
        col = field["column"]
        obj, _, attr = field["property"].rpartition(".")
        meta = objects[obj].get("fields", {}).get(attr, {})
        field.update(
            header=table["columns"][col][0],
            source=table["ref"],
            sheet=table["sheet"],
            label=objects[obj]["properties"][attr],
            expectedUnit=meta.get("unit") or "",
            status="candidate",
        )
        if field["expectedUnit"] and field["unit"] != field["expectedUnit"]:
            field["status"] = "unit_review"
    return session.put("intent", result)


def sample_mappings(s, match, plan):
    """Resolve examples with physical addresses under the current input snapshot only."""
    from openpyxl.utils.cell import column_index_from_string

    result = deepcopy(plan)
    for field in result["fields"]:
        tab = field["table"]
        col = field["column"]
        key = match.get(tab)
        rows = s.inputs.tables[tab][1:]
        j = column_index_from_string(col) - 1
        pos = column_index_from_string(key) - 1 if key else None
        values = []
        counts = Counter()
        for n, row in enumerate(rows, 2):
            ident = row[pos] if pos is not None and pos < len(row) else None
            if ident is not None and str(ident).strip():
                counts[str(ident).strip()] += 1
            if j < len(row) and row[j] is not None and len(values) < 3:
                values.append(
                    {"address": col + str(n), "value": shorten(row[j], 80), "entity": shorten(ident, 60)}
                )
        field.update(
            key=key, examples=values, identities=len(counts), maxRows=max(counts.values(), default=0)
        )
        if not values:
            field["status"] = "empty"
    result["sources"] = {d["ref"]: d["sha256"] for d in s.manifest["files"]}
    result["snapshot"] = fingerprint([result["sources"], match])
    return s.put("mappingReview", result)


def facets(plan, match, choices):
    """Keep the main dimensions identified when reading the goal, even if sampling omitted them."""
    out = deepcopy(choices)
    if not out["needed"]:
        return out
    taken = {(d["table"], d["column"]) for d in out["dimensions"]}
    for f in plan.get("fields", []):
        k = f["table"], f["column"]
        if (
            f["facet"]
            and f["status"] == "candidate"
            and k not in taken
            and k[0] in match
            and match[k[0]] != k[1]
            and len(taken) < 18
        ):
            out["dimensions"].append({"table": k[0], "column": k[1], "label": f["label"], "fromGoal": True})
            taken.add(k)
    return out


def judgment_pages(view):
    """The first judgement on each evidence branch is cited. Its parents are dependencies."""
    active = {k: (set(), set()) for k, v in view["facts"].items() if v.get("judgment")}
    if not active:
        return {}
    for item in view["trace"].values():
        reached = set(item["path"])
        for k in reached.intersection(active):
            active[k][1].add(item["page"])
        queue = list(item["direct"])
        seen = set()
        while queue:
            node = queue.pop()
            if node in seen or node not in reached:
                continue
            seen.add(node)
            if node in active:
                active[node][0].add(item["page"])
            else:
                queue.extend(view["facts"][node].get("parents", []))
    return {
        k: {"direct": sorted(first), "via": sorted(all_pages - first)}
        for k, (first, all_pages) in active.items()
    }


def link_pages(p, view, uses=None):
    """Report actual references, without conflating a reference with a correct answer."""
    from collections import defaultdict

    uses = judgment_pages(view) if uses is None else uses
    cited = defaultdict(set)
    direct = defaultdict(set)
    active = defaultdict(set)
    withdrawn = defaultdict(set)
    tools = defaultdict(set)
    for item in view["trace"].values():
        for k in item["path"]:
            fact = view["facts"][k]
            if fact.get("judgment"):
                if fact.get("staleBy") or fact.get("supersededBy"):
                    withdrawn[fact["object"]].add(item["page"])
                    continue
                cited[fact["object"]].add(item["page"])
                direct[fact["object"]].update(uses[k]["direct"])
                active[fact["object"]].add(k)
            if fact.get("tool") and fact.get("requirement"):
                tools[fact["requirement"]].add(item["page"])
    for key, need in p["mappingReview"]["needs"].items():
        required = need["decisions"]
        path = need.get("order", required)
        refs = {ref for d in path for ref in active[d]}
        issues = Counter(view["facts"][r]["judgment"]["status"] for r in refs)
        base = {i for k in required for i in cited[k]}
        immediate = {i for k in required for i in direct[k]}
        need["coverage"] = {
            "directPages": sorted(immediate),
            "indirectPages": sorted(base - immediate),
            "pages": sorted(base | tools[key]),
            "toolPages": sorted(tools[key]),
            "stalePages": sorted({i for k in path for i in withdrawn[k]}),
            "missingDecisions": [k for k in required if not cited[k]],
            "counts": dict(issues),
        }


def trace_question(s, key):
    """Match a learned requirement to actually cited judgments and their declared endpoints.

    Return no inferred link for uncited proposals or cyclic/stale judgments. This
    measures a path in this draft, never correctness or approval of the outcome.
    """
    from .. import model

    need = s.get("mappingReview", {}).get("needs", {}).get(key)
    if not need or not s.get("growthRun") or key not in s["questions"]:
        return {}
    if need.get("cycles"):
        return {}
    active = set(need["order"])
    endpoints = set(need["objects"])
    view = model.resolve(s)
    found = {}
    for item in view["trace"].values():
        for k in item["path"]:
            fact = view["facts"][k]
            judgment = fact.get("judgment")
            if not judgment or fact.get("staleBy") or fact.get("supersededBy"):
                continue
            name = judgment["decision"]
            if name not in active:
                continue
            for target in {name} | (endpoints & set(judgment["inputs"] + judgment["outputs"])):
                found.setdefault(target, set()).add(item["page"])
    return {k: sorted(v) for k, v in sorted(found.items())}
