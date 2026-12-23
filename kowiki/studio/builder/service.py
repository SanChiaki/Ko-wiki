"""HTTP views are role-specific projections. Trial snapshots and sealed oracles are disjoint."""

from __future__ import annotations

from ...ontology import require
from .. import assistant, fidelity, reports, rubric
from ..store import Forbidden
from ..tasks import catalog as capabilities
from . import criteria, delivery, gates, graph, runs, study, workflow
from . import definitions as defs
from . import materials as docs
from . import repository as repo


def _manager(s, actor):
    actor.check("expert", "reviewer", "publisher")
    return actor.role == "reviewer" and actor.name not in s["participants"]


def _public_cards(record):
    """Preserve the opaque card ids and the historical review hashes."""
    decisions = {v["key"] for v in record["items"].values() if v["kind"] == "decision"}

    def expose(row):
        if (
            row
            and row["kind"] == "relation"
            and decisions.intersection((row.get("start"), row.get("target")))
        ):
            return {**row, "kind": "dependency"}
        return defs.public_card(row)

    public = {**record, "items": {k: expose(v) for k, v in record["items"].items()}}
    if isinstance(record.get("changes"), dict):
        public["changes"] = {
            k: {**v, "before": expose(v["before"]), "after": expose(v["after"])}
            for k, v in record["changes"].items()
        }
    return public


def _public_study(study):
    if not study:
        return study
    return {**study, "suggestions": [defs.public_card(row) for row in study["suggestions"]]}


def detail(db, s, actor):
    assessor = _manager(s, actor)
    public = {
        k: v
        for k, v in s.items()
        if k
        not in ("retired", "docs", "studies", "sealedRuns", "validation", "attempts", "itemChecks", "learned")
    }
    public["docs"] = {k: d for k, d in s["docs"].items() if assessor or d["use"] not in docs.SEALED}
    if s.get("mode") == "grow" and s.get("items") and not s.get("growth", {}).get("next"):
        public["capabilityOffers"] = capabilities.offers(s["team"])
    public["sealedCount"] = len(docs.pick(s, docs.SEALED))
    public["attempts"] = [
        {
            k: v
            for k, v in t.items()
            if k
            not in ("rendered", "inputs", "lineage", "outputs", "growthRun", "growthSelection", "caseIndex")
        }
        for t in s["attempts"]
    ]
    public["groups"] = [
        {
            "key": key,
            "docs": [d["id"] for d in group],
            "study": _public_study(s["studies"].get(study.source_key(s, group))),
        }
        for key, group in docs.groups(s).items()
    ]
    if s.get("validation"):
        public["validation"] = {
            k: v for k, v in s["validation"].items() if k not in ("scope", "deck", "report") or assessor
        }
    public.update(
        publication=delivery.view(s),
        selectable=defs.can_select(s),
        itemChecks=graph.checks(s),
        history=repo.history(db, s),
        members=repo.members(db, s["team"]),
        gates=gates.statuses(s),
        conflicts=study.conflicts(s),
        assessor=assessor,
        model=assistant.model_name() if study.enabled(s) else None,
    )
    return _public_cards(public)


def _library(db, s, actor):
    actor.check("expert")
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


def get(store, b, actor, lab):
    repo.initialize(store)
    op = b.get("op", "list")
    with store.connection() as db:
        if op == "list":
            from ..growth.bridge import enabled

            actor.check(*repo.ROLES)
            return {
                **repo.directory(db, actor, lab),
                "roles": repo.ROLES,
                "offerings": defs.offerings(),
                "growthTeams": [team for team in repo.teams(actor) if enabled({"team": team})],
                "types": {**study.TYPES, "dependency": "决策依赖"},
                "uses": docs.USES,
                "causes": runs.CAUSES,
            }
        s = repo.load(db, b["id"], actor, lab)
        assessor = _manager(s, actor)
        if op == "edition":
            return _public_cards(repo.published_record(db, actor, lab, b["id"], b["version"]))
        if op == "detail":
            result = detail(db, s, actor)
            if s["status"] == "draft" and result["gates"]["step"] == 5:
                preview = defs.assemble(store, s, s["id"], s["name"])
                result["plannedOntology"] = preview["selection"]["ontology"]
            return result
        if op == "graph":
            return graph.view(store, db, s, actor, b)
        if op == "activity":
            return {"rev": s["rev"], "presence": repo.presence(db, s, actor, b.get("step", -1))}
        if op == "library":
            return _library(db, s, actor)
    if op == "source":
        doc = s["docs"][b["key"]]
        require(doc["use"] in docs.TRAIN or doc["use"] == "trial", "这里只能查阅授权学习和试做资料")
        return docs.inspect(store, s, doc, b.get("query", ""), b.get("start", 0))
    if op == "sourceOptions":
        actor.check("expert")
        from ..tasks import binding

        return binding.evidence(store, s, b["key"], b["pin"])
    if op == "caseEvidence":
        from ..growth import case_audit

        return case_audit.find(store, s["id"], _attempt(s, b).get("caseIndex"), b.get("entity"))
    if op == "attempt":
        return runs.get_json(store, s, runs.output(_attempt(s, b), b.get("variant"))["rendered"])
    if op == "criteria" and assessor:
        return criteria.schema(store, s, b["use"])
    if op == "report" and assessor:
        return runs.get_json(store, s, s["validation"]["report"])
    raise Forbidden("当前身份不能查看该内容")


def download(store, b, actor, lab):
    repo.initialize(store)
    with store.connection() as db:
        s = repo.load(db, b["id"], actor, lab)
    assessor = _manager(s, actor)
    what = b["what"]
    if what in ("deck", "lineage"):
        t = _attempt(s, b)
        output = runs.output(t, b.get("variant"))
        label = next(("-" + v["name"] for v in t.get("presentations", []) if v["id"] == b.get("variant")), "")
        return f"{s['name']}-试做-r{t['rev']}" + label + (
            ".pptx" if what == "deck" else "-来源.json"
        ), store.blob(s["id"], output[what])
    if what == "source":
        d = s["docs"][b["key"]]
        require(d["use"] != "template", "独立版式样本不保留原件")
        require(d["use"] in docs.TRAIN or d["use"] == "trial" or assessor, "无法查看验收资料")
        return d["name"], store.blob(s["id"], d["sha"])
    if assessor:
        if what == "rubric":
            pages = fidelity.extract(store.blob(s["id"], s["attempts"][-1]["deck"])) if s["attempts"] else []
            return "验收要素表.xlsx", rubric.workbook([], pages)
        if what == "probes":
            return "本体验收用例.xlsx", runs.probe_template(defs.assemble(store, s, s["id"], s["name"]))
        if what == "report":
            return "独立验收报告.html", reports.readable(runs.get_json(store, s, s["validation"]["report"]))
        if what == "checked":
            return "独立验收稿.pptx", store.blob(s["id"], s["validation"]["deck"])
    raise Forbidden("该文件仅向获授权的验收人开放")


def write(store, b, actor, lab, reauthorize):
    repo.initialize(store)
    op = b["op"]
    if op == "create":
        if b.get("mode") == "grow":
            from ..growth.bridge import enabled

            require(enabled({"team": b["team"]}), "当前团队未启用 dsh Flash")
        with store.connection(write=True) as db:
            if reauthorize() != actor:
                raise Forbidden("凭证或团队授权已变化，请重新登录")
            s = repo.create(db, b, actor, lab)
            return {"id": s["id"], "rev": s["rev"]}
    if op == "use":
        actor.check("author")
        with store.connection() as db:
            payload = repo.edition(db, actor, lab, b["id"], b["version"])
        p = runs.release_project(store, payload, b, actor)
        with store.connection(write=True) as db:
            if reauthorize() != actor:
                raise Forbidden("当前授权已变更，请刷新后重试")
            repo.attach_project(db, p, actor)
        return {"project": p["id"]}
    actor.check("expert", "reviewer", "publisher")
    require(type(b.get("rev")) is int and b["rev"] > 0, "操作需要绑定当前版本")
    with store.connection() as db:
        prior = repo.load(db, b["id"], actor, lab, b["rev"])
        ref = None
        if op == "reuse":
            ref = next(
                (v for v in _library(db, prior, actor) if v["agent"] == b["agent"] and v["id"] == b["key"]),
                None,
            )
        workflow.check_revision(prior, repo.load(db, b["id"], actor, lab), b)
    prepared = workflow.prepare(store, prior, b, actor, ref)
    with store.connection(write=True) as db:
        if reauthorize() != actor:
            raise Forbidden("凭证或团队授权已变化，请重新登录")
        live = repo.load(db, b["id"], actor, lab)
        if op == "reuse" and not any(
            d["id"] == ref["id"] and d["sha"] == ref["sha"] for d in _library(db, live, actor)
        ):
            repo.changed()
        workflow.check_revision(prior, live, b)
        note = workflow.apply(db, live, b, actor, prepared)
        repo.save(db, live, actor, note)
        return {
            "id": live["id"],
            "rev": live["rev"],
            "updated": prior["rev"] + 1 != live["rev"],
            "message": note,
        }
