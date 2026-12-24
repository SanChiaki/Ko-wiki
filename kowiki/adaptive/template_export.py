"""Approved Office layouts are a local export surface, never evidence for the model."""

from __future__ import annotations

import json
from io import BytesIO
from zipfile import ZIP_DEFLATED, ZipFile

from .. import registry, sources
from ..builder.materials import equivalent, input_signature
from ..ontology import require
from ..workspace import files, model
from . import office_template


def verify_layout(project, raw, fmt, guards=()):
    """Reject known project answers and evidence even if a file has been renamed."""
    fmt = str(fmt).lower().lstrip(".")
    info = office_template.inspect(raw, fmt)
    signature = {"sha": info["sha"], **input_signature(sources._decode(raw, "." + fmt))}
    require(
        not any(v["sha"] == info["sha"] for v in project["docs"].values())
        and not any(equivalent(signature, d) for d in [*project.get("deliveryGuards", []), *guards]),
        "这份文件已用作项目资料、样式参考或验收依据。请先另存并清理成空白正式模板。",
    )
    return info


def bundle(project, raw, fmt, spec, *, actor, guards=()):
    """Re-check the source revision and explicit fixed-content allowlist before delivery."""
    info = verify_layout(project, raw, fmt, guards)
    output, receipt = office_template.render(raw, fmt, project, spec)
    facts = model.resolve(project)["facts"]
    receipt.update(
        project=project["id"],
        revision=project["rev"],
        approvedBy=actor,
        selection=project["selection"],
        sources={k: facts[k] for k in dict.fromkeys(key for r in receipt["trace"] for key in r["path"])},
    )
    require(registry.digest(output) == receipt["outputSha"], "文件摘要不匹配")
    dest = BytesIO()
    with ZipFile(dest, "w", ZIP_DEFLATED) as archive:
        archive.writestr("delivery." + info["format"], output)
        archive.writestr(
            "region-lineage.json", json.dumps(receipt, ensure_ascii=False, indent=2, allow_nan=False)
        )
    return dest.getvalue()


def project_guards(store, s):
    return [
        input_signature(files.read(store, s, ref))
        for ref, d in s["docs"].items()
        if d["role"] in files.PRIVATE and d["role"] != "probes"
    ]
