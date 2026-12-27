"""Stable authoring addresses shared by independent learning and host editors."""

from __future__ import annotations

import re
from copy import deepcopy

from ...ontology import qualify, require, text
from .. import projection
from ..reading import prose


def wording(value, limit):
    require(text(value) and len(value) <= limit and prose(value) and
            not re.search(r"(?:\b(?:in|out|ref)\d+@|(?:slide|line|paragraph|page):\d+|第\s*\d+\s*页|[A-Z]{1,3}!\w+\d+)", value),
            "修订应使用通用业务表述，不含公式、内部字段、页码或来源地址")
    return value.strip()


def _properties(obj):
    return [
        {
            "key": k,
            "label": p.get("label") or k,
            "type": p.get("type", "string"),
            "unit": p.get("unit") or "",
            "description": p.get("description") or "",
        }
        for k, p in obj.get("properties", {}).items()
    ]


def from_template(p, *, delivery=False):
    items = {}

    def add(kind, key, title, body="", **extra):
        token = kind + "-" + key
        require(token not in items, "定义标识重复")
        items[token] = dict(
            id=token,
            kind=kind,
            key=key,
            title=title,
            body=body or "",
            origin="delivery" if delivery else "learned",
            **extra,
        )

    labels = {
        owner + "." + key: o.get("label", key)
        for owner, m in p["modules"].items()
        for key, o in m["objects"].items()
    }
    for owner, m in p["modules"].items():
        for name, obj in m["objects"].items():
            kind = "decision" if obj.get("role") == "decision" else "object"
            add(
                kind,
                owner + "." + name,
                obj.get("label", name),
                obj.get("description"),
                identity=obj.get("identity", ""),
                properties=_properties(obj),
                **({"review": p["decisionNotes"][owner + "." + name]}
                   if owner + "." + name in p.get("decisionNotes", {}) else {}),
            )
        for i, link in enumerate(m.get("links", [])):
            target = qualify(owner, link["to"])
            verb = {"input": "读取", "output": "影响"}.get(link.get("role"), "关联")
            add(
                "relation",
                owner + "." + str(i),
                link.get("label") or verb + labels.get(target, target),
                link.get("qualification"),
                start=qualify(owner, link["from"]),
                target=qualify(owner, link["to"]),
                role=link.get("role") or "",
            )
        for kind in ("function", "action"):
            for f in m.get(kind + "s", []):
                ref = owner + "." + f["id"]
                target = next(
                    (
                        owner + "." + key
                        for key, obj in m["objects"].items()
                        if f["id"] in obj.get(kind + "s", []) or ref in obj.get(kind + "s", [])
                    ),
                    "",
                )
                wording = f.get("statement") or f.get("does")
                add(
                    kind,
                    ref,
                    f.get("label") or (wording[:60] if wording else f["id"]),
                    wording,
                    target=target,
                    reads=f.get("reads", []),
                    outputs=f.get("outputs", []),
                    **({"result_fields": f["result_fields"]} if kind == "action" and "result_fields" in f else {}),
                )
    for oid, q in p["questions"].items():
        add("question", oid, q["question"], q["acceptance"], target=q.get("object", ""))
    for oid, m in p["methods"].items():
        add("method", oid, m["title"], m["body"], target=m["applies_to"][0])
    if p.get("guidance"):
        add("guidance", "default", "使用边界", p["guidance"])
    return items


def from_project(project):
    return from_template(projection.editable_template(deepcopy(project)))


def is_logic(row):
    return row.get("kind") == "method" or (
        row.get("kind") == "function" and row.get("functionKind") == "logic"
    )


def materialize(project, items, version):
    """Rebuild a learned project from the complete reviewed inventory.

    A baseline is used only for metadata missing from v1 cards (notably calculation
    versus check). It is never an overlay: omitting an object, property, dependency
    or function must really remove it. Do not use this compiler for plug-ins.
    """
    p = projection.editable_template(deepcopy(project))
    modules = p["modules"]
    require("business" in modules and modules.keys() <= {"business", "extension"},
            "本体演进只接受自主学习生成的模块")
    if "extension" not in modules and any(i["key"].startswith("extension.") for i in items.values()):
        modules["extension"] = {"module": "extension", "version": version,
                                "imports": {"business": modules["business"]["version"]}}
    originals = {module + "." + f["id"]: f["kind"] for module, m in modules.items()
                 for f in m.get("functions", [])}
    labels = {module + "." + str(i): link.get("label") for module, m in modules.items()
              for i, link in enumerate(m.get("links", []))}
    for m in modules.values():
        require(not ({"delivery", "mappings"} & m.keys()), "交付组件需由组件维护者迁移")
        m.update(objects={}, links=[], functions=[], actions=[])
    p.update(methods={}, questions={}, decisionNotes={})
    objects = {}
    for card in items.values():
        kind, key = card["kind"], card["key"]
        if kind not in ("object", "decision"):
            continue
        module, name = key.split(".", 1)
        require(module in modules and key not in objects, "对象模块或标识无效")
        props = {}
        for field in card["properties"]:
            require(field["key"] not in props, "对象内的属性标识重复")
            props[field["key"]] = {k: field[k] for k in ("label", "type", "unit", "description") if field.get(k)}
        obj = {"label": card["title"], "description": card["body"], "properties": props,
               "identity": card.get("identity", "")}
        if kind == "decision":
            obj["role"] = "decision"
            if card.get("review"):
                p["decisionNotes"][key] = deepcopy(card["review"])
        modules[module]["objects"][name] = objects[key] = obj
    guidance = []
    for card in items.values():
        key, kind = card["key"], card["kind"]
        if kind in ("object", "decision"):
            continue
        title, body = card["title"], card["body"]
        if kind == "guidance":
            guidance.append(body)
            continue
        target = card.get("target")
        if kind == "question":
            q = p["questions"][key] = {"question": title, "acceptance": body}
            if card.get("requirement"):
                q["requirement"] = True
            if card.get("topic"):
                q["topic"] = card["topic"]
            if target:
                require(target in objects, "问题指向的定义不存在")
                q["object"] = target
                if objects[target].get("role") == "decision":
                    q["decision"] = objects[target]["label"]
            continue
        require(target in objects, "依赖目标不存在 · " + title)
        module, name = key.split(".", 1)
        require(module in modules, "未知模块")
        if is_logic(card):
            p["methods"][key] = dict(id=name, module=module, title=title, body=body, version=version,
                                     applies_to=[target], type="method")
        elif kind == "relation":
            require(card["start"] in objects, "关系来源不存在")
            edge = {"name": "migrated-" + name,
                "label": title, "qualification": body, "role": card["role"],
                "from": card["start"], "to": target}
            # The v1 lists of input/output ids already encode the generated edges.
            # Carry reviewed labels, restrictions and background links as well.
            if body or card["role"] in ("context", "") or labels.get(key) != title:
                edge["includeInBrief"] = True
            modules[module]["links"].append(edge)
        elif kind in ("function", "action"):
            section = kind + "s"
            record = dict(id=name, label=title, reads=list(card.get("reads", ())))
            if kind == "function":
                source = card.get("originalKey", key)
                record.update(statement=body, kind=card.get("functionKind", originals.get(source, "check")))
            else:
                record.update(does=body, outputs=list(card["outputs"]), only_outputs=True)
                if "result_fields" in card:
                    record["result_fields"] = list(card["result_fields"])
            modules[module][section].append(record)
            objects[target].setdefault(section, []).append(key if target.partition(".")[0] != module else name)
        else:
            raise ValueError("无法迁移该类型的定义 · " + kind)
    p["guidance"] = "\n\n".join(guidance)
    projection.separate_decisions(p)
    projection.catalog(p)
    return p
