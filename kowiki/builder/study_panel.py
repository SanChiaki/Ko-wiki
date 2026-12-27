"""Bind a local learning inbox to an authorized builder. Paths never come from a browser."""
from __future__ import annotations

from ..agent.authoring import pilot_reading, pilots, study_inbox
from ..agent.authoring.session import load
from ..ontology import require
from ..workspace.store import Forbidden
from . import repository as repo


def shared(source, team):
    return source.manifest.get("pilot", {}).get("team") == team


class _DraftSource:
    """A progress poll needs the enrollment, never an allocation of the actual workbooks."""
    def __init__(self, folder):
        self.path = folder
        self.manifest = self.get("intake")

    def get(self, key):
        return load(self.path / (key + ".json"))


def _direct(store, draft):
    from . import bridge

    if ("learning" in draft or "harnessPilot" in draft or draft.get("mode") != "grow" or not draft.get("contract")
            or draft["status"] != "draft"):
        return
    folder = bridge.folder_for(store, draft)
    if not (folder / "batch.json").is_file():
        return
    source = _DraftSource(folder)
    if shared(source, draft["team"]) and source.manifest.get("pilotSource") == bridge.pilot_source(draft):
        return source


def direct(store, draft):
    if source := _direct(store, draft):
        return {"studyPanel": panel(source, draft["team"])}
    return {}


def panel(source, team):
    if not shared(source, team):
        return {}
    result = {}
    if pilots.active(source, "questions"):
        inbox = study_inbox.snapshot(source, team=True)
        inbox["items"] = [q for q in inbox["items"] if q["state"] != "retired" or q["replies"]]
        result["inbox"] = inbox
    if pilots.active(source, "reading") and (source.path / "batch.json").is_file():
        result["findings"] = pilot_reading.highlights(source, source.get("batch"))
    return result


def archive(source, team):
    """Capture team notes at handoff. These fields are outside the editable candidate."""
    if not shared(source, team) or not pilots.active(source, "questions"):
        return {}
    box = study_inbox.snapshot(source, team=True)
    return {
        "studyReplies": [q for q in box["items"] if q["replies"]],
        "studyPending": [q for q in box["items"] if not q["replies"] and q["state"] != "retired"],
        **({"studyReview": box["inquiry"]} if box.get("inquiry") else {}),
    }


def additions(db, draft):
    """Show new questions and shared notes only while attached. Do not mutate the team's draft."""
    from . import live_study
    from ..agent.authoring import checkpoint_store

    if "studyReplies" not in draft or "harnessCheckpoint" not in draft:
        return {}
    link = live_study._link(db, draft["id"])
    if not link or link["rev"] != draft["rev"] or link["head"] != draft["harnessCheckpoint"]["digest"]:
        return {}
    try:
        source = live_study._Source(link)
        if checkpoint_store._head(source) != link["head"]:
            return {}
        current = archive(source, draft["team"])
    except (OSError, ValueError):
        # An offline or changed local directory cannot invalidate an already accepted handoff.
        return {"studyOffline": True}
    def version(item):
        # Delivery acknowledgments alone are not a change to the review material.
        return item["state"], item.get("hasEvidence"), item["replies"]

    fields = ("studyReplies", "studyPending")
    known = {q["id"]: version(q) for field in fields for q in draft.get(field, ())}
    later = [q for field in fields for q in current.get(field, ()) if version(q) != known.get(q["id"])]
    result = {"studyLater": later} if later else {}
    if current.get("studyReview") and current["studyReview"] != draft.get("studyReview"):
        result["studyLaterReview"] = current["studyReview"]
    return result


def submit(store, body, actor, lab, reauthorize):
    from . import live_study

    def authorized():
        if reauthorize() != actor:
            raise Forbidden("权限已变更，请重新打开学习记录")

    with store.connection(write=True) as db:
        authorized()
        draft = repo.load(db, body["id"], actor, lab)
        link = live_study._link(db, draft["id"])
        if "learning" in draft:
            require(link and link["rev"] == draft["rev"],
                    "团队已接管草稿，请在当前草稿中核对")
            source = live_study._Source(link)
        else:
            source = _direct(store, draft)
        require(source and shared(source, draft["team"]), "该学习任务没有向本团队开放提问")
        args = {"shared": True}
        if body["op"] == "replyStudy":
            require(body.get("share") is True and isinstance(body.get("answer"), str),
                    "请确认将答复作为团队可见的待复核纪要")
            args.update(reply=body["answer"], request=body.get("request"), unknown=body.get("unknown", False),
                        simulated=bool(lab))
        return study_inbox.receive(source, body.get("question"), actor.name, authorize=authorized, **args)
