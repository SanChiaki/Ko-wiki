"""Extract page-local, review-only assertions. Neither the PDF nor a model can approve a fact."""

from __future__ import annotations

import re
from collections import Counter

from ...ontology import require
from ...sources import fingerprint
from .. import attributes
from ..artifacts.scene import short
from ..catalog import CONFIGURED, VERSIONED, Catalog, FORMAT, normalize, release_parts

PROMPT = """若本段是产品手册，在原有结果中增加 specs 数组，其他情况用空数组。每项只提一个属性，最多100项。
优先逐项查找 specificationFields 所列属性。名称、类型和单位是查找提示，不能作为证据。所有字段须用原文，
数值和单位分开，用字符串，缺单位或连续适用条件可填空字符串。禁止从型号、版本或模式名中的数字推算。
keys 用设备自身标识及原值（含区分变体的版次）。正文或表题明确点名单款产品时可用“型号”作为键名。
配套系统版本、模式等是适用条件，不是设备标识。不能从文件名、页眉、另一段、续表前页或配件推定主机规格。
每项只用下面两种格式之一。示例均为虚构，不要照抄。

一、数值表。先逐个核对 specificationTables 里列出的每张表，再核对正文。索引只用于导航，证据必须来自同一 passage。
只要本段明确给出表题、表头和某一完整配置行，就提取该行。即使后续配置跨页，仍保留当前片段内有完整证据的行。
integer 或 number 要取对应数值列，按配置分别给出。property 必须是单个表头，不要拼接相邻列或只取备注。
同一型号的同一属性在不同配置下可以有多个值。使用同一个 property，逐行返回所有有依据的配置。
同表共用一个平台版本或其他合并单元格时，检查每条 lines，不能仅取第一行、最后一行或最大值。
输出前对照行号查漏。同一属性即使值相同也保留各自的行。不要把配置或倍率本身当作属性数值。
对于 specificationTables 中的表格，只返回 passage、line、property、value、unit 五个字段。
passage 和 line 为整数。从 lines 中直接复制包含目标数值的 line，确保 value 在同一个 text 里独立出现。
禁止用版本号所在行代替数值行，禁止填写 keys、basis、quote、caption 或 row。
型号由系统从唯一表题核实，配置和平台版本保留在连续引文中供人工确认。若同表包含多个设备变体或版次，跳过。
示例 {"passage":7,"line":16,"property":"Slots","value":"8","unit":""}
没有对应表题或行号的表格不可跨页引用。

二、正文、注释和无独立表题的键值。用 quote 连续抄录同一 passage 里的原文（最多900字），含型号和适用条件。
所有标识、属性、值、单位和条件必须能在引文中连续找到。保留原文大小写、标点和顺序，换行可写为空格。
每个具名接口分别以原名为 property，功能取完整短语为 value（最多100字），禁止翻译、另加描述或省略限制条件。
同一句中每个属性都须重复从型号开始的整句引文。禁止跳行、拼接不同型号或把多个属性合并。
{"passage":1,"quote":"For the MX-7, X1 is active and X2 is inactive.","keys":{"型号":"MX-7"},"property":"X2","value":"inactive","unit":"","basis":""}
basis 最多180字，过长或不连续时留空待复核。不确定的读图观察不要提取。不要把实例数值写入通用建议。
changes 与 specs 是独立的。changes 只写中文业务原则，不写设备代号、斜杠、配置代码、公式、字段路径或技术原文。
技术细节保留在 specs 和 reply 即可。没有需要修订的通用业务说明时返回 changes 空数组。"""

# Field names suggest identity only. Actual property definitions come from the approved ontology.
_KEYS = ("厂商", "厂家", "制造商", "供应商", "品牌", "产品型号", "设备型号", "型号", "物料号", "产品编号",
         "硬件版次", "硬件版本", "版本号", "版次", "版本", "频段", "区域", "Vendor", "Manufacturer", "Model",
         "SKU", "Part Number", "Revision", "Hardware Version", "Band")
_PRIMARY = {"型号", "产品型号", "设备型号", "物料号", "产品编号", "model", "sku", "part number"}
_KEY_SET = {x.casefold() for x in _KEYS}
_ID = re.compile(r"(?<![a-zA-Z0-9])(" + "|".join(map(re.escape, _KEYS)) +
                 r")\s*[:：=]\s*([^\s,，;；|。:：=]{1,100})", re.I)
_NUMBER = r"[+-]?\d{1,20}(?:\.\d{1,12})?"
_UNIT = r"[a-zA-Zµμ°℃％%Ω²³/一-龥]{1,12}"
_SCALAR = re.compile(rf"({_NUMBER})\s*({_UNIT})?")
_PAIR = re.compile(rf"([a-zA-Z一-龥][\w /-]{{0,45}}?)(?:\s*[:：=]\s*|\s+)({_NUMBER})\s*({_UNIT})")
_COLUMN = re.compile(r"(.+?)[(（\[]([^()（）\[\]]{1,18})[)）\]]")
_MAX = 2000
_BASIS_LIMIT = 180
_RANGE = r"\s*(?:[-–—~～至]|(?i:to)\b)\s*"
_NO_RANGE = r"(?!" + _RANGE + r"[+-]?\d)"


def _bounded(pattern):
    return r"(?<![A-Za-z0-9_+-])(?<!\d[.,])" + pattern + r"(?![A-Za-z0-9_-]|[.,]\d)"


def _standalone_number(pattern, region):
    for match in re.finditer(pattern, region):
        if not re.search(r"\d(?:\s*[a-zA-Zµμ°℃％%Ω²³/]{1,12})?" + _RANGE + "$", region[:match.start()]):
            return True
    return False


def _flat(text):
    return " ".join(text.split())


# Narrow table columns sometimes leave a final letter on its own line or wrap at a slash.
# Only use this to *locate* the quote. All facts and identifiers are checked on the original.
_WRAP = re.compile(r"(?<=[A-Za-z]{3})\n(?=[a-z](?:\n|$))|(?<=/)\n(?=[A-Za-z])")


def _excerpt(body, quote):
    """Recover the original page span, preserving the actual line breaks for review."""
    pattern = r"\s+".join(map(re.escape, quote.split()))
    pattern = re.compile(_bounded(pattern) + _NO_RANGE)
    match = pattern.search(body)
    if match:
        return short(match[0], 900)
    breaks = {m.start() for m in _WRAP.finditer(body)}
    require(breaks, "无法核对原页")
    positions = [i for i in range(len(body)) if i not in breaks]
    match = pattern.search("".join(body[i] for i in positions))
    require(match, "无法核对原页")
    return short(body[positions[match.start()]:positions[match.end()-1]+1], 900)


_MULTIPLIER = r"\s*[x×X]\s*\d\w*"
_ROW_NUMBER = re.compile(r"(?<![A-Za-z0-9_.+-])" + _NUMBER + r"(?!\d|[.,]\d|" + _MULTIPLIER + ")")
_TABLE_END = re.compile(
    r"\s*(?:(?:Table|Figure|表|图)\s*\d|(?:[l•●-]\s+)?(?:For\b|对于|针对|型号[：:\s]|Model[：:\s])"
    r"|(?:Notes?|Issue|Page|Copyright)\b\s*[:：©\d]|©|第 *\d+ *页)", re.I)


def _table_end(line, model):
    # A new subject or footer must not inherit the preceding caption's identity.
    prefix = re.match(r"[A-Za-z]+[-_]?", model)[0]
    other = re.match(r"\s*([A-Z]{2,}[-_]\d[\w-]*)\b", line)
    return (_TABLE_END.match(line) or re.fullmatch(r"\s*\d+\s*", line) or
            (other and other[1] != model) or
            any(token != model for token in re.findall(
                r"(?<![\w-])" + re.escape(prefix) + r"\d[\w-]*", line, re.I)))


def _table_parts(scope, prop):
    """Keep all lines for inspection, but never borrow a condition from a sibling row."""
    lines = scope.splitlines()
    rows = [i for i, line in enumerate(lines) if _ROW_NUMBER.search(line)]
    require(rows, "缺少可核对的表格数值行")
    if len(rows) > 1:
        require(not any(_ROW_NUMBER.match(lines[i].lstrip()) for i in rows),
                "多个配置行的数值与条件可能分行，无法核实")
    header = _flat(" ".join(lines[:rows[0]]))
    require(re.search(_bounded(re.escape(prop)), header), "属性须来自数值行之前的表头")
    return header, lines[rows[-1]]


def _contains(regions, value):
    return any(value in region and re.search(_bounded(re.escape(value)), region) for region in regions)


def _scope(quote, keys):
    """An unlabelled model requires an explicit single-subject sentence or table caption."""
    is_table = re.match(r"(?:Table|表) *\d", quote, re.I)
    if is_table:
        require(set(keys) == {"型号"}, "单一型号表题只能使用表题所列型号")
    elif "型号" not in keys or "型号" in quote:
        return quote, "explicit"
    model = keys["型号"]
    require(re.fullmatch(r"[A-Za-z][A-Za-z0-9_-]{1,79}", model) and re.search(r"\d", model),
            "缺少型号依据")
    token = "(?-i:" + re.escape(model) + ")"
    sentence = re.match(r"(?:[l•●-]\s+)?(?:For (?:the )?|对于\s*)" + token + r"[,，]\s*", quote, re.I)
    if sentence:
        body = quote[sentence.end():]
        require(not re.search(r"[。！？;；]|\.(?:\s|$)|\bfor\s+(?:the\s+)?[a-z][\w-]*\d|对于",
                              body.rstrip(".。"), re.I),
                "正文须限定单一型号")
        return body, "sentence"
    # Some manuals repeat the same table number and subject in an introductory sentence.
    heading = r"(?:Table|表) *\d+(?:[.-]\d+)*"
    title = r" +(?:(?! for | and | or )[^\n,，;&]){1,90} for " + token
    caption = re.match(r"(" + heading + r")(?:" + title + r"\.[ \t]*\r?\n\1)?" +
                       title + r"[ \t]*\r?\n", quote, re.I)
    require(caption, "缺少单一型号表题")
    body = quote[caption.end():]
    require(not re.match(r"\s*(?:and\b|or\b|[&/、,，及或])", body, re.I)
            and not any(_table_end(line, model) for line in body.splitlines()),
            "引文涉及其他表题或型号")
    return body, "caption"


# An explicit unit on the row cannot silently become a bare value in the header unit.
_PHYSICAL_UNIT = (r"(?:[pnuµμmkKMG]?(?:g|W|Hz|V|A|m|s|J|Ω|F|Wh|Ah|Pa)|°C|℃|%|％|dB[mW]?|"
                  r"克|千克|公斤|瓦特|瓦|伏特|伏|安培|毫安|毫米|厘米|米)(?![a-zA-Z0-9_])")


def _verify_value(body, source, prop, value, unit, *, heading=""):
    # Check the boundaries at the actual value, not at some other occurrence in the quote.
    numeric = re.fullmatch(_NUMBER, value)
    token = re.escape(value)
    if numeric:
        token += r"(?!\d|[.,]\d)" + _NO_RANGE
    else:
        token += r"(?![A-Za-z0-9_-])"
    unit_token = re.escape(unit) + r"(?![a-zA-Zµμ²³/])"
    if source == "sentence":
        prop_token = r"(?<![A-Za-z0-9_-])" + re.escape(prop) + r"(?![A-Za-z0-9_-])"
        introducer = r"\s*(?:(?:is|are)\s+|[:：=为]\s*)?"
        if unit:
            token += r"\s*" + unit_token + _NO_RANGE
        elif numeric:
            token += r"(?=$|[.,，。]|\s+(?:and|or)\b)"
        require(re.search(prop_token + introducer + token, body), "同句中的属性、值和单位未对应")
        return
    if numeric:
        region = body
        if heading:
            declared = re.search(re.escape(prop) + r"\s*[(（\[]\s*(" + _UNIT + r")\s*[)）\]]", heading)
            require(not declared or declared[1] == unit, "表头与数值单位不一致")
            # A multiplier in a configuration such as "1 x 2T4R" is not a standalone scalar.
            region = re.sub(r"(?<!\w)" + _NUMBER + _MULTIPLIER, " ", region)
        number = r"(?<![a-zA-Z_\d.+-])(?<!\d,)" + token
        if unit:
            header = re.escape(prop) + r"\s*[(（\[]\s*" + unit_token + r"\s*[)）\]]"
            bare = number + r"(?![a-zA-Z_]|\s*(?:" + unit_token + "|" + _PHYSICAL_UNIT + "))"
            require(_standalone_number(number + r"\s*" + unit_token + _NO_RANGE, region)
                    or (re.search(header, heading or body) and _standalone_number(bare, region)),
                    "数值与单位未对应")
        else:
            suffix = r"(?!\s*" + _PHYSICAL_UNIT + ")" if heading else ""
            require(_standalone_number(number + r"(?![a-zA-Z_])" + suffix, region), "数值与原文不符")
    else:
        require(re.search(r"(?<![A-Za-z0-9_-])" + token, body), "文字值须完整引用")
        if unit:
            require(re.search(r"(?<![a-zA-Zµμ°/])" + unit_token, body), "单位须完整引用")


def _whole_lines(quote, passage):
    return re.search(r"(?m)^[ \t]*" + re.escape(quote) + r"[ \t]*\r?$", passage)


def _verify(item, passage):
    quote = _excerpt(passage, short(item["quote"], 900))
    keys = item["keys"]
    require(type(keys) is dict and 1 <= len(keys) <= 12, "缺少标识")
    require(all(isinstance(k, str) and isinstance(v, str) and short(k, 80) == k and short(v, 180) == v
                for k, v in keys.items()), "缺少标识原值")
    scope, source = _scope(quote, keys)
    if source == "sentence" and not quote.endswith((".", "。")):
        require(re.search(re.escape(quote) + r"(?=\s*(?:$|。|\.(?!\d)))", passage),
                "请引用至句末，保留单位和限制条件")
    body = _flat(scope)
    for label, original in keys.items():
        require(label == "型号" or label in quote, "缺少标识列")
        require(re.search(_bounded(re.escape(original)), _flat(quote)),
                "标识须完整引用")
    prop, value = _flat(short(item["property"], 80)), _flat(short(item["value"], 100))
    # A source condition can span several table rows. Keep and verify it in full.
    # The shorter approval limit applies only to the reviewer's statement of scope.
    unit, basis = short(item["unit"], 24, empty=True), _flat(short(item["basis"], 900, empty=True))
    require(prop in body and value in body and unit in body
            and (not basis or re.search(_bounded(re.escape(basis)), body)), "缺少原文片段")
    if source == "caption":
        require(re.fullmatch(_NUMBER, value), "表题定位仅支持数值规格")
        header, row = _table_parts(scope, prop)
        if "and later versions" in header.casefold():
            require(_whole_lines(quote, passage), "版本依据须包含完整取值行，保留行尾限制")
        row = _flat(row)
        require(not basis or _contains((header, row), basis), "适用条件不能来自其他配置行")
        _verify_value(row, source, prop, value, unit, heading=header)
    else:
        _verify_value(body, source, prop, value, unit)
    return dict(quote=quote, keys=keys, property=prop, value=value, unit=unit, basis=basis)


def table_index(passages):
    """Point to in-scope table titles and physical lines. Never infer values from a line."""
    tables, remaining = [], 12_000
    for number, passage in passages.items():
        if passage.get("uncertain") or passage.get("kind") == "visual":
            continue
        lines = passage["quote"].splitlines()
        for i, line in enumerate(lines):
            title = line.strip()
            match = re.fullmatch(r"(?:Table|表) *\d+(?:[.-]\d+)* .{1,90} for ([A-Za-z][A-Za-z0-9_-]{1,79})",
                                 title, re.I)
            if not match or not re.search(r"\d", match[1]):
                continue
            block = []
            size = len(title)
            for pos, raw in enumerate(lines[i+1:], i+2):
                size += 1 + len(raw)
                if size > 900 or _table_end(raw, match[1]):
                    break
                # Never suggest a locator for a line containing only an alphanumeric identifier.
                if _ROW_NUMBER.search(raw):
                    block.append({"line": pos, "text": raw.strip()})
            if not block:
                continue
            remaining -= size
            if remaining < 0:
                return tables
            tables.append(dict(passage=number, caption=title, model=match[1], lines=block))
    return tables


def _table_evidence(item, passage, tables):
    """Resolve an indexed line to a continuous source span, never a spliced quote."""
    require("quote" not in item and "caption" not in item and "row" not in item and
            type(item["line"]) is int, "请使用单一定位方式")
    matches = [t for t in tables if t["passage"] == item["passage"] and
               any(r["line"] == item["line"] for r in t["lines"])]
    require(len(matches) == 1, "表题和目标行必须可唯一定位")
    table = matches[0]
    lines = passage.splitlines(keepends=True)

    starts = [i for i, line in enumerate(lines) if line.strip() == table["caption"]]
    last = item["line"] - 1
    require(len(starts) == 1 and starts[0] < last and
            sum(line.strip() == lines[last].strip() for line in lines) == 1, "请核对表题和目标行")
    start = starts[0]
    span = short("".join(lines[start:last+1]).strip(), 900)
    model = table["model"]
    require(item.get("keys", {"型号": model}) == {"型号": model}, "表题与标识不一致")
    checked = _verify(dict(item, quote=span, keys={"型号":model}, basis=item.get("basis", "")), passage)
    _, kind = _scope(span, checked["keys"])
    require(checked["quote"] == span and kind == "caption" and re.fullmatch(_NUMBER, checked["value"]),
            "只支持单一型号表的数值")
    return checked


def hints(specs, passages):
    """Bind optional model suggestions to supplied excerpts only, never to invented locators."""
    rows, skipped = [], 0
    if not isinstance(specs, list) or len(specs) > 100:
        return [], 1
    tables = table_index(passages) if any(isinstance(i, dict) and "line" in i for i in specs) else ()
    for item in specs:
        try:
            require(isinstance(item, dict) and type(item["passage"]) is int, "缺少原文")
            evidence = passages[item["passage"]]
            visual = evidence.get("kind") == "visual"
            where = evidence["original"] if visual else evidence["where"]
            page = re.fullmatch(r"(?:第\s*|page:)([1-9]\d*)\s*页?", where)
            require(page and not evidence.get("uncertain"), "无法核对原页")
            checked = (_table_evidence(item, evidence["quote"], tables) if "line" in item
                       else _verify(item, evidence["quote"]))
            rows.append(dict(page=int(page[1]), kind="visual" if visual else "text", **checked))
        except (KeyError, TypeError, ValueError):
            skipped += 1
    return rows, skipped


def _parts(line):
    if "|" in line or "\t" in line:
        return [s.strip() for s in re.split(r"[|\t]", line.strip("|"))]
    return line.split()


def _measurement(column, raw):
    match, label = _SCALAR.fullmatch(raw), _COLUMN.fullmatch(column)
    if not match:
        return
    unit = label[2] if label else ""
    if match[2] and unit and match[2] != unit:
        return
    if unit or match[2]:
        return label[1].strip() if label else column, match[1], unit or match[2]


def _row_fields(header, cells):
    if len(header) != len(cells) or not all(cells) or len(set(header)) != len(header):
        return
    keys = {k: v for k, v in zip(header, cells) if k.casefold() in _KEY_SET}
    for col, raw in zip(header, cells):
        if col in keys:
            continue
        if item := _measurement(col, raw):
            yield keys, *item


def _local(text, issue):
    """Never carry an identity or column heading across a page or table boundary."""
    identifiers, context = {}, []
    header = matrix = None
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or len(line) > 900:
            if len(line) > 900:
                identifiers, context = {}, []
                issue(f"第 {n} 行较长，需对照原页核实")
            header = matrix = None
            continue
        parts = _parts(line)
        if not parts:
            continue
        first = parts[0].casefold()
        ids = _ID.findall(line)
        if not ids and len(parts) > 1 and any(k.casefold() in _PRIMARY for k in parts):
            header = matrix = None
            identifiers, context = {}, []
            if first in _PRIMARY and not any(x.casefold() in _KEY_SET or _COLUMN.fullmatch(x) for x in parts[1:]):
                if len(parts) == 2:
                    identifiers[parts[0]] = parts[1]
                    context = [line]
                elif all(parts[1:]):
                    matrix = [{parts[0]: v} for v in parts[1:]]
                    context = [line]
            else:
                header = parts, line
            continue
        if matrix:
            if not ids and len(parts) == len(matrix) + 1 and all(parts):
                if first in _KEY_SET:
                    if any(parts[0] in keys for keys in matrix):
                        issue(f"第 {n} 行重复标识，已停止读取本表")
                        matrix = None
                    else:
                        for keys, value in zip(matrix, parts[1:]):
                            keys[parts[0]] = value
                        context.append(line)
                    continue
                for keys, value in zip(matrix, parts[1:]):
                    if item := _measurement(parts[0], value):
                        yield dict(keys), *item, "\n".join(context + [line]), n
                continue
            matrix, context = None, []
        if not ids and len(parts) == 2 and first in _KEY_SET and not header:
            ids = [(parts[0], parts[1])]
            line = ""
        if ids:
            header = None
            if any(k in identifiers for k, _ in ids):
                identifiers, context = {}, []
            if len(dict(ids)) != len(ids):
                issue(f"第 {n} 行有多组标识，请分开核实")
                identifiers, context = {}, []
                continue
            identifiers.update(ids)
            context.append(raw.strip())
            line = _ID.sub("", line).strip(" ，,。;；|")
        elif header:
            values = list(_row_fields(header[0], parts))
            if values:
                for keys, prop, value, unit in values:
                    yield keys, prop, value, unit, header[1] + "\n" + line, n
                continue
            header = None
        if not line:
            continue
        labeled = re.fullmatch(rf"(.+?)[(（\[]({_UNIT})[)）\]]\s*[:：=]?\s*({_NUMBER})", line)
        if labeled:
            line = f"{labeled[1].strip()} {labeled[3]} {labeled[2]}"
        pair = _PAIR.fullmatch(line.strip("。;；"))
        if not pair:
            continue
        if not any(k.casefold() in _PRIMARY for k in identifiers):
            issue(f"第 {n} 行缺少同页产品标识，未关联")
            continue
        prop, value, unit = pair.groups()
        if prop not in _KEYS and prop.casefold() not in {"表", "表格", "图", "table", "figure", "章节", "第"}:
            yield dict(identifiers), prop, value, unit, "\n".join(dict.fromkeys(context + [raw.strip()])), n


def collect(data, source, edition, *, observations=(), suggestions=(), skipped=0):
    """Input is the bounded PDF decoder result and optional authorized vision observations."""
    pages = data.get("pages", [])
    require(pages and isinstance(pages, list), "没有可核实的 PDF 页面")
    items, seen, issues = [], set(), []

    def warn(page, reason):
        if len(issues) < 100:
            issues.append({"page": page, "reason": reason})

    def add(page, kind, keys, prop, value, unit, quote, *, line=None, basis=""):
        if not 1 <= len(keys) <= 12 or any(not x.strip() or len(x) > 180 for x in (*keys, *keys.values())):
            warn(page, "标识不完整或过长")
            return
        mark = fingerprint([keys, prop, value, unit, page, kind, basis, quote])
        if mark in seen:
            return
        seen.add(mark)
        if len(items) >= _MAX:
            return
        # Stable across new PDFs and editions. Do not use page numbers or extraction order.
        subject = "product-" + fingerprint(sorted(keys.items()))[:24]
        item = dict(page=page, kind=kind, keys=keys, subject=subject, property=prop,
                    value=value, unit=unit, basis=basis, quote=quote, line=line)
        if "型号" in keys and "型号" not in quote:
            item["modelFromContext"] = True
        items.append(dict(item, id=fingerprint([source, edition, item])))

    visuals = {}
    for row in observations:
        loc = re.fullmatch(r"page:([1-9]\d*)", row.get("where", ""))
        if loc and 1 <= int(loc[1]) <= len(pages):
            n = int(loc[1])
            if row.get("state") == "read" and row.get("observation") and not row.get("uncertain"):
                visuals[n] = row["observation"]
            else:
                warn(n, "图像未读或判读有疑点，不据此生成规格")
    for n, text in enumerate(pages, 1):
        if not text.strip() and n not in visuals:
            warn(n, "无可读文字，请授权读图或提供可检索的 PDF")
        for kind, body in (("text", text), ("visual", visuals.get(n, ""))):
            for keys, prop, value, unit, quote, line in _local(body, lambda reason: warn(n, reason)):
                add(n, kind, keys, prop, value, unit, quote, line=line)
                if len(seen) > _MAX:
                    break
        if len(seen) > _MAX:
            break
    for row in suggestions:
        try:
            n, kind = row["page"], row["kind"]
            require(type(n) is int and 1 <= n <= len(pages) and kind in ("text", "visual"), "无效的原页")
            body = visuals.get(n, "") if kind == "visual" else pages[n - 1]
            quote = short(row["quote"], 900)
            checked = _verify(row, body)
            require(checked["quote"] == quote, "无法核对原页")
        except (KeyError, TypeError, ValueError):
            skipped += 1
            continue
        add(n, kind, prop=checked.pop("property"), **checked)
    if skipped:
        warn(0, f"{skipped} 条建议无法核对原文，已排除")
    if len(seen) > _MAX:
        issues.insert(0, dict(page=0, reason="超过 2000 条候选，请按章节拆分后学习"))
    if not items:
        warn(0, "没有可确认所属产品的规格，请核对型号、版次和表头")
    return dict(format="ko-manual/1", source=source, edition=edition, pages=len(pages),
                items=items, issues=issues, truncated=len(seen) > _MAX)


def _unit(value):
    return {"克": "g", "千克": "kg", "公斤": "kg", "瓦": "W", "瓦特": "W"}.get(value, value)


def _table_regions(row):
    if row["line"] is None and re.match(r"(?:Table|表) *\d", row["quote"], re.I):
        scope, _ = _scope(row["quote"], row["keys"])
        return _table_parts(scope, row["property"])


_LIMITED_SCOPE = re.compile(
    r"\b(?:no(?!\.)|not|never|except(?:ions?|ing)?|exclud(?:e[ds]?|ing)|exclusions?|unsupported|"
    r"without|other\s+than|inapplicable|only|unless|unavailable|restricted|but)\b"
    r"|不(?:含|支持|适用|包括|可用)|除外|排除|例外|仅限", re.I)


def _version_policy(row, regions):
    """Recognize a standalone version cell at the end of the shared table header only."""
    if not regions or row["kind"] != "text":
        return {}
    header, _ = regions
    suffix = " and later versions"
    versions = re.findall(r"V[0-9]+R[0-9]+C[0-9]+", row["quote"], re.I)
    if not versions or suffix not in header.casefold():
        return {}
    # A qualifier may precede the version cell or follow the value. Never fall back
    # to an unqualified fact when the scope of a release statement is ambiguous.
    blocked = dict(versionIssue="原表的版本范围含限制或无法单独核实，不能采纳。请分开取证并重新学习。")
    if _LIMITED_SCOPE.search(_flat(row["quote"])) or len(versions) != 1 or not header.endswith(suffix):
        return blocked
    scope, _ = _scope(row["quote"], row["keys"])
    lines = []
    for line in scope.splitlines():
        if _ROW_NUMBER.search(line):
            break
        if line.strip():
            lines.append(line.strip())
    # Never infer a release family from a substring of the product name.
    for size in range(min(3, len(lines)), 0, -1):
        quote = _flat(" ".join(lines[-size:]))
        minimum = quote.removesuffix(suffix)
        parsed = release_parts(minimum)
        if parsed and quote.endswith(suffix):
            return dict(versionOffer=dict(minimum=minimum, series=parsed[0], quote=quote))
    return blocked


def options(report, graph):
    fields = attributes.catalog(graph)
    counts = Counter((row["subject"], row["property"]) for row in report["items"])
    items = []
    for row in report["items"]:
        matches = [p for p, f in fields.items() if f["label"] == row["property"]]
        try:
            regions = _table_regions(row)
        except ValueError:
            regions = None  # Older reports remain inspectable. Approval rechecks the evidence.
        items.append(dict(row, **_version_policy(row, regions),
                          targetLine=regions[1] if regions else "", needsSummary=len(row["basis"]) > _BASIS_LIMIT,
                          suggested=matches[0] if len(matches) == 1 else "",
                          conflict=counts[row["subject"], row["property"]] > 1))
    return dict(report, items=items)


def _parse_checks(text, regions):
    """Reviewers may restrict use to literal conditions from this candidate's evidence."""
    result = {}
    for line in short(text, 2200).splitlines():
        name, sep, value = line.partition("=")
        name, value = name.strip(), value.strip()
        require(sep and name and name not in result and value, "核对条件请每行填写一个不重复的项目列名=原文值")
        require(_contains(regions, value), "核对条件须来自同一条候选的原文，表格不得使用其他配置行的值")
        result[name] = value
    return result


def _check_distinct_evidence(selections):
    """A broad quote containing a sibling's full selector cannot disambiguate the values."""
    for own, regions in selections:
        for other, _ in selections:
            if other is own:
                continue
            # Equal parts (for example a common platform) have already been verified.
            require(any(own[k] != v and not _contains(regions, v) for k, v in other.items()),
                    "同一段依据包含多组配置条件，无法区分取值。请按配置行分别提取并复核")


def approve(bundle, report, mapping, *, load_pages=None):
    """Reconstruct solely from stored candidates. Reviewers choose mappings, never new numeric values."""
    require(not report["truncated"], "规格提取不完整，请拆分后学习")
    require(isinstance(mapping, dict) and set(mapping) == {"id", "version", "selected"}, "请提交候选及本体映射")
    selected = mapping["selected"]
    require(isinstance(selected, list) and 1 <= len(selected) <= _MAX, "请逐条勾选已核实的规格")
    schema = attributes.catalog(bundle["graph"])
    index = {r["id"]: r for r in report["items"]}
    keys, fields, entries, used = [], {}, {}, set()
    individual, evidence_by_field = set(), {}
    versioned = False
    source_pages = None
    for choice in selected:
        require(isinstance(choice, dict) and set(choice) - {"checks", "allowLater"} ==
                {"candidate", "path", "basis", "required"} and type(choice.get("allowLater", False)) is bool,
                "审核仅允许选择候选、属性、条件与必填标记")
        require(isinstance(choice["candidate"], str) and isinstance(choice["path"], str), "请核对候选标识及属性路径")
        row = index.get(choice["candidate"])
        path = choice["path"]
        require(row and row["id"] not in used and path in schema, "未知、重复候选或本体属性")
        used.add(row["id"])
        if not keys:
            keys = list(row["keys"])
        require(set(row["keys"]) == set(keys), "匹配键不一致，请分批发布，勿忽略版次或适用条件")
        field = schema[path]
        unit = _unit(row["unit"])
        value = attributes._typed(field, row["value"])
        target = field["unit"]
        spec = dict(type=field["type"], unit=target, basis=short(choice["basis"], _BASIS_LIMIT),
                    required=choice["required"])
        common = fields.setdefault(path, spec)
        require(type(spec["required"]) is bool and common["required"] == spec["required"],
                "同一属性的必填标记须一致")
        if common["basis"] != spec["basis"]:
            individual.add(path)
        entry = entries.setdefault(row["subject"], dict(id=row["subject"], key=[row["keys"][k] for k in keys], facts={}))
        label = "图像判读" if row["kind"] == "visual" else "原文"
        where = f"第 {row['page']} 页 · {label}" + (f"第 {row['line']} 行" if row["line"] else "")
        fact = dict(value=normalize(value, unit, target), source=report["source"], edition=report["edition"],
                    location=where + " · " + row["id"][:16])
        regions = _table_regions(row)
        if regions:
            _verify(row, row["quote"])
        if "checks" in choice:
            evidence = tuple(map(_flat, regions or (row["quote"],)))
            fact["when"] = _parse_checks(choice["checks"], evidence)
            evidence_by_field.setdefault((row["subject"], path), []).append((fact["when"], evidence))
        policy = _version_policy(row, regions)
        offer = policy.get("versionOffer")
        require(offer or not choice.get("allowLater"), "只有原表明确列出起始版本及后续版本时才能扩展匹配")
        if "versionIssue" in policy:
            raise ValueError(policy["versionIssue"])
        if offer:
            # Recheck stored reports that predate the full-line check in _verify.
            if load_pages is not None:
                if source_pages is None:
                    source_pages = load_pages()
                require(1 <= row["page"] <= len(source_pages) and
                        _whole_lines(row["quote"], source_pages[row["page"] - 1]),
                        "旧候选缺少完整取值行，请对照原页重新学习")
            columns = [k for k, v in fact.get("when", {}).items() if v == offer["minimum"]]
            require(len(columns) == 1 and columns[0] not in keys,
                    "请在项目行核对中填写唯一的版本列名=" + offer["minimum"])
            if choice.get("allowLater"):
                fact["versionFloor"] = dict(column=columns[0], quote=offer["quote"])
                versioned = True
        if unit != target:
            fact.update(rawUnit=unit, rawValue=value)
        entry["facts"].setdefault(path, []).append(dict(fact, basis=spec["basis"]))

    # Only publish the common measurement label in the profile when applicability differs.
    # A selected branch keeps its exact reviewer text. Legacy singleton snapshots stay identical.
    for path in individual:
        fields[path]["basis"] = schema[path]["label"]
    configured = bool(individual)
    for entry in entries.values():
        for path, rows in entry["facts"].items():
            if len(rows) > 1:
                configured = True
                entry["facts"][path] = {"variants": sorted(rows, key=lambda f: sorted(f.get("when", {}).items()))}
            else:
                if path not in individual:
                    rows[0].pop("basis")
                entry["facts"][path] = rows[0]
    snapshot = dict(format=VERSIONED if versioned else CONFIGURED if configured else FORMAT,
                    id=mapping["id"], version=mapping["version"], keys=keys,
                    fields=fields, entries=list(entries.values()))
    Catalog(snapshot, fingerprint(snapshot), bundle)
    # The catalog validates equal column sets and distinct conditions first.
    for selections in evidence_by_field.values():
        if len(selections) > 1:
            _check_distinct_evidence(selections)
    return snapshot
