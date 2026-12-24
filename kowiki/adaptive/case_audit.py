"""Explain a frozen selection using *all* observed identifiers, including omissions.

The lookup index is a project-private, content-addressed artifact. No new model
request or edited model choice is involved. Displayed values are compact samples.
"""

from __future__ import annotations

import json
from collections import Counter

from ..ontology import require
from ..workspace.store import encode, short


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
    # Local integer keys preserve exact equality without storing every raw multiset twice.
    codes = [{} for d in dims] if lookup is not None else None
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
            # Keep discrete physical anchors with the frozen decision. Row numbers in
            # a logical grid can point to different slides for each column band.
            native = {
                str(i): [
                    source.origin(table, n, match[table] if col == "#" else col)["location"]
                    for n in row["locations"][i]
                ]
                for i, (table, col) in enumerate(columns)
                if source.profile[table].get("native")
            }
            rows[key] = {
                **({"native": native} if native else {}),
                "values": vals,
                "codes": [
                    codes[i].setdefault(v, len(codes[i])) if v is not None else None
                    for i, v in enumerate(full)
                ],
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
                "selection": {
                    "candidates": [str(v["entity"]) for v in pool["pool"]],
                    "representatives": {str(v["entity"]): v["count"] for v in pool.get("groups", [])},
                },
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


def selection(index, key):
    """Explain membership from the frozen shortlist, including unselected cases."""
    path = index["selection"]
    rows = index["rows"]
    focus = rows[key]
    candidates = path["candidates"]
    primary = [i for i, f in enumerate(index["fields"]) if f["primary"]]
    result = {
        "position": candidates.index(key) + 1 if key in candidates else None,
        "poolSize": len(candidates),
        "primary": len(primary),
    }
    if not primary or focus["absent"]:
        return result
    peers = {k: r for k, r in rows.items() if all(r["codes"][i] == focus["codes"][i] for i in primary)}
    recorded = path["representatives"]
    representatives = [k for k in recorded if k in peers and recorded[k] == len(peers)]
    rep = representatives[0] if len(representatives) == 1 else None
    alternate = peers.get(rep) if rep != key else None
    group = result["group"] = {
        "size": len(peers),
        "candidates": sum(r["candidate"] for r in peers.values()),
        "picked": sum(bool(r["topics"]) for r in peers.values()),
        "representative": rep,
        "inDraft": bool(rep and peers[rep]["topics"]),
        "splits": [],
    }
    if len(peers) == 1:
        return result
    for i, code in enumerate(focus["codes"]):
        if i in primary or code is None:
            continue
        counts = Counter(r["codes"][i] for r in peers.values())
        missing = counts.pop(None, 0)
        # A blank value alone cannot establish a different observed category.
        if len(counts) < 2:
            continue
        different = alternate and alternate["codes"][i] not in (None, code)
        column = index["fields"][i]
        group["splits"].append(
            {
                "field": i,
                "table": column["table"],
                "remain": counts[code],
                "missing": missing,
                "different": bool(different),
                "other": alternate["values"][i] if alternate else None,
                "locations": alternate["locations"][i] if alternate else [],
                **(
                    {"addresses": alternate["native"][str(i)]}
                    if alternate and str(i) in alternate.get("native", {})
                    else {}
                ),
            }
        )
    group["splits"].sort(key=lambda x: (not x["different"], x["missing"], x["remain"]))
    return result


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
                "addresses": row.get("native", {}).get(
                    str(i), [(c if c != "#" else source["key"]) + str(n) for n in values]
                ),
                "count": row["counts"].get(table, 0),
            }
        )
    result = {"entity": key, "candidate": row["candidate"], "topics": row["topics"], "observations": fields}
    if "selection" in index:
        result["selection"] = selection(index, key)
    return result
