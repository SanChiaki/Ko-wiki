"""Resolve ambiguous applicability in the current project, never in the reusable Agent."""

from __future__ import annotations

from ..ontology import require
from ..sources import fingerprint
from .artifacts.scene import short


def can_grade(run):
    """Only an otherwise complete delivery can enter a human applicability review."""
    return not run.get("incomplete") or bool(
        run.get("kind") == "delivery" and run.get("wiki") and run.get("wikiEvidence") and run.get("wikiReview")
    )


def scope_basis(project):
    """Only edits to unbound slide headings may suggest earlier answers on a fresh ticket."""
    pages = []
    for page in project["pages"]:
        items = []
        title = page["title"]
        for item in page["items"]:
            if item["id"] == "head" and item["kind"] == "text" and not item.get("deps"):
                title = ""
                item = {k: v for k, v in item.items() if k not in ("text", "origin")}
            items.append(item)
        pages.append({**page, "title": title, "items": items})
    return fingerprint([project["id"], project["agentRun"].get("inputDigest"), project["selection"].get("agentDigest"),
                        project["records"], pages, project.get("registers"), project["deliveryPlan"]])


def _alternatives(value, read):
    """Bounded hints for a strict miss. Shorter forms are never proof of equivalence."""
    parts = value.split()
    if len(parts) > 1:
        tokens = parts
    elif len(value) > 2:
        size = max(2, len(value) // 2)
        tokens = [value[:-1], value[1:], value[:size], value[-size:]]
    else:
        return []
    options = {}
    for token in list(dict.fromkeys(tokens))[:4]:
        hits, status = read(token)
        if status == "found":
            for h in hits:
                if token.casefold() in h["quote"].casefold():
                    options[h["ref"]] = h
    return list(options.values())[:5]


def questions(project, active, run, lookup):
    """Recheck strict searches under current rights. Only the host can supply these receipts."""
    cache = {}

    def read(query):
        if query not in cache:
            cache[query] = lookup._read(query)
        return cache[query]

    result = []
    for key in active:
        row = project["records"][key]
        for check in row.get("wikiChecks", []):
            kind = check.get("review")
            if not kind:
                continue
            fact = project["records"][check["fact"]]
            value = check["query"]
            require(fact.get("verified") and not fact.get("pending") and type(fact.get("value")) is str
                    and fact["value"].strip() == value
                    and check["fact"] in row["parents"],
                    "判断所用的事实已变化，请按当前项目取值重新查询")
            hits, status = read(value)
            used = {w["ref"] for w in row.get("wikiRefs", [])}
            cited = sorted(used)
            if kind == "missing":
                available = status == "missing"
                options = _alternatives(value, read) if available else []
            else:
                used.intersection_update(check["refs"])
                available = status == "found" and any(h["ref"] in check["refs"] for h in hits)
                options = hits if available else []
            # The user may recognize an alias with no shared characters. Keep the decision's
            # other cited clauses selectable, without labelling any of them a search match.
            others = sorted(used.difference(h["ref"] for h in options)) if available and kind == "missing" else []
            ticket = fingerprint([project["id"], run["id"], project.get("agentReview", {}).get("basis", run.get("basis")),
                                  lookup.lock["digest"], key, row["judgment"]["decision"],
                                  check, fact.get("instance"), sorted(used), [h["ref"] for h in options]])
            group = fingerprint([lookup.lock["digest"], row["judgment"]["decision"], bool(row.get("pending")),
                                 check["field"], value, kind, available, cited, sorted(used), [h["ref"] for h in options]])
            result.append({"id": ticket, "group": group, "record": key, "fact": check["fact"], "label": row["label"],
                           "pending": bool(row.get("pending")),
                           "condition": f'{fact["label"]} · {value}', "scope": check.get("instance", row["scope"]),
                           "kind": kind, "available": available, "otherRefs": others,
                           "options": [{**h, "cited": h["ref"] in used} for h in options]})
    return result


def confirm(questions, answers):
    """Require one explicit, reasoned answer per affected instance. Do not persist quotations."""
    require(type(answers) is list and len(answers) == len(questions), "请逐项确认本项目的适用范围")
    required = {q["id"]: q for q in questions}
    saved = []
    for answer in answers:
        require(type(answer) is dict and set(answer) == {"id", "choice", "why"}
                and type(answer["id"]) is str and answer["id"] in required, "请重新核对本稿的适用范围")
        q = required.pop(answer["id"])
        require(q["available"], "当前知识授权或原文已变化，无法确认适用范围")
        choice = answer["choice"]
        require((q["kind"] == "missing" and (choice == "none" or choice in q["otherRefs"]))
                or any(h["ref"] == choice and h["cited"] for h in q["options"]),
                "请确认本判断实际引用的条款。未引用的候选请先补查并改稿")
        saved.append({"id": q["id"], "group": q["group"], "record": q["record"], "fact": q["fact"],
                      "choice": choice, "why": short(answer["why"], 600)})
    return saved
