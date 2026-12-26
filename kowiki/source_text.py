"""File-backed text lines for large attachments, with the same addresses as str.splitlines()."""

from __future__ import annotations

import codecs
import re
from bisect import bisect_right
from io import TextIOWrapper

from .ontology import require

BLOCK = 128 * 1024
INVALID = re.compile(r"[\x00-\x08\x0e-\x1f\x7f]")
BREAKS = "\n\v\f\x85\u2028\u2029"


def encoding(prefix):
    return "utf-16" if prefix.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) else "utf-8-sig"


def checked(value):
    require(not INVALID.search(value), "二进制内容没有可用的只读解析器")
    return value


class Lines:
    """Keep only a seek cookie and native line/column at each block boundary.

    A text-mode seek cookie also restores the decoder and handles CRLF across
    blocks. Each traversal has its own descriptor, including concurrent readers.
    """

    def __init__(self, item):
        self.item = item
        with item.stream() as raw:
            self.encoding = encoding(raw.read(3))
        self.index = []
        self.count = 0
        for line, _, _, _ in self.pieces(build=True):
            self.count = line

    def __len__(self):
        return self.count

    def pieces(self, line=1, column=0, *, build=False):
        """Yield native line number, character offset, text and end-of-line flag."""
        with self.item.stream() as raw, TextIOWrapper(raw, encoding=self.encoding) as reader:
            if build:
                n, offset = 1, 0
            else:
                if not self.index:
                    return
                i = max(0, bisect_right(self.index, (line, column, float("inf"))) - 1)
                n, offset, cookie = self.index[i]
                reader.seek(cookie)
            while True:
                cookie = reader.tell() if build else None
                block = reader.read(BLOCK)
                if not block:
                    return
                if build:
                    checked(block)
                    self.index.append((n, offset, cookie))
                for piece in block.splitlines(keepends=True):
                    end = piece[-1] in BREAKS
                    value = piece[:-1] if end else piece
                    if n >= line:
                        yield n, offset, value, end
                    if end:
                        n, offset = n + 1, 0
                    else:
                        offset += len(value)

    def __iter__(self):
        parts = []
        for _, _, value, end in self.pieces():
            parts.append(value)
            if end:
                yield "".join(parts)
                parts = []
        if parts:
            yield "".join(parts)

    def segments(self, width):
        """Emit bounded consecutive passages with original line numbers and character offsets."""
        pending, start = "", 0
        for n, pos, piece, end in self.pieces():
            value = pending + piece
            start = pos - len(pending)
            cut = len(value) if end else len(value) // width * width
            for offset in range(0, cut, width):
                part = value[offset:offset + width]
                if part.strip():
                    yield n, start + offset, part
            pending = value[cut:]
            start += cut
        if pending.strip():
            yield n, start, pending

    def window(self, line, offset, count):
        """Read a slice of one native line without buffering a long prefix or suffix."""
        require(0 < line <= self.count, f"无效位置 line:{line}")
        parts = []
        for n, column, value, _ in self.pieces(line, offset):
            if n != line or column >= offset + count:
                break
            if column + len(value) > offset:
                parts.append(value[max(0, offset - column):offset + count - column])
        return "".join(parts)

    def __getitem__(self, index):
        if isinstance(index, slice):
            return [self[i] for i in range(*index.indices(self.count))]
        if index < 0:
            index += self.count
        if not 0 <= index < self.count:
            raise IndexError(index)
        return self.window(index + 1, 0, self.item.size)

    def matches(self, pattern, start=0):
        """One match per line. Include both contexts even when a word spans two blocks."""
        tail = ""
        matched = None
        for n, pos, piece, end in self.pieces(start + 1):
            if matched == n:
                continue
            value = tail + piece
            match = pattern.search(value)
            if match:
                begin = max(0, match.start() - 80)
                offset = pos - len(tail) + begin
                quote = value[begin:match.end()+120]
                if not end and match.end() + 120 > len(value):
                    quote = self.window(n, offset, match.end() + 120 - begin)
                yield n, offset, quote
                matched = n
                tail = ""
            else:
                # Search terms contain at most 180 characters.
                tail = "" if end else value[-260:]

    def preview(self):
        shown = 0
        for n, pos, piece, end in self.pieces():
            if not pos and piece.strip():
                yield {"location": f"line:{n}", "quote": piece[:160] if end else self.window(n, 0, 160)}
                shown += 1
            if shown >= 3:
                break
