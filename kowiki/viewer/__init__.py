"""A standalone, read-only projection of a candidate or a pinned ontology.

The page never reads arbitrary project files. A caller must explicitly opt into
showing one project's records, or one saved replay without its answer key.
"""
from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

from .. import decisions, delivery, evaluation, learning, registry
from ..ontology import property_ref, qualify, require, text
from ..sources import Sources, same

ROOT = Path(__file__).parent


def _pick(obj, keys):
    return {k: obj[k] for k in keys.split() if k in obj}


def _definitions(catalog, selection):
    objects, functions, actions, links, methods = {}, {}, {}, {}, {}
    questions, guidance = {}, {}
    for key, obj in catalog.objects.items():
        owner = key.split(".")[0]
        parents = obj.get("is_a", [])
        objects[key] = {
            **_pick(obj, "label aliases identity description role"),
            "properties": {name: _pick(spec, "label description type unit required")
                           for name, spec in catalog.fields[key].items()},
            "functions": catalog.binding(key, "functions"),
            "actions": catalog.binding(key, "actions"),
            "parents": [qualify(owner, parent) for parent in ([parents] if text(parents) else parents)],
        }
    for i, link in enumerate(catalog.links, 1):
        links[str(i)] = _pick(link, "name label module from to as_role role fields qualification cardinality takes")
    for key, fn in catalog.functions.items():
        owner = key.split(".")[0]
        functions[key] = {**_pick(fn, "kind statement label applies_when exceptions"),
                          "reads": [property_ref(owner, x) for x in fn.get("reads", [])]}
        if "returns" in fn:
            functions[key]["returns"] = property_ref(owner, fn["returns"])
    for key, action in catalog.actions.items():
        owner = key.split(".")[0]
        actions[key] = {
            **_pick(action, "label does outputs only_outputs"),
            **{field: [qualify(owner, x) for x in action.get(field, [])] for field in ("criteria", "uses", "creates")},
            "edits": [property_ref(owner, x) for x in action.get("edits", [])],
        }
    for key, method in catalog.methods.items():
        methods[key] = _pick(method, "title version body applies_to")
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
    return {"selection": selection, "modules": {k: m["version"] for k, m in catalog.modules.items()},
            "objects": objects, "links": links, "functions": functions, "actions": actions, "methods": methods,
            "questions": questions, "guidance": guidance, "records": [], "warnings": []}


def _evidence(item):
    return _pick(item, "source version location property value unit header quote ref label")


def _records(data, folder, releases, project, lock):
    require(text(project), "请指定要查看的项目")
    if (folder / "project.yaml").exists():
        require(Sources(folder).project == project, "指定项目与项目目录不匹配")
    book = decisions.Book(folder, releases, project=project)
    selected = {k for k, r in book.rows.items() if r["lock"] == lock}
    require(selected, "该项目在指定版本锁下没有决策记录，可省略 --project 只查看定义")
    data["project"] = project
    visible = (selected - (book.invalid - book.stale_only)) & book.catalogs.keys()
    if selected - visible:
        data["warnings"].append(f"{len(selected - visible)} 条记录未通过结构检查，已排除")
    for key in sorted(visible):
        row = book.rows[key]
        if book.current(key):
            state = "current"
        elif key in book.retired:
            state = "retired"
        elif row["status"] == "revoked":
            state = "revoked"
        elif key in book.stale:
            state = "stale"
        elif row["status"] == "draft":
            state = "draft"
        else:
            state = "stale"
        record = {
            **_pick(row, "id decision scope status result rationale assumptions uncertainties reviewed_by methods"),
            "state": state,
            "evidence": [_evidence(e) for e in row["evidence"]],
            "premises": [p[1] for p in sorted(book.premises[key] & visible)],
        }
        if book.premises[key] - visible:
            record["outside"] = len(book.premises[key] - visible)
        if book.replaces.get(key) in visible:
            record["supersedes"] = row["supersedes"]
        if row.get("chose"):
            record["action"] = qualify(row["decision"].split(".")[0], row["chose"])
        data["records"].append(record)
    if any(p.code == "record-yaml" for p in book.problems):
        data["warnings"].append("有无法解析的记录文件，请复核。当前有效性无法确认。")


def _citations(item):
    """Show the scope and operation behind a number without copying source tables."""
    if "trace" not in item:
        return [_evidence(e) for e in item.get("evidence", [])]
    trace = item["trace"]
    spec = trace["mapping"]
    evidence = {"ref": trace["source"]["ref"], "mapping": item["mapping"], "query": spec,
                "location": spec["sheet"], "column": trace["column"], "scope": item["scope"],
                "matched": len(trace["rows"]), "missing": len(trace["missing"])}
    if "supports" in item:
        if "pending" in item:
            evidence["pending"] = item["pending"]
        else:
            evidence.update(value=item["value"], unit=item.get("unit"))
    return [evidence]


def _replay(data, folder, releases, app, name):
    # Rebuild from bound input versions, not from expected values or historic findings.
    saved = evaluation.load(folder, name)
    require(saved["view"]["selection"] == app.selection, "回放与当前选择不一致")
    view = delivery.apply(folder, releases, app, saved["case"])
    require(same(view, saved["view"]), "回放依据或结果已发生变化，请重新评估")
    data.update(project=view["project"], run=name)
    supports = {}
    for item in view["items"].values():
        if "supports" in item:
            supports.setdefault(item["supports"], []).extend(_citations(item))
    for key, item in view["items"].items():
        if "supports" in item:
            continue
        qid = qualify(app.module, item["question"])
        question = data["questions"][qid]
        kind, _, sid = item["scope"].partition(":")
        record = {"id": key, "question": qid, "decision": question.get("object"),
                  "scope": {"kind": kind, "id": sid}, "kind": item["kind"],
                  "sections": [title for title, ids in view["sections"].items() if key in ids],
                  "evidence": _citations(item) + supports.get(key, []),
                  "rationale": item.get("rationale", item.get("pending", "")),
                  "state": "pending" if "pending" in item else "proposal" if item["kind"] == "proposal" else "replay"}
        if "chain" in item:
            first, *parents = item["chain"]
            record.update(_pick(first, "rationale assumptions uncertainties"), record=first["id"])
            record["evidence"].extend(_evidence(e) for e in first["evidence"])
            record["chain"] = [{**_pick(node, "id rationale assumptions uncertainties"),
                                "evidence": [_evidence(e) for e in node["evidence"]]} for node in parents]
        if "value" in item and "pending" not in item:
            value = item["value"]
            record["result"] = value if isinstance(value, dict) else {"本次结果": value}
            record["unit"] = item.get("unit")
        data["records"].append(record)


def project_view(folder, releases=None, *, lock=None, candidate=None, project=None, run=None):
    require(bool(lock) != bool(candidate), "选择一个候选或版本锁")
    require(project is None or (lock and run is None), "查看决策记录需要单独选择项目和版本锁")
    if candidate or run:
        app = learning.select(folder, releases, candidate=candidate, lock=lock)
        data = _definitions(app.catalog, app.selection)
    else:
        require(releases is not None, "需要指定 --registry")
        catalog = registry.load_lock(folder, releases, lock)
        data = _definitions(catalog, {"lock": lock})
    if project is not None:
        _records(data, folder, releases, project, lock)
    if run:
        _replay(data, folder, releases, app, run)
    return data


def render(data):
    """Embed inert JSON and hash only the local renderer. No network or eval."""
    contents = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":"), default=str)
    contents = contents.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    js = (ROOT / "viewer.js").read_text(encoding="utf-8")
    sha = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    template = (ROOT / "index.html").read_text(encoding="utf-8")
    return (template.replace("__SCRIPT_HASH__", sha)
            .replace("/*__CSS__*/", (ROOT / "viewer.css").read_text(encoding="utf-8"))
            .replace("/*__JS__*/", js).replace("__SNAPSHOT__", contents))


def write(path, data):
    require(path.suffix.lower() == ".html", "请指定 .html 文件")
    registry.write_once(path, render(data))
    return {"html": str(path.resolve()), "selection": data["selection"], "records": len(data["records"]),
            "warnings": data["warnings"]}
