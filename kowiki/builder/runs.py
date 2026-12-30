"""Trial, incident replay, sealed acceptance and real project creation share one generator."""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent import wiki_review
from ..ontology import require
from ..quality import assessment, composition, policy, rubric, vision_model, visual, visual_quality, visual_reading
from ..quality.policy import review_percent
from ..quality.probes import probe_from_sheet
from ..quality.probes import probe_template as probe_template  # noqa: PLC0414 - public builder export
from ..sources import fingerprint
from ..workspace import applications, bindings, deck, files, model, providers, publication
from ..workspace.store import encode, now, short, uid
from . import definitions as defs
from . import materials as docs
from . import applicability, study

CAUSES = {
    "data": "取数与单位",
    "ontology": "对象与关系",
    "method": "规则逻辑",
    "function": "规则实现",
    "tool": "工具与接口",
    "delivery": "交付页与措辞",
    "test": "验收口径",
}


def definition(s):
    keys = ("id", "version", "contract", "connector", "items", "componentHash")
    values = [s.get(k) for k in keys]
    if s.get("wiki"):
        values.append({"wiki": s["wiki"]})
    if s.get("ontologyRef"):
        values.append({"ontologyRef": s["ontologyRef"]})
    if s.get("evolutionHead"):
        values.append({"evolutionHead": s["evolutionHead"]})
    if s.get("runtime"):
        values.append({"runtime": s["runtime"]})
    if s.get("capabilityPins"):
        values.append(s["capabilityPins"])
    if s.get("delivery"):
        values.append(s["delivery"])
    if s.get("mode") == "grow":
        from ..adaptive.briefing import publishable

        style = publishable(s)
        if style or s.get("outputPolicy"):
            values.append([s.get("outputPolicy", {}), style])
    return fingerprint(values)


def authoring(s):
    return fingerprint(
        [
            definition(s),
            [(v["source"], v["suggestions"]) for v in study.active(s)],
            [c["resolution"] for c in study.conflicts(s) if "key" in c],
            s.get("impacts"),
        ]
    )


def amending(issue):
    return bool(issue.get("amendments") and issue["amendments"][-1]["status"] == "pending")


def full_key(s, attempt=None):
    accepted = [
        (i["id"], a) for i in s["issues"].values() for a in i.get("amendments", []) if a["status"] == "accept"
    ]
    parts = [authoring(s), [d["id"] for d in docs.pick(s, {"trial"})], accepted]
    if attempt is None and s.get("attempts"):
        attempt = s["attempts"][-1]
    # The run-specific choices belong to this attempt, never to the published policy.
    # Older trials were signed without these fields and remain readable.
    if attempt and "requestedFormats" in attempt:
        parts.append(
            {
                "scope": attempt["scope"],
                "inputs": [d["id"] for d in attempt["inputs"]],
                "request": attempt["request"],
                "requestedFormats": attempt["requestedFormats"],
                "deliveredFormats": attempt["deliveryPlan"]["formats"],
            }
        )
    return fingerprint(parts)


def trial_now(s):
    if s["attempts"] and s["attempts"][-1]["basis"] == full_key(s):
        return s["attempts"][-1]
    return None


def validation_key(s):
    parts = [full_key(s), s.get("proof"), [d["id"] for d in docs.pick(s, docs.SEALED)]]
    if s.get("correctionChecks") or s.get("caseReviews") or s.get("additionalChecks"):
        parts.append([s.get("correctionChecks"), s.get("caseReviews"), s.get("additionalChecks")])
    return fingerprint(parts)


def verified(s):
    report = s.get("validation")
    if not report or report["basis"] != validation_key(s):
        return None
    # Earlier reports could score an internal slide deck even for document-only deliveries.
    if s.get("mode") == "grow" and any(
        d["ext"].removeprefix(".") not in report.get("exports", {}) for d in docs.pick(s, {"gold"})
    ):
        return None
    return report


def input_guards(s):
    # Guards participate in the portable definition digest. A pending,
    # failed or declined suggestion must not change that digest.
    accepted = {
        c["learning"]["doc"] for c in s.get("changes", {}).values()
        if c.get("learning") and c["status"] == "merge"
    }
    accepted.update(s.get("evolutionDocuments", []))
    return [{**row, "purpose": "study"} for row in s.get("wikiGuards", [])] + [
        {
            **{k: v for k, v in d.items() if k in ("sha", "content", "equivalents")},
            "purpose": "sealed" if d["use"] in docs.SEALED else "study",
        }
        for d in list(s["docs"].values()) + s.get("retired", [])
        if d["use"] in ("pastOut", "template", "gold", "rubric", "probes")
        # Harness excludes all registered references from new project inputs.
        or (d.get("studyRef") and d["use"] in docs.GENERAL)
        # As in ontology evolution, past inputs remain available for historical replay.
        or (d["use"] != "pastIn" and d["id"] in s.get("proposalDocuments", {}))
        or d["id"] in accepted
    ]


def snapshot(s):
    payload = {
        k: deepcopy(s[k])
        for k in (
            "id",
            "name",
            "version",
            "team",
            "lab",
            "contract",
            "connector",
            "componentHash",
            "items",
            "intake",
        )
    }
    if s.get("wiki"):
        from . import wiki

        payload["wiki"] = deepcopy(s["wiki"])
        payload["wikiNeeds"] = wiki.needs(s)
    for key in ("ontologyRef", "ownLine"):
        if s.get(key):
            payload[key] = deepcopy(s[key])
    if s.get("evolutionHead"):
        payload["evolutionHead"] = s["evolutionHead"]
    if s.get("runtime"):
        payload["runtime"] = s["runtime"]
    if s.get("mode") == "grow":
        from ..adaptive.briefing import publishable

        payload.update(
            outputPolicy=deepcopy(s.get("outputPolicy", {})),
            styleReference=publishable(s),
            inputGuards=input_guards(s),
            mode="grow",
            learned=deepcopy(s["learned"]),
            simulationOnly=s.get("simulationOnly", False),
        )
    if s.get("capabilityPins"):
        payload["capabilityPins"] = deepcopy(s["capabilityPins"])
    if s.get("delivery"):
        payload["delivery"] = deepcopy(s["delivery"])
    if s.get("ontologySource"):
        payload["ontologySource"] = deepcopy(s["ontologySource"])
    if s.get("ontologyLock"):
        payload.update(ontologyLock=deepcopy(s["ontologyLock"]), agentSpec=deepcopy(s["agentSpec"]))
    return payload


def put_json(store, s, record):
    return store.put(s["id"], encode(record).encode())


def get_json(store, s, sha):
    return json.loads(store.blob(s["id"], sha))


def _inputs(store, s, src):
    if s.get("runtime"):
        return [store.attachment(s["id"], d) for d in src]
    return [(d["name"], store.blob(s["id"], d["sha"])) for d in src]


def generate(store, definition, scope, files_in, actor, name=None, *, sealed_id=None, instructions=None, on_scene=None, keep_files=False, on_step=None):
    """The execution boundary accepts only a frozen definition and this run's user inputs."""
    scope = short(scope, 120)
    p = defs.assemble(
        store, definition, sealed_id or uid("project"), name or definition["name"] + " · " + scope[:28]
    )
    if definition.get("runtime"):
        from ..workspace import agent_host

        return agent_host.generate(
            store, definition, p, files_in, scope, instructions, actor=actor,
            sealed=bool(sealed_id), on_scene=on_scene, keep_files=keep_files, on_step=on_step,
        )
    if definition.get("mode") == "grow":
        from .bridge import generate as write

        return write(store, definition, p, files_in, scope, instructions=instructions)
    profile = bindings.template(p)
    profile["scope"] = scope
    inputs = []
    for filename, raw in files_in:
        d = files.register(store, p, filename, raw, "input")
        require(d["ext"] in (".csv", ".xlsx"), "项目输入请使用表格")
        inputs.append(d)
    used = set()
    for item in defs.intake(p):
        matches = [d for d in inputs if set(item["sheets"]) <= set(d["sheets"])]
        require(len(matches) == 1, "请提供唯一含「" + "、".join(item["sheets"]) + "」的工作簿")
        profile["inputs"][item["alias"]] = matches[0]["ref"]
        used.add(matches[0]["ref"])
    require(len(used) == len(inputs), "发现未使用的工作簿，请核对输入用途或工作表名称")
    bindings.apply(store, p, profile, actor.name)
    p["pages"] = publication.build(p)
    applications.validate(store, p)
    model.resolve(p)
    return p


def proof_value(rendered, issue):
    token = issue["token"]
    tr = rendered["trace"].get(token)
    if not tr:
        return None
    fact = issue.get("fact")
    if fact:
        if fact not in tr["path"]:
            return None
        return model.display(rendered["facts"][fact]["value"])
    return str(tr["value"]).strip()


def trial_formats(attempt):
    """Only files in the Agent receipt are originals, even if an older host made extra exports."""
    report = attempt.get("agentReview")
    if report:
        return list(report.get("artifacts", {}))
    return ["pptx", *attempt.get("additionalFiles", {})]


def trial_file(attempt, fmt, variant=None):
    require(fmt in trial_formats(attempt), "此稿未生成指定文件")
    asset = output(attempt, variant)["deck"] if fmt == "pptx" else attempt.get("additionalFiles", {}).get(fmt)
    require(asset, "本版尚未生成对应附件")
    if report := attempt.get("agentReview"):
        require(asset == report["artifacts"][fmt]["sha256"], "试做附件与原始回执不一致")
    return asset


def trial_receipt(store, s, attempt, *, archive=False):
    """Send the immutable record server-side, avoiding browser JSON number conversion."""
    from ..quality.hosts import bound_report, result_zip

    run, report = attempt.get("agentRun"), attempt.get("agentReview")
    require(run and report and report.get("artifacts"), "该次试做没有 Agent 运行回执")
    keys = {"pptx": attempt["deck"], **attempt.get("additionalFiles", {})}
    formats = report["artifacts"].keys()
    require(formats <= keys.keys(), "试做附件与原始回执不一致")
    files = {fmt: store.blob(s["id"], keys[fmt]) for fmt in formats}
    receipt = bound_report(run, report, files, "试做稿")
    if archive:
        require(attempt.get("originalScene"), "该次试做未保留原工作稿，可下载原始回执")
        scene = get_json(store, s, attempt["originalScene"])
        ref = scene["deliveryPlan"].get("instanceData")
        index = get_json(store, s, ref["sha"]) if ref else None
        return result_zip(receipt, scene, files, instance_data=index)
    return encode(receipt).encode()


def output(attempt, variant=None):
    if not variant:
        return attempt
    require(isinstance(variant, str) and variant in attempt.get("outputs", {}), "试做记录中没有这个交付版本")
    return attempt["outputs"][variant]


def trial_sources(s):
    """Advertise the exact selectable input scope. Never offer historical outputs or sealed data."""
    inputs = docs.pick(s, {"trial"})
    history = not inputs and s.get("mode") == "grow"
    if history:
        inputs = docs.pick(s, {"pastIn"})
    cases = list(dict.fromkeys(d["case"] for d in inputs)) if history else []
    options = {
        "use": "pastIn" if history else "trial",
        "history": history,
        "count": len(inputs),
        "cases": cases,
        "chooseCase": len(cases) > 1,
    }
    return inputs, options


def trial_inputs(s, case=None):
    """The exact files a trial would hand to the model. Nothing is read or sent here."""
    inputs, source = trial_sources(s)
    if source["history"]:
        ids = source["cases"]
        selected = case or (ids[0] if len(ids) == 1 else None)
        require(selected in ids, "请选择一个历史项目，试做会使用这组原始输入")
        inputs = [v for v in inputs if v["case"] == selected]
    elif s.get("mode") == "grow":
        require(len({v.get("case") for v in inputs}) <= 1, "试做只接受同一项目的一组输入")
    require(inputs, "先选择本次试做的输入资料")
    return inputs


def _condition(scope, inputs, request, formats):
    return scope, tuple(d["id"] for d in inputs), request, tuple(formats)


def _condition_of(attempt):
    return _condition(attempt["scope"], attempt["inputs"], attempt.get("request", ""), attempt.get("requestedFormats", []))


def replayed(s, inputs, signed):
    """Files of earlier trials that a rerun on these inputs also hands to the model.

    Every question raised on a trial is replayed with the input it was raised on, even if that file has been
    withdrawn since. A question raised under the same conditions needs no run of its own.
    """
    now_ = _condition(signed["scope"], inputs, signed.get("request", ""), signed.get("requestedFormats", []))
    attempts = {t["id"]: t for t in s["attempts"]}
    raised = [attempts[i["attempt"]] for i in s["issues"].values() if i["origin"] == "trial"]
    return [d for t in raised if _condition_of(t) != now_ for d in t["inputs"]]


def trial(store, s, b, actor):
    inputs = trial_inputs(s, b.get("historicalCase"))
    scope = short(b.get("scope"), 120)
    require(not docs.reserved(s, scope), "请换一个未用于验收的试做范围")
    payload = snapshot(s)
    request = short(b.get("request", ""), 1600, empty=True)
    extra_formats = []
    if s.get("mode") == "grow":
        from ..adaptive.briefing import formats

        extra_formats = formats(b.get("formats", []))
    # Freeze only the Agent scene. The working copy adds host metadata and is
    # never a substitute for the original snapshot when verifying an export.
    frozen = {}

    def store_scene(scene):
        frozen["originalScene"] = put_json(store, s, scene)

    p = generate(
        store,
        payload,
        scope,
        _inputs(store, s, inputs),
        actor,
        instructions={"request": request, "format": extra_formats, "allowImages": b.get("allowImages") is True},
        on_scene=store_scene,
    )
    return _record_trial(store, s, actor, p, inputs, scope, request, extra_formats, frozen)


def _record_trial(store, s, actor, p, inputs, scope, request, extra_formats, frozen, *, reused_files=None):
    """Record the actual output. An existing first draft must never cause another model call."""
    data = model.resolve(p)
    if receipt := p.get("deliveryPlan", {}).get("instanceData"):
        require(store.put(s["id"], store.blob(p["id"], receipt["sha"])) == receipt["sha"],
                "试做实例取值与工作稿不符")
    if frozen:
        require(data["facts"] == p["records"], "试做血缘改变了 Agent 的事实记录")
        frozen["functionLabels"] = {
            key: fn.get("label", key) for key, fn in model.ontology(p)["functions"].items()
        }
    config = None if s.get("mode") == "grow" else defs.provider(s).delivery.workshop
    checks = config.checks(deepcopy(data["facts"]), defs.choices(s)) if config and config.checks else []
    require(all(isinstance(c, applications.Check) for c in checks), "组件复验结果无效")
    results = [{"label": c.label, "passed": c.passed is True, "reason": c.reason} for c in checks]
    for page in data["pages"]:
        for it in page["items"]:
            if it.get("overflow"):
                results.append({"label": page["title"], "passed": False, "reason": it["label"] + "文字溢出"})
    replays = {}
    current = p.get("presentation", {}).get("variant", "")
    outputs = {}
    cached = {}

    def collect(key, project, rendered, raw):
        outputs[key] = {
            "rendered": put_json(store, s, rendered),
            "deck": store.put(s["id"], raw),
            "lineage": put_json(store, s, model.lineage(project, rendered)),
        }
        cached[_condition(scope, inputs, request, extra_formats), key] = rendered

    companions = {}
    output_review = None
    if p.get("deliveryPlan"):
        from ..adaptive.companion import export

        for ext in ("docx", "xlsx"):
            if reused_files is not None and ext not in reused_files:
                continue
            raw = reused_files[ext] if reused_files and ext in reused_files else export(p, ext)
            companions[ext] = store.put(s["id"], raw)
        for gap in p.get("deliveryCoverage", {}).get("gaps", []):
            results.append({"label": gap["title"], "passed": False, "reason": gap["reason"]})
    presentations = composition.suite(p, collect)
    if not outputs:
        raw = reused_files["pptx"] if reused_files and "pptx" in reused_files else deck.powerpoint(p, data)
        collect("", p, data, raw)
    if p.get("deliveryPlan"):
        from ..agent.artifacts.output_review import inspect_files

        refs = {"pptx": outputs[current]["deck"], **companions}
        output_review = inspect_files(
            p, data, {fmt: store.blob(s["id"], refs[fmt]) for fmt in p["deliveryPlan"]["formats"]}
        )
        for problem in output_review["errors"]:
            results.append({"label": "成品核对", "passed": False, "reason": problem})
    for issue in s["issues"].values():
        if issue["origin"] != "trial":
            continue
        original = next(x for x in s["attempts"] if x["id"] == issue["attempt"])
        selected = issue.get("variant") or current
        key = (_condition_of(original), selected)
        if key not in cached:
            require(reused_files is None, "有历史问题需要回放，请用登记的输入重新验证")
            prior = generate(
                store,
                snapshot(s),
                original["scope"],
                _inputs(store, s, original["inputs"]),
                actor,
                instructions={
                    "request": original.get("request", ""),
                    "format": original.get("requestedFormats", []),
                },
            )
            if selected and selected not in prior.get("delivery", {}).get("variants", {}):
                replays[issue["id"]] = {"actual": None, "passed": False}
                continue
            if selected and selected != current:
                prior = composition.edition(prior, selected)
            cached[key] = model.resolve(prior)
        actual = proof_value(cached[key], issue)
        replays[issue["id"]] = {"actual": actual, "passed": actual == issue["expected"]}
    attempt = {
        **frozen,
        "id": uid("trial"),
        "rev": s["rev"],
        "time": now(),
        "by": actor.name,
        "scope": scope,
        **({"historicalCase": inputs[0]["case"]} if inputs[0]["use"] == "pastIn" else {}),
        "inputs": inputs,
        "checks": results,
        "presentations": presentations,
        "variant": current,
        "outputs": outputs if current else {},
        "replays": replays,
        "definition": definition(s),
        **(
            {
                "growthRun": p["growthRun"],
                "growthSelection": p["selection"],
                "caseReview": p.get("caseReview"),
                **({"agentRun": p["agentRun"], "agentReview": p["agentReview"]} if p.get("agentRun") else {}),
                **(
                    {"caseIndex": store.put(s["id"], store.blob(p["id"], p["caseIndex"]))}
                    if p.get("caseIndex")
                    else {}
                ),
                "mappingReview": p.get("mappingReview"),
                "request": request,
                "requestedFormats": extra_formats,
                "deliveryPlan": p.get("deliveryPlan", {}),
                "deliveryCoverage": p.get("deliveryCoverage", {}),
                "additionalFiles": companions,
                "outputReview": output_review,
            }
            if p.get("growthRun")
            else {}
        ),
        **outputs[current],
        "pages": len(data["pages"]),
    }
    attempt["basis"] = full_key(s, attempt)
    return attempt


def trial_blocker(s, t):
    """Explain the exact reuse policy to any host. Sharing never relaxes it."""
    p = t.get("project")
    if not p or t["version"] or t.get("recorded") or t.get("merged"):
        return "此稿已固定，请用当前草稿重新试做。"
    if not wiki_review.can_grade(p["agentRun"]):
        return "这份工作稿尚未完成。"
    if t["request"].get("history") or len(t["messages"]) != 2 or p["agentRun"].get("mode") != "create":
        return "验证需使用直接生成的首稿，不能带入额外对话或改稿。"
    if t["request"].get("format") or len(t["request"]["request"]) > 1600 or p.get("presentation"):
        return "交付要求或格式需要单独复验。"
    if docs.reserved(s, t["name"]):
        return "此范围已保留用于独立验收。"
    if docs.pick(s, {"trial"}) or any(i["origin"] == "trial" for i in s["issues"].values()):
        return "已有专用验证输入或历史问题，请按登记输入重新验证并回放。"
    if not t.get("sourceCase") or not t.get("sourceScene"):
        return "直接纳入验证需在新对话中选用一组历史输入生成首稿。"
    inputs = [d for d in docs.pick(s, {"pastIn"}) if d["case"] == t.get("sourceCase")]
    actual = [p["docs"][ref] for ref in p["bindingProfile"]["inputs"].values()]
    if not inputs or [(d["name"], d["sha"]) for d in inputs] != [(d["name"], d["sha"]) for d in actual]:
        return "历史输入已变化，请重新试做。"
    return ""


def record_first_draft(store, s, t, actor):
    from ..quality.hosts import bound_report

    blocker = trial_blocker(s, t)
    require(not blocker, blocker)
    inputs = [d for d in docs.pick(s, {"pastIn"}) if d["case"] == t["sourceCase"]]
    p = t["project"]
    scene = store.blob(t["id"], t["sourceScene"])
    require(fingerprint(json.loads(scene)) == p["agentRun"]["sceneDigest"], "原工作稿与运行回执不一致")
    original = {
        fmt: store.blob(p["id"], info["sha256"])
        for fmt, info in p["agentReview"]["artifacts"].items()
    }
    bound_report(p["agentRun"], p["agentReview"], original, "个人工作稿")
    return _record_trial(
        store, s, actor, p, inputs, t["name"], t["request"]["request"], [],
        {"originalScene": store.put(s["id"], scene)}, reused_files=original,
    )


def incident(store, s, b, actor):
    report = trial_now(s)
    require(report and b.get("attempt") == report["id"], "请在本版试做稿上标出问题")
    variant = b.get("variant") or report.get("variant", "")
    data = get_json(store, s, output(report, variant)["rendered"])
    tr = data["trace"][b["token"]]
    fact = b.get("fact", "")
    require(not fact or fact in tr["path"], "只能选择这个要素实际使用的字段")
    cause = b["cause"]
    require(cause in CAUSES, "请选择排查方向")
    issue = {
        "id": uid("issue"),
        "origin": "trial",
        "attempt": report["id"],
        "variant": variant,
        "by": actor.name,
        "time": now(),
        "page": tr["page"],
        "token": tr["id"],
        "label": data["facts"][fact]["label"] if fact else tr["label"],
        "fact": fact,
        "cause": cause,
        "expected": short(b.get("expected"), 1500),
        "why": short(b.get("why"), 1200),
        "definition": definition(s),
        "status": "open",
        "path": tr["path"],
    }
    issue["actual"] = proof_value(data, issue)
    require(issue["actual"] != issue["expected"], "期望与当前结果相同，请核实字段和单位")
    return issue


def images_allowed(run):
    """Whether this run could look at pictures, from its own receipt. None when the receipt does not say."""
    return run.get("inputCoverage", {}).get("imagesAllowed")


def pictured(files):
    """Whether any of these files holds pictures or scanned pages that need a separate permission."""
    return any(d.get("visualCount") for d in files)


def _exam_items(store, s):
    require({v["use"] for v in docs.pick(s, docs.SEALED)} == set(docs.SEALED), "独立验收的四类资料尚未备齐")
    rows = [r for d in docs.pick(s, {"rubric"}) for r in rubric.parse_rows(docs.read(store, s, d))]
    require(any(r["critical"] for r in rows), "请至少指定一项交付关键项")


def _exam_scope(store, s, scope):
    inputs = docs.pick(s, {"blind"})
    require(not docs.overlap(s, scope), "独立项目不能与学习或试做范围相同")
    require(
        inputs and all(not x.get("case") or x["case"] == scope for x in inputs), "请按一个独立范围登记输入"
    )
    for d in docs.pick(s, {"pastIn", "trial"}) + s["retired"]:
        if d["use"] in ("pastIn", "trial"):
            require(
                not docs.mentions_scope(docs.read(store, s, d), scope),
                "独立项目编号已出现在历史输入或试做资料中，请换一个项目",
            )
    return inputs


def check_exam(store, s, scope):
    """Everything about the sealed material that can be refused before it is kept or a model is called."""
    _exam_items(store, s)
    _exam_scope(store, s, scope)


def _sealed_inputs(store, s, scope, actor, *, allow_images=False):
    inputs = _exam_scope(store, s, scope)
    # PPTX core properties and notes embed the project id. Rechecking one sealed
    # submission must resolve to the same exact bytes, including the notes.
    sealed_id = "assessment-" + fingerprint([s["id"], validation_key(s), scope])[:28]
    return generate(store, snapshot(s), scope, _inputs(store, s, inputs), actor,
                    instructions={"allowImages": allow_images}, sealed_id=sealed_id)


def _visual_options(store, s, b, actor, render_local):
    """An existing report can only be regraded against its original mode and evidence."""
    if any(d["ext"] != ".pptx" for d in docs.pick(s, {"gold"})):
        require(not any(b.get(k) for k in ("deliveryMode", "visualReview", "visualQuality", "render")),
                "Word 和 Excel 使用同格式文件对照")
        return {}
    previous = None
    if b.get("validation"):
        current = verified(s)
        require(current and b["validation"] == current["id"] and b["scope"].strip() == current["scope"],
                "请重新打开最新验收报告")
        report = get_json(store, s, current["report"])
        require(report["engine"] == assessment.VERSION and not b.get("render") and not b.get("visualQuality"),
                "评测引擎或图片条件已变化，请另行评测")
        previous = report["delivery"]
    frozen = previous.get("visualQuality") if previous else None
    task = frozen["task"] if frozen else {}
    # Pre-existing four-file callers explicitly used page reproduction as the acceptance contract.
    mode = b.get("deliveryMode", previous["deliveryMode"] if previous else "template")
    require(mode in tuple(policy.DELIVERY_MODES), "请核对 PPT 验收模式")
    goal = b.get("visualGoal", task.get("goal", ""))
    profile = b.get("visualProfile", task.get("profile", "general"))
    chosen = visual_reading.purpose(profile, goal)
    require(not previous or (mode == previous["deliveryMode"] and chosen == task),
            "判读不能更换验收模式或视觉场景，请重新评测")
    require(not b.get("render") or render_local, "未启用本机渲染，请由宿主开启 --render-local")
    run = b.get("visualQuality") is True
    if run:
        vision_model.authorize(vision_model.status(providers.builder_allowed(s["team"])), b.get("allowDsh"))
    vote = None
    if "visualReview" in b:
        require(mode == "autonomous" and frozen, "请先查看自主出稿的验收报告")
        vote = visual_quality.vote(frozen, b["visualReview"], actor)
    return {"delivery_mode": mode, "visual_goal": goal, "visual_profile": profile,
            "visual_pid": s["id"], "run_visual": run, "frozen_visual": frozen, "visual_review": vote}


def validate(store, s, b, actor, *, render_local=False):
    """Build independently, then attach sealed references. The generator never receives answers."""
    scope = short(b.get("scope"), 120)
    require(b.get("independent") is True, "请核实此案例未参与学习或试做")
    _exam_items(store, s)
    visual_options = _visual_options(store, s, b, actor, render_local)
    learned = s.get("mode") == "grow"
    if learned:
        require(b.get("consent") is True, "请允许本次独立输入和回放用例的输入项交由模型处理")
    p = _sealed_inputs(store, s, scope, actor, allow_images=b.get("allowImages") is True)
    # One submission per version, so a permission given afterwards must not look as if it had been used.
    require(b.get("allowImages") is not True or not pictured(docs.pick(s, {"blind"})) or images_allowed(p.get("agentRun") or {}) is not False,
            "这一版的独立稿已经封存，生成时没有允许识别图片。请改为不识别图片，沿用这份稿子。要识别图片，请修改定义后重新验收")
    generated = deck.powerpoint(p)
    review = comparison = view = None
    exports = {}
    if learned:
        from ..adaptive import companion
        from ..agent.artifacts import output_review

        require(p.get("deliveryPlan", {}).get("formats"), "未确认本次交付文件，请核对交付要求后重新试做")
        exports = {
            t: generated if t == "pptx" else companion.export(p, t) for t in p["deliveryPlan"]["formats"]
        }
        for gold in docs.pick(s, {"gold"}):
            target = gold["ext"].removeprefix(".")
            require(
                target in exports,
                f"参考稿为 {target.upper()}，本次交付为 {'、'.join(exports).upper()}。"
                "请换用与本次交付同格式的独立参考稿，或调整交付要求后重新试做并验收。",
            )
        view = model.resolve(p)
        review = output_review.inspect_files(p, view, exports)
    for d in docs.pick(s, {"rubric", "gold", "probes"}):
        name = d["name"]
        raw = store.blob(s["id"], d["sha"])
        if d["use"] == "probes" and d["ext"] == ".xlsx":
            raw = encode(probe_from_sheet(p, docs.read(store, s, d))).encode()
            name = "本体验收用例.json"
        if d["use"] == "gold":
            if learned and d["ext"] != ".pptx":
                from ..quality import reference_review

                comparison = reference_review.compare(store, s, b, actor, d, exports, current=verified(s))
                continue
            require(not b.get("documentReview"), "参考演示按页比对，不接受其他格式的判读")
            require(raw != generated, "不能用当前生成文件作为自己的独立参考")
        assessment.install(store, p, files.register(store, p, name, raw, d["use"]))
    votes = {}
    if b.get("reviews"):
        current = verified(s)
        require(
            current and current["scope"] == scope and b.get("validation") == current["id"],
            "请重新打开最新报告",
        )
        old = get_json(store, s, current["report"])
        awaiting = {str(v["row"]) for v in old["delivery"]["elements"]["rows"] if v["op"] == "judge"}
        require(set(b["reviews"]) == awaiting, "请逐一判读全部人工检查项")
        for k, v in b["reviews"].items():
            require(isinstance(v, dict), "判读记录无效")
            votes[k] = {
                "percent": review_percent(v.get("percent")),
                "reason": short(v["reason"], 600),
                "actor": actor.name,
                "time": now(),
            }
    replays = None
    evidence = None
    if learned:
        from ..quality import validation

        sources = validation.support(p)
        evidence = validation.sign(store, s, b, actor, generated, sources, current=verified(s))
        replays = validation.replay(store, s, p, p["checks"]["probes"]["rows"])
    if b.get("render") is True:
        # Only this service-generated sealed deck, never a user-supplied reference.
        visual.render_trusted(store, s["id"], generated)
    from . import correction_checks

    if correction_checks.active(s):
        p["checks"]["probes"].setdefault("business", [])
    report = assessment.score(
        store,
        p,
        alignment="content",
        reviews=votes,
        replays=replays,
        evidence_reviews=evidence,
        artifacts=exports,
        native_review=(scope, review) if review else None,
        document_comparison=comparison,
        **visual_options,
    )
    if learned:
        report["sourceReview"] = sources
    if review:
        report["outputReview"] = review
        gaps = [r["title"] + " · " + r["reason"] for r in p.get("deliveryCoverage", {}).get("gaps", [])]
        if not review["ok"] or gaps:
            report["delivery"]["state"] = "blocked"
            report["delivery"]["blockers"].extend(review["errors"] + gaps)
    variants = composition.suite(p)
    report["variants"] = variants
    for variant in variants:
        if not variant["ok"]:
            report["delivery"]["state"] = "blocked"
            report["delivery"]["blockers"].append(variant["name"] + "未满足交付定义")
    report.update(id=uid("report"), rev=s["rev"], actor=actor.name, time=now())
    report["provenance"] = {d["use"] + "-" + d["id"]: d["sha"] for d in docs.pick(s, docs.SEALED)}
    frozen = {"scopeReceipt": p["scopeReceipt"]} if p.get("scopeReceipt") else {}
    pending_scope = applicability.assess(store, s, actor, b, verified(s), frozen, report)
    delivery, onto = report["delivery"], report["ontology"]
    quality = delivery.get("visualQuality")
    needs_visual = delivery["deliveryMode"] == "autonomous" and quality["score"] is None
    return {
        "id": report["id"],
        "basis": validation_key(s),
        **frozen,
        **({"business": {
            "state": report["business"]["state"],
            "axes": {key: {k: v for k, v in axis.items() if k != "rows"}
                     for key, axis in report["business"]["axes"].items()},
        }} if "business" in report else {}),
        "policy": report["policy"],
        "threshold": report["threshold"],
        "time": report["time"],
        "by": actor.name,
        "scope": scope,
        "definition": definition(s),
        "report": put_json(store, s, report),
        "deck": store.put(s["id"], generated),
        "exports": {fmt: store.put(s["id"], raw) for fmt, raw in exports.items()},
        # Lets a later rerun tell the person which pages differ from the ones they signed.
        **({"rendered": put_json(store, s, view)} if view else {}),
        "materials": [d["id"] for d in docs.pick(s, docs.SEALED)],
        # The frozen submission keeps the choice it was written under. A later reading or signature cannot alter it.
        **({"allowImages": images_allowed(p["agentRun"])} if p.get("agentRun") else {}),
        "delivery": {
            "score": delivery["score"],
            "variants": [
                {k: v[k] for k in ("name", "pages", "passed", "total", "ok", "score")} for v in variants
            ],
            "state": delivery["state"],
            "pages": len(delivery["pages"]),
            "total": delivery["elements"]["total"],
            "passed": delivery["elements"]["passed"],
            "factors": delivery["factors"],
            "deliveryMode": delivery["deliveryMode"],
            "needsVisual": needs_visual,
            "visualState": quality and quality["state"],
            "awaiting": delivery["elements"]["awaiting"] + (comparison["awaiting"] if comparison else 0)
                        + int(needs_visual and bool(quality["images"])) + pending_scope,
            **({"referenceFormat": comparison["format"]} if comparison else {}),
            **({"unreviewed": sum("review" not in v for v in sources.values())} if learned else {}),
        },
        "ontology": {
            "score": onto["score"],
            "capability": onto["capability"],
            "state": onto["state"],
            "total": onto["total"],
            "passed": onto["passed"],
            "coverage": onto["coverage"],
        },
        "passed": delivery["state"] == "pass" and onto["state"] == "pass",
    }


def passed_attempt(t):
    return bool(
        t
        and wiki_review.can_grade(t.get("agentRun", {}))
        and all(c["passed"] for c in t["checks"])
        and all(c["passed"] for c in t["replays"].values())
        and all(v["ok"] for v in t.get("presentations", []))
    )


def replay_ok(s):
    return passed_attempt(trial_now(s))


def closure_blocker(s, issue):
    if amending(issue):
        return "先复核预期更正"
    if issue["status"] == "closed" or not issue_ok(s, issue):
        return "原案例尚未通过回放，或退回意见缺少处理说明"
    if issue["origin"] == "trial":
        if not replay_ok(s):
            return "还有防错检查没有通过，先核对原因"
        if not any(s["changes"][c]["status"] == "merge" for c in issue.get("changes", [])) and not issue.get("response"):
            return "请将问题关联到已合入的变更，或补充处理说明"
    return ""


def issue_ok(s, issue):
    if issue["origin"] == "trial":
        t = trial_now(s)
        return bool(t and t["replays"].get(issue["id"], {}).get("passed"))
    return bool(issue.get("response"))


def _project(store, payload, b, actor):
    files_in = b.get("inputs")
    require(not b.get("catalogDigest") or (payload.get("runtime") and payload.get("ontologyLock")),
            "只有已发布的独立 Agent 可使用共享目录")
    require(isinstance(files_in, list) and files_in, "请选择新项目的输入资料")
    return generate(
        store,
        payload,
        b.get("scope"),
        docs.project_inputs(files_in, portable=bool(payload.get("runtime"))),
        actor,
        short(b.get("name"), 96),
        instructions={
            "request": b.get("request", ""),
            "format": b.get("formats", []),
            "style": b.get("style"),
            "allowImages": b.get("allowImages") is True,
            "catalogDigest": b.get("catalogDigest"),
        },
    )


def release_project(store, payload, b, actor):
    require(payload.get("ontologyLock"), "旧版 Agent 没有本体锁，请完成新版本的评审与发布")
    p = _project(store, payload, b, actor)
    p["selection"]["releaseHash"] = fingerprint(payload)
    return p


def trial_project(store, payload, b, actor):
    """Make an isolated developer copy. No edition, published ontology, or approval is created."""
    from ..workspace import agent_host, center, providers

    actor.check("developer")
    require((store.root / ".builder-lab").is_file() and payload.get("lab")
            and payload.get("runtime") and not payload.get("ontologyLock")
            and providers.trial_allowed(payload["team"]), "未授权在演练工作区试用此草稿")
    p = _project(store, payload, b, actor)
    spec = agent_host.bundle(payload, p)
    pin = p["selection"]
    require(spec["status"] == "trial" and spec["digest"] == pin["agentDigest"], "试做版本已变化")
    p["trialDefinition"] = put_json(store, p, spec)
    pin.update(trialRev=b["rev"], trialOntology=pin.pop("ontology"))
    pin["trialBasis"] = center.trial_basis(p)
    p["announcement"] = "演练工作稿 · 未发布。仅供开发者核对，不能作为独立验收或发布依据。"
    return p
