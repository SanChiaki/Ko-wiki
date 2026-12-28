"""Developer-only PDF candidates, pinned to the original and the current learning revision."""

import base64
import json

from ..agent.authoring import manual
from ..agent.definition import encode
from ..ontology import require
from ..source_pdf import decode
from ..sources import fingerprint


def capture(store, s, doc, data, *, visual=None, suggestions=(), skipped=0):
    """Keep quotes in the developer's private evidence store, outside released Agent definitions."""
    if doc["ext"] != ".pdf" or not data.get("pages"):
        return
    report = manual.collect(data, doc["sha"], doc["edition"],
                            observations=(visual or {}).get("rows", []), suggestions=suggestions, skipped=skipped)
    doc["manual"] = {"digest": store.put(s["id"], encode(report).encode()),
                     "count": len(report["items"]), "issues": len(report["issues"])}


def documents(s):
    from .knowledge import learned
    from ..agent.provenance import tag

    return {k: d for k in learned(s) if (d := s["docs"][k])["ext"] == ".pdf"
            and d["use"] in ("knowledge", "product", "guide", "standard") and tag(d) == "产品文档"}


def listing(s):
    return {k: dict(name=d["name"], edition=d["edition"], **d.get("manual", {}))
            for k, d in documents(s).items()}


def load(store, s, key):
    """Support pre-existing learned PDFs, including authorized image observations from initial study."""
    from . import materials
    from ..registry import digest

    doc = documents(s).get(key)
    require(doc, "请选择当前已学习的产品 PDF，不接受草稿、项目或验收资料")
    raw = store.blob(s["id"], doc["sha"])
    require(raw.startswith(b"%PDF-"), "请确认手册是 PDF 文件")
    ref = doc.get("manual", {}).get("digest")
    if ref:
        report = json.loads(store.blob(s["id"], ref))
        require((report["source"], report["edition"]) == (doc["sha"], doc["edition"]), "候选与原手册不符")
    else:
        report = manual.collect(materials.read(store, s, doc), doc["sha"], doc["edition"])
    growth = s.get("growth", {})
    if doc["use"] != "knowledge" and growth.get("vision", {}).get("digest"):
        from . import bridge
        from ..agent.authoring import vision

        source = next((r for r, value in growth.get("references", {}).items() if value == key), None)
        if source and growth.get("source") == bridge.source_key(s):
            reading = vision.restore(bridge.folder_for(store, s), growth["vision"]["digest"])
            rows = [r for r in reading["rows"] if r["source"].startswith(source + "/")
                    and r["file"] == doc["sha"] and r["role"] == "reference"]
            if rows:
                report = manual.collect(materials.read(store, s, doc), doc["sha"], doc["edition"], observations=rows)
    pin = digest(encode(report).encode())
    return raw, report, pin


def view(store, s, request, spec=None):
    raw, report, pin = load(store, s, request["manualId"])
    if request["op"] == "catalogManualPage":
        page = int(request["page"])
        require(pin == request["manualDigest"] and 1 <= page <= report["pages"], "候选或页码已变化")
        image = base64.b64encode(decode(raw, page=page)).decode("ascii")
        return {"image": "data:image/png;base64," + image}
    result = manual.options(report, spec["graph"]) if spec else report
    from ..agent.attributes import catalog

    return {**result, "digest": pin, "revision": s["rev"], "name": s["docs"][request["manualId"]]["name"],
            "fields": catalog(spec["graph"]) if spec else {}}


def approved(store, s, request, spec):
    require(request.get("authorized") is True and request.get("manualRevision") == s["rev"],
            "请重新核对目前的手册和共享授权")
    require(not {"sourceId", "table", "digest"}.intersection(request), "只能选择一份来源")
    raw, report, pin = load(store, s, request["manualId"])
    require(pin == request.get("manualDigest"), "手册候选已变化，请重新审核")
    snapshot = manual.approve(spec, report, request["mapping"], load_pages=lambda: decode(raw)["pages"])
    review = dict(build=s["id"], rev=s["rev"], document=request["manualId"], source=report["source"],
                  report=pin, selections=request["mapping"]["selected"], digest=fingerprint(snapshot))
    return snapshot, review
