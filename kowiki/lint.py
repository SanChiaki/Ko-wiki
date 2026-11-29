"""lint: health checks that are not hard errors -- orphans, missing sources, stale files, type usage.

Also builds derived/index.md, the catalogue an agent reads first.
"""
from __future__ import annotations

import yaml

from .core import FRONTMATTER, INDEX_PATH, INFERRED_PATH, KB, PROPOSALS_DIR, Problem, as_list
from .infer import infer, is_current


def lint(kb: KB) -> tuple[list[Problem], dict]:
    onto = kb.ontology
    out: list[Problem] = []
    triples = kb.asserted_triples()
    connected = {s for s, _, _ in triples} | {o for _, _, o in triples}
    # A wiki is held together by its [[links]] as much as by typed relations: both count.
    for note in kb.notes.values():
        targets = [t for t in note.links() if t in kb.notes and t != note.id]
        if targets:
            connected.add(note.id)
            connected.update(targets)

    titles: dict[str, str] = {}
    for note in (kb.notes[i] for i in sorted(kb.notes)):
        where = kb.rel(note.path)
        is_source = onto.matches(note.types, ["source"])
        is_synthesis = onto.matches(note.types, ["synthesis"])
        if note.id not in connected:
            out.append(Problem("warning", "orphan", where, "孤立页面：没有任何关系或正文链接连到它，也没有从它连出去"))
        if is_synthesis and not [t for t in note.links() if t in kb.notes and t != note.id]:
            out.append(Problem("warning", "no-source", where, "综述没有用 [[链接]] 引用任何页面：说不清它依据什么"))
        if not is_source and not is_synthesis and not any(r == "from_source" for r, _, _ in note.edges):
            out.append(Problem("warning", "no-source", where, "没有 from_source：说不清这条知识的出处"))
        sources = [kb.notes[t] for r, t, _ in note.edges if r == "from_source" and t in kb.notes]
        if sources and all(s.meta.get("credibility") == "low" for s in sources):
            out.append(Problem("info", "weak-source", where, "只依据低可信度的资料：正文里应注明“待印证”，并留意有没有更可靠的资料可以佐证"))
        if not note.meta.get("summary"):
            out.append(Problem("info", "no-summary", where, "缺少 summary（一句话摘要，会显示在索引和搜索结果里）"))
        related = {t for _, t, _ in note.edges} | {s for s, _, o in triples if o == note.id}
        for link in note.links():
            if not is_synthesis and link in kb.notes and link != note.id and link not in related:
                out.append(Problem("info", "link-untyped", where, f"正文提到了 [[{link}]]，但 relations 里没有对应关系：想清楚它们是什么关系"))
        for name in [note.title] + [str(a) for a in as_list(note.meta.get("aliases"))]:
            key = name.strip().lower()
            if key in titles and titles[key] != note.id:
                out.append(Problem("warning", "duplicate-name", where, f"名称“{name}”与笔记 {titles[key]} 重复：考虑合并"))
            titles.setdefault(key, note.id)

    result = infer(kb)
    if not is_current(kb, result):
        out.append(Problem("warning", "derived-stale", INFERRED_PATH, "推理结果过期或不存在：运行 `python3 -m kowiki infer`"))
    if not index_is_current(kb):
        out.append(Problem("warning", "index-stale", INDEX_PATH, "索引过期或不存在：运行 `python3 -m kowiki index`"))

    usage = {t: 0 for t in onto.types}
    for note in kb.notes.values():
        for type_id in note.types:
            if type_id in usage:
                usage[type_id] += 1
    floor = int(onto.governance.get("prune_below_instances", 0))
    for type_id, spec in onto.types.items():
        if (spec or {}).get("parent") and usage[type_id] < floor and kb.notes:
            out.append(Problem("info", "type-underused", "schema/ontology.yaml", f"子类型 {type_id} 只有 {usage[type_id]} 个实例（低于 {floor}）：考虑并回父类型"))

    out += _check_proposals(kb)

    relation_usage: dict[str, int] = {}
    for _, rel, _ in triples:
        relation_usage[rel] = relation_usage.get(rel, 0) + 1
    stats = {
        "notes": len(kb.notes),
        "asserted_edges": len(triples),
        "inferred_edges": len(result["edges"]),
        "class_members": len(result["classes"]),
        "by_type": {t: c for t, c in usage.items() if c},
        "by_relation": dict(sorted(relation_usage.items())),
    }
    order = {"error": 0, "warning": 1, "info": 2}
    out.sort(key=lambda p: (order.get(p.level, 9), p.where, p.code, p.message))
    return out, stats


def _check_proposals(kb: KB) -> list[Problem]:
    """Every proposal needs enough existing notes that would use it; a type proposal also needs a parent."""
    out: list[Problem] = []
    folder = kb.root / PROPOSALS_DIR
    if not folder.is_dir():
        return out
    minimum = int(kb.ontology.governance.get("new_type_min_instances", 1))
    for path in sorted(folder.glob("*.md")):
        if path.name == "README.md" or path.name.startswith("_"):
            continue
        where = kb.rel(path)
        match = FRONTMATTER.match(path.read_text(encoding="utf-8"))
        try:
            meta = yaml.safe_load(match.group(1)) if match else None
        except yaml.YAMLError:
            meta = None
        if not isinstance(meta, dict):
            out.append(Problem("warning", "proposal-format", where, "提案缺少可解析的 frontmatter"))
            continue
        if meta.get("status", "open") != "open":
            continue
        parent = meta.get("parent")
        if meta.get("kind", "type") == "type" and parent not in kb.ontology.types:
            out.append(Problem("warning", "proposal-parent", where, f"提案的 parent “{parent}” 不是现有类型"))
        candidates = [c for c in as_list(meta.get("candidates")) if c in kb.notes]
        if len(candidates) < minimum:
            out.append(Problem("warning", "proposal-threshold", where, f"提案只列出 {len(candidates)} 篇现有笔记，未达准入门槛 {minimum} 篇"))
    return out


def render_index(kb: KB) -> str:
    onto = kb.ontology
    lines = [
        "# 索引",
        "",
        "由 `python3 -m kowiki index` 生成，请勿手改。agent 回答问题前先读这一页，再按需打开具体笔记。",
        "",
        "每行依次是：页面、别名、一句话摘要，方括号里是领域、依据几份资料、与哪些页面矛盾（⚠）。",
        "",
    ]
    groups: dict[str, list] = {}
    for note in kb.notes.values():
        groups.setdefault(note.type, []).append(note)
    # 矛盾是对称关系：只写在一边的，另一边的索引行也要标出来。
    conflicts: dict[str, set[str]] = {}
    for s, rel, o in kb.asserted_triples():
        if rel == "contradicts":
            conflicts.setdefault(s, set()).add(o)
            conflicts.setdefault(o, set()).add(s)
    for type_id in onto.types:
        notes = groups.get(type_id)
        if not notes:
            continue
        lines += [f"## {onto.type_label(type_id)}（{type_id}，{len(notes)}）", ""]
        for note in sorted(notes, key=lambda n: n.id):
            summary = str(note.meta.get("summary") or "").strip()
            domains = "、".join(note.domains)
            count = len({t for r, t, _ in note.edges if r == "from_source"})
            extra = [domains] if domains else []
            if onto.matches(note.types, ["source"]):
                extra.append(f"可信度 {note.meta.get('credibility') or '未评估'}")
            elif count:
                extra.append(f"{count} 份资料")
            if note.id in conflicts:
                extra.append("⚠ 与 " + "、".join(f"[[{c}]]" for c in sorted(conflicts[note.id])) + " 矛盾")
            aliases = "、".join(str(a).strip() for a in as_list(note.meta.get("aliases")) if str(a).strip())
            lines.append(
                f"- [[{note.id}]] {note.title}"
                + (f"（又名：{aliases}）" if aliases else "")
                + (f"：{summary}" if summary else "")
                + (f"〔{'；'.join(extra)}〕" if extra else "")
            )
        lines.append("")
    return "\n".join(lines)


def index_is_current(kb: KB) -> bool:
    path = kb.root / INDEX_PATH
    return path.is_file() and path.read_text(encoding="utf-8") == render_index(kb)


def write_index(kb: KB) -> str:
    path = kb.root / INDEX_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(render_index(kb), encoding="utf-8")
    return INDEX_PATH
