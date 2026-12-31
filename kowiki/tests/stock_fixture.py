"""Explicit stock inputs and acceptance checks for isolated workspace tests."""

import json
from pathlib import Path

from kowiki.quality import assessment
from kowiki.workspace import bindings, files, projects


def stock_project(store, pid, name):
    root = Path(__file__).resolve().parents[2] / "examples" / "studio-stock"
    s = projects.new(store, pid, name, kind="stock")
    files.register(store, s, "合成盘点.csv", (root / "batches.csv").read_bytes(), "input", "inventory@1")
    bindings.apply(store, s, json.loads((root / "bindings.json").read_bytes()), "fixture")
    for filename, role in (("elements.csv", "rubric"), ("probes.json", "probes")):
        doc = files.register(store, s, filename, (root / filename).read_bytes(), role)
        assessment.install(store, s, doc)
    return s
