"""The application boundary. No web operation accepts a filesystem path or a callable."""

from __future__ import annotations

import base64
import json
from copy import deepcopy

from ..ontology import require
from ..sources import column
from . import (
    applications,
    assessment,
    assistant,
    bindings,
    composition,
    confirmation,
    deck,
    design,
    files,
    interviews,
    model,
    projects,
    publication,
    rubric,
    scenarios,
    tooling,
)
from .store import Conflict, Forbidden, encode, now, short, uid
from .tasks import catalog as capability_catalog
from .tasks import changes, goals, material

EDIT_OPS = {"add", "edit", "connect", "remove", "page", "removePage", "copyPage", "movePage"}


def privileged(s, actor):
    return bool(s["demo"] or actor.role in ("expert", "reviewer"))


def assessor(s, actor):
    return s["demo"] or actor.role == "reviewer"


def authorize(s, actor):
    if not actor.allows(s["id"]):
        raise Forbidden("未获授权访问该项目")
    applications.for_state(s)


def doc_allowed(s, actor, ref):
    d = s["docs"].get(ref)
    require(d is not None, "资料不存在")
    if d["role"] in ("rubric", "gold", "submission", "probes") and not assessor(s, actor):
        raise Forbidden("验收资料仅审核人可查看")
    if d["role"] == "history" and not privileged(s, actor):
        raise Forbidden("出稿会话不可查看历史原件")
    return d


def state(store, s, actor):
    authorize(s, actor)
    admin = assessor(s, actor)
    full = privileged(s, actor)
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
    public.update(
        **model.resolve(s),
        extension=applications.describe(s),
        publication=publication.view(s, actor.name),
        tools=tooling.cards(s, actor),
        capabilities=[spec.describe() for spec in capability_catalog.allowed_specs(s, actor).values()],
        workOrders=s.get("workOrders", [])[-25:] if actor.role in ("author", "reviewer") else [],
        artifacts={
            k: {**a, "sourceCurrent": material.current_source(s, a)}
            for k, a in s.get("artifacts", {}).items()
            if actor.role in ("author", "reviewer")
            and (a["status"] == "adopted" or actor.role == "reviewer" or a["by"] == actor.name)
        },
        impactPlans=s.get("impactPlans", [])[-20:] if actor.role in ("author", "reviewer") else [],
        changeRoots=list(changes.roots(s)) if actor.role in ("author", "reviewer") else [],
        caseReview=s.get("caseReview") if actor.role in ("author", "reviewer", "expert") else None,
        mappingReview=s.get("mappingReview") if actor.role in ("author", "reviewer", "expert") else None,
        definitionReview=confirmation.status(s, actor),
        graph=graph,
        agent=agent,
        docs={},
        role=actor.role,
        user=actor.name,
        history=store.history(s["id"]),
        reports=[],
        checks={},
        model=can_use_model,
        modelName=assistant.model_name() if can_use_model else None,
    )
    if public.get("mappingReview") or any(v.get("judgment") for v in public["facts"].values()):
        from .growth import planning

        usage = public["judgmentPages"] = planning.judgment_pages(public)
        if public.get("mappingReview"):
            public["mappingReview"] = deepcopy(public["mappingReview"])
            planning.link_pages(public, public, usage)
    if s.get("upgradedFrom") and actor.allows(s["upgradedFrom"]["project"]):
        public["upgradedFrom"] = {k: s["upgradedFrom"][k] for k in ("project", "rev", "version")}
    public["controls"] = scenarios.controls(s, public["facts"])
    if actor.role == "viewer" and not s["demo"]:
        public["messages"] = []
    for ref, doc in s["docs"].items():
        try:
            doc_allowed(s, actor, ref)
        except Forbidden:
            continue
        public["docs"][ref] = doc
    public["issues"] = s.get("issues", []) if full else []
    if full:
        public["conversations"] = [
            c for c in s["conversations"] if admin or c["author"] == actor.name or c["status"] == "active"
        ]
        public["knowledge"] = projects.bundle_findings(
            {**s, "conversations": public["conversations"]}, graph, agent
        )
    else:
        public["conversations"] = []
    if admin:
        public["checks"] = {
            k: {**{z: w for z, w in v.items() if z != "rows"}, "count": len(v.get("rows", []))}
            for k, v in s["checks"].items()
        }
        public["reports"] = store.reports(s["id"])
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
        if role in ("rubric", "probes", "gold", "submission"):
            actor.check("reviewer")
        elif role == "history":
            actor.check("expert", "reviewer")
        else:
            actor.check("author", "reviewer")
        require(isinstance(body.get("base64"), str), "需要文件")
        raw = base64.b64decode(body["base64"], validate=True)
        doc = files.register(store, s, body["name"], raw, role)
        if role in ("rubric", "probes", "gold", "submission"):
            assessment.install(store, s, doc)
        return "导入资料 " + doc["ref"]
    if kind == "knowledge":
        actor.check("expert", "reviewer")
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
    actor.check("author", "reviewer")
    if kind == "style":
        s.setdefault("styleCandidates", {})[actor.name] = chat
        seen = s.setdefault("styleSources", [])
        if chat["sha"] not in seen:
            seen.append(chat["sha"])
        return "提取参考稿版式 · " + str(chat["count"]) + " 页"
    if kind == "chat":
        s["messages"] = (s["messages"] + chat)[-80:]
        return "对话推演"
    if kind == "accept":
        return assistant.accept(s, body, actor)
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
        for key in ("presentation", "layoutEdited"):
            s.pop(key, None)
            if key in previous:
                s[key] = previous[key]
        s["fields"] = previous["fields"]
        s["bindingProfile"] = previous.get("bindingProfile", {})
        return f"恢复工作稿与输入 r{version}"
    raise ValueError("未知操作")


def modify(store, pid, body, actor, *, reauthorize=None):
    s = store.get(pid)
    authorize(s, actor)
    if body.get("rev") != s["rev"]:
        raise Conflict("项目已有新版本，请刷新后重试")
    chat = None
    if body["kind"] == "analyzeImpact":
        chat = changes.preview(store, s, body, actor)
    if body["kind"] == "planResult":
        chat = goals.preview(store, s, actor, body, reauthorize=reauthorize)
    if body["kind"] == "style":
        actor.check("author", "reviewer")
        c = publication.catalog(s)
        require(
            c
            and short(body.get("name"), 180).lower().endswith(".pptx")
            and isinstance(body.get("base64"), str),
            "请选择 .pptx 参考文件",
        )
        chat = design.sample(base64.b64decode(body["base64"], validate=True), [c])
        require(
            not any(d["sha"] == chat["sha"] and d["role"] in files.PRIVATE for d in s["docs"].values()),
            "不能使用受限资料作为参考稿",
        )
    if body["kind"] == "chat":
        actor.check("author", "reviewer")
        chat = assistant.prepare(s, body, actor)

    if (
        reauthorize
        and body["kind"] in ("planResult", "adoptResult", "withdrawResult", "analyzeImpact", "reviewImpact")
        and reauthorize() != actor
    ):
        raise Forbidden("身份已改变，本次请求未采用")

    def update(data, db):
        applications.pin_for_write(data)
        action = _transition(store, data, body, actor, db, chat)
        if body["kind"] in ("fields", "bind", "bulk", "accept", "restore"):
            applications.validate(store, data)
        view = model.resolve(data)
        if data.get("mappingReview"):
            from .growth import planning

            planning.link_pages(data, view)
        if body["kind"] in ("deck", "restore", "accept", "generate", "reviewImpact"):
            material.check(data)
        return action

    return state(store, store.mutate(pid, body["rev"], actor, update), actor)


def assess(store, s, body, actor):
    authorize(s, actor)
    actor.check("reviewer")
    if body.get("rev") != s["rev"]:
        raise Conflict("版本已更新，请重新读取")
    if "adjudicate" in body:
        return _adjudicate(store, s, body["adjudicate"], actor)
    report = assessment.score(
        store,
        s,
        submission=body.get("submission"),
        alignment=body.get("alignment", "content"),
        threshold=body.get("threshold", 85),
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
    pos = request.get("row")
    require(type(pos) is int, "请指定要素表的行号")
    items = previous["delivery"]["elements"]["rows"]
    target = next((x for x in items if x["row"] == pos), None)
    require(
        target and target["op"] == "judge" and (target["pass"] is None or target.get("review")),
        "仅可判读已定位且由要素表指定的条目",
    )
    percent = request.get("percent")
    require(type(percent) is int and percent in (0, 50, 100), "请按标准选择完全、部分或未满足")
    reason = short(request.get("reason"), 900)
    reviews = {str(x["row"]): x["review"] for x in items if x.get("review")}
    reviews[str(pos)] = {"actor": actor.name, "time": now(), "percent": percent, "reason": reason}
    report = assessment.score(
        store,
        s,
        submission=previous.get("targetRef"),
        alignment=previous["delivery"]["alignment"],
        threshold=previous["threshold"],
        reviews=reviews,
    )
    require(
        all(report[k] == previous[k] for k in ("basis", "fileDigest", "ontologyDigest")),
        "文稿、选版、评测或渲染依据已变，请重新运行评测",
    )
    report.update(reviewParent=previous["id"], reviewRow=pos)
    return store.save_report(s["id"], s["rev"], actor, report)


def download(store, s, actor, params):
    authorize(s, actor)
    what = params["what"]
    title = f"{s['id']}-r{s['rev']}"
    if what == "deliveryCheck":
        return title + "-delivery.json", encode(composition.inspect(s)).encode()
    if what == "pptx":
        return title + ".pptx", deck.powerpoint(s)
    if what == "traceHtml":
        from .reading import trace

        return title + "-lineage.html", trace(s, model.resolve(s))
    if what == "knowledgeHtml":
        if not privileged(s, actor):
            raise Forbidden("知识记录仅专家和审核人可导出")
        from .reading import knowledge

        return title + "-knowledge.html", knowledge(s, state(store, s, actor))
    if what == "lineage":
        return title + "-lineage.json", encode(model.lineage(s, model.resolve(s))).encode()
    if what == "bundle":
        return title + ".zip", deck.package(s)
    if what == "locations":
        require(assessor(s, actor), "仅审核人可下载要素目录")
        from . import fidelity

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
        require(assessor(s, actor), "需要评测权限")
        r = store.report(s["id"], params.get("id"))
        if what == "reportHtml":
            from .reports import readable

            return r["id"] + ".html", readable(r)
        return r["id"] + ".json", json.dumps(r, ensure_ascii=False, indent=2).encode()
    if what == "document":
        d = doc_allowed(s, actor, params.get("ref"))
        return d["name"], store.blob(s["id"], d["sha"])
    if what == "interview":
        require(privileged(s, actor), "需要访谈权限")
        row = interviews.find(s, params["id"])
        require(actor.name == row["author"] or assessor(s, actor), "无此访谈权限")
        data = deepcopy(row)
        data["simulation_only"] = bool(s["demo"] or row.get("simulation_only"))
        if data["simulation_only"] and data.get("card"):
            data["card"]["simulation_only"] = True
            data.pop("proposal", None)
        return row["id"] + ".json", encode(data).encode()
    if what == "method":
        actor.check("reviewer")
        row = interviews.find(s, params["id"])
        require(
            not s["demo"] and not row.get("simulation_only") and row["status"] in ("approved", "active"),
            "仅可导出真实审核通过的函数定义",
        )
        from .. import registry

        file = registry.release_path(store.folder(s["id"]) / "registry", row["release"], row["version"], True)
        return row["id"] + ".md", file.read_bytes()
    raise ValueError("未知导出类型")
