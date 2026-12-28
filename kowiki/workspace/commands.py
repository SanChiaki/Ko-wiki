"""Host-neutral project operations. Caller grants access and rechecks identity before writes."""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass

from ..ontology import require
from ..quality import visual
from ..registry import identifier
from ..source_catalog import Attachment
from . import (
    applications,
    bindings,
    files,
    projects,
    providers,
    scenarios,
    service,
    tooling,
    uploads,
)
from .store import Forbidden, uid

append_upload = uploads.append
bind_uploads = uploads.bind


@dataclass(frozen=True)
class Download:
    mime: str
    data: bytes
    filename: str | None = None


def directory(listing, actor, *, demo=False, render_local=False, store=None, lab=False):
    from ..quality import vision_model

    visible = []
    unavailable = 0
    for record in listing:
        if not actor.allows(record["project"]):
            continue
        row = dict(record)
        pin, template = row.pop("app"), row.pop("template")
        if applications.is_compatible(
            row["kind"], json.loads(pin) if pin else None, template
        ):
            visible.append(row)
        else:
            unavailable += 1
    entry = {}
    if store is not None and not demo:
        from ..builder import study_entry

        if target := study_entry.landing(store, actor, lab):
            entry["learningAgent"] = target
    return {
        **entry,
        "projects": visible,
        "builder": not demo
        and any(k.startswith("team-") and len(k) > 5 for k in actor.projects),
        "unavailable": unavailable,
        "name": actor.name,
        "role": actor.role,
        "applications": applications.choices(),
        "model": providers.available(),
        "canRender": render_local and visual.available(),
        "canVision": actor.role == "developer" and bool(vision_model.settings()),
        "canCreate": "*" in actor.projects and actor.role == "developer",
    }


def directory_trace(body):
    """Use the caller's selected bytes only. No project, blob store or filesystem path."""
    from ..quality import job_trace
    from ..quality.trace_sources import relative

    require(set(body) == {"files", "pptx", "log"} and isinstance(body["log"], str),
            "请只提交本次选择的作业文件")
    rows = body["files"]
    require(isinstance(rows, list) and rows, "请选择一份成品和所需依据")
    selected = {}
    for row in rows:
        name = relative(row["path"])
        data = row["data"]
        require(name not in selected and isinstance(data, (str, Attachment)), "资料路径重复或内容无效")
        selected[name] = data if isinstance(data, Attachment) else base64.b64decode(data, validate=True)
    return job_trace.report(selected, pptx=body["pptx"], log=body["log"])


def create(store, actor, body):
    actor.check("developer")
    if "*" not in actor.projects:
        raise Forbidden("需要工作区创建权限")
    s = projects.new(store, uid("project"), body["name"], kind=body.get("type"))
    store.create(s, actor.name)
    return {"id": s["id"]}


def project(store, actor, pid, op, body, *, write, reauthorize, render_local=False):
    identifier(pid)
    if not actor.allows(pid):
        raise Forbidden("没有项目权限")
    if write and op == "upgrade":
        from ..builder import repository
        from ..workspace import versions

        repository.initialize(store)
        return versions.upgrade(store, pid, body, actor, reauthorize)
    if write and op == "op":
        return service.modify(store, pid, body, actor, reauthorize=reauthorize)
    s = store.get(pid, int(body["rev"]) if not write and body.get("rev") else None)
    service.authorize(s, actor, store)
    if write and op == "conversation":
        from . import conversation

        return conversation.update(store, s, actor, body, reauthorize)
    if write and op == "office":
        result = service.office_export(store, s, actor, body)
        if isinstance(result, bytes):
            return Download("application/zip", result, f"{pid}-r{s['rev']}-office.zip")
        return result
    if write and op == "caseEvidence":
        from ..adaptive import case_audit

        actor.check("user", "developer")
        require(body.get("rev") == s["rev"], "项目版本已变化，请重新打开")
        return case_audit.find(store, pid, s.get("caseIndex"), body.get("entity"))
    if write and op == "tool":
        return tooling.preview(store, s, body, actor, reauthorize=reauthorize)
    if not write and op == "receipt":
        return tooling.receipt(store, pid, body["id"], actor)
    if write and op == "trial":
        return scenarios.trial(s, body)
    if write and op == "previewDelivery":
        from ..adaptive import narrative

        actor.check("user", "developer")
        require(body.get("rev") == s["rev"], "项目版本已更新，请刷新")
        return narrative.preview(s, body["turn"], actor.name)
    if write and op == "previewAgent":
        from ..workspace import agent_host

        actor.check("user", "developer")
        require(body.get("rev") == s["rev"], "项目版本已更新，请刷新")
        return agent_host.proposal(store, s, body["turn"], actor)
    if write and op == "previewBindings":
        require(body.get("rev") == s["rev"], "版本已更新，请刷新后再预览")
        return bindings.preview(store, s, body["profile"], actor)
    if write and op == "assess":
        if body.get("render") is True:
            actor.check("developer")
            require(
                render_local
                and not body.get("submission")
                and body.get("rev") == s["rev"],
                "只允许对当前修订的内部工作稿执行本机渲染",
            )
            visual.render_generated(store, s)
        return service.assess(store, s, body, actor)
    if not write:
        if op == "instances":
            from . import population

            actor.check("user", "developer")
            require(s.get("deliveryPlan", {}).get("instancePlan"), "未建立本次实例索引")
            return population.project(store, s, body)
        if op == "deliveryCheck":
            from ..quality import composition

            return composition.inspect(s)
        if op == "state":
            return service.state(store, s, actor)
        if op == "file":
            filename, data = service.download(store, s, actor, body)
            return Download("application/octet-stream", data, filename)
        if op == "image":
            if not service.assessor(s, actor):
                raise Forbidden("没有评测权限")
            raw = visual.image(
                store,
                pid,
                store.report(pid, body["id"]),
                int(body["index"]),
                body["side"],
            )
            return Download("image/png", raw)
        if op == "report":
            if not service.assessor(s, actor):
                raise Forbidden("没有评测权限")
            return store.report(pid, body["id"])
        if op == "preview":
            service.doc_allowed(s, actor, body["ref"])
            return files.preview(
                store,
                s,
                body["ref"],
                body.get("sheet", ""),
                body.get("start", 1),
                body.get("left", 1),
                body.get("query", ""),
                body.get("location", ""),
            )
        if op == "suggest":
            return service.suggestions(
                store, s, body["ref"], body["sheet"], int(body["row"])
            )
    return None
