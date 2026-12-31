"""The application boundary. No web operation accepts a filesystem path or a callable."""

from __future__ import annotations

import base64
import json
from copy import deepcopy

from ..adaptive import assistant
from ..agent.artifacts import design
from ..agent.provenance import tag
from ..ontology import require
from ..quality import assessment, composition, policy, rubric, vision_model, visual_quality
from ..quality.policy import review_percent
from ..source_catalog import Attachment
from ..sources import column
from ..tasks import catalog as capability_catalog
from ..tasks import changes, goals, material
from . import (
    applications,
    bindings,
    catalogs,
    confirmation,
    deck,
    files,
    interviews,
    knowledge,
    model,
    office_return,
    project_delivery,
    projects,
    providers,
    publication,
    scenarios,
    tooling,
)
from .store import Conflict, Forbidden, encode, now, short, uid

EDIT_OPS = {"add", "edit", "connect", "remove", "page", "removePage", "copyPage", "movePage"}


def assessor(s, actor):
    return actor.role == "developer" and actor.allows(s["id"])


def authorize(s, actor, store=None):
    if not actor.allows(s["id"]):
        raise Forbidden("未获授权访问该项目")
    applications.for_state(s)
    if s.get("selection", {}).get("catalog"):
        if not store:
            raise Forbidden("共享目录项目须核对当前权限")
        with store.connection() as db:
            catalogs.check_project(db, actor, s)


def doc_allowed(s, actor, ref):
    d = s["docs"].get(ref)
    require(d is not None, "资料不存在")
    if d["role"] in ("rubric", "gold", "submission", "probes") and not assessor(s, actor):
        raise Forbidden("验收资料仅开发者可查看")
    if d["role"] == "history" and not assessor(s, actor):
        raise Forbidden("出稿会话不可查看历史原件")
    return d


def state(store, s, actor):
    from ..agent.decision_review import object_evidence
    from ..agent.reading import reading

    authorize(s, actor, store)
    admin = assessor(s, actor)
    can_use_model = assistant.available(s)
    public = {
        k: s[k]
        for k in (
            "id",
            "rev",
            "name",
            "kind",
            "demo",
            "selection",
            "guidance",
            "fields",
            "messages",
            "announcement",
            "last_generation",
        )
    }
    graph, agent = model.definition_views(s)
    if s.get("agentRun"):
        from ..builder import case_offers, feedback, repository
        from ..quality import element_review, layers
        from . import agent_host

        repository.initialize(store)
        public.update(agent_host.status(s))
        if delivery := project_delivery.status(store, s):
            public["projectDelivery"] = delivery
        if s["selection"].get("wiki"):
            trace = public["wikiTrace"] = knowledge.trace(store, actor, s)
            if delivery and trace["mustReview"]:
                delivery["disabled"] = "知识维护者已要求复核本版，请先核实新版要求"
            elif delivery and trace["gap"]:
                missing = [f'{c["label"]} · {c["condition"]}' for c in trace["checks"] if not c["covered"]]
                delivery["disabled"] = "交付判断缺少可核实的依据，请先查证"
                if missing:
                    delivery["disabled"] += " " + "、".join(missing[:3])
            if delivery and delivery["returned"] and (trace["mustReview"] or trace["gap"]):
                delivery["returned"]["disabled"] = delivery["disabled"]
        public["execution"] = element_review.report(
            {**graph, "decisions": agent["decisions"]}, model.resolve(s),
            input_tags={ref: tag(doc) for ref, doc in s["docs"].items()},
            run=s["agentRun"]["id"], scope=s["agentRun"].get("scope", ""),
        )
        from . import conversation

        with store.connection() as db:
            public["agentFeedback"] = feedback.history(db,s)
            if delivery:
                delivery["offer"] = case_offers.view(store, db, s)
            public["conversation"] = conversation.view(db, s, actor)
    public.update(
        **model.resolve(s),
        extension=applications.describe(s),
        publication=publication.view(s, actor.name),
        tools=tooling.cards(s, actor),
        capabilities=[spec.describe() for spec in capability_catalog.allowed_specs(s, actor).values()],
        workOrders=s.get("workOrders", [])[-25:],
        artifacts={
            k: {**a, "sourceCurrent": material.current_source(s, a)}
            for k, a in s.get("artifacts", {}).items()
            if admin or a["status"] == "adopted" or a["by"] == actor.name
        },
        impactPlans=s.get("impactPlans", [])[-20:],
        changeRoots=list(changes.roots(s)),
        caseReview=s.get("caseReview"),
        deliveryPlan=s.get("deliveryPlan"),
        deliveryCoverage=s.get("deliveryCoverage"),
        mappingReview=s.get("mappingReview"),
        definitionReview=confirmation.status(s, actor),
        graph=graph,
        agent=agent,
        reading=reading(graph, agent),
        docs={},
        role=actor.role,
        user=actor.name,
        history=store.history(s["id"]),
        reports=[],
        checks={},
        model=can_use_model,
        vision=vision_model.status(can_use_model) if admin else None,
        modelName=assistant.model_name() if can_use_model else None,
        preferDshChat=can_use_model and (bool(s.get("agentRun")) or providers.prefer_dsh()),
    )
    if (
        public.get("caseReview")
        or public.get("mappingReview")
        or any(v.get("judgment") for v in public["facts"].values())
    ):
        from ..adaptive import planning

        usage = public["judgmentPages"] = planning.judgment_pages(public)
        if public.get("caseReview"):
            public["exampleUsage"] = planning.example_usage(public["caseReview"], public, usage)
        if public.get("mappingReview"):
            public["mappingReview"] = deepcopy(public["mappingReview"])
            planning.link_pages(public, public, usage)
    if s.get("upgradedFrom") and actor.allows(s["upgradedFrom"]["project"]):
        public["upgradedFrom"] = {k: s["upgradedFrom"][k] for k in ("project", "rev", "version")}
    if s.get("deliveryPlan"):
        sel = s["selection"]
        public["canRepeatRelease"] = bool(sel.get("releaseHash") and sel.get("team") in actor.projects
                                         and not public.get("wikiTrace", {}).get("mustReview"))
    public["factStates"] = model.fact_states(public["facts"])
    if s.get("agentRun"):
        plan = s.get("deliveryPlan", {})
        public["layerReview"] = layers.project(s, facts=public["facts"], current=public["reviewCurrent"])
        public["objectEvidence"] = object_evidence(
            graph["objects"], agent["decisions"], public["facts"], plan.get("instancePlan")
        )
        if grouping := plan.get("instancePlan"):
            public["instanceInfo"] = {"label": graph["objects"][grouping["object"]]["label"],
                                      "historical": not plan.get("instanceData")}
    public["controls"] = scenarios.controls(s, public["facts"])
    for ref, doc in s["docs"].items():
        try:
            doc_allowed(s, actor, ref)
        except Forbidden:
            continue
        public["docs"][ref] = {**doc, "sourceTag": tag(doc)}
    public["issues"] = s.get("issues", []) if admin else []
    public["conversations"] = [interviews.view(row) for row in s["conversations"]] if admin else []
    public["interviewGuide"] = interviews.GUIDE
    if admin:
        public["knowledge"] = projects.bundle_findings(s, graph, agent)
        public["checks"] = {
            k: {**{z: w for z, w in v.items() if z != "rows"}, "count": len(v.get("rows", []))}
            for k, v in s["checks"].items()
        }
        public["reports"] = store.reports(s["id"])
        public["scoringPolicy"] = assessment.describe()
    return public


def _bulk(store, s, body, actor):
    """Bind an explicit row with shared site identity. Multiple bindings commit together."""
    pairs = body.get("entries", [])
    require(isinstance(pairs, list) and 0 < len(pairs) <= 150, "请选择待绑定的字段")
    require(len({e["key"] for e in pairs}) == len(pairs), "同一字段不能重复绑定")
    for pair in pairs:
        require(pair["key"] in s["fields"], "字段未声明")
        model.bind(store, s, pair["key"], pair["ref"], pair["location"], actor.name)
    return f"一次绑定 {len(pairs)} 个字段"


def suggestions(store, s, ref, sheet, row):
    data = files.read(store, s, ref, runtime=True)
    rows = data.get("tables", {}).get(sheet, [])
    require(2 <= row <= len(rows), "请选择表头之后的一行")
    head, cells = rows[0], rows[row - 1]
    result = []
    for k, v in s["fields"].items():
        name = v["label"]
        if head.count(name) != 1:
            continue
        i = head.index(name)
        value = cells[i] if i < len(cells) else None
        result.append(
            {
                "key": k,
                "label": name,
                "ref": ref,
                "location": f"{sheet}!{column(i + 1)}{row}",
                "value": value,
                "old": v.get("value"),
                "different": value != v.get("value"),
            }
        )
    return result


def _transition(store, s, body, actor, db, chat):
    kind = body["kind"]
    if kind == "analyzeImpact":
        return changes.record(s, chat)
    if kind == "reviewImpact":
        return changes.review(s, body, actor)
    if kind == "planResult":
        return goals.record(store, s, chat, actor)
    if kind in ("adoptResult", "withdrawResult"):
        return material.apply(store, s, db, body, actor)
    if kind == "definitionReview":
        return confirmation.review(s, body, actor)
    if kind == "interview":
        return interviews.update(store, s, body, actor)
    if kind == "upload":
        role = body.get("role")
        if role in files.PRIVATE:
            actor.check("developer")
        else:
            actor.check("user", "developer")
        raw = body.get("base64")
        require(isinstance(raw, (str, Attachment)), "需要文件")
        if isinstance(raw, str):
            raw = base64.b64decode(raw, validate=True)
        doc = files.register(store, s, body["name"], raw, role)
        if role in ("rubric", "probes", "gold", "submission"):
            assessment.install(store, s, doc)
        return "导入资料 " + doc["ref"]
    if kind == "knowledge":
        actor.check("developer")
        ev = files.evidence(store, s, body.get("ref"), body.get("location"), runtime=False)
        require(s["docs"][ev["ref"]]["role"] in ("input", "reference", "history"), "对照不可进入学习依据")
        require(body.get("basis") in ("observed", "hypothesis", "open"), "请选择知识状态")
        obj = body.get("object")
        require(not obj or obj in model.catalog(s).objects, "对象不存在")
        row = {
            "id": uid("finding"),
            "title": short(body.get("title"), 120),
            "answer": short(body.get("answer"), 2000),
            "evidence": [ev],
            "counterevidence": [],
            "basis": body["basis"],
            "object": obj,
            "limits": short(body.get("limits", ""), 500, empty=True),
            "author": actor.name,
        }
        s["findings"].append(row)
        return "补充项目发现"
    actor.check("user", "developer")
    if kind == "style":
        s.setdefault("styleCandidates", {})[actor.name] = chat
        seen = s.setdefault("styleSources", [])
        if chat["sha"] not in seen:
            seen.append(chat["sha"])
        return "提取参考稿版式 · " + str(chat["count"]) + " 页"
    if kind == "finalize":
        return project_delivery.confirm(store, db, s, actor, chat)
    if kind == "officeReturn":
        return office_return.attach(s, chat)
    if kind == "chat":
        if s["selection"].get("wiki"):
            knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], chat[-1]["run"])
        s["messages"] = (s["messages"] + chat)[-80:]
        return "对话推演"
    if kind == "accept":
        if s.get("agentRun"):
            from . import agent_host
            action = agent_host.accept(store, s, body, actor)
            if s["selection"].get("wiki"):
                knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], s["agentRun"])
            return action
        return assistant.accept(s, body, actor, store=store)
    if kind == "agentFeedback":
        from ..builder import feedback
        return feedback.submit(db, s, body, actor)
    if kind in ("offerCase", "withdrawCase"):
        from ..builder import case_offers
        return case_offers.offer(store, db, s, actor, body) if kind == "offerCase" else case_offers.withdraw(db, s, actor, body)
    if kind == "agentCheck":
        from . import agent_host
        require(s.get("agentRun") and chat, "未运行 Agent 成品核对")
        agent_host.set_review(s,chat)
        return "重新检查本版交付与证据"
    if kind == "fields":
        model.set_fields(s, body["values"], actor.name, body.get("reason") or "表单手工修订")
        return "更新业务输入"
    if kind == "bind":
        key = model.bind(
            store,
            s,
            body.get("key"),
            body["ref"],
            body["location"],
            actor.name,
            label=body.get("label"),
            unit=body.get("unit", ""),
            object_id=body.get("object"),
        )
        return "绑定 " + key + " 到原始资料"
    if kind == "profile":
        rows = bindings.apply(store, s, body["profile"], actor.name)
        return f"按范围跨表绑定 {len(rows)} 项"
    if kind == "bulk":
        return _bulk(store, s, body, actor)
    if kind == "deck":
        require(body["op"] in EDIT_OPS, "不支持的文稿操作")
        s["layoutEdited"] = True
        return deck.edit(s, body, actor.name)
    if kind == "generate":
        projects.regenerate(s, reset=body.get("reset") is True)
        return "按模板重新生成" if body.get("reset") is True else "更新交付稿"
    if kind == "restore":
        version = body.get("revision")
        require(type(version) is int and 1 <= version < s["rev"] - 1, "请选择一个历史版本")
        previous = store._load(db, s["id"], version)
        # A content restore cannot restore a permission, revoke an approval, or alter a rubric.
        s["pages"] = previous["pages"]
        if s.get("agentRun"):
            for k in ("records", "agentRun", "agentReview", "growthRun", "deliveryPlan", "deliveryCoverage"):
                s[k] = previous[k]
            if s.get("supplements") or previous.get("supplements"):
                # Restore only the inputs of the previous run. Rubrics and other
                # documents may have been registered after that revision.
                old = previous["bindingProfile"]["inputs"]
                for ref in set(s["bindingProfile"]["inputs"].values()) - set(old.values()):
                    del s["docs"][ref]
                s["docs"].update({ref: previous["docs"][ref] for ref in old.values()})
                s["bindingProfile"]["inputs"] = old
                s["supplements"] = previous.get("supplements", [])
        for key in ("presentation", "layoutEdited"):
            s.pop(key, None)
            if key in previous:
                s[key] = previous[key]
        s["fields"] = previous["fields"]
        profile = "supplementProfile" if s.get("deliveryPlan") else "bindingProfile"
        s[profile] = previous.get(profile, {})
        return f"恢复工作稿与输入 r{version}"
    raise ValueError("未知操作")


def modify(store, pid, body, actor, *, reauthorize=None):
    s = store.get(pid)
    authorize(s, actor, store)
    if body.get("rev") != s["rev"]:
        raise Conflict("项目已有新版本，请刷新后重试")
    chat = None
    suggestions = None
    if body["kind"] == "agentFeedback":
        from ..builder import repository

        repository.initialize(store)
    if body["kind"] == "analyzeImpact":
        chat = changes.preview(store, s, body, actor)
    if body["kind"] == "planResult":
        chat = goals.preview(store, s, actor, body, reauthorize=reauthorize)
    if body["kind"] == "style":
        actor.check("user", "developer")
        c = publication.catalog(s)
        require(
            c
            and short(body.get("name"), 180).lower().endswith(".pptx")
            and isinstance(body.get("base64"), (str, Attachment)),
            "请选择 .pptx 参考文件",
        )
        sample = body["base64"]
        chat = design.sample(sample.read() if isinstance(sample, Attachment) else base64.b64decode(sample, validate=True), [c])
        require(
            not any(d["sha"] == chat["sha"] and d["role"] in files.PRIVATE for d in s["docs"].values()),
            "不能使用受限资料作为参考稿",
        )
    if body["kind"] == "chat":
        actor.check("user", "developer")
        if s.get("agentRun"):
            from . import agent_host

            require(body.get("model") is True, "Agent 对话需要 dsh Flash。未发送数据，可继续手工编辑。")
            chat = agent_host.chat(store, s, body, actor)
            from . import conversation

            if conversation.eligible(s):
                suggestions = conversation.prepare(store, s, actor, chat)
        else:
            chat = assistant.prepare(s, body, actor)
    if body["kind"] == "finalize":
        actor.check("user", "developer")
        chat = project_delivery.prepare(store, s, actor, body)
    if body["kind"] == "officeReturn":
        actor.check("user", "developer")
        chat = office_return.prepare(store, s, actor, body)
    if body["kind"] == "agentCheck":
        from . import agent_host

        actor.check("user","developer")
        require(s.get("agentRun"),"当前工作稿未使用独立 Agent")
        chat = agent_host.check(store, {**s,"rev":s["rev"]+1})

    def update(data, db):
        current = reauthorize() if reauthorize else actor
        if current != actor:
            from ..builder.repository import only_new_own_projects

            # Another tab can finish creating this user's next project during a long chat.
            # Keep the original scope and recheck the actual catalog grant under this write lock.
            if (body["kind"] != "chat" or not data["selection"].get("catalog")
                    or not only_new_own_projects(db, actor, current)):
                raise Forbidden("身份已改变，本次请求未采用")
        applications.pin_for_write(data)
        action = _transition(store, data, body, actor, db, chat)
        if suggestions is not None:
            conversation.save(db, data, actor, suggestions)
        if body["kind"] in ("fields", "bind", "bulk", "accept", "restore"):
            applications.validate(store, data)
        view = model.resolve(data)
        if data.get("mappingReview"):
            from ..adaptive import planning

            planning.link_pages(data, view)
        if body["kind"] in ("deck", "restore", "accept", "generate", "reviewImpact"):
            material.check(data)
        return action

    return state(store, store.mutate(pid, body["rev"], actor, update), actor)


def assess(store, s, body, actor):
    authorize(s, actor, store)
    actor.check("developer")
    if body.get("rev") != s["rev"]:
        raise Conflict("版本已更新，请重新读取")
    if "adjudicate" in body:
        return _adjudicate(store, s, body["adjudicate"], actor)
    if body.get("multimodal") is True or body.get("visualQuality") is True:
        vision_model.authorize(vision_model.status(providers.available(s)), body.get("allowDsh"))
    report = assessment.score(
        store,
        s,
        submission=body.get("submission"),
        alignment=body.get("alignment", "content"),
        threshold=body.get("threshold", assessment.THRESHOLD),
        multimodal=body.get("multimodal") is True,
        delivery_mode=body.get("deliveryMode"),
        visual_profile=body.get("visualProfile", "general"),
        visual_goal=body.get("visualGoal", ""),
        run_visual=body.get("visualQuality") is True,
    )
    return store.save_report(s["id"], s["rev"], actor, report)


def _adjudicate(store, s, request, actor):
    """Append an attributed assessment snapshot, bound to one unmodified project and rubric."""
    require(type(request) is dict, "判读请求应为一条记录")
    previous = store.report(s["id"], short(request.get("report"), 90))
    require(
        previous["rev"] == s["rev"] and previous["engine"] == assessment.VERSION,
        "评测版本已变，请重新运行评测",
    )
    delivery = previous["delivery"]
    mode = delivery["deliveryMode"]
    frozen = delivery.get("visualQuality")
    task = frozen["task"] if frozen else {}
    items = delivery["elements"]["rows"]
    reviews = {str(x["row"]): x["review"] for x in items if x.get("review")}
    vote = None
    if "visual" in request:
        require(mode == "autonomous" and "row" not in request, "请单独判读自主出稿的视觉质量")
        pos = "visual"
        vote = visual_quality.vote(frozen, request["visual"], actor)
    else:
        pos = request.get("row")
        require(type(pos) is int, "请指定要素表的行号")
        target = next((x for x in items if x["row"] == pos), None)
        require(
            target and target["op"] == "judge" and (target["pass"] is None or target.get("review")),
            "仅可判读已定位且由要素表指定的条目",
        )
        percent = review_percent(request.get("percent"))
        reason = short(request.get("reason"), 900)
        reviews[str(pos)] = {"actor": actor.name, "time": now(), "percent": percent, "reason": reason}
    report = assessment.score(
        store,
        s,
        submission=previous.get("targetRef"),
        alignment=delivery["alignment"],
        delivery_mode=mode if mode in policy.DELIVERY_MODES else None,
        visual_profile=task.get("profile", "general"), visual_goal=task.get("goal", ""),
        frozen_visual=frozen, visual_review=vote,
        threshold=previous["threshold"],
        reviews=reviews,
    )
    require(
        all(report[k] == previous[k] for k in ("basis", "fileDigest", "ontologyDigest")),
        "文稿、选版、评测或渲染依据已变，请重新运行评测",
    )
    report.update(reviewParent=previous["id"], reviewRow=pos)
    return store.save_report(s["id"], s["rev"], actor, report)


def office_export(store, s, actor, body):
    """POST-only operation. No file paths, implicit reuse or model calls."""
    from ..adaptive import office_template, template_export

    authorize(s, actor, store)
    actor.check("developer","user")
    if body.get("rev") != s["rev"]:
        raise Conflict("项目已经变化，请重新核对填充区域")
    require(isinstance(body.get("data"), (str, Attachment)), "请提供已授权的正式模板")
    require(body.get("authorized") is True, "请确认已获模板使用授权")
    data = body["data"]
    raw = data.read() if isinstance(data, Attachment) else base64.b64decode(data, validate=True)
    fmt=body.get("format")
    guards=template_export.project_guards(store,s)
    if body.get("op")=="inspect":
        info=template_export.verify_layout(s,raw,fmt,guards)
        return {**info,"choices":office_template.choices(s)}
    require(body.get("op")=="export","未知的模板操作")
    return template_export.bundle(s,raw,fmt,body.get("spec"),actor=actor.name,guards=guards)


def download(store, s, actor, params):
    authorize(s, actor, store)
    what = params["what"]
    title = f"{s['id']}-r{s['rev']}"
    if what == "finalPptx":
        return project_delivery.download(store, s)
    if what == "officeReturn":
        require(s.get("officeReturn"), "没有传回的 PPT")
        return s["officeReturn"]["name"], store.blob(s["id"], s["officeReturn"]["asset"])
    if what == "bundle":
        return title + ".zip", deck.package(s, store=store)
    if what in ("pptx", "docx", "xlsx") and deck.is_bound_delivery(s):
        from . import agent_host

        reviewed = agent_host.frozen_outputs(store, s)
        require(what in reviewed, "本组未交付这种文件")
        return title + "." + what, reviewed[what]
    if what == "agentReview":
        from . import agent_host

        require(s.get("agentRun"), "没有 Agent 运行记录")
        return title+"-review.json",encode({"run":s["agentRun"],"review":agent_host.check(store,s)}).encode()
    if what == "deliveryCheck":
        return title + "-delivery.json", encode(composition.inspect(s)).encode()
    if what == "pptx":
        return title + ".pptx", deck.powerpoint(s)
    if what in ("docx","xlsx"):
        from ..adaptive.companion import export
        require(s.get("deliveryPlan"), "这个项目没有可转换的交付结果")
        return title+"."+what,export(s,what)
    if what == "traceHtml":
        from .reading import trace

        return title + "-lineage.html", trace(s, model.resolve(s))
    if what == "knowledgeHtml":
        if not assessor(s, actor):
            raise Forbidden("知识记录仅开发者可导出")
        from .reading import knowledge

        return title + "-knowledge.html", knowledge(s, state(store, s, actor))
    if what == "lineage":
        return title + "-lineage.json", encode(model.lineage(s, model.resolve(s))).encode()
    if what == "locations":
        actor.check("developer")
        from ..agent.artifacts import fidelity

        ref = params.get("ref")
        if ref:
            doc = doc_allowed(s, actor, ref)
            require(doc["role"] in ("submission", "gold"), "只支持待评或参照文件")
            raw = store.blob(s["id"], doc["sha"])
        else:
            raw = deck.powerpoint(s)
        pages = deepcopy(fidelity.extract(raw))
        if not ref:
            tags = model.resolve(s)["trace"]
            for pg in pages:
                for x in pg["items"]:
                    x["label"] = tags.get(x["id"], {}).get("label")
        return title + "-targets.xlsx", rubric.workbook([], targets=pages)
    if what in ("scenes", "rubric", "probes"):
        actor.check("developer")
        app = applications.for_state(s)
        if app and app.delivery.samples:
            samples = app.delivery.samples()
            if what == "probes":
                return "probes-example.json", json.dumps(samples[what], ensure_ascii=False, indent=2).encode()
            return what + "-example.xlsx", rubric.workbook(samples[what])
        if what == "rubric":
            return "elements-template.xlsx", rubric.workbook([])
        raise ValueError("该应用没有登记此样例")
    # Older clients used the single, unqualified input-template route.
    if what == "inputs":
        app = applications.for_state(s)
        templates = [e for e in app.delivery.exports if e.area == "inputs"] if app else []
        require(len(templates) == 1, "请明确选择输入模板")
        what = "ext." + templates[0].key
    if what.startswith("ext."):
        app = applications.for_state(s)
        item = next((e for e in app.delivery.exports if "ext." + e.key == what), None) if app else None
        require(item is not None, "当前应用没有此导出格式")
        # Exporters never receive the holdout, credentials, interview queue or review records.
        data = {"id": s["id"], "rev": s["rev"], "demo": s["demo"], **model.resolve(s)}
        raw = item.render(deepcopy(data))
        require(isinstance(raw, bytes) and 0 < len(raw) <= 64 * 1024 * 1024, "扩展交付内容无效")
        return item.filename, raw
    if what == "profile":
        return title + "-bindings.json", json.dumps(
            bindings.template(s), ensure_ascii=False, indent=2
        ).encode()
    if what in ("report", "reportHtml"):
        actor.check("developer")
        r = store.report(s["id"], params.get("id"))
        if what == "reportHtml":
            from ..quality.reports import readable

            return r["id"] + ".html", readable(r)
        return r["id"] + ".json", json.dumps(r, ensure_ascii=False, indent=2).encode()
    if what == "document":
        d = doc_allowed(s, actor, params.get("ref"))
        return d["name"], store.blob(s["id"], d["sha"])
    if what == "interview":
        actor.check("developer")
        row = interviews.find(s, params["id"])
        data = deepcopy(row)
        data["simulation_only"] = bool(s["demo"] or row.get("simulation_only"))
        if data["simulation_only"] and data.get("card"):
            data["card"]["simulation_only"] = True
            data.pop("proposal", None)
        return row["id"] + ".json", encode(data).encode()
    if what == "method":
        actor.check("developer")
        row = interviews.find(s, params["id"])
        require(
            not s["demo"] and not row.get("simulation_only") and row["status"] in ("approved", "active"),
            "仅可导出真实审核通过的规则定义",
        )
        from .. import registry

        file = registry.release_path(store.folder(s["id"]) / "registry", row["release"], row["version"], True)
        return row["id"] + ".md", file.read_bytes()
    raise ValueError("未知导出类型")
