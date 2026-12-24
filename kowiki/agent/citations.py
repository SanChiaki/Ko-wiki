"""Derive physical addresses from the read trail; never invent a cell for an aggregate."""

from ..ontology import require


def _source(project, ref):
    doc = project["docs"][ref]
    require(doc["role"] == "input", "出稿只能引用本次输入")
    return {"ref": ref, "sha": doc["sha"], "name": doc["name"]}


def row_evidence(project, inputs, table, nums, column, entity):
    """Cite the physical row key. An entity match is not a claim about every column."""
    info = inputs.profile[table]
    coords = [inputs.origin(table, n, column)["location"] for n in nums[:30]]
    return {
        **_source(project, info["ref"]),
        "location": coords[0],
        "locations": coords,
        "sheet": info["sheet"],
        "rows": nums[:30],
        "key": entity,
        "column": column,
        "rowCount": len(nums),
    }


def query_evidence(project, inputs, result):
    for item in result.get("evidence", []):
        yield {
            **_source(project, item["ref"]),
            "location": item["location"],
            **(
                {"quote": item["quote"], "value": item["quote"]}
                if "quote" in item
                else {"value": item["value"]}
            ),
            "request": result["request"],
            "resultSha": result["digest"],
        }
    for table in sorted({a for a, b in result["reads"]}):
        meta = inputs.profile[table]
        cols = [b for a, b in result["reads"] if a == table]
        ev = {
            **_source(project, meta["ref"]),
            "location": meta["sheet"],
            "columns": cols,
            "query": result["sql"],
            "resultSha": result["digest"],
        }
        if native := meta.get("native"):
            # SQLite reports tables and columns read, not which rows survived an aggregate.
            # Record the physical table span and label sample coordinates separately.
            ev.update(sheet=meta["sheet"], nativeSpan=native)
            ev["location"] = " 至 ".join(
                dict.fromkeys([native["first"], native["last"]])
            )
            selected = inputs.read_columns(table, cols)
            if meta["rows"] and selected:
                ev["sampleLocations"] = [
                    inputs.origin(table, row, col)["location"]
                    for row in dict.fromkeys([2, meta["rows"] + 1])
                    for col in selected[:3]
                ]
        yield ev
