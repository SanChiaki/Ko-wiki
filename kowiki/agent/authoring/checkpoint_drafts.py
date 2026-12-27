"""Build scoped, trial-only definitions from independently checked complete examples."""
from __future__ import annotations

from collections import defaultdict
from copy import copy

from ... import sources
from ...ontology import require
from . import checkpoint_store as store
from . import pilots, pipeline, selection, study_inbox, vision
from .candidate import candidate
from .session import Session


def _groups(s, records, by_ref):
    """Never join examples by arrival time. Recheck grouping if a longer project key appears."""
    if not s.manifest.get("collection"):
        anchors = [r for r, m in by_ref.items() if m["role"] in ("input", "history")]
        if not all(r in records for r in anchors):
            return {}, 1
        return {"paired": list(records)}, 0
    if s.manifest["collection"]["mode"] == "knowledge":
        return {}, 0
    roles, keys = {}, defaultdict(set)
    for ref, record in records.items():
        roles[ref] = selection.file_role(s, by_ref[ref], record["notes"])
    parts = [part for ref, role in roles.items() if role in ("input", "history")
             for part in records[ref]["notes"] if part["role"] == role and part.get("project")]
    names = {p["project"]["key"] for p in parts}
    for part in parts:
        keys[part["ref"]].update(selection._project_keys(s, part, names))
    explicit = set().union(*keys.values())
    groups = defaultdict(list)
    pending = 0
    for ref in by_ref:
        if roles.get(ref) not in ("input", "history"):
            continue
        if len(keys[ref]) > 1 or (not keys[ref] and (len(explicit) > 1 or "unclear" in roles.values())):
            pending += 1
            continue
        label = next(iter(keys[ref] or explicit), None)
        groups["case-" + sources.fingerprint(label)[:12]].append(ref)
    complete = {}
    for label, refs in groups.items():
        if {roles[ref] for ref in refs} == {"input", "history"}:
            complete[label] = refs
        else:
            pending += 1
    return complete, pending


def _context(records, refs, current, edges):
    from ...wiki.compilation import _topic_id

    related = {_topic_id(t) for ref in refs for n in records[ref]["notes"] for t in n.get("topics", ())}
    return _related(related, current, edges)


def _related(related, current, edges):
    # Follow explicit dependencies, without treating a nearby article as evidence of a project pairing.
    adjacent = defaultdict(set)
    for (a, b), edge in edges.items():
        if edge["relation"] == "uses":
            adjacent[a].add(b)
        elif edge["relation"] == "contradicts":
            adjacent[a].add(b)
            adjacent[b].add(a)
    todo = list(related)
    while todo:
        for key in adjacent[todo.pop()] - related:
            related.add(key)
            todo.append(key)
    return [{k: current[key][k] for k in ("topic", "title", "type", "claim", "caution", "basis")}
            for key in sorted(related) if key in current]


def for_goal(s, archive, plan):
    """Use the same corrected knowledge for the final candidate and the in-progress trials."""
    from ...wiki.compilation import _topic_id

    related = {_topic_id(t) for n in s.reading["notes"] if plan["roles"][n["ref"]] in ("input", "history")
               for t in n["topics"]}
    return _related(related, archive.current, archive.edges)


def _view(s, refs, records, by_ref):
    view = copy(s)
    selected = set(refs)
    files = [m for ref, m in by_ref.items() if ref in selected]
    view.manifest = {**s.manifest, "files": files}
    view.manifest["hold"] = [k for k in s.manifest["hold"] if k.partition("/")[0] in selected]
    for field in ("groups", "elementRefs"):
        if field in view.manifest:
            original = view.manifest[field]
            view.manifest[field] = ({r: v for r, v in original.items() if r in selected}
                                    if isinstance(original, dict) else [r for r in original if r in selected])
    view.accepted = {}
    view.source = sources.Sources(s.path)
    ordered = [records[m["ref"]] for m in files]
    rows = [row for r in ordered for row in r["visuals"]]
    view.visual = vision.report(rows) if rows else None
    view.reading = {"files": [r["counts"] for r in ordered], "notes": [n for r in ordered for n in r["notes"]]}
    return view


def seal(s, child, archive, case, basis, refs, context, *, proposals=None):
    identity = s.manifest.get("agent", {})
    agent_id = identity.get("id") or "study-" + sources.fingerprint([archive.binding, case])[:20]
    name = identity.get("name") or "阶段试做 · " + child.goal[:120]
    bundle = candidate(child, name=name, agent_id=agent_id,
                       version=f"0.1.{len(archive.history) + 1}", preview=True)
    done = child.get("progress")["done"]
    draft = child.get("revised" if "distill" in done else "contrasted")
    if proposals is None:
        proposals = pipeline.describe(child, done).get("evolution", [])
    # Evidence and review details are readable in the study only, outside the runtime bundle.
    decisions = [{k: d[k] for k in ("id", "label", "goal", "method", "depends", "evidence")}
                 for d in draft["decisions"]]
    early = case != "batch" and "interview" in done and pilots.active(s, "questions")
    return {
        **({"prompts": study_inbox.preview(child)} if early else {}),
        "decisions": store._store(archive.root, "decisions", decisions),
        **({"evolution": store._store(archive.root, "evolution", proposals)} if proposals else {}),
        "case": case, "basis": basis, "refs": refs, "goal": child.goal,
        "topics": [v["topic"] for v in context], "version": archive.next_id,
        "object": store.save_agent(s, bundle), "digest": bundle["digest"],
        "questions": len(pipeline.waiting(child)) if "interview" in done else None,
    }


def _build(s, archive, case, basis, view, refs, context, outline):
    from . import collection

    root = archive.root / "work" / basis
    if view.manifest.get("collection"):
        # The pairing verifier receives just this case. Reuse exact validated turns across revisions.
        verify = copy(view)
        verify.path = archive.root / "pairing" / case
        plan = selection.classify(verify)
        if plan["mode"] != "ability":
            return None
    else:
        plan = {"goal": view.goal, "roles": {f["ref"]: f["role"] for f in view.manifest["files"]}}
    state = {"scope": sources.fingerprint(view.manifest), "reading": sources.fingerprint(view.reading),
             "route": sources.fingerprint(plan), "wiki": {"basis": basis}}
    if not root.exists():
        collection._project(view, state, plan, folder=root, knowledge=context, outline=outline)
    child = Session(root, invoke=s.invoke, pilot_feedback=bool(s.manifest.get("pilot")))
    require(child.manifest.get("batch") == collection._binding(view, state)
            and child.manifest.get("checkpointKnowledge", []) == context
            and child.manifest.get("checkpointOntology") == outline
            and child.manifest["files"] == [{**m, "role": plan["roles"][m["ref"]], "project": "build"}
                                             for m in view.manifest["files"]], "试做项目或证据范围已改变")
    collection._seed(child, view, plan)
    status = pipeline.advance(child, allow_images=bool(view.visual))
    return seal(s, child, archive, case, basis, refs, context, proposals=status.get("evolution", []))


def schedule(s, archive, records, pins, current, edges, *, ontology=None):
    """Carry forward valid trials. Invalidate affected ones before their replacements are ready."""
    by_ref = {m["ref"]: m for m in s.manifest["files"]}
    view = copy(s)
    view.source = sources.Sources(s.path)
    groups, pending = _groups(view, records, by_ref)
    from . import ontology_draft

    outline = ontology_draft.outline(archive.root, ontology or archive.ontology) if groups else None
    if (groups and not outline and s.manifest.get("collection") and s.manifest.get("elementRefs")
            and pilots.active(s, "reading")):
        # These drafts all depend on the explicitly requested inventory, possibly still being read.
        return [], pending + len(groups), {}
    previous = {draft["case"]: draft for draft in archive.drafts}
    drafts, jobs = [], {}
    for case, refs in groups.items():
        selected = set(refs)
        selected.update(r for r in s.manifest.get("elementRefs", ()) if r in records)
        if outline:
            selected.update(outline["elementRefs"] + outline["references"])
        context = _context(records, refs, current, edges) if s.manifest.get("collection") else []
        # Include the actual reference behind a revised rule. Case inputs and deliverables
        # from another project can never enter this projection through a topic match.
        scoped = []
        for topic in context:
            ref = topic["basis"]["source"].partition("/")[0]
            if ref not in selected and selection.file_role(s, by_ref[ref], records[ref]["notes"]) != "reference":
                continue
            scoped.append(topic)
            selected.add(ref)
        context = scoped
        refs = [r for r in by_ref if r in selected]
        if any(current[row["topic"]]["change"] == "conflict" for row in context):
            pending += 1
            continue
        basis = sources.fingerprint([archive.binding, {r: pins[r] for r in refs}, context,
                                     *([outline] if outline else [])])
        if case in previous and previous[case]["basis"] == basis:
            store.agent(s, previous[case])
            drafts.append(previous[case])
            continue
        jobs[case] = (basis, refs, context, outline)
    return drafts, pending, jobs


def train(s, archive, records, jobs=None):
    """Each finished case gets its own usable version, even if a later case fails."""
    if jobs is None:
        _, _, jobs = schedule(s, archive, records, archive.files, archive.current, archive.edges)
    by_ref = {m["ref"]: m for m in s.manifest["files"]}
    while archive.training:
        case, *remaining = archive.training
        require(case in jobs, "待续学的案例与证据不符")
        basis, refs, context, outline = jobs[case]
        view = _view(s, refs, records, by_ref)
        draft = _build(s, archive, case, basis, view, refs, context, outline)
        drafts = [*archive.drafts, draft] if draft else archive.drafts
        pending = archive.history[-1]["pendingCases"] - int(bool(draft))
        archive.commit("preview", {}, [], drafts, pending, training=remaining)
