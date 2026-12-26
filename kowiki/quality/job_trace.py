"""Follow explicit directory observations from a PPTX object to recorded decisions and source cells.

The projection is read-only. Matching values do not certify execution or business correctness.
"""
from __future__ import annotations

import json
import math
import re
from collections import Counter, defaultdict
from collections.abc import Mapping
from pathlib import Path
from unicodedata import normalize

from .. import sources
from ..agent import definition
from ..ontology import require, text, values_match
from ..registry import digest
from ..source_catalog import Attachment
from . import trace_ppt
from .trace_sources import relative, same_value, split_source, verify_inputs

MAX_LOG = 2 * 1024**2
MATERIALS = ("agent.json", "job.json")


def _unique(items):
    require(len(items) == len(dict(items)), "JSON 属性重复")
    return dict(items)


def _json(data):
    value = json.loads(data, object_pairs_hook=_unique)
    require(type(value) is dict, "需要 JSON 对象")
    sources.fingerprint(value)  # Reject non-finite numbers and invalid Unicode.
    return value


def _scalar(v):
    return v is None or type(v) in (bool, int) or (
        isinstance(v, float) and math.isfinite(v)) or (isinstance(v, str) and len(v) <= 4000)


def _identifier(v):
    return text(v) and len(v) <= 160


def _record(row, line):
    kind, key = row["type"], row["id"]
    require(_identifier(key), "无效的记录编号")
    item = {"type": kind, "id": key, "line": line}
    if kind == "reference":
        for k in ("field", "decision", "location"):
            require(text(row[k]) and len(row[k]) <= 512, "成品引用不完整")
            item[k] = row[k]
        item["artifact"] = relative(row["artifact"])
        return item
    require(kind in ("decision", "fact") and _identifier(row["subject"]), "记录类型或对象不明确")
    item.update(subject=row["subject"], pending=row.get("state") == "pending")
    if kind == "fact":
        require(_identifier(row["field"]) and text(row["source"]) and _scalar(row["value"])
                and (row.get("unit") is None or isinstance(row["unit"], str)), "原始事实不完整")
        item.update(field=row["field"], value=row["value"], source=row["source"], unit=row.get("unit") or "")
    else:
        require(_identifier(row["ontology"]) and isinstance(row["inputs"], list)
                and len(row["inputs"]) <= 128 and all(_identifier(i) for i in row["inputs"])
                and isinstance(row["outputs"], dict)
                and all(_identifier(k) and _scalar(v) for k, v in row["outputs"].items())
                and isinstance(row.get("reason", ""), str), "判断依据或结果不完整")
        item.update(inputs=row["inputs"], outputs=row["outputs"], reason=row.get("reason", ""),
                    ontology=row["ontology"])
    return item


def _observations(raw, pptx):
    require(len(raw) <= MAX_LOG, "观测文件请控制在 2 MiB 以内")
    rows, warnings = [], []
    for n, s in enumerate(raw.decode("utf-8-sig").splitlines(), 1):
        require(n <= 5000, "单次作业最多读取 5000 行记录")
        if not s.strip():
            continue
        try:
            rows.append(_record(_json(s), n))
        except (KeyError, TypeError, RecursionError, ValueError):
            warnings.append(f"第 {n} 行记录无效，未用作依据")
    ids = Counter(r["id"] for r in rows)
    warnings.extend(f"编号 {k} 重复，未采用同名记录" for k, count in ids.items() if count > 1)
    unique = {r["id"]: r for r in rows if ids[r["id"]] == 1}
    links = [r for r in unique.values() if r.get("artifact") == pptx]
    # Resolve before opening a single input. Other deliverables can share this log.
    selected = {r["id"] for r in links}
    todo = [r["decision"] for r in links if unique.get(r["decision"], {}).get("type") == "decision"]
    while todo:
        key = todo.pop()
        if key in selected or key not in unique or unique[key]["type"] == "reference":
            continue
        selected.add(key)
        todo.extend(unique[key].get("inputs", ()))
    return [row for key, row in unique.items() if key in selected], warnings


def _input_names(rows):
    paths = set()
    for row in rows:
        if row["type"] == "fact":
            try:
                paths.add(split_source(row["source"])[0])
            except ValueError:
                pass  # The specific gap is shown against this fact on read-back.
    return sorted(paths)


def _context(files, messages):
    info, rules, job = None, {}, {}
    if "agent.json" in files:
        try:
            bundle = _json(files["agent.json"])
            definition.verify(bundle, allow_trial=True)
            info = {k: bundle[k] for k in ("id", "version", "name", "digest", "status")}
            rules = bundle["graph"]["decisions"]
        except (TypeError, AttributeError, KeyError, ValueError, RecursionError):
            messages.append("Agent 定义无效或摘要不符，未引用其中的规则")
    else:
        messages.append("没有 agent.json，只能查看记录中的判断")
    if "job.json" in files:
        try:
            data = _json(files["job.json"])
            job = {k: data[k][:2000] for k in ("scope", "request", "id") if text(data.get(k))}
            if data.get("agentDigest") and (not info or info["digest"] != data["agentDigest"]):
                messages.append("作业声明的 Agent 版本与目录不一致")
                rules = {}
        except (ValueError, RecursionError):
            messages.append("无法读取本次作业说明")
    return info, job, rules


def _result_fields(decision, rule):
    fields = {}
    for key, spec in rule.get("results", {}).items():
        if key not in decision["outputs"]:
            continue
        value, kind = decision["outputs"][key], spec.get("type") or "string"
        unit = spec.get("unit") or ""
        field = fields[key] = {"label": spec.get("label", key), "unit": unit}
        if value is not None and not values_match(value, kind):
            expected = {"integer": "整数", "number": "数值", "string": "文字", "boolean": "布尔值"}.get(kind, kind)
            field["issue"] = f"判断结果类型不符，{field['label']}应为{expected}" + (f"（{unit}）" if unit else "")
            field["unit"] = ""  # Do not append the definition's unit to an invalid recorded value.
    return fields


def _nodes(rows, files, rules):
    nodes = {row["id"]: row for row in rows if row["type"] != "reference"}
    verify_inputs([r for r in nodes.values() if r["type"] == "fact"], files)
    for d in nodes.values():
        if d["type"] != "decision":
            continue
        rule = rules.get(d["ontology"])
        if rule:
            d["rule"] = {k: rule.get(k, "") for k in ("label", "goal")}
            d["fields"] = _result_fields(d, rule)
        problems = []
        if not rule:
            problems.append("未能核对决策定义")
        if not d["reason"].strip():
            problems.append("没有判断理由")
        if not d["inputs"]:
            problems.append("没有引用任何依据")
        if len(set(d["inputs"])) != len(d["inputs"]):
            problems.append("重复引用同一条依据")
        for key in d["inputs"]:
            if key not in nodes:
                problems.append(f"缺少依据 {key}")
            elif nodes[key]["subject"] != d["subject"]:
                problems.append(f"依据 {key} 的对象与判断不同，需核对范围")
        if problems:
            d["issue"] = " · ".join(problems)
    return nodes


def _chain(key, nodes):
    ordered, issues, visiting, seen = [], [], set(), set()

    def walk(k):
        if k in visiting:
            issues.append("判断之间存在循环引用")
            return
        if k in seen or k not in nodes:
            return
        if len(visiting) >= 40 or len(seen) >= 256:
            raise ValueError("单项判断的引用层级或数量过多")
        seen.add(k)
        visiting.add(k)
        ordered.append(k)
        for child in nodes[k].get("inputs", []):
            walk(child)
        visiting.remove(k)

    walk(key)
    return ordered, issues


def _compare(link, target, nodes):
    d = nodes.get(link["decision"])
    if not d or d["type"] != "decision":
        return "gap", "未找到对应判断"
    key = link["field"]
    if key not in d["outputs"]:
        return "gap", "判断未给出所引用的结果"
    field = d.get("fields", {}).get(key, {})
    v, unit = d["outputs"][key], field.get("unit") or ""
    link.update(expected=v, unit=unit, label=field.get("label") or key)
    ids, problems = _chain(d["id"], nodes)
    link["chain"] = ids
    if problems:
        return "gap", problems[0]
    if target is None:
        return "gap", "成品位置缺失或重名"
    if not d.get("rule"):
        return "gap", "未能核对决策定义"
    if not field:
        return "gap", "决策定义中没有对应的结果字段"
    if field.get("issue"):
        return "review", field["issue"]
    raw = target["text"].strip()
    if v is None:
        if raw and raw not in ("待核", "待确认", "未知", "—"):
            return "conflict", "判断缺值，成品却有具体内容"
        if not d["pending"]:
            return "gap", "未标明判断待核"
    elif unit and not raw.endswith(unit):
        return "review", f"成品单位缺失或与定义不符，应为{unit}"
    elif type(v) in (int, float):
        value = raw.removesuffix(unit).rstrip() if unit else raw
        if re.fullmatch(r"[-+]?\d+(?:\.\d+)?", value):
            if not same_value(value, v):
                return "conflict", "成品值与判断不符"
        else:
            return "review", "文字或单位无法直接对应，请核对"
    elif raw not in (str(v), str(v) + unit, (str(v) + " " + unit).strip()):
        return "review", "文字与结果不能直接对应，请核对"
    for ident in ids:
        if issue := nodes[ident].get("issue"):
            return "gap", issue
    for ident in ids:
        node = nodes[ident]
        if ident != d["id"]:
            for upstream in node.get("fields", {}).values():
                if upstream.get("issue"):
                    return "review", upstream["issue"]
        if issue := node.get("subjectIssue"):
            return "pending", issue
    if any(nodes[ident]["pending"] for ident in ids) or v is None:
        return "pending", "判断或依据待核"
    return "matched", "记录与原值相符"


def _connect(deck, links, nodes):
    targets = defaultdict(list)
    for page in deck["pages"]:
        for item in page["objects"]:
            item["links"] = []
            targets[item["location"]].append(item)
            if item["name"]:
                alias = f"第{page['number']}页/{item['name']}"
                targets[normalize("NFC", alias)].append(item)
    for i, link in enumerate(links):
        items = targets.get(normalize("NFC", link["location"]), ())
        if len(items) == 1:
            link["native"] = items[0]["location"]
            items[0]["links"].append(i)
            link["actual"] = items[0]["text"]
    for link in links:
        item = targets[link["native"]][0] if "native" in link else None
        state, message = _compare(link, item, nodes)
        if item and len(item["links"]) > 1:
            state, message = "gap", "同一成品位置有多条引用，需确认"
        link.update(status=state, message=message)


class _Selected(Mapping):
    """The trace reader visits only the referenced workbook, one at a time."""

    def __init__(self, files):
        self.items_by_name = files

    def __iter__(self):
        return iter(self.items_by_name)

    def __len__(self):
        return len(self.items_by_name)

    def __contains__(self, key):
        return key in self.items_by_name

    def __getitem__(self, key):
        item = self.items_by_name[key]
        return item.read() if isinstance(item, Attachment) else item


def report(files, *, pptx, log=""):
    """Only selected file bytes, never a server directory or a callable tool."""
    pptx, log = relative(pptx), relative(log) if log else ""
    require(pptx.lower().endswith(".pptx") and pptx in files, "请指定一份作业目录中的 PPTX 成品")
    require(not log or (log.lower().endswith(".jsonl") and log in files), "请指定一份观测记录")
    if log and isinstance(files[log], Attachment):
        require(files[log].size <= MAX_LOG, "观测文件请控制在 2 MiB 以内")
    files = _Selected(files)
    raw = files.get(log, b"")
    rows, warnings = _observations(raw, pptx)
    require(set(files) <= {pptx, log, *MATERIALS, *_input_names(rows)}, "只接收选定成品、作业说明、定义、记录及引用的原表")
    deck = trace_ppt.read(files[pptx])
    agent, job, rules = _context(files, warnings)
    nodes = _nodes(rows, files, rules)
    links = [r for r in rows if r["type"] == "reference"]
    if not links:
        warnings.append("没有指向这份 PPT 的引用，无法从成品反推业务判断")
    _connect(deck, links, nodes)
    return {"artifact": pptx, "log": log, "job": job, "agent": agent, "nodes": nodes, "links": links,
            "warnings": warnings, "counts": dict(Counter(r["status"] for r in links)), **deck,
            "digests": {k: v.sha if isinstance(v, Attachment) else digest(v)
                        for k, v in files.items_by_name.items()}}


def directory(root: Path, *, pptx: str, log: str | None = None):
    """Local CLI only. Reject links, including links in intermediate directories."""
    require(root.is_dir() and not root.is_symlink(), "请选取实际作业目录")
    root = root.resolve(strict=True)
    files = {}

    def load(name):
        name = relative(name)
        if name in files:
            return
        path = root
        for part in name.split("/"):
            path = path / part
            require(not path.is_symlink(), "请提供作业目录内的原件，不能使用链接")
        if not path.exists():
            return
        require(path.is_file() and path.resolve().is_relative_to(root), "文件必须在作业目录内")
        files[name] = Attachment.from_path(name, path)

    require(pptx.lower().endswith(".pptx"), "成品须为 PPTX")
    load(pptx)
    for name in MATERIALS:
        load(name)
    if log is None:
        auto = (Path(pptx).parent / "observations.jsonl").as_posix()
        load(auto)
        log = auto if relative(auto) in files else ""
    if log:
        log = relative(log)
        require(log.lower().endswith(".jsonl"), "观测文件须为 JSONL")
        load(log)
        require(log in files, "找不到指定的观测记录")
        require(files[log].size <= MAX_LOG, "观测文件请控制在 2 MiB 以内")
        for name in _input_names(_observations(files[log].read(), relative(pptx))[0]):
            load(name)
    return report(files, pptx=pptx, log=log)
