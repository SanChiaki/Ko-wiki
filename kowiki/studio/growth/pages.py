"""Editable Studio pages and row-level trace for a model-authored draft."""

from __future__ import annotations

import math

from ...ontology import require
from .. import deck, files, model
from .author import keyed

NAVY = "#132E47"
TEAL = "#006B6A"
MUTED = "#48637A"
RED = "#A24722"
WHITE = "#FFFFFF"
PALE = "#F0F5F8"


def clean(x):
    return str(x).replace("{{", "｛｛").replace("}}", "｝｝").strip()


def _stamp(page, key, label, value, x, y, w, h, sz=20, *, deps=None, **kwargs):
    return deck.add(
        page, key, label, clean(value), x, y, w, h, size=sz, deps=deps or [], keepWords=True, **kwargs
    )


def attach(store, p, s):
    """Export only current inputs and query traces. A referenced model sentence remains a draft."""
    for f in s.manifest["files"]:
        require(f["role"] == "input", "禁止将历史原件附到交付工程")
        files.register(store, p, f["name"], s.source.blob(f["ref"])[1], "input", f["ref"])
    facts = s.get("facts")
    ids = {}
    for n, (key, result) in enumerate(facts.items(), 1):
        if result.get("error"):
            continue
        k = ids[key] = f"query{n}"
        evidence = []
        for table in sorted({a for a, b in result["reads"]}):
            meta = s.inputs.profile[table]
            src = p["docs"][meta["ref"]]
            cols = [b for a, b in result["reads"] if a == table]
            evidence.append(
                {
                    "ref": src["ref"],
                    "sha": src["sha"],
                    "name": src["name"],
                    "location": meta["sheet"],
                    "columns": cols,
                    "query": result["sql"],
                    "resultSha": result["digest"],
                }
            )
        p["records"][k] = {
            "label": result["purpose"][:94],
            "kind": "mapping",
            "parents": [],
            "object": None,
            "scope": p["name"],
            "logic": result["sql"],
            "value": f"{len(result['rows'])} 行查询结果" + ("（已截取）" if not result["complete"] else ""),
            "verified": True,
            "pending": False,
            "evidence": evidence,
            "queryId": key,
        }
    from . import execution, planning

    book = s.get("decisionBook")
    execution.attach(p, book, ids)
    p["mappingReview"] = s.get("mappingReview")
    content = s.get("content")
    outline = s.get("turns/outline")
    index = keyed(s.inputs, s.get("turns/survey")["match"])
    p["pages"] = []
    cover = deck.page("cover", content["title"], bg=NAVY)
    _stamp(
        cover, "category", "文稿状态", "技术评审稿     /     方案待核", 68, 70, 1080, 40, 22, color="#89D4CD"
    )
    _stamp(cover, "subject", "标题", content["title"], 66, 209, 1144, 161, 58, bold=True, color=WHITE)
    _stamp(cover, "subtitle", "交付范围", content["subtitle"], 69, 379, 1110, 112, 26, color="#DEECF2")
    _stamp(
        cover,
        "boundary",
        "使用范围",
        "供内部核对，所列建议及未决条件须经业务复核",
        69,
        621,
        1100,
        40,
        19,
        color="#C1D2DF",
    )
    p["pages"].append(cover)
    for n, (spec, page) in enumerate(zip(outline["pages"], content["pages"], strict=True), 1):
        evidence = []
        entity = str(spec["entity"] or "")
        for table, nums in index.get(entity, {}).items():
            info = s.inputs.profile[table]
            doc = p["docs"][info["ref"]]
            evidence.append(
                {
                    "ref": doc["ref"],
                    "name": doc["name"],
                    "sha": doc["sha"],
                    "location": info["sheet"],
                    "rows": nums[:30],
                    "key": entity,
                    "column": s.get("turns/survey")["match"][table],
                }
            )
        keys = []
        for i, r in enumerate(page["rows"], 1):
            k = f"p{n}r{i}"
            p["records"][k] = {
                "label": r["label"],
                "kind": "decision" if r["decision"] else "proposal",
                "parents": list(dict.fromkeys(ids[q] for q in r["queries"]))
                + ([r["judgment"]] if r.get("judgment") else []),
                "object": r["decision"] or None,
                "value": clean(r["result"]),
                "scope": page["scope"],
                "entity": entity or p["name"],
                "pending": r["state"] == "pending",
                "verified": False,
                "logic": r["why"],
                "evidence": evidence if not r.get("judgment") else [],
                "origin": "model",
                "claim": r["state"],
            }
            keys.append(k)
        _layout(p, page, spec, n, keys)
    p["announcement"] = "候选试做。可查看每行依据、修改评审稿和复核判断。"
    view = model.resolve(p)
    planning.link_pages(p, view)
    for page in p["pages"]:
        for item in page["items"]:
            deck.validate_item(item, view["facts"])
    return view


def _layout(p, pg, spec, n, keys):
    """Measure every line before pagination. Keep each judgement and its conditions together."""
    widths = [174, 435, 563]
    states = {"pending": "待核", "proposal": "建议", "fact": "记录"}
    rows = [{**r, "label": states[r["state"]] + " · " + r["label"]} for r in pg["rows"]]
    lines = pg.get("connections", [])

    def height(r, font):
        amount = 1
        for k, w in zip(("label", "result", "why"), widths):
            parts, *_ = deck.wrap(clean(r[k]), {"kind": "box", "size": font, "w": w, "h": 1300})
            amount = max(amount, len(parts))
        return math.ceil(amount * font * 1.29 + 13)

    for font in (20, 19, 18, 17, 16):
        sizes = [height(row, font) for row in rows]
        if sum(sizes) <= 450:
            break
    parts = [[]]
    for i, v in enumerate(sizes):
        if sum(sizes[j] for j in parts[-1]) + v > 449 and parts[-1]:
            parts.append([])
        parts[-1].append(i)
    if len(parts) == 2 and len(parts[-1]) <= 2:
        while (
            len(parts[0]) > len(parts[1]) + 1 and sum(sizes[j] for j in parts[1]) + sizes[parts[0][-1]] <= 449
        ):
            parts[1].insert(0, parts[0].pop())
    for pos, segment in enumerate(parts):
        title = pg["title"].rstrip("。.") + (f"（{pos + 1}/{len(parts)}）" if len(parts) > 1 else "")
        page = deck.page(f"part{n}-{pos + 1}", title)
        page["entity"] = str(spec.get("entity") or "")
        p["pages"].append(page)
        _head(page, len(p["pages"]), spec["section"], title, pg["summary"], [keys[i] for i in segment])
        for col, label in enumerate(
            ("设计项" if spec["type"] == "case" else "核对项", "建议与结果", "依据与适用条件")
        ):
            _stamp(
                page,
                "head" + str(col),
                label,
                label,
                54 + sum(widths[:col]),
                161,
                widths[col],
                42,
                18,
                color=WHITE,
                fill=NAVY,
                kind="box",
                bold=True,
            )
        spare = (449 - sum(sizes[i] for i in segment)) // len(segment)
        y = 203
        for seq, i in enumerate(segment):
            h = sizes[i] + spare
            row = rows[i]
            k = keys[i]
            for col, txt in enumerate((row["label"], row["result"], row["why"])):
                color = (
                    (RED if row["state"] == "pending" else TEAL) if not col else (NAVY if col == 1 else MUTED)
                )
                item = _stamp(
                    page,
                    f"r{i + 1}c{col}",
                    row["label"],
                    txt,
                    54 + sum(widths[:col]),
                    y,
                    widths[col],
                    h,
                    font,
                    deps=[k],
                    kind="box",
                    color=color,
                    bold=col == 0,
                    fill=PALE if seq % 2 == 0 else WHITE,
                )
                if col == 1:
                    item["text"] = "{{" + k + "}}"
            y += h
        _footer(page, pg["scope"], keys)
    if lines:
        title = pg["title"].rstrip("。.").split("（")[0] + "的关联示意"
        page = deck.page(f"diagram{n}", title)
        page["entity"] = str(spec.get("entity") or "")
        p["pages"].append(page)
        _head(page, len(p["pages"]), spec["section"], title, pg["summary"], keys)
        for j, (a, b, c) in enumerate(lines):
            y = 176 + (j + 0.5) * (450 / len(lines))
            for side, label, x in (("a", a, 62), ("b", c, 854)):
                _stamp(
                    page,
                    f"{side}{j}",
                    "端点",
                    label,
                    x,
                    y - 47,
                    364,
                    94,
                    24,
                    kind="box",
                    align="center",
                    bold=True,
                    color=WHITE,
                    fill=NAVY if side == "a" else TEAL,
                    deps=keys,
                )
            deck.wire(page, "wire" + str(j), "a" + str(j), "b" + str(j), color=MUTED, deps=keys)
            _stamp(
                page,
                "rel" + str(j),
                "关系",
                b,
                439,
                y - 60,
                402,
                54,
                19,
                align="center",
                color=TEAL,
                deps=keys,
            )
        _footer(page, "条件示意，须结合现场核对。" + pg["scope"], keys)


def _head(page, number, section, title, summary, keys):
    _stamp(page, "section", "章节", section, 54, 19, 1010, 27, 17, bold=True, color=TEAL)
    _stamp(
        page,
        "folio",
        "页码",
        str(number).zfill(2),
        1140,
        19,
        82,
        27,
        17,
        align="right",
        color=MUTED,
        autoPage=True,
    )
    _stamp(page, "title", "标题", title, 52, 47, 1176, 53, 36, color=NAVY, bold=True, deps=keys)
    _stamp(page, "summary", "概要", summary, 54, 100, 1174, 54, 20, color=MUTED, deps=keys)


def _footer(page, scope, keys):
    _stamp(page, "scope", "适用范围", scope, 54, 662, 1010, 45, 15, deps=keys, color=MUTED)
    _stamp(page, "status", "评审状态", "待复核", 1090, 662, 130, 45, 15, color=RED, align="right")
