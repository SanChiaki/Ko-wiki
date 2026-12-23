"""The same predicates drive navigation, write authorization and release."""

from __future__ import annotations

from ...sources import fingerprint
from . import definitions as defs
from . import delivery, runs, study
from . import materials as docs

TITLES = ("明确交付", "整理资料", "核对业务理解", "试做与纠错", "独立验收", "审核与发布")
CRITERIA = (
    "确认使用者、交付内容、适用边界和验收标准。",
    "通用资料注明版本和适用范围，历史项目配齐输入与交付件。完成每组学习。",
    "核对学习候选、本体和交付定义，复核变更后确认本版。",
    "按原输入复现已报问题，核对受影响页面与例外，全部通过后由专家确认。",
    "用未参与学习的项目分别验证交付稿和本体。两项均通过且验收人签认。",
    "提交固定版本，由独立审核人检查依据和适用范围，发布负责人授权本团队使用。",
)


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


def ready(s):
    return bool(
        s.get("witness")
        and runs.verified(s)
        and s["witness"]["report"] == s["validation"]["id"]
        and s["validation"]["passed"]
    )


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
    if components and not grow:
        try:
            defs.provider(s)
        except ValueError as exc:
            err = str(exc)
    misses = [[], [], [], [], [], []]
    if not s["contract"]:
        misses[0].append("请先说明这版要交付什么")
    if not groups:
        misses[1].append("至少登记一份通用资料或一个历史项目")
    elif grow and (len(studies) < len(groups) or s.get("growth", {}).get("next")):
        progress = s.get("growth", {})
        misses[1].append(
            "请答复待确认的 DORA 访谈"
            if progress.get("waiting")
            else progress.get("nextLabel") or "请从历史交付开始试做"
        )
    elif len(studies) < len(groups):
        misses[1].append(f"还有 {len(groups) - len(studies)} 组资料待学习")
    if study.outstanding(s):
        misses[1].append("同一资料有多个版本，请说明适用范围或撤下旧版")
    if not components:
        misses[2].append("请先完成差异对照" if grow else "请选择生成交付件所用的组件")
    if err:
        misses[2].append(err)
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
        misses[2].append(f"还有 {len(waiting)} 项修改待他人复核")
    stale = sum(1 for r in s.get("impacts", {}).values() if not r.get("why"))
    if stale:
        misses[2].append(f"有 {stale} 条定义的原依据已撤下，请复核影响")
    confirmable = not any(misses[:3])
    if not prepared(s) and not grow:
        misses[2].append("请检查业务问题和本体，确认当前定义")
    if not trial:
        misses[3].append("当前版本尚未试做" if not s["attempts"] else "定义或输入已变更，请用新版重做")
    elif not runs.replay_ok(s):
        misses[3].append("仍有防错检查或原问题回放未通过")
    if any(runs.amending(i) for i in open_issues):
        misses[3].append("有试做预期更正等待另一位业务专家复核")
    if open_issues:
        misses[3].append(f"还有 {len(open_issues)} 个问题需要处理")
    if not trial or s.get("proof", {}).get("id") != trial["id"]:
        misses[3].append("等待业务专家确认试做结果")
    if grow and s.get("simulationOnly"):
        misses[4].append("模拟访谈仅供试做，需真实专家复核后另建正式候选")
    if not validation:
        misses[4].append(
            "需要独立项目和验收人" if not s.get("validation") else "本版或对照已变化，需重新验收"
        )
    elif not validation["passed"]:
        misses[4].append(
            "有要素等待人工判读"
            if validation["delivery"]["awaiting"]
            else "独立验收未通过，请核对扣分原因并回流"
        )
    elif not ready(s):
        misses[4].append("等待验收人签认两项结果")
    status = s["status"]
    if status == "draft":
        misses[5].append("请业务专家提交定稿")
    elif status == "review":
        misses[5].append("等待独立审核人确认适用范围和脱敏情况")
    elif status == "approved":
        misses[5].append("审核已通过，等待发布负责人开放给团队")
    cur = next((i for i, r in enumerate(misses) if r), 6)
    role = "expert"
    if cur == 4 or status == "review":
        role = "reviewer"
    elif status == "approved":
        role = "publisher"
    if cur == 6:
        role = "author"
    label = ("草稿", "资料整理中", "待确认定义", "仅可试做", "待独立验收", "可送审", "已发布")[cur]
    if s["status"] == "draft" and s["reviews"] and s["reviews"][-1]["status"] == "returned" and open_issues:
        label = "已退回"
    elif cur == 2 and waiting:
        label = "待复核变更"
    elif cur == 3 and open_issues:
        label = "待解决问题"
    elif cur == 4 and validation and not validation["passed"]:
        label = "待判读" if validation["delivery"]["awaiting"] else "验收未通过"
    elif cur == 5:
        label = {"review": "审核中", "approved": "可以发布"}.get(status, label)
    return {
        "step": min(cur, 5),
        "done": cur,
        "owner": role,
        "label": label,
        "groups": len(groups),
        "learned": len(studies),
        "pending": len(pending),
        "confirmable": confirmable,
        "changes": len(waiting),
        "unresolved": len(open_issues),
        "trial": trial and trial["id"],
        "validation": validation and validation["id"],
        "steps": [
            {
                "title": ("定义任务", "学习与试做", "本体图谱", "试做稿", "验证能力", "发布版本")[n]
                if grow
                else name,
                "criterion": (
                    "确认本版要解决的问题与交付目标。",
                    "对照真实交付，按需访谈。",
                    "查看对象类型、链接类型、函数和操作类型。",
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
