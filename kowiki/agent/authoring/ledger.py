"""Pair materialized records by exact keys before comparing explanations.

Study-local only. Never join by row position, use a held passage or blend
different projects, revisions or tables into a manufactured training record.
"""

from __future__ import annotations

import re
from collections import defaultdict

from ...ontology import text
from ...sources import column
from .session import encode

MAX_ROWS = 120
MAX_BYTES = 80000
VERSION = "paired-records/1"


def _key(v):
    return str(v).strip() if type(v) in (int, str) else ""


def _group(s, ref):
    project = s.manifest.get("groups", {})
    if not project:
        return ("", "", "")
    entry = project.get(ref, {})
    if not text(entry.get("case")):
        return None
    return (entry["case"], entry.get("edition") or "", entry.get("scope") or "")


def _text_cells(body):
    # An empty literal cell carries evidence. In particular, two tabs may
    # never move the next value under the previous column's name.
    match = re.search(r"\t|\u3000|  |[|｜]", body)
    if not match:
        return []
    separator = match.group()
    if separator in ("|", "｜"):
        text = body.strip(" ")
        if text.startswith(separator) and text.endswith(separator):
            text = text[1:-1]
        cells = re.split(r"[|｜]", text)
    else:
        cells = body.split(separator)
    return [v.strip() or None for v in cells]


def _documents(s, ref):
    """Use visible cells/passages only. Return one view per physical sheet or document."""
    prefix = ref + "/"
    if any(k.startswith(prefix) for k in s.manifest.get("hold", ())):
        return
    lines, grids = [], defaultdict(dict)
    for source, body in s.examples.items():
        if not source.startswith(prefix):
            continue
        where = source[len(prefix) :]
        m = re.fullmatch(r"(.+)!([A-Z]{1,3})([1-9][0-9]*)", where)
        if m:
            sheet, col, number = m.groups()
            grids[sheet][int(number), col] = body
        elif re.fullmatch(r"(?:line|paragraph):[1-9][0-9]*", where):
            cells = _text_cells(body)
            if 2 <= len(cells) <= 65:
                lines.append((source, cells))
    if lines:
        yield [], lines
    for sheet, values in grids.items():
        if max(n for n, _ in values) > MAX_ROWS + 1:
            continue
        header = [values.get((1, column(i))) for i in range(1, 66)]
        while header and not header[-1]:
            header.pop()
        if not header or not all(header) or len(header) != len(set(header)):
            continue
        if {c for _, c in values} - {column(i + 1) for i in range(len(header))}:
            continue
        yield (
            header,
            [
                (f"{prefix}{sheet}!{n}", [values.get((n, column(i + 1))) for i in range(len(header))])
                for n in sorted({n for n, _ in values} - {1})
            ],
        )


def _join(headers, rows, target_header, targets):
    # Text records must lead with the identity. An explicit table may
    # carry its identity elsewhere. Require complete, unambiguous coverage.
    if not 3 <= len(rows) <= len(targets) <= MAX_ROWS:
        return
    if target_header and len(rows) != len(targets):
        return
    for j in range(len(target_header) or 1):
        hits = defaultdict(list)
        for source, cells in targets:
            hits[_key(cells[j])].append((source, cells))
        for i, name in enumerate(headers):
            keys = [_key(row[i]) for row in rows]
            if not all(keys) or len(set(keys)) != len(keys) or any(len(hits[x]) != 1 for x in keys):
                continue
            if target_header and name != target_header[j]:
                continue
            # Unlabelled text may have headings. Refuse unmatched peers
            # with the same shape instead of silently dropping an exception.
            widths = {len(hits[x][0][1]) for x in keys}
            if len(widths) != 1:
                continue
            width = widths.pop()
            if any(k not in keys and len(t) >= width for k, group in hits.items() for _, t in group):
                continue
            aligned = [hits[x][0] for x in keys]
            # A quantity can be unique by accident. Never prefer such a key
            # to conflicting evidence carried by another shared column.
            shared = [
                (p, target_header.index(h)) for p, h in enumerate(headers) if h in target_header and p != i
            ]
            if any(
                x[p] is not None and y[q] is not None and str(x[p]).strip() != str(y[q]).strip()
                for x, (_, y) in zip(rows, aligned, strict=True)
                for p, q in shared
            ):
                continue
            yield i, j, keys, aligned


def collect(s):
    """Conservative bounded route. Ambiguity leaves the ordinary learning path intact."""
    if not s.inputs or s.manifest.get("collection") or s.manifest.get("batch"):
        return None
    ins = {m["ref"] for m in s.manifest["files"] if m["role"] == "input"}
    outs = [m["ref"] for m in s.manifest["files"] if m["role"] == "history"]
    if not outs or not ins or len(ins) > 24 or len(outs) > 24 or set(s.inputs.opened) != ins:
        return None
    if not s.manifest.get("groups") and (len(ins) != 1 or len(outs) != 1):
        return None
    if any(_group(s, ref) is None for ref in (*ins, *outs)):
        return None
    profiles = {}
    for key, data in s.inputs.profile.items():
        ref = data["ref"]
        if ref in profiles:
            return None
        profiles[ref] = key
    if set(profiles) != ins or len({_group(s, ref) for ref in ins}) != len(ins):
        return None
    if sum(max(0, len(r) - 1) for r in s.inputs.tables.values()) > MAX_ROWS:
        return None
    panel = {"links": [], "rows": []}
    assigned = set()
    for ref, key in sorted(profiles.items()):
        headers, *rows = s.inputs.tables[key]
        if not (
            3 <= len(rows)
            and 2 <= len(headers) <= 64
            and all(text(x) for x in headers)
            and len(headers) == len(set(headers))
            and all(len(r) == len(headers) for r in rows)
        ):
            return None
        if any(len(str(x)) > 500 for row in rows for x in row):
            return None
        candidates = []
        for other in outs:
            if _group(s, ref) != _group(s, other):
                continue
            for out_fields, records in _documents(s, other):
                for match in _join(headers, rows, out_fields, records):
                    candidates.append((other, out_fields, match))
        if len(candidates) != 1:
            return None
        other, out_fields, (i, j, keys, aligned) = candidates[0]
        assigned.add(other)
        shape = {
            "key": headers[i],
            "inputs": headers[:i] + headers[i + 1 :],
            "outputs": out_fields[:j] + out_fields[j + 1 :],
        }
        if panel.setdefault("shape", shape) != shape:
            return None
        for n, (row, (source, target)) in enumerate(zip(rows, aligned, strict=True), 2):
            panel["links"].append(
                {
                    "ref": ref,
                    "sheet": s.inputs.profile[key]["sheet"],
                    "line": n,
                    "source": source,
                    "identity": keys[n - 2],
                }
            )
            panel["rows"].append({"x": row[:i] + row[i + 1 :], "y": target[:j] + target[j + 1 :]})
    if set(outs) != assigned or len(encode(panel).encode()) > MAX_BYTES:
        return None
    return panel
