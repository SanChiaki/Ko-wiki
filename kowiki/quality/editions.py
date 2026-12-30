"""Compare two sets of original manuals from files. No draft, workspace or model is needed."""

from __future__ import annotations

import re
from collections import Counter
from difflib import SequenceMatcher
from io import BytesIO
from itertools import zip_longest
from pathlib import Path
from zipfile import ZipFile

from lxml import etree

from ..agent.authoring import figures, library
from ..ontology import require
from ..registry import digest
from ..source_catalog import Attachment
from ..source_documents import R, W, _xml
from ..sources import read_document
from ..wiki import revision

NOTES = {"footnoteReference": "footnotes", "endnoteReference": "endnotes", "commentReference": "comments"}
NAMES = {"footnoteReference": "脚注", "endnoteReference": "尾注", "commentReference": "批注"}
COUNTED = re.compile(r"\s*(?:PAGE|NUMPAGES|SECTIONPAGES)\b")


def _on(node):
    return node is not None and node.get(W + "val") not in ("0", "false", "off")


def _words(root):
    """Visible words of a header or note, without a page number that Word counts itself."""
    words, fields = [], []
    for node in root.iter("*"):
        if node.tag == W + "fldChar":
            if (kind := node.get(W + "fldCharType")) == "begin":
                fields.append("")
            elif kind == "end" and fields:
                fields.pop()
        elif node.tag == W + "instrText" and fields:
            fields[-1] += node.text or ""
        elif node.tag == W + "p":
            words.append(" ")
        elif etree.QName(node).localname == "t" and not any(map(COUNTED.match, fields)):
            simple = next(node.iterancestors(W + "fldSimple"), None)
            if simple is None or not COUNTED.match(simple.get(W + "instr", "")):
                words.append(node.text or "")
    return " ".join("".join(words).split())


def _sections(z, root, paragraphs):
    """Headers and footers where they take effect. Each one can limit the clauses of its own section."""
    known, settings = {}, "word/settings.xml"
    even = settings in z.namelist() and _on(_xml(z, settings).find(W + "evenAndOddHeaders"))

    def shown(path):
        if path not in known:
            part = _xml(z, path)
            pictures = figures._links(z, path, "image")
            known[path] = (_words(part), *(digest(z.read(pictures[v])) for n in part.iter("*")
                                           for v in n.attrib.values() if v in pictures))
        return known[path]

    links = {**figures._links(z, "word/document.xml", "header"), **figures._links(z, "word/document.xml", "footer")}
    order, active, last, start = {p: n for n, p in enumerate(paragraphs)}, {}, (), 0
    for section in root.iter(W + "sectPr"):
        if section.getparent().tag == W + "sectPrChange":
            continue
        for ref in section.iterchildren(W + "headerReference", W + "footerReference"):
            if ref.get(R + "id") in links:
                active[etree.QName(ref).localname, ref.get(W + "type", "default")] = shown(links[ref.get(R + "id")])
        uses = {"default", *(["even"] if even else []), *(["first"] if _on(section.find(W + "titlePg")) else [])}
        now = tuple((key, active[key]) for key in sorted(active) if key[1] in uses and any(active[key]))
        if now != last:
            # The same header may run on over a section break. Only a change of it has a place in the text.
            yield start, ("页眉页脚", " / ".join(filter(None, (words for _, (words, *_) in now))), now)
        last = now
        owner = next(section.iterancestors(W + "p"), None)
        start = len(paragraphs) if owner is None else order[owner] + 1


def _beside(item):
    """What the text comparison cannot see, in order: the identity of each entry and its words for a reader.

    The same drawings, notes or headers in other places apply to other clauses, so a plain count is not enough.
    A page or graphic without its own bytes stands for the file.
    """
    ext = Path(item.name).suffix.lower()
    if ext not in figures.SUPPORTED:
        return []
    raw = item.read()
    rows = figures.inventory(raw, ext, read_document(item, ext))
    if ext != ".docx":
        return [(item.sha, "图片")] if rows else []
    with ZipFile(BytesIO(raw)) as z:
        root = _xml(z, "word/document.xml")
        paragraphs = list(root.iter(W + "p"))
        texts = ["".join(n.text or "" for n in p.iter(W + "t")).strip() for p in paragraphs]

        def near(n, step=-1):
            """The paragraph itself, or the closest one with words before it."""
            while 0 <= n < len(texts) and not texts[n]:
                n += step
            return texts[n] if 0 <= n < len(texts) else ""

        found = [(int(row["where"].partition(":")[2]) - 1, ("图片", "", (digest(z.read(row["part"])), *row["clip"])
                  if "part" in row else item.sha)) for row in rows]
        notes = {}
        for kind, name in NOTES.items():
            if (path := f"word/{name}.xml") in z.namelist():
                notes[kind] = {note.get(W + "id"): _words(note) for note in _xml(z, path)}
        for n, p in enumerate(paragraphs):
            for node in p.iter("*"):
                if next(node.iterancestors(W + "p"), None) is not p:
                    continue
                name = etree.QName(node).localname
                if name in NOTES:
                    found.append((n, (NAMES[name], notes.get(name, {}).get(node.get(W + "id"), ""), "")))
                elif name == "oMath":
                    found.append((n, ("公式", "".join(node.itertext()), "")))
                elif node.tag == W + "sym":
                    found.append((n, ("符号", "", (node.get(W + "font"), node.get(W + "char")))))

        def shown(kind, words, place, form):
            return kind + (form.format(place[:40]) if place else "") + (f"：{words}" if words else "")

        placed = [((*entry, near(n)), shown(*entry[:2], near(n), "，位于“{}”"))
                  for n, entry in sorted(found, key=lambda v: v[0])]
        # A header starts with a section, so the clauses on both sides of that start belong to its place.
        return placed + [((*entry, *((near(n - 1), near(n, 1)) if n else ())), shown(*entry[:2], near(n, 1), "，从“{}”起"))
                         for n, entry in _sections(z, root, paragraphs)]


def beside_changes(before, after):
    """Changed drawings, notes and headers, or files with drawings that cannot be compared by their bytes."""
    if before.sha == after.sha:
        return []
    old, new = _beside(before), _beside(after)
    rows = []
    for op, a, b, c, d in SequenceMatcher(None, [k for k, _ in old], [k for k, _ in new], autojunk=False).get_opcodes():
        if op != "equal":
            rows.extend({"before": x, "after": y} for (_, x), (_, y) in zip_longest(old[a:b], new[c:d], fillvalue=("", "")))
    return rows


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
    beside = {after[b].name: parts for a, b in result.pairs.items() if (parts := beside_changes(before[a], after[b]))}
    changes = [{k: row[k] for k in ("key", "kind", "before", "after")} for row in result.changes]
    return {"engine": "ko-edition-diff/1", "documents": result.documents(), "changes": changes,
            "renumbered": result.renumbered, "figures": list(beside), "beside": beside, "businessAccepted": False,
            "summary": {**{k: 0 for k in ("changed", "number", "removed", "added", "moved")},
                        **Counter(row["kind"] for row in changes), "renumbered": len(result.renumbered),
                        "figures": len(beside)},
            "scope": "只逐句对照正文。图片、脚注、页眉页脚或备注有变化，以及无法比对的文件列在 figures，位置和内容见 beside，要打开原件核对。renumbered 是只改了条号的句子，也要确认变的不是数量。没有判断变化是否影响业务，也没有修改任何 Agent。"}
