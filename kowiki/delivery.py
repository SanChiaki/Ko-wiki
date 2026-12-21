"""Resolve project references once and replay them against a separate acceptance set."""
from __future__ import annotations

import json

from . import registry
from .decisions import Book, scope_of
from .ontology import qualify, require, text, values_match
from .sources import Sources, fingerprint, query

KINDS = ("mapping", "fact", "record", "pending", "proposal")


def _citations(sources, inputs, evidence):
    require(isinstance(evidence, list), "evidence 需要列表")
    found, errors = [], []
    for ref in evidence:
        try:
            require(isinstance(ref, dict) and text(ref.get("ref")), "证据需指定 ref")
            # A local name resolves through this case only. Never choose a latest version.
            name = inputs.get(ref["ref"], ref["ref"])
            require(name in inputs.values(), f"证据未绑定本次输入 {name}")
            found.append(sources.verify({**ref, "ref": name}, runtime=True))
        except ValueError as exc:
            errors.append(str(exc))
    require(not errors, "\n".join(errors))
    return found


def _decision(book, app, sources, inputs, question, scope, rid):
    require(text(rid) and "object" in question, "使用决策时需提供记录号和问题所对应的对象")
    key = sources.project, rid
    require(book.current(key), f"{rid} 需要本项目已确认且仍有效的记录")
    record = book.rows[key]
    require(scope_of(record) == scope and record["decision"] == qualify(app.module, question["object"]),
            f"{rid} 的范围或决策对象不符")
    seen, todo, chain = set(), [key], []
    for current in todo:
        if current in seen:
            continue
        seen.add(current)
        row = book.rows[current]
        require(book.current(current) and row["lock"] == app.selection["lock"],
                f"{row['id']} 或其前提不属于本次锁定版本")
        refs = [{**e, "ref": e["source"] + "@" + e["version"]} for e in row["evidence"]]
        chain.append({"id": row["id"], "sha256": fingerprint(row), "rationale": row["rationale"],
                      "evidence": _citations(sources, inputs, refs),
                      "assumptions": row.get("assumptions", []), "uncertainties": row.get("uncertainties", [])})
        todo.extend(sorted(book.premises[current]))
    # Keep explicit references on the verified head. Its premises may have made
    # different choices. A selected action is not an execution receipt.
    result = {"value": record["result"], "record": rid, "chain": chain}
    if record.get("methods"):
        result["methods"] = list(record["methods"])
    if record.get("chose"):
        result["chose"] = qualify(record["decision"].split(".")[0], record["chose"])
    return result


def _resolve(app, sources, inputs, question, scope, row, book):
    kinds = set(row).intersection(KINDS)
    require(len(kinds) == 1, f"每项须选一种来源 {KINDS}")
    kind = kinds.pop()
    extra = {"evidence", "rationale"} if kind in ("pending", "proposal") else set()
    if kind in ("fact", "mapping"):
        extra.add("supports")
    require(not row.keys() - {"scope", "question", kind} - extra, f"{kind} 含未使用字段")
    value = row[kind]
    result = {"question": row["question"], "scope": row["scope"], "kind": kind}
    if "supports" in row:
        result["supports"] = registry.identifier(row["supports"])
    if kind in ("pending", "proposal"):
        refs = _citations(sources, inputs, row.get("evidence", []))
        if kind == "pending":
            require(text(value), "待核项需要明确原因和影响")
            return {**result, "pending": value, "evidence": refs}
        require(value is not None and text(row.get("rationale")) and refs, "建议需要取值、理由和可核实的证据")
        require("mapping" not in question, "已绑定映射的问题需复算或保留待核")
        return {**result, "value": value, "rationale": row["rationale"], "evidence": refs}
    if "mapping" in question and "supports" not in row:
        require(kind == "mapping" and question["mapping"] == value, "必须按问题约定的映射复算")
    if "object" in question and "supports" not in row:
        obj = app.catalog.objects[qualify(app.module, question["object"])]
        require(obj.get("role") != "decision" or kind == "record", "决策不可由单格或统计直接代替")
    if kind == "mapping":
        require(text(value) and value in app.delivery["mappings"], f"未知映射 {value}")
        spec = app.delivery["mappings"][value]
        calculated = query(sources, inputs, spec, scope[1])
        if "property" in spec:
            owner, _, field = spec["property"].rpartition(".")
            definition = app.catalog.fields[qualify(app.module, owner)][field]
            require(calculated["value"] is None or values_match(calculated["value"], definition.get("type")),
                    f"{value} 结果与属性类型不符")
        result.update(value=calculated["value"], unit=calculated["unit"], mapping=value, trace=calculated)
        if calculated["missing"] or result["value"] is None:
            result["pending"] = "缺少原值，需核实筛选范围和缺失行"
    elif kind == "fact":
        ref, = _citations(sources, inputs, [value])
        if "!" in ref["location"]:
            require("value" in ref and text(value.get("header")), "表格事实需同时核对列头和原值")
        result.update(value=ref.get("value", ref.get("quote")), evidence=[ref])
        if result["value"] in (None, "", "#N/A"):
            result["pending"] = "原值缺失"
    else:
        require(book is not None, "候选试用不能把项目记录作为已批准结论")
        result.update(_decision(book, app, sources, inputs, question, scope, value))
    return result


def apply(folder, releases, app, case, *, strict=False):
    """Return a view, never dispatch an action or infer a total across scopes."""
    sources = Sources(folder)
    require(isinstance(case, dict) and case.get("project") == sources.project, "交付与项目不符")
    require(not case.keys() - {"project", "inputs", "items", "sections"}, "交付包含未知字段")
    inputs, items, sections = (case.get(k) for k in ("inputs", "items", "sections"))
    require(all(isinstance(part, dict) and part for part in (inputs, items, sections)),
            "交付需要非空的 inputs、items 和 sections")
    pins = {registry.identifier(k): sources.get(v, runtime=True)[0] for k, v in inputs.items()}
    questions, results, seen = app.delivery["questions"], {}, set()
    book, errors = None, []
    for key, row in items.items():
        registry.identifier(key)
        require(isinstance(row, dict) and text(row.get("question")) and row["question"] in questions,
                f"{key} 请指向已定义的交付问题")
        qid = row["question"]
        question = questions[qid]
        require(text(row.get("scope")), f"{key} 缺少范围")
        kind, _, sid = row["scope"].partition(":")
        require(text(kind) and text(sid) and ("supports" in row or kind == question.get("scope", kind))
                and (kind != "project" or sid == sources.project), f"{key} 范围不符")
        if "supports" in row:
            parent = items.get(registry.identifier(row["supports"]))
            require(isinstance(parent, dict) and "supports" not in parent and parent.get("question") == qid,
                    f"{key} 支持的数据必须指向同一问题的独立结论")
        else:
            slot = qid, kind, sid
            require(slot not in seen, f"{key} 重复回答了同一范围的问题，请复用引用")
            seen.add(slot)
        if "record" in row and book is None and "lock" in app.selection:
            book = Book(folder, releases, project=sources.project)
        try:
            results[key] = _resolve(app, sources, inputs, question, (kind, sid), row, book)
        except ValueError as exc:
            errors.append(f"{key} · {exc}")
    require(not errors, "\n".join(errors))
    missing = questions.keys() - {slot[0] for slot in seen}
    require(not missing, f"交付缺少 {sorted(missing)}，无法回答时请显式标为待核")
    used = set()
    for title, refs in sections.items():
        require(text(title) and isinstance(refs, list) and refs and all(text(r) and r in results for r in refs)
                and len(set(refs)) == len(refs), f"{title} 需要有效且不重复的结果引用")
        used.update(refs)
    require(used == results.keys(), f"交付未引用 {sorted(results.keys() - used)}")
    pending = [k for k, row in results.items() if "pending" in row]
    proposals = [k for k, row in results.items() if row["kind"] == "proposal"]
    ready = "lock" in app.selection and not pending and not proposals
    require(not strict or ready, "仅锁定版本且无待核或未审批建议的结果可通过严格检查")
    return {"project": sources.project, "selection": app.selection, "inputs": pins, "items": results,
            "sections": sections, "pending": pending, "proposals": proposals, "ready": ready}


def markdown(view, app):
    """Sections only carry references. Repeated citations always read from one result."""
    lines = [f"# {view['project']} · 交付评审稿", "",
             "版本 " + json.dumps(view["selection"], ensure_ascii=False),
             f"\n待核 {len(view['pending'])} 项，未审批建议 {len(view['proposals'])} 项。"]
    for title, keys in view["sections"].items():
        lines.extend(["", f"## {title}"])
        for key in keys:
            item = view["items"][key]
            question = app.delivery["questions"][item["question"]]
            lines.extend(["", f"### {question['question']}  `{key}` · {item['scope']}", ""])
            if "supports" in item:
                lines.append(f"支持数据，供 `{item['supports']}` 判断时参考。\n")
            if "pending" in item:
                lines.append("待核 · " + item["pending"])
            elif "value" in item:
                prefix = "未审批建议 · " if item["kind"] == "proposal" else ""
                lines.append(prefix + json.dumps(item["value"], ensure_ascii=False) + (item.get("unit") or ""))
            if "rationale" in item:
                lines.append("\n" + item["rationale"])
            citations = list(item.get("evidence", []))
            for record in item.get("chain", []):
                lines.append(f"\n记录 `{record['id']}` · {record['rationale']}")
                citations.extend(record["evidence"])
            if citations:
                lines.append("\n依据 " + "、".join(f"`{e['ref']} {e['location']}`" for e in citations))
            if "trace" in item:
                trace = item["trace"]
                lines.append(f"\n复算 `{trace['source']['ref']} {trace['mapping']['sheet']} {item['mapping']}`"
                             f" · 命中 {len(trace['rows'])} 行，缺值 {len(trace['missing'])} 行")
    return "\n".join(lines) + "\n"
