"""Follow every bound value through edited wording. Never decides which figure is right."""

from __future__ import annotations

import re
from decimal import Decimal
from difflib import SequenceMatcher

from ...sources import fingerprint
from . import amounts, headings
from .amounts import NUMBER, amount, compact, is_numeric, numbers, plain, same, worth
from .scene import TOKEN, display, evaluate_template

_ATOM = re.compile(NUMBER.pattern + r"|\s+|.", re.S)


def _atoms(text):
    return [("\n" if set(a) & set("\n\v\r\t") else " ") if a.isspace() else a for a in _ATOM.findall(plain(text))]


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
        for m in amounts.LITERAL.finditer(text) if owned else ():
            hits = [(m.span(), cited(m[0]))]
            if not hits[0][1] and not trace.get("typed"):
                # The Agent issued this wording. Its sign or multiplier is compared separately.
                hits = [(d.span(), cited(d[0])) for d in NUMBER.finditer(text, *m.span())]
            for (a, b), key in hits:
                if key:
                    result += [(text[at:a], None), (text[a:b], key)]
                    at = b
        result.append((text[at:], None))
    return result


def _names(facts):
    """Numeric records by the names a reader knows them under. One name may belong to several records."""
    result, spoken = {}, {}
    for key, fact in facts.items():
        if is_numeric(fact) and len(name := compact(plain(fact["label"]))) >= 2:
            result.setdefault(name, []).append(key)
        for name in fact.get("spoken", ()):
            spoken.setdefault(name, []).append(key)
    return spoken | result


def _sites(view, sources):
    tables = [_worded(view, sources, cells)[0] for cells in _tables(view).values()]
    return headings.sites(tables, {headings.norm(f.get("scope") or "") for f in view["facts"].values()} - {""})


def spoken(view, sources):
    """The records, each with the words the issued pages print for it.

    A record may be called 哪些电源线可以利旧 while the pages say 利旧 4 根 or put the 4 under 利旧. A typed
    利旧 9 根 contradicts it just the same.
    """
    facts, said, counted, other = view["facts"], {}, {}, _sites(view, sources)
    for trace in sources.values():
        parts = [] if trace.get("typed") else slots(trace, facts)
        for (_, key), (text, _) in zip(parts, parts[1:]):
            if key and (unit := amounts.unit_of(amounts.word(text))):
                counted.setdefault(key, set()).add(unit)
        for (text, _), (_, key) in zip(parts, parts[1:]):
            if key and (m := re.search(r"([^\W\d_]{2,8})\s*:?\s*$", plain(text))):
                said.setdefault(key, []).append(m[1])
    for cells in _tables(view).values():
        wording, numeric = _worded(view, sources, cells)
        for at, rows in headings.named_by(wording, numeric).items():
            keys = [k for _, k in slots(sources[cells[at]], facts) if k and is_numeric(facts[k])]
            order = sorted(rows, key=lambda h: (h[0] != "column", h[1]))
            if len(keys) == 1 and (name := next((n for h in order if not headings.common(n := headings.subject(wording[rows[h]]))
                                                 and not other(n)), "")):
                said.setdefault(keys[0], []).append(name)
    def words(key):
        return sorted({n for n in said.get(key, ()) if len(n) >= 2 and not headings.common(n) and not other(n)})
    return {k: {**f, "counted": sorted(counted.get(k, ())), "spoken": words(k)} if is_numeric(f) else f for k, f in facts.items()}


def _mentions(atoms, names):
    """Every amount written right after a record name, with its sign, range and multiplier.

    The nearest name owns the amount, so "B站新增 9" is not also a claim about "新增".
    """
    # Spaces only matter between two numbers, where they tell 2 000 from the next line.
    solid = [i for i, a in enumerate(atoms) if not a.isspace()]
    split = {i + 1 for i, j in zip(solid, solid[1:]) if j - i > 1 and NUMBER.fullmatch(atoms[i]) and NUMBER.fullmatch(atoms[j])}
    owner = [i for i, a in enumerate(atoms) if i in split or not a.isspace() for _ in a]
    text = "".join(a for i, a in enumerate(atoms) if i in split or not a.isspace())
    best, dated = {}, [m.span() for m in amounts.DATED.finditer(text)]
    for name in names:
        for m in re.finditer(re.escape(name) + r"[^\d，。；,;]{0,6}?(" + amounts.WHOLE + ")", text):
            a, b = m.span(1)
            if text[a] in "–‐‑‒" and owner[a] + 1 != owner[a + 1]:
                a += 1  # A dash between spaces separates the name from its value.
            first, last = owner[a], owner[b - 1] + 1
            more = amounts.joined("".join(atoms[last:last + 60]))
            after = "" if more else amounts.word("".join(atoms[last:last + 24]), names)
            listed = any("\n" in atoms[i] for i in range(owner[a - 1], first)) and re.match(r"[.、)）]", text[b:])
            if listed or any(i < b and a < j for i, j in dated):
                continue  # The number of the next list item, or a date.
            number = next(i for i in range(first, last) if NUMBER.fullmatch(atoms[i]))
            rank = m.start() + len(name), len(name)
            if number not in best or rank > best[number][0]:
                best[number] = rank, {
                    "name": name, "number": number, "atoms": range(first, last), "after": after,
                    "beyond": [i for i in range(last, len(atoms)) if NUMBER.fullmatch(atoms[i])][:len(NUMBER.findall(more))],
                    "value": "".join(atoms[first:last]) + more, "text": "".join(atoms[owner[m.start()]:last]) + more,
                }
    return [row for _, (_, row) in sorted(best.items())]


# Words that add nothing to a number in a clause of its own, and words that make it a part of another one.
_ASIDE = re.compile(r"(?:本期|本次|本站|经|已|复核|核实|核定|核对|校核|盘点|统计|实际|实测|实|应|现|后|共|约|计|即|仅|数量|总数|改|更正|调整|变更|修正|为|是|成|到|达|有|[\s:()\[\]])*")
_SHARE = re.compile("(?<!不)含|其中|包括|备用|预留|占|[每另]")
_SUM = re.compile("合计|总计|共计")


def _units(facts, key=None):
    """The units a record is counted in, by its own entry and by what the issued pages print behind it."""
    picked = facts.values() if key is None else [facts[key]]
    return {u for f in picked if is_numeric(f) for u in (amounts.unit_of(amounts.unit(f)[1]), *f.get("counted", ())) if u}


def _clauses(text):
    """The parts of a text between commas and full stops. A comma in brackets or in 1,002 separates nothing."""
    flat, start = re.sub(r"\([^()]*\)|\[[^\[\]]*\]", lambda m: "x" * len(m[0]), text), 0
    for m in re.finditer(r"[。;!?\n、·|]|,(?!\d{3}(?!\d))|$", flat):
        yield start, m.start()
        start = m.end()


def _strays(facts, names, atoms, used, settled):
    """Numbers that count what a record counts and stand in the same clause, without saying whose they are.

    A站 9 根新增, 2 根（复核后为 9 根）and 新增电源线，经复核共 9 根 all end up here. Nothing decides what they
    mean. Unless the number repeats a record named next to it, somebody has to give a reason.
    `used` maps the atoms of bound figures to their records, `settled` holds the atoms already read.
    """
    text, owner = "".join(atoms), [i for i, a in enumerate(atoms) for _ in a]
    view, result, before, open_ = amounts.counts(text, _units(facts)), [], [], False
    for start, stop in _clauses(text):
        spans = [(m.start(), n) for n in names for m in re.finditer(re.escape(n), text[start:stop])]
        near = [(at + start, names[n]) for at, n in spans if not any(n != o and n in o and b <= at < b + len(o) for b, o in spans)]
        near += [(at, [used[i]]) for at, i in enumerate(owner[start:stop], start) if i in used and is_numeric(facts[used[i]])]
        figures = list(re.finditer(amounts.WHOLE, view[start:stop]))
        if not near and (open_ or _ASIDE.fullmatch(re.sub(amounts.WHOLE + r"\s*[^\W\d_]?", "", view[start:stop]))):
            near = before  # 新增 2 根，复核后为 9 根. A name still without a number, as in 新增电源线，由现场确认 9 根, takes any.
        else:
            open_ = len(figures) < 2
        behind = start
        for m in figures:
            a, b = m.start() + start, m.end() + start
            # A remark in brackets between name and number says nothing about the number itself.
            front, behind, unit = re.sub(r"\([^()]*\)|\[[^\[\]]*\]", "", view[behind:a]), b, amounts.unit_of(view[b:])
            atoms_here = set(owner[a:b])
            if atoms_here & (settled | used.keys()) or _SHARE.search(front) or not open_ and _SUM.search(front) or m[0][-1] in "%‰":
                continue
            keys = [k for at, found in sorted(near, key=lambda row: abs(row[0] - a)) for k in found
                    if unit in _units(facts, k) or not unit and at < a and not view[b:b + 1].isalnum()]
            if keys:
                result.append({"fact": keys[0], "facts": list(dict.fromkeys(keys)), "value": m[0], "after": unit,
                               "text": " ".join(text[start:stop].split()), "unsure": True})
        before, open_ = (near, open_ and bool(near) and not figures) if text[stop:stop + 1] == "," else ([], False)
    return result


def _bare(amount, worn):
    """Take off the sign or multiplier that the page itself prints around this record."""
    if not any(worn):
        return amount
    head, tail = map(compact, worn)
    value = compact(amount)
    if NUMBER.search(head + tail) or not (value.startswith(head) and value.endswith(tail)):
        return None
    return value[len(head):len(value) - len(tail)]


def _rival(atoms, j, unit):
    """Whether a number typed in front of a figure counts the same thing, as in 9 根（原 2 根）."""
    text = amounts.counts("".join(atoms[max(0, j - 12):j + 24]), {amounts.unit_of(unit)})
    at = len("".join(atoms[max(0, j - 12):j]))
    m = amounts.LITERAL.match(text, at)
    return bool(m) and m[0][-1] not in "%‰" and amounts.alike(text[m.end():].strip(" "), unit)


def _trace(trace, facts, after):
    after = amounts.arabic(after, _units(facts), trace["value"])
    found, old, new, used, kept = follow(slots(trace, facts), after)
    text, names = compact(plain(after)), _names(facts)
    result = []
    named = {m["number"] for m in _mentions(new, names)}
    for key, before, value, worn, behind, (start, a, b) in found:
        name = compact(plain(facts[key]["label"]))
        if not value and text and len(name) >= 2:
            # Moved within the sentence, or replaced by wording such as "no need to add".
            hit = next((m for m in _mentions(new, {*names, name}) if m["name"] == name and m["number"] not in used), None)
            if hit:
                value = _bare(hit["value"], worn)
                used.update(dict.fromkeys(hit["atoms"], key))
            elif name in text:
                value = None
        row = {"fact": key, "before": before, "value": value}
        if value and is_numeric(facts[key]):
            was, now = (amounts.word(t, names) for t in behind)
            unit = now or was or facts[key].get("unit") or ""
            more, prior = (amounts.joined(t, unit) for t in reversed(behind))
            # The next number may already belong to another record.
            follower = next((j for j in range(b, len(new)) if NUMBER.fullmatch(new[j])), None) if NUMBER.search(more) else None
            crowd = next((j for j in range(start, a) if NUMBER.fullmatch(new[j]) and j not in used and j not in named
                          and _rival(new, j, unit)), None)
            if more and NUMBER.sub("#", compact(more)) != NUMBER.sub("#", compact(prior)) and used.get(follower, key) == key:
                value += more
                used.setdefault(follower, key)
            elif crowd is not None:
                used[crowd] = key
                value = "".join(new[crowd:b]) + re.match(r"\s*(?:[A-Za-z]+|[^\W\d_]?)[)\]]?", behind[1])[0]
            if not amounts.clear(value):
                row.update(value=None, now=value, why=f"写成了“{value}”")
            elif not amounts.follows(now, facts[key], was):
                row.update(value=None, now=value, why=f"后面改成了“{now[:6]}”")
        result.append(row)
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
    new, used, issued, bound, kept = [], {}, set(), set(), set()
    if not trace:
        new = _atoms(amounts.arabic(after, _units(facts)))
    else:
        _, old, new, used, kept = _trace(trace, facts, after)
        if not fresh:
            for m in _mentions([a for a, _ in old], names):
                issued.add(compact(m["text"]))
                bound.add((m["name"], old[m["number"]][1]))
    result, settled = [], set(() if fresh else kept)
    for m in _mentions(new, names):
        settled |= {m["number"], *m["beyond"]}
        keys, key = names[m["name"]], used.get(m["number"])
        if m["after"][:1] in ("月", "号") and amounts.unit_of(facts[keys[0]].get("unit") or m["after"]) != m["after"][0]:
            continue  # 新增（9 月） and 新增 3 号柜 count no 根.
        if key not in keys and compact(m["text"]) not in issued and (key is None or (m["name"], key) not in bound):
            result.append({"fact": keys[0], "facts": keys, **{k: m[k] for k in ("value", "text", "after")}})
    return result + _strays(facts, names, new, used, settled)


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


def _worded(view, sources, cells):
    """One table as the Agent left it: the wording at every position, and the positions of figures."""
    wording, numeric = {}, set()
    for at, token in cells.items():
        trace, origin = sources.get(token), (view["trace"].get(token, {}).get("origin") or {})
        typed = origin.get("type") in ("manual", "model")
        wording[at] = trace["value"] if trace else typed and origin.get("prior") or view["trace"].get(token, {"value": ""})["value"]
        if trace and any(k and is_numeric(view["facts"][k]) for _, k in slots(trace, view["facts"])):
            numeric.add(at)
    wording.update(dict.fromkeys(headings.counters(wording) - numeric, ""))  # Renumbered rows are not renamed.
    return wording, numeric


def catalog(view, sources):
    """What the headings of every issued table call each figure, by token, the units this deck counts in,
    and a function that tells the sites no record is about."""
    result, units = {}, {amounts.unit_of(amounts.unit(f)[1]) for f in view["facts"].values() if is_numeric(f)}
    for trace in sources.values():
        parts = slots(trace, view["facts"])
        units |= {amounts.unit_of(amounts.word(text)) for (_, key), (text, _) in zip(parts, parts[1:]) if key and is_numeric(view["facts"][key])}
    for cells in _tables(view).values():
        wording, numeric = _worded(view, sources, cells)
        for at, rows in headings.named_by(wording, numeric).items():
            result[cells[at]] = frozenset(headings.norm(wording[h]) for h in rows.values())
    return result, units - {""}, _sites(view, sources)


def headed(view, sources, cells, after):
    """Figures of one table whose headings changed, by token. See `headings.check`.

    `cells` maps positions to tokens, `after` a position to its wording now. The comparison starts from
    the headings the Agent left, so a file exported after a workbench edit does not hide that edit.
    """
    wording, numeric = _worded(view, sources, cells)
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
    owner = sources.get(moved["owner"]) if moved and moved.get("owner") else source
    claimed = [{**row, "place": place} for row in claims(facts, text, source or owner)]
    if source and not cell and (name := compact(plain(source["value"])).rstrip(":")) != compact(plain(text)).rstrip(":"):
        if name in (names := _names(facts)):
            claimed.append({"renamed": names[name], "why": f"“{source['value'].strip()}”改成了“{text.strip()}”", "place": place})
    if not owner:
        return [], claimed
    rows = [{**row, "place": place, "alone": not cell and compact(plain(facts[row["fact"]]["label"])) not in compact(plain(text))}
            for row in read(owner, facts, text)[0] if row["value"] != ""]
    if moved and not moved.get("owner"):
        group = fingerprint([place["page"], token.partition("/")[0], moved["why"]])
        rows = [{**row, "value": None, "now": text, "why": moved["why"], "group": group} for row in rows if is_numeric(facts[row["fact"]])]
    return rows, claimed


def typed_cells(sources, facts, listed, texts, fresh, place, known=None, moved=None):
    """Read figures typed into table cells nobody issued. Their headings say which record they repeat.

    `texts` holds the whole table by position and `fresh` the new positions. In an issued table `known`
    maps the figures still in it to their tokens, and `moved` comes from `headed`. `listed` is the
    `catalog`. Returns readings and claims like `heard`.
    """
    known, moved, (known_names, units, other) = known or {}, moved or {}, listed
    texts = {at: amounts.arabic(text, units) if at in fresh else text for at, text in texts.items()}
    rows, cols, serial = {r for r, _ in known}, {c for _, c in known}, headings.counters(texts) - known.keys()
    plan = {at: "" if at in serial else text for at, text in texts.items()}
    names, topics = _names(facts), {n for found in known_names.values() for n in found}

    def counted(r, c):
        text = plan[r, c]
        if c in cols:
            return r > min(rows) and bool(NUMBER.search(amounts.counts(text, units)))
        if known and not all((k, c) in fresh for k in rows):
            return False  # An issued column of names or remarks.
        above = {headings.norm(texts[k, c]) for k in range(r)}
        if any(map(headings.notes, above - topics)):
            return False
        if not known and c == 0 and (0, 1) in texts and not above & (topics | names.keys()):
            return amounts.spot(text, units, led=False) is not None  # The first column usually holds names such as 110kV 站.
        return amounts.spot(text, units if r or (1, 0) not in texts else ()) is not None

    numeric = {at for at in fresh if counted(*at)}
    heads = headings.named_by(plan, numeric | set(known))
    said = {at: frozenset(headings.norm(plan[h]) for h in found.values()) for at, found in heads.items()}
    sightings, loose = [], []

    def records(token):
        return tuple(k for _, k in slots(sources[token], facts) if k)

    def lost(at, why, where):
        loose.append({"lost": why, "value": " ".join(plan[at].split()), "place": where,
                      "group": fingerprint([place, why])})

    for at in sorted(fresh):
        if at not in numeric:
            loose += [{**row, "place": place} for row in claims(facts, texts[at])]
            continue
        own, title = said[at], " · ".join(" ".join(plan[heads[at][k]].split()) for k in headings.reading(heads[at]))
        where = {**place, "label": f"{place['label']} · {title}" if title else place["label"]}
        hits = [t for z, t in known.items() if said[z] == own] or [t for t in known.values() if known_names.get(t) == own]
        hits = hits or [t for t, found in known_names.items() if own and found == own]
        change = next((moved[t] for t in hits if t in moved), {})
        owners = {records(t): t for t in (moved.get(t, {}).get("owner") or t for t in hits)}
        if change.get("why"):
            lost(at, change["why"], where)
        elif owners:
            options = [heard(sources, facts, "", plan[at], where, {"owner": t, "label": where["label"]}, cell=True) for t in owners.values()]
            if len(owners) == 1 or all(r["value"] and same(display(facts[r["fact"]]["value"]), r["value"], facts[r["fact"]])
                                       for found, _ in options for r in found):
                sightings += options[0][0]
                loose += options[0][1]
            else:
                lost(at, f"新写的“{title}”和原有多处同名", where)
        elif any(own < said[z] and z[1] == at[1] for z in known):
            lost(at, f"表格第 {at[0] + 1} 行没有写全行名", where)
        elif any(own < said[z] and z[0] == at[0] for z in known):
            lost(at, f"表格第 {at[1] + 1} 列没有写全表头", where)
        else:
            # Without such a cell the headings may still spell out a record: its name, alone or with its scope.
            before, corner = len(loose), {headings.norm(plan[h]): plan.get((0, h[1]), "") for (role, _), h in heads[at].items() if role != "column"}
            scopes = {k: headings.norm(f.get("scope") or "") for k, f in facts.items()}
            text = amounts.spot(plan[at], units) or plan[at]
            if re.fullmatch(amounts.WHOLE, text.strip()):
                text += next(filter(None, map(headings.unit, own)), "")
            for name, keys in headings.spelled(own, names, scopes, lambda h: other(h, corner.get(h, ""))).items():
                loose += [{**row, "fact": keys[0], "facts": keys, "place": where} for row in claims(facts, f"{name} {text}")
                          if set(keys) & set(row["facts"])]
            if len(loose) == before:
                loose += [{**row, "place": where} for row in claims(facts, plan[at])]
    return sightings, loose


def drafted(view, before):
    """Contradictions typed into the workbench draft itself, before any export."""
    if not any((t.get("origin") or {}).get("type") in ("manual", "model") for t in view["trace"].values()):
        return []
    sources, sightings, loose = bindings(view, before), [], []
    facts = spoken(view, sources)
    moved, tables = {}, _tables(view).values()
    listed = catalog(view, sources)
    named = listed[0]
    cells_of = {token for cells in tables for token in cells.values()}
    for cells in tables:
        texts = {at: view["trace"][t]["value"] for at, t in cells.items()}
        change = headed(view, sources, cells, texts.get)
        moved.update(change)
        # Typing into a cell without a figure of its own is new wording under its headings.
        fresh = {at for at, t in cells.items() if t not in named and NUMBER.search(plain(texts[at]))
                 and any(z[1] == at[1] and k in named for z, k in cells.items())
                 and (view["trace"][t].get("origin") or {}).get("type") in ("manual", "model")}
        for at in fresh:
            trace = view["trace"][cells[at]]
            rows, claimed = typed_cells(sources, facts, listed, texts, {at}, {"page": trace["page"], "token": cells[at], "label": "表格"},
                                        {z: t for z, t in cells.items() if t in named}, change)
            sightings += rows
            loose += claimed
    for token, trace in view["trace"].items():
        place = {"page": trace["page"], "token": token, "label": trace["label"]}
        rows, claimed = heard(sources, facts, token, trace["value"], place, moved.get(token), cell=token in cells_of)
        sightings += rows
        loose += claimed
    return conflicts(sightings, view["facts"], loose)


def _figure(text):
    return bool(amounts.FIGURE.fullmatch(text))


def follow(parts, after):
    """Locate each supplied value in the new wording.

    Returns (record, old, new, worn, behind, at) for each value, both texts as atoms, the atoms each record now
    owns, and the atoms nobody touched. An empty value means the wording was removed. None means the
    passage changed too much to tell. `worn` is the sign or multiplier the page prints around it, and
    `behind` what followed it before and now. `at` is its place in the new atoms, after the start of
    the new wording in front of it.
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
        return amounts.worn("".join(atoms[max(0, a - 80):a]), "".join(atoms[b:b + 80]))

    def blank(parts):
        return [NUMBER.sub("#", compact(p)) for p in parts]

    def settle(key, text, dress, a, b):
        """A range, sign or multiplier typed around the figure is part of the new one."""
        value = "".join(new[a:b]).strip()
        if _figure(text) and _figure(value):
            now = worn(new, a, b)
            behind[1] = "".join(new[b:b + 80])[len(now[1]):]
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
        front = next((stays[i] + 1 for i in range(start - 1, -1, -1) if i in stays and not old[i].isspace()), 0)
        return value, (front, a, b)

    stays = {i: j1 + i - i1 for tag, i1, i2, j1, _ in ops if tag == "equal" for i in range(i1, i2)}
    found, used = [], {}
    for key, text, start, stop in spans:
        if start == stop:
            continue
        a, b = edge(start, end=False), edge(stop, end=True)
        value, dress = None, worn(old, start, stop)
        behind, place = ["".join(old[stop:stop + 80])[len(dress[1]):], ""], None
        if any(tag == "delete" and i1 <= start and stop <= i2 for tag, i1, i2, _, _ in ops):
            value = ""
        elif a is not None and b is not None:
            value, place = settle(key, text, dress, a, b)
        elif _figure(text) and len(digits := [i for i in range(start, stop) if NUMBER.fullmatch(old[i])]) == 1:
            # Several figures inside one rewritten passage keep their order.
            for _, i1, i2, j1, j2 in ops:
                if i1 <= digits[0] < i2:
                    was = [i for i in range(i1, i2) if NUMBER.fullmatch(old[i])]
                    now = [j for j in range(j1, j2) if NUMBER.fullmatch(new[j])]
                    if len(was) == len(now):
                        j = now[was.index(digits[0])]
                        value, place = settle(key, text, dress, j, j + 1)
        found.append((key, text, value, dress, behind, place or (0, 0, 0)))
    kept = {j for tag, _, _, j1, j2 in ops if tag == "equal" for j in range(j1, j2)}
    return found, list(zip(old, owners)), new, used, kept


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
    lost, loose = [row for row in loose if "lost" in row], [row for row in loose if not {"renamed", "lost"} & row.keys()]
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
    for key in dict.fromkeys(row["group"] for row in lost):
        rows = [row for row in lost if row["group"] == key]
        add("unclear", None, f"{rows[0]['lost']}，无法确认这些数字属于哪项记录：" + "、".join(r["value"] for r in rows), rows, record="")
    # New wording has no evidence. It may only repeat what the rest of the page or the record says.
    for row in loose:
        known = [(v, k) for k in row["facts"] for v in shown.get(k) or [display(facts[k]["value"])]]
        if not any(amounts.agrees(v, row, facts[k]) for v, k in known):
            told = "、".join(dict.fromkeys(v for v, _ in known))
            source = "系统记录是" if all(same(display(facts[k]["value"]), v, facts[k]) for v, k in known) else "稿件其他位置是"
            unit = next((facts[k]["unit"] for k in row["facts"] if not amounts.follows(row["after"], facts[k])), "")
            if row.get("unsure"):
                add("unclear", row["fact"], f"稿件写了“{row['text']}”，无法确认其中的 {row['value']}{row['after'] and ' ' + row['after']} 是不是"
                    f"“{facts[row['fact']]['label']}”的数量，{source} {told}", [row], record=display(facts[row["fact"]]["value"]))
                continue
            text = " ".join([*row["text"].split(), *([row["after"][:6]] if unit else [])])
            add("unbacked", row["fact"], f"稿件写了“{text}”，{source} {told}{unit and ' ' + unit}",
                [{**row, "value": text if unit else row["text"]}], record=display(facts[row["fact"]]["value"]))
    return result
