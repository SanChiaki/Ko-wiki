"""Project-private materialization of an Agent's grouping plan, including old trials."""

from __future__ import annotations

import json
from functools import lru_cache

from ..agent import definition, instances
from ..agent.evidence import Inputs
from ..ontology import require
from ..registry import write_once
from ..sources import fingerprint


@lru_cache(maxsize=3)
def _load(path, sha):
    index = json.loads(path.read_bytes())
    require(fingerprint(index) == sha, "实例索引内容与记录不符")
    return index


def recover(store, pid, graph, materials, plan):
    if not plan:
        return None
    obj = plan["object"]
    require(obj in graph["objects"], "实例主对象不属于当前版本")
    files = [(doc["name"], doc["sha"]) for doc in materials]
    basis = fingerprint(["instances/1", plan, graph["objects"][obj]["label"], files])
    receipt = store.folder(pid) / "populations" / (basis + ".json")
    if not receipt.exists():
        attachments = [(name, store.blob(pid, sha)) for name, sha in files]
        documents = definition.Files(attachments, [])
        source = Inputs(documents)
        data = instances.build(source, graph, plan)
        for info in data["tables"].values():
            info["name"] = documents.docs[info["ref"]]["name"]
        raw = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
        ref = {"basis": basis, "blob": store.put(pid, raw), "digest": fingerprint(data)}
        try:
            write_once(receipt, json.dumps(ref))
        except ValueError:
            if not receipt.exists():
                raise
    ref = json.loads(receipt.read_bytes())
    require(ref["basis"] == basis and len(ref["blob"]) == 64 and ref["blob"].isalnum(), "实例索引版本不符")
    return _load(store.folder(pid) / "assets" / ref["blob"], ref["digest"])


def selection(index, params, facts=None):
    """Never send a complete project to the renderer or infer a per-instance decision from its title."""
    require(index, "本次交付没有可查阅的实例分组")
    result = instances.page(index, group=params.get("group", ""), query=params.get("query", ""),
                            offset=int(params.get("offset", 0)), limit=int(params.get("limit", 25)))
    by_target = {}
    for k, fact in (facts or {}).items():
        judgment = fact.get("judgment", {})
        for target in judgment.get("targets", []):
            by_target.setdefault(target, []).append({
                "key": k, "decision": judgment["decision"], "title": judgment.get("title", fact["label"]),
                "outcome": judgment.get("outcome", fact.get("value")), "pending": fact.get("pending", False),
                "outside": judgment.get("applicability") == "outside", "target": target,
            })
    result["rows"] = [dict(row, decisions=[item for ref in [row["id"], *row["groups"]]
                                          for item in by_target.get(ref, [])]) for row in result["rows"]]
    return {**result, "population": instances.summary(index, limit=100)}


def project(store, s, params):
    from . import model

    graph, _ = model.definition_views(s)
    docs = [s["docs"][ref] for ref in s["bindingProfile"]["inputs"].values()]
    require(all(d["role"] == "input" for d in docs), "只能查阅当前项目的输入")
    index = recover(store, s["id"], graph, docs, s.get("deliveryPlan", {}).get("instancePlan"))
    return selection(index, params, s.get("records"))
