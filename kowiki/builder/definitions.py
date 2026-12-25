"""Business cards edit the actual Catalog. Stable keys are allocated by the host."""

from __future__ import annotations

from copy import deepcopy

from .. import registry
from ..ontology import qualify, require
from ..sources import fingerprint
from ..workspace import applications, bindings, center, interviews, model, publication
from ..workspace.store import now, short, uid
from .study import TYPES


def offerings():
    return [
        {
            "id": a.key,
            "label": a.label,
            "app": a.pin(),
            "version": a.delivery.workshop.version,
            "description": a.delivery.workshop.description,
        }
        for a in applications.current().apps.values()
        if a.delivery.workshop
    ]


def provider(s):
    pin = s.get("connector") or {}
    app = applications.select(pin.get("id"))
    w = app.delivery.workshop
    require(
        w and pin["app"] == app.pin() and pin["version"] == w.version,
        "原交付组件版本不可用，请由管理员加载对应版本",
    )
    return app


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


def _cards(p, app):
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
            origin="delivery" if app else "learned",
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
    for key, label, help_text, choices in app.delivery.workshop.options if app else ():
        add("option", key, label, help_text, value=choices[0][0], options=[list(row) for row in choices])
    return items


def can_select(s):
    if not s.get("connector"):
        return True
    return not (
        s["changes"]
        or s["attempts"]
        or s.get("sessions")
        or s.get("ack")
        or any(h.get("resolution", {}).get("item") for r in s["studies"].values() for h in r["suggestions"])
    )


def connect(store, s, kind):
    require(can_select(s), "业务定义已开始核对，不能覆盖。可以从 Agent 中心另建并复用已授权通用资料。")
    choices = {a["id"]: a for a in offerings()}
    require(kind in choices, "宿主未提供该组件")
    s["connector"] = choices[kind]
    s["ontologySource"] = None
    app = provider(s)
    p = model.editable_template(app.init(store, s["id"], s["name"], demo=False))
    s["items"] = _cards(p, app)
    s["intake"] = intake(p)
    s["componentHash"] = fingerprint([s["items"], s["intake"]])
    s["delivery"] = publication.defaults(app.delivery.presentation)
    s["deliveryReview"] = None


def reference(store, draft, release):
    """Seed compatible component cards from a reviewed ontology, not another Agent's reasoning."""
    require(
        release.get("ontologyLock")
        and release["team"] == draft["team"]
        and release["lab"] == draft["lab"]
        and release["connector"]["id"] == draft["connector"]["id"]
        and release["componentHash"] == draft["componentHash"],
        "请选用同一团队、同一交付组件的已发布本体",
    )
    lock = release["ontologyLock"]
    with store.connection() as db:
        modules = center.resolve(db, release, lock)
    objects = {owner + "." + k for owner, m in modules.items() for k in m["objects"]}
    for key, card in release["items"].items():
        kind = card["kind"]
        if kind == "relation":
            if card["start"] not in objects or card["target"] not in objects:
                continue
        elif is_logic(card) or kind not in ("object", "function", "action", "option"):
            continue
        # Options describe the plug-in binding (including the fields read by functions).
        draft["items"][key] = deepcopy(card)
    compiled = assemble(store, draft, draft["id"], draft["name"])
    require(compiled["selection"]["ontology"] == lock, "这些模块依赖其他决策或组件，请核对后再选用")
    draft["ontologySource"] = {
        "id": release["id"],
        "version": release["version"],
        "name": release["name"],
        "ontology": lock,
    }


def intake(p):
    if "inferredInputs" in p:
        return deepcopy(p["inferredInputs"])
    profile = bindings.template(p)
    labels = {}
    for rule in profile["rules"]:
        m = rule["mapping"]
        label = labels.setdefault(m["input"], {"alias": m["input"], "sheets": [], "fields": [], "scope": ""})
        if m["sheet"] not in label["sheets"]:
            label["sheets"].append(m["sheet"])
        if m.get("field"):
            unit = m.get("unit") or p["fields"].get(rule.get("key"), {}).get("unit")
            text = m["field"] + ("（" + unit + "）" if unit else "")
            if text not in label["fields"]:
                label["fields"].append(text)
        for name, value in m.get("where", {}).items():
            if value == "$scope":
                label["scope"] = name
    return list(labels.values())


def _props(rows, old):
    require(isinstance(rows, list) and len(rows) <= 180, "请核对属性列表")
    old = {p["key"]: p for p in old}
    labels = set()
    props = {}
    for row in rows:
        label = short(row["label"], 100)
        key = row.get("key") or uid("field")
        require(not row.get("key") or key in old, "属性标识不属于此对象")
        require(key not in props and label not in labels, "请合并同名属性")
        labels.add(label)
        kind = row["type"]
        require(kind in ("string", "integer", "number", "boolean", "array", "object"), "请选择属性类型")
        unit = short(row.get("unit", ""), 40, empty=True)
        if key in old and not key.startswith("field-"):
            require(
                kind == old[key]["type"] and unit == old[key]["unit"],
                "这个属性已绑定取数或计算。变更类型或单位需先更新组件，也可新增一个独立属性。",
            )
        props[key] = {
            "key": key,
            "label": label,
            "type": kind,
            "unit": unit,
            "description": short(row.get("description", ""), 320, empty=True),
        }
    require(all(k in props or k.startswith("field-") for k in old), "已被交付组件使用的属性不能移除")
    return list(props.values())


def is_logic(row):
    return row.get("kind") == "method" or (
        row.get("kind") == "function" and row.get("functionKind") == "logic"
    )


def public_card(row):
    # The item id is the edit / concurrency token, not its public category.
    if row and row["kind"] == "method":
        return {**row, "kind": "function", "functionKind": "logic"}
    return row


def proposed(s, b, old=None):
    if b.get("editAs") == "wording":
        from ..agent.reading import prose

        require(old and (old["kind"] in ("decision", "action") or is_logic(old)), "请选择已有决策、判断逻辑或动作")
        require(not set(b).intersection(("target", "reads", "properties", "outputs", "result_fields",
                                         "criteria", "functionKind")),
                "文字修订不能变更关联、校验或结果字段")
        title = short(b["title"], 180)
        body = short(b["body"], 5200)
        require(prose(title) and prose(body), "请用业务语言描述条件、动作和影响，公式与字段路径留给实现")
        # Keep the existing bindings and results even when the form does not send them.
        return {**old, "title": title, "body": body}
    kind = old["kind"] if old else b["kind"]
    if kind == "dependency":
        kind = "relation"
    if not old and kind == "method":
        b = public_card(b)
        kind = b["kind"]
    require(kind in TYPES or old and kind in ("method", "option"), "选择一个业务定义类型")
    if kind == "option":
        require(b["value"] in dict(old["options"]), "请选择已登记的计算方式")
        return {**old, "value": b["value"]}
    title = short(b["title"], 180)
    body = short(b.get("body", ""), 5200, empty=kind in ("object", "decision", "relation"))
    target = b.get("target", "")
    targets = {r["key"] for r in s["items"].values() if r["kind"] in ("object", "decision")}
    if kind in ("question", "method", "action", "function", "relation"):
        require(
            target in targets or (s.get("mode") == "grow" and kind == "question" and not target),
            "请先选择关联的业务对象",
        )
    if old:
        card = {**old, "title": title, "body": body}
    else:
        owner = target.split(".")[0] if kind in ("function", "action", "method", "question") else "extension"
        key = owner + "." + uid("entry")
        card = {
            "id": kind + "-" + key,
            "key": key,
            "kind": kind,
            "title": title,
            "body": body,
            "origin": "expert",
        }
    if not old and kind == "function":
        variant = b.get("functionKind", "check")
        require(variant in ("logic", "calculation", "check"), "请选择判断、计算或校验")
        card["functionKind"] = variant
    if kind in ("object", "decision"):
        card.update(
            identity=(old or {}).get("identity", "")
            if kind == "decision"
            else short(b.get("identity", ""), 280, empty=True),
            properties=_props(b.get("properties", []), (old or {}).get("properties", [])),
        )
    elif kind != "guidance":
        if (
            old
            and old["origin"] in ("delivery", "learned")
            and kind in ("action", "function")
            and not is_logic(old)
        ):
            require(target == old["target"], "已绑定计算的对象需由交付组件同步调整")
        card.update(target=target)
        if kind == "relation":
            require(
                b["start"] in targets
                and b["role"] in ("", "input", "output", "context", (old or {}).get("role", "")),
                "请核对关系或依赖的方向与用途",
            )
            touches_decision = any(
                r["kind"] == "decision" and r["key"] in (b["start"], target) for r in s["items"].values()
            )
            if b.get("kind") == "dependency":
                require(touches_decision, "决策依赖至少需要关联一项决策")
            if b.get("objectLink") == "yes":
                require(not touches_decision, "关系的两端必须是对象")
            card.update(start=b["start"], role=b["role"])
        if not old and kind == "action":
            card["outputs"] = [short(b["output"], 150)]
    return card


def interview(s, b, actor):
    target = b["target"]
    require(
        any(x["kind"] == "decision" and x["key"] == target for x in s["items"].values()),
        "访谈需要关联决策事项",
    )
    row = {
        "id": uid("interview"),
        "title": short(b["title"], 110),
        "object": target,
        "author": actor.name,
        "answers": {k: short(b[k], 300 if k == "D" else 1000) for k in interviews.STEPS},
        "accept": short(b["accept"], 360),
        "simulation_only": s["lab"],
        "submitted": now(),
    }
    _card, method = interviews._proposal(row)
    _, body = registry.parse_document(method, True)
    value = proposed(
        s,
        {
            "kind": "function",
            "functionKind": "logic",
            "target": target,
            "title": row["title"],
            "body": body.strip(),
        },
    )
    return row, value


def choices(s):
    return {i["key"]: i["value"] for i in s["items"].values() if i["kind"] == "option"}


def assemble(store, s, pid, name):
    """Compile a fresh project from the reviewed business definition, never from a trial."""
    if s.get("mode") == "grow":
        from .bridge import template_project

        app = None
        p = template_project(s, pid, name)
        template = {}
    else:
        app = provider(s)
        p = model.separate_decisions(app.init(store, pid, name, demo=False))
        template = deepcopy(p["modules"])
    model.editable_template(p)
    require(not p["docs"] and not p["checks"], "交付组件必须从空白业务项目起步")
    base = _cards(p, app)
    require(fingerprint([base, intake(p)]) == s["componentHash"], "交付组件内容改变，请加载原版本")
    modules = p["modules"]
    modules["extension"] = {
        "module": "extension",
        "version": s["version"],
        "objects": {},
        "links": [],
        "imports": {k: v["version"] for k, v in modules.items()},
    }
    guidance = []
    objects = {}
    for card in s["items"].values():
        if card["kind"] not in ("decision", "object"):
            continue
        owner, k = card["key"].split(".", 1)
        obj = modules[owner]["objects"].setdefault(k, {})
        objects[card["key"]] = obj
        obj.update(label=card["title"], description=card["body"], identity=card.get("identity", ""))
        if card["kind"] == "decision":
            obj["role"] = "decision"
            if card.get("review"):
                p.setdefault("decisionNotes", {})[card["key"]] = deepcopy(card["review"])
        for row in card["properties"]:
            prop = obj.setdefault("properties", {}).setdefault(row["key"], {})
            prop.update(label=row["label"], type=row["type"], description=row["description"])
            if row.get("unit"):
                prop["unit"] = row["unit"]
    for card in s["items"].values():
        kind, title, body, key = card["kind"], card["title"], card["body"], card["key"]
        if kind == "guidance":
            guidance.append(body)
            continue
        if kind in ("object", "decision", "option"):
            continue
        if base.get(card["id"]) == card:
            if kind == "relation":
                owner, k = key.split(".", 1)
                modules[owner]["links"][int(k)].setdefault("label", title)
            elif kind in ("action", "function"):
                owner, k = key.split(".", 1)
                for item in modules[owner][kind + "s"]:
                    if item["id"] == k:
                        item.setdefault("label", title)
            continue
        owner, k = key.split(".", 1)
        target = card["target"]
        if kind == "question" and not target and s.get("mode") == "grow":
            p["questions"][key] = {"question": title, "acceptance": body}
            continue
        require(target in objects, "关联对象不存在")
        if kind == "question":
            q = p["questions"].setdefault(key, {})
            q.update(question=title, acceptance=body, object=target)
            # Keep the directory grouping of imported questions when compiling a draft or trial.
            if card.get("topic"):
                q["topic"] = card["topic"]
            if objects[target].get("role") == "decision":
                q["decision"] = objects[target]["label"]
            else:
                q.pop("decision", None)
        elif is_logic(card):
            p["methods"][key] = {
                "id": k,
                "module": owner,
                "title": title,
                "body": body,
                "version": s["version"],
                "applies_to": [target],
                "type": "method",
            }
        elif kind == "relation":
            links = modules[owner].setdefault("links", [])
            if card["origin"] == "expert":
                link = {"name": k}
                links.append(link)
            else:
                link = links[int(k)]
            link.update(
                label=title, qualification=body, role=card["role"], **{"from": card["start"], "to": target}
            )
        elif kind in ("function", "action"):
            section = kind + "s"
            items = modules[owner].setdefault(section, [])
            item = next((x for x in items if x["id"] == k), None)
            if not item:
                item = {"id": k}
                items.append(item)
                objects[target].setdefault(section, []).append(k)
                if kind == "function":
                    item.update(kind=card.get("functionKind", "check"), reads=[])
                else:
                    item.update(only_outputs=True, outputs=card["outputs"])
            item["label"] = title
            item["statement" if kind == "function" else "does"] = body
            if s.get("mode") == "grow" and card.get("origin") == "learned":
                item["reads"] = deepcopy(card.get("reads", []))
                if kind == "action" and "result_fields" in card:
                    item["result_fields"] = deepcopy(card["result_fields"])
    p["guidance"] = "\n\n".join(guidance)
    p["goal"] = s["contract"]["deliver"]
    w = app.delivery.workshop if app else None
    if w and w.configure:
        w.configure(p, choices(s))
    model.separate_decisions(p)
    p["demo"] = s["lab"]
    if app:
        p["application"] = app.pin()
    p["selection"].update(
        agent=s["id"],
        version=s["version"],
        definition=fingerprint(s["items"]),
        workshop=w.version if w else s["connector"]["version"],
        methods={k: v["version"] for k, v in p["methods"].items()},
        options=choices(s),
    )
    from ..tasks import binding

    binding.activate(s, p)
    publication.activate(p, s.get("delivery"))
    with store.connection() as db:
        lock = center.plan(db, s, p, template)
    model.catalog(p)
    p["selection"].update(agentName=s["name"], team=s["team"], ontology=lock)
    p["announcement"] = (
        ("合成演练 · " if s["lab"] else "")
        + s["name"]
        + " v"
        + s["version"]
        + " · "
        + s["contract"]["boundary"]
    )
    return p
