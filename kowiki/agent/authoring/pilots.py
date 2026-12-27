"""Intake-scoped experiments. Never change the interpretation of an existing study."""
from __future__ import annotations

from ... import registry
from ...ontology import require

MODES = ("reading", "questions")
VERSION = "study-pilot/1"


def registration(files, modes, early_inputs=(), early_references=(), team=None):
    if not (modes or early_inputs or early_references or team):
        return {}
    require(modes and set(modes) <= set(MODES), "请明确选择学习试点")
    approved = {ref: "input" for ref in early_inputs}
    approved.update({ref: "reference" for ref in early_references})
    require(len(approved) == len(early_inputs) + len(early_references)
            and approved.keys() <= {f["ref"] for f in files if not f.get("wikiPage")}
            and (not approved or "reading" in modes), "请核对提前展示的资料范围和已确认用途")
    require(not any(f.get("elements") and approved.get(f["ref"]) == "input" for f in files),
            "登记为要素范围的原件不能用于提前查询项目输入")
    values = {"version": VERSION, "modes": sorted(set(modes)), "early": approved}
    if team is not None:
        require(registry.identifier(team).startswith("team-") and len(team) > 5, "请指定已授权的 team- 团队")
        values["team"] = team
    return {"pilot": values}


def active(s, name):
    options = s.manifest.get("pilot")
    if options is None:
        return False
    require(options.get("version") == VERSION and set(options["modes"]) <= set(MODES),
            "不支持的学习试点版本，请使用原版本继续")
    return name in options["modes"]


def early_role(s, ref):
    if active(s, "reading"):
        role = s.manifest["pilot"]["early"].get(ref)
        require(role in (None, "input", "reference"), "不支持提前显示这个用途")
        return role


def review_block(s, meta):
    return active(s, "reading") and bool(s.manifest.get("collection") or meta["role"] == "input"
                                         or early_role(s, meta["ref"]))


def paired(files, team, source):
    """Already-labelled examples. The user opted into sharing the two non-answer roles."""
    def group(role):
        return [row["ref"] for row in files if row["role"] == role]

    return {**registration(files, MODES, group("input"), group("reference"), team), "pilotSource": source}


def prepare(s, images, *, incremental=False):
    """Pin authorizations for an explicitly paired session, whether invoked locally or by Studio."""
    from ...sources import fingerprint
    from . import streaming, study_inquiry

    state = {"scope": fingerprint(s.manifest), "images": images}
    if (s.path / "batch.json").is_file():
        require(s.get("batch") == state, "试点登记或图文授权范围已改变，请按原授权继续")
    else:
        s.put("batch", state)
    if not active(s, "reading"):
        return
    if not (s.path / "progress.json").is_file() or not s.get("progress").get("readingDigest"):
        streaming.prepare(s, state, incremental=incremental)
    study_inquiry.investigate(s, state)
