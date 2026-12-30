"""Take back the PPT a person edited in Office. The draft, its evidence and the Agent stay unchanged."""

from __future__ import annotations

import base64
import json

from ..agent import review
from ..agent.artifacts import figures, returned
from ..ontology import require
from ..registry import digest
from ..source_catalog import Attachment
from . import deck, model
from .store import encode, now, short, uid

LIMIT = 64 * 1024**2


def _before(store, s):
    """The draft as this run of the Agent left it, when someone typed over it later."""
    if not any((i.get("origin") or {}).get("type") in ("manual", "model") for p in s["pages"] for i in p["items"]):
        return None
    with store.connection() as db:
        row = db.execute(
            "SELECT min(rev) FROM versions WHERE project=? AND json_extract(data,'$.agentRun.id')=?",
            (s["id"], s["agentRun"]["id"]),
        ).fetchone()
        return model.resolve(store._load(db, s["id"], row[0])) if row[0] and row[0] < s["rev"] else None


def drafted(store, s):
    """Figures typed into the current draft that disagree with their record or with another page."""
    before = _before(store, s)
    return figures.drafted(model.resolve(s), before) if before else []


def _source(store, s, raw):
    """Find the revision this file was downloaded from. Never compare it with different content."""
    mark = returned.stamp(raw)
    if mark is None:
        return s, False
    require(mark["project"] == s["id"], "这份文件来自另一个项目，请核对后重新选择")
    require(1 <= mark["rev"] <= s["rev"], "文件标记的修订不存在，请从当前工作稿重新下载")
    origin = store.get(s["id"], mark["rev"])
    require(origin.get("agentRun") and review.revision(origin) == review.revision(s),
            f"这份文件下载自 r{mark['rev']}，之后工作稿的内容又改过。"
            f"请先恢复 r{mark['rev']} 再传回，或从当前工作稿重新下载后修改")
    return origin, True


def prepare(store, s, actor, body):
    """Compare outside the write lock. Only the listing is computed, nothing is accepted."""
    from . import project_delivery

    if "drop" in body:
        return {"drop": body["drop"]}
    require(project_delivery.formal(s), "仅正式项目的方案演示稿可以传回")
    name = short(body.get("name"), 180)
    require(name.lower().endswith(".pptx"), "请选择 .pptx 文件")
    data = body.get("base64")
    require(isinstance(data, (str, Attachment)), "请选择改过的 PPT")
    raw = data.read() if isinstance(data, Attachment) else base64.b64decode(data, validate=True)
    require(0 < len(raw) <= LIMIT, "文件为空或超过 64 MB")
    origin, stamped = _source(store, s, raw)
    report = returned.compare(deck.powerpoint(origin), model.resolve(origin), raw, drafted=_before(store, s))
    require(report["elements"].get("same") or report["elements"].get("changed"),
            "文件和本项目的工作稿对不上任何一页，请核对后重新选择")
    asset = store.put(s["id"], raw)
    require(asset == report["file"]["sha256"] == digest(raw), "文件与核对结果不一致")
    return {"id": uid("office"), "name": name, "asset": asset, "report": store.put(s["id"], encode(report).encode()),
            "digest": report["digest"], "counts": report["counts"], "from": origin["rev"], "stamped": stamped,
            "basis": review.revision(s), "actor": actor.name, "time": now()}


def attach(s, record):
    if "drop" in record:
        current = s.get("officeReturn")
        require(current and current["id"] == record["drop"], "这份传回稿已被替换，请刷新后重试")
        s.pop("officeReturn")
        return "撤下传回的 PPT · " + current["name"]
    require(record["basis"] == review.revision(s), "工作稿已变化，请重新下载后修改")
    s["officeReturn"] = record
    return f"传回 PPT · {record['name']}，{sum(record['counts'][k] for k in ('content', 'layout'))} 处改动"


def _report(store, s, record):
    report = json.loads(store.blob(s["id"], record["report"]))
    require(report["digest"] == record["digest"] and report["file"]["sha256"] == record["asset"], "核对记录与文件不一致")
    return report


def view(store, s, blocked):
    """What the project page shows. `blocked` is why the draft underneath cannot be finalized."""
    record = s.get("officeReturn")
    if not record:
        return None
    report = _report(store, s, record)
    final = s.get("finalization") or {}
    done = final.get("asset") == record["asset"] and final.get("basis") == record["basis"]
    prior = {row["id"]: row["why"] for row in final.get("figures", ())}
    if record["basis"] != review.revision(s):
        blocked = "工作稿在传回之后又改过，请重新下载后修改并传回"
    return {
        **{k: record[k] for k in ("id", "name", "from", "stamped", "actor", "time", "counts")},
        "changes": report["changes"],
        "conflicts": [{**c, "previous": prior.get(c["id"], "")} for c in report["conflicts"]],
        "elements": report["elements"], "scope": report["scope"],
        # Confirming something else afterwards is a decision too. The file stays available.
        "waiting": not done and not (final and final["time"] >= record["time"]),
        "done": done, "disabled": "这份传回稿已定稿" if done else blocked,
    }


def settle(found, answers):
    """A figure that disagrees must be corrected in the file, or carry a reason by name."""
    require(type(answers) is list, "请逐项说明对不上的数字")
    reasons = {}
    for row in answers:
        require(type(row) is dict and set(row) == {"id", "why"} and row["id"] not in reasons, "请重新核对对不上的数字")
        reasons[row["id"]] = short(row["why"], 600)
    require(reasons.keys() == {c["id"] for c in found},
            f"有 {len(found)} 处数字对不上，请改正后重新传回，或逐项写明理由" if found else "当前稿件没有对不上的数字，请刷新后重试")
    return [{**{k: c[k] for k in ("id", "kind", "fact", "label", "text")}, "why": reasons[c["id"]]} for c in found]


def select(store, s, key, answers):
    """Freeze the returned bytes the person actually reviewed."""
    record = s.get("officeReturn")
    require(record and record["id"] == key, "传回稿已被替换，请刷新后重新核对")
    require(record["basis"] == review.revision(s), "工作稿在传回之后又改过，请重新下载后修改并传回")
    report = _report(store, s, record)
    raw = store.blob(s["id"], record["asset"])
    return raw, settle(report["conflicts"], answers), {
        k: record[k] for k in ("id", "name", "from", "report", "digest", "counts", "actor", "time")}
