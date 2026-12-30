"""Move a finished draft to another knowledge edition, or bind its first one, without learning again.

The comparison itself is `wiki.revision` and needs no draft. This module relates each changed clause to
the decisions and objects that rest on it, and keeps one open row per change until a person settles it.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict

from ..agent.authoring import library
from ..ontology import require
from ..quality import editions
from ..sources import fingerprint
from ..wiki import revision
from ..workspace import knowledge
from ..workspace.store import now, uid
from . import added_cases, dispositions, materials, runs, study, wiki
from .gates import Need

ACTIONS = ("rebaseWiki", "settleWiki", "undoWiki")
HOW = {"cited": "直接引用", "adjacent": "同一条款", "heading": "所属章节或条款", "scope": "资料适用范围",
       "term": "必查词", "number": "写有原数值", "wording": "沿用原用语", "number-ref": "写有原条号",
       "document": "引用了这份资料"}
TEXT, PARTS = 600, 40
UNKNOWN = ("未注明", "本次学习")  # Placeholders of an import, not a statement about applicability.
# A quantity needs a unit. Single-digit counts such as "2 根" occur everywhere and prove nothing.
QUANTITY = re.compile(r"(?<![\d.第])(\d+(?:\.\d+)?)(%|％|‰|℃|°|[A-Za-zμΩ]+[²³]?|[\u4e00-\u9fff])")
FRACTION = re.compile(r"(?<![\d./])\d+/\d+(?![\d/])")
# A numbered thing such as "第2条线路" or "第3类站点", with enough of its name to tell it from a clause.
ORDINAL = re.compile(r"第[一二三四五六七八九十百零〇两\d]+[\u4e00-\u9fff]{2}")
WORD = re.compile(r"[\u4e00-\u9fffA-Za-z]+")


def can_rebase(s):
    return bool(added_cases.can_add(s) and s.get("runtime") and s.get("contract")
                and not s.get("outputPolicy", {}).get("binding"))


def _subjects(s):
    """The reviewed wording a clause change can contradict, grouped by its decision or object."""
    rows = {}
    for card in s["items"].values():
        if card["kind"] in ("decision", "object", "guidance"):
            rows[card["key"]] = {"key": card["key"], "title": card["title"], "kind": card["kind"], "text": ""}
    for card in s["items"].values():
        row = rows.get(dispositions.subject(card))
        if not row:
            continue
        parts = [card["title"], card.get("body", ""), *(str(v) for v in card.get("outputs", ()))]
        parts += [str(p.get(k, "")) for p in card.get("properties", ()) for k in ("label", "description")]
        row["text"] += "\n" + revision.normal("\n".join(parts))
    return rows


def _citations(s):
    """Every quoted position that supports a current definition, whatever produced it."""
    docs = {ref: s["docs"][key] for ref, key in materials.references(s).items() if key in s["docs"]}
    seen = set()

    def points():
        growth = s.get("growth") or {}
        for key, origin in growth.get("decisionSources", {}).items():
            for rows in (*origin.get("inputs", {}).values(), *origin.get("logic", {}).values(),
                         *origin.get("elements", [])):
                yield from ((key, p.get("ref"), p) for p in rows)
        for key, rows in growth.get("evidence", {}).items():
            for p in rows:
                ref, _, location = p["source"].partition("/")
                yield key, ref, {"location": location, "quote": p.get("quote", "")}
        for key, rows in s.get("ontologySources", {}).items():
            yield from ((key, p.get("ref"), p) for p in rows)

    for subject, ref, point in points():
        doc = docs.get(ref) or s["docs"].get(ref)
        if not doc or doc["use"] not in materials.GENERAL or not point.get("location"):
            continue
        ident = wiki.citation(doc["id"], point)
        if (subject, ident) not in seen:
            seen.add((subject, ident))
            yield {"subject": subject, "id": ident, "doc": doc["id"], "location": point["location"],
                   "quote": point.get("quote", "")}


def links(s):
    """Clauses of the current edition that a reviewed change was settled against."""
    result = {k: list(v) for k, v in s.get("wikiLinks", {}).items()}
    for row in (s.get("wikiRebase") or {}).get("rows", ()):
        if row["status"] == "revised" and row.get("after") and row["after"].get("location"):
            point = {**{k: row["after"][k] for k in ("page", "location")}, "quote": row["after"].get("text", "")}
            for key in row.get("settled", ()):
                if point not in result.setdefault(key, []):
                    result[key].append(point)
    return result


def _parsed(store, s, doc):
    """A draft's own manual, read with the same addresses as an edition. Tables cannot be compared."""
    if doc["ext"] not in library.EXTENSIONS or doc.get("unreadable"):
        return None
    try:
        return library.source(store.attachment(s["id"], doc), edition=doc["edition"], scope=doc["scope"] or UNKNOWN[0])
    except ValueError:
        return None


def _definition(s):
    """Everything a person can revise against an edition: the cards and the citations behind them."""
    growth = s.get("growth") or {}
    return fingerprint([s["items"], growth.get("decisionSources"), growth.get("evidence"), s.get("ontologySources")])


def touched(s):
    """Whether a definition was revised after the last switch. It then rests on that edition, not on the earlier one."""
    return s["wikiRebase"].get("definition") != _definition(s)


def _before(store, s, actor, after):
    """Where the comparison starts, and who keeps its files: the last edition whose changes were all settled.

    An unfinished switch may only be skipped while the definitions still are what they were before it.
    """
    state = s.get("wikiRebase") or {}
    if state and (left := len(dispositions.outstanding(rows(s)))):
        require(not touched(s), f"换用 K{state['to']['version']} 后已经改过定义，请先处理完剩下的 {left} 处变化，再换到其他版本")
        origin = state["origin"]
    else:
        origin = {"wiki": s.get("wiki"), "positions": s.get("wikiPositions", {}), "links": links(s),
                  "docs": {d["wikiSource"]: d["id"] for d in s["docs"].values()
                           if d.get("wikiSource") and not d.get("superseded")}}
    if lock := origin["wiki"]:
        with store.connection() as db:
            data = knowledge._load(db, s["team"], s["lab"], lock["digest"])
            rights = knowledge._rights(db, lock["digest"])
        return origin, lock["book"], [d for d in data["sources"] if rights[d["id"]] == "team" or d["id"] in lock["sources"]]
    # First binding. Only manuals with a counterpart in the edition can have a changed clause.
    own, ids = [], {}
    for doc in s["docs"].values():
        if doc["use"] in materials.GENERAL and not doc.get("added") and (page := _parsed(store, s, doc)):
            own.append(page)
            ids[page["id"]] = doc["id"]
    pairs = revision.compare(own, after).pairs
    scopes = {d["id"]: d["scope"] for d in after}
    for doc in own:
        if doc["scope"] in UNKNOWN and doc["id"] in pairs:
            doc["scope"] = scopes[pairs[doc["id"]]]
    return ({**origin, "docs": {k: v for k, v in ids.items() if k in pairs}}, s["id"],
            [d for d in own if d["id"] in pairs])


def _quantities(text):
    for number, unit in QUANTITY.findall(text):
        if len(number) > 1 or not "\u4e00" <= unit <= "\u9fff":
            yield number + unit
    yield from FRACTION.findall(text)
    yield from ORDINAL.findall(text)


def _wording(change, subjects, old, new):
    """Definitions that repeat a value or an expression the new edition no longer contains."""
    before = revision.normal(change["before"]["text"])
    after = revision.normal((change["after"] or {}).get("text", ""))
    gone = [q for q in _quantities(before) if not re.search(r"(?<![\d.])" + re.escape(q), after)]
    terms = {before[i:i+size] for size, times in ((4, 1), (3, 2), (2, 3)) for i in range(len(before) - size + 1)
             if WORD.fullmatch(before[i:i+size]) and before[i:i+size] not in new
             and (times == 1 or old.count(before[i:i+size]) >= times)}
    for key, row in subjects.items():
        if any(re.search(r"(?<![\d.])" + re.escape(q), row["text"]) for q in gone):
            yield key, "number"
        elif any(t in row["text"] for t in terms):
            yield key, "wording"


def _short(point, size=TEXT):
    if not point:
        return None
    row = {k: point[k] for k in ("page", "name", "edition", "scope", "location") if k in point}
    if text := point.get("text"):
        row.update(text=text[:size], **({"partial": True} if len(text) > size else {}))
    return row


def _parts(items):
    return [{k: v[:240] for k, v in part.items()} for part in items[:PARTS]]


class Plan:
    """Relate one comparison to one draft. No writes and no model."""

    def __init__(self, store, s, actor, data, rights, selected):
        self.s = s
        self.after = [d for d in data["sources"] if rights[d["id"]] == "team"]
        self.selected = {d["id"] for d in selected}
        self.origin, owner, before = _before(store, s, actor, self.after)
        self.comparison = revision.compare(before, self.after)
        old, new = self.comparison.before, self.comparison.after
        self.renumbered = [{**c, "kind": "renumbered", "key": fingerprint([c["before"]["text"], c["after"]["text"]])[:20]}
                           for c in self.comparison.renumbered]
        self.figures = [(a, b, parts) for a, b in self.comparison.pairs.items() if (parts := editions.beside_changes(
            store.attachment(owner, old[a]), store.attachment(data["book"], new[b])))]
        self.citing = defaultdict(set)
        self.subjects = _subjects(s)
        self.related = defaultdict(lambda: defaultdict(set))
        self.positions, self.members, self.beside = {}, {}, {}
        self.cited = set()
        self._cite()
        self._terms()
        self.links = self._links()

    def _cite(self):
        pages = {v: k for k, v in self.origin["docs"].items()}
        known, comparison = {d["id"] for d in self.after}, self.comparison
        for row in _citations(self.s):
            doc = self.s["docs"][row["doc"]]
            points = self.origin["positions"].get(row["id"])
            if points is None:
                page = doc.get("wikiSource") or pages.get(doc["id"])
                points = [{"page": page, "location": row["location"], "quote": row["quote"]}] if page else []
            placed = []
            for point in points:
                require(point["page"] in comparison.old, f"“{doc['name']}”不在草稿当前的知识版本里，请先核对引用它的判断")
                self.citing[point["page"]].add(row["subject"])
                for n, how in comparison.touched(point["page"], point["location"], point["quote"]).items():
                    if row["subject"] in self.subjects:
                        self.related[n][row["subject"]].add(how)
                placed.extend(comparison.position(point["page"], point["location"], point["quote"]))
            # Unchanged citations count as well. Leaving their manual out would silently drop the ground.
            self.cited.update(p["page"] for p in placed)
            if points and (placed != points or doc.get("wikiSource") not in known):
                self.positions[row["id"]] = placed

    def _links(self):
        result = {}
        for key, points in self.origin["links"].items():
            for point in points:
                self.citing[point["page"]].add(key)
                for n, how in self.comparison.touched(point["page"], point["location"], point["quote"]).items():
                    if key in self.subjects:
                        self.related[n][key].add(how)
                placed = self.comparison.position(point["page"], point["location"], point["quote"])
                self.cited.update(p["page"] for p in placed)
                result.setdefault(key, []).extend(placed)
        return result

    def _terms(self):
        self.needs = {i["key"]: i["review"]["wikiNeeds"]["terms"] for i in self.s["items"].values()
                      if i["kind"] == "decision" and i.get("review", {}).get("wikiNeeds")}
        old = "\n".join(u["key"] for rows in self.comparison.old.values() for u in rows)
        new = "\n".join(u["key"] for rows in self.comparison.new.values() for u in rows)
        for n, change in enumerate(self.comparison.changes):
            texts = [p["text"].casefold() for p in (change["before"], change["after"]) if p and "text" in p]
            for key, terms in self.needs.items():
                if any(t.casefold() in text for t in terms for text in texts):
                    self.related[n][key].add("term")
            if change["kind"] in ("changed", "removed", "number") and "text" in change["before"]:
                for key, how in _wording(change, self.subjects, old, new):
                    self.related[n][key].add(how)
            if change["kind"] == "number":
                unit = self.comparison.old[change["old"][0]][change["old"][1]]
                for key in self._naming(unit["number"], unit["key"][:2]):
                    self.related[n][key].add("number-ref")

    def _naming(self, number, lead=""):
        """Definitions that name a clause, or a thing, by the number it had before."""
        old = revision.normal(number)
        if not re.search(r"第|\.", old):
            if not lead:
                return []
            old += lead
        return [k for k, v in self.subjects.items()
                if re.search(r"(?<![\d.])" + re.escape(old) + r"(?![\d.])", v["text"])]

    def _about(self, relations):
        order = list(HOW)
        return [{"key": k, "title": self.subjects[k]["title"], "kind": self.subjects[k]["kind"],
                 "how": [HOW[h] for h in sorted(relations[k], key=order.index)]} for k in relations]

    def rows(self):
        """One row per change that touches a definition. The rest is grouped, listed and never dropped."""
        rows, loose = [], []
        for n, change in enumerate(self.comparison.changes):
            if relations := self.related.get(n):
                rows.append({"id": change["key"], "kind": change["kind"], "before": _short(change["before"]),
                             "after": _short(change["after"]), "subjects": self._about(relations)})
            else:
                loose.append(change)
        plain = defaultdict(list)
        for change in self.renumbered:
            if keys := {k: {"number-ref"} for k in self._naming(change["before"]["number"])}:
                rows.append({"id": change["key"], "kind": "renumbered", "before": _short(change["before"]),
                             "after": _short(change["after"]), "subjects": self._about(keys)})
            else:
                plain[change["after"]["page"]].append(change)
        rows.extend(self._loose(loose))
        # A list number can still be an amount that was written like one. One look per manual settles them all.
        rows.extend(self._group(page, "renumbered", items) for page, items in plain.items())
        for a, b, parts in self.figures:
            old, new = self.comparison.before[a], self.comparison.after[b]
            keys = {k: {"document"} for k in sorted(self.citing[a] & self.subjects.keys())}
            key = fingerprint(["figure", old["sha"], new["sha"]])[:20]
            self.beside[key] = parts
            rows.append({"id": key, "kind": "figure",
                         **{k: {"page": d["id"], **{f: d[f] for f in ("name", "edition", "scope")}}
                            for k, d in (("before", old), ("after", new))}, "subjects": self._about(keys),
                         "count": len(parts), "parts": _parts(parts)})
        texts = [p["text"].casefold() for d in self.after for p in d["passages"]]
        for key, terms in self.needs.items():
            rows.extend({"id": fingerprint(["term", key, t])[:20], "kind": "term", "term": t, "before": None,
                         "after": None, "subjects": self._about({key: {"term"}})}
                        for t in terms if not any(t.casefold() in text for text in texts))
        unique = {}
        for row in rows:
            if (first := unique.setdefault(row["id"], row)) is not row:
                # The same sentence can change in several places. One account covers the repetition.
                first["repeats"] = first.get("repeats", 1) + 1
                known = {v["key"] for v in first["subjects"]}
                first["subjects"].extend(v for v in row["subjects"] if v["key"] not in known)
        return list(unique.values())

    def _loose(self, changes):
        """Neighbouring additions or deletions form one row, and so do unproven numbers of one manual,
        in front of its sentences or alone at the edge of its pages.

        An unselected manual forms one row in total.
        """
        def alone(change):
            return all(rows[ref[0]][ref[1]]["folio"] for rows, ref in (
                (self.comparison.old, change["old"]), (self.comparison.new, change["new"])) if ref and ref[1] is not None)

        groups, last = [], None
        for change in changes:
            ref = change["new"] or change["old"]
            page, index = ref
            chosen = page in self.selected or (change["old"] and self.comparison.pairs.get(change["old"][0]) in self.selected)
            whole = change["kind"] in ("added", "removed") and (
                page not in self.comparison.pairs and page not in self.comparison.pairs.values())
            tag = (page, "document" if whole or not chosen else
                   "folio" if change["kind"] != "scope" and alone(change) else change["kind"])
            joins = groups and last and last[0] == tag and (
                tag[1] == "document" or (tag[1] in ("added", "removed", "moved") and index == last[1] + 1))
            if joins:
                groups[-1][1].append(change)
            else:
                found = tag[1] in ("document", "number", "folio") and next((g for g in groups if g[0] == tag), None)
                if found:
                    found[1].append(change)
                else:
                    groups.append((tag, [change]))
            last = (tag, index)
        for tag, items in groups:
            yield self._group(tag[0], tag[1] if tag[1] in ("document", "folio") else items[0]["kind"], items)

    def _group(self, page, kind, items):
        first = items[0]
        row = {"id": first["key"] if len(items) == 1 else fingerprint([c["key"] for c in items])[:20],
               "kind": kind if len(items) > 1 else first["kind"], "before": _short(first["before"]),
               "after": _short(first["after"]), "subjects": []}
        if len(items) > 1:
            row.update(count=len(items), kinds=dict(Counter(c["kind"] for c in items)),
                       name=(first["after"] or first["before"])["name"], selected=page in self.selected,
                       parts=_parts([{k: (c[k] or {}).get("text", "") for k in ("before", "after")} for c in items]))
            self.members[row["id"]] = {c["key"] for c in items}
        return row

    def report(self):
        """The full comparison, kept once outside the draft revision."""
        return {"documents": self.comparison.documents(), "renumbered": self.renumbered, "beside": self.beside,
                "members": {k: sorted(v) for k, v in self.members.items()},
                "changes": [{k: c[k] for k in ("key", "kind", "before", "after")} for c in self.comparison.changes]}


def _documents(store, s, plan, data, docs, actor):
    """Reuse an original that is already in the draft. Register only what is really new."""
    pages, own = plan.comparison.pairs, plan.origin["docs"]
    fresh, restore, adopt = [], [], {}
    for doc in docs:
        held = [d for d in s["docs"].values() if d.get("wikiSource") == doc["id"]]
        same = [d for d in s["docs"].values() if d["sha"] == doc["sha"] and d["use"] in materials.GENERAL]
        if held:
            restore.append(held[0]["id"])
        elif same:
            adopt[same[0]["id"]] = doc["id"]
        else:
            fresh.append(wiki.register(store, s, data["book"], doc, actor))
    keep = {*restore, *adopt}
    selected = {d["id"] for d in docs}
    replaced = [d["id"] for d in s["docs"].values() if not d.get("superseded") and d["id"] not in keep
                and (d.get("wikiSource") or any(own.get(k) == d["id"] and v in selected for k, v in pages.items()))]
    return fresh, restore, adopt, replaced


def prepare(store, s, body, actor):
    """Compare outside the write transaction. The draft is unchanged until `apply`."""
    require(can_rebase(s), "请先完成学习和访谈，再更换知识版本")
    require(body.get("authorized") is True, "请确认允许将选中原文用于团队学习及在运行时按权限查库")
    data, rights, docs, lock, guards = wiki.edition(store, s, body, actor)
    require(lock != s.get("wiki"), "草稿已经使用这个知识版本和这些规范")
    plan = Plan(store, s, actor, data, rights, docs)
    left = [d["name"] for d in data["sources"] if d["id"] in plan.cited - set(lock["sources"])]
    require(not left, "现有判断引用了" + "、".join(f"“{n}”" for n in left) + "，请一并选为构建依据")
    earlier = {r["id"]: r for r in (s.get("wikiRebase") or {}).get("rows", ())}
    rows = []
    for row in plan.rows():
        row["status"] = "open"
        old = earlier.get(row["id"], {})
        if {v["key"] for v in old.get("subjects", ())} == {v["key"] for v in row["subjects"]}:
            row.update({k: old[k] for k in ("status", "why", "by", "time", "changes", "settled") if k in old})
        rows.append(row)
    fresh, restore, adopt, replaced = _documents(store, s, plan, data, docs, actor)
    report = plan.report()
    return {"wiki": lock, "name": data["name"], "guards": guards, "rows": rows, "origin": plan.origin,
            "positions": plan.positions, "links": plan.links, "fresh": fresh, "restore": restore, "adopt": adopt,
            "replaced": replaced, "asset": runs.put_json(store, s, report),
            "renumbered": len(report["renumbered"]), "documents": report["documents"]}


KEPT = ("wiki", "wikiGuards", "wikiPositions", "wikiLinks", "wikiRebase", "studies")


def apply(db, s, prepared, actor):
    require(can_rebase(s), "请先完成学习和访谈，再更换知识版本")
    undo = {"state": {k: s[k] for k in KEPT if k in s}, "superseded": {}, "added": [], "adopted": []}
    if previous := undo["state"].get("wikiRebase"):
        undo["state"]["wikiRebase"] = {k: v for k, v in previous.items() if k != "undo"}
    mark = {"by": actor.name, "time": now(), "version": prepared["wiki"]["version"]}
    for key in (*prepared["replaced"], *prepared["restore"], *prepared["adopt"]):
        undo["superseded"][key] = s["docs"][key].get("superseded")
    for key in prepared["replaced"]:
        s["docs"][key]["superseded"] = mark
    for key in (*prepared["restore"], *prepared["adopt"]):
        s["docs"][key].pop("superseded", None)
    for key, page in prepared["adopt"].items():
        s["docs"][key]["wikiSource"] = page
        undo["adopted"].append(key)
    materials.addresses(s, prepared["fresh"])
    for doc in prepared["fresh"]:
        doc["added"] = {"wiki": prepared["wiki"]["version"]}
        materials.validate(s, doc)
        s["docs"][doc["id"]] = doc
        undo["added"].append(doc["id"])
    origin = s.get("wiki")
    s["wiki"] = prepared["wiki"]
    held = {g["sha"] for g in prepared["guards"]}
    # Earlier editions stay excluded from project inputs as well. The draft was learned from them.
    s["wikiGuards"] = [*prepared["guards"], *(g for g in s.get("wikiGuards", []) if g["sha"] not in held)]
    wiki.check(db, s, actor)
    s["wikiPositions"], s["wikiLinks"] = prepared["positions"], prepared["links"]
    s["studies"] = dict(s["studies"])
    for doc in materials.pick(s, materials.GENERAL):
        key = study.source_key(s, [doc])
        if doc.get("wikiSource") and not doc.get("superseded") and key not in s["studies"]:
            s["studies"][key] = {"source": key, "docs": [doc["id"]], "suggestions": [], "templates": [],
                                 "by": actor.name, "time": now(), "mode": "edition"}
    s["wikiRebase"] = {
        "id": uid("rebase"), "from": origin and {k: origin[k] for k in ("book", "version", "digest")},
        "to": {k: s["wiki"][k] for k in ("book", "version", "digest")}, "name": prepared["name"],
        "by": actor.name, "time": now(), "prior": list(dispositions.merged(s)), "origin": prepared["origin"],
        "definition": _definition(s),
        "undo": undo, **{k: prepared[k] for k in ("rows", "asset", "renumbered", "documents")},
    }
    left = len(dispositions.outstanding(rows(s)))
    return f"改用 K{s['wiki']['version']} · 定义保留 · {left} 处变化待处理"


def rows(s):
    """Open and settled rows. A search term is settled by changing the decision, not by a remark."""
    state = s.get("wikiRebase")
    if not state:
        return []
    needs = {i["key"]: i.get("review", {}).get("wikiNeeds", {}).get("terms", ())
             for i in s["items"].values() if i["kind"] == "decision"}
    return [{**r, "status": "open" if r["term"] in needs.get(r["subjects"][0]["key"], ()) else "revised"}
            if r["kind"] == "term" else r for r in state["rows"]]


def _settle(s, b, actor):
    state = s["wikiRebase"]
    chosen = {r["id"] for r in state["rows"] if r["kind"] == "term"} & set(b.get("rows") or ())
    require(not chosen, "新版没有这个必查词，请在判断里换成新版原词或移除")
    done = dispositions.settle(s, state["rows"], b, actor, state["prior"])
    known = dispositions.merged(s, state["prior"])
    for row in done:
        row.pop("settled", None)
        if row["status"] == "revised":
            covered = {dispositions.subject(known[k]["after"]) for k in row["changes"]}
            row["settled"] = [v["key"] for v in row["subjects"] if v["key"] in covered] or sorted(covered)
    left = len(dispositions.outstanding(rows(s)))
    return f"处理 K{state['to']['version']} 的 {len(done)} 处变化 · 还剩 {left} 处"


def _undo(db, s, actor):
    state = s["wikiRebase"]
    undo = state.get("undo")
    require(undo, "没有可以撤回的更换")
    require(not touched(s), "更换后已经改过定义，不能撤回。需要时处理完这一版，再换回原版本并逐条核对")
    for key in undo["added"]:
        doc = s["docs"].pop(key)
        doc["withdrawn"] = {"actor": actor.name, "time": now(), "why": "撤回更换知识版本"}
        s["retired"].append(doc)
    for key, mark in undo["superseded"].items():
        s["docs"][key].pop("superseded", None)
        if mark:
            s["docs"][key]["superseded"] = mark
    for key in undo["adopted"]:
        s["docs"][key].pop("wikiSource", None)
    for key in KEPT:
        s.pop(key, None)
    s.update(undo["state"])
    s.setdefault("studies", {})
    if s.get("wiki"):
        wiki.check(db, s, actor)
    return "撤回更换知识版本 · " + (f"继续使用 K{s['wiki']['version']}" if s.get("wiki") else "恢复为未绑定")


def dispatch(store, s, b, actor):
    if b["op"] == "rebaseWiki":
        return prepare(store, s, b, actor)
    require(s.get("wikiRebase"), "草稿没有更换过知识版本")
    return None


def commit(db, s, b, actor, prepared):
    """The workflow calls this in the revision transaction."""
    if b["op"] == "rebaseWiki":
        return apply(db, s, prepared, actor)
    require(s.get("wikiRebase"), "草稿没有更换过知识版本")
    return _settle(s, b, actor) if b["op"] == "settleWiki" else _undo(db, s, actor)


def misses(s):
    if left := len(dispositions.outstanding(rows(s))):
        yield Need(f"换用 K{s['wikiRebase']['to']['version']} 后还有 {left} 处变化待处理", "library", "edition")


def detail(store, s, key):
    """Everything behind one row, for a reader who wants the complete wording."""
    if key == "renumbered":
        moved = runs.get_json(store, s, s["wikiRebase"]["asset"])["renumbered"] if s.get("wikiRebase") else []
        return {"changes": [{"kind": key, "before": c["before"], "after": c["after"]} for c in moved]}
    row = next((r for r in rows(s) if r["id"] == key), None)
    require(row, "没有找到这处变化，请刷新")
    report = runs.get_json(store, s, s["wikiRebase"]["asset"])
    members = set(report["members"].get(key, [key]))
    if row["kind"] == "figure":
        return {"changes": [{"kind": "figure", **{k: {**row[k], "text": part[k]} if part[k] else None for k in part}}
                            for part in report["beside"][key]]}
    changes = report["renumbered" if row["kind"] == "renumbered" else "changes"]
    return {"changes": [{k: c[k] for k in ("kind", "before", "after")} for c in changes if c["key"] in members]}


def public(s):
    state = s["wikiRebase"]
    current = rows(s)
    return {**{k: state[k] for k in ("id", "from", "to", "name", "by", "time", "renumbered", "documents")},
            "open": len(dispositions.outstanding(current)),
            "canUndo": bool(state.get("undo") and not touched(s)),
            "rows": [{**r, "candidates": dispositions.candidates(s, r, state["prior"])}
                     if r["status"] == "open" and r["kind"] != "term" else r for r in current]}
