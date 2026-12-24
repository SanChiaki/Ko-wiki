"""Extract attributable observations before replay. No access to decision logic or predictions."""

from __future__ import annotations

import re
from decimal import Decimal

from ..ontology import require, text, values_match
from ..sources import compact

INSTRUCTION = """
你只负责从历史成品逐例取证。没有本次试答、决策规则或标准答案。不要自行设计用例、补缺失值、反推算法或判分。
从 history 找出与指定决策及输出属性直接相关的实际案例，逐页查小表、同类场景及例外，保留标题相似但结果不同的案例。
只输出 {"cases":[{"source":"history 中原址键","title":"只说明前提的单行场景原题","block":"包含业务对象、总量和结果的连续表行原文",
"expected":{"O1":{"value":单值,"quote":"可单独定位该值和含义的短引"}},"constraints":[
{"op":"sum","terms":["O1","O2"],"value":独立列出的总量,"quote":"块内单独明示的总量原文","why":"同一范围可以相加的理由"}]}],
"gaps":["未能核验的范围、例外或歧义"]}。
title 必须逐字复制单独一行，不得带答案、判断、处理方式、总量或汇总值。没有安全的标题就跳过并解释。
block 逐字引用同一主体的连续原文，不要改写，可保留换行，不能拼接相邻不同对象。引用和数字间空格可以忽略。
expected 只放输出编号明确对应的实际结果。单项 quote 必须来自 block，只有一个数字，带分类名，如“7 合格”。
没有写出的数值包括零都不要填。分类结论只有在出现独立且唯一的明确用词时才记录，字符串的 quote 必须与 value 一致。
若状态只是多选表头、合计的列名或各分项的名称，保留在 block 中，不作为另一个独立结论打分。
不要把多选、暂定、上限、单位不明或其他字段作为结果。
有独立总量及处置分项时，expected 优先摘取各处置分项，独立总量仅作 sum 的基准，不再列入 expected。
同一数字不得重复作为两个字段的预期。保留明确给出的单项，不要根据差额推断另一项或中间量。
constraints 只支持两类独立约束。不从细项相加求出总量，不以输出本身、经验或假设作约束。
1. sum 要求所有互斥、同单位分项之和等于同一范围的独立明示总数。quote 必须含总数，不可复用细项数值，
保留总数前的名称或状态及原始分隔，即使部分细项在该页未明写，也要列出完整的 terms。不能只取其中一部分。
2. atMost 或 atLeast 仅限原文明示“最多/不得超过/至少/不低于”之类的硬上限或下限，一个字段。
项目要求、已核实供给、产品资料有独立明文时，允许引用 limits 中原址键作为 source。仅限同一主体、同一场景、
同一计量单位且明确适用的条款。合计可引用明确的需求总量，上限可引用已核实的可用量，不能拿现有量代替可用量。
不能引用另一个实例或用数量相近的其他对象凑数。无法独立证明的供给、需求或资格条件要在 gaps 标为待核。
两者都必须在 quote 中明确出现独立的数值。无把握 constraints 填 []。没有可引用的历史结果和约束时 cases 留空。
每个历史范围最多一个案例，最多 24 个案例。不能按项目做平均或合成不存在的条件。"""

_NUMBER = re.compile(r"[+-]?(?:\d+(?:,\d{3})*(?:\.\d+)?|\.\d+)(?:[eE][+-]?\d+)?(?:[ \t]*[%％])?")
_HEADING = re.compile(r"^\s*(?:\d+(?:[-.]\d+)+[.、]?|\d+[.、])\s+")
_BOUND = {
    "atMost": re.compile(r"(?:不(?:得)?(?:超过|高于|大于)|最多|至多|上限|≤|<=|最大值|(?:确认|核实|核验)可用|at most|max(?:imum)?\b)", re.IGNORECASE),
    "atLeast": re.compile(r"(?:不(?:得)?(?:少于|低于|小于)|最少|至少|下限|≥|>=|最小值|at least|min(?:imum)?\b)", re.IGNORECASE),
}
_TOTAL = re.compile(r"总需求|需求总量|目标总量|合计需要|total demand|required total", re.IGNORECASE)
_UNCONFIRMED = re.compile(r"(?:未(?:经|能|曾)?|待|尚待|暂未|无法|不能|没有|不|并非|不是|预计|假设|暂定|拟|not|unverified)$",
                          re.IGNORECASE)


def limit_text(raw):
    """A column of observations is not a bound. Pass only explicit input clauses."""
    return _NUMBER.search(raw) and (_TOTAL.search(raw) or any(v.search(raw) for v in _BOUND.values()))


def _excerpt(raw, quote, limit):
    """Return the actual source span. Never accept a substring of a different number."""
    require(text(quote) and len(quote) <= limit, "缺少或超长的引用")
    token = compact(quote)
    offsets = [i for i, ch in enumerate(raw) if not ch.isspace()]
    source = compact(raw)
    pos = source.find(token)
    while pos >= 0:
        start, end = offsets[pos], offsets[pos + len(token) - 1] + 1
        if not any((m.start() < start < m.end() or m.start() < end < m.end()) for m in _NUMBER.finditer(raw)):
            return raw[start:end], start, end
        pos = source.find(token, pos + 1)
    raise ValueError("找不到完整连续引文或数字被截断 " + token[:62])


def _numeric(raw, value):
    require(values_match(value, "number"), "约束值须为有限数字")
    nums = _NUMBER.findall(raw)
    require(len(nums) == 1 and not re.search(r"[%％,eE]", nums[0])
            and Decimal(nums[0]) == Decimal(str(value)),
            f"引文须明确且只含该单值 {str(value)[:32]}，不得换算或推导")


def _expected(fields, block, items, totals):
    require(isinstance(items, dict) and items.keys() <= fields.keys(), "结果只接受清单中的输出编号")
    amounts = [_excerpt(block, row["quote"], 140)[1:] for key, row in items.items()
               if fields[key]["type"] in ("integer", "number")]
    result, spans, labels = {}, [], []
    for key, row in items.items():
        value, kind = row["value"], fields[key]["type"]
        require(values_match(value, kind), f"请核对 {key} 的类型")
        raw, start, end = _excerpt(block, row["quote"], 140)
        if kind in ("integer", "number"):
            _numeric(raw, value)
            require(re.search(r"[a-zA-Z\u3400-\u9fff]", raw), "细项须保留业务名称或分类，不单取数字")
        elif kind == "string":
            # A label of a total or amount is context, not a second observed result.
            # This never relaxes the checks on a number, a bound, or a fabricated category.
            total = any(a <= start and end <= b for a, b in totals)
            if total or any(a <= start and end <= b for a, b in amounts):
                require(compact(value) in compact(raw), f"{key} 引文中没有这个分类")
                labels.append({"key": key, "quote": raw, **({} if total else {"part": True})})
                continue
            require(compact(value) == compact(raw), f"{key} 分类须为明确单值且引文与值完全一致，否则只保留在 block")
        else:
            require(compact(raw).lower() == str(value).lower(), "布尔值须有明示的 true/false")
        require(all(end <= a or start >= b for a, b in spans), "同一结果不能作多个细项")
        result[key] = {"value": value, "quote": raw}
        spans.append((start, end))
    return result, spans, labels


def _constraint(row, fields, source, block, limits, spans):
    op = row["op"]
    terms = row["terms"]
    require(op in ("sum", *_BOUND) and isinstance(terms, list) and len(terms) == len(set(terms))
            and all(k in fields and fields[k]["type"] in ("number", "integer") for k in terms),
            "约束只能使用不重复的数值字段")
    units = {fields[k]["unit"] for k in terms}
    require(len(units) == 1 and all(text(unit) for unit in units), "约束各项须有明确且一致的计量单位")
    origin = row.get("source") or source
    require(origin == source or origin in limits, "约束不能借用其他案例或要素清单")
    context = block if origin == source else limits[origin]
    raw, start, end = _excerpt(context, row["quote"], 160)
    _numeric(raw, row["value"])
    if origin == source:
        require(all(end <= a or start >= b for a, b in spans), "结果本身不能作为约束基准")
    marker = (_TOTAL if op == "sum" else _BOUND[op]).search(raw)
    if marker:
        # A shortened quote cannot turn "尚未核实可用" into a verified supply cap.
        prefix = context[max(0, start - 16):start + marker.start()]
        require(not _UNCONFIRMED.search(compact(prefix)), "尚未确认或假设的数值不能作为客观约束")
    if op == "sum":
        require(origin == source or marker, "外部总量须明确说明目标需求")
        require(len(terms) >= 2 and row["value"] >= 0 and re.search(r"[a-zA-Z\u3400-\u9fff]", raw),
                "总数须单独列明且至少两项，请引用总数前的名称或分类")
    else:
        require(len(terms) == 1 and marker, "请提供明确的单项上下限原文")
    require(text(row["why"]) and len(row["why"]) <= 340, "请说明同一单位、范围及适用理由")
    return {"op": op, "terms": terms, "value": row["value"], "why": row["why"],
            "source": origin, "quote": raw}


def parse(reply, history, limits, fields):
    rows = reply["cases"]
    require(isinstance(rows, list) and len(rows) <= 24, "请控制在 24 项以内")
    gaps = reply["gaps"]
    require(isinstance(gaps, list) and len(gaps) <= 64 and all(text(v) and len(v) <= 500 for v in gaps),
            "请简要说明未覆盖项")
    seen, cases = set(), []
    for row in rows:
        source = row["source"]
        require(source in history, "请引用历史成品可见原址")
        body = history[source]
        title = next((line.strip() for line in body.splitlines() if compact(line) == compact(row["title"])), "")
        require(text(title) and 3 <= len(title) <= 140 and (source, title) not in seen,
                f"{source} 请核对独立且无重复的原题")
        seen.add((source, title))
        block, _, _ = _excerpt(body, row["block"], 640)
        condition = _HEADING.sub("", title).strip()
        require(len(condition) >= 3 and compact(condition) not in compact(block)
                and compact(block) not in compact(condition), "条件须与答案区分开")
        entries = row["constraints"]
        require(isinstance(entries, list) and len(entries) <= 16, "每项约束最多 16 条")
        totals = [_excerpt(block, rule["quote"], 160)[1:] for rule in entries
                  if rule["op"] == "sum" and (rule.get("source") or source) == source]
        expected, spans, labels = _expected(fields, block, row["expected"], totals)
        constraints = [_constraint(rule, fields, source, block, limits, spans) for rule in entries]
        require(expected or constraints, "无证据的案例请记入 gaps")
        require(all(compact(v["quote"]) not in compact(condition) for v in [*expected.values(), *constraints, *labels]),
                "题目泄漏历史答案或约束，请跳过")
        require(len({(c["op"], tuple(sorted(c["terms"]))) for c in constraints}) == len(constraints),
                "请勿对同一要求重复计数")
        cases.append({"source": source, "title": title, "condition": condition, "block": block,
                      "expected": expected, "constraints": constraints, "contextOnly": labels})
    return cases, gaps
