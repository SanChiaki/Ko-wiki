"""Document intake and evidence windows. A sealed case never enters the learner."""

from __future__ import annotations

import base64
import re
import unicodedata
from pathlib import Path

from ..agent.artifacts import design
from ..agent.provenance import TAGS, tag
from ..agent.separation import equivalent, input_signature, normal
from ..ontology import require
from ..quality import rubric
from ..registry import digest
from ..sources import (
    FORMATS,
    STUDY_IMAGES,
    _decode,
    column,
    fingerprint,
    inspect_package,
    locate,
)
from ..workspace import files
from ..workspace.store import now, short, uid

GENERAL = {
    "product": "产品文档",
    "package": "方案包",
    "guide": "指导手册",
    "elements": "专家要素表",
    "standard": "规范与约束",
}
HISTORY = {"pastIn": "历史输入", "pastOut": "历史交付件"}
TRAIN = {**GENERAL, **HISTORY}
SEALED = {
    "blind": "独立输入",
    "gold": "参考交付件",
    "rubric": "验收要素表",
    "probes": "本体验收用例",
}
USES = {**TRAIN, "trial": "试做输入", "template": "版式样本", "knowledge": "增量知识", **SEALED}
SOURCES = {*TRAIN, "knowledge"}
SUPPORTED = set(FORMATS)


def raw_bytes(data):
    require(isinstance(data, str), "请选择文件")
    return base64.b64decode(data, validate=True)


def decode(raw, ext):
    inspect_package(raw, ext)
    if ext == ".json":
        return rubric.parse_probes(raw)
    return files._tables(digest(raw), ext, raw)


def _anchors(data):
    if "tables" in data:
        for title, rows in data["tables"].items():
            for num, row in enumerate(rows, 1):
                for i, value in enumerate(row, 1):
                    if value is None or not str(value).strip():
                        continue
                    yield (
                        f"{title}!{column(i)}{num}",
                        str(value),
                        (
                            "表头"
                            if num == 1
                            else str(rows[0][i - 1] or "")
                            if i <= len(rows[0])
                            else ""
                        ),
                    )
    else:
        for name, prefix in (
            ("slides", "第 {} 页"),
            ("pages", "第 {} 页"),
            ("lines", "第 {} 行"),
            ("paragraphs", "第 {} 段"),
        ):
            for n, v in enumerate(data.get(name, []), 1):
                if str(v).strip():
                    yield prefix.format(n), str(v).strip(), ""


def read(store, s, doc):
    return decode(store.blob(s["id"], doc["sha"]), doc["ext"])


def inspect(store, s, doc, query="", start=0, *, location=None):
    data = read(store, s, doc)
    sheet = location if isinstance(location, str) and location in data.get("tables", {}) else ""
    if sheet:
        # An aggregate cites the worksheet it read. Do not invent a single
        # cell, or let the next page of results include other worksheets.
        data = {"tables": {sheet: data["tables"][sheet]}}
        location = None
    if location:
        # A citation is an exact address. Substring search for !A1 would also return !A10...
        location = short(location, 240)
        display = re.fullmatch(r"第\s*([1-9]\d*)\s*([行段页])", location)
        if display:
            kind = {"行": "line", "段": "paragraph", "页": "slide" if "slides" in data else "page"}
            location = f"{kind[display[2]]}:{display[1]}"
        value, header = locate(data, location)
        body = "" if value is None else str(value)
        if display:
            body = body.strip()
        offset = int(start)
        require(0 <= offset <= len(body), "原文位置超出范围")
        return {"rows": [{"where": location, "value":body[offset:offset+12000],
                          "label": str(header or "")[:90] if header != value else ""}], "more": False,
                **({"textNext":offset+12000} if len(body) > offset+12000 else {})}
    query = short(query, 120, empty=True).casefold()
    result = []
    more = False
    for i, (where, value, label) in enumerate(_anchors(data)):
        if i < int(start) or query not in (where + value + label).casefold():
            continue
        if len(result) >= 60:
            more = i
            break
        result.append({"where": where, "value": value[:12000], "label": label[:90]})
    return {"rows": result, "more": more, **({"sheet": sheet} if sheet else {})}


def _separation(left, right):
    if (left in SEALED) != (right in SEALED):
        return "独立验收和学习、试做必须使用不同资料"
    uses = {left, right}
    if uses & {"pastIn", "trial", "blind"} and uses & {
        "pastOut",
        "template",
        "gold",
        "rubric",
        "probes",
    }:
        return "历史交付件、版式样本及验收答案不能作为项目输入，请使用原始输入资料"
    return None


def mentions_scope(data, scope):
    """Whole identifiers in spreadsheet cells, slide text, native cells or document prose."""
    key = normal(scope)
    if not key:
        return False
    if "tables" in data:
        return any(
            normal(value) == key
            for rows in data["tables"].values()
            for row in rows[1:]
            for value in row
            if value is not None
        )
    # Do not match e.g. A-1 inside A-10, or create an identifier across shape boundaries.
    from ..source_documents import passages

    token = r"\s*".join(re.escape(c) for c in key)
    pattern = re.compile(r"(?<![a-z0-9_-])" + token + r"(?![a-z0-9_-])")
    return any(
        pattern.search(unicodedata.normalize("NFKC", value).casefold())
        for _, value in passages(data)
    )


def allowed_formats(s, use):
    """Offer the same formats to every authoring host that the intake will accept."""
    if use == "knowledge" or (s.get("mode") == "grow" and use in TRAIN):
        return SUPPORTED.union(STUDY_IMAGES)
    inputs = SUPPORTED if s.get("mode") == "grow" else {".xlsx", ".csv"}
    return {
        "trial": inputs,
        "blind": inputs,
        "gold": {".pptx", ".docx", ".xlsx"} if s.get("mode") == "grow" else {".pptx"},
        "template": {".pptx"},
        "rubric": {".xlsx", ".csv"},
        "probes": {".json", ".xlsx"},
    }.get(use, SUPPORTED)


def options(s):
    return {
        "sourceTags": list(TAGS),
        "general": list(GENERAL),
        "history": list(HISTORY),
        "sealed": list(SEALED),
        "formats": {key: sorted(allowed_formats(s, key)) for key in USES},
        # These are editable form suggestions only. A presentation can be an input.
        "historyDefaults": {
            ext: ("" if s.get("mode") == "grow" else "pastOut") if ext == ".pptx" else "pastIn"
            for ext in SUPPORTED
        },
    }


def complete(group):
    uses = {d["use"] for d in group}
    return bool(uses) and (uses <= GENERAL.keys() or uses == HISTORY.keys())


def prepare(store, s, b, actor, raw=None):
    name = short(b["name"], 180)
    ext = Path(name).suffix.lower()
    use = b["use"]
    require(use in USES, "请选择资料用途")
    allowed = allowed_formats(s, use)
    require(ext in allowed, "支持 " + "、".join(sorted(allowed)))
    raw = raw if raw is not None else raw_bytes(b.get("data"))
    sample = None
    if use == "template":
        from .definitions import provider

        adaptive = s.get("mode") == "grow"
        catalog = None if adaptive else provider(s).delivery.presentation
        require(
            (catalog or adaptive) and b.get("authorized") is True,
            "请确认已获版式学习授权",
        )
        sample = design.sample(raw, [catalog] if catalog else [])
        if adaptive:
            from ..adaptive.briefing import style_only

            sample = {"sha": sample["sha"], **style_only(sample)}
        # Reuse the same content fingerprint as sealed PPTX files without caching any
        # template text or retaining the upload. Only a user-assigned alias is recorded.
        try:
            data = _decode(raw, ext)
        except Exception as exc:
            raise ValueError(
                "无法核对样本与独立验收资料是否重复，请另存为标准 PPTX"
            ) from exc
    else:
        data = decode(raw, ext)
    if use == "rubric":
        rubric.parse_rows(data)
    visual = {}
    if use in SOURCES and (s.get("mode") == "grow" or use == "knowledge"):
        from ..agent.authoring import figures

        images = figures.inventory(raw, ext, data)
        if ext in figures.SUPPORTED:
            visual["visualCount"] = len(images)
        if images:
            visual["visualKey"] = figures.content_key(raw, ext, data, images)
        if images and not next(_anchors(data), None) and any(not r.get("blocked") for r in images):
            visual["visualOnly"] = True
    if use in SOURCES or use in ("trial", "blind") or (use == "gold" and ext != ".pptx"):
        first = next(_anchors(data), None)
        require(first or visual.get("visualOnly"), "没有可学习的文本或表格，请提供可读取的原件或截图")
    case = short(b.get("case", ""), 90, empty=use not in HISTORY and use != "blind")
    version = short(b.get("edition", ""), 80, empty=use not in SOURCES)
    scope = short(b.get("scope", ""), 200, empty=use not in GENERAL)
    signature = input_signature(data)
    if visual.get("visualOnly"):
        signature["content"] = fingerprint(["visual", digest(raw)])
    # Old immutable revisions lack cross-format digests. Re-read only such originals
    # during preparation. The live validation below also catches concurrent uploads.
    for old in [*s["docs"].values(), *s["retired"]]:
        reason = _separation(old["use"], use)
        if reason and "equivalents" not in old and old["use"] != "template":
            legacy = input_signature(read(store, s, old))
            require(not equivalent(legacy, signature), reason)
    return {
        "id": uid("file"),
        "name": name,
        "ext": ext,
        "use": use,
        **({"sourceTag": tag({"use": use})} if use in SOURCES or use == "trial" else {}),
        "case": case,
        "sha": sample["sha"] if sample else store.put(s["id"], raw),
        **({"sample": sample} if sample else {}),
        **signature,
        **visual,
        "edition": version,
        "scope": scope,
        "by": actor.name,
        "time": now(),
        "size": len(raw),
        "shared": use in GENERAL and b.get("shared") is True,
        "sheets": list(data.get("tables", {})) if isinstance(data, dict) else [],
    }


def reserved(s, scope):
    key = normal(scope)
    return bool(
        key
        and (
            any(
                normal(d["case"]) == key
                for d in pick(s, {"blind"}) + s["retired"]
                if d["use"] == "blind"
            )
            or any(normal(v["scope"]) == key for v in s.get("sealedRuns", []))
        )
    )


def validate(s, doc):
    private = doc["use"] in SEALED
    active = list(s["docs"].values())
    # Only a verified Harness handoff can set studyRef. Keep the separate upload budget
    # available for new validation files even when a study has thousands of references.
    require(doc.get("studyRef") or sum(not d.get("studyRef") for d in active) < 500,
            "单个构建最多登记 500 份资料")
    for index, old in enumerate(active + s["retired"]):
        if equivalent(old, doc):
            if reason := _separation(old["use"], doc["use"]):
                raise ValueError(reason)
            # Keep the stronger text-equivalence test above for held-out and answer isolation.
            # Only same-side intake de-duplication can consider differences in the visible figures.
            if (old["use"] in SOURCES and doc["use"] in SOURCES and old["sha"] != doc["sha"]
                    and old.get("visualKey", "") != doc.get("visualKey", "")):
                continue
            if index < len(active):
                if "knowledge" in (old["use"], doc["use"]):
                    require({old["use"], doc["use"]} - SOURCES, "已登记相同知识，请查看现有材料或重试学习")
                # A frozen study can cite identical forms under distinct registered references.
                # Only the server-side handoff sets studyRef. Separation above still applies.
                separate_refs = (old.get("studyRef") and doc.get("studyRef")
                                 and old["studyRef"] != doc["studyRef"])
                require(
                    old["use"] != doc["use"] or old["case"] != doc["case"] or separate_refs,
                    "已登记相同资料",
                )
    if private and doc["use"] != "blind":
        require(
            not any(x["use"] == doc["use"] for x in active),
            "已登记该对照，请先撤下旧文件",
        )
    if doc["use"] in HISTORY:
        require(not reserved(s, doc["case"]), "该项目已用作独立验收")
    if doc["use"] == "blind":
        require(not overlap(s, doc["case"]), "独立项目不能与学习或试做范围相同")
        require(
            all(x["case"] == doc["case"] for x in pick(s, {"blind"})),
            "当前请登记同一个独立项目",
        )
    if doc["use"] in GENERAL or doc["use"] == "knowledge":
        require(
            not any(
                (old["use"] in GENERAL or old["use"] == "knowledge")
                and old["name"] == doc["name"]
                and old["edition"] == doc["edition"]
                for old in active
            ),
            "同名资料的这个版本已存在，请核实版本",
        )


def pick(s, uses):
    return [d for d in s["docs"].values() if d["use"] in uses]


def groups(s):
    groups = {}
    for d in pick(s, TRAIN):
        key = "case-" + d["case"] if d["use"] in HISTORY else d["id"]
        groups.setdefault(key, []).append(d)
    return groups


def overlap(s, scope):
    previously = {
        normal(v["case"])
        for v in list(s["docs"].values()) + s["retired"]
        if v["use"] in HISTORY
    }
    previously.update(normal(v["scope"]) for v in s["attempts"])
    return normal(scope) in previously


__all__ = ["equivalent", "input_signature", "normal"]
