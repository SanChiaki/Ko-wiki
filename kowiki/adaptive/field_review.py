"""Challenge ambiguous quantity mappings with the actual grain of the joined inputs.

These observations are counterexamples for the model to inspect, never rules for
selecting a field. A repeated row need not represent a distinct or usable object.
"""

from __future__ import annotations

import re
from collections import Counter

from openpyxl.utils import column_index_from_string

from ..ontology import require, text
from ..sources import fingerprint

# Cap the work independently of the number of possible table pairs.
_MAX_VALUES = 4_000_000
_MAX_KEYS = 2_000


def probes(inputs, match, index, mapped):
    if not mapped or len(match) < 2:
        return []
    scopes = {
        inputs.groups.get(inputs.profile[t]["ref"], {}).get("case") for t in match
    }
    if len(scopes) > 1:
        return []
    by_key = {t: {} for t in match}
    for key, tables in index.items():
        for t, numbers in tables.items():
            if t in by_key:
                by_key[t][key] = numbers
    single = {t: r for t, r in by_key.items() if r and max(map(len, r.values())) == 1}
    chosen = {(m["table"], m["column"]) for m in mapped if m["table"]}
    if not single or not any(t in single for t, _ in chosen):
        return []
    observations = []
    remaining = _MAX_VALUES
    ambiguous = False
    for many, data in by_key.items():
        if remaining <= 0:
            break
        if len(data) < 4 or len(set(map(len, data.values()))) < 2:
            continue
        scores = []
        for t, master in single.items():
            if remaining <= 0:
                break
            joined = sorted(master.keys() & data.keys())[:_MAX_KEYS]
            if len(joined) < 4:
                continue
            for col, details in inputs.profile[t]["columns"].items():
                if col == match[t] or not details[1] or details[2] < 2:
                    continue
                remaining -= len(joined)
                if remaining < 0:
                    break
                pos = column_index_from_string(col) - 1
                pairs = []
                for key in joined:
                    row = inputs.tables[t][master[key][0] - 1]
                    raw = str(row[pos]).strip() if pos < len(row) else ""
                    if re.fullmatch(r"\d{1,7}(?:\.0+)?", raw):
                        pairs.append((int(float(raw)), len(data[key])))
                if len(pairs) < max(4, len(joined) // 3):
                    continue
                same = sum(x == n for x, n in pairs)
                if (t, col) not in chosen and same < len(pairs) * 0.35:
                    continue
                item = {
                    "table": t,
                    "column": col,
                    "label": details[0],
                    "numeric": len(pairs),
                    "equal": same,
                    "examples": Counter(pairs).most_common(4),
                }
                scores.append((same / len(pairs), len(pairs), item))
        if not scores:
            continue
        scores.sort(key=lambda q: (-q[0], -q[1]))
        best = scores[0][0]
        if best < 0.45:
            continue
        other = [
            item
            for _, _, item in scores[5:]
            if (item["table"], item["column"]) in chosen
        ][:3]
        fields = [item for _, _, item in scores[:5]]
        # A stronger competing column warrants a semantic review, never an automatic substitution.
        if any(
            (item["table"], item["column"]) in chosen
            and best - item["equal"] / item["numeric"] >= 0.25
            for item in fields + other
        ):
            ambiguous = True
        observations.append({"detail": many, "fields": fields, "others": other})
        if remaining <= 0 or len(observations) == 12:
            break
    return observations if ambiguous else []


def request(inputs, brief, mapping, tests, match):
    headers = {
        k: {
            "title": inputs.profile[k]["sheet"],
            "columns": {
                c: [values[0], values[1], values[3][:3]]
                for c, values in inputs.profile[k]["columns"].items()
                if c != pk
            },
        }
        for k, pk in match.items()
    }
    needs = {
        k: v
        for k, v in brief.get("requirements", {}).items()
        if brief.get("intent", {}).get("needs", {}).get(k, {}).get("level") == "example"
    }
    return {
        "acceptance": needs,
        "bindings": {str(i): k for i, k in enumerate(mapping, 1)},
        "headers": headers,
        "probes": tests,
    }


INSTRUCTION = """
你是选例前的独立复核者。bindings 是待核的分组字段建议，可能误把语义相近但口径不同的字段用于分组。结合重复交付单元的验收要求与原表，优先检查每一组的语义、时点、状态、计量单位和行粒度。不要先验相信字段建议。查找口径相反或更符合的原字段，留意同层分栏和相邻列所属阶段。区分基线、计划与执行结果，期初与期末，需求与可用，也要保留近义但独立变化的属性。
headers 每列给出原表头、非空数、示例值。probes 是部分单行来源的数值和其他同一标识下的多行表实际行数比较，numeric 是可比数，equal 是相等数，examples 是 [[候选值,明细行数],频次]。这些是找反例的线索，数值相符不能单独证明业务同义。# 只能表示实际行数，不能冒充有效量。原件含义比表面取值范围更重要。
只针对有明确依据的问题提交修改，确实无法核实时将该项置为 missing。优先保留区分整组交付实例的属性，将组内下游结果或只属于独立子题的内容放 secondary。主分组最多五项。没有疑义可返回空数组。不得把不同主体的数据合并。
输出 {"changes":[{"id":"bindings的编号","role":"primary|secondary|missing","table":"表号或空串","column":"列字母、# 或空串","reason":"具体比较依据与改动理由，短句"}],"warnings":["仍需专家确认的问题"]}。
"""


def validate(reply, data):
    bindings = data["bindings"]
    changes = reply["changes"]
    warnings = reply["warnings"]
    require(
        isinstance(changes, list) and len(changes) <= len(bindings),
        "每个原分组条件只能修改一次",
    )
    require(
        isinstance(warnings, list)
        and len(warnings) <= 20
        and all(text(w) and len(w) <= 600 for w in warnings),
        "请压缩待核问题",
    )
    seen = set()
    roles = {k: v["role"] for k, v in bindings.items()}
    for row in changes:
        key, t, col = row["id"], row["table"], row["column"]
        require(
            key in roles
            and key not in seen
            and row["role"] in ("primary", "secondary", "missing"),
            "无效的编号或分组",
        )
        require(text(row["reason"]) and len(row["reason"]) <= 600, "简述字段核对依据")
        seen.add(key)
        roles[key] = row["role"]
        if row["role"] == "missing":
            require(t == col == "", "没有直接依据时，表与列都要留空")
        else:
            require(
                t in data["headers"]
                and (col == "#" or col in data["headers"][t]["columns"]),
                "请核对来源表与列，不能用主键充当条件",
            )
    require(
        sum(v == "primary" for v in roles.values()) <= 5,
        "请核对所有修改生效后的主分组数",
    )


def review(session, brief, match, index, mapping):
    """Keep the original suggestion and the changed evidence side by side for developers."""
    tests = probes(session.inputs, match, index, mapping)
    if not tests:
        return mapping, {}
    data = request(session.inputs, brief, mapping, tests, match)
    reply = session.call(
        "review-fields", INSTRUCTION, data, check=lambda result: validate(result, data)
    )
    final = list(mapping)
    edits = []
    for row in reply["changes"]:
        key = row["id"]
        previous = data["bindings"][key]
        update = {k: row[k] for k in ("role", "table", "column", "reason")}
        final[int(key) - 1] = {**previous, **update}
        edits.append(
            {
                "label": previous["label"],
                "before": {k: previous[k] for k in update},
                "after": update,
            }
        )
    summary = [
        {
            "detail": t["detail"],
            "columns": [
                {k: v for k, v in c.items() if k != "examples"}
                for c in t["fields"] + t["others"]
            ],
        }
        for t in tests
    ]
    return final, {
        "changes": edits,
        "warnings": reply["warnings"],
        "observed": summary,
        "sampleLimit": _MAX_KEYS,
    }


def for_case(session, match):
    """Carry only this project's field suggestions into a separately scoped case."""
    if not (session.path / "fieldReview.json").is_file():
        return {}
    review = session.get("fieldReview")
    if not review:
        return {}
    sources = {d["ref"]: d["sha256"] for d in session.manifest["files"]}
    snapshot = fingerprint([sources, match])
    if session.get("mappingReview").get("snapshot") != snapshot:
        return {}
    # The audit includes counts sampled from other entities. Only pass the accepted
    # suggestions, never those counts, a parent decision or a previously written page.
    axes = session.verified_turn("case-axes")["axes"]
    reply = session.verified_turn("review-fields")
    expected = []
    for change in reply["changes"]:
        label = axes[int(change["id"]) - 1]["term"]
        update = {k: change[k] for k in ("role", "table", "column", "reason")}
        expected.append({"label": label, "after": update})
    projected = hints({"changes": expected, "warnings": reply["warnings"]})
    require(projected == hints(review), "选例复核与原始记录不一致，请重新核对")
    return projected


def hints(review):
    """Carry only the revised suggestions forward, without treating them as verified facts."""
    if not review:
        return {}
    return {
        "fieldReview": {
            "scope": "本次选例的字段建议。请回到同一主体的原始值检验，不能用建议、相等次数或样例替代证据。",
            "revisions": [{"condition": item["label"], **item["after"]} for item in review["changes"]],
            "pending": review["warnings"],
        }
    }
