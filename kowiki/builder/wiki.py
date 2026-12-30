"""Explicit selection of study references and a distinct lookup boundary for a draft."""

from __future__ import annotations

from ..agent.separation import equivalent
from ..ontology import require
from ..workspace import knowledge
from ..workspace.store import now
from . import gates, materials


def can_bind(s):
    return bool(s.get("contract") and s.get("runtime") and s.get("mode") == "grow"
                and s["status"] == "draft" and not s.get("growth") and "learning" not in s
                and not s.get("outputPolicy", {}).get("binding"))


def needs(s):
    """Connect actual decision origins to selected documents. Never project historical examples."""
    growth = s.get("growth") or {}
    docs = {ref: s["docs"][key]["wikiSource"] for ref, key in growth.get("references", {}).items()
            if s["docs"].get(key, {}).get("wikiSource")}
    labels = {item["key"] + "." + p["key"]: item["title"] + "的" + p["label"]
              for item in s["items"].values() if item["kind"] == "object" for p in item["properties"]}
    rows = []
    for item in s["items"].values():
        if item["kind"] != "decision":
            continue
        origin = growth.get("decisionSources", {}).get(item["key"], {})
        locations = []
        for group in ("inputs", "logic"):
            for evidence in origin.get(group, {}).values():
                for point in evidence:
                    if page := docs.get(point.get("ref")):
                        pos = {"page": page, "location": point["location"]}
                        if pos not in locations:
                            locations.append(pos)
        row = {"id": item["key"], "title": item["title"], "goal": item.get("body", ""), "sources": locations}
        if checks := item.get("review", {}).get("wikiNeeds"):
            row["checks"] = {"terms": checks["terms"], "fields": [labels.get(k, k) for k in checks["fields"]]}
        rows.append(row)
    return rows


def references(db, s, actor):
    lock = s["wiki"]
    data, allowed = knowledge._version(db, actor, s["team"], s["lab"], lock)
    docs = [{key: doc[key] for key in ("id", "name", "edition", "scope", "passages")}
            for page, doc in allowed.items() if page in lock["sources"]]
    return {"name": data["name"], "version": data["version"], "sources": docs,
            "needs": s["wikiNeeds"] if "wikiNeeds" in s else needs(s),
            "restricted": len(docs) != len(lock["sources"]), **knowledge.changes(db, lock)}


def prepare(store, draft, body, actor):
    require(can_bind(draft), "请在保存目标后、开始学习前选择知识版本")
    gates.previous(draft, 1)
    require(body.get("authorized") is True, "请确认允许将选中原文用于团队学习及在运行时按权限查库")
    if body.get("clear") is True:
        require(draft.get("wiki"), "当前未绑定知识库")
        return None
    selected = body.get("sources")
    digest = body["digest"]
    with store.connection() as db:
        knowledge._access(actor, draft["team"])
        data = knowledge._load(db, draft["team"], draft["lab"], digest)
        grants = knowledge._rights(db, digest)
        knowledge.usable(db, data)
    require(type(selected) is list and selected and all(type(v) is str for v in selected),
            "请选择至少一份用于构建的规范")
    docs = [v for v in data["sources"] if v["id"] in selected and grants[v["id"]] == "team"]
    require(len(docs) == len(selected), "只有本团队可使用的规范能作为发布版的学习材料")
    guards = [{k: doc[k] for k in ("sha", "content", "equivalents")} for doc in data["sources"]]
    reserved = [d for d in [*draft["docs"].values(), *draft["retired"]]
                if d["use"] not in materials.GENERAL and d["use"] != "knowledge"]
    require(not any(equivalent(old, item) for old in reserved for item in guards),
            "知识范围不能含历史案例、试做、样式或验收材料")
    bound = {"book": data["book"], "version": data["version"], "digest": digest,
             "sources": [d["id"] for d in docs]}
    references = []
    for doc in docs:
        record = materials.prepare(store, draft, {**doc, "use": "standard", "shared": False}, actor,
                                   store.attachment(data["book"], doc))
        require(equivalent(record, doc), "所选原文与知识版本不一致")
        record["wikiSource"] = doc["id"]
        references.append(record)
    return bound, references, guards


def check(db, s, actor):
    if lock := s.get("wiki"):
        knowledge.usable(db, lock)
        _, allowed = knowledge._version(db, actor, s["team"], s["lab"], lock)
        rights = knowledge._rights(db, lock["digest"])
        require(all(k in allowed and rights[k] == "team" for k in lock["sources"]),
                "构建依据已撤销或不再向团队开放，请核对知识授权")


def apply(db, s, actor, prepared):
    require(can_bind(s), "当前草稿不允许更换知识库")
    for doc in list(s["docs"].values()):
        if "wikiSource" in doc:
            doc["withdrawn"] = {"actor": actor.name, "time": now(), "why": "变更构建引用"}
            s["retired"].append(s["docs"].pop(doc["id"]))
    if not prepared:
        s.pop("wiki")
        s.pop("wikiGuards")
        return "取消引用知识版本"
    s["wiki"], references, s["wikiGuards"] = prepared
    check(db, s, actor)
    for doc in references:
        materials.validate(s, doc)
        s["docs"][doc["id"]] = doc
    return f"引用 K{s['wiki']['version']} · 构建使用 {len(references)} 份规范"
