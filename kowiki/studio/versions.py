"""Read-only reference index and explicit side-by-side project upgrades."""

from __future__ import annotations

from ..ontology import qualify, require
from ..registry import digest
from ..sources import fingerprint
from . import applications, center, model
from .builder import repository as repo
from .store import Conflict, Forbidden, Store


def _module_summary(m, available):
    key = m["module"]

    def endpoint(ref):
        owner, name = qualify(key, ref).split(".", 1)
        obj = available[owner]["objects"][name]
        return obj.get("label") or name

    def part(item, detail):
        return {
            "name": item.get("label") or item.get("id") or item.get("name", ""),
            "description": detail,
        }

    return {
        "key": key,
        "name": m.get("label") or m.get("title") or key,
        "version": m["version"],
        "hash": fingerprint(m),
        "imports": m.get("imports", {}),
        "objects": [
            {
                "key": key + "." + name,
                "name": obj.get("label", name),
                "description": obj.get("description", ""),
                "properties": [
                    {
                        "key": k,
                        "name": f.get("label", k),
                        "type": f.get("type", ""),
                        "unit": f.get("unit", ""),
                        "description": f.get("description", ""),
                    }
                    for k, f in obj.get("properties", {}).items()
                ],
            }
            for name, obj in m.get("objects", {}).items()
        ],
        "relations": [part(r, endpoint(r["from"]) + " → " + endpoint(r["to"])) for r in m.get("links", [])],
        "functions": [part(f, f.get("statement", "")) for f in m.get("functions", [])],
        "actions": [part(a, a.get("does", "")) for a in m.get("actions", [])],
    }


def changes(old, new):
    """Describe each material module change, down to the property name."""
    result = []

    def compare(before, after, what, owner=""):
        for k in sorted(before.keys() | after.keys()):
            a, b = before.get(k), after.get(k)
            if a == b:
                continue
            label = (b or a).get("label") or (b or a).get("name") or k
            if what == "对象" and a and b:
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
            result.append({"title": op + what + " · " + owner + str(label), "description": desc})

    compare(old.get("objects", {}), new.get("objects", {}), "对象")

    def rows(m, key):
        return {str(x.get("id") or x.get("name") or i): x for i, x in enumerate(m.get(key, []))}

    for key, label in (("functions", "函数"), ("actions", "动作"), ("links", "关系")):
        compare(rows(old, key), rows(new, key), label)
    if old.get("imports") != new.get("imports"):
        result.append({"title": "更新依赖模块版本", "description": ""})
    return result or [{"title": "更新模块说明或定义顺序", "description": ""}]


def directory(db, actor, lab):
    """Team releases and granted projects only. No project facts or authoring history."""
    teams = set(repo.teams(actor)) if actor.role in repo.ROLES else set()
    projects, granted, releases, catalog = [], set(), [], {}
    for r in db.execute(
        """
        SELECT v.project, v.rev, json_extract(v.data,'$.name') name,
            json_extract(v.data,'$.selection.agent') agent,
            json_extract(v.data,'$.selection.version') version,
            json_extract(v.data,'$.selection.releaseHash') hash,
            json_extract(v.data,'$.upgradedFrom.project') source
        FROM versions v JOIN (SELECT project, MAX(rev) rev FROM versions GROUP BY project) c
        ON v.project=c.project AND v.rev=c.rev
        WHERE json_extract(v.data,'$.demo')=? AND json_extract(v.data,'$.selection.ontology') IS NOT NULL
        """,
        (int(lab),),
    ):
        if actor.allows(r["project"]):
            granted.add((r["agent"], r["version"], r["hash"]))
            project = dict(r)
            if r["source"] and not actor.allows(r["source"]):
                project.pop("source")
            projects.append(project)
    for row in db.execute(
        "SELECT id,version,team,time,hash FROM editions WHERE lab=? ORDER BY rowid DESC",
        (int(lab),),
    ):
        key, v = row["id"], row["version"]
        if row["team"] not in teams and (key, v, row["hash"]) not in granted:
            continue
        data = center.released(db, key, v, lab, row["hash"])
        if "ontologyLock" not in data:
            continue
        spec = data["agentSpec"]
        lock = data["ontologyLock"]
        for module, m in center.resolve(db, data, lock).items():
            catalog[(data["team"], module, m["version"])] = m
        releases.append(
            {
                **dict(row),
                "name": data["name"],
                "goal": spec["goal"],
                "ontology": lock,
                "questions": [q["question"] for q in spec["questions"].values() if q.get("question")],
                "decisions": [q.get("label", k) for k, q in spec.get("decisions", {}).items()],
                "methods": [q.get("title", k) for k, q in spec["methods"].items()],
                "selectable": data["team"] in teams and actor.role == "author",
            }
        )
    modules, prev = [], {}
    for team, key, v in sorted(catalog, key=lambda x: (x[0], x[1], center.number(x[2]))):
        m = catalog[team, key, v]
        previous = prev.get((team, key))
        available = {name: catalog[team, name, version] for name, version in m.get("imports", {}).items()}
        modules.append(
            {
                **_module_summary(m, {key: m, **available}),
                "team": team,
                "previous": previous and previous["version"],
                "changes": changes(previous, m) if previous else [],
            }
        )
        prev[team, key] = m
    return {
        "modules": modules,
        "agents": releases,
        "projects": projects,
        "lab": bool(lab),
    }


class _Replay:
    """Keep candidate assets in memory until a separately confirmed replay is committed."""

    def __init__(self, store):
        self.connection = store.connection
        self.blobs = {}

    def put(self, pid, data):
        key = digest(data)
        self.blobs[pid, key] = data
        return key

    def blob(self, pid, key):
        return self.blobs[pid, key]


def _agent_changes(before, after):
    updates = []
    for field, label in (
        ("goal", "交付目标"),
        ("guidance", "适用说明"),
        ("dependencies", "决策依赖"),
        ("decisionBindings", "决策与函数、动作的绑定"),
    ):
        if before.get(field) != after.get(field):
            updates.append("调整" + label)
    for field, label in (
        ("questions", "业务问题"),
        ("decisions", "决策"),
        ("methods", "业务方法"),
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
                op + label + " · " + (row.get("label") or row.get("title") or row.get("question") or k)
            )
    if before["selection"].get("options") != after["selection"].get("options"):
        updates.append("调整组件计算选项")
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
        "methods": [len(before["methods"]), len(after["methods"])],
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
    from .builder import runs

    actor.check("author")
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
    require(
        target["team"] == sel["team"] and target.get("ontologyLock"),
        "该版本不能用于本项目",
    )
    profile = original.get("bindingProfile", {})
    inputs = []
    for ref in dict.fromkeys(profile.get("inputs", {}).values()):
        d = original["docs"].get(ref)
        require(d and d["role"] == "input", "只能使用工作稿绑定的原始业务输入")
        inputs.append((d["name"], store.blob(pid, d["sha"])))
    require(inputs, "找不到原始输入，请从所选版本另建工作稿")
    sandbox = _Replay(store)
    created = runs.generate(
        sandbox,
        target,
        profile["scope"],
        inputs,
        actor,
        original["name"][:78] + " · v" + ver,
    )
    created["selection"]["releaseHash"] = fingerprint(target)
    summary = _compare(original, created)
    proof = fingerprint([actor.name, pid, fingerprint(original), fingerprint(target), summary])
    if mode == "preview":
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
        if actor != reauthorize():
            raise Forbidden("授权已变化，请刷新后重新比较")
        if Store._load(db, pid)["rev"] != original["rev"]:
            raise Conflict("项目已更新，请重新比较")
        if db.execute(
            "SELECT 1 FROM versions WHERE rev=1 AND json_extract(data,'$.upgradedFrom.proof')=?",
            (proof,),
        ).fetchone():
            raise Conflict("已创建过这份升级稿，请在项目列表打开")
        for (key, sha), blob in sandbox.blobs.items():
            require(key == created["id"] and store.put(key, blob) == sha, "输入文件复制失败")
        repo.attach_project(db, created, actor)
    return {"project": created["id"], "version": ver, "from": pid}
