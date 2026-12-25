"""Project-private materialization of an Agent's grouping plan, including old trials."""

from __future__ import annotations

import json
from functools import lru_cache

from ..agent import attributes, definition, instances
from ..agent.evidence import Inputs
from ..agent.provenance import tag
from ..ontology import require
from ..registry import write_once
from ..sources import fingerprint


@lru_cache(maxsize=3)
def _load(path, sha):
    index = json.loads(path.read_bytes())
    require(fingerprint(index) == sha, "实例索引内容与记录不符")
    return index


@lru_cache(maxsize=2)
def _snapshot(raw):
    # Use the exact bytes after the host has checked the project's digest.
    return json.loads(raw)


def recover(store, pid, graph, materials, plan, snapshot=None):
    if not plan:
        return None
    obj = plan["object"]
    require(obj in graph["objects"], "实例主对象不属于当前版本")
    if snapshot:
        index = _snapshot(store.blob(pid, snapshot["sha"]))
        attributes.check(index, plan, materials)
        return named(index, materials)
    files = [(doc["name"], doc["sha"]) for doc in materials]
    basis = fingerprint(["instances/2", plan, graph["objects"][obj]["label"], attributes.catalog(graph), files])
    receipt = store.folder(pid) / "populations" / (basis + ".json")
    if not receipt.exists():
        attachments = [(name, store.blob(pid, sha)) for name, sha in files]
        documents = definition.Files(attachments, [])
        source = Inputs(documents)
        index = instances.build(source, graph, plan)
        data = attributes.capture(source, graph, index, documents.docs.values(), historical=True)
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
    index = _load(store.folder(pid) / "assets" / ref["blob"], ref["digest"])
    return named(index, materials)


def named(index, materials):
    # Keep the shared index immutable. File handles are allocated in attachment order.
    docs = {f"in{i}@1": d for i, d in enumerate(materials, 1)}
    return {**index, "tables": {k: {**v, "sourceTag": tag(docs[v["ref"]]), "name": docs[v["ref"]]["name"]}
                                for k, v in index["tables"].items()}}


def selection(index, params, facts=None):
    """Never send a complete project to the renderer or infer a per-instance decision from its title."""
    require(index, "本次交付没有可查阅的实例分组")
    if params.get("entity"):
        require("catalog" in index, "该次试做没有可核对的逐项取值")
        return {"detail": attributes.detail(index, params["entity"], facts, owner=params.get("owner", ""),
                                            raw=params.get("raw") in (True, "1"))}
    if params.get("picker") == "1":
        page = instances.page(index, query=params.get("query", ""), limit=int(params.get("limit", 40)))
        return {"total": page["total"], "rows": [{"id": r["id"], "key": r["key"]} for r in page["rows"]]}
    group = params.get("group", "")
    by_target = {}
    unassigned = []
    for k, fact in (facts or {}).items():
        judgment = fact.get("judgment", {})
        if not judgment:
            continue
        item = {
            "key": k, "decision": judgment["decision"], "title": judgment.get("title", fact["label"]),
            "scope": fact.get("scope", judgment.get("entity", "")),
            "outcome": judgment.get("outcome", fact.get("value")),
            "pending": fact.get("pending", False) or judgment.get("status") == "unknown",
            "outside": judgment.get("applicability") == "outside",
            "results": judgment.get("results", {}),
        }
        targets = judgment.get("targets", [])
        if not targets:
            unassigned.append(item)
        for target in targets:
            by_target.setdefault(target, []).append({**item, "target": target})
    mode = params.get("association", "")
    require(mode in ("", "linked", "unlinked"), "请选择有效的判断关联范围")
    single = index["entities"].keys() & by_target.keys()
    linked = single.copy()
    for k in index["groups"].keys() & by_target.keys():
        linked.update(index["groups"][k]["members"])
    allowed = linked if mode == "linked" else index["entities"].keys() - linked if mode else None
    result = instances.page(index, group=group, query=params.get("query", ""), allowed=allowed,
                            offset=int(params.get("offset", 0)), limit=int(params.get("limit", 25)))
    result["association"] = {"individual": len(single), "groupOnly": len(linked) - len(single),
                             "unlinked": len(index["entities"]) - len(linked), "linked": len(linked)}
    # These belong to the run. Never assign them to a matching name, scope or selected group.
    result["unassigned"] = {"total": len(unassigned), "records": unassigned[:50]}

    def relevant(row):
        # A judgment can reference both this entity and several overlapping groups.
        # Preserve every route to it, yet show the same judgment only once.
        seen = {}
        for ref in [row["id"], *row["groups"]]:
            for item in by_target.get(ref, []):
                seen.setdefault(item["key"], dict(item, via=[]))["via"].append(ref)
        return dict(row, decisions=list(seen.values()))

    result["rows"] = [relevant(row) for row in result["rows"]]
    default_view = index["groups"][group]["view"] if group else 0
    view = int(params.get("view", default_view)) if index["views"] else None
    summary = instances.summary(index, limit=100, view_number=view,
                                group_start=int(params.get("groupStart", 0)), selected=group)
    if "catalog" in index:
        grid = index["grids"][index["table"]]
        summary.update(historical=index["historical"], columns=grid["headers"],
                       properties=list(index["catalog"].values()))
        compare = params.get("compare", "")
        if compare:
            require(compare in index["catalog"] or (compare.startswith("col:") and compare[4:] in grid["headers"]),
                    "请选择该版本已定义的属性或输入列")
            for row in result["rows"]:
                if compare in index["catalog"]:
                    prop, = attributes.detail(index, row["id"], facts, path_filter=compare)["fields"]
                    row["comparison"] = prop
                else:
                    col = compare[4:]
                    pos = list(grid["headers"]).index(col)
                    values = [grid["rows"][str(n)][pos] for n in row["rows"]]
                    row["comparison"] = {"status": "raw", "cells": [{"value": v} for v in values]}
        elif not index["fields"]:
            # Unmodified input values for each displayed row, including blank and duplicate keys.
            preview = [c for c in grid["headers"] if c != index["column"]][:2]
            summary["preview"] = [grid["headers"][c] or c for c in preview]
            positions = [list(grid["headers"]).index(col) for col in preview]
            for row in result["rows"]:
                row["preview"] = [[grid["rows"][str(n)][pos] for n in row["rows"]] for pos in positions]
    return {**result, "population": summary}


def project(store, s, params):
    from . import model

    graph, _ = model.definition_views(s)
    docs = [s["docs"][ref] for ref in s["bindingProfile"]["inputs"].values()]
    require(all(d["role"] == "input" for d in docs), "只能查阅当前项目的输入")
    plan = s.get("deliveryPlan", {})
    index = recover(store, s["id"], graph, docs, plan.get("instancePlan"), plan.get("instanceData"))
    return selection(index, params, s.get("records"))
