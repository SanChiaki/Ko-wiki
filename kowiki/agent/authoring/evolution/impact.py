"""Follow declared consumers and pair the before/after closure, including merges and splits."""

from __future__ import annotations

from collections import defaultdict

from ....ontology import require


def paired(before, after, prior, current, mapping):
    """Triples of project, decision and scope remain comparable even for one-sided edits.

    Edges within a version point downstream. Only migration edges cross between versions,
    and those are bidirectional so an added field cannot turn an existing decision into a
    new, baseline-free one.
    """
    links = defaultdict(set)
    for side, dependencies in enumerate((before, after)):
        for key, parents in dependencies.items():
            for parent in parents:
                links[side, parent].add((side, key))
    for key in before:
        for dest in mapping.get(key, [key]):
            require(dest in after, "决策迁移目标不在候选中 · " + dest)
            links[0, key].add((1, dest))
            links[1, dest].add((0, key))
    covered = [set(), set()]
    todo = [(0, k) for k in prior] + [(1, k) for k in current]
    while todo:
        side, key = todo.pop()
        require(key in (before, after)[side], "提案的影响范围与实际决策目录不一致")
        if key not in covered[side]:
            covered[side].add(key)
            todo.extend(links[side, key])
    return {"before": sorted(covered[0]), "after": sorted(covered[1])}


def _direct(nodes, touched):
    deps = {k: set() for k, n in nodes.items() if n["kind"] == "decision"}
    owners = set(touched) & nodes.keys()
    for k in list(owners):
        if nodes[k]["kind"] == "question" and not nodes[k].get("target"):
            owners.update(deps)
        for field in ("owner", "start", "target"):
            if value := nodes[k].get(field):
                owners.add(value)
    # An object-level calculation can read another object's fields without a decision edge.
    while True:
        size = len(owners)
        for node in nodes.values():
            if node["kind"] in ("function", "action") and any(
                    p in touched or p.rpartition(".")[0] in owners for link in [node, *node.get("bindings", [])]
                    for name in ("reads", "writes") for p in link.get(name, [])):
                owners.add(node["target"])
        if size == len(owners):
            break
    # The answerer's context includes the immediate neighbors of input and output objects.
    anchors = set(owners)
    for node in nodes.values():
        if node["kind"] == "relation" and {node["start"], node["target"]}.isdisjoint(deps):
            if {node["start"], node["target"]} & anchors:
                owners.update((node["start"], node["target"]))
    affected = owners & deps.keys()
    for node in nodes.values():
        if node["kind"] != "relation":
            continue
        a, b = node["start"], node["target"]
        if a in deps and b in deps and node["role"] == "input":
            deps[a].add(b)
        elif a in deps and b in owners:
            affected.add(a)
        elif b in deps and a in owners:
            affected.add(b)
    return deps, affected


def scope(before, after, changed, mapping):
    old, left = _direct(before, changed)
    new, right = _direct(after, changed)
    return paired(old, new, left, right, mapping)
