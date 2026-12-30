"""Evidence belongs to a revision. Attribute paths and their dependencies travel with the definition."""

from __future__ import annotations

import re

from ..ontology import require
from ..sources import fingerprint


def clauses(body):
    return [line.strip() for line in re.split(r"(?<=[。！？；])|\n", body) if line.strip()]


def object_evidence(objects, decisions, facts, plan=None):
    """Index actual judgment ids without inventing facts, property writes or instance membership."""
    result = {}
    if plan and plan.get("object") in objects:
        result[plan["object"]] = {"indexed": True}
    for key, fact in facts.items():
        judgment = fact.get("judgment") or {}
        decision = judgment.get("decision")
        if not decision or decision not in decisions or fact.get("object") != decision:
            continue
        # inputs/outputs on a receipt describe the decision's declared scope.
        # They do not establish which of the object's properties were actually read.
        owners = [*judgment.get("inputs", []), *judgment.get("outputs", [])]
        for owner in dict.fromkeys(owners):
            if owner in objects:
                result.setdefault(owner, {}).setdefault("related", []).append(key)
    return result


def current_rules(row, functions):
    keys = {fingerprint(line) for k in row.get("functions", []) if functions[k]["kind"] == "logic"
            for line in clauses(functions[k]["statement"])}
    note = row["review"]
    note["rules"] = {sig: link for sig, link in note["rules"].items() if sig in keys}


def check_needs(needs, methods, fields, *, lookup=None):
    """Keep the approved source term stable across an explicitly reviewed wording change."""
    require(type(needs) is dict and set(needs) in ({"terms", "fields"}, {"terms", "fields", "aliases"})
            and all(type(items) is list and all(type(v) is str for v in items)
                    and len(items) == len(set(items)) for items in (needs["terms"], needs["fields"]))
            and 1 <= len(needs["terms"]) + len(needs["fields"]) <= 8, "请列出一至八个不重复的必查条件")
    aliases = needs.get("aliases", {})
    require(type(aliases) is dict and aliases.keys() <= set(needs["terms"])
            and all(type(v) is str and 2 <= len(v) <= 60 and v.strip() == v for v in aliases.values()),
            "请核对知识原词及其对应的判断用语")
    for term in needs["terms"]:
        require(2 <= len(term) <= 60 and term.strip() == term, "必查术语应为 2 至 60 字的原词")
        require(any(aliases.get(term, term) in method for method in methods),
                f"必查词“{term}”对应的用语已不在当前判断逻辑中，请在复核时更新或移除")
    require(all(path in fields for path in needs["fields"]), "按值补查须选择本判断的文本型输入属性")
    if lookup and needs["terms"]:
        lookup(needs["terms"])


def verify_review(graph):
    for key, d in graph["decisions"].items():
        review = d.get("review")
        if review is None:
            continue
        require(type(review) is dict and set(review) - {"wikiNeeds"} == {"elements", "reads", "rules"},
                "决策索引只能保留可复用定义")
        elements = review["elements"]
        require(type(elements) is list and elements, "需提供决策归属要素")
        for e in elements:
            require(type(e) is dict and set(e) == {"name", "group", "listed", "results"}
                    and type(e["results"]) is list
                    and all(k in {key + "." + name for name in d["results"]} for k in e["results"])
                    and type(e["listed"]) is bool
                    and all(type(e[k]) is str and 0 < len(e[k].strip()) <= 120 for k in ("group", "name")),
                    "决策要素无效")
        require(len({e["name"] for e in elements}) == len(elements), "同一决策下的要素名称应可区分")
        inputs, outputs = set(), set()
        for group, keys in ((inputs, d["inputs"] + d["depends"]), (outputs, [key] + d["outputs"])):
            for owner in keys:
                obj = graph["decisions"].get(owner) or graph["objects"].get(owner)
                require(obj is not None, "决策关联对象缺失")
                group.update(f"{owner}.{k}" for k in obj.get("results", obj.get("fields", {})))
        require(type(review["reads"]) is list and all(type(k) is str and k in inputs for k in review["reads"]),
                "决策输入字段无效")
        if "wikiNeeds" in review:
            fields = {f"{owner}.{k}" for owner in d["inputs"]
                      for k, spec in graph["objects"].get(owner, {}).get("fields", {}).items()
                      if isinstance(spec, dict) and spec.get("type") == "string"}
            methods = [f["statement"] for f in d.get("functions", ())
                       if isinstance(f, dict) and f.get("kind") == "logic" and isinstance(f.get("statement"), str)]
            check_needs(review["wikiNeeds"], methods, fields.intersection(review["reads"]))
        require(type(review["rules"]) is dict, "处理逻辑索引无效")
        for rule, link in review["rules"].items():
            require(type(rule) is str and re.fullmatch(r"[a-f0-9]{64}", rule)
                    and type(link) is dict and set(link) == {"reads", "writes", "basis"}
                    and link["basis"] in ("stated", "inferred", "open")
                    and type(link["reads"]) is list and all(k in review["reads"] for k in link["reads"])
                    and type(link["writes"]) is list and all(type(k) is str and k in outputs for k in link["writes"]),
                    "处理逻辑或结果字段无效")


def detail(key, row, subjects, functions, origins, edits):
    """One account of the decision for the portable, development and project views."""
    note = row.get("review", {})
    proof = origins.get(key, {})
    functions = [functions.get(f, {}) if isinstance(f, str) else f for f in row.get("functions", [])]
    texts = [(fn.get("sourceRef"), clause) for fn in functions if fn.get("kind") == "logic"
             for clause in clauses(fn["statement"])]
    rules = []
    for ref, line in texts:
        sig = fingerprint(line)
        matched = note.get("rules", {}).get(sig, {})
        evidence = proof.get("logic", {}).get(sig, []) if matched else []
        if not matched and ref in edits:
            evidence = edits[ref]
        rules.append({"text": line, "basis": matched.get("basis", "open"), "sources": evidence,
                      "reads": matched.get("reads", []), "writes": matched.get("writes", [])})

    def describe(path):
        owner, _, name = path.rpartition(".")
        item = subjects.get(owner, {})
        labels = item.get("results", item.get("fields", item.get("properties", {})))
        prop = labels.get(name, {})
        if isinstance(prop, str):
            prop = {"label": prop}
        return {"field": path, "owner": owner, "object": item.get("label", owner),
                "property": prop.get("label", name), "unit": prop.get("unit", ""),
                "upstream": owner != key and "results" in item}

    inputs = list(dict.fromkeys([*note.get("reads", []), *(v for f in functions for v in f.get("reads", []))]))
    results = list(dict.fromkeys([*(f"{key}.{k}" for k in row.get("results", {})),
                                  *(p for r in rules for p in r["writes"])]))
    evidence = proof.get("elements", [])
    outputs = []
    for path in results:
        links = [i for i, rule in enumerate(rules) if path in rule["writes"]]
        reads = list(dict.fromkeys(k for i in links for k in rules[i]["reads"]))
        outputs.append({**describe(path), "steps": links, "reads": reads})

    def input_item(path):
        used = {o["field"] for o in outputs if path in o["reads"]}
        elements = [e["name"] for e in note.get("elements", []) if used.intersection(e["results"])]
        return {**describe(path), "sources": proof.get("inputs", {}).get(path, []), "elements": elements}

    return {
        "elements": [{**e, "sources": evidence[i] if i < len(evidence) else []}
                     for i, e in enumerate(note.get("elements", []))],
        "inputs": [input_item(p) for p in inputs],
        "logic": rules,
        **({"actionSources": proof["actions"]} if proof.get("actions") else {}),
        "outputs": outputs,
    }
