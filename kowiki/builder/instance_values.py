"""Read trial values under the original project's input and ontology locks."""

from __future__ import annotations

import json
from collections import defaultdict
from functools import lru_cache

from openpyxl.utils import column_index_from_string

from ..agent import attributes, definition, instances
from ..agent.evidence import Inputs
from ..ontology import require
from ..workspace import population


def available(s, trial):
    return {
        f"in{i}@1": d
        for i, d in enumerate(trial["inputs"], 1)
        if d.get("use") in ("trial", "pastIn") and s["docs"].get(d["id"], {}).get("sha") == d["sha"]
    }


def identity(field):
    """An identifier of this object, not a deduplication rule or a foreign reference."""
    return (
        bool(field["type"])
        and attributes.identifier(field)
        and (
            field["label"].startswith(field["object"])
            or "唯一标识" in field["label"]
            or field["path"].rpartition(".")[2].lower() == "id"
        )
    )


def _legacy_plan(inputs, fields, columns):
    # Never join on a guessed first column, a matching value or a free-text conclusion.
    anchors = defaultdict(list)
    for path, table, col in columns:
        if path not in fields or not identity(fields[path]):
            continue
        meta = inputs.profile[table]
        count, distinct = meta["columns"][col][1:3]
        if distinct > 1 and count == distinct:
            anchors[path].append((distinct, table, col))
    if len(anchors) != 1:
        return None
    path, choices = next(iter(anchors.items()))
    # Multiple documents can declare the same identifier. Only choose an unambiguous
    # largest inventory. Other files remain scoped inputs, not new members.
    choices.sort(reverse=True)
    if len(choices) > 1 and choices[0][0] == choices[1][0]:
        return None
    _, table, col = choices[0]
    return {"object": fields[path]["owner"], "table": table, "key": col}


@lru_cache(maxsize=2)
def _legacy(attachments, raw_graph, raw_plan, citations):
    """Only cache a derived view. No new trial, model call, working copy or database write."""
    graph, plan = json.loads(raw_graph), json.loads(raw_plan)
    files = definition.Files(attachments, [])
    inputs = Inputs(files)
    fields = attributes.catalog(graph)
    aliases = {(v["ref"], v["sheet"]): k for k, v in inputs.profile.items()}
    columns = [
        (path, aliases[ref, sheet], col) for path, ref, sheet, col in citations if (ref, sheet) in aliases
    ]
    if not plan:
        plan = _legacy_plan(inputs, fields, columns)
    if not plan:
        return None
    master, key = plan["table"], plan["key"]
    # Require a documented identity path on the master. A source column with an
    # identical heading in the same workbook can show linked input rows only.
    identities = {
        p
        for p, t, c in columns
        if t == master
        and c == key
        and p in fields
        and fields[p]["owner"] == plan["object"]
        and identity(fields[p])
    }
    # Older plans recorded groups without bindings. Require exactly the same
    # proof as for an inferred inventory before displaying a typed identifier.
    documented = set()
    if len(identities) == 1:
        path = next(iter(identities))
        plan = {**plan, "bindings": {path: key, **plan.get("bindings", {})}}
        documented = {
            (inputs.profile[t]["ref"], inputs.tables[t][0][column_index_from_string(c) - 1])
            for p, t, c in columns
            if p == path
        }
    links = {master: key}
    extra = {
        t: [cols] if isinstance(cols, str) else list(cols) for t, cols in plan.get("sources", {}).items()
    }
    for t, meta in inputs.profile.items():
        if t == master:
            continue
        options = [
            c
            for c in meta["columns"]
            if (meta["ref"], inputs.tables[t][0][column_index_from_string(c) - 1]) in documented
        ]
        if len(options) == 1 and (t not in extra or options[0] in extra[t]):
            links[t] = options[0]
            extra.setdefault(t, options)
    references = defaultdict(list)
    for path, table, col in columns:
        if table in links:
            references[path].append({"table": table, "column": col, "key": links[table]})
    index = instances.build(inputs, graph, {**plan, "sources": extra})
    return attributes.capture(
        inputs, graph, index, files.docs.values(), references=references, historical=True
    )


def read(store, s, trial, graph, citations):
    plan = trial.get("deliveryPlan", {})
    grouping = plan.get("instancePlan")
    docs = trial["inputs"]
    if len(available(s, trial)) != len(docs):
        return None
    if plan.get("instanceData"):
        require(grouping, "该次取值缺少实例定义")
        return population.recover(store, s["id"], graph, docs, grouping, plan["instanceData"])
    fields = attributes.catalog(graph)
    if not grouping and not any(p in fields and identity(fields[p]) for p, *_ in citations):
        return None
    try:
        files = tuple((d["name"], store.blob(s["id"], d["sha"])) for d in docs)
    except (OSError, ValueError):
        # Never let an unavailable historical input hide the stored judgment trail.
        return None
    index = _legacy(
        files,
        definition.encode({"objects": graph["objects"]}),
        definition.encode(grouping),
        tuple(sorted(citations)),
    )
    return population.named(index, docs) if index else None
