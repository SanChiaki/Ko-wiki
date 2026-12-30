"""One account of how a person dealt with each open difference. A model never settles one."""

from __future__ import annotations

from ..ontology import require
from ..workspace.store import now, short

OUTCOMES = ("keep", "revised", "reopen")


def subject(card):
    """The decision or object a definition card belongs to."""
    if card["kind"] in ("object", "decision"):
        return card["key"]
    return card.get("target") or card.get("start") or card["key"]


def merged(s, prior=()):
    """Reviewed changes of this draft, except those already merged when the difference was recorded."""
    known = set(prior)
    return {k: c for k, c in s["changes"].items() if c["status"] == "merge" and k not in known}


def present(s, row):
    """The row's decisions and objects that the draft still has. An evolution may merge or drop one."""
    known = {card["key"] for card in s["items"].values()}
    return [v for v in row.get("subjects", ()) if v["key"] in known]


def candidates(s, row, prior):
    """Offer only later merged changes of the same decision or object, or any when none of them is left."""
    keys = {v["key"] for v in present(s, row)}
    return [{"id": k, "title": c["after"]["title"], "why": c["why"], "time": c["review"]["time"]}
            for k, c in merged(s, prior).items()
            if not keys or subject(c["after"]) in keys or c["after"]["key"] in keys]


def settle(s, rows, b, actor, prior):
    """Record one outcome for the selected rows. A shared reason is only possible without a named decision."""
    require(b.get("confirmed") is True, "请核对后确认处理结论")
    keys, outcome = b.get("rows"), b.get("outcome")
    require(isinstance(keys, list) and keys and all(isinstance(k, str) for k in keys)
            and len(set(keys)) == len(keys), "请选择要处理的条目")
    require(outcome in OUTCOMES, "请选择如何处理")
    index = {row["id"]: row for row in rows}
    chosen = [index.get(k) for k in keys]
    require(all(chosen), "条目已变化，请刷新后重新核对")
    if outcome == "reopen":
        require(all(row["status"] != "open" for row in chosen), "所选条目还没有处理结论")
        for row in chosen:
            for key in ("why", "by", "time", "changes"):
                row.pop(key, None)
            row["status"] = "open"
        return chosen
    require(all(row["status"] == "open" for row in chosen), "所选条目已有处理结论，请先改回待处理")
    require(len(chosen) == 1 or not any(row.get("subjects") for row in chosen),
            "涉及判断的条目请逐条处理，不能共用一个理由")
    why = short(b.get("why", ""), 600, empty=True)
    changes = []
    if outcome == "revised":
        changes = b.get("changes")
        require(isinstance(changes, list) and changes and all(isinstance(k, str) for k in changes),
                "请选择据此合入的修改")
        known = merged(s, prior)
        for row in chosen:
            allowed = {c["id"] for c in candidates(s, row, prior)}
            require(set(changes) <= allowed, "只能选择此后合入、且涉及同一项判断或对象的修改")
            covered = {subject(known[k]["after"]) for k in changes}
            left = [v["title"] for v in present(s, row) if v["key"] not in covered]
            require(why or not left, "这处变化还涉及“" + "、".join(left[:3]) + "”，请写明为何不用修改")
    else:
        require(why, "请写明为什么不用修改定义")
    for row in chosen:
        row.update(status=outcome, by=actor.name, time=now(), **({"why": why} if why else {}),
                   **({"changes": list(dict.fromkeys(changes))} if changes else {}))
    return chosen


def outstanding(rows):
    return [row for row in rows if row["status"] == "open"]
