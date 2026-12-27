"""Freeze literal outcome slots before any rule or expert answer is compared to them."""

from __future__ import annotations

import math
import re
from decimal import Decimal

from ...ontology import require, text

OBSERVE = """下面是获准学习的历史输入和成品，以原始身份一对一关联。行顺序没有含义，实体标识已移除。
从成品 y 的重复位置确定要复算的结果列。只取列名和原样读法，不推断规则，不猜动机。必须覆盖全部主要数值结果及随之变化的处置类别或结论状态。略去自由解释、身份、备注和仅描述缺口的文本。
y 的第一列为 1。name 为通用业务短名，去掉本项目专名、实例和数值。prefix、suffix 按这一列每行共有的文字逐字填写，无则填空串，不能截去数值或改写类别。unknown 仅列原件明确标识未给定的非数字占位词，逐字填写去掉前后缀后的词形。类别值中法律效力、事实与条件的状态词均保留，不当作 unknown。
number 为数字，text 为短类别。有效值须能从每个位置原样读出，缺口保留 null，不能将未知视为零。
只返回 {"targets":[{"slot":1,"name":"通用结果名","type":"number","prefix":"","suffix":"","unknown":[]}]}。
如果各行并非一组同构任务、没有可复算的数值、位置不能可靠解释、属于身份/编号或仅凭可见列取不到关键量，返回 {"pending":"说明具体原因"}。"""


def plain(name):
    return (
        text(name)
        and len(name) <= 42
        and name.strip() == name
        and name.isprintable()
        and not any(t in name for t in "\n$<>[]{}=")
    )


def numeric(v):
    return (type(v) is int and abs(v) < 10**15) or (type(v) is float and math.isfinite(v) and abs(v) < 10**15)


def as_number(v):
    if numeric(v):
        return v
    if not isinstance(v, str) or len(v) > 32 or not re.fullmatch(r"-?(?:0|[1-9][0-9]*)(?:[.][0-9]+)?", v):
        return None
    x = Decimal(v)
    if abs(x) >= 10**15:
        return None
    f = float(x)
    return int(x) if x == int(x) else (f if Decimal(str(f)) == x else None)


def pending(obj):
    return type(obj) is dict and set(obj) == {"pending"} and text(obj["pending"]) and len(obj["pending"]) <= 480


def observed(panel, proposal):
    require(
        type(proposal) is dict
        and set(proposal) == {"targets"}
        and type(proposal["targets"]) is list
        and 0 < len(proposal["targets"]) <= 16,
        "请选择能逐项复核的结果列",
    )
    inputs = panel["shape"]["inputs"]
    rows = panel["rows"]
    require(len({len(r["y"]) for r in rows}) == 1, "成品列数不一致，不能省略缺口或按较短行截断")
    slots, types, numbers = set(), {}, set()
    observations = [{} for _ in rows]
    for target in proposal["targets"]:
        require(
            type(target) is dict and set(target) == {"name", "type", "slot", "prefix", "suffix", "unknown"},
            "请核对列名、位置、类型、前后缀及未知标记",
        )
        name, kind, slot = target["name"], target["type"], target["slot"]
        prefix, suffix, missing = target["prefix"], target["suffix"], target["unknown"]
        require(
            plain(name)
            and name not in types
            and name not in inputs
            and name != panel["shape"]["key"]
            and kind in ("number", "text")
            and type(slot) is int
            and slot not in slots
            and slot >= 1
            and all(slot <= len(row["y"]) for row in rows),
            "结果列名称须独立，位置须存在且唯一",
        )
        for frag in (prefix, suffix):
            require(
                isinstance(frag, str) and len(frag) <= 32 and not re.search(r"[0-9+−.\-]", frag),
                "前后缀不得截去数字或符号",
            )
        require(
            type(missing) is list
            and len(missing) <= 4
            and all(text(t) and len(t) <= 16 and not any(c.isdigit() for c in t) for t in missing)
            and (kind == "number" or not missing),
            "只有数值列支持空缺占位词，数字和类别不得丢弃",
        )
        seen = set()
        for row, item in zip(rows, observations, strict=True):
            val = row["y"][slot - 1]
            if val is not None:
                raw = str(val).strip()
                require(raw.startswith(prefix) and raw.endswith(suffix), f"第 {slot} 列前后缀不匹配")
                val = raw[len(prefix) : len(raw) - len(suffix)].strip()
                require(text(val), "截取后为空，请检查位置")
                if val in missing:
                    seen.add(val)
                    val = None
                elif kind == "number":
                    val = as_number(val)
                    require(val is not None, f"第 {slot} 列存在无法直接读取的数字")
                else:
                    require(plain(val) and not re.search(r"\d", val), "类别应为不含实例数量的短语")
            item[name] = val
        values = {r[name] for r in observations if r[name] is not None}
        require(seen == set(missing) and values, "未识别到指定的缺值或有效结果")
        if kind == "text":
            require(len(values) <= 12 and len(values) < len(observations), "文本未呈现重复的处置类别")
        elif len(values) > 1:
            numbers.add(slot)
        slots.add(slot)
        types[name] = kind
    require(numbers, "没有随输入变化的数值结果")
    # A model cannot silently make the history fit by dropping an entire
    # changing numeric column. Also catches repeated prefix+quantity text.
    for index, column in enumerate(zip(*(r["y"] for r in rows), strict=True), 1):
        if index in slots:
            continue
        matches = [
            re.fullmatch(r"([^0-9]*?)(-?[0-9]+(?:[.][0-9]+)?)([^0-9]*)", str(v))
            for v in column
            if v is not None
        ]
        seen = [m.groups() for m in matches if m]
        if len({n for _, n, _ in seen}) > 1 and len({(a, b) for a, _, b in seen}) == 1:
            require(False, f"原件第 {index} 列有多个变化的数值，请覆盖或说明为何需待核")
    return types, observations


def examples(panel, proposal):
    outputs, actual = observed(panel, proposal)
    rows, types = panel["rows"], {}
    for i, k in enumerate(panel["shape"]["inputs"]):
        require(plain(k), "请检查输入列名")
        vals = [r["x"][i] for r in rows if r["x"][i] is not None]
        types[k] = (
            "number"
            if vals and all(as_number(v) is not None for v in vals)
            else "text"
            if vals
            and len(set(vals)) <= 12
            and len(set(vals)) < len(rows)
            and all(plain(v) and len(v) <= 32 for v in vals)
            else "unavailable"
        )
    data = [
        {
            "x": {
                k: as_number(v) if types[k] == "number" else v
                for k, v in zip(types, r["x"], strict=True)
                if types[k] != "unavailable"
            },
            "y": a,
            "context": r["y"],
        }
        for r, a in zip(rows, actual, strict=True)
    ]
    return {
        "inputs": {k: v for k, v in types.items() if v != "unavailable"},
        "outputs": outputs,
        "records": data,
    }


def select(session, panel):
    def check(obj):
        if not pending(obj):
            examples(panel, obj)

    return session.call(
        "record-targets", OBSERVE, {"shape": panel["shape"], "rows": panel["rows"]}, check=check
    )
