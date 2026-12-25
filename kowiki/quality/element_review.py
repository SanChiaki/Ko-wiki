"""Read decisions from a frozen edition and project facts. No inference by label or title."""

from __future__ import annotations

from collections import Counter, defaultdict
import re

from ..agent.artifacts.fidelity import norm
from ..agent.artifacts.scene import ancestors
from ..agent.provenance import evidence_tag, tag
from ..sources import tables


def _key(group, name):
    return norm(group), norm(name).rstrip("。;.")


def _enumerated(data, groups):
    """Explicit numbered lists under headings, or two labelled columns. Never invent an entry."""
    for section in ("lines", "paragraphs"):
        group = ""
        for n, line in enumerate(data.get(section, []), 1):
            value = str(line).strip()
            title = re.match(r"^(?:No\.\s*\d+\s*\|[^:：]*[:：]|#{1,5}\s+)(.+)$", value, re.I)
            if title:
                group = title[1].strip()
            elif value.strip("：: ") in groups:
                group = value.strip("：: ")
            elif group and (m := re.match(r"^(?:\d+\s*[、.)）]|[-*•]\s+)\s*(.+)$", value)):
                yield group, m[1].strip().rstrip("；。"), f"{'line' if section == 'lines' else 'paragraph'}:{n}"
    for sheet, rows in tables(data).items():
        if not rows:
            continue
        names = [norm(v) for v in rows[0]]
        g = next((i for i, s in enumerate(names) if s.startswith("l0") or s in
                  {"group", "分组", "分类", "大类", "要素分组"}), None)
        k = next((i for i, s in enumerate(names) if s.startswith("l1") or s in
                  {"element", "要素", "具体要素", "要素名称", "事项"}), None)
        if g is None or k is None or k == g:
            continue
        label = ""
        for n, row in enumerate(rows[1:], 2):
            if len(row) <= max(g, k):
                continue
            label = str(row[g] or label).strip()
            if label and str(row[k] or "").strip():
                from openpyxl.utils import get_column_letter

                yield label, str(row[k]).strip(), f"{sheet}!{get_column_letter(k+1)}{n}"


def inventory(decisions, documents=()):
    expected, extra, unsupported = {}, {}, []
    labels = {v["group"] for d in decisions.values() for v in d.get("review", {}).get("elements", [])}
    for doc, data in documents:
        count = 0
        for group, name, location in _enumerated(data, labels):
            item = expected.setdefault(_key(group, name), {
                "group": group, "name": name, "decisions": [], "sources": []
            })
            item["sources"].append({"name": doc["name"], "ref": doc["id"], "location": location,
                                    "sourceTag": tag(doc)})
            count += 1
        if not count:
            unsupported.append(doc["name"])
    unresolved = {}
    for key, decision in decisions.items():
        for q in decision.get("review", {}).get("elements", []):
            pair = _key(q["group"], q["name"])
            index = (expected if pair in expected else unresolved) if q.get("listed") else extra
            item = index.setdefault(pair, {"group": q["group"], "name": q["name"], "sources": [], "decisions": []})
            if key not in item["decisions"]:
                item["decisions"].append(key)
    return {"total": len(expected), "mapped": sum(bool(v["decisions"]) for v in expected.values()),
            "listed": list(expected.values()), "additional": list(extra.values()),
            "unresolved": list(unresolved.values()), "unsupported": unsupported}


def _read_name(graph, ref):
    owner, _, field = ref.rpartition(".")
    obj = graph.get("objects", {}).get(owner) or graph.get("decisions", {}).get(owner, {})
    prop = (obj.get("fields") or obj.get("properties") or obj.get("results") or {}).get(field, {})
    label = prop.get("label", field) if isinstance(prop, dict) else str(prop)
    return f"{obj.get('label', owner)}.{label}"


def _proof(item, sources, input_tags=None):
    return {**{k: item[k] for k in ("kind", "location", "columns", "ref", "present", "column") if k in item},
            "name": item.get("name") or sources.get(item.get("ref"), item.get("ref", "")),
            "sourceTag": (evidence_tag(item, input_tags, project=True) if input_tags is not None
                          else item.get("sourceTag", "")),
            "quote": str(item.get("quote", ""))[:300]}


def _example(key, data, by_page, links, input_tags):
    row = data[key]
    j = row.get("judgment", {})
    parents = row.get("parents", [])
    path = ancestors(data, parents)
    details = []
    seen = set()
    # Keep immediate sources visible even when an upstream decision has hundreds of proofs.
    for ref in sorted(reversed(path), key=lambda k: k not in parents):
        fact = data[ref]
        for e in fact.get("evidence", []):
            signature = (ref, e.get("ref"), e.get("location"), tuple(e.get("columns", [])))
            if signature not in seen:
                seen.add(signature)
                details.append({"record": ref, "label": fact["label"], "value": fact.get("value"),
                                "direct": ref in parents, "complete": fact.get("complete"),
                                **_proof(e, {}, input_tags)})
    pages = sorted(by_page[key])
    status = ("outside" if j.get("applicability") == "outside" else
              "pending" if row.get("pending") or j.get("status") == "unknown" else "proposed")
    return {"key": key, "status": status, "scope": row.get("scope", j.get("entity", "")),
            "targets": j.get("targets", []), "logic": j.get("premises") or row.get("logic", ""),
            "outcome": j.get("outcome", row.get("value")), "effect": j.get("effect", ""),
            "results": j.get("results", {}), "pages": pages, "indirect": sorted(links[key]-set(pages)),
            "inputs": [{"key": ref, "label": data[ref].get("label", ref), "value": data[ref].get("value"),
                        **({"sample": data[ref]["sample"]} if data[ref].get("sample") else {}),
                        "decision": data[ref].get("judgment", {}).get("decision"),
                        "sourceTags": list(dict.fromkeys(evidence_tag(e, input_tags, project=True)
                                                         for e in data[ref].get("evidence", []) if e.get("ref"))),
                        "sources": list(dict.fromkeys(e.get("name") or e.get("ref", "")
                                                      for e in data[ref].get("evidence", []))),
                        "kind": data[ref].get("kind"), "pending": data[ref].get("pending", False)}
                       for ref in parents],
            "evidence": details[:80], "evidenceCount": len(details)}


def report(graph, view, *, documents=(), origins=None, sources=None, input_tags=None, run="", scope=""):
    """Include definitions with no trace and keep execution, publication and grading separate."""
    decisions = graph.get("decisions", {})
    sources, origins = sources or {}, origins or {}
    catalog = inventory(decisions, documents)
    facts = view.get("facts", {})
    by_page, links, groups, used = (defaultdict(set), defaultdict(set), defaultdict(list), defaultdict(list))
    for token, binding in view.get("trace", {}).items():
        for ref in binding.get("direct", []):
            by_page[ref].add(binding["page"])
        for ref in binding.get("path", []):
            links[ref].add(binding["page"])
    for key, fact in facts.items():
        if fact.get("kind") == "decision" or fact.get("judgment"):
            ref = fact.get("judgment", {}).get("decision") or fact.get("object")
            if ref:
                groups[ref].append(_example(key, facts, by_page, links, input_tags or {}))
    rows = []
    for key, d in decisions.items():
        cases = sorted(groups[key], key=lambda c: (not c["pages"], not c["indirect"]))
        status = ("missing" if not cases else "outside" if all(v["status"] == "outside" for v in cases)
                  else "pending" if any(v["status"] == "pending" for v in cases) else "proposed")
        pages = sorted({p for v in cases for p in v["pages"]})
        via = sorted({p for v in cases for p in v["indirect"]} - set(pages))
        for p in pages:
            used[p].append(key)
        origin = origins.get(key, {})
        evidence = origin.get("inputs", {})
        reads = [{"name": _read_name(graph, ref), "key": ref,
                  "sources": [_proof(x, sources) for x in evidence.get(ref, [])]}
                 for ref in d.get("review", {}).get("reads", [])]
        basis = [e for values in origin.get("logic", {}).values() for e in values]
        actions = [e for values in origin.get("actions", {}).values() for e in values]
        result_defs = {k: v.get("label", k) for k, v in d.get("results", {}).items()}
        elements = []
        for item in d.get("review", {}).get("elements", []):
            fields = [k.removeprefix(key+".") for k in item.get("results", [])]
            # Only a concrete field on this decision can answer the corresponding element.
            values = [{"case": c["key"], "field": f, "value": c["results"][f]}
                      for c in cases if c["status"] != "outside" for f in fields if c["results"].get(f) is not None]
            elements.append({**item, "fields": fields, "values": values})
        reported = sorted({k for v in cases if v["status"] != "outside"
                           for k, value in v["results"].items() if value is not None and k in result_defs})
        rows.append({"key": key, "label": d["label"], "goal": d.get("goal") or d.get("description", ""),
                     "elements": elements, "status": status, "pages": pages, "indirect": via, "cases": cases,
                     "reported": reported,
                     "results": result_defs, "reads": reads, "basis": [_proof(x, sources) for x in basis],
                     "actionSources": [_proof(x, sources) for x in actions],
                     "targets": sorted({t for v in cases for t in v["targets"]})})
    index = {(_key(v["group"], v["name"]), d["key"]): v for d in rows for v in d["elements"]}
    for kind in ("listed", "additional", "unresolved"):
        for v in catalog[kind]:
            v["answers"] = [{"decision": key, **index[_key(v["group"], v["name"]), key]}
                            for key in v["decisions"]]
    catalog["withValues"] = sum(any(a["values"] for a in v["answers"]) for v in catalog["listed"])
    return {"run": run, "scope": scope, "decisions": rows, "catalog": catalog, "usage": dict(used),
            "counts": {**Counter(r["status"] for r in rows), "total": len(rows),
                       "recorded": sum(bool(r["cases"]) for r in rows),
                       "displayed": sum(bool(r["pages"]) for r in rows),
                       "records": sum(len(r["cases"]) for r in rows),
                       "withValues": sum(bool(r["reported"]) for r in rows),
                       "targeted": sum(bool(r["targets"]) for r in rows)},
            "orphaned": sorted(set(groups)-decisions.keys())}
