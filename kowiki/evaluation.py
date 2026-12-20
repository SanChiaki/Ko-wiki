"""Reproducible offline comparisons. Acceptance examples never enter a learning context."""
from __future__ import annotations

from . import registry
from .delivery import apply
from .ontology import require, text
from .sources import fingerprint, read_mapping, same


def _path(folder, name):
    return folder / "runs" / (registry.identifier(name) + ".yaml")


def load(folder, name):
    envelope = read_mapping(_path(folder, name))
    saved = envelope.get("run")
    require(isinstance(saved, dict) and envelope.get("sha256") == fingerprint(saved),
            f"回放快照 {name} 已变化")
    return saved


def _compare(view, expected):
    require(isinstance(expected, dict) and expected.keys() == {"items"}
            and isinstance(expected["items"], dict) and expected["items"], "独立对照需要 items")
    actual, target = view["items"], expected["items"]
    problems = {}
    for key, wanted in target.items():
        registry.identifier(key)
        require(isinstance(wanted, dict) and text(wanted.get("question")) and text(wanted.get("scope")),
                f"对照 {key} 缺少问题或范围")
        require(not wanted.keys() - {"question", "scope", "value", "pending", "unit", "kind", "mapping", "record",
                                     "supports"},
                f"对照 {key} 含未知字段")
        require(("value" in wanted and "pending" not in wanted and wanted["value"] is not None)
                or ("value" not in wanted and wanted.get("pending") is True),
                f"对照 {key} 应写预期值或 pending: true")
        if key not in actual:
            problems[key] = ["missing"]
            continue
        row = actual[key]
        diff = [k for k in wanted if k != "pending" and (k not in row or not same(wanted[k], row[k]))]
        if ("pending" in row) != ("pending" in wanted):
            diff.append("pending")
        if "supports" in row and "supports" not in wanted:
            diff.append("supports")
        if diff:
            problems[key] = diff
    for key in actual.keys() - target.keys():
        problems[key] = ["unexpected"]
    return problems


def _changes(before, after):
    result = {}
    for key in sorted(before.keys() | after.keys()):
        a, b = before.get(key), after.get(key)
        if not a or not b:
            result[key] = ["added" if b else "removed"]
        elif not same(a, b):
            result[key] = sorted(k for k in a.keys() | b.keys()
                                 if k not in a or k not in b or not same(a[k], b[k]))
    return result


def compare(first, second):
    """A revision can affect several sections even if the numeric result stays fixed."""
    a, b = first["view"], second["view"]
    require(a["project"] == b["project"], "只能比较同一项目的回放")
    changed = _changes(a["items"], b["items"])
    review = {row["supports"] for view in (a, b) for k, row in view["items"].items()
              if k in changed and "supports" in row}
    affected = sorted({title for view in (a, b) for title, refs in view["sections"].items()
                       if (changed.keys() | review) & set(refs) or a["sections"].get(title) != b["sections"].get(title)})
    return {"items": changed, "review": sorted(review), "affected_sections": affected,
            "inputs": _changes(a["inputs"], b["inputs"]),
            "selection_changed": a["selection"] != b["selection"],
            "model_changed": first["model"] != second["model"],
            "expectations_changed": not same(first["expected"], second["expected"])}


def _replay(folder, releases, app, case, expected, model):
    require(text(model), "请记录模型、配置或离线程序版本")
    view = apply(folder, releases, app, case)
    problems = _compare(view, expected)
    unused = app.delivery["mappings"].keys() - {row.get("mapping") for row in view["items"].values()}
    total = len(expected["items"].keys() | view["items"].keys())
    report = {"ok": not problems, "total": total, "matched": total - len(problems),
              "problems": problems, "pending": view["pending"], "proposals": view["proposals"],
              "untested_mappings": sorted(unused), "selection": app.selection,
              "model": model, "inputs": view["inputs"], "view_sha256": fingerprint(view),
              "expected_sha256": fingerprint(expected)}
    return {"case": case, "expected": expected, "model": model, "view": view, "report": report}


def evaluate(folder, releases, app, case, expected, model, *, save=None, against=None):
    """Keep failed attempts as well as successful runs. The host isolates the two sessions."""
    run = _replay(folder, releases, app, case, expected, model)
    result = dict(run["report"])
    if against:
        result["changes"] = compare(load(folder, against), run)
    if save:
        registry.write_once(_path(folder, save), registry.dump({"sha256": fingerprint(run), "run": run}))
        result["saved"] = save
    return result


def verify_run(folder, releases, app, name):
    saved = load(folder, name)
    require(saved["report"]["selection"] == app.selection, "回放未使用这个候选")
    actual = _replay(folder, releases, app, saved["case"], saved["expected"], saved["model"])
    require(same(actual, saved), "回放与冻结结果不一致")
    require(not actual["report"]["untested_mappings"], "存在尚未回放的映射，请移除或补测")
    return actual["report"]
