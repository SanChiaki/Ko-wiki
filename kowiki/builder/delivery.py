"""Project-approved historical templates. Sealed, retired and trial files are never candidates."""

from __future__ import annotations

from ..agent.artifacts import design
from ..ontology import require
from ..sources import fingerprint
from ..workspace import applications, publication
from ..workspace.store import now, short
from . import study


def learn(store, s, group):
    catalogs = [
        a.delivery.presentation for a in applications.current().apps.values() if a.delivery.presentation
    ]
    results = []
    for d in group:
        if d["use"] != "pastOut" or d["ext"] != ".pptx":
            continue
        try:
            sample = design.sample(store.blob(s["id"], d["sha"]), catalogs)
            results.append({"source": d["id"], "sample": sample})
        except ValueError:
            # Unusable styling is not a reason to lose a valid business study.
            results.append({"source": d["id"], "warning": "无法提取安全的版式样本，请使用组件主题。"})
    return results


def candidates(s):
    result = {d["sha"]: d["sample"] for d in s["docs"].values() if d["use"] == "template" and d.get("sample")}
    for group in study.active(s):
        for row in group.get("templates", []):
            d = s["docs"].get(row["source"])
            sample = row.get("sample")
            if sample and d and d["use"] == "pastOut" and d["sha"] == sample["sha"]:
                result[d["sha"]] = sample
    return result


def ready(s):
    if not s.get("delivery"):
        return True
    receipt = s.get("deliveryReview") or {}
    if receipt.get("digest") != fingerprint([s["delivery"], s["version"], s["contract"]]):
        return False
    valid = candidates(s)
    return all(not v.get("sample") or v["sample"]["sha"] in valid for v in s["delivery"]["variants"].values())


def save(s, b, actor):
    from .definitions import provider

    c = provider(s).delivery.presentation
    require(
        c and s.get("delivery") and s["delivery"]["catalogHash"] == fingerprint(c),
        "请先连接提供交付定义的组件",
    )
    require(b.get("checked") is True, "请核对所有交付版本、必答项和获准使用的样本")
    d = publication.configure(c, b.get("delivery"), candidates(s))
    s["delivery"] = d
    s["deliveryReview"] = {
        "by": actor.name,
        "time": now(),
        "why": short(b.get("why"), 700),
        "digest": fingerprint([d, s["version"], s["contract"]]),
    }
    return "确认交付定义 · " + c["variants"][d["default"]]["name"]


def view(s):
    if not s.get("delivery"):
        return None
    from .definitions import provider

    try:
        c = provider(s).delivery.presentation
    except ValueError:
        return None
    return {
        "catalog": c,
        "definition": s["delivery"],
        "themes": design.THEMES,
        "layouts": publication.LAYOUTS,
        "confirmed": ready(s),
    }
