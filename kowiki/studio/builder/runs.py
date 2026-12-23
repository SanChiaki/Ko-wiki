"""Trial, incident replay, sealed acceptance and real project creation share one generator."""

from __future__ import annotations

import json
from copy import deepcopy

from ...ontology import require
from ...sources import fingerprint
from .. import (
    applications,
    assessment,
    bindings,
    composition,
    deck,
    files,
    model,
    publication,
    rubric,
)
from ..store import encode, now, short, uid
from . import definitions as defs
from . import materials as docs
from . import study

CAUSES = {
    "data": "取数与单位",
    "ontology": "对象类型与链接类型",
    "method": "函数逻辑",
    "function": "函数实现",
    "tool": "工具与接口",
    "delivery": "交付页与措辞",
    "test": "验收口径",
}


def definition(s):
    keys = ("id", "version", "contract", "connector", "items", "componentHash")
    values = [s.get(k) for k in keys]
    if s.get("capabilityPins"):
        values.append(s["capabilityPins"])
    if s.get("delivery"):
        values.append(s["delivery"])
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


def full_key(s):
    accepted = [
        (i["id"], a) for i in s["issues"].values() for a in i.get("amendments", []) if a["status"] == "accept"
    ]
    return fingerprint([authoring(s), [d["id"] for d in docs.pick(s, {"trial"})], accepted])


def trial_now(s):
    if s["attempts"] and s["attempts"][-1]["basis"] == full_key(s):
        return s["attempts"][-1]
    return None


def validation_key(s):
    return fingerprint([full_key(s), s.get("proof"), [d["id"] for d in docs.pick(s, docs.SEALED)]])


def verified(s):
    report = s.get("validation")
    return report if report and report["basis"] == validation_key(s) else None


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
    if s.get("mode") == "grow":
        payload.update(
            mode="grow", learned=deepcopy(s["learned"]), simulationOnly=s.get("simulationOnly", False)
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
    return [(d["name"], store.blob(s["id"], d["sha"])) for d in src]


def generate(store, definition, scope, files_in, actor, name=None, *, sealed_id=None):
    """The execution boundary accepts only a frozen definition and this run's user inputs."""
    scope = short(scope, 120)
    p = defs.assemble(
        store, definition, sealed_id or uid("project"), name or definition["name"] + " · " + scope[:28]
    )
    if definition.get("mode") == "grow":
        from ..growth.bridge import generate as write

        return write(store, definition, p, files_in, scope)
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


def output(attempt, variant=None):
    if not variant:
        return attempt
    require(isinstance(variant, str) and variant in attempt.get("outputs", {}), "试做记录中没有这个交付版本")
    return attempt["outputs"][variant]


def trial(store, s, b, actor):
    inputs = docs.pick(s, {"trial"})
    if not inputs and s.get("mode") == "grow":
        history = docs.pick(s, {"pastIn"})
        ids = {d["case"] for d in history}
        selected = b.get("historicalCase") or (next(iter(ids)) if len(ids) == 1 else None)
        require(selected in ids, "请选择一个历史项目，试做会使用这组原始输入")
        inputs = [v for v in history if v["case"] == selected]
    elif s.get("mode") == "grow":
        require(len({v.get("case") for v in inputs}) <= 1, "试做只接受同一项目的一组输入")
    require(inputs, "先选择试做输入表")
    scope = short(b.get("scope"), 120)
    require(not docs.reserved(s, scope), "请换一个未用于验收的试做范围")
    payload = snapshot(s)
    p = generate(store, payload, scope, _inputs(store, s, inputs), actor)
    data = model.resolve(p)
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
        cached[scope, tuple(d["id"] for d in inputs), key] = rendered

    presentations = composition.suite(p, collect)
    if not outputs:
        collect("", p, data, deck.powerpoint(p, data))
    for issue in s["issues"].values():
        if issue["origin"] != "trial":
            continue
        original = next(x for x in s["attempts"] if x["id"] == issue["attempt"])
        selected = issue.get("variant") or current
        key = (original["scope"], tuple(d["id"] for d in original["inputs"]), selected)
        if key not in cached:
            prior = generate(store, payload, key[0], _inputs(store, s, original["inputs"]), actor)
            if selected and selected not in prior.get("delivery", {}).get("variants", {}):
                replays[issue["id"]] = {"actual": None, "passed": False}
                continue
            if selected and selected != current:
                prior = composition.edition(prior, selected)
            cached[key] = model.resolve(prior)
        actual = proof_value(cached[key], issue)
        replays[issue["id"]] = {"actual": actual, "passed": actual == issue["expected"]}
    return {
        "id": uid("trial"),
        "basis": full_key(s),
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
                "caseReview": p["caseReview"],
                **(
                    {"caseIndex": store.put(s["id"], store.blob(p["id"], p["caseIndex"]))}
                    if p.get("caseIndex")
                    else {}
                ),
                "mappingReview": p["mappingReview"],
            }
            if p.get("growthRun")
            else {}
        ),
        **outputs[current],
        "pages": len(data["pages"]),
    }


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


def _facts(p):
    return {k: v["label"] for k, v in model.facts(p).items() if v.get("kind") not in ("input", "note")}


def probe_from_sheet(p, source):
    """Translate reviewer-authored XLSX labels into native engine cases."""
    graph, agent = model.reference_views(p)

    def lookup(mapping, value):
        hits = [key for key, label in mapping.items() if label == value or key == value]
        require(len(hits) == 1, "请在用例中核对名称「" + str(value) + "」，有重名时可用代号")
        return hits[0]

    objs = {k: v.get("label", k) for k, v in graph["objects"].items()}
    qs = {k: v["question"] for k, v in agent["questions"].items()}
    fields = {k: v["label"] for k, v in p["fields"].items()}
    results = _facts(p)
    from ..growth.validation import describe

    given, answers = describe(p)
    if answers:
        fields = {k: v["label"] for k, v in given.items()}
        results = {k: v["label"] for k, v in answers.items()}
    rows = source["tables"]
    cases = []
    for sheet, table in rows.items():
        # Existing assessment workbooks keep their original sheet names.
        if sheet not in ("定义", "决策依赖", "关系", "业务问题", "行为回放"):
            continue
        require(table and len(table[0]) == len(set(table[0])), "请核对能力表的列名")
        for cells in table[1:]:
            if not any(x is not None for x in cells):
                continue
            r = dict(zip(table[0], cells))
            # Accept the SDK v1 column name in previously exported workbooks.
            ref = r.get("决策事项", r.get("对象或决策", r.get("对象")))
            case = {"critical": True, "label": r["用例"], "object": lookup(objs, ref)}
            if sheet == "定义":
                case["kind"] = "object"
                if r.get("属性"):
                    props = graph["objects"][case["object"]]["properties"]
                    case.update(
                        kind="field",
                        field=lookup({k: v.get("label", k) for k, v in props.items()}, r["属性"]),
                    )
                    if r.get("单位"):
                        case["unit"] = r["单位"]
            if sheet in ("决策依赖", "关系"):
                require(r["用途"] in ("输入", "输出"), "依赖用途请填输入或输出")
                case.update(
                    kind="link",
                    start=case["object"],
                    end=lookup(objs, r.get("关联对象或决策", r.get("关联对象"))),
                    role="input" if r["用途"] == "输入" else "output",
                )
            if sheet == "业务问题":
                case.update(kind="question", question=lookup(qs, r["问题"]))
            if sheet == "行为回放":

                def parse(v):
                    return None if v in ("空值", "待核") else v

                inputs = {
                    lookup(fields, key): parse(value)
                    for key, value in r.items()
                    if key not in ("对象", "决策事项", "用例", "结果项", "期望") and value is not None
                }
                require(r.get("期望") is not None, "缺失期望请显式填入待核")
                case.update(
                    kind="behavior",
                    result=lookup(results, r["结果项"]),
                    input=inputs,
                    expected=parse(r["期望"]),
                )
            cases.append(case)
    return rubric.parse_probes(encode(cases))


def probe_template(p):
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from ..growth.validation import describe

    given, answers = describe(p)
    inputs = given if answers else p["fields"]
    result_fields = answers or {k: {"label": v} for k, v in _facts(p).items()}
    labels = [f["label"] for f in inputs.values()]
    headers = [k if labels.count(v["label"]) > 1 else v["label"] for k, v in inputs.items()]
    book = Workbook()
    book.remove(book.active)
    for name, header in [
        ("定义", ["用例", "对象", "属性", "单位"]),
        ("决策依赖", ["用例", "决策事项", "用途", "关联对象或决策"]),
        ("业务问题", ["用例", "对象或决策", "问题"]),
        ("行为回放", ["用例", "决策事项", "结果项", "期望", *headers]),
        ("填写说明", ["内容", "名称", "代号"]),
    ]:
        sheet = book.create_sheet(name)
        sheet.append(header)
        sheet.freeze_panes = "B2"
        for i, c in enumerate(sheet[1], 1):
            c.data_type = "s"
            c.fill = PatternFill("solid", fgColor="204F9C")
            c.font = Font(bold=True, color="FFFFFF")
            sheet.column_dimensions[get_column_letter(i)].width = 34 if i < 4 else 20
    sheet.append(["决策依赖", "决策事项为起点，用途填输入或输出"])
    sheet.append(["回放", "为每个决策提供一组只改一个输入的对照"])
    sheet.append(["回放", "无关留空，刻意缺失填空值，期望未知填待核"])
    if answers:
        sheet.append(
            ["函数回放", "判断状态填写有依据、有条件、待补证或不适用。只填写当前决策可读取的业务输入。"]
        )
    graph, agent = model.definition_views(p)
    for tag, values in (
        ("对象类型", graph["objects"]),
        ("决策事项", agent["decisions"]),
        ("问题", agent["questions"]),
        ("结果", result_fields),
    ):
        for key, value in values.items():
            sheet.append([tag, value.get("label") or value.get("question"), key])
            for c in sheet[sheet.max_row]:
                c.data_type = "s"
    raw = BytesIO()
    book.save(raw)
    return raw.getvalue()


def _sealed_inputs(store, s, scope, actor):
    inputs = docs.pick(s, {"blind"})
    require(not docs.overlap(s, scope), "独立项目不能与学习或试做范围相同")
    require(
        inputs and all(not x.get("case") or x["case"] == scope for x in inputs), "请按一个独立范围登记输入"
    )
    for d in docs.pick(s, {"pastIn", "trial"}) + s["retired"]:
        if d["use"] in ("pastIn", "trial") and d["sheets"]:
            data = docs.read(store, s, d)
            for grid in data["tables"].values():
                for row in grid[1:]:
                    require(
                        not any(docs.normal(x) == docs.normal(scope) for x in row if x is not None),
                        "独立项目编号已出现在历史输入中，请换一个项目",
                    )
    # PPTX core properties and notes embed the project id. Rechecking one sealed
    # submission must resolve to the same exact bytes, including the notes.
    sealed_id = "assessment-" + fingerprint([s["id"], validation_key(s), scope])[:28]
    return generate(store, snapshot(s), scope, _inputs(store, s, inputs), actor, sealed_id=sealed_id)


def validate(store, s, b, actor):
    """Build independently, then attach the sealed references. No author receives raw answers."""
    scope = short(b.get("scope"), 120)
    require(b.get("independent") is True, "请核实此案例未参与学习或试做")
    require({v["use"] for v in docs.pick(s, docs.SEALED)} == set(docs.SEALED), "独立验收的四类资料尚未备齐")
    learned = s.get("mode") == "grow"
    if learned:
        require(b.get("consent") is True, "请允许本次独立输入和回放用例的输入项交由模型处理")
    p = _sealed_inputs(store, s, scope, actor)
    generated = deck.powerpoint(p)
    for d in docs.pick(s, {"rubric", "gold", "probes"}):
        name = d["name"]
        raw = store.blob(s["id"], d["sha"])
        if d["use"] == "probes" and d["ext"] == ".xlsx":
            raw = encode(probe_from_sheet(p, docs.read(store, s, d))).encode()
            name = "本体验收用例.json"
        if d["use"] == "gold":
            require(raw != generated, "不能用当前生成文件作为自己的独立参考")
        assessment.install(store, p, files.register(store, p, name, raw, d["use"]))
    require(any(r["critical"] for r in p["checks"]["rubric"]["rows"]), "请至少指定一项交付关键项")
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
            require(v["percent"] in (0, 50, 100), "请选择判读结论")
            votes[k] = {
                "percent": v["percent"],
                "reason": short(v["reason"], 600),
                "actor": actor.name,
                "time": now(),
            }
    replays = None
    evidence = None
    if learned:
        from ..growth import validation

        sources = validation.support(p)
        evidence = validation.sign(store, s, b, actor, generated, sources)
        replays = validation.replay(store, s, p, p["checks"]["probes"]["rows"])
    report = assessment.score(
        store, p, alignment="content", threshold=85, reviews=votes, replays=replays, evidence_reviews=evidence
    )
    if learned:
        report["sourceReview"] = sources
    variants = composition.suite(p)
    report["variants"] = variants
    for variant in variants:
        if not variant["ok"]:
            report["delivery"]["state"] = "blocked"
            report["delivery"]["blockers"].append(variant["name"] + "未满足交付定义")
    report.update(id=uid("report"), rev=s["rev"], actor=actor.name, time=now())
    report["provenance"] = {d["use"] + "-" + d["id"]: d["sha"] for d in docs.pick(s, docs.SEALED)}
    delivery, onto = report["delivery"], report["ontology"]
    return {
        "id": report["id"],
        "basis": validation_key(s),
        "time": report["time"],
        "by": actor.name,
        "scope": scope,
        "definition": definition(s),
        "report": put_json(store, s, report),
        "deck": store.put(s["id"], generated),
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
            "awaiting": delivery["elements"]["awaiting"],
            **({"unreviewed": sum("review" not in v for v in sources.values())} if learned else {}),
        },
        "ontology": {
            "score": onto["score"],
            "state": onto["state"],
            "total": onto["total"],
            "passed": onto["passed"],
            "coverage": onto["coverage"],
        },
        "passed": delivery["state"] == "pass" and onto["state"] == "pass",
    }


def replay_ok(s):
    t = trial_now(s)
    return bool(
        t
        and all(c["passed"] for c in t["checks"])
        and all(c["passed"] for c in t["replays"].values())
        and all(v["ok"] for v in t.get("presentations", []))
    )


def issue_ok(s, issue):
    if issue["origin"] == "trial":
        t = trial_now(s)
        return bool(t and t["replays"].get(issue["id"], {}).get("passed"))
    return bool(issue.get("response"))


def release_project(store, payload, b, actor):
    require(payload.get("ontologyLock"), "旧版 Agent 没有本体锁，请完成新版本的评审与发布")
    files_in = b.get("inputs")
    require(isinstance(files_in, list) and 1 <= len(files_in) <= 24, "请选择新项目输入表")
    p = generate(
        store,
        payload,
        b.get("scope"),
        [(short(row["name"], 180), docs.raw_bytes(row["data"])) for row in files_in],
        actor,
        short(b.get("name"), 96),
    )
    p["selection"]["releaseHash"] = fingerprint(payload)
    return p
