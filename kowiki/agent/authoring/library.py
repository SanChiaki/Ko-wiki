"""Read a bounded, authorized manual independently of any business Agent or case."""

from __future__ import annotations

import json
from pathlib import Path

from ...ontology import require
from ...sources import native_units, read_document
from ..artifacts.scene import short
from ..separation import input_signature
from . import reading, refinement
from .session import encode

EXTENSIONS = (".txt", ".md", ".pdf", ".docx")
MAX_SOURCE = 8 * 1024**2


def source(item, *, edition, scope):
    """Keep the address of each verbatim passage. Fail rather than publish a truncated source."""
    ext = Path(item.name).suffix.lower()
    require(ext in EXTENSIONS and 0 < item.size <= MAX_SOURCE, "请选择 8 MB 以内的文本、Markdown、PDF 或 Word 文档")
    data = read_document(item, ext)
    require("unreadable" not in data, "原件不可读，请提供文字版规范")
    rows, total = [], 0
    for location, value in native_units(data):
        total += len(value)
        require(total <= 80_000 and len(rows) < 2000, "单份规范请分成不超过 8 万字、2000 个位置的章节")
        rows.append({"location": location, "text": value})
    require(rows, "没有可读正文，请先提供文字版资料。图像不作为已核实条款")
    return {
        "id": "source-" + item.sha[:24], "name": item.name, "sha": item.sha, **input_signature(data),
        "edition": short(edition, 80), "scope": short(scope, 200), "passages": rows,
    }


def study(doc, *, invoke=None):
    """Reuse the passage reader and verify the returned quotes before showing suggestions."""
    entries = ({"source": doc["id"] + "/" + p["location"], "text": p["text"]} for p in doc["passages"])
    blocks = []
    for rows in reading._blocks(entries, {"locations": 0, "characters": 0}):
        prompt = reading.READ + "\n" + encode({
            "name": doc["name"], "scope": doc["scope"], "edition": doc["edition"],
            "role": "reference", "passages": dict(enumerate(rows, 1)),
        })

        def check(raw):
            try:
                reply = json.loads(raw)
                parsed = reading._notes(reply, rows)
                require(all(p["quote"] in rows[p["id"] - 1]["text"] for p in reply["points"]),
                        "请逐字引用原文，保留原空格与标点")
                return parsed
            except (KeyError, TypeError, AttributeError, RecursionError) as exc:
                raise ValueError("无法核对原文的通读结果") from exc

        result = refinement.request(prompt, check, invoke)
        blocks.append({k: result[k] for k in ("summary", "evidence", "receipt")})
    return blocks
