"""A scoped learning batch shared by a Markdown Wiki and, when the evidence permits, a trial Agent."""
from __future__ import annotations

import shutil
from collections import Counter
from copy import deepcopy
from itertools import chain

from ... import learning, sources
from ...ontology import require
from . import checkpoint_drafts, checkpoint_store, checkpoints, intake, pilots as pilot_options
from . import pipeline, reading, selection, streaming, study_inquiry, vision
from .session import ACTION_STYLE, DECISION_STUDY, Session, load, new_agent, save, staging


def register(folder, paths, *, goal=None, mode="auto", base_wiki=None, wiki_refs=(), agent_name=None,
             catalogue=True, elements=(), ontology_study=True,
             pilots=(), early_inputs=(), early_references=(), pilot_team=None):
    """New studies use the current decoder. Resume must keep the decoder pinned by the old snapshots."""
    require(mode in {"auto", "knowledge", "ability"}, "学习模式无效")
    require(not wiki_refs or base_wiki is not None, "选择 Wiki 页面请同时指定 --base-wiki")
    require(mode != "knowledge" or agent_name is None, "仅知识学习不能同时指定 Agent")
    files = intake.materials(paths, folder) if paths else []
    marked = intake.materials(elements, folder) if elements else []
    original = {m.path.resolve() for m in files}
    files.extend(m for m in marked if m.path.resolve() not in original)
    require(files, "请至少登记一份学习资料")
    element_paths = {m.path.resolve() for m in marked}
    options = {"mode": mode, "goal": (goal or "").strip()}
    if ontology_study:
        options["ontologyStudy"] = True
    require(len(options["goal"]) <= 4000, "学习目标过长")
    identity = {}
    if mode != "knowledge" and (agent_name is not None or mode == "ability" or options["goal"] or marked):
        default = " ".join(options["goal"].split())[:64] or "新建 Agent"
        identity["agent"] = new_agent(default if agent_name is None else agent_name)
        if (agent_name is not None or marked) and not options["goal"]:
            options["mode"] = "ability"
    purpose = options["goal"] or selection.DEFAULT_GOAL
    with staging(folder) as dest:
        learning.init(dest, "collection", purpose)
        src = sources.Sources(dest)
        manifest = []
        prior = []
        if base_wiki is not None:
            from ...wiki import compilation

            root = dest / "base-wiki"
            options["base"] = compilation.snapshot(base_wiki, root, folder)
            if wiki_refs:
                prior = list(compilation.selected_notes(root, wiki_refs))
        inherited = ((intake.Material(path, path.name), page) for path, page in prior)
        for i, (item, page) in enumerate(chain(((p, None) for p in files), inherited), 1):
            path = item.path
            try:
                meta = src.add(path, f"doc{i}@1", "reference", catalogue=catalogue)
            except ValueError as exc:
                raise ValueError(f"{path.name} · {exc}") from exc
            if meta["format"] == ".md" and page is None:
                from ...wiki.compilation import note_identity

                try:
                    page = note_identity(src.blob(meta["ref"])[1])
                except UnicodeError:
                    page = None
            if page:
                require(not any(m.get("wikiPage", {}).get("id") == page["id"] for m in manifest),
                        "同一 Wiki 页面不可重复或混用多个版本，请核对 " + page["id"])
                meta["wikiPage"] = page
            if path.resolve() in element_paths:
                meta["elements"] = True
                identity.setdefault("elementRefs", []).append(meta["ref"])
            manifest.append({**meta, **item.names})
        if len(manifest) >= 4:
            options["projects"] = True
        experiment = pilot_options.registration(manifest, pilots, early_inputs, early_references, pilot_team)
        require(not pilot_team or identity.get("agent"), "向 Studio 团队开放试点须登记学习中的 Agent")
        save(dest / "intake.json", {"goal": purpose, "files": manifest, "hold": [], "collection": options,
                                    **identity, **experiment})


def _read(s, allow_images, *, incremental=True):
    state = s.get("batch") if (s.path / "batch.json").exists() else None
    if state is None:
        state = s.put("batch", {"scope": sources.fingerprint(s.manifest), "images": allow_images})
    require(state["images"] == allow_images, "图文授权范围已改变，请新开学习目录或按原授权继续")
    plan = _restore(s, state)
    if not s.reading:
        streaming.prepare(s, state, incremental=incremental)
        require(any(f["blocks"] for f in s.reading["files"]), "资料没有可读内容，无法判断学习方式")
        state["reading"] = s.reading["digest"]
        s.put("batch", state)
    if "route" not in state:
        s.progress("classify")
        plan = selection.classify(s)
        s.put("route", plan)
        state["route"] = sources.fingerprint(plan)
        s.put("batch", state)
    if s.manifest.get("pilot"):
        study_inquiry.investigate(s, state)
    return state, plan


def _restore(s, state):
    require(state["scope"] == sources.fingerprint(s.manifest), "学习范围已改变")
    if state.get("vision") and (s.visual or {}).get("digest") != state["vision"]:
        s.visual = vision.restore(s.path, state["vision"])
    if state.get("reading") and (s.reading or {}).get("digest") != state["reading"]:
        reading.restore(s, state["reading"])
    if state.get("route"):
        plan = s.get("route")
        require(state["route"] == sources.fingerprint(plan), "分流记录已改变")
        return plan


def _binding(s, state):
    return {k: state[k] for k in ("scope", "reading", "route", "wiki", "context", "outline") if k in state}


def _groups(plan, elements=()):
    if not plan.get("cases"):
        return {}
    uses = {"input": "pastIn", "history": "pastOut", "reference": "guide"}
    return {ref: {"case": plan["cases"].get(ref, ""), "use": "elements" if ref in elements else uses[role]}
            for ref, role in plan["roles"].items()}


def ability(s):
    state = s.get("batch") if (s.path / "batch.json").is_file() else {}
    require(state.get("wiki") and _restore(s, state)["mode"] == "ability"
            and (s.path / "ability/intake.json").is_file(), "尚无能力学习候选，请先核对分流结果和项目配对")
    child = Session(s.path / "ability", invoke=s.invoke, pilot_feedback=bool(s.manifest.get("pilot")))
    plan = s.get("route")
    outline = child.manifest.get("checkpointOntology")
    elements = (outline or {}).get("elementRefs", s.manifest.get("elementRefs", []))
    require(child.manifest.get("batch") == _binding(s, state)
            and ("context" not in state or state["context"] == sources.fingerprint(
                child.manifest.get("checkpointKnowledge", [])))
            and state.get("outline") == (sources.fingerprint(outline) if outline else None)
            and child.manifest.get("elementRefs", []) == elements
            and child.goal == plan["goal"]
            and child.manifest.get("groups", {}) == _groups(plan, elements)
            and child.manifest["files"] == [
                {**f, "project": "build", "role": plan["roles"][f["ref"]]}
                for f in s.manifest["files"]
            ], "能力学习目录与已核实的资料不符")
    return child


def _project(s, state, plan, *, folder=None, knowledge=(), outline=None):
    """Rebind only checked roles. No second model reading, no Wiki or history in the blind trial."""
    roles = plan["roles"]
    with staging(folder or s.path / "ability") as dest:
        learning.init(dest, "build", plan["goal"])
        target = sources.Sources(dest)
        files = []
        for info in s.manifest["files"]:
            ref = info["ref"]
            meta = target.import_snapshot(s.source, ref, ref, role=roles[ref])
            files.append({**info, **meta})
        manifest = {
            "goal": plan["goal"], "files": files, "hold": s.manifest["hold"], "preset": 0,
            "actionStyle": ACTION_STYLE, "decisionStudy": DECISION_STUDY,
            "contract": {"deliver": plan["goal"], "criteria": "", "formats": []},
            "batch": _binding(s, state),
        }
        # A private copy may finish its own interview after handoff. Carry only
        # the retry guidance, never the parent's sharing or early access grants.
        if s.manifest.get("pilot"):
            manifest["pilotFeedback"] = True
        elements = (outline or {}).get("elementRefs", s.manifest.get("elementRefs", []))
        if groups := _groups(plan, elements):
            manifest["groups"] = groups
        if elements:
            manifest["elementRefs"] = elements
        if outline:
            manifest["checkpointOntology"] = outline
        if knowledge:
            manifest["checkpointKnowledge"] = list(knowledge)
        if not s.manifest.get("collection"):
            for key in ("contract", "elementRefs", "groups"):
                if key in s.manifest:
                    manifest[key] = s.manifest[key]
        progress = {"done": []}
        if s.visual:
            if folder is None:
                shutil.copytree(s.path / "vision", dest / "vision")
            else:
                vision.copy_evidence(s.path / "vision", dest / "vision", s.visual["rows"])
            rows = [{**row, "role": roles[row["ref"]]} for row in s.visual["rows"]]
            if s.manifest.get("collection"):
                manifest["originalVision"] = s.visual["digest"]
            progress["visualDigest"] = vision.persist(dest / "vision", rows, hosted=s.visual["model"] == "host")["digest"]
        save(dest / "intake.json", manifest)
        save(dest / "progress.json", progress)


def _seed(child, s, plan):
    # Commit the project *before* reducing large note sets. Valid merge turns must
    # survive a later interrupted merge just as the original block receipts do.
    child.share_blind_attempts(s.path / checkpoint_store.ROOT / "blind")
    progress = child.get("progress")
    if progress.get("readingDigest"):
        return
    require(not progress["done"], "能力学习缺少原始通读记录")
    if s.visual:
        child.visual = vision.restore(child.path, progress["visualDigest"])
    roles = plan["roles"]
    notes = [
        {**{k: n[k] for k in ("part", "summary", "evidence")}, "role": roles[n["ref"]] if "ref" in n else n["role"]}
        for n in s.reading["notes"]
    ]
    counts = [{**f, "role": roles[f["ref"]]} for f in s.reading["files"]]
    reading.persist(child, counts, notes)
    progress["readingDigest"] = child.reading["digest"]
    child.put("progress", progress)


def _trace(s, report):
    """Only direct decision citations point to sources. A topic on the same page is not proof."""
    from ...wiki.compilation import source_id

    files = {f["ref"]: f for f in s.manifest["files"]}
    locations = {r["source"]: r["where"] for r in (s.visual or {}).get("rows", [])}
    traces = {}
    for decision, evidence in report.get("evidence", {}).items():
        traces[decision] = []
        for item in evidence:
            ref, _, location = item["source"].partition("/")
            meta = files.get(ref)
            if not meta:
                continue
            prior = meta.get("wikiPage", {})
            key = prior.get("id") or source_id(meta)
            page = "base-wiki/" + prior["path"] if prior.get("path") else f"knowledge/wiki/{source_id(meta)}.md"
            row = {"page": page, "knowledgeId": key, "sha256": meta["sha256"],
                   "source": item["source"], "location": location, "quote": item["quote"]}
            if item["source"] in locations:
                row.update(visual=locations[item["source"]], reviewRequired=True)
            traces[decision].append(row)
    return traces


def impact(s, wiki=None):
    """Follow real citations and explicit decision dependencies. Never infer a rule from a topic link."""
    from ...wiki.compilation import revisions, source_id

    report = describe(s)
    require(report.get("wiki"), "请先完成知识库整理")
    records = load(s.path / "knowledge/derived/learning.json")["files"]
    pin = report["wiki"].get("indexDigest")
    require(not pin or pin == sources.fingerprint(records), "知识库来源索引已变化")
    entries = {row["ref"]: row for row in records}
    cited = {}
    for decision, points in report.get("knowledgeTrace", {}).items():
        for point in points:
            cited.setdefault(point["source"].partition("/")[0], set()).add(decision)
    if report.get("ontology") and not report.get("version"):
        from . import ontology_draft

        draft = ontology_draft.read(s.path / checkpoint_store.ROOT, report["ontology"])
        for row in ontology_draft.decisions(draft):
            for link in row["matches"]:
                if link["status"] == "applied":
                    cited.setdefault(link["evidence"]["ref"], set()).add(row["decision"])
    proposals = {}
    for p in report.get("evolution", []):
        for edit in p["operations"]:
            for ref in {p["evidence"][i-1]["ref"] for i in edit["evidence"]}:
                proposals.setdefault(ref, []).append({"proposal": p["id"], "op": edit["op"], "kind": edit["kind"],
                                                      "from": edit["from"], "to": [v["id"] for v in edit["to"]]})
    edges = {}
    if version := report.get("version"):
        for d in s.get("ability/" + version)["decisions"]:
            for dep in d.get("depends", []):
                edges.setdefault("business." + dep, set()).add("business." + d["id"])
    rows = []
    for meta in s.manifest["files"]:
        page = meta.get("wikiPage")
        key = page["id"] if page else source_id(meta)
        direct = cited.get(meta["ref"], set())
        if not direct and not page and meta["ref"] not in proposals:
            continue
        affected = set(direct)
        queue = list(direct)
        while queue:
            new = edges.get(queue.pop(), set()) - affected
            affected.update(new)
            queue.extend(new)
        revision = entries[meta["ref"]].get("pageRevision") if pin else None
        row = {
            "id": key, "ref": meta["ref"], "sourceSha256": meta["sha256"],
            "kind": "wiki" if page else "source",
            "revision": meta["sha256"] if page else revision,
            "direct": sorted(direct), "downstream": sorted(affected - direct),
        }
        if meta["ref"] in proposals:
            row["proposals"] = proposals[meta["ref"]]
        rows.append(row)
    review = set()
    if wiki is not None:
        current = revisions(wiki, {r["id"] for r in rows})
        for row in rows:
            new = current.get(row["id"])
            row["currentRevision"] = new
            row["state"] = ("missing" if not new else "unknown" if not row["revision"]
                            else "unchanged" if row["revision"] == new else "changed")
            if row["state"] != "unchanged":
                review.update(row["direct"] + row["downstream"])
    return {"version": report.get("version"), "compared": wiki is not None, "references": rows,
            "review": sorted(review), **({"ontology": report["ontology"]} if "ontology" in report else {})}


def _report(s, state, plan, result=None):
    report = {"status": "incomplete", "next": "read", "done": []}
    if snapshot := checkpoint_store.latest(s):
        report["checkpoint"] = snapshot
    if pointer := (snapshot or {}).get("ontology") or state.get("ontology"):
        report["ontology"] = pointer
        if state.get("wiki"):
            from . import ontology_draft
            report["ontologyFiles"] = ontology_draft.output(s, pointer).relative_to(s.path).as_posix()
    if s.visual:
        report["vision"] = vision.public(s.visual)
    if s.reading:
        report.update(coverage=reading.public(s), next="classify", done=["read"])
    if plan:
        report.update(route=plan, status="classified", next="wiki", done=["read", "classify"])
    if state.get("wiki"):
        report.update(wiki=state["wiki"], done=["read", "classify", "wiki"], status="complete", next=None)
        if update := state.get("updatedOverview"):
            report["wiki"] = {**state["wiki"], "archivedOverview": state["wiki"]["overview"], "overview": update}
        if plan["needsExamples"]:
            report.update(status="needs_examples", next="pair")
        if plan.get("unconfirmedElements"):
            report.update(status="complete_with_gaps", next="review")
        if plan["mode"] == "ability":
            report.update(status="ready", next="discover", project="ability")
    if result:
        report.update(result)
        if result.get("evidence"):
            report["knowledgeTrace"] = _trace(s, result)
        report["status"] = "waiting" if result.get("waiting") else "learning" if result["next"] else "complete"
    if not state.get("wiki") and (s.path / "reading-progress.json").exists():
        activity = s.get("reading-progress")
        if activity.get("phase") == "images":
            activity["unit"] = "images"  # Legacy runs had no denominator or document checkpoint.
        elif activity.get("phase") == "reading":
            activity["unit"] = "blocks"
        report["activity"] = activity
    if report["status"] == "complete" and (state["wiki"]["unread"] or report.get("vision", {}).get("unread")):
        report["status"] = "complete_with_gaps"
    return report


def describe(s):
    if not (s.path / "batch.json").exists():
        return {"status": "registered"}
    state = s.get("batch")
    plan = _restore(s, state)
    result = None
    if state.get("wiki") and plan["mode"] == "ability" and (s.path / "ability").exists():
        child = ability(s)
        done = child.get("progress")["done"]
        if done:
            result = pipeline.describe(child, done)
        elif (child.path / "reading-progress.json").exists():
            result = {"done": [], "next": "discover", "activity": child.get("reading-progress")}
    return _report(s, state, plan, result)


def advance(s, *, allow_images, once=False):
    with checkpoint_store.writer(s):
        before = (s.path / "batch.json").exists() and s.get("batch").get("route")
        state, plan = _read(s, allow_images, incremental=not once)
        if once and not before:
            return _report(s, state, plan)
        compiled = not state.get("wiki")
        warning = plan["reason"] if plan.get("unconfirmedElements") else ""
        if compiled:
            from ...wiki import compilation
            fresh = not (s.path / "knowledge").exists()
            state["wiki"] = compilation.compile_batch(s, plan, connect=checkpoints.connect)
            study_inquiry.publish_update(s, state, fresh=fresh, warning=warning)
            s.put("batch", state)
        else:
            study_inquiry.publish_update(s, state, fresh=False, warning=warning)
        checkpoints.finish(s, plan)
        snapshot = checkpoint_store.latest(s) or {}
        if pointer := snapshot.get("ontology") or state.get("ontology"):
            from . import ontology_draft, ontology_impact

            ontology_impact.verify(s, ontology_draft.read(s.path / checkpoint_store.ROOT, pointer))
            ontology_draft.publish(s, pointer)
        if compiled and once:
            return _report(s, state, plan)
        result = None
        if plan["mode"] == "ability":
            if not (s.path / "ability").exists():
                context = checkpoint_drafts.for_goal(s, checkpoint_store.Archive(s), plan)
                state["context"] = sources.fingerprint(context)
                outline = ontology_draft.outline(s.path / checkpoint_store.ROOT, pointer) if pointer else None
                if outline:
                    state["outline"] = sources.fingerprint(outline)
                s.put("batch", state)
                _project(s, state, plan, knowledge=context, outline=outline)
            child = ability(s)
            _seed(child, s, plan)
            result = pipeline.advance(child, once=once, allow_images=allow_images)
            checkpoints.finish(s, plan, child)
        return _report(s, state, plan, result)


def compact(s, report):
    result = {"registered": {"materials": len(s.manifest["files"])}, "mode": s.manifest["collection"]["mode"]}
    selected = [f["wikiPage"]["id"] for f in s.manifest["files"] if "wikiPage" in f]
    if selected:
        result["wikiReferences"] = selected
    if "route" in report:
        plan = report["route"]
        result["route"] = {k: plan[k] for k in ("mode", "reason", "goal", "needsExamples")}
        for k in ("unconfirmedRoles", "unconfirmedElements"):
            if k in plan:
                result["route"][k] = plan[k]
        result["route"]["counts"] = dict(Counter(plan["roles"].values()))
        result["route"]["support"] = plan["support"]
        if plan.get("cases"):
            result["route"]["cases"] = len(set(plan["cases"].values()))
    if report.get("knowledgeTrace"):
        result["citedSources"] = len({r["sha256"] for rows in report["knowledgeTrace"].values() for r in rows})
    for k in ("wiki", "project", "ontology", "ontologyFiles"):
        if k in report:
            result[k] = deepcopy(report[k])
    return result
