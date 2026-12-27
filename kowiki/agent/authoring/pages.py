"""Read-only access to complete individual documents while the batch is still running."""
from __future__ import annotations

from ... import _files, registry, sources
from ...ontology import require, text
from . import reading
from .session import load, save

ROOT = "working-knowledge"
NOTES = "working-notes"


def publish(s, state, meta, counts, notes, visuals):
    """Commit the index last. Replays use original receipts, never these human-readable projections."""
    ref = meta["ref"]
    require(all(n["role"] != "holdout" for n in notes),
            f"{ref} 疑似含独立验收答案，请隔离后重新登记。已停止写入 Wiki 与能力学习")
    key = reading._retain(s.path, notes, [counts])[ref]
    record = {
        "scope": state["scope"], "images": state["images"], "ref": ref, "source": meta["sha256"],
        "points": counts["points"], "index": key, "blocks": len(notes),
        "unread": sum(r["state"] == "pending" for r in visuals),
        "uncertain": sum(r["state"] == "read" and text(r["uncertain"]) for r in visuals),
    }
    root = s.path / NOTES
    if s.manifest.get("collection"):
        from ...wiki.compilation import working_page

        root = s.path / ROOT
        body = working_page(meta, notes, visuals).encode()
        record["page"] = sha = registry.digest(body)
        with _files.writer(root / f"{ref}-{sha}.md", replace=True) as file:
            file.write(body)
    save(root / f"{ref}.json", {**record, "digest": sources.fingerprint(record)})
    return record


def _state(s):
    require((s.path / "batch.json").is_file(), "请先开始学习")
    state = s.get("batch")
    require(state["scope"] == sources.fingerprint(s.manifest), "学习范围已改变")
    return state


def _read(s, state, meta):
    ref = meta["ref"]
    collection = s.manifest.get("collection")
    path = s.path / (ROOT if collection else NOTES) / f"{ref}.json"
    if not path.is_file():
        return None
    item = load(path)
    pin = item.pop("digest", None)
    require(pin == sources.fingerprint(item) and item["scope"] == state["scope"]
            and item["images"] == state["images"] and item["ref"] == ref and item["source"] == meta["sha256"],
            "单份学习记录或授权范围已改变")
    if not collection:
        return item, ""
    sha = item["page"]
    require(isinstance(sha, str) and len(sha) == 64 and all(c in "0123456789abcdef" for c in sha),
            "单份学习记录编号无效")
    relative = f"{ROOT}/{ref}-{sha}.md"
    raw = _files.read_bytes(s.path / relative)
    require(registry.digest(raw) == sha, "单份知识页已改变")
    return {**item, "path": relative}, raw.decode()


def findings(s, ref, start):
    if s.manifest.get("collection"):
        state = _state(s)
        if state.get("reading"):
            return reading.findings(s.path, state["reading"], ref, start)
    else:
        if (s.path / "progress.json").is_file():
            return reading.findings(s.path, s.get("progress").get("readingDigest"), ref, start)
        state = _state(s) if s.manifest.get("pilot") else {"scope": sources.fingerprint(s.manifest), "images": True}
    meta = next((m for m in s.manifest["files"] if m["ref"] == ref), None)
    result = meta and _read(s, state, meta)
    if meta and not result and s.manifest.get("pilot"):
        from . import pilot_reading

        return pilot_reading.findings(s, state, meta, start)
    require(result, "这份资料还没有可查的单份学习记录")
    item, _ = result
    rows = reading.points(s.path, item["index"], ref, item["points"])
    return {**reading.page(ref, rows, start), "provisional": True,
            **({"path": item["path"]} if "path" in item else {})}


def search(s, query, start):
    """Use the original manifest cursor so newly finished files cannot shift the next page."""
    state = _state(s)
    files = s.manifest["files"]
    require(0 <= start < len(files), "资料位置超出范围")
    rows = []
    cursor = None
    for n in range(start, len(files)):
        meta = files[n]
        result = _read(s, state, meta)
        if not result:
            continue
        item, body = result
        if query.casefold() not in body.casefold():
            continue
        row = {k: item[k] for k in ("ref", "path", "blocks", "points", "unread", "uncertain")}
        rows.append({**row, "name": meta["name"]})
        if len(rows) == 24:
            cursor = n + 1 if n + 1 < len(files) else None
            break
    return {"provisional": True, "start": start, "next": cursor, "rows": rows}
