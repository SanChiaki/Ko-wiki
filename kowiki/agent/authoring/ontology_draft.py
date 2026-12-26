"""Project a pinned element scope and its grounded impacts into an unapproved KoWiki definition."""
from __future__ import annotations

import json
from collections import defaultdict

from ... import _files, learning, registry
from ...ontology import require
from ...sources import fingerprint
from .. import decision_review, definition, projection
from . import checkpoint_store as store
from . import induction
from .session import load


def decisions(draft):
    matches = defaultdict(list)
    for row in draft["matches"]:
        matches[row["element"]].append(row)
    blocked = set(draft["conflicts"])
    for item in draft["elements"]:
        links = []
        rules = []
        for row in matches[item["id"]]:
            if row["topic"] in blocked:
                row = {**row, "impact": "conflict", "status": "review"}
            links.append(row)
        dispute = draft.get("disputes", {}).get(item["id"])
        conflict = bool(dispute) or any(row["impact"] == "conflict" and row["status"] != "example"
                                        for row in links)
        # An unresolved contradiction suspends logic on this element, including earlier rules.
        for i, row in enumerate(links):
            if row["status"] == "applied":
                if conflict:
                    links[i] = {**row, "status": "review", "impact": "conflict",
                                "conflictReason": dispute or "同一要素存在待核分歧"}
                elif row["impact"] == "refine":
                    rules.append(row["evidence"]["quote"])
        yield {
            **item, "decision": "business." + item["choice"], "matches": links,
            "rules": list(dict.fromkeys(rules)), "conflict": conflict,
            "supported": any(row["status"] == "applied" for row in links),
            "pending": sum(row["status"] == "review" for row in links),
            "verifySource": any(row["status"] == "applied" and row["verifySource"] for row in links),
        }


def summary(draft):
    rows = list(decisions(draft))
    return {
        "groups": len({r["group"] for r in rows}), "elements": len(rows),
        "decisions": len({r["decision"] for r in rows}),
        "rows": sum(len(r["sources"]) for r in rows), "topics": len(draft["checked"]),
        "supported": sum(r["supported"] for r in rows), "withRules": sum(bool(r["rules"]) for r in rows),
        "notCovered": sum(not r["supported"] for r in rows), "pending": sum(r["pending"] for r in rows),
        "conflicts": sum(r["conflict"] for r in rows), "verifySource": sum(r["verifySource"] for r in rows),
        "examples": sum(m["status"] == "example" for r in rows for m in r["matches"]),
        **({"newElements": len(draft["scopeReview"])} if draft.get("scopeReview") else {}),
    }


def application(draft, goal):
    """Compile the Agent's proposed judgments with independent fields and evidence for each element."""
    objects, choices, notes = {}, {}, {}
    for row in decisions(draft):
        group, name, key = row["group"], row["name"], row["id"]
        suffix = fingerprint(group)[:16]
        before, after = "basis-" + suffix, "result-" + suffix
        for subject, label, field in ((before, "依据", "input"), (after, "判断结果", "result")):
            obj = objects.setdefault(subject, {
                "id": subject, "label": group + " · " + label, "identity": group + "的" + label,
                "description": "要素所列" + group + "的" + label, "fields": {},
            })
            obj["fields"][key] = [row[field], "string"]
        choice = choices.setdefault(row["choice"], {
            "id": row["choice"], "label": row["label"], "goal": row["goal"], "method": "",
            "fields": {}, "inputs": [before], "outputs": [after], "depends": [], "functions": [], "actions": [],
        })
        choice["fields"][key] = [row["result"], "string"]
        statement = "\n".join(row["rules"]) or name + (
            "依据存在冲突，待核实。" if row["conflict"] else "判断条件待补充原文依据。"
        )
        choice["method"] = (choice["method"] + "\n" + statement).strip()
        read, result = "business." + before + "." + key, row["decision"] + "." + key
        note = notes.setdefault(row["decision"], {"elements": [], "reads": [], "rules": {}})
        note["elements"].append({"group": group, "name": name, "listed": True, "results": [result]})
        note["reads"].append(read)
        for line in decision_review.clauses(statement):
            rule = note["rules"].setdefault(fingerprint(line), {
                "reads": [], "writes": [], "basis": "stated" if row["rules"] else "open",
            })
            if read not in rule["reads"]:
                rule["reads"].append(read)
                rule["writes"].append(result)
    return induction.application({
        "base": {"objects": list(objects.values()), "relations": []}, "decisions": list(choices.values()),
        "guidance": "按要素核对适用依据。未覆盖、冲突和待核项保留缺口。当前为知识草稿，尚未验证交付能力。",
        "decisionNotes": notes,
    }, goal)


def graph(project):
    result = projection.portable_graph(project)
    decision_review.verify_review(result)
    definition.check_prerequisites(result["decisions"])
    return result


def pin(root, draft, goal):
    # A failed projection must never advance the published checkpoint.
    graph(application(draft, goal))
    return {**summary(draft), "digest": store._store(root, "ontologies", draft)}


def initial(root, elements, goal, receipts):
    return pin(root, {"elements": elements, "checked": {}, "matches": [], "conflicts": [], "receipts": receipts}, goal)


def read(root, pointer):
    require(pointer, "该版本尚未登记要素表")
    data = store._read(root, "ontologies", pointer["digest"])
    require(pointer == {**summary(data), "digest": pointer["digest"]}, "本体摘要与检查点不一致")
    return data


def outline(root, pointer):
    """Only confirmed reference clauses may guide induction. Keep case facts and proposals out."""
    if not pointer:
        return None
    draft = read(root, pointer)
    refs = {p["ref"] for row in draft.get("scopeReview", []) for p in row["sources"]}
    materials, items = set(), []
    for row in decisions(draft):
        refs.update(p["ref"] for p in row["sources"])
        item = {k: row[k] for k in ("group", "name", "label", "goal", "input", "result", "conflict", "verifySource")}
        item["rules"] = []
        for entry in row["matches"]:
            if entry["status"] == "applied" and entry["impact"] == "refine":
                point = entry["evidence"]
                materials.add(point["ref"])
                item["rules"].append({k: point[k] for k in ("source", "quote")})
        items.append(item)
    return {"elementRefs": sorted(refs), "references": sorted(materials), "items": items}


def _derived(s):
    target = s.path / "knowledge/derived"
    for directory in (target.parent, target):
        require(directory.is_dir() and not directory.is_symlink() and not getattr(directory, "is_junction", lambda: False)(),
                "知识库派生目录不可通过链接写入")
    return target


def output(s, pointer):
    target = _derived(s)
    own = target / ("ontology-" + pointer["digest"])
    require(not own.is_symlink() and not getattr(own, "is_junction", lambda: False)(), "本体目录不能是链接")
    return own if own.is_dir() else target


def _write(s, pointer, files):
    """Preserve a reader's existing analysis, including a manually written impact.json."""
    data = {name: (registry.dump(value) if name.endswith(".yaml") else
                   json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False)).encode("utf8")
            for name, value in files.items()}
    target = output(s, pointer)

    def changed(path, raw):
        return path.is_symlink() or (path.exists() and (not path.is_file() or _files.read_bytes(path) != raw))

    if any(changed(target / name, raw) for name, raw in data.items()):
        target = _derived(s) / ("ontology-" + pointer["digest"])
    for name, raw in data.items():
        path = target / name
        if path.exists():
            require(not path.is_symlink() and path.is_file() and _files.read_bytes(path) == raw,
                    "本体草稿副本也已有改动，保留原文件，可用 ontology 查看已核实的版本")
        else:
            with _files.writer(path) as handle:
                handle.write(raw)


def publish(s, pointer):
    """Disposable projections of the same immutable object. Never overwrite a runnable Agent."""
    draft = read(s.path / store.ROOT, pointer)
    project = application(draft, s.goal)
    target = _derived(s)
    rows = list(decisions(draft))
    changes = []
    index = load(target / "learning.json")
    documents = index.pop("files")
    require(index == s.get("batch")["wiki"] and ("indexDigest" not in index or
            index["indexDigest"] == fingerprint(documents)), "知识库来源索引已变化")
    entries = {r["ref"]: r for r in documents}
    for row in rows:
        for match in row["matches"]:
            source = entries[match["evidence"]["ref"]]
            if source.get("page"):
                match["sourcePage"] = "knowledge/" + source["page"]
            path = "knowledge/wiki/" + match["topic"] + ".md"
            if (s.path / path).is_file():
                match["topicPage"] = path
            changes.append({"decision": row["decision"], **match})
        if not row["supported"]:
            changes.append({"decision": row["decision"], "element": row["id"],
                            "impact": "not-covered", "status": "open"})
    for item in draft.get("scopeReview", []):
        changes.append({"element": item["id"], "impact": "new", "status": "review", "proposedElement": item})
    base = {"ontology": pointer, "status": "draft"}
    module = projection.reference_modules(project)["business"]
    module.pop("version", None)
    study = {"ontology": {**module, "review_required": True}, "review_required": True,
             "questions": {}, "mappings": {}, "findings": [],
             "guidance": "\n\n".join([project["guidance"], *[m["title"] + "\n" + m["body"]
                                                          for m in project["methods"].values()]])}
    learning.preview_definition(study)
    _write(s, pointer, {
        "ontology-draft.json": {**base, "graph": graph(project)},
        "ontology-draft.yaml": {**base, "study": study, "methods": project["methods"],
                                "decisionNotes": project["decisionNotes"]},
        "proposed.patch.yaml": {**base, "changes": changes},
        "impact.json": {**base, "elements": rows, "topics": list(draft["checked"]),
                        "scopeReview": draft.get("scopeReview", [])},
    })


def query(s, *, at=None, element=None, start=0, full=False):
    book = store.Archive(s, at=at)
    require(start >= 0, "起始序号须为非负整数")
    pointer = book.ontology
    if not book.history and (s.path / "batch.json").exists():
        pointer = s.get("batch").get("ontology")
    draft = read(book.root, pointer)
    response = {"ontology": pointer, "status": "draft",
                "checkpoint": book.history[-1]["id"] if book.history else None}
    if draft.get("scopeReview"):
        response["scopeReview"] = draft["scopeReview"]
    if full:
        response["graph"] = graph(application(draft, s.goal))
    if element:
        rows = [r for r in decisions(draft) if element in (r["id"], r["decision"], r["name"])]
        require(rows, "本体中没有这个要素")
        response["elements"] = [{**r, "matches": r["matches"][start:start+40],
                                 "totalMatches": len(r["matches"])} for r in rows]
        response["next"] = start + 40 if any(len(r["matches"]) > start + 40 for r in rows) else None
    elif not full:
        response["elements"] = [{k: r[k] for k in ("id", "group", "name", "supported", "conflict", "pending", "verifySource")}
                                for r in list(decisions(draft))[start:start+80]]
        response["next"] = start + 80 if len(draft["elements"]) > start + 80 else None
    return response
