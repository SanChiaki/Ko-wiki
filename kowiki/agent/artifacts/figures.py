"""Follow every bound value through edited wording. Never decides which figure is right."""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal
from difflib import SequenceMatcher
from math import prod

from ...sources import fingerprint
from . import headings
from .scene import TOKEN, display, evaluate_template

NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_SCALE = {"十": 10, "百": 100, "千": 1000, "万": 10**4, "亿": 10**8}
# 2 千根 is two thousand, while 千瓦 and 千克 are units of their own.
_TIMES = r"(?:[十百千万]?[万亿]|[十百千](?![瓦克米伏安帕卡赫焦乏牛字兆分]))"
# A share is never the same as a count, with or without a space before the sign.
_SHARE = {"%": 100, "‰": 1000, "百": 100, "千": 1000, "万": 10**4, "成": 10}
_PART = r"(?:[%‰]|个?[百千]分点|成(?=$|\W|[以左的])|倍(?![频率]))"
_OF = r"(?:[百千万]分之\s*)"
_SIGN = r"(?:[-−负]\s*|[–‐‑‒](?=\d))"
_JOIN = r"\s*(?:[-−~～—–]|至|到|或)\s*"
_ONE = _OF + "?(?:" + NUMBER.pattern + r")(?:\s*" + _TIMES + r")?(?:\s*" + _PART + ")?"
_WHOLE = _SIGN + "?" + _ONE + "(?:" + _JOIN + _ONE + ")?"
_FIGURE = re.compile(_SIGN + "?" + _ONE)
_LITERAL = re.compile(r"(?:(?<![\d%‰])" + _SIGN + ")?" + _ONE)
# Wording that turns one figure into a range, a negative, a multiple or a share. Either side may be empty.
_TAIL = re.compile(r"(?:\s*" + _TIMES + r")?(?:\s*" + _PART + ")?(?:" + _JOIN + _ONE + ")?")
_HEAD = re.compile("(?:" + _ONE + _JOIN + ")?" + _SIGN + "?" + _OF + "?$")
_ATOM = re.compile(NUMBER.pattern + r"|\s+|.", re.S)
_AMOUNT = re.compile("(" + _SIGN + "?)(" + _OF + "?)(" + NUMBER.pattern + r")\s*(" + _TIMES + r"?)\s*(" + _PART + "?)")


def plain(value):
    """Full-width digits and signs read the same as their ordinary forms."""
    return unicodedata.normalize("NFKC", str(value))


def compact(value):
    return "".join(str(value).split())


def numbers(value):
    return [compact(n).replace(",", "") for n in re.findall("(?:" + NUMBER.pattern + r")(?:\s*%)?", plain(value))]


def _amounts(value):
    """Every amount with its kind: a plain number, a share such as 2%, or a multiple such as 2 倍."""
    result = []
    for sign, of, digits, scale, part in _AMOUNT.findall(plain(value)):
        n = Decimal(digits.replace(",", "")) * prod(_SCALE[c] for c in scale)
        for mark in (of, part.removeprefix("个")):
            n /= _SHARE.get(mark[:1], 1)
        result.append((-n if sign else n, "倍" if part == "倍" else "%" if of or part else ""))
    return result


def _amount(value):
    """2 倍 has no value of its own and only equals 2 倍."""
    found = _amounts(value)
    return found[0][0] if len(found) == 1 and found[0][1] != "倍" else None


def is_numeric(fact):
    value = fact.get("value")
    return type(value) in (int, float) or (isinstance(value, str) and bool(re.fullmatch(r"-?\d+(?:\.\d+)?\s*%?", plain(value))))


def _unit(fact):
    """A record in 万元 or % already counts in 万 or %. Returns that part and what follows it."""
    unit = compact(plain(fact.get("unit") or ""))
    mark = re.match(_TIMES + "|" + _PART, unit)
    return (mark[0], unit[mark.end():]) if mark else ("", unit)


def _own(value, fact):
    """The amount as the record counts it, without repeating the unit."""
    text, (mark, _) = compact(plain(value)), _unit(fact)
    return text[:-len(mark)] if mark and text != mark and text.endswith(mark) else text


def worth(value, fact):
    return _amount(_own(value, fact))


def same(before, after, fact):
    """Compare the amount of a numeric record. Other values compare the numbers they mention."""
    if not is_numeric(fact):
        return _amounts(before) == _amounts(after)
    for a, b in ((_own(before, fact), _own(after, fact)), (before, after)):
        a, b = _amounts(a), _amounts(b)
        if len(a) == len(b) == 1 and a[0][0] == b[0][0]:
            # 200% is not 2 根. Only a rate without a unit may be written either way, 0.33 or 33%.
            if a[0][1] == b[0][1] or not fact.get("unit") and abs(a[0][0]) <= 1 and "倍" not in (a[0][1], b[0][1]):
                return True
    return False


def _atoms(text):
    return [("\n" if set(a) & set("\n\v\r") else " ") if a.isspace() else a for a in _ATOM.findall(plain(text))]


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
    owned = [k for k in trace["direct"] if is_numeric(facts[k])]

    def cited(text):
        found = [k for k in owned if same(display(facts[k]["value"]), text, facts[k])]
        return found[0] if len(found) == 1 else None

    result = []
    for text, key in pieces:
        if key:
            result.append((text, key))
            continue
        text, at = plain(text), 0
        for m in _LITERAL.finditer(text) if owned else ():
            span, key = m.span(), cited(m[0])
            if not key and not trace.get("typed"):
                # The Agent issued this wording. Its sign or multiplier is compared separately.
                digits = NUMBER.search(text, *span)
                span, key = digits.span(), cited(digits[0])
            if key:
                result += [(text[at:span[0]], None), (text[span[0]:span[1]], key)]
                at = span[1]
        result.append((text[at:], None))
    return result


def _names(facts):
    """Numeric records by their exact name. One name may belong to several records."""
    result = {}
    for key, fact in facts.items():
        if is_numeric(fact) and len(name := compact(plain(fact["label"]))) >= 2:
            result.setdefault(name, []).append(key)
    return result


def _mentions(atoms, names):
    """Every amount written right after a record name, with its sign, range and multiplier.

    The nearest name owns the amount, so "B站新增 9" is not also a claim about "新增".
    """
    owner = [i for i, a in enumerate(atoms) if not a.isspace() for _ in a]
    text = "".join(a for a in atoms if not a.isspace())
    best = {}
    for name in names:
        for m in re.finditer(re.escape(name) + r"[^\d，。；,;]{0,6}?(" + _WHOLE + ")", text):
            a, b = m.span(1)
            if text[a] in "–‐‑‒" and owner[a] + 1 != owner[a + 1]:
                a += 1  # A dash between spaces separates the name from its value.
            first, last = owner[a], owner[b - 1] + 1
            after = text[b:b + 6]
            listed = any("\n" in atoms[i] for i in range(owner[a - 1], first)) and re.match(r"[.、)）]", after)
            if listed or re.fullmatch(r"\d{4}", text[a:b]) and after[:1] == "年":
                continue  # The number of the next list item, or a year.
            number = next(i for i in range(first, last) if NUMBER.fullmatch(atoms[i]))
            rank = m.start() + len(name), len(name)
            if number not in best or rank > best[number][0]:
                best[number] = rank, {
                    "name": name, "number": number, "atoms": range(first, last), "after": after,
                    "value": "".join(atoms[first:last]), "text": "".join(atoms[owner[m.start()]:last]),
                }
    return [row for _, (_, row) in sorted(best.items())]


def _bare(amount, worn):
    """Take off the sign or multiplier that the page itself prints around this record."""
    if not any(worn):
        return amount
    head, tail = map(compact, worn)
    value = compact(amount)
    if NUMBER.search(head + tail) or not (value.startswith(head) and value.endswith(tail)):
        return None
    return value[len(head):len(value) - len(tail)]


def _trace(trace, facts, after):
    found, old, new, used, kept = follow(slots(trace, facts), after)
    text = compact(plain(after))
    result = []
    for key, before, value, worn in found:
        name = compact(plain(facts[key]["label"]))
        if not value and text and len(name) >= 2:
            # Moved within the sentence, or replaced by wording such as "no need to add".
            hit = next((m for m in _mentions(new, {*_names(facts), name}) if m["name"] == name and m["number"] not in used), None)
            if hit:
                value = _bare(hit["value"], worn)
                used.update(dict.fromkeys(hit["atoms"], key))
            elif name in text:
                value = None
        result.append({"fact": key, "before": before, "value": value})
    return result, old, new, used, kept


def read(trace, facts, after):
    """What this element now says about each record it was built from, and the figures nobody supplied."""
    found, _, new, used, kept = _trace(trace, facts, after)
    return found, [numbers("".join(new[j:j + 3]))[0] for j, a in enumerate(new)
                   if j not in kept and j not in used and NUMBER.fullmatch(a)]


def claims(facts, after, trace=None):
    """Amounts that newly typed wording gives for a record by name, without being bound to it.

    With `trace`, wording the Agent already issued and figures already followed by `read` are left out.
    """
    fresh = trace is None or trace.get("typed")
    if not fresh and after == trace["value"]:
        return []
    names = _names(facts)
    new, used, issued, bound = _atoms(after), {}, set(), set()
    if trace:
        _, old, new, used, _ = _trace(trace, facts, after)
        if not fresh:
            for m in _mentions([a for a, _ in old], names):
                issued.add(compact(m["text"]))
                bound.add((m["name"], old[m["number"]][1]))
    result = []
    for m in _mentions(new, names):
        keys, key = names[m["name"]], used.get(m["number"])
        if key not in keys and compact(m["text"]) not in issued and (key is None or (m["name"], key) not in bound):
            result.append({"fact": keys[0], "facts": keys, **{k: m[k] for k in ("value", "text", "after")}})
    return result


def amount(value):
    """The single amount written in a short label, as typed. None when there is none or several."""
    found = re.findall(_WHOLE, plain(value))
    return found[0].strip() if len(found) == 1 else None


def bindings(view, before=None):
    """The template that supplied each element, even after someone typed over it in the workbench.

    `before` is the draft as the Agent left it. An element without any known template is absent.
    """
    result = {}
    for token, trace in view["trace"].items():
        origin = trace.get("origin") or {}
        if origin.get("type") not in ("manual", "model"):
            result[token] = trace
            continue
        typed = {**trace, "typed": True}  # Nothing in this wording was issued by the Agent.
        prior = origin.get("prior") or ""
        if TOKEN.search(trace["expression"]):
            result[token] = typed
        elif before and token in before["trace"]:
            result[token] = before["trace"][token]
        elif TOKEN.search(prior) and all(k in view["facts"] for k in TOKEN.findall(prior)):
            keys = [k for k in dict.fromkeys([*TOKEN.findall(prior), *origin.get("priorKeys", ())]) if k in view["facts"]]
            result[token] = {**trace, "expression": prior, "excerpt": None, "direct": keys,
                             "value": evaluate_template(prior, view["facts"])}
        elif trace["direct"]:
            result[token] = typed
    for cells in _tables(view).values():
        for at in headings.counters({at: (result.get(t) or view["trace"][t])["value"] for at, t in cells.items()}):
            if (trace := result.get(cells[at])) and not TOKEN.search(trace["expression"]):
                result[cells[at]] = {**trace, "direct": []}
    return result


def _tables(view):
    tables = {}
    for page in view["pages"]:
        for item in page["items"]:
            if cell := item.get("cell"):
                tables.setdefault((page["id"], cell["group"]), {})[cell["row"], cell["col"]] = item["token"]
    return tables


def headed(view, sources, cells, after):
    """Figures of one table whose headings changed, by token. See `headings.check`.

    `cells` maps positions to tokens, `after` a position to its wording now. The comparison starts from
    the headings the Agent left, so a file exported after a workbench edit does not hide that edit.
    """
    wording, numeric = {}, set()
    for at, token in cells.items():
        trace, origin = sources.get(token), (view["trace"].get(token, {}).get("origin") or {})
        typed = origin.get("type") in ("manual", "model")
        wording[at] = trace["value"] if trace else typed and origin.get("prior") or view["trace"].get(token, {"value": ""})["value"]
        if trace and any(k and is_numeric(view["facts"][k]) for _, k in slots(trace, view["facts"])):
            numeric.add(at)
    wording.update(dict.fromkeys(headings.counters(wording) - numeric, ""))  # Renumbered rows are not renamed.
    return {cells[at]: {**row, "owner": cells.get(row.get("owner"))}
            for at, row in headings.check(wording, numeric, after).items()}


def heard(sources, facts, token, text, place, moved=None, *, cell=False):
    """What a reader learns from one element: readings of its records, and claims it makes by name.

    `moved` comes from `headed` when the headings of this figure changed. The reader then sees
    another record here, or can no longer tell which one it is. A box that only holds the name of a
    record is the heading of a figure in another box of the same page.
    """
    source = sources.get(token)
    if moved:
        place = {**place, "label": moved["label"] or place["label"]}
    claimed = [{**row, "place": place} for row in claims(facts, text, source)]
    if source and not cell and (name := compact(plain(source["value"])).rstrip(":")) != compact(plain(text)).rstrip(":"):
        if name in (names := _names(facts)):
            claimed.append({"renamed": names[name], "why": f"“{source['value'].strip()}”改成了“{text.strip()}”", "place": place})
    owner = sources.get(moved["owner"]) if moved and moved.get("owner") else source
    if not owner:
        return [], claimed
    rows = [{**row, "place": place, "alone": not cell and compact(plain(facts[row["fact"]]["label"])) not in compact(plain(text))}
            for row in read(owner, facts, text)[0] if row["value"] != ""]
    if moved and not moved.get("owner"):
        group = fingerprint([place["page"], token.partition("/")[0], moved["why"]])
        rows = [{**row, "value": None, "now": text, "why": moved["why"], "group": group} for row in rows if is_numeric(facts[row["fact"]])]
    return rows, claimed


def drafted(view, before):
    """Contradictions typed into the workbench draft itself, before any export."""
    if not any((t.get("origin") or {}).get("type") in ("manual", "model") for t in view["trace"].values()):
        return []
    facts, sources, sightings, loose = view["facts"], bindings(view, before), [], []
    moved, tables = {}, _tables(view).values()
    cells_of = {token for cells in tables for token in cells.values()}
    for cells in tables:
        moved.update(headed(view, sources, cells, lambda at, cells=cells: view["trace"][cells[at]]["value"]))
    for token, trace in view["trace"].items():
        place = {"page": trace["page"], "token": token, "label": trace["label"]}
        rows, claimed = heard(sources, facts, token, trace["value"], place, moved.get(token), cell=token in cells_of)
        sightings += rows
        loose += claimed
    return conflicts(sightings, view["facts"], loose)


def follow(parts, after):
    """Locate each supplied value in the new wording.

    Returns (record, old, new, worn) for each value, both texts as atoms, the atoms each record now
    owns, and the atoms nobody touched. An empty value means the wording was removed. None means the
    passage changed too much to tell. `worn` is the sign or multiplier the page prints around it.
    """
    old, owners, spans = [], [], []
    for text, key in parts:
        atoms = _atoms(text)
        if key:
            spans.append((key, text, len(old), len(old) + len(atoms)))
        old += atoms
        owners += [key] * len(atoms)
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

    def worn(atoms, a, b):
        return _HEAD.search("".join(atoms[:a]))[0], _TAIL.match("".join(atoms[b:]))[0]

    def blank(parts):
        return [NUMBER.sub("#", compact(p)) for p in parts]

    def settle(key, text, dress, a, b):
        """A range, sign or multiplier typed around the figure is part of the new one."""
        value = "".join(new[a:b]).strip()
        if _FIGURE.fullmatch(text) and _FIGURE.fullmatch(value):
            now = worn(new, a, b)
            if blank(now) != blank(dress):
                if any(dress):
                    value = None
                else:
                    head, tail = map(len, now)
                    while head > 0:
                        a -= 1
                        head -= len(new[a])
                    while tail > 0:
                        tail -= len(new[b])
                        b += 1
                    value = "".join(new[a:b]).strip()
        used.update(dict.fromkeys(range(a, b), key))
        return value

    found, used = [], {}
    for key, text, start, stop in spans:
        if start == stop:
            continue
        a, b = edge(start, end=False), edge(stop, end=True)
        value, dress = None, worn(old, start, stop)
        if any(tag == "delete" and i1 <= start and stop <= i2 for tag, i1, i2, _, _ in ops):
            value = ""
        elif a is not None and b is not None:
            value = settle(key, text, dress, a, b)
        elif _FIGURE.fullmatch(text) and len(digits := [i for i in range(start, stop) if NUMBER.fullmatch(old[i])]) == 1:
            # Several figures inside one rewritten passage keep their order.
            for _, i1, i2, j1, j2 in ops:
                if i1 <= digits[0] < i2:
                    was = [i for i in range(i1, i2) if NUMBER.fullmatch(old[i])]
                    now = [j for j in range(j1, j2) if NUMBER.fullmatch(new[j])]
                    if len(was) == len(now):
                        j = now[was.index(digits[0])]
                        value = settle(key, text, dress, j, j + 1)
        found.append((key, text, value, dress))
    kept = {j for tag, _, _, j1, j2 in ops if tag == "equal" for j in range(j1, j2)}
    return found, list(zip(old, owners)), new, used, kept


def _agrees(known, row, fact):
    """Compare typed wording with a record. 投资 2 元 is not a record of 2 万元."""
    mark, base = _unit(fact)
    if mark:
        typed = _amount(row["value"])
        full = typed is not None and typed == _amount(known + mark)
        if full or base and row["after"].startswith(base) and _own(row["value"], fact) == compact(plain(row["value"])):
            return full
    return same(known, row["value"], fact)


def _recount(shown, facts):
    """Recalculate recorded formulas from the figures now on the page."""
    from ..tools import arithmetic

    current = {k: {**f, "pending": False} for k, f in facts.items()}
    moved = set()
    for key, values in shown.items():
        if (is_numeric(facts[key]) and len(values) == 1 and worth(values[0], facts[key]) is not None
                and not same(display(facts[key]["value"]), values[0], facts[key])):
            current[key]["value"] = worth(values[0], facts[key])
            moved.add(key)
    result = {}
    # Later records may only use earlier ones, so one pass in record order settles a chain.
    for key, fact in facts.items():
        if not fact.get("formula") or not is_numeric(fact) or not moved.intersection(fact.get("parents", ())):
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
    `loose` holds the `claims` of new wording that has no binding, and names of figures that were changed.
    Each finding needs a correction or a reason.
    """
    for name in [row for row in loose if "renamed" in row]:
        sightings = [{**row, "value": None, "now": row["value"], "why": name["why"], "group": fingerprint([name["place"], name["why"]])}
                     if row.get("alone") and row["value"] and row["fact"] in name["renamed"] and row["place"]["page"] == name["place"]["page"]
                     else row for row in sightings]
    loose = [row for row in loose if "renamed" not in row]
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
        if (mark := fingerprint(found)[:20]) not in {r["id"] for r in result}:
            result.append({"id": mark, **found})

    for key, values in shown.items():
        fact, rows = facts[key], places[key]
        record = display(fact.get("value"))
        changed = [v for v in values if not same(record, v, fact)]
        expected = recount.get(key)
        if len(values) > 1:
            add("inconsistent", key, f"“{fact['label']}”在稿件里有 {len(values)} 种写法：" + "、".join(values), rows, record=record)
        elif changed and (expected is None or worth(values[0], fact) != Decimal(str(expected))):
            add("record", key, f"“{fact['label']}”改成了 {values[0]}，系统记录是 {record}", rows, record=record)
        elif not changed and expected is not None and worth(values[0], fact) != Decimal(str(expected)):
            add("formula", key, f"按改后的数字重算，“{fact['label']}”应为 {display(expected)}，稿件里仍是 {values[0]}",
                rows, record=record, expected=display(expected))
    causes = {}
    for row in sightings:
        if row["value"] is None:
            causes.setdefault(row.get("group") or len(causes), []).append(row)
    for key, rows in causes.items():
        # One change can leave several figures unnamed. It needs one correction or one reason.
        told = [f"{facts[r['fact']]['label']} {r['before']}" for r in rows]
        text = (f"{rows[0]['why']}，无法确认这些数字还对得上：" + "、".join(dict.fromkeys(told)) if isinstance(key, str) else
                f"“{facts[rows[0]['fact']]['label']}”{rows[0].get('why') or '所在的文字改动较大'}，无法确认数字是否还是 {rows[0]['before']}")
        add("unclear", rows[0]["fact"], text, [{**r, "value": r.get("now", "")} for r in rows], record=rows[0]["before"])
    # New wording has no evidence. It may only repeat what the rest of the page or the record says.
    for row in loose:
        known = [(v, k) for k in row["facts"] for v in shown.get(k) or [display(facts[k]["value"])]]
        if not any(_agrees(v, row, facts[k]) for v, k in known):
            told = "、".join(dict.fromkeys(v for v, _ in known))
            where = "系统记录是" if all(same(display(facts[k]["value"]), v, facts[k]) for v, k in known) else "稿件其他位置是"
            add("unbacked", row["fact"], f"稿件写了“{' '.join(row['text'].split())}”，{where} {told}",
                [{**row, "value": row["text"]}], record=display(facts[row["fact"]]["value"]))
    return result
