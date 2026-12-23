"""Studio bindings for evidence-driven builds. Does not import or select an application."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from ... import learning, sources
from ...ontology import require
from ...registry import digest, identifier
from ...sources import fingerprint
from .. import dsh, model
from ..builder import definitions, study
from ..builder import materials as docs
from ..store import now, short
from . import author, interview, pages, pipeline, review
from .session import Session, save

_mutex = threading.Lock()
_running = set()


@contextmanager
def exclusive(key):
    with _mutex:
        require(key not in _running, "该任务已由团队成员启动，请稍后刷新")
        _running.add(key)
    try:
        yield
    finally:
        with _mutex:
            _running.remove(key)


def enabled(s):
    return dsh.configured() and study.enabled(s)


def source_key(s):
    return fingerprint(
        [s["contract"], s.get("resetAt"), [(d["id"], d["sha"]) for d in docs.pick(s, docs.TRAIN)]]
    )


def validate_sources(s):
    groups = docs.groups(s)
    require(not study.outstanding(s), "先说明冲突版本的适用范围")
    cases = [g for key, g in groups.items() if key.startswith("case-")]
    require(
        cases and all({f["use"] for f in g} == set(docs.HISTORY) for g in cases),
        "每个历史项目都需要配对的输入表与历史交付件",
    )
    return cases


def _session(store, s):
    cases = validate_sources(s)
    folder = store.root / "growth" / identifier(s["id"]) / source_key(s)
    mapping = {}
    if not (folder / "intake.json").exists():
        from tempfile import TemporaryDirectory

        folder.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        with TemporaryDirectory(dir=folder.parent) as tmp:
            base = Path(tmp) / "study"
            learning.init(base, "build", s["contract"]["deliver"])
            src = sources.Sources(base)
            fs = []
            for prefix, role, groups in (
                ("in", "input", docs.pick(s, {"pastIn"})),
                ("out", "history", docs.pick(s, {"pastOut"})),
                ("ref", "reference", docs.pick(s, docs.GENERAL)),
            ):
                for n, d in enumerate(groups, 1):
                    ext = d["ext"]
                    raw = store.blob(s["id"], d["sha"])
                    if role != "input" and ext not in (".pptx", ".md", ".txt"):
                        raw = "\n".join(
                            a + " " + v for a, v, _ in docs._anchors(docs.decode(raw, ext))
                        ).encode()
                        ext = ".txt"
                    sources.inspect_package(raw, ext)
                    ref = f"{prefix}{n}@1"
                    fs.append({**src._register(lambda raw=raw: raw, ext, ref, role), "name": d["name"]})
                    if role == "reference" or len(cases) > 1:
                        mapping[ref] = {"case": d["case"], "edition": d["edition"], "scope": d["scope"]}
            save(
                base / "intake.json",
                {"goal": s["contract"]["deliver"], "files": fs, "hold": [], "preset": 0, "groups": mapping},
            )
            base.rename(folder)
    return Session(folder)


def intake(session):
    """Deduplicate repeated project workbooks without folding sheets of one project together."""
    layouts = {}
    groups = session.manifest.get("groups", {})
    for f in session.manifest["files"]:
        if f["role"] != "input":
            continue
        sheets = list(session.source.get(f["ref"], runtime=True)[1]["tables"])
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


def accepts(expected, actual):
    def schema(group):
        return sorted(tuple(sorted(item["sheets"])) for item in group)

    patterns = {}
    for item in expected:
        patterns.setdefault(item.get("layout", 1), []).append(item)
    return any(schema(group) == schema(actual) for group in patterns.values())


def template_project(s, pid, name):
    p = model.empty(pid, name)
    p.update(deepcopy(s["learned"]))
    p["inferredInputs"] = deepcopy(s["intake"])
    return p


def package(s, session, status, actor):
    """Only the projection goes into an edition. Historical examples stay in the build revision."""
    pending = status["next"] is not None
    status["references"] = {}
    for entry in session.manifest["files"]:
        scope = session.manifest.get("groups", {}).get(entry["ref"], {})
        doc = next(
            (
                v
                for v in docs.pick(s, docs.TRAIN)
                if v["sha"] == entry["sha256"]
                and ("case" not in scope or scope["case"] == v["case"])
                and v["name"] == entry["name"]
            ),
            None,
        )
        if doc:
            status["references"][entry["ref"]] = doc["id"]
    result = {"growth": status}
    version = status["version"]
    if not version:
        return result
    p = pipeline.projection(session, version)
    p["modules"]["business"]["version"] = "1.0.0"
    for item in p["methods"].values():
        item["version"] = s["version"]
    keys = ("modules", "questions", "methods", "guidance", "decisions", "dependencies", "decisionBindings")
    learned = {k: deepcopy(p[k]) for k in keys if k in p}
    cards = definitions._cards(model.editable_template(p), None)
    profile = intake(session)
    result.update(
        items=cards,
        learned=learned,
        componentHash=fingerprint([cards, profile]),
        intake=profile,
        itemChecks={},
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
                "receipt": {"model": dsh.MODEL, "version": version},
            }
        result["studies"] = reviews
    return result


def reply(s, b, actor):
    require(
        s.get("mode") == "grow" and s.get("growth", {}).get("next") in ("distill", "improve"),
        "请先完成原件对照",
    )
    status = s["growth"]
    plan = status.get("followUp") or status["interview"]
    row = next((r for r in plan["sessions"] if r["decision"] == b["key"]), None)
    require(row and any(k == b["key"] for k, _ in status["waiting"]), "该访谈已完成或已变化")
    for field in interview.DIMENSIONS:
        status.setdefault("answers", []).append(
            {
                "decision": b["key"],
                "field": field,
                "question": row["questions"][field],
                "answer": short(b["fields"][field], 4000),
                "simulated": bool(s["lab"]),
                "by": actor.name,
                "plan": fingerprint(plan),
            }
        )
    status["waiting"] = [r for r in status["waiting"] if r[0] != b["key"]]
    return "答复本轮 DORA · " + b["key"]


def build(store, s, actor):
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
        session = _session(store, s)
        stage = list(pipeline.STAGES)[len(done)]
        if stage == "distill":
            session.put("responses", previous.get("answers", []))
        pipeline.step(session, stage)
        status = pipeline.describe(session, [*done, stage])
        status.update(source=source_key(s), by=actor.name, time=now(), model=dsh.MODEL)
        return package(s, session, status, actor)


def reset(s, b, actor):
    require(s.get("mode") == "grow" and s.get("growth"), "当前没有学习记录")
    require(
        not s.get("changes") and not s.get("issues") and not s.get("sessions"),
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
    ):
        s.pop(key, None)
    s.update(items={}, itemChecks={}, studies={}, resetAt=s["rev"] + 1)
    return "重新学习，历史版本已保留 · " + why


def generate(store, definition, p, files_in, scope):
    require(enabled(definition), "当前团队未启用 dsh Flash，无法用模型试做")
    require(files_in, "请提供当前项目的输入表")
    base = store.root / "deliveries" / identifier(definition["id"])
    key = fingerprint(
        ["shared-judgments/3", definition, scope, [(name, digest(raw)) for name, raw in files_in]]
    )
    with exclusive((base, key)):
        base.mkdir(parents=True, mode=0o700, exist_ok=True)
        session = author.inputs_only(base / key, definition["contract"]["deliver"], files_in)
        require(
            accepts(definition["intake"], intake(session)),
            "请提供同一套完整输入，工作簿和工作表应匹配一种已学习的输入组合",
        )
        author.produce(session, p, scope=scope)
        pages.attach(store, p, session)
        session.put("project", {"selection": p["selection"]})
        p["bindingProfile"] = {
            "scope": scope,
            "inputs": {d["ref"].split("@")[0]: d["ref"] for d in session.manifest["files"]},
        }
        p["growthRun"] = key
        from . import case_audit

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
            waiting=[[v["decision"], dim] for v in plan["sessions"] for dim in interview.DIMENSIONS],
        )
        return status
    b = session.get("reviewed")
    patches = rect.get("turns/distill") if (rect.path / "turns/distill.json").exists() else {}
    changes = status.setdefault("changes", {})
    for k in ("patches", "addFields", "unresolved"):
        changes.setdefault(k, []).extend(patches.get(k, []))
    status["counts"]["reviewed"] = pipeline.counts(b)
    status.update(version="reviewed", next=None, nextLabel=None, label="补访后候选", waiting=[])
    return status


def feedback(store, s, actor):
    """Only unedited learning trials may be compared automatically. Never reopen sealed data."""
    from ..builder import runs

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
        == {v["id"] for v in docs.pick(s, {"pastIn"}) if v["case"] in chosen},
        "请只用一个获准学习的历史项目的完整原输入复盘",
    )
    with exclusive((store.root, s["id"])):
        session = _session(store, s)
        key = trial["growthRun"]
        require(len(key) == 64 and all(c in "0123456789abcdef" for c in key), "试做记录无效")
        run = Session(store.root / "deliveries" / identifier(s["id"]) / key)
        review.challenge(session, run, expected=trial["growthSelection"], case=next(iter(chosen)))
        status = supplement(s["growth"], session, completed=False)
        status.update(by=actor.name, time=now())
        return {"growth": status}


def finish_feedback(store, s, actor):
    status = s["growth"]
    require(not status["waiting"], "请先完成补访")
    with exclusive((store.root, s["id"])):
        session = _session(store, s)
        rect = review.workspace(session)
        plan = status["followUp"]
        require(plan == rect.get("turns/interview"), "该次复盘内容已改变")
        rect.put("responses", [a for a in status.get("answers", []) if a["plan"] == fingerprint(plan)])
        review.finish(session)
        result = supplement(status, session, completed=True)
        result.update(by=actor.name, time=now())
        return package(s, session, result, actor)
