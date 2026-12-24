"""Expert-confirmed link between a learned requirement, an object and a host contract."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..sources import column
from ..workspace.store import short
from . import catalog


def evidence(store, s, key, pin):
    """Return a human review of the registered headers before a binding is saved.

    Samples and case identifiers stay in the build. Releases contain only the
    approved logical roles and column names; letters are informational.
    """
    from collections import Counter, defaultdict

    from ..agent.evidence import shorten
    from ..builder import materials as docs

    spec = catalog.selected(key, pin)
    require(
        s.get("mode") == "grow" and s.get("items") and not s.get("growth", {}).get("next"), "先完成候选学习"
    )
    require(spec and spec.offer_to and spec.offer_to(s["team"]) is True, "授权范围、来源或实现已变化，请刷新")
    by_case = defaultdict(list)
    for d in docs.pick(s, {"pastIn"}):
        if spec.sheet in d["sheets"]:
            by_case[d["case"]].append(d)
    cols = [*spec.identity.values(), *spec.columns.values()]
    observed = []
    for name, inputs in by_case.items():
        require(len(inputs) == 1, "同一历史项目中需要唯一的映射工作表 · " + spec.sheet)
        table = docs.read(store, s, inputs[0])["tables"][spec.sheet]
        require(len(table) > 1, "映射表没有正式明细")
        header = [str(v).strip() for v in table[0]]
        if not all(header.count(c) == 1 for c in cols):
            continue
        locations = {k: header.index(k) for k in cols}
        sample = {}
        cardinality = Counter()
        incomplete = 0
        for i, row in enumerate(table[1:], 2):
            values = {name: row[j] if j < len(row) else None for name, j in locations.items()}
            ident = tuple(
                str(values[k]).strip() if values[k] is not None else "" for k in spec.identity.values()
            )
            if not all(ident):
                incomplete += 1
                continue
            cardinality[ident] += 1
            if not sample:
                sample = {
                    k: {"address": column(locations[k] + 1) + str(i), "value": shorten(v, 75)}
                    for k, v in values.items()
                }
        observed.append(
            {
                "case": name,
                "identities": len(cardinality),
                "ambiguous": not spec.many and any(v > 1 for v in cardinality.values()),
                "missing": incomplete,
                "multiple": sum(1 for v in cardinality.values() if v > 1),
                "sample": sample,
                "letters": {k: column(j + 1) for k, j in locations.items()},
            }
        )
    return {
        "card": spec.describe(),
        "hasIdentities": any(v["identities"] for v in observed),
        "projects": observed,
        "total": len({d["case"] for d in docs.pick(s, {"pastIn"})}),
    }


def configure(store, s, b):

    require(
        s.get("mode") == "grow" and s.get("items") and not s.get("growth", {}).get("next"), "先完成候选学习"
    )
    pins = deepcopy(s.get("capabilityPins", {}))
    key = b["key"]
    if b.get("remove") is True:
        require(key in pins, "当前未关联该能力")
        del pins[key]
        return pins
    data = evidence(store, s, key, b["pin"])
    card = data["card"]
    require(b.get("confirmed") is True, "请核对交付要求、对象标识和来源列")
    source = card["source"]
    question = s["items"].get(b["question"], {})
    obj = s["items"].get(b["object"], {})
    require(
        question.get("kind") == "question" and obj.get("kind") == "object", "请选择本版交付要求和业务对象"
    )
    layouts = data["projects"]
    require(
        data["hasIdentities"], "历史输入中未找到标识和字段齐备的映射 · " + source["sheet"]
    )
    letters = {k: sorted({x["letters"][k] for x in layouts}) for k in layouts[0]["letters"]}
    pins[key] = {
        "pin": card["pin"],
        "question": question["key"],
        "object": obj["key"],
        "returns": card["returns"],
        "sheet": source["sheet"],
        "columns": {k: (v[0] if len(v) == 1 else v) for k, v in letters.items()},
        "result": card["result"],
        "reason": short(b["why"], 500),
    }
    require(pins != s.get("capabilityPins"), "关联没有变化")
    return pins


def activate(s, p):
    if s.get("mode") != "grow":
        return
    links = s.get("capabilityPins", {})
    # A new agent has no tools, even on a host with standalone sandbox capabilities.
    p["selection"]["capabilities"] = deepcopy(links)
    for name, link in links.items():
        require(
            link["question"] in p["questions"]
            and s["items"].get("object-" + link["object"], {}).get("kind") == "object",
            "关联的对象或交付要求已删除，请重新核对",
        )
        if s.get("ontologyLock"):
            continue
        spec = catalog.selected(name, link["pin"])
        require(
            spec
            and spec.offer_to
            and spec.offer_to(s["team"]) is True
            and spec.describe()["pin"] == link["pin"],
            "候选关联的工具已变化，请重新核对并试做",
        )


def instructions(s, key):
    link = s.get("selection", {}).get("capabilities", {}).get(key)
    if not link:
        return {}
    question = s["questions"][link["question"]]
    return {
        "requirement": link["question"],
        "goal": question["question"],
        "acceptance": question["acceptance"],
        "object": link["object"],
        "bindingReason": link["reason"],
    }
