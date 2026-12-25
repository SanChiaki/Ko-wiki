"""DORA interview cards. Optional acquisition evidence, isolated from delivery."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from .common import ID_PATTERN, Problem
from .ontology import text
from .registry import read_yaml

CARDS_DIR = "cards"
APPROVED = "ontology.yaml"

STATUS = ("draft", "interviewing", "confirmed")
BASIS = ("doc", "case", "guess", "expert")
VERDICT = ("ok", "fixed", "removed", "added")
KIND = ("hard", "preference", "calculation")
LEVEL = ("product", "company", "project")
SECTIONS = {"objects": "name", "links": "link", "relations": "statement", "actions": "do"}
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

    def check_shape(ok, label):
        if not ok:
            raise yaml.YAMLError(f"{path.name} 的 {label} 结构无效")

    check_shape(isinstance(data, dict), "YAML 根节点")
    for key in ("objects", "imports"):
        check_shape(isinstance(data.get(key, {}), dict), key)
    for name, obj in data.get("objects", {}).items():
        check_shape(text(name) and isinstance(obj, dict), f"objects.{name}")
        aliases = obj.get("aliases", [])
        check_shape(isinstance(aliases, list) and all(text(a) for a in aliases), f"{name}.aliases")
        props = obj.get("properties", {})
        check_shape(isinstance(props, dict) and all(text(k) and isinstance(v, dict) for k, v in props.items()),
                    f"{name}.properties")
    for key in ("actions", "functions", "links"):
        items = data.get(key, [])
        check_shape(isinstance(items, list), key)
        seen = set()
        for item in items:
            check_shape(isinstance(item, dict), key)
            if key == "links":
                check_shape(all(text(item.get(k)) for k in ("name", "from", "to")), key)
                continue
            check_shape(text(item.get("id")) and item["id"] not in seen, f"{key}.id")
            seen.add(item["id"])
            for field in ("used_by", "criteria"):
                values = item.get(field, [])
                check_shape(isinstance(values, list) and all(text(v) for v in values), f"{key}.{field}")
    return data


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
            out.append(f"关系类型“{name}”（{a} → {b}，卡片 {card.get('id')}）")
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
    if not text(card.get("decision")):
        err("card-field", "缺少 decision")
    for field in ("goal", "principle", "persuade"):
        if card.get(field) is not None and not isinstance(card.get(field), str):
            err("card-field", f"{field} 要写成一句话")
    status = card.get("status")
    if status not in STATUS:
        err("card-status", f"status 必须是 {' / '.join(STATUS)}")
    confirmed = status == "confirmed"
    if confirmed:
        if not text(card.get("done_when")):
            err("card-field", "已确认的卡片必须写 done_when（什么结果算做对了）")
        people = card.get("confirmed_by")
        if not text(people) and not (isinstance(people, list) and people and all(text(p) for p in people)):
            err("card-confirm", "已确认的卡片必须写 confirmed_by（专家代号）")
        if not (text(card.get("confirmed_on")) or isinstance(card.get("confirmed_on"), date)):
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
            for key in ("aliases", "objects", "properties", "reads", "writes", "requires", "edits", "adds",
                        "equipment", "exceptions", "result_inputs"):
                if item.get(key) is not None and (not isinstance(item[key], list) or
                                                  (key != "exceptions" and not all(text(v) for v in item[key]))):
                    err("card-field", f"{label}.{key} 必须是有效列表")
                    return out
            for key in ("id", "class"):
                if item.get(key) is not None and not isinstance(item[key], str):
                    err("card-field", f"{label}.{key} 必须是文本")
            if not text(item.get(required)):
                err("card-field", f"{label} 缺少 {required}")
            if section == "actions" and not text(item.get("when")):
                err("card-field", f"{label} 缺少 when")
            if section == "links" and not (text(item.get("from")) and text(item.get("to"))):
                err("card-field", f"{label} 要写 from 和 to（两头各是哪个对象）")
            if section == "objects":
                for name in _names(item):
                    if name in known:
                        err("card-object-dup", f"对象名 {name} 在这张卡里出现了两次")
                    known.add(name)
                keys = item.get("keys") or []
                if not isinstance(keys, list) or not all(isinstance(k, dict) and text(k.get("name")) for k in keys):
                    err("card-field", f"{label} 的 keys 每一项都要有 name")
            if section == "relations":
                result = card.get("result_properties", {})
                for name in item.get("result_inputs") or []:
                    if not isinstance(result, dict) or name not in result:
                        err("card-result-ref", f"{label} 未定义结果属性 {name}")
                if "returns" in item and (item.get("kind") != "calculation" or not text(item["returns"])
                                         or not isinstance(result, dict) or item["returns"] not in result):
                    err("card-result-ref", f"{label} returns 应指向计算返回的结果属性")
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
        if not isinstance(dep, dict) or not text(dep.get("card")):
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
        base = _read_yaml(folder / APPROVED)
        knowledge, links, imports = base.get("objects"), base.get("links", []), base.get("imports", {})
    except yaml.YAMLError as exc:
        problems.append(Problem("error", "ontology-yaml", APPROVED, f"YAML 解析失败：{exc}"))
        knowledge, links, imports = {}, [], {}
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
                problems.append(Problem("warning", "ontology-link", APPROVED, f"关系类型“{link.get('name')}”的 {end} 是“{link.get(end)}”，本体里没有这个对象类型"))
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
    ids = set(seen)
    for path, card in cards:
        if isinstance(card, dict) and isinstance(card.get("depends_on"), list):
            for dep in card["depends_on"]:
                if isinstance(dep, dict) and dep.get("card") and str(dep["card"]) not in ids:
                    problems.append(Problem("warning", "card-depends", path.name, f"依赖的决策卡 {dep['card']} 还不存在：这是一个还没访谈的决策点"))
    return problems, summary


def _norm(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _live(items) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and i.get("verdict") != "removed"]
