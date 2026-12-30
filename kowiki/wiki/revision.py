"""Clause-level comparison of two sets of text sources. No model, storage or business definition.

Every sentence of the old sources ends up in exactly one state: same, number, changed, moved or removed.
Every sentence of the new sources is same, number, changed, moved or added. Nothing is dropped silently.
"number" is equal wording behind another leading number that is not provably just a clause number.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

from ..registry import digest

SENTENCE = re.compile(r"[^\n。！？；]*[。！？；]+|[^\n。！？；]+")
PAGE_NUMBER = re.compile(r"(?P<dash>[-—]\s*)?(?P<named>第\s*)?(?P<page>\d+)(?:\s*/\s*(?P<of>\d+))?(?P<unit>\s*页)?"
                         r"(?:[\s,，]*(?P<total>共\s*\d+\s*页))?(?(dash)\s*[-—])")
CHINESE = "一二三四五六七八九十百零〇两"
NUMBER = rf"([{CHINESE}\d]+)"
MARKERS = (
    # "第3条件", "第3节点" and "第3项目" name a thing. They do not number a clause.
    ("章", re.compile(rf"第\s*{NUMBER}\s*[章篇编](?![程节幅号组制码])\s*"), 1),
    ("节", re.compile(rf"第\s*{NUMBER}\s*节(?![点能约目日奏流制])\s*"), 2),
    ("条", re.compile(rf"第\s*{NUMBER}\s*条(?![件形目例款码纹])\s*"), 4),
    ("款", re.compile(rf"第\s*{NUMBER}\s*款(?![目项式额])\s*"), 8),
    ("项", re.compile(rf"第\s*{NUMBER}\s*项(?![目项式额])\s*"), 8),
    ("附录", re.compile(rf"附录\s*([A-Z{CHINESE}\d]*)\s+"), 1),
    ("、", re.compile(rf"([{CHINESE}]+)、\s*(?![{CHINESE}])"), 3),
    ("（", re.compile(rf"[（(]\s*{NUMBER}\s*[）)]\s*"), 9),
    ("）", re.compile(r"(\d+)\s*[）)、]\s*(?!\d)"), 10),
    (".", re.compile(r"(\d+)[.．]\s*(?!\d)(?=\S)"), 10),
)
VALUE = re.compile(rf"[A-Za-z\d.%/{CHINESE}千万亿-]")
MARKDOWN = re.compile(r"(#{1,6})\s+")
BARE = re.compile(r"(\d{1,2}(?:\.\d{1,2}){0,5})[^\S\n]+(?=[^\W\d_])")
CLAUSE = 4
# Wording that turns the number before it into an amount, a limit or the name of a thing.
AMOUNT = re.compile(
    "[年月日天时分秒小米毫厘千公里吨克斤升度摄安伏瓦赫欧牛帕兆个根台套组件处种项条张页块只支片面层级次人倍元折成平立方株头颗路端口芯对串并"
    "节段座间栋户周季万亿百十类号档期批相轮回副把辆箱包桶瓶份门扇孔道排列行格位名家所站]|工作日|自然日|日历日|星期"
    "|[A-Za-zμΩ°℃]{1,4}(?![A-Za-z])|[\u4e00-\u9fff]{1,4}?(?:以[上下内外前后]|之[内前后间]|[内前后起])")
# Things counted with the same words as clauses, such as "第2条线路" or "第3项工程".
THINGS = {family: re.compile(rf"[\u4e00-\u9fff]{{0,3}}?(?:{words})") for family, words in {
    "条": "[线缆管路链道街河沟槽渠隧]|光纤|流水|记录|信息|规则|意见|建议|消息|命令|数据|指令|告警",
    "节": "[车杆塔缆]|电池|管段|课",
    "款": "[机车]|型号|产品|终端|软件|设备|手册",
    "项": "工程|工作|任务|指标|参数|服务|业务|费用|技术|检查|检测|检验|试验|设备|作业|目标|措施|内容"}.items()}


@dataclass
class Marker:
    """A number in front of a sentence, before it is known whether it only numbers the clause."""
    family: str
    numbers: tuple
    shown: str
    level: int
    cut: int
    lead: str
    amount: bool
    head: tuple = (0, 0)
    loose: bool = False
    doubt: bool = False
    # True: only a clause number. False: probably, so a person checks a change. None: part of the wording.
    sure: bool | None = None


def normal(text):
    """Ignore layout only. Case, width, superscripts and units can carry the actual change."""
    return re.sub(r"(?<=\d)\s+(?=\d)|(?<=[A-Za-z])\s+(?=[A-Za-z])|(\s+)",
                  lambda m: "" if m[1] else " ", text)


def _value(text):
    """25, 二十五 and 一百零五 as integers."""
    total = digit = 0
    for char in text:
        if char in "十百":
            total += (digit or 1) * (10 if char == "十" else 100)
            digit = 0
        else:
            digit = digit * 10 + int(char) if char.isdigit() else "零一二三四五六七八九".find({"〇": "零", "两": "二"}.get(char, char))
    return total + digit


def _read(text, line):
    """The number a sentence starts with. A bare one is only considered at the start of a line."""
    head = MARKDOWN.match(text)
    level = len(head[1]) - 6 if head else 0
    start = head.end() if head else 0
    for family, pattern, rank in MARKERS:
        if match := pattern.match(text, start):
            rest = text[match.end():]
            numbers = () if family == "附录" else (_value(match[1]),)
            things = THINGS.get(family) if family in "章节条款项" else AMOUNT
            return Marker(family, numbers, normal(match[0]), level or rank, match.end(), normal(rest)[:2],
                          bool(things and family != "附录" and things.match(rest)), (level, start),
                          bool(rest and family in THINGS and not match[0][-1].isspace() and not re.match(r"[：:．.（(【\[《“]", rest)))
    if line and (match := BARE.match(text, start)):
        rest = text[match.end():]
        return Marker("", tuple(map(int, match[1].split("."))), match[1], level or CLAUSE + match[1].count("."),
                      match.end(), normal(rest)[:2], bool(AMOUNT.match(rest)), (level, start))
    return Marker("", (), "", level, start, "", False, sure=True) if head else None


def _runs(rows):
    """Consecutive numbers of one kind. A list may start again, and two claims to one number are doubtful."""
    runs, ends, holder = [], defaultdict(list), {}
    for row in rows:
        value = row.numbers[-1]
        if value > 1 and ends[value - 1]:
            run = ends[value - 1].pop()
        else:
            run = []
            if (other := holder.get(value)) and (value > 1 or other is runs[-1] and len(other) == 1):
                next(o for o in other if o.numbers[-1] == value).doubt = True
                row.doubt = other[-1].numbers[-1] == value
            runs.append(run)
        run.append(row)
        ends[value].append(run)
        holder[value] = run
    return runs


def _judge(markers):
    """Trust a number only where its neighbours leave no other reading.

    A changed amount must never pass as renumbering. In doubt the number stays under review.
    """
    groups = defaultdict(list)
    for row in markers:
        if row.numbers:
            groups[row.family, row.numbers[:-1]].append(row)
    bare = [row for row in markers if row.numbers and not row.family]
    parents = {id(a) for a, b in zip(bare, bare[1:]) if b.numbers == (*a.numbers, 1)}
    known = {row.numbers for row in bare}
    for (family, prefix), rows in groups.items():
        for run in _runs(rows):
            first = run[0].numbers[-1] <= 1
            size = len(run) + bool(prefix and prefix in known)
            for i, row in enumerate(run):
                repeated = any(row.lead == o.lead for o in (*run[max(0, i-1):i], *run[i+1:i+2]))
                clear = not row.doubt and not repeated
                if family == "章":
                    row.sure = True
                elif family in THINGS and row.loose:
                    row.sure = False if len(run) >= 2 and (not row.amount or clear and len(run) >= 3) else None
                elif family:
                    ordered = clear and len(run) >= 3 and (first or family in THINGS)
                    row.sure = True if not row.amount or ordered else False if len(run) >= 2 else None
                elif len(row.numbers) >= 3:
                    row.sure = None if size < 2 else first and not row.doubt
                elif clear and not row.amount and (first and size >= 3 or id(row) in parents):
                    row.sure = True
                elif first and size >= 2 or id(row) in parents or clear and not row.amount and size >= 3:
                    row.sure = False
    for row in markers:
        if row.family == "附录":
            row.sure = True


def _markers(passages):
    """Every sentence start with a clause number or a heading mark, judged over the whole document."""
    found = {}
    for n, row in enumerate(passages):
        text = row["text"]
        for match in SENTENCE.finditer(text):
            start = match.start() + len(match[0]) - len(match[0].lstrip())
            line = not text[text.rfind("\n", 0, start)+1:start].strip()
            if marker := _read(match[0].strip(), line):
                found[n, start] = marker
    _judge(list(found.values()))
    for key, row in list(found.items()):
        if row.sure is None:
            # The number belongs to the wording. A heading mark in front of it still counts.
            del found[key]
            if row.head[0]:
                found[key] = Marker("", (), "", *row.head, "", False, sure=True)
    return found


def _folios(passages):
    """Lines at the edge of a page that hold only its number, and those that could also be a value.

    A lone "36", "1/2" or "-5" can be a limit from a table. It counts as a page number only if other pages
    continue the sequence at the same edge, and a total after a slash is the number of the last page.
    """
    pages, found = {}, []
    for n, row in enumerate(passages):
        place, _, page = row["location"].partition(":")
        lines = [m for m in re.finditer(r"[^\n]+", row["text"]) if m[0].strip()]
        if place != "page" or not page.isdigit() or not lines:
            continue
        pages[int(page)] = n
        for edge, line in {"last": lines[-1], "first": lines[0]}.items():
            if match := PAGE_NUMBER.fullmatch(line[0].strip()):
                start = line.start() + len(line[0]) - len(line[0].lstrip())
                found.append(((n, start), int(match["page"]) - int(page), match["of"], (edge, match["of"]),
                              bool(match["named"] and match["unit"] and match["total"]), len(lines) == 1))
    runs = Counter((offset, *form) for _, offset, _, form, *_ in found)
    last = max(pages, default=0)

    def proven(offset, total, form):
        several = runs[offset, *form] >= max(2 if not offset else 3, len(pages) / 2)
        return several and (total is None or int(total) == last + offset)

    named, counted, lone = set(), {}, set()
    for at, offset, total, form, explicit, alone in found:
        if explicit:
            named.add(at)
        elif not alone and proven(offset, total, form):  # A page with nothing else on it can be a value by itself.
            counted[at] = (int(passages[at[0]]["location"].partition(":")[2]), form[0], offset, total is not None)
        else:
            lone.add(at)
    return Folios(named, counted, lone, last)


@dataclass
class Folios:
    """Page numbers by their own wording, those counted on from page to page, and numbers that prove nothing."""
    named: set
    counted: dict
    lone: set
    last: int

    def agrees(self, other):
        """Whether both editions number their common pages alike, so that no counted number can hide a change."""
        both = min(self.last, other.last)
        ours, theirs = ({row for row in side.counted.values() if row[0] <= both} for side in (self, other))
        return ours == theirs


def _split(row, marked, folios):
    """Sentences in one passage. Wrapped PDF lines are joined unless a new clause starts."""
    pending = None
    for match in SENTENCE.finditer(row["text"]):
        raw = match[0]
        lead = len(raw) - len(raw.lstrip())
        text = raw.strip()
        if not text:
            continue
        start = match.start() + lead
        if start in folios:
            continue
        joins = (row["location"].startswith("page:") and pending and start not in marked and pending[1] - pending[0] >= 16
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


def units(doc, folios=None, *, counted=True):
    """Addressable sentences and the clause or heading each belongs to."""
    rows, open_ = [], []
    markers, folios = _markers(doc["passages"]), folios or _folios(doc["passages"])
    lone = folios.lone if counted else folios.lone | folios.counted.keys()
    places, skipped = defaultdict(set), defaultdict(set)
    for spots, found in ((places, markers), (skipped, folios.named | (folios.counted.keys() if counted else set()))):
        for n, start in found:
            spots[n].add(start)
    for n, row in enumerate(doc["passages"]):
        for start, end in _split(row, places[n], skipped[n]):
            text = row["text"][start:end]
            marker = markers.get((n, start))
            level = marker.level if marker else 0
            body = normal(text[marker.cut:] if marker else text)
            if level:
                open_ = [p for p in open_ if rows[p]["level"] < level]
            rows.append({
                "page": doc["id"], "location": row["location"], "start": start, "end": end, "text": text,
                "number": marker.shown if marker else "", "sure": not marker or marker.sure, "level": level, "key": body or normal(text), "parents": tuple(open_),
                "folio": (n, start) in lone, "heading": bool(level and len(body) <= 40 and text[-1] not in "。！？；：:，,"),
            })
            if level:
                open_.append(len(rows) - 1)
    return rows


def _joined(rows):
    """The wording without its line breaks. Values in neighbouring cells stay apart: "1", "12" is not "11", "2"."""
    text = ""
    for row in rows:
        part = normal(row["text"]) if text else row["key"]
        text += ("\n" if VALUE.fullmatch(text[-1:]) and VALUE.match(part) else "") + part
    return text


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
        old, new = ({k: _folios(d["passages"]) for k, d in docs.items()} for docs in (self.before, self.after))
        self.old = {k: units(d, old[k]) for k, d in self.before.items()}
        self.new = {k: units(d, new[k]) for k, d in self.after.items()}
        self.pairs = _pair(self.before, self.after, {**self.new, **self.old})
        for a, b in self.pairs.items():
            if not old[a].agrees(new[b]):
                # "2", "3", "4" became "3", "4", "5". That is a new cover page, or three new limits.
                self.old[a] = units(self.before[a], old[a], counted=False)
                self.new[b] = units(self.after[b], new[b], counted=False)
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
                if op == "replace" and _joined(left[a:b]) == _joined(right[c:d]):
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

    def _displaced(self, key, i, ref, state):
        """Equal wording in another place can apply to something else, or happen in another order.

        A block that moved as a whole is reported once, at its first sentence. A new or deleted heading is
        reported itself.
        """
        page, j = ref
        above = {self.links.get((key, p), (None, None))[:2] for p in self.old[key][i]["parents"]} - {(None, None)}
        now = {(page, p) for p in self.new[page][j]["parents"]}
        if above - now or (now - above) & self._origin.keys():
            return True
        before, after = (self.links.get((key, i + step), (None, None))[:2] == (page, j + step) for step in (-1, 1))
        # Equal text that was only read differently stays in place next to either neighbour.
        return state == "moved" and not before or state == "changed" and not (before or after or i == j)

    def _changes(self):
        rows, self._origin = [], {link[:2]: old for old, link in self.links.items()}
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
                equal = normal(unit["text"]) == normal(after["text"])
                if state in ("same", "moved") or equal:
                    state = "moved" if (self.pairs.get(key) != ref[0]
                                        or self._displaced(key, i, ref, state)) else "same"
                if state == "same" and equal:
                    continue  # Even if its number was read differently in the two documents.
                if state == "same":
                    if unit["number"] != after["number"] and not (unit["sure"] and after["sure"]):
                        # It may be a limit, or the name of a thing. Only a person can tell.
                        rows.append({"kind": "number", "old": (key, i), "new": ref})
                    elif unit["number"] != after["number"]:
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
