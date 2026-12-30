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


# A heading that measures something else about the same thing: 新增费用, 新增占比.
_MEASURE = re.compile("价|费|额|率|占比|比例|天数|长度|重量|面积|人数")
_TOTAL = re.compile("合计|小计|总计|共计|总数|累计|全部|平均")
_COMMON = re.compile("(?:总|总体)?(?:数量|数目|单位|名称|项目|内容|指标|数值|数据|结果|其中|分别|以及|约为|大约|至少|至多|最多|不少于|不超过)(?:为|是|约|有)?")


def notes(text):
    return bool(_NOTES.search(text))


def subject(text):
    """A heading without its remark: A站 for A站（主）."""
    text = norm(text)
    return re.sub(r"[(\[][^()\[\]]*[)\]]", "", text) or text


def unit(text):
    """The unit a heading gives for the figures below it: 根 in 新增（根） and 新增/根."""
    m = re.search(r"(?:[(\[](?:单位:?)?|/|单位:)([^\W\d_]{1,4})[)\]]?$", norm(text))
    return m[1] if m else ""


def common(text):
    """Words that stand in front of any figure and name none."""
    return bool(_COMMON.fullmatch(text) or _TOTAL.fullmatch(text))


def sites(tables, scopes):
    """Tells whether a heading names a site or a total that no record is about.

    `tables` are the issued ones by position and `scopes` the sites of the records. Whatever stands in the
    same column as a known site, or ends like one, is taken for another site.
    """
    corners = {norm(cells[0, c]) for cells in tables for (r, c), text in cells.items()
               if r and (0, c) in cells and norm(text) in scopes} - {""}
    ends = {s[-1] for s in scopes if s}

    def other(text, corner=""):
        text = subject(text)
        if not text or common(text) and not _TOTAL.search(text) or re.match("[本该此]", text):
            return False
        return bool(_TOTAL.search(text)) or text[-1] in ends or norm(corner) in corners
    return other


def spelled(own, names, scopes, other):
    """The records a cell repeats by name although no issued table has these headings: {name: records}.

    `own` holds its headings, `names` the records by name, `scopes` the site of each record and `other`
    comes from `sites`. 新增（根）, 新增数量 and A站新增 all say 新增. 新增费用 does not, nor does 新增 of
    another site. When the site stays open the cell still counts, so that somebody gives a reason.
    """
    own, found = [h for h in own if h], {}
    for h in own:
        rest, said = [y for y in own if y != h], [n for n in names if n in h]
        for name in said:
            left = h.replace(name, "")
            if any(name != n and name in n for n in said) or _MEASURE.search(left) or notes(left) or any(map(_MEASURE.search, rest)):
                continue  # B站新增 is not also 新增.
            here = [k for k in names[name] if scopes[k] and any(scopes[k] in y for y in (left, *rest))]
            if here or not any(map(other, (left, *rest))):
                found[name] = here or names[name]
    for a, b in ((a, b) for a in map(subject, own) for b in map(subject, own) if a != b):
        found.update({n: names[n] for n in names if n in a + b and n not in a and n not in b})
    return {n: keys for n, keys in found.items() if not any(n != m and n in m for m in found)}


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
