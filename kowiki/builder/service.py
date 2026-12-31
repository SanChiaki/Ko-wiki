"""Role-specific authoring views. Trial snapshots and sealed oracles are disjoint."""

from __future__ import annotations

from copy import deepcopy

from ..agent.artifacts import fidelity, scene
from ..agent.reading import action_text, field_labels, prose
from ..ontology import require
from ..quality import capability, layers, policy, reports, rubric, vision_model, visual
from ..quality import validation as evidence_review
from ..tasks import catalog as capabilities
from ..sources import fingerprint
from ..workspace import catalogs, knowledge as libraries, ontologies, providers as assistant
from ..workspace.store import Forbidden
from . import (
    acceptance,
    applicability,
    case_offers,
    change_replay,
    criteria,
    delivery,
    feedback,
    gates,
    graph,
    harness,
    harness_changes,
    inbox,
    interview_chat,
    manuals,
    ontology_ref,
    preview_access,
    proposals,
    recheck,
    run_history,
    runs,
    study,
    study_panel,
    workflow,
)
from . import definitions as defs
from . import materials as docs
from . import repository as repo


def _current_benchmark(s, record):
    from .decision_loop import current

    return current(s, record)


def _scoped(report):
    """Compute display counts for legacy replays without replacing their stored evidence."""
    if "scopeMetrics" in report:
        return report
    return {**report, "scopeMetrics": capability.history(report["cases"])}


def _replay_overview(store, s, result):
    """Keep the latest autonomous replay separate from held-out scores and controls."""
    from .decision_loop import replay_metrics

    records = result.get("decisionReports", [])
    sources = {v["id"]: v for v in s.get("decisionReports", [])}

    def metrics(entry):
        if not entry.get("scopeMetrics") or not entry.get("baseline"):
            entry["baseline"], entry["scopeMetrics"] = replay_metrics(store, s, sources[entry["id"]])
        return entry["scopeMetrics"]

    for entry in records[-4:]:
        if entry["current"]:
            metrics(entry)
    latest = next((r for r in reversed(records) if r["current"]), None)
    if not latest or result["gates"]["validation"]:
        return
    metrics(latest)
    # A version change alone does not establish a comparable before/after pair.
    previous = next((r for r in records if r["id"] == latest.get("previous")), None)
    prior = None
    if previous and latest["baseline"]:
        score = metrics(previous)
        if previous["baseline"] == latest["baseline"]:
            prior = score
    result["replayOverview"] = {"id": latest["id"], "prior": prior}


def _public_cards(record):
    """Preserve the opaque card ids and the historical review hashes."""
    decisions = {v["key"] for v in record["items"].values() if v["kind"] == "decision"}

    labels = field_labels((v["key"], v) for v in record["items"].values())

    def expose(row):
        if row and defs.is_logic(row):
            return {**defs.public_card(row), "wording": {"title": prose(row["title"], labels),
                                                         "description": prose(row["body"], labels)}}
        if row and row["kind"] == "action":
            return {**row, "wording": action_text(row, labels)}
        if row and row["kind"] == "decision":
            return {**row, "wording": {"title": prose(row["title"], labels), "description": prose(row["body"], labels)}}
        if (
            row
            and row["kind"] == "relation"
            and decisions.intersection((row.get("start"), row.get("target")))
        ):
            return {**row, "kind": "dependency"}
        return defs.public_card(row)

    public = {**record, "items": {k: expose(v) for k, v in record["items"].items()}}
    if record.get("wiki"):
        from . import wiki

        for key, card in record["items"].items():
            if affected := wiki.impact(record, card):
                public["items"][key]["wikiImpact"] = affected
    if isinstance(record.get("changes"), dict):
        public["changes"] = {
            k: {**v, "before": expose(v["before"]), "after": expose(v["after"])}
            for k, v in record["changes"].items()
        }
        if record.get("wiki"):
            for change in public["changes"].values():
                if change["status"] == "pending" and change.get("after") and "wikiImpact" not in change:
                    if affected := wiki.impact(record, change["after"]):
                        change["wikiImpact"] = affected
    return public


def _public_study(study):
    if not study:
        return study
    return {**study, "suggestions": [defs.public_card(row) for row in study["suggestions"]]}


def detail(db, s, actor, *, validation=False):
    from ..agent.provenance import tag
    from . import added_cases, bridge, evolution, knowledge, overview, wiki, wiki_update

    actor.check("developer")
    can_study_with_model = study.enabled(s)
    public = {
        k: v
        for k, v in s.items()
        if k
        not in ("retired", "docs", "studies", "sealedRuns", "validation", "attempts", "itemChecks", "learned",
                "additionalChecks", "evolutionState", "ontologySources", "evolutionDocuments", "proposalDocuments",
                "wikiGuards", "wikiRebase", "wikiPositions", "wikiLinks", "addedCases", "signed", "witnessed")
    }
    if any(c.get("replay") for c in s["changes"].values()):
        public["changes"] = {k: change_replay.listed(s, c) for k, c in s["changes"].items()}
    # A developer can also validate. Only the explicit validation view needs
    # the held-out file metadata, never the learning or trial views.
    from . import discovery
    public["investigations"] = discovery.public(s)
    public["readingIndex"] = discovery.reading_index(s)
    public["canInvestigate"] = bool(s.get("runtime") and gates.runnable(s) and runs.trial_now(s)
                                     and runs.trial_now(s).get("agentRun") and study.enabled(s))
    public["validationView"] = validation
    if s.get("growth"):
        public["growth"] = {**{k: v for k, v in s["growth"].items() if k not in ("decisionSources", "evolution")},
                            "references": docs.references(s)}
    if s.get("mode") == "grow" and s.get("learned"):
        public["evolution"] = evolution.public(s)
    from . import correction_checks

    if correction_checks.active(s):
        public["correctionChecks"] = correction_checks.public(s)
    if s.get("decisionReports"):
        from .decision_loop import public as assessment

        public.update(assessment(s))
    from ..agent.authoring import parallel, vision

    public["materialOptions"] = docs.options(s)
    public["canStudyWithDsh"] = bridge.enabled(s)
    from . import embedded

    public["embeddedDsh"] = embedded.available(s)
    public["canStudyImages"] = public["canStudyWithDsh"] and vision.available()
    public["studyWorkers"] = parallel.workers()
    learned = knowledge.learned(s)
    # The knowledge library, source citations and counters all use the same role boundary.
    # In particular, a pending study is visible but an ordinary trial is not.
    public["knowledgeSources"] = [d["id"] for d in docs.pick(s, docs.SOURCES)]
    public["docs"] = {
        k: {**d, "sourceTag": tag(d), "learned": k in learned} if d["use"] in docs.SOURCES else d
        for k, d in s["docs"].items() if validation or d["use"] not in docs.SEALED
    }
    if any(d["ext"] == ".pdf" for d in s["docs"].values()):
        public["manuals"] = manuals.listing(s)
    public["supplements"] = knowledge.public(s)
    public["canLearnMore"] = bool(s["status"] == "draft" and s["contract"] and bridge.enabled(s))
    public["canBindWiki"] = wiki.can_bind(s)
    public["canAddCase"] = added_cases.can_add(s)
    public["canRebaseWiki"] = wiki_update.can_rebase(s)
    if s.get("wikiRebase"):
        public["wikiRebase"] = wiki_update.public(s)
    if s.get("addedCases"):
        public["addedCases"] = added_cases.public(s)
    public.update(ontology_ref.view(db, s))
    if s.get("wiki"):
        public["wikiUpdate"] = libraries.changes(db, s["wiki"])
    public["sizes"] = overview.counts(s)
    if s.get("mode") == "grow" and s.get("items") and not s.get("growth", {}).get("next"):
        public["capabilityOffers"] = capabilities.offers(s["team"])
    public["sealedCount"] = len(docs.pick(s, docs.SEALED))
    from .bridge import can_reflect, can_reset

    public["canReflect"] = bool(s.get("mode") == "grow" and not s.get("simulationOnly") and can_reflect(s))
    public["canResetGrowth"] = can_reset(s)
    public["trialSources"] = runs.trial_sources(s)[1]
    public["attempts"] = [
        {
            k: v
            for k, v in t.items()
            if k
            not in (
                "rendered",
                "originalScene",
                "inputs",
                "lineage",
                "outputs",
                "growthRun",
                "growthSelection",
                "caseIndex",
                "additionalFiles",
            )
        } | {"replayPassed": runs.passed_attempt(t), "hasOriginalScene": bool(t.get("originalScene")),
             "downloadFormats": runs.trial_formats(t)}
        for t in s["attempts"]
    ]
    public["groups"] = [
        {
            "key": key,
            "history": group[0]["use"] in docs.HISTORY,
            "case": group[0].get("case", ""),
            "complete": docs.complete(group),
            "docs": [d["id"] for d in group],
            "study": _public_study(s["studies"].get(study.source_key(s, group))),
        }
        for key, group in docs.groups(s).items()
    ]
    if validation or s.get("validation"):
        public["scoringPolicy"] = policy.describe()
    if s.get("validation"):
        public["validation"] = {
            k: v
            for k, v in s["validation"].items()
            if k not in ("scopeReceipt", "rendered", "materials") and (k not in ("scope", "deck", "report", "exports") or validation)
        }
        if not validation and public["validation"].get("policy"):
            public["validation"]["policy"] = {k: v for k, v in public["validation"]["policy"].items()
                                              if k != "visualTask"}
    progress = gates.statuses(s)
    # Only expose counts, never the held-out cases, on the authoring dashboard.
    card = s["validation"]["ontology"].get("capability") if progress["validation"] else None
    if card is None:
        card = capability.independent([], {"objects": {}})
        if s.get("validation"):
            card["reasons"] = ["之前的报告未记录四项指标，请重新验收" if progress["validation"]
                               else "上次报告已失效，请对当前版本重新验收"]
    public["scorecard"] = card
    public.update(
        feedbackInbox=feedback.inbox(db,s),
        caseInbox=case_offers.inbox(db, s),
        suggestionInbox=harness_changes.inbox(db, s),
        canConverse=harness.available(s),
        interviews=interview_chat.listing(db, s, actor),
        previewAccess=preview_access.controls(db, s),
        publication=delivery.view(s),
        selectable=defs.can_select(s),
        itemChecks=graph.checks(s),
        history=repo.history(db, s),
        members=repo.members(db, s["team"]),
        gates=progress,
        releaseActions=gates.release_actions(s, actor, progress),
        recheck=recheck.view(db, s, actor, validation=validation),
        conflicts=study.conflicts(s),
        model=assistant.model_name() if can_study_with_model else None,
        preferDshStudy=can_study_with_model and assistant.prefer_dsh(),
        canTryProject=bool(s["lab"] and progress["canExportTrial"] and assistant.trial_allowed(s["team"])),
    )
    return _public_cards(public)


def _library(db, s, actor):
    actor.check("developer")
    rows = db.execute(
        "SELECT id FROM builds WHERE team=? AND lab=? AND id!=? GROUP BY id", (s["team"], s["lab"], s["id"])
    )
    result = []
    for r in rows:
        origin = repo.load(db, r["id"], actor, s["lab"])
        result.extend(
            {**d, "agent": origin["id"], "from": origin["name"]}
            for d in docs.pick(origin, docs.GENERAL)
            if d.get("shared") and not any(x["content"] == d["content"] for x in s["docs"].values())
        )
    return result


def _attempt(s, b):
    t = next((v for v in s["attempts"] if v["id"] == b.get("key")), None)
    require(t, "找不到试做记录")
    return t


def _report_version(s, expected):
    current = s.get("validation")
    require(current and (expected is None or expected == current["id"]), "验收报告已更新，请刷新后核对")


def get(store, b, actor, lab, *, render_local=False):
    repo.initialize(store)
    op = b.get("op", "list")
    with store.connection() as db:
        if op == "wikiReferences":
            from . import wiki

            if b.get("version"):
                source = repo.edition(db, actor, lab, b["id"], b["version"])
            else:
                actor.check("developer")
                source = repo.load(db, b["id"], actor, lab, int(b["rev"]))
            require(source.get("wiki"), "该版本没有知识引用")
            return wiki.references(db, source, actor)
        if op in libraries.READS:
            return libraries.read(db, b, actor, lab)
        if op in ontologies.READS:
            return ontology_ref.with_usage(db, ontologies.read(db, b, actor, lab), lab)
        if op in ("conversation", "conversationPreview", "conversationProgress", "conversationContext"):
            return harness.read(store, db, b, actor, lab)
        if op in ("talk", "talks"):
            from . import embedded

            return embedded.read(store, db, b, actor, lab)
        if op == "list":
            actor.check(*repo.ROLES)
            from . import study_entry

            listing = repo.directory(db, actor, lab)
            listing["agents"][:0] = study_entry.cards(db, actor, lab)
            listing['previews'] = preview_access.listing(db, actor, lab)
            for draft in listing["agents"]:
                draft["canConverse"] = harness.available(draft)
                draft.pop("connector", None)
            for release in listing["releases"]:
                release["canConverse"] = not lab and harness.available(release, released=True)
                if release.get("wiki"):
                    release["wikiUpdate"] = libraries.changes(db, release["wiki"])
                if release.get("runtime") and release.get("ontology"):
                    release["catalogs"] = catalogs.choices(db, actor, release["team"], lab, release["hash"])
            if actor.role == "user":
                return {**listing, "roles": repo.ROLES}
            from .bridge import enabled

            return {
                **listing,
                "roles": repo.ROLES,
                "offerings": defs.offerings(),
                "growthTeams": [team for team in repo.teams(actor) if enabled({"team": team})],
                "types": {**study.TYPES, "dependency": "决策依赖"},
                "uses": docs.USES,
                "causes": runs.CAUSES,
            }
        if op == "inbox":
            actor.check(*repo.ROLES)
            return inbox.listing(db, actor, lab)
        if op in ("catalogManual", "catalogManualPage"):
            from ..workspace import agent_host

            current = repo.load(db, b["id"], actor, lab)
            spec = None
            if b.get("version"):
                release, _ = repo.published_build(db, actor, lab, b["id"], b["version"])
                require(current["team"] == release["team"], "手册和授权版本不属于同一团队")
                spec = agent_host._package_for(store, release)
            return manuals.view(store, current, b, spec)
        if op == "catalogs":
            from ..agent import attributes
            from ..workspace import agent_host

            from .knowledge import catalog_sources

            release, draft = repo.published_build(db, actor, lab, b["id"], b["version"])
            spec = agent_host._package_for(store, release)
            docs_available = catalog_sources(draft)
            current = repo.load(db, b["id"], actor, lab)
            require(current["team"] == release["team"], "请核对团队")
            return {"sources": {k: {"name": d["name"], "edition": d["edition"]} for k, d in docs_available.items()},
                    "manuals": manuals.listing(current),
                    "fields": attributes.catalog(spec["graph"]),
                    "catalogs": catalogs.choices(db, actor, release["team"], lab, fingerprint(release), manage=True)}
        s = repo.load(db, b["id"], actor, lab)
        actor.check("developer")
        if op == "runHistory":
            return run_history.listing(store, db, s, actor)
        if op == "runDetail":
            return run_history.detail(store, db, s, b, actor, harness.available(s))
        if op == "edition":
            return _public_cards(repo.published_record(db, actor, lab, b["id"], b["version"]))
        if op == "detail":
            if "learning" in s:
                from . import live_study

                return live_study.current(db, s, actor)
            result = detail(db, s, actor, validation=b.get("section") == "validation")
            if not result["validationView"]:
                result.update(study_panel.direct(store, s))
                result.update(study_panel.additions(db, s))
            if result["validationView"]:
                result["pptEvaluation"] = not any(d["ext"] != ".pptx" for d in docs.pick(s, {"gold"}))
                result["visualRenderer"] = render_local and visual.available()
                result["vision"] = vision_model.status(assistant.builder_allowed(s["team"]))
                _replay_overview(store, s, result)
            if "submit" in result["releaseActions"]:
                preview = defs.assemble(store, s, s["id"], s["name"])
                result["plannedOntology"] = preview["selection"]["ontology"]
            return result
        if op == "wikiChange":
            from . import wiki_update

            return wiki_update.detail(store, s, b.get("key"))
        if op in ("evolution", "evolutionCases"):
            from . import evolution

            if op == "evolutionCases":
                return evolution.cases(store, s, b.get("key"), b.get("replay"), b.get("run"))
            return evolution.detail(store, s, b.get("key"))
        if op in ontology_ref.READS:
            return ontology_ref.read(db, s, b, actor)
        if op == "graph":
            return graph.view(store, db, s, actor, b)
        if op == "overview":
            from . import overview

            return overview.read(store, db, s, actor, b)
        if op == "activity":
            return {"rev": s["rev"], "presence": repo.presence(db, s, actor, b.get("step", -1))}
        if op == "library":
            return _library(db, s, actor)
    if op in ("trialOverview", "trialInstances", "trialPages"):
        from . import trial_view

        return trial_view.read(store, s, b, actor, lab, render_local=render_local)
    if op == "knowledgeInventory":
        from .trial_view import knowledge_inventory
        return knowledge_inventory(store, s, b)
    if op == "investigation":
        from .discovery import report
        return report(store, s, b["key"])
    if op == "decisionReport":
        record = next((v for v in s.get("decisionReports", []) if v["id"] == b.get("key")), None)
        require(record and _current_benchmark(s, record), "该决策或资料版本已变更，请重新回放")
        return _scoped(runs.get_json(store, s, record["report"]))
    if op == "changeReplay":
        return change_replay.detail(store, s, b.get("key"))
    if op == "decisionInvestigation":
        from .decision_loop import investigation, select

        return investigation(store, s, select(s, b.get("key")))
    if op == "decisionProposalSources":
        from .decision_loop import proposal_sources, select

        return proposal_sources(store, s, select(s, b.get("key")), b.get("proposal"))
    if op == "decisionSupplement":
        from .decision_loop import select

        entry = select(s, b.get("key"))
        require(entry.get("supplement"), "尚未补查本次输入")
        return _scoped(runs.get_json(store, s, entry["supplement"]))
    if op == "decisionComparison":
        from ..quality.reassessment import unlinked
        from .decision_loop import investigation, proposal_sources, select

        record = select(s, b.get("key"))
        require(record.get("comparison"), "本次评测没有前后对照")
        before = next(item for item in s["decisionReports"] if item["id"] == record["previous"])
        original = next(item for item in s["decisionReports"]
                        if item.get("proposal", {}).get("id") == record["amendment"])
        change = original["proposal"]
        audit = investigation(store, s, original)
        prior = runs.get_json(store, s, before["report"])
        lost = []
        if original == before and record.get("reflection", {}).get("state") == "ready":
            lost = unlinked(audit, investigation(store, s, record), prior["outputs"])
        control = runs.get_json(store, s, record["control"]) if record.get("control") else None
        if control:
            control["run"] = _scoped(control["run"])
        return {**runs.get_json(store, s, record["comparison"]), "prior": _scoped(prior), "unlinked": lost,
                "control": control,
                "origin": runs.get_json(store, s, original["report"]) if original != before else None,
                "audit": audit, "sources": proposal_sources(store, s, original, change["id"]),
                "proposal": {k: v for k, v in change.items() if k != "asset"}}
    if op == "studyFindings":
        from .bridge import study_findings

        actor.check("developer")
        start = b.get("start", "0")
        require(str(start).isascii() and str(start).isdigit() and len(str(start)) < 10, "笔记位置无效")
        return study_findings(store, s, b["key"], int(start))
    if op == "studyProgress":
        from .bridge import activity

        return {**activity(store, s), **study_panel.direct(store, s)}
    if op == "visualEvidence":
        from .knowledge import visual_evidence

        return visual_evidence(store, s, b["key"], b.get("location"))
    if op == "source":
        doc = s["docs"][b["key"]]
        require(doc["use"] in docs.SOURCES or doc["use"] == "trial", "这里只能查阅授权学习和试做资料")
        return docs.inspect(store, s, doc, b.get("query", ""), b.get("start", 0), location=b.get("location"))
    if op == "sourceOptions":
        actor.check("developer")
        from ..tasks import binding

        return binding.evidence(store, s, b["key"], b["pin"])
    if op == "caseEvidence":
        from ..adaptive import case_audit

        return case_audit.find(store, s["id"], _attempt(s, b).get("caseIndex"), b.get("entity"))
    if op == "attempt":
        trial = _attempt(s, b)
        view = runs.get_json(store, s, runs.output(trial, b.get("variant"))["rendered"])
        view["editReasons"] = scene.edit_reasons(view)
        if trial.get("agentRun"):
            current = not b.get("variant") or b["variant"] == trial.get("variant")
            view["layerReview"] = layers.trial(trial, view, current=current)
            if current:
                proof = s.get("proof", {})
                decisions = proof.get("wikiDecisions") if proof.get("id") == trial["id"] else None
                view.update(applicability.view(store, s, trial, actor, decisions))
        if trial.get("caseReview") or trial.get("mappingReview"):
            from ..adaptive import planning

            usage = planning.judgment_pages(view)
            view["exampleUsage"] = planning.example_usage(trial.get("caseReview"), view, usage)
            if trial.get("mappingReview"):
                view["mappingReview"] = deepcopy(trial["mappingReview"])
                planning.link_pages(view, view, usage)
        return view
    if op == "criteria":
        return criteria.schema(store, s, b["use"])
    if op == "exam":
        return acceptance.outline(store, s)
    if op == "recheck":
        return recheck.report(store, s, b.get("part"))
    if op in ("report", "reportReview"):
        _report_version(s, b.get("key") if op == "reportReview" else None)
        report = runs.get_json(store, s, s["validation"]["report"])
        if op == "report":
            return report
        # Action availability stays outside the frozen report, including for old revisions.
        progress = gates.statuses(s)
        editable = progress["canReviewReport"]
        return {
            "report": report,
            **applicability.view(store, s, s["validation"], actor,
                                 report.get("wikiDecisions") if not editable or report.get("actor") == actor.name else None),
            "canReview": editable,
            "current": progress["validation"] == report["id"],
            "signable": [
                page for page, group in report.get("sourceReview", {}).items()
                if editable and evidence_review.can_sign(group)
            ],
        }
    raise Forbidden("当前身份不能查看该内容")


def _trial(db, b, actor, lab):
    draft = repo.load(db, b["id"], actor, lab)
    require(int(b["rev"]) == draft["rev"], "草稿修订已变化，请刷新后重试")
    require(gates.statuses(draft)["canExportTrial"], "请先形成可运行的独立 Agent 草稿")
    return runs.snapshot(draft)


def download(store, b, actor, lab):
    repo.initialize(store)
    if b.get("what") == "conversation":
        with store.connection() as db:
            return harness.download(store, db, b, actor, lab)
    actor.check("developer")
    what = b["what"]
    if what in ("agentZip", "agentJson", "trialZip", "trialJson"):
        from ..workspace import agent_host
        with store.connection() as db:
            if what.startswith("agent"):
                payload = repo.edition(db, actor, lab, b["id"], b["version"])
            else:
                payload = _trial(db, b, actor, lab)
        return agent_host.download(store, payload, archive=what.endswith("Zip"))
    with store.connection() as db:
        s = repo.load(db, b["id"], actor, lab)
        if what in ("runLineage", "runFile"):
            return run_history.download(store, db, s, b, actor)
    if what == "trialPage":
        from . import trial_view

        return trial_view.page_file(store, s, b, actor, lab)
    if what in ("trialReview", "trialResult"):
        t = _attempt(s, b)
        require(not b.get("variant"), "请选择原始试做稿")
        archive = what == "trialResult"
        suffix = "result.zip" if archive else "review.json"
        return f"{s['name']}-试做-r{t['rev']}-{suffix}", runs.trial_receipt(store, s, t, archive=archive)
    if what == "caseFile":
        with store.connection() as db:
            return case_offers.file(store, db, s, b.get("key"), b.get("variant"))
    if what in ("docx", "xlsx"):
        t = _attempt(s, b)
        key = runs.trial_file(t, what)
        return f"{s['name']}-试做-r{t['rev']}.{what}", store.blob(s["id"], key)
    if what in ("deck", "lineage"):
        t = _attempt(s, b)
        asset = (runs.trial_file(t, "pptx", b.get("variant")) if what == "deck"
                 else runs.output(t, b.get("variant"))["lineage"])
        label = next(("-" + v["name"] for v in t.get("presentations", []) if v["id"] == b.get("variant")), "")
        return f"{s['name']}-试做-r{t['rev']}" + label + (
            ".pptx" if what == "deck" else "-来源.json"
        ), store.blob(s["id"], asset)
    if what == "source":
        d = s["docs"][b["key"]]
        require(d["use"] != "template", "独立版式样本不保留原件")
        require(
            d["use"] not in docs.SEALED or b.get("section") == "validation",
            "请在独立验收中下载留出资料",
        )
        return d["name"], store.blob(s["id"], d["sha"])
    if what == "rubric":
        pages = fidelity.extract(store.blob(s["id"], s["attempts"][-1]["deck"])) if s["attempts"] else []
        return "验收要素表.xlsx", rubric.workbook([], pages)
    if what == "probes":
        return "本体验收用例.xlsx", runs.probe_template(defs.assemble(store, s, s["id"], s["name"]))
    if what in ("report", "checked", "visualPage"):
        _report_version(s, b.get("reportId"))
    if what == "visualPage":
        require(b.get("section") == "validation", "请在独立验收中查看确认的成品页图")
        report = runs.get_json(store, s, s["validation"]["report"])
        return "验收成品页.png", visual.image(store, s["id"], report, int(b["index"]), "visual")
    if what == "report":
        return "独立验收报告.html", reports.readable(runs.get_json(store, s, s["validation"]["report"]))
    if what == "checked":
        if fmt := b.get("key"):
            outputs = s["validation"].get("exports", {})
            require(fmt in ("docx", "xlsx", "pptx") and fmt in outputs, "请从当前报告选择实际验收文件")
            return "独立验收稿." + fmt, store.blob(s["id"], outputs[fmt])
        return "独立验收稿.pptx", store.blob(s["id"], s["validation"]["deck"])
    raise Forbidden("该文件不允许下载")


def write(store, b, actor, lab, reauthorize, *, render_local=False):
    repo.initialize(store)
    op = b["op"]
    if op in libraries.WRITES:
        return libraries.write(store, b, actor, lab, reauthorize)
    if op in ontologies.WRITES:
        return ontologies.write(store, b, actor, lab, reauthorize, derived=ontology_ref.derived(store, b, actor, lab))
    if op in ontology_ref.WRITES:
        return ontology_ref.suggest(store, b, actor, lab, reauthorize)
    if op in proposals.ACTIONS:
        return proposals.dispatch(store, b, actor, lab, reauthorize)
    if op in ("talkStart", "talkSend", "talkAnswer", "talkStop", "talkDrop", "talkConfirm"):
        from . import embedded

        return embedded.write(store, b, actor, lab, reauthorize)
    if op in ("receiveStudy", "replyStudy"):
        return study_panel.submit(store, b, actor, lab, reauthorize)
    if op == "syncStudy" or (op == "conversation" and str(b.get("version")).startswith("checkpoint-")):
        from . import live_study

        result = live_study.sync(store, b["id"], actor, lab, reauthorize)
        if op == "syncStudy":
            return result
    if op in ("recordSpec", "checkRecords"):
        from ..agent.authoring import record_check
        from . import bridge

        actor.check("developer")
        with store.connection() as db:
            s = repo.load(db, b["id"], actor, lab)
        require(type(b.get("rev")) is int and b["rev"] == s["rev"],
                "请重新打开有效学习快照")
        study, version, imported = bridge.checked_record_study(store, s)
        if op == "recordSpec":
            result = record_check.spec(study, version, verified_import=imported)
        else:
            result = record_check.compare(study, version, pin=b.get("pin"), source=b.get("source"),
                                          delivery=b.get("delivery"), mapping=b.get("mapping"), verified_import=imported)
        if reauthorize() != actor:
            raise Forbidden("身份已改变，请重新打开")
        return result
    if op in ("trialVision", "trialRender", "trialQuality"):
        from . import trial_view

        actor.check("developer")
        require(b.get("confirm") is True, "请确认执行页面渲染或视觉评测")
        with store.connection() as db:
            s = repo.load(db, b["id"], actor, lab)
        require(b.get("rev") == s["rev"] and b.get("key"), "请重新选择试做稿")
        result = trial_view.pages(store, s, b, actor, lab, run=op == "trialVision", quality=op == "trialQuality",
                                  render=op == "trialRender", render_local=render_local)
        if reauthorize() != actor:
            raise Forbidden("身份已改变，请重新打开")
        return result
    if op in ("catalogPreview", "catalogPublish", "catalogRevoke"):
        from ..agent.authoring.catalog import extract
        from ..workspace import agent_host
        from .knowledge import catalog_sources

        with store.connection() as db:
            release, draft = repo.published_build(db, actor, lab, b["id"], b["version"])
            if "manualId" in b:
                current = repo.load(db, b["id"], actor, lab)
                require(current["team"] == release["team"], "请核对团队")
        spec = agent_host._package_for(store, release)
        reserved = [d for d in [*draft["docs"].values(), *draft["retired"]]
                    if d["use"] in docs.SEALED or d["use"] in docs.HISTORY or d["use"] in ("trial", "template")]
        candidate = review = None
        if "manualId" in b:
            reserved.extend(d for d in [*current["docs"].values(), *current["retired"]]
                            if d["use"] in docs.SEALED or d["use"] in docs.HISTORY or d["use"] in ("trial", "template"))
            candidate, review = manuals.approved(store, current, b, spec)
            source = current["docs"][review["document"]]
            require(not any(docs.equivalent(d, source) for d in reserved),
                    "手册与历史项目、试做或验收资料相同，无法共享")
        elif "table" in b or "sourceId" in b:
            require(b.get("authorized") is True, "请确认有权提取并共享所选字段")
            mapping = b["mapping"]
            if "sourceId" in b:
                source = catalog_sources(draft).get(b["sourceId"])
                require(source and "table" not in b, "请选择定版时已学习的产品规格表")
                name, raw = source["name"], store.attachment(b["id"], source).read()
                mapping = {**mapping, "edition": source["edition"]}
            else:
                name, raw = b["table"]["name"], docs.raw_bytes(b["table"]["data"])
            candidate = extract(spec, name, raw, mapping, reserved=reserved)
        with store.connection(write=op != "catalogPreview" or bool(review)) as db:
            if reauthorize() != actor:
                raise Forbidden("登录状态或团队授权已变化")
            require(repo.edition(db, actor, lab, b["id"], b["version"]) == release, "请核对发布版")
            if review:
                require(repo.load(db, b["id"], actor, lab)["rev"] == current["rev"], "手册有更新，请重新核对")
            return catalogs.review(db, actor, release, spec, b, candidate=candidate, manual=review,
                                   excluded={item["sha"] for item in reserved})
    if op == "conversation":
        from . import progress

        with progress.observe(store, b, actor, lab) as observe:
            return harness.write(store, b, actor, lab, reauthorize, on_step=observe)
    if op == "previewAccess":
        return preview_access.change(store, b, actor, lab, reauthorize)
    if op in ("shareRun", "withdrawRun"):
        return run_history.change(store, b, actor, lab, reauthorize)
    if op == "decideSuggestion":
        actor.check("developer")
        with store.connection(write=True) as db:
            if reauthorize() != actor:
                raise Forbidden("身份已改变，请重新打开草稿")
            draft = repo.load(db, b["id"], actor, lab)
            require(type(b.get("rev")) is int and b["rev"] == draft["rev"], "草稿已更新，请重新核对建议")
            note = harness_changes.decide(store, db, draft, b, actor)
            repo.save(db, draft, actor, note)
            return {"id": draft["id"], "rev": draft["rev"], "message": note}
    if op == "create":
        actor.check("developer")
        if b.get("mode") == "grow":
            from .bridge import enabled

            require(enabled({"team": b["team"]}), "当前团队未启用 dsh Flash")
        with store.connection(write=True) as db:
            if reauthorize() != actor:
                raise Forbidden("登录状态或团队授权已变化，请重新登录")
            s = repo.create(db, b, actor, lab)
            if b.get("ontology"):
                repo.save(db, s, actor, ontology_ref.start(db, s, b["ontology"], actor))
            return {"id": s["id"], "rev": s["rev"]}
    if op in ("use", "useTrial"):
        actor.check(*repo.ROLES)
        trial = op == "useTrial"
        if trial:
            actor.check("developer")
            require(lab and type(b.get("rev")) is int, "只能在演练工作区试用指定修订")
        with store.connection() as db:
            payload = _trial(db, b, actor, lab) if trial else repo.edition(db, actor, lab, b["id"], b["version"])
            if payload.get("wiki"):
                libraries.usable(db, payload["wiki"])
        create_project = runs.trial_project if trial else runs.release_project
        p = create_project(store, payload, b, actor)
        private = None
        if b.get("investigate") is True and not trial:
            from ..workspace import conversation, investigations

            private = investigations.on_creation(store, p, actor)
        with store.connection(write=True) as db:
            current = reauthorize()
            if current != actor:
                if (trial or not repo.only_new_own_projects(db, actor, current)
                        or repo.edition(db, current, lab, b["id"], b["version"]) != payload):
                    raise Forbidden("当前授权已变更，请刷新后重试")
            if trial:
                require(assistant.trial_allowed(payload["team"]) and _trial(db, b, actor, lab) == payload,
                        "试用授权或草稿已变化，请重新核对")
            if p["selection"].get("catalog"):
                catalogs.resume(db, current, p)
            libraries.check_run(store, db, current, payload["team"], lab, p.get("agentRun", {}))
            repo.attach_project(db, p, current)
            if private is not None:
                conversation.save(db, p, current, private)
        return {"project": p["id"]}
    actor.check("developer")
    require(type(b.get("rev")) is int and b["rev"] > 0, "操作需要绑定当前版本")
    if op in ("previewUnits", "reviewUnit"):
        # A developer can test a draft on a finished PPT without recording a pass,
        # registering the supplied files as training material, or calling a model.
        from ..agent.artifacts import units

        with store.connection() as db:
            current = repo.load(db, b["id"], actor, lab)
            require(current["rev"] == b["rev"] and current.get("mode") == "grow", "请刷新当前构建任务")
        if op == "previewUnits":
            require(b.get("units"), "请至少选用一份交付说明")
            require("instances" not in b or isinstance(b.get("instances"), dict), "请提供独立实例清单")

            def images(key, limit):
                if key not in b:
                    return None
                items = b[key]
                require(isinstance(items, list) and 1 <= len(items) <= limit, "请检查页面图数量")
                return [docs.raw_bytes(x) for x in items]

            result = units.audit(
                docs.raw_bytes(b.get("file")),
                b["units"],
                instances=b.get("instances"),
                renders=images("renders", 220),
                looks=images("looks", 12),
            )
        else:
            from .bridge import review_unit

            require(b.get("authorized") is True, "请确认允许模型复查既有历史样例")
            result = review_unit(store, current, b.get("group"))
        if reauthorize() != actor:
            raise Forbidden("登录状态或团队授权已变化，请重新登录")
        return result
    with store.connection() as db:
        prior = repo.load(db, b["id"], actor, lab, b["rev"])
        if prior.get("wiki") and op in ("grow", "trial", "submit", "approve", "publish", "validate", *recheck.ACTIONS):
            from . import wiki

            wiki.check(db, prior, actor)
        ref = None
        if op == "reuse":
            ref = next(
                (v for v in _library(db, prior, actor) if v["agent"] == b["agent"] and v["id"] == b["key"]),
                None,
            )
        workflow.check_revision(prior, repo.load(db, b["id"], actor, lab), b)
    options = {"render_local": render_local} if op in ("validate", *recheck.ACTIONS) else {}
    prepared = workflow.prepare(store, prior, b, actor, ref, **options)
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("登录状态或团队授权已变化，请重新登录")
        live = repo.load(db, b["id"], actor, lab)
        if op == "reuse" and not any(
            d["id"] == ref["id"] and d["sha"] == ref["sha"] for d in _library(db, live, actor)
        ):
            repo.changed()
        workflow.check_revision(prior, live, b)
        note = workflow.apply(db, live, b, actor, prepared, store=store)
        repo.save(db, live, actor, note)
        return {
            "id": live["id"],
            "rev": live["rev"],
            "updated": prior["rev"] + 1 != live["rev"],
            **({"document": prepared[0]["id"]} if op == "addKnowledge" else {}),
            "message": note,
        }
