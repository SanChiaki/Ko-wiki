"""Team-owned Wiki editions. Drafts and projects bind an immutable edition, never a path."""

from __future__ import annotations

import json
import secrets
import tempfile
from contextlib import nullcontext
from pathlib import Path

from ..agent import dsh, wiki_review
from ..agent.artifacts.scene import short
from ..agent.authoring import library
from ..agent.separation import equivalent
from ..ontology import require
from ..source_catalog import Attachment, relative_name
from ..sources import fingerprint
from ..wiki import editions
from . import providers
from .accounts import Forbidden

SCHEMA = """
CREATE TABLE IF NOT EXISTS wiki_previews(
    token TEXT PRIMARY KEY, team TEXT, lab INTEGER, actor TEXT, data TEXT, time TEXT);
CREATE TABLE IF NOT EXISTS wiki_editions(
    book TEXT, version INTEGER, team TEXT, lab INTEGER, digest TEXT UNIQUE, data TEXT,
    actor TEXT, time TEXT, PRIMARY KEY(book, version));
CREATE INDEX IF NOT EXISTS wiki_team ON wiki_editions(team, lab);
CREATE TABLE IF NOT EXISTS wiki_access(
    digest TEXT, page TEXT, audience TEXT, actor TEXT, time TEXT);
CREATE INDEX IF NOT EXISTS wiki_grant ON wiki_access(digest, page);
CREATE TABLE IF NOT EXISTS wiki_review_withdrawals(
    digest TEXT PRIMARY KEY, actor TEXT NOT NULL, time TEXT NOT NULL, reason TEXT NOT NULL);
"""
WRITES = {"wikiPreview", "wikiPublish", "wikiAccess", "wikiWithdrawReview"}
READS = {"wikiList", "wikiOpen"}
AUDIENCES = ("team", "developers", "off")


def _access(actor, team):
    if not actor or team not in actor.projects or not team.startswith("team-") or len(team) <= 5:
        raise Forbidden("需要当前知识库的团队授权")
    actor.check("developer", "user")


def _check(recheck, actor):
    if recheck() != actor:
        raise Forbidden("当前授权已改变，请重新打开知识中心")


def _load(db, team, lab, digest):
    row = db.execute("SELECT * FROM wiki_editions WHERE digest=? AND team=? AND lab=?",
                     (digest, team, lab)).fetchone()
    if not row:
        raise Forbidden("未获授权或找不到这个知识版本")
    data = json.loads(row["data"])
    require(fingerprint(data) == row["digest"] and all(data[k] == row[k] for k in ("book", "version", "team", "lab")),
            "知识库版本与登记摘要不符")
    return data


def _rights(db, digest):
    return {r["page"]: r["audience"] for r in db.execute(
        "SELECT page,audience FROM wiki_access WHERE digest=? ORDER BY rowid", (digest,))}


def _visible(rights, actor, doc):
    return rights.get(doc["id"]) == "team" or (
        rights.get(doc["id"]) == "developers" and actor.role == "developer")


def _header(data):
    return {key: data[key] for key in ("book", "name", "team", "version")}


def read(db, body, actor, lab):
    actor.check("developer", "user")
    teams = [t for t in actor.projects if t.startswith("team-") and len(t) > 5]
    if body["op"] == "wikiList":
        editable = actor.role == "developer"
        books = []
        for team in teams:
            for row in db.execute(
                """SELECT book, version, team, digest, json_extract(data,'$.name') AS name,
                   time FROM wiki_editions WHERE team=? AND lab=? ORDER BY rowid DESC""", (team, lab)
            ):
                if editable or "team" in _rights(db, row["digest"]).values():
                    books.append({**dict(row), **changes(db, row)})
        return {"books": books, "canEdit": editable, "teams": teams,
                "studyTeams": [t for t in teams if editable and dsh.configured() and providers.builder_allowed(t)]}
    team, digest = body["team"], body["digest"]
    _access(actor, team)
    data = _load(db, team, lab, digest)
    rights = _rights(db, digest)
    visible = [{k: doc[k] for k in ("id", "name", "edition", "scope", "passages", "notes") if k in doc}
               | {"audience": rights[doc["id"]]} for doc in data["sources"]
               if actor.role == "developer" or _visible(rights, actor, doc)]
    if not visible:
        raise Forbidden("没有可供查看的知识页")
    withdrawn = db.execute("SELECT actor,time,reason FROM wiki_review_withdrawals WHERE digest=?",
                           (digest,)).fetchone()
    return {**_header(data), **changes(db, data), "sources": visible,
            "digest": digest, "reviewPrevious": data["reviewPrevious"] and not withdrawn,
            **({"withdrawal": dict(withdrawn)} if withdrawn and actor.role == "developer" else {})}


def _preview(store, body, actor, lab, recheck):
    from ..builder.materials import raw_bytes
    from .store import encode, now, uid

    require(body.get("authorized") is True, "请核对资料与共享范围并确认授权")
    team = body["team"]
    _access(actor, team)
    study = body.get("analyze") is True
    if study:
        require(dsh.configured() and providers.builder_allowed(team), "当前团队没有开通模型通读")
    parent, keep = body.get("base"), body.get("keep", [])
    require(isinstance(keep, list) and (parent or not keep), "请选择要沿用的知识版本")
    sources, rights = [], {}
    version = 1
    if parent:
        with store.connection() as db:
            previous = _load(db, team, lab, parent)
            prior = _rights(db, parent)
        book, name = previous["book"], previous["name"]
        version = previous["version"] + 1
        sources = [d for d in previous["sources"] if d["id"] in keep]
        require(len(sources) == len(keep), "所选条款不属于该知识版本")
        rights.update({d["id"]: prior[d["id"]] for d in sources})
    else:
        book, name = uid("wiki"), short(body.get("name"), 72)
    incoming = body.get("sources")
    require(isinstance(incoming, list) and 1 <= len(incoming)+len(sources) <= 32, "每一版请选择 1 至 32 份规范")
    require(incoming or (parent and len(sources) < len(previous["sources"])), "没有知识变更")
    for row in incoming:
        _check(recheck, actor)
        filename, data = relative_name(row.get("name")), row.get("data")
        item = data if isinstance(data, Attachment) else Attachment.from_bytes(filename, raw_bytes(data))
        require(item.name == filename, "资料名称不匹配")
        doc = library.source(item, edition=row.get("edition"), scope=row.get("scope"))
        require(not any(equivalent(doc, other) or (doc["name"], doc["edition"]) ==
                        (other["name"], other["edition"]) for other in sources), "内容或同名版次已存在")
        audience = row.get("audience")
        require(audience in AUDIENCES, "请指定可使用该规范的范围")
        if study:
            doc["notes"] = library.study(doc)
        store.put_input(book, item)
        rights[doc["id"]] = audience
        sources.append(doc)
    require(not body.get("reviewPrevious") or parent, "首版无需复核旧版本")
    packet = {
        "book": book, "name": name, "team": team, "lab": bool(lab), "version": version,
        "sources": sources, "rights": rights, "base": parent,
        "reviewPrevious": bool(parent and body.get("reviewPrevious") is True),
    }
    require(len(encode(packet).encode()) <= 3_000_000, "知识版本过大，请按领域拆分")
    token = secrets.token_hex(24)
    with store.connection(write=True) as db:
        _check(recheck, actor)
        db.execute("DELETE FROM wiki_previews WHERE team=? AND lab=? AND actor=?", (team, lab, actor.name))
        db.execute("INSERT INTO wiki_previews VALUES(?,?,?,?,?,?)", (token, team, lab, actor.name, encode(packet), now()))
    return {**_header(packet), "reviewPrevious": packet["reviewPrevious"], "token": token, "sources": [{**d, "audience": rights[d["id"]]} for d in sources]}


def _pending(db, token, actor, lab):
    row = db.execute("SELECT * FROM wiki_previews WHERE token=? AND lab=? AND actor=?",
                     (token, lab, actor.name)).fetchone()
    require(row, "预览已更新，请重新核对")
    _access(actor, row["team"])
    return json.loads(row["data"])


def write(store, body, actor, lab, recheck):
    from .store import encode, now

    actor.check("developer")
    if body["op"] == "wikiPreview":
        return _preview(store, body, actor, lab, recheck)
    require(body.get("checked") is True, "请先核对条款和授权范围")
    if body["op"] == "wikiWithdrawReview":
        team, digest = body["team"], body["digest"]
        _access(actor, team)
        reason = short(body.get("reason"), 500)
        with store.connection(write=True) as db:
            _check(recheck, actor)
            data = _load(db, team, lab, digest)
            require(data["reviewPrevious"], "该版本没有发起强制复核")
            require(not db.execute("SELECT 1 FROM wiki_review_withdrawals WHERE digest=?", (digest,)).fetchone(),
                    "该版本的强制复核已撤销，请刷新后核对")
            db.execute("INSERT INTO wiki_review_withdrawals VALUES(?,?,?,?)", (digest, actor.name, now(), reason))
            return {"digest": digest}
    if body["op"] == "wikiAccess":
        team, digest, page = body["team"], body["digest"], body["page"]
        _access(actor, team)
        with store.connection(write=True) as db:
            _check(recheck, actor)
            data = _load(db, team, lab, digest)
            require(any(x["id"] == page for x in data["sources"]), "来源不属于所选版本")
            require(body.get("audience") in AUDIENCES and _rights(db, digest)[page] == body.get("before"),
                    "授权已变化，请刷新后重试")
            db.execute("INSERT INTO wiki_access VALUES(?,?,?,?,?)", (digest, page, body["audience"], actor.name, now()))
            return {"digest": digest}
    token = body["token"]
    with store.connection() as db:
        packet = _pending(db, token, actor, lab)
    data = {k: v for k, v in packet.items() if k not in ("rights", "base")}
    rights, book = packet["rights"], packet["book"]
    for doc in data["sources"]:
        store.attachment(book, doc).verify()
    folder = store.root / "wiki-editions"
    folder.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as stage:
        root = Path(stage) / "knowledge"
        data["pages"] = editions.publish(root, data["sources"])
        key = fingerprint(data)
        with store.connection(write=True) as db:
            _check(recheck, actor)
            require(_pending(db, token, actor, lab) == packet, "预览内容已改变")
            last = db.execute("SELECT digest FROM wiki_editions WHERE book=? ORDER BY version DESC LIMIT 1",
                              (book,)).fetchone()
            require((last["digest"] if last else None) == packet["base"], "知识库已有新版，请刷新后重新预览")
            if last:
                before = _rights(db, last["digest"])
                require(all(before[k] == v for k, v in rights.items() if k in before),
                        "已有来源的授权已变化，请重新核对")
            db.execute("INSERT INTO wiki_editions VALUES(?,?,?,?,?,?,?,?)",
                       (book, data["version"], data["team"], lab, key, encode(data), actor.name, now()))
            db.executemany("INSERT INTO wiki_access VALUES(?,?,?,?,?)",
                           [(key, page, value, actor.name, now()) for page, value in rights.items()])
            db.execute("DELETE FROM wiki_previews WHERE token=?", (token,))
            root.rename(folder / key)
    return {**_header(data), "digest": key}


def changes(db, lock):
    """Edition substitution is never implicit. Only the maintainer can flag old rules as obsolete."""
    row = db.execute(
        """SELECT max(e.version) latest,
                  max(w.digest IS NULL AND json_extract(e.data,'$.reviewPrevious')) mandatory
           FROM wiki_editions e LEFT JOIN wiki_review_withdrawals w ON w.digest=e.digest
           WHERE e.book=? AND e.version>?""", (lock["book"], lock["version"])
    ).fetchone()
    return {"latest": row["latest"], "mustReview": bool(row["mandatory"])}


def usable(db, lock):
    require(not changes(db, lock)["mustReview"], "维护者已标记旧版规范须复核。原稿已保留，请核实新版后另行发布")


def _version(db, actor, team, lab, lock):
    _access(actor, team)
    row = db.execute("SELECT role,projects FROM users WHERE name=?", (actor.name,)).fetchone()
    if row and (row["role"] != actor.role or team not in json.loads(row["projects"])):
        raise Forbidden("知识授权已变化")
    data = _load(db, team, lab, lock["digest"])
    require(data["book"] == lock["book"] and data["version"] == lock["version"]
            and set(lock["sources"]) <= data["pages"].keys(), "知识版本与引用不符")
    grants = _rights(db, lock["digest"])
    allowed = {d["id"]: d for d in data["sources"] if _visible(grants, actor, d)}
    return data, allowed


def reader(store, actor, team, lab, lock, *, historical=False, team_only=False, transaction=None):
    """Return a capability for exactly one edition. No source text lives in the Agent package."""
    def resolve(requested, select, value):
        require(requested == lock, "请使用锁定的知识版本")
        with (nullcontext(transaction) if transaction is not None else store.connection()) as db:
            if not historical:
                usable(db, lock)
            data, allowed = _version(db, actor, team, lab, lock)
            if team_only:
                grants = _rights(db, lock["digest"])
                allowed = {k: v for k, v in allowed.items() if grants[k] == "team"}
        root = store.root / "wiki-editions" / lock["digest"]
        hits = select(root, data["pages"], allowed, value) if allowed else []
        return {"digest": lock["digest"], "restricted": len(allowed) != len(data["sources"]), "hits": hits}

    def lookup(requested, query):
        return resolve(requested, editions.lookup, short(query, 120))

    def reopen(requested, anchors):
        return resolve(requested, editions.reopen, anchors)

    lookup.reopen = reopen
    return lookup


def _checks(project, visible):
    """Show which active judgment needs a project fact or a readable clause, never a hidden page."""
    for key in project["agentReview"]["active"]:
        row = project["records"][key]
        for check in row.get("wikiChecks", ()):
            if "term" in check:
                condition = check["term"]
            elif "fact" in check:
                fact = project["records"][check["fact"]]
                condition = f'{fact["label"]} · {fact["value"]}'
            else:
                condition = check["field"] + " · 缺少项目取值"
            yield {"id": key, "label": row["label"], "condition": condition,
                   **({"review": check["review"], "fact": check["fact"]} if check.get("review") else {}),
                   "covered": bool(visible.intersection(check["refs"]))}


def check_run(store, db, actor, team, lab, run, *, final=None, answers=None):
    """Recheck after model calls, under the writer lock. A gap grants no new disclosure."""
    if not (lock := run.get("wiki")):
        require(not answers, "当前稿件没有待确认的知识条件")
        return
    # Only evidence retained by this delivery can block it. Older receipts and
    # free-form answers lack a scoped evidence list and keep the stricter check.
    receipts = run.get("wikiEvidence")
    if receipts is None:
        receipts = [step["wiki"] for step in run["steps"] if "wiki" in step]
    usable(db, lock)
    hits = {h["page"] for row in receipts for h in row["hits"]}
    if final is not None:
        # A human edit may have changed which records are in the checked PPT.
        # A previously unused search hit does not count as a verified citation.
        available = {(h["ref"], h["page"]) for row in receipts if row["status"] == "found" for h in row["hits"]}
        used = {(w["ref"], w["page"]) for k in final["agentReview"]["active"]
                for w in final["records"][k].get("wikiRefs", ())}
        require(used and used <= available and all(c["covered"] or c.get("review") == "missing"
                                                   for c in _checks(final, {ref for ref, _ in used})),
                "当前交付判断的条款仍需查证，请复核后再定稿")
        hits = {page for _, page in used}
    if hits:
        data, allowed = _version(db, actor, team, lab, lock)
        if not hits <= allowed.keys():
            missing = hits - allowed.keys()
            refs = dict.fromkeys(h["ref"] for row in receipts for h in row["hits"] if h["page"] in missing)
            raise Forbidden("知识授权已变化，请重新查证 " + "、".join(list(refs)[:8]))
        editions.verify(store.root / "wiki-editions" / lock["digest"], data["pages"], hits)
    if final is not None:
        from ..agent.wiki import Lookup

        lookup = Lookup(lock, reader(store, actor, team, lab, lock, transaction=db))
        questions = wiki_review.questions(final, final["agentReview"]["active"], run, lookup)
        require({q["record"] for q in questions} == set(run.get("wikiReview", ())),
                "稿件涉及的判断已变化，请按新范围改稿")
        return wiki_review.confirm(questions, answers if answers is not None else [])


def trace(store, actor, project):
    """Earlier results stay readable. Quotes are collected afresh with the viewer's grant."""
    from ..agent.tools import substituted_expression
    from ..agent.wiki import Lookup, history

    sel, run = project["selection"], project["agentRun"]
    lock = sel["wiki"]
    lookup = Lookup(lock, reader(store, actor, sel["team"], project["demo"], lock, historical=True))
    receipts = history(run)
    queries = [lookup.reveal(row) for row in receipts]
    used, calculations = {}, {}
    for k in project["agentReview"]["active"]:
        row = project["records"].get(k, {})
        if row.get("formula"):
            calculations[k] = substituted_expression(row, project["records"])
        for citation in row.get("wikiRefs", []):
            used.setdefault(citation["ref"], []).append({"id": k, "label": row["label"], "why": row["logic"]})
    for row, query in zip(receipts, queries, strict=True):
        query["records"] = list(dict.fromkeys(u["id"] for h in row["hits"] for u in used.get(h["ref"], ())
                                             if row["status"] == "found"))
        for hit in query["hits"]:
            hit["used"] = [] if "matched" in hit else used.get(hit["ref"], [])
            hit["building"] = hit["page"] in lock["sources"]
    with store.connection() as db:
        update = changes(db, lock)
    visible = {h["ref"] for q in queries for h in q["hits"] if h["used"]}
    if "wikiEvidence" in run:
        visible.intersection_update(h["ref"] for r in run["wikiEvidence"] for h in r["hits"])
    checks = list(_checks(project, visible))
    questions = wiki_review.questions(project, project["agentReview"]["active"], run, lookup) if run.get("wikiReview") else []
    final = project.get("finalization") or {}
    if final.get("basis") == project["agentReview"]["basis"] and final.get("run") == run["id"]:
        confirmed = {a["id"]: a for a in final.get("wikiDecisions", [])}
        for q in questions:
            if q["available"] and q["id"] in confirmed:
                q["confirmed"] = confirmed[q["id"]]
    gap = (not used or not used.keys() <= visible or any(not q["available"] for q in questions)
           or any(not c["covered"] and not (questions and c.get("review") == "missing") for c in checks))
    if (questions and not gap and not update.get("mustReview") and final.get("actor") == actor.name
            and final.get("basis") != project["agentReview"]["basis"]
            and final.get("scopeBasis") == wiki_review.scope_basis(project)):
        prior = {(a["record"], a["fact"], a.get("group")): a for a in final.get("wikiDecisions", [])}
        for q in questions:
            if answer := prior.get((q["record"], q["fact"], q["group"])):
                q["previous"] = {"choice": answer["choice"], "why": answer["why"]}
    return {**update, "version": lock["version"], "queries": queries, "calculations": calculations,
            "checks": checks, "reviews": questions, "gap": gap}
