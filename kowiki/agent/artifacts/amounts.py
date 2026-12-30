"""How a written figure is read: grouping, sign, power of ten, multiplier, share, range and unit.

An expression that cannot be read as exactly one amount never equals a record. The figure at its start
must not stand in for the rest of it.
"""

from __future__ import annotations

import re
import unicodedata
from decimal import Decimal

NUMBER = re.compile(r"\d+(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
_SCALE = {"十": 10, "百": 100, "千": 1000, "万": 10**4, "亿": 10**8, "k": 1000, "K": 1000}
# 2 千根 is two thousand, while 千瓦 and 千克 are units of their own.
_TIMES = r"(?:[十百千万]?[万亿]|[十百千](?![瓦克米伏安帕卡赫焦乏牛字兆分])|[kK](?![A-Za-z]))"
# A share is never the same as a count, with or without a space before the sign.
_SHARE = {"%": 100, "‰": 1000, "百": 100, "千": 1000, "万": 10**4, "成": 10}
_PART = r"(?:[%‰]|个?[百千]分点|成(?=$|\W|[以左的])|倍(?![频率]))"
_OF = r"(?:[百千万]分之\s*)"
_SIGN = r"(?:[-−负]\s*|[–‐‑‒](?=\d))"
_LIMIT = r"(?:(?:[<>≤≥≦≧±]|不足|不到|不?(?:少于|低于|小于|超过|多于|高于|大于)|至少|至多|最多)\s*)"
_JOIN = r"\s*(?:[-−~～—–]|至|到|或)\s*"
# 2 000, 2'000, 2e3, 10^3 and 2 × 10^3 are one figure each.
_DIGITS = r"(?:\d{1,3}(?:[ '’,]\d{3})+(?!\d)(?:\.\d+)?|\d+(?:\.\d+)?)"
_POWER = r"(?:[eE][-+−]?\d+(?![\dA-Za-z]|\.\d)|\s*(?:\^|\*\*)\s*[-+−]?\d+)"
_BY = r"\s*[×xX✕✖*·⋅∙]\s*"
_VALUE = _DIGITS + _POWER + "?(?:" + _BY + _DIGITS + _POWER + "?){0,3}"
_ONE = _OF + "?" + _VALUE + r"(?:\s*" + _TIMES + r")?(?:\s*" + _PART + ")?"
# Digits or operators right behind a figure that make it part of something else: 2 0000, 2/3, 2 根×3.
_REST = r"(?: +\d[\d.,]*|\s*[/⁄:÷+^]\s*\d[\d.,]*|\s*[^\W\d_]{0,2}" + _BY + r"\d[\d.,]*|\s*[×✕✖]|\+(?=\s*(?:$|\W|[个根台套处站米条件项只块组])))"
WHOLE = _LIMIT + "?" + _SIGN + "?" + _ONE + "(?:" + _JOIN + _ONE + ")?" + _REST + "?"
LITERAL = re.compile(r"(?:(?<![\d%‰])" + _SIGN + ")?" + _ONE)
FIGURE = re.compile(_SIGN + "?" + _ONE)
_CLEAR = re.compile(_SIGN + "?" + _ONE + "(?:" + _JOIN + _ONE + ")?")
_TAIL = re.compile(r"(?:(?:[ '’]\d{3})+(?!\d)(?:\.\d+)?)?" + _POWER + "?(?:" + _BY + _DIGITS + _POWER + r"?){0,3}(?:\s*" + _TIMES
                   + r")?(?:\s*" + _PART + ")?(?:" + _JOIN + _ONE + ")?" + _REST + "?")
_HEAD = re.compile("(?:" + _ONE + _JOIN + "|" + _VALUE + r"\s*[/⁄:÷+]\s*)?" + _LIMIT + "?" + _SIGN + "?" + _OF + "?$")
_AMOUNT = re.compile("(" + _SIGN + "?)(" + _OF + "?)(" + _VALUE + r")\s*(" + _TIMES + r"?)\s*(" + _PART + "?)")
_FACTOR = re.compile("(" + _DIGITS + r")(?:[eE]([-+−]?\d+)|\s*(?:\^|\*\*)\s*([-+−]?\d+))?")
# Digits that count nothing: 2026年5月, 2026-05-01, 第 2 期, then DN200, then 3号柜. 2000.5 stays a figure.
DATED = re.compile(r"(?<![\d.,])(?:(?:19|20)\d\d(?:\s*年(?:\s*\d{1,2}\s*月)?(?:\s*\d{1,2}\s*[日号])?|([-./])\d{1,2}\1\d{1,2}(?!\d)"
                   r"|[-/](?:0[1-9]|1[0-2])(?!\s*[^\W_]))|\d{1,2}\s*月\s*\d{1,2}\s*[日号])|第\s*\d+")
_CODE = re.compile(r"(?<![\dA-Za-z.])(?:[A-WYZa-wyz]|[A-Za-z]{2,})[-#]?\d[\d.]*")
_ORDINAL = re.compile(r"(?<![\d.,])\d+\s*([年月日号期楼层级#]|[Ff](?![A-Za-z]))")
# How a statement goes on behind the unit of its first figure: 2 根至 9 根, 2 根 + 3 根, 2 根（改为 9 根）, 2 根以上.
_NEXT = "(" + _SIGN + "?" + _OF + "?" + _VALUE + r"(?:\s*" + _TIMES + r")?)(\s*" + _PART + r")?\s*([^\W\d_]*)"
_LINK = (r"[-−~～—–→⇒+=]{1,2}|至|到|或者?|以及|和|与|及|加上?|减去?|另加?|再加?|外加|(?:调整|更正|变更|改|变|调)(?:为|成)?|(?:实际|应|现|原|实)(?:有|为)?|即|[,、]?")
# Behind a comma only a word that revises the figure continues it. 原有 4 根 there is another statement.
_REVISED = r"[,;]\s*(?:另加|再加|外加|加上|减去|(?:调整|更正|变更|改|变|调)(?:为|成)|(?:实际|应)(?:有|为)?|[现原实]为|即)"
_ON = re.compile(r"\s*([^\W\d_]{0,6}?)\s*[)\]]?\s*[(\[]?\s*(" + _REVISED + "|" + _LINK + r")\s*:?\s*" + _NEXT)
_ON_BY = re.compile(r"\s*[^\W\d_]{0,6}?\s*(?:[×xX✕✖*·⋅∙/÷]|乘以?|除以)\s*" + _NEXT)
_ON_WORD = re.compile(r"\s*[^\W\d_]{0,3}?\s*(?:以[上下内外]|不等|开外|每[^\W\d_]{1,2}(?![^\W\d_])|/\s*[^\W\d_]{1,3}(?![^\W\d_]|\s*\d))")
_LEAD = re.compile(r"(?:(?:[^\W\d_]{1,8}[:)\]]|大?约|近|共计?|合计|总计|暂定|已核|[(\[])\s*){0,3}")
_CLOSED = re.compile(r"\s*(?:[A-Za-z]{1,4}[23]?|[^\W\d_A-Za-z]{0,6})(?:$|\s|[^\w\s])")
# 九 and 二十三, unless the word only sounds like a number: 每一根, 同一根, 第三根.
_DIGIT = {c: n for n, c in enumerate("零一二三四五六七八九")} | {"〇": 0, "两": 2}
_CN = "〇零一二两三四五六七八九十百千万亿"
_NUMERAL = re.compile(f"(?<![每任某这那哪同逐第统唯单几数{_CN}])(?:[几数]?[{_CN}]+[几余多]?|几)")
_NEAR = 60  # Enough for any figure. Longer runs of digits and operators are not one.


def plain(value):
    """Full-width digits and signs read the same as their ordinary forms. 10³ becomes 10^3, never 103."""
    text = re.sub(r"(?<=\d)[⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻]+", lambda m: "^" + m[0], str(value))
    return unicodedata.normalize("NFKC", text)


def compact(value):
    return "".join(str(value).split())


def numbers(value):
    return [compact(n).replace(",", "") for n in re.findall("(?:" + _VALUE + r")(?:\s*%)?", plain(value))]


def _value(text):
    """The product of the written factors, or None for a power nobody writes in a document."""
    result = Decimal(1)
    for digits, e, power in _FACTOR.findall(text):
        n, shift = Decimal(re.sub(r"[ '’,]", "", digits)), int((e or power or "0").replace("−", "-"))
        if len(digits) > 40 or abs(shift) > 30 or not n and shift < 0:
            return None
        result *= n * Decimal(10) ** shift if e else n ** shift if power else n
    return result


def _read(sign, of, digits, scale, part):
    n = _value(digits)
    if n is None:
        return None
    for c in scale:
        n *= _SCALE[c]
    for mark in (of, part.removeprefix("个")):
        n /= _SHARE.get(mark[:1], 1)
    return -n if sign else n, "倍" if part == "倍" else "%" if of or part else ""


def exact(value):
    """(amount, kind) of wording that is one figure and nothing else. The kind is a plain number, % or 倍."""
    m = _AMOUNT.fullmatch(plain(value).strip()) if len(str(value)) <= _NEAR else None
    return _read(*m.groups()) if m else None


def clear(value):
    """One figure or one range that can be compared. 2 0000 and 2/3 are neither."""
    return len(value) <= _NEAR and bool(_CLEAR.fullmatch(value))


def is_numeric(fact):
    value = fact.get("value")
    return type(value) in (int, float) or (isinstance(value, str) and bool(re.fullmatch(r"-?\d+(?:\.\d+)?\s*%?", plain(value))))


def unit(fact):
    """A record in 万元 or % already counts in 万 or %. Returns that part and what follows it."""
    text = compact(plain(fact.get("unit") or ""))
    mark = re.match(_TIMES + "|" + _PART, text)
    return (mark[0], text[mark.end():]) if mark else ("", text)


def own(value, fact):
    """The amount as the record counts it, without repeating the unit."""
    text, (mark, _) = plain(value).strip(), unit(fact)
    return text[:-len(mark)].rstrip() if mark and text != mark and text.endswith(mark) else text


def worth(value, fact):
    """2 倍 has no value of its own and only equals 2 倍."""
    found = exact(own(value, fact))
    return found[0] if found and found[1] != "倍" else None


def same(before, after, fact):
    """Compare the amount of a numeric record. Other values compare the figures they mention."""
    if compact(plain(before)) == compact(plain(after)):
        return True
    if not is_numeric(fact):
        a, b = ([_read(*m) for m in _AMOUNT.findall(plain(v))] for v in (before, after))
        return a == b and None not in a
    for a, b in ((own(before, fact), own(after, fact)), (before, after)):
        a, b = exact(a), exact(b)
        if a and b and a[0] == b[0]:
            # 200% is not 2 根. Only a rate without a unit may be written either way, 0.33 or 33%.
            if a[1] == b[1] or not fact.get("unit") and abs(a[0]) <= 1 and "倍" not in (a[1], b[1]):
                return True
    return False


def follows(word, fact, issued=""):
    """Whether the word behind a figure can be its unit. 2 箱 is not 2 根, and a bare 2 names no unit.

    `issued` is the word the page printed there. It stands in for a record that has no unit.
    """
    word, issued, (mark, base) = compact(word), compact(issued), unit(fact)
    if not word[:1].isalpha() or mark and not base:
        return True
    if base:
        return word.startswith(base) or bool(issued) and not issued.startswith(base) and word[0] == issued[0]
    latin = re.match(r"[A-Za-z]*", issued)[0]
    return not issued[:1].isalpha() or (re.match(r"[A-Za-z]*", word)[0] == latin if latin else word[0] == issued[0])


def agrees(known, row, fact):
    """Compare typed wording with a record. 投资 2 元 is not a record of 2 万元."""
    mark, base = unit(fact)
    if mark:
        typed, full = exact(row["value"]), exact(known + mark)
        full = bool(typed and full) and typed[0] == full[0] and "倍" not in (typed[1], full[1])
        if full or base and row["after"].startswith(base) and own(row["value"], fact) == plain(row["value"]).strip():
            return full
    return follows(row["after"], fact) and same(known, row["value"], fact)


def word(text, names=()):
    """The word right behind a figure. A label that introduces the next figure is no unit of this one."""
    text = plain(text)[:2 * _NEAR].lstrip(" ").partition("\n")[0]
    if re.match(r"[^\W\d_]{2,}\s*[:=]?\s*\d", text) or any(compact(text).startswith(n) for n in names):
        return ""
    return compact(text)[:12]


def unit_of(text):
    """The unit a word starts with: its first Chinese character, or the whole of kW."""
    return re.match(r"[A-Za-z]+[23]?|[^\W\d_]?", compact(text))[0]


def counts(text, units=()):
    """The wording without dates, device numbers and other digits that count nothing.

    质保 3 年 is a figure where this deck counts in 年, and so is UPS9台 where it counts in 台.
    """
    text = DATED.sub(lambda m: " " * len(m[0]), plain(text))
    text = _CODE.sub(lambda m: m[0] if unit_of(text[m.end():]) in units else " " * len(m[0]), text)
    return _ORDINAL.sub(lambda m: m[0] if m[1] in units else " " * len(m[0]), text)


def _chinese(text):
    """九 is 9 and 二十三 is 23. 十几 is written 10+ and 两三 2~3, which no record equals."""
    n, digit, exact = 0, None, text.strip("几数余多")
    if len(exact) == 2 and all(c in _DIGIT for c in exact) and _DIGIT[exact[0]] and _DIGIT[exact[1]] == _DIGIT[exact[0]] + 1:
        return f"{_DIGIT[exact[0]]}~{_DIGIT[exact[1]]}"
    if len(exact) > 1 and all(c in _DIGIT for c in exact):
        return "".join(str(_DIGIT[c]) for c in exact)
    for c in exact:
        if c in _DIGIT:
            digit = _DIGIT[c]
        elif c in "万亿":
            n, digit = (n + (digit or 0) or 1) * _SCALE[c], None
        else:
            n, digit = n + (1 if digit is None else digit) * _SCALE[c], None
    return str(n + (digit or 0) or 1) + "+" if exact != text else str(n + (digit or 0))


def arabic(text, units, keep=""):
    """Chinese numerals in front of one of these units become digits: 新增九根 reads 新增9根.

    Wording that `keep` already contains stays as it is.
    """
    def read(m):
        behind, front = text[m.end():], text[:m.start()].rstrip()
        if unit_of(behind) not in units or front[-1:].isdigit() or m[0] + behind.lstrip()[:1] in keep:
            return m[0]
        return _chinese(m[0])
    written, units, text, keep = text, {u for u in units if u}, plain(text), compact(plain(keep))
    result = _NUMERAL.sub(read, text)
    return written if result == text else result


def spot(text, units=(), *, led=True):
    """A cell from its figure on, or None for a name such as 1号柜. 已核 9 根 and 9 根（已核） are figures.

    With `led` a figure may open the cell. Otherwise it is followed by one of the `units` this deck counts in.
    """
    text = counts(text, units)[:4 * _NEAR]
    for m in re.finditer(WHOLE, text):
        behind = text[m.end():]
        if unit_of(behind) in units or led and _LEAD.fullmatch(text[:m.start()].strip()) and _CLOSED.match(behind):
            return text[m.start():]
    return None


def alike(word, unit):
    """Whether a number followed by `word` counts the same thing. A bare number may."""
    return not unit_of(word) or not unit_of(unit) or unit_of(word) == unit_of(unit)


def joined(after, unit=""):
    """What still belongs to a figure although its unit came first, up to the next number. "" if nothing does.

    In 新增 2 根，占 33% the second number is another statement. In 2 根 + 3 根 it is not.
    """
    after = re.sub(r"\s+", lambda m: "\n" if "\n" in m[0] else " ", plain(after)[:_NEAR])
    if m := _ON_WORD.match(after) or _ON_BY.match(after):
        return m[0]
    m = _ON.match(after)
    if not m:
        return ""
    own, link, _, share, word = m.groups()
    loose = link in ("", ",", "、")  # Next to each other, but nothing says that they belong together.
    if share or not NUMBER.search(counts(after, {unit_of(own or unit)})[m.start(3):m.end(3)]) or loose and ("\n" in m[0] or len(own) > 2 and not own.isascii() or not own):
        return ""
    if not alike(word, own or unit) or loose and not word:
        return ""
    return m[0] if len(word) <= 3 else after[:m.start(5)]


def worn(before, after):
    """Signs, ranges, powers and multipliers written directly around a figure, on either side."""
    return _HEAD.search(before[-_NEAR:])[0], _TAIL.match(after[:_NEAR])[0]


def amount(value):
    """The single amount written in a short label, as typed. None when there is none or several."""
    found = [m[0] for m in re.finditer(WHOLE, plain(value))] if len(str(value)) <= 400 else []
    return found[0].strip() if len(found) == 1 else None
