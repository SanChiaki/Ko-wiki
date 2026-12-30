"""Materialize approved text sources as an independently readable Markdown Wiki."""

from __future__ import annotations

from ..ontology import require
from ..registry import digest
from . import compilation, home, infer, lint
from .core import KB
from .search import search


def publish(root, sources):
    """Build a new immutable edition in staging. Never write to a live knowledge base."""
    home.init(root)
    records = []
    for doc in sources:
        key, title = doc["id"], compilation.clean(doc["name"])
        body = [
            "# " + title, "版本　" + compilation.clean(doc["edition"]),
            "适用范围　" + compilation.clean(doc["scope"]), "原件摘要　" + doc["sha"],
        ]
        notes = doc.get("notes", [])
        for n, block in enumerate(notes, 1):
            body.extend(compilation._block_lines(n, {**block, "reason": "经维护者核对的规范摘录"}))
        body.append("## 原文")
        body.extend(compilation.clean(p["location"] + "　" + p["text"]) for p in doc["passages"])
        compilation._page(root / "wiki" / (key + ".md"), {
            "id": key, "title": title, "domain": ["general"], "type": "source",
            "credibility": "medium", "verdict": "full",
            "summary": compilation.clean(notes[0]["summary"] if notes else doc["scope"]),
        }, "\n\n".join(body))
        records.append({"id": key, "name": doc["name"]})
    compilation._overview(root, compilation._checked(root), records, [])
    with (root / "log.md").open("a", encoding="utf-8") as log:
        log.write(f"\n- ingest · 核对 {len(records)} 份规范及原文位置\n")
    knowledge = compilation._checked(root)
    infer.write(knowledge, infer.infer(knowledge))
    lint.write_index(knowledge)
    return {key: digest(note.path.read_bytes()) for key, note in knowledge.notes.items()}


def verify(root, pages, keys):
    files = {}
    for key in keys:
        path = root / "wiki" / (key + ".md")
        require(key in pages and path.is_file() and not path.is_symlink()
                and digest(path.read_bytes()) == pages[key], "知识页与获准版本不符")
        files[key] = path
    return files


def _quote(doc, location, text, start):
    require(type(start) is int and 0 <= start < len(text), "引用位置不符")
    return {
        "page": doc["id"], "name": doc["name"], "edition": doc["edition"], "scope": doc["scope"],
        "location": location, "offset": start, "quote": text[start:start+760],
        "partial": bool(start or len(text) > 760 or len(doc["passages"]) > 1),
    }


def reopen(root, pages, permitted, anchors):
    """Resolve the stored position, including after the search index or ranking changes."""
    verify(root, pages, {a["page"] for a in anchors if a["page"] in permitted})
    hits = []
    for anchor in anchors:
        doc = permitted.get(anchor["page"])
        if not doc:
            continue
        row = next((p for p in doc["passages"] if p["location"] == anchor["location"]), None)
        require(row, "原文位置不存在")
        hits.append(_quote(doc, row["location"], row["text"], anchor["offset"]))
    return hits


class _AuthorizedWiki(KB):
    """Use normal Wiki search, restricted to the publisher's verified list of readable pages."""

    def __init__(self, root, pages, readable):
        self._files = verify(root, pages, readable)
        super().__init__(root)
        require(not self.problems and self.notes.keys() == readable.keys(), "知识页与获准版本不符")

    def note_files(self):
        return self._files.values()


def _matches(doc, terms):
    """Exclude generated headings, hashes and boilerplate. Every hit needs an original location."""
    def found(value):
        text = value.lower()
        return {term for term in terms if term in text}

    covered = found(" ".join(doc[k] for k in ("name", "edition", "scope")))
    anchors, originals = {}, {p["location"]: p["text"] for p in doc["passages"]}

    def add(location, pos, matched, *, direct):
        text = originals[location]
        start = min(max(0, pos - 180), max(0, len(text) - 760))
        window = text[start:start+760]
        words = matched | found(window)
        covered.update(words)
        rank = (len(words), direct)
        key = (location, start)
        if rank > anchors.get(key, (0, False)):
            anchors[key] = rank

    for location, text in originals.items():
        line = text.lower()
        positions = sorted({pos for term in terms if (pos := line.find(term)) >= 0})
        end = 0
        for pos in positions:
            if pos >= end:
                add(location, pos, set(), direct=True)
                end = max(pos - 180, 0) + 760
    for note in doc.get("notes", []):
        for point in note["evidence"]:
            # A finding is only a search lead. The model receives the underlying original.
            if matched := found(point["finding"]):
                location, pos = point["source"].partition("/")[2], point["offset"]
                require(originals[location].startswith(point["quote"], pos), "阅读记录与原文位置不符")
                add(location, pos, matched, direct=False)
    if not terms <= covered:
        return []
    hits = []
    for location, start in sorted(anchors, key=anchors.get, reverse=True)[:5]:
        hits.append(_quote(doc, location, originals[location], start))
    return hits


def lookup(root, pages, permitted, query):
    """Rank only visible pages. Prefer a good passage per source before showing additional matches."""
    wiki = _AuthorizedWiki(root, pages, permitted)
    terms = set(query.lower().split())
    first, extra = [], []
    for match in search(wiki, query, limit=len(permitted)):
        hits = _matches(permitted[match["id"]], terms)
        if hits:
            first.append(hits[0])
            extra.extend(hits[1:])
        if len(first) == 5:
            break
    return (first + extra)[:5]
