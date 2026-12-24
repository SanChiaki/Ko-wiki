"""DORA records knowledge. Every adoption requires explicit, audited developer review."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

from .. import acquisition, dora, registry
from ..ontology import require
from ..sources import fingerprint
from . import files, model
from .store import Forbidden, now, short, uid

GUIDE = {
    "D": ("决策", "这次究竟要做什么决定？", "请列出可能结论、适用范围和做对的标准。哪些情况必须暂缓决定？"),
    "O": ("对象", "判断前，要核实哪些对象与数据？", "请说明关键属性、规格、单位、取数位置。两个来源不一致时以什么为准？"),
    "R": ("规则", "哪些条件会改变结论？", "请区分硬约束和偏好。举一个只变更一项条件、决定就会翻转的反例。"),
    "A": ("动作", "不同结论各自触发什么动作？", "说明写入哪份交付件、影响哪些后续判断，以及谁可以批准或提出补证。"),
}
STEPS = tuple(GUIDE)


def response_options(step, seed):
    """Describe the admissible expert responses without endorsing the draft."""
    limit = 300 if step == "D" else 1400
    text = seed.get("text", "")
    choices = {}
    if text.strip():
        if not seed.get("clipped") and len(text.strip()) <= limit:
            choices["ok"] = {
                "label": "确认原文" if seed.get("basis") == "doc" else "确认草稿",
                "copy": True,
            }
        choices.update(
            fixed={"label": "修正", "note": True},
            removed={"label": "排除原说法", "note": True},
        )
    choices["added"] = {"label": "专家补充"}
    return {"limit": limit, "choices": choices}


def view(row):
    """Old and new interviews use the same policy without rewriting saved evidence."""
    return {
        **row,
        "responseOptions": {
            key: response_options(key, seed) for key, seed in row.get("prompts", {}).items()
        },
    }


def find(s, key):
    row = next((x for x in s["conversations"] if x["id"] == key), None)
    require(row, "访谈不存在")
    return row


def _draft(s, oid, evidence):
    """Suggest what to verify. A schema prompt is a guess, never a second expert."""
    g, agent = model.reference_views(s)
    obj = g["objects"][oid]
    labels = {k: v.get("label", k) for k, v in g["objects"].items()}
    qs = [
        q["question"]
        for key, q in agent["questions"].items()
        if model.question_object(key.split(".")[0], q) == oid
    ]
    incoming, outgoing = [], []
    for l in g["links"].values():
        if l.get("role") not in ("input", "output"):
            continue
        a, b = (l["to"], l["from"]) if l["role"] == "input" else (l["from"], l["to"])
        if b == oid:
            props = g["objects"][a].get("properties", {})
            fields = l.get("fields") or {}
            keys = [props.get(k, {}).get("label", k) for k in fields]
            incoming.append(labels[a] + ("（" + "、".join(keys) + "）" if keys else ""))
        if a == oid:
            outgoing.append(labels[b])
    statements = [g["functions"].get(k, {}).get("statement") for k in obj.get("functions", [])]
    actions = [g["actions"].get(k, {}).get("does") for k in obj.get("actions", [])]
    prompts = {
        "D": "；".join(qs) or labels[oid],
        "O": "、".join(dict.fromkeys(incoming)),
        "R": "。".join(v for v in statements if v) or obj.get("description", ""),
        "A": "。".join(v for v in actions if v) or ("影响" + "、".join(outgoing) if outgoing else ""),
    }
    result = {
        k: {"text": (v or "")[:1200], "basis": "guess", "source": "当前本体定义，待专家验证"}
        for k, v in prompts.items()
    }
    if qs:
        result["D"]["source"] = "Agent 定义中的业务问题，待专家验证"
    if evidence and evidence.get("value") not in (None, ""):
        e = evidence
        result["R"] = {
            "text": str(e["value"])[:1200],
            "basis": "doc",
            "source": e["name"] + " · " + e["location"],
            "clipped": len(str(e["value"])) > 1200,
        }
    return result


def start(store, s, body, actor):
    actor.check("developer")
    oid = short(body.get("object"), 140)
    graph, agent = model.reference_views(s)
    obj = graph["objects"].get(oid)
    decision = any(
        q.get("decision") and model.question_object(key.split(".")[0], q) == oid
        for key, q in agent["questions"].items()
    )
    require(obj and (obj.get("role") == "decision" or decision), "访谈须绑定已声明的决策事项")
    title = short(body.get("title") or obj.get("label") or oid, 120)
    row = {
        "id": uid("interview"),
        "object": oid,
        "title": title,
        "author": actor.name,
        "status": "draft",
        "simulation_only": body.get("simulation_only") is True,
        "answers": {},
        "log": [],
        "time": now(),
        "base": fingerprint(model.reference_modules(s)),
    }
    if body.get("ref"):
        require(
            s["docs"].get(body["ref"], {}).get("role") in ("history", "input", "reference"),
            "访谈不能引用验收对照",
        )
        row["ref"] = body["ref"]
        row["evidence"] = files.evidence(store, s, body["ref"], body.get("location"), runtime=False)
    row.update(prompts=_draft(s, oid, row.get("evidence")), verdicts={})
    s["conversations"].insert(0, row)
    return "发起专家访谈"


def _proposal(row, *, legacy=False):
    """Use the existing DORA validator and projection. Only the method is releaseable here.

    Never replace real object, action or function definitions from interview prose.
    """
    module, obj = row["object"].split(".", 1)
    a = row["answers"]
    card = {
        "id": row["id"],
        "status": "confirmed",
        "object_type": obj,
        "label": row["title"],
        "decision": a["D"],
        "done_when": row["accept"],
        "confirmed_by": [row["author"]],
        "confirmed_on": row["submitted"][:10],
        "method": "需要核对的对象与来源\n\n"
        + a["O"]
        + "\n\n判断条件、取舍与例外\n\n"
        + a["R"]
        + ("\n\n输出与后续操作\n\n" if legacy else "\n\n输出与后续动作\n\n")
        + a["A"],
    }
    if row.get("simulation_only"):
        # Simulated answers are never attributed to a real confirming expert.
        card.update(status="interviewing", simulation_only=True)
        card.pop("confirmed_by")
        card.pop("confirmed_on")
    errors = [p.message for p in dora.check_card(Path(card["id"] + ".yaml"), card) if p.level == "error"]
    require(not errors, " / ".join(errors))
    proposal = acquisition.Proposal(module, {"module": module})
    proposal.add(card)
    method = proposal.render()["methods/" + card["id"] + ".md"]
    return card, method


def update(store, s, body, actor):
    actor.check("developer")
    op = body["op"]
    if op == "start":
        return start(store, s, body, actor)
    row = find(s, body.get("id"))
    if op in ("answer", "submit"):
        if row["author"] != actor.name:
            raise Forbidden("只能修改本人发起的访谈")
        require(row["status"] in ("draft", "returned"), "请勿修改已提交的访谈")
        if op == "answer":
            step = body.get("step")
            require(step in STEPS, "请选择 D、O、R 或 A")
            prompt = row["prompts"][step]
            form = response_options(step, prompt)
            answer = short(body.get("answer"), form["limit"])
            verdict = body.get("verdict", "added")
            require(isinstance(verdict, str) and verdict in form["choices"], "请根据完整内容选择确认结果")
            choice = form["choices"][verdict]
            note = short(body.get("note", ""), 500, empty=True)
            if choice.get("copy"):
                require(
                    answer == prompt["text"].strip(),
                    "确认原文时请保留原文。修改后请选择修正",
                )
            if choice.get("note"):
                require(note, "请写明修正或排除原文的理由")
            source = {
                "basis": "expert" if verdict == "added" else prompt["basis"],
                "verdict": verdict,
                "note": note,
            }
            source["category"] = dora.category(source)
            if row.get("simulation_only"):
                source.update(basis="simulation", category="pending")
            if body.get("question"):
                row.setdefault("questions", {})[step] = short(body["question"], 1000)
            row["answers"][step] = answer
            row["verdicts"][step] = source
            row["log"].append({"step": step, "answer": answer, "time": now(), "verification": source})
            # A returned revision must submit a fresh proposal, never a stale digest.
            for key in ("card", "proposal", "digest"):
                row.pop(key, None)
            return "保存访谈 · " + step
        require(all(row["answers"].get(x) for x in STEPS), "请先完成四个访谈主题")
        require(body.get("confirmed") == row["answers"], "请逐条核对并确认本次提交的四项原文")
        row.update(accept=short(body.get("accept"), 400), submitted=now(), status="submitted")
        row["card"], row["proposal"] = _proposal(row)
        row["digest"] = fingerprint([row["proposal"], row["base"]])
        row["log"].append(
            {
                "step": "submit",
                "time": now(),
                "digest": row["digest"],
                "accept": row["accept"],
                "actor": actor.name,
            }
        )
        if row.get("simulation_only"):
            row["status"] = "rehearsed"
            return "保存访谈演练，仅供项目试用"
        return "提交函数定义提案"
    require(not row.get("simulation_only"), "演练结果不允许正式评审、发布或采用")
    if op in ("approve", "return"):
        require(row["status"] == "submitted", "仅待审提案允许评审")
        require(
            row["digest"] == body.get("digest") == fingerprint([row["proposal"], row["base"]]),
            "提案内容与已阅版本不符",
        )
        comment = short(body.get("comment"), 600)
        row["log"].append({"step": op, "actor": actor.name, "time": now(), "comment": comment})
        row.update(reviewer=actor.name, comment=comment, reviewed=now())
        if op == "return":
            row["status"] = "returned"
            return "退回访谈提案"
        require(body.get("checked") is True, "请先检查业务范围、来源与脱敏")
        require(row["base"] == fingerprint(model.reference_modules(s)), "本体已变，请重新确认适用范围")
        version = registry.version(body.get("version", "1.0.0"))
        md = row["proposal"]
        meta, content = registry.parse_document(md, True)
        key = meta["module"] + "." + meta["id"]
        require(row["object"] in meta["applies_to"], "函数定义与对象不符")
        obj = {**meta, "body": content, "version": version, "approved_by": actor.name}
        _, again = _proposal(row)
        # A submitted draft may still carry the previous heading. Verify the
        # exact old rendering, including the answers, without rewriting its hash.
        if again != md:
            _, again = _proposal(row, legacy=True)
        require(again == md, "访谈与待评函数定义不一致")
        # Registry is isolated per workspace project. Demonstration approvals never reach a real registry.
        with TemporaryDirectory() as td:
            path = Path(td) / "method.md"
            path.write_text(md, encoding="utf-8")
            if not s["demo"]:
                target = store.folder(s["id"]) / "registry"
                file = registry.release_path(target, key, version, True)
                if not file.exists():
                    registry.publish(target, path, version, actor.name)
                saved, raw = registry.parse_document(file.read_text(encoding="utf-8"), True)
                require({**saved, "body": raw} == obj, "已发布内容不一致，请另选版本")
            else:
                obj["simulation_only"] = True
        release = {
            "id": row["id"],
            "source": row.get("ref"),
            "key": key,
            "version": version,
            "sha": fingerprint(obj),
            "method": obj,
            "reviewer": actor.name,
            "approved": now(),
        }
        s["releases"].append(release)
        row.update(status="approved", release=key, version=version)
        return "审核通过 · 等待项目选版"
    require(
        not s["selection"].get("ontology"),
        "请将新函数定义提交到 Agent 新版复核。已发布版本不能在项目内改写。",
    )
    require(op == "activate" and row["status"] == "approved", "只可采用已审核、尚未生效的函数定义")
    require(row["base"] == fingerprint(model.reference_modules(s)), "适用定义已变，请重新评审")
    rel = next(r for r in s["releases"] if r["id"] == row["id"])
    key, m = rel["key"], rel["method"]
    require(fingerprint(m) == rel["sha"], "函数版本校验失败")
    if not s["demo"]:
        file = registry.release_path(store.folder(s["id"]) / "registry", key, m["version"], True)
        meta, content = registry.parse_document(file.read_text(encoding="utf-8"), True)
        require({**meta, "body": content} == m, "发布版本已变化")
    require(not m.get("simulation_only") or s["demo"], "模拟数据不能采用到实际项目")
    s["methods"][key] = deepcopy(m)
    s["selection"].setdefault("studioMethods", {})[key] = {"version": m["version"], "sha256": rel["sha"]}
    model.catalog(s)
    k = "method" + row["id"].split("-")[-1]
    a = row["answers"]
    s["records"][k] = {
        "label": row["title"],
        "object": row["object"],
        "kind": "method",
        "scope": s["id"],
        "verified": True,
        "pending": False,
        "parents": [],
        "unit": "",
        "fromMethod": key + "@" + m["version"],
        "value": (
            "\n".join(
                [
                    "决策　" + a["D"],
                    "核对对象　" + a["O"],
                    "判断与例外　" + a["R"],
                    "后续动作　" + a["A"],
                    "接受条件　" + row["accept"],
                ]
            )
        ),
        "logic": "项目明确采用审核后的函数定义。自然语言说明不会变更已登记的计算实现。",
        "evidence": [
            {
                "type": "method",
                "name": m["title"],
                "ref": key + "@" + m["version"],
                "location": "评审记录 " + row["id"],
                "sha": rel["sha"],
                "by": actor.name,
            }
        ],
    }
    row["status"] = "active"
    row["activated"] = now()
    row["log"].append({"step": op, "actor": actor.name, "time": row["activated"]})
    return "项目采用函数定义 " + key + "@" + m["version"]
