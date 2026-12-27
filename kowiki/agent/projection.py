"""Separate reusable objects from Agent decision dependencies and output addresses."""

from copy import deepcopy

from .. import catalog_graph
from ..ontology import Catalog, property_ref, qualify, require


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
        for section, fields in (
            ("functions", ("reads",)),
            ("actions", ("reads", "result_fields", "edits", "uses", "creates")),
        ):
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
                        item[field] = [
                            v for i, v in enumerate(item[field]) if str(i) not in links
                        ]
                if section == "functions" and "returns" in item:
                    key = property_ref(owner, item["returns"]).rpartition(".")[0]
                    if key in decisions:
                        refs["returns"] = item.pop("returns")
                if refs:
                    bindings.setdefault(section, {})[qualify(owner, item["id"])] = refs
    if bindings:
        s["decisionBindings"] = bindings


def separate_decisions(s):
    """Normalize a new definition. Never migrate an existing signed revision.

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
            require(record is not None, "找不到决策引用的规则或动作")
            for field, values in fields.items():
                if field == "returns":
                    record[field] = values
                else:
                    for position in sorted(values, key=int):
                        record[field].insert(int(position), values[position])
    for ref, item in s.get("decisions", {}).items():
        owner, name = ref.split(".", 1)
        require(
            owner in modules and name not in modules[owner]["objects"],
            "决策与对象的标识冲突或模块不存在",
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
    ref = (
        question.get("decisionRef")
        or question.get("object")
        or spec.get("property", "").rpartition(".")[0]
    )
    return qualify(module, ref) if ref else ""


def reference_views(s):
    """Resolve pinned catalog references for execution and historical signatures."""
    graph = catalog_graph.definitions(catalog(s), s["selection"])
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
            **{
                k: item[k]
                for k in ("label", "description", "aliases", "functions", "actions")
                if k in item
            },
            "results": item["properties"],
        }
        if key in s.get("decisionNotes", {}):
            decisions[key]["review"] = deepcopy(s["decisionNotes"][key])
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
    """One Function directory for all hosts, including reviewed natural-language logic.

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
        require(key not in functions, "规则定义标识冲突，请核对版本")
        anchors = list(
            dict.fromkeys([*page.get("decisions", []), *page.get("applies_to", [])])
        )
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
    # Keep links to unchanged clauses. An edit never inherits an earlier citation by position.
    from .decision_review import current_rules

    for row in agent["decisions"].values():
        if "review" in row:
            current_rules(row, functions)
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


def project(p, session=None):
    """One function list for new model inputs. Rebuild a stored v1 brief in its original shape."""
    legacy = False
    if session is not None and (session.path / "brief.json").is_file():
        # Use the recorded schema, never the recorded values, to resolve the current pins.
        legacy = any("methods" in d for d in session.get("brief")["decisions"].values())
    graph, agent = versioned_views(p) if legacy else definition_views(p)

    def logic(key, decision):
        if legacy:
            docs = [
                (ref, f)
                for ref, f in graph["methods"].items()
                if key in f.get("decisions", [])
            ]
            return {
                "methodRefs": [
                    {"key": ref, "version": f["version"]} for ref, f in docs
                ],
                "methods": [f["body"] for _, f in docs],
                "functions": [
                    {"id": f, **graph["functions"][f]}
                    for f in decision.get("functions", [])
                ],
            }
        functions = [
            {"id": f, **graph["functions"][f]}
            for f in scoped_functions(graph, decision)
        ]
        return {
            # This is the immutable v1 evidence reference, not a second logic definition.
            "methodRefs": [
                {"key": f["sourceRef"], "version": f["version"]}
                for f in functions
                if "sourceRef" in f
            ],
            "functions": functions,
        }

    result = {
        "objects": {
            k: {
                "label": o["label"],
                "identity": o.get("identity"),
                "fields": o["properties"],
                "properties": {
                    f: v.get("label", f) for f, v in o["properties"].items()
                },
            }
            for k, o in graph["objects"].items()
        },
        "relations": [
            [v["from"], v.get("label", v["name"]), v["to"]]
            for v in graph["links"].values()
        ],
        "decisions": {
            k: {
                "label": d["label"],
                "goal": d.get("description", ""),
                "depends": [
                    e["to"]
                    for e in agent["dependencies"].values()
                    if e["from"] == k
                    and e["role"] == "input"
                    and e["to"] in agent["decisions"]
                ],
                "results": d.get("results", {}),
                **({"review": d["review"]} if "review" in d else {}),
                "inputs": [
                    e["to"]
                    for e in agent["dependencies"].values()
                    if e["from"] == k
                    and e["role"] == "input"
                    and e["to"] in graph["objects"]
                ],
                "outputs": [
                    e["to"]
                    for e in agent["dependencies"].values()
                    if e["from"] == k and e["role"] == "output"
                ],
                **logic(k, d),
                "actions": [
                    {"id": a, **graph["actions"][a]} for a in d.get("actions", [])
                ],
            }
            for k, d in agent["decisions"].items()
        },
        **(
            {"capabilities": p["selection"]["capabilities"]}
            if p["selection"].get("capabilities")
            else {}
        ),
        "requirements": {
            k: v for k, v in agent["questions"].items()
            if not v.get("decisionRef") or v.get("requirement") is True
        },
        "guidance": p["guidance"],
    }
    # Do not change the three-column relation format used by existing hosts. A
    # reviewed condition is part of the definition even when both ids stay put.
    for edge in (*graph["links"].values(), *agent["dependencies"].values()):
        if not edge.get("includeInBrief"):
            continue
        detail = {k: edge[k] for k in ("from", "to", "label", "role", "qualification") if k in edge}
        ends = [k for k in (edge["from"], edge["to"]) if k in result["decisions"]]
        if ends:
            for key in ends:
                result["decisions"][key].setdefault("relationships", []).append(detail)
        else:
            result["objects"][edge["from"]].setdefault("relationships", []).append(detail)
    return result


def portable_graph(p):
    """Only approved definitions. Source documents and mutable run state stay with their owner."""
    graph = project(p)
    core, _ = definition_views(p)
    graph.update(functions=core["functions"], actions=core["actions"])
    for k, v in core["objects"].items():
        for field in ("functions", "actions", "description"):
            if v.get(field):
                graph["objects"][k][field] = v[field]
    return graph
