"""Bind autonomous investigations to a frozen trial, without granting release or evaluation access."""

from __future__ import annotations

from ..agent.authoring.session import inputs_only
from ..agent.authoring import discovery
from ..ontology import require
from ..sources import fingerprint
from ..workspace.agent_host import _package_for
from ..workspace.exclusive import exclusive
from ..workspace.store import now, uid
from . import bridge, materials, runs


def current(s, item):
    return (item["definition"] == runs.definition(s) and item["source"] == bridge.source_key(s)
            and any(t["id"] == item["trial"] and t["rendered"] == item["rendered"] for t in s["attempts"]))


def find(s, key):
    entry = next((v for v in s.get("investigations", []) if v["id"] == key), None)
    require(entry, "未找到本次调查")
    return entry


def report(store, s, key):
    entry = find(s, key)
    audit = runs.get_json(store, s, entry["asset"])
    require(entry["digest"] == audit["digest"] == fingerprint({k: v for k, v in audit.items() if k != "digest"})
            and entry["findings"] == audit["findings"] and entry["run"] == audit["run"], "调查与原始记录不符")
    return {**audit, "current": current(s, entry), "trial": entry["trial"]}


def public(s):
    result = []
    for row in s.get("investigations", []):
        notes = [v for v in s.get("interviewNotes", []) if v.get("investigation") == row["id"]]
        merged = {ch.get("conversation", {}).get("id") for ch in s["changes"].values() if ch["status"] == "merge"}
        result.append({**{k: row[k] for k in ("id", "trial", "summary", "time", "steps", "digest", "base")},
                       "current": current(s, row), "findings": [
                           {**f, "status": ("merged" if any(n["thread"] in merged for n in notes if n["findingIndex"] == i)
                             else "recorded" if any(n["findingIndex"] == i for n in notes) else "open")}
                           for i, f in enumerate(row["findings"])]})
    return result


def exhibits(source, case):
    """Only the selected training case and explicitly shared reference locations."""
    groups = source.manifest.get("groups", {})
    docs = {d["ref"]: d for d in source.manifest["files"]
            if (d["role"] == "history" and case and groups.get(d["ref"], {}).get("case") == case)
            or (d["role"] == "reference" and groups.get(d["ref"], {}).get("case", "") in ("", case))}
    return {k: {"name": docs[ref]["name"], "role": docs[ref]["role"], "text": v}
            for k, v in source.history.items() if (ref := k.partition("/")[0]) in docs}


def investigate(store, s, b, actor, *, trial=None):
    require(b.get("authorized") is True, "请确认交给模型的试做和学习资料范围")
    require(s["status"] == "draft" and bridge.enabled(s) and s.get("runtime")
            and (s.get("growth") or {}).get("source") == bridge.source_key(s), "需要已授权的当前草稿和学习资料")
    if trial is None:
        trial = runs.trial_now(s)
        require(trial and trial["id"] == b.get("key"), "请选择本版当前的验证记录")
    require(trial.get("agentRun") and trial["definition"] == runs.definition(s), "该记录与当前定义不一致")
    require(not any(r["trial"] == trial["id"] for r in s.get("investigations", [])), "该试做已有调查，请查看记录")
    bundle = _package_for(store, runs.snapshot(s))
    require(trial["agentRun"]["agent"]["digest"] in bridge.replayed_agents(store, s), "试做使用的 Agent 已变化")
    source = bridge.replay_session(store, s)
    case = trial.get("historicalCase", "")
    files = trial["inputs"]
    require(files and all(d["use"] in ("trial", "pastIn") and d == s["docs"].get(d["id"])
                          and (d["use"] == "trial" and not case or d["use"] == "pastIn" and d["case"] == case)
                          for d in files), "只能核查这次试做使用的同组输入")
    scene = runs.get_json(store, s, trial["rendered"])
    records = exhibits(source, case)
    folder = source.path / "discovery" / fingerprint([bundle["digest"], trial["id"], trial["rendered"]])
    with exclusive(("discovery", str(folder))):
        session = inputs_only(folder, bundle["goal"], runs._inputs(store, s, files), invoke=source.invoke,
                              guards=bundle["guards"], selected=trial["deliveryPlan"].get("inputSelection"))
        audit = discovery.investigate(
            session, bundle, scene, run_id=trial["agentRun"]["id"], exhibits=records, layouts=source.layouts,
            scope=trial["agentRun"]["scope"], request=trial.get("request", ""),
            checks=[{"name": "交付检查", "detail": trial["agentReview"]["counts"]},
                    {"name": "稿件完成状态", "detail": {"incomplete": trial["agentRun"]["incomplete"]}}])
    return {"id": uid("investigation"), "trial": trial["id"], "base": trial["rev"],
            "time": now(), "by": actor.name, "definition": trial["definition"], "source": bridge.source_key(s),
            "asset": runs.put_json(store, s, audit), "rendered": trial["rendered"], "steps": len(audit["steps"]),
            **{k: audit[k] for k in ("summary", "findings", "digest", "run")}}


def automatic(store, s, attempt, actor):
    """The trial remains usable when optional model work fails. No invented diagnosis."""
    try:
        return investigate(store, s, {"authorized": True}, actor, trial=attempt)
    except (ValueError, OSError, RuntimeError) as exc:
        attempt["investigationError"] = "自主调查中断，试做稿已保留。可用原稿重试。" + str(exc)[:160]
        return None


def begin(s, t, body):
    require(not t["version"] and s["status"] == "draft" and not body.get("correction")
            and not body.get("benchmark") and not body.get("issue"), "请从当前草稿的调查发现进入访谈")
    entry = find(s, body["investigation"])
    index = body.get("finding")
    require(current(s, entry) and type(index) is int and 0 <= index < len(entry["findings"]),
            "依据或调查版本已变化，请核对最新试做")
    row = entry["findings"][index]
    title = row["title"]
    focus = entry["id"] + "/" + str(index)
    agenda = {"investigation": True, "case": row["why"], "focus": title, "impact": row["impact"],
              "proposal": row["next"], "test": row["test"]}
    t.update(basis=entry["digest"], name="调查访谈 · " + title[:80], dora={
        "focus": focus, "title": title, "topic": discovery.discussion(s["items"], row), "agenda": agenda,
        "decision": row["decisions"][0] if len(row["decisions"]) == 1 else "", "decisions": row["decisions"],
        "investigation": entry["id"], "findingIndex": index, "audit": entry["digest"],
        "issue": "", "planned": False, "plan": "", "references": {}, "question": row["question"],
        "simulated": bool(s["lab"] or s.get("simulationOnly")), "finding": "", "pending": [], "confirmed": False,
    })
    if row["question"]:
        t["messages"].append({"id": uid("turn"), "by": t["owner"], "role": "assistant", "time": entry["time"],
                              "text": row["question"], "audit": entry["digest"]})


def reading_index(s):
    """Reverse index of actual citations, including briefings that carry no decision id."""
    from . import knowledge

    source = s.get("growth") or {}
    docs = materials.references(s)
    seen, rows = set(), []

    def record(subject, ref, location, excerpt):
        doc = docs.get(ref, ref if ref in s.get("supplements", {}) else None)
        if not doc or doc not in s["docs"] or not excerpt:
            return
        key = (doc, subject, location, excerpt)
        if key not in seen:
            seen.add(key)
            rows.append({"document": doc, "subject": subject, "location": location, "excerpt": excerpt[:400]})

    for sub, entries in source.get("evidence", {}).items():
        for e in entries:
            ref, _, loc = e["source"].partition("/")
            record(sub, ref, loc, e["quote"])
    for sub, group in source.get("decisionSources", {}).items():
        for citations in (*group.get("inputs", {}).values(), *group.get("logic", {}).values(),
                          *group.get("elements", [])):
            for cite in citations:
                record(sub, cite.get("ref"), cite.get("location", ""), cite.get("quote"))
    for sub, rows_ in s.get("ontologySources", {}).items():
        for point in rows_:
            record(sub, point.get("ref"), point.get("location", ""), point.get("quote"))
    for item, proof in knowledge.references(s):
        rows.append({"document": proof["ref"], "subject": item.get("target") or item["key"],
                     "location": proof["location"], "excerpt": proof["quote"][:400]})
    return rows


def retest_context(snapshot, trial):
    """Describe only edits already approved at the time of the rerun. No inference of correctness."""
    from ..agent.reading import action_text, field_labels, prose

    if not trial or not trial.get("retestInvestigation"):
        return []
    entry = find(snapshot, trial["retestInvestigation"])
    require(entry["trial"] == trial["retestOf"], "复验未对应原试做")
    labels = field_labels((r["key"], r) for r in snapshot["items"].values())

    def description(card):
        if not card:
            return ""
        if card["kind"] == "action":
            return action_text(card, labels)["description"]
        return prose(card.get("body", ""), labels)

    rows = {}
    for change in snapshot["changes"].values():
        link = change.get("conversation", {})
        if (change["status"] != "merge" or link.get("investigation") != entry["id"]
                or link.get("audit") != entry["digest"]):
            continue
        new = change["after"]
        if not new or new["kind"] not in ("action", "decision", "guidance"):
            continue
        i = link["findingIndex"]
        finding = entry["findings"][i]
        row = rows.setdefault(i, {
            "title": finding["title"], "index": i, "investigation": entry["id"],
            "decisions": list(finding["decisions"]), "edits": [],
        })
        target = new["key"] if new["kind"] == "decision" else new.get("target")
        if target and target not in row["decisions"]:
            row["decisions"].append(target)
        row["edits"].append({"label": new["title"], "before": description(change["before"]),
                             "after": description(new), "simulated": link.get("simulated", False)})
    return list(rows.values())


def feedback_basis(s, key):
    item = s["issues"].get(key)
    if not item or item["origin"] != "project" or item["status"] == "closed":
        return None
    return fingerprint([runs.definition(s), item, bridge.source_key(s)])


def discuss_feedback(s, t, key):
    """A developer can ask about the reviewed text, never open a user's private investigation."""
    basis = feedback_basis(s, key)
    require(not t["version"] and s["status"] == "draft" and basis, "请核对当前草稿中收到的项目反馈")
    issue = s["issues"][key]
    keys = issue.get("decisions") or ([issue["decision"]] if issue.get("decision") else [])
    known = {r["key"] for r in s["items"].values() if r["kind"] == "decision"}
    links = [k for k in keys if k in known]
    title = issue["label"]
    t.update(basis=basis, name="反馈访谈 · " + title[:80], dora={
        "focus": "feedback/" + key, "title": title, "topic": discovery.discussion(s["items"], {"decisions": links}),
        "agenda": {"investigation": True, "case": issue["why"], "focus": title,
                   "impact": "这是用户确认提交的反馈，尚未核实。没有授权读取原项目。"},
        "decision": links[0] if len(links) == 1 else "", "decisions": links, "feedback": key,
        "issue": key, "planned": False, "plan": "", "references": {},
        "simulated": bool(s["lab"] or s.get("simulationOnly")), "finding": "", "pending": [], "confirmed": False,
    })


def rerun(store, s, key, actor):
    """Rerun with the original request only. No new instructions or hidden reference material."""
    entry = find(s, key)
    row = next(v for v in public(s) if v["id"] == key)
    require(not row["current"] and any(f["status"] == "merged" for f in row["findings"]),
            "请先审阅并合入这次调查的修改")
    old = next((t for t in s["attempts"] if t["id"] == entry["trial"]), None)
    require(old and old["rendered"] == entry["rendered"] and entry["source"] == bridge.source_key(s),
            "历史资料已经变化，无法同条件复验")
    inputs, mode = runs.trial_sources(s)
    case = old.get("historicalCase")
    if mode["history"]:
        inputs = [v for v in inputs if v["case"] == case]
    require(inputs == old["inputs"], "输入已变化，请在运行记录中选择新的比较范围")
    args = {"scope": old["scope"], "request": old["request"], "formats": old["requestedFormats"],
            "historicalCase": case}
    new = runs.trial(store, s, args, actor)
    require(new["agentRun"]["inputDigest"] == old["agentRun"]["inputDigest"], "复验输入校验不符")
    new["retestOf"] = old["id"]
    new["retestInvestigation"] = entry["id"]
    return new
