"""The Studio authoring surface selects a style and delegates delivery policy."""

from ..agent.artifacts import design
from ..agent.briefing import (
    FORMATS,
    STYLE_KEYS,
    describe,
    direction,
    formats,
    isolated,
    options,
    policy,
    style_only,
)
from ..ontology import require

__all__ = [
    "FORMATS",
    "STYLE_KEYS",
    "describe",
    "direction",
    "formats",
    "isolated",
    "options",
    "policy",
    "publishable",
    "reference",
    "style_only",
]


def reference(raw):
    from ..builder.materials import decode, input_signature

    sample = design.sample(raw)
    return {
        "source": sample["sha"],
        "style": style_only(sample),
        "guard": input_signature(decode(raw, ".pptx")),
    }


def publishable(s):
    """Pick an explicitly authorized style only. A history file is never a template by default."""
    samples = [d["sample"] for d in s["docs"].values() if d["use"] == "template"]
    require(len(samples) <= 1, "请撤下旧参考稿后再添加新版")
    if samples:
        return {"source": samples[0]["sha"], "style": style_only(samples[0])}
    return None
