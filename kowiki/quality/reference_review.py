"""Compare a requested DOCX or XLSX with an independent document after generation.

The three signed readings complement the common content rubric and its evidence
checks. They only assess the file identified by the pair of content digests.
"""

from __future__ import annotations

import json

from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from ..workspace.store import now, short
from .policy import review_percent

QUESTIONS = {
    "scope": "覆盖范围、分组与例外是否完整",
    "values": "同一口径下的内容、数量和条件是否相符",
    "use": "文件结构、表达和可编辑性是否满足交付用途",
}


def compare(store, draft, body, actor, gold, exports, *, current):
    fmt = gold["ext"].removeprefix(".")
    require(
        fmt in ("docx", "xlsx") and fmt in exports,
        "本次没有生成与参考稿相同格式的成品。请核对交付要求与验收资料。",
    )
    actual = digest(exports[fmt])
    require(gold["sha"] != actual, "不能用当前生成文件作为自己的独立参考")
    pair = {"format": fmt, "reference": gold["sha"], "actual": actual, "scope": body["scope"].strip()}
    key = fingerprint([pair, QUESTIONS])
    rows = {name: {"label": q} for name, q in QUESTIONS.items()}
    if body.get("validation"):
        require(current and current["id"] == body["validation"], "请重新打开当前验收报告")
        old = json.loads(store.blob(draft["id"], current["report"]))["delivery"].get("documentComparison")
        require(
            old and old["hash"] == key and old["actual"] == current["exports"][fmt],
            "参考稿或成品变化，请重新验收",
        )
        for name, row in rows.items():
            if old["items"][name].get("review"):
                row["review"] = old["items"][name]["review"]
    if vote := body.get("documentReview"):
        require(
            body.get("validation") and isinstance(vote, dict) and vote.get("hash") == key,
            "请先核对本次成品与参考稿",
        )
        choices = vote.get("items")
        require(type(choices) is dict and choices.keys() == QUESTIONS.keys(), "请逐项评判参考稿与成品的差异")
        for name, item in choices.items():
            require(isinstance(item, dict), "判读记录无效")
            rows[name]["review"] = {
                "percent": review_percent(item.get("percent")),
                "reason": short(item["reason"], 600),
                "actor": actor.name,
                "time": now(),
            }
    points = [v["review"]["percent"] for v in rows.values() if v.get("review")]
    return {
        **pair,
        "hash": key,
        "items": rows,
        "awaiting": len(rows) - len(points),
        "score": round(sum(points) / len(rows), 2) if len(points) == len(rows) else None,
    }
