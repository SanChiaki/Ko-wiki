"""Compare one more historical project with an existing definition. The definition is only read."""

from __future__ import annotations

from copy import copy
from pathlib import Path

from ..agent import definition
from ..ontology import require, text
from ..sources import compact, fingerprint
from . import decision_cases

SAME = ("match", "conditionalMatch")
STATES = {"mismatch": "与历史交付不同", "conditionalMismatch": "有条件的结论与历史交付不同",
          "unknown": "按当前定义答不出来", "conflict": "历史交付件自身前后不一致"}
WINDOW = 60_000
KINDS = ("decision", "object", "rule", "output")
READ = """
你在核对一份新的历史交付件，找出它写到了、而现有定义完全没有提到的业务内容。不评价对错，不改写定义，不猜测原因。
definition 是现有的判断、对象属性、规则和约束。delivery 是新案例历史交付件的原文，键为原址。
只列新的判断事项、业务对象、规则口径或交付内容。以下不列：现有定义已经覆盖的内容，只是取值不同的结果，
本项目特有的人名地名编号日期，版面、页眉、目录和客套话。拿不准是否已覆盖时列出，并在 why 说明相近的定义。
只输出 {"missing":[{"kind":"decision 或 object 或 rule 或 output","title":"用业务语言概括的一句话，不带本项目取值",
"source":"delivery 中的原址键","quote":"该位置的逐字连续短引","why":"现有定义为什么没有覆盖它"}]}。
没有遗漏时 missing 填 []。同一件事只列一次，最多 12 条。"""
LISTED = 12


def comparable(bundle):
    """Only decisions with single-value results can be scored. The rest is reported, never skipped."""
    rows = bundle["graph"]["decisions"]
    ready = [k for k, row in rows.items() if decision_cases._fields(k, row)]
    return ready, [k for k in rows if k not in ready]


def outcome(report):
    """Identity of the whole result, whatever part of it a page shows.

    An account given for one result only holds while every value, condition, open question and constraint
    is the same and rests on the same evidence. The free explanation next to an answer is not part of it.
    """
    return fingerprint([report["outputs"], report["cases"], {
        scope: [row["values"], sorted({fingerprint(_ground(report, key)) for key in row["used"]})]
        for scope, row in report["answers"].items()}])


def basis(bundle, key):
    """Identity of one decision's own definition, for an account that no computed result stands behind."""
    row, functions = bundle["graph"]["decisions"][key], bundle["graph"].get("functions", {})
    return fingerprint([row, [functions.get(f) for f in row.get("functions", []) if isinstance(f, str)]])


def _unmatched(report):
    covered = {item["key"] for case in report["cases"] for item in case["expected"]}
    return [k for k in report["outputs"] if k not in covered]


def unproven(report):
    """Results without a value in the delivery. A person can only check them by hand, so they are shown."""
    titles = {case["scope"]: case["condition"] for case in reversed(report["cases"])}
    return [{"label": report["outputs"][k]["label"], "unit": report["outputs"][k].get("unit", ""),
             "condition": titles[scope], "actual": row["values"][k]["value"], "given": row["values"][k]["condition"]}
            for scope, row in report["answers"].items() for k in _unmatched(report)]


def unseen(report):
    """What this comparison did not reach. A matching rest must not make it look complete."""
    left = [report["outputs"][k]["label"] for k in _unmatched(report)]
    if left and report["cases"]:
        yield "历史交付件里没有找到可以直接对照的" + "、".join(left)
    if decision_cases.SAMPLED in report["gaps"]:
        yield decision_cases.SAMPLED


def _ground(report, key):
    """What one cited query read. Its id and stated purpose are wording and can be reused for another query."""
    row, tables = report["evidence"]["queries"][key], report["evidence"]["tables"]
    files = {ref: v["sha256"] for ref, v in report["inputs"].items()}
    return {**{k: row[k] for k in ("sql", "columns", "rows", "count", "complete")}, "request": row.get("source"),
            "files": files, "reads": {t: [files[tables[t]["ref"]], tables[t]["sheet"], sorted(cols)]
                                      for t, cols in row["reads"].items()}}


def grounds(report):
    """The cited queries for a reader, with the file, sheet and columns each of them read."""
    rows = {}
    for scope, answer in report["answers"].items():
        for key in answer["used"]:
            row = report["evidence"]["queries"][key]
            places = [" · ".join([report["inputs"][tab["ref"]]["name"], tab["sheet"],
                                  "、".join(c for c in cols if c not in ("_row", "*"))])
                      for t, cols in row["reads"].items() if (tab := report["evidence"]["tables"][t])]
            if request := row.get("source"):
                name = report["inputs"].get(request.get("ref"), {}).get("name", "")
                places.append(" · ".join(filter(None, [name, request.get("location") or request.get("search")])))
            rows.setdefault(key, {"purpose": row["purpose"], "places": places, "scopes": []})["scopes"].append(scope)
    return list(rows.values())


def _given(report, case, item):
    """What the actual result depends on, or why it is still open."""
    if isinstance(item["actual"], dict):
        return item["actual"].get("condition", "")
    values = report["answers"][case["scope"]]["values"] if item.get("terms") else {}
    return "；".join(f'{report["outputs"][k]["label"]}：{values[k]["condition"]}' for k in item.get("terms", ())
                    if values.get(k, {}).get("condition"))


def differences(report):
    """Rows a person must account for. Matching results stay in the full report."""
    rows = []
    for case in report["cases"]:
        for group in ("expected", "constraints"):
            for item in case[group]:
                if item["status"] in SAME:
                    continue
                field = report["outputs"].get(item.get("key"), {})
                actual = item["actual"]
                rows.append({
                    "status": item["status"], "note": STATES[item["status"]], "condition": case["condition"],
                    "label": field.get("label") or item.get("why", ""), "unit": field.get("unit", ""),
                    "expected": item["value"], "actual": actual.get("value") if isinstance(actual, dict) else actual,
                    "given": _given(report, case, item),
                    "source": item.get("source", case["source"]), "quote": item["quote"],
                    "kind": "result" if group == "expected" else "constraint",
                })
    return rows


def outline(bundle):
    """The wording a reviewer sees. Internal keys and sources are not needed to spot a gap."""
    graph = bundle["graph"]

    def labels(fields):
        return [v.get("label", k) if isinstance(v, dict) else str(v[0] if isinstance(v, list) else v)
                for k, v in fields.items()]

    functions = graph.get("functions", {})
    decisions = []
    for row in graph["decisions"].values():
        rules = [functions.get(f, {}) if isinstance(f, str) else f for f in row.get("functions", [])]
        decisions.append({"label": row["label"], "goal": row.get("goal", ""), "results": labels(row.get("results", {})),
                          "elements": [e["name"] for e in (row.get("review") or {}).get("elements", [])],
                          "rules": [f["statement"] for f in rules if f.get("statement")]})
    return {"decisions": decisions,
            "objects": [{"label": o["label"], "fields": labels(o.get("fields", {}))} for o in graph["objects"].values()],
            "questions": [q.get("title", q.get("label", "")) if isinstance(q, dict) else str(q)
                          for q in (graph["questions"].values() if isinstance(graph.get("questions"), dict)
                                    else graph.get("questions", ()))],
            "guidance": graph.get("guidance", "")}


def _windows(rows):
    """Every readable location is covered. A long page is split instead of sampled."""
    batch, size = {}, 0
    for key, value in rows.items():
        for start in range(0, len(value), 8000):
            part = value[start:start+8000]
            name = key if not start else f"{key}#{start}"
            amount = len((name + part).encode()) + 8
            if batch and size + amount > WINDOW:
                yield batch
                batch, size = {}, 0
            batch[name] = part
            size += amount
    if batch:
        yield batch


def coverage(bundle, source, case, folder):
    """List delivered content that no definition mentions. Quotes are checked against the original."""
    definition.verify(bundle, pin=bundle["digest"], allow_trial=True)
    case, _, history, _ = decision_cases._select(source, case)
    reader = copy(source)
    reader.path, reader.accepted, reader.manifest = Path(folder), {}, {}
    reader.reading = reader.visual = None
    reader.goal = "找出新案例中现有定义没有覆盖的业务内容"
    known = outline(bundle)
    found, parts, full = {}, list(_windows(history)), 0
    for number, part in enumerate(parts, 1):
        def check(reply, part=part):
            require(isinstance(reply, dict) and set(reply) == {"missing"} and isinstance(reply["missing"], list)
                    and len(reply["missing"]) <= LISTED, "请按格式列出未覆盖的内容")
            for row in reply["missing"]:
                require(isinstance(row, dict) and set(row) == {"kind", "title", "source", "quote", "why"}
                        and row["kind"] in KINDS and all(text(row[k]) for k in row)
                        and len(row["title"]) <= 160 and len(row["why"]) <= 400, "请写明类型、概括、原址、引文和理由")
                require(row["source"] in part and compact(row["quote"])
                        and compact(row["quote"]) in compact(part[row["source"]]), "引文须逐字来自所给位置")

        reply = reader.call(f"added-coverage-{number}", READ, {"definition": known, "delivery": part}, check=check)
        reader.verified_turn(f"added-coverage-{number}")
        full += len(reply["missing"]) == LISTED
        for row in reply["missing"]:
            row = {**row, "source": row["source"].partition("#")[0], "quote": row["quote"][:400]}
            found.setdefault(compact(row["title"]), row)
    return {"case": case, "agent": bundle["digest"], "missing": list(found.values()), "windows": len(parts), "full": full,
            "locations": len(history), "receipts": decision_cases._trace(reader)}


def run(bundle, source, case, folder):
    """The whole comparison outside any host. Failed decisions stay visible in the result."""
    folder = Path(folder)
    case = decision_cases._select(source, case)[0]
    ready, skipped = comparable(bundle)
    names = {k: row["label"] for k, row in bundle["graph"]["decisions"].items()}
    results = []
    for key in ready:
        try:
            report = decision_cases.run(bundle, source, key, folder / fingerprint(key)[:24], case=case)
        except ValueError as exc:
            results.append({"decision": key, "name": names[key], "state": "failed", "error": str(exc)[:300]})
            continue
        rows = differences(report)
        state = "empty" if not report["cases"] else "different" if rows else "same"
        results.append({"decision": key, "name": names[key], "state": state, "differences": rows,
                        "digest": outcome(report), "grounds": grounds(report), "unseen": list(unseen(report)),
                        "unproven": unproven(report), "report": report})
    return {"engine": "ko-added-case/1", "agent": bundle["digest"], "case": case, "decisions": results,
            "uncomparable": [{"decision": k, "name": names[k]} for k in skipped],
            "coverage": coverage(bundle, source, case, folder / "coverage"),
            "businessAccepted": False, "independent": False,
            "scope": "新案例与现有定义的对照。没有修改定义。这个项目参与过对照，不能再用作独立验收。"}
