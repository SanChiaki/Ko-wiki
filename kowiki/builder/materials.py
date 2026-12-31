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
from ..source_catalog import Attachment, relative_name
from ..source_text import Lines
from ..sources import (
    FORMATS,
    STUDY_IMAGES,
    _decode,
    column,
    document,
    fingerprint,
    inspect_package,
    locate,
    read_document,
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
    if isinstance(data, Attachment):
        return data.read()
    require(isinstance(data, str), "请选择文件")
    return base64.b64decode(data, validate=True)


def project_inputs(rows, *, portable=True):
    require(isinstance(rows, list) and all(isinstance(row, dict) for row in rows), "请选择本次输入资料")
    items = []
    for row in rows:
        name = relative_name(row.get("name"))
        data = row.get("data")
        if portable and isinstance(data, Attachment):
            require(data.name == name, "上传资料名称已改变")
            items.append(data)
        else:
            items.append((name, raw_bytes(data)))
    return items


def decode(raw, ext, *, use=None, catalogue=False):
    if catalogue:
        return document(raw, ext)
    inspect_package(raw, ext)
    if ext == ".json" and use == "probes":
        return rubric.parse_probes(raw)
    return files._tables(digest(raw), ext, raw)


def _anchors(data, *, verbatim=False):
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
                    yield prefix.format(n), str(v) if verbatim else str(v).strip(), ""


def _has_text(data):
    lines = data.get("lines")
    if isinstance(lines, Lines):
        return any(piece.strip() for _, _, piece, _ in lines.pieces())
    return bool(next(_anchors(data), None))


def read(store, s, doc):
    if doc.get("catalogue"):
        return read_document(store.attachment(s["id"], doc), doc["ext"])
    return decode(store.blob(s["id"], doc["sha"]), doc["ext"], use=doc.get("use"))


def inspect(store, s, doc, query="", start=0, *, location=None):
    data = read(store, s, doc)
    require("unreadable" not in data, data.get("unreadable", "原件无法读取"))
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
        if isinstance(data.get("lines"), Lines) and (match := re.fullmatch(r"line:([1-9]\d*)", location)):
            offset = int(start)
            require(offset >= 0, "原文位置超出范围")
            value = data["lines"].window(int(match[1]), offset, 12001)
            return {"rows": [{"where": location, "value": value[:12000], "label": ""}], "more": False,
                    **({"textNext": offset + 12000} if len(value) > 12000 else {})}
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


def open_input(s, use):
    return use == "knowledge" or (s.get("mode") == "grow" and use in (*TRAIN, "trial", "blind"))


def allowed_formats(s, use):
    """Offer the same formats to every authoring host that the intake will accept."""
    if open_input(s, use):
        return SUPPORTED.union(STUDY_IMAGES, (".tsv", ".json"))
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
        "openInputs": sorted(key for key in USES if open_input(s, key)),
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
    use = b["use"]
    require(use in USES, "请选择资料用途")
    catalogue = open_input(s, use)
    name = relative_name(b["name"], check_role=use != "blind") if catalogue else short(b["name"], 180)
    ext = Path(name).suffix.lower()
    allowed = allowed_formats(s, use)
    require(catalogue or ext in allowed, "支持 " + "、".join(sorted(allowed)))
    payload = raw if raw is not None else b.get("data")
    if isinstance(payload, Attachment):
        require(payload.name == name, "上传资料名称已改变")
        item = payload
    else:
        item = Attachment.from_bytes(name, raw if raw is not None else raw_bytes(payload))
    if not catalogue:
        raw = item.read()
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
        data = read_document(item, ext) if catalogue else decode(raw, ext, use=use)
    if use == "rubric":
        rubric.parse_rows(data)
    visual = {}
    if catalogue and "unreadable" not in data:
        from ..agent.authoring import figures

        if data.get("readAs", ext) in figures.SUPPORTED:
            raw = item.read()
            images = figures.inventory(raw, ext, data)
            visual["visualCount"] = len(images)
            if images:
                visual["visualKey"] = figures.content_key(raw, ext, data, images)
                if not _has_text(data) and any(not r.get("blocked") for r in images):
                    visual["visualOnly"] = True
    if use in SOURCES or use in ("trial", "blind") or (use == "gold" and ext != ".pptx"):
        if not visual.get("visualOnly") and not _has_text(data):
            require(catalogue, "没有可学习的文本或表格，请提供可读取的原件或截图")
            visual["unreadable"] = data.get("unreadable") or "没有可读取的正文、表格或图片"
    case = short(b.get("case", ""), 90, empty=use not in HISTORY and use != "blind")
    if use == "blind" and case not in sealed_scopes(s):
        unseen(store, s, case)
    version = short(b.get("edition", ""), 80, empty=use not in SOURCES)
    scope = short(b.get("scope", ""), 200, empty=use not in GENERAL)
    signature = input_signature(data)
    if visual.get("visualOnly"):
        signature["content"] = fingerprint(["visual", item.sha])
    # Old immutable revisions lack cross-format digests. Re-read only such originals
    # during preparation. The live validation below also catches concurrent uploads.
    for old in [*s["docs"].values(), *s["retired"]]:
        reason = _separation(old["use"], use)
        if reason and "equivalents" not in old and old["use"] != "template":
            legacy = input_signature(read(store, s, old))
            require(not equivalent(legacy, signature), reason)
    doc = {
        "id": uid("file"),
        "name": name,
        "ext": ext,
        "use": use,
        **({"catalogue": True} if catalogue else {}),
        **({"sourceTag": tag({"use": use})} if use in SOURCES or use == "trial" else {}),
        "case": case,
        "sha": sample["sha"] if sample else store.put_input(s["id"], item),
        **({"sample": sample} if sample else {}),
        **signature,
        **visual,
        "edition": version,
        "scope": scope,
        "by": actor.name,
        "time": now(),
        "size": item.size,
        "shared": use in GENERAL and b.get("shared") is True,
        "sheets": list(data.get("tables", {})) if isinstance(data, dict) else [],
    }
    if ext == ".pdf" and use in ("product", "guide", "standard") and not doc.get("unreadable"):
        from .manuals import capture

        capture(store, s, doc, data)
    return doc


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


def sealed_scopes(s):
    """Projects held out for independent acceptance, including withdrawn and already assessed ones."""
    return {d["case"] for d in [*pick(s, {"blind"}), *s["retired"]] if d["use"] == "blind" and d.get("case")} | {
        v["scope"] for v in s.get("sealedRuns", []) if v.get("scope")}


def examined(s):
    """Originals a study, a comparison or a trial may have read. None may name a held-out project."""
    return [d for d in [*s["docs"].values(), *s["retired"]] if d["use"] in (*HISTORY, "trial")]


def unseen(store, s, scope):
    """Check a project before it is held out. An earlier delivery can already give its result away."""
    require(not overlap(s, scope), "独立项目不能与学习或试做范围相同")
    for doc in examined(s):
        require(doc.get("unreadable") or not mentions_scope(read(store, s, doc), scope),
                "独立项目编号已出现在历史输入、历史交付件或试做资料中，请换一个项目")


def validate(s, doc):
    private = doc["use"] in SEALED
    if private or doc["use"] in (*HISTORY, "trial", "template"):
        require(not any(equivalent(doc, guard) for guard in s.get("wikiGuards", [])),
                "知识库中的资料不能用作项目、试做或独立验收材料")
    active = list(s["docs"].values())
    for index, old in enumerate(active + s["retired"]):
        if equivalent(old, doc):
            if reason := _separation(old["use"], doc["use"]):
                raise ValueError(reason)
            # Keep the stronger text-equivalence test above for held-out and answer isolation.
            # Only same-side intake de-duplication can consider differences in the visible figures.
            if (old["use"] in SOURCES and doc["use"] in SOURCES and old["sha"] != doc["sha"]
                    and old.get("visualKey", "") != doc.get("visualKey", "")):
                continue
            if index < len(active) and not old.get("superseded"):
                if doc.get("wikiSource") and old["use"] == "knowledge":
                    # The same manual can already have been read as a supplement.
                    continue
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
                (old["use"] in GENERAL or (old["use"] == "knowledge" and not doc.get("wikiSource")))
                and not old.get("superseded")
                and old["name"] == doc["name"]
                and old["edition"] == doc["edition"]
                for old in active
            ),
            "同名资料的这个版本已存在，请核实版本",
        )


def pick(s, uses):
    return [d for d in s["docs"].values() if d["use"] in uses]


def base(s):
    """Originals read in the learning run. Anything registered later never rewrites that record."""
    return [d for d in pick(s, TRAIN) if not d.get("added")]


def current(s):
    """Originals that still apply, including later cases and the selected knowledge edition."""
    return [d for d in pick(s, TRAIN) if not d.get("superseded")]


PREFIXES = {"pastIn": "in", "pastOut": "out"}


def references(s):
    """Citations of the learning run, followed by the addresses given to later originals."""
    return {**s.get("growth", {}).get("references", {}),
            **{d["replayRef"]: key for key, d in s["docs"].items() if d.get("replayRef")}}


def addresses(s, records):
    """Continue the numbering, including withdrawn originals. An address is never reused."""
    used = {*references(s), *(d["replayRef"] for d in s["retired"] if d.get("replayRef"))}
    last = {}
    for ref in used:
        if match := re.fullmatch(r"(in|out|ref)(\d+)@1", ref):
            last[match[1]] = max(last.get(match[1], 0), int(match[2]))
    for doc in records:
        prefix = PREFIXES.get(doc["use"], "ref")
        last[prefix] = last.get(prefix, 0) + 1
        doc["replayRef"] = f"{prefix}{last[prefix]}@1"


def restart(s, actor):
    """A new learning run reads everything that still applies as one original set."""
    for doc in pick(s, TRAIN):
        for key in ("added", "replayRef"):
            doc.pop(key, None)
        if doc.pop("superseded", None):
            doc["withdrawn"] = {"actor": actor.name, "time": now(), "why": "已由后来的知识版本替换"}
            s["retired"].append(s["docs"].pop(doc["id"]))


def groups(s):
    """Material behind the learned definitions. A later case carries its own comparison record."""
    groups = {}
    for d in current(s):
        if d.get("added") and d["use"] in HISTORY:
            continue
        key = "case-" + d["case"] if d["use"] in HISTORY else d["id"]
        groups.setdefault(key, []).append(d)
    return groups


def project_names(name):
    """A project can have a longer name than a case. The form cuts it, so both spellings mean that project."""
    return list(dict.fromkeys((name, name[:90])))


def overlap(s, scope):
    previously = set()
    for doc in [*s["docs"].values(), *s["retired"]]:
        if doc["use"] in HISTORY:
            # A received case may carry another name here. Its project stays excluded, even once withdrawn.
            previously.update(map(normal, (doc["case"], *project_names(doc.get("project", "")))))
    previously.update(normal(v["scope"]) for v in s["attempts"])
    return normal(scope) in previously


__all__ = ["equivalent", "input_signature", "normal"]
