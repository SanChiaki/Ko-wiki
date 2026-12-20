"""DORA input validation and backward-compatible two-file export.

New projects use acquisition.propose() for ontology objects and Markdown
methods. The legacy merge() API below is retained for existing integrations.

Two layers, two files, aligned with Palantir's ontology:

- dora/ontology.yaml  the ontology. Four kinds of definition, shared by every agent:
                      object types (with properties; is_a works like Palantir's interfaces), link types,
                      action types (what they edit, create, output; which checks must pass first) and
                      functions (checks and calculations: anything with one right answer).
- dora/jobs.yaml      the job layer above it: decisions and the principles they share. A decision only
                      references the ontology (the five questions: what, why, who, where, how). It never
                      defines objects or rules and never edits data itself; the action it picks does.

Each run of a decision in a project is a record (dora/records/*.yaml): what was chosen, its status
(assumed or settled), the other records it rests on, and where it came from.

Cards live in the host project (default ./dora/cards/*.yaml), not in the knowledge base. A card is
the form a decision takes while an expert reviews it; merge splits it into the two layers. The
procedure is kowiki/protocols/interview.md. Nothing here calls an LLM: the tool checks structure,
classifies each item for the two-source check, and does the bookkeeping of merging. Deciding whether
two objects are really the same thing is left to a person.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from .core import ID_PATTERN, Problem
from .registry import read_yaml

CARDS_DIR = "cards"
RECORDS_DIR = "records"
LEGACY_KNOWLEDGE = "knowledge.yaml"  # before the single ontology: classes lived here
APPROVED = "ontology.yaml"
JOBS = "jobs.yaml"
DRAFT = "ontology.draft.yaml"
JOBS_DRAFT = "jobs.draft.yaml"
REPORT = "merge-report.md"

STATUS = ("draft", "interviewing", "confirmed")
BASIS = ("doc", "case", "guess", "expert")
VERDICT = ("ok", "fixed", "removed", "added")
KIND = ("hard", "preference", "calculation")
LEVEL = ("product", "company", "project")
SECTIONS = {"objects": "name", "links": "link", "relations": "statement", "actions": "do"}
RECORD_STATUS = ("assumed", "settled")
REVIEW = ("accepted", "edited", "rejected")

CATEGORY_LABEL = {
    "both": "两边一致",
    "expert_only": "只有专家说",
    "doc_only": "只有文档写",
    "conflict": "两边冲突",
    "guess_rejected": "猜错已删",
    "pending": "还没确认",
}


def category(item: dict) -> str:
    """Two-source check: where an item came from (basis) against what the expert said (verdict)."""
    basis, verdict = item.get("basis"), item.get("verdict") or ""
    if not verdict:
        return "pending"
    if basis == "expert" or verdict == "added":
        return "expert_only"
    if basis == "guess":
        return "guess_rejected" if verdict == "removed" else "expert_only"
    return {"ok": "both", "fixed": "conflict", "removed": "doc_only"}.get(verdict, "pending")


def load(folder: Path) -> list[tuple[Path, object]]:
    cards = []
    for path in sorted((folder / CARDS_DIR).glob("*.yaml")):
        try:
            cards.append((path, read_yaml(path.read_text(encoding="utf-8"))))
        except yaml.YAMLError as exc:
            cards.append((path, exc))
    return cards


def _read_yaml(path: Path) -> dict:
    if not path.exists():
        return {}
    data = read_yaml(path.read_text(encoding="utf-8"))
    return data if isinstance(data, dict) else {}


def _read_classes(path: Path, keys=("objects", "classes")):
    data = _read_yaml(path)
    for key in keys:
        classes = data.get(key)
        if isinstance(classes, dict) and classes:
            return classes
    return None


def load_classes(folder: Path):
    """The object types the cards point at, from the ontology. None when there are none yet.

    They live under `objects` in ontology.yaml. Older projects have them under `classes` (the single
    ontology of 2026-12-17) or in knowledge.yaml (before that); both are still read, and the next merge
    writes them under `objects`.
    """
    classes = _read_classes(folder / APPROVED)
    return classes if classes is not None else _read_classes(folder / LEGACY_KNOWLEDGE, ("classes",))


def legacy_pending(folder: Path) -> bool:
    """knowledge.yaml is still the only place the object types live."""
    return _read_classes(folder / APPROVED) is None and _read_classes(folder / LEGACY_KNOWLEDGE, ("classes",)) is not None


def old_format(folder: Path) -> bool:
    """ontology.yaml still holds classes, rules or decisions: the format before decisions moved to jobs.yaml."""
    data = _read_yaml(folder / APPROVED)
    return any(k in data for k in ("classes", "rules", "decisions"))


def load_links(folder: Path) -> list[dict]:
    links = _read_yaml(folder / APPROVED).get("links") or []
    return [x for x in links if isinstance(x, dict)]


def load_principles(folder: Path) -> dict:
    principles = _read_yaml(folder / JOBS).get("principles") or {}
    return principles if isinstance(principles, dict) else {}


def _class_lookup(knowledge) -> dict[str, str]:
    """Every object type name and alias -> the object type name."""
    out = {}
    for name, cls in (knowledge or {}).items():
        out[_norm(name)] = str(name)
        for alias in (cls or {}).get("aliases") or []:
            out[_norm(alias)] = str(name)
    return out


def _lineage(knowledge, cls: str) -> list[str]:
    """An object type and the types it is a kind of (is_a), nearest first. 热交换器 -> [热交换器, 设备]."""
    lookup, out, todo = _class_lookup(knowledge), [], [str(cls)]
    while todo:
        name = todo.pop(0)
        name = lookup.get(_norm(name), name)
        if name in out:
            continue
        out.append(name)
        parents = ((knowledge or {}).get(name) or {}).get("is_a") or []
        todo += [str(x) for x in (parents if isinstance(parents, list) else [parents])]
    return out


def _properties(knowledge, cls: str) -> set[str]:
    """The properties of an object type, with the ones it inherits through is_a."""
    return {_norm(p) for c in _lineage(knowledge, cls) for p in ((knowledge or {}).get(c) or {}).get("properties") or {}}


def _card_roles(card: dict, lookup: dict) -> dict[str, str]:
    """Every name an object goes by on this card -> its object type (its own name when it has none)."""
    out = {}
    for obj in _live(card.get("objects")):
        cls = obj.get("class")
        for n in _names(obj):
            out[_norm(n)] = lookup.get(_norm(cls), str(cls)) if cls else str(obj["name"])
    return out


def references(card: dict, knowledge) -> tuple[list[dict], list[str]]:
    """Which object types and properties a card points at, and which of them the ontology does not have (gaps).

    Each reference is {kind: class|property, name, where}; gaps are readable lines for a proposal.
    """
    lookup = _class_lookup(knowledge)
    refs, gaps = [], []
    roles = {}
    for obj in _live(card.get("objects")):
        cls = obj.get("class")
        for n in _names(obj):
            roles[_norm(n)] = cls
        if not cls:
            continue
        known = lookup.get(_norm(cls))
        refs.append({"kind": "class", "name": known or str(cls), "where": obj.get("name")})
        cname = known or str(cls)
        if knowledge is not None and not known:
            gaps.append(f"对象类型“{cls}”（卡片 {card.get('id')} 的对象“{obj.get('name')}”）")
        for k in obj.get("keys") or []:
            if not isinstance(k, dict) or not k.get("name"):
                continue
            refs.append({"kind": "property", "name": f"{cname}.{k['name']}", "where": obj.get("name")})
            if knowledge is not None and (not known or _norm(k["name"]) not in _properties(knowledge, known)):
                unit = f"，单位 {k['unit']}" if k.get("unit") else ""
                gaps.append(f"属性“{cname}.{k['name']}”{unit}（卡片 {card.get('id')} 的对象“{obj.get('name')}”）")
    for rel in _live(card.get("relations")):
        for ref in rel.get("properties") or []:
            role, _, prop = str(ref).partition(".")
            cls = roles.get(_norm(role))
            if cls:
                known = lookup.get(_norm(cls))
                cname = known or str(cls)
                refs.append({"kind": "property", "name": f"{cname}.{prop}", "where": rel.get("statement")})
                if knowledge is not None and (not known or _norm(prop) not in _properties(knowledge, known)):
                    gaps.append(f"属性“{cname}.{prop}”（卡片 {card.get('id')} 的关系“{rel.get('statement')}”）")
    for act in _live(card.get("actions")):
        for ref in act.get("edits") or []:
            role, _, prop = str(ref).partition(".")
            cls = roles.get(_norm(role))
            if cls and prop:
                known = lookup.get(_norm(cls))
                cname = known or str(cls)
                refs.append({"kind": "property", "name": f"{cname}.{prop}", "where": act.get("do")})
                if knowledge is not None and (not known or _norm(prop) not in _properties(knowledge, known)):
                    gaps.append(f"属性“{cname}.{prop}”（卡片 {card.get('id')} 的动作“{act.get('do')}”要改它）")
        for field, what in (("adds", "新增的东西"), ("equipment", "用到的设备")):
            for eq in act.get(field) or []:
                known = lookup.get(_norm(eq))
                refs.append({"kind": "class", "name": known or str(eq), "where": act.get("do")})
                if knowledge is not None and not known:
                    gaps.append(f"对象类型“{eq}”（卡片 {card.get('id')} 的动作“{act.get('do')}”{what}）")
    return refs, _dedupe(gaps)


def link_gaps(card: dict, knowledge, links: list[dict]) -> list[str]:
    """Links on a card that the ontology has no link type for. A link type matches by name, and its
    from and to types are the card objects' types or types they are a kind of."""
    lookup = _class_lookup(knowledge)
    roles = _card_roles(card, lookup)
    out = []
    for item in _live(card.get("links")):
        name = item.get("link")
        a = roles.get(_norm(item.get("from")), str(item.get("from")))
        b = roles.get(_norm(item.get("to")), str(item.get("to")))
        ok = any(_norm(x.get("name")) == _norm(name)
                 and lookup.get(_norm(x.get("from")), str(x.get("from"))) in _lineage(knowledge, a)
                 and lookup.get(_norm(x.get("to")), str(x.get("to"))) in _lineage(knowledge, b)
                 for x in links)
        if not ok:
            out.append(f"链接类型“{name}”（{a} → {b}，卡片 {card.get('id')}）")
    return out


def _dedupe(gaps: list[str]) -> list[str]:
    """One line per missing definition: the first place it was seen."""
    out = {}
    for g in gaps:
        out.setdefault(g.split("（")[0].split("，")[0], g)
    return list(out.values())


def _names(obj: dict) -> list[str]:
    return [str(n) for n in [obj.get("name"), *(obj.get("aliases") or [])] if n]


def action_ids(card: dict) -> list[tuple[str, dict]]:
    """(action type id, action) for every live action on a card. The id is the action's own `id`, or
    <card id>-<position in the card's actions>, so it stays put when another action is removed."""
    out = []
    for n, act in enumerate(card.get("actions") or [], 1):
        if isinstance(act, dict) and act.get("verdict") != "removed":
            out.append((str(act.get("id") or f"{card.get('id')}-{n}"), act))
    return out


def check_card(path: Path, card) -> list[Problem]:
    where = path.name
    out: list[Problem] = []

    def err(code, msg):
        out.append(Problem("error", code, where, msg))

    def warn(code, msg):
        out.append(Problem("warning", code, where, msg))

    if isinstance(card, Exception):
        return [Problem("error", "card-yaml", where, f"YAML 解析失败：{card}")]
    if not isinstance(card, dict):
        return [Problem("error", "card-yaml", where, "卡片必须是一个 YAML 映射")]
    cid = card.get("id")
    if not isinstance(cid, str) or not ID_PATTERN.match(cid):
        err("card-id", "id 必须由小写字母、数字、连字符组成")
    elif cid != path.stem:
        err("card-id", f"id {cid} 和文件名 {path.stem} 不一致")
    for field in ("objects", "links", "relations", "actions", "depends_on", "examples", "impacts", "open_questions"):
        if card.get(field) is not None and not isinstance(card[field], list):
            err("card-field", f"{field} 必须是列表")
    for field in ("object_type", "method"):
        if field in card and not isinstance(card[field], str):
            err("card-field", f"{field} 应为文本")
    if "result_properties" in card and not isinstance(card["result_properties"], dict):
        err("card-field", "result_properties 应为属性映射")
    if out:
        return out
    if not card.get("decision"):
        err("card-field", "缺少 decision")
    for field in ("goal", "principle", "persuade"):
        if card.get(field) is not None and not isinstance(card.get(field), str):
            err("card-field", f"{field} 要写成一句话")
    status = card.get("status")
    if status not in STATUS:
        err("card-status", f"status 必须是 {' / '.join(STATUS)}")
    confirmed = status == "confirmed"
    if confirmed:
        if not card.get("done_when"):
            err("card-field", "已确认的卡片必须写 done_when（什么结果算做对了）")
        if not card.get("confirmed_by"):
            err("card-confirm", "已确认的卡片必须写 confirmed_by（专家代号）")
        if not card.get("confirmed_on"):
            err("card-confirm", "已确认的卡片必须写 confirmed_on")

    known: set[str] = set()
    relation_ids = set()
    for section, required in SECTIONS.items():
        items = card.get(section) or []
        if not isinstance(items, list):
            err("card-field", f"{section} 必须是列表")
            continue
        for n, item in enumerate(items, 1):
            label = f"{section}[{n}]"
            if not isinstance(item, dict):
                err("card-field", f"{label} 必须是映射")
                continue
            for key in ("aliases", "objects", "properties", "reads", "writes", "requires", "edits", "adds", "equipment", "exceptions"):
                if item.get(key) is not None and not isinstance(item[key], list):
                    err("card-field", f"{label}.{key} 必须是列表")
                    return out
            if not item.get(required):
                err("card-field", f"{label} 缺少 {required}")
            if section == "actions" and not item.get("when"):
                err("card-field", f"{label} 缺少 when")
            if section == "links" and not (item.get("from") and item.get("to")):
                err("card-field", f"{label} 要写 from 和 to（两头各是哪个对象）")
            if section == "objects":
                for name in _names(item):
                    if name in known:
                        err("card-object-dup", f"对象名 {name} 在这张卡里出现了两次")
                    known.add(name)
                keys = item.get("keys") or []
                if not isinstance(keys, list) or not all(isinstance(k, dict) and k.get("name") for k in keys):
                    err("card-field", f"{label} 的 keys 每一项都要有 name")
            if section == "relations":
                if item.get("id"):
                    if str(item["id"]) in relation_ids:
                        err("card-relation-id", f"{label} 的 id 重复")
                    if item.get("verdict") != "removed":
                        relation_ids.add(str(item["id"]))
                if item.get("kind") not in KIND:
                    err("card-enum", f"{label} 的 kind 必须是 {' / '.join(KIND)}")
                if item.get("level") not in LEVEL:
                    err("card-enum", f"{label} 的 level 必须是 {' / '.join(LEVEL)}")
            basis, verdict = item.get("basis"), item.get("verdict") or ""
            if basis not in BASIS:
                err("card-enum", f"{label} 的 basis 必须是 {' / '.join(BASIS)}")
            if basis in ("doc", "case") and not item.get("ref"):
                warn("card-ref", f"{label} 依据是 {basis}，但没写 ref 出处")
            if verdict and verdict not in VERDICT:
                err("card-enum", f"{label} 的 verdict 必须是 {' / '.join(VERDICT)} 或留空")
            if basis == "expert" and verdict not in ("", "added"):
                err("card-enum", f"{label} 是专家新补的，verdict 应为 added")
            if verdict == "fixed" and not (item.get("was") and item.get("note")):
                err("card-verdict", f"{label} 标了 fixed，要写 was（原来的写法）和 note（专家的理由）")
            if verdict == "removed" and not item.get("note"):
                err("card-verdict", f"{label} 标了 removed，要写 note（为什么不成立）")
            if confirmed and not verdict:
                err("card-unconfirmed", f"{label} 还没有专家结论；问清它，或移进 open_questions")
            if status == "draft" and verdict:
                warn("card-status", f"{label} 已有专家结论，卡片 status 还是 draft")

    for n, dep in enumerate(card.get("depends_on") or [], 1):
        if not isinstance(dep, dict) or not dep.get("card"):
            err("card-field", f"depends_on[{n}] 要写 card（上游决策卡的 id）和 takes（用到它的哪个结果）")
    for n, ex in enumerate(card.get("examples") or [], 1):
        if not isinstance(ex, dict) or not ex.get("case"):
            err("card-field", f"examples[{n}] 要写 case（参考案例的代号）")
    for n, rel in enumerate(card.get("relations") or [], 1):
        if isinstance(rel, dict):
            for ref in rel.get("properties") or []:
                role = str(ref).partition(".")[0]
                if "." not in str(ref) or role not in known:
                    warn("card-property-ref", f"relations[{n}] 的 properties 要写成“对象.属性”，对象 {role} 不在这张卡的 objects 里")
    statements = {_norm(r.get("statement")) for r in _live(card.get("relations"))}
    seen_ids: set[str] = set()
    for n, act in enumerate(card.get("actions") or [], 1):
        if isinstance(act, dict):
            for ref in act.get("edits") or []:
                role = str(ref).partition(".")[0]
                if "." not in str(ref) or role not in known:
                    warn("card-property-ref", f"actions[{n}] 的 edits 要写成“对象.属性”，对象 {role} 不在这张卡的 objects 里")
            if act.get("only_outputs") and (act.get("edits") or act.get("adds")):
                warn("card-action-effect", f"actions[{n}] 写了 only_outputs（只出结果，不改现场），又写了 edits 或 adds，两者只能留一种")
            if act.get("id"):
                if str(act["id"]) in seen_ids:
                    err("card-action-id", f"actions[{n}] 的 id {act['id']} 在这张卡里出现了两次")
                seen_ids.add(str(act["id"]))
            for req in act.get("requires") or []:
                if _norm(req) not in statements and str(req) not in relation_ids:
                    warn("card-requires", f"actions[{n}] 的 requires 写了“{req}”，这张卡的 relations 里没有这一句")
    for section in ("relations", "actions"):
        for n, item in enumerate(card.get(section) or [], 1):
            if not isinstance(item, dict):
                continue
            refs = list(item.get("objects") or []) + list(item.get("reads") or [])
            for name in refs:
                if str(name) not in known:
                    warn("card-object-ref", f"{section}[{n}] 提到的对象 {name} 不在这张卡的 objects 里")
    for n, item in enumerate(card.get("links") or [], 1):
        if isinstance(item, dict):
            for end in ("from", "to"):
                if item.get(end) and str(item[end]) not in known:
                    warn("card-object-ref", f"links[{n}] 的 {end} 是 {item[end]}，不在这张卡的 objects 里")
    return out


def check(folder: Path) -> tuple[list[Problem], dict]:
    problems: list[Problem] = []
    seen: dict[str, str] = {}
    summary: dict[str, dict] = {}
    cards = load(folder)
    try:
        knowledge = load_classes(folder)
        links = load_links(folder)
        imports = _read_yaml(folder / APPROVED).get("imports") or {}
        if legacy_pending(folder):
            problems.append(Problem("info", "ontology-legacy", LEGACY_KNOWLEDGE, f"对象类型还放在 {LEGACY_KNOWLEDGE}：下次 dora merge 会把它们并进 {APPROVED} 的 objects，批准后可以删掉这个文件"))
        if old_format(folder):
            problems.append(Problem("info", "ontology-old-format", APPROVED, f"{APPROVED} 还是旧格式（classes、rules、decisions 在一起）：下次 dora merge 会写出新格式，本体只留对象、链接、动作、函数，决策搬到 {JOBS}"))
    except yaml.YAMLError as exc:
        problems.append(Problem("error", "ontology-yaml", APPROVED, f"YAML 解析失败：{exc}"))
        knowledge, links, imports = {}, [], {}
    try:
        has_jobs = (folder / JOBS).exists()
        principles = load_principles(folder)
    except yaml.YAMLError as exc:
        problems.append(Problem("error", "jobs-yaml", JOBS, f"YAML 解析失败：{exc}"))
        has_jobs, principles = False, {}
    lookup = _class_lookup(knowledge)
    for name, cls in (knowledge or {}).items():
        parents = (cls or {}).get("is_a") or []
        for parent in parents if isinstance(parents, list) else [parents]:
            if _norm(parent) not in lookup:
                problems.append(Problem("warning", "ontology-is-a", APPROVED, f"对象类型“{name}”写了 is_a: {parent}，但本体里没有“{parent}”"))
    for link in links:
        for end in ("from", "to"):
            target = str(link.get(end))
            if "." in target and target.partition(".")[0] in imports:
                continue  # the exact external class is checked against the registry before release
            if knowledge is not None and _norm(target) not in lookup:
                problems.append(Problem("warning", "ontology-link", APPROVED, f"链接类型“{link.get('name')}”的 {end} 是“{link.get(end)}”，本体里没有这个对象类型"))
    if not cards:
        problems.append(Problem("warning", "card-none", str(folder / CARDS_DIR), "没有找到决策卡"))
    for path, card in cards:
        current = check_card(path, card)
        problems += current
        if not isinstance(card, dict) or any(p.level == "error" for p in current):
            continue
        cid = card.get("id")
        if isinstance(cid, str):
            if cid in seen:
                problems.append(Problem("error", "card-id", path.name, f"id {cid} 和 {seen[cid]} 重复"))
            seen[cid] = path.name
        counts = {k: 0 for k in CATEGORY_LABEL}
        for section in SECTIONS:
            for item in card.get(section) or []:
                if isinstance(item, dict):
                    counts[category(item)] += 1
        summary[path.name] = {"status": card.get("status"), "categories": counts}
        if knowledge is not None:
            for gap in references(card, knowledge)[1] + link_gaps(card, knowledge, links):
                problems.append(Problem("warning", "ontology-gap", path.name, f"本体里没有 {gap}：问清后提议补进 {APPROVED}"))
            for obj in _live(card.get("objects")):
                if not obj.get("class"):
                    problems.append(Problem("info", "card-no-class", path.name, f"对象“{obj.get('name')}”没有写 class，不知道它是本体里的哪一类"))
        if has_jobs and card.get("principle") and card["principle"] not in principles:
            problems.append(Problem("warning", "job-gap", path.name, f"{JOBS} 里没有总原则“{card['principle']}”：问清后提议补进 principles"))
    ids = set(seen)
    for path, card in cards:
        if isinstance(card, dict) and isinstance(card.get("depends_on"), list):
            for dep in card["depends_on"]:
                if isinstance(dep, dict) and dep.get("card") and str(dep["card"]) not in ids:
                    problems.append(Problem("warning", "card-depends", path.name, f"依赖的决策卡 {dep['card']} 还不存在：这是一个还没访谈的决策点"))
    problems += check_records(folder, cards)
    return problems, summary


# ---- records ---------------------------------------------------------------------------------

def _known_options(folder: Path, cards) -> dict[str, set[str]]:
    """Decision id -> the action type ids it can choose, from the approved job layer and the cards."""
    out: dict[str, set[str]] = {}
    for d in _read_yaml(folder / JOBS).get("decisions") or []:
        if isinstance(d, dict) and d.get("id"):
            out.setdefault(str(d["id"]), set()).update(str(x) for x in ((d.get("what") or {}).get("options") or []))
    for _, card in cards:
        if isinstance(card, dict) and card.get("id") and card.get("status") == "confirmed":
            out.setdefault(str(card["id"]), set()).update(aid for aid, _ in action_ids(card))
    return out


def load_records(folder: Path) -> list[tuple[Path, object]]:
    out = []
    for path in sorted((folder / RECORDS_DIR).glob("*.yaml")):
        try:
            out.append((path, read_yaml(path.read_text(encoding="utf-8"))))
        except yaml.YAMLError as exc:
            out.append((path, exc))
    return out


def check_records(folder: Path, cards) -> list[Problem]:
    """Records of decisions run in a project: well formed, pointing at real decisions and options, and
    which results rest on choices that are still assumed (the list of things to confirm)."""
    files = load_records(folder)
    if not files:
        return []
    options = _known_options(folder, cards)
    out: list[Problem] = []
    rows: dict[str, tuple[str, dict]] = {}
    for path, data in files:
        where = f"{RECORDS_DIR}/{path.name}"
        if isinstance(data, Exception):
            out.append(Problem("error", "record-yaml", where, f"YAML 解析失败：{data}"))
            continue
        if not isinstance(data, dict) or not isinstance(data.get("records"), list):
            out.append(Problem("error", "record-yaml", where, "记录文件要有 project 和 records 列表"))
            continue
        for n, rec in enumerate(data["records"], 1):
            label = f"records[{n}]"
            if not isinstance(rec, dict) or not rec.get("id"):
                out.append(Problem("error", "record-field", where, f"{label} 要有 id"))
                continue
            rid = str(rec["id"])
            if rid in rows:
                out.append(Problem("error", "record-id", where, f"记录 {rid} 和 {rows[rid][0]} 里的重复"))
            rows[rid] = (where, rec)
            dec, chose = str(rec.get("decision") or ""), rec.get("chose")
            if dec not in options:
                out.append(Problem("warning", "record-decision", where, f"记录 {rid} 的决策 {dec or '（没写）'} 在作业层和决策卡里都找不到"))
            elif chose and options[dec] and str(chose) not in options[dec]:
                out.append(Problem("warning", "record-choice", where, f"记录 {rid} 选了 {chose}，它不是决策 {dec} 的候选动作：{'、'.join(sorted(options[dec]))}"))
            if rec.get("status") not in RECORD_STATUS:
                out.append(Problem("error", "record-status", where, f"记录 {rid} 的 status 必须是 {' / '.join(RECORD_STATUS)}"))
            if rec.get("status") == "settled" and not rec.get("settled_by"):
                out.append(Problem("error", "record-field", where, f"记录 {rid} 已拍板，要写 settled_by（谁拍的板）"))
            review = rec.get("review") or {}
            if review and (not isinstance(review, dict) or review.get("verdict") not in REVIEW):
                out.append(Problem("error", "record-review", where, f"记录 {rid} 的 review.verdict 必须是 {' / '.join(REVIEW)}"))
    for rid, (where, rec) in rows.items():
        for p in rec.get("premises") or []:
            if str(p) not in rows:
                out.append(Problem("warning", "record-premise", where, f"记录 {rid} 的前提 {p} 不存在"))
    for rid, (where, rec) in rows.items():
        if rec.get("status") == "assumed":
            out.append(Problem("info", "record-assumed", where, f"待确认：{rid}（{rec.get('decision')} 选 {rec.get('chose')}），一线或客户回话后改成 settled"))
        resting = sorted(a for a in _premises(rid, rows) if rows[a][1].get("status") == "assumed")
        if resting:
            out.append(Problem("info", "record-rests-on", where, f"{rid} 以假定的 {'、'.join(resting)} 为前提：那边答案变了，这条要重做"))
    return out


def _premises(rid: str, rows: dict) -> set[str]:
    """Every record this one rests on, directly or through other records."""
    seen, todo = set(), list(rows[rid][1].get("premises") or [])
    while todo:
        p = str(todo.pop())
        if p in rows and p not in seen and p != rid:
            seen.add(p)
            todo += list(rows[p][1].get("premises") or [])
    return seen


# ---- merge ---------------------------------------------------------------------------------

def _norm(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _live(items) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and i.get("verdict") != "removed"]


def merge(folder: Path) -> tuple[dict, list[str]]:
    """Rebuild both drafts from the approved definitions and every confirmed card.

    Returns ({"ontology": ..., "jobs": ...}, report lines). Object types, link types and principles are
    approved by a person and carried over as they are; action types, functions and decisions are
    generated from the cards.
    """
    cards = [c for _, c in load(folder) if isinstance(c, dict) and c.get("status") == "confirmed"]
    approved = _read_yaml(folder / APPROVED)
    approved_jobs = _read_yaml(folder / JOBS)
    knowledge = load_classes(folder)
    links = load_links(folder)
    principles = load_principles(folder)
    lookup = _class_lookup(knowledge)

    # Roles: objects on cards that share any name or alias are the same thing (union-find over names).
    parent: dict[str, str] = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    entries = []
    for card in cards:
        for obj in _live(card.get("objects")):
            names = [_norm(n) for n in _names(obj)]
            for n in names[1:]:
                parent[find(n)] = find(names[0])
            entries.append((card["id"], obj, names))
    groups: dict[str, list] = {}
    for cid, obj, names in entries:
        groups.setdefault(find(names[0]), []).append((cid, obj))

    conflicts: list[str] = []
    roles, canon = [], {}
    for members in groups.values():
        counts: dict[str, int] = {}
        for _, obj in members:
            counts[str(obj["name"])] = counts.get(str(obj["name"]), 0) + 1
        name = max(counts, key=lambda k: counts[k])  # most used name wins; first seen on a tie
        keys: dict[str, dict] = {}
        for cid, obj in members:
            for n in _names(obj):
                canon[_norm(n)] = name
            for k in obj.get("keys") or []:
                slot = keys.setdefault(str(k["name"]), {"name": str(k["name"]), "unit": k.get("unit") or ""})
                unit = k.get("unit") or ""
                if unit and slot["unit"] and unit != slot["unit"]:
                    conflicts.append(f"对象“{name}”的属性“{k['name']}”单位不一致：{slot['unit']}，{unit}（卡片 {cid}）")
                slot["unit"] = slot["unit"] or unit
        roles.append({"name": name, "keys": list(keys.values())})

    def to_canon(names):
        return [canon.get(_norm(n), str(n)) for n in names or []]

    def to_class(card, refs) -> list[str]:
        """“对象.属性” on a card -> “对象类型.属性” in the ontology."""
        by_role, out = _card_roles(card, lookup), []
        for ref in refs or []:
            role, _, prop = str(ref).partition(".")
            full = f"{by_role.get(_norm(role), role)}.{prop}" if prop else str(ref)
            if full not in out:
                out.append(full)
        return out

    # Functions: every hard rule and calculation, once. Preferences stay with their decision.
    functions: dict[str, dict] = {}
    raw_kind: dict[str, str] = {}
    for card in cards:
        for rel in _live(card.get("relations")):
            if rel.get("kind") == "preference":
                continue
            key = _norm(rel["statement"])
            slot = functions.setdefault(key, {
                "id": f"F{len(functions) + 1}", "statement": rel["statement"],
                "kind": "check" if rel.get("kind") == "hard" else "calculation",
                "reads": [], "level": rel.get("level"),
                "applies_when": rel.get("applies_when") or {}, "exceptions": list(rel.get("exceptions") or []),
                "used_by": [],
            })
            raw_kind.setdefault(key, rel.get("kind"))
            if rel.get("level") != slot["level"]:
                conflicts.append(f"规则“{rel['statement']}”层级不一致：{slot['level']}（{slot['used_by'][0]}），{rel.get('level')}（{card['id']}）")
            if rel.get("kind") != raw_kind[key]:
                conflicts.append(f"规则“{rel['statement']}”类别不一致：{raw_kind[key]}，{rel.get('kind')}（卡片 {card['id']}）")
            for prop in to_class(card, rel.get("properties")):
                if prop not in slot["reads"]:
                    slot["reads"].append(prop)
            for e in rel.get("exceptions") or []:
                if e not in slot["exceptions"]:
                    slot["exceptions"].append(e)
            if card["id"] not in slot["used_by"]:
                slot["used_by"].append(card["id"])

    # Action types: every live action, named by its id; two cards may name the same one.
    actions: dict[str, dict] = {}
    for card in cards:
        for aid, a in action_ids(card):
            slot = actions.get(aid)
            if slot is None:
                slot = actions[aid] = {"id": aid, "does": a["do"]}
            elif _norm(slot["does"]) != _norm(a["do"]):
                conflicts.append(f"动作类型“{aid}”在两张卡里写法不同：“{slot['does']}”，“{a['do']}”（卡片 {card['id']}）")
            for field, value in (("edits", to_class(card, a.get("edits"))),
                                 ("creates", [lookup.get(_norm(e), str(e)) for e in a.get("adds") or []]),
                                 ("outputs", [str(w) for w in a.get("writes") or []]),
                                 ("uses", [lookup.get(_norm(e), str(e)) for e in a.get("equipment") or []]),
                                 ("criteria", [functions[_norm(r)]["id"] for r in a.get("requires") or [] if _norm(r) in functions])):
                for v in value:
                    slot.setdefault(field, [])
                    if v not in slot[field]:
                        slot[field].append(v)
            if a.get("only_outputs"):
                slot["only_outputs"] = True
            slot.setdefault("used_by", [])
            if card["id"] not in slot["used_by"]:
                slot["used_by"].append(card["id"])
    for slot in actions.values():  # used_by last, so each action type reads top-down
        slot["used_by"] = slot.pop("used_by")

    gaps, used = [], {}
    for card in cards:
        refs, card_gaps = references(card, knowledge if knowledge is not None else {})  # no types yet: everything is a proposal
        gaps += card_gaps + link_gaps(card, knowledge, links)
        if card.get("principle") and card["principle"] not in principles:
            gaps.append(f"总原则“{card['principle']}”（卡片 {card['id']}，写进 {JOBS} 的 principles）")
        for r in refs:
            if r["kind"] == "class":
                used.setdefault(r["name"], [])
                if card["id"] not in used[r["name"]]:
                    used[r["name"]].append(card["id"])
    unused = [str(c) for c in (knowledge or {}) if str(c) not in used]

    decisions, inner = [], []
    for card in cards:
        by_role = _card_roles(card, lookup)
        objects, reads = [], []
        for obj in _live(card.get("objects")):
            cls = by_role[_norm(obj["name"])] if obj.get("class") else ""
            keys = [{"name": str(k["name"]), **({"source": k["source"]} if k.get("source") else {})} for k in obj.get("keys") or []]
            objects.append({"name": canon.get(_norm(obj["name"]), str(obj["name"])), "class": cls, "keys": keys})
            reads += [f"{obj['name']}.{k['name']}" for k in keys]
        mine = [f for f in functions.values() if card["id"] in f["used_by"]]
        for rel in _live(card.get("relations")):
            reads += list(rel.get("properties") or [])
        live = action_ids(card)
        why = {k: card[k] for k in ("principle", "goal") if card.get(k)}
        decisions.append({
            "id": card["id"], "element": card.get("element") or "",
            "what": {"question": card["decision"], "done_when": card.get("done_when") or "",
                     "options": [aid for aid, _ in live]},
            "why": why,
            "who": card.get("persuade") or "",
            "where": {"objects": objects, "reads": to_class(card, reads),
                      "functions": [f["id"] for f in mine if f["kind"] == "calculation"]},
            "how": {"bottom_lines": [f["id"] for f in mine if f["kind"] == "check"],
                    "prefer": [r["statement"] for r in _live(card.get("relations")) if r.get("kind") == "preference"],
                    "choose": [{"when": a["when"], "then": aid} for aid, a in live],
                    "examples": [dict(e) for e in card.get("examples") or [] if isinstance(e, dict)]},
            "depends_on": [dict(d) for d in card.get("depends_on") or [] if isinstance(d, dict)],
        })
        inner.append({"id": card["id"], "reads": decisions[-1]["where"]["reads"],
                      "actions": [{"do": a["do"], "writes": list(a.get("writes") or []),
                                   "edits": to_class(card, a.get("edits")),
                                   "adds": [lookup.get(_norm(e), str(e)) for e in a.get("adds") or []],
                                   "only_outputs": bool(a.get("only_outputs"))} for aid, a in live],
                      "depends_on": decisions[-1]["depends_on"]})
    derived, back = _split_back(inner, _derived_order(inner, knowledge))
    order, cycle = _order(inner, derived)

    today = date.today().isoformat()
    from_cards = [c["id"] for c in cards]
    ontology = {
        "version": int(approved.get("version") or 0) + 1,
        "generated_on": today, "generated_from": from_cards,
        "objects": knowledge or {}, "links": links,
        "actions": list(actions.values()), "functions": list(functions.values()),
    }
    jobs = {
        "version": int(approved_jobs.get("version") or 0) + 1,
        "generated_on": today, "generated_from": from_cards,
        "principles": principles, "decisions": decisions, "decision_order": order,
    }
    extra = {"gaps": _dedupe(gaps), "unused": unused, "has_classes": knowledge is not None,
             "cycle": cycle, "clashes": _property_clashes(cards, knowledge), "roles": roles,
             "derived": derived, "back": back, "legacy": legacy_pending(folder), "old_format": old_format(folder),
             "missing_results": _missing_results(inner), "vague": _vague_actions(inner),
             "project_level": [f"{f['id']} {f['statement']}（{'、'.join(f['used_by'])}）" for f in functions.values() if f["level"] == "project"]}
    drafts = {"ontology": ontology, "jobs": jobs}
    return drafts, _report(drafts, approved, approved_jobs, conflicts, len(cards), extra)


def _derived_order(decisions: list[dict], classes=None) -> list[tuple[str, str, str]]:
    """(upstream, downstream, why): order that follows from what actions change, not written in depends_on.

    Two ways one decision reaches into another:
    - its action edits a property the other reads (why = 对象类型.属性);
    - its action adds a thing (adds), and the other reads a property of that type or of a type it
      is a kind of. The other decision has to count the new thing in.
    """
    out = []
    for up in decisions:
        edits = {e for a in up["actions"] for e in a.get("edits") or []}
        adds = []
        for a in up["actions"]:
            adds += [c for c in a.get("adds") or [] if c not in adds]
        for down in decisions:
            if down["id"] == up["id"] or up["id"] in {x.get("card") for x in down["depends_on"]}:
                continue
            for prop in sorted(edits & set(down["reads"])):
                out.append((up["id"], down["id"], prop))
            for cls in adds:
                kinds = _lineage(classes, cls)
                hits = [r for r in down["reads"] if r.partition(".")[0] in kinds]
                if hits:
                    out.append((up["id"], down["id"], f"新增的{cls}要算进 {'、'.join(hits)}"))
    return out


def _split_back(decisions: list[dict], derived: list) -> tuple[list, list]:
    """Split derived order into (forward, back). Back: it runs against the depends_on written on the cards.

    A written dependency wins for ordering. A back edge means a downstream action reaches into something
    an upstream decision has already read, so the upstream conclusion may need redoing. That is for a person.
    """
    deps = {d["id"]: {x.get("card") for x in d["depends_on"]} for d in decisions}

    def upstream_of(card, seen=None) -> set:
        seen = seen if seen is not None else set()
        for up in deps.get(card, ()):
            if up not in seen:
                seen.add(up)
                upstream_of(up, seen)
        return seen

    forward, back = [], []
    for edge in derived:
        (back if edge[1] in upstream_of(edge[0]) else forward).append(edge)
    return forward, back


def _missing_results(decisions: list[dict]) -> list[str]:
    """A decision takes a result from an upstream decision that no action of that decision writes."""
    writes = {d["id"]: {_norm(w) for a in d["actions"] for w in a.get("writes") or []} for d in decisions}
    out = []
    for d in decisions:
        for dep in d["depends_on"]:
            up, takes = dep.get("card"), dep.get("takes")
            if up in writes and takes and _norm(takes) not in writes[up]:
                out.append(f"{d['id']} 要用 {up} 的“{takes}”，但 {up} 没有哪个动作的 writes 写出它")
    return out


def _vague_actions(decisions: list[dict]) -> dict:
    """How many actions say what they change. An action is precise when it has edits, adds, or only_outputs."""
    total, precise, vague = 0, 0, []
    for d in decisions:
        for a in d["actions"]:
            total += 1
            if a.get("edits") or a.get("adds") or a.get("only_outputs"):
                precise += 1
            else:
                vague.append(f"{d['id']}：{a['do']}")
    return {"total": total, "precise": precise, "vague": vague}


def _order(decisions: list[dict], derived=()) -> tuple[list[str], list[str]]:
    """Upstream decisions first. Returns (order, ids caught in a cycle).

    Uses the hand-written depends_on and the order derived from what actions edit and decisions read.
    """
    ids = {d["id"] for d in decisions}
    deps = {d["id"]: [x["card"] for x in d["depends_on"] if x.get("card") in ids] for d in decisions}
    for up, down, _ in derived:
        if up not in deps[down]:
            deps[down].append(up)
    order, done = [], set()
    while len(done) < len(deps):
        ready = [i for i in deps if i not in done and all(x in done for x in deps[i])]
        if not ready:
            return order, sorted(i for i in deps if i not in done)
        for i in ready:
            order.append(i)
            done.add(i)
    return order, []


def _property_clashes(cards: list[dict], knowledge) -> list[str]:
    """Different hard rules on the same property, from different cards, under the same conditions."""
    lookup = _class_lookup(knowledge)
    seen: dict[str, list] = {}
    for card in cards:
        roles = {}
        for obj in _live(card.get("objects")):
            for n in _names(obj):
                roles[_norm(n)] = lookup.get(_norm(obj.get("class") or ""), obj.get("class") or n)
        for rel in _live(card.get("relations")):
            for ref in rel.get("properties") or []:
                role, _, prop = str(ref).partition(".")
                key = f"{roles.get(_norm(role), role)}.{prop}"
                seen.setdefault(key, []).append((card["id"], rel))
    out = []
    for key, rows in seen.items():
        for i, (ca, ra) in enumerate(rows):
            for cb, rb in rows[i + 1:]:
                same_when = (ra.get("applies_when") or {}) == (rb.get("applies_when") or {})
                if ca != cb and same_when and _norm(ra["statement"]) != _norm(rb["statement"]):
                    out.append(f"{key}：卡片 {ca} 说“{ra['statement']}”，卡片 {cb} 说“{rb['statement']}”，适用条件相同")
    return out


def _possible_duplicates(objects: list[dict]) -> list[str]:
    out = []
    for i, a in enumerate(objects):
        for b in objects[i + 1:]:
            na, nb = _norm(a["name"]), _norm(b["name"])
            shared = {k["name"] for k in a["keys"]} & {k["name"] for k in b["keys"]}
            reasons = []
            if len(na) >= 2 and len(nb) >= 2 and (na in nb or nb in na):
                reasons.append("名字互相包含")
            if len(shared) >= 2:
                reasons.append("共有属性 " + "、".join(sorted(shared)))
            if reasons:
                out.append(f"“{a['name']}”和“{b['name']}”：{'；'.join(reasons)}")
    return out


def _report(drafts: dict, approved: dict, approved_jobs: dict, conflicts: list[str], n_cards: int, extra: dict) -> list[str]:
    onto, jobs = drafts["ontology"], drafts["jobs"]
    # Before decisions moved out, the checks were `rules` (or `relations`) and decisions sat in ontology.yaml.
    old_funcs = approved.get("functions") or approved.get("rules") or approved.get("relations") or []
    old_statements = {_norm(r.get("statement")) for r in old_funcs if isinstance(r, dict)}
    old_decs = approved_jobs.get("decisions") or approved.get("decisions") or []
    old_dec_ids = {d.get("id") for d in old_decs if isinstance(d, dict)}
    old_actions = {a.get("id") for a in approved.get("actions") or [] if isinstance(a, dict)}

    def question(d):
        return (d.get("what") or {}).get("question") or d.get("decision")

    new_funcs = [f"{f['id']} {f['statement']}" for f in onto["functions"] if _norm(f["statement"]) not in old_statements]
    new_actions = [f"{a['id']}：{a['does']}" for a in onto["actions"] if a["id"] not in old_actions] if approved.get("actions") is not None else []
    new_decisions = [question(d) for d in jobs["decisions"] if d["id"] not in old_dec_ids]
    now = {_norm(f["statement"]) for f in onto["functions"]}
    now |= {_norm(p) for d in jobs["decisions"] for p in d["how"]["prefer"]}
    gone = [r.get("statement") for r in old_funcs if isinstance(r, dict) and _norm(r.get("statement")) not in now]
    gone += [question(d) for d in old_decs if isinstance(d, dict) and d.get("id") not in {x["id"] for x in jobs["decisions"]}]

    def block(title, rows):
        return [f"## {title}（{len(rows)}）", "", *([f"- {r}" for r in rows] or ["- 无"]), ""]

    base = f"已批准的版本：本体 {approved.get('version')}，作业层 {approved_jobs.get('version')}" if approved or approved_jobs else "还没有已批准的版本，这将是第一版"
    n_choose = sum(len(d["how"]["choose"]) for d in jobs["decisions"])
    lines = [
        f"# DORA 合并报告 {onto['generated_on']}", "",
        f"读了 {n_cards} 张已确认的卡片（{base}）。",
        f"本体：对象类型 {len(onto['objects'])} 个，链接类型 {len(onto['links'])} 个，动作类型 {len(onto['actions'])} 个，函数 {len(onto['functions'])} 个。",
        f"作业层：决策 {len(jobs['decisions'])} 个（选法 {n_choose} 条），总原则 {len(jobs['principles'])} 条。", "",
        f"下面的内容都要人看过、点头之后，才能把两份草稿改名为 {APPROVED} 和 {JOBS}。", "",
    ]
    if extra["legacy"]:
        lines += [f"{LEGACY_KNOWLEDGE} 里的对象类型已经并进草稿的 objects。草稿批准后可以删掉 {LEGACY_KNOWLEDGE}。", ""]
    if extra["old_format"]:
        lines += [f"已批准的 {APPROVED} 还是旧格式。草稿换成新格式：classes 改名 objects；硬约束和计算变成 functions；"
                  f"偏好留在决策里；动作抽成 actions；决策搬到 {JOBS}。", ""]
    lines += block("可能重复的对象：请人判断是不是同一个东西", _possible_duplicates(extra["roles"]))
    lines += block("冲突：请人裁决，或回到卡片找条件上的差别", conflicts)
    lines += block("同一属性的不同说法：请专家给出各自的适用条件", extra["clashes"])
    if extra["has_classes"]:
        lines += block("本体和作业层的缺口：卡片用到、还没有定义的对象类型、属性、链接类型和总原则，提议补进去", extra["gaps"])
        lines += block("没被任何决策用到的对象类型：可能多余，也可能缺一个决策点", extra["unused"])
    else:
        lines += block("第一批定义：本体里还没有对象类型，下面是卡片里用到的，人点头后写进去", extra["gaps"])
    lines += block("项目级的函数：一线和客户敲定的事属于项目数据，请人确认这些是不是该留在本体里", extra["project_level"])
    order = " → ".join(jobs["decision_order"]) or "无"
    lines += ["## 决策顺序（上游在前）", "", f"- {order}", ""]
    if extra["cycle"]:
        lines += [f"- 循环依赖：{'、'.join(extra['cycle'])}，请人确认哪一边先做", ""]
    lines += block("从读写推出的先后：上游的动作改了或新增了下游要读的东西，卡片的 depends_on 里没写",
                   [f"{up} → {down}：{prop}" for up, down, prop in extra["derived"]])
    lines += block("回头改：下游的动作动了上游已经读过的东西，顺序仍按卡片写的排，请人确认上游要不要重算",
                   [f"{up} 动了 {down} 读过的：{why}" for up, down, why in extra["back"]])
    lines += block("接不上的结果：下游要用的结果，上游没有动作写出来", extra["missing_results"])
    vague = extra["vague"]
    lines += [f"动作一共 {vague['total']} 个，{vague['precise']} 个写清了改什么、加什么，或声明只出结果。"
              "下面这些只有文字，工具看不出它们动了什么，也就查不出它们带来的先后和漏洞。", ""]
    lines += block("只有文字的动作：补上 edits、adds，或写 only_outputs: true", vague["vague"])
    lines += block("新函数", new_funcs)
    if approved.get("actions") is not None:
        lines += block("新动作类型", new_actions)
    lines += block("新决策", new_decisions)
    lines += block("已批准版本里有、草稿里没有了", gone)
    return lines


ONTOLOGY_HEADER = (
    "# 项目的本体草稿，由 python3 -m kowiki dora merge 生成。人批准后改名为 ontology.yaml。\n"
    "# 本体只有四样，所有 Agent 共用：objects 对象类型、links 链接类型、actions 动作类型、functions 函数。\n"
    "# objects 和 links 来自已批准的本体，原样带过来，改它们要人批准；actions 和 functions 从已确认的决策卡生成，要改就改卡片。\n"
)
JOBS_HEADER = (
    "# 项目的作业层草稿，由 python3 -m kowiki dora merge 生成。人批准后改名为 jobs.yaml。\n"
    "# 作业层在本体上面，只引用本体，不定义东西。决策按五问写：what 定什么、why 往哪偏、who 要说服谁、where 看哪些依据、how 怎么选。\n"
    "# principles 来自已批准的作业层，原样带过来；decisions 和 decision_order 从已确认的决策卡生成，要改就改卡片。\n"
)


def write_merge(folder: Path) -> tuple[list[Path], Path, dict, list[str]]:
    drafts, lines = merge(folder)
    paths = []
    for name, header, part in ((DRAFT, ONTOLOGY_HEADER, "ontology"), (JOBS_DRAFT, JOBS_HEADER, "jobs")):
        path = folder / name
        path.write_text(header + yaml.safe_dump(drafts[part], allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
        paths.append(path)
    report_path = folder / REPORT
    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return paths, report_path, drafts, lines
