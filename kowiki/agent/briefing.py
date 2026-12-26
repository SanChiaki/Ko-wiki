"""Deliverable preferences travel with the version, observations stay in the run.

A style-only upload may supply typography and a palette. Its text, titles, notes,
file name, pictures, speaker metadata and example numbers are never model inputs.
Learning examples and the developer's chosen delivery units have separate roles.
"""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require, text
from ..sources import fingerprint
from .artifacts import units
from .artifacts.formats import FORMATS, formats

STYLE_KEYS = ("palette", "font", "titlePt", "layout")


def style_only(sample):
    return {k: deepcopy(sample[k]) for k in STYLE_KEYS if sample.get(k)}


def options(contract, *, request="", sample=None, required=()):
    goals = {
        k: contract[k]
        for k in ("users", "criteria", "boundary", "expression")
        if contract.get(k)
    }
    result = {"requirements": goals} if goals else {}
    requested = formats([*formats(contract.get("formats", [])), *formats(required)])
    if templates := units.selected(contract.get("units", [])):
        result["units"] = templates
        requested = formats([*requested, "pptx"])
    if requested:
        result["formats"] = requested
    if request:
        require(text(request) and len(request) <= 1600, "本次交付说明须在 1600 字内")
        result["request"] = request.strip()
    if sample:
        result["reference"] = {
            "source": sample["source"],
            "style": style_only(sample["style"]),
        }
        if sample.get("guard"):
            result["reference"]["guard"] = sample["guard"]
    return result


def direction(preferences):
    """The model sees only the instruction and safe style, not the attachment or its hash."""
    data = {k: v for k, v in preferences.items() if k != "reference"}
    if data.get("units"):
        data["unitGuide"] = (
            "units 是开发者确认过的交付说明。按本次输入确定实例并核对范围。"
            "同一实例的 parts 应在同一页，box 是左、上、宽、高占整页的百分数。"
            "anchors 为短标题，columns 为表头顺序，subjects 为首列应有项目。斜杠分隔同义写法。"
            "filled 为每一数据行都要填写的列，uniqueBy 中这些列的值合起来要能唯一识别一行。"
            "图表使用同一批结果，条件不明须标为待核。做不到的要求列为缺口，不得用说明文字代替图表。"
            "conditional 为真的区域只在 show 中的条件成立时交付，条件是否成立需要明确依据。"
            "示意图的 anchors 通常是多个分图标题。singleDiagram 为真时，它们是同一幅图中的标注。"
        )
    if "reference" in preferences:
        data["style"] = style_only(preferences["reference"]["style"])
    return data


def describe(s, plan, preferences):
    displayed = formats(plan.get("formats") or ["pptx"])
    required = preferences.get("formats", [])
    selected = required or displayed
    return {
        "formats": selected,
        "basis": "requested" if required else "proposed",
        "goal": s.goal,
        "instruction": preferences.get("request", ""),
        "criteria": preferences.get("requirements", {}),
        **(
            {"units": units.selected(preferences["units"])}
            if preferences.get("units")
            else {}
        ),
        "style": {
            k: v for k, v in preferences.get("reference", {}).items() if k != "guard"
        },
        "scope": plan.get("boundary", ""),
        "revision": fingerprint([preferences, s.goal]),
    }


def policy(data):
    """Only an explicit choice is binding. A blank form leaves the decision with the model."""
    requested = formats(data.get("formats", []))
    expression = data.get("expression", "")
    require(
        isinstance(expression, str) and len(expression) <= 1600,
        "表达要求不能超过 1600 字",
    )
    templates = units.selected(data.get("units", []))
    if templates:
        requested = formats([*requested, "pptx"])
    return {
        **({"formats": requested} if requested else {}),
        **({"units": templates} if templates else {}),
        **({"expression": expression.strip()} if expression.strip() else {}),
    }


CONFLICT = "项目输入与历史交付件、版式参考或验收答案内容重叠，不能当作本次事实"


def check_input(meta, data, blocked):
    """Check decoded content before exposing even a preview to the model."""
    from .separation import equivalent, input_signature

    signature = {**input_signature(data), "sha": meta["sha256"]}
    require(not any(equivalent(signature, old) for old in blocked), CONFLICT)


def isolated(inputs, blocked):
    """Enforce a file's intended use even if it was renamed or repackaged."""
    if not blocked:
        return
    for key in inputs.refs():
        meta, data = inputs.get(key, runtime=True)
        check_input(meta, data, blocked)


__all__ = [
    "FORMATS",
    "describe",
    "direction",
    "formats",
    "isolated",
    "options",
    "policy",
    "style_only",
]
