"""List what a person changed in Office. Compares the file we issued with the file that came back.

Works on bytes and one rendered draft. It never edits either file, and never decides whether a
change is right. Everything that cannot be matched is listed instead of dropped.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from decimal import Decimal
from difflib import SequenceMatcher
from io import BytesIO
from posixpath import basename

from ...ontology import require
from ...registry import digest
from ...sources import fingerprint, inspect_package
from . import figures
from .fidelity import _dice, _group, _position, _tokens
from .native import cell_token

FORMAT = "ko-office-return/1"
_NS = {"mc": "http://schemas.openxmlformats.org/markup-compatibility/2006"}
_DRAWING = "http://schemas.openxmlformats.org/drawingml/2006/main"
_EMPTY = "（空）"
_RESCALED = re.compile(r'[%万亿千百]|"\s*[KkMmBb\d]|,(?![#0?])')  # A number format that prints another amount or unit.
_MOVE = 0.004  # About five pixels on the 1280 canvas. Office rounds far below this.


def _style(xml, own="./p:spPr"):
    """Explicit formatting a reader would notice. Theme defaults stay out of the comparison."""
    def paint(path):
        for node in xml.xpath(path):
            return node.get("val", "").upper()
        return ""

    runs = [r for r in xml.xpath(".//a:r[a:t]") if "".join(r.xpath("./a:t/text()")).strip()]

    def each(attr, off):
        values = {(r.xpath("string(./a:rPr/@" + attr + ")") or off) for r in runs}
        return sorted({"0": off, "false": off, "true": "1"}.get(v, v) for v in values)

    return {
        "fill": paint(own + "/a:solidFill/*"),
        "line": paint(own + "/a:ln/a:solidFill/*"),
        "size": sorted({round(int(v) / 100, 1) for v in xml.xpath(".//a:r/a:rPr/@sz") if v.isdigit()}) if runs else [],
        "color": sorted({v.upper() for v in xml.xpath(".//a:r/a:rPr/a:solidFill/*/@val")}) if runs else [],
        "bold": each("b", "0"),
        "italic": each("i", "0"),
        "underline": each("u", "none"),
        "strike": each("strike", "noStrike"),
    }


def _turn(xml):
    for node in xml.xpath("./p:spPr/a:xfrm | ./p:xfrm"):
        return round(int(node.get("rot") or 0) / 60000) % 360
    return 0


def _grid(table):
    rows = []
    for row in table.rows:
        cells = []
        for cell in row.cells:
            cells.append(None if cell.is_spanned else {
                "id": cell_token(cell), "text": cell.text, "style": _style(cell._tc, "./a:tcPr"),
                "span": (cell.span_height, cell.span_width),
            })
        rows.append(cells)
    return rows


def _texts(grid):
    """The wording a reader finds at every position. Merged cells share theirs."""
    result = {(r, c): "" for r, row in enumerate(grid) for c in range(len(row))}
    for r, row in enumerate(grid):
        for c, cell in enumerate(row):
            if cell:
                # Merging the same name twice leaves it on two lines.
                text = "\n".join(dict.fromkeys(cell["text"].split("\n"))) if cell["span"] != (1, 1) else cell["text"]
                result.update({(i, j): text for i in range(r, r + cell["span"][0]) for j in range(c, c + cell["span"][1])
                               if (i, j) in result})
    return result


def _written(host):
    """Text typed into a chart. Fields such as [VALUE] repeat the data and are left out."""
    return "\n".join(filter(None, ("".join(p.xpath("./a:r/a:t/text()")).strip() for p in host.xpath(".//a:p"))))


def _cached(node, path):
    """Cached chart points by their own index. Office leaves an empty cell out of the list."""
    rows = {}
    for host in node.xpath(path):
        for point in host.xpath(".//c:lvl[1]/c:pt") or host.xpath(".//c:pt"):
            if point.get("idx", "").isdigit():
                rows[int(point.get("idx"))] = "".join(point.xpath("./c:v/text()")).strip()
    return rows


def _measure(value):
    """Office writes 2.3 as 2.2999999999999998. An error value has no amount."""
    try:
        number = Decimal(repr(float(value)))
    except ValueError:
        return None
    return f"{number.normalize():f}" if number.is_finite() else None


def _series(node):
    names, values = _cached(node, "./c:cat | ./c:xVal"), _cached(node, "./c:val | ./c:yVal")
    typed = {row.xpath("string(./c:idx/@val)"): _written(row) for row in node.xpath("./c:dLbls/c:dLbl[c:tx]")}
    return {
        "name": "".join(node.xpath("./c:tx//c:v/text()")).strip(),
        "outer": ["".join(p.xpath("./c:v/text()")) for p in node.xpath("./c:cat//c:lvl[position()>1]/c:pt")],
        "points": [{"label": names.get(n, ""), "value": _measure(values.get(n, "")), "typed": typed.get(str(n), "")}
                   for n in sorted({*names, *values})],
    }


def _points(shape):
    """Everything a reader can see in a chart, series by series. The embedded workbook is not read."""
    from pptx.oxml import parse_xml

    graph = shape.chart._element
    series = [_series(node) for node in graph.xpath(".//c:ser")]
    title = ""
    for node in graph.xpath("./c:chart/c:title"):
        # A title without wording of its own shows the name of a single series.
        title = _written(node) or "".join(node.xpath("./c:tx//c:v/text()")) or (series[0]["name"] if len(series) == 1 else "")
    drawn = []
    for rel in shape.chart.part.rels.values():
        if not rel.is_external and str(rel.reltype).endswith("/chartUserShapes"):
            drawn += [t for node in parse_xml(rel.target_part.blob).iter("{%s}p" % _DRAWING)
                      if (t := "".join(v.text or "" for v in node.iter("{%s}t" % _DRAWING)).strip())]
    return {"title": title, "series": series, "drawn": drawn, "kind": str(shape.chart.chart_type),
            "axes": [t for node in graph.xpath("./c:chart/c:plotArea/*/c:title") if (t := _written(node))],
            "units": [*graph.xpath("./c:chart/c:plotArea/*/c:dispUnits/*/@val"), *sorted({
                f for f in graph.xpath(".//c:dLbls/c:numFmt/@formatCode | .//c:dLbl/c:numFmt/@formatCode | .//c:ser/c:val//c:formatCode/text()")
                if _RESCALED.search(f)})]}


def _chart_text(points):
    lines = [points["title"]] if points["title"] else []
    for series in points["series"]:
        if len(points["series"]) > 1:
            lines.append(f"【{series['name'] or '未命名系列'}】")
        lines += [f"{p['label']}  {p['value'] or _EMPTY}" + (f"（标签写作“{p['typed']}”）" if p["typed"] else "")
                  for p in series["points"]]
    return "\n".join(lines + points["axes"] + points["drawn"])


def _shape(shape, transform, size, slide):
    from pptx.enum.shapes import MSO_SHAPE_TYPE

    name = shape.name or ""
    row = {"name": name, "token": name[3:] if name.startswith("kw:") else "", "uid": shape.shape_id,
           "text": shape.text_frame.text if shape.has_text_frame else "",
           "box": _position(shape, transform, size), "turn": _turn(shape._element),
           "style": _style(shape._element), "kind": "text", "placeholder": bool(shape.is_placeholder)}
    if shape.has_table:
        row.update(kind="table", grid=_grid(shape.table))
        row["text"] = "\n".join(" | ".join(c["text"] for c in r if c) for r in row["grid"])
    elif shape.has_chart:
        row.update(kind="chart", points=_points(shape))
        row["text"] = _chart_text(row["points"])
    elif shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
        row["kind"] = "picture"
        for rid in shape._element.xpath(".//a:blip/@r:embed")[:1]:
            row["graphic"] = digest(slide.part.related_part(rid).blob)
    elif shape.shape_type == MSO_SHAPE_TYPE.LINE:
        row["kind"] = "line"
        row["link"] = [int(v) for v in shape._element.xpath(".//a:stCxn/@id | .//a:endCxn/@id")]
    elif shape._element.tag.endswith("}graphicFrame"):
        row["kind"] = "unknown"
    return row


def _walk(shapes, transform, size, slide, out, depth=0):
    require(depth <= 16 and len(out) <= 1400, "形状组合层次过深或单页内容过多")
    known = {s._element: s for s in shapes}
    for node in shapes._spTree.iterchildren("*"):
        shape = known.get(node)
        tag = node.tag.rpartition("}")[2]
        if shape is None:
            if tag not in ("nvGrpSpPr", "grpSpPr", "extLst"):
                # Ink, SmartArt fallbacks, video or later features. Say so rather than skip them.
                texts = node.xpath(".//mc:Choice//*[local-name()='t']/text()", namespaces=_NS)
                out.append({"name": "", "token": "", "uid": 0, "text": "".join(texts), "box": [0, 0, 0, 0],
                            "turn": 0, "style": {}, "kind": "unknown", "placeholder": False})
        elif tag == "grpSp":
            _walk(shape.shapes, _group(shape, transform), size, slide, out, depth + 1)
        else:
            out.append(_shape(shape, transform, size, slide))


def _backdrop(slide):
    """Visible content a layout or master adds to the slide. Exported decks have none."""
    rows = []
    for host in (slide.slide_layout, slide.slide_layout.slide_master):
        for shape in host.shapes:
            if not shape.is_placeholder:
                rows.append(f"{shape.shape_type}:{shape.text_frame.text if shape.has_text_frame else ''}")
    return sorted(rows)


def read(raw):
    """Read a presentation that someone else may have saved. No macros, links or renderers run."""
    from pptx import Presentation

    inspect_package(raw, ".pptx")
    try:
        deck = Presentation(BytesIO(raw))
        size = (deck.slide_width, deck.slide_height)
        require(all(n and n > 0 for n in size) and 0 < len(deck.slides) <= 220, "只支持 1 到 220 页的 PPTX")
        pages = []
        for number, slide in enumerate(deck.slides, 1):
            shapes = []
            _walk(slide.shapes, (1, 1, 0, 0), size, slide, shapes)
            uids = {s["uid"]: s for s in shapes}
            for s in shapes:
                if "link" in s:
                    s["link"] = [uids[k]["token"] or uids[k]["name"] if k in uids else "" for k in s["link"]]
            parts = [basename(str(r.reltype)) for r in slide.part.rels.values()]
            pages.append({
                "number": number, "shapes": shapes,
                "hidden": slide._element.get("show") == "0",
                "notes": slide.notes_slide.notes_text_frame.text
                if slide.has_notes_slide and slide.notes_slide.notes_text_frame is not None else "",
                "comments": sum(1 for p in parts if p == "comments"),
                "background": [v.upper() for v in slide._element.xpath("./p:cSld/p:bg//a:solidFill/*/@val")],
                "motion": bool(slide._element.xpath("./p:timing//p:par//p:cTn[@presetID]")),
                "backdrop": _backdrop(slide),
            })
        core = deck.core_properties
        return {"size": [size[0], size[1]], "pages": pages, "subject": core.subject or "", "keywords": core.keywords or ""}
    except (KeyError, AttributeError, TypeError, IndexError) as exc:
        raise ValueError("无法读取演示文稿，请在 PowerPoint 里另存为 .pptx 后重试") from exc


def stamp(raw):
    """Which project and revision issued this file. Empty when the marking was removed."""
    from pptx import Presentation

    inspect_package(raw, ".pptx")
    try:
        core = Presentation(BytesIO(raw)).core_properties
    except (KeyError, AttributeError, TypeError, ValueError) as exc:
        raise ValueError("无法读取演示文稿，请在 PowerPoint 里另存为 .pptx 后重试") from exc
    project, sep, rev = (core.subject or "").partition(" / r")
    if core.keywords != "ko-lineage/1" or not sep or not rev.isdigit():
        return None
    return {"project": project, "rev": int(rev)}


# Matching ---------------------------------------------------------------------------------------


def _similar(a, b):
    if figures.compact(a) == figures.compact(b):
        return 1.0
    return _dice(_tokens(a), _tokens(b))


def _near(a, b):
    return all(abs(a["box"][i] + a["box"][i + 2] / 2 - b["box"][i] - b["box"][i + 2] / 2) < 0.15 for i in (0, 1))


def _home(page):
    count = Counter(s["token"].partition("/")[0] for s in page["shapes"] if s["token"])
    return count.most_common(1)[0][0] if count else ""


def _pair_pages(before, after):
    """Match returned slides to issued ones. The remainder are copies or new slides."""
    ids = [_home(p) for p in before]
    text = [" ".join(s["text"] for s in p["shapes"]) for p in before]
    words = [" ".join(s["text"] for s in p["shapes"]) for p in after]
    pairs, copies, how = {}, {}, {}
    claims = defaultdict(list)
    for j, page in enumerate(after):
        if (key := _home(page)) and key in ids:
            claims[ids.index(key)].append(j)
    for i, rows in claims.items():
        best = max(rows, key=lambda j: (_similar(text[i], words[j]), -abs(i - j), -j))
        pairs[best], how[best] = i, "id"
        copies.update({j: i for j in rows if j != best})
    left = [i for i in range(len(before)) if i not in pairs.values()]
    options = sorted(((_similar(text[i], words[j]), -abs(i - j), i, j) for i in left for j in range(len(after))
                      if j not in pairs and j not in copies and text[i].strip()), reverse=True)
    for score, _, i, j in options:
        if score >= 0.5 and i not in pairs.values() and j not in pairs:
            pairs[j], how[j] = i, "content"
    return pairs, copies, how


def _pair_shapes(before, after, taken):
    """Names first, then wording and position for shapes whose name was lost."""
    pairs, how = [], {}
    free = set(range(len(after)))
    index = defaultdict(list)
    for j, s in enumerate(after):
        if s["token"]:
            index[s["token"]].append(j)
    left = []
    for i, b in enumerate(before):
        rows = [j for j in index.get(b["token"], ()) if j in free and after[j]["kind"] == b["kind"]]
        if not rows:
            left.append(i)
            continue
        j = max(rows, key=lambda j: (_similar(b["text"], after[j]["text"]), _near(b, after[j]), -j))
        pairs.append((i, j))
        how[j] = "id"
        free.discard(j)
    options = []
    for i in left:
        for j in free:
            a, b = before[i], after[j]
            # A valid name that belongs to another element is a copy, never a replacement.
            if (a["kind"] == b["kind"] and a["kind"] != "line" and a["text"].strip()
                    and b["token"] not in taken):
                score = _similar(a["text"], b["text"])
                if score == 1 or (score >= 0.6 and _near(a, b)):
                    options.append((score, _near(a, b), -abs(i - j), i, j))
    for _, _, _, i, j in sorted(options, reverse=True):
        if i in left and j in free:
            pairs.append((i, j))
            how[j] = "content"
            left.remove(i)
            free.discard(j)
    return pairs, how, left, sorted(free)


def _align(before, after, score):
    """Order-preserving alignment. Equal gaps between two matches are then paired in order."""
    n, m = len(before), len(after)
    best = [[0.0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        for j in range(m - 1, -1, -1):
            s = score(before[i], after[j])
            best[i][j] = max(best[i + 1][j], best[i][j + 1], best[i + 1][j + 1] + s if s >= 0.5 else 0)
    pairs, i, j = {}, 0, 0
    while i < n and j < m:
        s = score(before[i], after[j])
        if s >= 0.5 and abs(best[i][j] - best[i + 1][j + 1] - s) < 1e-9:
            pairs[i] = j
            i, j = i + 1, j + 1
        elif best[i + 1][j] >= best[i][j + 1]:
            i += 1
        else:
            j += 1
    # A row that only changed place keeps its identity.
    for i in range(n):
        if i not in pairs:
            for j in range(m):
                if j not in pairs.values() and score(before[i], after[j]) >= 0.95:
                    pairs[i] = j
                    break
    marks = [(-1, -1), *sorted(pairs.items()), (n, m)]
    for (a, b), (c, d) in zip(marks, marks[1:]):
        rows = [i for i in range(a + 1, c) if i not in pairs]
        cols = [j for j in range(b + 1, d) if j not in pairs.values()]
        if rows and len(rows) == len(cols):
            pairs.update(zip(rows, cols))
    return pairs


def _pair_grid(before, after):
    def cell(a, b):
        if a is None or b is None:
            return float(a is b)
        if a["id"] and b["id"]:
            return 1.0 if a["id"] == b["id"] else 0.0
        return float(figures.compact(a["text"]) == figures.compact(b["text"]))

    def line(a, b):
        return sum(cell(x, y) for x, y in zip(a, b)) / max(len(a), len(b), 1)

    def column(rows):
        return [list(c) for c in zip(*rows)]

    if len(before[0]) == len(after[0]):
        # A column moved with its figures keeps its identity. Equal evidence favours the old place.
        def shared(a, b):
            left, hits = [x for x in a if x], 0
            for y in filter(None, b):
                hit = next((x for x in left if cell(x, y)), None)
                if hit:
                    left.remove(hit)
                    hits += 1
            return hits

        old, new = column(before), column(after)
        options = sorted(((shared(a, b), c == d, -abs(c - d), -c, -d) for c, a in enumerate(old) for d, b in enumerate(new)), reverse=True)
        cols = {}
        for hits, _, _, c, d in options:
            if -c not in cols and -d not in cols.values() and (hits or c == d):
                cols[-c] = -d
        cols = dict(sorted(cols.items()))
        rows = _align([[r[c] for c in cols] for r in before], [[r[d] for d in cols.values()] for r in after], line)
    elif len(before) == len(after):
        rows = {r: r for r in range(len(before))}
        cols = _align(column(before), column(after), line)
    else:
        # Both dimensions changed. The heading row settles the columns first.
        cols = _align([[c] for c in before[0]], [[c] for c in after[0]], line)
        rows = _align([[r[c] for c in cols] for r in before], [[r[c] for c in cols.values()] for r in after], line)
    return rows, cols


def _pair_series(before, after):
    """Series by name, then by their data. A series keeps its identity when it is only renamed."""
    def alike(a, b):
        here = {(figures.compact(p["label"]), p["value"]) for p in b["points"]}
        names = {n for n, _ in here}
        return sum(((n := figures.compact(p["label"])), p["value"]) in here or 0.5 * (n in names) for p in a["points"])

    pairs = {}
    for i, a in enumerate(before):
        same = [j for j, b in enumerate(after) if j not in pairs.values() and figures.compact(b["name"]) == figures.compact(a["name"])]
        if same:
            pairs[i] = max(same, key=lambda j: (alike(a, after[j]), -j))
    for i, a in enumerate(before):
        left = [j for j in range(len(after)) if j not in pairs.values()]
        if i not in pairs and left:
            best = max(left, key=lambda j: (alike(a, after[j]), -j))
            if alike(a, after[best]) or len(before) == len(after):
                pairs[i] = best
    return pairs


def _pair_points(before, after):
    """Points by category name. A renamed category is paired by its place and never by its value."""
    old, new = ([figures.compact(figures.plain(p["label"])) for p in rows] for rows in (before, after))
    pairs = {i: new.index(n) for i, n in enumerate(old) if old.count(n) == new.count(n) == 1}
    rows = [i for i in range(len(old)) if i not in pairs]
    cols = [j for j in range(len(new)) if j not in pairs.values()]
    for tag, i1, i2, j1, j2 in SequenceMatcher(None, [old[i] for i in rows], [new[j] for j in cols], autojunk=False).get_opcodes():
        if tag in ("equal", "replace"):
            pairs.update(zip(rows[i1:i2], cols[j1:j2]))
    return pairs


# Comparison -------------------------------------------------------------------------------------


def _unwrap(item, text):
    """Undo our own line wrapping, and keep every break the person typed."""
    if item is None:
        return text
    text = text.replace("\v", "\n")
    value = item["value"]
    if figures.compact(text) == figures.compact(value):
        return value
    issued = "\n".join(item["lines"])
    soft, at = set(), 0
    for i, c in enumerate(issued):
        if at < len(value) and c == value[at]:
            at += 1
        elif c == "\n":
            soft.add(i)
    drop = set()
    for tag, i1, i2, j1, _ in SequenceMatcher(None, issued, text, autojunk=False).get_opcodes():
        if tag == "equal":
            drop.update(j1 + i - i1 for i in range(i1, i2) if i in soft)
    return "".join(c for j, c in enumerate(text) if j not in drop)


_STYLES = {"fill": "填充色", "line": "边框", "size": "字号", "color": "文字颜色", "bold": "加粗",
           "italic": "斜体", "underline": "下划线", "strike": "删除线"}
_CONTENT = ("text", "added", "removed", "copied", "rows", "columns", "chart", "picture", "connector", "unknown",
            "pageAdded", "pageRemoved", "pageCopied", "pageHidden", "notes", "comments", "backdrop")


class _Comparison:
    def __init__(self, view, before, after, drafted=None):
        self.view, self.before, self.after = view, before, after
        self.sources = figures.bindings(view, drafted)
        self.facts = figures.spoken(view, self.sources)
        self.items = {i["token"]: i for p in view["pages"] for i in p["items"]}
        self.titles = {p["id"]: p["title"] for p in view["pages"]}
        self.changes, self.sightings, self.loose = [], [], []
        self.kept = Counter()
        self.heads = {}
        self.listed = figures.catalog(view, self.sources)

    def label(self, token, shape=None):
        if token in self.view["trace"]:
            return self.view["trace"][token]["label"]
        return "表格" if shape and shape["kind"] == "table" else token.partition("/")[2] or "要素"

    def add(self, kind, page, base, token, before="", after="", label="", **extra):
        row = {"kind": kind, "page": page, "basePage": base, "token": token, "label": label or self.label(token),
               "before": before, "after": after, "content": kind in _CONTENT, **extra}
        row["id"] = fingerprint([len(self.changes), row])[:20]
        self.changes.append(row)
        return row

    def claim(self, text, place, trace=None):
        """New wording has no binding. Check the amounts it gives for a record by name."""
        self.loose += [{**row, "place": place} for row in figures.claims(self.facts, text, trace)]

    def quote(self, token, text, place, *, original=False, moved=None):
        """Record what this element says about its evidence, whether or not it was edited."""
        if original and token in self.view["trace"]:
            text = self.view["trace"][token]["value"]
        trace = self.sources.get(token)
        sightings, claims = figures.heard(self.sources, self.facts, token, text, place, moved,
                                         cell="cell" in self.items.get(token, {}))
        self.sightings += sightings
        self.loose += claims
        if not trace:
            return {}
        found, extra = figures.read(trace, self.facts, text)
        moved = [r for r in found if r["value"] is None or not figures.same(r["before"], r["value"] or "", self.view["facts"][r["fact"]])]
        return {"facts": trace["direct"], **({"figures": moved} if moved else {}),
                **({"newNumbers": extra} if extra else {})}

    def style(self, before, after, page, base, token, label):
        names = [_STYLES[k] for k in _STYLES if before.get(k) != after.get(k)]
        if names:
            # A struck-out figure is a change of content, not of appearance.
            self.add("style", page, base, token, after="、".join(names), label=label,
                     content=before.get("strike") != after.get("strike"))

    def words(self, item, before, after, page, base, token, label, *, copied, how, moved=None):
        place = {"page": page, "token": token, "label": label}
        text = _unwrap(item, after)
        old = item["value"] if item else before
        if figures.compact(text) == figures.compact(old):
            self.quote(token, old, place, original=True, moved=moved)
            if text.split() != old.split() or before.replace("\v", "\n").split("\n") != after.replace("\v", "\n").split("\n"):
                self.add("spacing", page, base, token, label=label)
            else:
                self.kept["same"] += 1
            return
        self.kept["changed"] += 1
        self.add("text", page, base, token, old, text, label, how=how, copy=copied, **self.quote(token, text, place, moved=moved))

    def table(self, b, a, page, base, *, copied, how, mark=""):
        rows, cols = _pair_grid(b["grid"], a["grid"])
        name = self.label(b["token"], b) + mark
        head = [c["text"].strip() if c else "" for c in b["grid"][0]]

        def text(cells):
            return " | ".join(c["text"].strip() for c in cells if c)

        def token(cell, r, c):
            return b["token"].partition("/")[0] + "/" + cell["id"] if cell["id"] else f"{b['token']}#R{r + 1}C{c + 1}"

        for i in range(len(b["grid"])):
            if i not in rows:
                self.kept["removed"] += sum(c is not None for c in b["grid"][i])
                self.add("rows", page, base, b["token"], text(b["grid"][i]), "", f"{name} · 删除第 {i + 1} 行", how=how)
        for j in range(len(a["grid"])):
            if j not in rows.values():
                quoted = text(a["grid"][j])
                self.kept["added"] += sum(c is not None for c in a["grid"][j])
                self.add("rows", page, base, b["token"], "", quoted, f"{name} · 新增第 {j + 1} 行", how=how,
                         newNumbers=figures.numbers(quoted))
        for kind, pairs, word in (("rowOrder", rows, "行"), ("columnOrder", cols, "列")):
            order = [j for _, j in sorted(pairs.items())]
            if order != sorted(order):
                self.add(kind, page, base, b["token"], label=f"{name} · {word}的顺序有调整", how=how)
        for c in range(len(head)):
            if c not in cols:
                self.kept["removed"] += sum(b["grid"][r][c] is not None for r in rows)
                self.add("columns", page, base, b["token"], text([r[c] for r in b["grid"]]), "",
                         f"{name} · 删除“{head[c] or c + 1}”列", how=how)
        for c in range(len(a["grid"][0])):
            if c not in cols.values():
                quoted = text([r[c] for r in a["grid"]])
                self.kept["added"] += sum(a["grid"][r][c] is not None for r in rows.values())
                self.add("columns", page, base, b["token"], "", quoted, f"{name} · 新增第 {c + 1} 列", how=how,
                         newNumbers=figures.numbers(quoted))
        texts = _texts(a["grid"])

        def now(at):
            return texts[rows[at[0]], cols[at[1]]] if at[0] in rows and at[1] in cols else None

        # A figure left in place says something else once its heading is another one.
        issued = {(i, c): token(x, i, c) for i, r in enumerate(b["grid"]) for c, x in enumerate(r) if x}
        moved = figures.headed(self.view, self.sources, issued, now)
        known = {(rows[i], cols[c]): t for (i, c), t in issued.items() if t in self.listed[0] and i in rows and c in cols}
        back = {(rows[i], cols[c]): b["grid"][i][c] for i in rows for c in cols}
        fresh = {(r, c) for r, row in enumerate(a["grid"]) for c, x in enumerate(row) if x and (r, c) not in known and (
            (r, c) not in back or back[r, c] and figures.compact(back[r, c]["text"]) != figures.compact(x["text"]) and c in {k for _, k in known})}
        self.cells(texts, fresh, {"page": page, "token": b["token"], "label": name}, known, moved)
        looks = set()
        for i, j in rows.items():
            for c, d in cols.items():
                x, y = b["grid"][i][c], a["grid"][j][d]
                if x is None and y is None:
                    continue
                key = token(x, i, c) if x else b["token"]
                side = (b["grid"][i][0] or {}).get("text", "").strip()
                label = f"{name} · {side or f'第 {i + 1} 行'} · {head[c] or f'第 {c + 1} 列'}" if i else f"{name} · 表头"
                named = moved.get(key) if x else None
                if named:
                    named = {**named, "label": f"{name} · {named['label']}"}
                self.words(self.items.get(key), x["text"] if x else "", y["text"] if y else "", page, base, key, label,
                           copied=copied, how=how, moved=named)
                if x and y:
                    looks.update(k for k in _STYLES if x["style"].get(k) != y["style"].get(k))
        if looks:
            self.add("style", page, base, b["token"], after="、".join(_STYLES[k] for k in _STYLES if k in looks),
                     label=name, content="strike" in looks)

    def cells(self, texts, fresh, place, known=None, moved=None):
        sightings, claims = figures.typed_cells(self.sources, self.facts, self.listed, texts, fresh, place, known, moved)
        self.sightings += sightings
        self.loose += claims

    def boxes(self, before, after):
        """A table the workbench took apart is exported as single boxes. Its headings still name its figures."""
        tables, result = defaultdict(dict), {}
        for x, shape in enumerate(before):
            cell = self.items.get(shape["token"], {}).get("cell")
            if cell and shape["kind"] == "text":
                tables[cell["group"]][cell["row"], cell["col"]] = x
        for cells in tables.values():
            result |= figures.headed(self.view, self.sources, {at: before[x]["token"] for at, x in cells.items()},
                                     lambda at, cells=cells: after.get(cells[at]))
        return result

    def chart(self, b, a, page, base, *, copied, how, mark=""):
        item = self.items.get(b["token"])
        entries = [p.get("entry") for p in item["chart"]["points"]] if item else []
        old, new = b["points"], a["points"]
        label = self.label(b["token"]) + mark
        place = {"page": page, "token": b["token"], "label": label}
        notes, unsure = [], ""  # What makes every figure of the bound series uncertain.
        if old["units"] != new["units"]:
            notes.append("数值的显示单位或格式有变化")
            unsure = "图表的显示单位或格式改了"

        def wording(name, x, y):
            if x != y:
                self.claim(y, place)
                x, y = ("、".join(v.split("\n")) for v in (x, y))
                notes.append(f"{name}改为“{y}”" if y else f"删除{name}“{x}”")

        wording("标题", old["title"], new["title"])
        pairs = _pair_series(old["series"], new["series"])
        for i, series in enumerate(old["series"]):
            if i not in pairs:
                notes.append(f"删除系列“{series['name']}”")
                continue
            other = new["series"][pairs[i]]
            if series["name"] != other["name"]:
                notes.append(f"系列“{series['name']}”改名为“{other['name'] or _EMPTY}”")
                unsure = unsure or i == 0 and f"图表{notes[-1]}"
                self.claim(other["name"], place)
            if series["outer"] != other["outer"]:
                notes.append("上级类别有变化")
                self.claim("\n".join(other["outer"]), place)
            route = _pair_points(series["points"], other["points"])
            if [j for _, j in sorted(route.items())] != sorted(route.values()):
                notes.append("类别的顺序有调整")
            for n, point in enumerate(series["points"]):
                key = entries[n] if i == 0 and n < len(entries) and entries[n] in self.view["facts"] else None
                if n not in route:
                    notes.append(f"删除类别“{point['label']}”")
                    continue
                self.point(point, other["points"][route[n]], key, place, notes, unsure)
            for j, point in enumerate(other["points"]):
                if j not in route.values():
                    notes.append(f"新增类别“{point['label']}”")
                    self.claim(_said(point), place)
        for j, series in enumerate(new["series"]):
            if j not in pairs.values():
                notes.append(f"新增系列“{series['name']}”")
                self.series(series, place)
        for name, key in (("坐标轴标题", "axes"), ("图表内的文字", "drawn")):
            wording(name, "\n".join(old[key]), "\n".join(new[key]))
        if old["kind"] != new["kind"]:
            notes.append("图表类型有变化")
        if old == new:
            self.kept["same"] += 1
            return
        self.kept["changed"] += 1
        self.add("chart", page, base, b["token"], b["text"], a["text"], label, detail="；".join(notes), how=how, copy=copied)

    def point(self, old, new, key, place, notes, unsure):
        """One issued chart point. Its record is only confirmed by the same category with a value."""
        why, value, shared = "", new["value"], {}
        name = old["label"]
        if figures.compact(figures.plain(name)) != figures.compact(figures.plain(new["label"])):
            notes.append(f"类别“{name}”改为“{new['label'] or _EMPTY}”")
            why = f"在图表里改成了“{new['label'] or _EMPTY}”"
        elif value is None and old["value"] is not None:
            notes.append(f"“{name}”的数值被清空")
            why = "在图表里的数值被清空"
        elif unsure:
            why, shared = unsure, {"group": figures.fingerprint([place, unsure]), "now": value}
        if old["typed"] != new["typed"]:
            notes.append(f"“{name}”的数据标签改为“{new['typed']}”" if new["typed"] else f"“{name}”的数据标签恢复为数值")
        if key is None:
            if old != new:
                self.claim(_said(new), place)
            return
        fact = self.view["facts"][key]
        if not figures.is_numeric(fact) and not figures.same(figures.display(fact["value"]), old["value"] or "", fact):
            # The Agent drew a figure of its own next to a record made of words. Only a change is in question.
            if value != old["value"] and not why:
                why = f"在图表里从 {old['value']} 改成了 {value}"
            value = None
        if why or value is not None:
            self.sightings.append({"fact": key, "before": old["value"], "value": None if why else value, "why": why, "place": place, **shared})
        if new["typed"]:
            # A label typed over the bar is what the reader sees, whatever the data says.
            if typed := figures.amount(new["typed"]):
                self.sightings.append({"fact": key, "before": old["value"], "value": typed, "place": place})
            else:
                self.claim(new["typed"], place)

    def series(self, series, place):
        self.claim(series["name"], place)
        for point in series["points"]:
            self.claim(_said(point), place)

    def fresh(self, s, place):
        """A shape nobody issued. Tables and charts keep their structure, so a heading never runs into the next row."""
        if s["kind"] == "table":
            texts = _texts(s["grid"])
            self.cells(texts, {(r, c) for r, c in texts if s["grid"][r][c]}, place)
        elif s["kind"] == "chart":
            points = s["points"]
            self.claim("\n".join([points["title"], *points["axes"], *points["drawn"]]), place)
            for series in points["series"]:
                self.series(series, place)
        else:
            self.claim(s["text"], place)

    def shape(self, b, a, page, base, *, copied, how):
        token, label = b["token"], self.label(b["token"], b)
        if b["kind"] == "table":
            self.table(b, a, page, base, copied=copied, how=how)
        elif b["kind"] == "chart":
            self.chart(b, a, page, base, copied=copied, how=how)
        elif b["kind"] == "line":
            if b["link"] != a["link"]:
                self.kept["changed"] += 1
                self.add("connector", page, base, token, " → ".join(map(self.label, b["link"])),
                         " → ".join(self.label(v) if v else "未连接" for v in a["link"]) or "未连接", label)
            else:
                self.kept["same"] += 1
        else:
            self.words(self.items.get(token), b["text"], a["text"], page, base, token, label, copied=copied, how=how,
                       moved=self.heads.get(token))
            if b.get("graphic") != a.get("graphic"):
                self.add("picture", page, base, token, label=label)
        if b["kind"] not in ("line", "table") and (b["turn"] != a["turn"] or any(
                abs(x - y) > _MOVE for x, y in zip(b["box"], a["box"]))):
            resized = any(abs(x - y) > _MOVE for x, y in zip(b["box"][2:], a["box"][2:]))
            self.add("move", page, base, token, after="改了大小" if resized else "移动了位置", label=label)
        elif b["kind"] == "table" and any(abs(x - y) > _MOVE for x, y in zip(b["box"][:2], a["box"][:2])):
            self.add("move", page, base, token, after="移动了位置", label=label)
        if b["kind"] != "table":
            self.style(b["style"], a["style"], page, base, token, label)

    def extra(self, s, page, base, owner=None):
        """A returned shape without a counterpart. Copies keep the evidence of their original."""
        if s["placeholder"] and not s["text"].strip():
            return
        self.kept["added"] += _size(s)
        names = {"table": "表格", "chart": "图表", "picture": "图片", "line": "连线", "unknown": "无法读取的对象"}
        kind = "copied" if owner else "unknown" if s["kind"] == "unknown" else "added"
        label = self.label(owner["token"], owner) if owner else names.get(s["kind"], "文字框" if s["text"].strip() else "图形")
        mark = "（副本）" if owner else ""
        info = {}
        place = {"page": page, "token": owner["token"] if owner else "", "label": label + mark}
        if owner and owner["kind"] == "text":
            item = self.items.get(owner["token"])
            info = self.quote(owner["token"], _unwrap(item, s["text"]), place)
        elif not owner and s["text"].strip():
            self.fresh(s, place)
            info = {"newNumbers": figures.numbers(s["text"])}
        self.add(kind, page, base, owner["token"] if owner else "", "", s["text"], label, shape=s["kind"], **info)
        if owner and s["kind"] in ("table", "chart"):
            # Compare the copy with its original cell by cell. It is no issued element of its own.
            kept = self.kept.copy()
            getattr(self, s["kind"])(owner, s, page, base, copied=True, how="id", mark=mark)
            self.kept = kept

    def gone(self, b, base):
        trace = [self.view["trace"][t] for t in self.view["trace"] if t == b["token"] or (
            b["kind"] == "table" and self.items[t].get("cell", {}).get("group") == b["token"].partition("/")[2]
            and t.partition("/")[0] == b["token"].partition("/")[0])]
        self.kept["removed"] += _size(b)
        self.add("removed", 0, base, b["token"], b["text"].replace("\n", "" if b["kind"] == "text" else "\n"), "",
                 self.label(b["token"], b), shape=b["kind"],
                 facts=list(dict.fromkeys(k for t in trace for k in t["direct"])))

    def run(self):
        before, after = self.before["pages"], self.after["pages"]
        pairs, copies, how = _pair_pages(before, after)
        if [round(v / 12700) for v in self.before["size"]] != [round(v / 12700) for v in self.after["size"]]:
            self.add("size", 0, 0, "", label="页面尺寸有变化")
        owners = {s["token"]: s for p in before for s in p["shapes"] if s["token"]}
        lost, spare = [], []
        for j, page in enumerate(after):
            n = j + 1
            i = pairs.get(j, copies.get(j))
            if i is None:
                body = "\n".join(s["text"] for s in page["shapes"] if s["text"].strip())
                self.add("pageAdded", n, 0, "", "", body, "新增的一页", newNumbers=figures.numbers(body),
                         objects=dict(Counter(s["kind"] for s in page["shapes"])))
                self.kept["added"] += sum(map(_size, page["shapes"]))
                for s in page["shapes"]:
                    self.fresh(s, {"page": n, "token": "", "label": "新增的一页"})
                continue
            b, base = before[i], i + 1
            copied = j in copies
            if copied:
                self.add("pageCopied", n, base, "", label=f"复制自原第 {base} 页")
            elif how[j] == "content":
                self.add("pageMatched", n, base, "", label=f"按内容对上原第 {base} 页")
            matched, routes, left, free = _pair_shapes(b["shapes"], page["shapes"], owners)
            self.heads = self.boxes(b["shapes"], {x: page["shapes"][y]["text"] for x, y in matched})
            for x, y in sorted(matched):
                self.shape(b["shapes"][x], page["shapes"][y], n, base, copied=copied, how=routes[y])
            self.heads = {}
            lost += [(b["shapes"][x], base, copied, n) for x in left]
            spare += [(page["shapes"][y], n, base) for y in free]
            self.page(b, page, n, base, copied)
        for i in range(len(before)):
            if i not in pairs.values():
                body = "\n".join(s["text"].replace("\n", "") for s in before[i]["shapes"] if s["text"].strip())
                self.add("pageRemoved", 0, i + 1, "", body, "", "删除的一页")
                self.kept["removed"] += sum(map(_size, before[i]["shapes"]))
                lost += [(s, i + 1, True, 0) for s in before[i]["shapes"]]
        # A shape cut from one slide and pasted on another keeps its name.
        for s, n, base in spare:
            hit = next((r for r in lost if r[0]["token"] == s["token"] and s["token"] and r[0]["kind"] == s["kind"]), None)
            if not hit and s["token"] not in owners and figures.compact(s["text"]):
                hit = next((r for r in lost if r[0]["kind"] == s["kind"] and _similar(r[0]["text"], s["text"]) == 1), None)
            if hit and hit[1] != base:
                lost.remove(hit)
                self.add("moved", n, hit[1], hit[0]["token"], after=f"从原第 {hit[1]} 页移到第 {n} 页",
                         label=self.label(hit[0]["token"], hit[0]))
                self.shape(hit[0], s, n, hit[1], copied=False, how="id" if s["token"] in owners else "content")
            else:
                owner = owners.get(s["token"])
                self.extra(s, n, base, owner if owner and owner["kind"] == s["kind"] else None)
        for s, base, silent, n in lost:
            if not silent:
                self.gone(s, base)
            elif n:
                self.add("removed", n, base, s["token"], s["text"], "", self.label(s["token"], s), shape=s["kind"], copy=True)
        steady = _steady([(pairs[j], j) for j in sorted(pairs)])
        for j in sorted(pairs):
            if pairs[j] not in steady:
                self.add("pageMoved", j + 1, pairs[j] + 1, "", label=f"原第 {pairs[j] + 1} 页移到第 {j + 1} 页")
        return self

    def page(self, b, a, n, base, copied):
        if a["hidden"] and not b["hidden"]:
            self.add("pageHidden", n, base, "", label="这一页被隐藏，放映时不显示")
        if figures.compact(a["notes"]) != figures.compact(b["notes"]) and not copied:
            old, new = (Counter(v.strip() for v in s["notes"].splitlines()) for s in (b, a))
            self.add("notes", n, base, "", "\n".join((old - new).elements())[:2000], "\n".join((new - old).elements())[:2000],
                     "备注有改动")
        if a["comments"]:
            self.add("comments", n, base, "", label="文件里留有批注")
        if a["background"] != b["background"]:
            self.add("style", n, base, "", after="页面背景", label="页面背景")
        if a["motion"] and not b["motion"]:
            self.add("style", n, base, "", after="动画", label="加了动画")
        if fresh := list((Counter(a["backdrop"]) - Counter(b["backdrop"])).elements()):
            text = "\n".join(v.partition(":")[2] for v in fresh).strip()
            self.add("backdrop", n, base, "", after=text, label="母版或版式带有内容")
            self.claim(text, {"page": n, "token": "", "label": "母版或版式"})


def _said(point):
    return f"{point['label']}  {point['typed'] or point['value'] or _EMPTY}"


def _size(shape):
    return sum(c is not None for r in shape["grid"] for c in r) if shape["kind"] == "table" else 1


def _steady(order):
    """The longest run of (issued, returned) slides still in order. Only the others were moved."""
    best = []
    for step in order:
        prior = max((run for run in best if run[-1][0] < step[0]), key=_run_rank, default=[])
        best.append([*prior, step])
    return {i for i, _ in max(best, key=_run_rank, default=[])}


def _run_rank(run):
    return len(run), -sum(abs(i - j) for i, j in run)


def compare(issued, view, raw, *, drafted=None):
    """`issued` is our export, `view` the rendered draft it came from, `raw` the file that came back.

    `drafted` is the same draft before anyone typed over it in the workbench, when that happened.
    """
    require(raw != issued, "这份文件和下载时完全一样，没有改动")
    work = _Comparison(view, read(issued), read(raw), drafted).run()
    found = figures.conflicts(work.sightings, view["facts"], work.loose)
    kinds = Counter(c["kind"] for c in work.changes)
    result = {
        "format": FORMAT,
        "issued": digest(issued),
        "file": {"sha256": digest(raw), "bytes": len(raw), "pages": len(work.after["pages"])},
        "changes": sorted(work.changes, key=lambda c: (c["page"] or c["basePage"], not c["content"])),
        "conflicts": found,
        "counts": {"content": sum(c["content"] for c in work.changes),
                   "layout": sum(not c["content"] for c in work.changes),
                   "unmatched": kinds["added"] + kinds["removed"] + kinds["unknown"] + kinds["pageAdded"] + kinds["pageRemoved"],
                   "conflicts": len(found)},
        "elements": dict(work.kept),
        "scope": "逐处对比了文字、数字、表格、图表、图片、连线、位置、显式格式、备注和页序。"
                 "主题配色、叠放次序和宏不在对比范围。系统不判断改得对不对。",
    }
    return {**result, "digest": fingerprint(result)}
