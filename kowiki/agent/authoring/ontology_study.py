"""Bind an existing knowledge-only study to a newly supplied scope without changing its intake."""
from __future__ import annotations

from collections import defaultdict

from ... import _files, sources
from ...ontology import require
from . import checkpoint_store as store
from . import checkpoints, intake, ontology_draft, ontology_impact, ontology_scope, reading, synthesis
from .session import load


def _documents(root, files):
    for index, (meta, attachment) in enumerate(files, 1):
        target = root / "element-sources" / attachment.sha
        if not target.exists():
            with _files.writer(target) as out:
                attachment.copy_to(out)
        item = sources.Attachment.from_path(attachment.name, target, expected=attachment.sha)
        data = sources.read_document(item, meta["format"])
        require("unreadable" not in data, "无法读取要素清单原件")
        entries = ({"source": f"scope{index}@1/{where}", "text": value}
                   for where, value in sources.native_units(data))
        yield meta, (row for block in reading._blocks(entries, {"locations": 0, "characters": 0}) for row in block)


def _legacy(notes):
    """Before checkpoints the original article occurrences are the only grounded representation."""
    from ...wiki.compilation import _topic_id

    current = {}
    for window in synthesis.windows(notes, _topic_id):
        for item in window.values():
            key = item["topic"]
            points = [{"part": item["part"], "ordinal": item["ordinal"], **p} for p in item["evidence"]]
            record = current.setdefault(key, {
                "topic": key, "title": item["title"], "type": item["type"], "change": "new",
                "claim": item["body"], "caution": False, "basis": points[0], "evidence": [],
            })
            record["caution"] |= item["caution"]
            record["evidence"].extend(points)
    return current


def _evidence(s, book, state):
    index = load(ontology_draft._derived(s) / "learning.json")
    files = index.pop("files")
    require(index == state["wiki"] and index["reading"] == state["reading"] and index["route"] == state["route"]
            and ("indexDigest" not in index or index["indexDigest"] == sources.fingerprint(files)),
            "知识库索引或范围已改变")
    require([f["ref"] for f in files] == [m["ref"] for m in s.manifest["files"]], "知识库资料清单不符")
    for meta in s.manifest["files"]:
        require(meta["sha256"] == s.source.attachment(meta["ref"], meta["name"]).sha, "学习原件已改变")
    if book.history:
        book.verify_integrations()
        require(book.files == dict(checkpoints._materials(s)), "检查点证据与通读记录不符")
        return book.current, {m["ref"]: store.restore_material(s, m, book.files[m["ref"]])
                              for m in s.manifest["files"] if m["ref"] in book.files}
    records = defaultdict(lambda: {"notes": []})
    for note in s.reading["notes"]:
        s.verified_turn(note["part"])
        records[note["ref"]]["notes"].append(note)
    return _legacy(s.reading["notes"]), records


def attach(s, paths):
    from . import collection

    with store.writer(s):
        require((s.path / "batch.json").is_file(), "请先完成知识学习，登记时也可一并提供 --elements")
        state = s.get("batch")
        plan = collection._restore(s, state)
        require(state.get("wiki") and plan["mode"] == "knowledge", "只能为已建库的知识批次补接要素范围")
        require(not plan.get("unconfirmedElements"), "本批指定清单的用途待核，请先核实原件并另行登记")
        book = store.Archive(s, images=state["images"])
        inputs = []
        for i, item in enumerate(intake.materials(paths, s.path), 1):
            attachment = sources.Attachment.from_path(item.path.name, item.path)
            inputs.append(({**item.names, "ref": f"scope{i}@1", "format": item.path.suffix.lower(),
                            "sha256": attachment.sha}, attachment))
        pointer = book.ontology or state.get("ontology")
        if pointer:
            data = ontology_draft.read(book.root, pointer)
            require({r["sha256"] for row in data["elements"] for r in row["sources"]} ==
                    {item.sha for _, item in inputs}, "本批已绑定不同的要素范围，不能覆盖")
            ontology_impact.verify(s, data)
        else:
            current, records = _evidence(s, book, state)
            items, receipts = ontology_scope.extract(s, _documents(book.root, inputs))
            require(items, "未能核实要素分组及其原文")
            pointer = ontology_draft.initial(book.root, items, s.goal, receipts)
            pointer = ontology_impact.integrate(s, pointer, current, book.edges, records, book=book)
            if book.history:
                book.commit("integrated", {}, [], book.drafts, book.history[-1]["pendingCases"], ontology=pointer)
            else:
                state["ontology"] = pointer
                s.put("batch", state)
        ontology_draft.publish(s, pointer)
        return collection.describe(s)
