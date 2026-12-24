"""Check one saved page at a time against an independently supplied unit.

Everything is expressed in relative page coordinates. A caption is not a picture.
A paragraph listing headings is not a table. A passing structure check does not
certify the decisions, drawing topology or completeness of the input cohort.
"""

from __future__ import annotations

import re
import unicodedata
from collections import Counter, defaultdict
from itertools import accumulate, pairwise

from ...ontology import require
from .units import normalize


def _center(item):
    x, y, w, h = item["box"]
    return x + w / 2, y + h / 2


def _inside(center, box):
    x, y, w, h = box
    return (
        x - 0.007 <= center[0] <= x + w + 0.007
        and y - 0.007 <= center[1] <= y + h + 0.007
    )


def _ordered(items):
    return sorted(items, key=lambda v: (round(_center(v)[1], 2), _center(v)[0]))


def _native_table(item):
    rows = defaultdict(dict)
    for cell in item["cells"]:
        hit = re.search(r"#R(\d+)C(\d+)$", cell["name"])
        if hit:
            row, col = map(int, hit.groups())
            rows[row][col] = cell["text"]
    return [[row.get(i, "") for i in range(1, max(row) + 1)] for row in rows.values()]


def _drawn_table(items):
    """Recover aligned filled cell rectangles, including rows with merged cells.

    Ignore standalone freeform text. Require at least two repeated column tracks,
    two distinct rows and a real header row; never infer a grid from words alone.
    """
    candidates, text = [], []
    for v in items:
        if v["text"] and v["kind"] in ("text", "shape"):
            text.append(v)
        elif v["kind"] == "shape" and not v["text"]:
            x, y, w, h = v["box"]
            if w > 0.012 and h > 0.012 and w < 0.95 and h < 0.5:
                candidates.append((round(x, 3), round(y, 3), w, h))
    # Unfilled cells may only have grid lines. Recover them between consecutive
    # horizontal rules spanning the same columns. Keep any existing merged rows.
    horizontals = defaultdict(list)
    verticals = []
    for item in items:
        x, y, w, h = item["box"]
        if item["kind"] in ("shape", "line") and not item["text"]:
            if h < 0.001 and w > 0.04:
                horizontals[(round(x, 2), round(x + w, 2))].append((y, x, x + w))
            if w < 0.001 and h > 0.02:
                verticals.append((x, y, y + h))
    for lines in horizontals.values():
        if len(lines) < 3:
            continue
        lines.sort()
        for (top, left, right), (bottom, _, _) in pairwise(lines):
            if bottom - top < 0.008 or any(
                abs(y - top) < 0.003 and left - 0.003 <= x < right
                for x, y, _, _ in candidates
            ):
                continue
            middle = sorted(
                {
                    round(x, 3)
                    for x, y, end in verticals
                    if left + 0.006 < x < right - 0.006
                    and y < top + 0.005
                    and end > bottom - 0.005
                }
            )
            cuts = [left, *middle, right]
            if not 3 <= len(cuts) <= 101:
                continue
            for a, b in pairwise(cuts):
                candidates.append((round(a, 3), round(top, 3), b - a, bottom - top))
    if len(candidates) < 4:
        return []

    # Accommodate rounding differences in vectorized Office exports.
    def cluster(seq):
        centers = []
        mapping = {}
        for value in sorted(set(seq)):
            if not centers or value - centers[-1] > 0.003:
                centers.append(value)
            mapping[value] = centers[-1]
        return mapping

    xs = cluster(c[0] for c in candidates)
    ys = cluster(c[1] for c in candidates)
    counts = Counter(xs[x] for x, *_ in candidates)
    cols = [x for x in sorted(counts) if counts[x] >= 2]
    if not 2 <= len(cols) <= 100:
        return []
    grid = defaultdict(dict)
    for x, y, w, h in candidates:
        if xs[x] in cols:
            grid[ys[y]][xs[x]] = (x, y, w, h)
    result = []
    for _, row in sorted(grid.items()):
        if len(row) < 2:
            continue
        values = []
        for x in cols:
            if x not in row:
                values.append("")
                continue
            left, top, width, height = row[x]
            pieces = [
                v
                for v in text
                if left <= _center(v)[0] < left + width
                and top <= _center(v)[1] < top + height
            ]
            values.append("".join(v["text"] for v in _ordered(pieces)))
        result.append(values)
    return result


def _same(expectation, value):
    return normalize(expectation) == normalize(value) or any(
        normalize(label) == normalize(value) for label in expectation.split("/")
    )


def _has_drawing(items):
    # Do not count a text box, its backing strip, a single arrow, or a bitmap
    # as an editable diagram. Require vector marks with real spatial extent.
    marks = [
        v
        for v in items
        if v["kind"] in ("shape", "line")
        and not v["text"].strip()
        and max(v["box"][2:]) > 0.006
        and v["box"][2] * v["box"][3] < 0.5
    ]
    if len(marks) < 3:
        return False
    points = [_center(v) for v in marks]
    return all(max(axis) - min(axis) > 0.035 for axis in zip(*points))


def observe(page, part):
    box = [v / 100 for v in part["box"]]
    items = [it for it in page["items"] if _inside(_center(it), box)]
    words = [
        v["text"]
        for v in _ordered(items)
        if v["text"] and v["kind"] in ("text", "shape")
    ]
    tables = [_native_table(it) for it in items if it["kind"] == "table"]
    if part["kind"] == "table":
        if not tables:
            tables.append(_drawn_table(items))
        for table in tables:
            if table:
                words.extend(v for v in table[0] if v)
    return {"items": items, "words": words, "tables": tables}


def _table_checks(part, rows):
    checks = []
    header = rows[0] if rows else []
    label = "表头和数据行" if part["columns"] else "表格和数据行"
    checks.append(
        (label, len(rows) > 1 and len(header) > 1 and any(any(r) for r in rows[1:]))
    )
    pos = -1
    columns = {}
    for label in part["columns"]:
        matches = [i for i, v in enumerate(header) if _same(label, v)]
        match = matches[0] if len(matches) == 1 and matches[0] > pos else None
        checks.append(("列名或顺序 · " + label, match is not None))
        if match is not None:
            columns[label] = match
            pos = match
    # Without a required header, a ledger can start directly at its first item.
    data = rows[1:] if part["columns"] else rows
    for label in part["subjects"]:
        checks.append(
            ("项目 · " + label, any(row and _same(label, row[0]) for row in data))
        )

    def value(row, label):
        idx = columns.get(label, len(row))
        return _literal(row[idx]) if idx < len(row) else ""

    for label in part.get("filled", []):
        checks.append(
            (
                "每行必填 · " + label,
                bool(data) and all(value(row, label) for row in data),
            )
        )
    if keys := part.get("uniqueBy"):
        values = [tuple(value(row, label) for label in keys) for row in data]
        ok = (
            bool(values)
            and all(all(row) for row in values)
            and len(set(values)) == len(values)
        )
        checks.append(("行标识须完整且唯一 · " + "、".join(keys), ok))
    return checks


def _panels(items, anchors):
    """Identify captioned panels in reading order. Do not assign a mark twice."""
    centers = {}
    for label in anchors:
        hits = [
            _center(v)
            for v in items
            if v["kind"] in ("text", "shape") and _same(label, v["text"])
        ]
        if len(hits) == 1:
            centers[label] = hits[0]
    panels = {a: [] for a in anchors}
    if len(centers) != len(anchors):
        return panels, False
    xs, ys = zip(*centers.values())
    axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
    coords = [v[axis] for v in centers.values()]
    if len(set(coords)) != len(coords):
        return panels, False
    for item in items:
        point = _center(item)[axis]
        label = min(centers, key=lambda k: abs(point - centers[k][axis]))
        panels[label].append(item)
    return panels, coords == sorted(coords)


def inspect_part(observation, part):
    kind = part["kind"]
    items, words = observation["items"], observation["words"]
    checks = [("标识 · " + a, any(_same(a, v) for v in words)) for a in part["anchors"]]
    if kind == "table":
        options = [_table_checks(part, rows) for rows in observation["tables"] or [[]]]
        checks.extend(max(options, key=lambda option: sum(ok for _, ok in option)))
    elif kind == "diagram":
        anchors = part["anchors"]
        if len(anchors) > 1 and not part.get("singleDiagram"):
            # Treat captioned panels independently so one diagram cannot stand in for both.
            panels, ordered = _panels(items, anchors)
            checks.append(("对照图标题应唯一且顺序正确", ordered))
            for label, panel in panels.items():
                checks.append((label + " · 可编辑示意图", _has_drawing(panel)))
        else:
            checks.append(("可编辑示意图", _has_drawing(items)))
    elif kind in ("image", "chart"):
        checks.append(
            (
                "图片" if kind == "image" else "原生图表",
                any(
                    v["kind"] == {"image": "picture", "chart": "chart"}[kind]
                    for v in items
                ),
            )
        )
    elif kind == "other":
        checks.append(
            (
                "可见内容",
                bool(
                    words
                    or any(v["kind"] in ("picture", "table", "chart") for v in items)
                ),
            )
        )
    else:
        checks.append(("文字", bool(words)))
    return checks


def _row_matches(table, expected, canvas=None, positions=None):
    if len(table) < 2:
        return False
    header = [normalize(v) for v in table[0]]
    if not all(header.count(normalize(k)) == 1 for k in expected):
        return False
    pairs = [(header.index(normalize(k)), v) for k, v in expected.items()]
    for n, row in enumerate(table[1:], 1):
        if not all(i < len(row) and _literal(row[i]) == _literal(v) for i, v in pairs):
            continue
        if canvas is None or all(
            (n, i) in positions and _visible(canvas, positions[n, i], cell=True)
            for i, _ in pairs
        ):
            return True
    return False


def _cell_positions(frame):
    """Approximate text footprints only for native grids with known track lengths."""
    x, y, *_ = frame["box"]
    cols = list(accumulate(frame["columnWidths"], initial=x))
    rows = list(accumulate(frame["rowHeights"], initial=y))
    boxes = {}
    for item in frame["cells"]:
        m = re.search(r"#R(\d+)C(\d+)$", item["name"])
        if not m:
            continue
        r, c = (int(f) - 1 for f in m.groups())
        w, h = item.get("span", [1, 1])
        if 0 <= c < c + w < len(cols) and 0 <= r < r + h < len(rows):
            boxes[r, c] = [
                v * 100
                for v in (
                    cols[c],
                    rows[r],
                    cols[c + w] - cols[c],
                    rows[r + h] - rows[r],
                )
            ]
    return boxes


def _literal(value):
    # Unlike aliases for headings, punctuation and arithmetic symbols in a value matter.
    return "".join(unicodedata.normalize("NFKC", str(value)).split())


def _fact(observed, part, rule, canvas=None):
    """A caller with independent data can supply ground truth, not a model verdict."""
    items = observed["items"]
    if panel := rule.get("panel"):
        items = _panels(items, part["anchors"])[0][panel]

    def visible(item):
        return canvas is None or _visible(canvas, [n * 100 for n in item["box"]])

    if "text" in rule:
        return any(
            v["kind"] in ("shape", "text")
            and _literal(rule["text"]) == _literal(v["text"])
            and visible(v)
            for v in items
        )
    if "row" in rule:
        return any(
            _row_matches(t, rule["row"], canvas, observed.get("cells"))
            for t in observed["tables"]
        )
    symbols = [
        v for v in items if v["kind"] == "picture" and v["graphic"] == rule["symbol"]
    ]
    if len(symbols) != rule["count"] or not all(visible(v) for v in symbols):
        return False
    # Stacked copies can have the right XML count but represent only one visible symbol.
    return len({tuple(round(c, 4) for c in _center(it)) for it in symbols}) == len(
        symbols
    )


def page_checks(page, spec, *, facts=(), rendered=None):
    rows = []
    conditional = []
    unverified = []
    canvas = _read_canvas(rendered) if rendered is not None else None
    for part in spec["parts"]:
        # Facts tied to an instance are explicit evidence that a conditional part applies.
        if part.get("conditional") and not any(
            f["part"] == part["name"] for f in facts
        ):
            conditional.append(part["name"])
            continue
        observed = observe(page, part)
        requested = [f for f in facts if f["part"] == part["name"]]
        if part["kind"] == "table" and requested:
            # Do not borrow a correct value from a second, unrelated table in this region.
            def rank(table, part=part, requested=requested):
                return (
                    sum(not ok for _, ok in _table_checks(part, table)),
                    sum(
                        not _row_matches(table, f["row"])
                        for f in requested
                        if "row" in f
                    ),
                )

            tables = observed["tables"]
            idx = min(range(len(tables)), key=lambda i: rank(tables[i]))
            observed["tables"] = [tables[idx]]
            native = [v for v in observed["items"] if v["kind"] == "table"]
            if canvas is not None and native and "rowHeights" in native[idx]:
                observed["cells"] = _cell_positions(native[idx])
        tests = inspect_part(observed, part)
        for f in facts:
            if f["part"] != part["name"]:
                continue
            ok = _fact(observed, part, f)
            tests.append(("输入核对 · " + f["label"], ok))
            if canvas is not None and ok and "row" in f and "cells" not in observed:
                unverified.append("单元格可见性 · " + f["label"])
            elif canvas is not None and ok:
                tests.append(
                    ("渲染可见性 · " + f["label"], _fact(observed, part, f, canvas))
                )
        if canvas is not None and part["kind"] in (
            "diagram",
            "image",
            "chart",
            "table",
        ):
            tests.append(("渲染后有可辨内容", _visible(canvas, part["box"])))
        rows.append(
            {
                "name": part["name"],
                "tests": len(tests),
                "missing": [name for name, ok in tests if not ok],
            }
        )
    return {
        "page": page["number"],
        "parts": rows,
        "conditional": conditional,
        "unverified": unverified,
        "missing": [r["name"] + " · " + name for r in rows for name in r["missing"]],
        "tests": sum(r["tests"] for r in rows),
    }


def _title_has(title, key):
    # Keep IDs like A-1 and A-10 distinct, including in mixed-language headings.
    folded = unicodedata.normalize("NFKC", title).casefold()
    pattern = re.escape(unicodedata.normalize("NFKC", key).casefold().strip())
    return (
        re.search(r"(?<![a-z0-9_-])" + pattern + r"(?![a-z0-9_-])", folded) is not None
    )


def _read_canvas(rendered):
    from io import BytesIO

    from PIL import Image

    try:
        with Image.open(BytesIO(rendered)) as raw:
            require(
                raw.format in ("PNG", "JPEG") and raw.width * raw.height <= 24000000,
                "页面图须为合理尺寸的 PNG 或 JPEG",
            )
            rgba = raw.convert("RGBA")
            canvas = Image.new("RGB", rgba.size, "white")
            canvas.paste(rgba, mask=rgba.getchannel("A"))
            return canvas.convert("L")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ValueError("页面图无法读取，请使用清晰且尺寸合理的 PNG 或 JPEG") from exc


def appearance(samples, renders, rows):
    """Compare *every* rendered page, even when structural pairing has failed.

    Calibrate only on the selected reference family. An outlier merits a human
    look; it can neither fix a missing item nor certify the business result.
    """
    from itertools import combinations

    from ...registry import digest
    from . import visual

    require(
        isinstance(samples, (list, tuple)) and 2 <= len(samples) <= 12,
        "请提供 2 至 12 张同类画面样例",
    )
    require(all(isinstance(p, bytes) and p for p in samples), "请提供同类画面样例")
    hashes = [digest(raw) for raw in samples]
    require(len(set(hashes)) == len(samples), "画面样例重复，请使用不同页面")
    bank = []
    for raw in samples:
        low, high = _read_canvas(raw).getextrema()
        require(high > low, "空白页不能作为画面样例")
        bank.append(visual.features(raw))
    nearby = [0.0] * len(bank)
    for i, j in combinations(range(len(bank)), 2):
        score = visual.compare_features(bank[i], bank[j])["score"]
        nearby[i], nearby[j] = max(nearby[i], score), max(nearby[j], score)
    floor = min(nearby)
    pages = []
    for i, raw in enumerate(renders, 1):
        # Some pages have no target ID and were skipped by structural review.
        _read_canvas(raw)
        query = visual.features(raw)
        choices = [
            {"reference": n, **visual.compare_features(query, ref)}
            for n, ref in enumerate(bank, 1)
        ]
        best = max(choices, key=lambda it: it["score"])
        pages.append({"page": i, "outside": best["score"] < floor, **best})
    top = max(pages, key=lambda it: it["score"])
    # For a failed structural match the nearest illustrated page is just a lead.
    # Never borrow a high-scoring unrelated page for a selected instance.
    focus = sorted({r["page"] for r in rows if r["page"] and not r["missing"]})
    check = [pages[i - 1] for i in focus] or [top]
    return {
        "sampleDigests": hashes,
        "leaveOneOut": nearby,
        "lowerBound": floor,
        "closest": top["page"],
        "inspected": focus,
        "pages": pages,
        "needsReview": not focus
        or any(r["missing"] for r in rows)
        or any(r["outside"] for r in check),
    }


def _visible(canvas, box, *, cell=False):
    """Conservative blank-region check only. Never score artistic or technical quality here."""
    from PIL import ImageFilter

    x, y, w, h = box
    if cell:
        # Exclude the grid itself. Its strokes remain visible when the value is hidden.
        x, y, w, h = x + 0.055 * w, y + 0.03 * h, w * 0.89, h * 0.9
    # Disregard the upper caption strip and outer frame.
    left, top, right, bottom = [
        round(min(100, max(0, v)) * scale / 100)
        for v, scale in zip(
            (x + 0.03 * w, y + 0.15 * h, x + 0.97 * w, y + 0.97 * h), canvas.size * 2
        )
    ]
    if right - left < 6 or bottom - top < 6:
        return False
    edges = canvas.crop((left, top, right, bottom)).filter(ImageFilter.FIND_EDGES)
    hist = edges.crop((1, 1, edges.width - 1, edges.height - 1)).histogram()
    return sum(hist[24:]) > sum(hist) * 0.001


def _instance(item, spec):
    if isinstance(item, str):
        item = {"id": item}
    require(
        isinstance(item, dict) and item.keys() <= {"id", "facts"},
        "实例应给出标识和可选事实",
    )
    key = item.get("id")
    require(
        isinstance(key, str) and normalize(key) and len(key) <= 180,
        "请指定每个应交实例在页标题中的唯一标识",
    )
    facts = item.get("facts", [])
    require(isinstance(facts, list) and len(facts) <= 200, "请按实例提供待核对的事实")
    parts = {p["name"]: p for p in spec["parts"]}
    for rule in facts:
        require(
            isinstance(rule, dict)
            and isinstance(rule.get("part"), str)
            and rule["part"] in parts,
            "事实须指向已有区域",
        )
        part = parts[rule["part"]]
        label = rule.get("label")
        require(
            isinstance(label, str) and label.strip() and len(label) <= 180,
            "事实缺少核对说明",
        )
        if "panel" in rule:
            require(
                part["kind"] == "diagram"
                and not part.get("singleDiagram")
                and rule["panel"] in part["anchors"],
                "请标明独立分图的标题",
            )
        keys = rule.keys() - {"part", "panel", "label"}
        if keys == {"row"}:
            row = rule["row"]
            require(
                part["kind"] == "table"
                and isinstance(row, dict)
                and 0 < len(row) <= 50
                and all(
                    isinstance(k, str)
                    and normalize(k)
                    and type(v) in (str, int, float)
                    and _literal(v)
                    for k, v in row.items()
                ),
                "请提供须在同一行的列名与值",
            )
        elif keys == {"symbol", "count"}:
            require(
                isinstance(rule["symbol"], str)
                and re.fullmatch(r"[a-f0-9]{20}", rule["symbol"])
                and type(rule["count"]) is int
                and 0 <= rule["count"] <= 1400,
                "需要图标摘要与非负数量",
            )
        else:
            require(
                keys == {"text"}
                and isinstance(rule["text"], str)
                and rule["text"].strip(),
                "请提供一行原文、表内同行值或固定图标数量",
            )
    return key, facts


def examine(pages, specs, *, instances=None, renders=None):
    """A manifest supplied independently by the caller can require one page per scope.

    Without that manifest report *presence only*. A single best page is not a
    certificate that a whole batch is covered.
    """
    require(
        instances is None
        or isinstance(instances, dict)
        and instances.keys() == {s["name"] for s in specs},
        "实例清单未覆盖全部交付单元",
    )
    require(
        renders is None
        or isinstance(renders, (list, tuple))
        and len(renders) == len(pages)
        and all(isinstance(r, bytes) and r for r in renders),
        "请按页码提供完整的成品渲染图",
    )
    rows, blockers = [], []
    for spec in specs:
        name = spec["name"]
        targets = instances[name] if instances is not None else [""]
        require(
            isinstance(targets, list) and 1 <= len(targets) <= 220,
            "请按交付单元提供实例清单",
        )
        pairs = (
            [_instance(target, spec) for target in targets]
            if instances is not None
            else [("", [])]
        )
        expected = dict(pairs)
        require(len(pairs) == len(expected), "同一交付单元的实例标识重复")
        require(
            len({normalize(t) for t in expected}) == len(expected),
            "同一交付单元的实例标识重复",
        )
        matches = []
        for i, page in enumerate(pages):
            ids = [k for k in expected if not k or _title_has(page["title"], k)]
            if len(ids) == 1:
                matches.append(
                    (
                        ids[0],
                        page_checks(
                            page,
                            spec,
                            facts=expected[ids[0]],
                            rendered=renders[i] if renders else None,
                        ),
                    )
                )
        for key, facts in expected.items():
            available = [r for k, r in matches if k == key]
            best = min(available, key=lambda r: len(r["missing"]), default=None)
            label = name + (" · " + key if key else "")
            if not best:
                best = {
                    "page": None,
                    "parts": [],
                    "tests": 1,
                    "missing": ["没有唯一对应的实例页"],
                }
            elif key and len(available) > 1:
                best = {
                    **best,
                    "missing": [*best["missing"], "多页使用同一实例标识，需核对范围"],
                }
            rows.append({"name": label, "requiredFacts": len(facts), **best})
            if best["missing"]:
                where = f"第 {best['page']} 页" if best["page"] else "无对应页"
                blockers.append(
                    label
                    + "（"
                    + where
                    + "）缺少或不符合 "
                    + "、".join(best["missing"][:5])
                )
    return {
        "state": "blocked" if blockers else "matched" if rows else "unmeasured",
        "checkedRenders": renders is not None,
        "scope": "instances" if instances is not None else "presence",
        "rows": rows,
        "blockers": blockers,
    }
