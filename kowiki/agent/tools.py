"""Bounded, evidence-producing tools. Decisions and query selection belong to the caller."""

from __future__ import annotations

import ast
import operator
import re
from copy import deepcopy
from decimal import ROUND_CEILING, ROUND_FLOOR, Decimal, DecimalException, localcontext
from graphlib import TopologicalSorter

from ..ontology import require
from ..sources import fingerprint
from . import attributes, instances
from .artifacts.scene import ancestors, short
from .citations import _source, query_evidence
from .definition import encode
from .evidence import Inputs, sample, shorten
from .recording import RejectedBatch, compact_queries

_KEY = re.compile(r"[a-z][a-zA-Z0-9_]{0,48}")
_CELL = re.compile(r"(T[1-9]\d*)!([A-Z]{1,3})([1-9]\d{0,8})")
_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_FN = {"max": max, "min": min, "sum": sum}
_MODES = {
    "cell",
    "formula",
    "decision",
    "sql",
    "search",
    "location",
    "skill",
    "catalog",
    "statement",
}


def key(value):
    require(
        isinstance(value, str) and _KEY.fullmatch(value),
        "记录 id 须以小写字母开头，只用英文字母、数字和下划线",
    )
    return value


def references(keys, facts, *, label="记录"):
    require(
        isinstance(keys, list)
        and len(keys) <= 80
        and all(isinstance(k, str) for k in keys),
        f"请填写现有{label} id 列表，最多 80 项",
    )
    unique = list(dict.fromkeys(keys))
    missing = [k[:60] for k in unique if k not in facts]
    require(not missing, f"找不到{label} id " + "、".join(missing[:3]))
    return unique


def substituted_expression(item, facts):
    """Describe a recorded formula using its actual input values, without running it again."""
    def substitute(match):
        name = match.group(0)
        return str(facts[name]["value"]) if name in item["parents"] else name

    return re.sub(r"\b[a-z][a-zA-Z0-9_]*\b", substitute, item["formula"])


def arithmetic(expression, facts, *, catalog=None):
    """Interpret only decimal literals and references. No Python bytecode or field access."""

    def bounded(n):
        require(
            n.is_finite() and abs(n) <= 10**15 and -40 <= n.as_tuple().exponent <= 30,
            "算式结果超出范围",
        )
        return n

    refs = []

    def visit(node):
        if isinstance(node, ast.Name) and node.id in facts:
            r = facts[node.id]
            require(not r.get("pending"), f"{node.id} 尚待核对")
            refs.append(node.id)
            return bounded(Decimal(str(r["value"])))
        if isinstance(node, ast.Constant) and type(node.value) in (int, float):
            return bounded(Decimal(str(node.value)))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
            return -visit(node.operand)
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            return bounded(_OPS[type(node.op)](visit(node.left), visit(node.right)))
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.args
            and not node.keywords
        ):
            fn = node.func.id
            args = [visit(a) for a in node.args]
            if fn in _FN:
                return bounded(_FN[fn](args))
            if fn in ("ceil", "floor") and len(args) == 1:
                return args[0].to_integral_value(
                    rounding=ROUND_CEILING if fn == "ceil" else ROUND_FLOOR
                )
        raise ValueError(
            "算式只允许已有数值记录、十进制常数、四则运算、min、max、sum、ceil 和 floor"
        )

    try:
        node = ast.parse(short(expression, 360), mode="eval")
        require(sum(1 for _ in ast.walk(node)) <= 96, "请分段核算")
        with localcontext() as ctx:
            ctx.prec = 28
            value = visit(node.body)
        require(
            refs,
            "算式至少要引用一项本次输入或推导记录。formula 不接受纯常量。"
            '直接展示已有记录用 {{记录id}}，推导示例 {"id":"total","formula":"qty*2"}，其中 qty 是已有数值 id',
        )
        refs = list(dict.fromkeys(refs))
        if catalog:
            catalog.check_formula(facts, refs, node.body)
        return int(value) if value == int(value) else float(value), refs
    except (
        DecimalException,
        ArithmeticError,
        SyntaxError,
        OverflowError,
        RecursionError,
    ) as exc:
        raise ValueError("算式无效，请核对取值、单位与分母") from exc


class _MissingUpstream(ValueError):
    """A rejected decision, never an instruction to add references automatically."""


class Ledger:
    def __init__(self, files, graph, scope, *, initial=None, capabilities=None, selected=None, catalog=None, wiki=None):
        self.files = files
        self.inputs = Inputs(files, selected=selected)
        self.catalog = catalog
        self.wiki = wiki
        self.visual = {}
        self.instances = None
        self.graph = graph
        self.scope = scope
        self.facts = deepcopy(initial or {})
        # A package requests pins. Only the embedding host supplies implementations.
        self.capabilities = {
            name: spec
            for name, spec in (capabilities or {}).items()
            if name in graph.get("capabilities", {})
            and spec[0] == graph["capabilities"][name]
        }

    def answer_sources(self, refs):
        """Build the receipts from actual records, never from model-supplied labels or formulas."""
        keys = references(refs, self.facts)
        require(len(keys) <= 12, "一次回答最多列出 12 条主要依据")
        result = []
        for name in keys:
            item = self.facts[name]
            require(
                not item.get("staleBy") and not item.get("supersededBy"),
                "请引用当前仍有效的记录",
            )
            formula = item.get("formula", "")
            substituted = substituted_expression(item, self.facts) if formula else ""
            points = []
            seen = set()
            for ref in ancestors(self.facts, [name]):
                for ev in self.facts[ref].get("evidence", []):
                    location = (ev.get("ref"), ev.get("location") or ev.get("address"))
                    if all(location) and location not in seen:
                        seen.add(location)
                        if len(points) < 8:
                            points.append(
                                {"ref": location[0], "location": str(location[1])[:150]}
                            )
            shared = [self.facts[k]["catalog"] for k in ancestors(self.facts, [name])
                      if self.facts[k].get("catalog", {}).get("action") == "read"]
            result.append(
                {
                    **({"catalog": shared} if shared else {}),
                    "id": name,
                    "label": item["label"],
                    "value": str(item.get("value", ""))[:260],
                    **({"valueTruncated": True} if len(str(item.get("value", ""))) > 260 else {}),
                    **({"calculationTruncated": True} if len(substituted) > 460 else {}),
                    **({"queryBasis": item["queryBasis"]} if item.get("queryBasis") else {}),
                    "unit": item.get("unit", ""),
                    "formula": formula,
                    "calculation": substituted[:460],
                    "pending": bool(item.get("pending")),
                    "sources": points,
                    "locationCount": len(seen),
                }
            )
        return result

    def cell(self, addr):
        match = _CELL.fullmatch(short(addr, 24))
        require(match, "请使用 T1!A2 形式的物理地址")
        table, col, row = match.groups()
        item = self.inputs.origin(table, int(row), col)
        require(not isinstance(item["value"], (dict, list)), "请选择单个输入值")
        require(len(str(item["value"])) <= 5000, "单元格过长，请按位置检索")
        return {**item, **_source({"docs": self.files.docs}, item["ref"])}

    def _source_hint(self, ref):
        if not isinstance(ref, str):
            ref = None
        tables = [k for k, info in self.inputs.profile.items() if info["ref"] == ref]
        if not tables and self.inputs.profile and ref not in self.inputs.documents:
            tables = list(self.inputs.profile)
        if tables:
            table = tables[0]
            return (
                f"表格用 cell 或 sql，删除 ref、location。可用表 {', '.join(tables[:12])}。"
                f'示例 {{"id":"sample","sql":"SELECT _row,A FROM {table} LIMIT 1"}}，按实际表和列改写。'
            )
        return "仅用 job.inputs.documents 中列明的 ref 和具体 location，或用 search 检索原文。"

    def _mode(self, task):
        modes = sorted(_MODES.intersection(task))
        if not modes:
            fields = ", ".join(sorted(task))[:100]
            if "value" in task:
                raise ValueError(
                    f"字段 [{fields}] 缺少取值方式。value 只用于 decision，不能复制查询结果。"
                    "有现成记录时直接 draft 用 {{记录id}} 与 refs。需新归纳时用 "
                    '{"id":"note","statement":"文字","why":"依据","refs":["已有记录id"]}。'
                )
            raise ValueError(
                f"字段 [{fields}] 缺少取值方式。ref 只标明文件。"
                + self._source_hint(task.get("ref"))
            )
        require(
            len(modes) == 1,
            f"取值字段 {', '.join(modes)} 冲突。每条只保留一个取值字段，其他项拆成独立记录并用 refs 引用。",
        )
        mode = modes[0]
        if mode in ("location", "search"):
            ref = task.get("ref")
            if mode == "location" and str(task["location"]).startswith("visual:"):
                require(isinstance(ref, str) and self.visual.get((ref, task["location"]), {}).get("state") == "read",
                        "先按已授权的实际图片编号完成判读，不能引用不存在的图像观察")
                return "visual"
            if not self.inputs.documents or (
                (mode == "location" or ref is not None)
                and (not isinstance(ref, str) or ref not in self.inputs.documents)
            ):
                raise ValueError(f"{mode} 与 ref 不匹配。" + self._source_hint(ref))
        return mode

    def _upstream_hint(self, record, decision, missing, facts, scope):
        # Only traverse the missing branch. A previous result in the same scope
        # is a candidate for review, not proof that it applies to this decision.
        candidates = {}
        for name, fact in facts.items():
            if (
                fact.get("kind") == "decision"
                and fact.get("scope") == scope
                and not any(fact.get(k) for k in ("pending", "staleBy", "supersededBy"))
            ):
                status = "已存" if name in self.facts else "同批未保存"
                candidates.setdefault(fact["object"], []).append(f"{status} {name}")
        graph = self.graph["decisions"]
        dependencies = {}
        remaining = list(missing)
        while remaining:
            key = remaining.pop()
            if key in dependencies:
                continue
            parents = [] if key in candidates else graph[key].get("depends", [])
            dependencies[key] = parents
            remaining.extend(parents)
        steps = []
        for key in TopologicalSorter(dependencies).static_order():
            options = candidates.get(key, [])
            hint = "、".join(options[:3]) or "需据实判断"
            steps.append(f"{key}（{hint}）")
        return (
            f"决策 {decision} 的记录 {record} 需要先引用上游判断。"
            "核对同范围候选是否适用，勿推测。保留原依据，refs 填上游记录 id。"
            "可修正后整批重提，上游在前。准备顺序 " + " → ".join(steps)
        )

    def make(self, task, facts):
        k = key(task["id"])
        require(k not in facts, f"{k} 已使用，修正时请另起一个 id")
        mode = self._mode(task)
        if "wikiRefs" in task:
            require(self.wiki and mode in ("decision", "statement"), "知识条款只能用于判断，不是现场取值")
        label = short(task.get("label", k), 92)
        scope = short(task.get("scope", self.scope), 120)
        row = {
            "label": label,
            "scope": scope,
            "value": None,
            "unit": short(task.get("unit", ""), 32, empty=True),
            "parents": [],
            "evidence": [],
            "object": None,
            "verified": False,
            "pending": False,
            "kind": "mapping",
        }
        visible = {}
        scalar = mode in ("cell", "formula", "skill")
        if mode == "cell":
            raw = self.cell(task[mode])
            row.update(
                label=task.get("label") or str(raw.get("header") or k)[:92],
                value=raw["value"],
                kind="input",
                evidence=[raw],
                verified=raw["value"] is not None,
                pending=raw["value"] is None,
                logic="读取 " + raw["location"],
            )
            visible["address"] = raw["location"]
            table = task["cell"].strip().split("!")[0]
            if "structure" in self.inputs.profile[table]:
                visible["sourceHeader"] = shorten(raw["header"])
            if "cellState" in raw:
                row["cellState"] = visible["cellState"] = raw["cellState"]
        elif mode == "visual":
            ref, loc = task["ref"], task["location"]
            view = self.visual[ref, loc]
            ev = {**_source({"docs": self.files.docs}, ref), "location": loc,
                  "original": view["where"], "image": view["image"], "value": view["observation"],
                  "uncertain": view["uncertain"], "kind": "visual-input", "resultSha": fingerprint(view)}
            row.update(kind="input", value=view["observation"], evidence=[ev], pending=True,
                       logic="图像判读，需人工复核 " + view["where"])
            visible.update(reviewRequired=True, uncertain=view["uncertain"])
        elif mode in ("sql", "search", "location"):
            query = {
                k: v
                for k, v in task.items()
                if k in ("sql", "search", "location", "ref", "offset")
            }
            query.update(id=k, purpose=label)
            result = self.inputs.run([query], limit=40, full=mode == "sql")[k]
            if "error" in result:
                error = str(result["error"])
                if mode == "sql" and "no such table" in error:
                    error += "。请核对已打开的表号。超出 SQL 列数限制的表可用 cell 按原位置读取。"
                elif mode == "sql" and "no such" in error:
                    error += "。只用 job.inputs.tables 中该表 columns 列出的真实列字母，先查原行。"
                if mode == "sql" and "syntax error" in error:
                    error += '。列字母可能是 SQL 关键字，使用双引号包住每个列字母，例如 t."AS"。'
                raise ValueError(error)
            oversized = len(encode(result).encode()) >= 64000
            citations = list(
                query_evidence({"docs": self.files.docs}, self.inputs, result)
            )
            rows = result["rows"]
            scalar = result["complete"] and len(rows) == 1 and len(rows[0]) == 1
            require(not oversized or (mode == "sql" and rows and not scalar),
                    "单值或查询内容过长，请缩小选区或分段读取")
            val = (
                rows[0][0]
                if scalar
                else f"{len(rows)} 行" + ("" if result["complete"] else "（截取）")
            )
            row.update(
                value=val,
                evidence=citations,
                logic=result["sql"] or encode(query),
                verified=bool(citations and result["complete"] and rows and val is not None),
                pending=not rows or val is None,
                queryId=k,
                complete=result["complete"],
            )
            if mode == "sql":
                # Reading a table is not evidence of a source column. Row counts remain
                # usable. Even a column read can be a predicate, not a projected value.
                row["queryTables"] = len(self.inputs.tables)
                columns = {}
                for table, name in result["reads"]:
                    columns.setdefault(table, []).append(name)
                fields = any(self.inputs.read_columns(table, names) for table, names in columns.items())
                row["queryBasis"] = visible["queryBasis"] = "columnsRead" if fields else "rowSet"
                row["verified"] = row["verified"] and fields
            if rows and not scalar and (preview := sample(result)):
                row["sample"] = preview
            if oversized:
                visible.update(row["sample"], complete=result["complete"], previewOnly=True,
                               next={"tool": "inspect", "record": k, "offset": 0})
            else:
                visible.update({q: result[q] for q in ("columns", "rows", "complete", "next") if q in result})
        elif mode == "formula":
            val, refs = arithmetic(task[mode], facts, catalog=self.catalog)
            row.update(
                value=val,
                parents=refs,
                logic=task[mode],
                verified=all(facts[n]["verified"] for n in refs),
                formula=task[mode],
            )
        elif mode == "catalog":
            require(self.catalog, "本次作业未授权共享目录")
            require(task.keys() <= {"id", "catalog", "refs", "field", "targets", "label", "scope", "unit", "why"},
                    "目录取值只接受本行匹配记录和属性，不能指定数值或配置条件")
            refs = references(task.get("refs"), facts)
            require(task["refs"] == refs and not task.get("targets") and not task.get("unit"),
                    "目录引用须唯一，属性的范围和单位由匹配结果确定")
            row.update(self.catalog.resolve(self, facts, k, task[mode], refs, task.get("field")))
            scalar = task[mode] == "read"
            visible["subject"] = row["catalog"]["subject"]
            visible.update(self.catalog.applicability(row["catalog"]))
        elif mode == "skill":
            name = short(task["skill"], 100)
            require(name in self.capabilities, "宿主没有授权该版本的只读工具")
            refs = references(task.get("refs"), facts)
            require(
                refs and all(not facts[n]["pending"] for n in refs), "工具参数尚未核实"
            )
            pin, invoke = self.capabilities[name]
            result = invoke({n: deepcopy(facts[n]["value"]) for n in refs})
            require(
                type(result) in (str, int, float) and len(encode(result)) <= 3600,
                "只读工具需返回有限的标量结果",
            )
            row.update(
                value=result,
                parents=refs,
                logic=name,
                toolPin=deepcopy(pin),
                resultHash=fingerprint([name, pin, refs, result]),
            )
        else:
            refs = references(task.get("refs", []), facts)
            logic = short(task["why"], 1200)
            state = task.get("state", "proposal")
            require(
                state in ("proposal", "pending", "outside"),
                "判断状态只能为 proposal、pending 或 outside",
            )
            if mode == "decision" and "value" not in task:
                # A structured answer can stand on its own. Render the exact
                # values without converting an unknown into a business conclusion.
                definition = self.graph["decisions"].get(task["decision"])
                require(definition, "请引用当前定义的决策 id")
                values = instances.result_fields(definition, task["decision"], task.get("results", {}))
                require(any(v is not None for v in values.values()),
                        "请用 value 说明判断或缺口，或用 results 提交有依据的结果字段")
                entries = []
                for name, result in values.items():
                    label_text = definition["results"][name].get("label") or name
                    text = "待核" if result is None else encode(result) if type(result) is bool else str(result)
                    entries.append(f"{label_text} {text}")
                require(len("，".join(entries)) <= 1800, "结果较长，请补充简明的 value 作为结论")
                value = short("，".join(entries), 1800)
                if None in values.values() and state == "proposal":
                    state = "pending"
            else:
                value = short(task["value"] if mode == "decision" else task["statement"], 1800)
            require(
                refs or state in ("pending", "outside"),
                "没有证据时必须标明待核及影响。refs 要指向成功保存或同批前面的记录 id。"
                '先用来源工具取证，确实无法核实时写 state:"pending" 并说明影响。',
            )
            unresolved = state != "proposal" or any(
                facts[n].get("pending") for n in refs
            )
            row.update(
                kind="proposal",
                parents=refs,
                value=value,
                logic=logic,
                origin="model",
                pending=unresolved,
                claim="pending" if unresolved else "proposal",
            )
            if unresolved:
                # Keep the pre-propagation state. Never infer it from a chain of pending parents.
                row["localState"] = state
            if mode == "decision":
                ref = short(task["decision"], 180)
                decision = self.graph["decisions"].get(ref)
                require(decision, "决策必须引用当前版本中的完整 id")
                upstream = {facts[t]["judgment"]["decision"] for t in ancestors(facts, refs)
                            if facts[t].get("judgment")}
                missing = [d for d in decision.get("depends", []) if d not in upstream]
                if missing and not unresolved:
                    raise _MissingUpstream(
                        self._upstream_hint(k, ref, missing, facts, scope)
                    )
                evidence = [
                    ev
                    for t in ancestors(facts, refs)
                    for ev in facts[t]["evidence"]
                    if "address" in ev
                ]
                title = decision["label"]
                available = {f["id"]: f for f in decision.get("functions", [])}
                cited = references(task.get("functions", []), available, label="规则")
                covers = references(
                    task.get("covers", []),
                    self.graph.get("requirements", {}),
                    label="交付要求",
                )
                effect = short(task.get("effect", value), 1800)
                row.update(
                    kind="decision",
                    label=task.get("label") or title,
                    object=ref,
                    judgment={
                        "decision": ref,
                        "title": title,
                        "entity": scope,
                        **({"targets": instances.targets(self.instances, task["targets"])}
                           if "targets" in task else {}),
                        **({"results": instances.result_fields(decision, ref, task["results"])}
                           if "results" in task else {}),
                        **({"applicability": "outside"} if state == "outside" else {}),
                        "status": "unknown" if unresolved else "conditional",
                        "outcome": value,
                        "premises": logic,
                        "effect": effect,
                        "approved": False,
                        "parents": refs,
                        "checks": [],
                        "cells": evidence[:50],
                        "queries": [],
                        "functions": cited,
                        "covers": covers,
                        "inputs": list(decision.get("inputs", [])),
                        "outputs": list(decision.get("outputs", [])),
                        "methodRefs": [
                            {
                                "key": available[n]["sourceRef"],
                                "version": available[n]["version"],
                            }
                            for n in cited
                            if available[n].get("sourceRef")
                        ],
                    },
                )
        if self.wiki and mode in ("decision", "statement"):
            self.wiki.record(k, row, facts, self.instances, task)
        if "field" in task:
            require(not self.catalog or task["field"] not in self.catalog.fields or mode == "catalog",
                    "已声明的共享属性只能通过目录匹配和读取取得")
            require(scalar and mode in ("cell", "sql", "formula", "skill", "catalog"),
                    "只有单元格、完整的单值查询、计算或工具结果可以绑定对象属性")
            require(mode != "cell" or not re.fullmatch(r"[A-Z]+1", row["evidence"][0]["address"]),
                    "表头不能作为对象属性的取值")
            if "targets" in task and task["targets"] != []:
                attributes.target(self.instances, task, row, facts)
                visible["instance"] = row["instance"]
            instances.bind_field(self.graph, task["field"], row)
            visible["field"] = task["field"]
        elif "targets" in task:
            require(mode == "decision", "只有决策或绑定属性的取值可以指定 targets")
        require(len(ancestors(facts, row["parents"])) <= 240, "血缘过长，请汇总或分组")
        require(len(encode(row).encode()) < 100000, "记录过大，请分组")
        facts[k] = row
        return {
            "id": k,
            "value": row["value"],
            "label": row["label"],
            "unit": row["unit"],
            "pending": row["pending"],
            **visible,
        }

    def record(self, tasks, *, check_targets=False):
        require(
            isinstance(tasks, list)
            and 1 <= len(tasks) <= 64
            and len(self.facts) + len(tasks) <= 2000,
            "每次请提交 1 至 64 条记录，项目上限 2000 条",
        )
        # Report conflicting shapes together, before any query or host tool runs.
        modes, errors = [], {}
        seen = set()
        for i, task in enumerate(tasks, 1):
            require(isinstance(task, dict), "每条记录需使用对象")
            reason = "record_shape"
            try:
                modes.append(self._mode(task))
                k = key(task["id"])
                reason = "duplicate_id"
                require(k not in self.facts and k not in seen, f"{k} 已使用，修正时请另起一个 id")
                seen.add(k)
                if check_targets and ("decision" in task or "field" in task):
                    reason = "index_required"
                    require(self.instances, "先调用 instances 核对标识、属性和来源，再登记逐项取值或判断")
                    reason = "invalid_targets"
                    require("targets" in task,
                            "请明确 targets。逐项或分组判断使用 E 或 G 编号，仅项目级判断或取值可明确填写空数组")
                if "targets" in task and ("field" in task or modes[-1] == "decision"):
                    reason = "invalid_targets"
                    instances.targets(self.instances, task["targets"])
                if modes[-1] == "decision":
                    reason = "record_shape"
                    decision = self.graph["decisions"].get(task["decision"])
                    require(decision, "决策必须引用当前版本中的完整 id")
                    if "results" in task:
                        instances.result_fields(decision, task["decision"], task["results"])
            except (KeyError, TypeError, ValueError) as exc:
                detail = str(exc) if isinstance(exc, ValueError) else "请核对 id 和参数类型"
                errors.setdefault((reason, detail), []).append(i)
        if errors:
            details = " ".join(
                f"第 {','.join(map(str, indices))} 条 {reason}"
                for (_, reason), indices in list(errors.items())[:3]
            )
            issues = sorted(i for positions in errors.values() for i in positions)
            reason = next(iter(errors))[0]
            raise RejectedBatch(reason, issues, "整批未采用，新增 0 条。" + details[:420])
        proposed = dict(self.facts)
        result = []
        for i, (task, mode) in enumerate(zip(tasks, modes, strict=True), 1):
            try:
                result.append(self.make(task, proposed))
            except _MissingUpstream as exc:
                raise RejectedBatch(
                    "missing_upstream", [i], f"整批未采用，新增 0 条。第 {i} 条 {str(exc)[:420]}"
                ) from exc
            except (KeyError, TypeError, AttributeError, IndexError, ValueError) as exc:
                raise RejectedBatch(
                    "record_value", [i], f"整批未采用，新增 0 条。第 {i} 条 {mode} 记录有误，{str(exc)[:300]}"
                ) from exc
        compact_queries(result, proposed)
        self.facts = proposed
        return result
