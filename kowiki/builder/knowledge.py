"""Incremental study attached to an authoring revision, outside the original training set."""

from __future__ import annotations

from copy import deepcopy

from ..agent.authoring import knowledge
from ..agent.provenance import TAGS, tag
from ..ontology import require
from ..sources import fingerprint
from ..workspace.store import now, uid
from . import bridge, harness_changes, materials, study


def _document(s, key):
    doc = s["docs"].get(key)
    require(doc and doc["use"] in materials.SOURCES, "请选择当前可学习的材料")
    return doc


def learned(s):
    """Count unique source files, including a candidate awaiting its first interview."""
    growth = s.get("growth", {})
    ids = set(growth.get("references", {}).values()) if growth.get("version") else set()
    ids.update(k for row in study.active(s) for k in row["docs"])
    ids.update(k for k, v in s.get("supplements", {}).items() if v["state"] == "ready")
    return ids


def prepare(store, s, b, actor):
    require(s["contract"], "请先保存 Agent 的交付目标")
    require(b.get("authorized") is True, "请确认材料与增量学习授权")
    require(bridge.enabled(s), "当前团队尚未启用 dsh Flash")
    if b["op"] == "addKnowledge":
        doc = materials.prepare(store, s, {**b, "use": "knowledge", "case": "", "shared": False}, actor)
        materials.validate(s, doc)  # In particular, reject held-out evidence BEFORE model access.
    else:
        doc = deepcopy(_document(s, b.get("key")))
        require(s.get("supplements", {}).get(doc["id"], {}).get("state") == "failed", "请仅重试失败的学习")
    entries = study._windows(store, s, [doc])
    meta = {"by": actor.name, "time": now(), "base": s["rev"], "document": doc["id"]}
    try:
        result = knowledge.learn(s["contract"], s["items"], doc, entries)
    except (ValueError, OSError, TimeoutError):
        # Do not persist an exception possibly containing a model reply, local path or private input.
        return doc, {**meta, "state": "failed", "suggestions": [],
                     "error": "学习或引用校验未通过。原件已保存，未修改定义。请检查模型和资料范围后重试。"}
    if not doc.get("tagReview"):
        doc["sourceTag"] = result["sourceTag"]
    for row in result["suggestions"]:
        target = s["items"].get(row["target"])
        row.update(id=uid("suggestion"), basis=fingerprint(target), status="pending")
    return doc, {**meta, **result, "state": "ready"}


def compatible(s, row):
    return (bool(s.get("connector"))
            and fingerprint(s["items"].get(row["target"])) == row["basis"]
            and not any(c["status"] == "pending" and c["item"] == row["target"]
                        for c in s["changes"].values()))


def review(store, s, b, actor):
    """Use a stored suggestion and a reviewed wording. Never take a target or citation from the client."""
    doc = _document(s, b.get("key"))
    batch = s.get("supplements", {}).get(doc["id"], {})
    item = next((r for r in batch.get("suggestions", []) if r["id"] == b.get("suggestion")), None)
    require(item and item["status"] == "pending" and b.get("confirmed") is True, "请确认尚待复核的建议")
    require(b.get("outcome") in ("merge", "dismiss"), "请选择合入或不采纳")
    if b["outcome"] == "dismiss":
        return {}
    require(compatible(s, item), "请先建立候选定义，或核对已变化的目标和冲突")
    thread = {"learning": {"doc": doc["id"], "sha": doc["sha"], "base": batch["base"]},
              "suggestions": [item]}
    candidate = deepcopy(s)
    harness_changes.merge(store, candidate, thread, {
        "confirmed": True, "selected": [{"id": item["id"], "body": b.get("body")}]
    }, actor)
    return {"items": candidate["items"], "changes": candidate["changes"], "edit": thread["merged"][0]}


def apply(s, b, actor, prepared):
    op = b["op"]
    if op in ("addKnowledge", "retryKnowledge"):
        doc, batch = prepared
        if op == "addKnowledge":
            materials.validate(s, doc)
        s["docs"][doc["id"]] = doc
        s.setdefault("supplements", {})[doc["id"]] = batch
        if batch["state"] == "failed":
            return "材料已保存，自动学习未完成，可在知识页重试"
        return f"已自动学习 · {len(batch['suggestions'])} 条建议"
    doc = _document(s, b["key"])
    if op == "tagKnowledge":
        require(b.get("tag") in TAGS, "请选择一个基础标签")
        doc["sourceTag"] = b["tag"]
        doc["tagReview"] = {"by": actor.name, "time": now()}
        return "已确认来源 · " + b["tag"]
    row = next(r for r in s["supplements"][doc["id"]]["suggestions"] if r["id"] == b["suggestion"])
    if prepared:
        s.update(items=prepared["items"], changes=prepared["changes"])
        row["change"] = prepared["edit"]["change"]
        for key in ("ack", "proof", "witness"):
            s.pop(key, None)
    row.update(status=b["outcome"], reviewedBy=actor.name, reviewedAt=now())
    return ("已合入草稿 · " if prepared else "不采纳 · ") + row["title"]


def public(s):
    result = {}
    for key, batch in s.get("supplements", {}).items():
        result[key] = {
            **batch,
            "notes": [{k: v for k, v in note.items() if k != "receipt"} for note in batch.get("notes", [])],
            "suggestions": [
                {**row, "canMerge": compatible(s, row), "applied": s["changes"].get(
                    row.get("change"), {}).get("after", {}).get("body", "")}
                for row in batch["suggestions"]
            ],
        }
    return result


def references(s):
    """Only reviewed changes still present in this definition count as learning evidence."""
    for k, batch in s.get("supplements", {}).items():
        doc = s["docs"][k]
        for row in batch["suggestions"]:
            c = s["changes"].get(row.get("change"))
            if not c or c["status"] != "merge" or c["after"] != s["items"].get(c["item"]):
                continue
            item = c["after"]
            for v in row["evidence"]:
                yield item, {"ref": k, "name": doc["name"], "sourceTag": tag(doc),
                             "location": v["where"], "quote": v["quote"], "kind": "reference"}


def origins(s):
    """Annotate copies of the revision's evidence. Keep the signed source record unchanged."""
    result = deepcopy(s.get("growth", {}).get("decisionSources", {}))
    refs = s.get("growth", {}).get("references", {})
    for evidence in result.values():
        for rows in (*evidence.get("inputs", {}).values(), *evidence.get("logic", {}).values(),
                     *evidence.get("elements", [])):
            for row in rows:
                doc = s["docs"].get(refs.get(row.get("ref")))
                if doc:
                    row["sourceTag"] = tag(doc)
    for item, proof in references(s):
        if item["kind"] == "action" and item.get("target"):
            group = result.setdefault(item["target"], {})
            group.setdefault("actions", {}).setdefault(item["key"], []).append(proof)
    return result
