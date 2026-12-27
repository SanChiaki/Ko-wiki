"""Translate reviewed findings to bounded, inspectable edits. No commit or evaluation authority."""

from __future__ import annotations

from copy import copy, deepcopy
from pathlib import Path

from ...ontology import property_ref, require, text
from ...sources import fingerprint
from ..decision_review import clauses
from .cards import is_logic, wording
from .evolution import learning

INSTRUCTION = """
你为业务专家整理一份最小的通用修订，供其逐项核对。只处理提供的已确认纪要和可直接核对的修订。
访谈中的假设、模拟、待证事实不能变成确定的项目值。意见矛盾时保留待核。不要改变不相关的条件或其他要素。
模拟纪要已在隔离的模拟草稿中确认，允许在该草稿中试用纪要提出的条件判断。个案事实、行业规范和企业批准仍不可推定。
逐条对照确认的纪要。无法据此修订的内容在 pending 中说明理由。既有判断与新纪要不一致时，同步检查同一决策的其他表述。
修正实际起作用的判断、关联属性以及受影响的动作和校核说明，避免新旧说明矛盾。尽量复用现有属性。
核对每条输入的原始含义与引用，表头只是取数线索。缺少对应依据则给空数组。写进定义的内容必须跨项目可用。
不要写本次数据、个案答案、人物、编号、资料名、物理位置、字段代号或公式。用业务语言，不编造规范。
只输出 {"summary":"改什么和为什么","pending":["仍未解决的边界"],"fields":[
{"id":"N1","owner":"对象编号","label":"新属性名","type":"string、number、integer 或 boolean 之一",
"unit":"没有则空串","description":"属性含义、口径及边界"}],
"bindings":{"I1":["H1"],"N1":[]},
"edits":{"L1":{"text":"该条替换后的完整说明","reads":["I1","N1"],"writes":["O1"],"basis":["E1"]}}}。
这份局部修订只列变化项，保留已有属性和对象。fields 是确实缺失的新输入属性，只能加到 owners 中，编号 N1、N2 依次编排。
bindings 用输入编号关联当前项目给出的 headers 编号，可用空数组撤销不合适的原引用。不要把不同含义的列混绑。
edits 每项只替换一个已给出的 targets 编号。L 表示判断语句，需保留该句仍适用的内容及正确的读写关系，末尾加句号。
A 表示动作，F 是校核说明。reads 从 inputs 或新属性中选，writes 从 outputs 选，F 的 writes 留空。
核对原有读写关联，不能丢掉已有依据的结果。对每项受到影响的结果标明对应的判断语句，动作不替代判断依据。
每条语句只关联实际依赖的属性和实际影响的结果，不平摊整个要素的属性。未涉及的语句勿改。
basis 必须逐条指定一项或多项已提供的依据 E 编号。不要将未经专家回答的其他问题一并裁决。
没有依据的修改不提，保留为 pending。所有新增属性均应被本次判断或动作引用。无变化的分组给空列表或空对象。
只有现有对象无法表达已确认的独立业务实体时，可选填顶层 objects 数组，每项为
{"id":"X1","label":"对象名称","description":"业务含义","identity":"如何唯一识别","basis":["E1"]}。
新实体必须有自己独立的标识。会自动关联为本次决策的输入，须由 fields 在该对象上增加实际用到的属性。
只有需要在输入对象之间补充真实业务关系时才加顶层 relations 数组，每项为
{"from":"B1","to":"X1","label":"关系名称","description":"何时成立","basis":["E1"]}。
对象与关系都要引用确认过的访谈，不从统计相关性推断业务关系。不重复建模，避免将状态、条件或输出建成对象。
"""


def headers(source, case):
    """Expose only authorized input headers of this case. Bind original addresses on the host."""
    groups = source.manifest.get("groups", {})
    rows = {}
    for table, tab in source.inputs.profile.items():
        if groups.get(tab["ref"], {}).get("case", "") != case:
            continue
        for col, (label, count, *_) in tab["columns"].items():
            if not label:
                continue
            original = source.inputs.origin(table, 1, col)
            if original["value"] is not None:
                rows[f"H{len(rows)+1}"] = {
                    "ref": tab["ref"], "location": original["location"], "quote": str(original["value"]),
                    "kind": "input", "column": col, "present": count,
                }
    return rows


def support(audit, notes, selected):
    """Only approved notes and directly checkable recommendations. Exclude unanswered hypotheses."""
    require(audit["digest"] == fingerprint({k: v for k, v in audit.items() if k != "digest"}),
            "复盘内容已经变更")
    evidence = []
    for note in notes:
        index = note["findingIndex"]
        require(note["audit"] == audit["digest"] and type(index) is int and 0 <= index < len(audit["findings"])
                and audit["findings"][index]["kind"] == "ask" and text(note["answer"]), "访谈纪要与复盘问题不一致")
        evidence.append({"kind": "interview", "by": note["by"], "time": note["time"], "quote": note["answer"],
                         "simulated": note["simulated"], "thread": note["thread"], "pending": note.get("pending", [])})
    require(isinstance(selected, list) and all(type(i) is int and 0 <= i < len(audit["findings"])
            and audit["findings"][i]["kind"] == "revise" for i in selected)
            and len(set(selected)) == len(selected), "只能纳入已核对的修订建议")
    for index in selected:
        finding = audit["findings"][index]
        evidence.append({"kind": "edit", "by": "Agent 复盘建议", "quote": finding["why"] + "\n" + finding["next"],
                         "audit": audit["digest"], "refs": finding["refs"]})
    require(evidence, "请先确认一项访谈纪要，或选择有原始依据的修订")
    return {f"E{i}": row for i, row in enumerate(evidence, 1)}


def _index(cards, graph, decision, audit):
    row = graph["decisions"][decision]
    parent = cards["decision-" + decision]
    require(parent.get("review"), "请先建立决策的要素与属性索引")
    owners = {f"B{i}": key for i, key in enumerate(row["inputs"], 1)}
    reads = {k: item["field"] for k, item in audit["definition"]["inputs"].items()}
    writes, labels = {}, {}
    for refs, table, prefix in ((row["inputs"] + row["depends"], reads, "I"),
                                ([decision] + row["outputs"], writes, "O")):
        for owner in refs:
            card = cards.get("object-" + owner) or cards["decision-" + owner]
            for prop in card["properties"]:
                path = owner + "." + prop["key"]
                if path not in table.values():
                    table[prefix + str(len(table) + 1)] = path
                labels[path] = card["title"] + "." + prop["label"]
    targets = {}
    for item in cards.values():
        if item.get("target") != decision:
            continue
        prefix = "L" if is_logic(item) else {"action": "A", "function": "F"}.get(item["kind"])
        if not prefix:
            continue
        if prefix == "F" and not any(f["id"] == item["key"] and f.get("kind") == "check"
                                     for f in row["functions"]):
            continue
        for i, part in enumerate(clauses(item["body"]) if prefix == "L" else [item["body"]]):
            handle = prefix + str(1 + sum(k.startswith(prefix) for k in targets))
            targets[handle] = (item["id"], i, part)
    return owners, reads, writes, labels, targets


def _links(cards, key, target, reads, writes):
    card_id, _, body = target
    card = cards[card_id]
    owner = card["key"].partition(".")[0]
    if is_logic(card):
        link = cards["decision-" + key]["review"]["rules"].get(fingerprint(body), {})
        inputs, outputs = link.get("reads", []), link.get("writes", [])
    else:
        inputs = [property_ref(owner, p) for p in card.get("reads", [])]
        outputs = [property_ref(owner, p) for p in card.get("result_fields", [])]
    return {"text": body, "reads": [k for k, p in reads.items() if p in inputs],
            "writes": [k for k, p in writes.items() if p in outputs]}


def _refs(keys, rows):
    require(type(keys) is list and len(keys) == len(set(keys)) and all(k in rows for k in keys),
            "只能引用给定且不重复的编号，请核对 " + str(keys)[:160])
    return [rows[k] for k in keys]


def _local(card, paths):
    owner = card["key"].split(".")[0] + "."
    return [p.removeprefix(owner) for p in paths]


def _structure(cards, key, owners, answer, basis):
    """Extend only the active decision's input neighborhood. Allocate every key locally."""
    additions, preview = {}, []
    module = key.partition(".")[0]
    objects, relations = answer.get("objects", []), answer.get("relations", [])
    require(isinstance(objects, list) and isinstance(relations, list), "请分别列出对象和关系")

    def cite(row):
        require(any(v["kind"] == "interview" for v in _refs(row["basis"], basis)),
                "新增实体或关系须有已确认的访谈依据")

    def make(kind, title, description, start="", target="", role="", identity=""):
        ident = module + "." + kind + "-" + fingerprint([title, start, target])[:16]
        token = kind + "-" + ident
        require(token not in cards and token not in additions, "请复用已有对象或关系")
        row = {"id": token, "key": ident, "kind": kind, "title": title, "body": description, "origin": "expert"}
        if kind == "object":
            row.update(identity=identity, properties=[])
        else:
            row.update(start=start, target=target, role=role)
        additions[token] = row
        return ident

    names = {k: cards["object-" + v]["title"] for k, v in owners.items()}
    existing = {c["title"] for c in cards.values() if c["kind"] in ("object", "decision")}
    for i, row in enumerate(objects, 1):
        alias = f"X{i}"
        require(set(row) == {"id", "label", "description", "identity", "basis"} and row["id"] == alias,
                "请为新输入对象依次编号")
        cite(row)
        label, desc, identity = wording(row["label"], 100), wording(row["description"], 320), wording(row["identity"], 280)
        require(label not in existing, "同名对象已存在，请复用已有定义")
        existing.add(label)
        names[alias] = label
        owners[alias] = make("object", label, desc, identity=identity)
        make("relation", "读取" + label, "", key, owners[alias], "input")
        preview.append({"kind": "输入对象", "title": label, "before": "", "after": desc + " · 标识为" + identity,
                        "basis": row["basis"]})
    links = {(c["start"], c["title"], c["target"]) for c in cards.values() if c["kind"] == "relation"}
    for row in relations:
        require(set(row) == {"from", "to", "label", "description", "basis"}, "请指定关系两端、名称和依据")
        cite(row)
        left, right = _refs([row["from"], row["to"]], owners)
        title, desc = wording(row["label"], 100), wording(row["description"], 320)
        require((left, title, right) not in links, "不能重复增加关系")
        make("relation", title, desc, left, right, "relation")
        caption = names[row["from"]] + " → " + title + " → " + names[row["to"]]
        preview.append({"kind": "关系", "title": caption, "before": "", "after": desc, "basis": row["basis"]})
    return additions, preview


def project(cards, graph, key, audit, proof, basis, citations, answer, *, input_refs=None):
    """Compile only allowed differences. All other cards, field types and results are immutable."""
    owners, reads, writes, labels, targets = _index(cards, graph, key, audit)
    require(set(answer) - {"objects", "relations"} == {"summary", "pending", "fields", "bindings", "edits"} and
            text(answer["summary"]) and len(answer["summary"]) <= 1200 and
            type(answer["pending"]) is list and all(text(p) and len(p) <= 600 for p in answer["pending"])
            and type(answer["edits"]) is dict and type(answer["bindings"]) is dict
            and type(answer["fields"]) is list and len(answer["fields"]) <= 24, "请核对修订包与待核事项")
    changes, preview = _structure(cards, key, owners, answer, basis)
    touched = set()
    origins = deepcopy(proof)
    bindings = origins.setdefault("inputs", {})
    logic = origins.setdefault("logic", {})
    parent_id = "decision-" + key
    parent = deepcopy(cards[parent_id])
    note = parent["review"]
    for i, row in enumerate(answer["fields"], 1):
        alias = f"N{i}"
        require(set(row) == {"id", "owner", "label", "type", "unit", "description"}
                and row["id"] == alias and row["owner"] in owners and
                row["type"] in ("integer", "number", "boolean", "string"), "请按顺序添加已有输入对象的属性")
        owner = owners[row["owner"]]
        card_id = "object-" + owner
        if card_id not in changes:
            changes[card_id] = deepcopy(cards[card_id])
        card = changes[card_id]
        label = wording(row["label"], 100)
        unit = wording(row["unit"], 40) if row["unit"] else ""
        ident = "field-" + fingerprint([owner, label])[:16]
        require(len(card["properties"]) < 180 and not any(p["label"] == label or p["key"] == ident
                for p in card["properties"]), "请复用已有属性，不要重复新增")
        description = wording(row["description"], 320)
        card["properties"].append({"key": ident, "label": label, "type": row["type"],
                                   "unit": unit, "description": description})
        path = reads[alias] = owner + "." + ident
        labels[path] = card["title"] + "." + label
        preview.append({"kind": "属性", "title": labels[path], "before": "", "after": description,
                        "type": row["type"], "unit": unit})
    require(all(row["properties"] for row in changes.values() if row["kind"] == "object"),
            "每个新对象均应包含影响判断的属性")
    for alias, refs in answer["bindings"].items():
        require(alias in reads, "仅能更新当前决策的输入取证")
        path = reads[alias]
        existing = bindings.get(path, [])
        old = [v for v in existing if input_refs is None or v.get("ref") in input_refs]
        keep = [v for v in existing if v not in old]
        selected = _refs(refs, citations)
        require(len(selected) <= 32, "请核对需要的项目原文")
        if selected != old:
            def where(rows):
                return "、".join(f"{v.get('location', '')} {v['quote']}" for v in rows) or "无直接取证"

            preview.append({"kind": "取证", "title": labels[path], "before": where(old), "after": where(selected)})
            bindings[path] = keep + selected
    replaced = {}
    for handle, edit in answer["edits"].items():
        require(handle in targets and set(edit) == {"text", "reads", "writes", "basis"},
                "只允许修订给定的语句、动作和校核说明")
        card_id, index, old = targets[handle]
        card = changes.setdefault(card_id, deepcopy(cards[card_id]))
        read = _refs(edit["reads"], reads)
        write = _refs(edit["writes"], writes)
        evidence = _refs(edit["basis"], basis)
        require(evidence and (not write if handle.startswith("F") else write), "请核对修改依据和结果归属")
        touched.update(read)
        body = wording(edit["text"], 2000)
        if handle.startswith("L"):
            if not body.endswith(("。", "！", "？", "；")):
                body += "。"
            replaced.setdefault(card_id, {})[index] = (body, read, write, evidence)
        else:
            card.update(body=body, reads=_local(card, read))
            if handle.startswith("A"):
                card["result_fields"] = _local(card, write)
        previous = _links(cards, key, targets[handle], reads, writes)
        preview.append({"kind": {"F": "校核", "L": "判断", "A": "动作"}[handle[0]],
                        "title": card["title"], "before": old, "after": body, "basis": edit["basis"],
                        "priorReads": [labels[reads[k]] for k in previous["reads"]],
                        "priorWrites": [labels[writes[k]] for k in previous["writes"]],
                        "reads": [labels[p] for p in read], "writes": [labels[p] for p in write]})
    require(all(p in touched for k, p in reads.items() if k.startswith("N")), "请将新增属性关联到对应判断或动作")
    for card_id, lines in replaced.items():
        old = clauses(cards[card_id]["body"])
        for index in lines:
            sig = fingerprint(old[index])
            note["rules"].pop(sig, None)
            logic.pop(sig, None)
        for index, (body, read, write, evidence) in lines.items():
            old[index] = body
            for clause in clauses(body):
                sig = fingerprint(clause)
                require(sig not in note["rules"], "请避免重复判断语句")
                note["rules"][sig] = {"reads": read, "writes": write, "basis": "inferred"}
                logic[sig] = evidence
        changes[card_id]["body"] = "\n".join(old)
        require(len(changes[card_id]["body"]) <= 5200, "请缩短判断逻辑")
    prior = {p for r in cards[parent_id]["review"]["rules"].values() for p in r["writes"]}
    linked = {p for r in note["rules"].values() for p in r["writes"]}
    lost = [k for k, p in writes.items() if p in prior - linked]
    require(not lost, "修订后有结果失去全部判断依据，请核对关联 " + "、".join(lost))
    note["reads"] = list(dict.fromkeys([*note["reads"], *[p for p in reads.values() if p in touched or bindings.get(p)]]))
    changes[parent_id] = parent
    changes = {k: v for k, v in changes.items() if cards.get(k) != v}
    used = {ref for row in preview for ref in row.get("basis", [])}
    unused = [row["quote"] for ref, row in basis.items() if row["kind"] == "interview" and ref not in used]
    return {"cards": changes, "proof": origins, "preview": preview, "unusedNotes": unused, "summary": answer["summary"],
            "pending": answer["pending"], "evidence": basis}


def propose(source, folder, cards, bundle, report, audit, proof, notes, *, selected=None, returned=None):
    require(audit["report"] == fingerprint(report) and audit["agent"] == bundle["digest"] == report["agent"]
            and all(n["decision"] == report["decision"] for n in notes), "请核对原评测、纪要与当前版本")
    graph, key = bundle["graph"], report["decision"]
    basis = support(audit, notes, [] if selected is None else selected)
    for row in basis.values():
        row["case"] = report["case"]
    owners, reads, writes, labels, targets = _index(cards, graph, key, audit)
    citations = headers(source, report["case"])
    input_refs = {f["ref"] for f in source.manifest["files"] if f["role"] == "input"
                  and source.manifest.get("groups", {}).get(f["ref"], {}).get("case", "") == report["case"]}
    data = {
        "subject": report["element"] or report["name"],
        "evidence": {k: {f: v[f] for f in ("quote", "pending", "simulated") if f in v} for k, v in basis.items()},
        "owners": {k: cards["object-" + owner]["title"] for k, owner in owners.items()},
        "inputs": {k: labels[v] for k, v in reads.items()}, "outputs": {k: labels[v] for k, v in writes.items()},
        "targets": {k: _links(cards, key, target, reads, writes) for k, target in targets.items()},
        "headers": {k: [v["ref"], v["location"], v["quote"], v["present"]] for k, v in citations.items()},
        "bindings": {k: [v["quote"] for v in proof.get("inputs", {}).get(path, []) if v.get("ref") in input_refs]
                     for k, path in reads.items()},
    }
    if returned:
        data["review"] = returned
    session = copy(source)
    session.path, session.accepted, session.manifest = Path(folder), {}, {}

    # Cross-definition edits have a separate review and replay path. Only a
    # confirmed note may support one. Selected model findings are not testimony.
    extension = ""
    points = dict(enumerate(learning.confirmed_notes(notes), 1))
    if points:
        context = learning.context(cards)
        if "ontology" in context:
            data.update(context)
            data["evolutionEvidence"] = {n: {k: v[k] for k in ("quote", "simulated", "trialOnly") if k in v}
                                         for n, v in points.items()}
            extension = learning.INSTRUCTION + """
若确认纪要需要修订现有属性、处理废弃对象或跨对象迁移，请单独返回 {"evolution":[...]}。
仅用本次 evolutionEvidence 编号引用确认过的纪要。它会单独提交全局回放与复核。
两种提案不可混用。可以在局部修订中解决时沿用原格式，省略 evolution。"""
    def parse(obj):
        if obj.get("evolution"):
            require(extension and set(obj) == {"evolution"}, "跨定义修订需要已确认纪要，并须单独提交")
            return {"evolution": learning.packet(cards, obj, points)}
        return project(cards, graph, key, audit, proof, basis, citations,
                       {k: v for k, v in obj.items() if k != "evolution" or v != []}, input_refs=input_refs)

    review = """
review 是上一版待审提案及退回意见。原定义尚未修改。请对照已确认纪要，解决退回原因并检查类似矛盾。
重新按原定义给出完整修订包，包括上版已有依据且仍适用的修改。退回意见不能替代新的事实或批准。
""" if returned else ""
    reply = session.call("decision-amendment", INSTRUCTION + review + extension, data, check=parse)
    session.verified_turn("decision-amendment")
    return {**parse(reply), "receipts": session.accepted, "audit": audit["digest"], "agent": bundle["digest"]}
