"""Evaluate the actual artifacts, not an outline or the model's self-rating."""

from __future__ import annotations

import os
import re

from ..registry import digest
from ..sources import fingerprint
from . import canvas
from .artifacts import companion, native, output_review, scene

# A reading aid only. Never infer a business fact, approve a judgment or
# mutate the model's decision based on a word match.
_QUALIFIED = re.compile(
    r"(?<![无不])(?:待核|待确认|待补|待定|未确认|尚不明确|暂估|尚未核实|无法确认)"
    r"|\b(?:TBD|unconfirmed|pending verification|to be confirmed)\b",
    re.IGNORECASE,
)


def serialize(project, view):
    return {
        fmt: (
            scene.powerpoint(project, view)
            if fmt == "pptx"
            else companion.render(project, fmt, rendered=view)
        )
        for fmt in project["deliveryPlan"]["formats"]
    }


def revision(project):
    """People can edit a title or drag a shape. Both invalidate the previous preview."""
    return fingerprint(
        [project.get(k) for k in ("records", "pages", "deliveryPlan", "registers")]
    )


def report(project, graph, *, rendered=None, exports=None, render_check=None):
    view = rendered if rendered is not None else canvas.resolve(project)
    files = exports if exports is not None else serialize(project, view)
    audit = output_review.inspect_files(project, view, files)
    layout = native.review_scene(view)
    trace = view["trace"]
    issues = []

    def issue(kind, text, token=None, *, severity="error", page=None, related=()):
        issues.append(
            {
                "kind": kind,
                "reason": text[:600],
                "severity": severity,
                "token": token,
                "page": trace.get(token, {}).get("page", page),
                **({"related": list(related)} if related else {}),
            }
        )

    for kind, labels in (("file", audit["errors"]), ("layout", layout["errors"])):
        for label in labels:
            # Match complete identifiers. A prefix such as p1/t is not p1/title.
            tokens = [word for word in label.split() if word in trace]
            issue(kind, label, tokens[0] if tokens else None, related=tokens[1:])
    for hit in layout["crossings"]:
        issue(
            "layout",
            f"第 {hit['page']} 页连线 {hit['line']} 穿过其他内容框 {hit['through']}，请核对文字遮挡或调整位置。",
            hit["line"],
            severity="review",
            page=hit["page"],
            related=[hit["through"]],
        )
    if render_check is None:
        render_check = os.getenv("KOWIKI_AGENT_RENDER_CHECK") == "1"
    printed = {"status": "disabled"}
    if "pptx" not in files or not any(
        i.get("cell") for p in view["pages"] for i in p["items"]
    ):
        printed = {"status": "not_applicable"}
    elif render_check:
        from .artifacts.render_check import inspect

        printed = inspect(files["pptx"], view)
        if printed["status"] != "checked":
            issue("render", printed["reason"], severity="review")
        else:
            if printed["matched"] != printed["cells"]:
                issue(
                    "render",
                    "有单元格未能匹配到渲染后的文字，请核对原生表格。",
                    severity="review",
                )
            for item in printed["drift"]:
                issue(
                    "render",
                    f"表格实际换行后文字越过单元格约 {item['offset']} 像素，请精简、加宽或增加行高。",
                    item["token"],
                    severity="error" if item["offset"] >= 8 else "review",
                )
    for label in list(dict.fromkeys(layout["warnings"] + audit["warnings"]))[:24]:
        issue(
            "notice",
            label,
            next((word for word in label.split() if word in trace), None),
            severity="notice",
        )
    reach = {}
    direct = {}
    pending = set()
    for token, t in trace.items():
        for key in t["path"]:
            fact = view["facts"][key]
            if fact.get("staleBy") or fact.get("supersededBy"):
                continue
            reach.setdefault(key, []).append(token)
            if key in t["direct"]:
                direct.setdefault(key, []).append(token)
            if view["facts"][key].get("pending"):
                pending.add(key)

    qualifiers = {}
    for key in reach.keys() - pending:
        fact = view["facts"][key]
        if fact.get("kind") != "decision":
            continue
        if match := _QUALIFIED.search(str(fact.get("value", ""))):
            qualifiers[key] = match.group(0)
    for key, phrase in sorted(qualifiers.items()):
        issue(
            "qualification",
            f"{view['facts'][key]['label']} · 判断文字含「{phrase}」，记录未标为待核。请确认限制条件及影响范围。",
            (direct.get(key) or reach[key])[0],
            severity="review",
        )

    def references(keys):
        # A dependency may be cited throughout the deliverable. Open the page
        # that actually states the finding before any dependent summaries.
        explicit = list(dict.fromkeys(t for key in keys for t in direct.get(key, ())))
        all_refs = list(
            dict.fromkeys([*explicit, *(t for key in keys for t in reach[key])])
        )
        pages = sorted({trace[t]["page"] for t in all_refs})
        primary = sorted({trace[t]["page"] for t in explicit})
        return {
            "records": keys,
            "tokens": all_refs[:12],
            "pages": pages,
            "directPages": primary,
            "indirectPages": [n for n in pages if n not in primary],
            "pending": bool(pending.intersection(keys)),
            "wordingReview": any(key in qualifiers for key in keys),
        }

    for key in sorted(pending):
        issue(
            "pending",
            f"待核依据 · {view['facts'][key]['label']}",
            (direct.get(key) or reach[key])[0],
            severity="review",
        )
    if audit.get("projectedRecords"):
        projected = audit["projectedRecords"]
        for key in projected:
            reach.setdefault(key, [])
        missing = {k for k in projected if view["facts"][k].get("pending")} - pending
        if missing:
            pending.update(missing)
            issue("pending", f"原件引用的 {len(missing)} 个字段为空，请复核缺失含义。", severity="review")
    for item in audit["traceability"]["withoutSource"][:40]:
        issue("evidence", "没有可回读的原始资料位置", item["token"], severity="review")
    for pg in view["pages"]:
        for item in pg["items"]:
            token = item["token"]
            t = trace[token]
            if item.get("origin", {}).get("type") in ("manual", "model") and not item[
                "origin"
            ].get("reviewed"):
                issue(
                    "edit",
                    "改写后的内容需重新核对原判断和依据",
                    token,
                    severity="review",
                )
            # References support a statement but do not verify literal quantities in it.
            literal = scene.TOKEN.sub("", item.get("text", ""))
            if (
                "chart" not in item
                and re.search(r"\d", literal)
                and not item.get("autoPage")
            ):
                issue(
                    "literal",
                    "含手写数字或标识，未自动核实该部分是否与输入一致",
                    token,
                    severity="review",
                )
    decisions = []
    for decision, d in graph.get("decisions", {}).items():
        matches = [k for k in reach if view["facts"][k].get("object") == decision]
        decisions.append(
            {
                "id": decision,
                "label": d["label"],
                **references(matches),
                "status": "unused"
                if not matches
                else "pending"
                if pending.intersection(matches)
                else "cited",
            }
        )
    coverage = []
    for key, requirement in graph.get("requirements", {}).items():
        cited = [
            name
            for name in reach
            if key in (view["facts"][name].get("judgment") or {}).get("covers", ())
        ]
        question = requirement.get("question") or requirement.get("label") or key
        coverage.append(
            {
                "id": key,
                "question": question,
                **references(cited),
            }
        )
        if not cited:
            issue(
                "coverage",
                "尚未找到明确回答此要求的决策引用 · " + question,
                severity="review",
            )
    if not reach:
        issue("evidence", "交付内容未引用任何数据依据")
    elif not any(f.get("evidence") for k, f in view["facts"].items() if k in reach):
        issue("evidence", "交付物没有连到原始输入，不能作为有据结论")
    if decisions and not any(d["records"] for d in decisions):
        issue(
            "decision", "尚未引用已定义的判断，请核对本项目是否适用", severity="review"
        )
    binding = project.get("deliveryPlan", {}).get("worksheet")
    if graph.get("rowPlan") and not binding:
        issue("file", "当前版本要求的逐行工作表绑定缺失")
    if binding:
        trial = binding["policy"].get("plan")
        for warning in binding.get("unmatched", []):
            issue("unmatched", warning, severity="review")
        if trial != graph.get("rowPlan") or project["deliveryPlan"]["formats"] != ["xlsx"]:
            issue("file", "逐行工作表与本次版本或文件格式不一致")
        if trial:
            issue("trial", f"仅作逐行试算，待核判断 {trial['untested']} 项。推导适用性、补充条件与说明仍需复核。",
                  severity="review")
            if binding.get("annotations"):
                unresolved = sum(bool(v.get("unresolved")) for v in binding["annotations"])
                if unresolved:
                    issue("trial", f"{unresolved} 行未找到可复现当前数值的共同假设，须人工核对前提")
                issue("trial", "列名引用来自历史同列的观察。假设只说明代入后可复现本行数值，须核对含义及可行性。",
                      severity="review")
        else:
            issue("proposal", "逐行推导由模型提出，需独立核实假设与适用条件。", severity="review")
    if not audit["ok"] and not audit["errors"]:
        issue("file", "文件回读未完成")
    errors = [x for x in issues if x["severity"] == "error"]
    counts = {
        k: sum(x["severity"] == k for x in issues)
        for k in ("error", "notice", "review")
    }
    issues.sort(key=lambda row: ("error", "review", "notice").index(row["severity"]))
    result = {
        "format": "ko-agent-review/1",
        "basis": revision(project),
        "status": "blocked" if errors else "review",
        "counts": counts,
        "issues": issues[:120],
        "omitted": max(0, len(issues) - 120),
        "fileCheck": audit,
        "layout": layout,
        "renderCheck": printed,
        "evaluatedRevision": project["rev"],
        "decisions": decisions,
        "requirements": coverage,
        "artifacts": {
            k: {"sha256": digest(v), "bytes": len(v)} for k, v in files.items()
        },
        "active": list(reach),
        "pending": sorted(pending),
        "wordingReview": dict(sorted(qualifiers.items())),
        "businessAccepted": False,
        "scope": "已检查可编辑成品、版面和证据路径。业务口径与适用范围须由人复核。未提供独立答案，不计还原分。",
    }
    if binding and binding.get("unmatched"):
        result["unmatched"] = binding["unmatched"]
    return result, files, view


def _repair_targets(report, view):
    """Return just the editable context for actionable findings on the latest readback."""
    missing = {
        row["token"] for row in report["fileCheck"]["traceability"]["withoutSource"]
    }
    targets = {}
    for problem in report["issues"]:
        if problem["kind"] not in ("layout", "file", "render", "evidence"):
            continue
        tokens = [problem["token"], *problem.get("related", ())]
        for token in tokens:
            if token and token in view["trace"]:
                targets.setdefault(token, set()).update(t for t in tokens if t != token)
    for token in sorted(missing):
        targets.setdefault(token, set())
    if not targets:
        return [], 0
    items = {
        i["token"]: i
        for p in view["pages"]
        for i in p["items"]
        if i["token"] in targets
    }
    rows = []
    for token, related in list(targets.items())[:10]:
        item = items[token]
        row = {
            "token": token,
            "page": view["trace"][token]["page"],
            "kind": "chart" if "chart" in item else item["kind"],
            "box": [item[k] for k in ("x", "y", "w", "h")],
            "size": item["size"],
            "text": item["text"][:160],
            "refs": item["deps"][:12],
        }
        if len(item["text"]) > 160 or len(item["deps"]) > 12:
            row["truncated"] = True
        if token in missing:
            row["missingSource"] = True
        if related:
            row["related"] = sorted(related)[:4]
        if item["kind"] == "line":
            # The stored placeholder box of a connector is not its position.
            x, y, u, v = item["points"]
            row.update(
                box=[min(x, u), min(y, v), round(abs(u - x), 2), round(abs(v - y), 2)],
                points=item["points"],
                endpoints=view["trace"][token]["endpoints"],
            )
        if item["kind"] == "line" or "chart" in item:
            row["requiresDraft"] = True
        elif item.get("cell"):
            row["fixedCell"] = True
        rows.append(row)
    return rows, len(targets) - len(rows)


def summary(report, *, view=None):
    check = report["fileCheck"]
    tr = check["traceability"]
    decisions = report["decisions"]
    issues = report["issues"]
    feedback = {}
    if view is not None:
        # The complete audit stays intact. On the model turn, avoid repeating
        # unused definitions, requirement text, and duplicate notice strings.
        decisions = [d for d in decisions if d["status"] != "unused"]
        notices = [i for i in issues if i["severity"] == "notice"]
        issues = [
            i for i in issues if i["kind"] != "coverage" and i["severity"] != "notice"
        ] + notices[:2]
        active = set(report["active"])
        targets, omitted = _repair_targets(report, view)
        feedback = {
            "repairTargets": targets,
            **({"repairTargetsOmitted": omitted} if omitted else {}),
            "unusedDecisions": len(report["decisions"]) - len(decisions),
            "unlinkedDecisions": [
                key
                for key, fact in view["facts"].items()
                if fact.get("kind") == "decision"
                and key not in active
                and not fact.get("staleBy")
                and not fact.get("supersededBy")
            ][:12],
        }
    return {
        "status": report["status"],
        "counts": report["counts"],
        "pages": report["layout"]["pages"],
        "formats": check["formats"],
        **({"alignment": check["alignment"]} if "alignment" in check else {}),
        "linked": tr["linked"],
        "elements": tr["elements"],
        "excludedTemplates": tr.get("excludedTemplates"),
        "decisions": [
            {k: d[k] for k in ("id", "status", "wordingReview") if k in d}
            for d in decisions[:60]
        ],
        "issues": issues[:14],
        "unmapped": [
            r["id"] for r in report.get("requirements", []) if not r["records"]
        ][:40],
        "note": report["scope"],
        **feedback,
    }
