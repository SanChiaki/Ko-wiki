"""Append historical projects to a finished study. Neither its definitions nor its records are rewritten.

`prepare` and `apply` register one project and need no browser. `advance` compares it with the current
definitions, one decision per call, so an interrupted comparison continues where it stopped.
"""

from __future__ import annotations

from ..ontology import require
from ..quality import added_case, decision_cases
from ..source_catalog import Attachment
from ..sources import fingerprint
from ..workspace.exclusive import exclusive
from ..workspace.store import now, short, uid
from . import bridge, decision_loop, dispositions, materials, runs
from .gates import Need

ACTIONS = ("addCase", "compareCase", "settleCase", "dropCase")


def can_add(s):
    growth = s.get("growth") or {}
    return bool(s.get("mode") == "grow" and s["status"] == "draft" and "learning" not in s and s.get("learned")
                and growth.get("version") and not growth.get("next") and not growth.get("waiting")
                and growth.get("source") == bridge.source_key(s))


def find(s, key):
    row = next((c for c in s.get("addedCases", []) if c["id"] == key), None)
    require(row, "没有找到这个追加案例，请刷新")
    return row


def _unused(s, case):
    name = materials.normal(case)
    require(name, "请填写历史项目名称")
    require(not materials.reserved(s, case), "该项目已用作独立验收，不能再作学习案例")
    require(all(materials.normal(d["case"]) != name for d in [*s["docs"].values(), *s["retired"]]
                if d["use"] in materials.HISTORY), "已有同名历史项目，请换一个名称")


def _files(rows, kind):
    require(isinstance(rows, list) and rows, f"请提供至少一份{kind}")
    for row in rows:
        if isinstance(row, Attachment):
            yield {"name": row.name, "data": row}
        else:
            require(isinstance(row, dict), f"请选择{kind}")
            yield {"name": row.get("name"), "data": row.get("data")}


def prepare(store, draft, body, actor, *, origin=None):
    """Store and check the originals outside the write transaction. The draft is not changed.

    Files can be `source_catalog.Attachment` objects or uploaded `{"name", "data"}` rows. `origin` is
    set by server code only, for example when a finished project was accepted as a case. The name of that
    project is kept on every file, so that neither name can be held out for acceptance later.
    """
    require(can_add(draft), "请先完成学习和访谈，再追加历史项目")
    require(body.get("authorized") is True, "请确认资料获准用于团队学习")
    case = short(body.get("case"), 90)
    _unused(draft, case)
    ident = uid("case")
    shared = {"case": case, "edition": body.get("edition"), "scope": body.get("scope", ""), "authorized": True}
    pending = {**draft, "docs": dict(draft["docs"])}
    records, sealed = [], materials.sealed_scopes(draft)
    for use, field, kind in (("pastIn", "inputs", "原始输入"), ("pastOut", "outputs", "历史交付件")):
        for file in _files(body.get(field), kind):
            doc = materials.prepare(store, pending, {**shared, **file, "use": use}, actor)
            require(not doc.get("unreadable"), f"{doc['name']} 读不出正文，请换成可读取的原件")
            doc["added"] = {"case": ident}
            if origin:
                doc["project"] = origin["project"]["name"]
            materials.validate(pending, doc)
            same = [d["case"] for d in materials.pick(pending, {use}) if materials.equivalent(d, doc)]
            require(use != "pastOut" or not same, "这份交付件已经登记在历史项目 " + "、".join(same))
            data = materials.read(store, pending, doc)
            require(not any(materials.mentions_scope(data, scope) for scope in sealed),
                    "资料里出现了独立验收项目的编号，不能用作学习案例")
            pending["docs"][doc["id"]] = doc
            records.append(doc)
    return {"id": ident, "case": case, "docs": records, "sealed": sorted(sealed), **({"origin": origin} if origin else {})}


def apply(draft, prepared, actor):
    """Register inside the write transaction, after checking the live draft again."""
    require(can_add(draft), "请先完成学习和访谈，再追加历史项目")
    _unused(draft, prepared["case"])
    # The originals were only searched for the projects that were held out at that time.
    require(materials.sealed_scopes(draft) <= set(prepared["sealed"]), "独立验收项目刚有变化，请刷新后重新追加")
    materials.addresses(draft, prepared["docs"])
    for doc in prepared["docs"]:
        materials.validate(draft, doc)
        draft["docs"][doc["id"]] = doc
    first = prepared["docs"][0]
    draft.setdefault("addedCases", []).append({
        "id": prepared["id"], "case": prepared["case"], "edition": first["edition"], "scope": first["scope"],
        "docs": [d["id"] for d in prepared["docs"]], "by": actor.name, "time": now(),
        "results": {}, "rows": [], "compared": None,
        **({"origin": prepared["origin"]} if "origin" in prepared else {}),
    })
    return f"追加历史项目 · {prepared['case']} · 原有定义未改动"


def _bundle(store, s):
    from ..workspace.agent_host import _package_for

    return _package_for(store, runs.snapshot(s))


def _row(case, kind, ident, title, subjects, **data):
    return {"id": fingerprint([case["id"], kind, ident])[:20], "kind": kind, "title": title,
            "subjects": subjects, "status": "open", **data}


def advance(store, s, b, actor):
    """One bounded piece of work: the next decision, or the reading for content without a definition."""
    decision_loop.authorized(s, b)
    require(can_add(s), "请先完成学习")
    case = find(s, b.get("key"))
    again = b.get("again") is True
    definition = runs.definition(s)
    fresh = again or case.get("definition") != definition
    require(not case["compared"] or again or (b.get("retry") and not fresh),
            "这个案例已经对照完，如需按新定义重跑请选择重新对照")
    results = {} if fresh else case["results"]
    bundle = _bundle(store, s)
    ready, skipped = added_case.comparable(bundle)
    retry = b.get("retry") if not fresh else None
    require(retry is None or results.get(retry, {}).get("state") == "failed", "只能重试没有跑完的判断")
    key = retry or next((k for k in ready if k not in results), None)
    source = bridge.replay_session(store, s)
    base = {"case": case["id"], "fresh": fresh, "definition": definition, "agent": bundle["digest"],
            "total": len(ready) + 1, "skipped": skipped,
            "basis": {k: added_case.basis(bundle, k) for k in bundle["graph"]["decisions"]}}
    if key is None:
        folder = source.path / "added-cases" / fingerprint([case["id"], bundle["digest"], "coverage"])
        with exclusive(("added-case", str(folder))):
            report = added_case.coverage(bundle, source, case["case"], folder)
        return {**base, "coverage": {"asset": runs.put_json(store, s, report),
                                     **{k: report[k] for k in ("missing", "windows", "locations", "full")}}}
    folder = source.path / "benchmarks" / fingerprint([key, case["case"], ""])
    try:
        with exclusive(("benchmark", str(folder))):
            report = decision_cases.run(bundle, source, key, folder, case=case["case"], element="")
    except ValueError as exc:
        return {**base, "decision": key, "result": {"state": "failed", "error": str(exc)[:300]}}
    rows = added_case.differences(report)
    record = decision_loop.record(store, s, bundle, source, report, actor, review=bool(rows))
    state = "empty" if not report["cases"] else "different" if rows else "same"
    return {**base, "decision": key, "record": record,
            "result": {"state": state, "report": record["id"], "digest": added_case.outcome(report), "rows": rows[:24], "count": len(rows),
                       "grounds": added_case.grounds(report)[:8], "unseen": list(added_case.unseen(report)),
                       "unproven": (open_ := added_case.unproven(report))[:24], "unprovenCount": len(open_),
                       "conditional": sum(report["summary"][g].get("conditionalMatch", 0) for g in ("history", "constraints")),
                       "matched": sum(report["summary"][g].get(k, 0) for g in ("history", "constraints")
                                      for k in added_case.SAME)}}


def _names(s):
    return {row["key"]: row["title"] for row in s["items"].values() if row["kind"] in ("decision", "object")}


def _findings(s, case):
    """Every decision ends up as same, different or not comparable. Nothing is left out quietly."""
    names, rows = _names(s), []

    def about(key):
        return [{"key": key, "title": names.get(key, key)}]

    for key, result in case["results"].items():
        title = names.get(key, key)
        if result["state"] == "different":
            rows.append(_row(case, "difference", [key, result["digest"]], title, about(key), decision=key,
                             report=result["report"], differences=result["rows"], count=result["count"],
                             grounds=result["grounds"]))
        elif result["state"] in ("empty", "failed"):
            reason = result.get("error") or "历史交付件里没有找到这项判断的结果"
            rows.append(_row(case, "unchecked", [key, result["state"], reason, case["basis"][key]], title, [],
                             decision=key, reason=reason))
        if left := "；".join(result.get("unseen", ())):
            # Checked by hand, so the account rests on these very results and on what they were read from.
            rows.append(_row(case, "unchecked", [key, "partial", left, result["digest"]], title, [], decision=key,
                             reason=left, report=result["report"], differences=result["unproven"],
                             count=result["unprovenCount"], grounds=result["grounds"]))
    rows.extend(_row(case, "unchecked", [key, "none", case["basis"][key]], names.get(key, key), [], decision=key,
                     reason="这项判断没有可逐项核对的结果属性") for key in case["skipped"])
    if full := case["coverage"]["full"]:
        rows.append(_row(case, "unchecked", ["coverage", full], "通读新交付件", [], reason=f"有 {full} 段原文列满了 "
                         f"{added_case.LISTED} 条没有覆盖的内容，可能还有没列出的，请对照原件"))
    docs = materials.references(s)
    for item in case["coverage"]["missing"]:
        ref, _, location = item["source"].partition("/")
        rows.append(_row(case, "uncovered", {k: v for k, v in item.items() if k != "why"}, item["title"], [], type=item["kind"],
                         quote=item["quote"], reason=item["why"], document=docs.get(ref, ""), location=location))
    return rows


def _refresh(s, case, earlier, outcomes):
    """Build the rows again. Only an identical result keeps its account, and only while the outcome holds.

    An account of another result is shown next to the open row for reference. It settles nothing.
    """
    def about(row):
        return row["kind"], row.get("decision") or row["title"], row.get("reason") if row["kind"] == "unchecked" else ""

    known = {r["id"]: r for r in earlier if r["status"] in outcomes}
    last = {about(r): r for r in earlier if r["status"] != "open"}
    case["rows"] = _findings(s, case)
    for row in case["rows"]:
        if old := known.get(row["id"]):
            row.update({k: old[k] for k in ("status", "why", "by", "time", "changes") if k in old})
        elif old := last.get(about(row)):
            row["last"] = {k: old[k] for k in ("status", "why", "by", "time") if k in old} | {
                "changed": old["id"] != row["id"]}


def commit(s, b, actor, prepared):
    """The workflow calls this in the revision transaction."""
    op = b["op"]
    if op == "addCase":
        return apply(s, prepared, actor)
    case = find(s, b.get("key"))
    if op == "settleCase":
        require(case["compared"], "请先完成对照")
        chosen = dispositions.settle(s, case["rows"], b, actor, case["prior"])
        left = len(dispositions.outstanding(case["rows"]))
        return f"处理追加案例的 {len(chosen)} 处差异 · 还剩 {left} 处"
    if op == "dropCase":
        return _drop(s, case, actor, short(b.get("why"), 400))
    if prepared["fresh"]:
        case.update(results={}, compared=None, coverage=None, prior=list(dispositions.merged(s)), definition=prepared["definition"],
                    previous=[r for r in case["rows"] if r["status"] != "open"] or case.get("previous", []), rows=[])
    case.update({k: prepared[k] for k in ("skipped", "total", "basis")})
    if "decision" in prepared:
        if record := prepared.get("record"):
            from .overview import stamp

            record["measurement"] = stamp(s, record, "history")
            s.setdefault("decisionReports", []).append(record)
        case["results"][prepared["decision"]] = prepared["result"]
        if case["compared"]:
            _refresh(s, case, case["rows"], ("keep", "revised"))
            return "已重新对照这项判断"
        return f"对照追加案例 · {len(case['results'])}/{prepared['total']}"
    case.update(coverage={**prepared["coverage"], "time": now()}, compared=now(), by_compare=actor.name)
    # A revision that left the same difference did not settle it, so that row opens again.
    _refresh(s, case, case.pop("previous", []), ("keep",))
    return f"追加案例对照完成 · {len(dispositions.outstanding(case['rows']))} 处待处理"


def _drop(s, case, actor, why):
    reports = {r["id"] for r in s.get("decisionReports", []) if r["case"] == case["case"]}
    refs = {s["docs"][k]["replayRef"] for k in case["docs"]}
    growth = s.get("growth", {})
    cited = {p.get("ref") for origin in growth.get("decisionSources", {}).values()
             for group in ("inputs", "logic") for rows in origin.get(group, {}).values() for p in rows}
    cited |= {p.get("ref") for rows in s.get("ontologySources", {}).values() for p in rows}
    require(not refs & cited and not any((c.get("assessment") or {}).get("report") in reports
                                         for c in s["changes"].values() if c["status"] == "merge")
            and not any(r["status"] == "revised" for r in case["rows"]),
            "已有定义依据这个案例修改过，不能撤下")
    trial = runs.trial_now(s)
    require(not trial or not {d["id"] for d in trial["inputs"]} & set(case["docs"]),
            "当前试做用的是这个案例的输入，请先换一组输入重新试做")
    for key in case["docs"]:
        doc = s["docs"].pop(key)
        doc["withdrawn"] = {"actor": actor.name, "time": now(), "why": why}
        s["retired"].append(doc)
    for record in s.get("decisionReports", []):
        if record["id"] in reports:
            record["withdrawn"] = True
    s["addedCases"].remove(case)
    return "撤下追加案例 · " + case["case"]


def dispatch(store, s, b, actor):
    if b["op"] == "addCase":
        return prepare(store, s, b, actor)
    if b["op"] == "compareCase":
        return advance(store, s, b, actor)
    return None


def misses(s):
    """What still blocks a release. Trials stay available."""
    for case in s.get("addedCases", []):
        if not case["compared"]:
            yield Need(f"追加案例“{case['case']}”还没有对照完", "library", "case/" + case["id"])
        elif left := len(dispositions.outstanding(case["rows"])):
            yield Need(f"追加案例“{case['case']}”还有 {left} 处差异待处理", "library", "case/" + case["id"])


def public(s):
    result = []
    for case in s.get("addedCases", []):
        row = {k: v for k, v in case.items() if k not in ("definition", "previous", "coverage", "results", "prior", "basis")}
        row["done"] = len(case["results"]) + bool(case["compared"])
        row["conditional"] = sum(r["state"] == "same" and bool(r["conditional"]) for r in case["results"].values())
        row["same"] = sum(r["state"] == "same" for r in case["results"].values())
        row["failed"] = [k for k, r in case["results"].items() if r["state"] == "failed"]
        row["stale"] = bool(case["compared"] and case["definition"] != runs.definition(s))
        row["open"] = len(dispositions.outstanding(case["rows"]))
        row["rows"] = [{**r, "candidates": dispositions.candidates(s, r, case["prior"])}
                       if r["status"] == "open" else r for r in case["rows"]]
        result.append(row)
    return result
