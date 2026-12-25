"""Independent method exercises for learned agents, separated from expected results.

No workbook, current project values, previous examples, grader labels, scores or expected
answers enter a method exercise. One case per request, cached by the complete input.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from .. import registry
from ..adaptive import author, planning
from ..agent import dsh
from ..agent.authoring.session import POLICY, encode, load, save
from ..ontology import require, text, values_match
from ..sources import fingerprint

STATES = {
    "fact": "有依据",
    "conditional": "有条件",
    "unknown": "待补证",
    "outside": "不适用",
}
SCALAR = {"string", "number", "integer", "boolean"}
PROMPT = """独立回放一个业务判断。给定的 input 是本次全部事实，未给字段不能当作确定值。按 materials 中的规则逻辑执行，判断冲突、前提、上游约束和单位。只求所选决策的一个属性，答案对错将由外部程序检查。不能猜测标准答案。不要在没有依据时作无条件承诺。数值不得混入字符串和单位，输出与定义同类型。返回判断状态时 value 填 null。判断未知或范围外时 value 也须为 null。引用本次输入的完整字段标识。
输出 {"status":"fact或conditional或unknown或outside","value":对应类型的值或null,"reason":"用给定输入说明理由和边界","used":["完整输入键"]}。"""


def describe(p):
    if "inferredInputs" not in p:
        return {}, {}
    return schema(author.project(p))


def schema(brief):
    fields = {}
    results = {}
    decisions = brief["decisions"]
    for key, d in decisions.items():
        chain, cycles = planning.order(decisions, [key])
        keys = []
        for name in chain:
            for ident in decisions[name]["inputs"]:
                obj = brief["objects"][ident]
                for attr, meta in obj["fields"].items():
                    if meta.get("type", "string") not in SCALAR:
                        continue
                    uid = ident + "." + attr
                    fields[uid] = {
                        "type": meta.get("type", "string"),
                        "label": obj["label"] + " · " + meta.get("label", attr),
                        "unit": meta.get("unit", ""),
                    }
                    keys.append(uid)
        for attr, meta in {
            **d["results"],
            "/state": {"label": "判断状态", "type": "string"},
        }.items():
            kind = meta.get("type", "string")
            if kind not in SCALAR:
                continue
            uid = key + "." + attr if attr != "/state" else key + attr
            results[uid] = {
                "id": uid,
                "decision": key,
                "label": d["label"] + " · " + meta.get("label", attr),
                "unit": meta.get("unit", ""),
                "type": kind,
                "numeric": kind in ("integer", "number"),
                "keys": list(dict.fromkeys(keys)),
                "cycles": cycles,
            }
            if attr == "/state":
                results[uid]["choices"] = list(STATES.values())
    return fields, results


def _make(brief, fields, results, obj, result, given):
    meta = results.get(result)
    require(meta and meta["decision"] == obj, "回放结果未关联到所选决策")
    require(
        not meta["cycles"] and set(given) <= set(meta["keys"]),
        "输入不是该决策或上游判断的已声明属性，或依赖存在循环",
    )
    inputs = {}
    for k, v in given.items():
        require(
            v is None or values_match(v, fields[k]["type"]),
            "回放输入类型不符 · " + fields[k]["label"],
        )
        inputs[k] = {**fields[k], "value": v}
    chain, _ = planning.order(brief["decisions"], [obj])
    return {
        "decision": obj,
        "output": {k: v for k, v in meta.items() if k != "keys"},
        "materials": {
            name: {
                k: d[k] for k in ("label", "goal", "functions", "depends", "methodRefs")
            }
            for name in chain
            for d in [brief["decisions"][name]]
        },
        "guidance": brief["guidance"],
        "input": inputs,
    }


def _validate(answer, job):
    require(
        type(answer) is dict
        and set(answer) == {"value", "status", "reason", "used"}
        and answer["status"] in STATES
        and text(answer["reason"])
        and len(answer["reason"]) <= 1000,
        "业务回放答复的状态或理由不完整",
    )
    require(
        isinstance(answer["used"], list) and set(answer["used"]) <= job["input"].keys(),
        "回放引用了未提供的输入",
    )
    if answer["status"] == "fact":
        require(
            any(job["input"][k]["value"] is not None for k in answer["used"]),
            "事实判断必须引用已知值",
        )
    out = job["output"]
    state = "choices" in out
    if state or answer["status"] in ("unknown", "outside"):
        require(answer["value"] is None, "状态与结果不一致")
    else:
        require(values_match(answer["value"], out["type"]), "返回值与业务属性类型不符")
    return STATES[answer["status"]] if state else answer["value"]


def _run(folder, job):
    from ..workspace.exclusive import exclusive

    prompt = POLICY + "\n" + PROMPT + "\n材料\n" + encode(job)
    require(len(prompt.encode()) <= 160000, "单次回放材料过长")
    key = registry.digest(prompt.encode())
    path = folder / (key + ".json")
    with exclusive((folder, key)):
        if path.is_file():
            raw = load(path)
            answer, receipt = raw["answer"], raw["receipt"]
        else:
            answer, receipt = dsh.run(prompt, timeout=300)
        require(
            key == receipt["input_sha256"]
            and receipt["output_sha256"] == registry.digest(answer.encode()),
            "回放回执发生变化",
        )
        obj = json.loads(re.sub(r"^```(?:json)?\s*|\s*```$", "", answer.strip()))
        actual = _validate(obj, job)
        if not path.is_file():
            save(path, {"answer": answer, "receipt": receipt})
    return {
        "value": actual,
        "reason": obj["reason"],
        "used": obj["used"],
        "status": obj["status"],
        "receipt": receipt,
        "methodRefs": job["materials"][job["decision"]]["methodRefs"],
    }


def replay(store, s, p, cases):
    from ..workspace.providers import builder_allowed

    require(
        dsh.configured() and builder_allowed(s["team"]), "本团队未获准调用规则逻辑回放"
    )
    folder = store.root / "behavior" / registry.identifier(s["id"])
    return exercises(author.project(p), cases, folder)


def exercises(brief, cases, folder):
    """Exercise a portable definition, without an application, project or answer sheet."""
    fields, results = schema(brief)
    output = {}
    # Deliberately extract only the four request fields before constructing any prompt.
    requests = [
        (i, r["object"], r["result"], deepcopy(r["input"]))
        for i, r in enumerate(cases)
        if r["kind"] == "behavior"
    ]
    for i, obj, key, given in requests:
        try:
            job = _make(brief, fields, results, obj, key, given)
            output[i] = _run(folder, job)
        except (ValueError, KeyError, TypeError, IndexError) as e:
            output[i] = {"error": str(e)[:280]}
    return output


def support(p):
    """Group the actual rendered trace by page for the independent source review."""
    from ..workspace.model import resolve

    data = resolve(p)
    prompts = {}
    for pg in data["pages"]:
        group = []
        citations = []
        logic = []

        def register(table, item):
            if item not in table:
                table.append(item)
            return table.index(item) + 1

        for item in pg["items"]:
            t = data["trace"][item["token"]]
            if t["status"] in ("linked", "template"):
                continue
            sources = []
            reasons = []
            for key in t["path"]:
                f = data["facts"][key]
                if f.get("logic"):
                    reasons.append(register(logic, f["logic"]))
                for ev in f.get("evidence", []):
                    doc = p["docs"].get(ev.get("ref"), {})
                    if (
                        doc.get("role") != "input"
                        or not doc.get("sha")
                        or doc["sha"] != ev.get("sha")
                    ):
                        continue
                    summary = {
                        k: ev[k]
                        for k in (
                            "ref",
                            "sha",
                            "name",
                            "location",
                            "value",
                            "column",
                            "header",
                            "columns",
                            "rows",
                            "resultSha",
                        )
                        if k in ev
                    }
                    sources.append(register(citations, summary))
            value = t["value"] or " → ".join(
                data["trace"][v]["value"] for v in t["endpoints"]
            )
            group.append(
                {
                    "token": item["token"],
                    "label": t["label"],
                    "value": value,
                    "status": t["status"],
                    "sources": list(dict.fromkeys(sources)),
                    "why": list(dict.fromkeys(reasons)),
                    "eligible": bool(
                        sources and t["path"] and t["origin"]["type"] == "template"
                    ),
                }
            )
        if group:
            record = {
                "title": pg["title"],
                "page": pg["number"],
                "items": group,
                "sources": citations,
                "logic": logic,
            }
            prompts[pg["id"]] = {**record, "hash": fingerprint(record)}
    return prompts


def can_sign(group):
    """Derive review availability from the evidence, never from a client vote."""
    items = group.get("items")
    return bool(items) and all(item.get("eligible") is True for item in items)


def sign(store, s, b, actor, generated, prompts, *, current):
    """A vote is limited to evidence support. It cannot change a claim, a method test or a critical gap."""
    from ..workspace.store import now, short

    votes = deepcopy(b.get("support", {}))
    require(
        type(votes) is dict and votes.keys() <= prompts.keys(),
        "请在本次独立回放上核对来源",
    )
    approved = {}
    if not votes and not b.get("validation"):
        return approved
    require(
        current
        and current["scope"] == b["scope"]
        and b.get("validation") == current["id"]
        and registry.digest(generated) == current["deck"],
        "核对内容已变化，请重新查看独立稿",
    )
    old = json.loads(store.blob(s["id"], current["report"]))
    prior = old.get("sourceReview", {})
    require(prior.keys() == prompts.keys(), "来源页已变化，请重新验收")
    retained = {}
    for pg, group in prompts.items():
        previous = prior[pg]
        if (
            pg not in votes
            and previous.get("review", {}).get("by") == actor.name
            and group["hash"] == previous["hash"]
        ):
            retained[pg] = deepcopy(previous["review"])
            votes[pg] = {**retained[pg], "checked": True}
    for pg, review in votes.items():
        group = prompts[pg]
        require(
            type(review) is dict
            and review.get("hash") == group["hash"] == old["sourceReview"][pg]["hash"]
            and review.get("checked") is True,
            "本页来源已变化，请重新核对",
        )
        # Carry forward the exact signature. No implicit renewal of a prior vote.
        check = retained.get(pg) or {
            "reason": short(review.get("reason"), 720),
            "by": actor.name,
            "time": now(),
            "hash": group["hash"],
        }
        require(
            can_sign(group),
            "缺乏可回查的输入，不能签认本页依据",
        )
        group["review"] = check
        approved.update({r["token"]: check for r in group["items"]})
    return approved
