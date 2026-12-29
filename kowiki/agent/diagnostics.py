"""Count and time delivery attempts. Keep free text, timestamps and identities out of the export."""

from __future__ import annotations

from math import isfinite

from . import impact

_TOOLS = {"record", "instances", "inspect", "explore", "draft", "edit", "finish", "answer",
          "invalid", "decide", "compute", "defer", "derive"}
_REASONS = {"missing_upstream", "duplicate_id", "index_required", "invalid_targets", "record_shape",
            "record_value", "invalid_request", "instance_plan", "tool_error"}
_USAGE = {"inputTokens", "outputTokens", "cacheReadTokens", "cacheWriteTokens", "totalTokens",
          "reasoningTokens", "input_tokens", "output_tokens", "reasoning_tokens", "total_tokens"}


def _count(n):
    return n if type(n) is int and n >= 0 else None


def _seconds(n):
    if type(n) in (float, int) and 0 <= n <= 10**12 and isfinite(n):
        return round(n, 6)
    return None


def _total(rows):
    seconds = [row["hostSeconds"] for row in rows]
    return None if None in seconds else round(sum(seconds), 6)


def report(run):
    """Read-only. Report adapter time separately from any nested provider counters."""
    turns = []
    for i, step in enumerate(run.steps, 1):
        meta = step.get("receipt", {})
        usage = meta.get("usage")
        tool = step["tool"]
        host, local = run.timings[i - 1]
        row = {
            "step": i,
            "tool": tool if tool in _TOOLS else "unknown",
            "ok": bool(step["ok"]),
            "accepted": len(step.get("records", [])),
            "hostSeconds": _seconds(host),
            "toolSeconds": _seconds(local),
            "attempts": _count(meta.get("attempts")),
            "usage": {k: v for k, v in usage.items() if k in _USAGE and _count(v) is not None}
            if isinstance(usage, dict) else None,
        }
        for k in ("headless_seconds", "preflight_seconds", "first_byte_seconds", "queue_seconds"):
            if k in meta:
                row[k] = _seconds(meta[k])
        for k in ("input_bytes", "output_bytes"):
            if k in meta:
                row[k] = _count(meta[k])
        if not step["ok"]:
            row["reason"] = step["reason"] if step.get("reason") in _REASONS else "tool_error"
        turns.append(row)
    failed = [row for row in turns if not row["ok"]]
    facts = run.ledger.facts
    preview = run.project or run.current or {}
    records = preview.get("records", {})
    if run.result and run.result.get("kind") in ("selection", "clarification"):
        stop = run.result["kind"]
    elif run.result and run.result.get("stopReason") != "turn_limit":
        stop = "submitted_incomplete" if run.result.get("incomplete") else "submitted"
    elif len(run.steps) >= run.max_turns:
        stop = "turn_limit"
    elif run.interruptions and run.interruptions[-1]["step"] == len(turns) + 1:
        stop = "host_interrupted"
    else:
        stop = "open"
    return {
        "format": "ko-delivery-diagnostics/1",
        "stop": stop,
        "budget": run.max_turns,
        "firstPreview": next((s["step"] for s in run.steps if s["ok"] and "preview" in s), None),
        "records": len(facts),
        "pending": sum(bool(f.get("pending")) for f in facts.values()),
        "pendingCauses": impact.counts(facts),
        "unpreviewedRecords": sum(records.get(k) != v for k, v in facts.items()),
        "failedTurns": len(failed),
        "hostSeconds": _total(turns),
        "failedHostSeconds": _total(failed),
        "turns": turns,
        "interruptions": [{"step": _count(r["step"]), "hostSeconds": _seconds(r["hostSeconds"])}
                          for r in run.interruptions],
    }
