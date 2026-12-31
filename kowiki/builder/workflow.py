"""Server-owned transitions. A browser sends intentions, never an entire workspace."""

from __future__ import annotations

from copy import deepcopy

from ..ontology import require
from ..registry import version
from ..sources import fingerprint
from ..workspace import center
from ..workspace.store import Forbidden, now, short, uid
from . import acceptance, applicability, change_replay, criteria, delivery, gates, graph, recheck, runs, study
from . import definitions as defs
from . import materials as docs
from . import repository as repo

SEAL = {"submit", "approve", "return", "publish", "fork", "withdraw"}


def _own(condition, message):
    if not condition:
        raise Forbidden(message)


def _role(s, b, actor):
    actor.check("developer")
    require("learning" not in s, "Harness 正在学习，请从已提交的能力检查点试用")
    op = b["op"]
    if op == "upload":
        require(b.get("use") != "knowledge", "请从新增知识入口授权学习")
    if op in ("grow", "reflectGrowth", "replyGrowth", "resetGrowth"):
        require(s.get("mode") == "grow", "请使用从零学习的构建任务")
    if s.get("mode") == "grow":
        if s.get("growth"):
            changed = (
                op == "contract"
                or op in ("upload", "reuse")
                and (op == "reuse" or b.get("use") in docs.TRAIN)
            )
            changed = changed or op == "retire" and s["docs"].get(b.get("key"), {}).get("use") in docs.TRAIN
            require(not changed, "如需更换任务和学习材料，请先选择重新学习")
            if s["growth"]["next"]:
                item = s["items"].get(b.get("key"))
                wording = (
                    op == "change" and b.get("editAs") in ("wording", "wikiTerms")
                    and item and (item["kind"] in ("decision", "action") or defs.is_logic(item))
                )
                proposal = s["changes"].get(b.get("key"), {})
                reviewing = op == "review" and (proposal.get("wordingOnly") or proposal.get("proposedTerms"))
                require(
                    op not in ("change", "interview", "saveInterview", "review", "confirm", "checkItem")
                    or wording or reviewing,
                    "学习期间可访谈、修订决策和动作说明。结构修改请等待本轮学习结束",
                )
                if op == "grow":
                    require(not any(c["status"] == "pending" for c in s["changes"].values()),
                            "请先复核候选中的待处理说明修改，再继续学习")
        require(
            op not in ("connect", "learn", "resolve"),
            "空白学习不加载业务预置或插件选项",
        )
    if s["status"] == "published":
        require(op == "fork", "这版已发布，请从它创建下一版")
    elif op not in SEAL and op != "note":
        require(s["status"] == "draft", "送审版本已固定，请先撤回或退回")


def _dependencies(s, b):
    """Only commutative operations may rebase. Seal, trial and sign-off always require a live revision."""
    op, key = b["op"], b.get("key")
    common = [s["status"], s["version"], s.get("connector"), s["contractRev"]]
    if op == "addKnowledge":
        # Another independent addition is safe. Changes to the learning context
        # or the sealed pool must force a new authorization before inference.
        return [*common, s["items"], docs.pick(s, docs.SEALED), s["retired"]]
    if op == "addCase":
        return [*common, sorted(docs.sealed_scopes(s))]
    if op == "upload" and b.get("use") == "blind":
        return [*common, sorted(d["id"] for d in docs.examined(s))]
    if op in ("upload", "reuse", "note"):
        return common
    if op == "retire":
        return [*common, s["docs"].get(key), study.active(s)]
    if op == "learn":
        return [
            *common,
            docs.groups(s).get(key),
            s["studies"].get(study.source_key(s, docs.groups(s).get(key, []))),
        ]
    if op == "editions":
        return [*common, next((c for c in study.conflicts(s) if c.get("key") == key), None)]
    if op == "checkItem":
        return [*common, graph.check_keys(s).get(key)]
    if op == "assign":
        return [*common, s["tasks"].get(key)]
    if op == "replyGrowth":
        # One answer covers one decision's entire DORA set. Only other decisions'
        # answers can be ignored, never a new round, source, candidate or review.
        growth = s.get("growth", {})
        return [
            *common,
            s.get("mode"),
            s["lab"],
            s.get("simulationOnly"),
            s.get("resetAt"),
            s.get("componentHash"),
            *(growth.get(k) for k in ("source", "version", "next", "interview", "followUp")),
            [r for r in growth.get("waiting", []) if r[0] == key],
            [r for r in growth.get("answers", []) if r["decision"] == key],
        ]
    if op in ("saveInterview", "discardInterview"):
        record = s.get("sessions", {}).get(key)
        if not record or op == "discardInterview":
            return [*common, record]
        return [
            *common,
            record["status"],
            record["target"],
            record.get("issue"),
            {k: record["responses"].get(k) for k in b["fields"]},
        ]
    if op == "resolve":
        return [*common, study.suggestions(s).get(key), s["items"].get(b.get("item"))]
    if op in ("change", "interview"):
        if b.get("editAs") == "wikiTerms":
            return [s["rev"]]
        item = s["items"].get(key)
        target = b.get("target")
        incident = s["issues"].get(b.get("issue"))
        return [
            *common,
            item,
            study.suggestions(s).get(b.get("hint")),
            {k: incident.get(k) for k in ("status", "why", "expected")} if incident else None,
            s.get("sessions", {}).get(b.get("session")),
            [r for r in s["items"].values() if r["key"] in (target, b.get("start"))],
            [x["id"] for x in s["changes"].values() if key and x["item"] == key and x["status"] == "pending"],
        ]
    if op == "review":
        c = s["changes"].get(key) or {}
        return [*common, c, s["items"].get(c.get("item")), study.suggestions(s).get(c.get("hint"))]
    if op == "issue":
        return [*common, runs.full_key(s), runs.trial_now(s)]
    if op in ("close", "respond", "amend", "decideAmend"):
        return [*common, s["issues"].get(key), runs.trial_now(s)]
    if op == "contract":
        return common
    if op == change_replay.ACTION:
        return [*common, change_replay.dependencies(s, key)]
    return [s["rev"]]


def check_revision(prior, s, b):
    if prior["rev"] != s["rev"] and _dependencies(prior, b) != _dependencies(s, b):
        repo.changed()


def prepare(store, s, b, actor, reusable=None, *, render_local=False):
    """Run long tasks against an isolated read snapshot, outside the SQLite writer lock."""
    _role(s, b, actor)
    op = b["op"]
    if op == "bindWiki":
        from . import wiki

        return wiki.prepare(store, s, b, actor)
    from . import added_cases, evolution, ontology_ref, wiki_update

    if op in wiki_update.ACTIONS:
        return wiki_update.dispatch(store, s, b, actor)
    if op in added_cases.ACTIONS:
        return added_cases.dispatch(store, s, b, actor)
    if op in ontology_ref.ACTIONS:
        return ontology_ref.prepare(store, s, b, actor)
    if op == "receiveCase":
        from .case_offers import receive

        return receive(store, s, b, actor)
    if op in evolution.ACTIONS:
        return evolution.prepare(store, s, b, actor)
    if op in recheck.ACTIONS:
        return recheck.prepare(store, s, b, actor, render_local=render_local)
    if op in acceptance.ACTIONS:
        return acceptance.prepare(store, s, b, actor)
    if op == "change" and b.get("editAs") == "wikiTerms":
        from . import wiki

        card = s["items"].get(b.get("key"))
        require(card and wiki.impact(s, card) and b.get("wikiTerms") is not None,
                "请在已有必查词的判断逻辑上提出修改")
        require(not set(b).intersection(("title", "body", "target", "reads", "outputs", "properties", "hint")),
                "调整必查词不能同时改动判断定义")
        wiki.preview_terms(store, s, {"after": card, "proposedTerms": b["wikiTerms"]}, b["wikiTerms"], actor)
    if op == "change" and "via" in b:
        return change_replay.cite(store, s, b, actor)
    if op == "review" and b.get("outcome") == "merge":
        change = s["changes"].get(b.get("key"), {})
        if change.get("fromProposal"):
            from . import proposals

            proposals.inspect_pending(store, s, actor, b["key"])
        edits = b.get("wikiTerms", change.get("proposedTerms"))
        if change and s.get("wiki") and edits is not None:
            from . import wiki

            wiki.preview_terms(store, s, change, edits, actor)
    if op in ("addKnowledge", "retryKnowledge", "reviewKnowledge"):
        from . import knowledge

        if op == "reviewKnowledge":
            return knowledge.review(store, s, b, actor)
        return knowledge.prepare(store, s, b, actor)
    if op == "investigate":
        from .discovery import investigate
        return investigate(store, s, b, actor)
    if op == "decisionBenchmark":
        from .bridge import benchmark

        return benchmark(store, s, b, actor)
    if op == "decisionReflect":
        from .decision_loop import reflect

        return reflect(store, s, b)
    if op == "decisionControl":
        from .decision_loop import control

        return control(store, s, b)
    if op == "decisionSupplement":
        from .decision_loop import supplement

        return supplement(store, s, b)
    if op == change_replay.ACTION:
        return change_replay.prepare(store, s, b, actor)
    if op in ("decisionPropose", "decisionAccept"):
        from . import decision_loop

        action = decision_loop.proposal if op == "decisionPropose" else decision_loop.accept
        return action(store, s, b, actor)
    if op == "bindCapability":
        from ..tasks import binding

        return binding.configure(store, s, b)
    if op == "reflectGrowth":
        from .bridge import feedback

        require(b.get("authorized") is True, "请确认本次模型复盘授权")
        return feedback(store, s, actor)
    if op == "retestCorrections":
        from . import correction_checks

        require(b.get("authorized") is True, "请确认授权回放访谈前后的判断")
        return correction_checks.retest(store, s, actor)
    if op == "amendCorrections":
        from . import correction_checks

        return correction_checks.amend(store, s, b, actor)
    if op == "grow":
        from . import correction_checks
        from .bridge import build

        require(s.get("mode") == "grow" and s["contract"], "先创建空白学习任务并填写目标")
        require(b.get("authorized") is True, "请确认授权 dsh Flash 分析本次资料")
        prepared = build(store, s, actor, allow_images=b.get("allowImages") is True,
                         study_pilot=b.get("studyPilot") is True)
        return correction_checks.on_growth(store, s, prepared, actor)
    if op in ("submit", "approve", "publish"):
        gates.previous(s, gates.TASK_KEYS.index("release"))
        plan = defs.assemble(store, s, s["id"], s["name"])
        if op != "submit":
            require(
                s.get("submission", {}).get("ontology") == plan["selection"]["ontology"]
                and s["submission"].get("specHash") == fingerprint(center.spec(plan)),
                "送审后本体版本或绑定已变化，请撤回后重新核对",
            )
        return plan
    if op in ("upload", "reuse"):
        if op == "reuse":
            require(reusable and reusable["use"] in docs.GENERAL and reusable.get("shared"), "资料未授权复用")
            return docs.prepare(
                store, s, {**reusable, "shared": False}, actor, store.attachment(b["agent"], reusable)
            )
        if b.get("use") == "template":
            gates.previous(s, 1 if s.get("mode") == "grow" else 2)
        if b.get("use") in docs.TRAIN:
            gates.previous(s, 1)
            require(b.get("authorized") is True, "请先确认资料版本、范围和学习授权")
        if b.get("use") in docs.SEALED:
            gates.exercise(s, independent=True)
        return docs.prepare(store, s, b, actor)
    if op == "criteria":
        return criteria.prepare(store, s, b, actor)
    if op == "learn":
        group = docs.groups(s).get(b["key"])
        require(group, "这组资料不存在，请刷新")
        require(study.source_key(s, group) not in s["studies"], "这组资料已经学习，请查看对应建议")
        return study.learn(store, s, group, b.get("mode"), actor)
    if op == "connect":
        gates.previous(s, 2)
        copy = deepcopy(s)
        defs.connect(store, copy, b.get("kind"))
        if b.get("source"):
            src = b["source"]
            with store.connection() as db:
                release = repo.edition(db, actor, s["lab"], src["id"], src["version"])
            defs.reference(store, copy, release)
        return {
            k: copy[k]
            for k in (
                "connector",
                "items",
                "intake",
                "componentHash",
                "delivery",
                "deliveryReview",
                "ontologySource",
            )
        }
    if op == "confirm":
        gates.can_ack(s)
        return defs.intake(defs.assemble(store, s, uid("preview"), s["name"]))
    if op == "trial":
        if s.get("mode") == "grow":
            require(b.get("consent") is True, "请允许 dsh Flash 分析试做输入和候选定义")
        gates.exercise(s)
        if b.get("retestInvestigation"):
            from .discovery import rerun
            require(b.get("consent") is True, "请确认复验范围")
            attempt = rerun(store, s, b["retestInvestigation"], actor)
        else:
            attempt = runs.trial(store, s, b, actor)
        if b.get("investigate") is True and b.get("consent") is True and attempt.get("agentRun"):
            from .discovery import automatic
            attempt["_investigation"] = automatic(store, s, attempt, actor)
        return attempt
    if op == "issue":
        return runs.incident(store, s, b, actor)
    if op == "validate":
        gates.exercise(s, independent=True)
        return runs.validate(store, s, b, actor, render_local=render_local)
    return None


def _record(actor, **kwargs):
    return {"by": actor.name, "time": now(), **kwargs}


INTERVIEW_FIELDS = {"title": 110, "D": 300, "O": 1000, "R": 1000, "A": 1000, "accept": 360, "why": 1200}


def _record_answers(row, fields, actor):
    require(
        isinstance(fields, dict) and fields and set(fields) <= set(INTERVIEW_FIELDS),
        "请填写有变化的访谈内容",
    )
    for k, v in fields.items():
        answer = short(v, INTERVIEW_FIELDS[k], empty=True)
        if row["responses"].get(k, {}).get("text", "") == answer:
            continue
        entry = _record(actor, text=answer, field=k)
        row["responses"][k] = entry
        row["log"].append(entry)


def _session(s, b, actor):
    sessions = s.setdefault("sessions", {})
    key = b.get("key")
    if key:
        row = sessions[key]
        require(row["status"] == "open", "这次访谈已结束")
        if b["op"] == "discardInterview":
            _own(row["by"] == actor.name, "请由发起人结束这次访谈")
            row.update(status="discarded", close=_record(actor, why=short(b["why"], 600)))
            return "结束未提交访谈"
    else:
        require(b["op"] == "saveInterview", "请选择访谈")
        target = b["target"]
        item = next((i for i in s["items"].values() if i["kind"] == "decision" and i["key"] == target), None)
        require(item, "访谈需要关联决策事项")
        issue = b.get("issue") or ""
        require(
            not issue or issue in s["issues"] and s["issues"][issue]["status"] != "closed", "关联问题已变化"
        )
        row = _record(
            actor,
            id=uid("session"),
            target=target,
            subject=item["title"],
            issue=issue,
            responses={},
            log=[],
            status="open",
            simulation_only=s["lab"],
        )
        sessions[row["id"]] = row
    _record_answers(row, b.get("fields"), actor)
    s.pop("ack", None)
    return "保存访谈草稿 · " + row["subject"]


def _propose(s, b, actor, via=None):
    require(s.get("connector"), "请先选择交付组件")
    item = b.get("key", "")
    old = s["items"].get(item)
    require(not item or old, "定义不存在")
    hint = b.get("hint") or ""
    issue = b.get("issue") or ""
    if issue:
        require(issue in s["issues"] and s["issues"][issue]["status"] != "closed", "请关联未解决的问题")
    if hint:
        h = study.suggestions(s).get(hint)
        require(h and not h.get("resolution"), "候选已处理或已失效")
    interview = None
    terms_only = b["op"] == "change" and b.get("editAs") == "wikiTerms"
    if terms_only:
        require(old and s.get("wiki") and defs.is_logic(old), "请选择已有的必查词")
        card = deepcopy(old)
    elif b["op"] == "interview":
        require(not old, "访谈只能提出新的规则定义")
        if b.get("session"):
            session = s["sessions"][b["session"]]
            require(
                session["status"] == "open"
                and session["target"] == b["target"]
                and session["issue"] == issue,
                "这次访谈已经更新，请核对后重试",
            )
            _record_answers(session, {k: b[k] for k in INTERVIEW_FIELDS}, actor)
            session.update(status="submitted", submitted=now())
        interview, card = defs.interview(s, b, actor)
        if b.get("session"):
            interview["session"] = session["id"]
            interview["contributors"] = sorted({entry["by"] for entry in session["log"]})
    else:
        card = defs.proposed(s, b, old)
    require(terms_only or old != card, "请先修改需要调整的内容")
    require(bool(via) == ("via" in b), "对话提案缺少已核对的依据")
    via = change_replay.origin(s, b, actor, via) if via else None
    if old and any(c["item"] == item and c["status"] == "pending" for c in s["changes"].values()):
        repo.changed()
    proposal = _record(
        actor,
        id=uid("change"),
        status="pending",
        item=card["id"],
        before=old,
        after=card,
        why=short(b["why"], 1200),
        interview=interview,
        hint=hint,
        issue=issue,
    )
    if b.get("op") == "change" and b.get("editAs") == "wording":
        proposal["wordingOnly"] = True
    if via:
        lost = change_replay.unhooked(s, old, card)
        require(not lost, "改写去掉了查库用语 " + "、".join(lost) + "，请保留原用语，或在定义页单独调整必查词")
        proposal["via"] = via
    if s.get("wiki"):
        from . import wiki

        if affected := wiki.impact(s, card):
            proposal["wikiImpact"] = affected
        if terms_only:
            require(affected, "此判断没有必查词")
            proposal["proposedTerms"] = deepcopy(b["wikiTerms"])
    s["changes"][proposal["id"]] = proposal
    if hint:
        h["resolution"] = _record(actor, type="pending", change=proposal["id"])
    if issue:
        s["issues"][issue].setdefault("changes", []).append(proposal["id"])
    s.pop("ack", None)
    return ("提交 DORA 访谈" if interview else "提交变更") + " · " + card["title"]


def _review(s, b, actor):
    c = s["changes"][b["key"]]
    require(c["status"] == "pending", "此变更已经处理")
    outcome = b["outcome"]
    require(outcome in ("merge", "return", "cancel"), "请选择复核结论")
    if outcome == "cancel":
        _own(c["by"] == actor.name, "只有提交人可以撤回变更")
    h = study.suggestions(s).get(c["hint"])
    merged = outcome == "merge"
    checked = change_replay.gate(s, c, b) if merged else None
    if merged:
        require(
            not c["hint"] or h and h["resolution"]["change"] == c["id"],
            "原始证据已经变化，请退回后重新提出",
        )
        if c["before"] != s["items"].get(c["item"]):
            repo.changed()
        if not c["before"]:
            require(
                not any(
                    x["kind"] == c["after"]["kind"] and x["title"] == c["after"]["title"]
                    for x in s["items"].values()
                ),
                "已有同名定义，请退回后合并到已有条目",
            )
        s["items"][c["item"]] = c["after"]
        if s.get("wiki") and defs.is_logic(c["after"]):
            from . import wiki

            wiki.review_terms(s, c, b.get("wikiTerms", c.get("proposedTerms")))
        if c["issue"]:
            issue = s["issues"][c["issue"]]
            require(not runs.amending(issue), "请先复核这个问题的预期更正")
            issue["status"] = "recheck"
    if h:
        if merged:
            h["resolution"] = _record(actor, type="adopt", change=c["id"], item=c["item"])
        else:
            h.pop("resolution", None)
    if checked:
        change_replay.settle(s, c, actor)
    c.update(status=outcome, review=_record(actor, why=short(b["why"], 900), **(checked or {})))
    s.pop("ack", None)
    return {"merge": "复核并合入", "return": "退回", "cancel": "撤回"}[outcome] + " · " + c["after"]["title"]


def _resolve(s, b, actor):
    h = study.suggestions(s)[b["key"]]
    require(
        not h.get("resolution") or h["resolution"]["type"] in ("skip", "link"),
        "候选已有变更，请在变更中复核",
    )
    outcome = b["outcome"]
    require(outcome in ("link", "skip"), "请选择如何使用证据")
    item = b.get("item", "") if outcome == "link" else ""
    require(not (outcome == "link" and item not in s["items"]), "请选择对应定义")
    h["resolution"] = _record(actor, type=outcome, item=item, why=short(b["why"], 700))
    return ("关联已有定义" if item else "保留为项目证据") + " · " + h["title"]


def _amend(s, b, actor):
    issue = s["issues"][b["key"]]
    require(issue["origin"] == "trial", "仅试做问题可以更正预期")
    history = issue.setdefault("amendments", [])
    prev = history[-1] if history else {}
    if b["op"] == "amend":
        require(prev.get("status") != "pending", "已有待复核的预期更正")
        expected = short(b["expected"], 1500)
        require(expected != issue["expected"], "请填写有变化的预期值")
        history.append(
            _record(
                actor,
                previous=issue["expected"],
                proposed=expected,
                status="pending",
                why=short(b["why"], 900),
                prior=issue["status"],
            )
        )
        issue["status"] = "amending"
        s.pop("proof", None)
        return "提出预期更正 · " + issue["label"]
    require(prev.get("status") == "pending", "当前没有待复核的预期更正")
    decision = b["outcome"]
    require(decision in ("accept", "reject", "cancel"), "请选择复核结论")
    if decision == "cancel":
        _own(prev["by"] == actor.name, "只有提交人可以撤回更正")
    prev.update(status=decision, review=_record(actor, why=short(b["why"], 900)))
    issue["status"] = prev["prior"]
    if decision == "accept":
        issue.update(
            expected=prev["proposed"],
            status="recheck",
            response=_record(actor, why="已复核预期更正。" + prev["review"]["why"]),
        )
        if issue.get("closure"):
            prev["priorClosure"] = issue.pop("closure")
        return "复核预期更正 · 需重新试做"
    return "保留原预期 · " + issue["label"]


def _seal(db, s, b, actor, plan):
    status, op = s["status"], b["op"]
    if op == "fork":
        require(status == "published", "只能从已发布版本另开新版")
        v = version(short(b["version"], 40))
        require(tuple(map(int, v.split("."))) > tuple(map(int, s["version"].split("."))), "新版本号应更大")
        s["retired"] += docs.pick(s, docs.SEALED)
        s["docs"] = {k: v for k, v in s["docs"].items() if v["use"] not in docs.SEALED}
        s["baseEdition"] = s["version"]
        for key in (
            "ack",
            "proof",
            "validation",
            "witness",
            "approval",
            "submission",
            "published",
            "ontologyLock",
            "agentSpec",
            "decisionReports",
        ):
            s.pop(key, None)
        s.update(version=v, status="draft", tasks={}, itemChecks={})
        return "从已发布版创建新草稿 · " + v
    reason = short(b["why"], 1100)
    if op == "submit":
        require(status == "draft", "已经送审")
        gates.previous(s, gates.TASK_KEYS.index("release"))
        s["submission"] = _record(
            actor,
            why=reason,
            rev=s["rev"] + 1,
            ontology=plan["selection"]["ontology"],
            specHash=fingerprint(center.spec(plan)),
        )
        s["submission"]["hash"] = gates.signature(s)
        s["status"] = "review"
        return "固定送审版本 · " + s["version"]
    if op in ("return", "withdraw"):
        require(status in ("review", "approved"), "没有待审版本")
        if op == "withdraw":
            _own(actor.name == s["submission"]["by"], "请由提交人撤回")
        else:
            issue = _record(
                actor,
                id=uid("issue"),
                status="open",
                origin="review",
                why=reason,
                cause="delivery",
                label="退回意见",
                definition=runs.definition(s),
            )
            s["issues"][issue["id"]] = issue
            s.pop("proof", None)
        s["reviews"].append(_record(actor, status="returned", why=reason, version=s["version"]))
        s["status"] = "draft"
        for k in ("submission", "approval", "witness"):
            s.pop(k, None)
        return "审核退回" if op == "return" else "撤回送审"
    gates.previous(s, gates.TASK_KEYS.index("release"))
    require(s.get("submission", {}).get("hash") == gates.signature(s), "送审内容已变化，需要重新提交")
    if op == "approve":
        require(status == "review" and b.get("checked") is True, "先核实证据、脱敏、适用范围和能力边界")
        s["approval"] = _record(
            actor, status="approved", why=reason, hash=gates.signature(s), version=s["version"]
        )
        s["reviews"].append(s["approval"])
        s["status"] = "approved"
        return "审核通过 · " + s["version"]
    require(
        op == "publish"
        and status == "approved"
        and b.get("version") == s["version"]
        and b.get("team") == s["team"]
        and s["approval"]["hash"] == gates.signature(s),
        "发布前请核准版本和授权团队",
    )
    center.freeze(db, s, plan, actor, now())
    payload = runs.snapshot(s)
    repo.publish(db, s, actor, payload)
    s["published"] = _record(actor, hash=fingerprint(payload), why=reason)
    s["status"] = "published"
    return ("演练发布" if s["lab"] else "发布") + " · " + s["version"]


def apply(db, s, b, actor, prepared, *, store=None):
    op, key = b["op"], b.get("key")
    _role(s, b, actor)
    if actor.name not in s["participants"] and op not in ("note", "assign"):
        s["participants"].append(actor.name)
    if op == "bindWiki":
        from . import wiki

        return wiki.apply(db, s, actor, prepared)
    from . import wiki_update

    if op in wiki_update.ACTIONS:
        return wiki_update.commit(db, s, b, actor, prepared)
    if s.get("wiki") and op in ("grow", "confirm", "trial", "proof", "submit", "approve", "publish", "validate", "attest"):
        from . import wiki

        wiki.check(db, s, actor, definition=op != "grow")
        if op in ("attest", "submit", "approve", "publish"):
            applicability.recheck(store, db, s, actor)
    if op in SEAL:
        return _seal(db, s, b, actor, prepared)
    from . import added_cases, evolution, ontology_ref

    if op in added_cases.ACTIONS:
        return added_cases.commit(s, b, actor, prepared)
    if op in ontology_ref.ACTIONS:
        return ontology_ref.apply(db, s, actor, prepared)
    if op in evolution.ACTIONS:
        note = evolution.apply(s, b, actor, prepared)
        ontology_ref.guard(db, s)
        return note
    if op in recheck.ACTIONS:
        return recheck.apply(store, db, s, b, actor, prepared)
    if op in acceptance.ACTIONS:
        return acceptance.apply(store, db, s, actor, prepared)
    if op in ("addKnowledge", "retryKnowledge", "reviewKnowledge", "tagKnowledge"):
        from . import knowledge

        return knowledge.apply(s, b, actor, prepared)
    if op == "decisionBenchmark":
        from .overview import stamp

        prepared["measurement"] = stamp(s, prepared, "history")
        s.setdefault("decisionReports", []).append(prepared)
        return "核对历史案例和客观约束 · " + prepared["name"]
    if op == change_replay.ACTION:
        return change_replay.apply(s, b, prepared)
    if op == "decisionReflect":
        from .decision_loop import select

        select(s, key)["reflection"] = prepared
        return "复盘已保存的评测"
    if op == "decisionControl":
        from .decision_loop import select

        select(s, key)["control"] = prepared
        return "已另存固定取证对照，保留原自主试答"
    if op == "decisionSupplement":
        from .decision_loop import select

        entry = select(s, key)
        entry["supplement"] = prepared
        entry.pop("supplementError", None)
        return "Agent 已复查本次输入，首轮结果仍然保留"
    if op in ("decisionPropose", "decisionReject", "decisionAccept"):
        from . import decision_loop

        record = decision_loop.select(s, key)
        if op == "decisionPropose":
            if packet := prepared.get("evolution"):
                state = s.setdefault("evolutionState", {})
                ident = packet["id"]
                require(ident not in state.get("reviews", {}), "该本体提案已有结论，可在知识页重新复查")
                state.setdefault("proposals", {})[ident] = packet
                state.setdefault("assessments", {})[ident] = prepared["record"]
                record["evolution"] = ident
                return "已从确认纪要提出本体变更，请核对迁移并回放"
            record["proposal"] = prepared
            return "整理修订供复核 · " + record["name"]
        if op == "decisionReject":
            edit = record.get("proposal", {})
            require(edit.get("status") == "pending" and edit["id"] == b.get("proposal"), "修订已变化")
            edit.update(status="returned", reviewedBy=actor.name, reviewedAt=now(), reason=short(b.get("reason"), 1000))
            return "退回修订 · " + record["name"]
        return decision_loop.commit(s, key, prepared, actor)
    if op == "takeFeedback":
        from .feedback import take

        return take(db, s, actor, key)
    if op == "receiveCase":
        from .case_offers import take

        return take(db, s, actor, key, prepared)
    if op == "declineCase":
        from .case_offers import decline

        return decline(db, s, actor, key, b.get("why"))
    if op == "useAgentRuntime":
        from ..agent.definition import FORMAT

        require(s.get("mode") == "grow" and not s.get("runtime"), "只有旧的从零学习草稿可切换运行方式")
        require(b.get("confirm") is True, "切换后需要重新确认、试做和验收")
        s["runtime"] = FORMAT
        for field in ("ack", "proof", "witness"):
            s.pop(field, None)
        return "改用独立 Agent，保留既有知识与历史版本"
    if op == "bindCapability":
        s["capabilityPins"] = prepared
        return "核对交付成果、来源映射和工具版本"
    if op in ("replyGrowth", "resetGrowth"):
        from . import bridge

        return (bridge.reply if op == "replyGrowth" else bridge.reset)(s, b, actor)
    if op == "retestCorrections":
        s.update(prepared)
        return "回放访谈修订前后的判断"
    if op == "reviewCorrections":
        from . import correction_checks

        correction_checks.verify(s, b, actor)
        return "逐项核实访谈规则和复测预期"
    if op == "amendCorrections":
        s.setdefault("caseReviews", {})[b["round"]] = prepared
        return "更正访谈用例预期，保留原题和历史复测"
    if op in ("grow", "reflectGrowth"):
        from . import decision_loop
        from .harness_changes import preserve

        decision_loop.preserve(s, prepared)
        preserve(s, prepared, actor)
        s.update(prepared)
        if s.get("wiki") and "items" in prepared:
            from . import wiki

            wiki.check(db, s, actor, definition=True)
        ontology_ref.guard(db, s)
        return "从空白试做 · " + prepared["growth"]["label"]
    if op == "contract":
        defaults = (
            {
                "users": "业务评审人",
                "boundary": "仅生成待复核的交付稿",
                "criteria": "关键结论可追溯，缺失和冲突显式保留",
            }
            if s.get("mode") == "grow"
            else {}
        )
        contract = {
            k: short(b.get(k) or defaults.get(k), 800) for k in ("users", "deliver", "boundary", "criteria")
        }
        if s.get("mode")=="grow":
            from ..adaptive.briefing import policy
            options=policy(b)
            require(contract != s["contract"] or options != s.get("outputPolicy",{}), "约定没有变化")
            s["outputPolicy"]=options
        else:
            require(contract != s["contract"], "约定没有变化")
        s.update(contract=contract, contractRev=s["rev"] + 1)
        return "确认交付范围与验收标准"
    if op in ("upload", "reuse", "criteria"):
        if op == "criteria":
            for old in docs.pick(s, {prepared["use"]}):
                require(old["content"] != prepared["content"], "验收清单没有变化")
                old["withdrawn"] = _record(actor, why="网页更新验收清单")
                s["retired"].append(s["docs"].pop(old["id"]))
        if prepared["use"]=="template" and s.get("mode")=="grow":
            require(not docs.pick(s,{"template"}), "请先撤下当前参考样式")
        docs.validate(s, prepared)
        s["docs"][prepared["id"]] = prepared
        if prepared["use"] in docs.SEALED:
            return "登记独立验收资料 · " + docs.SEALED[prepared["use"]]
        return ("复用" if op == "reuse" else "登记") + docs.USES[prepared["use"]] + " · " + prepared["name"]
    if op == "retire":
        require(not s["docs"][key].get("wikiSource"), "请在知识库引用中调整构建依据")
        require(s["docs"][key]["use"] != "knowledge", "增量学习材料请保留原件与复核记录")
        doc = s["docs"].pop(key)
        doc["withdrawn"] = _record(actor, why=short(b["why"], 500))
        s["retired"].append(doc)
        if doc["use"] in docs.TRAIN:
            items = set(s.get("proposalDocuments", {}).get(key, ()))
            impacted = [v for v in s["studies"].values() if key in v["docs"]]
            for rec in impacted:
                for h in rec["suggestions"]:
                    items.add(h.get("resolution", {}).get("item"))
            for item in sorted(items.intersection(s["items"])):
                s.setdefault("impacts", {})[item] = {"doc": doc["name"], "edition": doc["edition"]}
        return "撤下资料 · " + docs.USES[doc["use"]]
    if op == "editions":
        require(key and any(c.get("key") == key for c in study.conflicts(s)), "资料版本已变化，请先刷新")
        s.setdefault("editions", {})[key] = _record(actor, why=short(b["why"], 900))
        return "确认同名资料的适用范围"
    if op == "impact":
        impact = s["impacts"][key]
        impact.update(_record(actor, why=short(b["why"], 700)))
        return "复核资料变化 · " + s["items"][key]["title"]
    if op == "learn":
        s["studies"][prepared["source"]] = prepared
        return "学习资料 · 形成 " + str(len(prepared["suggestions"])) + " 条候选"
    if op == "checkItem":
        require(key in s["items"] and type(b.get("checked")) is bool, "请指定要核对的定义")
        people = s.setdefault("itemChecks", {}).setdefault(key, {})
        if not b["checked"]:
            require(actor.name in people, "你尚未核对该项")
            del people[actor.name]
            return "取消个人核对标记 · " + s["items"][key]["title"]
        require(
            not any(c["item"] == key and c["status"] == "pending" for c in s["changes"].values()),
            "请先复核这项待定修改",
        )
        people[actor.name] = {"basis": graph.check_keys(s)[key], "time": now()}
        return "已核对定义 · " + s["items"][key]["title"]
    if op == "delivery":
        if s.get("mode")=="grow":
            from ..adaptive.briefing import policy
            require(s["contract"], "请先保存交付目标")
            options = policy(b)
            require(options != s.get("outputPolicy",{}), "交付要求没有变化")
            s["outputPolicy"]=options
            return "修改交付表达与文件要求，保留已学的业务定义"
        gates.previous(s, 2)
        return delivery.save(s, b, actor)
    if op == "connect":
        s.update(prepared, itemChecks={})
        if s.get("ontologySource"):
            src = s["ontologySource"]
            return "引用已发布本体 · " + src["name"] + " v" + src["version"]
        return "选择交付组件 · " + s["connector"]["label"]
    if op in ("saveInterview", "discardInterview"):
        return _session(s, b, actor)
    if op == "resolve":
        return _resolve(s, b, actor)
    if op in ("change", "interview"):
        note = _propose(s, b, actor, prepared if op == "change" and "via" in b else None)
        ontology_ref.guard(db, s)
        return note
    if op == "review":
        if b.get("outcome") == "merge" and s["changes"][key].get("fromProposal"):
            from . import proposals

            for doc in sorted(proposals.check_pending(db, s, key)):
                s.setdefault("proposalDocuments", {}).setdefault(doc, []).append(s["changes"][key]["item"])
        note = _review(s, b, actor)
        ontology_ref.guard(db, s)
        if b["outcome"] == "merge" and s.get("wiki") and defs.is_logic(s["changes"][key]["after"]):
            from . import wiki

            wiki.check(db, s, actor, definition={s["changes"][key]["after"].get("target")})
        return note
    if op == "confirm":
        require(b.get("checked") is True, "请确认业务问题、定义和执行范围")
        s["intake"] = prepared
        s["ack"] = _record(actor, hash=runs.authoring(s), why=short(b["why"], 900))
        return "确认当前业务定义"
    if op == "investigate":
        s.setdefault("investigations", []).append(prepared)
        return f"自主调查完成 · {len(prepared['findings'])} 项发现"
    if op == "trial":
        audit = prepared.pop("_investigation", None)
        if audit:
            s.setdefault("investigations", []).append(audit)
        s["attempts"].append(prepared)
        s.pop("proof", None)
        return "生成试做稿 · " + str(prepared["pages"]) + " 页"
    if op == "issue":
        s["issues"][prepared["id"]] = prepared
        s.pop("proof", None)
        return "标记问题 · 第 " + str(prepared["page"]) + " 页 · " + prepared["label"]
    if op in ("amend", "decideAmend"):
        return _amend(s, b, actor)
    if op in ("respond", "close"):
        require(not runs.amending(s["issues"][key]), "先复核预期更正")
    if op == "respond":
        i = s["issues"][key]
        require(i["status"] != "closed", "此问题已解决")
        i.update(status="recheck", response=_record(actor, why=short(b["why"], 900)))
        return "提交处理说明 · " + i["label"]
    if op == "close":
        i = s["issues"][key]
        reason = runs.closure_blocker(s, i)
        require(not reason, reason)
        i.update(
            status="closed",
            closure=_record(actor, why=short(b["why"], 900), trial=(runs.trial_now(s) or {}).get("id")),
        )
        if i.get("feedback"):
            db.execute("UPDATE agent_feedback SET closed=? WHERE id=? AND issue=?", (now(), i["feedback"], i["id"]))
        return "复核关闭 · " + i["label"]
    if op == "proof":
        state = gates.previous(s, 3)
        require(state["canConfirmTrial"], "先解决所有问题并通过回放和防错检查")
        trial = runs.trial_now(s)
        decisions = applicability.confirm(store, db, s, trial, actor, b.get("wikiDecisions"))
        s["proof"] = _record(actor, id=trial["id"], why=short(b["why"], 800),
                             **({"wikiDecisions": decisions} if decisions else {}))
        recheck.baseline(s, "signed", s["proof"])
        return "确认试做结果"
    if op == "validate":
        from .overview import stamp

        applicability.recheck(store, db, s, actor, assessment=prepared)
        prepared["measurement"] = stamp(s, prepared, "independent")
        s.setdefault("sealedRuns", []).append(prepared)
        s["validation"] = prepared
        s.pop("witness", None)
        return "完成独立验收 · " + ("两项通过" if prepared["passed"] else "需复核")
    if op == "feedback":
        progress = gates.exercise(s, independent=True)
        require(progress["canReviewReport"], "请先完成本版独立验收")
        issue = _record(
            actor,
            id=uid("issue"),
            status="open",
            origin="validation",
            why=short(b["why"], 900),
            cause=b["cause"],
            label="独立验收反馈",
            definition=runs.definition(s),
            report=s["validation"]["id"],
        )
        require(issue["cause"] in runs.CAUSES, "请选择问题方向")
        s["issues"][issue["id"]] = issue
        s.pop("proof", None)
        return "独立验收问题回流"
    if op == "attest":
        progress = gates.previous(s, gates.TASK_KEYS.index("validation"))
        require(
            progress["canAttestReport"] and b.get("checked") is True,
            "本版未通过独立验收、尚未核实项目独立性或已经签认",
        )
        s["witness"] = _record(actor, report=progress["validation"], why=short(b["why"], 900))
        recheck.baseline(s, "witnessed", s["witness"])
        return "签认交付稿与本体验收"
    if op == "assign":
        require(
            key in s["items"]
            or key in s["issues"]
            or key in s.get("sessions", {})
            or key in study.suggestions(s)
            or key in gates.TASK_KEYS,
            "任务不存在",
        )
        name = short(b.get("name", ""), 60, empty=True)
        if name:
            require(
                any(m["name"] == name for m in repo.members(db, s["team"])),
                "请选择本团队的开发者",
            )
            s["tasks"][key] = _record(actor, name=name, why=short(b.get("why", ""), 380, empty=True))
        else:
            s["tasks"].pop(key, None)
        return "分配任务给 " + name if name else "取消任务分配"
    if op == "note":
        note = _record(actor, why=short(b["why"], 900), step=max(0, min(int(b["step"]), 5)))
        if b.get("investigation"):
            from .discovery import find

            report = find(s, b["investigation"])
            index = b.get("finding")
            require(report["digest"] == b.get("digest") and type(index) is int
                    and 0 <= index < len(report["findings"]), "请核对要复核的调查发现")
            note.update(investigation=report["id"], digest=report["digest"], finding=index,
                        step=1, simulated=bool(s["lab"] or s.get("simulationOnly")))
        s["notes"].append(note)
        return "补充协作说明"
    raise ValueError("未登记的构建操作")
