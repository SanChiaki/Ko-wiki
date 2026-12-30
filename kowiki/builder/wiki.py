"""Explicit selection of study references and a distinct lookup boundary for a draft."""

from __future__ import annotations

from copy import deepcopy

from ..agent.authoring.cards import is_logic
from ..agent.decision_review import check_needs
from ..agent.separation import equivalent
from ..ontology import require
from ..sources import fingerprint
from ..workspace import knowledge
from ..workspace.store import now
from . import gates, materials


def can_bind(s):
    return bool(s.get("contract") and s.get("runtime") and s.get("mode") == "grow"
                and s["status"] == "draft" and not s.get("growth") and "learning" not in s
                and not s.get("outputPolicy", {}).get("binding"))


def citation(doc, point):
    """A stable name for one quoted position, independent of the edition it is read in."""
    return fingerprint([doc, point["location"], point.get("quote", "")])[:24]


def needs(s):
    """Connect actual decision origins to selected documents. Never project historical examples."""
    from . import wiki_update

    growth = s.get("growth") or {}
    docs = {ref: s["docs"][key] for ref, key in materials.references(s).items() if key in s["docs"]}
    placed, links = s.get("wikiPositions", {}), wiki_update.links(s)
    labels = {item["key"] + "." + p["key"]: item["title"] + "的" + p["label"]
              for item in s["items"].values() if item["kind"] == "object" for p in item["properties"]}
    rows = []
    for item in s["items"].values():
        if item["kind"] != "decision":
            continue
        origin = growth.get("decisionSources", {}).get(item["key"], {})
        locations = []
        for group in ("inputs", "logic"):
            for evidence in origin.get(group, {}).values():
                for point in evidence:
                    if doc := docs.get(point.get("ref")):
                        key = citation(doc["id"], point)
                        page = None if doc.get("superseded") else doc.get("wikiSource")
                        # A citation of an earlier edition is read at the same clause in the current one.
                        locations.extend(placed[key] if key in placed else
                                         [{"page": page, "location": point["location"]}] if page else [])
        locations.extend(links.get(item["key"], ()))
        locations = [dict(pos) for pos in dict.fromkeys(
            (("page", p["page"]), ("location", p["location"])) for p in locations)]
        row = {"id": item["key"], "title": item["title"], "goal": item.get("body", ""), "sources": locations}
        if checks := item.get("review", {}).get("wikiNeeds"):
            row["checks"] = {"terms": checks["terms"], "fields": [labels.get(k, k) for k in checks["fields"]]}
            if checks.get("aliases"):
                row["checks"]["aliases"] = checks["aliases"]
        rows.append(row)
    return rows


def references(db, s, actor):
    lock = s["wiki"]
    data, allowed = knowledge._version(db, actor, s["team"], s["lab"], lock)
    docs = [{key: doc[key] for key in ("id", "name", "edition", "scope", "passages")}
            for page, doc in allowed.items() if page in lock["sources"]]
    return {"name": data["name"], "version": data["version"], "sources": docs,
            "needs": s["wikiNeeds"] if "wikiNeeds" in s else needs(s),
            "restricted": len(docs) != len(lock["sources"]), **knowledge.changes(db, lock)}


def edition(store, draft, body, actor):
    """One published edition, the sources chosen from it, and what may never become a project input."""
    selected = body.get("sources")
    digest = body["digest"]
    with store.connection() as db:
        knowledge._access(actor, draft["team"])
        data = knowledge._load(db, draft["team"], draft["lab"], digest)
        grants = knowledge._rights(db, digest)
        knowledge.usable(db, data)
    require(type(selected) is list and selected and all(type(v) is str for v in selected),
            "请选择至少一份用于构建的规范")
    docs = [v for v in data["sources"] if v["id"] in selected and grants[v["id"]] == "team"]
    require(len(docs) == len(selected), "只有本团队可使用的规范能作为发布版的学习材料")
    guards = [{k: doc[k] for k in ("sha", "content", "equivalents")} for doc in data["sources"]]
    reserved = [d for d in [*draft["docs"].values(), *draft["retired"]]
                if d["use"] not in materials.GENERAL and d["use"] != "knowledge"]
    require(not any(equivalent(old, item) for old in reserved for item in guards),
            "知识范围不能含历史案例、试做、样式或验收材料")
    bound = {"book": data["book"], "version": data["version"], "digest": digest,
             "sources": [d["id"] for d in docs]}
    return data, grants, docs, bound, guards


def register(store, draft, book, doc, actor):
    record = materials.prepare(store, draft, {**doc, "use": "standard", "shared": False}, actor,
                               store.attachment(book, doc))
    require(equivalent(record, doc), "所选原文与知识版本不一致")
    record["wikiSource"] = doc["id"]
    return record


def prepare(store, draft, body, actor):
    require(can_bind(draft), "请在保存目标后、开始学习前选择知识版本")
    gates.previous(draft, 1)
    require(body.get("authorized") is True, "请确认允许将选中原文用于团队学习及在运行时按权限查库")
    if body.get("clear") is True:
        require(draft.get("wiki"), "当前未绑定知识库")
        return None
    data, _, docs, bound, guards = edition(store, draft, body, actor)
    return bound, [register(store, draft, data["book"], doc, actor) for doc in docs], guards


def _missing(term):
    return f"锁定知识版本的团队可用原文中未查到必查词“{term}”，请用规范原词重提或请专家核实"


def term_checker(store, s, actor):
    """Check proposed terms using the runtime search, without feeding extra pages into study."""
    lock = s["wiki"]
    reader = knowledge.reader(store, actor, s["team"], s["lab"], lock, team_only=True)

    def verify(terms):
        for term in terms:
            hits = reader(lock, term)["hits"]
            require(any(term.casefold() in h["quote"].casefold() for h in hits), _missing(term))

    return verify


def _logic(items, decision):
    return [c["body"] for c in items.values() if is_logic(c) and c.get("target") == decision["key"]]


def impact(s, card):
    """Expose stale wording on the pending proposal, before its reviewer commits a change."""
    if not s.get("wiki") or not is_logic(card):
        return
    items = {**s["items"], card["id"]: card}
    decision = next((d for d in items.values() if d["kind"] == "decision" and d["key"] == card["target"]), None)
    rule = decision and decision.get("review", {}).get("wikiNeeds")
    if not rule or not rule["terms"]:
        return
    methods = _logic(items, decision)
    return {"item": decision["id"], "terms": [
        {"term": term, "wording": word, "stale": not any(word in method for method in methods)}
        for term in rule["terms"] for word in [rule.get("aliases", {}).get(term, term)]
    ]}


def preview_terms(store, s, change, edits, actor):
    """Use the runtime search before entering the write transaction, without changing the draft."""
    card = change["after"]
    items = {**s["items"], card["id"]: card}
    review_terms({**s, "items": items}, dict(change), edits, lookup=term_checker(store, s, actor))


def review_terms(s, change, edits, *, lookup=None):
    before = change.get("wikiImpact")
    current = impact(s, change["after"])
    require(not before or before == current, "关联的知识需求已变化，请重新提交本次修改")
    if "proposedTerms" in change:
        require(edits == change["proposedTerms"], "必查词提案已变化，请退回后重新提交")
    if edits is None:
        if current:
            stale = [r["term"] for r in current["terms"] if r["stale"]]
            require(not stale, "判断用语已变更，请在复核时更新或移除必查词 " + "、".join(stale))
        return
    require(current and type(edits) is list and len(edits) == len(current["terms"]), "请逐项核对本次必查词")
    decision = s["items"][current["item"]]
    rule = decision["review"]["wikiNeeds"]
    terms, aliases = [], {}
    for prev, edit in zip(current["terms"], edits, strict=True):
        require(type(edit) is dict and edit.get("original") == prev["term"], "请核对原必查词")
        if edit.get("remove") is True:
            require(set(edit) == {"original", "remove"}, "请确认移除的必查词")
            continue
        require(set(edit) == {"original", "term", "wording"} and type(edit["term"]) is str
                and type(edit["wording"]) is str, "请核对判断用语和知识原词")
        terms.append(edit["term"])
        if edit["wording"] != edit["term"]:
            aliases[edit["term"]] = edit["wording"]
    updated = deepcopy(decision)
    if terms or rule["fields"]:
        updated["review"]["wikiNeeds"] = {"terms": terms, "fields": rule["fields"],
                                          **({"aliases": aliases} if aliases else {})}
        check_needs(updated["review"]["wikiNeeds"], _logic(s["items"], decision), decision["review"]["reads"],
                    lookup=lookup)
    else:
        updated["review"].pop("wikiNeeds")
    changed = rule != updated["review"].get("wikiNeeds")
    require(changed or "proposedTerms" not in change, "请先修改需要调整的必查词")
    if changed:
        change["wikiBefore"] = deepcopy(rule)
    s["items"][decision["id"]] = updated
    change["wikiImpact"] = current
    change["wikiTerms"] = deepcopy(edits)


def restore_terms(s, items, chain):
    """Reapply a wording change and its approved search terms as one edit after learning again."""
    edits = [c for c in chain if "wikiBefore" in c]
    if not edits:
        return True
    target = edits[-1]["wikiImpact"]["item"]
    prior = s["items"].get(target, {}).get("review")
    incoming = items.get(target, {}).get("review")
    if not prior or not incoming:
        return False
    approved = prior.get("wikiNeeds")
    if incoming.get("wikiNeeds") == approved:
        return True
    if not any(incoming.get("wikiNeeds") == c["wikiBefore"] for c in edits):
        return False
    if approved:
        incoming["wikiNeeds"] = deepcopy(approved)
    else:
        incoming.pop("wikiNeeds")
    return True


def check(db, s, actor, *, definition=False):
    if lock := s.get("wiki"):
        knowledge.usable(db, lock)
        _, allowed = knowledge._version(db, actor, s["team"], s["lab"], lock)
        rights = knowledge._rights(db, lock["digest"])
        require(all(k in allowed and rights[k] == "team" for k in lock["sources"]),
                "构建依据已撤销或不再向团队开放，请核对知识授权")
        if definition:
            # Recheck under the writer lock. Never let developer-only results become team requirements.
            # A merged change answers for its own decision. Confirming the draft covers all of them.
            terms = set()
            for item in s["items"].values():
                if (item["kind"] == "decision" and (definition is True or item["key"] in definition)
                        and (rule := item.get("review", {}).get("wikiNeeds"))):
                    check_needs(rule, _logic(s["items"], item), item["review"]["reads"])
                    terms.update(rule["terms"])
            for term in sorted(terms):
                require(any(term.casefold() in p["text"].casefold() for key, d in allowed.items()
                            if rights[key] == "team" for p in d["passages"]), _missing(term))


def apply(db, s, actor, prepared):
    require(can_bind(s), "当前草稿不允许更换知识库")
    for doc in list(s["docs"].values()):
        if "wikiSource" in doc:
            doc["withdrawn"] = {"actor": actor.name, "time": now(), "why": "变更构建引用"}
            s["retired"].append(s["docs"].pop(doc["id"]))
    if not prepared:
        s.pop("wiki")
        s.pop("wikiGuards")
        return "取消引用知识版本"
    s["wiki"], references, s["wikiGuards"] = prepared
    check(db, s, actor)
    for doc in references:
        materials.validate(s, doc)
        s["docs"][doc["id"]] = doc
    return f"引用 K{s['wiki']['version']} · 构建使用 {len(references)} 份规范"
