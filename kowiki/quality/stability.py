"""Decide whether a rerun still says what a person signed. Comparison only, no model and no scoring.

Two runs never agree on record ids, layout or phrasing, so records are compared by where their
values come from. Text is compared token by token, in order. Only the closed list below may
differ. Every other difference counts as a change, including any key this module does not know,
so a new field in a run can cost one more look but can never be overlooked.
"""

from __future__ import annotations

import re

from ..sources import fingerprint

SAME, REWORDED, CHANGED = "same", "reworded", "changed"

# Meaning-neutral wording. Nothing here may touch a negation, a degree, a quantity, a tense or a
# business term. The guards keep a listed word from matching inside an unrelated longer word.
_WORDS = (
    (r"因为|由于", "因"),
    (r"因此|因而|所以", "故而"),
    # A bare 如 can also introduce an example. Only 如…，则 is certainly a condition.
    (r"如果|假如|倘若|若是|(?<![例比譬假不])如(?=[^，。；\n]*，则)", "若"),
    (r"按照|依照|根据", "依据"),
    (r"需要(?![求素件点])", "需"),
    (r"缺少(?![量数许])|缺乏|欠缺", "缺"),
    (r"还未(?!必)", "尚未"),
    (r"目前", "当前"),
    (r"(?<![因如彼从由至为据])此(?=[站项处类台柜页])", "该"),
    (r"可以", "可"),
    (r"能够", "能"),
    (r"或者", "或"),
    (r"以及|(?<![参给赋授])与(?!否)|(?<![饱温缓])和(?![平谐约缓])|(?<![涉普不未危波])及(?![时格早否第其])", "与"),
)
_MARKS = {**{code: code - 0xFEE0 for code in range(0xFF01, 0xFF5F)}, 0x3000: " ",
          0x201C: '"', 0x201D: '"', 0x300C: '"', 0x300D: '"', 0x2018: "'", 0x2019: "'"}
_WIDE = r"[^ -~\s]"


def normal(text):
    """One canonical spelling per meaning. Digits, signs, units and letter case stay as written."""
    text = str(text).translate(_MARKS)
    # Typesetting puts a gap between Chinese and Latin runs. Any other gap can separate two terms,
    # and a gap before a sign can turn an identifier into a negative number.
    text = re.sub(rf"(?<=[A-Za-z0-9%]) +(?={_WIDE})|(?<={_WIDE})(?<![一二三四五六七八九十百千万零〇两]) +(?=[A-Za-z0-9])",
                  "", text.strip())
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\s*\n\s*", "\n", text)
    # Clause marks keep their own identity, because a full stop ends the reach of a condition.
    for mark, wide in ((",", "，"), (";", "；"), ("!", "。")):
        text = re.sub(rf"(?<!\d){mark}|{mark}(?!\d)", wide, text)
    for pattern, word in _WORDS:
        text = re.sub(pattern, word, text)
    if "或" not in text:
        # In 甲、乙或丙 the list mark means 或. Elsewhere it joins terms, as 与 does.
        text = re.sub(r"[、与]+", "、", text)
    return re.sub(r"(?<![，。；.])[，。；.]$", "", text)


def text(before, after):
    if before == after:
        return SAME
    return REWORDED if normal(before) == normal(after) else CHANGED


# Bookkeeping that names a record or repeats another field. Everything else is compared.
_FACT = {"label", "queryId", "resultHash", "parents", "evidence", "judgment", "wikiRefs", "wikiChecks",
         "value", "logic", "formula", "sample"}
# A result digest also covers the purpose the model wrote. File digest plus query text decide the result.
_EVIDENCE = {"ref", "name", "request", "query", "resultSha"}
_JUDGMENT = {"title", "parents", "cells", "queries", "outcome", "premises", "effect", "methodRefs", "wikiChecks"}
_ITEM = {"id", "token", "x", "y", "w", "h", "lines", "fit", "label", "font", "size", "keepWords", "scriptSpacing",
         "align", "bold", "deps", "text", "value", "status", "start", "end", "cell", "chart", "origin", "excerpt"}
_TOKEN = re.compile(r"\{\{\s*([^{}]+?)\s*\}\}")
_NAME = re.compile(r"[A-Za-z_]\w*")
KINDS = {"conclusion": "结论", "number": "数字", "gap": "缺口", "basis": "依据", "files": "交付文件", "layout": "版面", "text": "文字"}


def _rest(row, known):
    return {k: v for k, v in row.items() if k not in known}


class Run:
    """The parts of one rendered draft that a reader relies on, free of record ids."""

    def __init__(self, rendered):
        self.facts, self.trace, self.pages = rendered["facts"], rendered["trace"], rendered["pages"]
        self._signs = {}
        self.decisions = [self._decision(k) for k, f in self.facts.items() if f.get("judgment")]
        # A gap or a statement counts even when no page prints it. A plain reading that nothing uses does not.
        self.claims = [self._claim(k) for k, f in self.facts.items()
                       if not f.get("judgment") and (f.get("pending") or f.get("origin") == "model")]
        self.sheets = [self._page(p) for p in self.pages]

    def sign(self, key):
        """Identify a record by its sources, method and value. Upstream changes reach every dependant."""
        if key in self._signs:
            return self._signs[key]
        stack = [key]
        while stack:
            name = stack[-1]
            waiting = [p for p in self.facts[name].get("parents", []) if p not in self._signs]
            if waiting:
                stack.extend(waiting)
                continue
            self._signs[name] = fingerprint(self._fact(name))
            stack.pop()
        return self._signs[key]

    def _evidence(self, ev):
        return {**_rest(ev, _EVIDENCE), "query": " ".join(str(ev.get("query", "")).split())}

    def _basis(self, row):
        judgment = row.get("judgment", {})
        return {
            "parents": sorted({self.sign(p) for p in row.get("parents", [])}),
            "evidence": sorted(fingerprint(self._evidence(ev)) for ev in row.get("evidence", [])),
            "methods": judgment.get("methodRefs", []),
            "clauses": sorted(fingerprint(w) for w in row.get("wikiRefs", [])),
            "checks": sorted(fingerprint({**w, **({"fact": self.sign(w["fact"])} if w.get("fact") in self.facts else {})})
                             for w in row.get("wikiChecks", [])),
        }

    def _fact(self, key):
        row = self.facts[key]
        written = row.get("origin") == "model"
        spell = normal if written else str
        logic = row.get("formula") or row.get("logic") or ""
        if row.get("formula"):
            parents = set(row.get("parents", []))
            logic = _NAME.sub(lambda m: self._signs[m[0]] if m[0] in parents else m[0], logic)
        judgment = row.get("judgment", {})
        value = row.get("value")
        return {
            **_rest(row, _FACT),
            **self._basis(row),
            "value": spell(value) if isinstance(value, str) else value,
            "logic": spell(" ".join(logic.split()) if not written else logic),
            "judgment": {**_rest(judgment, _JUDGMENT), "effect": normal(judgment.get("effect", ""))},
        }

    def _decision(self, key):
        row = self.facts[key]
        j = row["judgment"]
        return {
            "id": key,
            "label": row.get("label") or j.get("title", ""),
            "subject": fingerprint([j.get("decision"), j.get("entity"), j.get("targets"), j.get("covers")]),
            "sign": self.sign(key),
            "gap": {k: row.get(k) for k in ("pending", "localState", "claim")} | {
                k: j.get(k) for k in ("status", "applicability")},
            "conclusion": str(row.get("value") or ""),
            "effect": str(j.get("effect") or ""),
            "results": j.get("results"),
            "why": str(row.get("logic") or ""),
            "basis": {**self._basis(row), "functions": j.get("functions")},
        }

    def _claim(self, key):
        row = self.facts[key]
        return {
            "id": key,
            "label": row.get("label") or ("待核事实" if row.get("pending") else "说明"),
            "subject": fingerprint([row.get("kind"), normal(row.get("label") or ""), self._basis(row)]),
            "sign": self.sign(key),
            "gap": {k: row.get(k) for k in ("pending", "localState", "claim")},
            "conclusion": "" if row.get("value") is None else str(row["value"]),
            "effect": "",
            "results": None,
            "why": str(row.get("logic") or ""),
            "basis": self._basis(row),
        }

    def _item(self, item, tokens):
        tr = self.trace[item["token"]]
        shown = str(item.get("value") or "")
        bound = _TOKEN.sub(lambda m: f"⟦{self.sign(m[1])}⟧" if m[1] in self.facts else m[0], tr.get("expression") or "")
        chart = item.get("chart")
        cell = item.get("cell")
        basis = [bound if "⟦" in bound else "", sorted({self.sign(k) for k in tr["direct"]}),
                 [tokens.get(t, t) for t in tr["endpoints"]]]
        if chart:
            basis.append([[self.sign(p["entry"]), p["value"]] for p in chart["points"]])
        look = _rest(item, _ITEM)
        if cell:
            look["cell"] = [cell["row"], cell["col"], cell["size"]]
        extra = [normal(chart["title"]), chart.get("unit"), [normal(p["label"]) for p in chart["points"]]] if chart else []
        if tr["endpoints"]:
            extra.append(normal(item.get("label", "")))
        return {
            "token": item["token"],
            "label": item.get("label") or tr.get("label", ""),
            "text": shown,
            "box": [item.get(k) or 0 for k in ("x", "y", "w", "h")],
            "content": fingerprint([normal(shown), extra]),
            "gap": tr["status"],
            "basis": fingerprint([re.sub(r"⟦", " ⟦", normal(bound)) if "⟦" in bound else "", *basis[1:]]),
            "look": fingerprint(look),
        }

    def _page(self, page):
        items = [i for i in page["items"]]
        # Endpoints are named by what they say, since element ids differ between runs.
        tokens = {i["token"]: normal(i.get("value") or "") for i in items}
        rows = sorted((self._item(i, tokens) for i in items), key=lambda r: (r["box"][1], r["box"][0], r["content"]))
        return {"id": page["id"], "number": page["number"], "title": str(page["title"]), "items": rows,
                "bg": page.get("bg"), "places": _places([r["box"] for r in rows])}


def _places(boxes):
    """Reading order alone misses a label that moved next to another value, so keep every relation."""
    slack = 4

    def side(a, la, b, lb):
        return "<" if a + la <= b + slack else ">" if b + lb <= a + slack else "="

    def gap(p, q):
        return sum(max(p[k] - q[k] - q[k + 2], q[k] - p[k] - p[k + 2], 0) for k in (0, 1))

    sides, near = [], []
    for i, p in enumerate(boxes):
        sides.append("".join(side(p[0], p[2], q[0], q[2]) + side(p[1], p[3], q[1], q[3]) for q in boxes[i + 1:]))
        gaps = {j: gap(p, q) for j, q in enumerate(boxes) if j != i}
        near.append({j for j, d in gaps.items() if d <= min(gaps.values()) + 3 * slack})
    return sides, near


def _settled(a, b):
    """The same things in the same relation. Small shifts of the whole layout do not matter."""
    keys = ("content", "gap", "basis", "look")
    if (a["bg"], [[r[k] for k in keys] for r in a["items"]]) != (b["bg"], [[r[k] for k in keys] for r in b["items"]]):
        return False
    (sides, near), (moved, now) = a["places"], b["places"]
    return sides == moved and all(not x or x & y for x, y in zip(near, now, strict=True))


_DIGITS = re.compile(r"[-+]?\d+(?:[.,]\d+)*|[一二三四五六七八九十百千万零〇两]+")


def _numbers(value):
    return _DIGITS.findall(str(value))


def _wording(before, after, kind):
    """Name what a text difference touches. The caller already knows that it is a change."""
    return "number" if _numbers(before) != _numbers(after) else kind


def _decision_change(a, b):
    kinds = []
    pending = b["gap"].get("pending") or a["gap"].get("pending")
    if a["gap"] != b["gap"]:
        kinds.append("gap")
    if text(a["conclusion"], b["conclusion"]) == CHANGED or text(a["effect"], b["effect"]) == CHANGED:
        kinds.append(_wording(a["conclusion"] + a["effect"], b["conclusion"] + b["effect"], "conclusion"))
    if a["results"] != b["results"]:
        kinds.append("conclusion")
    if text(a["why"], b["why"]) == CHANGED:
        kinds.append("gap" if pending else "conclusion")
    if a["basis"] != b["basis"]:
        kinds.append("basis")
    # The signature also covers fields that this summary does not name.
    return list(dict.fromkeys(kinds)) or (["basis"] if a["sign"] != b["sign"] else [])


def _item_change(a, b):
    kinds = []
    if a["content"] != b["content"]:
        gap = "pending" in (a["gap"], b["gap"])
        kinds.append(_wording(a["text"], b["text"], "gap" if gap else "text"))
    if a["gap"] != b["gap"]:
        kinds.append("gap")
    if a["basis"] != b["basis"]:
        kinds.append("basis")
    if a["look"] != b["look"]:
        kinds.append("layout")
    return list(dict.fromkeys(kinds))


def _pair(before, after, score):
    """Best one-to-one matches first. Ties follow the original order."""
    ranked = sorted(((score(a, b), -i, -j) for i, a in enumerate(before) for j, b in enumerate(after)), reverse=True)
    left, right, pairs = set(), set(), {}
    for value, i, j in ranked:
        if value > 0 and -i not in left and -j not in right:
            left.add(-i)
            right.add(-j)
            pairs[-j] = -i
    return pairs


def _shared(a, b):
    keys = [i["content"] for i in b["items"]]
    common = 0
    for item in a["items"]:
        if item["content"] in keys:
            keys.remove(item["content"])
            common += 1
    return common * 2 + (text(a["title"], b["title"]) != CHANGED)


def _similar(a, b):
    if a["content"] == b["content"]:
        return 1000 - abs(a["box"][0] - b["box"][0]) // 40 - abs(a["box"][1] - b["box"][1]) // 40
    same = (a["label"] == b["label"]) + (a["basis"] == b["basis"]) + (a["token"].split("/")[-1] == b["token"].split("/")[-1])
    near = max(abs(a["box"][0] - b["box"][0]), abs(a["box"][1] - b["box"][1])) <= 24
    return same * 10 + 5 * near


def _page_change(a, b):
    changes, reworded = [], []
    pairs = _pair(a["items"], b["items"], _similar)
    for j, item in enumerate(b["items"]):
        old = a["items"][pairs[j]] if j in pairs else None
        if not old:
            changes.append({"label": item["label"], "token": item["token"], "kinds": ["gap" if item["gap"] == "pending" else "text"],
                            "before": "", "after": item["text"]})
        elif kinds := _item_change(old, item):
            changes.append({"label": item["label"], "token": item["token"], "kinds": kinds,
                            "before": old["text"], "after": item["text"]})
        elif old["text"] != item["text"]:
            reworded.append({"label": item["label"], "token": item["token"], "before": old["text"], "after": item["text"]})
    kept = set(pairs.values())
    changes += [{"label": old["label"], "token": "", "kinds": ["gap" if old["gap"] == "pending" else "text"],
                 "before": old["text"], "after": ""} for i, old in enumerate(a["items"]) if i not in kept]
    if text(a["title"], b["title"]) == CHANGED and not any(c["after"] == b["title"] for c in changes):
        changes.append({"label": "页标题", "token": "", "kinds": ["text"], "before": a["title"], "after": b["title"]})
    if not changes and not _settled(a, b):
        changes.append({"label": "位置关系", "token": "", "kinds": ["layout"], "before": "", "after": ""})
    return changes, reworded


def _multiset(before, after, spell):
    """What was added and what was dropped, ignoring order."""
    left = [spell(v) for v in before]
    added = []
    for value in after:
        key = spell(value)
        if key in left:
            left.remove(key)
        else:
            added.append(value)
    dropped = [v for v in before if spell(v) in left]
    return added, dropped


def _records(before, after):
    """Match records by what they rest on, then by subject. Whatever is left was added or dropped."""
    changed, worded, left = [], [], list(before)
    for row in after:
        old = next((d for d in left if d["sign"] == row["sign"]), None) or next(
            (d for d in left if d["subject"] == row["subject"]
             and not any(d["sign"] == other["sign"] for other in after)), None)
        if old:
            left.remove(old)
        kinds = _decision_change(old, row) if old else [_missing(row)]
        pair = {"label": row["label"], "before": _said(old), "after": _said(row)}
        if kinds:
            changed.append({**pair, "id": row["id"], "kinds": kinds})
        elif pair["before"] != pair["after"]:
            worded.append(pair)
    changed += [{"label": d["label"], "id": "", "kinds": [_missing(d)], "before": _said(d), "after": ""} for d in left]
    return changed, worded


def _plan(before, after):
    """The files handed over and the range they claim to cover, as the run itself decided them."""
    rows = []
    old, new = (sorted(p.get("formats") or []) for p in (before, after))
    if old != new:
        rows.append({"label": "交付文件", "id": "", "kinds": ["files"],
                     "before": "、".join(old).upper(), "after": "、".join(new).upper()})
    said, says = (str(p.get("scope") or "") for p in (before, after))
    if text(said, says) == CHANGED:
        rows.append({"label": "交付范围说明", "id": "", "kinds": ["text"], "before": said, "after": says})
    return rows


def compare(before, after, *, notes=((), ()), plans=({}, {})):
    """Compare two rendered drafts. `notes` are the gaps and check failures reported with each,
    `plans` the delivery plans they were written to."""
    a, b = Run(before), Run(after)
    pages, pairs = [], _pair(a.sheets, b.sheets, _shared)
    for j, page in enumerate(b.sheets):
        old = a.sheets[pairs[j]] if j in pairs else None
        changes, reworded = _page_change(old, page) if old else (
            [{"label": i["label"], "token": i["token"], "kinds": ["text"], "before": "", "after": i["text"]}
             for i in page["items"] if i["text"]] or [{"label": "新页面", "token": "", "kinds": ["layout"], "before": "", "after": ""}], [])
        pages.append({"id": page["id"], "number": page["number"], "title": page["title"],
                      "before": {k: old[k] for k in ("id", "number", "title")} if old else None,
                      "state": CHANGED if changes else REWORDED if reworded else SAME,
                      "changes": changes, "reworded": reworded})
    kept = set(pairs.values())
    removed = [{k: p[k] for k in ("id", "number", "title")} for i, p in enumerate(a.sheets) if i not in kept]

    decisions, worded = _records(a.decisions, b.decisions)
    claims, said = _records(a.claims, b.claims)
    decisions, worded = [*_plan(*plans), *decisions, *claims], [*worded, *said]
    added, dropped = _multiset(*notes, normal)
    changed = bool(removed or decisions or added or dropped or any(p["state"] == CHANGED for p in pages))
    moved = sum(1 for p in pages if p["before"] and p["before"]["number"] != p["number"])
    return {
        "state": CHANGED if changed else REWORDED if worded or any(p["reworded"] for p in pages) else SAME,
        "pages": pages, "removed": removed, "decisions": decisions, "reworded": worded,
        "notes": {"added": added, "dropped": dropped}, "moved": moved,
        "kinds": [k for k in KINDS if k in {
            v for row in decisions + [c for p in pages for c in p["changes"]] for v in row["kinds"]}
            | ({"gap"} if added or dropped else set()) | ({"layout"} if removed else set())],
    }


def _missing(row):
    return "gap" if row["gap"].get("pending") else "conclusion"


def _said(row):
    if not row:
        return ""
    return row["conclusion"] + (" · " + row["why"] if row["why"] else "")
