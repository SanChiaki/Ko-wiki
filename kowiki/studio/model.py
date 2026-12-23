"""Projection boundary. Facts have parents and evidence, never executable model text."""

from __future__ import annotations

import math
import re
from copy import deepcopy

from .. import viewer
from ..ontology import Catalog, property_ref, qualify, require
from ..sources import fingerprint
from . import applications, files
from .store import short

TOKEN = re.compile(r"\{\{([a-z][a-zA-Z0-9_-]{0,80})\}\}")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def empty(pid, name, kind="generic", demo=False):
    return {
        "id": pid,
        "name": short(name, 96),
        "kind": kind,
        **({"application": applications.select(kind).pin()} if kind != "generic" else {}),
        "demo": demo,
        "rev": 1,
        "docs": {},
        "fields": {},
        "modules": {},
        "methods": {},
        "selection": {},
        "findings": [],
        "questions": {},
        "guidance": "",
        "records": {},
        "bindings": {},
        "pages": [],
        "messages": [],
        "conversations": [],
        "releases": [],
        "checks": {},
        "baseline": {},
        "announcement": "",
        "attachments": {},
        "last_generation": None,
    }


def _split_bindings(s, decisions):
    """Keep decision result addresses with the Agent. Modules remain independently readable."""

    def target(owner, field, value):
        return (
            qualify(owner, value)
            if field in ("uses", "creates")
            else property_ref(owner, value).rpartition(".")[0]
        )

    bindings = {}
    for owner, module in s["modules"].items():
        for section, fields in (("functions", ("reads",)), ("actions", ("edits", "uses", "creates"))):
            for item in module.get(section, []):
                refs = {}
                for field in fields:
                    links = {
                        str(i): v
                        for i, v in enumerate(item.get(field, []))
                        if target(owner, field, v) in decisions
                    }
                    if links:
                        refs[field] = links
                        item[field] = [v for i, v in enumerate(item[field]) if str(i) not in links]
                if section == "functions" and "returns" in item:
                    key = property_ref(owner, item["returns"]).rpartition(".")[0]
                    if key in decisions:
                        refs["returns"] = item.pop("returns")
                if refs:
                    bindings.setdefault(section, {})[qualify(owner, item["id"])] = refs
    if bindings:
        s["decisionBindings"] = bindings


def separate_decisions(s):
    """Normalize a *new* Studio project. Never migrate an existing signed revision.

    An application can supply decisions and their result fields directly.
    SDK v1 and imported candidates also accept the former role-based format.
    Dependency positions preserve the addressing of existing relation cards.
    """
    if "dependencies" in s:
        return s
    decisions = s.setdefault("decisions", {})
    for owner, module in s["modules"].items():
        for name, obj in list(module["objects"].items()):
            if obj.get("role") != "decision":
                continue
            ref = qualify(owner, name)
            require(ref not in decisions, "决策标识重复")
            item = module["objects"].pop(name)
            item.pop("role")
            if "properties" in item:
                item["results"] = item.pop("properties")
            decisions[ref] = item
    if not decisions:
        s.pop("decisions")
        return s
    _split_bindings(s, decisions)
    dependencies = s["dependencies"] = {}
    for owner, module in s["modules"].items():
        retained = []
        for index, edge in enumerate(module.get("links", [])):
            if any(qualify(owner, edge[k]) in decisions for k in ("from", "to")):
                dependencies.setdefault(owner, {})[str(index)] = edge
            else:
                retained.append(edge)
        if owner in dependencies:
            module["links"] = retained
    for q in s["questions"].values():
        if q.get("object") in decisions:
            q["decisionRef"] = q.pop("object")
    return s


def reference_modules(s):
    """Compile SDK v1 addresses on a copy for the existing validation/execution engine."""
    modules = deepcopy(s["modules"])
    for section, items in s.get("decisionBindings", {}).items():
        for ref, fields in items.items():
            owner, name = ref.split(".", 1)
            record = next((r for r in modules[owner][section] if r["id"] == name), None)
            require(record is not None, "找不到决策引用的函数或操作类型")
            for field, values in fields.items():
                if field == "returns":
                    record[field] = values
                else:
                    for position in sorted(values, key=int):
                        record[field].insert(int(position), values[position])
    for ref, item in s.get("decisions", {}).items():
        owner, name = ref.split(".", 1)
        require(
            owner in modules and name not in modules[owner]["objects"], "决策与对象的标识冲突或模块不存在"
        )
        record = {**deepcopy(item), "role": "decision"}
        if "results" in record:
            record["properties"] = record.pop("results")
        modules[owner]["objects"][name] = record
    for owner, edges in s.get("dependencies", {}).items():
        links = modules[owner].setdefault("links", [])
        for index in sorted(edges, key=int):
            links.insert(int(index), deepcopy(edges[index]))
    return modules


def reference_questions(s):
    questions = deepcopy(s["questions"])
    for q in questions.values():
        if "decisionRef" in q:
            ref = q.pop("decisionRef")
            require(ref in s.get("decisions", {}), "决策事项不存在")
            q["object"] = ref
    return questions


def editable_template(s):
    """Unpack a fresh application template for the existing versioned card compiler."""
    if s.get("decisions"):
        s["modules"] = reference_modules(s)
        s["questions"] = reference_questions(s)
        s.pop("decisions")
        s.pop("dependencies", None)
        s.pop("decisionBindings", None)
    return s


def catalog(s):
    return Catalog(reference_modules(s), deepcopy(s["methods"]))


def question_object(module, question, query=None):
    """Resolve declared decision references, objects and mapped properties only."""
    spec = query or question.get("query") or {}
    ref = question.get("decisionRef") or question.get("object") or spec.get("property", "").rpartition(".")[0]
    return qualify(module, ref) if ref else ""


def reference_views(s):
    """Resolve pinned catalog references for execution and historical signatures."""
    graph = viewer._definitions(catalog(s), s["selection"])
    questions = graph.pop("questions")
    for key, question in reference_questions(s).items():
        questions.setdefault(key, question)
    # A proposal can make a judgement explicit without changing the object's role.
    # Bind it through the exact question and object, never a look-alike label or a fact.
    for row in s.get("records", {}).values():
        if row.get("kind") not in ("proposal", "record", "decision"):
            continue
        key = row.get("question")
        q = questions.get(key)
        if not q:
            continue
        target = question_object(key.split(".")[0], q)
        if target in graph["objects"] and row.get("object") == target:
            q.setdefault("decision", q.get("question") or key)
    agent = {
        "goal": s.get("goal") or s["name"],
        "questions": questions,
        "guidance": graph.pop("guidance"),
    }
    if s.get("selection", {}).get("agent") and s.get("guidance"):
        agent["guidance"]["agent"] = s["guidance"]
    return graph, agent


def versioned_views(s):
    """Expose business objects and Agent judgements in separate namespaces.

    Released catalogs can encode a judgement as a role-bearing record. Its key
    still identifies result fields in historical evidence, never a business
    object in this view. Preserve edge ids for editing and reverse navigation.
    """
    graph, agent = reference_views(s)
    decisions, dependencies = {}, {}
    for key, item in list(graph["objects"].items()):
        if item.get("role") != "decision":
            continue
        del graph["objects"][key]
        decisions[key] = {
            **{k: item[k] for k in ("label", "description", "aliases", "functions", "actions") if k in item},
            "results": item["properties"],
        }
    for key, edge in list(graph["links"].items()):
        if edge["from"] in decisions or edge["to"] in decisions:
            dependencies[key] = graph["links"].pop(key)
    for q in agent["questions"].values():
        if q.get("object") in decisions:
            q["decisionRef"] = q.pop("object")
    for method in graph["methods"].values():
        targets = method.get("applies_to", [])
        bound = [k for k in targets if k in decisions]
        if bound:
            method["decisions"] = bound
            method["applies_to"] = [k for k in targets if k not in decisions]
    agent.update(decisions=decisions, dependencies=dependencies)
    return graph, agent


def definition_views(s):
    """One Function directory for Studio, including reviewed natural-language logic.

    Keep release pins and the v1 replay payload intact. A logic definition has a
    declared scope, NOT a receipt, a registered tool, or inferred property reads.
    The versioned source identifies exactly which text can be cited by a result.
    """
    graph, agent = versioned_views(s)
    functions = graph["functions"]
    for key, fn in functions.items():
        fn["version"] = graph["modules"].get(key.partition(".")[0])
    # An existing registry can legally give a function and a document the same
    # local name. Preserve both, and never route a document to the executable.
    subjects = {**graph["objects"], **agent["decisions"]}
    for ref, page in graph.pop("methods").items():
        key = ref if ref not in functions else ref + "~logic"
        require(key not in functions, "函数定义标识冲突，请核对版本")
        anchors = list(dict.fromkeys([*page.get("decisions", []), *page.get("applies_to", [])]))
        functions[key] = {
            "label": page["title"],
            "kind": "logic",
            "statement": page["body"],
            "version": page["version"],
            "sourceRef": ref,
            "reads": [],
        }
        for target in anchors:
            subjects[target].setdefault("functions", []).append(key)
    return graph, agent


FUNCTION_NAMES = {"logic": "判断", "check": "校验", "calculation": "计算"}


def scoped_functions(graph, definition):
    """Include an operation's checks once, even if also bound directly."""
    keys = list(definition.get("functions", []))
    for action in definition.get("actions", []):
        keys.extend(graph["actions"][action].get("criteria", []))
    return list(dict.fromkeys(keys))


def function_citations(row):
    """Exact source/version references, excluding merely applicable guidance."""
    for entry in (row, row.get("judgment") or {}):
        refs = entry.get("methodRefs") or []
        for ref in refs if isinstance(refs, list) else [refs]:
            if isinstance(ref, str):
                yield ref
            elif isinstance(ref, dict) and ref.get("key") and ref.get("version"):
                yield f"{ref['key']}@{ref['version']}"


def ontology(s):
    return definition_views(s)[0]


def validate_value(f, value):
    if value is None or value == "":
        return None
    kind = f.get("type", "string")
    if kind in ("number", "integer"):
        if isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value.strip()):
            value = float(value) if "." in value else int(value)
        require(
            type(value) in (float, int) and math.isfinite(value) and abs(value) <= 10**12,
            f"{f['label']} 需要有效数值",
        )
        if kind == "integer":
            require(value == int(value), f"{f['label']} 需要整数")
            value = int(value)
        require(f.get("min", -(10**12)) <= value <= f.get("max", 10**12), f"{f['label']} 超出范围")
    elif kind == "choice":
        require(value in f["choices"], f"{f['label']} 选项无效")
    else:
        value = short(str(value), 2000)
    return value


def set_fields(s, updates, actor, reason, *, evidence=None):
    require(isinstance(updates, dict) and 0 < len(updates) <= 120, "请提供需要修改的字段")
    evidence = evidence or {}
    for k, value in updates.items():
        require(k in s["fields"], f"找不到字段 {k}")
        f = s["fields"][k]
        value = validate_value(f, value)
        origin = evidence.get(k)
        previous = f.get("source", {})
        if origin:
            source = origin
        else:
            source = {
                "type": "manual",
                "by": actor,
                "rev": s["rev"],
                "reason": short(reason, 700),
                "prior": f.get("value"),
            }
            if "ref" in previous:
                source["replaced"] = {i: previous[i] for i in ("ref", "location", "name", "value")}
            elif previous.get("replaced"):
                source["replaced"] = previous["replaced"]
        f.update(value=value, source=source)


def bind(store, s, key, ref, location, actor, *, label=None, unit="", object_id=None):
    ev = files.evidence(store, s, ref, location)
    if not key:
        key = "field" + str(len(s["fields"]) + 1)
        while key in s["fields"]:
            key += "x"
    require(re.fullmatch(r"[a-z][a-zA-Z0-9_-]{0,80}", key), "请用小写字母开头的字段代号")
    if key not in s["fields"]:
        require(key not in facts(s), "不能覆盖计算结果")
        require(not object_id or object_id in catalog(s).objects, "未知对象")
        s["fields"][key] = {
            "label": short(str(label or ev["header"] or location), 120),
            "unit": short(unit, 16, empty=True),
            "object": object_id,
            "type": "number" if type(ev["value"]) in (float, int) else "string",
        }
    set_fields(s, {key: ev["value"]}, actor, "绑定原文", evidence={key: {**ev, "type": "source"}})
    return key


def display(v):
    if v is None or v == "":
        return "待核"
    if isinstance(v, bool):
        return "是" if v else "否"
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v)


def facts(s):
    result = {}
    app = applications.for_state(s)
    scope = s["fields"].get(app.scope, {}).get("value") if app and app.scope else None
    scope = scope or s.get("bindingProfile", {}).get("scope") or s["id"]
    for key, f in s["fields"].items():
        src = f.get("source", {})
        result[key] = {
            **f,
            "kind": "input",
            "parents": [],
            "scope": scope,
            "logic": src.get("reason") or "读取绑定的原文位置，按字段类型核对数值。",
            "pending": f.get("value") is None,
            "verified": src.get("type") == "source",
            "evidence": [src] if src else [],
        }
    for key, row in s["records"].items():
        result[key] = deepcopy(row)
    if app:
        app.derive(result)
    # Imported records can explicitly declare a null unit. Keep original project snapshots intact.
    for row in result.values():
        row["unit"] = row.get("unit") or ""
    for method in s["methods"].values():
        for obj in method["applies_to"]:
            for row in result.values():
                if row.get("object") == obj and row.get("kind") in ("decision", "record"):
                    row.setdefault("methods", []).append(
                        {
                            "id": method["module"] + "." + method["id"],
                            "version": method["version"],
                            "title": method["title"],
                            "body": method["body"],
                        }
                    )
    return result


def ancestors(fact_map, keys):
    """Stable, parent-first traversal with cycle detection, including shared ancestors once."""
    visiting, seen, ordered = set(), set(), []

    def walk(k):
        require(k in fact_map, f"资料字段 {k} 不存在")
        require(k not in visiting, "发现循环血缘")
        if k in seen:
            return
        visiting.add(k)
        for src in fact_map[k].get("parents", []):
            walk(src)
        visiting.remove(k)
        seen.add(k)
        ordered.append(k)

    for key in keys:
        walk(key)
    return ordered


def evaluate_template(template, f):
    def repl(m):
        k = m[1]
        require(k in f, f"未绑定字段 {k}")
        return display(f[k].get("value"))

    return TOKEN.sub(repl, template)


def shape_keys(item):
    return list(dict.fromkeys(TOKEN.findall(item.get("text", "")) + item.get("deps", [])))


def get_page(s, key):
    page = next((p for p in s["pages"] if p["id"] == key), None)
    require(page is not None, "找不到该页")
    return page


def get_shape(page, key):
    item = next((item for item in page["items"] if item["id"] == key), None)
    require(item is not None, "找不到该要素")
    return item


def resolve(s):
    """Produce the single display model used by the browser, native PPTX and trace export."""
    from .deck import geometry, wrap

    f = facts(s)
    slides, trace = [], {}
    for n, p in enumerate(s["pages"], 1):
        slide = {**p, "number": n, "items": []}
        shapes = {item["id"]: item for item in p["items"]}
        require(len(shapes) == len(p["items"]), "同页要素 ID 重复")
        for item in p["items"]:
            token = p["id"] + "/" + item["id"]
            direct = shape_keys(item)
            endpoints = []
            if "start" in item:
                for key in (item["start"], item["end"]):
                    require(key in shapes and shapes[key]["kind"] != "line", "连线端点不存在")
                    direct += shape_keys(shapes[key])
                    endpoints.append(p["id"] + "/" + key)
            direct = list(dict.fromkeys(direct))
            path = ancestors(f, direct)
            pending = [k for k in path if f[k].get("pending")]
            if item.get("autoPage") and not item.get("origin"):
                item = {**item, "text": str(n).zfill(2)}
            expression = item.get("text", "")
            if pending and item.get("ifMissing"):
                expression = item["ifMissing"]
                require(set(TOKEN.findall(expression)) <= set(direct), "待核说明引用了未声明的字段")
            if pending and item.get("compactMissing"):
                for k in pending:
                    if f[k].get("value") is not None:
                        continue
                    placeholder = "{{" + k + "}}"
                    unit = f[k].get("unit")
                    if unit:
                        expression = expression.replace(placeholder + " " + unit, placeholder)
                    if unit == "m":
                        expression = expression.replace(placeholder + " 米", placeholder)
            value = evaluate_template(expression, f)
            if item.get("excerpt"):
                value = value[slice(*item["excerpt"])]
            v = geometry(item, shapes)
            lines, fit, overflow = wrap(value, v)
            origin = item.get("origin", {"type": "template", "ref": p.get("template", s["kind"] + "@1")})
            changed = origin.get("type") in ("manual", "model") and not origin.get("reviewed")
            if endpoints and any(
                shapes[k].get("origin", {}).get("type") in ("manual", "model")
                for k in (item["start"], item["end"])
            ):
                changed = True
            status = (
                "pending"
                if pending
                else (
                    "edited"
                    if changed or any(not f[k].get("verified", False) for k in path)
                    else "linked"
                    if direct
                    else "template"
                )
            )
            if not direct and item.get("semantic") and not changed:
                status = "unbound"
            tr = {
                "id": token,
                "page": n,
                "pageId": p["id"],
                "label": item["label"],
                "value": value,
                "status": status,
                "direct": direct,
                "path": path,
                "origin": origin,
                "endpoints": endpoints,
                "excerpt": item.get("excerpt"),
                "expression": expression,
                "object": item.get("object"),
                "geometryChange": item.get("geometryChange"),
                "scope": list(dict.fromkeys(str(f[k].get("scope", "")) for k in direct)),
            }
            if s.get("presentation"):
                tr["delivery"] = {
                    "variant": s["presentation"]["variant"],
                    "section": p["id"],
                    "template": p.get("template"),
                }
            trace[token] = tr
            slide["items"].append(
                {
                    **v,
                    "token": token,
                    "value": value,
                    "lines": lines,
                    "fit": fit,
                    "overflow": overflow,
                    "status": status,
                }
            )
        slides.append(slide)
    return {"pages": slides, "facts": f, "trace": trace}


def lineage(s, rendered):
    from .publication import receipt

    return {
        **({"presentation": receipt(s, rendered["facts"])} if s.get("presentation") else {}),
        "format": "ko-lineage/1",
        "project": s["id"],
        "revision": s["rev"],
        "selection": s["selection"],
        "scope": s["name"],
        "facts": rendered["facts"],
        "elements": rendered["trace"],
        "ontologyDigest": fingerprint([reference_modules(s), s["methods"]]),
        **(
            {
                "adoptedResults": {
                    k: {
                        field: t[field]
                        for field in ("card", "receipt", "scope", "review", "snapshot", "digest")
                    }
                    for k, t in s["artifacts"].items()
                    if t["status"] == "adopted"
                }
            }
            if s.get("artifacts")
            else {}
        ),
        **(
            {"revisions": [p for p in s["impactPlans"] if p["state"] == "adopted"]}
            if s.get("impactPlans")
            else {}
        ),
        **({"mappingReview": s["mappingReview"]} if s.get("mappingReview") else {}),
        "sources": {k: d for k, d in s["docs"].items() if d["role"] in ("input", "reference")},
    }
