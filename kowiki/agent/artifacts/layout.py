"""Fit an authored page to native Studio graphics without inferring business semantics.

Layout names express preferences. Rendering can move a whole row or a complete
diagram to a continuation, but never remove an assumption, value or source.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from ...ontology import require
from . import design, native
from . import scene as deck

NAVY, TEAL, MUTED, RED = "#152F49", "#006B65", "#476078", "#9B3F1C"
WHITE, PALE = "#FFFFFF", "#F0F5F8"
X, Y, WIDTH, HEIGHT = 48, 151, 1184, 503
STATUS = {"fact": "记录", "proposal": "建议", "pending": "待核"}


def clean(value):
    # Model text is never a Studio template. Only host-owned tokens are evaluated.
    return str(value).replace("{{", "｛｛").replace("}}", "｝｝").strip()


def theme(raw=None):
    """Only style attributes can cross from a reference. Reject colors too faint to read."""
    raw = raw if isinstance(raw, dict) else {}
    if isinstance(raw.get("palette"), dict):
        raw = {**raw["palette"], **raw}

    def color(value, default):
        return (
            design.readable(value)
            if isinstance(value, str) and deck.COLOR.fullmatch(value)
            else default
        )

    ink = color(raw.get("primary") or raw.get("ink"), NAVY)
    accent = color(raw.get("accent"), TEAL)
    pt = raw.get("titlePt")
    family = raw.get("sourceFont") or raw.get("font") or ""
    return {
        "ink": ink,
        "accent": accent,
        "cover": color(raw.get("cover"), ink),
        "tint": design.mix(ink, WHITE, 0.945),
        "light": design.mix(accent, WHITE, 0.90),
        "titleSize": round(min(41, max(31, pt / 0.75)))
        if type(pt) in (int, float)
        else 35,
        "font": design.output_font(
            design.FONTS.get(family, "") if isinstance(family, str) else ""
        ),
    }


def stamp(page, key, label, value, x, y, w, h, sz=20, *, deps=None, **kwargs):
    if "style" in page:
        kwargs["font"] = page["style"]["font"]
    return deck.add(
        page,
        key,
        label,
        clean(value),
        x,
        y,
        w,
        h,
        size=sz,
        deps=deps or [],
        keepWords=True,
        scriptSpacing=True,
        **kwargs,
    )


def _prefix(value, width, height, font):
    """Cut only at a measured line or sentence boundary, with a bounded search for huge pasted notes."""

    def fits(end):
        _, fitted, overflow = deck.wrap(
            value[:end],
            {
                "kind": "text",
                "size": font,
                "minSize": font,
                "w": width,
                "h": height,
                "keepWords": True,
                "scriptSpacing": True,
            },
        )
        return not overflow and fitted >= font

    low, high = 0, min(len(value), 3000)
    if fits(high):
        return high
    while high - low > 1:
        middle = (low + high) // 2
        if fits(middle):
            low = middle
        else:
            high = middle
    ends = [m.end() for m in re.finditer(r"[。！？!?\n]|\.\s", value[:low])]
    return ends[-1] if ends and ends[-1] >= low * 0.6 else max(1, low)


def _shorten(data, field, label, extra, w, h, minimum):
    original = clean(data.get(field, ""))
    if not original or len(original) == _prefix(original, w, h, minimum):
        return
    # Do not turn a partial condition into a claim. Keep the full statement on a linked text page.
    extra.append((label, original))
    if field in {"title", "section"}:
        length = _prefix(original, w - minimum * 2, h, minimum)
        data[field] = original[:length].rstrip() + "…"
    else:
        data[field] = label + "见补充说明"


def _explanations(
    project, prefix, style, title, extras, keys, *, outline=None, entity=""
):
    for seq, (label, value) in enumerate(extras, 1):
        chunks = []
        while value:
            end = _prefix(value, WIDTH, HEIGHT - 2, 22)
            chunks.append(value[:end])
            value = value[end:]
        for i, chunk in enumerate(chunks, 1):
            caption = label + (f"（{i}/{len(chunks)}）" if len(chunks) > 1 else "")
            page = deck.page(f"{prefix}-note{seq}-{i}", caption)
            page.update(
                style=style,
                layout="explanation",
                layoutRepair="较长文案移至补充说明",
                outline=outline,
                entity=entity,
                continuationOf=prefix,
            )
            head(page, len(project["pages"]) + 1, "补充说明", caption, title, keys)
            stamp(
                page,
                "narrative",
                label,
                chunk,
                X,
                Y,
                WIDTH,
                HEIGHT,
                22,
                color=style["ink"],
                deps=keys,
                minSize=22,
            )
            footer(page, "补充说明", keys)
            project["pages"].append(page)


def opening(content, style):
    data, notes = dict(content), []
    _shorten(data, "title", "标题", notes, 1144, 179, 39)
    _shorten(data, "subtitle", "交付范围", notes, 1110, 137, 21)
    _shorten(data, "status", "文稿状态", notes, 960, 42, 18)
    _shorten(data, "boundary", "使用范围", notes, 1130, 75, 16)
    project = {"pages": [cover(data, style)]}
    _explanations(project, "cover", style, data["title"], notes, [])
    return project["pages"]


def cover(content, style):
    page = deck.page("cover", content["title"], bg=style["cover"])
    page.update(style=style, layout="cover")
    light = design.mix(style["cover"], WHITE, 0.82)
    stamp(
        page,
        "category",
        "文稿状态",
        content.get("status") or "技术评审稿",
        68,
        65,
        960,
        42,
        23,
        color=light,
    )
    stamp(
        page,
        "status",
        "评审状态",
        "待复核",
        1040,
        65,
        170,
        42,
        20,
        color=WHITE,
        align="right",
    )
    stamp(
        page,
        "subject",
        "标题",
        content["title"],
        66,
        182,
        1144,
        179,
        59,
        bold=True,
        color=WHITE,
    )
    stamp(
        page,
        "subtitle",
        "交付范围",
        content["subtitle"],
        69,
        371,
        1110,
        137,
        27,
        color=light,
    )
    stamp(
        page,
        "boundary",
        "使用范围",
        content.get("boundary") or "供内部核对，所列建议及未决条件须经业务复核",
        69,
        597,
        1130,
        75,
        19,
        color=light,
    )
    return page


def context_tokens(view):
    """Group captions and assumptions have real lineage, but do not display individual rows."""
    tokens = set()
    for pg in view.get("pages", []):
        if pg.get("outline") is None:
            continue
        for item in pg.get("items", []):
            key = item["id"]
            if (
                key in {"title", "summary", "scope", "limits", "narrative"}
                or (
                    pg.get("layout") == "cover"
                    and key in {"subject", "subtitle", "boundary"}
                )
                or pg.get("continuationOf") == "cover"
                or (key.startswith("limit") and key[5:].isdigit())
                or (item.get("phase") and key.endswith("Head"))
            ):
                # Preserve explicit bindings added by the editor. A geometry edit,
                # or rewording with the same group dependencies, adds no binding.
                origin = item.get("origin") or {}
                if "priorKeys" in origin and (
                    deck.TOKEN.search(item.get("text", ""))
                    or set(origin["priorKeys"]) != set(deck.shape_keys(item))
                ):
                    continue
                tokens.add(item["token"])
    return tokens


def head(page, number, section, title, summary, keys):
    s = page.get("style") or theme()
    stamp(
        page,
        "section",
        "章节",
        section,
        X,
        12,
        1030,
        27,
        17,
        bold=True,
        color=s["accent"],
    )
    stamp(
        page,
        "folio",
        "页码",
        str(number).zfill(2),
        1150,
        12,
        82,
        27,
        17,
        align="right",
        color=MUTED,
        autoPage=True,
    )
    stamp(
        page,
        "title",
        "标题",
        title,
        X - 1,
        39,
        WIDTH,
        53,
        s["titleSize"],
        color=s["ink"],
        bold=True,
        deps=keys,
    )
    stamp(
        page, "summary", "概要", summary, X, 94, WIDTH, 49, 20, color=MUTED, deps=keys
    )


def footer(page, scope, keys):
    stamp(
        page, "scope", "适用范围", scope, X, 663, 1044, 45, 15, color=MUTED, deps=keys
    )
    stamp(
        page,
        "status",
        "评审状态",
        "待复核",
        1102,
        663,
        130,
        45,
        15,
        color=RED,
        align="right",
    )


def _measure(value, width, size, *, box=True):
    lines, _, _ = deck.wrap(
        clean(value),
        {
            "kind": "box" if box else "text",
            "w": width,
            "size": size,
            "h": 4096,
            "keepWords": True,
            "scriptSpacing": True,
        },
    )
    return math.ceil(max(1, len(lines)) * size * 1.30) + (9 if box else 1)


def _rebalance(indices, sizes, available):
    pages = []
    for i in indices:
        if not pages or sum(sizes[k] for k in pages[-1]) + sizes[i] > available:
            pages.append([])
        pages[-1].append(i)
    if len(pages) > 1:
        a, b = pages[-2:]
        while (
            len(a) > len(b) + 1 and sum(sizes[k] for k in b) + sizes[a[-1]] <= available
        ):
            b.insert(0, a.pop())
    return pages


def _columns(pg, rows, width):
    # Do not infer a previous or target value from unstructured prose.
    captions = {
        "status": "状态",
        "label": "项目",
        "before": pg.get("beforeTitle") or "现状",
        "after": pg.get("afterTitle") or "目标",
        "result": "处置与结果",
        "why": "依据与适用条件",
    }
    fields = [
        "label",
        *(k for k in ("before", "after") if any(r.get(k) for r in rows)),
        "result",
        "why",
    ]
    weights = {3: (16, 37, 47), 4: (15, 19, 28, 38), 5: (14, 16, 16, 24, 30)}[
        len(fields)
    ]
    status = (84 if width == WIDTH else 63) if "status" in rows[0] else 0
    widths = [round((width - status) * v / 100) for v in weights]
    if status:
        fields.insert(0, "status")
        widths.insert(0, status)
    widths[-1] += width - sum(widths)
    return [(k, captions[k], w) for k, w in zip(fields, widths)]


@dataclass
class Table:
    columns: list
    font: int
    sizes: dict
    segments: list
    header: int

    def draw(self, page, x, height, rows, keys, indices):
        style = page["style"]
        count = len(indices)
        extra = min(
            (height - self.header - sum(self.sizes[i] for i in indices)) / count, 110
        )
        y = Y
        for offset, i in enumerate([None, *indices]):
            h = self.header if i is None else self.sizes[i] + extra
            tx = x
            for c, (field, caption, width) in enumerate(self.columns):
                cell = {
                    "group": "details",
                    "row": offset,
                    "col": c,
                    "size": [count + 1, len(self.columns)],
                }
                if i is None:
                    stamp(
                        page,
                        f"head{c}",
                        caption,
                        caption,
                        tx,
                        y,
                        width,
                        h,
                        min(19, self.font),
                        kind="box",
                        bold=True,
                        fill=style["ink"],
                        color=WHITE,
                        cell=cell,
                    )
                else:
                    state = rows[i]["state"]
                    color = (
                        (RED if state == "pending" else style["accent"])
                        if not c
                        else (MUTED if field == "why" else style["ink"])
                    )
                    # Keep legacy result and condition addresses stable when adding optional columns.
                    col = ("label", "result", "why", "before", "after", "status").index(
                        field
                    )
                    item = stamp(
                        page,
                        f"r{i + 1}c{col}",
                        rows[i]["label"],
                        rows[i].get(field, ""),
                        tx,
                        y,
                        width,
                        h,
                        self.font,
                        deps=[keys[i]],
                        kind="box",
                        bold=field in ("label", "status"),
                        color=color,
                        fill=style["tint"] if offset % 2 else WHITE,
                        cell=cell,
                        entry=keys[i],
                        field=field,
                    )
                    if field == "result":
                        item["text"] = "{{" + keys[i] + "}}"
                tx += width
            y += h


def _table(pg, rows, width, height, indices):
    cols = _columns(pg, rows, width)
    narrow = width < WIDTH
    for font in (18, 17, 16, 15, 14) if narrow else (21, 20, 19, 18, 17, 16):
        sizes = {
            i: max(_measure(rows[i].get(k, ""), w, font) for k, _, w in cols)
            for i in indices
        }
        header = max(37, *(_measure(title, w, min(font, 19)) for _, title, w in cols))
        if sum(sizes.values()) <= height - header:
            break
    return Table(cols, font, sizes, _rebalance(indices, sizes, height - header), header)


def _overview(page, height, rows, keys):
    """A short executive summary. Each result stays adjacent to its own qualification."""
    style = page["style"]
    n = len(rows)
    columns, slots = (2, 2) if n == 4 else (n, 1)
    width = (WIDTH - (columns - 1) * 38) / columns
    h = (height - (slots - 1) * 18) / slots
    fields = ("label", "result", "why")
    entries = [{**r, "label": r["status"] + " · " + r["label"]} for r in rows]
    for adjustment in range(8):
        fonts = (
            20,
            (42 if n == 1 else 30) - adjustment,
            max(17, (25 if n == 1 else 21) - adjustment),
        )
        sizes = [
            max(_measure(r[field], width, size, box=False) for r in entries)
            for field, size in zip(fields, fonts)
        ]
        if sum(sizes) + 22 <= h:
            break
    else:
        return False
    gap = min((h - sum(sizes)) / 2, 26)
    for i, row in enumerate(entries):
        x = X + i % columns * (width + 38)
        y = Y + i // columns * (h + 18) + (h - 2 * gap - sum(sizes)) / 2
        accent = RED if row["state"] == "pending" else style["accent"]
        for c, (field, size, space, color) in enumerate(
            zip(fields, fonts, sizes, (accent, style["ink"], MUTED))
        ):
            item = stamp(
                page,
                f"r{i + 1}c{c}",
                row["label"],
                row[field],
                x,
                y,
                width,
                space,
                size,
                color=color,
                bold=c != 2,
                deps=[keys[i]],
                entry=keys[i],
                field=field,
            )
            if field == "result":
                item["text"] = "{{" + keys[i] + "}}"
            y += space + gap
    return True


def _refs(refs, keys):
    refs = refs if isinstance(refs, list) else [refs]
    require(
        all(type(v) is int and 1 <= v <= len(keys) for v in refs),
        "图示须引用本页实际行号",
    )
    return list(dict.fromkeys(keys[v - 1] for v in refs)) if refs else keys


def _edge(data, keys):
    if isinstance(data, dict):
        return {
            **{k: clean(data[k]) for k in ("start", "via", "end")},
            "deps": _refs(data.get("rows", []), keys),
        }
    require(isinstance(data, list) and len(data) in (3, 4), "连接要有起点、关系和终点")
    return {
        "start": clean(data[0]),
        "via": clean(data[1]),
        "end": clean(data[2]),
        "deps": _refs(data[3], keys) if len(data) == 4 else keys,
    }


@dataclass
class Graphic:
    phase: str
    caption: str
    deps: list
    edges: list
    chart: dict | None = None

    def _edges(self, w, font):
        side = round(w * 0.335)
        middle = w - side * 2 - 12
        for edge in self.edges:
            h = max(34, *(_measure(edge[k], side + 12, font) for k in ("start", "end")))
            label = _measure(edge["via"], middle, font, box=False)
            # The measured relationship sits above its native connector, never across it.
            top = max(h / 2, label + 4)
            yield edge, side, h, middle, label, top, top + h / 2 + 6

    def need(self, width, font):
        band = max(36, _measure(self.caption, width, 18))
        if self.chart:
            # Allow the native chart enough room for its own axis labels and value marks.
            if width < WIDTH and any(
                _measure(p["label"], width * 0.4, 14, box=False) > 21
                or len(str(p["value"])) > 10
                for p in self.chart["points"]
            ):
                return HEIGHT + 1
            return band + 15 + max(178, 33 * len(self.chart["points"]))
        return band + 2 + sum(row[-1] for row in self._edges(width, font))

    def draw(self, page, x, y, w, height):
        style = page["style"]
        hue = style["ink"] if self.phase == "before" else style["accent"]
        pale = style["tint"] if self.phase == "before" else style["light"]
        band = max(36, _measure(self.caption, w, 18))
        stamp(
            page,
            self.phase + "Head",
            "图题",
            self.caption,
            x,
            y,
            w,
            band,
            18,
            kind="box",
            bold=True,
            color=hue,
            fill=pale,
            deps=self.deps,
            phase=self.phase,
        )
        if self.chart:
            stamp(
                page,
                "chart",
                "数据图表",
                native.chart_text(self.chart["points"]),
                x,
                y + band + 4,
                w,
                height - band - 4,
                16,
                color=style["ink"],
                kind="box",
                deps=self.deps,
                chart={**self.chart, "color": hue},
            )
            return
        for font in range(20 if w >= 340 else 16, 13, -1):
            if self.need(w, font) <= height:
                break
        extra = (height - self.need(w, font)) / len(self.edges)
        y += band + 2
        for i, (edge, side, h, middle, labelh, top, slot) in enumerate(
            self._edges(w, font), 1
        ):
            cy = y + (extra + 6) / 2 + top
            h += min(32, extra)
            key = self.phase + str(i)
            for field, offset in (("start", 0), ("end", w - side)):
                stamp(
                    page,
                    key + field,
                    "连接端点",
                    edge[field],
                    x + offset,
                    cy - h / 2,
                    side,
                    h,
                    font,
                    kind="box",
                    deps=edge["deps"],
                    align="center",
                    bold=True,
                    color=hue,
                    fill=pale,
                    textPadding=4,
                )
            stamp(
                page,
                key + "via",
                "连接说明",
                edge["via"],
                x + side + 6,
                cy - labelh - 4,
                middle,
                labelh,
                font,
                deps=edge["deps"],
                color=hue,
                align="center",
            )
            deck.wire(
                page,
                key + "link",
                key + "start",
                key + "end",
                label="连接",
                color=hue,
                weight=2,
                deps=edge["deps"],
                via=key + "via",
                phase=self.phase,
            )
            y += slot + extra


def _graphics(pg, keys):
    blocks = []
    for phase, title in (
        ("before", "现状"),
        ("after", "目标方案"),
        ("connections", "关联示意"),
    ):
        data = pg.get(phase) or pg.get(phase + "Connections") or []
        if not data:
            continue
        edges = [_edge(v, keys) for v in data]
        deps = list(dict.fromkeys(key for e in edges for key in e["deps"]))
        blocks.append(Graphic(phase, pg.get(phase + "Title") or title, deps, edges))
    if chart := pg.get("chart"):
        title, unit = (
            clean(chart.get("title") or pg["title"]),
            clean(chart.get("unit") or ""),
        )
        pts = []
        require(1 <= len(chart["points"]) <= 12, "每个图表需要一至十二个数据点")
        for point in chart["points"]:
            v = point["value"]
            require(
                type(v) in (float, int) and abs(v) < 1e100 and math.isfinite(v),
                "图表数值无效",
            )
            ref = _refs(point["row"], keys)
            require(len(ref) == 1, "每个数据点须绑定一条依据")
            pts.append({"label": clean(point["label"]), "value": v, "entry": ref[0]})
        blocks.append(
            Graphic(
                "chart",
                title + (f"（{unit}）" if unit else ""),
                list(dict.fromkeys(p["entry"] for p in pts)),
                [],
                {"title": title, "unit": unit, "points": pts},
            )
        )
    return blocks


def _arrange(blocks, width, height):
    """Plan at the minimum font, then grow labels in the space each diagram actually has."""
    sizes = [b.need(width, 14) for b in blocks]
    free = height - sum(sizes) - 12 * (len(blocks) - 1)
    if len(blocks) == 2 and (
        width == WIDTH
        or (free < 0 and width >= 460 and not any(b.chart for b in blocks))
    ):
        gap = 24 if width == WIDTH else 14
        w = (width - gap) / 2
        if all(b.need(w, 14) <= height for b in blocks):
            return [(b, X + i * (w + gap), Y, w, height) for i, b in enumerate(blocks)]
    if free < 0:
        return []
    positions, y = [], Y
    for b, h in zip(blocks, sizes):
        size = h + free / len(blocks)
        positions.append((b, X, y, width, size))
        y += size + 12
    return positions


def _combined(pg, rows, keys, indices, diagrams, height):
    """Prefer whole rows that substantiate pictured links before filling remaining space."""
    options = []
    linked = {k for b in diagrams for k in b.deps}
    order = sorted(indices, key=lambda i: keys[i] not in linked)
    for left in (460, 422, 512, 558):
        positions = _arrange(diagrams, left, height)
        if not positions:
            continue
        table = _table(pg, rows, WIDTH - left - 22, height, indices)
        remaining = height - table.header
        shown = []
        for i in order:
            if remaining >= table.sizes[i]:
                shown.append(i)
                remaining -= table.sizes[i]
        if shown:
            rank = (sum(keys[i] in linked for i in shown), len(shown), table.font)
            options.append((rank, (positions, table, sorted(shown), X + left + 22)))
    return max(options, key=lambda opt: opt[0])[1] if options else None


def _balance_tail(pg, rows, keys, height, previous, indices):
    """Keep the illustrated facts beside their figure and share the other rows across pages."""
    positions, narrow, shown, _ = previous
    if not narrow or not positions or len(indices) >= 3:
        return indices
    linked = {k for block, *_ in positions for k in block.deps}
    for i in reversed(shown.copy()):
        if len(shown) <= len(indices) + 1:
            break
        if keys[i] in linked:
            continue
        candidate = sorted([*indices, i])
        full = _table(pg, rows, WIDTH, height, candidate)
        if len(full.segments) == 1:
            shown.remove(i)
            indices = candidate
    return indices


def _plan(pg, rows, keys, blocks, height, legacy):
    indices = list(range(len(rows)))
    mode = pg.get("layout") or "auto"
    plans, diagrams = [], []
    # Hold a before/after pair together even if the author also supplies a chart.
    if mode == "chart":
        blocks.sort(key=lambda b: not b.chart)
    while blocks:
        count = (
            2 if len(blocks) > 1 and not blocks[0].chart and not blocks[1].chart else 1
        )
        group = blocks[:count]
        if (
            indices
            and not legacy
            and (joined := _combined(pg, rows, keys, indices, group, height))
        ):
            plans.append(joined)
            indices = [i for i in indices if i not in joined[2]]
        else:
            positions = _arrange(group, WIDTH, height)
            if not positions:
                count = 1
                positions = _arrange(blocks[:1], WIDTH, height)
            require(positions, "单组图示内容过长，请将其分为两组")
            (diagrams if legacy else plans).append((positions, None, [], X))
        blocks = blocks[count:]
    if indices:
        overview = (
            mode in ("auto", "overview")
            and not plans
            and not diagrams
            and len(indices) <= 4
            and not any(r.get("before") or r.get("after") for r in rows)
        )
        if overview:
            plans.append(([], None, indices, X))
        else:
            if plans:
                indices = _balance_tail(pg, rows, keys, height, plans[-1], indices)
            table = _table(pg, rows, WIDTH, height, indices)
            plans.extend(([], table, subset, X) for subset in table.segments)
    return plans + diagrams


def layout(project, pg, spec, n, keys, *, style=None):
    """Rows are atomic. A continuation can never separate a result from its conditions."""
    style = style or theme(pg.get("style"))
    pg, spec, notes = dict(pg), dict(spec), []
    _shorten(pg, "title", "标题", notes, WIDTH - 110, 53, 25)
    _shorten(pg, "scope", "适用范围", notes, 1044, 45, 14)
    _shorten(pg, "summary", "完整概要", notes, WIDTH, 49, 16)
    _shorten(spec, "section", "章节", notes, 1030, 27, 14)
    rows = [{**r, "status": STATUS[r["state"]]} for r in pg["rows"]]
    require(len(keys) == len(rows) and rows, "交付明细必须有对应的依据")
    blocks = _graphics(pg, keys)
    legacy = (
        not pg.get("layout") and len(blocks) == 1 and blocks[0].phase == "connections"
    )
    if legacy:
        for row in rows:
            row["label"] = row.pop("status") + " · " + row["label"]
    limits = [" ".join(clean(v).splitlines()) for v in pg.get("limits", []) if clean(v)]
    note = "  /  ".join(limits)
    note_h = _measure(note, WIDTH, 17) + 8 if note else 0
    separate = bool(note) and (
        note_h > 89 or any(b.need(WIDTH, 14) > HEIGHT - note_h - 10 for b in blocks)
    )
    height = HEIGHT - (note_h + 10 if note and not separate else 0)
    plans = _plan(pg, rows, keys, blocks, height, legacy)
    # Keep conditions intact, including those on dense diagrams. Group by measured
    # height so an additional condition never requires dropping or rewriting another.
    sizes = [_measure(v, WIDTH, 23) + 17 for v in limits] if separate else []
    notes_pages = _rebalance(range(len(sizes)), sizes, HEIGHT)
    total = len(plans) + len(notes_pages)
    title = pg["title"].rstrip("。.")
    for part, (positions, table, indices, tx) in enumerate(plans, 1):
        phases = {b.phase for b, *_ in positions}
        kind = (
            "compare"
            if phases & {"before", "after"}
            else "flow"
            if "connections" in phases
            else "chart"
            if phases
            else "table"
            if table
            else "overview"
        )
        if kind == "table" and any(r.get("before") or r.get("after") for r in rows):
            kind = "compare"
        old_diagram = legacy and positions
        pid = f"diagram{n}" if old_diagram else f"part{n}-{part}"
        name = title + (
            "的关联示意"
            if old_diagram
            else f"（{part}/{total}）"
            if total > 1 and not legacy
            else ""
        )
        page = deck.page(pid, name)
        page.update(
            entity=str(spec.get("entity") or ""), style=style, layout=kind, outline=n
        )
        relevant = list(
            dict.fromkeys(
                [keys[i] for i in indices] + [d for b, *_ in positions for d in b.deps]
            )
        )
        head(
            page,
            len(project["pages"]) + 1,
            spec["section"],
            name,
            pg["summary"],
            relevant,
        )
        for block, *args in positions:
            block.draw(page, *args)
        if indices and not table:
            # A drafted overview may contain much more prose than expected. Retry as a table.
            start = len(page["items"])
            if not _overview(page, height, rows, keys):
                del page["items"][start:]
                table = _table(pg, rows, WIDTH, height, indices)
                page.update(
                    layout="table", layoutRepair="概览改用明细表，保留原文和依据"
                )
        if table:
            table.draw(page, tx, height, rows, keys, indices)
        if note and not separate:
            stamp(
                page,
                "limits",
                "适用条件",
                note,
                X,
                Y + height + 10,
                WIDTH,
                note_h,
                17,
                deps=keys,
                kind="box",
                color=RED,
                fill="#FFF3E8",
            )
        if total > 1 and not legacy:
            page["layoutRepair"] = "按完整明细或整组图示续页"
        footer(page, pg["scope"], relevant)
        project["pages"].append(page)
    for part, group in enumerate(notes_pages, len(plans) + 1):
        name = title + f"（{part}/{total}）"
        page = deck.page(f"part{n}-{part}", name)
        page.update(
            entity=str(spec.get("entity") or ""),
            style=style,
            layout="limits",
            outline=n,
        )
        head(
            page, len(project["pages"]) + 1, spec["section"], name, pg["summary"], keys
        )
        spare = (HEIGHT - sum(sizes[i] for i in group)) / len(group)
        y = Y
        for i in group:
            h = sizes[i] + spare
            stamp(
                page,
                f"limit{i}",
                "适用条件",
                limits[i],
                X,
                y,
                WIDTH,
                h - 10,
                23,
                kind="box",
                color=RED,
                fill="#FFF3E8",
                deps=keys,
            )
            y += h
        footer(page, pg["scope"], keys)
        project["pages"].append(page)
    _explanations(
        project,
        f"part{n}-1",
        style,
        title,
        notes,
        keys,
        outline=n,
        entity=str(spec.get("entity") or ""),
    )
