"""Select real, contrastive examples by model-chosen dimensions. No labels or answers are injected."""

import re
from collections import Counter
from itertools import combinations

from ..agent.evidence import shorten
from ..ontology import require, text
from ..sources import column, fingerprint


def dimensions(s, brief, index, match):
    stats = {}
    for table, key in match.items():
        values = [len(rec[table]) for rec in index.values() if table in rec]
        stats[table] = {"key": key, "covered": len(values), "multiplicity": Counter(values).most_common(10)}
    counts = Counter(map(len, index.values()))
    # Bound the candidate matrix, not the number of business fields by a small
    # fixed taxonomy. A sparse project can afford a broader set of observations.
    dimension_budget = max(12, min(64, 300_000 // max(1, len(index))))

    def validate(answer):
        if not answer.get("needed"):
            require(answer["needed"] is False and text(answer["reason"]), "无案例需说明依据")
            return
        require(answer["needed"] is True and text(answer["reason"]), "说明选择依据")
        count = answer["examples"]
        if isinstance(count, list):
            require(all(text(v) for v in count), "实例建议须为文字")
            count = len(count)
        require(
            isinstance(answer["dimensions"], list)
            and 1 <= len(answer["dimensions"]) <= dimension_budget
            and type(count) is int
            and 1 <= count <= 60,
            f"本次候选矩阵可选 1 至 {dimension_budget} 个维度，examples 为 1 到 60 的整数或建议清单",
        )
        require(set(answer["core"]) <= match.keys() and answer["core"], "必须能回到已对应的明细")
        used = set()
        for choice in answer["dimensions"]:
            t = choice["table"]
            c = choice["column"]
            require(
                t in match
                and (c == "#" or c in s.inputs.profile[t]["columns"] and c != match[t])
                and text(choice["label"])
                and (t, c) not in used,
                "请选已绑定表的列字母或 #，不能重复或使用主键",
            )
            used.add((t, c))
            if choice.get("also"):
                aux = choice["also"]
                require(
                    aux["table"] in match
                    and aux["column"] in s.inputs.profile[aux["table"]]["columns"]
                    and aux["column"] != match[aux["table"]],
                    "替代观测也必须来自本次数据的实际列",
                )

    return s.call(
        "dimensions",
        """
按函数逻辑判断交付是否需要能区分不同处理方案的真实案例。有必要时，从对应过的表中选出少量能共同决定业务分支的关键维度。
根据字段含义和多行明细分布自行发现维度。多行表可以用 # 统计同一标识的实际行数，用于区分不同配量，不能直接等同于可用量。也可给出列字母展示同一标识的不同值。
如果不同来源有同义字段而其中一列缺值多，优先列为主要维度，用 also 指出另一张表中可回查的同粒度字段。两者不能互相覆盖。不要只查数据最全的那一张表。多行记录中若同一对象重复出现，优先把分组行数和能区分该类设备的组成同时作为维度。
选择顺序体现重要性。前几个维度应能区分业务中重复出现的主要组合，应当随之改变设计或处置，避免使用编号、单实例唯一值和几乎总是缺失的属性做主维度。
注意区分与其他表形成交集的明细和各自独有的项目。可用多数不同来源相互印证且关键前提有值的案例优先，不能把缺少资料本身当成主要场景。若仅需汇总则 needed=false。
只输出 {"needed":true,"reason":"选择或排除的理由","core":["需要相互印证的表号"],"dimensions":[{"table":"表号","column":"字母或#","label":"中文短名","also":可省略的 {"table":"补充表号","column":"补充列字母"}}],"examples":建议单列几个实例的整数}。""",
        {
            "definition": brief,
            **s.inputs.overview(),
            "entityProfile": stats,
            "tablesPerKey": counts.most_common(),
        },
        check=validate,
    )


def field_sample(inputs, source, t, pos):
    """Return a compact preview, a full multiset key, and actual supporting source rows."""
    rows = source.get(t, [])
    if not rows:
        return None, None, []
    if pos is None:
        return len(rows), len(rows), rows[:3]
    table = inputs.tables[t]
    counts = Counter()
    raw = {}
    proof = {}
    for n in rows:
        row = table[n - 1]
        value = row[pos] if pos < len(row) else None
        if value is None or str(value).strip().upper() in {
            "",
            "#N/A",
            "#REF!",
            "#VALUE!",
            "#DIV/0!",
            "#NAME?",
            "#NUM!",
            "#NULL!",
        }:
            continue
        # Do not merge numbers, strings and boolean spreadsheet cells.
        k = (type(value).__name__, str(value))
        counts[k] += 1
        raw[k] = value
        proof.setdefault(k, []).append(n)
    if not counts:
        return None, None, rows[:3]
    common = counts.most_common(4)
    preview = " / ".join(str(shorten(raw[v], 38)) + (f" × {n}" if n > 1 else "") for v, n in common)
    examples = [proof[v][0] for v, _ in common]
    if len(examples) < 3:
        examples.extend(n for v, _ in common for n in proof[v][1:3])
    return preview, tuple(sorted(counts.items())), examples[:3]


def project_rows(inputs, index, plan, *, audit=False):
    def resolve(d):
        t, col = d["table"], d["column"]
        pos = None if col == "#" else next(i for i in range(len(inputs.tables[t][0])) if column(i + 1) == col)
        return (t, pos)

    coords = [(resolve(d), resolve(d["also"]) if d.get("also") else None) for d in plan["dimensions"]]
    core = set(plan["core"])
    for k, source in index.items():
        features = []

        verified, locations = [], []
        for primary, alt in coords:
            value, exact, anchors = field_sample(inputs, source, *primary)
            if audit:
                verified.append(exact)
                locations.append(anchors)
            if alt:
                other, _, _ = field_sample(inputs, source, *alt)
                if other is not None and other != value:
                    value = (str(value) + " | " if value is not None else "") + alt[0] + "=" + str(other)
            features.append(value)
        yield {
            "entity": k,
            "features": features,
            **({"verified": verified, "locations": locations} if audit else {}),
            "coverage": len(source),
            "overlap": len(core & source.keys()),
            "rows": {t: nums[:3] for t, nums in source.items() if t in core},
        }


def selected(rows, n):
    """Exercise the observed combinations, preferring complete source coverage to missing-value buckets."""
    if not rows:
        return []
    most = max(row["overlap"] for row in rows)
    pool = [r for r in rows if r["overlap"] == most]
    if len(pool) < n:
        pool = sorted(rows, key=lambda r: (-r["overlap"], -r["coverage"], fingerprint(r["entity"])))[
            : max(n, len(pool))
        ]

    def feats(r):
        return [(i, v) for i, v in enumerate(r.get("verified", r["features"])) if v is not None]

    codes = Counter(pair for r in pool for pair in feats(r))
    total = len(pool)

    def pairs(r):
        return [(*a, *b) for a, b in combinations(feats(r)[:7], 2)]

    seen = set()
    crossed = set()
    chosen = []
    while pool and len(chosen) < n:

        def score(r):
            points = sum(
                (1 if codes[pair] > 1 or total <= n else 0.22) / (1 + i / 2)
                for pair in feats(r)
                if pair not in seen
                for i in [pair[0]]
            )
            points += sum(0.5 / (1 + i + j) for i, v, j, w in pairs(r) if (i, v, j, w) not in crossed)
            return (
                r["overlap"],
                points + len(feats(r)) * 0.25 + r["coverage"] * 0.24,
                r["coverage"],
                fingerprint(r["entity"]),
            )

        row = max(pool, key=score)
        chosen.append(row)
        seen.update(feats(row))
        crossed.update(pairs(row))
        pool.remove(row)
    # Reserve a few positions for otherwise invisible partial or single-source cases.
    if most > 1:
        for v in sorted({r["overlap"] for r in rows if 0 < r["overlap"] < most})[:4]:
            extra = [r for r in rows if r["overlap"] == v and r not in chosen]
            if extra:
                chosen.append(
                    max(extra, key=lambda r: (len(feats(r)), r["coverage"], fingerprint(r["entity"])))
                )
    return chosen


def propose(s, brief, index, match):
    if not index:
        return {}
    from . import criteria, field_review
    from .planning import facets

    plan = facets(brief.get("intent", {}), match, dimensions(s, brief, index, match))
    if not plan["needed"]:
        return {}
    proposed = criteria.inspect(s, brief, plan, match)
    reviewed, review = field_review.review(s, brief, match, index, proposed)
    s.put("fieldReview", review)
    s.field_hints = field_review.hints(review)
    plan = criteria.augment(plan, reviewed)
    criteria.same_headers(plan, s.inputs.profile, match)
    rows = list(project_rows(s.inputs, index, plan, audit=True))
    suggestions = plan["examples"] if isinstance(plan["examples"], list) else []
    count = len(suggestions) or plan["examples"]
    examples = selected(rows, min(60, max(20, count * 6)))
    # A model may already have identified useful contrasting instances. Check actual membership
    # and coverage, and include these as options only (no answers travel with the request).
    if suggestions and examples:
        requested = set(re.findall(r"[\w-]+", " ".join(suggestions))) | set(
            re.findall(r"[A-Za-z0-9_-]+", " ".join(suggestions))
        )
        for r in rows:
            if r["entity"] in requested and r["overlap"] == examples[0]["overlap"] and r not in examples:
                examples.append(r)
    if not examples:
        return {}
    result = {
        **criteria.supplement(rows, plan, examples),
        "dimensions": plan["dimensions"],
        "rationale": plan["reason"],
        "suggested": min(count, len(examples)),
        "total": len(rows),
        "pool": [
            {k: v for k, v in r.items() if k not in ("rows", "verified", "locations")} for r in examples
        ],
    }
    s.put("pool", result)
    return result


def include_choices(s, index, pool, outline):
    """Keep a verifiable record for model-selected cases outside the bounded shortlist."""
    selected = {str(p["entity"]): p for p in outline["pages"] if p["type"] == "case" and p.get("entity")}
    keys = set(selected) - {v["entity"] for v in pool["pool"]}
    if not keys:
        return
    require(keys <= index.keys(), "另选的案例缺少当前项目的明细")
    source = {k: index[k] for k in sorted(keys)}
    plan = {"core": s.get("turns/dimensions")["core"], "dimensions": pool["dimensions"]}
    for entry in project_rows(s.inputs, source, plan):
        unit = selected[entry["entity"]]
        require(text(unit["reason"]) and unit["queries"], "未提供另选的依据")
        entry.pop("rows")
        entry.update(addedByRequest=True, reason=unit["reason"])
        pool["pool"].append(entry)
    s.put("pool", pool)


def coverage(s, *, lookup=None):
    """Trace the actual shortlist and outline without re-running a changing sampler."""
    path = s.path / "pool.json"
    if not path.exists() or not (s.path / "turns/dimensions.json").exists():
        return {}
    choices = s.get("turns/dimensions")
    if not choices["needed"]:
        return {}
    pool = s.get("pool")
    plan = s.get("turns/outline")
    chosen = {}
    for page in plan["pages"]:
        if page["type"] == "case" and page.get("entity"):
            chosen.setdefault(str(page["entity"]), []).append(page["topic"])
    require(set(chosen) <= {str(v["entity"]) for v in pool["pool"]}, "案例不在当次候选范围")
    from . import case_audit

    audit, distribution = case_audit.measure(s, pool, chosen, lookup)

    fields = []
    for d in pool["dimensions"]:
        readings = []
        for f in (d, d.get("also")):
            if not f:
                continue
            meta = s.inputs.profile[f["table"]]
            c = f["column"]
            label = "分组行数" if c == "#" else c + " · " + meta["columns"][c][0]
            readings.append(f["table"] + " " + meta["sheet"] + " · " + label)
        fields.append(
            {
                "label": d["label"],
                "sources": readings,
                "comparison": d.get("comparison"),
                "compareTo": d.get("compareTo"),
            }
        )
    return {
        "total": pool["total"],
        "rationale": pool["rationale"],
        "dimensions": fields,
        "picked": len(chosen),
        "audit": audit,
        "distribution": distribution,
        "fieldReview": s.get("fieldReview") if (s.path / "fieldReview.json").is_file() else {},
        "pool": [
            {
                "entity": row["entity"],
                "features": row["features"],
                "topics": chosen.get(str(row["entity"]), []),
                **({"additionalReason": row["reason"]} if row.get("addedByRequest") else {}),
            }
            for row in pool["pool"]
        ],
    }
