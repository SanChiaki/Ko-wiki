"""Offline, synthetic host example. Run from the repository with python3 -m examples.power_cable."""
from __future__ import annotations

import argparse
import json
import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

from kowiki import acquisition, registry
from kowiki.decisions import Book, append
from kowiki.ontology import require
from kowiki.runtime import Host

EXAMPLE = Path(__file__).resolve().parents[1] / "kowiki" / "dora" / "power-cable"


def prepare(folder: Path) -> Path:
    """Everything, including interview artifacts, stays inside a disposable project."""
    folder.mkdir(parents=True, exist_ok=True)
    require(not any(folder.iterdir()), "请指定新的空目录")
    shutil.copytree(EXAMPLE / "solution", folder, dirs_exist_ok=True)
    proposal = folder / "proposal"
    acquisition.write_proposal(proposal, acquisition.propose(folder))
    repo = folder / "registry"
    for source in (EXAMPLE / "infrastructure.yaml", proposal / "ontology.yaml",
                   proposal / "methods/cable-reuse.md"):
        registry.publish(repo, source, "1.0.0", "example-reviewer")
    registry.lock_project(folder, repo, "baseline", ["solution@1.0.0"], ["solution.cable-reuse@1.0.0"])
    return repo


def new_quantity(facts):
    demand, reuse = facts["required_quantity"], facts["reuse_quantity"]
    require(all(type(x) is int and x >= 0 for x in (demand, reuse)), "需先核实需求和利旧数量")
    return max(demand - reuse, 0)


def check_quantity(row):
    """Policy of the synthetic host only. Conflicting observations need review."""
    facts = {}
    for observation in row["evidence"]:
        key = observation.get("property", "").split(".")[-1]
        if key in facts:
            return False
        facts[key] = observation.get("value")
    result = row["result"]
    demand, existing, verified = (facts.get(k) for k in ("required_quantity", "existing_quantity", "verified_quantity"))
    reuse = result.get("reuse_quantity")
    if not all(type(x) is int and x >= 0 for x in (demand, reuse)) or reuse > demand:
        return False
    if result.get("new_quantity") != new_quantity({**facts, "reuse_quantity": reuse}):
        return False
    if facts.get("reuse_permission") == "禁止":
        return reuse == 0
    return (facts.get("reuse_permission") == "允许" and
            all(type(x) is int and x >= 0 for x in (existing, verified)) and reuse <= verified <= existing)


def run(folder):
    repo = prepare(folder)
    cat = registry.load_lock(folder, repo, "baseline")
    decision, = cat.discover("solution.SolutionDeck")
    draft = registry.read_yaml((EXAMPLE / "draft.yaml").read_text(encoding="utf-8"))
    project = "DEMO"
    append(folder, repo, project, draft)
    # Only this demo knows its exact test fixtures. In production these callbacks
    # consult trusted project records, signed approvals and actual user identity.
    trusted = {}
    host = Host(
        authorize=lambda actor, op, pid, row: actor == "example-reviewer" and pid == project,
        verify=lambda pid, row: trusted.get(row["id"]) == row,
        functions={"solution.cable-reuse-quantity@1.0.0": check_quantity,
                   "solution.cable-reuse-gap@1.0.0": new_quantity},
        actions={"solution.estimate@1.0.0": lambda pid, row: {"demo_only": True, "estimate": row["result"]}},
    )

    def confirm(row):
        trusted[row["id"]] = deepcopy(row)
        append(folder, repo, project, row, actor="example-reviewer", host=host)

    accepted = {**draft, "id": "approved-1", "status": "confirmed", "reviewed_by": "example-reviewer",
                "supersedes": draft["id"]}
    confirm(accepted)
    before = Book(folder, repo).export(project, "baseline", ("scenario", "T1"), "solution.SolutionDeck")
    changed = deepcopy(accepted)
    changed.update(id="approved-2", supersedes=accepted["id"], rationale="第四根已核实，修订估算。",
                   assumptions=[], uncertainties=[])
    changed["evidence"][2].update(version="2", value=4)
    changed["result"].update(reuse_quantity=4, new_quantity=host.calculate(
        cat, "solution.cable-reuse-gap", {"required_quantity": 6, "reuse_quantity": 4}))
    confirm(changed)
    book = Book(folder, repo)
    after = book.export(project, "baseline", ("scenario", "T1"), "solution.SolutionDeck")
    dispatched = host.dispatch(folder, repo, project, "approved-2", "example-reviewer")
    require(not book.current((project, "approved-1")), "旧决定仍然生效")
    return {"object": decision["object"], "method": list(decision["methods"]),
            "before": before["records"][0]["record"]["result"],
            "after": after["records"][0]["record"]["result"],
            "history": book.affected(project, source="survey"), "action": dispatched}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, help="保留完整演示项目供检查，需使用空目录")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(run(args.out or Path(tmp)), indent=2, ensure_ascii=False))
