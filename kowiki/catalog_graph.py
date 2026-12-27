"""Canonical ontology projection shared by authoring, applications and read-only viewers."""

from . import learning
from .ontology import property_ref, qualify, text


def pick(obj, keys):
    return {k: obj[k] for k in keys.split() if k in obj}


def definitions(catalog, selection):
    objects, functions, actions, links, methods = {}, {}, {}, {}, {}
    questions, guidance = {}, {}
    for key, obj in catalog.objects.items():
        owner = key.split(".")[0]
        parents = obj.get("is_a", [])
        objects[key] = {
            **pick(obj, "label aliases identity description role"),
            "properties": {
                name: pick(spec, "label description type unit required")
                for name, spec in catalog.fields[key].items()
            },
            "functions": catalog.binding(key, "functions"),
            "actions": catalog.binding(key, "actions"),
            "parents": [
                qualify(owner, parent)
                for parent in ([parents] if text(parents) else parents)
            ],
        }
    for i, link in enumerate(catalog.links, 1):
        links[str(i)] = pick(
            link,
            "name label module from to as_role role fields qualification cardinality takes includeInBrief",
        )
    for key, fn in catalog.functions.items():
        owner = key.split(".")[0]
        functions[key] = {
            **pick(fn, "kind statement label applies_when exceptions"),
            "reads": [property_ref(owner, x) for x in fn.get("reads", [])],
        }
        if "returns" in fn:
            functions[key]["returns"] = property_ref(owner, fn["returns"])
    for key, action in catalog.actions.items():
        owner = key.split(".")[0]
        actions[key] = {
            **pick(action, "label does outputs only_outputs applies_when exceptions"),
            **{
                field: [qualify(owner, x) for x in action.get(field, [])]
                for field in ("criteria", "uses", "creates")
            },
            "edits": [property_ref(owner, x) for x in action.get("edits", [])],
            # Omit absent annotations so existing, pinned definitions keep their exact content.
            **{
                field: [property_ref(owner, x) for x in action[field]]
                for field in ("reads", "result_fields") if field in action
            },
        }
    for key, method in catalog.methods.items():
        methods[key] = pick(method, "title version body applies_to")
    for module, definition in catalog.modules.items():
        app = definition.get("delivery")
        if not app:
            continue
        learning.check_delivery(catalog, module, app)
        guidance[module] = app["guidance"]
        for key, q in app["questions"].items():
            entry = questions[qualify(module, key)] = dict(q)
            if "object" in q:
                entry["object"] = qualify(module, q["object"])
            if "mapping" in q:
                entry["query"] = app["mappings"][q["mapping"]]
    return {
        "selection": selection,
        "modules": {k: m["version"] for k, m in catalog.modules.items()},
        "objects": objects,
        "links": links,
        "functions": functions,
        "actions": actions,
        "methods": methods,
        "questions": questions,
        "guidance": guidance,
        "records": [],
        "warnings": [],
    }
