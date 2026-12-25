"""Semantic views of decision and action cards shared by all hosts.

Compiled functions, options and evidence remain available through the run record.
Do not turn a formula into an instruction by guessing its meaning or dropping its
condition. A reviewer can supply missing prose through the normal change review.
"""

from __future__ import annotations

import re
from collections import defaultdict

from .decision_review import detail

_EXPRESSION = re.compile(
    r"[\x60={}<>≤≥≠∑×÷]|(?<![a-z0-9_])(?:min|max|sum|round|if|ceil|floor|abs|count|coalesce)\s*[(（]"
    r"|(?<![a-z0-9_.])[a-z_][a-z0-9_]*(?:[._][a-z_][a-z0-9_]*)+"
    r"|[a-z][a-z0-9]*_[a-z0-9_]+|(?<=\d)\s*[+*−]\s*(?=\d)"
    r"|(?<![a-z0-9_])[a-z0-9_]+\s+[+*/-]\s+[a-z0-9_]+"
    r"|\b(?:select|where)\s+[\w*]+\s+",
    re.IGNORECASE,
)
_CALCULATION = re.compile(
    r"(?<![a-z0-9_])(?:[a-z][a-z0-9_.]*|[0-9]+)\s*[+*]\s*(?:[a-z][a-z0-9_.]*|[0-9]+)"
    r"|(?<![a-z0-9_])[a-z]\s*[-−]\s*[a-z](?![a-z0-9_])"
    r"|[a-z0-9_]+[._][a-z0-9_.]+\s*[-/]\s*[a-z0-9_]+",
    re.IGNORECASE,
)
_TOKEN = re.compile(
    r"(?<![a-zA-Z0-9_.])[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)*"
)


def field_labels(rows):
    """Resolve only explicit property names with one unambiguous display label."""
    candidates = defaultdict(set)
    for key, row in rows:
        props = row.get("properties", row.get("results", {}))
        pairs = (
            props.items() if isinstance(props, dict) else ((p["key"], p) for p in props)
        )
        for name, prop in pairs:
            label = prop if isinstance(prop, str) else prop.get("label")
            if label:
                for token in (name, key + "." + name, key.split(".")[-1] + "." + name):
                    if "." in token or "_" in token or re.search("[a-z][A-Z]", token):
                        candidates[token].add(label)
    return {
        k: next(iter(labels)) for k, labels in candidates.items() if len(labels) == 1
    }


# Translate an explicit comparison next to a named quantity and a literal.
# Never evaluate expressions or change which side of a threshold is inclusive.
_COMPARATORS = {
    "≥": "不低于",
    ">=": "不低于",
    "≤": "不高于",
    "<=": "不高于",
    "<": "小于",
    ">": "大于",
    "≠": "不等于",
    "!=": "不等于",
}
_COMPARE_LITERAL = re.compile(
    r"(?<=[\u3400-\u9fff])\s*(>=|<=|!=|[<>≤≥≠])\s*(?=[−-]?\d)"
)
# Some earlier drafts put a trailing assignment in an action body. Only a
# complete, separate condition can be paired with the declared action title.
_WITH_ASSIGNMENT = re.compile(
    r"(?P<when>[^。；;!?！？\n]+?)(?P<separator>时|则)[，, ]*"
    r"[\u3400-\u9fff ]*[A-Za-z][A-Za-z0-9_]*\s*=\s*"
    r"[A-Za-z0-9_.()+*/ \-−×÷]+[\u3400-\u9fff]{0,2}[。.]?"
)


def prose(value, labels=None):
    if not isinstance(value, str) or _CALCULATION.search(value):
        return ""
    if labels:
        value = _TOKEN.sub(lambda match: labels.get(match[0], match[0]), value)
    value = _COMPARE_LITERAL.sub(lambda m: _COMPARATORS[m[1]], value)
    return "" if _EXPRESSION.search(value) else value.strip()


def _lines(value, labels):
    values = value if isinstance(value, list) else [value]
    return list(dict.fromkeys(v for row in values if (v := prose(row, labels))))


def action_text(row, labels=None):
    """Only the authored action may supply the description."""
    body = row.get("does", row.get("body", ""))
    title = prose(row.get("label") or row.get("title"), labels)
    description = prose(body, labels)
    needs_wording = bool(body and not description)
    if needs_wording and title and isinstance(body, str):
        clause = _WITH_ASSIGNMENT.fullmatch(body.strip())
        if clause and (condition := prose(clause["when"], labels)):
            sep = "时，" if clause["separator"] == "时" else "则"
            description = condition + sep + title
    if not title and description:
        title = re.split(r"[，。；\n]", description, 1)[0][:48]
    return {
        "title": title,
        "description": description,
        "conditions": _lines(row.get("applies_when"), labels),
        "exceptions": _lines(row.get("exceptions"), labels),
        "outputs": _lines(row.get("outputs"), labels),
        "needsWording": needs_wording,
    }


def _paths(subjects, refs, *, objects=False):
    """Translate declared, fully qualified paths. Never join on a display name."""
    paths = []
    for ref in dict.fromkeys(refs):
        owner, _, field = (ref, "", "") if objects else ref.rpartition(".")
        obj = subjects.get(owner, {})
        name = prose(obj.get("label"))
        if not name:
            continue
        props = obj.get("fields") or obj.get("properties", obj.get("results", {}))
        if field and field not in props:
            continue
        spec = props.get(field, {})
        if isinstance(spec, str):
            spec = {"label": spec}
        label = prose(spec.get("label") or (field if re.search(r"[\u3400-\u9fff]", field) else ""))
        if field and not label:
            continue
        paths.append({
            "owner": owner,
            "object": name,
            "property": label,
            "unit": prose(spec.get("unit")),
            "result": "results" in obj,
        })
    return paths


def _action(row, subjects, functions, labels):
    view = action_text(row, labels)
    checks = [functions.get(k, {}) for k in row.get("criteria", [])]
    # A check guards this action only if the action references it directly.
    checks = [c for c in checks if c.get("kind") == "check"]
    refs = list(row.get("reads", []))
    for check in checks:
        refs.extend(check.get("reads", []))
    owners = {p.rpartition(".")[0] for p in refs}
    uses = [k for k in row.get("uses", []) if k not in owners]
    view.update(
        checks=_lines([c.get("statement") for c in checks], labels),
        reads=_paths(subjects, refs) + _paths(subjects, uses, objects=True),
        # A field recorded in a deliverable grants no permission to edit a source.
        results=_paths(subjects, row.get("result_fields", [])),
        edits=_paths(subjects, row.get("edits", [])),
        creates=_paths(subjects, row.get("creates", []), objects=True),
        onlyOutputs=bool(row.get("only_outputs")),
    )
    return view


def _context(row, subjects, functions, links, labels):
    """Decision-wide evidence stays separate, even when there is just one action."""
    sources = [functions.get(k, {}) if isinstance(k, str) else k for k in row.get("functions", [])]
    refs = [v for fn in sources for v in fn.get("reads", [])]
    for link in links:
        refs.extend(f"{link['to']}.{name}" for name in link.get("fields", {}))
    logic = _lines([fn.get("statement") for fn in sources if fn.get("kind") == "logic"], labels)
    return {
        "reads": _paths(subjects, refs),
        "inputs": _paths(subjects, [e["to"] for e in links] + row.get("inputs", []), objects=True),
        "logic": logic or _lines(row.get("description") or row.get("goal"), labels),
    }


def reading(graph, agent, *, origins=None, edits=None):
    decisions = agent.get("decisions", graph.get("decisions", {}))
    subjects = {**graph.get("objects", {}), **decisions}
    functions = graph.get("functions", {})
    labels = field_labels(subjects.items())
    inputs = defaultdict(list)
    for link in (*graph.get("links", {}).values(), *agent.get("dependencies", {}).values()):
        if link.get("role") == "input":
            inputs[link["from"]].append(link)
    return {
        "actions": {
            key: _action(row, subjects, functions, labels)
            for key, row in graph.get("actions", {}).items()
        },
        "actionContext": {
            key: _context(row, subjects, functions, inputs[key], labels)
            for key, row in subjects.items() if row.get("actions")
        },
        "decisions": {
            key: prose(row.get("description") or row.get("goal"), labels)
            for key, row in decisions.items()
        },
        "reviews": {
            key: detail(key, row, subjects, functions, origins or {}, edits or {})
            for key, row in decisions.items()
        },
    }
