"""Reversible projections of native tables. No inferred types or joins across input files."""

from __future__ import annotations

from collections import Counter, defaultdict

from .ontology import require, text


def _bands(pieces):
    """Stack pages only with the same title and complete header vector, including blank columns."""
    groups = defaultdict(list)
    for page, title, location, rows in pieces:
        groups[title, tuple(rows[0])].append((page, location, rows))
    for (title, header), pages in groups.items():
        ambiguous = not title or len({p for p, _, _ in pages}) < len(pages)
        batches = ([p] for p in pages) if ambiguous else (pages,)
        for batch in batches:
            body, addresses = [], [[batch[0][1], 1]]
            for _, location, rows in batch:
                body.extend(rows[1:])
                addresses.extend([location, i] for i in range(2, len(rows) + 1))
            yield {
                "title": title,
                "page": batch[0][0],
                "lastPage": batch[-1][0],
                "name": title or f"第 {batch[0][0]} 页",
                "header": header,
                "body": body,
                "addresses": addresses,
                "pages": len(batch),
                "ambiguous": ambiguous,
            }


def _parallel(bands):
    """Parallel bands must have identical, non-null, unique keys. Never zip by row order."""
    by_key, singles = defaultdict(list), []
    for band in bands:
        keys = [r[0] for r in band["body"]]
        label = band["header"][0]
        if (
            band["ambiguous"]
            or not text(label)
            or len(keys) != len(set(keys))
            or not all(text(k) for k in keys)
        ):
            singles.append(band)
        else:
            by_key[band["title"], label].append(band)
    for band in singles:
        yield [band], 0
    for parts in by_key.values():
        if len(parts) == 1:
            yield parts, 0
            continue
        prefix = 0
        for column in zip(*(part["header"] for part in parts)):
            if not text(column[0]) or len(set(column)) != 1:
                break
            prefix += 1
        # If a repeated column conflicts, or a group has missing keys, keep every band separate.
        head = parts[0]
        keys = {row[0]: row[:prefix] for row in head["body"]}
        labels = Counter(h for part in parts for h in set(part["header"][prefix:]) if h)
        if (
            any(n > 1 for n in labels.values())
            or any(len(part["header"]) <= prefix for part in parts)
            or sum(len(part["header"]) - prefix for part in parts) + prefix > 1600
            or any({r[0]: r[:prefix] for r in p["body"]} != keys for p in parts[1:])
        ):
            for part in parts:
                yield [part], 0
            continue
        yield parts, prefix


def assemble(pieces):
    """Origins store a vector of page/row addresses per band, not a copy per cell."""
    grids, origins = {}, {}
    blocks = sorted(_parallel(_bands(pieces)), key=lambda x: x[0][0]["page"])
    for parts, prefix in blocks:
        head = parts[0]
        base = " ".join(head["name"].splitlines())[:110]
        name = base
        n = 1
        while name in grids:
            n += 1
            name = f"{base} ({n})"
        grid = [list(head["header"]), *head["body"]]
        if len(parts) > 1:
            grid = [list(row) for row in grid]
        origin = []
        for i, part in enumerate(parts):
            skip = prefix if i else 0
            locations = part["addresses"]
            if i:
                by_key = {r[0]: n for n, r in enumerate(part["body"], 1)}
                order = [by_key[r[0]] for r in head["body"]]
                locations = [locations[0], *(locations[n] for n in order)]
                grid[0].extend(part["header"][skip:])
                for row, n in zip(grid[1:], order, strict=True):
                    row.extend(part["body"][n - 1][skip:])
            origin.append(
                {
                    "rows": locations,
                    "pages": part["pages"],
                    "first": part["addresses"][0][0],
                    "last": part["addresses"][-1][0],
                    "lastPage": part["lastPage"],
                    "skip": skip,
                    "through": len(grid[0]),
                }
            )
        grids[name], origins[name] = grid, origin
    return {"grids": grids, "origins": origins}


def native_location(data, name, row, col):
    """Map 1-based virtual row/column to a physical native table cell."""
    last = 0
    for part in data["origins"][name]:
        if col <= part["through"]:
            require(1 <= row <= len(part["rows"]) and col >= 1, "原生表格行列越界")
            location, n = part["rows"][row - 1]
            return f"{location}/R{n}C{col - last + part['skip']}"
        last = part["through"]
    raise ValueError("原生表格列越界")
