"""Evidence-bound proposals during ordinary study and explicit review of existing learning."""

from __future__ import annotations

from copy import copy

from ....ontology import require
from ....sources import fingerprint
from ...definition import encode
from .. import cards, decisions, induction, trial
from . import inventory, propose, validate

INSTRUCTION = """
同时自主检查本体。对照 ontology 的现状和原文，找出缺少或已不准确的对象、属性定义、关系及判断依赖。
识别同物异名、同名异物、已废弃或错误归属的定义。单个项目缺值、一次未出现、仅有图像猜测都不能说明应删除。
trialOnly 为 true 的纪要或答复仅限本轮试验，保留适用范围，不得据此推断通用规则。
在返回对象中另加 evolution 数组。没有充分依据或未提供 ontology 时填 []。只提出可复用的改动，不得宣称生效。
每项严格使用 {"op":"modify","kind":"object","from":["原标识"],"to":[{"id":"原标识","description":"新的完整定义"}],
"why":"证据如何改变口径及其边界","test":"复验案例与具体预期","evidence":[1]}。evidence 仅填本次 evolutionEvidence 的原文编号。
op 取 add(无来源到一个新项)、modify(一个到同一标识)、delete(一个到空)、merge(多个到一个)、split(一个到多个)。
from 和 to 都是数组。只能引用目录原标识，新项用本组唯一的 +1、+2 等临时编号，可相互引用。已有项只写要改的字段。
新定义写 label、description，另按 kind 填以下内容。对象 object 要 identity，属性 property 要 owner、type、unit。
关系 relation 要 start、target、role，普通对象关系为 relation，决策到输入或上游为 input，决策到输出对象为 output。
决策 decision 可有 reads，须配齐关系与逻辑。规则 function 要 target 和 functionKind，check 或 calculation 填 reads，
logic 按句号、分号、换行逐句给 bindings 数组，每句含 reads 和 writes。动作 action 要 target、reads、writes、outputs(产出名称数组)。
交付问题 question 可填 target。读写均为属性完整标识数组。属性类型限 string、number、integer、boolean、array、object。
对象动作只写本对象属性。对象规则或动作不读决策结果。跨对象写入或使用上游判断请挂在声明了相应读写范围的决策上。
修改属性类型或单位时要逐个复核引用方，即便路径不变也要明确给出受影响的 reads、writes 或 bindings。
同步修订全部受影响的引用。合并会自动改指，冲突属性与重复关系需明确处理。拆分在操作中加 routes 对象，逐项把原引用方标识
（含所拥有的属性、关系及读写方）映到一个去向，或显式修改引用；不能猜测分配。删除前移走仍使用的属性、关系和规则。
每个来源只操作一次，整组最多 64 项，须能一起成立。不可把原文地址、项目答案、私有名称、代码或命令写入定义，不得赋权或批准。
"""


def _size(data):
    return len(encode(data).encode())


def context(items, budget=180_000):
    """Keep identifiers and connections even when prose needs to be abbreviated."""
    if not any(i["kind"] == "object" for i in items.values()) or any(
            i.get("origin") == "delivery" for i in items.values()):
        return {}
    nodes = inventory(items)
    if _size(nodes) <= budget:
        return {"ontology": nodes}
    for row in nodes.values():
        row.pop("description", None)
    if _size(nodes) <= budget:
        return {"ontology": nodes, "ontologyLimit": "仅含名称和依赖，缺少完整定义时不猜改。"}
    return {"ontologyLimit": "目录过长，请使用分段本体复查。"}


def _reindex(rows, presented, items):
    """DORA can append inputs, shifting the positional edge keys after the model saw them."""
    original = {k: v for k, v in presented.items() if v["kind"] == "relation"}
    updated = {k: v for k, v in items.items() if v["kind"] == "relation"}

    def edge(key):
        if not key.startswith("relation-"):
            return key
        require(key in original, "仅可引用本次看到的关系 · " + key)
        old = {k: v for k, v in original[key].items() if k not in ("key", "id")}
        matches = [name for name, row in updated.items() if all(row.get(k) == v for k, v in old.items())]
        if key in matches:
            return key
        require(len(matches) == 1, "访谈修订后无法唯一定位原关系 · " + key)
        return matches[0]

    for edit in rows:
        edit["from"] = [edge(key) for key in edit["from"]]
        edit["to"] = [{**item, "id": edge(item["id"])} for item in edit["to"]]
        if "routes" in edit:
            edit["routes"] = {edge(k): edge(v) for k, v in edit["routes"].items()}


def packet(items, reply, points, *, presented=None):
    """Translate only presented integer keys, including non-first incremental windows."""
    operations = reply.get("evolution", [])
    if operations == []:
        return None
    require(type(operations) is list and points, "本体提案缺少原文依据或操作列表")
    indexes = {k: i for i, k in enumerate(points, 1)}
    rows = []
    for edit in operations:
        require(type(edit) is dict and type(edit.get("evidence")) is list and all(
            type(n) is int and n in points for n in edit["evidence"]), "本体提案必须引用本段原文编号")
        rows.append({**edit, "evidence": [indexes[n] for n in edit["evidence"]]})
    evidence = list(points.values())
    if presented is not None:
        validate(rows, evidence)
        _reindex(rows, presented, items)
    return propose(items, rows, evidence)


def answers(records):
    for i, row in enumerate(records, 1):
        yield {"kind": "interview", "ref": row["decision"], "location": "response:" + str(i),
               "quote": row["answer"], "simulated": row["simulated"], "plan": row["plan"], "by": row["by"],
               **({"trialOnly": True} if row.get("trialOnly") else {})}


def confirmed_notes(notes):
    """Confirmed findings only, with stable note references. No chat turn or model suggestion."""
    for note in notes:
        if note.get("benchmark") and note.get("audit") and note.get("thread"):
            yield {"kind": "interview", "location": "note:" + note["thread"], "quote": note["answer"],
                   "ref": note["decision"], "simulated": note["simulated"], "by": note["by"],
                   "time": note["time"], "case": note.get("case", ""), "audit": note["audit"],
                   **({"trialOnly": True} if note.get("trialOnly") else {})}


def evidence(s, records=()):
    """Only the learning view. Withheld data, the element list and model summaries cannot authorize an edit."""
    yield from answers(records)
    meta = {f["ref"]: f["sha256"] for f in s.manifest["files"]}
    for point in decisions.evidence_index(s)[1].values():
        if point["kind"] != "visual":
            yield {**point, "sha": meta[point["ref"]]}


def window(s, records=()):
    """A bounded cross-section for the synthesis turn. Full scans iterate all batches."""
    points, size = list(evidence(s, records)), 0
    selected = {}
    # Keep interview records first, then sample the entire index deterministically.
    count = min(len(points), max(160, len(records)))
    rest = count - len(records)
    for i in range(count):
        n = i if i < len(records) else len(records) + (i-len(records))*(len(points)-len(records)-1)//max(1, rest-1)
        row = points[n]
        size += _size(row) + 10
        if size > 72_000:
            break
        selected[i+1] = row
    return selected


def candidate_cards(s, result):
    return cards.from_project(induction.application({"requirements": trial.requirements(s), **result}, s.goal))


def bind(s, tag, reply, items, points, *, presented=None):
    """Seal the exact mapping while the authorized model turn and its evidence are in scope."""
    if reply.get("evolution"):
        proposal = packet(items, reply, points, presented=presented)
        require(s.verified_turn(tag) == reply, "提案与原始模型答复不一致")
        s.put("evolution-bindings/" + tag, {
            "presented": fingerprint(presented or items),
            "proposal": proposal["id"], "turn": fingerprint(reply), "evidence": fingerprint(points),
            "receipt": fingerprint(s.get("receipts/" + tag)), "source": fingerprint(s.manifest),
        })


def authenticate(s, tag, reply, *, transferred=False):
    """A team handoff checks original calls at the source and carries only the small binding."""
    binding = s.get("evolution-bindings/" + tag)
    require(binding["turn"] == fingerprint(reply) and binding["source"] == fingerprint(s.manifest),
            "提案原始答复或学习材料已经变化")
    if not transferred or (s.path / "receipts" / (tag + ".json")).is_file():
        require(s.verified_turn(tag) == reply and binding["receipt"] == fingerprint(s.get("receipts/" + tag)),
                "提案模型回执已经变化")
    return binding


def recover(s, tag, reply, points, *, transferred=False):
    """Rebuild from the presented catalog and the exact same-turn revisions only."""
    from .. import interview

    binding = authenticate(s, tag, reply, transferred=transferred)
    presented = candidate_cards(s, interview.baseline(s))
    require(binding["presented"] == fingerprint(presented), "提案所见的原始本体已变化")
    if tag == "distill":
        proposal = packet(candidate_cards(s, s.get("revised")), reply, points, presented=presented)
    else:
        proposal = packet(presented, reply, points)
    require(binding["proposal"] == proposal["id"] and binding["evidence"] == fingerprint(points),
            "本体提案的原文编号、答复或基线已变化")
    return proposal


def proposals(s, status, *, transferred=False):
    """Reproduce the original evidence mapping without rebasing onto a later definition."""
    for field, tag in (("interview", "interview"), ("changes", "distill")):
        reply = status.get(field, {})
        if reply.get("evolution", []) != []:
            points = window(s, status.get("answers", []) if tag == "distill" else ())
            yield recover(s, tag, reply, points, transferred=transferred)


def _batches(pairs, budget):
    batch, size = {}, 0
    for key, row in pairs:
        amount = _size([key, row]) + 4
        require(amount <= budget, "单条本体定义或原文过长，请拆分后再复查")
        if batch and size + amount > budget:
            yield batch
            batch, size = {}, 0
        batch[key] = row
        size += amount
    if batch:
        yield batch


def scan(s, folder, items, points, *, previous=None):
    """Isolate full-review model receipts from all original learning turns and blind experiments."""
    worker = copy(s)
    # Retry an interrupted scan in place, but do not reuse a completed model answer
    # on a new explicitly authorized review. Review reasons stay in the host.
    number = (previous or {}).get("round", 0) + 1
    worker.path, worker.accepted = folder / f"scan-{number}", {}
    worker.reading, worker.visual = None, None
    nodes = inventory(items)
    require(nodes and not any(i.get("origin") == "delivery" for i in items.values()), "缺少可复查的学习定义")
    blocks = list(_batches(nodes.items(), 180_000))
    result, seen, count = [], set(), 0
    for batch in _batches(enumerate(points, 1), 90_000):
        count += len(batch)
        # Signatures, chat ids and notes' authors are for attribution in the
        # host. The model only needs the confirmed wording and its scope.
        visible = {n: {k: v for k, v in point.items() if k in ("quote", "kind", "ref", "case", "simulated", "trialOnly")}
                   if point.get("kind") == "interview" else point for n, point in batch.items()}
        for part, section in enumerate(blocks, 1):
            data = {"ontology": section, "section": [part, len(blocks)], "evolutionEvidence": visible}
            instruction = ("请对已有 Agent 进行本体复查。只返回包含 evolution 的 JSON 对象。"
                           "若 section 为部分目录，不因本段未见推断某定义不存在。依据不足不提议。" + INSTRUCTION)
            tag = "evolution-" + fingerprint(data)[:24]

            def check(reply, batch=batch):
                require(type(reply) is dict and set(reply) == {"evolution"}, "请只返回本体操作")
                packet(items, reply, batch)

            reply = worker.call(tag, instruction, data, check=check)
            require(worker.verified_turn(tag) == reply, "复查回执与提案不一致")
            proposal = packet(items, reply, batch)
            if proposal and proposal["id"] not in seen:
                result.append(proposal)
                seen.add(proposal["id"])
    require(count, "没有可以核对的学习原文")
    return {"evolution": result, "passages": count, "sections": len(blocks), "base": fingerprint(items),
            "round": number}
