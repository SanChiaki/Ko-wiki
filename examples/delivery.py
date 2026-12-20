"""Synthetic, deterministic round trip. No model, user Wiki or production registry."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

from kowiki import delivery, evaluation, learning, registry
from kowiki.sources import Sources, read_mapping

FIXTURE = Path(__file__).with_name("count")


def run(root):
    folder, releases = root / "study", root / "registry"
    learning.init(folder, "sample", "生成批次盘点报告", "stock")
    sources = Sources(folder)
    sources.add(FIXTURE / "before.csv", "scan@1", "input")
    sources.add(FIXTURE / "history.txt", "report@1", "history")
    # The hand-authored draft stands in for an agent response.
    learning.check(folder, source=FIXTURE / "draft.yaml", freeze="first")
    preview = learning.select(folder, candidate="first")
    sources.add(FIXTURE / "after.csv", "scan@2", "input")
    case = read_mapping(FIXTURE / "case.yaml")
    expected = read_mapping(FIXTURE / "expected.yaml")
    report = evaluation.evaluate(folder, None, preview, case, expected, "offline-example-v1", save="holdout")
    # A fixture-only release in the temporary registry. No real approval is requested or issued.
    learning.publish(folder, releases, "first", "holdout", "1.0.0", "fixture-only")
    new = root / "consumer"
    learning.init(new, "another", "复核本批次的清点数量")
    Sources(new).add(FIXTURE / "after.csv", "latest@1", "input")
    registry.lock_project(new, releases, "selected", ["stock@1.0.0"], [])
    app = learning.select(new, releases, lock="selected")
    current = dict(case, project="another", inputs={"scan": "latest@1"})
    view = delivery.apply(new, releases, app, current, strict=True)
    return {"matched": report["matched"], "ready": view["ready"],
            "counts": {key: row["value"] for key, row in view["items"].items()},
            "review": delivery.markdown(view, app)}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as temp:
        print(json.dumps(run(Path(temp)), ensure_ascii=False, indent=2))
