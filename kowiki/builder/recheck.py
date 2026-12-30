"""One action after an edit: show what changed, rerun the signed trial, then regrade.

Only the definition acknowledgement and the trial signature can be saved. The person confirms the
definition once, on the list of changes since their last signature. The trial signature stays only
if the rerun is identical to the draft that a person signed, never to a draft that merely kept a
signature. Independent acceptance runs again in full and is signed again by a person, page by page.
Every step goes through the ordinary operations, so their checks apply unchanged.
"""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..quality import stability
from ..sources import fingerprint
from ..workspace.store import now, short
from . import definitions as defs
from . import gates, runs
from . import materials as docs
from . import repository as repo

ACTIONS = {"recheck", "signoff"}
FIELDS = {
    "title": "名称", "body": "说明", "identity": "标识", "properties": "属性", "target": "对象", "start": "起点",
    "role": "用途", "reads": "读取", "outputs": "输出", "result_fields": "结果", "options": "选项", "value": "取值",
    "review": "依据与必查词",
}
PARTS = {
    "contract": "交付目标", "connector": "交付组件", "wiki": "知识库版本", "ontologyRef": "共用本体版本",
    "evolutionHead": "本体演进",
    "runtime": "运行方式", "capabilityPins": "工具版本", "delivery": "交付定义", "outputPolicy": "交付表达与文件",
    "version": "版本号", "componentHash": "学习结果", "impacts": "资料变化的复核",
}


def baseline(s, name, record):
    """Remember what a person signed. Later edits withdraw the signature itself, never this record."""
    s[name] = deepcopy(record)


def _signed(s):
    """The last draft that a person looked at, unless a fault was reported in it since."""
    record = s.get("signed") or s.get("proof")
    if not record:
        return None, None
    faults = [i["time"] for i in s["issues"].values()]
    faults += [a["time"] for i in s["issues"].values() for a in i.get("amendments", [])]
    if any(t >= record["time"] for t in faults):
        return None, None
    return record, next((t for t in s["attempts"] if t["id"] == record["id"]), None)


def _text(value):
    if value in (None, "", [], {}):
        return ""
    if isinstance(value, list):
        return "、".join(_text(v) for v in value)
    if isinstance(value, dict):
        if value.get("label"):
            return " ".join(str(value[k]) for k in ("label", "unit", "description") if value.get(k))
        if value.get("book") and value.get("name"):
            return f"{value['name']} {value['version']}"
        if value.get("book"):
            return f"K{value['version']} · {len(value['sources'])} 份规范"
        return "；".join(f"{k} {_text(v)}" for k, v in value.items() if v not in (None, "", [], {}))
    return str(value)


def _compared(before, after, names):
    rows = []
    for key in dict.fromkeys([*names, *before, *after]):
        if before.get(key) != after.get(key) and key not in ("id", "key", "kind", "origin"):
            rows.append({"field": names.get(key, "其他设置"), "before": _text(before.get(key)),
                         "after": _text(after.get(key))})
    return rows


def changes(before, after):
    """Everything in the definition that differs, card by card. Unnamed differences still show."""
    rows = []
    old, new = before["items"], after["items"]
    for key in dict.fromkeys([*new, *old]):
        if old.get(key) != new.get(key):
            card = new.get(key) or old[key]
            rows.append({"kind": card["kind"], "title": card["title"], "item": key if key in new else "",
                         "state": "added" if key not in old else "removed" if key not in new else "edited",
                         "fields": _compared(old.get(key, {}), new.get(key, {}), FIELDS)})
    for key, name in PARTS.items():
        if before.get(key) != after.get(key):
            rows.append({"kind": "setting", "title": name, "item": "", "state": "edited",
                         "fields": [{"field": name, "before": _text(before.get(key)), "after": _text(after.get(key))}]})
    if not rows and runs.authoring(before) != runs.authoring(after):
        rows.append({"kind": "setting", "title": "学习资料或版式依据", "item": "", "state": "edited",
                     "fields": [{"field": "来源", "before": "", "after": "已变化，请到学习资料核对"}]})
    return rows


def _baseline(db, s, actor):
    proof, attempt = _signed(s)
    if not attempt:
        return None, None, []
    # Each saved revision is immutable, so the signed definition needs no second copy.
    old = repo.load(db, s["id"], actor, s["lab"], attempt["rev"])
    return proof, attempt, changes(old, s)


def _input(s, attempt):
    """Every file a rerun would hand to the model, and what for, against the ones behind the signed draft.

    A permission to look at pictures was given for those files only. It does not carry over to others.
    """
    def named(docs_):
        return dict.fromkeys((d["name"], d["sha"]) for d in docs_)

    files, problem = [], ""
    try:
        files = runs.trial_inputs(s, attempt.get("historicalCase"))
    except ValueError as err:
        problem = str(err)
    again = runs.replayed(s, files, attempt)
    old, new, replay = named(attempt["inputs"]), named(files), named(again)
    before, now_ = {name for name, _ in old}, {name for name, _ in new}
    rows = [{"name": f[0], "use": "draft", "state": "same" if f in old else "edited" if f[0] in before else "added"}
            for f in new]
    rows += [{"name": f[0], "use": "replay", "state": "earlier" if f[0] in now_ else ""} for f in replay if f not in new]
    # A file under the same name is already shown as edited. Only the rest are really out of use.
    rows += [{"name": f[0], "use": "", "state": "removed"} for f in old
             if f not in new and f not in replay and f[0] not in now_]
    changed = set(old) != set(new)
    return {"changed": changed, "files": rows, "problem": problem, "pictures": runs.pictured(files),
            "replayPictures": runs.pictured(again),
            "allowed": None if changed else runs.images_allowed(attempt.get("agentRun") or {}),
            "basis": fingerprint([list(new), list(replay)])}


def _basis(s, rows, files):
    """What the person had in front of them. Any later edit or replaced file asks again."""
    return fingerprint([runs.authoring(s), rows, files["basis"]])


def _exam(s):
    """The last signed report, if the same material is still sealed.

    Its signer vouched that this project took no part in learning. New material needs a new statement.
    """
    seal = s.get("witnessed") or s.get("witness")
    row = next((r for r in s.get("sealedRuns", []) if seal and r["id"] == seal["report"]), None)
    return row if row and row.get("materials") == [d["id"] for d in docs.pick(s, docs.SEALED)] else None


def _sight(s, exam):
    """Whether the sealed input holds pictures, and whether the signed round was allowed to read them."""
    return {"pictures": runs.pictured(docs.pick(s, {"blind"})), "allowed": exam.get("allowImages")}


def _next(s, progress):
    trial = runs.trial_now(s)
    if not gates.prepared(s) or not trial:
        return "trial"
    if s.get("proof", {}).get("id") != trial["id"]:
        return "sign"
    if not progress["validation"]:
        if _exam(s):
            return "validate"
        return "start" if {d["use"] for d in docs.pick(s, docs.SEALED)} == set(docs.SEALED) else "exam"
    if gates.ready(s):
        return None
    return "images" if gates.unpictured(runs.verified(s)) else "signoff"


def view(db, s, actor, *, validation=False):
    """What is left to do after an edit, or None when there is no signed draft to compare with."""
    if s["status"] != "draft" or not s.get("runtime") or not gates.runnable(s):
        return None
    proof, attempt, rows = _baseline(db, s, actor)
    if not attempt:
        return None
    progress = gates.statuses(s)
    step = _next(s, progress)
    record = s.get("recheck") or {}
    current = runs.trial_now(s)
    exam = _exam(s)
    files = _input(s, attempt)
    result = {
        "next": step,
        "changes": rows,
        "basis": _basis(s, rows, files),
        "input": {k: v for k, v in files.items() if k != "basis"},
        "blocked": [] if step != "trial" or progress["confirmable"] else [
            m for part in progress["steps"][:3] for m in part["missing"] if m != "请检查业务问题和本体，确认当前定义"],
        "signed": {"by": proof["by"], "time": proof["time"], "scope": attempt["scope"], "rev": attempt["rev"]},
        "exam": bool(exam),
        **({"sight": _sight(s, exam)} if exam else {}),
    }
    if current and record.get("trial", {}).get("id") == current["id"]:
        result["trial"] = record["trial"]
    if validation and progress["validation"] and record.get("validation", {}).get("id") == progress["validation"]:
        result["validation"] = record["validation"]
    return result


def report(store, s, part):
    """The stored comparison, for the person who signs."""
    record = (s.get("recheck") or {}).get(part)
    require(part in ("trial", "validation") and record, "没有可查看的重跑对照")
    return {**runs.get_json(store, s, record["report"]), "names": stability.KINDS}


def _notes(attempt):
    failed = [c["label"] + " " + c["reason"] for c in attempt["checks"] if not c["passed"]]
    return [*failed, *(g["title"] + " " + g["reason"] for g in attempt.get("deliveryCoverage", {}).get("gaps", []))]


def _summary(store, s, ident, base, found):
    return {"id": ident, "base": base, "state": found["state"], "kinds": [stability.KINDS[k] for k in found["kinds"]],
            "pages": [p["number"] for p in found["pages"] if p["state"] != stability.SAME],
            "count": sum(len(p["changes"]) + len(p["reworded"]) for p in found["pages"])
            + len(found["removed"]) + len(found["decisions"]) + len(found["reworded"])
            + len(found["notes"]["added"]) + len(found["notes"]["dropped"]),
            "report": runs.put_json(store, s, found)}


def _rerun(store, s, b, actor):
    with store.connection() as db:
        proof, attempt, rows = _baseline(db, s, actor)
    require(attempt, "还没有签认过的试做稿，请先完成一次试做并签认")
    files = _input(s, attempt)
    require(not files["problem"], files["problem"])
    require(b.get("checked") is True and b.get("basis") == _basis(s, rows, files), "请核对本次改动后再重跑")
    require(b.get("consent") is True, "请允许模型处理本次重跑")
    # The same files keep the choice they were read under. Others need a new one before anything is sent.
    images = files["allowed"] if type(files["allowed"]) is bool else b.get("trialImages")
    require(type(images) is bool or not files["pictures"], "请先选择是否识别试做输入中的图片和扫描页")
    gates.can_ack(s)
    why = "核对了 " + "、".join(r["title"] for r in rows)[:600] if rows else "定义没有改动，重新核对"
    draft = deepcopy(s)
    intake = defs.intake(defs.assemble(store, s, "preview-" + s["id"], s["name"]))
    draft.update(intake=intake, ack={"by": actor.name, "time": now(), "hash": runs.authoring(s), "why": why})
    new = runs.trial(store, draft, {
        "scope": attempt["scope"], "historicalCase": attempt.get("historicalCase"),
        "request": attempt.get("request", ""), "formats": attempt.get("requestedFormats", []),
        "allowImages": images is True,
    }, actor)
    found = stability.compare(runs.get_json(store, s, attempt["rendered"]), runs.get_json(store, s, new["rendered"]),
                              notes=(_notes(attempt), _notes(new)),
                              plans=(attempt.get("deliveryPlan") or {}, new.get("deliveryPlan") or {}))
    if files["changed"]:
        found["notes"]["added"].append("试做输入与上次签认时不同")
        found["state"] = stability.CHANGED
    return {"stage": "trial", "intake": intake, "why": why, "attempt": new, "proof": deepcopy(proof),
            "result": _summary(store, s, new["id"], attempt["id"], found)}


def _regrade(store, s, b, actor, render_local):
    exam = _exam(s)
    require(exam, "独立验收资料不完整，请先补齐")
    require(b.get("consent") is True, "请允许模型处理本次重跑")
    # The new round uses the earlier choice unless the person makes another. An old report may not hold one.
    sight = _sight(s, exam)
    images = b.get("allowImages", sight["allowed"])
    require(type(images) is bool or not sight["pictures"], "请先选择是否识别独立输入中的图片和扫描页")
    old = runs.get_json(store, s, exam["report"])["delivery"]
    options = {}
    if not any(d["ext"] != ".pptx" for d in docs.pick(s, {"gold"})):
        task = (old.get("visualQuality") or {}).get("task", {})
        options = {"deliveryMode": old["deliveryMode"], "visualGoal": task.get("goal", ""),
                   "visualProfile": task.get("profile", "general"),
                   "render": bool(render_local and (old.get("visualQuality") or {}).get("images"))}
    result = runs.validate(store, s, {
        "scope": exam["scope"], "independent": True, "consent": True, "allowImages": images is True,
        **options}, actor, render_local=render_local)
    summary = None
    if exam.get("rendered") and result.get("rendered"):
        found = stability.compare(runs.get_json(store, s, exam["rendered"]), runs.get_json(store, s, result["rendered"]),
                                  plans=({"formats": list(exam["exports"])}, {"formats": list(result["exports"])}))
        summary = _summary(store, s, result["id"], exam["id"], found)
    return {"stage": "validate", "validation": result, "result": summary}


def prepare(store, s, b, actor, *, render_local=False):
    if b["op"] == "signoff":
        require(b.get("checked") is True, "请核对独立性、扣分原因、例外和使用边界")
        short(b.get("why"), 900)
        require(b.get("validation") and runs.verified(s), "请重新打开最新验收报告")
        return runs.validate(store, s, {**b, "independent": True, "scope": s["validation"]["scope"]}, actor)
    step = _next(s, gates.statuses(s))
    require(b.get("stage") == step and step in ("trial", "validate"), "草稿状态已变化，请刷新后继续")
    return _rerun(store, s, b, actor) if step == "trial" else _regrade(store, s, b, actor, render_local)


def _keep(s, prepared):
    """Tight on purpose: a rewording, a new gap or a scope question all go back to the person."""
    trial = prepared["attempt"]
    state = gates.statuses(s)
    if (prepared["result"]["state"] != stability.SAME or not state["canConfirmTrial"]
            or trial.get("agentRun", {}).get("wikiReview") or prepared["proof"].get("wikiDecisions")):
        return False
    s["proof"] = {**prepared["proof"], "id": trial["id"], "kept": {"trial": prepared["result"]["base"], "time": now()}}
    return True


def apply(store, db, s, b, actor, prepared):
    from . import workflow

    def step(op, value, **fields):
        return workflow.apply(db, s, {"op": op, **fields}, actor, value, store=store)

    if b["op"] == "signoff":
        step("validate", prepared)
        state = gates.statuses(s)
        if not state["canAttestReport"]:
            return "已保存判读，尚不能签认 · " + ("；".join(state["steps"][4]["missing"]) or "请先完成前面的步骤")
        step("attest", None, checked=True, why=b["why"])
        return "判读并签认独立验收"
    record = s.setdefault("recheck", {})
    if prepared["stage"] == "validate":
        step("validate", prepared["validation"])
        record["validation"] = prepared["result"]
        return "重跑独立验收 · 等待人工签认"
    step("confirm", prepared["intake"], checked=True, why=prepared["why"])
    step("trial", prepared["attempt"])
    record["trial"] = prepared["result"]
    record.pop("validation", None)
    kept = _keep(s, prepared)
    record["trial"]["kept"] = kept
    if kept:
        return "按改动重跑试做 · 与上次签认的稿子一致，沿用签认"
    return "按改动重跑试做 · 有变化，请核对后签认"
