"""Project-scoped definition acknowledgements. Neither a release nor a business approval."""

from ..ontology import require
from ..sources import fingerprint
from . import applications, model
from .store import Conflict, Forbidden, now, short

ITEMS = {
    "questions": "逐项核对业务问题、验收要求和对应对象",
    "ontology": "核对对象类型、属性、链接类型、函数和操作类型",
    "decisions": "核对判断依据、适用边界、反例和交付影响",
}


def snapshot(s):
    """Exclude live inputs and edits, include selected definitions, methods and question bindings."""
    app = applications.for_state(s)
    return fingerprint(
        {
            "application": app.pin() if app else None,
            "selection": s["selection"],
            "modules": model.reference_modules(s),
            "methods": s["methods"],
            "agent": model.reference_views(s)[1],
            "guidance": s["guidance"],
            "issues": s.get("issues", []),
        }
    )


def status(s, actor):
    history = s.get("definitionReviews", [])
    latest = history[-1] if history else None
    sha = snapshot(s)
    current = latest and latest["digest"] == sha
    result = {
        "digest": sha,
        "items": ITEMS,
        "status": latest["status"] if current else ("outdated" if latest else "pending"),
        "count": len(history),
    }
    if actor.role in ("expert", "reviewer"):
        result["records"] = history
    return result


def review(s, body, actor):
    actor.check("expert")
    if not actor.allows(s["id"]):
        raise Forbidden("未获授权访问该项目")
    require(set(body) == {"kind", "rev", "digest", "items", "status", "note"}, "本体核对字段无效")
    sha = snapshot(s)
    if body["digest"] != sha:
        raise Conflict("当前定义已变化，请重新核对")
    verdict = body["status"]
    require(verdict in ("confirmed", "changes"), "请记录本次核对结论")
    keys = body["items"]
    require(
        type(keys) is list
        and all(type(k) is str and k in ITEMS for k in keys)
        and len(set(keys)) == len(keys),
        "核对项无效",
    )
    if verdict == "confirmed":
        require(set(keys) == set(ITEMS), "确认前请逐项核对定义")
        require(not s.get("issues"), "仍有未决项，请记录需补充的内容")
        require(bool(model.catalog(s).objects), "缺少可核对的对象")
    s.setdefault("definitionReviews", []).append(
        {
            "digest": sha,
            "status": verdict,
            "items": keys,
            "note": short(body["note"], 1200),
            "by": actor.name,
            "time": now(),
            "rev": s["rev"],
            "simulation_only": bool(s["demo"]),
        }
    )
    return "核对项目本体" if verdict == "confirmed" else "记录本体待补充项"
