"""Compare two sets of original manuals from files. No draft, workspace or model is needed."""

from __future__ import annotations

from collections import Counter
from pathlib import Path

from ..agent.authoring import library
from ..ontology import require
from ..source_catalog import Attachment
from ..wiki import revision


def _read(paths, edition):
    docs = {}
    for path in map(Path, paths):
        require(path.is_file() and not path.is_symlink(), f"未找到规范原件 {path.name}")
        doc = library.source(Attachment.from_path(path.name, path), edition=edition, scope="未注明")
        docs[doc["id"]] = doc
    return list(docs.values())


def compare(before, after):
    """Every sentence of both editions is either equal, renumbered or listed as a change."""
    result = revision.compare(_read(before, "旧版"), _read(after, "新版"))
    changes = [{k: row[k] for k in ("key", "kind", "before", "after")} for row in result.changes]
    return {"engine": "ko-edition-diff/1", "documents": result.documents(), "changes": changes,
            "renumbered": result.renumbered, "businessAccepted": False,
            "summary": {**{k: 0 for k in ("changed", "removed", "added", "moved")},
                        **Counter(row["kind"] for row in changes), "renumbered": len(result.renumbered)},
            "scope": "只对照文字。没有判断变化是否影响业务，也没有修改任何 Agent。"}
