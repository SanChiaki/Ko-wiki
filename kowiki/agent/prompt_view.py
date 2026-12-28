"""Read-only projection for a model turn. The ledger always uses the sealed graph."""

from __future__ import annotations

from functools import cached_property
from itertools import groupby

from ..ontology import require
from .definition import encode

# The workbench sends instructions directly. Directory hosts can read the same
# guidance in AGENTS.md. Storage and tool formats stay with the current host.
OBSERVATION = """让关键结论能从成品追溯到本次判断和原始依据。事实注明对象、范围、取值、单位和原文位置。
判断引用实际使用的事实和已有决策标识，写清适用条件、结论和影响。只给可复核的业务理由。
把结论关联到实际交付位置。缺证或尚未出件时明确待核，不能猜测来源、填零或补造引用。
改稿时区分原判断、实际改动和已知原因。预览、应用到本稿、现场核实分别说明。没有后续消息时结果未知。"""

EXPERIENCE = """先分清人明确说了什么、实际做了什么、后续效果有何依据。一次成功、重复改稿和无人反馈都不能单独证明通用规则。
有可复用条件时保留适用范围、例外及可复验的例子。未说明的动机和未观察到的效果保留未知。
候选建议去掉项目标识和个案数值，不扩大分享范围，不自行写入或发布。"""

# Apply the same scope guidance when producing an actual deliverable and when replaying one decision.
RESULT_SCOPE = """先说明结果针对单个实例、可重复的典型配置还是整组汇总。以题目和定义的业务对象为准，不能用查询的汇总粒度替代结果粒度。
当题目描述一种场景时，命中多条记录可以用来核对这种场景的典型实例。只有明确要求整组结果时才将多实例的总和作为答案。"""


def _pick(entry, keys):
    return {k: entry[k] for k in keys if k in entry}


def _deduplicate(graph):
    # Only elide exact aliases. Object-only functions, for instance, can have no
    # corresponding entry on a decision and must still be discoverable.
    view = dict(graph)
    for kind in ("functions", "actions"):
        if not isinstance(graph.get(kind), dict):
            continue
        entries = dict(graph[kind])
        for decision in graph["decisions"].values():
            for item in decision.get(kind, ()):
                if isinstance(item, dict) and item.get("id") in entries:
                    key = item["id"]
                    if {k: v for k, v in item.items() if k != "id"} == entries[key]:
                        entries.pop(key)
        view[kind] = entries
    objects = {}
    for key, obj in graph["objects"].items():
        entry = dict(obj)
        fields = obj.get("fields", {})
        if (
            isinstance(fields, dict)
            and all(isinstance(v, dict) for v in fields.values())
            and obj.get("properties")
            == {k: v.get("label", k) for k, v in fields.items()}
        ):
            entry.pop("properties")
        objects[key] = entry
    view["objects"] = objects
    return view


class DefinitionView:
    """Index approved knowledge, with reversible display choices for bound delivery."""

    def __init__(self, graph):
        self.full = _deduplicate(graph)
        self.index = self.full
        self.keys = set(graph["decisions"]) | set(graph["objects"])
        if len(encode(self.full)) > 20_000:
            decisions = {}
            for key, row in self.full["decisions"].items():
                entry = _pick(row, ("label", "goal", "depends", "inputs", "outputs", "relationships"))
                if "review" in row:
                    entry["review"] = _pick(row["review"], ("elements", "reads"))
                    entry["results"] = {k: v.get("label", k) for k, v in row["results"].items()}
                    entry["resultTypes"] = {k: v.get("type", "string") for k, v in row["results"].items()}
                entry["functions"] = [
                    _pick(f, ("id", "kind", "label", "statement"))
                    if isinstance(f, dict)
                    else f
                    for f in row.get("functions", ())
                ]
                entry["actions"] = [
                    _pick(a, ("id", "label", "does")) if isinstance(a, dict) else a
                    for a in row.get("actions", ())
                ]
                decisions[key] = entry
            self.index = {
                **self.full,
                "objects": {
                    k: _pick(
                        o, ("label", "description", "identity", "functions", "actions", "relationships")
                    )
                    for k, o in self.full["objects"].items()
                },
                "decisions": decisions,
                "indexed": True,
            }

    @cached_property
    def delivery(self):
        """Factor repeated paths in the authorized index without losing their targets."""
        if self.index is self.full:
            return self.index
        decisions = {}
        for key, row in self.index["decisions"].items():
            entry = dict(row)
            if review := row.get("review"):
                # A label alone cannot distinguish two sources or two answers.
                # verify_review guarantees that every element result is local
                # to this decision. Preserve order, including repeated prefixes.
                labels, types = entry.pop("results"), entry.pop("resultTypes")
                entry["resultFields"] = {k: [label, types[k]] for k, label in labels.items()}
                entry["review"] = {
                    "elements": [
                        {**e, "results": [p.removeprefix(key + ".") for p in e["results"]]}
                        for e in review["elements"]
                    ],
                    "sourceFields": [
                        [prefix, [p.rpartition(".")[2] for p in paths]]
                        for prefix, paths in groupby(review["reads"], lambda p: p.rpartition(".")[0])
                    ],
                }
            decisions[key] = entry
        brief = {**self.index, "decisions": decisions, "indexed": True, "fieldLinks": "focus"}
        return brief if _smaller(brief, self.index) else self.index

    @cached_property
    def progress(self):
        """Navigation between judgments, never for the initial or final review.

        Only fold nodes we indexed ourselves. Keep the complete guidance,
        requirements and decision goals. Object/decision IDs remain focusable.
        """
        if self.index is self.full:
            return self.delivery
        graph = {
            **self.delivery,
            "objects": {k: _pick(o, ("label",)) for k, o in self.index["objects"].items()},
            "decisions": {k: _pick(d, ("label", "goal", "depends")) for k, d in self.index["decisions"].items()},
            "ruleDetails": "focus",
        }
        return graph if _smaller(graph, self.delivery) else self.delivery

    @cached_property
    def outline(self):
        """Explicit reader preference. Keep unlabeled entries discoverable, never invent a synopsis."""
        if self.progress is self.delivery:
            return self.delivery
        graph = dict(self.progress)
        for group in ("objects", "decisions"):
            rows = {}
            for key, entry in self.progress[group].items():
                row = rows[key] = dict(entry)
                for field in ("functions", "actions"):
                    source = self.index[group][key].get(field)
                    if isinstance(source, list) and source:
                        row[field] = [(v.get("label") or v) if isinstance(v, dict) else v for v in source]
                    elif source:
                        row[field] = source
            graph[group] = rows
        graph["outline"] = True
        return graph if _smaller(graph, self.delivery) else self.delivery

    def select(self, keys):
        require(
            isinstance(keys, list)
            and len(keys) <= 32
            and all(isinstance(k, str) and k in self.keys for k in keys),
            "focus 仅接受当前定义中的对象或决策 id 列表，一次至多 32 项",
        )
        if self.full is self.index or not keys:
            return self.index
        selected = set(keys)
        pending = list(keys)
        while pending:
            decision = self.full["decisions"].get(pending.pop())
            if not decision:
                continue
            pending.extend(k for k in decision.get("depends", ()) if k not in selected)
            for field in ("depends", "inputs", "outputs"):
                selected.update(decision.get(field, ()))
        return {
            **self.index,
            **{
                group: {
                    k: self.full[group][k] if k in selected else entry
                    for k, entry in self.index[group].items()
                }
                for group in ("objects", "decisions")
            },
            "expanded": sorted(selected & self.keys),
        }


def recent_events(memory):
    """A rejected page is useful on its retry, never as evidence for later turns."""
    events = []
    seen_preview = False
    for i, event in enumerate(reversed(memory[-10:])):
        if not event["ok"] and i:
            continue
        if event["ok"] and event["tool"] in ("draft", "edit"):
            if seen_preview:
                continue
            seen_preview = True
        events.append(event)
    return events[::-1]


def _smaller(candidate, original):
    # Compare actual JSON on the wire, including the keys explaining the view.
    # UTF-8 bytes are not a model-specific token estimate.
    return len(encode(candidate).encode()) < len(encode(original).encode())


def _table(rows):
    """Factor identical keys only. Never conflate absent, null, false or zero."""
    if not isinstance(rows, list) or len(rows) < 2 or not isinstance(rows[0], dict):
        return rows
    columns = list(rows[0])
    if not columns or not all(isinstance(r, dict) and list(r) == columns for r in rows):
        return rows
    table = {"columns": columns, "rows": [list(r.values()) for r in rows]}
    return table if _smaller(table, rows) else rows


def delivery_events(events):
    """Change the model view only. File pages, choices, facts and warnings stay intact."""
    for event in events:
        result = event["result"]
        if not event["ok"] or not isinstance(result, dict):
            continue
        if event["tool"] == "compute" and "sample" in result:
            result["sample"] = {k: _table(rows) for k, rows in result["sample"].items()}
        if event["tool"] == "draft" and result.get("evidenceUsed"):
            # Bound tools don't accept generated evidence IDs. The preview
            # and the file reads still carry every issue and displayed value.
            ids = result["evidenceUsed"]
            if _smaller({"evidenceIdsInView": len(ids)}, {"evidenceUsed": ids}):
                del result["evidenceUsed"]
                result["evidenceIdsInView"] = len(ids)


def draft_content(view, *, limit=9_000):
    """Bound, resolved text for a scope review. This is not an acceptance verdict."""
    rows = []
    remaining = limit
    truncated = False
    for page in view["pages"]:
        for item in page["items"]:
            if not item["value"]:
                continue
            token = item["token"]
            value = str(item["value"])
            references = view["trace"][token]["direct"]
            row = [token, value[:600], references[:12]]
            remaining -= len(encode(row)) + 1
            if remaining < 0:
                return {"rows": rows, "truncated": True}
            truncated |= len(value) > 600 or len(references) > 12
            rows.append(row)
    return {"rows": rows, "truncated": truncated}


def other_page_text(view, current, *, limit=28_000):
    """Keep the edit keys and bindings of the rest of this working copy in view."""
    rows = []
    truncated = False
    for page in view["pages"]:
        if current in (page["id"], page["number"]):
            continue
        for item in page["items"]:
            value = str(item["value"])
            if not value or item["kind"] == "line" or "chart" in item:
                continue
            expression = item["text"]
            row = [item["token"], expression[:400]]
            if expression != value:
                row.append(value[:400])
            limit -= len(encode(row)) + 1
            if limit < 0:
                return {"rows": rows, "truncated": True}
            truncated |= max(len(expression), len(value)) > 400
            rows.append(row)
    return {"rows": rows, "truncated": truncated}
