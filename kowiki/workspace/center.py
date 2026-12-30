"""Module publication and project pins. Only reviewed definitions are shared. Facts stay in projects."""

from __future__ import annotations

import json
from copy import deepcopy

from ..ontology import Catalog, require
from ..registry import identifier, version
from ..sources import fingerprint

SCHEMA = """
CREATE TABLE IF NOT EXISTS ontology_versions(
    team TEXT NOT NULL, lab INTEGER NOT NULL, module TEXT NOT NULL, version TEXT NOT NULL,
    hash TEXT NOT NULL, body TEXT NOT NULL, data TEXT NOT NULL, actor TEXT NOT NULL, time TEXT NOT NULL,
    PRIMARY KEY(team, lab, module, version), UNIQUE(team, lab, module, body));
CREATE TABLE IF NOT EXISTS agent_modules(
    agent TEXT NOT NULL, lab INTEGER NOT NULL, module TEXT NOT NULL, version TEXT NOT NULL,
    hash TEXT NOT NULL, body TEXT NOT NULL, data TEXT NOT NULL, actor TEXT NOT NULL, time TEXT NOT NULL,
    PRIMARY KEY(agent, lab, module, version), UNIQUE(agent, lab, module, body));
"""
# No facts, evidence, conversations, approvals, or examples belong in this projection.
SPEC = (
    "goal",
    "guidance",
    "questions",
    "decisions",
    "dependencies",
    "decisionBindings",
    "decisionNotes",
    "methods",
    "delivery",
)


def spec(project):
    return {k: deepcopy(project[k]) for k in SPEC if k in project}


def number(v):
    return tuple(int(n) for n in version(v).split("."))


def increment(v):
    major, minor, patch = number(v)
    return f"{major}.{minor}.{patch + 1}"


def digest(data):
    # Include imported versions. A module using a changed dependency is a different release.
    return fingerprint({k: v for k, v in data.items() if k != "version"})


def _read(row):
    require(row is not None, "本体版本缺失，请恢复对应发布库")
    m = json.loads(row["data"])
    require(
        m["module"] == row["module"]
        and m["version"] == row["version"]
        and fingerprint(m) == row["hash"]
        and digest(m) == row["body"],
        "本体模块版本内容校验失败",
    )
    return m


CONTINUED = "continued"


def _scope(s):
    return (s["team"], int(s["lab"]))


def _line(s, module, pin=None):
    """Component modules share a team line. A learned Agent numbers its own `business` module.

    The marker is set when a draft is created. Drafts and releases from before it keep the team line,
    so their locks and digests stay as signed. Such a draft moves to its own line, marked CONTINUED,
    when it first references a shared ontology.
    """
    agent = pin.get("agent") if pin is not None else s["id"] if s.get("ownLine") else None
    if agent:
        require(agent == s.get("id", agent), "本体模块属于另一个 Agent")
        return "agent_modules", "agent=? AND lab=? AND module=?", (agent, int(s["lab"]), module)
    return "ontology_versions", "team=? AND lab=? AND module=?", (*_scope(s), module)


def stored(db, s, key, pin):
    table, where, values = _line(s, key, pin)
    return db.execute(f"SELECT * FROM {table} WHERE {where} AND version=?", (*values, pin["version"])).fetchone()


def resolve(db, s, lock):
    pins = lock["modules"]
    require(pins and fingerprint(pins) == lock["hash"], "本体选版摘要不匹配")
    out = {}
    for key, pin in pins.items():
        row = stored(db, s, key, pin)
        out[key] = _read(row)
        require(
            row["hash"] == pin["hash"] and pin.get("name", key) == (out[key].get("label") or key),
            "本体模块与 Agent 锁定的版本不一致",
        )
    for m in out.values():
        for dep, v in m.get("imports", {}).items():
            require(dep in out and out[dep]["version"] == v, "模块依赖与选版不一致")
    return out


def _releases(db, s, name):
    """An Agent published before it had its own line continues from the versions it already released."""
    for row in db.execute("SELECT json_extract(data,'$.ontologyLock.modules') pins FROM editions WHERE id=? AND lab=?",
                          (s["id"], int(s["lab"]))).fetchall():
        pin = json.loads(row["pins"] or "{}").get(name)
        if pin and "agent" not in pin:
            yield stored(db, s, name, pin)


def _next(db, s, module, initial):
    name = module["module"]
    table, where, values = _line(s, name)
    rows = db.execute(f"SELECT version,body,hash FROM {table} WHERE {where}", values).fetchall()
    if s.get("ownLine") == CONTINUED:
        rows.extend(_releases(db, s, name))
    content = digest(module)
    for row in rows:
        if row["body"] == content:
            require(
                row["hash"] == fingerprint({**module, "version": row["version"]}),
                "本体版本摘要异常",
            )
            return row["version"]
    if rows:
        previous = max((r["version"] for r in rows), key=number)
        if number(previous) >= number(initial):
            return increment(previous)
    return initial


def _meaning(x):
    """Ignore optional empty annotations added by the card editor when comparing a template."""
    if isinstance(x, dict):
        return {k: _meaning(v) for k, v in x.items() if k not in ("description", "identity") or v}
    if isinstance(x, list):
        return [_meaning(v) for v in x]
    return x


def plan(db, s, p, template):
    """Reuse identical modules across Agents. Resolve imports before assigning a new version."""
    modules = p["modules"]
    extra = modules.get("extension")
    if (
        extra
        and not any(extra.get(k) for k in ("objects", "links", "actions", "functions"))
        and not any(key.startswith("extension.") for key in p.get("decisions", {}))
        and not p.get("dependencies", {}).get("extension")
    ):
        del modules["extension"]
    pinned = s.get("ontologyLock")
    if pinned:
        saved = resolve(db, s, pinned)
        require(pinned.get("shared") == s.get("ontologyRef"), "发布版引用的共用本体与锁定记录不一致")
        # The plug-in may construct fields and tools, never reinterpret a reviewed definition.
        require(set(saved) == set(modules), "发布版模块与交付组件不一致")
        for key, m in saved.items():
            local = modules[key]
            require(
                set(local.get("imports", {})) == set(m.get("imports", {})),
                "交付组件依赖已改变",
            )
            expected = {**local, "version": m["version"]}
            if "imports" in m:
                expected["imports"] = m["imports"]
            require(expected == m, "交付组件已改变本体定义，请加载原版本")
        require(spec(p) == s["agentSpec"], "交付组件已改变 Agent 定义")
        p["modules"] = saved
        p.update(deepcopy(s["agentSpec"]))
        return pinned
    pins, visiting = {}, set()

    def bind(key):
        if key in pins:
            return
        require(key in modules and key not in visiting, "本体模块依赖缺失或形成循环")
        visiting.add(key)
        m = modules[key]
        require(m.get("module") == identifier(key), "模块名称与标识不一致")
        for dep in m.get("imports", {}):
            bind(dep)
            m["imports"][dep] = pins[dep]["version"]
        initial = template.get(key, {}).get("version", "1.0.0")
        if key in template and _meaning(m) != _meaning(template[key]):
            initial = increment(initial)
        m["version"] = _next(db, s, m, initial)
        pins[key] = {
            "version": m["version"],
            "hash": fingerprint(m),
            "name": m.get("label") or key,
            **({"agent": s["id"]} if s.get("ownLine") else {}),
        }
        visiting.remove(key)

    for key in modules:
        bind(key)
    # Validate the reusable modules on their own, before attaching any Agent decisions.
    Catalog(modules, {})
    return {"hash": fingerprint(pins), "modules": {key: pins[key] for key in modules},
            **({"shared": deepcopy(s["ontologyRef"])} if s.get("ontologyRef") else {})}


def freeze(db, s, p, actor, stamp):
    """Insert modules in the very transaction that publishes the Agent."""
    lock = p["selection"]["ontology"]
    require(lock == s["submission"]["ontology"], "本体选版已变化，请撤回后重新核对")
    for key, pin in lock["modules"].items():
        m = p["modules"][key]
        require(
            m["version"] == pin["version"] and fingerprint(m) == pin["hash"],
            "锁定内容已发生变化",
        )
        table, where, values = _line(s, key, pin)
        row = db.execute(f"SELECT * FROM {table} WHERE {where} AND (version=? OR body=?)",
                         (*values, pin["version"], digest(m))).fetchone()
        if row:
            require(_read(row) == m, "其他 Agent 已发布冲突版本，请重新核对")
        else:
            columns = "agent,lab,module" if table == "agent_modules" else "team,lab,module"
            db.execute(
                f"INSERT INTO {table}({columns},version,hash,body,data,actor,time) VALUES(?,?,?,?,?,?,?,?,?)",
                (
                    *values,
                    pin["version"],
                    pin["hash"],
                    digest(m),
                    json.dumps(m, ensure_ascii=False, allow_nan=False),
                    actor.name,
                    stamp,
                ),
            )
    require(resolve(db, s, lock) == p["modules"], "本体发布校验未通过")
    s["ontologyLock"] = lock
    s["agentSpec"] = spec(p)


def copy(src, dst, s, lock):
    """Transfer exactly the pinned rows, for an isolated review workspace."""
    for key, pin in lock["modules"].items():
        table = _line(s, key, pin)[0]
        dst.execute(f"INSERT OR IGNORE INTO {table} VALUES(?,?,?,?,?,?,?,?,?)", tuple(stored(src, s, key, pin)))


def released(db, key, ver, lab, expected=None):
    row = db.execute(
        "SELECT * FROM editions WHERE id=? AND version=? AND lab=?",
        (key, ver, int(lab)),
    ).fetchone()
    require(row is not None, "找不到项目所用的 Agent 版本")
    data = json.loads(row["data"])
    require(
        fingerprint(data) == row["hash"]
        and (not expected or expected == row["hash"])
        and data["id"] == key
        and data["team"] == row["team"]
        and data["version"] == ver
        and data["lab"] == bool(lab),
        "Agent 发布记录校验失败",
    )
    return data


def _bound(db, p):
    sel = p["selection"]
    require(sel.get("releaseHash"), "缺少 Agent 发布摘要")
    release = released(db, sel["agent"], sel["version"], p["demo"], sel["releaseHash"])
    delivery = release["agentSpec"].get("delivery")
    options = {c["key"]: c["value"] for c in release["items"].values() if c["kind"] == "option"}
    require(
        sel.get("workshop") == release["connector"]["version"]
        and sel.get("options") == options
        and sel.get("deliveryHash") == (fingerprint(delivery) if delivery else None)
        and sel.get("methods") == {k: m["version"] for k, m in release["agentSpec"]["methods"].items()}
        and release["ontologyLock"] == sel["ontology"]
        and release.get("wiki") == sel.get("wiki") == (p.get("deliveryPlan") or {}).get("wiki")
        == (p.get("agentRun") or {}).get("wiki")
        and release["team"] == sel["team"]
        and release["name"] == sel["agentName"]
        and fingerprint(release["items"]) == sel["definition"]
        and (
            p.get("kind") == "generic"
            and not p.get("application")
            and release["connector"]["id"] == "generic"
            and sel.get("capabilities", {}) == release.get("capabilityPins", {})
            if release.get("mode") == "grow"
            else release["connector"]["app"] == p["application"]
        ),
        "项目与 Agent 发布版不一致",
    )
    return {**release["agentSpec"], "modules": resolve(db, release, sel["ontology"])}


def trial_basis(p):
    sel = p["selection"]
    return fingerprint([p["modules"], spec(p), sel["trialOntology"], sel["agentDigest"],
                        sel["trialRev"], p["trialDefinition"]])


def _check_trial(p):
    sel = p["selection"]
    if "trialRev" in sel:
        require(p["demo"] and "releaseHash" not in sel and "ontology" not in sel
                and sel.get("trialBasis") == trial_basis(p), "试做定义已发生变化，请按原版重新试做")


def project_record(db, p):
    """Persist a reference, never an editable private copy of the released ontology or Agent."""
    _check_trial(p)
    if "ontology" not in p["selection"]:
        return p
    bound = _bound(db, p)
    require(
        bound == {**spec(p), "modules": p["modules"]},
        "已发布的业务定义不能在项目内修改",
    )
    return {k: v for k, v in p.items() if k not in bound}


def hydrate(db, p):
    _check_trial(p)
    if "ontology" in p["selection"]:
        require(not (set(p) & {*SPEC, "modules"}), "项目不能覆盖已锁定的业务定义")
        p.update(_bound(db, p))
    return p
