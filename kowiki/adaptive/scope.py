"""Compare possible identities and account for the business population before page layout."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import combinations

from ..agent.authoring.session import check_queries
from ..ontology import require, text
from ..sources import column, fingerprint


def identities(inputs, *, limit=60):
    """A bounded overlap report, not an assertion that two identifiers are equivalent."""
    domains = []
    for tab, rows in inputs.tables.items():
        meta = inputs.profile[tab]
        if not rows or len(rows) < 3:
            continue
        candidates = []
        for j, header in enumerate(rows[0]):
            key = column(j + 1)
            stats = meta["columns"].get(key)
            if not stats or not header or stats[2] < 2 or stats[2] * 100 < stats[1]:
                continue
            # A numeric column can identify entities too. Suppress low-cardinality totals.
            candidates.append((stats[2], key, j))
        for _, key, j in sorted(candidates, reverse=True)[:12]:
            values = Counter(
                str(r[j]).strip() for r in rows[1:] if len(r) > j and r[j] is not None and str(r[j]).strip()
            )
            if len(values) > 1:
                domains.append((tab, key, values))
    hits = []
    for (t, a, x), (u, b, y) in combinations(domains, 2):
        if t == u or min(len(x), len(y)) < 2:
            continue
        shared = len(x.keys() & y.keys())
        if shared * 3 < min(len(x), len(y)) or shared < 2:
            continue
        hits.append(
            [
                t + "." + a,
                u + "." + b,
                shared,
                len(x) - shared,
                len(y) - shared,
                max(x.values()),
                max(y.values()),
            ]
        )
    hits.sort(key=lambda row: (-row[2], row[3] + row[4], row[0], row[1]))
    return {
        "columns": ["left", "right", "sharedKeys", "onlyLeft", "onlyRight", "maxLeftRows", "maxRightRows"],
        "matches": hits[:limit],
        "omitted": max(0, len(hits) - limit),
    }


def _population(session, job, ids):
    if not job.get("population"):
        return {"checked": False, "reason": "尚未单独对照业务范围"}, None
    q = {"id": job["id"], "sql": job["population"], "purpose": "核对清单范围"}
    domain = session.inputs.run([q], limit=20000, full=True)[job["id"]]
    if domain.get("error") or not domain.get("complete") or len(domain.get("columns", [])) != 1:
        return None, "清单对照查询须给出完整的单列标识"
    keys = [v[0] for v in domain["rows"]]
    if len(set(keys)) != len(keys) or any(v is None or not str(v).strip() for v in keys):
        return None, "清单对照标识缺失或重复"
    missing, extra = set(keys) - set(ids), set(ids) - set(keys)
    if missing or extra:
        return None, f"清单与本次对照范围不符，漏了 {len(missing)} 项，多出 {len(extra)} 项"
    return {
        "checked": True,
        "keys": len(keys),
        "query": q["sql"],
        "digest": domain["digest"],
        "reads": domain["reads"],
    }, None


def registers(session, plan, facts, *, needs=None):
    """Calculate whole-population outputs independently of the model's selection of examples.

    A partial or ambiguous register is recorded as a gap. It never becomes a
    successful spreadsheet solely because a few examples are available.
    """
    orders = plan.get("registers", [])
    audit_registers(orders)
    required = {key: n for key, n in (needs or {}).items() if n.get("level") == "register"}
    assigned = set()
    require(not {j["id"] for j in orders}.intersection(facts), "清单与其他查询的标识不得重复")
    registers, gaps = [], []
    for job in orders:
        result = session.inputs.run([job], limit=20000, full=True)[job["id"]]
        supplied = result.get("rows", [])
        reason = result.get("error")
        columns = result.get("columns", [])
        key = job.get("key")
        if not reason and (not result.get("complete") or not supplied):
            reason = "没有匹配记录或结果被截断，不能当作全量清单"
        if not reason and (not key or columns.count(key) != 1 or len(columns) != len(set(columns))):
            reason = "清单必须有唯一的标识列，列名不能重复"
        if not reason:
            ids = [row[columns.index(key)] for row in supplied]
            if len(set(ids)) != len(ids) or any(v is None or not str(v).strip() for v in ids):
                reason = "清单标识重复或缺失，需核对粒度"
        if not reason:
            population, reason = _population(session, job, ids)
        if reason:
            gaps.append({"id": job["id"], "title": job["title"], "reason": reason})
            continue
        linked = job.get("needs") or (list(required) if len(required) == 1 else [])
        assigned.update(linked)
        record = {
            "needs": list(linked),
            "population": population,
            **{k: job[k] for k in ("id", "title", "scope", "condition", "key")},
            "columns": columns,
            "rows": supplied,
            "digest": fingerprint([columns, supplied]),
            "query": result["sql"],
            "resultSha": result["digest"],
            "sourceDigest": {
                session.inputs.profile[tab]["ref"]: session.source.metadata(
                    session.inputs.profile[tab]["ref"]
                )["sha256"]
                for tab in sorted({t for t, c in result["reads"] + population.get("reads", [])})
            },
        }
        registers.append(record)
        facts[job["id"]] = result
    for key, n in required.items():
        if key not in assigned:
            gaps.append(
                {
                    "id": key,
                    "title": n["result"],
                    "reason": "逐项要求尚未对应可核对的清单，代表案例不能证明整体覆盖",
                }
            )
    return session.put("registers", {"items": registers, "gaps": gaps})


def audit_registers(orders):
    check_queries(orders, 12, required=False)
    for job in orders:
        require(
            isinstance(job.get("population", ""), str)
            and isinstance(job.get("needs", []), list)
            and all(text(x) for x in job.get("needs", [])),
            "清单的对照查询须为文字，要求 id 请使用列表",
        )
        require(
            "sql" in job and all(text(job[k]) for k in ("title", "condition", "scope", "key")),
            "逐项清单应说明标题、适用条件、业务范围和唯一标识列名，并给出完整只读查询",
        )


def snapshot(s, plan, needs):
    """Keep explicit work scopes independent of whether they appear on slides."""
    from .author import keyed

    match = s.get("turns/survey")["match"]
    available = keyed(s.inputs, match)
    proposed = plan.get("work", [])
    requests = defaultdict(dict)
    sources = defaultdict(list)
    for item in proposed:
        key = str(item.get("entity") or "")
        require(not key or key in available, "计算对象不在当前输入中")
        requests[key].update(dict.fromkeys(item["decisions"]))
        sources[key].append("work")
    for key, row in needs.items():
        if row.get("level") == "project":
            requests[""].update(dict.fromkeys(row["decisions"]))
            sources[""].append(key)
    # A section can ask for an additional decision. It cannot narrow a project-level
    # obligation or alter a separately requested population register.
    for i, page in enumerate(plan["pages"], 1):
        key = str(page.get("entity") or "")
        require(not key or key in available, "取证范围不在当前输入中")
        requests[key].update(dict.fromkeys(page["decisions"]))
        sources[key].append(i)
        # A case can require decisions the outline did not repeat. Inherit only
        # explicitly linked example needs, never a project total or an entire register.
        if key:
            for need in page.get("needs", []):
                if needs[need].get("level") == "example":
                    requests[key].update(dict.fromkeys(needs[need]["decisions"]))
                    if need not in sources[key]:
                        sources[key].append(need)
    records = s.get("registers") if (s.path / "registers.json").exists() else {"items": [], "gaps": []}
    return s.put(
        "workScopes",
        {
            "scopes": [
                {"entity": k, "decisions": list(v), "requiredBy": sources[k]} for k, v in requests.items()
            ],
            "coverage": [
                {
                    "title": r["title"],
                    "id": r["id"],
                    "rows": len(r["rows"]),
                    "scope": r["scope"],
                    "key": r["key"],
                    "digest": r["digest"],
                    "needs": r.get("needs", []),
                    "checked": r.get("population", {}).get("checked", False),
                }
                for r in records["items"]
            ],
            "gaps": records["gaps"],
        },
    )


def attach(p, s):
    if not (s.path / "registers.json").is_file():
        return
    ids = {r["queryId"]: key for key, r in p["records"].items() if r.get("queryId")}
    items = s.get("registers")["items"]
    if not items:
        return
    facts = s.get("facts")
    for row in items:
        row["record"] = ids[row["id"]]
        record = p["records"][row["record"]]
        result = facts[row["id"]]
        require(
            row["digest"] == fingerprint([row["columns"], row["rows"]])
            and row["resultSha"]
            == fingerprint({k: v for k, v in result.items() if k != "digest"})
            == result["digest"]
            and row["rows"] == result["rows"]
            and row["columns"] == result["columns"]
            and all(p["docs"][k]["sha"] == v for k, v in row["sourceDigest"].items())
            and row["query"] == record["logic"] == result["sql"],
            "清单数据与本次读数不一致",
        )
    if items:
        p["registers"] = items
