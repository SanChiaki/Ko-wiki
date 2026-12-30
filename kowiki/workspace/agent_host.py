"""Bind an authorized project to a portable run and persist its unmodified results."""

from __future__ import annotations

import json
from copy import deepcopy

from ..agent import briefing, definition, delivery, dsh, review, wiki_review
from ..agent.runtime import Run
from ..builder import bridge, materials
from ..ontology import require
from ..registry import identifier, write_once
from ..source_catalog import attachments
from ..sources import fingerprint
from ..workspace import providers
from . import catalogs, center, files, knowledge, model
from .store import encode, now, short, uid


def bundle(s, p):
    require(
        s.get("runtime") == definition.FORMAT and s.get("mode") == "grow",
        "该版本使用旧版生成器，请另建草稿切换并重新验收",
    )
    from ..agent.projection import portable_graph

    graph = portable_graph(p)
    prefs = briefing.options(
        {**s["contract"], **s.get("outputPolicy", {})}, sample=s.get("styleReference")
    )
    return definition.seal(
        agent_id=s["id"],
        edition=s["version"],
        name=s["name"],
        goal=s["contract"]["deliver"],
        graph=graph,
        ontology=p["selection"]["ontology"],
        delivery=prefs,
        guards=s.get("inputGuards", []),
        wiki_lock=s.get("wiki"),
        released=bool(
            s.get("ontologyLock") and not s.get("lab") and not s.get("simulationOnly")
        ),
    )


def _package_for(store, s):
    from ..builder import definitions

    project = definitions.assemble(store, s, s["id"], s["name"])
    return bundle(s, project)


def download(store, s, *, archive):
    spec = _package_for(store, s)
    prefix = f"{s['id']}-{s['version']}"
    if spec["status"] == "trial":
        prefix += "-trial"
    if archive:
        from ..agent.package import portable

        return prefix + ".zip", portable(spec)
    return prefix + ".agent.json", encode(spec).encode()


def _options(instructions):
    attachment = instructions.get("style")
    if attachment:
        require(
            isinstance(attachment, dict) and attachment.get("authorized") is True,
            "请确认获准参考该样式",
        )
    return {
        "style": materials.raw_bytes(attachment.get("data")) if attachment else None,
        "allow_images": instructions.get("allowImages") is True,
        "instruction": instructions.get("request", ""),
        "formats": instructions.get("format", []),
        "tabular": instructions.get("tabular") is True,
        "columns": instructions.get("columns", []),
        "history": instructions.get("history", ()),
    }


def _keep_instances(store, pid, result):
    receipt = result["project"]["deliveryPlan"].get("instanceData")
    if receipt:
        require(result.get("instanceData") and
                store.put(pid, encode(result["instanceData"]).encode()) == receipt["sha"],
                "实例取值与本次工作稿的摘要不一致")


class ClarificationRequired(ValueError):
    """Return a host-visible gap and question IDs without creating a project or issuing a new approval."""

    def __init__(self, run):
        super().__init__(run["message"])
        self.run = deepcopy(run)
        self.questions = list(run["questions"])
        self.gap = run.get("gap")
        self.run_id = run["id"]


def _run(store, s, p, runtime, *, sealed, on_step=None):
    """Freeze a blind submission once. Human grading must not cause a second generation."""
    if not sealed:
        result = runtime.drive_flash(on_step=on_step)
        if runtime.stop_at_selection:
            return result
        if result["run"].get("kind") == "clarification":
            raise ClarificationRequired(result["run"])
        _keep_instances(store, p["id"], result)
        return result
    key = fingerprint(
        [
            p["id"],
            runtime.bundle["digest"],
            runtime.files.docs,
            runtime.scope,
            runtime.preferences,
            *([runtime.catalog.lock] if runtime.catalog else []),
        ]
    )
    target = store.root / "deliveries" / identifier(s["id"]) / "agent" / (key + ".json")
    with bridge.exclusive((store.root, key)):
        if target.is_file():
            sha = target.read_text()
            record = json.loads(store.blob(s["id"], sha))
            require(
                record["key"] == key
                and record["run"]["agent"]["digest"] == runtime.bundle["digest"]
                and record["run"].get("catalog") == (runtime.catalog.lock if runtime.catalog else None)
                and record["run"].get("wiki") == (runtime.wiki.lock if runtime.wiki else None),
                "独立验收稿与当前版本不一致",
            )
            require(wiki_review.can_grade(record["run"]), "独立交付未完成，不能将部分工作稿用于验收")
            return {**record, "sealedReceipt": sha}
        result = runtime.drive_flash()
        require(wiki_review.can_grade(result["run"]), "独立交付未完成，不能将部分工作稿用于验收")
        _keep_instances(store, p["id"], result)
        entry = {"key": key, **{k: result[k] for k in ("run", "project", "review")}}
        sha = store.put(s["id"], encode(entry).encode())
        write_once(target, sha)
        return {**entry, "sealedReceipt": sha}


def set_review(p, report):
    p["agentReview"] = report
    gaps = [
        {"title": "成品复核", "reason": row["reason"]}
        for row in report["issues"]
        if row["severity"] == "error"
    ]
    if p["agentRun"]["incomplete"] and not p["agentRun"].get("wikiReview"):
        gaps.append({"title": "交付未完成", "reason": p["agentRun"]["message"][:600]})
    p["deliveryCoverage"] = {"coverage": [], "gaps": gaps}


def install(p, result):
    project = result["project"]
    require(project and project["id"] == p["id"], "Agent 未返回本项目工作稿")
    require(p["selection"].get("wiki") == project["deliveryPlan"].get("wiki") == result["run"].get("wiki"),
            "候选稿与项目锁定的知识版本不一致")
    require(p["selection"].get("catalog") == project["deliveryPlan"].get("catalog") == result["run"].get("catalog"),
            "候选稿与项目锁定的共享目录不一致")
    for k in ("pages", "records", "deliveryPlan"):
        p[k] = deepcopy(project[k])
    if p.get("agentRun"):
        p.setdefault("initialAgentRun", p["agentRun"])
    p["agentRun"] = result["run"]
    set_review(p, result["review"])
    p["growthRun"] = result["run"]["id"]
    p["announcement"] = "Agent 已提交候选稿，请核对当前修订的评测和依据。"
    require(review.revision(p) == result["review"]["basis"], "候选稿与回读的成品不一致")


def _keep_files(store, result):
    """A conversation must download the exact reviewed bytes, even after further questions."""
    artifacts = result["review"]["artifacts"]
    require(set(result["files"]) == set(artifacts), "交付文件与成品检查不一致")
    for fmt, raw in result["files"].items():
        require(
            store.put(result["project"]["id"], raw) == artifacts[fmt]["sha256"],
            "交付文件与成品检查记录不一致",
        )


def generate(store, s, p, attachments, scope, instructions=None, *, actor=None, sealed=False, on_scene=None, keep_files=False, on_step=None):
    # An explicitly enabled release must work on a run-only host with no authoring grants.
    allowed = (s.get("ontologyLock") and not s.get("lab")
               and providers.release_allowed(s["team"], s["id"], s["version"]))
    require(allowed or bridge.enabled(s), "当前团队未启用 dsh Flash，未生成替代稿")
    require(not sealed or (on_scene is None and not keep_files and on_step is None), "独立验收的封存稿不得转作试做附件")
    spec = bundle(s, p)
    return _execute(store, s, p, attachments, scope, instructions, spec, sealed, on_scene, keep_files, on_step, actor=actor)


def checkpoint_trial(store, s, attachments, scope, instructions, on_step, *, result_tools=None, result_checks=None,
                     reference_pin=None, reference_reader=None, standard_context=False, stop_at_selection=False):
    """Run the exact sealed Harness candidate. There are no editable Studio cards yet."""
    spec = s["checkpointTrial"]
    require(bridge.enabled(s) and spec["status"] == "trial" and spec["id"] == s["id"],
            "当前团队未获准运行本次 dsh 试做")
    p = model.empty(uid("project"), scope)
    p["selection"].update(agent=s["id"], version=spec["version"])
    return _execute(store, s, p, attachments, scope, instructions, spec, False, None, True, on_step,
                    result_tools=result_tools, result_checks=result_checks,
                    reference_pin=reference_pin, reference_reader=reference_reader, standard_context=standard_context,
                    stop_at_selection=stop_at_selection)


def _execute(store, s, p, attachments, scope, instructions, spec, sealed, on_scene, keep_files, on_step,
             *, actor=None, result_tools=None, result_checks=None, reference_pin=None, reference_reader=None,
             standard_context=False, stop_at_selection=False):
    require(not sealed or not stop_at_selection, "独立交付不能提前停止")
    shared = {}
    if spec.get("wiki"):
        with store.connection() as db:
            knowledge.usable(db, spec["wiki"])
        shared["wiki_reader"] = knowledge.reader(store, actor, s["team"], s["lab"], spec["wiki"])
    requested = (instructions or {}).get("catalogDigest")
    if requested:
        require(s.get("ontologyLock") and actor, "请使用已授权的发布版读取共享目录")
        with store.connection() as db:
            shared.update(catalogs.authorized(db, actor, s["team"], s["lab"], fingerprint(s), spec["digest"], requested))
    reserved = (instructions or {}).get("reservedInputs", [])
    runtime = Run(
        spec,
        attachments,
        scope,
        pin=spec["digest"],
        allow_trial=True,
        project_id=p["id"],
        name=p["name"],
        revision=p["rev"],
        extra_guards=reserved,
        result_tools=result_tools,
        result_checks=result_checks,
        reference_pin=reference_pin,
        reference_reader=reference_reader,
        standard_context=standard_context,
        stop_at_selection=stop_at_selection,
        **shared,
        **_options(instructions or {}),
    )
    result = _run(store, s, p, runtime, sealed=sealed, on_step=on_step)
    if sealed and result["run"].get("wikiReview"):
        p["scopeReceipt"] = result["sealedReceipt"]
    if runtime.wiki:
        with store.connection() as db:
            knowledge.check_run(store, db, actor, s["team"], s["lab"], result["run"])
    if stop_at_selection:
        return result
    if runtime.catalog:
        p["selection"]["catalog"] = runtime.catalog.lock
    if runtime.wiki:
        p["selection"]["wiki"] = runtime.wiki.lock
    if keep_files or (not sealed and runtime.bound):
        _keep_files(store, result)
    if on_scene is not None:
        on_scene(result["project"])
    for ref, item in runtime.files.items.items():
        files.register_input(store, p, ref, item, decoded=runtime.ledger.inputs._data.get(ref),
                             problem=runtime.files.errors.get(ref))
    p["bindingProfile"] = {
        "scope": scope,
        "inputs": {ref.split("@")[0]: ref for ref in runtime.files.refs()},
    }
    p["selection"].update(runtime=definition.FORMAT, agentDigest=spec["digest"])
    p["deliveryGuards"] = spec["guards"]
    if reserved:
        p["reservedInputs"] = reserved
    install(p, result)
    return p


def _pinned(store, s):
    sel = s["selection"]
    if sel.get("trialRev"):
        require(s["demo"] and (store.root / ".builder-lab").is_file(), "该试做稿只能在演练区使用")
        spec = json.loads(store.blob(s["id"], s["trialDefinition"]))
        definition.verify(spec, pin=sel["agentDigest"], allow_trial=True)
        require(spec["status"] == "trial" and spec["id"] == sel["agent"]
                and spec["ontology"] == fingerprint(sel["trialOntology"]), "试做版本不一致")
        return spec
    with store.connection() as db:
        edition = center.released(
            db, sel["agent"], sel["version"], s["demo"], sel["releaseHash"]
        )
    spec = bundle(edition, s)
    require(
        spec["digest"] == sel.get("agentDigest"),
        "项目锁定的 Agent 定义已改变，已中止本次操作",
    )
    return spec


def status(s):
    if not s.get("agentRun"):
        return {}
    current = s.get("agentReview", {}).get("basis") == review.revision(s)
    if s["agentRun"].get("resultDigest"):
        current = current and delivery.current_inputs(s["agentRun"], s)
    counts = s["agentReview"]["counts"]
    display = "待业务复核"
    if not current:
        display = "内容已修改，请重新检查"
    elif counts["error"]:
        display = f"{counts['error']} 项错误待修正"
    elif s["agentRun"].get("wikiReview"):
        final = s.get("finalization") or {}
        display = "适用范围已确认" if (final.get("basis") == s["agentReview"]["basis"]
                                  and final.get("wikiDecisions")) else "适用范围待确认"
    elif s["agentRun"]["incomplete"]:
        display = "仍有交付缺口"
    elif counts["review"]:
        display = f"{counts['review']} 项需复核"
    return {
        "reviewLabel": display,
        "agentRun": s["agentRun"],
        "agentReview": s.get("agentReview"),
        "reviewCurrent": current,
        "initialAgentRun": s.get("initialAgentRun"),
    }


def frozen_outputs(store, s, *, graph=None):
    """An unrelated workspace edit must never produce a different set of downloads."""
    from ..quality.hosts import bound_report
    from ..tasks import material

    material.check(s)
    run, report = s.get("agentRun"), s.get("agentReview")
    require(run and report and run.get("resultDigest") and review.revision(s) == run["basis"] and not run["incomplete"],
            "必须从同一版已完成的交付下载，工作稿变更请重新生成")
    require(delivery.current_inputs(run, s), "输入清单已变化，请重新生成整组交付件")
    try:
        files = {fmt: store.blob(s["id"], info["sha256"]) for fmt, info in report["artifacts"].items()}
    except FileNotFoundError:
        raise ValueError("多件交付中有原件缺失，请重新生成整组") from None
    bound_report(run, report, files, "多件交付")
    delivery.check_handoff(run, s, report, s["deliveryPlan"].get("binding"), graph=graph)
    return files


def check(store, s, *, pptx=None):
    """Re-read the actual bytes from the same exporters used by the download endpoints."""
    from ..adaptive import companion
    from . import deck

    spec = _pinned(store, s)
    graph = spec["graph"]
    view = model.resolve(s)
    if "binding" in spec["delivery"] or s["agentRun"].get("resultDigest"):
        require(spec["delivery"].get("binding") == s["deliveryPlan"].get("binding"), "工作稿交付定义与选版不符")
        exports = frozen_outputs(store, s, graph=graph)
        checked, _, _ = review.report(s, graph, rendered=view, exports=exports)
        require(checked["status"] != "blocked", "原件复核未通过，请重新生成")
        return s["agentReview"]
    exports = {
        fmt: (pptx if pptx is not None else deck.powerpoint(s, view))
        if fmt == "pptx"
        else companion.export(s, fmt, rendered=view)
        for fmt in s["deliveryPlan"]["formats"]
    }
    checked, _, _ = review.report(s, graph, rendered=view, exports=exports)
    return checked


def _change_set(before, after):
    def index(data):
        return {
            k: (v["page"], v["label"], v["value"]) for k, v in data["trace"].items()
        }

    old, new = index(before), index(after)
    rows = []
    for token in dict.fromkeys([*new, *old]):
        if old.get(token) != new.get(token):
            page, label, _ = new.get(token) or old[token]
            rows.append(
                {
                    "token": token,
                    "page": page,
                    "label": label,
                    "before": old.get(token, (None, None, ""))[-1][:200],
                    "after": new.get(token, (None, None, ""))[-1][:200],
                }
            )
    return len(rows), rows[:18]


def chat(store, s, body, actor):
    if s["selection"].get("trialRev"):
        actor.check("developer")
    require(
        providers.available(s) and dsh.configured(),
        "未授权此项目使用 dsh Flash，工作稿保持不变",
    )
    return converse(store, s, body, actor, _pinned(store, s), allow_trial=bool(s["demo"]))


def converse(store, s, body, actor, spec, *, allow_trial, keep_files=False, on_step=None):
    """Shared run for a project or a private development conversation, after host authorization."""
    require(spec["digest"] == s["selection"]["agentDigest"], "会话与 Agent 版本不一致")
    if s["agentRun"].get("resultDigest"):
        require(delivery.current_inputs(s["agentRun"], s), "输入清单已变化，请另建工作稿")
    question = short(body.get("text"), 2400)
    docs = [s["docs"][ref] for ref in s["bindingProfile"]["inputs"].values()]
    require(all(d["role"] == "input" for d in docs), "只能读取本次已绑定的输入")
    inputs = [store.attachment(s["id"], d) for d in docs]
    extra, received = [], now()
    if "supplements" in body:
        from . import project_delivery

        require(not keep_files and project_delivery.formal(s) and body.get("authorizedFacts") is True,
                "请确认仅向当前正式项目追加已获授权的证据")
        extra = list(attachments(materials.project_inputs(body["supplements"])))
        require(1 <= len(extra) <= 8 and sum(item.size for item in extra) <= 32 * 1024**2,
                "请一次补交 1 至 8 份资料，合计不超过 32 MB")
        seen = {d["sha"] for d in s["docs"].values()}
        for item in extra:
            require(item.sha not in seen, "补证内容已存在，请核对原件")
            seen.add(item.sha)
    added = [f"in{n + 1}@1" for n in range(len(inputs), len(inputs) + len(extra))]
    current = {
        k: s[k]
        for k in ("id", "rev", "name", "kind", "records", "pages", "deliveryPlan")
    }
    if spec.get("wiki"):
        current["agentRun"] = s["agentRun"]
    if status(s)["reviewCurrent"]:
        current["review"] = review.summary(s["agentReview"])
    history = [
        {"role": m["role"], "text": m["text"][:1600]}
        for m in s["messages"][-8:]
        if m.get("role") in ("assistant", "user") and m.get("by") == actor.name
    ]
    with store.connection() as db:
        shared = catalogs.resume(db, actor, s)
        if spec.get("wiki"):
            knowledge.usable(db, spec["wiki"])
    if spec.get("wiki"):
        shared["wiki_reader"] = knowledge.reader(store, actor, s["selection"]["team"], s["demo"], spec["wiki"])
    engine = Run(
        spec,
        [*inputs, *extra],
        s["bindingProfile"]["scope"],
        supplements=added,
        pin=spec["digest"],
        allow_trial=allow_trial,
        instruction=s["deliveryPlan"].get("instruction", ""),
        formats=s["deliveryPlan"]["formats"],
        project_id=s["id"],
        name=s["name"],
        revision=s["rev"] + 2,
        current=current,
        page=body.get("page") or 1,
        history=history,
        question=question,
        allow_images=body.get("allowImages") is True,
        extra_guards=s.get("reservedInputs", ()),
        **shared,
    )
    require(
        fingerprint({k: v for k, v in engine.files.docs.items() if k not in added}) == s["agentRun"]["inputDigest"],
        "原始输入已变化，请从对应版本另建工作稿",
    )
    result = engine.drive_flash(on_step=on_step)
    run = result["run"]
    if run.get("wiki"):
        with store.connection() as db:
            knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], run)
    proposal = None
    if extra:
        require(run["kind"] == "proposal", "Agent 未提出改稿，本次补证没有写入项目")
    if run["kind"] == "proposal":
        _keep_instances(store, s["id"], result)
        if keep_files:
            _keep_files(store, result)
        count, changes = _change_set(model.resolve(s), result["view"])
        snapshot = {k: result[k] for k in ("project", "review", "run")}
        if added:
            evidence = {ev.get("ref") for k in result["review"]["active"]
                        for ev in result["project"]["records"][k].get("evidence", ())}
            require(set(added) <= evidence, "改稿未引用全部补证，请核对资料后重试，原稿保持不变")
            staged = {"id": s["id"], "docs": {}}
            for ref in added:
                files.register_input(store, staged, ref, engine.files.items[ref],
                                     decoded=engine.ledger.inputs._data.get(ref))
            snapshot["supplement"] = {"actor": actor.name, "time": received, "docs": staged["docs"]}
        sha = store.put(s["id"], encode(snapshot).encode())
        proposal = {
            "kind": "agentDraft",
            **({"supplements": [item.name for item in extra]} if extra else {}),
            "by": actor.name,
            "asset": sha,
            "basis": review.revision(s),
            "count": count,
            "changes": changes,
            "pages": len(result["project"]["pages"]),
            "review": review.summary(result["review"]),
            "replacesEdits": any(
                i.get("origin") or i.get("geometryChange")
                for p in s["pages"]
                for i in p["items"]
            ),
        }
    return [
        {
            "id": uid("turn"),
            "role": "user",
            "text": question,
            "page": body.get("page") or 1,
            "time": now(),
            "by": actor.name,
        },
        {
            "id": uid("turn"),
            "role": "assistant",
            "text": run["message"],
            "time": now(),
            "by": actor.name,
            "proposal": proposal,
            "model": dsh.MODEL,
            "run": run,
            "rev": s["rev"] + 1,
        },
    ]


def accept(store, s, body, actor):
    with store.connection() as db:
        catalogs.resume(db, actor, s)
    row = next((m for m in s["messages"] if m["id"] == body.get("turn")), None)
    require(
        row and (row.get("proposal") or {}).get("kind") == "agentDraft"
        and not row.get("accepted") and row["rev"] == s["rev"] - 1,
        "提案已失效，请按当前条件重新推演",
    )
    draft = row["proposal"]
    require(draft["by"] == actor.name, "需要由本次发起人确认")
    require(
        draft["basis"] == review.revision(s) and s["rev"] == row["rev"] + 1,
        "当前内容已改变，请重新推演",
    )
    require(
        not draft["replacesEdits"] or body.get("replace") is True,
        "当前稿含已有编辑，请确认后再应用",
    )
    record = json.loads(store.blob(s["id"], draft["asset"]))
    require(
        record["run"] == row["run"]
        and record["run"]["agent"]["digest"] == s["selection"]["agentDigest"]
        and record["project"]["rev"] == s["rev"],
        "修订或 Agent 版本不一致",
    )
    if supplement := record.get("supplement"):
        require(supplement["actor"] == actor.name, "请由提交补证的人确认")
        for ref, doc in supplement["docs"].items():
            require(ref not in s["docs"], "补证编号冲突，请重新核对")
            store.attachment(s["id"], doc).verify()
            s["docs"][ref] = doc
            s["bindingProfile"]["inputs"][ref.split("@")[0]] = ref
        s.setdefault("supplements", []).append({
            "actor": actor.name, "time": supplement["time"], "rev": s["rev"], "refs": list(supplement["docs"]),
        })
    if record["run"].get("wiki"):
        with store.connection() as db:
            knowledge.check_run(store, db, actor, s["selection"]["team"], s["demo"], record["run"])
    install(s, record)
    row["accepted"] = s["rev"]
    return "确认采用 Agent 改稿"


def proposal(store, s, turn, actor):
    with store.connection() as db:
        catalogs.resume(db, actor, s)
    row = next((v for v in s["messages"] if v["id"] == turn), {})
    draft = row.get("proposal") or {}
    require(
        draft.get("kind") == "agentDraft"
        and draft.get("by") == actor.name
        and s["rev"] == row.get("rev"),
        "该提案不可用或已过期",
    )
    result = json.loads(store.blob(s["id"], draft["asset"]))
    from ..agent import canvas

    return canvas.resolve(result["project"])


def replay_context(store, s, trial):
    """Only the visible historical trial, never the paired exam, can inform a follow-up."""
    from ..agent.evidence import Inputs
    from ..builder import runs

    view = runs.get_json(store, s, trial["rendered"])
    docs = [store.attachment(s["id"], d) for d in trial["inputs"]]
    sources = definition.Files(docs, [])
    require(
        fingerprint(sources.docs) == trial["agentRun"]["inputDigest"],
        "复盘输入与本次运行不一致",
    )
    pages = [
        {
            "title": pg["title"],
            "items": [
                [
                    item["label"],
                    item["value"],
                    item["token"],
                    view["trace"][item["token"]]["direct"],
                ]
                for item in pg["items"][:180]
            ],
        }
        for pg in view["pages"][:72]
    ]
    return {
        "selection": trial["growthSelection"],
        "headers": Inputs(sources, selected=trial.get("deliveryPlan", {}).get("inputSelection")).profile,
        "pages": pages,
        "evidence": {
            k: {
                field: row.get(field)
                for field in ("label", "value", "parents", "logic", "pending")
            }
            for k, row in list(view["facts"].items())[:200]
        },
    }
