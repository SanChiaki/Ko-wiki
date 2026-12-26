"""Non-reversible comparison keys for keeping reference material out of live input."""

import re
import unicodedata

from ..sources import fingerprint, tables


def normal(scope):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", str(scope))).casefold()


def _grid_signature(rows):
    """Compare a whole native table, preserving multiplicity and lexical identifiers."""
    if len(rows) < 2:
        return None

    def cell(value):
        if value is None:
            return ""
        if type(value) is float and value.is_integer():
            return str(int(value))
        return unicodedata.normalize("NFKC", str(value)).strip()

    headers = [cell(h) for h in rows[0]]
    # Unambiguous column names can follow a reordered table. Otherwise retain positions.
    named = (
        all(headers)
        and len(set(headers)) == len(headers)
        and all(len(r) <= len(headers) for r in rows)
    )
    records = []
    for row in rows[1:]:
        values = [
            (headers[i] if named else i, v)
            for i, raw in enumerate(row)
            if (v := cell(raw))
        ]
        if values:
            records.append(fingerprint(sorted(values)))
    if not records:
        return None
    return fingerprint([sorted(headers) if named else headers, sorted(records)])


def input_signature(data):
    """Compatibility digest plus content-only digests. No text, file names or answers are stored."""
    if not isinstance(data, dict):
        return {"content": fingerprint(data), "equivalents": []}
    if "image" in data:
        # The decoder already supplies the original byte digest for a standalone picture.
        return {"content": fingerprint(["visual", data["image"]]), "equivalents": []}
    # Legacy PPTX snapshots contained only slide text. Keep this digest layout-independent.
    original = ({"slides": data["slides"]} if "slides" in data else
                {"pages": data["pages"]} if "pages" in data else data)
    forms = []
    for kind in ("slides", "paragraphs", "pages", "lines"):
        if kind in data:
            words = normal("".join(data[kind]))
            if words:
                forms.append(fingerprint(["text", words]))
    # Compare the entire non-empty set, not one shared lookup table or a common heading.
    grids = [key for rows in tables(data).values() if (key := _grid_signature(rows))]
    if grids:
        forms.append(fingerprint(["grids", sorted(grids)]))
    return {"content": fingerprint(original), "equivalents": forms}


def equivalent(left, right):
    """Use with stored documents or fresh signatures. No inference from a single cell."""
    return (
        bool(left.get("sha") and left["sha"] == right.get("sha"))
        or bool(left.get("content") and left["content"] == right.get("content"))
        or bool(
            set(left.get("equivalents", ())).intersection(right.get("equivalents", ()))
        )
    )
