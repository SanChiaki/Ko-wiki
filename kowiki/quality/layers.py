"""Read one frozen run at three levels, without changing its receipt or acceptance.

Callers own authorization and verification. Only named business checks can compare
a choice or an instance with an expectation. A successful tool invocation, an
adoption receipt and the native-file audit are different kinds of evidence.
"""

from __future__ import annotations

import json
from collections import Counter
from itertools import combinations

from openpyxl.utils import get_column_letter

from ..agent import adoption, delivery
from ..agent.review import revision
from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from . import business

FORMAT = "ko-layer-review/1"
LIMIT = 80


def _text(value):
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, separators=(", ", ": "))
    return value if len(value) <= 360 else value[:359] + "…"


def _row(label, actual, basis="", state="record"):
    return {"label": _text(label), "actual": _text(actual), "basis": _text(basis), "state": state}


def _layer(state, summary, note, rows=(), *, missing=False):
    # The overview must retain missing evidence beyond the row preview.
    gap = missing or state in ("pending", "missing", "stale") or any(r["state"] == "missing" for r in rows)
    return {"state": state, "summary": _text(summary), "note": _text(note), "rows": list(rows[:LIMIT]),
            "omitted": max(len(rows) - LIMIT, 0), "_gap": gap}


def _check(row, ref=None):
    state = "missing" if row["pass"] is None else "different" if row["pass"] is False else (
        "equivalent" if row["op"] == "oneOf" and len(row["expected"]) > 1 else "same"
    )
    if ref is not None:
        # The frozen business report owns both operands. Keep just the address
        # for drill-down, including when the original observation is missing.
        return {"label": row["label"], "check": ref, "state": state}
    reference = json.dumps(row["expected"], ensure_ascii=False)
    basis = ("可接受 " if row["op"] == "oneOf" else "预期 ") + reference
    actual = json.dumps(row["actual"], ensure_ascii=False) if "actual" in row else "未定位"
    path = row["path"][1:]
    if len(path) > 2 and path[0] in ("choices", "instances", "origins") and isinstance(path[1], int):
        section = {"choices": "选择", "instances": "实例", "origins": "来源"}[path[0]]
        path = [f"方案 {path[1] + 1} · {section}", *path[2:]]
    return _row(row["label"], actual, basis + " · " + " / ".join(map(str, path)), state)


def _business(evidence, checks, summary, note):
    if not checks:
        return _layer("pending" if evidence else "missing", summary, note, evidence)
    tested = list(checks)
    tested.sort(key=lambda r: r["state"] not in ("different", "missing"))
    missing = sum(r["state"] == "missing" for r in tested)
    failed = sum(r["state"] == "different" for r in tested)
    header = f"对照 {len(tested)} 项 · {failed} 项差异 · {missing} 项缺证"
    return _layer("different" if failed else "missing" if missing else "checked", header,
                  summary + "。仅核对所列判据，其独立性与覆盖范围仍需确认。", tested + evidence)


def _is_choice(fact):
    # Legacy workspaces store a direct decision fact without an Agent judgment.
    return bool(fact.get("judgment")) or fact.get("kind") == "decision"


def _subject(path, facts, named):
    """Identify the record actually tested, not the name of its business axis."""
    _, key, *parts = path
    if key in ("@scope", "@decision"):
        n = 2 if key == "@scope" else 1
        if (key, *parts[:n]) in named:
            field = parts[n:]
            if field == ["value"]:
                return "choice"
            if len(field) == 2 and field[0] == "results":
                return "result"
    elif key in facts and not parts:
        if _is_choice(facts[key]):
            return "choice"
        return "result" if facts[key].get("resultField") else "fact"
    return None


def _direct_checks(comparison, facts, submitted):
    """Index named checks from this submission. Never re-evaluate the original operands."""
    decisions, values, files = [], [], []
    if not comparison or submitted is not None and comparison.get("files") != submitted:
        return decisions, values, files
    named = set()
    for fact in facts.values():
        j = fact.get("judgment") or {}
        key = j.get("decision")
        if key and key == fact.get("object"):
            named.add(("@decision", key))
            named.add(("@scope", j.get("entity") or fact.get("scope"), key))
    for axis in business.AXES:
        for index, row in enumerate(comparison["axes"].get(axis, {}).get("rows", [])):
            subject = _subject(row["path"], facts, named)
            if subject is None:
                # Pending flags, inactive rows and unidentified subjects stay
                # in the original report. Do not claim they tested a choice.
                continue
            if axis == "consistency":
                target = files
            elif subject == "choice" and axis in ("decision", "constraint"):
                target = decisions
            elif subject == "result" or subject == "fact" and axis in ("calculation", "constraint"):
                target = values
            else:
                continue
            target.append(_check(row, [axis, index]))
    return decisions, values, files


def _file_evidence(native, checks):
    """Keep the file audit visible even when an independent delivery check fails."""
    if not checks or native["state"] == "skipped":
        return native
    # Reuse the original verdicts. Passing a text check never fills a missing file audit.
    linked = _business(native["rows"], checks, native["summary"], "")
    linked["omitted"] += native["omitted"]
    linked["_gap"] |= native["_gap"]
    if native["state"] == "different" or linked["state"] == "checked":
        linked["state"] = native["state"]
    linked["note"] = _text("交付一致" + linked["summary"] + "。" + native["note"])
    if native["state"] == "missing" and not native["rows"]:
        linked["summary"] = f"{len(checks)} 项字段检查 · 缺少整件回读"
    else:
        linked["summary"] = native["summary"] + f" · {len(checks)} 项交付一致检查"
    return linked


def _words(values):
    return " · ".join(f"{key} = {_text(value)}" for key, value in values.items())


def _selection(run, plan, parts):
    """Preserve every successful trial and the order of every selected list."""
    steps = [s for s in run.get("steps", []) if s.get("ok")]
    answers = {s["decisionDigest"]: s["answers"] for s in steps if s["tool"] == "decide" and s.get("answers")}
    trials = [s for s in steps if s["tool"] == "compute" and s.get("resultDigest")]
    drafts = [s for s in steps if s["tool"] == "draft" and s.get("adoption")]
    selected = [p["digest"] for p in parts]
    rows = []
    for i, part in enumerate(parts, 1):
        decision = part.get("decision", {})
        text = _words(decision.get("answers") or part.get("options", {}))
        mode = {"answers": "逐题选择", "policy": "引用策略", "advice": "引用建议"}.get(decision.get("mode"), "工具选项")
        if text:
            evidence = " · 取证 " + decision["evidence"][:12] if decision.get("evidence") else ""
            rows.append(_row(f"所选方案 {i}", text, f"{mode}{evidence} · 试算 {part['digest'][:16]}"))
    if use := run.get("adoption"):
        rows.append(_row("委托用途", adoption.USES.get(use.get("use"), "未记录"), use.get("question") or ""))
    cfg = adoption.settings((plan.get("binding") or {}).get("source", {})) or {}
    if cfg.get("method"):
        rows.append(_row("委托指定方法", _words(cfg["method"]), "对所有所选方案生效"))
    if cfg.get("vary"):
        rows.append(_row("委托要求对照", "、".join(cfg["vary"]), "对照方案须在所列问题上有区别"))
    seen, last = [], None
    trial_text = {s["resultDigest"]: _words(answers.get(s.get("decisionDigest")) or s.get("options", {}))
                  for s in trials}
    for step in drafts:
        ids = step["adoption"]["selected"]
        if not seen:
            kind = "首选"
        elif ids == last:
            kind = "重复采用"
        elif sorted(ids) == sorted(last):
            kind = "换序"
        else:
            kind = "选回" if ids in seen else "改选"
        if step is drafts[-1] and run.get("kind") == "delivery":
            kind += " · 末次"
        text = " / ".join(trial_text.get(k) or k[:16] for k in ids)
        rows.append(_row(f"第 {step['step']} 轮 · {kind}", text, "结果 " + step["resultDigest"][:16]))
        if check := step["adoption"].get("assessment"):
            rows.append(_row("采用检查", check["verdict"]["detail"], "仅说明宿主登记的目标，不计为独立验收"))
        seen.append(ids)
        last = ids
    repeats = Counter(s["resultDigest"] for s in trials)
    for step in trials:
        key = step["resultDigest"]
        if repeats[key] > 1:
            status = "同版试算" + (" · 结果选中" if key in selected else "")
        elif key in selected:
            status = "观察选中" if run.get("kind") == "selection" else "本稿采用"
        else:
            status = "曾采用" if any(key in ids for ids in seen) else "未采用"
        rows.append(_row(f"第 {step['step']} 轮 · {status}", trial_text[key] or "直接取表", "试算 " + key[:16]))
    return rows, len(trials), len(drafts)


def _choice(run, plan, parts, facts, checks):
    rows, trials, drafts = _selection(run, plan, parts)
    if run.get("kind") == "clarification":
        rows.insert(0, _row("暂停原因", run.get("gap") or "未提供说明", "、".join(run.get("questions", []))))
        summary = f"暂停确认 · 已试算 {trials} 次"
    elif parts:
        summary = f"{trials} 次试算 · {drafts} 次选案" if drafts else "本稿已选择结果"
    else:
        for key, fact in facts.items():
            if _is_choice(fact):
                j = fact.get("judgment") or {}
                refs = [facts.get(k, {}).get("label", k) for k in fact.get("parents", [])]
                basis = [fact.get("scope"), j.get("premises", fact.get("logic")), "、".join(refs)]
                rows.append(_row(j.get("title") or fact.get("label", key), j.get("outcome", fact.get("value")),
                                 " · ".join(str(v) for v in basis if v),
                                 "pending" if fact.get("pending") or j.get("status") == "unknown" else "record"))
        summary = f"{len(rows)} 条判断记录" if rows else "未记录本次业务取舍"
    has_decision = bool(rows) and (not parts or any(p.get("decision") or p.get("options") for p in parts))
    if instruction := plan.get("instruction"):
        rows.insert(0, _row("本次委托", instruction, run.get("scope", "")))
    if not has_decision and not checks:
        return _layer("missing", f"{trials} 次试算 · 未记录决策" if parts else summary,
                      "没有明示的业务取舍，不能据此推定决策正确。", rows)
    if parts:
        for key, item in plan["snapshot"].get("sources", {}).items():
            rows.append(_row("本次取证 · " + key, item["name"], item["location"] + " · " + item["sha"][:16]))
    return _business(rows, checks, summary, "需对照本次委托和可用证据，核实取舍、等价做法或暂停是否合理。")


def _instances(snapshot, binding, parts, *, collect=False):
    """Identify a record by scenario, dataset and declared primary key, never by row order alone."""
    fields, origins, rows = [], [], []
    count = 0
    source = binding["source"]
    for pos, part in enumerate(parts, 1):
        values, links = {}, {}
        for name, table in part["datasets"].items():
            spec = source["datasets"][name]
            key = spec["key"]
            values[name], links[name] = {}, {}
            if "covers" in spec:
                table_id, field = spec["covers"]
                src = snapshot["sources"][table_id]
                column = get_column_letter(source["inputs"][table_id].index(field) + 1)
                require([r[key] for r in table] == [r[field] for r in src["rows"]], "所选主键与原表不符")
            require(len(table) == len({r[key] for r in table}), "所选主键重复")
            for i, row in enumerate(table):
                identity = row[key]
                count += 1
                basis = "未声明与原表逐项对应的主键"
                if "covers" in spec:
                    location = f"{src['sheet']}!{column}{i + 2}"
                    basis = f"原表主键 {identity} · {src['name']} · {location}"
                    if collect:
                        links[name][identity] = {"key": identity, "location": location, "sha": src["sha"]}
                if collect:
                    values[name][identity] = row
                if len(rows) < LIMIT:
                    text = _words({k: v for k, v in row.items() if k != key})
                    rows.append(_row(f"方案 {pos} · {name} / {key} = {identity}", text or identity, basis))
        fields.append(values)
        origins.append(links)
    return rows, count, fields, origins


def _objects(run, plan, facts, parts, checked, instances):
    if run.get("kind") == "clarification":
        return _layer("skipped", "暂停后未确定结果", "试算没有转为本次采用的业务对象。")
    if parts:
        rows, count, _, _ = instances
        result = _business(rows, checked, f"{len(parts)} 个方案 · {count} 条实例",
                           "按方案、结果集和主键区分。原表定位只说明标识对应，属性、业务关系和范围仍需独立复算。")
        result["omitted"] += count - len(rows)
        return result
    rows = []
    receipt = plan.get("instanceData")
    if receipt:
        rows.append(_row("实例索引", f"{receipt['total']} 个成员 · {receipt['bound']} 项属性绑定",
                         "取值摘要 " + receipt["sha"]))
    for key, fact in facts.items():
        j = fact.get("judgment") or {}
        if _is_choice(fact) and not j.get("results"):
            continue
        value = _words(j["results"]) if j else fact.get("value")
        if fact.get("unit") and not j:
            value = f"{_text(value)} {fact['unit']}"
        location = [str(ev.get("name", ev.get("ref", ""))) + " " + str(ev.get("location", ""))
                    for ev in fact.get("evidence", [])[:3]]
        upstream = [facts.get(k, {}).get("label", k) for k in fact.get("parents", [])[:6]]
        scope = j.get("targets") or [fact.get("instance") or fact.get("scope")]
        basis = [*location, *upstream, *scope]
        rows.append(_row(fact.get("label", key), value, " · ".join(str(b) for b in basis if b),
                         "pending" if fact.get("pending") else "record"))
    summary = f"{receipt['total']} 个成员 · " if receipt else ""
    summary += f"{len(rows) - bool(receipt)} 条引用记录" if rows else "缺少所选实例或取值记录"
    return _business(rows, checked, summary, "按本稿引用列出取值和上游依据，未指定对象的判断不分配给成员。")


def _alignment(run, plan, alignment, formats, rows, comparable):
    """Compare the selected result as well as the pairwise overlaps."""
    snapshot = plan.get("snapshot") or {}
    version = snapshot.get("digest")
    status = alignment.get("matchesResult")
    missing = type(status) is not bool or not alignment.get("fields")
    different = status is False
    for actual, expected in [(alignment.get("resultDigest"), version), (run.get("resultDigest"), version),
                             (alignment.get("definitionDigest"), fingerprint(plan["binding"]) if plan.get("binding") else None)]:
        if not actual or not expected:
            missing = True
        elif actual != expected:
            different = True
            rows.append(_row("版本摘要冲突", actual, "预期 " + expected, "different"))
    rows.append(_row("选版对照", f"共回读 {alignment.get('fields', '未知')} 处",
                     version or "缺少所选版本",
                     "different" if different else "missing" if missing else "matched"))
    pairs = alignment.get("pairs", [])
    expected = set(combinations(sorted(formats), 2))
    if expected:
        missing |= type(alignment.get("consistent")) is not bool
        different |= alignment.get("consistent") is False
    if len(pairs) != len(expected) or {tuple(p.get("formats", [])) for p in pairs} != expected:
        missing = True
        rows.append(_row("跨件对照", f"记录 {len(pairs)} 组", f"需覆盖 {len(expected)} 组文件组合", "missing"))
    for pair in pairs:
        fmt = pair.get("formats", [])
        name = " ↔ ".join(fmt).upper()
        # "shared" counts expected keys. If a file could not be read, the
        # alignment audit counts all those keys as absent, not observed values.
        unread = [key.upper() for key in fmt if key not in comparable]
        if unread:
            missing = True
            rows.append(_row(name, "缺少可比较的回读证据",
                             "、".join(unread) + " 未取得同版字段，无法判断逐项差异", "missing"))
            continue
        equal, shared = pair.get("equal"), pair.get("shared")
        absent = (type(shared) is not int or shared <= 0 or type(equal) is not int
                  or not 0 <= equal <= shared or type(pair.get("differences")) is not list)
        conflict = bool(pair.get("differences")) or not absent and equal != shared
        different |= conflict
        missing |= absent
        keys = "、".join(" / ".join(map(str, key)) for key in pair.get("differences", []))
        basis = "缺失或不同的字段 · " + keys if keys else "按结果集、主键和字段去重"
        rows.append(_row(name, "缺少共同字段或逐项对照" if absent else f"{equal} / {shared} 处相同",
                         basis,
                         "different" if conflict else "missing" if absent else "matched"))
    return different, missing


def _files(run, plan, review, submitted):
    if run.get("kind") in ("clarification", "selection"):
        return _layer("skipped", "未生成文件", "本次只保留选案或暂停记录，没有运行文件回读。")
    audit = review.get("fileCheck") or {}
    artifacts, reads = review.get("artifacts", {}), audit.get("files", {})
    formats = audit.get("formats", [])
    if not audit or not formats or submitted is not None and submitted != {
        k: item.get("sha256") for k, item in artifacts.items()
    }:
        return _layer("missing", "缺少同版回读", "未找到覆盖本次送验原件的同版检查记录，不能沿用其他稿件。")
    alignment = audit.get("alignment") or {}
    bound = bool(run.get("resultDigest") or plan.get("snapshot") or alignment)
    rows = []
    missing = (type(audit.get("ok")) is not bool or len(set(formats)) != len(formats)
               or set(formats) != set(artifacts) or set(formats) != set(reads)
               or set(formats) != set(plan.get("formats", formats)))
    # Separate file fidelity from later content-coverage blockers in the full audit.
    different = audit.get("fileConsistent", audit.get("ok")) is False
    if different and audit.get("errors"):
        rows.append(_row("成品核对", audit["errors"][0], "请对照本稿的检查记录。", "different"))
    comparable = set()
    if bound:
        comparable = {
            fmt for fmt, read in reads.items()
            if type(read.get("fields")) is int and read["fields"] > 0
            and read.get("sha256") and read["sha256"] == artifacts.get(fmt, {}).get("sha256")
        }
        conflict, absent = _alignment(run, plan, alignment, formats, rows, comparable)
        missing |= absent
        different |= conflict
    steps = [s for s in run.get("steps", []) if s.get("ok")]
    draft = max((s["step"] for s in steps if s.get("tool") == "draft"), default=0)
    for fmt in formats:
        read, item = reads.get(fmt, {}), artifacts.get(fmt, {})
        sha = item.get("sha256")
        errors = read.get("errors", [])
        absent = (not sha or type(read.get("ok")) is not bool or not read.get("sha256")
                  or bound and fmt not in comparable)
        conflict = (read.get("ok") is False or errors or read.get("mismatchCount")
                    or sha and read.get("sha256") and read["sha256"] != sha
                    or item.get("bytes") and read.get("bytes") and item["bytes"] != read["bytes"])
        missing |= absent
        different |= bool(conflict)
        text = f"回读 {read['fields']} 处" if "fields" in read else "原生文件回读"
        inspected = [str(s["step"]) for s in steps if s.get("tool") == "inspect" and s["step"] > draft
                     and s.get("file") == fmt and sha and s.get("fileDigest") == sha]
        if inspected:
            text += " · 第 " + "、".join(inspected) + " 轮查看"
        rows.append(_row(fmt.upper(), " · ".join(errors) or text, sha or "未记录文件摘要",
                         "different" if conflict else "missing" if absent else "matched"))
    note = "逐件对照所选结果。跨件相同仍可能一起写错。" if bound else "各件分别对照本次工作稿，未单独比对结果集或跨件字段。"
    if len(formats) == 1:
        note = ("对照所选结果。" if bound else "对照本次工作稿。") + "单件无需跨件对照。"
    pairs = alignment.get("pairs", [])
    scope = f"{len(pairs)} 组跨件对照" if pairs else "对照所选结果" if bound else "对照工作稿"
    return _layer("different" if different else "missing" if missing else "matched",
                  f"{len(formats)} 件 · {scope}", note, rows, missing=missing)


def _assemble(run, layers):
    ids = ("L1", "L2", "L3")
    states = {k: v["state"] for k, v in zip(ids, layers, strict=True)}
    return {
        "format": FORMAT, "businessAccepted": False, "run": run.get("id", ""),
        "result": run.get("resultDigest", ""), "scope": _text(run.get("scope", "")),
        "stage": "incomplete" if run.get("kind") == "delivery" and run.get("incomplete") else run.get("kind", ""),
        "layers": layers,
        "firstDifference": next((k for k in ids if states[k] == "different"), ""),
        "gaps": [k for k, layer in zip(ids, layers, strict=True) if layer.pop("_gap")],
    }


def _report(run, plan, review, facts, *, checks=(), comparison=None, submitted=None, evidence=None):
    snapshot = plan.get("snapshot") or {}
    binding = plan.get("binding") or {}
    parts = snapshot.get("results", [snapshot] if snapshot else [])
    active = {k: facts[k] for k in review.get("active", []) if k in facts
              and not (facts[k].get("staleBy") or facts[k].get("supersededBy"))}
    if parts:
        require(binding.get("source") and snapshot["digest"] == run.get("resultDigest")
                and snapshot["schema"] == fingerprint(binding["source"])
                and snapshot["digest"] == fingerprint({k: v for k, v in snapshot.items() if k != "digest"}),
                "选案、运行与交付定义不一致")
        instances = _instances(snapshot, binding, parts, collect=bool(checks))
    else:
        instances = ([], 0, [], [])
    if checks:
        business.validate(checks)
        for row in checks:
            _, name, *path = row["path"]
            choice = (name == "action" and not path or name == "choices" and len(path) == 3
                      and type(path[0]) is int and path[1] in ("answers", "options") and isinstance(path[2], str))
            value = (len(path) == 4 and type(path[0]) is int and all(isinstance(k, str) for k in path[1:])
                     and (name == "instances" or name == "origins" and path[-1] in ("key", "sha", "location")))
            require(row["axis"] == "decision" and choice or
                    row["axis"] == "calculation" and row["op"] == "eq" and value,
                    "选案只支持核对是否暂停、采用答案与选项、实例字段或原表标识")
        actual = {"choices": [{"answers": p.get("decision", {}).get("answers", {}), "options": p["options"]}
                              for p in parts], "instances": instances[2], "origins": instances[3]}
        if run.get("kind") == "clarification" or parts:
            actual["action"] = "pause" if run.get("kind") == "clarification" else "choose"
        evaluated = business.evaluate({"facts": actual}, checks)
        if evidence is not None:
            evidence.update(evaluated)
        axes = evaluated["axes"]
        decisions = [_check(row) for row in axes["decision"]["rows"]]
        values = [_check(row) for row in axes["calculation"]["rows"]]
        file_checks = []
    else:
        decisions, values, file_checks = _direct_checks(comparison, active, submitted)
    try:
        files = _files(run, plan, review, submitted)
    except (KeyError, TypeError, IndexError, AttributeError):
        files = _layer("missing", "回读记录不完整", "未找到可核对的同版文件记录。")
    files = _file_evidence(files, file_checks)
    if not parts and (run.get("resultDigest") or run.get("kind") == "selection"):
        absent = [_layer("missing", "缺少所选结果", "无法确定采用的方案和实例。") for _ in range(2)]
        return _assemble(run, [*absent, files])
    return _assemble(run, [
        _choice(run, plan, parts, active, decisions),
        _objects(run, plan, active, parts, values, instances),
        files,
    ])


def observe(result, *, binding=None, checks=(), with_evidence=False):
    """Preview an authorized Run.finish() result or a separately verified selection.

    Optional checks use the business evaluator's row format. The host retains the
    independent expectations and the receipts. No model calls, approvals or writes.
    With with_evidence=True, return (preview, full business report or None).
    Keep both private to evaluation. The bounded preview is not an acceptance record.
    """
    project = result.get("project") or {}
    plan = project.get("deliveryPlan") or {}
    if result.get("selection"):
        require(binding, "请提供当次选案的交付绑定")
        plan = {"snapshot": result["selection"], "binding": binding}
    elif binding and result["run"].get("kind") == "clarification":
        plan = {"binding": binding}
    evidence = {} if with_evidence else None
    view = _report(result["run"], plan, result.get("review") or {}, project.get("records", {}),
                   checks=checks, evidence=evidence)
    return (view, evidence or None) if with_evidence else view


def assessment(scope, plan, view, files, audit, comparison=None):
    """A fresh sealed build can have native checks but no portable Agent execution receipt."""
    artifacts = {fmt: {"sha256": digest(raw), "bytes": len(raw)} for fmt, raw in files.items()}
    review = _native_review(view, audit, artifacts)
    run = {"kind": "assessment", "scope": scope}
    return project({"agentRun": run, "agentReview": review, "deliveryPlan": plan}, facts=view["facts"],
                   comparison=comparison, submitted={fmt: item["sha256"] for fmt, item in artifacts.items()})


def _native_review(view, audit, artifacts):
    active = dict.fromkeys(k for t in view["trace"].values() for k in t["path"])
    return {"active": list(active), "fileCheck": audit, "artifacts": artifacts}


def trial(saved, view, *, current=True):
    """Prefer the original receipt. Older Studio trials only kept a native file audit."""
    refs = {"pptx": saved.get("deck"), **saved.get("additionalFiles", {})}
    if saved.get("agentReview"):
        submitted = {fmt: refs.get(fmt) for fmt in saved["agentReview"].get("artifacts", {})}
        report = project(saved, facts=view["facts"], current=current, submitted=submitted)
        if saved.get("agentRun", {}).get("wikiReview"):
            report["stage"] = "trial"
        return report
    audit = saved.get("outputReview") or {}
    artifacts = {fmt: {"sha256": refs.get(fmt)} for fmt in audit.get("formats", [])}
    run = {"kind": "trial", "scope": saved.get("scope", "")}
    return project({**saved, "agentRun": run, "agentReview": _native_review(view, audit, artifacts)},
                   facts=view["facts"], current=current)


def project(saved, *, facts=None, current=None, comparison=None, submitted=None):
    """Read a project/attempt. Only the assessor supplies checks on its own frozen submission."""
    run = saved.get("agentRun") or {}
    review = saved.get("agentReview") or {}
    try:
        if current is None and "records" in saved and "pages" in saved and review:
            current = review.get("basis") == revision(saved)
            if run.get("resultDigest"):
                current = current and delivery.current_inputs(run, saved)
        if current is False:
            return _assemble(run, [_layer("stale", "已变更 · 待复查", "上次评测与当前工作稿、输入或选版不一致。")
                                   for _ in range(3)])
        return _report(run, saved.get("deliveryPlan") or {}, review,
                       saved.get("records", {}) if facts is None else facts,
                       comparison=comparison, submitted=submitted)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        # A partial legacy receipt must neither block access to the draft nor look successful.
        return _assemble(run, [_layer("missing", "原记录不完整", "无法关联同一版证据。") for _ in range(3)])
