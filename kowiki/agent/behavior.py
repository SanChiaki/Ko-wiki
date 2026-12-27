"""Read-only, typed decision requests shared by learning checks and held-out exercises."""
from __future__ import annotations

from .. import registry
from ..ontology import require, text, values_match

STATES = {
    "fact": "有依据",
    "conditional": "有条件",
    "unknown": "待补证",
    "outside": "不适用",
}
SCALAR = {"string", "number", "integer", "boolean"}
PROMPT = """独立回放一个业务判断。给定的 input 是本次全部事实，未给字段不能当作确定值。按 materials 中的规则逻辑执行，判断冲突、前提、上游约束和单位。只求所选决策的一个属性，答案对错将由外部程序检查。不能猜测标准答案。不要在没有依据时作无条件承诺。数值不得混入字符串和单位，输出与定义同类型。返回判断状态时 value 填 null。判断未知或范围外时 value 也须为 null。引用本次输入的完整字段标识。
请先列出引用和简短的可复核依据，再据此填写状态与结果。按下列键顺序输出，状态与结果必须和依据中的结论一致。
{"used":["完整输入键"],"reason":"用给定输入说明依据、边界及所问属性的结论","status":"fact或conditional或unknown或outside","value":对应类型的值或null}。"""


def order(decisions, requested):
    """Compute a deterministic dependency closure. Cycles stay explicit and cannot provide evidence."""
    done, active, cycles, result = set(), [], set(), []

    def visit(key):
        require(key in decisions, "所需判断未定义")
        if key in active:
            cycles.update(active[active.index(key) :])
            return
        if key in done:
            return
        active.append(key)
        for other in decisions[key].get("depends", []):
            visit(other)
        active.pop()
        done.add(key)
        result.append(key)

    for key in requested:
        visit(key)
    return result, sorted(cycles)


def schema(brief, *, outputs=False):
    fields = {}
    results = {}
    decisions = brief["decisions"]
    for key, d in decisions.items():
        chain, cycles = order(decisions, [key])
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
        # A result may live on an output object shared by several decisions. Bind
        # the path to its producing decision, never match by title or field name.
        if outputs:
            for dest in d.get("outputs", []):
                obj = brief["objects"].get(dest)
                if not obj:
                    continue
                for field, spec in obj["fields"].items():
                    kind = spec.get("type", "string")
                    if kind not in SCALAR:
                        continue
                    uid = key + "/output/" + dest + "." + field
                    results[uid] = {
                        "id": uid, "decision": key,
                        "label": d["label"] + " · " + obj["label"] + " · " + spec.get("label", field),
                        "unit": spec.get("unit", ""), "type": kind,
                        "numeric": kind in ("integer", "number"), "keys": list(dict.fromkeys(keys)),
                        "cycles": cycles,
                    }
    return fields, results


def request(brief, fields, results, obj, result, given):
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
    chain, _ = order(brief["decisions"], [obj])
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


def validate(answer, job):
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


def prompt_for(job):
    from .authoring.session import POLICY, encode

    target = (
        '本题只判断状态。用 status 返回英文状态码，value 必须为 JSON null，不能写状态文字。'
        if "choices" in job["output"] else
        '本题只回答 output.id 指定的属性。若理由中该属性仍无法确定且也没有依据作条件估计，'
        '请用 unknown 和 JSON null，不要把已知的其他属性或中间结果填给它。'
    )
    prompt = POLICY + "\n" + PROMPT + "\n" + target + "\n材料\n" + encode(job)
    require(len(prompt.encode()) <= 160000, "单次回放材料过长")
    return prompt


def verify_reply(key, answer, receipt):
    require(isinstance(answer, str) and isinstance(receipt, dict) and key == receipt.get("input_sha256")
            and receipt.get("output_sha256") == registry.digest(answer.encode()), "回放回执发生变化")
