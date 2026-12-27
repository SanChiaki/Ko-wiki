"""Read-only consistency with a particular learned trial, never an acceptance oracle."""

from __future__ import annotations

import csv
import io
import json
from decimal import Decimal, InvalidOperation

from ...ontology import require, text
from ...sources import fingerprint
from .. import algebra
from . import record_learning, record_rules, record_targets

LIMIT = 2_000_000
MAX_ROWS = 500
NOTICE = "只核对选定学习快照中已复算的列。差异需复核，未知类别需补充依据。请先核实标识、数值范围和跨列约束。一致仍可能沿用了错误假设。不能据此批准交付。"


def _unique(pairs):
    row = dict(pairs)
    require(len(row) == len(pairs), "JSON 字段重复")
    return row


def _reject(_):
    raise ValueError("不支持非有限数值")


def _decimal(raw):
    # json.loads normally rounds the user's literal before we can compare it.
    try:
        value = float(raw)
        require(
            record_targets.numeric(value) and Decimal(str(value)) == Decimal(raw),
            "小数超出可精确核对范围",
        )
        return value
    except (OverflowError, InvalidOperation) as exc:
        raise ValueError("小数超出可精确核对范围") from exc


def _trial(data, proposal, x):
    return algebra.exact(proposal["steps"], x, data["outputs"], record_rules.vocabulary(data))


def _read(raw):
    require(
        isinstance(raw, str) and len(raw.encode("utf8")) <= LIMIT,
        "请提交不超过 2 MB 的 JSON 文本",
    )
    try:
        return json.loads(
            raw.lstrip("\ufeff"),
            object_pairs_hook=_unique,
            parse_constant=_reject,
            parse_float=_decimal,
        )
    except (RecursionError, json.JSONDecodeError) as exc:
        raise ValueError("请检查 JSON 结构和引号") from exc


def source_version(s, version):
    """A completed study with no questions may reuse its identical pre-interview snapshot."""
    if version != "revised" or not (s.path / "progress.json").is_file():
        return version
    state = s.get("progress")
    pins = state.get("recordStudies", {})
    if (
        "distill" in state["done"]
        and "contrasted" in pins
        and "revised" not in pins
        and not (s.path / "records-revised.json").exists()
        and s.get("turns/interview")["sessions"] == []
        and (not (s.path / "responses.json").exists() or s.get("responses") == [])
        and fingerprint(s.get("revised")) == fingerprint(s.get("contrasted"))
    ):
        return "contrasted"
    return version


def _load(s, version, *, verified_import):
    require(version in record_learning.VERSIONS, "只可核对原件对照版或访谈修订版")
    if version == "revised":
        record_learning.read(s, "contrasted", receipts=not verified_import)
    report = record_learning.read(s, version, receipts=not verified_import)
    require(report and not report.get("pending"), "当前版本未合入可复算的推导")
    panel = record_learning.eligible(s)
    require(panel and fingerprint(panel) == report["data"], "历史配对已改变，请核对来源")
    data = record_targets.examples(panel, report["targets"])
    return panel["shape"]["key"], data, report


def _spec(key, data, report, version):
    return {
        "format": "trial-check/1",
        "version": version,
        # Identical prose can be supported by different input domains.
        # Bind the paired evidence and proposal, not just the projection.
        "pin": fingerprint(report),
        "key": key,
        "inputs": data["inputs"],
        "outputs": data["outputs"],
        "mapping": {k: k for k in data["outputs"]},
        "notice": NOTICE,
    }


def _review(report, current):
    """Point reviewers to retained conditions and rewrites without copying raw answers or records."""
    old = {d["id"]: d for d in report["draft"]["decisions"]}
    fields = {"goal": "目标", "method": "方法", "functions": "校核", "actions": "动作"}
    pending = report.get("untested", [])
    decisions = []
    for d in current["decisions"]:
        previous = old[d["id"]]
        decisions.append(
            {
                "id": d["id"],
                "title": d["label"],
                "pending": d["id"] in pending,
                "changed": [title for k, title in fields.items() if previous[k] != d[k]],
            }
        )
    before, after = (
        {r["id"]: r.get("acceptance") for r in version.get("requirements", [])}
        for version in (report["draft"], current)
    )
    return {
        "notice": "请对照原稿、当前判断和推导，核对独立限制是否保留。待核判断的旧条件可能与推导冲突，须由专家裁定。",
        "decisions": decisions,
        "acceptanceChanges": sum(
            k not in before or k not in after or before[k] != after[k] for k in before.keys() | after.keys()
        ),
    }


def spec(s, version, *, verified_import=False):
    version = source_version(s, version)
    key, data, report = _load(s, version, verified_import=verified_import)
    return {
        **_spec(key, data, report, version),
        "review": _review(report, s.get(version)),
        "method": report.get("table", {}).get("text") or record_rules.render(report["proposal"]),
        "untested": len(report.get("untested", [])),
    }


def _records(rows, key):
    require(
        type(rows) is list and 0 < len(rows) <= MAX_ROWS,
        f"每份材料需要 1 至 {MAX_ROWS} 条记录",
    )
    result = {}
    for row in rows:
        require(type(row) is dict and key in row, f"缺少标识列 {key}")
        raw = row[key]
        require(type(raw) in (str, int), "标识须为文字或整数")
        k = str(raw).strip()
        require(
            text(k) and len(k) <= 120 and k.isprintable() and k not in result,
            "标识为空、重复或无法读取",
        )
        result[k] = row
    return result


def _inputs(raw, key, fields):
    require(
        isinstance(raw, str) and len(raw.encode("utf8")) <= LIMIT,
        "请提交不超过 2 MB 的输入 CSV",
    )
    try:
        stream = csv.reader(io.StringIO(raw.lstrip("\ufeff"), newline=""), strict=True)
        header = next(stream, [])
        require(
            key in header and set(fields) <= set(header) and len(set(header)) == len(header) <= 128,
            "输入 CSV 缺少所需列、列数过多或列名重复",
        )
        rows = []
        for row in stream:
            require(
                len(row) == len(header) and len(rows) < MAX_ROWS,
                "输入 CSV 行宽不齐或条数过多",
            )
            rows.append(dict(zip(header, row, strict=True)))
    except csv.Error as exc:
        raise ValueError("输入 CSV 格式无效") from exc
    return _records(rows, key)


def _normalize(data, row, domains):
    x, unknown = {}, []
    for k, kind in data["inputs"].items():
        raw = row[k].strip()
        if not raw:
            if None not in domains[k]:
                unknown.append(k)
            x[k] = None
        elif kind == "text":
            if raw not in domains[k]:
                unknown.append(k)
            x[k] = raw
        else:
            value = record_targets.as_number(raw)
            if value is None:
                unknown.append(k)
            x[k] = value
    return x, unknown


def _same(a, b):
    if record_targets.numeric(a):
        return record_targets.numeric(b) and Decimal(str(a)) == Decimal(str(b))
    return type(a) is type(b) and a == b


def compare(s, version, *, source, delivery, mapping, pin, verified_import=False):
    """Explicit join only. The caller selects the columns. Nothing is written to the study."""
    version = source_version(s, version)
    key, data, report = _load(s, version, verified_import=verified_import)
    about = _spec(key, data, report, version)
    require(pin == about["pin"], "学习快照已变化，请重新核对版本")
    m = _read(mapping)
    require(
        type(m) is dict
        and set(m) == set(data["outputs"])
        and all(record_targets.plain(v) for v in m.values())
        and key not in m.values()
        and len(set(m.values())) == len(m),
        "输出列须完整、一一对应，不能使用标识列",
    )
    original = _inputs(source, key, data["inputs"])
    obj = _read(delivery)
    if type(obj) is dict:
        require(set(obj) == {"rows"}, "成品请使用 rows 数组或数组本身")
        obj = obj["rows"]
    actual = _records(obj, key)
    require(original.keys() == actual.keys(), "输入与成品标识集合不一致，不能按行号猜测")
    domains = {k: {r["x"][k] for r in data["records"]} for k in data["inputs"]}
    deviations, unseen, ignored = [], [], set()
    for identity, row in original.items():
        got = actual[identity]
        require(set(m.values()) <= set(got), "成品缺少已映射的结果列，不能将缺列当作空值")
        ignored.update(set(got) - set(m.values()) - {key})
        for name in m.values():
            v = got[name]
            require(
                v is None or record_targets.numeric(v) or (type(v) is str and len(v) <= 256),
                "请使用原始数值、短类别或 null",
            )
        x, unknown = _normalize(data, row, domains)
        if unknown:
            unseen.append({"key": identity, "fields": unknown})
            continue
        trial = _trial(data, report["proposal"], x)
        delta = [
            {
                "field": name,
                "column": m[name],
                "proposed": trial[name],
                "actual": got[m[name]],
            }
            for name in m
            if not _same(trial[name], got[m[name]])
        ]
        if delta:
            deviations.append({"key": identity, "differences": delta})
    return {
        **about,
        "mapping": m,
        "rows": len(actual),
        "different": len(deviations),
        "uncovered": len(unseen),
        "matched": len(actual) - len(deviations) - len(unseen),
        "differences": deviations,
        "unmatched": unseen,
        "uncheckedColumns": sorted(ignored),
        "consistent": not (deviations or unseen),
        "pendingDecisions": report.get("untested", []),
        "businessAccepted": False,
    }


def row_plan(s, version, *, verified_import=False):
    """Project a pinned replay at the explicit request of a trial host."""
    from .. import row_plan as trial
    from . import record_mentions

    version = source_version(s, version)
    key, data, report = _load(s, version, verified_import=verified_import)
    fields = {}
    for name, kind in data["inputs"].items():
        values = {r["x"][name] for r in data["records"]}
        fields[name] = {
            "type": kind,
            "nullable": None in values,
            "categories": sorted(fingerprint(v) for v in values if isinstance(v, str)),
        }
    plan = {
        "format": trial.FORMAT,
        "study": fingerprint(report),
        "version": version,
        "untested": len(report.get("untested", [])),
        "key": key,
        "inputs": fields,
        "outputs": [{"name": k, "type": v} for k, v in data["outputs"].items()],
        "steps": report["proposal"]["steps"],
    }
    trial.check(plan)
    for record in data["records"]:
        values = trial.calculate(plan, trial.normalize(fields, record["x"]))
        require(all(_same(v, record["y"][k]) for k, v in values.items()), "导出的试算未能复现历史配对")
    markers = record_mentions.project(data, report["targets"], plan)
    if markers:
        plan["mentions"] = markers
        trial.check(plan)
    return plan
