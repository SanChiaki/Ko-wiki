"""Projection boundary. Facts have parents and evidence, never executable model text."""

from __future__ import annotations

import math
import re
from copy import deepcopy

from ..agent.artifacts import scene
from ..agent.artifacts.scene import (
    COLOR,
    TOKEN,
    ancestors,
    display,
    evaluate_template,
    get_page,
    get_shape,
    shape_keys,
)
from ..agent.projection import (
    FUNCTION_NAMES,
    catalog,
    definition_views,
    editable_template,
    function_citations,
    ontology,
    question_object,
    reference_modules,
    reference_questions,
    reference_views,
    scoped_functions,
    separate_decisions,
    versioned_views,
)
from ..ontology import require
from ..sources import fingerprint
from . import applications, files
from .store import short

__all__ = [
    "COLOR",
    "FUNCTION_NAMES",
    "TOKEN",
    "ancestors",
    "bind",
    "catalog",
    "definition_views",
    "display",
    "editable_template",
    "empty",
    "evaluate_template",
    "facts",
    "function_citations",
    "get_page",
    "get_shape",
    "lineage",
    "ontology",
    "question_object",
    "reference_modules",
    "reference_questions",
    "reference_views",
    "resolve",
    "scoped_functions",
    "separate_decisions",
    "set_fields",
    "shape_keys",
    "validate_value",
    "versioned_views",
]


def empty(pid, name, kind="generic", demo=False):
    return {
        "id": pid,
        "name": short(name, 96),
        "kind": kind,
        **(
            {"application": applications.select(kind).pin()}
            if kind != "generic"
            else {}
        ),
        # Persisted simulation marker shared by builder-lab and legacy project revisions.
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


def validate_value(f, value):
    if value is None or value == "":
        return None
    kind = f.get("type", "string")
    if kind in ("number", "integer"):
        if isinstance(value, str) and re.fullmatch(r"-?\d+(\.\d+)?", value.strip()):
            value = float(value) if "." in value else int(value)
        require(
            type(value) in (float, int)
            and math.isfinite(value)
            and abs(value) <= 10**12,
            f"{f['label']} 需要有效数值",
        )
        if kind == "integer":
            require(value == int(value), f"{f['label']} 需要整数")
            value = int(value)
        require(
            f.get("min", -(10**12)) <= value <= f.get("max", 10**12),
            f"{f['label']} 超出范围",
        )
    elif kind == "choice":
        require(value in f["choices"], f"{f['label']} 选项无效")
    else:
        value = short(str(value), 2000)
    return value


def set_fields(s, updates, actor, reason, *, evidence=None):
    require(
        isinstance(updates, dict) and 0 < len(updates) <= 120, "请提供需要修改的字段"
    )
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
                source["replaced"] = {
                    i: previous[i] for i in ("ref", "location", "name", "value")
                }
            elif previous.get("replaced"):
                source["replaced"] = previous["replaced"]
        f.update(value=value, source=source)


def bind(store, s, key, ref, location, actor, *, label=None, unit="", object_id=None):
    ev = files.evidence(store, s, ref, location)
    if not key:
        key = "field" + str(len(s["fields"]) + 1)
        while key in s["fields"]:
            key += "x"
    require(
        re.fullmatch(r"[a-z][a-zA-Z0-9_-]{0,80}", key), "请用小写字母开头的字段代号"
    )
    if key not in s["fields"]:
        require(key not in facts(s), "不能覆盖计算结果")
        require(not object_id or object_id in catalog(s).objects, "未知对象")
        s["fields"][key] = {
            "label": short(str(label or ev["header"] or location), 120),
            "unit": short(unit, 16, empty=True),
            "object": object_id,
            "type": "number" if type(ev["value"]) in (float, int) else "string",
        }
    set_fields(
        s,
        {key: ev["value"]},
        actor,
        "绑定原文",
        evidence={key: {**ev, "type": "source"}},
    )
    return key


def facts(s):
    result = {}
    # The portable run already owns its computations and exact function citations.
    # Applicable definitions belong to the graph, never to the evidence ledger.
    portable = bool(s.get("agentRun"))
    app = None if portable else applications.for_state(s)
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
    if portable:
        return result
    if app:
        app.derive(result)
    # Imported records can explicitly declare a null unit. Keep original project snapshots intact.
    for row in result.values():
        row["unit"] = row.get("unit") or ""
    for method in s["methods"].values():
        for obj in method["applies_to"]:
            for row in result.values():
                if row.get("object") == obj and row.get("kind") in (
                    "decision",
                    "record",
                ):
                    row.setdefault("methods", []).append(
                        {
                            "id": method["module"] + "." + method["id"],
                            "version": method["version"],
                            "title": method["title"],
                            "body": method["body"],
                        }
                    )
    return result


def fact_states(facts):
    """One record status per key, shared by builder projects and working copies."""
    def state(row):
        if row.get("conflict"):
            return "conflict"
        if row.get("pending") or row.get("value") is None or row.get("value") == "待核":
            return "missing"
        if row.get("kind") == "proposal":
            return "proposed"
        if (row.get("source") or {}).get("type") == "manual" or any(
            e.get("type") == "manual" for e in row.get("evidence") or []
        ):
            return "manual"
        return "result"

    order = ("conflict", "missing", "proposed", "manual", "result")
    return {"priority": order, "values": {k: state(row) for k, row in facts.items()}}


def resolve(s):
    return scene.resolve(s, facts(s))


def lineage(s, rendered):
    from .publication import receipt

    return {
        **(
            {"presentation": receipt(s, rendered["facts"])}
            if s.get("presentation")
            else {}
        ),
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
                        for field in (
                            "card",
                            "receipt",
                            "scope",
                            "review",
                            "snapshot",
                            "digest",
                        )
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
        **(
            {
                "deliveryPlan": s["deliveryPlan"],
                "deliveryCoverage": s.get("deliveryCoverage", {}),
                "registers": [
                    {k: v for k, v in item.items() if k != "rows"}
                    for item in s.get("registers", [])
                ],
            }
            if s.get("deliveryPlan")
            else {}
        ),
        "sources": {
            k: d for k, d in s["docs"].items() if d["role"] in ("input", "reference")
        },
    }
