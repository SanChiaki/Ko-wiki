"""Compare two sets of original manuals from files. No draft, workspace or model is needed."""

from __future__ import annotations

import re
from collections import Counter
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from ..agent.authoring import figures, library
from ..ontology import require
from ..registry import digest
from ..source_catalog import Attachment
from ..source_documents import _xml
from ..sources import read_document
from ..wiki import revision

ASIDE = re.compile(r"word/(?:(?:foot|end)notes|(?:header|footer)\d*|comments)|ppt/notesSlides/notesSlide\d+|xl/comments\d*")


def _asides(z):
    """Notes and running headers, which the text reader leaves out. They can carry a limit of their own."""
    for name in z.namelist():
        if name.endswith(".xml") and ASIDE.fullmatch(name[:-4]):
            if words := "".join(_xml(z, name).itertext()).strip():
                yield words


def _pictures(item):
    """What the text comparison cannot see. A page or graphic without its own bytes stands for the file."""
    ext = Path(item.name).suffix.lower()
    if ext not in figures.SUPPORTED:
        return Counter()
    raw = item.read()
    rows = figures.inventory(raw, ext, read_document(item, ext))
    if ext not in (".docx", ".pptx", ".xlsx"):
        return Counter({item.sha: 1} if rows else {})
    with ZipFile(BytesIO(raw)) as z:
        seen = Counter((digest(z.read(row["part"])), *row["clip"]) if "part" in row else item.sha for row in rows)
        return seen + Counter(_asides(z))


def pictures_differ(before, after):
    """True when a figure or a note changed, or when two files with figures cannot be compared by their bytes."""
    return before.sha != after.sha and _pictures(before) != _pictures(after)


def _read(paths, edition):
    docs, files = {}, {}
    for path in map(Path, paths):
        require(path.is_file() and not path.is_symlink(), f"未找到规范原件 {path.name}")
        item = Attachment.from_path(path.name, path)
        doc = library.source(item, edition=edition, scope="未注明")
        docs[doc["id"]], files[doc["id"]] = doc, item
    return list(docs.values()), files


def compare(before, after):
    """Every sentence of both editions is either equal, provably renumbered or listed as a change."""
    (old, before), (new, after) = _read(before, "旧版"), _read(after, "新版")
    result = revision.compare(old, new)
    pictures = [after[b].name for a, b in result.pairs.items() if pictures_differ(before[a], after[b])]
    changes = [{k: row[k] for k in ("key", "kind", "before", "after")} for row in result.changes]
    return {"engine": "ko-edition-diff/1", "documents": result.documents(), "changes": changes,
            "renumbered": result.renumbered, "figures": pictures, "businessAccepted": False,
            "summary": {**{k: 0 for k in ("changed", "number", "removed", "added", "moved")},
                        **Counter(row["kind"] for row in changes), "renumbered": len(result.renumbered),
                        "figures": len(pictures)},
            "scope": "只逐句对照正文。图片、脚注、页眉页脚或备注有变化，以及无法比对的文件列在 figures，要打开原件核对。没有判断变化是否影响业务，也没有修改任何 Agent。"}
