"""Quoted reasons behind a proposal, re-read from the place they claim to come from.

A host may suggest a quote. Only this module turns it into evidence. An expert's own
words are vouched for by the signed-in person who submits them.
"""

from __future__ import annotations

import re

from ..ontology import require
from . import materials, runs

FROM = ("source", "expert", "report")
LIMIT = 6


def plain(text):
    return re.sub(r"\s+", "", text)


def within(quote, text):
    require(plain(quote) in plain(text), "依据“" + quote[:40] + "”与来源不符，请逐字摘录后重提")


def texts(value):
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for v in value.values():
            yield from texts(v)
    elif isinstance(value, list):
        for v in value:
            yield from texts(v)


def _source(store, s, row, quote):
    doc = s["docs"].get(row.get("document"))
    # Sealed files fail exactly like an unknown id.
    require(doc and doc["use"] in materials.SOURCES, "这份资料不在授权学习的范围")
    location = row.get("location")
    require(isinstance(location, str) and location, "引用原文时请注明文档和位置")
    found = materials.inspect(store, s, doc, location=location)
    within(quote, "".join(str(v["value"]) for v in found["rows"]))
    return {"document": doc["id"], "name": doc["name"], "location": location, "sha": doc["sha"], "use": doc["use"]}


def verify(store, s, basis, actor):
    require(isinstance(basis, list) and 1 <= len(basis) <= LIMIT, f"请给出一至{LIMIT}条依据")
    result = []
    for row in basis:
        require(isinstance(row, dict) and row.get("from") in FROM, "依据来源请选择原文、专家原话或评测")
        quote = row.get("quote")
        require(isinstance(quote, str) and 2 <= len(quote.strip()) <= 1200, "依据需要逐字摘录")
        quote, entry = quote.strip(), {"from": row["from"]}
        if row["from"] == "source":
            entry.update(_source(store, s, row, quote))
        elif row["from"] == "report":
            record = next((v for v in s.get("decisionReports", []) if v["id"] == row.get("report")), None)
            require(record, "找不到依据所指的评测")
            within(quote, "\n".join(texts(runs.get_json(store, s, record["report"]))))
            entry["report"] = record["id"]
        else:
            entry["by"] = actor.name
        result.append({**entry, "quote": quote})
    return result
