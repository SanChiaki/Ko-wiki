"""Readiness to run a draft and evidence required for release are independent."""

from __future__ import annotations

from ..agent.definition import check_prerequisites
from ..sources import fingerprint
from . import definitions as defs
from . import correction_checks, delivery, runs, study
from . import materials as docs

TASK_KEYS = ("scope", "sources", "definition", "trial", "validation", "release")
TITLES = ("明确交付", "整理资料", "核对业务理解", "试做与纠错", "独立验收", "审核与发布")
CRITERIA = (
    "确认使用者、交付内容、适用边界和验收标准。",
    "通用资料注明版本和适用范围，历史项目配齐输入与交付件。完成每组学习。",
    "核对学习候选、本体和交付定义，复核变更后确认本版。",
    "按原输入复现已报问题，核对受影响页面与例外，全部通过后确认。",
    "用未参与学习的项目分别验证交付稿和本体。两项均通过后签认。",
    "固定版本，审核依据、适用范围与脱敏情况，确认后发布给团队。",
)


class Need(str):
    """A missing item that also names the page action that settles it. Plain text everywhere else.

    Items without an action still open on their own release step, so none can be lost.
    """

    def __new__(cls, text, act="step", arg=""):
        item = super().__new__(cls, text)
        item.act, item.arg = act, arg
        return item


def signature(s):
    return fingerprint(
        [
            runs.validation_key(s),
            s["validation"]["id"],
            s.get("witness"),
            s["issues"],
            s["changes"],
            s["version"],
            s.get("submission", {}).get("ontology"),
            s.get("submission", {}).get("specHash"),
        ]
    )


def prepared(s):
    return s.get("ack", {}).get("hash") == runs.authoring(s)


def _check_inputs(items):
    # Draft cards must stay editable even when they cannot yet be sealed.
    decisions = {
        row["key"]: {"label": row["title"], "depends": []}
        for row in items.values()
        if row["kind"] == "decision"
    }
    for row in items.values():
        if (
            row["kind"] == "relation"
            and row.get("role") == "input"
            and row["start"] in decisions
            and row["target"] in decisions
        ):
            decisions[row["start"]]["depends"].append(row["target"])
    check_prerequisites(decisions)


def unpictured(validation):
    """An autonomous deck was graded before anyone could see its pages. A person cannot vote on that yet."""
    delivery = validation["delivery"]
    return bool(delivery.get("needsVisual") and delivery.get("visualState") == "unmeasured")


def unread(validation):
    """Pages whose sources nobody has checked. A passing score does not stand in for reading them."""
    return validation["delivery"].get("unreviewed", 0)


def ready(s):
    return bool(
        s.get("witness")
        and not correction_checks.blockers(s)
        and not correction_checks.trial_only(s)
        and runs.verified(s)
        and s["witness"]["report"] == s["validation"]["id"]
        and s["validation"]["passed"]
        and not unread(s["validation"])
    )


def _open_tasks(s, progress, pending, issues):
    """Keep assignments for audit, but close them when their underlying work is done."""
    if s["status"] != "draft":
        return []
    active = set(TASK_KEYS[progress:])
    active.update(i["id"] for i in issues)
    active.update(r["id"] for r in pending)
    active.update(k for k, r in s.get("sessions", {}).items() if r["status"] == "open")
    if progress <= TASK_KEYS.index("definition"):
        active.update(s["items"])
    return [key for key in s.get("tasks", {}) if key in active]


def runnable(s):
    """A portable candidate can run before interviews, acknowledgements and sign-off.

    Components and old learning engines still need their compiled configuration.
    The runtime enforces team access and the source separation on every call.
    """
    return bool(
        s["status"] == "draft" and s.get("mode") == "grow" and s.get("runtime")
        and s.get("contract") and s.get("connector") and s.get("learned")
    )


def exercise(s, *, independent=False):
    if not runnable(s):
        return previous(s, TASK_KEYS.index("validation" if independent else "trial"))
    _check_inputs(s["items"])
    return statuses(s)


def _step_view(s, n, current, explore):
    key = TASK_KEYS[n]
    if explore and key in ("trial", "validation"):
        return "open"
    if n <= current or key == "release" or (key == "trial" and s["attempts"]):
        return "open"
    if key == "definition" and s.get("connector") and s.get("growth", {}).get("next"):
        # Wording may be reviewed and rebased. A preview is never structural approval.
        return "preview"
    if key == "validation" and s.get("validation"):
        return "archived"
    return "locked"


def release_actions(s, actor, progress):
    """Commands for a developer. Each write checks the frozen state again."""
    status = s["status"]
    if status == "published":
        return ["fork"]
    ready_to_release = progress["done"] >= TASK_KEYS.index("release")
    if status == "draft":
        return ["submit"] if ready_to_release else []
    actions = ["return"]
    if actor.name == s["submission"]["by"]:
        actions.append("withdraw")
    if ready_to_release:
        actions.append({"review": "approve", "approved": "publish"}[status])
    return actions


def statuses(s):
    groups = docs.groups(s)
    studies = study.active(s)
    pending = study.pending(s)
    waiting = [c for c in s["changes"].values() if c["status"] == "pending"]
    linked = [
        c for c in study.suggestions(s).values() if c.get("resolution", {}).get("type") in ("adopt", "link")
    ]
    open_issues = [i for i in s["issues"].values() if i["status"] != "closed"]
    trial = runs.trial_now(s)
    validation = runs.verified(s)
    components = bool(s.get("connector"))
    err = None
    grow = s.get("mode") == "grow"
    progress = s.get("growth") or {}
    if components and not grow:
        try:
            defs.provider(s)
        except ValueError as exc:
            err = str(exc)
    misses = [[], [], [], [], [], []]
    if not s["contract"]:
        misses[0].append("请先说明这版要交付什么")
    if not groups:
        misses[1].append(Need("至少登记一份通用资料或一个历史项目", "workPane", "learn"))
    elif grow and (len(studies) < len(groups) or progress.get("next") or progress.get("waiting")):
        misses[1].append(
            Need(f"发布前需完成 {len({key for key, _ in progress['waiting']})} 组 DORA 访谈", "workPane", "gaps")
            if progress.get("waiting")
            else Need(progress.get("nextLabel") or "请从历史交付开始试做", "workPane", "learn")
        )
    elif len(studies) < len(groups):
        misses[1].append(f"还有 {len(groups) - len(studies)} 组资料待学习")
    if study.outstanding(s):
        misses[1].append(Need("同一资料有多个版本，请说明适用范围或撤下旧版", "workPane", "learn"))
    if not components:
        misses[2].append("请先完成差异对照" if grow else "请选择生成交付件所用的组件")
    if err:
        misses[2].append(err)
    explore = runnable(s)
    if grow and s.get("runtime"):
        try:
            _check_inputs(s["items"])
        except ValueError as exc:
            explore = False
            misses[2].append(str(exc))
    if not delivery.ready(s):
        misses[2].append("请核对交付定义，确认各版本的页序、主题和样本授权")
    if pending:
        misses[2].append(f"还有 {len(pending)} 条学习建议待取舍")
    if not linked and not grow:
        misses[2].append("至少核实一条候选与本版定义的关联")
    interviews = sum(1 for row in s.get("sessions", {}).values() if row["status"] == "open")
    if interviews:
        misses[2].append(f"有 {interviews} 次访谈等待补充或提交")
    if waiting:
        misses[2].append(Need(f"还有 {len(waiting)} 项修改待复核", "reviews"))
    stale = sum(1 for r in s.get("impacts", {}).values() if not r.get("why"))
    if stale:
        misses[2].append(f"有 {stale} 条定义或依据发生变化，请复核影响")
    misses[2].extend(Need(text, "workPane", "gaps") for text in correction_checks.blockers(s))
    if grow:
        from . import added_cases, wiki_update

        misses[2].extend(wiki_update.misses(s))
        misses[2].extend(added_cases.misses(s))
    confirmable = not any(misses[:3])
    confirmed = prepared(s)
    if not confirmed and (not grow or s.get("runtime")):
        misses[2].append(Need("请检查业务问题和本体，确认当前定义", "k-confirm"))
    if not trial:
        misses[3].append(Need("本版还没有纳入验证的运行" if not s["attempts"] else "定义或输入已变更，请用新版重做",
                              "workPane", "verify"))
    elif not runs.replay_ok(s):
        misses[3].append("仍有防错检查或原问题回放未通过")
    if any(runs.amending(i) for i in open_issues):
        misses[3].append("请复核试做预期更正")
    if open_issues:
        misses[3].append(f"还有 {len(open_issues)} 个问题需要处理")
    if trial and s.get("proof", {}).get("id") != trial["id"]:
        misses[3].append(Need("请确认试做结果", "proof"))
    restricted = correction_checks.trial_only(s)
    if restricted:
        misses[4].append("访谈授权仅限本次试验，不可正式签认或发布")
    if grow and s.get("simulationOnly"):
        misses[4].append(
            "演练工作区仅供试做，不能用于正式发布"
            if s["lab"] and not any(a.get("simulated") for a in s.get("growth", {}).get("answers", []))
            else "模拟访谈仅供试做，需真实专家复核后另建正式候选"
        )
    if not validation:
        misses[4].append(Need(
            "请使用独立项目进行验收" if not s.get("validation") else "本版或对照已变化，需重新验收",
            "validate" if {d["use"] for d in docs.pick(s, docs.SEALED)} == set(docs.SEALED) else "exam",
        ))
    elif not validation["passed"] and unpictured(validation):
        misses[4].append(Need("验收稿没有成品页图，请登记页图或启用本机渲染后重新验收", "validate"))
    elif not validation["passed"] or unread(validation):
        if validation["delivery"]["awaiting"]:
            misses[4].append(Need("有要素等待人工判读", "signSheet"))
        if unread(validation):
            misses[4].append(Need(f"还有 {unread(validation)} 页来源没有核对", "signSheet"))
        if not validation["passed"] and not validation["delivery"]["awaiting"]:
            misses[4].append(Need("独立验收未通过，请核对扣分原因并回流", "signSheet"))
    elif not ready(s):
        misses[4].append(Need("请签认两项验收结果", "attest"))
    status = s["status"]
    if status == "draft":
        misses[5].append("请提交定稿")
    elif status == "review":
        misses[5].append("请审核适用范围和脱敏情况")
    elif status == "approved":
        misses[5].append("审核已通过，请确认发布给团队")
    cur = next((i for i, r in enumerate(misses) if r), 6)
    label = ("草稿", "资料整理中", "待确认定义", "仅可试做", "待独立验收", "可送审", "已发布")[cur]
    if s["status"] == "draft" and s["reviews"] and s["reviews"][-1]["status"] == "returned" and open_issues:
        label = "已退回"
    elif cur == 1 and grow and s.get("growth"):
        label = "待访谈" if s["growth"].get("waiting") else "学习中"
    elif cur == 2 and waiting:
        label = "待复核变更"
    elif cur == 3 and open_issues:
        label = "待解决问题"
    elif cur == 4 and validation and (not validation["passed"] or unread(validation)):
        label = "待判读" if validation["delivery"]["awaiting"] or unread(validation) else "验收未通过"
    elif cur == 5:
        label = {"review": "审核中", "approved": "可以发布"}.get(status, label)
    can_review = bool(status == "draft" and validation and (explore or cur >= TASK_KEYS.index("validation")))
    can_sign = cur >= TASK_KEYS.index("validation") and not restricted and not s.get("simulationOnly")
    report_delivery = validation["delivery"] if validation else {}
    return {
        "step": min(cur, 5),
        "done": cur,
        "owner": "user" if cur == 6 else "developer",
        "label": label,
        "groups": len(groups),
        "learned": len(studies),
        "pending": len(pending),
        "confirmable": confirmable,
        "prepared": confirmed,
        "canRunTrial": status == "draft" and (explore or cur >= TASK_KEYS.index("trial")),
        "canEvaluate": status == "draft" and (explore or can_sign),
        "canReviewReport": can_review,
        "canAttestReport": can_review and can_sign and validation["passed"] and not unread(validation) and not ready(s),
        "needsReading": can_review and bool(report_delivery.get("awaiting") or report_delivery.get("unreviewed")),
        "canExportTrial": explore and not s.get("ontologyLock"),
        "openTasks": _open_tasks(s, cur, pending, open_issues),
        "changes": len(waiting),
        "unresolved": len(open_issues),
        "trial": trial and trial["id"],
        "canConfirmTrial": status == "draft" and cur >= 3 and runs.passed_attempt(trial) and not open_issues,
        "closable": [i["id"] for i in open_issues if not runs.closure_blocker(s, i)],
        "validation": validation and validation["id"],
        "steps": [
            {
                "key": TASK_KEYS[n],
                "view": _step_view(s, n, cur, explore),
                "title": ("交付目标", "资料与访谈", "本体图谱", "版本验证", "独立评测", "发布版本")[n]
                if grow
                else name,
                "criterion": (
                    "确认本版要解决的问题与交付目标。",
                    "对照真实交付，按需访谈。",
                    "核对对象、关系、决策与动作。",
                    "核对当前输入下的结果及来源。",
                    CRITERIA[4],
                    CRITERIA[5],
                )[n]
                if grow
                else CRITERIA[n],
                "missing": misses[n],
                "done": n < cur,
            }
            for n, name in enumerate(TITLES)
        ],
    }


def previous(s, n):
    state = statuses(s)
    if state["done"] < n:
        raise ValueError(state["steps"][state["done"]]["missing"][0])
    return state


def can_ack(s):
    state = previous(s, 2)
    if not state["confirmable"]:
        raise ValueError(state["steps"][2]["missing"][0])
