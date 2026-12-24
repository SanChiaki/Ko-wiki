"""Check that the model's case facets actually represent its business methods.

The columns are proposed from model-readable language, then resolved against physical
headers by the host. This pass sees neither historical examples nor expected answers.
"""

from __future__ import annotations

from collections import defaultdict
from copy import deepcopy

from ..ontology import require, text
from ..sources import fingerprint


def inspect(s, brief, choices, match):
    basis = {}
    legacy = any("methods" in d for d in brief["decisions"].values())
    for key, decision in brief["decisions"].items():
        texts = (
            decision.get("methods") if legacy else [f.get("statement") for f in decision.get("functions", [])]
        )
        statements = "\n".join(t for t in (texts or []) if t)
        if statements:
            basis[key] = statements
    if brief.get("guidance"):
        basis["guidance"] = brief["guidance"]
    for k, need in brief.get("requirements", {}).items():
        if need.get("acceptance"):
            basis[k] = need["acceptance"]
    if not basis or not choices.get("needed") or not match:
        return []

    def axes_ok(reply):
        require(isinstance(reply["axes"], list) and len(reply["axes"]) <= 16, "最多十六个条件")
        for row in reply["axes"]:
            term = row["term"]
            require(
                row["basis"] in basis and text(term) and term in basis[row["basis"]] and len(term) <= 35,
                "每个名词都要从对应函数逻辑逐字连续摘录，不可改写或拼接。找不到就省略",
            )
            require(row["role"] in ("primary", "secondary") and text(row["reason"]), "请给出分组角色和理由")
        require(sum(row["role"] == "primary" for row in reply["axes"]) <= 5, "主分组最多五项")

    axes = s.call(
        "case-axes",
        """
先从现有函数逻辑中摘出决定典型案例拆分的原子条件，暂时不看任何列。同时检查交付要求及 guidance 中针对重复交付单元明确列出的区分条件。优先从这类条件识别主分组，再按函数补充次级条件。关注能从本次资料观察、可以组合枚举的事实。每个条件都要能在原句中找到，保持原词。分开物理属性、分类、状态、组成和数量。函数中并列的条件各列一项，不要把多个属性压成同一个标签。不能拿主键、统计时间、版本、输出方案或资料质量当作主分组。重点是构成代表性组合的主体差异，不是项目所有校核项。
只选最多五个真正改变主分组的条件标 primary，其余必要条件标 secondary，总数不超过 16。没有确切依据则为空。
输出 {"axes":[{"basis":"决策或交付要求的完整键或guidance","term":"依据中的精确连续短语，不超过35字","role":"primary或secondary","reason":"影响哪项交付，短句"}]}。""",
        {"methods" if legacy else "functions": basis},
        check=axes_ok,
    )["axes"]
    if not axes:
        return []
    headers = {
        k: {
            "label": s.inputs.profile[k]["sheet"],
            "columns": {
                c: [row[0], row[2], row[3]] for c, row in s.inputs.profile[k]["columns"].items() if c != key
            },
        }
        for k, key in match.items()
    }
    needs = {str(i + 1): row for i, row in enumerate(axes)}

    def check(reply):
        require(set(reply["mapping"]) == set(needs), "每个编号都要逐一回答")
        for n, row in reply["mapping"].items():
            k, c = row["table"], row["column"]
            require(text(row["why"]), n + " 要说明映射理由")
            if k == c == "":
                continue
            require(
                k in headers and (c == "#" or c in headers[k]["columns"]),
                n + " 请对照真实工作表及列字母，主键或无法查证的列一律留空",
            )

    result = s.call(
        "case-criteria",
        """
独立审查选例条件。将 axes 的每个原子条件与真实表头及样本值逐一核对。columns 的值依次是表头、不同值个数和少量样本。优先选择含义直接相符、样本取值也确实能区分该条件的字段。不同语言要按实际业务含义对齐。与已有维度对照，注意被近义分类、另一属性或总数掩盖的差异。缺值不是擅用相近字段的理由。未提供的列不得猜测。
多行表用具体业务列可以统计该列各类项目的出现次数，用 # 仅计明细行数。没有确切观测的保持 table 和 column 同为空串，解释原因。每个序号恰好一次，不得新增条件。
输出 {"mapping":{"序号":{"table":"实际表号或空串","column":"列字母或#或空串","why":"字段和样值为何吻合或为何无法核对，短句"}}}。""",
        {"axes": needs, "headers": headers, "chosen": choices["dimensions"]},
        check=check,
    )
    mapped = []
    for n, axis in needs.items():
        r = result["mapping"][n]
        mapped.append(
            {
                "basis": axis["basis"],
                "label": axis["term"],
                "quote": axis["term"],
                "role": axis["role"] if r["table"] else "missing",
                "reason": axis["reason"] + " · " + r["why"],
                "table": r["table"],
                "column": r["column"],
            }
        )
    return mapped


def augment(plan, rows):
    result = deepcopy(plan)
    dims = result["dimensions"]
    for row in rows:
        if row["role"] == "missing":
            continue
        col = row["table"], row["column"]
        existing = next((r for r in dims if (r["table"], r["column"]) == col), None)
        if existing is None:
            existing = {k: row[k] for k in ("table", "column", "label")}
            dims.append(existing)
        if existing.get("criterion") != "primary":
            existing["criterion"] = row["role"]
    result["criteria"] = rows
    return result


def combinations(rows, dims, *, chosen=None):
    """Do not invent combinations. Keep the strongest available example of each observed group."""
    required = [i for i, d in enumerate(dims) if d.get("criterion") == "primary"]
    if not required:
        return [], 0
    groups = defaultdict(list)
    incomplete = 0
    for r in rows:
        source = r.get("verified", r["features"])
        vals = tuple(source[i] for i in required)
        if any(v is None or v == "" for v in vals):
            incomplete += 1
        else:
            groups[vals].append(r)

    def quality(r):
        return (
            r["overlap"],
            r["coverage"],
            sum(v is not None for v in r["features"]),
            fingerprint(r["entity"]),
        )

    records = []
    for group in groups.values():
        representative = max(group, key=quality)
        records.append(
            {
                "values": [representative["features"][i] for i in required],
                **(
                    {"picked": [r["entity"] for r in group if r["entity"] in chosen]}
                    if chosen is not None
                    else {}
                ),
                "entity": representative["entity"],
                "count": len(group),
                "coverage": representative["coverage"],
                "overlap": representative["overlap"],
            }
        )
    return sorted(
        records, key=lambda r: (-r["overlap"], -r["coverage"], -r["count"], str(r["entity"]))
    ), incomplete


def supplement(rows, plan, examples):
    """Reserve a bounded number of visible options without overriding model choice."""
    groups, unknown = combinations(rows, plan["dimensions"])
    if not groups:
        return {"criteria": plan.get("criteria", []), "unclassified": unknown}
    by_key = {v["entity"]: v for v in rows}
    taken = {v["entity"] for v in examples}
    for group in groups[:36]:
        k = group["entity"]
        if k not in taken:
            examples.append(by_key[k])
            taken.add(k)
    return {
        "criteria": plan["criteria"],
        "groups": groups[:36],
        "groupTotal": len(groups),
        "unclassified": unknown,
    }


def report(pool, chosen, rows):
    """Recompute the public review on original fields, keeping the historical choices immutable."""
    dims = pool["dimensions"]
    groups, missing = combinations(rows, dims, chosen=chosen)
    return {
        "criteria": pool.get("criteria", []),
        "primary": [d["label"] for d in dims if d.get("criterion") == "primary"],
        "groups": groups[:36],
        "groupTotal": len(groups),
        "unclassified": missing,
        "groupHits": sum(bool(g["picked"]) for g in groups),
    }


def same_headers(plan, profile, match):
    """Surface one unambiguous same-name observation. Never coalesce sources by name alone."""
    import unicodedata
    from collections import defaultdict

    def terminal(v):
        return unicodedata.normalize("NFKC", str(v).split(" / ")[-1]).strip().casefold()

    cols = defaultdict(list)
    for table, key in match.items():
        for col, meta in profile[table]["columns"].items():
            label = terminal(meta[0]) if meta[0] is not None else ""
            if col != key and label:
                cols[label].append((table, col))
    index = {(d["table"], d["column"]): d for d in plan["dimensions"]}
    for d in list(index.values()):
        if not d.get("criterion") or d["column"] == "#":
            continue
        t, c = d["table"], d["column"]
        label = terminal(profile[t]["columns"][c][0])
        others = [x for x in cols[label] if x[0] != t]
        if len(others) != 1 or len(cols[label]) != 2:
            continue
        other = others[0]
        if other not in index:
            pair = {
                "table": other[0],
                "column": other[1],
                "label": d["label"] + "（同名对照）",
                "compareTo": [t, c],
            }
            plan["dimensions"].append(pair)
            index[other] = pair
        d["comparison"] = list(other)
    return plan
