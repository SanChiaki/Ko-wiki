"""Independent method exercises for learned agents, separated from expected results.

No workbook, current project values, previous examples, grader labels, scores or expected
answers enter a method exercise. One case per request, cached by the complete input.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from .. import registry
from ..adaptive import author
from ..agent import behavior, dsh
from ..agent.behavior import request as _make, schema, validate as _validate
from ..agent.authoring.session import load, save
from ..ontology import require
from ..sources import fingerprint, same
from . import business


def describe(p):
    if "inferredInputs" not in p:
        return {}, {}
    return schema(author.project(p), outputs=True)


def _run(folder, job, *, invoke=None, retain_invalid=False, frozen=False):
    from ..workspace.exclusive import exclusive

    prompt = behavior.prompt_for(job)
    key = registry.digest(prompt.encode())
    path = folder / (key + ".json")
    with exclusive((folder, key)):
        if path.is_file():
            raw = load(path)
            answer, receipt = raw["answer"], raw["receipt"]
        else:
            answer, receipt = (invoke or dsh.run)(prompt, timeout=300)
        behavior.verify_reply(key, answer, receipt)
        if frozen and path.is_file():
            # A fresh workspace may reuse a local cache only if the pinned
            # study independently attests to these exact bytes and receipt.
            confirmed, recorded = invoke(prompt, timeout=300)
            if confirmed != answer or not same(recorded, receipt):
                raise ValueError("回放缓存与学习目录中的冻结回执不一致")
        try:
            obj = business.decode(re.sub(r"^```(?:json)?\s*|\s*```$", "", answer.strip()))
            actual = _validate(obj, job)
        except (ValueError, TypeError, KeyError) as exc:
            if not retain_invalid:
                raise
            # Keep the failed bytes for audit, but never pin a malformed
            # answer as the result of a later, explicitly authorized retry.
            path = folder / "invalid" / (key + "-" + receipt["output_sha256"] + ".json")
            if not path.is_file():
                save(path, {"answer": answer, "receipt": receipt})
            return {"error": str(exc)[:240], "receipt": receipt}
        if not path.is_file():
            save(path, {"answer": answer, "receipt": receipt})
    return {
        "value": actual,
        "reason": obj["reason"],
        "used": obj["used"],
        "status": obj["status"],
        "receipt": receipt,
        "methodRefs": job["materials"][job["decision"]]["methodRefs"],
    }


def replay(store, s, p, cases):
    from ..workspace.providers import builder_allowed

    require(
        dsh.configured() and builder_allowed(s["team"]), "本团队未获准调用规则逻辑回放"
    )
    folder = store.root / "behavior" / registry.identifier(s["id"])
    return exercises(author.project(p), cases, folder)


def exercises(brief, cases, folder, *, invoke=None):
    """Exercise a portable definition, without an application, project or answer sheet."""
    fields, results = schema(brief, outputs=True)
    output = {}
    # Deliberately extract only the four request fields before constructing any prompt.
    requests = [
        (i, r["object"], r["result"], deepcopy(r["input"]))
        for i, r in enumerate(cases)
        if r["kind"] == "behavior"
    ]
    for i, obj, key, given in requests:
        try:
            job = _make(brief, fields, results, obj, key, given)
            output[i] = _run(folder, job, invoke=invoke)
        except (ValueError, KeyError, TypeError, IndexError) as e:
            output[i] = {"error": str(e)[:280]}
    return output


def support(p):
    """Group the actual rendered trace by page for the independent source review."""
    from ..workspace.model import resolve

    data = resolve(p)
    prompts = {}
    for pg in data["pages"]:
        group = []
        citations = []
        logic = []

        def register(table, item):
            if item not in table:
                table.append(item)
            return table.index(item) + 1

        for item in pg["items"]:
            t = data["trace"][item["token"]]
            if t["status"] in ("linked", "template"):
                continue
            sources = []
            reasons = []
            for key in t["path"]:
                f = data["facts"][key]
                if f.get("logic"):
                    reasons.append(register(logic, f["logic"]))
                for ev in f.get("evidence", []):
                    doc = p["docs"].get(ev.get("ref"), {})
                    if (
                        doc.get("role") != "input"
                        or not doc.get("sha")
                        or doc["sha"] != ev.get("sha")
                    ):
                        continue
                    summary = {
                        k: ev[k]
                        for k in (
                            "ref",
                            "sha",
                            "name",
                            "location",
                            "value",
                            "column",
                            "header",
                            "columns",
                            "rows",
                            "resultSha",
                        )
                        if k in ev
                    }
                    sources.append(register(citations, summary))
            value = t["value"] or " → ".join(
                data["trace"][v]["value"] for v in t["endpoints"]
            )
            group.append(
                {
                    "token": item["token"],
                    "label": t["label"],
                    "value": value,
                    "status": t["status"],
                    "sources": list(dict.fromkeys(sources)),
                    "why": list(dict.fromkeys(reasons)),
                    "eligible": bool(
                        sources and t["path"] and t["origin"]["type"] == "template"
                    ),
                }
            )
        if group:
            record = {
                "title": pg["title"],
                "page": pg["number"],
                "items": group,
                "sources": citations,
                "logic": logic,
            }
            prompts[pg["id"]] = {**record, "hash": fingerprint(record)}
    return prompts


def can_sign(group):
    """Derive review availability from the evidence, never from a client vote."""
    items = group.get("items")
    return bool(items) and all(item.get("eligible") is True for item in items)


def sign(store, s, b, actor, generated, prompts, *, current):
    """A vote is limited to evidence support. It cannot change a claim, a method test or a critical gap."""
    from ..workspace.store import now, short

    votes = deepcopy(b.get("support", {}))
    require(
        type(votes) is dict and votes.keys() <= prompts.keys(),
        "请在本次独立回放上核对来源",
    )
    approved = {}
    if not votes and not b.get("validation"):
        return approved
    require(
        current
        and current["scope"] == b["scope"]
        and b.get("validation") == current["id"]
        and registry.digest(generated) == current["deck"],
        "核对内容已变化，请重新查看独立稿",
    )
    old = json.loads(store.blob(s["id"], current["report"]))
    prior = old.get("sourceReview", {})
    require(prior.keys() == prompts.keys(), "来源页已变化，请重新验收")
    retained = {}
    for pg, group in prompts.items():
        previous = prior[pg]
        if (
            pg not in votes
            and previous.get("review", {}).get("by") == actor.name
            and group["hash"] == previous["hash"]
        ):
            retained[pg] = deepcopy(previous["review"])
            votes[pg] = {**retained[pg], "checked": True}
    for pg, review in votes.items():
        group = prompts[pg]
        require(
            type(review) is dict
            and review.get("hash") == group["hash"] == old["sourceReview"][pg]["hash"]
            and review.get("checked") is True,
            "本页来源已变化，请重新核对",
        )
        # Carry forward the exact signature. No implicit renewal of a prior vote.
        check = retained.get(pg) or {
            "reason": short(review.get("reason"), 720),
            "by": actor.name,
            "time": now(),
            "hash": group["hash"],
        }
        require(
            can_sign(group),
            "缺乏可回查的输入，不能签认本页依据",
        )
        group["review"] = check
        approved.update({r["token"]: check for r in group["items"]})
    return approved
