"""Which record a figure belongs to once the headings around it changed.

A table cell keeps its evidence only while the column and row headings still name the same thing.
The workbench draft and a returned file use the same rules through `figures.headed`.
"""

from __future__ import annotations

import re
import unicodedata


def norm(text):
    return "".join(unicodedata.normalize("NFKC", str(text)).split())


def counters(cells):
    """Cells that only number the rows, such as 1, 2, 3 under 序号. Their digits are nobody's figure."""
    columns, result = {}, set()
    for (r, c), text in sorted(cells.items()):
        columns.setdefault(c, []).append((r, norm(text)))
    for c, rows in columns.items():
        found = [(r, int(m[1])) for r, text in rows if (m := re.fullmatch(r"[(]?(\d{1,3})[.、)]?", text))]
        named = re.fullmatch(r"(?:序号|编号|项次|序|#|no\.?)", rows[0][1], re.I)
        if named or c == 0 and len(found) > 1 and [n for _, n in found] == list(range(1, len(found) + 1)):
            result |= {(r, c) for r, _ in found}
    return result


# Columns that describe a row. Their digits are never the quantity its name announces.
_NOTES = re.compile("编号|型号|规格|日期|时间|版本|序号|页码|电话|图号|位置|批次|工期|备注")


def notes(text):
    return bool(_NOTES.search(text))


def reading(roles):
    """Read the row first, then the column from its outer heading inwards."""
    return sorted(roles, key=lambda k: (k[0] == "column", -k[1] if k[0] == "column" else k[1]))


def named_by(cells, numeric):
    """The heading cells of every figure, by role: the texts above it and the texts that open its row."""
    rows, cols = {r for r, _ in numeric}, {c for _, c in numeric}

    def said(r, c):
        return bool(re.search(r"\w", cells.get((r, c), "")))

    def run(path):
        """The nearest heading and those directly behind it. Figures in between are skipped."""
        found = []
        for at, mixed in path:
            if mixed and found:
                break
            if not mixed and said(*at):
                found.append(at)
        return found

    result = {}
    for r, c in numeric:
        above = run(((i, c), i in rows) for i in range(r - 1, -1, -1))
        found = {("column", n): at for n, at in enumerate(above)}
        if above:
            for k in range(c):
                if k in cols:
                    break
                if said(r, k):
                    found["row", k] = (r, k)
        else:
            # Pairs of name and figure without a heading row.
            found = {("beside", n): at for n, at in enumerate(run(((r, k), k in cols) for k in range(c - 1, -1, -1)))}
        result[r, c] = found
    return result


def check(cells, numeric, after):
    """Compare what named each figure with what names it now.

    `cells` maps every issued position to the wording the Agent left there, `numeric` holds the positions
    of figures. `after` gives the wording there now, or None once its row or column is gone. Positions
    whose headings are intact are left out. The others name the position whose record the reader now
    sees, or say what changed.
    """
    def said(text):
        return " ".join(text.split())

    heads = named_by(cells, numeric)
    before = {at: {k: norm(cells[h]) for k, h in rows.items()} for at, rows in heads.items()}
    result = {}
    for at, rows in heads.items():
        now = {k: None if after(h) is None else norm(after(h)) for k, h in rows.items()}
        if now == before[at]:
            continue
        left = {k: v for k, v in now.items() if v is not None}
        match = [z for z in numeric if before[z].keys() == now.keys() and all(before[z][k] == v for k, v in left.items())]
        if match == [at]:
            continue  # The remaining headings still single it out.
        label = " · ".join(said(after(rows[k])) for k in reading(left) if left[k])
        if len(match) == 1:
            result[at] = {"owner": match[0], "label": label}
            continue
        changed = "、".join(
            f"“{said(cells[rows[k]])}”" + ("被删除" if v is None else f"改成了“{said(after(rows[k]))}”" if v else "被清空")
            for k, v in now.items() if v != before[at][k])
        result[at] = {"why": f"表头或行名{changed}", "label": label}
    return result
