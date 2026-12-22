"""Explain a frozen selection using *all* observed identifiers, including omissions.

The lookup index is a project-private, content-addressed artifact. No new model
request or edited model choice is involved. Displayed values are compact samples.
"""

from __future__ import annotations

import json
from collections import Counter

from ...ontology import require
from ..store import encode, short


def measure(s, pool, chosen, lookup):
    from . import criteria
    from .author import keyed
    from .cases import project_rows

    match = s.get("turns/survey")["match"]
    source = s.inputs
    index = keyed(source, match)
    dims = pool["dimensions"]
    plan = {"dimensions": dims, "core": s.get("turns/dimensions")["core"]}
    columns = [(d["table"], d["column"]) for d in dims]
    primary = [i for i, d in enumerate(dims) if d.get("criterion") == "primary"]
    compared = {}
    for n, d in enumerate(dims):
        if d.get("comparison") and tuple(d["comparison"]) in columns:
            j = columns.index(tuple(d["comparison"]))
            if j not in compared:
                compared[n] = j
    shortlist = {str(v["entity"]) for v in pool["pool"]}
    by_field = [Counter() for d in dims]
    domains = [{} for d in dims]
    selected_values = [set() for d in dims]
    failures = Counter()
    rows = {}
    ambiguous = 0
    summaries = []
    # Never let an auxiliary value fill an absent primary observation in this audit.
    observed = [{k: v for k, v in d.items() if k != "also"} for d in dims]
    plan["dimensions"] = observed
    samples = list(project_rows(source, index, plan, audit=True))
    audit = criteria.report(pool, chosen, samples)
    for row in samples:
        key = str(row["entity"])
        picked = key in chosen
        vals = row["features"]
        full = row["verified"]
        absent = [i for i in primary if vals[i] is None]
        disagree = [
            i
            for i, j in compared.items()
            if vals[i] is not None and vals[j] is not None and full[i] != full[j]
        ]
        conflict = set(primary).intersection(disagree)
        ambiguous += bool(conflict)
        if absent:
            failures[tuple(absent)] += 1
        for i, v in enumerate(vals):
            if v is None:
                by_field[i]["missing"] += 1
                if absent == [i]:
                    by_field[i]["onlyMissing"] += 1
                if i in compared and vals[compared[i]] is not None:
                    by_field[i]["otherOnly"] += 1
            else:
                domains[i][full[i]] = v
                if picked:
                    selected_values[i].add(full[i])
            if i in disagree:
                by_field[i]["disputed"] += 1
        if lookup is not None:
            rows[key] = {
                "values": vals,
                "locations": row["locations"],
                "absent": absent,
                "disagree": disagree,
                "candidate": key in shortlist,
                "topics": chosen.get(key, []),
                "rows": {t: [*ns[:3]] for t, ns in index[key].items() if t in match},
                "counts": {t: len(ns) for t, ns in index[key].items() if t in match},
            }
    for i, d in enumerate(dims):
        counts = by_field[i]
        summaries.append(
            {
                "label": d["label"],
                "table": d["table"],
                "column": d["column"],
                "primary": i in primary,
                "present": len(index) - counts["missing"],
                "onlyMissing": counts["onlyMissing"],
                "otherOnly": counts["otherOnly"],
                "disputed": counts["disputed"],
                "distinct": len(domains[i]),
                "picked": len(selected_values[i]),
                "unseen": sorted(domains[i][k] for k in domains[i].keys() - selected_values[i])[:5],
            }
        )
    if lookup is not None:
        lookup.update(
            {
                "rows": rows,
                "fields": summaries,
                "pairs": {str(i): j for i, j in compared.items()},
                "sheets": {
                    t: {"name": source.profile[t]["sheet"], "key": k, "ref": source.profile[t]["ref"]}
                    for t, k in match.items()
                },
            }
        )
    return audit, {
        "total": len(index),
        "primary": len(primary),
        "columns": summaries,
        "ready": len(index) - audit["unclassified"] if primary else 0,
        "missing": audit["unclassified"],
        "conflicting": ambiguous,
        "groups": audit["groupTotal"],
        "pickedGroups": audit["groupHits"],
        "gaps": [
            {"fields": [dims[i]["label"] for i in cols], "count": ct} for cols, ct in failures.most_common(6)
        ],
    }


def register(store, project, session):
    from .cases import coverage

    lookup = {}
    project["caseReview"] = coverage(session, lookup=lookup)
    if lookup:
        project["caseIndex"] = store.put(project["id"], encode(lookup).encode())


def find(store, owner, ref, entity):
    require(ref, "历史试做未保存全部标识，请用新版重做")
    index = json.loads(store.blob(owner, ref))
    key = short(entity, 220)
    rows = index["rows"]
    if key not in rows:
        hits = [k for k in rows if key.casefold() in k.casefold()]
        return {"matches": hits[:12], "count": len(hits)}
    row = rows[key]
    fields = []
    for i, column in enumerate(index["fields"]):
        table, c = column["table"], column["column"]
        source = index["sheets"][table]
        values = row["locations"][i] if row.get("locations") else row["rows"].get(table, [])
        other = index["pairs"].get(str(i))
        fields.append(
            {
                "label": column["label"],
                "primary": column["primary"],
                "value": row["values"][i],
                "other": row["values"][other] if other is not None else None,
                "otherIndex": other,
                "conflict": i in row["disagree"],
                "missing": i in row["absent"],
                "sheet": source["name"],
                "ref": source["ref"],
                "idColumn": source["key"],
                "column": c,
                "addresses": [(c if c != "#" else source["key"]) + str(n) for n in values],
                "count": row["counts"].get(table, 0),
            }
        )
    return {"entity": key, "candidate": row["candidate"], "topics": row["topics"], "observations": fields}
