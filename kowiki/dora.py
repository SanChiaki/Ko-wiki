"""DORA decision cards: check them, and merge confirmed cards into a decision-ontology draft.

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
    return problems, summary


# ---- merge ---------------------------------------------------------------------------------

def _norm(text) -> str:
    return re.sub(r"\s+", "", str(text or ""))


def _live(items) -> list[dict]:
    return [i for i in items or [] if isinstance(i, dict) and i.get("verdict") != "removed"]


def merge(folder: Path) -> tuple[dict, list[str]]:
    """Rebuild the decision-ontology draft from every confirmed card. Returns (draft, report lines)."""
    cards = [c for _, c in load(folder) if isinstance(c, dict) and c.get("status") == "confirmed"]
    approved_path = folder / APPROVED
    approved = yaml.safe_load(approved_path.read_text(encoding="utf-8")) if approved_path.exists() else {}
    approved = approved or {}

    # Objects: entries that share any name or alias are the same object (union-find over names).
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
    objects, canon = [], {}
    for members in groups.values():
        counts: dict[str, int] = {}
        for _, obj in members:
            counts[str(obj["name"])] = counts.get(str(obj["name"]), 0) + 1
        name = max(counts, key=lambda k: counts[k])  # most used name wins; first seen on a tie
        aliases, keys, used_in = [], {}, []
        for cid, obj in members:
            for n in _names(obj):
                canon[_norm(n)] = name
                if n != name and n not in aliases:
                    aliases.append(n)
            for k in obj.get("keys") or []:
                slot = keys.setdefault(str(k["name"]), {"name": str(k["name"]), "unit": k.get("unit") or "", "sources": []})
                unit = k.get("unit") or ""
                if unit and slot["unit"] and unit != slot["unit"]:
                    conflicts.append(f"对象“{name}”的属性“{k['name']}”单位不一致：{slot['unit']}，{unit}（卡片 {cid}）")
                slot["unit"] = slot["unit"] or unit
                if k.get("source") and k["source"] not in slot["sources"]:
                    slot["sources"].append(k["source"])
            if cid not in used_in:
                used_in.append(cid)
        objects.append({"name": name, "aliases": aliases, "keys": list(keys.values()), "cards": used_in})

    def to_canon(names):
        return [canon.get(_norm(n), str(n)) for n in names or []]

    relations: dict[str, dict] = {}
    for card in cards:
        for rel in _live(card.get("relations")):
            slot = relations.setdefault(_norm(rel["statement"]), {
                "statement": rel["statement"], "objects": to_canon(rel.get("objects")),
                "kind": rel.get("kind"), "level": rel.get("level"),
                "applies_when": rel.get("applies_when") or {}, "exceptions": list(rel.get("exceptions") or []),
                "cards": [],
            })
            if rel.get("level") != slot["level"]:
                conflicts.append(f"关系“{rel['statement']}”层级不一致：{slot['level']}（{slot['cards'][0]}），{rel.get('level')}（{card['id']}）")
            if rel.get("kind") != slot["kind"]:
                conflicts.append(f"关系“{rel['statement']}”类别不一致：{slot['kind']}，{rel.get('kind')}（卡片 {card['id']}）")
            for e in rel.get("exceptions") or []:
                if e not in slot["exceptions"]:
                    slot["exceptions"].append(e)
            slot["cards"].append(card["id"])

    decisions = []
    for card in cards:
        actions = [{"when": a["when"], "do": a["do"], "reads": to_canon(a.get("reads")), "writes": list(a.get("writes") or [])}
                   for a in _live(card.get("actions"))]
        decisions.append({
            "id": card["id"], "decision": card["decision"], "element": card.get("element") or "",
            "done_when": card.get("done_when") or "",
            "objects": to_canon(o["name"] for o in _live(card.get("objects"))), "actions": actions,
        })

    draft = {
        "version": int(approved.get("version") or 0) + 1,
        "generated_on": date.today().isoformat(),
        "generated_from": [c["id"] for c in cards],
        "objects": objects, "relations": list(relations.values()), "decisions": decisions,
    }
    return draft, _report(draft, approved, conflicts, len(cards))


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


def _report(draft: dict, approved: dict, conflicts: list[str], n_cards: int) -> list[str]:
    old_objects = {o.get("name"): o for o in approved.get("objects") or []}
    old_names = {_norm(n) for o in old_objects.values() for n in _names(o)}
    old_relations = {_norm(r.get("statement")) for r in approved.get("relations") or []}
    old_decisions = {d.get("id") for d in approved.get("decisions") or []}

    new_objects = [o["name"] for o in draft["objects"] if not ({_norm(n) for n in _names(o)} & old_names)]
    new_keys = []
    for o in draft["objects"]:
        old = old_objects.get(o["name"])
        if old:
            have = {k.get("name") for k in old.get("keys") or []}
            new_keys += [f"{o['name']}.{k['name']}" for k in o["keys"] if k["name"] not in have]
    new_relations = [r["statement"] for r in draft["relations"] if _norm(r["statement"]) not in old_relations]
    new_decisions = [d["decision"] for d in draft["decisions"] if d["id"] not in old_decisions]
    draft_names = {_norm(n) for o in draft["objects"] for n in _names(o)}
    gone = [n for n, o in old_objects.items() if not ({_norm(x) for x in _names(o)} & draft_names)]
    gone += [r.get("statement") for r in approved.get("relations") or []
             if _norm(r.get("statement")) not in {_norm(x["statement"]) for x in draft["relations"]}]

    def block(title, rows):
        return [f"## {title}（{len(rows)}）", "", *([f"- {r}" for r in rows] or ["- 无"]), ""]

    base = f"已批准的版本 {approved.get('version')}" if approved else "还没有已批准的版本，这将是第一版"
    lines = [
        f"# DORA 合并报告 {draft['generated_on']}", "",
        f"读了 {n_cards} 张已确认的卡片，草稿版本 {draft['version']}（{base}）。",
        f"对象 {len(draft['objects'])} 个，关系 {len(draft['relations'])} 条，决策 {len(draft['decisions'])} 个。", "",
        "下面的内容都要人看过、点头之后，才能把草稿改名为 ontology.yaml。", "",
    ]
    lines += block("可能重复的对象：请人判断是不是同一个东西", _possible_duplicates(draft["objects"]))
    lines += block("冲突：请人裁决，或回到卡片找条件上的差别", conflicts)
    lines += block("新对象", new_objects)
    lines += block("已有对象的新属性", new_keys)
    lines += block("新关系", new_relations)
    lines += block("新决策", new_decisions)
    lines += block("已批准版本里有、草稿里没有了", gone)
    return lines


def write_merge(folder: Path) -> tuple[Path, Path, dict, list[str]]:
    draft, lines = merge(folder)
    header = "# 由 python3 -m kowiki dora merge 从已确认的决策卡生成，不要手改。人批准后改名为 ontology.yaml。\n"
    draft_path, report_path = folder / DRAFT, folder / REPORT
    draft_path.write_text(header + yaml.safe_dump(draft, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    report_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    return draft_path, report_path, draft, lines
