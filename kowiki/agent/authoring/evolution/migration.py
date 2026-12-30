"""Resolve references and rebuild the attribution index on a detached copy."""

from __future__ import annotations

from collections import Counter, defaultdict
from copy import deepcopy

from ....ontology import require, text
from ....sources import fingerprint
from ...decision_review import clauses
from .. import cards
from ...definition import check_prerequisites
from .operations import TYPES


def _unique(values):
    return list(dict.fromkeys(values))


def _check_node(key, row):
    kind = row["kind"]
    require(text(row.get("label")), "缺少名称 · " + key)
    if kind in ("decision", "function", "action", "question"):
        require(text(row.get("description")), "缺少业务含义或条件 · " + key)
    if kind == "property":
        require(row.get("type") in TYPES, "缺少有效属性类型 · " + key)
    if kind == "relation":
        require(row.get("role") in ("", "relation", "input", "output", "context"), "请核对关系用途")
    if kind == "function":
        if "functionKind" in row:
            require(row["functionKind"] in ("logic", "calculation", "check"), "未知的规则用途")
        if row.get("functionKind") == "logic":
            require("reads" not in row and len(row.get("bindings", [])) == len(clauses(row["description"])),
                    "判断逻辑的 bindings 请按句号、分号或换行逐句对应 · " + key)
        else:
            require("bindings" not in row, "校验和计算用 reads 指定输入")
    if kind == "action":
        require(row.get("outputs"), "动作缺少产出 · " + key)


def resolve(edits):
    """Resolve scalar owners, relation endpoints and all field consumers before compilation."""
    nodes, properties = {}, defaultdict(set)
    labels = set()
    for handle, row in edits.after.items():
        key, kind = edits.ids[handle], row["kind"]
        supplied = edits.supplied.get(handle, ())
        _check_node(handle, row)
        updated = nodes[key] = deepcopy(row)
        if kind in ("object", "decision"):
            token = (kind, row["label"].strip().casefold())
            require(token not in labels, "同类定义名称重复，请核对或明确合并 · " + row["label"])
            labels.add(token)
        if kind == "object" and handle in edits.supplied:
            require(text(row.get("identity")) and text(row.get("description")), "对象须有身份和定义 · " + handle)
        if kind == "property":
            owner = edits.ids[edits.owners[handle]]
            updated["owner"] = owner
            label = row["label"].strip().casefold()
            require(label not in properties[owner], "同一对象中有同名属性，请显式合并 · " + row["label"])
            properties[owner].add(label)
            require(len(properties[owner]) <= 180, "单个对象的属性过多")
        if kind in ("function", "action", "relation", "question"):
            for side in (("start", "target") if kind == "relation" else ("target",)):
                if kind == "question" and not row.get(side):
                    continue
                require(row.get(side), "须明确关联定义 · " + handle)
                updated[side] = edits.translated(row[side], handle, explicit=side in supplied)

        def paths(values, field):
            result = []
            for value in values:
                target = edits.resolve(value, handle, explicit=field in supplied)
                require(edits.after[target]["kind"] == "property", "读写必须指向属性 · " + value)
                if value in edits.base:
                    old, new = edits.base[value], edits.after[target]
                    if (old["type"], old.get("unit", "")) != (new["type"], new.get("unit", "")):
                        require(field in supplied, "读写属性类型或单位改变，须显式复核引用 · " + handle + " → " + value)
                        edits.reaffirm.discard(handle)
                result.append(edits.ids[target])
            return _unique(result)

        for side in ("reads", "writes"):
            if side in row:
                updated[side] = paths(row[side], side)
            for i, binding in enumerate(row.get("bindings", [])):
                updated["bindings"][i][side] = paths(binding[side], "bindings")
        if kind == "function" and handle in edits.base:
            prior = edits.base[handle].get("functionKind")
            require((prior == "logic") == (row.get("functionKind") == "logic"), "不能将判断逻辑直接转成计算或校验")
    edits.check_routes()
    for edit in edits.operations:
        if edit["kind"] != "property" or edit["op"] != "merge":
            continue
        specs = [edits.base[v] for v in edit["from"]] + [edits.after[edit["to"][0]["id"]]]
        require(len({(p["type"], p.get("unit", "")) for p in specs}) == 1,
                "不同类型或单位的属性不能直接合并，请先核实换算口径")
    return nodes


def _check_structure(nodes):
    owners = {k: r for k, r in nodes.items() if r["kind"] in ("object", "decision")}
    decisions = {k: {"label": r["label"], "depends": []} for k, r in owners.items() if r["kind"] == "decision"}
    inputs, outputs = defaultdict(set), defaultdict(set)
    relations = set()
    for k, row in nodes.items():
        if row["kind"] != "relation":
            continue
        a, b, role = row["start"], row["target"], row["role"]
        require(a in owners and b in owners and a != b, "关系端点无效或发生自引用 · " + k)
        if role in ("input", "output"):
            require(a in decisions and (role != "output" or b not in decisions), "决策读写关系方向无效 · " + k)
            (inputs if role == "input" else outputs)[a].add(b)
            if b in decisions:
                decisions[a]["depends"].append(b)
        else:
            require(role in ("", "context") or (a not in decisions and b not in decisions),
                    "普通对象关系不能充当决策依赖")
        edge = (a, role, b, row["label"] if role not in ("input", "output") else "")
        require(edge not in relations, "迁移后关系重复，请显式合并或删除 · " + k)
        relations.add(edge)
    check_prerequisites(decisions)
    methods = {v["target"] for v in nodes.values() if v.get("functionKind") == "logic"}
    for k in decisions:
        require(k in methods, "决策缺少判断逻辑 · " + k)
        require(inputs[k] and outputs[k], "决策缺少输入或输出对象 · " + k)
    for key, node in nodes.items():
        kind = node["kind"]
        target = node.get("target")
        if kind in ("action", "function") or kind == "question" and target:
            require(target in owners, "未找到依赖定义 · " + key)
        if kind in ("function", "action") and node.get("functionKind") != "logic" and target.startswith("business."):
            require(not any(p.startswith("extension.") for field in ("reads", "writes") for p in node.get(field, [])),
                    "基础模块不能反向引用扩展属性，请调整规则或动作的归属 · " + key)
        owner = key if kind == "decision" else target
        if owner in decisions:
            for link in [node, *node.get("bindings", [])]:
                for paths, allowed in (("reads", inputs[owner]), ("writes", outputs[owner] | {owner})):
                    for field in link.get(paths, []):
                        require(nodes[field]["owner"] in allowed, "属性已超出决策的读写范围 · " + key + " → " + field)
        elif node.get("functionKind") == "logic":
            require(not any(b["reads"] or b["writes"] for b in node["bindings"]), "对象说明不能写入决策索引")
        elif kind in ("action", "function"):
            require(all(nodes[p]["owner"] == owner for p in node.get("writes", ())),
                    "对象动作只能写入本对象属性，跨对象写入须通过明示输出的决策 · " + key)
            require(all(nodes[p]["owner"] not in decisions for p in node.get("reads", ())),
                    "对象规则或动作不能隐式依赖决策结果，请明确前置决策 · " + key)
    return decisions


def _card_id(key, row):
    return row["kind"] + "-" + key if row["kind"] in ("object", "decision") else key


def _build_cards(items, nodes):
    """Keep unchanged cards byte-equivalent, including absent optional annotations."""
    result = {k: deepcopy(row) for k, row in items.items() if row["kind"] == "guidance"}
    fields = defaultdict(list)
    for key, row in nodes.items():
        if row["kind"] == "property":
            fields[row["owner"]].append(dict(key=key.rpartition(".")[2], type=row["type"],
                label=row["label"], description=row["description"], unit=row.get("unit", "")))
    for key, row in nodes.items():
        kind = row["kind"]
        if kind == "property":
            continue
        token = _card_id(key, row)
        card = deepcopy(items.get(token)) or dict(id=token, key=token.partition("-")[2], kind=kind, origin="expert")
        card.update(title=row["label"], body=row["description"])
        if kind in ("object", "decision"):
            card.update(properties=fields[key], identity=row.get("identity", card.get("identity", "")))
        else:
            card.update(target=row.get("target", ""))
        if kind == "relation":
            card.update(start=row["start"], role=row["role"])
        if kind == "function" and card["kind"] != "method" and "functionKind" in row:
            card.update(functionKind=row["functionKind"])
        if kind == "action" or kind == "function" and row.get("functionKind") != "logic":
            prefix = card["key"].partition(".")[0] + "."
            if row.get("reads") or "reads" in card:
                card["reads"] = [p.removeprefix(prefix) for p in row.get("reads", [])]
            if kind == "action":
                card["outputs"] = list(row["outputs"])
                if row.get("writes") or "result_fields" in card:
                    card["result_fields"] = [p.removeprefix(prefix) for p in row.get("writes", [])]
        result[token] = card
    # Preserve iteration order for unaffected declarations. Some legacy edge ids encode positions.
    return {k: result[k] for k in dict.fromkeys([*items, *result]) if k in result}


def _elements(prior, sources, mapping, key):
    """Keep the original per-element proof alongside its surviving results, including a split."""
    elements, evidence = [], []
    for old, card in prior:
        groups = sources.get(old, {}).get("elements", [])
        for i, item in enumerate(card.get("review", {}).get("elements", [])):
            targets = _unique(p for path in item["results"] for p in mapping.get(path, ())
                              if p.rpartition(".")[0] == key)
            if not targets and (item["results"] or len(mapping[old]) > 1):
                continue
            proof = groups[i] if i < len(groups) else []
            found = next((n for n, e in enumerate(elements) if e["name"] == item["name"]), None)
            if found is None:
                elements.append({**item, "results": targets})
                evidence.append(deepcopy(proof))
            else:
                group = elements[found]
                require(group["group"] == item["group"] and group["listed"] == item["listed"],
                        "合并后同名要素的分组或来源冲突 · " + group["name"])
                group["results"] = _unique(group["results"] + targets)
                evidence[found].extend(v for v in proof if v not in evidence[found])
    return elements, evidence


def _review(items, result, nodes, mapping, sources, citations, base, confirmed=()):
    proofs = {}

    def related(index, owner):
        return {k: n for k, n in index.items() if k == owner or n.get("owner") == owner
                or (n["kind"] in ("function", "action") and n.get("target") == owner)}

    incoming = Counter(v for destinations in mapping.values() for v in destinations)

    def same_input(path):
        targets = mapping.get(path, ())
        if len(targets) != 1:
            return False
        before, after = base[path], nodes[targets[0]]
        # A new label, type, unit or meaning needs fresh column attribution. Only an
        # explicit same-unit merge may join verified bindings under one shared label.
        if incoming[targets[0]] > 1:
            return True
        return all(before.get(field, "") == after.get(field, "") for field in ("label", "type", "unit", "description"))

    for key, node in nodes.items():
        if node["kind"] != "decision":
            continue
        parent = result["decision-" + key]
        prior = [(r["key"], r) for r in items.values()
                 if r["kind"] == "decision" and key in mapping[r["key"]]]
        if (len(prior) == 1 and prior[0][0] == key and mapping[key] == [key]
                and all(same_input(p) and mapping[p] == [p] for p in base[key]["reads"])
                and related(base, key) == related(nodes, key)):
            if key in sources:
                proofs[key] = deepcopy(sources[key])
            continue
        elements, evidence = _elements(prior, sources, mapping, key)
        reads, rules, logic = list(node.get("reads", [])), {}, {}
        used = set()
        for ident, fn in nodes.items():
            if fn.get("target") != key or fn["kind"] not in ("function", "action"):
                continue
            reads.extend(fn.get("reads", []))
            if fn.get("functionKind") != "logic":
                continue
            for line, link in zip(clauses(fn["description"]), fn["bindings"], strict=True):
                sig = fingerprint(line)
                old = next(((d, card["review"]["rules"][sig]) for d, card in prior
                            if sig in card.get("review", {}).get("rules", {})), None)
                if not (old or link["reads"] or link["writes"] or ident in citations):
                    continue
                # A rewritten clause never borrows proof from the old clause at that position.
                if ident in citations:
                    basis, refs = "inferred", citations[ident]
                elif old:
                    basis = old[1]["basis"]
                    refs = sources.get(old[0], {}).get("logic", {}).get(sig, [])
                else:
                    basis, refs = "open", []
                candidate = {**link, "basis": basis}
                require(sig not in rules or rules[sig] == candidate, "同一句判断对应了不同字段")
                rules[sig] = candidate
                logic[sig] = deepcopy(refs)
                reads.extend(link["reads"])
                used.update(link["writes"])
        for old, r in prior:
            active = {fingerprint(line) for card in items.values() if cards.is_logic(card)
                      and card.get("target") == old for line in clauses(card["body"])}
            for sig, rule in r.get("review", {}).get("rules", {}).items():
                if sig not in active:
                    continue
                for path in rule["writes"]:
                    destinations = mapping.get(path, [])
                    # A split field can be distributed across several clauses.
                    if destinations:
                        assigned = set(destinations) & {key + "." + f["key"] for f in parent["properties"]}
                        if assigned or len(mapping[old]) == 1:
                            require((assigned or set(destinations)) & used, "迁移后结果失去全部判断依据 · " + path)
        if not (elements or rules or reads or any("review" in r for _, r in prior)):
            continue
        if not elements:
            elements = [{"group": "业务判断", "name": node["label"], "listed": False,
                         "results": [key + "." + p["key"] for p in parent["properties"]]}]
            evidence = [[]]
        # Never silently drop a mandatory lookup when a decision or one of
        # its input fields is renamed. A split needs an explicit reassessment.
        terms, fields, wording = [], [], {}
        for old, card in prior:
            if needs := card.get("review", {}).get("wikiNeeds"):
                require(len(mapping[old]) == 1 and all(
                            same_input(p) or p in confirmed and len(mapping.get(p, ())) == 1 for p in needs["fields"]),
                        "请先核对拆分或变更涉及的必查条件")
                terms.extend(needs["terms"])
                for term in needs["terms"]:
                    word = needs.get("aliases", {}).get(term, term)
                    require(wording.setdefault(term, word) == word, "合并前请统一同一知识原词对应的判断用语")
                fields.extend(mapping[p][0] for p in needs["fields"])
        paths = _unique([*reads, *fields])
        parent["review"] = {"elements": elements, "reads": paths, "rules": rules}
        if terms or fields:
            parent["review"]["wikiNeeds"] = {"terms": _unique(terms), "fields": _unique(fields)}
            if aliases := {term: word for term, word in wording.items() if term != word}:
                parent["review"]["wikiNeeds"]["aliases"] = aliases
        inputs = {p: [] for p in paths}
        for old, _ in prior:
            for path, points in sources.get(old, {}).get("inputs", {}).items():
                # A split is not evidence for both new meanings.
                if same_input(path) and mapping[path][0] in inputs:
                    current = inputs[mapping[path][0]]
                    current.extend(deepcopy(v) for v in points if v not in current)
        proofs[key] = {"inputs": inputs, "logic": logic, "elements": evidence}
    return proofs


def migrate(items, edits, sources, citations, confirmed=()):
    """Only a reviewer may confirm that a mandatory lookup still holds for a reworded field."""
    nodes = resolve(edits)
    _check_structure(nodes)
    after = _build_cards(items, nodes)
    mapping = edits.mapping()
    for handle, dest in edits.ids.items():
        if handle in items and handle != dest and items[handle]["kind"] == "function":
            # Legacy calculation cards obtain their kind from the learned template.
            after[dest]["originalKey"] = items[handle].get("originalKey", items[handle]["key"])
    for key, node in nodes.items():
        if node["kind"] == "question" and node.get("target") and edits.base.get(key) != node:
            after[key]["requirement"] = True
    proofs = _review(items, after, nodes, mapping, sources, citations, edits.base, confirmed)
    return after, proofs
