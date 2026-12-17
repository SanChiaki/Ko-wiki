"""DORA decision cards: check them, and merge confirmed cards into the project's ontology draft.

There is one ontology per project (dora/ontology.yaml), not a knowledge ontology plus a decision
ontology. It holds three kinds of node: classes (what exists, with properties), rules, and
decisions. A decision node links to the classes and properties it reads, the rules it relies on,
and its actions. Cards are the form a decision takes while an expert reviews it.

Cards live in the host project (default ./dora/cards/*.yaml), not in the knowledge base.
The procedure is kowiki/protocols/interview.md. Nothing here calls an LLM; the tool only
checks structure, classifies each item for the two-source check, and does the bookkeeping
of merging. Deciding whether two objects are really the same thing is left to a person.
"""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

import yaml

from .core import ID_PATTERN, Problem

CARDS_DIR = "cards"
LEGACY_KNOWLEDGE = "knowledge.yaml"  # before the single ontology: classes lived here
APPROVED = "ontology.yaml"
DRAFT = "ontology.draft.yaml"
REPORT = "merge-report.md"

STATUS = ("draft", "interviewing", "confirmed")
BASIS = ("doc", "case", "guess", "expert")
VERDICT = ("ok", "fixed", "removed", "added")
KIND = ("hard", "preference", "calculation")
LEVEL = ("product", "company", "project")
SECTIONS = {"objects": "name", "relations": "statement", "actions": "do"}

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
            cards.append((path, yaml.safe_load(path.read_text(encoding="utf-8"))))
        except yaml.YAMLError as exc:
            cards.append((path, exc))
    return cards


def _read_classes(path: Path):
    if not path.exists():
        return None
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    classes = data.get("classes") if isinstance(data, dict) else None
    return classes if isinstance(classes, dict) and classes else None


def load_classes(folder: Path):
    """The classes the cards point at, from the ontology. None when there are none yet.

    A project from before the single ontology keeps them in knowledge.yaml; they are read from
    there until a merge has carried them into ontology.yaml.
    """
    classes = _read_classes(folder / APPROVED)
    return classes if classes is not None else _read_classes(folder / LEGACY_KNOWLEDGE)


def legacy_pending(folder: Path) -> bool:
    """knowledge.yaml is still the only place the classes live."""
    return _read_classes(folder / APPROVED) is None and _read_classes(folder / LEGACY_KNOWLEDGE) is not None


def _class_lookup(knowledge) -> dict[str, str]:
    """Every class name and alias -> the class name."""
    out = {}
    for name, cls in (knowledge or {}).items():
        out[_norm(name)] = str(name)
        for alias in (cls or {}).get("aliases") or []:
            out[_norm(alias)] = str(name)
    return out


def _lineage(knowledge, cls: str) -> list[str]:
    """A class and the classes it is a kind of (is_a), nearest first. 热交换器 -> [热交换器, 设备]."""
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
    """The properties of a class, with the ones it inherits through is_a."""
    return {_norm(p) for c in _lineage(knowledge, cls) for p in ((knowledge or {}).get(c) or {}).get("properties") or {}}


def references(card: dict, knowledge) -> tuple[list[dict], list[str]]:
    """Which classes and properties a card points at, and which of them the ontology does not have (gaps).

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
            gaps.append(f"类“{cls}”（卡片 {card.get('id')} 的对象“{obj.get('name')}”）")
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
                    gaps.append(f"类“{eq}”（卡片 {card.get('id')} 的动作“{act.get('do')}”{what}）")
    return refs, _dedupe(gaps)


def _dedupe(gaps: list[str]) -> list[str]:
    """One line per missing class or property: the first place it was seen."""
    out = {}
    for g in gaps:
        out.setdefault(g.split("（")[0].split("，")[0], g)
    return list(out.values())


def _names(obj: dict) -> list[str]:
    return [str(n) for n in [obj.get("name"), *(obj.get("aliases") or [])] if n]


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
    if not card.get("decision"):
        err("card-field", "缺少 decision")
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
            if not item.get(required):
                err("card-field", f"{label} 缺少 {required}")
            if section == "actions" and not item.get("when"):
                err("card-field", f"{label} 缺少 when")
            if section == "objects":
                for name in _names(item):
                    if name in known:
                        err("card-object-dup", f"对象名 {name} 在这张卡里出现了两次")
                    known.add(name)
                keys = item.get("keys") or []
                if not isinstance(keys, list) or not all(isinstance(k, dict) and k.get("name") for k in keys):
                    err("card-field", f"{label} 的 keys 每一项都要有 name")
            if section == "relations":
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
    for n, rel in enumerate(card.get("relations") or [], 1):
        if isinstance(rel, dict):
            for ref in rel.get("properties") or []:
                role = str(ref).partition(".")[0]
                if "." not in str(ref) or role not in known:
                    warn("card-property-ref", f"relations[{n}] 的 properties 要写成“对象.属性”，对象 {role} 不在这张卡的 objects 里")
    for n, act in enumerate(card.get("actions") or [], 1):
        if isinstance(act, dict):
            for ref in act.get("edits") or []:
                role = str(ref).partition(".")[0]
                if "." not in str(ref) or role not in known:
                    warn("card-property-ref", f"actions[{n}] 的 edits 要写成“对象.属性”，对象 {role} 不在这张卡的 objects 里")
            if act.get("only_outputs") and (act.get("edits") or act.get("adds")):
                warn("card-action-effect", f"actions[{n}] 写了 only_outputs（只出结果，不改现场），又写了 edits 或 adds，两者只能留一种")
    for section in ("relations", "actions"):
        for n, item in enumerate(card.get(section) or [], 1):
            if not isinstance(item, dict):
                continue
            refs = list(item.get("objects") or []) + list(item.get("reads") or [])
            for name in refs:
                if str(name) not in known:
                    warn("card-object-ref", f"{section}[{n}] 提到的对象 {name} 不在这张卡的 objects 里")
    return out


def check(folder: Path) -> tuple[list[Problem], dict]:
    problems: list[Problem] = []
    seen: dict[str, str] = {}
    summary: dict[str, dict] = {}
    cards = load(folder)
    try:
        knowledge = load_classes(folder)
        if legacy_pending(folder):
            problems.append(Problem("info", "ontology-legacy", LEGACY_KNOWLEDGE, f"类还放在 {LEGACY_KNOWLEDGE}：现在只有一个本体，下次 dora merge 会把它们并进 {APPROVED} 的 classes，批准后可以删掉这个文件"))
    except yaml.YAMLError as exc:
        problems.append(Problem("error", "ontology-yaml", APPROVED, f"YAML 解析失败：{exc}"))
        knowledge = {}
    lookup = _class_lookup(knowledge)
    for name, cls in (knowledge or {}).items():
        parents = (cls or {}).get("is_a") or []
        for parent in parents if isinstance(parents, list) else [parents]:
            if _norm(parent) not in lookup:
                problems.append(Problem("warning", "ontology-is-a", APPROVED, f"类“{name}”写了 is_a: {parent}，但本体里没有“{parent}”这个类"))
    if not cards:
        problems.append(Problem("warning", "card-none", str(folder / CARDS_DIR), "没有找到决策卡"))
    for path, card in cards:
        problems += check_card(path, card)
        if not isinstance(card, dict):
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
            for gap in references(card, knowledge)[1]:
                problems.append(Problem("warning", "ontology-gap", path.name, f"本体里没有 {gap}：问清后提议补进 {APPROVED} 的 classes"))
            for n, obj in enumerate(_live(card.get("objects")), 1):
                if not obj.get("class"):
                    problems.append(Problem("info", "card-no-class", path.name, f"对象“{obj.get('name')}”没有写 class，不知道它是本体里的哪一类"))
    ids = set(seen)
    for path, card in cards:
        if isinstance(card, dict):
            for dep in card.get("depends_on") or []:
                if isinstance(dep, dict) and dep.get("card") and dep["card"] not in ids:
                    problems.append(Problem("warning", "card-depends", path.name, f"依赖的决策卡 {dep['card']} 还不存在：这是一个还没访谈的决策点"))
    return problems, summary


# ---- merge ---------------------------------------------------------------------------------

def _norm(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _live(items) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and i.get("verdict") != "removed"]


def merge(folder: Path) -> tuple[dict, list[str]]:
    """Rebuild the ontology draft from the approved classes and every confirmed card. Returns (draft, report lines)."""
    cards = [c for _, c in load(folder) if isinstance(c, dict) and c.get("status") == "confirmed"]
    approved_path = folder / APPROVED
    approved = yaml.safe_load(approved_path.read_text(encoding="utf-8")) if approved_path.exists() else {}
    approved = approved or {}
    knowledge = load_classes(folder)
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

    def card_roles(card) -> dict[str, str]:
        """Every name an object goes by on this card -> its class in the ontology (its own name when it has none)."""
        out = {}
        for obj in _live(card.get("objects")):
            cls = obj.get("class")
            for n in _names(obj):
                out[_norm(n)] = lookup.get(_norm(cls), str(cls)) if cls else str(obj["name"])
        return out

    def to_class(card, refs) -> list[str]:
        """“对象.属性” on a card -> “类.属性” in the ontology."""
        by_role, out = card_roles(card), []
        for ref in refs or []:
            role, _, prop = str(ref).partition(".")
            full = f"{by_role.get(_norm(role), role)}.{prop}" if prop else str(ref)
            if full not in out:
                out.append(full)
        return out

    rules: dict[str, dict] = {}
    for card in cards:
        for rel in _live(card.get("relations")):
            slot = rules.setdefault(_norm(rel["statement"]), {
                "id": f"R{len(rules) + 1}", "statement": rel["statement"],
                "properties": [], "kind": rel.get("kind"), "level": rel.get("level"),
                "applies_when": rel.get("applies_when") or {}, "exceptions": list(rel.get("exceptions") or []),
                "decisions": [],
            })
            if rel.get("level") != slot["level"]:
                conflicts.append(f"规则“{rel['statement']}”层级不一致：{slot['level']}（{slot['decisions'][0]}），{rel.get('level')}（{card['id']}）")
            if rel.get("kind") != slot["kind"]:
                conflicts.append(f"规则“{rel['statement']}”类别不一致：{slot['kind']}，{rel.get('kind')}（卡片 {card['id']}）")
            for prop in to_class(card, rel.get("properties")):
                if prop not in slot["properties"]:
                    slot["properties"].append(prop)
            for e in rel.get("exceptions") or []:
                if e not in slot["exceptions"]:
                    slot["exceptions"].append(e)
            if card["id"] not in slot["decisions"]:
                slot["decisions"].append(card["id"])

    gaps, used = [], {}
    for card in cards:
        refs, card_gaps = references(card, knowledge if knowledge is not None else {})  # no classes yet: everything is a proposal
        gaps += card_gaps
        for r in refs:
            if r["kind"] == "class":
                used.setdefault(r["name"], [])
                if card["id"] not in used[r["name"]]:
                    used[r["name"]].append(card["id"])
    unused = [str(c) for c in (knowledge or {}) if str(c) not in used]

    decisions = []
    for card in cards:
        by_role = card_roles(card)
        objects, reads = [], []
        for obj in _live(card.get("objects")):
            cls = by_role[_norm(obj["name"])] if obj.get("class") else ""
            keys = [{"name": str(k["name"]), **({"source": k["source"]} if k.get("source") else {})} for k in obj.get("keys") or []]
            objects.append({"name": canon.get(_norm(obj["name"]), str(obj["name"])), "class": cls, "keys": keys})
            reads += [f"{obj['name']}.{k['name']}" for k in keys]
        for rel in _live(card.get("relations")):
            reads += list(rel.get("properties") or [])
        actions = []
        for a in _live(card.get("actions")):
            act = {"when": a["when"], "do": a["do"], "reads": to_canon(a.get("reads")), "writes": list(a.get("writes") or [])}
            if a.get("edits"):
                act["edits"] = to_class(card, a["edits"])
            if a.get("adds"):
                act["adds"] = [lookup.get(_norm(e), str(e)) for e in a["adds"]]
            if a.get("only_outputs"):
                act["only_outputs"] = True
            if a.get("equipment"):
                act["equipment"] = [lookup.get(_norm(e), str(e)) for e in a["equipment"]]
            actions.append(act)
        decisions.append({
            "id": card["id"], "decision": card["decision"], "element": card.get("element") or "",
            "done_when": card.get("done_when") or "",
            "objects": objects, "reads": to_class(card, reads),
            "rules": [r["id"] for r in rules.values() if card["id"] in r["decisions"]],
            "actions": actions,
            "depends_on": [dict(d) for d in card.get("depends_on") or [] if isinstance(d, dict)],
        })
    derived, back = _split_back(decisions, _derived_order(decisions, knowledge))
    order, cycle = _order(decisions, derived)

    draft = {
        "version": int(approved.get("version") or 0) + 1,
        "generated_on": date.today().isoformat(),
        "generated_from": [c["id"] for c in cards],
        "classes": knowledge or {},
        "rules": list(rules.values()), "decisions": decisions,
        "decision_order": order,
    }
    extra = {"gaps": _dedupe(gaps), "unused": unused, "has_classes": knowledge is not None,
             "cycle": cycle, "clashes": _property_clashes(cards, knowledge), "roles": roles,
             "derived": derived, "back": back, "legacy": legacy_pending(folder),
             "missing_results": _missing_results(decisions), "vague": _vague_actions(decisions)}
    return draft, _report(draft, approved, conflicts, len(cards), extra)


def _derived_order(decisions: list[dict], classes=None) -> list[tuple[str, str, str]]:
    """(upstream, downstream, why): order that follows from what actions change, not written in depends_on.

    Two ways one decision reaches into another:
    - its action edits a property the other reads (why = 类.属性);
    - its action adds a thing (adds), and the other reads a property of that class or of a class it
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


def _report(draft: dict, approved: dict, conflicts: list[str], n_cards: int, extra: dict) -> list[str]:
    old_rules = approved.get("rules") or approved.get("relations") or []  # "relations" before the single ontology
    old_statements = {_norm(r.get("statement")) for r in old_rules}
    old_decisions = {d.get("id") for d in approved.get("decisions") or []}

    new_rules = [r["statement"] for r in draft["rules"] if _norm(r["statement"]) not in old_statements]
    new_decisions = [d["decision"] for d in draft["decisions"] if d["id"] not in old_decisions]
    now = {_norm(r["statement"]) for r in draft["rules"]}
    gone = [r.get("statement") for r in old_rules if _norm(r.get("statement")) not in now]
    gone += [d.get("decision") for d in approved.get("decisions") or [] if d.get("id") not in {x["id"] for x in draft["decisions"]}]

    def block(title, rows):
        return [f"## {title}（{len(rows)}）", "", *([f"- {r}" for r in rows] or ["- 无"]), ""]

    base = f"已批准的版本 {approved.get('version')}" if approved else "还没有已批准的版本，这将是第一版"
    lines = [
        f"# DORA 合并报告 {draft['generated_on']}", "",
        f"读了 {n_cards} 张已确认的卡片，草稿版本 {draft['version']}（{base}）。",
        f"一个本体里有三类节点：类 {len(draft['classes'])} 个，规则 {len(draft['rules'])} 条，决策 {len(draft['decisions'])} 个。", "",
        "下面的内容都要人看过、点头之后，才能把草稿改名为 ontology.yaml。", "",
    ]
    if extra["legacy"]:
        lines += [f"{LEGACY_KNOWLEDGE} 里的类已经并进草稿的 classes。草稿批准后可以删掉 {LEGACY_KNOWLEDGE}。", ""]
    lines += block("可能重复的对象：请人判断是不是同一个东西", _possible_duplicates(extra["roles"]))
    lines += block("冲突：请人裁决，或回到卡片找条件上的差别", conflicts)
    lines += block("同一属性的不同说法：请专家给出各自的适用条件", extra["clashes"])
    if extra["has_classes"]:
        lines += block("本体缺口：卡片用到、本体里还没有的类和属性，提议补进 classes", extra["gaps"])
        lines += block("没被任何决策用到的类：可能多余，也可能缺一个决策点", extra["unused"])
    else:
        lines += block("第一批类和属性：本体里还没有类，下面是卡片里用到的，人点头后写进 classes", extra["gaps"])
    order = " → ".join(draft["decision_order"]) or "无"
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
    lines += block("新规则", new_rules)
    lines += block("新决策", new_decisions)
    lines += block("已批准版本里有、草稿里没有了", gone)
    return lines


def write_merge(folder: Path) -> tuple[Path, Path, dict, list[str]]:
    draft, lines = merge(folder)
    header = ("# 项目的本体草稿，由 python3 -m kowiki dora merge 生成。人批准后改名为 ontology.yaml。\n"
              "# classes 来自已批准的本体，原样带过来；rules 和 decisions 从已确认的决策卡生成，要改就改卡片。\n")
    draft_path, report_path = folder / DRAFT, folder / REPORT
    draft_path.write_text(header + yaml.safe_dump(draft, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return draft_path, report_path, draft, lines
