"""validate: check the ontology for internal consistency and every note against it."""
from __future__ import annotations

from .core import ID_PATTERN, KB, Problem, as_list

KNOWN_KEYS = {
    "id", "title", "type", "also", "domain", "summary", "aliases",
    "relations", "created", "updated", "confidence", "credibility", "verdict",
}
RULE_KINDS = {"chain", "co_target"}


def _int(value, default: int) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def validate(kb: KB) -> list[Problem]:
    problems = list(kb.problems)
    if any(p.code.startswith("ontology-") for p in problems):
        # Without a usable ontology every note would fail for the same reason; report the cause only.
        problems = [p for p in problems if p.code.startswith("ontology-")]
    else:
        problems += _check_ontology(kb)
        if not any(p.code == "ontology-empty" for p in problems):
            problems += _check_notes(kb)
    order = {"error": 0, "warning": 1, "info": 2}
    return sorted(problems, key=lambda p: (order.get(p.level, 9), p.where, p.code, p.message))


def has_errors(problems: list[Problem]) -> bool:
    return any(p.level == "error" for p in problems)


# ---------------------------------------------------------------- ontology
def _check_ontology(kb: KB) -> list[Problem]:
    onto = kb.ontology
    out: list[Problem] = []
    where = "schema/ontology.yaml"

    def err(code: str, message: str) -> None:
        out.append(Problem("error", code, where, message))

    if not onto.types:
        err("ontology-empty", "本体里没有定义任何类型")
        return out

    for type_id, spec in onto.types.items():
        spec = spec or {}
        parent = spec.get("parent")
        if parent and parent not in onto.types:
            err("type-parent-unknown", f"类型 {type_id} 的父类型 {parent} 不存在")
        if parent and type_id in onto.ancestors(parent):
            err("type-parent-cycle", f"类型 {type_id} 的父类型链出现循环")
        for req in as_list(spec.get("requires")):
            if not isinstance(req, dict) or req.get("relation") not in onto.relations:
                err("type-requires-unknown", f"类型 {type_id} 的必要条件引用了不存在的关系：{req}")
            elif not isinstance(req.get("min", 1), int):
                err("number-format", f"类型 {type_id} 的必要条件里 min 必须是整数")

    frozen = onto.governance.get("frozen_top_level")
    if isinstance(frozen, list) and set(map(str, frozen)) != set(onto.top_level()):
        frozen = [str(f) for f in frozen]
        added = sorted(set(onto.top_level()) - set(frozen))
        removed = sorted(set(frozen) - set(onto.top_level()))
        err("top-level-frozen", f"顶层类型已冻结，不能增删（多出：{added or '无'}；缺少：{removed or '无'}）。新类型请走 kowiki/protocols/propose-type.md，并挂在某个顶层类型之下")

    for key in ("new_type_min_instances", "prune_below_instances"):
        if not isinstance(onto.governance.get(key, 0), int):
            err("number-format", f"governance.{key} 必须是整数")
    if not isinstance(onto.governance.get("frozen_top_level", []), list):
        err("ontology-shape", "governance.frozen_top_level 必须是列表")

    for group in onto.disjoint:
        for type_id in group:
            if not isinstance(type_id, str) or type_id not in onto.types:
                err("disjoint-unknown", f"互斥公理引用了不存在的类型 {type_id}")

    for rel, spec in onto.relations.items():
        spec = spec or {}
        for side in ("domain", "range"):
            for type_id in as_list(spec.get(side)):
                if type_id not in onto.types:
                    err("relation-type-unknown", f"关系 {rel} 的 {side} 引用了不存在的类型 {type_id}")
        if spec.get("symmetric") and spec.get("asymmetric"):
            err("relation-contradiction", f"关系 {rel} 不能既对称又反对称")

    seen_rules: set[str] = set()
    for rule in onto.rules:
        rule_id = rule.get("id")
        if not rule_id or not isinstance(rule_id, str):
            err("rule-id", f"规则缺少 id：{rule}")
            continue
        if rule_id in seen_rules:
            err("rule-duplicate", f"规则 id {rule_id} 重复")
        seen_rules.add(rule_id)
        kind = rule.get("kind")
        if kind not in RULE_KINDS:
            err("rule-kind", f"规则 {rule_id} 的 kind 必须是 {sorted(RULE_KINDS)} 之一")
            continue
        used = list(as_list(rule.get("chain"))) if kind == "chain" else [rule.get("relation")]
        if kind == "chain" and len(used) != 2:
            err("rule-chain", f"规则 {rule_id} 的 chain 必须正好是两个关系")
            continue
        for rel in used + [rule.get("infer")]:
            if rel not in onto.relations:
                err("rule-relation-unknown", f"规则 {rule_id} 引用了不存在的关系 {rel}")

    for class_id, spec in onto.defined_classes.items():
        spec = spec or {}
        if class_id in onto.types:
            err("class-name-clash", f"定义类 {class_id} 与类型同名")
        for base in as_list(spec.get("base")):
            if base not in onto.types:
                err("class-base-unknown", f"定义类 {class_id} 的 base 引用了不存在的类型 {base}")
        for cond in as_list(spec.get("where")):
            if not isinstance(cond, dict) or cond.get("relation") not in onto.relations:
                err("class-relation-unknown", f"定义类 {class_id} 的条件引用了不存在的关系：{cond}")
                continue
            if cond.get("direction", "out") not in ("in", "out"):
                err("class-direction", f"定义类 {class_id} 的 direction 只能是 in 或 out")
            if not all(isinstance(cond.get(k, 0), int) for k in ("min", "min_domains")):
                err("number-format", f"定义类 {class_id} 的 min 和 min_domains 必须是整数")
            target_type = cond.get("target_type")
            if target_type and target_type not in onto.types:
                err("class-target-unknown", f"定义类 {class_id} 的 target_type {target_type} 不存在")
    return out


# ------------------------------------------------------------------- notes
def _check_notes(kb: KB) -> list[Problem]:
    onto = kb.ontology
    out: list[Problem] = []

    for note in kb.notes.values():
        where = kb.rel(note.path)

        def err(code: str, message: str, level: str = "error", path=where) -> None:
            out.append(Problem(level, code, path, message))

        if not ID_PATTERN.match(note.id):
            err("id-format", f"id “{note.id}” 只能用小写字母、数字和连字符")
        if note.id != note.path.stem:
            err("id-filename", f"id “{note.id}” 必须与文件名 {note.path.stem} 一致")
        if not note.meta.get("title"):
            err("title-missing", "缺少 title")
        for key in note.meta:
            if key not in KNOWN_KEYS:
                err("key-unknown", f"未知的 frontmatter 字段 {key}", "warning")

        if not note.types:
            err("type-missing", "缺少 type")
        for type_id in note.types:
            if type_id not in onto.types:
                err("type-unknown", f"类型 {type_id} 不在本体中")
        for group in onto.disjoint:
            hit = sorted({g for g in as_list(group) for t in note.types if onto.is_a(t, g)})
            if len(hit) > 1:
                err("type-disjoint", f"类型互斥：一篇笔记不能同时是 {' 和 '.join(hit)}")

        if not note.domains:
            err("domain-missing", "缺少 domain")
        for domain in note.domains:
            if domain not in onto.domains:
                err("domain-unknown", f"领域 {domain} 未在本体的 domains 中登记")

        for type_id in note.types:
            for ancestor in onto.ancestors(type_id):
                spec = onto.types.get(ancestor) or {}
                for key in as_list(spec.get("required_fields")):
                    if note.meta.get(key) in (None, "", []):
                        err("field-required", f"类型 {ancestor} 要求填写字段 {key}")
                allowed_values = spec.get("field_values")
                for key, allowed in (allowed_values.items() if isinstance(allowed_values, dict) else []):
                    value = note.meta.get(key)
                    if value not in (None, "", []) and value not in as_list(allowed):
                        err("field-value", f"字段 {key} 的值 “{value}” 不在允许范围内：{'、'.join(map(str, as_list(allowed)))}")
                for req in as_list(spec.get("requires")):
                    if not isinstance(req, dict):
                        continue
                    rel, minimum = req.get("relation"), _int(req.get("min"), 1)
                    count = len({t for r, t, _ in note.edges if r == rel})
                    if count < minimum:
                        label = onto.relation_label(rel)
                        err("requires-unmet", f"类型 {ancestor} 要求至少 {minimum} 条 {rel}（{label}）关系，现有 {count} 条")

        for rel, target, _ in note.edges:
            spec = onto.relations.get(rel)
            if spec is None:
                err("relation-unknown", f"关系 {rel} 不在本体中")
                continue
            spec = spec or {}
            if target == note.id:
                err("relation-self", f"关系 {rel} 不能指向自己")
                continue
            other = kb.notes.get(target)
            if other is None:
                err("relation-target-missing", f"关系 {rel} 指向的笔记 {target} 不存在")
                continue
            if note.types and not onto.matches(note.types, spec.get("domain")):
                err("relation-domain", f"关系 {rel} 的起点必须是 {as_list(spec.get('domain'))}，而本笔记是 {note.types}")
            if other.types and not onto.matches(other.types, spec.get("range")):
                err("relation-range", f"关系 {rel} 的终点必须是 {as_list(spec.get('range'))}，而 {target} 是 {other.types}")
            if spec.get("asymmetric") and any(r == rel and t == note.id for r, t, _ in other.edges):
                err("relation-asymmetric", f"关系 {rel} 是反对称的，不能与 {target} 互相指向")

        for link in note.links():
            if link not in kb.notes:
                err("link-broken", f"正文链接 [[{link}]] 指向不存在的笔记", "warning")

    out += _check_cycles(kb)
    return out


def _check_cycles(kb: KB) -> list[Problem]:
    """A transitive + asymmetric relation (e.g. part_of) must not loop back on itself."""
    out: list[Problem] = []
    for rel, spec in kb.ontology.relations.items():
        spec = spec or {}
        if not (spec.get("transitive") and spec.get("asymmetric")):
            continue
        graph: dict[str, list[str]] = {}
        for s, r, o in kb.asserted_triples():
            if r == rel:
                graph.setdefault(s, []).append(o)
        state: dict[str, int] = {}  # 1 = on stack, 2 = done
        for start in sorted(graph):
            if state.get(start):
                continue
            stack = [(start, iter(graph.get(start, [])))]
            state[start] = 1
            path = [start]
            while stack:
                node, children = stack[-1]
                child = next(children, None)
                if child is None:
                    state[node] = 2
                    stack.pop()
                    path.pop()
                elif state.get(child) == 1:
                    loop = path[path.index(child):] + [child]
                    if len(loop) > 3:  # two-node loops are already reported as relation-asymmetric
                        out.append(Problem("error", "relation-cycle", kb.rel(kb.notes[child].path), f"关系 {rel} 出现循环：{' → '.join(loop)}"))
                elif not state.get(child):
                    state[child] = 1
                    path.append(child)
                    stack.append((child, iter(graph.get(child, []))))
    return out
