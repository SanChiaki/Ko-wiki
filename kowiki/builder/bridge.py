"""Host-neutral bindings for evidence-driven builds. Does not import or select an application."""

from __future__ import annotations

from copy import deepcopy

from .. import learning, sources
from ..adaptive import author, pages
from ..agent import dsh
from ..agent.authoring import interview, ledger, pilots, pipeline, reading, review, vision
from ..agent.authoring.session import (
    ACTION_STYLE,
    DECISION_STUDY,
    Session,
    save,
    staging,
)
from ..ontology import require
from ..registry import digest, identifier
from ..sources import fingerprint
from ..workspace import model
from ..workspace.exclusive import exclusive
from ..workspace.store import now, short
from . import definitions, ontology_ref, study
from . import materials as docs


def enabled(s):
    return dsh.configured() and study.enabled(s)


def source_key(s):
    return fingerprint(
        [s["contract"], s.get("resetAt"), [(d["id"], d["sha"]) for d in docs.base(s)],
         *([{"ontology": s["ontologySeed"]["digest"]}] if s.get("ontologySeed") else [])]
    )


def row_offer(s):
    growth = s.get("growth") or {}
    version = growth.get("recordCheckVersion", growth.get("version"))
    pin = growth.get("recordPins", {}).get(version)
    if (pin and growth.get("recordLearning", {}).get(version, {}).get("applied")
            and growth.get("source") == source_key(s)):
        return {"version": version, "pin": pin}


def checked_record_study(store, s):
    """Both the comparator and the trial read the same verified private snapshot."""
    from ..agent.authoring import record_check

    growth = s.get("growth") or {}
    offer = row_offer(s)
    require(offer, "请重新打开有效学习快照")
    require((folder_for(store, s) / "intake.json").is_file(), "缺少学习记录")
    session = _session(store, s)
    pins = growth["recordPins"]
    current = session.get("progress").get("recordStudies", {})
    version = offer["version"]
    require(version == record_check.source_version(session, growth.get("version"))
            and all(current.get(k) == v for k, v in pins.items()),
            "学习快照与已保存的构建版本不一致")
    # The handoff verifies standalone receipts before copying and leaves them behind.
    materials = docs.base(s)
    imported = bool(materials) and all(d.get("studyRef") for d in materials)
    return session, version, imported


def row_trial(store, s, pin):
    from ..agent.authoring import candidate, record_check

    session, version, imported = checked_record_study(store, s)
    require(pin == s["growth"]["recordPins"][version], "逐行试算已更新，请重新选择学习快照")
    plan = record_check.row_plan(session, version, verified_import=imported)
    require(plan["study"] == pin, "试算来源已变更")
    return candidate._seal(session, version, s["name"], s["id"], s["version"], plan)


def pilot_source(s):
    return fingerprint([source_key(s), s["id"], s["team"], bool(s["lab"]),
                        [[d.get(k) for k in ("name", "use", "case", "scope", "edition")]
                         for d in docs.base(s)]])


def imported_pilot(s, manifest):
    """Bind the accepted private copy to this handoff, independently of any early sharing."""
    require(s.get("harnessStudy") and manifest.get("pilot"), "缺少已核对的试点交接记录")
    return fingerprint([s["harnessStudy"], pilot_source(s), manifest])


def validate_sources(s):
    require(not study.outstanding(s), "先说明冲突版本的适用范围")
    return validate_cases(s)


def validate_cases(s):
    groups = docs.groups(s)
    cases = [g for key, g in groups.items() if key.startswith("case-")]
    require(
        cases and all(docs.complete(g) for g in cases),
        "每个历史项目都需要配对的输入资料与历史交付件",
    )
    return cases


def folder_for(store, s):
    return store.root / "growth" / identifier(s["id"]) / source_key(s)


def activity(store, s):
    from ..agent.authoring.session import load

    require(s.get("mode") == "grow" and s.get("contract"), "需要已设定目标的空白构建任务")
    checkpoint = folder_for(store, s) / "reading-progress.json"
    if checkpoint.is_file():
        return load(checkpoint)
    return {"phase":"intake", "completed":0, "files":len(docs.base(s))}


def study_findings(store, s, key, start):
    growth = s.get("growth", {})
    doc = s["docs"].get(key)
    require(doc and doc["use"] in docs.TRAIN and growth.get("source") == source_key(s),
            "只能查看本轮学习的有效资料")
    ref = next((k for k, value in growth.get("references", {}).items() if value == key), None)
    pin = growth.get("coverage", {}).get("digest")
    require(ref and pin, "这份资料没有对应的通读记录")
    return reading.findings(folder_for(store,s), pin, ref, start)


def _group(doc):
    return {"use": doc["use"], "purpose": docs.TRAIN[doc["use"]],
            **{k: doc[k] for k in ("case", "edition", "scope")}}


def replay_session(store, s):
    """The learned originals plus what was registered later, in a separate directory.

    Learning reads only `_session`. Replays, reviews and investigations use this view, so a new
    case or knowledge edition is visible to them while the original study record stays byte-identical.
    """
    learned = _session(store, s)
    current = {ref: s["docs"][key] for ref, key in docs.references(s).items() if key in s["docs"]}
    later = {ref: d for ref, d in current.items() if d.get("replayRef") and not d.get("superseded")}
    stale = {ref for ref, d in current.items() if d.get("superseded")}
    if not later and not stale:
        return learned
    keep = [f for f in learned.manifest["files"] if f["ref"] not in stale]
    folder = store.root / "growth-replay" / identifier(s["id"]) / fingerprint(
        [source_key(s), sorted(stale), [(ref, d["sha"], _group(d)) for ref, d in sorted(later.items())]])
    if not (folder / "intake.json").exists():
        with staging(folder) as root:
            learning.init(root, "build", learned.goal)
            src = sources.Sources(root)
            files = []
            for entry in keep:
                item = learned.source.attachment(entry["ref"], entry["name"])
                files.append({**entry, **src.add_attachment(item, entry["ref"], entry["role"])})
            for ref, d in later.items():
                role = {"pastIn": "input", "pastOut": "history"}.get(d["use"], "reference")
                files.append({**src.add_attachment(store.attachment(s["id"], d), ref, role), "name": d["name"]})
            known = learned.manifest.get("groups", {})
            elements = learned.manifest.get("elementRefs")
            save(root / "intake.json", {
                **{k: v for k, v in learned.manifest.items() if k not in ("pilot", "pilotSource", "agent")},
                "files": files,
                "groups": {**{f["ref"]: known[f["ref"]] for f in keep if f["ref"] in known},
                           **{ref: _group(d) for ref, d in later.items()}},
                **({"elementRefs": [r for r in elements if r not in stale]} if elements else {}),
            })
    session = Session(folder, invoke=learned.invoke)
    if learned.visual:
        session.visual = {**learned.visual, "rows": [
            r for r in learned.visual["rows"] if r["source"].partition("/")[0] not in stale]}
    return session


def replayed(store, s):
    """This same definition now, then as it was before each later case added its delivery to the guards."""
    from ..workspace.agent_host import _package_for
    from . import runs

    yield _package_for(store, runs.snapshot(s))
    def case(doc):
        return doc.get("added", {}).get("case")

    # A withdrawn case stays guarded, so its originals can never become acceptance material.
    originals, retired = dict(s["docs"]), list(s["retired"])
    cases = dict.fromkeys(filter(None, map(case, sorted([*originals.values(), *retired], key=lambda d: d["time"]))))
    for key in reversed(cases):
        originals = {k: d for k, d in originals.items() if case(d) != key}
        retired = [d for d in retired if case(d) != key]
        yield _package_for(store, runs.snapshot({**s, "docs": originals, "retired": retired}))


def replayed_agents(store, s):
    return (bundle["digest"] for bundle in replayed(store, s))


def replayed_bundle(store, s, agent):
    """The package a saved report was made with. A definition change still makes the report unusable."""
    bundle = next((b for b in replayed(store, s) if b["digest"] == agent), None)
    require(bundle, "评测使用的定义已变化，请重新评测")
    return bundle


def _session(store, s, *, study_pilot=None, actor=None):
    validate_sources(s)
    folder = folder_for(store,s)
    mapping = {}
    if not (folder / "intake.json").exists():
        with staging(folder) as base:
            learning.init(base, "build", s["contract"]["deliver"])
            src = sources.Sources(base)
            fs = []
            for prefix, role, uses in (
                ("in", "input", {"pastIn"}),
                ("out", "history", {"pastOut"}),
                ("ref", "reference", docs.GENERAL),
            ):
                for n, d in enumerate((d for d in docs.base(s) if d["use"] in uses), 1):
                    ref = f"{prefix}{n}@1"
                    item = store.attachment(s["id"], d)
                    fs.append({**src.add_attachment(item, ref, role), "name": d["name"]})
                    mapping[ref] = _group(d)
            save(
                base / "intake.json",
                {
                    "goal": s["contract"]["deliver"],
                    "files": fs,
                    "hold": [],
                    "preset": 0,
                    "actionStyle": ACTION_STYLE,
                    "decisionStudy": DECISION_STUDY,
                    "recordStudy": ledger.VERSION,
                    "groups": mapping,
                    "contract": s["contract"],
                    **ontology_ref.seed(store, s),
                    **(pilots.paired(fs, s["team"], pilot_source(s)) if study_pilot else {}),
                },
            )
    session = Session(folder)
    if actor and s.get("wiki"):
        from . import wiki

        session.wiki_terms = wiki.term_checker(store, s, actor)
    if study_pilot is not None:
        require(study_pilot == pilots.active(session, "reading"), "已登记的学习方式不能切换，请按原设置继续")
    if "harnessPilot" in s:
        require(s["harnessPilot"] == imported_pilot(s, session.manifest), "学习试点交接范围已改变")
    elif session.manifest.get("pilot"):
        require(session.manifest["pilot"].get("team") == s["team"]
                and session.manifest.get("pilotSource") == pilot_source(s), "学习试点范围已改变")
    progress = s.get("growth", {})
    if progress.get("vision"):
        session.visual = vision.restore(folder, progress["vision"]["digest"])
    if progress.get("coverage"):
        reading.restore(session, progress["coverage"]["digest"])
    return session


def benchmark(store, s, b, actor):
    """Replay a historical decision, independently of release gates and held-out validation."""
    from ..quality import decision_cases
    from ..workspace.agent_host import _package_for
    from . import decision_loop, runs

    require(b.get("authorized") is True, "请确认本次历史回放的模型授权")
    require(enabled(s), "当前团队尚未启用 dsh Flash")
    require(s.get("mode") == "grow" and s.get("learned")
            and s.get("growth", {}).get("source") == source_key(s), "需要当前学习版本和对应的历史输入与交付件")
    decision = short(b.get("decision"), 200)
    element = short(b.get("element", ""), 120, empty=True)
    case = short(b.get("case"), 180)
    bundle = _package_for(store, runs.snapshot(s))
    source = replay_session(store, s)
    folder = source.path / "benchmarks" / fingerprint([decision, case, element])
    with exclusive(("benchmark", str(folder))):
        report = decision_cases.run(bundle, source, decision, folder, case=case, element=element)
    return decision_loop.record(store, s, bundle, source, report, actor)


def review_unit(store, s, group):
    """Revisit only the authorized historical subset, never an uploaded validation file."""
    from ..agent.authoring import unit_learning

    require(enabled(s) and s.get("status") == "draft", "请在启用了模型的草稿中复核")
    status = s.get("growth", {})
    proposal = next((p for p in status.get("deliveryExamples", []) if p.get("group") == group), None)
    require(type(group) is int and proposal and proposal.get("unit"), "未找到对应的历史交付建议")
    require(status.get("source") == source_key(s), "资料已改变，请先更新学习记录")
    ident = fingerprint([proposal["unit"], proposal["examples"]])[:16]
    with exclusive((store.root, s["id"], "review-unit", ident)):
        return unit_learning.revise(_session(store, s), proposal, "unit-review-" + ident)


def intake(session):
    """Deduplicate repeated project workbooks without folding sheets of one project together."""
    layouts = {}
    groups = session.manifest.get("groups", {})
    for f in session.manifest["files"]:
        if f["role"] != "input":
            continue
        sheets = [v["sheet"] for v in session.inputs.profile.values() if v["ref"] == f["ref"]]
        layouts.setdefault(groups.get(f["ref"], {}).get("case", ""), []).append(sheets)
    seen = set()
    result = []
    for rows in layouts.values():
        identity = tuple(sorted(tuple(sorted(sheets)) for sheets in rows))
        if identity in seen:
            continue
        seen.add(identity)
        for sheets in rows:
            result.append(
                {
                    "alias": "in" + str(len(result) + 1),
                    "sheets": sheets,
                    "fields": [],
                    "scope": "",
                    "layout": len(seen),
                }
            )
    if len(seen) <= 1:
        for item in result:
            item.pop("layout")
    return result


def template_project(s, pid, name):
    p = model.empty(pid, name)
    p.update(deepcopy(s["learned"]))
    p["inferredInputs"] = deepcopy(s["intake"])
    return p


def components(s, projection, profile):
    """Build the canonical Studio cards from one validated Agent projection."""
    p = {**model.empty("draft","候选本体"), **projection}
    p["modules"]["business"]["version"] = "1.0.0"
    for item in p["methods"].values():
        item["version"] = s["version"]
    keys = ("modules", "questions", "methods", "guidance", "decisions", "dependencies", "decisionBindings", "decisionNotes")
    learned = {k: deepcopy(p[k]) for k in keys if k in p}
    cards = definitions._cards(model.editable_template(p), None)
    return dict(
        items=cards,
        learned=learned,
        componentHash=fingerprint([cards, profile]),
        intake=profile,
        itemChecks={},
    )


def package(s, session, status, actor):
    """Only the projection goes into an edition. Historical examples stay in the build revision."""
    pending = status["next"] is not None
    status["references"] = {}
    remaining = {doc["id"]: doc for doc in docs.base(s)}
    for entry in session.manifest["files"]:
        scope = session.manifest.get("groups", {}).get(entry["ref"], {})
        doc = next(
            (
                v
                for v in remaining.values()
                if v["sha"] == entry["sha256"]
                and all(k not in scope or scope[k] == v[k] for k in ("case", "use", "edition", "scope"))
                and v["name"] == entry["name"]
            ),
            None,
        )
        if doc:
            status["references"][entry["ref"]] = doc["id"]
            del remaining[doc["id"]]
    if status.get("recordLearning"):
        from ..agent.authoring import record_check

        status["recordCheckVersion"] = record_check.source_version(session, status["version"])
        pins = session.get("progress")["recordStudies"]
        status["recordPins"] = {name: pins[name] for name in status["recordLearning"]}
    result = {"growth": status}
    version = status["version"]
    if not version:
        return result
    result.update(components(s, pipeline.projection(session, version), intake(session)))
    result.update(
        connector={
            "id": "generic",
            "version": "1.0.0",
            "label": "从交付试做中归纳",
            "description": "基于历史实例，不载入预置业务定义",
        },
        simulationOnly=bool(
            s.get("simulationOnly")
            or session.get(version).get("simulated")
            or s["lab"]
            or any(v.get("simulated") for v in status.get("answers", []))
        ),
    )
    if not pending:
        reviews = {}
        for group in docs.groups(s).values():
            key = study.source_key(s, group)
            reviews[key] = {
                "source": key,
                "docs": [d["id"] for d in group],
                "suggestions": [],
                "templates": [],
                "by": actor.name,
                "time": now(),
                "mode": "grow",
                "receipt": {"model": status["model"], "version": version},
            }
        result["studies"] = reviews
    return result


def reply(s, b, actor):
    from ..workspace.store import Conflict

    require(
        s.get("mode") == "grow" and s.get("growth", {}).get("next") in ("distill", "improve"),
        "请先完成原件对照",
    )
    status = s["growth"]
    plan = status["followUp" if status["next"] == "improve" else "interview"]
    key, fields = b.get("key"), b.get("fields")
    row = next((r for r in plan["sessions"] if r["decision"] == key), None)
    require(row, "请从本轮访谈中选择判断")
    pending = [dim for k, dim in status["waiting"] if k == key]
    expected = interview.fields(row)
    if pending != expected or any(a["decision"] == key for a in status.get("answers", [])):
        raise Conflict("该判断已有答复或访谈已变化。请查看最新问答，不能覆盖其他人的记录。")
    require(
        isinstance(fields, dict) and set(fields) == set(expected),
        "请提交经核对的访谈纪要" if expected == [interview.NOTE] else "请完整提交 D、O、R、A 四项答复",
    )
    require(s["lab"] or b.get("simulated", False) is False, "模拟答复请使用演练环境")
    require(type(b.get("trialOnly", False)) is bool, "请核对本次试验范围")
    plan_id = fingerprint(plan)
    answers = [
        {
            "decision": key,
            "field": dim,
            "question": row["focus"] if dim == interview.NOTE else row["questions"][dim],
            "answer": short(fields[dim], 4000),
            "simulated": bool(s["lab"]),
            **({"trialOnly": True} if b.get("trialOnly") else {}),
            "by": actor.name,
            "plan": plan_id,
        }
        for dim in expected
    ]
    status.setdefault("answers", []).extend(answers)
    status["waiting"] = [r for r in status["waiting"] if r[0] != key]
    return "答复本轮 DORA · " + key


def build(store, s, actor, *, allow_images=False, study_pilot=False):
    require(enabled(s), "请为当前团队启用 dsh Flash")
    previous = s.get("growth", {})
    if previous.get("next") == "improve":
        return finish_feedback(store, s, actor)
    done = list(previous.get("done", []))
    require(
        done == list(pipeline.STAGES)[: len(done)] and len(done) < len(pipeline.STAGES), "该候选已完成学习"
    )
    require(not previous.get("waiting"), "请先答复影响交付的判断")
    require(not previous or previous["source"] == source_key(s), "资料已改变，请重新学习")
    with exclusive((store.root, s["id"])):
        stage = list(pipeline.STAGES)[len(done)]
        session = _session(store, s, actor=actor, study_pilot=study_pilot if stage == "discover" else None)
        if stage == "discover":
            require(allow_images is True or not any(d.get("visualOnly") for d in docs.base(s)),
                    "纯图像资料需另行授权 dsh Flash 读图")
            if study_pilot:
                pilots.prepare(session, allow_images)
            elif allow_images is True:
                pipeline.prepare_images(session)
        if stage == "distill":
            session.put("responses", previous.get("answers", []))
        status = pipeline.host_step(session, done, stage, transferred=bool(s.get("harnessStudy")))
        status.update(source=source_key(s), by=actor.name, time=now(), model=dsh.MODEL)
        return package(s, session, status, actor)


def can_reset(s):
    return bool(s.get("mode") == "grow" and s.get("growth")) and not any(
        s.get(key) for key in ("changes", "issues", "sessions")
    )


def reset(s, b, actor):
    require(s.get("mode") == "grow" and s.get("growth"), "当前没有学习记录")
    require(
        can_reset(s),
        "已有协作修改或验证问题，请另建空白草稿以保留本版复核记录",
    )
    why = short(b.get("why"), 400)
    for key in (
        "learned",
        "capabilityPins",
        "growth",
        "intake",
        "componentHash",
        "connector",
        "ack",
        "proof",
        "validation",
        "witness",
        "interviewNotes",
        "decisionReports",
        "studyReplies",
        "studyPending",
        "studyReview",
        "harnessPilot",
        "correctionChecks",
        "caseReviews",
        "additionalChecks",
        "evolutionState",
        "addedCases",
        "wikiRebase",
        "wikiPositions",
        "wikiLinks",
    ):
        s.pop(key, None)
    docs.restart(s, actor)
    s.update(items={}, itemChecks={}, studies={}, resetAt=s["rev"] + 1)
    if s.get("ontologyRef"):
        s["ontologySeed"] = s["ontologyRef"]
    else:
        s.pop("ontologySeed", None)
    return "重新学习，历史版本已保留 · " + why


def generate(store, definition, p, files_in, scope, *, instructions=None):
    require(enabled(definition), "当前团队未启用 dsh Flash，无法用模型试做")
    require(files_in, "请提供当前项目的输入资料")
    from ..adaptive import briefing

    instructions = instructions or {}
    sample = definition.get("styleReference")
    if attachment := instructions.get("style"):
        require(isinstance(attachment, dict) and attachment.get("authorized") is True, "请确认获准参考样式")
        sample = briefing.reference(docs.raw_bytes(attachment.get("data")))
    preferences = briefing.options(
        {**definition["contract"], **definition.get("outputPolicy", {})},
        request=instructions.get("request", ""),
        sample=sample,
        required=instructions.get("format", []),
    )
    base = store.root / "deliveries" / identifier(definition["id"])
    # A sealed answer may block an input but must not steer generation or invalidate a run.
    visible_definition = {k: v for k, v in definition.items() if k != "inputGuards"}
    key = fingerprint(
        [
            "adaptive-delivery/1",
            visible_definition,
            scope,
            preferences,
            [(name, digest(raw)) for name, raw in files_in],
        ]
    )
    with exclusive((base, key)):
        base.mkdir(parents=True, mode=0o700, exist_ok=True)
        session = author.inputs_only(base / key, definition["contract"]["deliver"], files_in)
        blocked = list(definition.get("inputGuards", []))
        if guard := preferences.get("reference", {}).get("guard"):
            blocked.append(guard)
        briefing.isolated(session.source, blocked)
        p["deliveryGuards"] = deepcopy(blocked)
        author.produce(session, p, scope=scope, preferences=preferences)
        pages.attach(store, p, session)
        session.put("project", {"selection": p["selection"]})
        p["bindingProfile"] = {
            "scope": scope,
            "inputs": {d["ref"].split("@")[0]: d["ref"] for d in session.manifest["files"]},
        }
        p["growthRun"] = key
        from ..adaptive import case_audit

        case_audit.register(store, p, session)
    return p


def supplement(status, session, *, completed):
    status = deepcopy(status)
    rect = review.workspace(session)
    plan = rect.get("turns/interview")
    status["followUp"] = plan
    status["steps"]["improve"] = "复盘试做与补访"
    if completed and "improve" not in status["done"]:
        status["done"].append("improve")
    if not completed:
        status.update(
            label="从试做稿发现新分歧",
            next="improve",
            nextLabel="整理补访后的候选",
            waiting=[[v["decision"], dim] for v in plan["sessions"] for dim in interview.fields(v)],
        )
        return status
    if (rect.path / "corrections.json").is_file():
        from ..agent.authoring import corrections

        status["followUpCorrections"] = corrections.read(rect)
    b = session.get("reviewed")
    completed_review = review.completed(session)
    patches = completed_review["changes"]
    if completed_review["evolution"]:
        status.setdefault("evolution", []).extend(completed_review["evolution"])
    changes = status.setdefault("changes", {})
    for k in ("patches", "addFields", "unresolved"):
        changes.setdefault(k, []).extend(patches.get(k, []))
    status["counts"]["reviewed"] = pipeline.counts(b)
    status.update(version="reviewed", next=None, nextLabel=None, label="补访后候选", waiting=[])
    return status


def reflection_trial(s):
    """Only a complete, still-authorized historical input can be compared with its paired example."""
    from . import runs

    trial = runs.trial_now(s)
    require(
        enabled(s) and s.get("growth", {}).get("version") == "revised" and not s["growth"]["next"],
        "请在首版试做后复盘",
    )
    require(
        trial
        and trial.get("growthRun")
        and not s.get("changes")
        and not s.get("sessions")
        and not s.get("issues")
        and not s.get("proof"),
        "有协作修改或验证记录，请从图谱发起访谈",
    )
    chosen = {d["case"] for d in trial["inputs"]}
    require(
        len(chosen) == 1
        and {v["id"] for v in trial["inputs"]}
        == {v["id"] for v in docs.base(s) if v["use"] == "pastIn" and v["case"] in chosen},
        "请只用一个获准学习的历史项目的完整原输入复盘",
    )
    return trial


def can_reflect(s):
    try:
        return bool(reflection_trial(s))
    except ValueError:
        return False


def feedback(store, s, actor):
    trial = reflection_trial(s)
    chosen = {d["case"] for d in trial["inputs"]}
    with exclusive((store.root, s["id"])):
        session = _session(store, s)
        key = trial["growthRun"]
        require(len(key) == 64 and all(c in "0123456789abcdef" for c in key), "试做记录无效")
        if trial.get("agentRun"):
            from ..workspace.agent_host import replay_context

            assessment = replay_context(store, s, trial)
            review.challenge(session, None, expected=trial["growthSelection"],
                             case=next(iter(chosen)), assessment=assessment)
        else:
            run = Session(store.root / "deliveries" / identifier(s["id"]) / key)
            review.challenge(session, run, expected=trial["growthSelection"], case=next(iter(chosen)))
        status = supplement(s["growth"], session, completed=False)
        status.update(by=actor.name, time=now())
        return {"growth": status}


def finish_feedback(store, s, actor):
    status = s["growth"]
    require(not status["waiting"], "请先完成补访")
    with exclusive((store.root, s["id"])):
        session = _session(store, s, actor=actor)
        rect = review.workspace(session)
        plan = status["followUp"]
        require(plan == rect.get("turns/interview"), "该次复盘内容已改变")
        rect.put("responses", [a for a in status.get("answers", []) if a["plan"] == fingerprint(plan)])
        review.finish(session, capture=False)
        result = supplement(status, session, completed=True)
        result.update(by=actor.name, time=now())
        return package(s, session, result, actor)
