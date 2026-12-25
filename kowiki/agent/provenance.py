"""Stable source labels, separate from document purpose, access and verification."""

from __future__ import annotations

TAGS = ("产品文档", "历史方案", "一线输入")
# Legacy records have a purpose but no explicit provenance. Do not guess from a
# filename, file format or evidence text. Unclear sources remain unclassified.
PURPOSES = {
    "product": TAGS[0], "guide": TAGS[0], "standard": TAGS[0],
    "package": TAGS[1], "pastOut": TAGS[1],
    "pastIn": TAGS[2], "trial": TAGS[2], "blind": TAGS[2],
}


def tag(document):
    if not document:
        return ""
    role = {"input": TAGS[2], "history": TAGS[1]}.get(document.get("role"), "")
    value = document.get("sourceTag", PURPOSES.get(document.get("use"), role))
    return value if value in TAGS else ""


def evidence_tag(proof, tags, *, project=False):
    """Separate the namespaces of learning references and this run's input files."""
    ref = proof.get("ref")
    if project and proof.get("sha") in tags:
        return tags[proof["sha"]]
    if ref and ref in tags:
        return tags[ref]
    if project and ref and proof.get("location") and proof.get("sha"):
        return TAGS[2]
    return ""


def bound_inputs(inputs, facts):
    """Resolve runtime aliases by their content in this run, never by a training alias."""
    files = {doc["sha"]: doc for doc in inputs}
    return {
        ev["ref"]: files[ev["sha"]]
        for row in facts.values() for ev in row.get("evidence", [])
        if ev.get("ref") and ev.get("sha") in files
    }
