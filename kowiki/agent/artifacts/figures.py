"""Follow every bound value through edited wording. Never decides which figure is right."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher

from ...sources import fingerprint
from .scene import TOKEN, display, evaluate_template

NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?%?|\d+(?:\.\d+)?%?")
# Wording that turns one figure into a range, a negative or a multiple.
_TAIL = re.compile(r"\s*(?:[-~～—–]|至|到|或)\s*(?:" + NUMBER.pattern + r")|\s*[万亿]")
_HEAD = re.compile(r"(?:(?:" + NUMBER.pattern + r")\s*(?:[-~～—–]|至|到|或)|[-−])\s*$")
_ATOM = re.compile(NUMBER.pattern + r"|\s+|.", re.S)


def plain(value):
    """Full-width digits and signs read the same as their ordinary forms."""
    return unicodedata.normalize("NFKC", str(value))


def compact(value):
    return "".join(str(value).split())


def numbers(value):
    return [n.replace(",", "") for n in NUMBER.findall(plain(value))]


_AMOUNT = re.compile(r"([-−]?)\s*(" + NUMBER.pattern + r")\s*([万亿]?)")
_SCALE = {"": 1, "万": 10**4, "亿": 10**8}


def _amounts(value):
    result = []
    for sign, digits, scale in _AMOUNT.findall(plain(value)):
        n = Decimal(digits.replace(",", "").rstrip("%")) * _SCALE[scale]
        result.append((-n if sign else n) / (100 if digits.endswith("%") else 1))
    return result


def _amount(value):
    found = _amounts(value)
    return found[0] if len(found) == 1 else None


def _numeric(fact):
    value = fact.get("value")
    return type(value) in (int, float) or (isinstance(value, str) and bool(re.fullmatch(r"-?\d+(?:\.\d+)?", value)))


def same(before, after, fact):
    """Compare the amount of a numeric record. Other values compare the numbers they mention."""
    if _numeric(fact):
        a, b = _amount(before), _amount(after)
        return a is not None and a == b
    return _amounts(before) == _amounts(after)


def _atoms(text):
    return [" " if a.isspace() else a for a in _ATOM.findall(plain(text))]


def slots(trace, facts):
    """Split what the page showed into literal text and the records that supplied each part."""
    pieces, at = [], 0
    source = trace["expression"]
    for m in TOKEN.finditer(source):
        pieces += [(source[at:m.start()], None), (display(facts[m[1]].get("value")), m[1])]
        at = m.end()
    pieces.append((source[at:], None))
    if trace.get("excerpt") or "".join(p for p, _ in pieces) != trace["value"]:
        pieces = [(trace["value"], None)]
    # A figure typed next to its declared evidence still belongs to that evidence,
    # as long as exactly one cited record has this amount.
    owned = [k for k in trace["direct"] if _numeric(facts[k])]
    result = []
    for text, key in pieces:
        if key:
            result.append((text, key))
            continue
        for atom in _atoms(text):
            match = [k for k in owned if NUMBER.fullmatch(atom) and same(display(facts[k]["value"]), atom, facts[k])]
            result.append((atom, match[0] if len(match) == 1 else None))
    return result


def _named(label, text):
    """The amount written right after the exact name of a record, if any."""
    name = compact(plain(label))
    return name, re.search(re.escape(name) + r"[^\d，。；,;]{0,6}(" + NUMBER.pattern + ")", text) if len(name) >= 2 else None


def read(trace, facts, after):
    """What this element now says about each record it was built from."""
    found, extra = follow(slots(trace, facts), after)
    text = compact(plain(after))
    result = []
    for key, before, value in found:
        if value == "" and text:
            # Moved within the sentence, or replaced by wording such as "no need to add".
            name, m = _named(facts[key]["label"], text)
            value = m[1] if m else None if len(name) >= 2 and name in text else ""
            if m and m[1] in extra:
                extra.remove(m[1])
        result.append({"fact": key, "before": before, "value": value})
    return result, extra


def bindings(view, before=None):
    """The template that supplied each element, even after someone typed over it in the workbench.

    `before` is the draft as the Agent left it. An element without any known template is absent.
    """
    result = {}
    for token, trace in view["trace"].items():
        origin = trace.get("origin") or {}
        if TOKEN.search(trace["expression"]) or origin.get("type") not in ("manual", "model"):
            result[token] = trace
            continue
        prior = origin.get("prior") or ""
        if before and token in before["trace"]:
            result[token] = before["trace"][token]
        elif TOKEN.search(prior) and all(k in view["facts"] for k in TOKEN.findall(prior)):
            keys = [k for k in dict.fromkeys([*TOKEN.findall(prior), *origin.get("priorKeys", ())]) if k in view["facts"]]
            result[token] = {**trace, "expression": prior, "excerpt": None, "direct": keys,
                             "value": evaluate_template(prior, view["facts"])}
        elif trace["direct"]:
            result[token] = trace
    return result


def drafted(view, before):
    """Contradictions typed into the workbench draft itself, before any export."""
    if not any((t.get("origin") or {}).get("type") in ("manual", "model") for t in view["trace"].values()):
        return []
    sources, sightings, loose = bindings(view, before), [], []
    for token, trace in view["trace"].items():
        place = {"page": trace["page"], "token": token, "label": trace["label"]}
        if token not in sources:
            loose.append({"value": trace["value"], "place": place})
            continue
        found, _ = read(sources[token], view["facts"], trace["value"])
        sightings += [{**row, "place": place} for row in found if row["value"] != ""]
    return conflicts(sightings, view["facts"], loose)


def follow(parts, after):
    """Locate each supplied value in the new wording.

    Returns (record, old, new) triples plus the figures nobody supplied. An empty string means the
    wording was removed. None means the passage changed too much to tell.
    """
    old, spans = [], []
    for text, key in parts:
        atoms = _atoms(text)
        if key:
            spans.append((key, text, len(old), len(old) + len(atoms)))
        old += atoms
    new = _atoms(after)
    ops = SequenceMatcher(None, old, new, autojunk=False).get_opcodes()

    def edge(i, *, end):
        for tag, i1, i2, j1, j2 in ops:
            if i1 < i <= i2 if end else i1 <= i < i2:
                if tag == "equal":
                    return j1 + i - i1
                if i == (i2 if end else i1):
                    return j2 if end else j1
                return None
        return None

    def widen(a, b):
        """A range, sign or multiplier typed around the old figure is part of the new one."""
        if m := _TAIL.match("".join(new[b:])):
            size = len(m[0])
            while size > 0:
                size -= len(new[b])
                b += 1
        head = "".join(new[:a])
        if m := _HEAD.search(head):
            size = len(m[0])
            while size > 0:
                a -= 1
                size -= len(new[a])
        return a, b

    found, used = [], set()
    for key, text, start, stop in spans:
        if start == stop:
            continue
        a, b = edge(start, end=False), edge(stop, end=True)
        value = None
        if any(tag == "delete" and i1 <= start and stop <= i2 for tag, i1, i2, _, _ in ops):
            value = ""
        elif a is not None and b is not None:
            if NUMBER.fullmatch(text) and new[a:b] == old[start:stop]:
                a, b = widen(a, b)
                before = "".join(old[:start]), "".join(old[stop:])
                if _HEAD.search(before[0]) or _TAIL.match(before[1]):
                    a, b = edge(start, end=False), edge(stop, end=True)
            value = "".join(new[a:b]).strip()
            used.update(range(a, b))
        elif stop - start == 1 and NUMBER.fullmatch(old[start]):
            # Several figures inside one rewritten passage keep their order.
            for _, i1, i2, j1, j2 in ops:
                if i1 <= start < i2:
                    was = [i for i in range(i1, i2) if NUMBER.fullmatch(old[i])]
                    now = [j for j in range(j1, j2) if NUMBER.fullmatch(new[j])]
                    if len(was) == len(now):
                        j = now[was.index(start)]
                        used.add(j)
                        value = new[j]
        found.append((key, text, value))
    kept = {j for tag, _, _, j1, j2 in ops if tag == "equal" for j in range(j1, j2)}
    extra = [new[j] for j in range(len(new)) if j not in kept | used and NUMBER.fullmatch(new[j])]
    return found, extra


def _recount(shown, facts):
    """Recalculate recorded formulas from the figures now on the page."""
    from ..tools import arithmetic

    current = {k: {**f, "pending": False} for k, f in facts.items()}
    moved = set()
    for key, values in shown.items():
        if (_numeric(facts[key]) and len(values) == 1 and _amount(values[0]) is not None
                and not same(display(facts[key]["value"]), values[0], facts[key])):
            current[key]["value"] = _amount(values[0])
            moved.add(key)
    result = {}
    # Later records may only use earlier ones, so one pass in record order settles a chain.
    for key, fact in facts.items():
        if not fact.get("formula") or not _numeric(fact) or not moved.intersection(fact.get("parents", ())):
            continue
        try:
            value, _ = arithmetic(fact["formula"], current)
        except (ValueError, KeyError):
            continue
        result[key] = value
        if key not in shown:
            current[key]["value"] = value
            moved.add(key)
    return result


def conflicts(sightings, facts, loose=()):
    """Every figure that disagrees with its record, with another page or with its own formula.

    `sightings` holds one {fact, value, before, place} for each visible binding.
    `loose` holds new wording that has no binding. Each finding needs a correction or a reason.
    """
    shown, places = {}, {}
    for row in sightings:
        key = row["fact"]
        if not row["value"]:
            continue
        values = shown.setdefault(key, [])
        if not any(same(v, row["value"], facts[key]) for v in values):
            values.append(row["value"])
        places.setdefault(key, []).append(row)
    recount = _recount(shown, facts)
    result = []

    def add(kind, key, text, rows, **extra):
        rows = [{k: r[k] for k in ("place", "value")} for r in rows]
        found = {"kind": kind, "fact": key, "label": facts[key]["label"] if key else "", "text": text,
                 "places": rows, **extra}
        result.append({"id": fingerprint(found)[:20], **found})

    for key, values in shown.items():
        fact, rows = facts[key], places[key]
        record = display(fact.get("value"))
        changed = [v for v in values if not same(record, v, fact)]
        expected = recount.get(key)
        if len(values) > 1:
            add("inconsistent", key, f"“{fact['label']}”在稿件里有 {len(values)} 种写法：" + "、".join(values), rows, record=record)
        elif changed and (expected is None or _amount(values[0]) != Decimal(str(expected))):
            add("record", key, f"“{fact['label']}”改成了 {values[0]}，系统记录是 {record}", rows, record=record)
        elif not changed and expected is not None and _amount(values[0]) != Decimal(str(expected)):
            add("formula", key, f"按改后的数字重算，“{fact['label']}”应为 {display(expected)}，稿件里仍是 {values[0]}",
                rows, record=record, expected=display(expected))
    for row in sightings:
        if row["value"] is None:
            add("unclear", row["fact"], f"“{facts[row['fact']]['label']}”所在的文字改动较大，无法确认数字是否还是 {row['before']}",
                [{**row, "value": ""}], record=row["before"])
    # New wording has no evidence. Compare a figure only when it follows the exact name of a record.
    names = {}
    for key, fact in facts.items():
        if _numeric(fact) and len(compact(fact["label"])) >= 2:
            names.setdefault(compact(fact["label"]), []).append(key)
    for row in loose:
        text = compact(plain(row["value"]))
        for name, keys in names.items():
            for m in re.finditer(re.escape(compact(plain(name))) + r"[^\d，。；,;]{0,6}(" + NUMBER.pattern + ")", text):
                known = [*(display(facts[k]["value"]) for k in keys), *(v for k in keys for v in shown.get(k, ()))]
                if not any(same(v, m[1], facts[keys[0]]) for v in known):
                    add("unbacked", keys[0], f"新增文字写了“{m[0]}”，系统记录是 " + "、".join(dict.fromkeys(known)),
                        [{**row, "value": m[0]}], record=known[0])
    return result
