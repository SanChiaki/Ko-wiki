"""Clause-level comparison of two sets of text sources. No model, storage or business definition.

Every sentence of the old sources ends up in exactly one state: same, changed, moved or removed.
Every sentence of the new sources is same, changed, moved or added. Nothing is dropped silently.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

from ..registry import digest

SENTENCE = re.compile(r"[^\n。！？；]*[。！？；]+|[^\n。！？；]+")
PAGE_NUMBER = re.compile(r"[-—\s]*(第\s*)?\d+(\s*/\s*\d+)?(\s*页)?([\s,，]*共\s*\d+\s*页)?[-—\s]*")
NUMBER = r"[一二三四五六七八九十百零〇两\d]+"
# "3.5 毫米" or "30 工作日内" is content. A bare number needs more evidence than its place in the line.
UNITS = ("年月日天时分秒小米毫厘千公里吨克斤升度摄安伏瓦赫欧牛帕兆个根台套组件处种项条张页块只支片面层级次人倍元"
         "折成平立方株头颗路端口芯对串并节段座间栋户")
MARKERS = (
    # "第3条件", "第3节点" and "第3项目" name a thing. They do not number a clause.
    (re.compile(rf"第\s*{NUMBER}\s*[章篇编](?![程节幅号组制码])\s*"), 1),
    (re.compile(rf"第\s*{NUMBER}\s*节(?![点能约目日奏流制])\s*"), 2),
    (re.compile(rf"第\s*{NUMBER}\s*条(?![件形目例款码纹])\s*"), 4),
    (re.compile(rf"第\s*{NUMBER}\s*[款项](?![目项式额])\s*"), 8),
    (re.compile(r"附录\s*[A-Z一二三四五六七八九十\d]*\s+"), 1),
    (re.compile(r"[一二三四五六七八九十]+、\s*(?![一二三四五六七八九十])"), 3),
    (re.compile(r"[（(]\s*[一二三四五六七八九十\d]+\s*[）)]\s*"), 9),
    (re.compile(r"\d+\s*[）)、]\s*(?!\d)"), 10),
    (re.compile(r"\d+[.．]\s*(?!\d)(?=\S)"), 10),
)
MARKDOWN = re.compile(r"(#{1,6})\s+")
BARE = re.compile(rf"(\d+(?:\.\d+){{0,5}})[^\S\n]+(?=[\u4e00-\u9fff])(?![{UNITS}周季]|工作日|自然日|日历日|星期|以[上下内])")
LINE = re.compile(r"^[^\S\n]*((?:#{1,6}[^\S\n]+)?)", re.M)
CLAUSE = 4


def normal(text):
    """Ignore layout only. Case, width, superscripts and units can carry the actual change."""
    return re.sub(r"(?<=\d)\s+(?=\d)|(?<=[A-Za-z])\s+(?=[A-Za-z])|(\s+)",
                  lambda m: "" if m[1] else " ", text)


def _numbered(passages):
    """Where a bare leading number really numbers a clause: 2 follows 1, or 3.1 follows 3.

    A number without such neighbours stays in the text, so a changed period or quantity is a change.
    """
    found = []
    for n, row in enumerate(passages):
        for line in LINE.finditer(row["text"]):
            if match := BARE.match(row["text"], line.end()):
                found.append(((n, line.start(1)), tuple(map(int, match[1].split(".")))))
    groups, places = defaultdict(list), defaultdict(list)
    for order, (at, number) in enumerate(found):
        groups[number[:-1]].append((order, at, number[-1]))
        places[number].append(order)
    proven = set()
    for prefix, rows in groups.items():
        back, ahead = {}, {}
        for reach, sequence, step in ((back, rows, -1), (ahead, rows[::-1], 1)):
            longest = {}
            for order, _, last in sequence:
                reach[order] = 1 + longest.get(last + step, 0)
                longest[last] = max(longest.get(last, 0), reach[order])
        best = defaultdict(list)
        for order, at, last in rows:
            size = back[order] + ahead[order] - 1
            nested = (last == 1 and any(p < order for p in places.get(prefix, ()))) or any(
                p > order for p in places.get((*prefix, last, 1), ()))
            best[last].append((size + nested, at))
        for options in best.values():
            size, at = max(options)
            # Two equally good places for one number prove neither of them.
            if size > 1 and sum(s == size for s, _ in options) == 1:
                proven.add(at)
    return proven


def _marker(text, bare=False):
    """Split the clause number from its wording, so inserting a clause does not change the rest."""
    head = MARKDOWN.match(text)
    level = len(head[1]) - 6 if head else 0
    start = head.end() if head else 0
    for pattern, rank in MARKERS:
        if match := pattern.match(text, start):
            return normal(match[0]), level or rank, match.end()
    if bare and (match := BARE.match(text, start)):
        return match[1], level or CLAUSE + match[1].count("."), match.end()
    return "", level, start


def _split(row, bare):
    """Sentences in one passage. Wrapped PDF lines are joined unless a new clause starts."""
    pending = None
    for match in SENTENCE.finditer(row["text"]):
        raw = match[0]
        lead = len(raw) - len(raw.lstrip())
        text = raw.strip()
        if not text:
            continue
        start = match.start() + lead
        page = row["location"].startswith("page:")
        if page and PAGE_NUMBER.fullmatch(text):
            continue
        number, level, _ = _marker(text, start in bare)
        joins = (page and pending and not number and not level and pending[1] - pending[0] >= 16
                 and row["text"][pending[1]-1] not in "。！？；：:"
                 and row["text"][pending[1]:start].count("\n") == 1)
        if joins:
            pending = (pending[0], start + len(text))
            continue
        if pending:
            yield pending
        pending = (start, start + len(text))
    if pending:
        yield pending


def units(doc):
    """Addressable sentences and the clause or heading each belongs to."""
    rows, open_ = [], []
    numbered = _numbered(doc["passages"])
    for n, row in enumerate(doc["passages"]):
        bare = {start for at, start in numbered if at == n}
        for start, end in _split(row, bare):
            text = row["text"][start:end]
            number, level, cut = _marker(text, start in bare)
            body = normal(text[cut:])
            if level:
                open_ = [p for p in open_ if rows[p]["level"] < level]
            rows.append({
                "page": doc["id"], "location": row["location"], "start": start, "end": end, "text": text,
                "number": number, "level": level, "key": body or normal(text), "parents": tuple(open_),
                "heading": bool(level and len(body) <= 40 and text[-1] not in "。！？；：:，,"),
            })
            if level:
                open_.append(len(rows) - 1)
    return rows


def _grams(text):
    return Counter(text[i:i+2] for i in range(max(1, len(text) - 1)))


def _similar(left, right, floor):
    """Best one-to-one matches by shared wording, through an index instead of every pair."""
    index = defaultdict(list)
    sizes = []
    for i, unit in enumerate(right):
        grams = _grams(unit["key"])
        sizes.append(grams.total())
        for gram, count in grams.items():
            index[gram].append((i, count))
    scores = []
    for i, unit in enumerate(left):
        grams, shared = _grams(unit["key"]), Counter()
        for gram, count in grams.items():
            for j, other in index.get(gram, ()):
                shared[j] += min(count, other)
        for j, value in shared.items():
            score = 2 * value / (grams.total() + sizes[j])
            if score >= floor:
                scores.append((-score, abs(i - j), i, j))
    used, taken = set(), set()
    for _, _, i, j in sorted(scores):
        if i not in used and j not in taken:
            used.add(i)
            taken.add(j)
            yield i, j


def _stem(name):
    return re.sub(r"[\d\W_]+|版|修订|年", "", Path(name).stem).casefold()


def _pair(before, after, content):
    """Same original, then the same name, then the closest wording. Never by list order."""
    pairs, left, right = {}, dict(before), dict(after)

    def match(old, new):
        pairs[old] = new
        del left[old], right[new]

    for key in [k for k in left if k in right]:
        match(key, key)
    names = defaultdict(list)
    for key, doc in right.items():
        names[doc["name"]].append(key)
    for key, doc in list(left.items()):
        if len(names[doc["name"]]) == 1 and sum(d["name"] == doc["name"] for d in left.values()) == 1:
            match(key, names[doc["name"]][0])
    scores = []
    counts = {key: sum((_grams(u["key"]) for u in content[key]), Counter()) for key in (*left, *right)}
    for old, doc in left.items():
        grams = counts[old]
        for new, other in right.items():
            theirs = counts[new]
            score = 2 * (grams & theirs).total() / max(1, grams.total() + theirs.total())
            if score >= .5 or (score >= .15 and _stem(doc["name"]) and _stem(doc["name"]) == _stem(other["name"])):
                scores.append((-score, old, new))
    for _, old, new in sorted(scores):
        if old in left and new in right:
            match(old, new)
    return pairs


def _point(doc, unit):
    return {"page": unit["page"], "name": doc["name"], "edition": doc["edition"], "scope": doc["scope"],
            "location": unit["location"], "offset": unit["start"], "text": unit["text"]}


class Comparison:
    """Differences in reading order, plus the relationship of a stored citation to each of them."""

    def __init__(self, before, after):
        self.before = {d["id"]: d for d in before}
        self.after = {d["id"]: d for d in after}
        self.old = {k: units(d) for k, d in self.before.items()}
        self.new = {k: units(d) for k, d in self.after.items()}
        self.pairs = _pair(self.before, self.after, {**self.new, **self.old})
        # Sentence address in the old set -> address in the new set. Equal wording or an edited pair.
        self.links = {}
        self._wrapped = set()
        self.renumbered = []
        self._align()
        self.changes = self._changes()

    def _align(self):
        lost, found = [], []
        for key, other in self.pairs.items():
            left, right = self.old[key], self.new[other]
            matcher = SequenceMatcher(None, [u["key"] for u in left], [u["key"] for u in right], autojunk=False)
            for op, a, b, c, d in matcher.get_opcodes():
                if op == "equal":
                    for i, j in zip(range(a, b), range(c, d), strict=True):
                        self.links[key, i] = (other, j, "same")
                    continue
                if op == "replace" and "".join(u["key"] for u in left[a:b]) == "".join(u["key"] for u in right[c:d]):
                    # Only the line breaks moved. Point at the first sentence that now holds the text.
                    ends, total = [], 0
                    for j in range(c, d):
                        total += len(right[j]["key"])
                        ends.append((total, j))
                    total = 0
                    for i in range(a, b):
                        self.links[key, i] = (other, next(j for end, j in ends if end > total), "same")
                        total += len(left[i]["key"])
                    self._wrapped.update((other, j) for j in range(c, d))
                    continue
                if op == "replace" and b - a == d - c == 1:
                    self.links[key, a] = (other, c, "changed")
                    continue
                olds, news = left[a:b], right[c:d]
                linked = set()
                for i, j in _similar(olds, news, .45):
                    same = olds[i]["key"] == news[j]["key"]
                    self.links[key, a+i] = (other, c+j, "same" if same else "changed")
                    linked.add(c+j)
                lost.extend((key, i) for i in range(a, b) if (key, i) not in self.links)
                found.extend((other, j) for j in range(c, d) if j not in linked)
        lost.extend((k, i) for k in self.old if k not in self.pairs for i in range(len(self.old[k])))
        found.extend((k, j) for k in self.new if k not in self.pairs.values() for j in range(len(self.new[k])))
        exact = defaultdict(list)
        for ref in found:
            exact[self._new(ref)["key"]].append(ref)
        for ref in lost:
            if options := exact[self._old(ref)["key"]]:
                self.links[ref] = (*options.pop(0), "moved")
        taken = {link[:2] for link in self.links.values()}
        lost = [r for r in lost if r not in self.links]
        found = [r for r in found if r not in taken]
        for i, j in _similar([self._old(r) for r in lost], [self._new(r) for r in found], .6):
            self.links[lost[i]] = (*found[j], "changed")

    def _old(self, ref):
        return self.old[ref[0]][ref[1]]

    def _new(self, ref):
        return self.new[ref[0]][ref[1]]

    @staticmethod
    def _context(rows, i):
        """Wording of the enclosing headings and clause. Its number does not define the meaning."""
        return [rows[p]["key"] for p in rows[i]["parents"]]

    def _changes(self):
        rows = []
        for key, doc in self.before.items():
            if (other := self.pairs.get(key)) and normal(doc["scope"]) != normal(self.after[other]["scope"]):
                rows.append({"kind": "scope", "old": (key, None), "new": (other, None)})
            for i, unit in enumerate(self.old[key]):
                link = self.links.get((key, i))
                if not link:
                    rows.append({"kind": "removed", "old": (key, i), "new": None})
                    continue
                ref, state = link[:2], link[2]
                after = self._new(ref)
                if state == "moved":
                    # A clause under another heading may apply to something else.
                    if (self.pairs.get(key) == ref[0]
                            and self._context(self.old[key], i) == self._context(self.new[ref[0]], ref[1])):
                        state = "same"
                if state == "same":
                    if unit["number"] != after["number"]:
                        self.renumbered.append({"before": _point(doc, unit) | {"number": unit["number"]},
                                                "after": _point(self.after[ref[0]], after) | {"number": after["number"]}})
                    continue
                rows.append({"kind": state, "old": (key, i), "new": ref})
        taken = {link[:2] for link in self.links.values()} | self._wrapped
        rows.extend({"kind": "added", "old": None, "new": (key, j)}
                    for key, items in self.new.items() for j in range(len(items)) if (key, j) not in taken)
        for row in rows:
            row["before"] = self._describe(self.before, self.old, row["old"])
            row["after"] = self._describe(self.after, self.new, row["new"])
            row["key"] = digest("\n".join([
                row["kind"], *(f'{p["name"]}|{p.get("location", "")}|{p.get("text", p["scope"])}' if p else ""
                               for p in (row["before"], row["after"]))]).encode())[:20]
        return rows

    @staticmethod
    def _describe(docs, content, ref):
        if not ref:
            return None
        key, i = ref
        doc = docs[key]
        if i is None:
            return {k: doc[k] for k in ("name", "edition", "scope")} | {"page": key}
        return _point(doc, content[key][i])

    def locate(self, page, location, quote=""):
        """Sentences overlapped by a stored quotation. An unlocatable quote covers its whole passage."""
        rows = [(i, u) for i, u in enumerate(self.old.get(page, ())) if u["location"] == location]
        wanted = normal(quote)
        if not wanted or not rows:
            return [i for i, _ in rows]
        joined = "".join(normal(u["text"]) for _, u in rows)
        at = joined.find(wanted)
        if at < 0:
            return [i for i, _ in rows]
        hits, total = [], 0
        for i, unit in rows:
            size = len(normal(unit["text"]))
            if total < at + len(wanted) and total + size > at:
                hits.append(i)
            total += size
        return hits

    @staticmethod
    def _clause(rows, i):
        """The outermost numbered clause around a sentence. Chapter headings do not count."""
        chain = [p for p in (*rows[i]["parents"], i) if rows[p]["level"] >= CLAUSE and not rows[p]["heading"]]
        return chain[0] if chain else None

    def _related(self, rows, cited, other):
        if other in rows[cited]["parents"]:
            return "heading"
        if cited in rows[other]["parents"] and rows[cited]["level"] >= CLAUSE:
            return "adjacent"
        root = self._clause(rows, cited)
        if root is not None and root == self._clause(rows, other):
            return "adjacent"
        # Unnumbered prose has no clause boundary. Only the directly neighbouring sentence qualifies.
        if (abs(cited - other) == 1 and not rows[max(cited, other)]["level"]
                and rows[cited]["parents"][-1:] in (rows[other]["parents"][-1:], (other,))
                and not rows[other]["heading"]):
            return "adjacent"

    def touched(self, page, location, quote=""):
        """Map each change to how directly it concerns one citation. Unrelated clauses are absent."""
        hits = self.locate(page, location, quote)
        found = {}
        for n, row in enumerate(self.changes):
            how = None
            if row["kind"] == "scope":
                how = "scope" if row["old"][0] == page else None
            elif row["old"] and row["old"][0] == page and row["old"][1] in hits:
                how = "cited"
            elif row["old"] and row["old"][0] == page:
                how = next(filter(None, (self._related(self.old[page], i, row["old"][1]) for i in hits)), None)
            if not how and row["new"] and row["new"][1] is not None:
                for i in hits:
                    link = self.links.get((page, i))
                    if link and link[0] == row["new"][0] and link[1] != row["new"][1]:
                        how = self._related(self.new[link[0]], link[1], row["new"][1])
                        if how:
                            break
            if how:
                found[n] = how
        return found

    def position(self, page, location, quote=""):
        """Where a citation can be read in the new set. A deleted clause has no position."""
        result, wanted = [], normal(quote)
        for i in self.locate(page, location, quote):
            if link := self.links.get((page, i)):
                unit = self._new(link)
                exact = wanted and wanted in normal(unit["text"])
                row = {"page": link[0], "location": unit["location"], "quote": quote if exact else unit["text"]}
                if row not in result:
                    result.append(row)
        return result

    def documents(self):
        """One account per file, including files whose wording did not change."""
        counts = Counter((c["old"] or c["new"])[0] for c in self.changes)
        rows = [{"before": k, "after": self.pairs.get(k), "name": self.after[self.pairs[k]]["name"]
                 if k in self.pairs else d["name"], "changes": counts[k]} for k, d in self.before.items()]
        return rows + [{"before": None, "after": k, "name": d["name"], "changes": counts[k]}
                       for k, d in self.after.items() if k not in self.pairs.values()]


def compare(before, after):
    return Comparison(before, after)
