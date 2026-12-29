"""Two scores, independent contracts, visible denominators, blockers and blind spots."""

from __future__ import annotations

from copy import deepcopy

from ..agent.artifacts import fidelity
from ..agent.separation import equivalent, input_signature
from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from ..workspace import applications, deck, files, model
from ..workspace.store import encode, short
from . import business, capability, composition, element_review, layers, page_review, policy, rubric, visual, visual_quality
from .policy import GROUPS, THRESHOLD, describe, review_percent

VERSION = "ko-quality/3"


def install(store, s, doc):
    role = doc["role"]
    spec = {"ref": doc["ref"], "sha": doc["sha"], "name": doc["name"]}
    if role == "rubric":
        spec["rows"] = rubric.parse_rows(files.read(store, s, doc["ref"]))
    elif role == "probes":
        if doc["ext"] == ".xlsx":
            from .probes import probe_from_sheet

            spec["rows"] = rubric.parse_probes(
                encode(probe_from_sheet(s, files.read(store, s, doc["ref"]))).encode()
            )
        else:
            spec["rows"] = rubric.parse_probes(store.blob(s["id"], doc["sha"]))
        independent = [r for r in spec["rows"] if r["kind"] == "business"]
        if independent:
            spec["business"] = independent
            spec["rows"] = [r for r in spec["rows"] if r["kind"] != "business"]
    elif role in ("gold", "submission"):
        spec["pages"] = len(fidelity.extract(store.blob(s["id"], doc["sha"])))
    else:
        raise ValueError("验收文件类型不符")
    s["checks"][role] = spec


def seed(store, s, samples):
    """Explicitly labeled self-regression reference, never an independent customer oracle."""
    rows = samples["rubric"]
    for name, role, raw in [
        ("合成要素表.xlsx", "rubric", rubric.workbook(rows)),
        ("独立能力用例.json", "probes", encode(samples["probes"]).encode()),
        ("初始版式基线.pptx", "gold", deck.powerpoint(s)),
    ]:
        install(store, s, files.register(store, s, name, raw, role))
    s["baseline"]["synthetic"] = s["checks"]["gold"]["sha"]


def summary(rows):
    total = sum(r["weight"] for r in rows)
    failures = [r for r in rows if r["pass"] is False]
    pending = [r for r in rows if r["pass"] is None]

    def loss_of(r):
        if r["pass"] is not False:
            return 0
        partial = r.get("review", {}).get("percent", 0) if r.get("op") == "judge" else 0
        return r["weight"] * (1 - partial / 100)

    loss = sum(loss_of(r) for r in failures)
    remaining = sum(r["weight"] for r in pending)
    for r in rows:
        r["deduction"] = None if r["pass"] is None else round(100 * loss_of(r) / total, 3) if total else 0
    high = round(max(0, 100 * (1 - loss / total)), 2) if total else None
    return {
        "score": high if not pending else None,
        "range": [round(max(0, 100 * (1 - (loss + remaining) / total)), 2), high] if pending else None,
        "awaiting": len(pending),
        "passed": len(rows) - len(failures) - len(pending),
        "total": len(rows),
        "critical": [r["label"] for r in failures if r["critical"]],
        "rows": rows,
    }


def _guard_match(store, s, gold):
    """A sealed answer can be a valid reference. A historical example cannot."""
    guards = s.get("deliveryGuards")
    if not gold or not guards:
        return None
    signature = {"sha": gold["sha"], **input_signature(files.read(store, s, gold["ref"]))}
    purposes = {g.get("purpose", "unknown") for g in guards if equivalent(g, signature)}
    # Old portable definitions carry hashes only. Never infer that an
    # unclassified match has been withheld from learning.
    return next((k for k in ("study", "unknown", "sealed") if k in purposes), None)


def dimensions(delivery, threshold=THRESHOLD, *, execution=None, capability_card=None):
    """Include diagnostic measures without adding extra votes or inferring business success."""
    result = []

    def add(key, label, score, detail, state=None):
        if state is None:
            state = "unmeasured" if score is None else "pass" if score >= threshold else "failed"
        name = {"unmeasured": "未测", "review": "待核", "failed": "未通过", "pass": "达标",
                "diagnostic": "仅参考"}[state]
        result.append({"key": key, "label": label, "state": state, "status": name, "score": score, "detail": detail})

    elements = delivery["elements"]
    detail = (f"通过 {elements['passed']} / {elements['total']} 项，待判读 {elements['awaiting']} 项"
              if elements["total"] else "缺少独立验收要素表")
    if delivery.get("quantityReview"):
        detail += "，存在数字与对象对应关系变化"
    failed = elements["critical"] or "elements" in delivery["below"]
    waiting = elements["awaiting"] or delivery.get("quantityReview")
    add("elements", "业务要素与数值", elements["score"], detail,
        "failed" if failed else "review" if waiting and elements["total"] else None)
    cases = (capability_card or {}).get("decisions", {})
    counts = (execution or {}).get("counts", {})
    status = None
    if cases.get("required"):
        detail = f"独立用例通过 {cases['passed']} / {cases['required']} 项"
        if cases["covered"] < cases["required"]:
            status = "review"
    else:
        detail = "缺少独立决策行为用例"
    if counts.get("pending"):
        detail += f"，本稿另有 {counts['pending']} 项决策待核"
        status = "review"
    if cases.get("accuracy") is not None and cases["accuracy"] < threshold:
        status = "failed"
    add("decisions", "决策合理性", cases.get("accuracy"), detail, status)
    evidence = delivery["evidence"]
    missing = sum(not r["pass"] and r["actual"] == "unbound" for r in evidence["rows"])
    pending = evidence["total"] - evidence["passed"] - missing
    add("evidence", "依据可信度", evidence["score"],
        f"通过 {evidence['passed']} / {evidence['total']} 项，待核 {pending} 项，缺依据 {missing} 项"
        if evidence["total"] else "缺少可确认的来源记录",
        "failed" if missing else "review" if pending else None)
    if quality := delivery.get("visualQuality"):
        add("visual", "视觉质量", quality["score"], quality["note"], quality["state"])
    mode = delivery["deliveryMode"]
    score = delivery["factors"]["fidelity"]
    detail, status = "按交付约定核对", None
    if mode == "autonomous":
        if score is not None:
            detail, status = "差异仅供排查，不参与自主出稿评分", "diagnostic"
        else:
            detail = "未提供参考稿，自主出稿可单独检查视觉质量"
    elif mode == "template":
        # A high mean cannot clear a missing page or an unresolved comparison.
        pages = delivery["pages"]
        missing = sum(not row["actual"] for row in pages)
        if score is None:
            detail = "缺少指定模板的独立参考稿"
        elif missing:
            detail, status = f"缺少与原稿对应的 {missing} 页", "failed"
        elif any(row.get("semantic") == "different" for row in pages):
            detail, status = "存在页面语义差异，请核对原稿", "failed"
        elif any(row.get("semantic") == "review" for row in pages):
            detail, status = "页面判读不确定，请核对原稿", "review"
        elif delivery["alignment"] == "index":
            detail, status = "按页码对齐仅供诊断，请按内容重新核对", "diagnostic"
    add("fidelity", {"definition": "编排与样式", "document": "文件对照"}.get(mode, "原稿还原度"), score,
        detail, status)
    return result


def delivery_score(store, s, data, raw, *, trusted, submission=None, alignment="content",
                   threshold=THRESHOLD, reviews=None, evidence_reviews=None, document_comparison=None,
                   multimodal=False, delivery_mode=None, visual_profile="general", visual_goal="",
                   run_visual=False, frozen_visual=None, visual_review=None, visual_pid=None, image_store=None,
                   image_host=None):
    """Measure only the submitted bytes and their associated, verified trace."""
    require(type(threshold) in (int, float) and 0 < threshold <= 100, "验收阈值应在 0 到 100 之间")
    checks = s["checks"]
    pages = deepcopy(fidelity.extract(raw))
    traces = data["trace"] if trusted else {}
    for p in pages:
        for row in p["items"]:
            if row["id"] in traces:
                row["label"] = traces[row["id"]]["label"]
    rules = checks.get("rubric", {}).get("rows", [])
    checked = rubric.test_elements(rules, pages, traces)
    for result in checked:
        # The only supported override is a rubric item explicitly delegated to human review.
        if result["op"] != "judge" or result["pass"] is not None:
            continue
        vote = (reviews or {}).get(str(result["row"]))
        if vote is not None:
            require(isinstance(vote, dict), "判读记录无效")
            passed = review_percent(vote.get("percent")) == 100
            result.update(
                review=vote, note=vote["reason"], why="" if passed else vote["reason"]
            )
            result["pass"] = passed
    elements = summary(checked)
    # These summaries refer to existing scored rows, not new sources of points.
    scenes = {}
    for i, item in enumerate(elements["rows"]):
        if not item.get("group"):
            continue
        group = scenes.setdefault(
            item["group"],
            {
                "name": item["group"],
                "candidates": item["candidates"],
                "rows": [],
                "anchors": [],
                "passed": 0,
            },
        )
        group["rows"].append(i)
        group["passed"] += int(item["pass"] is True)
        if item["op"] == "anchor":
            group["anchors"].append(item["expected"])
    elements["scenes"] = list(scenes.values())
    require(alignment in ("content", "index", "definition"), "请选择核对方式")
    mode = policy.mode_for(delivery_mode, alignment, bool(document_comparison))
    independent = mode == "autonomous"
    by_definition = alignment == "definition"
    require(
        not by_definition or (trusted and s.get("presentation")),
        "按交付定义评测需要与当前项目和版式绑定的工作稿",
    )
    gold = None if by_definition else checks.get("gold")
    reference = fidelity.extract(store.blob(s["id"], gold["sha"])) if gold else []
    comparison = fidelity.compare(reference, pages, alignment) if gold else []
    image_store, visual_pid = image_store or store, visual_pid or s["id"]
    rendering = visual.enrich(image_store, visual_pid, comparison, gold and gold["sha"], digest(raw))
    quality = None
    if not document_comparison:
        quality = visual_quality.inspect(
            image_store, visual_pid, raw, pages=pages, data=data if trusted else None,
            profile=visual_profile, goal=visual_goal, run=run_visual, frozen=frozen_visual,
            review=visual_review, threshold=threshold, image_host=image_host,
        )
    if multimodal:
        require(gold and rendering["combined"], "多模态评测需要参考稿和两侧实际渲染的页面")
    if gold:
        options = {}
        if image_host:
            from . import vision_model

            options = vision_model.host_options(image_host)
        rendering.update(page_review.review_pairs(image_store, visual_pid, comparison, reference, pages,
                                                  run=multimodal, **options))
    layout = composition.inspect(s, data, raw, pages) if trusted and s.get("presentation") else None
    if by_definition:
        comparison = [
            {
                "gold": {"id": r["id"], "number": r["number"], "title": r["title"]} if r["id"] else None,
                "actual": fidelity._summary(pages[i]) if i < len(pages) else None,
                "score": r["score"],
                "match": "definition",
                "why": r["why"],
                "checks": r["checks"],
            }
            for i, r in enumerate(layout["rows"])
        ]
    fidelity_score = round(sum(r["score"] for r in comparison) / len(comparison), 2) if comparison else None
    if document_comparison:
        require(not gold and not submission and trusted and s.get("growthRun") and not by_definition,
                "文档对照仅适用于从零学习的独立验收")
        fidelity_score = document_comparison["score"]
    # Denominator counts business content, not blank shapes or section labels.
    business = [r for r in traces.values() if r["status"] != "template"]
    signed = evidence_reviews or {}
    require(
        not signed or (trusted and s.get("growthRun") and not submission and signed.keys() <= traces.keys()),
        "复核必须对应当前受测工作稿",
    )
    evidence = summary(
        [
            dict(
                label=r["label"],
                token=r["id"],
                weight=1,
                critical=False,
                pageNumber=r["page"],
                actual=r["status"],
                expected="linked",
                **{
                    "pass": r["status"] == "linked" or r["id"] in signed,
                    **({"review": signed[r["id"]]} if r["id"] in signed else {}),
                    "why": ""
                    if r["status"] == "linked" or r["id"] in signed
                    else {
                        "edited": "含人工或模型修改，需核实可采信来源。",
                        "pending": "至少一项上游输入或决策待核。",
                        "unbound": "缺少原始依据。",
                    }[r["status"]],
                },
            )
            for r in business
        ]
    )
    factors = {"elements": elements["score"], "fidelity": fidelity_score, "evidence": evidence["score"]}
    weights = policy.weights(mode)
    if independent:
        factors["visual"] = quality["score"]
    used = sum(w for k, w in weights.items() if factors[k] is not None)
    total = (
        round(sum(w * factors[k] for k, w in weights.items() if factors[k] is not None) / used, 2) if used else None
    )
    blockers = list(elements["critical"])
    if layout:
        blockers.extend(layout["blockers"])
    if trusted:
        for hit in elements["rows"]:
            trace = traces.get(hit.get("token"), {})
            if (
                hit["critical"]
                and hit["pass"]
                and hit["op"] != "pending"
                and trace.get("status") in ("edited", "pending", "unbound")
                and not (trace.get("status") == "edited" and hit.get("token") in signed)
            ):
                blockers.append(hit["label"] + "的依据尚待复核")
        blockers.extend(
            f"第 {p['number']} 页的 {it['label']} 文本溢出"
            for p in data["pages"]
            for it in p["items"]
            if it.get("overflow")
        )
    differences, quantity_review = [], []
    if any(not r["actual"] for r in comparison):
        if independent:
            differences.append("原稿有未配对页，请按验收要素核查内容覆盖。")
        else:
            blockers.append("存在缺失的参考页")
    for row in comparison:
        if independent and any(c["kind"] == "quantity" for c in row.get("localChecks", [])):
            # The same set of numbers in the same layout can hide swapped labels.
            # Keep this as an unresolved business check, independent of the layout score.
            number = row["actual"]["number"]
            quantity_review.append(number)
            differences.append(f"第 {number} 页数字总量相同，但对应文字或行发生变化，请逐项核实数量归属。")
        elif row.get("semantic") in ("different", "review"):
            differences.append(f"第 {row['actual']['number']} 页有语义差异或判读不确定，需核对原件")
    if not independent:
        blockers.extend(differences)
    index_only = bool(gold and alignment == "index")
    if index_only:
        differences.append("按页码对齐仅供诊断，请按内容重新核对后验收。")
    # A score is a measurement; a verdict also needs coverage and critical checks.
    substandard = [key for key in weights if factors[key] is not None and factors[key] < threshold]
    overlap = bool(
        gold
        and any(
            d["role"] in ("history", "input", "reference") and d["sha"] == gold["sha"]
            for d in s["docs"].values()
        )
    )
    if gold and gold["sha"] in s.get("styleSources", []):
        overlap = True
    if layout and gold:
        rc = layout["receipt"]
        overlap = overlap or gold["sha"] in (
            rc["style"].get("sha"),
            rc.get("orderSource"),
            rc.get("templateSource"),
        )
    guard_match = _guard_match(store, s, gold)
    overlap = overlap or guard_match == "study"
    uncertain = guard_match == "unknown" and not overlap
    if blockers:
        state = "blocked"
    elif used < 100 or overlap or uncertain or index_only:
        state = "incomplete"
    elif substandard:
        state = "failed"
    elif quantity_review:
        state = "incomplete"
    else:
        state = "pass"
    return {
        **({"composition": layout} if layout else {}),
        "score": total,
        "coverage": used,
        "factors": factors,
        "weights": weights,
        "deliveryMode": mode,
        "referenceNotes": differences,
        "quantityReview": quantity_review,
        **({"visualQuality": quality} if quality else {}),
        "state": state,
        "blockers": blockers,
        "elements": elements,
        "trainingOverlap": overlap,
        "referenceGuard": guard_match,
        "referenceCaution": (
            "参照与学习、模板或业务输入资料重合，只计回归观察，需另备独立对照。"
            if overlap else
            "参照匹配旧版资料摘要，无法区分学习与封存用途，独立性待核。"
            if uncertain else ""
        ),
        "below": substandard,
        "rendering": rendering,
        "trusted": trusted,
        "evidence": evidence,
        "alignment": "document" if document_comparison else alignment,
        **({"documentComparison": document_comparison} if document_comparison else {}),
        "pages": comparison,
        "regression": bool(gold and gold["sha"] == s["baseline"].get("synthetic")),
    }, pages, traces


def business_score(data, pages, checks, delivery, *, trusted, artifacts=None):
    result = business.from_delivery(data, pages, checks, trusted=trusted, artifacts=artifacts)
    if not result["passed"]:
        delivery["state"] = "blocked"
        for axis in result["axes"].values():
            if axis["state"] != "pass":
                delivery["blockers"].append(axis["label"] + ("未通过" if axis["failed"] else "缺少判据或可核实的观测"))
    return result


def score(
    store,
    s,
    *,
    submission=None,
    alignment="content",
    threshold=THRESHOLD,
    reviews=None,
    replays=None,
    evidence_reviews=None,
    document_comparison=None,
    probe_schema=2,
    artifacts=None,
    native_review=None,
    multimodal=False,
    delivery_mode=None,
    visual_profile="general",
    visual_goal="",
    run_visual=False,
    frozen_visual=None,
    visual_review=None,
    visual_pid=None,
    image_host=None,
):
    """Use v2 in Studio. Offline SDK callers can replay a frozen v1 acceptance contract."""
    require(type(probe_schema) is int and probe_schema in (1, 2), "不支持的本体验收格式")
    require(type(threshold) in (int, float) and 0 < threshold <= 100, "验收阈值应在 0 到 100 之间")
    checks = s["checks"]
    data = model.resolve(s)
    if submission:
        doc = s["docs"].get(submission)
        require(doc is not None and doc["role"] == "submission", "只能评测已登记的待评文件")
        raw = store.blob(s["id"], doc["sha"])
        target = doc["name"]
    else:
        raw = deck.powerpoint(s, data)
        target = "当前工作稿"
    # Matching text or foreign IDs do not prove provenance.
    trusted = not submission or digest(raw) == digest(deck.powerpoint(s, data))
    delivery, pages, traces = delivery_score(store, s, data, raw, trusted=trusted, submission=submission,
                              alignment=alignment, threshold=threshold, reviews=reviews,
                              evidence_reviews=evidence_reviews, document_comparison=document_comparison,
                              multimodal=multimodal, delivery_mode=delivery_mode,
                              visual_profile=visual_profile, visual_goal=visual_goal, run_visual=run_visual,
                              frozen_visual=frozen_visual, visual_review=visual_review, visual_pid=visual_pid,
                              image_host=image_host)
    by_definition = alignment == "definition"
    layout = delivery.get("composition")
    rendering, elements = delivery["rendering"], delivery["elements"]
    signed = evidence_reviews or {}
    probes = checks.get("probes", {}).get("rows", [])
    graph = model.reference_views(s)[0]
    onto = ontology_report(s, probes, threshold, graph=graph, replays=replays, probe_schema=probe_schema)
    # Labels are presentation metadata. Never mix them with raw comparative scores.
    readings = {str(i): label for i, row in enumerate(onto["rows"]) if (label := _describe_probe(graph, row))}
    diagnosis = differential(s, data, elements["rows"], onto, trusted)
    contract = {k: v["sha"] for k, v in checks.items() if k in ("rubric", "probes", "gold")}
    app = applications.for_state(s)
    pin = app.pin() if app else None
    if by_definition:
        contract.pop("gold", None)
    if layout:
        rc = layout["receipt"]
        contract["delivery"] = fingerprint(
            [rc["definitionHash"], rc["variant"], rc["order"], rc["layout"], rc["style"]]
        )
    if document_comparison:
        contract["gold"] = document_comparison["reference"]
        contract["documentComparison"] = fingerprint(document_comparison)
    if replays is not None:
        contract["methodReplay"] = fingerprint(replays)
    if signed:
        contract["sourceReview"] = fingerprint(signed)
    checked = {}
    if "business" in checks.get("probes", {}):
        require(not artifacts or (not submission and artifacts.get("pptx", raw) == raw), "成品与当前送验稿不一致")
        result = business_score(data, pages, checks["probes"]["business"], delivery, trusted=trusted,
                                artifacts=artifacts or {"pptx": raw})
        contract["business"] = fingerprint([business.VERSION, result["checks"], result["observations"], result["files"]])
        checked["business"] = result
    mode = delivery["deliveryMode"]
    parameters = describe(threshold, mode)
    if quality := delivery.get("visualQuality"):
        parameters["visualTask"] = quality["task"]
        parameters["visualVersion"] = quality["schema"]
    basis = fingerprint([VERSION, capability.VERSION, contract, parameters, alignment, rendering, pin])
    report = {
        **checked,
        "application": pin,
        "engine": VERSION,
        "probeSchema": probe_schema,
        "basis": basis,
        "target": target,
        "targetRef": submission,
        "fileDigest": digest(raw),
        "selection": s["selection"],
        "ontologyDigest": fingerprint([model.reference_modules(s), s["methods"]]),
        "threshold": threshold,
        "policy": parameters,
        "sources": contract,
        "demo": s["demo"],
        "ontology": onto,
        **({"probeReadings": readings} if readings else {}),
        "diagnosis": diagnosis,
        "delivery": delivery,
    }

    if trusted and s.get("agentRun"):
        report["layerReview"] = layers.project(
            s, facts=data["facts"], comparison=report.get("business"),
            submitted={fmt: digest(file) for fmt, file in (artifacts or {"pptx": raw}).items()},
        )
        objects, agent = model.definition_views(s)
        report["execution"] = element_review.report(
            {**objects, "decisions": agent["decisions"]}, data,
            run=s["agentRun"]["id"], scope=s["agentRun"].get("scope", "")
        )
    elif trusted and (native_review or report.get("business")):
        # Existing projects may only have a traced draft and field checks. Keep
        # those check locations without implying a portable run or full audit.
        scope, audit = native_review or (s.get("name", target), {})
        report["layerReview"] = layers.assessment(
            scope, s.get("deliveryPlan") or {}, data, artifacts or {"pptx": raw}, audit, report.get("business"),
        )
    delivery["dimensions"] = dimensions(delivery, threshold, execution=report.get("execution"),
                                        capability_card=onto.get("capability"))
    if app and app.delivery.evaluate:
        # No files, credentials, history, reference answers or mutable base scores cross this boundary.
        graph, agent = model.definition_views(s)
        context = {
            "pages": pages,
            "trusted": trusted,
            "trace": traces,
            "graph": graph,
            "agent": agent,
            "facts": data["facts"] if trusted else {},
        }
        _extra_checks(report, app.delivery.evaluate(deepcopy(context)))
    return report


def _extra_checks(report, checks):
    """Additional restrictions never turn a failed or incomplete built-in verdict into a pass."""
    require(isinstance(checks, (list, tuple)) and len(checks) <= 200, "应用评测须返回检查项列表")
    results = []
    for item in checks:
        require(
            isinstance(item, applications.Check)
            and item.track in ("delivery", "ontology")
            and (item.passed is None or type(item.passed) is bool),
            "应用评测判定无效",
        )
        name, reason = short(item.label, 140), short(item.reason, 1500)
        results.append({"label": name, "track": item.track, "pass": item.passed, "reason": reason})
        track = report[item.track]
        if item.passed is False:
            track["blockers" if item.track == "delivery" else "critical"].append(name + " · " + reason)
            track["state"] = "blocked"
        elif item.passed is None and track["state"] == "pass":
            track["state"] = "incomplete"
    report["applicationChecks"] = results


def contrast_pairs(tests):
    """Compare matched cases with one changed field and the same declared output."""
    pairs = []
    signatures = [{k: fingerprint(v) for k, v in r["input"].items()} for _, r in tests]
    expected = [fingerprint(r["expected"]) for _, r in tests]
    for j, (right, b) in enumerate(tests):
        for i, (left, a) in enumerate(tests[:j]):
            if (
                a["result"] != b["result"]
                or a["input"].keys() != b["input"].keys()
                or expected[i] == expected[j]
            ):
                continue
            delta = [k for k in signatures[i] if signatures[i][k] != signatures[j][k]]
            if len(delta) != 1:
                continue
            pairs.append(
                {
                    "a": left,
                    "b": right,
                    "key": delta[0],
                    "result": a["result"],
                    "pass": a["pass"] and b["pass"],
                }
            )
            if len(pairs) >= 100:
                return pairs
    return pairs


def _describe_probe(graph, row):
    """Freeze human-readable labels with the result. Machine IDs stay in the raw report."""
    objects = graph["objects"]

    def label(key):
        return (objects.get(key) or {}).get("label") or key

    kind = row["kind"]
    if kind == "field":
        actual = row["actual"] or {}
        if not isinstance(actual, dict) or not isinstance(row["expected"], dict):
            return
        name = actual.get("label") or row["field"]
        title = str(label(row.get("object"))) + " · " + name

        def describe(spec):
            parts = []
            if typ := spec.get("type"):
                parts.append(
                    {"integer": "整数", "string": "文本", "boolean": "是或否", "number": "数值"}.get(typ, typ)
                )
            if spec.get("unit"):
                parts.append("单位为" + str(spec["unit"]))
            if "required" in spec:
                parts.append("必填" if spec.get("required") else "选填")
            return "、".join(parts)

        return {
            "expected": title
            + "（"
            + (describe(row["expected"].get(row["field"], {})) or "存在该属性")
            + "）",
            "actual": (name + " · " + (describe(actual) or "存在该属性")) if actual else "未找到属性",
        }
    elif kind == "link":
        role = {"input": "输入", "output": "输出", "dependsOn": "依赖"}.get(row["role"], row["role"])
        expected = f"{label(row['start'])} → {label(row['end'])}（{role}）"
        return {"expected": expected, "actual": expected if row["pass"] else row["actual"]}
    elif kind == "question":
        return {
            "expected": label(row["expected"]),
            "actual": label(row["actual"]) if isinstance(row["actual"], str) else "缺少关联对象",
        }


def ontology_report(s, probes, threshold, *, graph=None, replays=None, probe_schema=2):
    if graph is None:
        graph = model.reference_views(s)[0]
    rows = rubric.run_probes(s, probes, replays=replays, probe_schema=probe_schema)
    report = summary(rows)
    coverage = []
    for name, weight, kinds in GROUPS:
        matched = [r for r in rows if r["kind"] in kinds]
        points = summary(matched)
        for r in matched:
            r["family"] = name
        coverage.append(
            {
                "name": name,
                "weight": weight,
                "count": len(matched),
                "passed": points["passed"],
                "score": points["score"],
            }
        )
    measured = sum(v["weight"] for v in coverage if v["count"])
    report["score"] = (
        round(sum(v["weight"] * v["score"] for v in coverage if v["count"]) / measured, 2)
        if measured
        else None
    )
    for r in rows:
        group = next(g for g in coverage if g["name"] == r["family"])
        r["deduction"] = round(r["deduction"] * group["weight"] / measured, 3)
    decisions = []
    for key, obj in graph["objects"].items():
        if obj.get("role") != "decision":
            continue
        tests = [(i, r) for i, r in enumerate(rows) if r["kind"] == "behavior" and r["object"] == key]
        decisions.append(
            {
                "id": key,
                "name": obj.get("label", key),
                "count": len(tests),
                "passed": sum(t["pass"] for _, t in tests),
                "pairs": contrast_pairs(tests),
                "outcomes": len({fingerprint(t["expected"]) for _, t in tests}),
            }
        )
    gaps = [v["name"] + "缺少独立用例" for v in coverage if not v["count"]]
    gaps.extend(v["name"] + "未做决策回放" for v in decisions if not v["count"])
    gaps.extend(v["name"] + "缺少只改变一项输入的对照" for v in decisions if v["count"] and not v["pairs"])
    below = [v["name"] for v in coverage if v["score"] is not None and v["score"] < threshold]
    diagnostics = rubric.diagnostics(s, probe_schema=probe_schema)
    report.update(
        capability=capability.independent(rows, graph),
        coverage=coverage,
        decisions=decisions,
        missing=gaps,
        measured=measured,
        diagnostics=diagnostics,
        below=below,
        state=(
            "blocked"
            if report["critical"]
            else "incomplete"
            if gaps or not measured
            else "failed"
            if below
            else "pass"
        ),
    )
    return report


def differential(s, data, elements, onto, trusted):
    """Give a falsifiable direction for inspection, never infer the model's hidden reasoning."""
    out = []
    graph = model.reference_views(s)[0]
    for rule in elements:
        if rule["pass"] is not False:
            continue
        token = rule.get("token")
        trace = data["trace"].get(token) if trusted else None
        visited = trace["path"] if trace else []
        decisions = list(
            dict.fromkeys(
                data["facts"][k].get("object")
                for k in visited
                if graph["objects"].get(data["facts"][k].get("object"), {}).get("role") == "decision"
            )
        )
        explicit = rule.get("object")
        if explicit and explicit not in decisions:
            decisions.append(explicit)
        tests = [
            row
            for row in onto["rows"]
            if decisions and any(row.get(k) in decisions for k in ("object", "decision", "start", "end"))
        ]
        if rule.get("review"):
            group, why = "review", "开发者按要素表判读。" + rule["review"]["reason"]
        elif not trusted:
            group, why = "unknown", "外部文稿未与本次导出绑定。仅能核对交付差异。"
        elif explicit and explicit not in graph["objects"]:
            group, why = "schema", "专家标记的对象在当前项目选版中不存在。"
        elif any(not r["pass"] and r["kind"] != "behavior" for r in tests):
            group, why = "schema", "相关定义或接口检查失败。先验证版本、依赖或映射。"
        elif rule.get("group") and (len(rule["candidates"]) != 1 or rule["elsewhere"]):
            group, why = "output", "场景「" + rule["group"] + "」未能完整呈现在同一页。" + rule["why"]
        elif not trace:
            group, why = "output", "没有定位到唯一页面要素。先复核页码、要素代号和页面是否缺失。"
        elif any(data["facts"][k].get("pending") for k in visited):
            group, why = "input", "上游存在未决信息，核实空值、冲突或缺少的授权。"
        elif trace["status"] in ("edited", "unbound"):
            group, why = "source", "该路径含改写或缺少凭据。先比对输入和手工修订。"
        elif any(not r["pass"] for r in tests):
            group, why = "behavior", "定义可查，但相关独立用例失败。复核取舍与实现。"
        elif any(r["kind"] == "behavior" for r in tests):
            group, why = "projection", "已测条件通过。本次项目口径、数据绑定和页面表达仍需逐一复核。"
        else:
            group, why = "unknown", "缺少能区分原因的决策测试，补充独立对照后再定位。"
        out.append(
            {
                "label": rule["label"],
                "row": rule["row"],
                "group": group,
                "why": why,
                "objects": decisions,
                "token": token,
                "tests": [t["label"] for t in tests],
                "failed": [t["label"] for t in tests if not t["pass"]],
            }
        )
    return out
