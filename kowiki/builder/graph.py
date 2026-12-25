"""One Studio graph per definition revision. Only approved links expose historical excerpts."""

from __future__ import annotations

import re
from collections import defaultdict

from openpyxl.utils import column_index_from_string

from ..agent.decision_review import object_evidence
from ..agent.evidence import sql_columns
from ..agent.provenance import bound_inputs, tag
from ..ontology import require
from ..sources import fingerprint
from ..workspace import model
from . import definitions, knowledge, materials, repository, runs, study


def _item_ids(s, graph, agent):
    """The viewer numbers edges across modules. Cards index originals within a module.

    Added edges carry their allocated name. Never resolve by human labels or
    endpoint pairs — multiple relations can share both.
    """
    items = s["items"]
    result = {
        k: {}
        for k in (
            "objects",
            "links",
            "functions",
            "actions",
            "questions",
            "decisions",
            "dependencies",
        )
    }
    # Reviewed text and native functions share the same tree, but edits must
    # always target the exact original card, including matching legacy ids.
    logic = {v["sourceRef"]: k for k, v in graph["functions"].items() if "sourceRef" in v}
    for row in items.values():
        if definitions.is_logic(row):
            result["functions"][logic[row["key"]]] = row["id"]
            continue
        tab = row["kind"] + "s"
        if tab in result:
            result[tab][row["key"]] = row["id"]
    position = defaultdict(int)
    edges = {**graph["links"], **agent["dependencies"]}
    for key in sorted(edges, key=int):
        edge = edges[key]
        owner = edge["module"]
        original = f"relation-{owner}.{position[owner]}"
        position[owner] += 1
        added = f"relation-{owner}.{edge['name']}"
        item = items.get(original) or items.get(added)
        require(
            item and (item["start"], item["target"]) == (edge["from"], edge["to"]),
            "关系或依赖与当前定义不一致，请重新载入组件",
        )
        result["dependencies" if key in agent["dependencies"] else "links"][key] = item["id"]
    return result


def check_keys(s):
    """Bind voluntary peer reading marks to the content and its immediate context."""
    neighbors = defaultdict(list)
    evidence = defaultdict(list)
    for row in s["items"].values():
        for ref in (row.get("start"), row.get("target")):
            if ref:
                neighbors[ref].append(row)
    for hint in study.suggestions(s).values():
        resolution = hint.get("resolution", {})
        if resolution.get("item"):
            evidence[resolution["item"]].append([hint["id"], resolution])
    return {
        k: fingerprint(
            [
                s["version"],
                s["contractRev"],
                s.get("componentHash"),
                row,
                neighbors[row["key"]] if row["kind"] in ("object", "decision") else [],
                evidence[k],
                s.get("impacts", {}).get(k),
            ]
        )
        for k, row in s["items"].items()
    }


def checks(s):
    if not s.get("itemChecks"):
        return {}
    keys = check_keys(s)
    return {
        k: {name: mark["time"] for name, mark in people.items() if mark["basis"] == keys.get(k)}
        for k, people in s["itemChecks"].items()
        if any(mark["basis"] == keys.get(k) for mark in people.values())
    }


def _history(s, key):
    group = materials.groups(s).get(key)
    require(group and all(d["use"] in materials.HISTORY for d in group), "请选择已登记的历史项目")
    docs = {d["id"]: d for d in group}
    facts = {}
    # Growth binds attributes to the documented schema. Do not turn a column
    # header or historical excerpt into a value for a particular instance.
    growth = s.get("growth", {})
    business_objects = {row["key"] for row in s["items"].values() if row["kind"] == "object"}
    for decision, origins in growth.get("decisionSources", {}).items():
        for path, citations in origins.get("inputs", {}).items():
            obj, _, field = path.rpartition(".")
            if obj not in business_objects:
                continue
            for ev in citations:
                ref = growth.get("references", {}).get(ev.get("ref"))
                if ref not in docs:
                    continue
                doc = docs[ref]
                address = ev.get("location", "")
                k = fingerprint([path, ref, address])[:20]
                item = facts.setdefault(k, {
                    "label": ("字段来源 · " if ev.get("column") else "资料摘录 · ") + address,
                    "object": obj, "field": field, "kind": "excerpt", "value": ev.get("quote", ""),
                    "decisions": [], "parents": [], "headerOnly": bool(ev.get("column")),
                    "evidence": [{"name": doc["name"], "ref": ref, "location": address,
                                  "header": ev.get("quote", ""), "quote": ev.get("quote", "")}],
                })
                if decision not in item["decisions"]:
                    item["decisions"].append(decision)
    source = s["studies"].get(study.source_key(s, group), {})
    for h in source.get("suggestions", []):
        ref = h.get("resolution", {})
        card = s["items"].get(ref.get("item"))
        if ref.get("type") not in ("adopt", "link") or not card:
            continue
        obj = (
            card["key"] if card["kind"] in ("object", "decision") else card.get("start") or card.get("target")
        )
        if not obj:
            continue
        for i, ev in enumerate(h["evidence"]):
            d = docs[ev["doc"]]
            facts[f"{h['id']}-{i}"] = {
                "label": (ev["label"] or materials.HISTORY[d["use"]]) + " · " + ev["where"],
                "object": obj,
                "kind": "excerpt",
                "value": ev["quote"],
                "hint": h["id"],
                "item": card["id"],
                "parents": [],
                "evidence": [
                    {
                        "name": d["name"],
                        "ref": d["id"],
                        "location": ev["where"],
                        "header": ev["label"],
                        "quote": ev["quote"],
                    }
                ],
            }
    return {"kind": "history", "scope": group[0]["case"], "docs": docs, "facts": facts}


def _example(rows, ref, sheet, col, header):
    """Sample the actual input, never the learning quote or a neighboring row."""
    pos = column_index_from_string(col) - 1
    if not rows or pos >= len(rows[0]) or str(rows[0][pos]).strip() != header:
        return None
    for n, row in enumerate(rows, 1):
        if n == 1 or pos >= len(row) or row[pos] is None or not str(row[pos]).strip():
            continue
        value = row[pos]
        if isinstance(value, str) and len(value) > 180:
            value = value[:180] + "…"
        return {"properties": {}, "ref": ref, "header": header,
                "location": f"{sheet}!{col}{n}", "value": value}
    return None


def _read_trail(facts, docs, sheets):
    """Resolve authorizer columns and physical cells. COUNT(*) names no column."""
    columns, trail = {}, defaultdict(set)
    for key, fact in facts.items():
        for ev in fact.get("evidence", []):
            ref = ev.get("ref")
            if ref not in sheets or ev.get("sha") != docs[ref]["sha"]:
                continue
            sheet = ev.get("sheet") or ev.get("location")
            rows = sheets[ref].get(sheet)
            if not rows:
                continue
            match = re.fullmatch(r"([A-Z]{1,3})([1-9]\d*)", ev.get("address", ""))
            if match and match[2] != "1":
                trail[key].add((ref, sheet, match[1]))
            if ev.get("columns"):
                if (ref, sheet) not in columns:
                    columns[ref, sheet] = sql_columns(rows[0])
                names = columns[ref, sheet]
                trail[key].update((ref, sheet, names[c]) for c in ev["columns"] if c != "*" and c in names)
    return trail


def _related_reads(facts, evidence, bindings, trail):
    """Trace only this decision's own inputs. A filter column is not an output assignment."""
    for owner, context in evidence.items():
        reads = set()
        for key in context.get("related", []):
            judgment = facts[key]
            bound = bindings.get((owner, judgment["judgment"]["decision"]))
            if not bound:
                continue
            pending, seen = list(judgment.get("parents", [])), set()
            while pending:
                parent = pending.pop()
                if parent in seen or parent not in facts or facts[parent].get("judgment"):
                    continue
                seen.add(parent)
                if bound.intersection(trail.get(parent, ())):
                    reads.add(parent)
                pending.extend(facts[parent].get("parents", []))
        if reads:
            context["reads"] = [key for key in facts if key in reads]


def _input_examples(store, record, docs, reviews, objects, evidence, facts):
    """Join learning and trial aliases only for identical, still available input versions."""
    aliases = record.get("growth", {}).get("references", {})
    inputs = {doc["sha"]: (ref, doc) for ref, doc in docs.items()
              if doc.get("use") in ("trial", "pastIn") and doc.get("ext") in (".csv", ".xlsx")}
    samples, sheets, bindings = {}, {}, defaultdict(set)
    for decision, review in reviews.items():
        for field in review["inputs"]:
            owner = field["owner"]
            if owner not in objects:
                continue
            for proof in field["sources"]:
                if proof.get("kind") != "input" or not proof.get("present"):
                    continue
                source = record["docs"].get(aliases.get(proof.get("ref")), {})
                entry = inputs.get(source.get("sha"))
                if not entry or source.get("use") != "pastIn":
                    continue
                ref, doc = entry
                col = proof.get("column")
                sheet, _, address = proof.get("location", "").rpartition("!")
                if not sheet or not isinstance(col, str) or not re.fullmatch("[A-Z]{1,3}", col) or address != col + "1":
                    continue
                if ref not in sheets:
                    try:
                        sheets[ref] = materials.read(store, record, doc).get("tables", {})
                    except (OSError, ValueError):
                        # Extra examples are optional. Keep the original receipt accessible.
                        sheets[ref] = {}
                identity = (owner, ref, sheet, col, proof.get("quote"))
                if identity not in samples:
                    sample = _example(sheets[ref].get(sheet), ref, sheet, col, proof.get("quote"))
                    samples[identity] = sample
                    if sample:
                        evidence.setdefault(owner, {}).setdefault("examples", []).append(sample)
                if sample := samples[identity]:
                    sample["properties"][field["field"]] = field["property"]
                    bindings[owner, decision].add((ref, sheet, col))
    if bindings:
        _related_reads(facts, evidence, bindings, _read_trail(facts, docs, sheets))


def view(store, db, s, actor, params):
    """Select only a study on this build or the exact snapshot of one of its trials."""
    if str(params.get("rev", s["rev"])) != str(s["rev"]):
        repository.changed()
    require(s.get("connector"), "请先选择交付组件")
    ref = params.get("ref", "")
    record = s
    case = {"kind": "definition", "docs": {}, "facts": {}, "trace": {}, "pages": []}
    if ref.startswith("case-"):
        case.update(_history(s, ref))
    elif ref:
        trial_id, _, variant = ref.partition("|")
        t = next((v for v in s["attempts"] if v["id"] == trial_id), None)
        require(t, "请选择本 Agent 的试做记录")
        record = repository.load(db, s["id"], actor, s["lab"], t["rev"])
        require(runs.definition(record) == t["definition"], "试做定义不一致，请核查该次试做")
        data = runs.get_json(store, s, runs.output(t, variant)["rendered"])
        docs = bound_inputs(t["inputs"], data["facts"])
        case.update(
            kind="trial",
            variant=variant or t.get("variant", ""),
            scope=t["scope"],
            trialId=t["id"],
            hasPopulation=bool(t.get("deliveryPlan", {}).get("instancePlan")),
            archived=t["id"] != (runs.trial_now(s) or {}).get("id"),
            docs=docs,
            facts=data["facts"],
            trace=data["trace"],
            pages=[{"id": p["id"], "title": p["title"]} for p in data["pages"]],
        )
    p = definitions.assemble(store, record, record["id"], record["name"])
    graph, agent = model.definition_views(p)
    from ..agent.reading import reading

    description = reading(graph, agent, origins=knowledge.origins(record), edits=_logic_edits(record))
    if case["kind"] == "trial":
        evidence = object_evidence(graph["objects"], agent["decisions"], case["facts"],
                                   t.get("deliveryPlan", {}).get("instancePlan"))
        active = {k: d for k, d in docs.items() if s["docs"].get(d["id"], {}).get("sha") == d["sha"]}
        _input_examples(store, record, active, description.get("reviews", {}), graph["objects"], evidence,
                        case["facts"])
        case["objectEvidence"] = evidence
    return {
        **case,
        "docs": {k: {**d, "sourceTag": tag(d)} for k, d in case["docs"].items()},
        "documents": record.get("growth", {}).get("references", {}),
        "factStates": model.fact_states(case["facts"]),
        "ref": ref,
        "id": s["id"],
        "rev": record["rev"],
        "version": record["version"],
        "name": record["name"],
        "guidance": p["guidance"],
        "graph": graph,
        "agent": agent,
        "reading": description,
        "itemIds": _item_ids(record, graph, agent),
    }


def _logic_edits(record):
    """Keep authors and review notes scoped to the draft, never a release."""
    result = {}
    for change in record.get("changes", {}).values():
        row = change["after"]
        if (change["status"] == "merge" and definitions.is_logic(row)
                and row == record["items"].get(change["item"])):
            result[row["key"]] = [{"kind": "edit", "quote": change["why"],
                                   "by": change["by"], "time": change["review"]["time"]}]
    growth = record.get("growth", {})
    patches = {p["id"] for p in growth.get("changes", {}).get("patches", [])}
    for answer in growth.get("answers", []):
        ref = "business." + answer["decision"] + "-method"
        if answer["decision"] in patches and (ref not in result or result[ref][0]["kind"] != "edit"):
            result.setdefault(ref, []).append({"kind": "interview", "quote": answer["answer"], "by": answer["by"],
                                               "simulated": answer.get("simulated", False)})
    return result
