"""Choose authorized results by business meaning; only the server materializes operands."""

from __future__ import annotations

import re
from copy import deepcopy

from ..ontology import require, text
from ..runtime import Host
from ..sources import fingerprint
from ..workspace.store import Conflict, Forbidden, encode, now, short, uid
from . import binding, catalog, reasoning


def _mentions(goal, v):
    return re.search(r"(?<![a-zA-Z0-9])" + re.escape(v) + r"(?![a-zA-Z0-9])", goal, re.IGNORECASE) is not None


def _pick(s, goal, cards):
    available = {
        c["returns"]: {v["capability"] for v in cards if v["returns"] == c["returns"]} for c in cards
    }

    def check(p):
        require(
            set(p) == {"requests", "gaps"} and isinstance(p["requests"], list) and len(p["requests"]) <= 6,
            "请最多选六项必要成果",
        )
        require(
            isinstance(p["gaps"], list) and all(text(t) and len(t) <= 250 for t in p["gaps"]), "请列出缺口"
        )
        seen = set()
        for r in p["requests"]:
            require(
                set(r) == {"returns", "capability", "reason"}
                and r["returns"] not in seen
                and r["capability"] in available.get(r["returns"], set())
                and text(r["reason"])
                and len(r["reason"]) <= 450,
                "仅可选择能产生目标的已授权版本，每项成果一次",
            )
            seen.add(r["returns"])
        require(seen or p["gaps"], "没有可执行项时说明原因")

    return reasoning.ask(
        s,
        goal,
        """从业务目标反查所需的最少成果，先按 returns 确定成果类型，再从切实匹配的能力中选合适的实现。一个成果可同时生成图、表与说明，切勿因此重复选取。只要已确认输入的呈现就不要另做设计或改造；需要决定新关系但没有依据时列为缺口。不确定范围、目标有歧义或没有能力时只列缺口。不要给出参数、地址或未经要求的其他功能。
每项能力的 inputCheck 来自本次获授权的项目快照。complete 代表已唯一定位并存在要求的字段，不要再要求提供这些字段或重复核对已给出的身份。归属、方向及单位将在工具执行时由宿主核实。blocked 代表所需输入尚缺，若目标明确可以列出需要的能力和缺口，但不能承诺已出结果。
输出 {"requests":[{"returns":"成果的完整属性引用","capability":"能力含版本","reason":"为何需要及条件"}],"gaps":["需澄清的问题"]}。""",
        {"available": cards, "release": s["selection"].get("version", "草稿")},
        check,
    )


def _perform(store, s, actor, spec, target, reauthorize):
    pid = s["id"]
    binding = spec.tool.binding
    handle = target["target"]
    version = target["snapshot"]

    def enough(who, cap, obj):
        return (
            who == actor.name
            and obj == handle
            and cap == binding
            and (not reauthorize or actor == reauthorize())
            and catalog.permitted(spec, actor, pid, target["scope"])
        )

    def load(*_):
        return version, catalog.params(spec, target)

    def current(who, cap, obj, snapshot):
        live = store.get(pid)
        return (
            live["rev"] == s["rev"]
            and snapshot == version
            and catalog.identity_snapshot(live, spec, catalog.source(live, spec), target["scope"]) == version
        )

    def calculate(args):
        value = spec.tool.calculate(deepcopy(args))
        require(len(encode(value).encode()) <= 262144, "结果过大")
        require(spec.verify(args, deepcopy(value)) is True, "工具结果未通过定义校验")
        return value

    def record(who, event):
        key = uid("result")
        with store.connection(write=True) as db:
            live = store._load(db, pid)
            if event["state"] == "preview" and live["rev"] != s["rev"]:
                raise Conflict("输入发生变化，本次结果失效")
            info = {
                **event,
                "id": key,
                "rev": s["rev"],
                "actor": who,
                "time": now(),
                "pin": spec.describe()["pin"],
                "scope": target["scope"],
                "implementation": spec.implementation,
            }
            db.execute("INSERT INTO tool_receipts(project,id,data) VALUES (?,?,?)", (pid, key, encode(info)))
        return key

    host = Host(authorize=lambda *_: False, verify=lambda *_: False, functions={binding: calculate})
    client = host.tools(spec.catalog, allowed=enough, load=load, current=current, record=record)
    result = client.request(actor.name, {"capability": binding, "target": handle})
    return result


def _inputs(store, s, specs, actor, goal):
    # Only disclose exact, already supplied identifiers and a presence check.
    # Many tools may read the same workbook, which is opened once per request.
    cache = {}
    cards = []
    choices = {}
    for name, spec in specs.items():
        card = {**spec.describe(), **binding.instructions(s, name)}
        try:
            candidates = list(
                catalog.locate(
                    store,
                    s,
                    spec,
                    actor,
                    cache,
                    matches=lambda values: all(_mentions(goal, v) for v in values),
                )
            )
            require(
                len(candidates) == 1,
                "任务需要能定位唯一实例的范围，请写出 " + "、".join(spec.identity.values()),
            )
            t = candidates[0]
            require(not t["missing"], "需要补证 · " + "、".join(t["missing"]))
            card["inputCheck"] = {"state": "complete", "scope": t["scope"], "rows": len(t["rows"])}
            choices[name] = t
        except (Conflict, Forbidden):
            raise
        except (ValueError, KeyError) as issue:
            # Report safe schema information only, never another identity or a host error.
            text_issue = str(issue)[:220] if type(issue) is ValueError else "未能核对输入工作表"
            card["inputCheck"] = {"state": "blocked", "reason": text_issue}
        cards.append(card)
    return cards, choices


def preview(store, s, actor, b, *, reauthorize=None):
    actor.check("user", "developer")
    require(
        set(b) - {"requirement"} == {"kind", "goal", "authorized", "rev"} and b["authorized"] is True,
        "只接受已授权的任务描述",
    )
    goal = short(b["goal"], 900)
    specs = catalog.allowed_specs(s, actor)
    question = b.get("requirement")
    if question:
        require(question in s["questions"], "请使用本项目的交付要求")
        specs = {k: v for k, v in specs.items() if binding.instructions(s, k).get("requirement") == question}
    require(specs, "当前项目没有可调用的已绑定能力，请核对版本与项目授权")
    cards, choices = _inputs(store, s, specs, actor, goal)
    proposal, receipt = _pick(s, goal, cards)
    result = {
        "id": uid("plan"),
        "goal": goal,
        "model": receipt,
        "proposedBy": actor.name,
        "time": now(),
        "gaps": proposal["gaps"],
        "items": [],
        "rev": s["rev"],
    }
    checked = {c["capability"]: c["inputCheck"] for c in cards}
    result.update(inputs=checked, requirement=question)
    for r in proposal["requests"]:
        name = r["capability"]
        spec = specs[name]
        entry = {**r, "name": spec.tool.label, **binding.instructions(s, name)}
        result["items"].append(entry)
        try:
            require(name in choices, checked[name].get("reason", "输入尚待核实"))
            t = choices[name]
            entry.update(scope=t["scope"], source=t["source"], target=t["target"])
            card = spec.describe()
            key = "artifact" + fingerprint([name, t["snapshot"]])[:20]
            reused = s.get("artifacts", {}).get(key)
            if reused and reused["status"] != "withdrawn":
                check_current(store, s, reused, actor)
                entry.update(ref=key, reused=True)
                continue
            calculated = _perform(store, s, actor, spec, t, reauthorize)
            value = calculated["value"]
            artifact = {
                "key": key,
                "status": "preview",
                "card": card,
                "goal": goal,
                "reason": r["reason"],
                "value": value,
                "links": binding.instructions(s, name),
                "digest": fingerprint(value),
                "receipt": calculated["receipt"],
                "snapshot": t["snapshot"],
                "scope": t["scope"],
                "evidence": t["evidence"],
                "target": t["target"],
                "by": actor.name,
            }
            from .material import make

            make(artifact)
            entry.update(ref=key, artifact=artifact, reused=False)
        except (Conflict, Forbidden):
            raise
        except (ValueError, TypeError, KeyError, IndexError, ArithmeticError) as exc:
            entry["blocked"] = (
                str(exc)[:250] if type(exc) is ValueError else "输入或返回结构不符合已登记的契约"
            )
        except (RuntimeError, OSError, TimeoutError):
            entry["blocked"] = "工具执行失败，未生成可采用的预览"
    return result


def check_current(store, s, artifact, actor):
    spec = catalog.allowed_specs(s, actor).get(artifact["card"]["capability"])
    require(spec and spec.describe() == artifact["card"], "原绑定版本或权限发生变化，请重新选择")
    docs = catalog.source(s, spec)
    require(catalog.permitted(spec, actor, s["id"], artifact["scope"]), "当前身份没有该范围的采用权限")
    require(
        artifact["snapshot"] == catalog.identity_snapshot(s, spec, docs, artifact["scope"]),
        "来源已变更，请重新执行",
    )
    require(fingerprint(artifact["value"]) == artifact["digest"], "预览结果已改变")
    return spec


def record(store, s, plan, actor):
    for row in plan["items"]:
        a = row.pop("artifact", None)
        if a:
            check_current(store, s, a, actor)
            s.setdefault("artifacts", {})[a["key"]] = a
    s.setdefault("workOrders", []).append(plan)
    return "推演所需成果 · " + plan["goal"][:60]
