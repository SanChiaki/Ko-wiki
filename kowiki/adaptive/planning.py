"""Resolve deliverable prerequisites against the pinned vocabulary; never execute a model mapping."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from ..agent.artifacts.layout import context_tokens
from ..agent.evidence import shorten
from ..ontology import require, text
from ..sources import fingerprint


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
    documents = session.inputs.documents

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
            require(
                row.get("level", "support") in ("project", "example", "register", "support"),
                "请说明业务成果的覆盖粒度",
            )
        require(isinstance(reply["fields"], list) and len(reply["fields"]) <= 150, "请选取实际有据的关键映射")
        for v in reply["fields"]:
            obj, _, attr = v["property"].rpartition(".")
            require(obj in objects and attr in objects[obj]["properties"], "定义中缺少属性 " + v["property"])
            if "location" in v:
                require(
                    v.get("ref") in documents and text(v["grain"]) and isinstance(v["unit"], str),
                    "核对文档引用与业务粒度",
                )
                raw = session.inputs.read(v["ref"], v["location"])
                require(text(raw["text"]), "该位置没有直接文字证据，仍需核实")
                continue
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
按每项成果的实际用途设置 level。覆盖整体的判断用 project，展示代表性个案用 example，业务要求逐项出清单用 register，其他说明用 support。先独立确定需要核查的范围，不允许由页面数量反推。仅示意或总量不能支撑每个对象。资料不够时保留能完成的部分，说明最少需要补什么。按用户实际用途来决定表达，不预设统一篇幅。
结合本体属性和各来源字段，找出真正影响取数、选择分支和验证的少数关键映射。标明单位、每行的含义。映射是待核建议，不可假装已确认。要保留多行对象的组成而非仅计数。在会改变动作、数量或关系的分类字段上标 facet=true，优先覆盖能区分不同处置的条件，不选主键或空列。没有依据时 fields 可留空。
文档正文能直接说明一项时，fields 中可以用 ref 和 location 代替 table、column、facet，位置必须来自 preview 或已知页，后续仍可查原文。若不能确定，宁可暂时留空，再用检索补充。一个来源可支持多个判断，一个判断也可由多份材料共同支持。
输出 {"needs":{"交付要求id":{"result":"具体成果","level":"project或example或register或support","form":"呈现方式","objects":["完整对象id"],"decisions":["完整决策id"],"missing":["缺口"]}},"fields":[{"property":"模块.对象.属性","table":"表号","column":"列字母","grain":"行粒度","unit":"原始单位或空串","facet":false}]}。""",
        {
            "request": brief.get("request", session.goal),
            "needs": needs,
            "business": brief,
            **session.inputs.overview(),
        },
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
        obj, _, attr = field["property"].rpartition(".")
        meta = objects[obj].get("fields", {}).get(attr, {})
        if field.get("location"):
            sample = session.inputs.read(field["ref"], field["location"])
            field.update(
                kind="document",
                source=field["ref"],
                sheet="",
                header=sample.get("header") or "正文",
                facet=False,
                table="",
                column="",
                examples=[
                    {
                        "address": field["location"],
                        "location": field["location"],
                        "value": shorten(sample["text"], 100),
                    }
                ],
            )
        else:
            table = profile[field["table"]]
            field.update(
                header=table["columns"][field["column"]][0], source=table["ref"], sheet=table["sheet"]
            )
        field.update(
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
        if field.get("kind") == "document":
            continue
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
                    {
                        "address": col + str(n),
                        "value": shorten(row[j], 80),
                        "entity": shorten(ident, 60),
                        "location": s.inputs.origin(tab, n, col)["location"],
                    }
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
    # Preserve room for goal-derived facets even if the model suggests many observations.
    budget = max(18, len(taken) + 6)
    for f in plan.get("fields", []):
        k = f["table"], f["column"]
        if (
            f["facet"]
            and f["status"] == "candidate"
            and k not in taken
            and k[0] in match
            and match[k[0]] != k[1]
            and len(taken) < budget
        ):
            out["dimensions"].append({"table": k[0], "column": k[1], "label": f["label"], "fromGoal": True})
            taken.add(k)
    return out


def judgment_pages(view):
    """The first judgement on each evidence branch is cited. Its parents are dependencies."""
    active = {k: (set(), set(), set()) for k, v in view["facts"].items() if v.get("judgment")}
    if not active:
        return {}
    context = context_tokens(view)
    for token, item in view["trace"].items():
        reached = set(item["path"])
        if token in context:
            for k in reached.intersection(active):
                active[k][2].add(item["page"])
            continue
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
        k: {
            "direct": sorted(first),
            "via": sorted(all_pages - first),
            **({"context": sorted(shared - all_pages)} if shared - all_pages else {}),
        }
        for k, (first, all_pages, shared) in active.items()
    }


def example_usage(review, view, uses=None):
    """Compare the original example list with the current, editable case pages.

    Mentions in prose, summaries or another example do not establish a case.
    A judgement with several paths counts once, preferring a direct citation.
    """
    chosen = {str(row["entity"]): set() for row in (review or {}).get("pool", []) if row.get("topics")}
    if not chosen:
        return []
    for page in view["pages"]:
        entity = str(page.get("entity") or "")
        if entity in chosen:
            chosen[entity].add(page["number"])
    uses = judgment_pages(view) if uses is None else uses
    groups = {entity: [] for entity in chosen}
    for ref, placement in uses.items():
        fact = view["facts"][ref]
        item = fact["judgment"]
        entity = str(item.get("entity") or "")
        if entity not in groups:
            continue
        pages = chosen[entity]
        direct = pages.intersection(placement["direct"])
        via = pages.intersection(placement["via"])
        shared = pages.intersection(placement.get("context", []))
        if fact.get("staleBy") or fact.get("supersededBy"):
            usage = "withdrawn"
        elif direct:
            usage = "direct"
        elif via:
            usage = "via"
        elif shared:
            usage = "context"
        else:
            usage = "unused"
        groups[entity].append(
            {
                "label": fact.get("label") or item.get("title") or item["decision"],
                "status": item["status"],
                "usage": usage,
                "direct": sorted(direct),
                "via": sorted(via),
                "context": sorted(shared),
            }
        )
    return [
        {"entity": entity, "pages": sorted(chosen[entity]), "judgments": groups[entity]}
        for entity in sorted(chosen, key=lambda k: min(chosen[k], default=len(view["pages"]) + 1))
    ]


def link_pages(p, view, uses=None):
    """Report actual references, without conflating a reference with a correct answer."""
    from collections import defaultdict

    uses = judgment_pages(view) if uses is None else uses
    cited = defaultdict(set)
    direct = defaultdict(set)
    active = defaultdict(set)
    withdrawn = defaultdict(set)
    tools = defaultdict(set)
    placements = defaultdict(set)
    examples = defaultdict(lambda: defaultdict(set))
    for page in view.get("pages", []):
        for k in page.get("deliveryNeeds", []):
            placements[k].add(page["number"])
            if page.get("entity"):
                examples[k][page["entity"]].add(page["number"])
    context = context_tokens(view)
    for token, item in view["trace"].items():
        if token in context:
            continue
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
        base = {i for k in required for i in cited[k]}
        immediate = {i for k in required for i in direct[k]}
        missing = [k for k in required if not cited[k]]
        scoped = []
        if need.get("level") == "example":
            # A decision mentioned on a summary page or another entity's
            # slide cannot satisfy a requirement for this example.
            refs, base, immediate, present = set(), set(), set(), set()
            for entity, pages in examples[key].items():
                hits, invoked = set(), set()
                for decision in path:
                    for ref in active[decision]:
                        if view["facts"][ref]["judgment"].get("entity") != entity:
                            continue
                        used = uses[ref]
                        cited_here = pages.intersection(used["direct"] + used["via"])
                        if not cited_here:
                            continue
                        refs.add(ref)
                        if decision in required:
                            hits.add(decision)
                            base.update(cited_here)
                            invoked.update(pages.intersection(used["direct"]))
                immediate.update(invoked)
                present.update(hits)
                scoped.append(
                    {
                        "entity": entity,
                        "pages": sorted(pages),
                        "directPages": sorted(invoked),
                        "missingDecisions": [k for k in required if k not in hits],
                    }
                )
            missing = [k for k in required if k not in present]
        issues = Counter(view["facts"][r]["judgment"]["status"] for r in refs)
        need["coverage"] = {
            "directPages": sorted(immediate),
            "indirectPages": sorted(base - immediate),
            "pages": sorted(base | tools[key]),
            **({"plannedPages": sorted(placements[key])} if placements[key] else {}),
            "toolPages": sorted(tools[key]),
            "stalePages": sorted({i for k in path for i in withdrawn[k]}),
            "missingDecisions": missing,
            **({"examples": scoped} if need.get("level") == "example" else {}),
            "counts": dict(issues),
        }


def trace_question(s, key):
    """Match a learned requirement to actually cited judgments and their declared endpoints.

    Return no inferred link for uncited proposals or cyclic/stale judgments. This
    measures a path in this draft, never correctness or approval of the outcome.
    """
    from ..workspace import model

    if s.get("agentRun"):
        if key not in s["questions"]:
            return {}
        # Count explicit references in this revision only, never the model's plan.
        view = model.resolve(s)
        found = {}
        for item in view["trace"].values():
            for rid in item["path"]:
                fact = view["facts"][rid]
                j = fact.get("judgment") or {}
                if key not in j.get("covers", ()) or fact.get("staleBy") or fact.get("supersededBy"):
                    continue
                for target in [j["decision"], *j.get("inputs", []), *j.get("outputs", [])]:
                    found.setdefault(target, set()).add(item["page"])
        return {k:sorted(v) for k,v in found.items()}
    need = s.get("mappingReview", {}).get("needs", {}).get(key)
    if not need or not s.get("growthRun") or key not in s["questions"]:
        return {}
    if need.get("cycles"):
        return {}
    active = set(need["order"])
    endpoints = set(need["objects"])
    view = model.resolve(s)
    found = {}
    context = context_tokens(view)
    for token, item in view["trace"].items():
        if token in context:
            continue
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
