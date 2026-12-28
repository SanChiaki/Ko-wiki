"""In-memory correction of an uncommitted record request. No facts or tool results are staged."""

from __future__ import annotations

from copy import deepcopy
from itertools import islice

from ..ontology import require
from ..registry import digest
from .definition import encode


class RejectedBatch(ValueError):
    def __init__(self, reason, positions, message):
        super().__init__(message)
        self.reason = reason
        self.positions = positions


def available(ledger):
    """Use physical names and counts, not a guess at the user's choice of key or target."""
    return {
        "objects": list(islice(ledger.graph["objects"], 8)),
        "tables": {
            key: {
                "rows": info["rows"],
                "columns": {col: [n, distinct] for col, (_, n, distinct, _) in islice(info["columns"].items(), 12)},
            }
            for key, info in islice(ledger.inputs.profile.items(), 4)
        },
        "hint": "仅列部分候选。列字母后是非空数和不同值数。请核对 job.inputs 和实际标识，不能仅凭唯一性选主键。",
    }


class Repair:
    """At most one active ticket per Run. Replacement positions refer to the submitted order."""

    def __init__(self, items, turn, issues):
        self.turn = turn
        self.items = deepcopy(items)
        affected = []
        invalid = set()
        for pos, item in enumerate(items, 1):
            refs = item.get("refs")
            depends = isinstance(refs, list) and any(isinstance(k, str) and k in invalid for k in refs)
            if pos in issues or depends:
                if pos not in issues:
                    affected.append(pos)
                if isinstance(item.get("id"), str):
                    invalid.add(item["id"])
        self.notice = {
            "id": f"r{turn}-{digest(encode(items).encode())[:16]}",
            "issues": issues,
            "ids": [str(item.get("id", ""))[:49] for item in items],
            "rejected": {str(i): encode(items[i - 1])[:1200] for i in issues[:3]},
            "count": len(items),
            "dependents": affected,
            "hint": '可整批重交，或 {"tool":"record","repair":"本批id","replace":{"2":完整替换项}}。'
                    '位置从 1 开始，值也可为多项数组或 [] 删除。dependents 仅提示显式 refs。仍会整批重验。'
                    '新批次、打开资料或修改索引后旧编号失效。',
        }

    def expand(self, msg):
        require(msg.keys() <= {"tool", "repair", "replace", "remaining", "focus", "nextEffort"}
                and msg.get("repair") == self.notice["id"], "修订编号已失效或混用了其他参数，请核对上次退回的批次")
        edits = msg.get("replace")
        keys = {str(i) for i in range(1, len(self.items) + 1)}
        require(isinstance(edits, dict) and edits and edits.keys() <= keys, "replace 须按原批次位置指定修订项，从 1 开始")
        items = []
        for i, old in enumerate(self.items, 1):
            new = edits.get(str(i), old)
            values = new if isinstance(new, list) else [new]
            require(all(isinstance(v, dict) for v in values), "每项修订须给出完整记录，删除用 []")
            require(all("skill" not in v for v in values), "涉及外部技能请使用 items 完整提交")
            items.extend(values)
        return {**{k: v for k, v in msg.items() if k not in ("repair", "replace")}, "items": items}


def compact_queries(replies, facts, *, limit=110_000):
    """Shrink the largest SQL replies first. Never substitute a prefix for a scalar."""
    size = len(encode(replies).encode())
    if size <= limit:
        return
    sizes = [(len(encode(row).encode()), pos) for pos, row in enumerate(replies) if "queryBasis" in row]
    # Keep the same complete cells an individual preview could display. Only
    # drop previews altogether if they themselves exceed the batch limit.
    for show_sample in (True, False):
        for _, pos in sorted(sizes, reverse=True):
            old = replies[pos]
            key = old["id"]
            row = {k: v for k, v in old.items() if k not in (
                "rows", "columns", "partial", "shortenedCells", "shortenedColumns"
            )}
            if show_sample:
                row.update(facts[key].get("sample", {}))
            if isinstance(row.get("value"), str) and len(row["value"]) > 220:
                row["preview"] = row.pop("value")[:220]
            row.update(previewOnly=True, next={"tool": "inspect", "record": key})
            delta = len(encode(old).encode()) - len(encode(row).encode())
            if delta > 0:
                replies[pos] = row
                size -= delta
            if size <= limit - 10_000:
                return
        if size <= limit:
            return
    raise ValueError("整批未采用，查询过长，请减小批次")
