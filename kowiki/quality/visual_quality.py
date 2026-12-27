"""Separate native defects, image observations and the assessor's signed visual judgement."""

from __future__ import annotations

from collections import Counter, defaultdict
from statistics import mean

from ..agent.artifacts import design, fidelity
from ..ontology import require
from ..registry import digest
from ..sources import fingerprint
from ..workspace.store import now, short
from . import composition, visual, visual_reading
from .policy import THRESHOLD, review_percent

VERSION = "ko-visual-quality/1"


def _contrast(item, resolved, bg):
    def ratio(fg, fill):
        a, b = sorted(map(design.luminance, (fg, fill)))
        return (b + 0.05) / (a + 0.05)
    if item.get("textRGB"):
        return min(ratio(c, item["backgroundRGB"]) for c in item["textRGB"])
    if resolved.get("color") and (resolved.get("fill") or bg):
        return ratio(resolved["color"], resolved.get("fill") or bg)
    return None


def _alignment(items):
    # Only flag a near-miss next to a repeated, exact left edge in separate rows.
    edges = defaultdict(list)
    for item in items:
        edges[round(item["box"][0], 3)].append(item)
    repeated = {x: group for x, group in edges.items() if len(group) >= 2}
    for it in items:
        x, y, w, h = it["box"]
        if round(x, 3) in repeated:
            continue
        for edge, group in repeated.items():
            if .003 <= abs(edge - x) <= .015:
                peers = sum(abs(p["box"][2] - w) < .02 and abs(p["box"][1] - y) >= h * .8 for p in group)
                if peers >= 2:
                    yield it, edge
                    break


def native_checks(pages, data, task):
    findings, counts = [], Counter()
    fonts = colors = texts = 0
    resolved = {p["number"]: p for p in data.get("pages", [])}

    def add(item, kind, reason, fix):
        counts[kind] += 1
        if len(findings) < 400:
            findings.append({"page": n, "token": item["id"], "box": item["box"], "kind": kind,
                             "label": (item["text"].strip() or item["name"])[:60],
                             "reason": reason, "fix": fix})

    for page in pages:
        n = page["number"]
        source = resolved.get(n, {})
        nodes = {it["token"]: it for it in source.get("items", []) if "token" in it}
        boxes = []
        for item in page["items"]:
            if not item["text"].strip() and item["kind"] not in ("chart", "picture", "table"):
                continue
            if not composition._inside(item["box"]):
                add(item, "bounds", "内容边界超出画布", "核对裁切是否有意，移回关键信息")
            if not item["text"].strip():
                continue
            texts += 1
            row = nodes.get(item["id"], {})
            if row.get("overflow"):
                add(item, "overflow", "文本溢出", "扩大文本框或缩短文案")
            size = item.get("minFontPt")
            if size is None and row.get("fit") and item["kind"] in ("text", "shape"):
                # Scene measurements are in px. Use the same half-point rounding as the PPTX writer.
                size = round(row["fit"] * 1.5) / 2
            if size is not None:
                fonts += 1
                if size < task["minPt"]:
                    add(item, "font", f"最小字号 {size:g} 磅，低于场景提示线 {task['minPt']} 磅", "放大关键文字或拆分密集内容")
            contrast = _contrast(item, row, source.get("bg"))
            if contrast is not None:
                colors += 1
                if contrast < 3:
                    add(item, "contrast", f"文字与底色对比度约 {contrast:.2f}∶1", "核对实图，增大明暗差异")
            if item["kind"] in ("text", "shape"):
                collision = next((p for p in boxes if composition._overlap(p, item)), None)
                if collision:
                    add(item, "overlap", f"与 {collision['id']} 的文字框相交", "核对实际文字是否遮挡")
                boxes.append(item)
        for item, edge in _alignment(boxes):
            add(item, "alignment", f"左边缘偏离同宽文字框的共同位置 {edge:.1%}", "核对缩进或对齐同组文字框")
    return {"total": sum(counts.values()), "counts": dict(counts), "findings": findings,
            "textItems": texts, "measuredFont": fonts, "measuredContrast": colors,
            "note": "仅检查可读取的原生对象和已绑定工作稿。字号与对比度是提示，框相交需看实图确认。"}


def _advice(rows, whole, count):
    def points(r):
        values = [c["points"] for c in r["checks"]]
        return None if None in values else round(mean(values), 2)

    complete = (len(rows) == count and (count == 1 or whole is not None)
                and all(not r.get("region") or r.get("detail") for r in rows))
    scores = [points(r) for r in rows]
    return {
        "pages": rows, "deck": whole, "read": len(rows), "complete": complete,
        "pageMean": round(mean(scores), 2) if len(rows) == count and None not in scores else None,
        "deckScore": points(whole) if whole else None,
        "rule": "符合 100、需改进 50、影响阅读 0。各维度等权，有看不清的维度时暂不汇总相应分数。逐页均分和整稿分独立，仅供复核。",
    }


def inspect(store, pid, raw, *, pages=None, data=None, profile="general", goal="", run=False,
            frozen=None, review=None, threshold=THRESHOLD, image_host=None):
    """Read-only unless opted in. A regrade is bound to the original report, never a later model run."""
    task = visual_reading.purpose(profile, goal)
    pages = pages or fidelity.extract(raw)
    sha = digest(raw)
    native = native_checks(pages, data or {}, task)
    record = visual.read(store, pid, sha)
    images = record["pages"] if record else []
    require(not record or len(images) == len(pages), "成品图与文稿页数不符")
    basis = fingerprint([VERSION, sha, task, record, native, visual_reading.SCHEMA])
    if frozen is not None:
        require(not run and frozen["basis"] == basis, "成品、场景或渲染图已变化，请重新评测")
        advice = frozen["modelReview"]
        require(frozen["hash"] == fingerprint([basis, advice]), "判读证据与报告版本不符")
        if review is None:
            review = frozen.get("review")
    else:
        rows, whole = visual_reading.read(store, pid, images, task, run=run, image_host=image_host)
        advice = _advice(rows, whole, len(pages))
    key = fingerprint([basis, advice])
    state, score = "unmeasured", None
    note = "未登记成品页图，仅有原生结构检查，实际视觉质量未测。"
    if images:
        state, note = "review", "已登记成品页图，请结合使用场景逐页核对。"
    if review is not None:
        require(frozen and images and review["hash"] == key, "视觉判读未绑定当前评测与实际页面")
        # A lost or replaced page cannot support an acceptance decision, even on regrade.
        for image in set(images):
            store.blob(pid, image)
        score = review_percent(review["percent"])
        state = "pass" if score >= threshold else "failed"
        note = review["reason"]
    return {
        "schema": VERSION, "basis": basis, "hash": key, "file": sha,
        "task": task, "total": len(pages), "images": images, "renderer": record and record["engine"],
        "native": native, "modelReview": advice, "review": review,
        "score": score, "state": state, "note": note,
    }


def vote(prior, request, actor):
    """Only called after the workspace has authenticated a reviewer and selected the frozen revision."""
    require(prior and prior.get("images") and type(request) is dict and request.get("hash") == prior["hash"],
            "请先查看本次成品的实际页图，并核对评测版本")
    return {"hash": prior["hash"], "percent": review_percent(request.get("percent")),
            "reason": short(request.get("reason"), 600), "actor": actor.name, "time": now()}
