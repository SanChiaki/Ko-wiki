"""search: plain keyword search over notes. No embeddings, no index to maintain."""
from __future__ import annotations

from .core import KB, as_list


def search(kb: KB, query: str, type_filter: str | None = None, domain: str | None = None, limit: int = 10) -> list[dict]:
    terms = [t.lower() for t in query.split() if t]
    hits: list[dict] = []
    for note in kb.notes.values():
        if type_filter and not kb.ontology.matches(note.types, [type_filter]):
            continue
        if domain and domain not in note.domains:
            continue
        names = " ".join([note.title] + [str(a) for a in as_list(note.meta.get("aliases"))]).lower()
        summary = str(note.meta.get("summary") or "").lower()
        body = note.body.lower()
        score = 0
        for term in terms:
            score += 10 * names.count(term) + 5 * (term in note.id) + 3 * summary.count(term) + body.count(term)
        if terms and not all(t in names or t in note.id or t in summary or t in body for t in terms):
            continue  # every term must appear somewhere
        if score or not terms:
            hits.append({
                "id": note.id,
                "title": note.title,
                "type": note.type,
                "domain": note.domains,
                "score": score,
                "path": kb.rel(note.path),
                "snippet": _snippet(note, terms),
            })
    hits.sort(key=lambda h: (-h["score"], h["id"]))
    return hits[:limit]


def _snippet(note, terms: list[str], width: int = 80) -> str:
    summary = str(note.meta.get("summary") or "")
    text = " ".join(note.body.split())
    lowered = text.lower()
    for term in terms:
        pos = lowered.find(term)
        if pos >= 0:
            start = max(pos - width // 3, 0)
            return ("…" if start else "") + text[start:start + width] + ("…" if start + width < len(text) else "")
    return summary or text[:width]
