"""Incremental learning. A step can be retried without discarding accepted, byte-bound model answers."""

from copy import deepcopy

from ... import sources
from ...ontology import require
from . import families, induction, interview, ontology_share, reading, record_learning, trial, vision
from .evolution import learning
from .session import discover

STAGES = {
    "discover": "从历史交付识别要求",
    "attempt": "用输入独立试做",
    "compare": "对照原件，查找反例",
    "induce": "从差异提炼对象和决策",
    "families": "逐例比较重复内容",
    "reconcile": "修订判断逻辑和依赖",
    "interview": "找出需要访谈的分歧",
    "distill": "按答复形成新版本",
}


def waiting(s):
    plan = s.get("turns/interview")
    entries = s.get("responses") if (s.path / "responses.json").exists() else []
    return [
        (row["decision"], dim)
        for row in plan["sessions"]
        for dim in interview.fields(row)
        if dim not in interview.recorded(row, entries, plan)
    ]


def step(s, stage):
    """Persist each checkpoint only after its evidence and candidate checks have passed."""
    require(stage in STAGES, "该学习步骤不存在")
    if stage == "discover":
        plan = discover(s)
        s.put("research", trial.query_batch(s, "research", plan["queries"], exhibits=s.examples))
    elif stage == "attempt":
        trial.attempt(s)
    elif stage == "compare":
        trial.compare(s)
    elif stage == "induce":
        induction.freeze(s, induction.induce(s), "initial")
    elif stage == "families":
        families.investigate(s)
    elif stage == "reconcile":
        induction.freeze(s, record_learning.learn(s, families.reconcile(s)), "contrasted")
    elif stage == "interview":
        interview.prepare(s)
    else:
        require(not waiting(s), "尚有影响结论的分歧，请先回答访谈")
        induction.freeze(s, interview.refine(s), "revised")
    return stage


def host_step(s, done, stage, *, transferred=False):
    """Host-managed progress uses the same record pins without running assessment here."""
    step(s, stage)
    stages = [*done, stage]
    version = {"reconcile": "contrasted", "distill": "revised"}.get(stage)
    # No questions means no separate revision report. Record completion
    # anyway so an identical, already pinned projection remains checkable.
    if version and (
        (s.path / ("records-" + version + ".json")).is_file()
        or (version == "revised" and (s.path / "records-contrasted.json").is_file())
    ):
        previous = s.get("progress") if (s.path / "progress.json").is_file() else {}
        progress = {**previous, "done": stages}
        record_learning.remember(s, progress, version)
        s.put("progress", progress)
    return describe(s, stages, transferred=transferred)


def prepare_images(s, *, incremental=True):
    """A small paired project can still use its original, single discovery prompt."""
    if len(s.manifest["files"]) <= reading.INLINE_FILES or s.reading:
        vision.prepare(s, authorized=True)
    else:
        from . import streaming

        streaming.prepare(s, {"scope": sources.fingerprint(s.manifest), "images": True}, incremental=incremental)


def advance(s, *, once=False, allow_images=False):
    progress = s.get("progress") if (s.path / "progress.json").is_file() else {"done": []}
    require(progress["done"] == list(STAGES)[: len(progress["done"])], "学习进度异常")
    if progress.get("visualDigest"):
        s.visual = vision.restore(s.path, progress["visualDigest"])
    elif not progress["done"] and allow_images is True:
        if not (s.manifest.get("pilot") and s.visual):
            prepare_images(s, incremental=not once)
        progress["visualDigest"] = s.visual["digest"]
    else:
        require(not allow_images, "已按纯文本开始学习。请在新的学习目录中授权读图。")
        s.visual = None
    if progress.get("readingDigest"):
        reading.restore(s, progress["readingDigest"])
    for stage in list(STAGES)[len(progress["done"]) :]:
        if stage == "distill" and waiting(s):
            break
        step(s, stage)
        if stage in ("reconcile", "distill"):
            record_learning.remember(s, progress, "contrasted" if stage == "reconcile" else "revised")
        if s.reading:
            progress["readingDigest"] = s.reading["digest"]
        if stage == "distill" and (s.path / "corrections.json").is_file():
            from ..projection import portable_graph
            from . import corrections

            pack = corrections.read(s)
            graphs = [portable_graph(projection(s, name)) for name in ("contrasted", "revised")]
            progress["correctionDigest"] = sources.fingerprint(pack)
            progress["correctionReplay"] = corrections.capture(s, *graphs, pack)
        if any(item["receipt"].get("driver") in ("host", "stdio") for item in s.accepted.values()):
            progress["driver"] = "host"
        progress["done"].append(stage)
        s.put("progress", progress)
        if once:
            break
    return describe(s, progress["done"])


def describe(s, done, *, verified_import=False, transferred=False):
    last = done[-1]
    nxt = next((key for key in STAGES if key not in done), None)
    version = (
        "revised"
        if "distill" in done
        else "contrasted"
        if "reconcile" in done
        else "initial"
        if "induce" in done
        else None
    )
    status = {
        "done": list(done),
        "label": STAGES[last],
        "next": nxt,
        "nextLabel": STAGES.get(nxt),
        "tasks": trial.requirements(s),
        "version": version,
        "steps": STAGES,
    }
    if (s.path / "progress.json").is_file():
        progress = s.get("progress")
        if not s.visual and progress.get("visualDigest"):
            s.visual = vision.restore(s.path, progress["visualDigest"])
        if not s.reading and progress.get("readingDigest"):
            reading.restore(s, progress["readingDigest"])
    if s.reading:
        status["coverage"] = reading.public(s)
    if s.visual:
        status["vision"] = vision.public(s.visual)
    if (s.path / "previews").is_dir():
        status["previews"] = {
            p.stem: s.get("previews/" + p.stem) for p in sorted((s.path / "previews").glob("*.json"))
        }
    if "attempt" in done:
        status["attempt"] = s.get("turns/trial")
    if "compare" in done:
        status["contrasts"] = s.get("turns/compare")["contrasts"]
    if "families" in done:
        status["families"] = s.get("families")
        if (s.path / "delivery-examples.json").is_file():
            status["deliveryExamples"] = s.get("delivery-examples")
    if "interview" in done:
        status["interview"] = s.get("turns/interview")
        status["waiting"] = waiting(s)
    if "distill" in done:
        if (s.path / "turns/distill.json").exists():
            status["changes"] = s.get("turns/distill")
        if ((s.path / "corrections.json").is_file() or (s.path / "turns/correction-cases.json").is_file()
                or ((s.path / "progress.json").is_file() and s.get("progress").get("correctionDigest"))):
            from . import corrections

            status["corrections"] = corrections.read(s, imported=verified_import)
            if not verified_import and (s.path / "progress.json").is_file():
                status["correctionReplay"] = s.get("progress").get("correctionReplay")
    if version:
        candidate = s.get(version)
        if candidate.get("requirements"):
            status["tasks"] = candidate["requirements"]
        for name in ("contrasted", "revised"):
            if record := record_learning.read(s, name):
                status.setdefault("recordLearning", {})[name] = record_learning.public(record)
        if candidate.get("decisionNotes"):
            suffix = "-revised" if version == "revised" and (s.path / "decision-sources-revised.json").is_file() else ""
            status["decisionSources"] = s.get("decision-sources" + suffix)
        status["evidence"] = {"business." + d["id"]: d["evidence"] for d in candidate["decisions"]}
        status["counts"] = {
            v: counts(s.get(v))
            for v in ("initial", "contrasted", "revised")
            if (s.path / ("context-" + v + ".json")).exists()
        }
    if (s.path / "responses.json").is_file():
        status["answers"] = s.get("responses")
    if proposals := list(learning.proposals(s, status, transferred=verified_import or transferred)):
        status["evolution"] = proposals
    return status


def counts(b):
    rows = b["decisions"]
    return {
        "objects": len(b["base"]["objects"]),
        "properties": sum(len(o["fields"]) for o in b["base"]["objects"]),
        "relations": len(b["base"]["relations"]),
        "decisions": len(rows),
        # Each decision contributes its natural-language logic alongside its checks and calculations.
        "functions": len(rows) + sum(len(d["functions"]) for d in rows),
        "actions": sum(len(d["actions"]) for d in rows),
        "dependencies": sum(
            len(set(d["inputs"])) + len(set(d["outputs"])) + len(set(d["depends"])) for d in rows
        ),
    }


def projection(s, version):
    b = deepcopy(s.get(version))
    b.setdefault("requirements", trial.requirements(s))
    p = induction.application(b, s.goal)
    shared = ontology_share.registered(s.manifest)
    return ontology_share.annotate(p, shared) if shared else p
