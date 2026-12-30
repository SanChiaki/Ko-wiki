"""Explicit side-by-side project upgrades from published Agent versions."""

from __future__ import annotations

import json

from ..builder import repository as repo
from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from . import applications, center, knowledge, model
from .store import Conflict, Forbidden, encode


def changes(old, new):
    """Describe each material module change, down to the property name."""
    result = []

    def compare(before, after, what, owner="", *, properties=False):
        for k in sorted(before.keys() | after.keys()):
            a, b = before.get(k), after.get(k)
            if a == b:
                continue
            label = (b or a).get("label") or (b or a).get("name") or k
            if properties and a and b:
                compare(
                    a.get("properties", {}),
                    b.get("properties", {}),
                    "属性",
                    label + " · ",
                )
                if {x: v for x, v in a.items() if x != "properties"} == {
                    x: v for x, v in b.items() if x != "properties"
                }:
                    continue
            op = "新增" if not a else "移除" if not b else "调整"
            desc = (b or a).get("description") or (b or a).get("statement") or ""
            result.append(
                {"title": op + what + " · " + owner + str(label), "description": desc}
            )

    compare(old.get("objects", {}), new.get("objects", {}), "对象", properties=True)

    def rows(m, key):
        return {
            str(x.get("id") or x.get("name") or i): x
            for i, x in enumerate(m.get(key, []))
        }

    for key, label in (("functions", "规则"), ("actions", "动作"), ("links", "关系")):
        compare(rows(old, key), rows(new, key), label)
    if old.get("imports") != new.get("imports"):
        result.append({"title": "更新依赖模块版本", "description": ""})
    return result or [{"title": "更新模块说明或定义顺序", "description": ""}]


class _Replay:
    """Keep candidate assets in memory until a separately confirmed replay is committed."""

    def __init__(self, store):
        self.root = store.root
        self.connection = store.connection
        self.blobs = {}

    def put(self, pid, data):
        key = digest(data)
        self.blobs[pid, key] = data
        return key

    def put_input(self, pid, item):
        return self.put(pid, item.read())

    def attachment(self, pid, doc):
        from ..source_catalog import Attachment

        return Attachment.from_bytes(doc["name"], self.blob(pid, doc["sha"]))

    def blob(self, pid, key):
        return self.blobs[pid, key]


def _agent_changes(before, after):
    updates = []
    for field, label in (
        ("goal", "交付目标"),
        ("guidance", "适用说明"),
        ("dependencies", "决策依赖"),
        ("decisionBindings", "决策与规则、动作的绑定"),
        ("decisionNotes", "要素、决策输入与判断依据"),
    ):
        if before.get(field) != after.get(field):
            updates.append("调整" + label)
    for field, label in (
        ("questions", "业务问题"),
        ("decisions", "决策"),
        ("methods", "规则定义"),
    ):
        left, right = before.get(field, {}), after.get(field, {})
        for k in sorted(left.keys() | right.keys()):
            a, b = left.get(k, {}), right.get(k, {})
            # Agent versions alone do not change the content of a method.
            if {k: v for k, v in a.items() if k != "version"} == {
                k: v for k, v in b.items() if k != "version"
            }:
                continue
            row = b or a
            op = "新增" if not a else "移除" if not b else "调整"
            updates.append(
                op
                + label
                + " · "
                + (row.get("label") or row.get("title") or row.get("question") or k)
            )
    if before["selection"].get("options") != after["selection"].get("options"):
        updates.append("调整组件计算选项")
    if before["selection"].get("capabilities", {}) != after["selection"].get(
        "capabilities", {}
    ):
        updates.append("调整成果、来源映射或工具版本")
    return updates


def _compare(before, after):
    old, new = before["selection"], after["selection"]
    modules = []
    for key in sorted(before["modules"].keys() | after["modules"].keys()):
        x, y = before["modules"].get(key, {}), after["modules"].get(key, {})
        modules.append(
            {
                "key": key,
                "name": (y or x).get("label") or key,
                "before": x.get("version"),
                "after": y.get("version"),
                "changes": changes(x, y) if x != y else [],
            }
        )
    a, b = model.resolve(before)["facts"], model.resolve(after)["facts"]
    facts = []
    for k in sorted(a.keys() | b.keys()):
        x, y = a.get(k, {}), b.get(k, {})

        def value(f):
            if not f:
                return "无此项"
            if f.get("value") is None:
                return "待核"
            return model.display(f["value"]) + (f.get("unit") or "")

        facts.append(
            {
                "key": k,
                "label": (y or x).get("label") or k,
                "before": value(x),
                "after": value(y),
                "changed": (k in a) != (k in b)
                or any(x.get(z) != y.get(z) for z in ("value", "unit", "pending")),
                "outcome": (y or x).get("kind")
                in ("decision", "result", "calculation", "derived", "proposal", "calc"),
            }
        )
    return {
        "from": old["version"],
        "to": new["version"],
        "modules": modules,
        "facts": facts,
        "functions": [
            len(model.definition_views(p)[0]["functions"]) for p in (before, after)
        ],
        "agentChanges": _agent_changes(before, after),
        "pages": [len(before["pages"]), len(after["pages"])],
        "deliveryChanged": old.get("deliveryHash") != new.get("deliveryHash"),
        "project": before["name"],
        "scope": before["bindingProfile"]["scope"],
        "inputs": len(after["docs"]),
        "rev": before["rev"],
    }


def upgrade(store, pid, b, actor, reauthorize):
    """Pin to a newer release of this Agent, never mutate the source or reuse its answers."""
    from ..builder import runs

    actor.check("user", "developer")
    repo.initialize(store)
    if not actor.allows(pid):
        raise Forbidden("没有项目权限")
    mode = b.get("mode")
    require(mode in ("preview", "create"), "请先比较新旧版本")
    original = store.get(pid)
    applications.for_state(original)
    if type(b.get("rev")) is not int or b["rev"] != original["rev"]:
        raise Conflict("项目已有新修订，请重新比较")
    sel = original["selection"]
    require(sel.get("ontology"), "此项目没有锁定的发布版")
    ver = b.get("version")
    require(
        center.number(ver) > center.number(sel["version"]),
        "请选择同一 Agent 的更高发布版",
    )
    with store.connection() as db:
        target = repo.edition(db, actor, original["demo"], sel["agent"], ver)
        require((target.get("wiki") or {}).get("digest") == (sel.get("wiki") or {}).get("digest"),
                "升级必须沿用原知识版本。请核对新版知识后另建项目，保留原稿")
        if sel.get("wiki"):
            knowledge.usable(db, sel["wiki"])
    require(
        target["team"] == sel["team"] and target.get("ontologyLock"),
        "该版本不能用于本项目",
    )
    if sel.get("catalog"):
        from . import catalogs

        with store.connection() as db:
            catalogs.resume(db, actor, original)
        require(target.get("runtime"), "请使用能够读取共享目录的版本")
    profile = original.get("bindingProfile", {})
    inputs = []
    for ref in dict.fromkeys(profile.get("inputs", {}).values()):
        d = original["docs"].get(ref)
        require(d and d["role"] == "input", "只能使用工作稿绑定的原始业务输入")
        inputs.append((d["name"], store.blob(pid, d["sha"])))
    require(inputs, "找不到原始输入，请从所选版本另建工作稿")
    sandbox = _Replay(store)
    target_hash = fingerprint(target)
    if target.get("runtime") and mode == "create":
        # Confirm the exact model output. A new run could contain a different decision.
        with store.connection() as db:
            entry = db.execute(
                "SELECT asset FROM upgrade_previews WHERE project=? AND actor=? AND rev=? AND target=? AND proof=?",
                (pid, actor.name, original["rev"], target_hash, b.get("proof")),
            ).fetchone()
        require(entry and b.get("checked") is True, "请先预览并确认这份升级稿")
        created = json.loads(store.blob(pid, entry["asset"]))
        for d, (_, blob) in zip(created["docs"].values(), inputs, strict=True):
            require(d["sha"] == sandbox.put(created["id"], blob), "原输入与预览不符")
    else:
        created = runs.generate(
            sandbox,
            target,
            profile["scope"],
            inputs,
            actor,
            original["name"][:78] + " · v" + ver,
            instructions={"catalogDigest": sel["catalog"]["digest"]} if sel.get("catalog") else None,
        )
        created["selection"]["releaseHash"] = fingerprint(target)
        if original.get("supplements"):
            # These facts were received in the source project, not at r1 of the upgrade.
            created["supplements"] = [
                {**record, "inherited": True}
                for record in original["supplements"]
            ]
    summary = _compare(original, created)
    parts = [actor.name, pid, fingerprint(original), target_hash, summary]
    if target.get("runtime"):
        parts.append(fingerprint(created))
    proof = fingerprint(parts)

    def recheck(db):
        if reauthorize() != actor:
            raise Forbidden("授权已变化，请刷新后重新比较")
        if store._load_for_write(db, pid, actor)["rev"] != original["rev"]:
            raise Conflict("项目已更新，请重新比较")
        if sel.get("wiki"):
            require(created["selection"].get("wiki") == target["wiki"], "升级稿与目标知识版本不一致")
            knowledge.check_run(store, db, actor, sel["team"], original["demo"], created["agentRun"])
        if sel.get("catalog"):
            require(created["selection"].get("catalog", {}).get("digest") == sel["catalog"]["digest"],
                    "升级稿必须沿用原目录")
            catalogs.resume(db, actor, created)

    if mode == "preview":
        if target.get("runtime"):
            with store.connection(write=True) as db:
                recheck(db)
                asset = store.put(pid, encode(created).encode())
                db.execute(
                    "INSERT OR REPLACE INTO upgrade_previews VALUES(?,?,?,?,?,?)",
                    (pid, actor.name, original["rev"], target_hash, proof, asset),
                )
        return {**summary, "proof": proof}
    require(
        b.get("checked") is True and b.get("proof") == proof,
        "请确认刚才比较的版本和输入",
    )
    created["upgradedFrom"] = {
        "project": pid,
        "rev": original["rev"],
        "version": sel["version"],
        "proof": proof,
    }
    with store.connection(write=True) as db:
        recheck(db)
        if db.execute(
            "SELECT 1 FROM versions WHERE rev=1 AND json_extract(data,'$.upgradedFrom.proof')=?",
            (proof,),
        ).fetchone():
            raise Conflict("已创建过这份升级稿，请在项目列表打开")
        if target.get("runtime"):
            require(
                db.execute(
                    "DELETE FROM upgrade_previews WHERE project=? AND actor=? AND target=? AND proof=?",
                    (pid, actor.name, target_hash, proof),
                ).rowcount
                == 1,
                "已有新预览，请重新对比",
            )
        for (key, sha), blob in sandbox.blobs.items():
            require(
                key == created["id"] and store.put(key, blob) == sha, "输入文件复制失败"
            )
        repo.attach_project(db, created, actor)
    return {"project": created["id"], "version": ver, "from": pid}
