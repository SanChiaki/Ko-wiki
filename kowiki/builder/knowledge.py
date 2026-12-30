"""Incremental study attached to an authoring revision, outside the original training set."""

from __future__ import annotations

from copy import deepcopy

from ..agent.authoring import knowledge, vision
from ..agent.provenance import TAGS, tag
from ..ontology import require
from ..registry import identifier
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
    refs = growth.get("references", {})
    if growth.get("coverage"):
        ids = {refs[row["ref"]] for row in growth["coverage"]["files"] if row["blocks"] and row["ref"] in refs}
    else:
        ids = set(refs.values()) if growth.get("version") else set()
    ids.update(k for row in study.active(s) for k in row["docs"])
    ids.update(k for k, v in s.get("supplements", {}).items() if v["state"] == "ready")
    # The source tag "一线输入" is shared by training examples and live jobs.
    # Only the explicit learning purpose may contribute to a knowledge count.
    ids.update(k for case in s.get("addedCases", []) if case.get("compared") for k in case["docs"])
    return ids.intersection(d["id"] for d in materials.pick(s, materials.SOURCES)
                            if not d.get("unreadable") and not d.get("superseded"))


def catalog_sources(draft):
    """Only shareable structured sources already learned in the sealed authoring revision."""
    return {k: d for k in learned(draft)
            if (d := draft["docs"][k])["ext"] in (".xlsx", ".csv")
            and (d["use"] in ("product", "guide", "standard")
                 or (d["use"] == "knowledge" and d.get("sourceTag") == "产品文档"))}


def folder(store, s, doc):
    return store.root / "knowledge-study" / identifier(s["id"]) / doc["sha"]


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
    images = b.get("allowImages") is True
    require(not doc.get("visualOnly") or images, "纯图像资料需另行授权 dsh Flash 读图")
    data = materials.read(store, s, doc)
    coverage = {"passages": 0, "characters": 0}

    def entries():
        for entry in study.passages(data, doc):
            coverage["passages"] += 1
            coverage["characters"] += len(entry["quote"])
            yield entry

    meta = {"by": actor.name, "time": now(), "base": s["rev"], "document": doc["id"]}
    if doc.get("unreadable"):
        return doc, {**meta, "state": "failed", "suggestions": [], "error": doc["unreadable"]}
    try:
        visual = None
        root = folder(store, s, doc)
        if images and doc.get("visualCount"):
            reader = vision.Study(root / "vision", s["contract"]["deliver"], authorized=True)
            rows = reader.document("ref1@1", "reference", store.blob(s["id"], doc["sha"]),
                                   doc["ext"], data)
            visual = vision.persist(root / "vision", rows)
            meta["vision"] = vision.public(visual)
        result = knowledge.learn(s["contract"], s["items"], doc, entries(), visual=visual, cache=root)
        meta["coverage"] = {"windows":len(result["notes"]), **coverage}
    except vision.BudgetReached as exc:
        return doc, {**meta, "state": "failed", "suggestions": [], "error": str(exc)}
    except (ValueError, OSError, TimeoutError):
        # Do not persist an exception possibly containing a model reply, local path or private input.
        return doc, {**meta, "state": "failed", "suggestions": [],
                     "error": "学习或引用校验未通过。原件已保存，未修改定义。请检查模型和资料范围后重试。"}
    if doc["ext"] == ".pdf":
        from .manuals import capture

        capture(store, s, doc, data, visual=visual, suggestions=result.pop("specs", []),
                skipped=result.pop("skippedSpecs", 0))
    if not doc.get("tagReview"):
        doc["sourceTag"] = result["sourceTag"]
    for row in result["suggestions"]:
        target = s["items"].get(row["target"])
        row.update(id=uid("suggestion"), basis=fingerprint(target), status="pending")
    return doc, {**meta, **result, "state": "ready"}


def visual_evidence(store, s, key, location):
    """Only return the normalized pixels actually sent for this recorded citation."""
    from base64 import b64encode

    doc = _document(s, key)
    if doc["use"] == "knowledge":
        root = folder(store, s, doc)
        pin = s.get("supplements", {}).get(key, {}).get("vision", {}).get("digest")
        ref = "ref1@1"
    else:
        growth = s.get("growth", {})
        require(growth.get("source") == bridge.source_key(s), "学习材料已更换")
        root = bridge.folder_for(store, s)
        pin = growth.get("vision", {}).get("digest")
        ref = next((k for k, value in growth.get("references", {}).items() if value == key), None)
    require(ref and pin and isinstance(location,str), "该材料没有已授权的视觉证据")
    data = vision.restore(root, pin)
    row = next((r for r in data["rows"] if r["source"] == ref+"/"+location), None)
    require(row and row["file"] == doc["sha"] and row.get("image"), "无对应的图像观察")
    return {**{k:row[k] for k in ("label","kind","where","observation","uncertain","reason")},
            **{k: "data:image/png;base64," + b64encode(vision.image(root / "vision", row[k])).decode("ascii")
               for k in ("image","crop") if k in row}}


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
        detail = f" · {len(batch['evolution'])} 组本体提案" if batch.get("evolution") else ""
        note = f"已自动学习 · {len(batch['suggestions'])} 条建议"
        if doc.get("manual") and tag(doc) == "产品文档":
            note += f" · {doc['manual']['count']} 条共享规格候选待核"
        return note + detail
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
            **{k: v for k, v in batch.items() if k != "evolution"},
            "proposals": [p["id"] for p in batch.get("evolution", [])],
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
                             "location": v["where"], "quote": v["quote"], "kind": v.get("kind", "reference"),
                             **({"offset":v["offset"]} if v.get("offset") else {})}


def origins(s):
    """Annotate copies of the revision's evidence. Keep the signed source record unchanged."""
    result = deepcopy(s.get("growth", {}).get("decisionSources", {}))
    refs = materials.references(s)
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
