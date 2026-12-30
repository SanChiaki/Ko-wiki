"""A business ontology that several Agents reference by an exact version.

It holds objects, properties and the relations between objects. Decisions, rules, actions
and delivery requirements stay with each Agent. An Agent keeps the shared definitions
unchanged under `business.<id>` and may add its own objects, properties and relations.

This module has no workspace, account or model. The Studio and any other host share it.
"""

from __future__ import annotations

import json
import re
from copy import deepcopy

from ...ontology import Catalog, require, text
from ...sources import fingerprint
from . import evolution
from .evolution.operations import TYPES, Edits, inventory

FORMAT = "ko-ontology/1"
MODULE = "business"
OWN = (MODULE, "extension")
ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}")
OBJECT = ("label", "identity", "description")
PROPERTY = ("label", "type", "unit", "description")
NAMES = {"label": "名称", "identity": "唯一标识", "description": "含义", "type": "类型", "unit": "单位",
         "qualification": "适用条件"}
EMPTY = {"objects": {}, "relations": []}
MEASURE = {"type", "unit"}
LEARN = """
sharedOntology 是团队已发布的共用本体，其中的对象、属性和关系直接可用，会原样保留。不要重复、改名或改写。
objects 只写本次交付另外需要的对象。共用对象缺少属性时，在 objects 中用它的原 id，只写 id 和新增的 fields。
relations 只写另外需要的关系，两端可以是共用对象。不需要补充时两个数组都留空。
"""
KEEP = "\n以下对象来自共用本体，名称、含义和已有属性不能改写，可以新增属性、对象和关系。"


class Measures(ValueError):
    """An Agent's own fields measure something else than the shared ones. A person has to decide on each."""

    def __init__(self, rows):
        self.rows = rows
        super().__init__("这些共用属性与本 Agent 已有属性的类型或单位不同，不会自动改写："
                         + "、".join(r["title"] for r in rows[:6]) + "。请逐项核对")


def _words(value, limit, *, empty=False):
    require(isinstance(value, str) and len(value) <= limit and (empty or text(value)), "本体文字缺失或过长")
    return value.strip()


def _ident(value):
    require(isinstance(value, str) and ID.fullmatch(value), f"本体标识无效 {value!r}")
    return value


def _same(a, b):
    return a.strip().casefold() == b.strip().casefold()


def content(data):
    """Normalize untrusted definitions. Unknown keys fail so that nothing private rides along."""
    require(type(data) is dict and set(data) <= {"objects", "relations"} and type(data.get("objects")) is dict
            and 1 <= len(data["objects"]) <= 150, "本体需要 1 至 150 个对象")
    objects, labels = {}, set()
    for key, row in data["objects"].items():
        require(type(row) is dict and set(row) <= {*OBJECT, "properties"}, "对象含未知字段 " + str(key))
        label = _words(row.get("label"), 180)
        require(label.casefold() not in labels, "对象重名 " + label)
        labels.add(label.casefold())
        props, seen = {}, set()
        require(type(row.get("properties", {})) is dict and len(row.get("properties", {})) <= 180, "属性列表无效 " + label)
        for name, field in row.get("properties", {}).items():
            require(type(field) is dict and set(field) <= set(PROPERTY) and field.get("type") in TYPES,
                    f"属性定义无效 {label} · {name}")
            title = _words(field.get("label"), 100)
            require(title.casefold() not in seen, f"“{label}”有同名属性 {title}")
            seen.add(title.casefold())
            props[_ident(name)] = {"label": title, "type": field["type"],
                                   "unit": _words(field.get("unit", ""), 40, empty=True),
                                   "description": _words(field.get("description", ""), 320, empty=True)}
        # The same minimum as any object an Agent learns, so that every version can be adopted.
        require(text(row.get("identity")) and text(row.get("description")), f"请填写“{label}”的唯一标识和含义")
        objects[_ident(key)] = {"label": label, "identity": _words(row["identity"], 280),
                                "description": _words(row["description"], 5200), "properties": props}
    relations, edges = [], set()
    require(type(data.get("relations", [])) is list and len(data.get("relations", [])) <= 1000, "关系列表无效")
    for row in data.get("relations", []):
        require(type(row) is dict and set(row) <= {"from", "to", "label", "qualification"}, "关系含未知字段")
        require(row.get("from") in objects and row.get("to") in objects and row["from"] != row["to"],
                "关系的两端必须是本体内的不同对象")
        edge = {"from": row["from"], "to": row["to"], "label": _words(row.get("label"), 180),
                "qualification": _words(row.get("qualification", ""), 5200, empty=True)}
        require(relation(edge) not in edges, "关系重复 " + edge["label"])
        edges.add(relation(edge))
        relations.append(edge)
    result = {"objects": objects, "relations": sorted(relations, key=relation)}
    Catalog({MODULE: module(result)}, {})
    return result


def read(path):
    """A shared ontology exchanged as a file, for hosts without a workspace."""
    require(path.is_file() and path.stat().st_size <= 3_000_000, "共用本体文件不存在或过大")
    return content(json.loads(path.read_text("utf-8-sig")))


def module(data):
    return {
        "module": MODULE,
        "objects": {k: {**{n: o[n] for n in OBJECT}, "properties": {
            p: {n: v for n, v in f.items() if n in ("label", "type") or v} for p, f in o["properties"].items()}}
            for k, o in data["objects"].items()},
        "links": [{"name": "shared-" + _edge(r), "label": r["label"], "qualification": r["qualification"],
                   "from": r["from"], "to": r["to"]} for r in data["relations"]],
    }


def digest(data):
    return fingerprint([FORMAT, data])


def relation(row):
    """The label is part of the meaning. Two objects may have several distinct relations."""
    return row["from"], row["to"], row["label"].strip()


def _edge(row):
    return fingerprint(relation(row))[:16]


def _local(address):
    return address.partition(".")[2]


def _objects(items):
    found = {}
    for card in items.values():
        if card["kind"] == "object":
            name = _local(card["key"])
            require(name not in found, "两个对象使用了相同标识，请先合并 " + card["title"])
            found[name] = card
    return found


def _relations(items):
    objects = {c["key"] for c in items.values() if c["kind"] == "object"}
    return [c for c in items.values() if c["kind"] == "relation" and {c["start"], c["target"]} <= objects]


def _definition(card):
    return {"label": card["title"], "identity": card.get("identity", ""), "description": card["body"],
            "properties": {p["key"]: {n: p.get(n) or "" for n in PROPERTY} for p in card.get("properties", [])}}


def extract(items, selected=None):
    """Take objects, and the relations inside the selection, out of an Agent's definition."""
    objects = _objects(items)
    keep = set(objects) if selected is None else {_local(k) if "." in k else k for k in selected}
    require(keep and keep <= objects.keys(), "请选择这个 Agent 中已有的对象")
    rows = {}
    for card in _relations(items):
        edge = {"from": _local(card["start"]), "to": _local(card["target"]), "label": card["title"],
                "qualification": card["body"]}
        if {edge["from"], edge["to"]} <= keep:
            rows.setdefault(relation(edge), edge)
    return content({"objects": {k: _definition(c) for k, c in objects.items() if k in keep},
                    "relations": list(rows.values())})


def _renamed(left, right):
    """A relation has no identity of its own. The only one replaced between the same two ends was renamed."""
    lost, found = {}, {}
    for side, other, table in ((left, right, lost), (right, left, found)):
        for key in side.keys() - other.keys():
            table.setdefault(key[:2], []).append(key)
    return {rows[0]: found[ends][0] for ends, rows in lost.items() if len(rows) == len(found.get(ends, ())) == 1}


def diff(old, new):
    """Per-definition changes. The row of a renamed relation keeps the id of the old one."""
    rows = []

    def compare(kind, key, before, after, title):
        if before != after:
            fields = [n for n in (before or after) if n != "properties" and before and after and before[n] != after[n]]
            rows.append({"id": kind + ":" + key, "kind": kind, "title": title, "before": before, "after": after,
                         "op": "add" if before is None else "delete" if after is None else "modify", "fields": fields})

    for key in dict.fromkeys([*old["objects"], *new["objects"]]):
        a, b = old["objects"].get(key), new["objects"].get(key)
        flat = [{n: o[n] for n in OBJECT} if o else None for o in (a, b)]
        compare("object", key, *flat, (b or a)["label"])
        left, right = (o["properties"] if o else {} for o in (a, b))
        for name in dict.fromkeys([*left, *right]):
            compare("property", key + "." + name, left.get(name), right.get(name),
                    (b or a)["label"] + " · " + (right.get(name) or left[name])["label"])
    left, right = ({relation(r): r for r in data["relations"]} for data in (old, new))
    renamed = _renamed(left, right)
    for key in dict.fromkeys([*left, *right]):
        if key in renamed.values():
            continue
        before, after = left.get(key), right.get(renamed.get(key, key))
        row = after or before
        ends = [(new["objects"].get(row[s]) or old["objects"][row[s]])["label"] for s in ("from", "to")]
        compare("relation", _edge(before or after), before, after, f"{ends[0]} {row['label']} {ends[1]}")
    return rows


def breaking(rows):
    """Additions keep every existing reference valid. Anything else needs a new major version."""
    return any(r["op"] != "add" for r in rows)


def _drift(items, data):
    objects = _objects(items)
    for key, shared in data["objects"].items():
        card = objects.get(key)
        if not card or card["key"] != MODULE + "." + key:
            yield f"缺少共用对象“{shared['label']}”"
            continue
        own = _definition(card)
        for name in OBJECT:
            if own[name] != shared[name]:
                yield f"共用对象“{shared['label']}”的{NAMES[name]}已改变"
        for name, field in shared["properties"].items():
            if name not in own["properties"]:
                yield f"缺少共用属性“{shared['label']} · {field['label']}”"
            elif own["properties"][name] != field:
                yield f"共用属性“{shared['label']} · {field['label']}”已改变"
        titles = {f["label"].casefold() for f in shared["properties"].values()}
        for name in own["properties"].keys() - shared["properties"].keys():
            if own["properties"][name]["label"].strip().casefold() in titles:
                yield f"“{shared['label']}”已有共用属性“{own['properties'][name]['label']}”，请直接使用"
    labels = {o["label"].strip().casefold(): k for k, o in data["objects"].items()}
    for key, card in objects.items():
        if key not in data["objects"] and card["title"].strip().casefold() in labels:
            yield f"“{card['title']}”已在共用本体中，请直接使用"
    current = {relation({"from": _local(c["start"]), "to": _local(c["target"]), "label": c["title"]}): c["body"]
               for c in _relations(items)}
    for row in data["relations"]:
        ends = " · ".join(data["objects"][row[s]]["label"] for s in ("from", "to"))
        if relation(row) not in current:
            yield f"缺少共用关系“{ends} · {row['label']}”"
        elif current[relation(row)] != row["qualification"]:
            yield f"共用关系“{ends} · {row['label']}”的适用条件已改变"


def check(items, data):
    """An Agent may add to a shared ontology, never redefine it."""
    errors = list(_drift(items, data))
    require(not errors, "、".join(errors[:8]) + "。共用定义只能向本体维护人提修改建议")


def extensions(items, data):
    """What this Agent defines beyond the shared version. Suggestions are taken from here.

    `parts` is the whole definition behind a title. Its digest lets a host tell whether the
    definition that a person chose is still the one in the draft.
    """
    rows = []

    def add(kind, ident, title, parts):
        rows.append({"kind": kind, "id": ident, "title": title, "parts": parts, "digest": fingerprint(parts)})

    for key, card in _objects(items).items():
        shared, own = data["objects"].get(key), _definition(card)
        if not shared:
            add("object", card["key"], card["title"], listing({"objects": {key: own}, "relations": []}))
            continue
        for name, field in own["properties"].items():
            if name not in shared["properties"]:
                title = card["title"] + " · " + field["label"]
                add("property", card["key"] + "." + name, title,
                    [{"id": f"property:{key}.{name}", "kind": "property", "title": title, "definition": field}])
    known = {relation(r) for r in data["relations"]}
    titles = {c["key"]: c["title"] for c in items.values() if c["kind"] == "object"}
    for card in _relations(items):
        edge = {"from": _local(card["start"]), "to": _local(card["target"]), "label": card["title"], "qualification": card["body"]}
        if relation(edge) not in known:
            title = f"{titles[card['start']]} {card['title']} {titles[card['target']]}"
            # The ends belong to the id. Another end makes another relation, a new label does not.
            add("relation", card["id"], title, [{"id": "relation:" + fingerprint([card["id"], edge["from"], edge["to"]])[:16],
                                                 "kind": "relation", "title": title, "definition": edge}])
    return rows


def proposal(items, data, selected):
    """Merge chosen extensions into the shared content. A chosen relation needs both its objects."""
    available = {r["id"]: r for r in extensions(items, data)}
    require(type(selected) is list and selected and len(set(selected)) == len(selected)
            and set(selected) <= available.keys(), "请选择本 Agent 自己补充的定义")
    result = deepcopy(data)
    objects = _objects(items)
    for key in selected:
        row = available[key]
        if row["kind"] == "object":
            result["objects"][_local(key)] = _definition(objects[_local(key)])
        elif row["kind"] == "property":
            owner, _, name = key.rpartition(".")
            result["objects"][_local(owner)]["properties"][name] = _definition(objects[_local(owner)])["properties"][name]
        else:
            card = items[key]
            result["relations"].append({"from": _local(card["start"]), "to": _local(card["target"]),
                                        "label": card["title"], "qualification": card["body"]})
    return content(result)


def _outline(items):
    """An Agent's whole business ontology in the shared format, including what is only its own."""
    return {"objects": {k: _definition(c) for k, c in _objects(items).items()}, "relations": [
        {"from": _local(c["start"]), "to": _local(c["target"]), "label": c["title"], "qualification": c["body"]}
        for c in _relations(items)]}


def _found(data, kind, key, edge=None):
    """The definition that a row of `diff` names, or None."""
    if kind == "relation":
        return next((r for r in data["relations"] if relation(r) == relation(edge)), None)
    owner, _, name = key.partition(".")
    row = data["objects"].get(owner)
    if kind == "object" or not row:
        return {n: row[n] for n in OBJECT} if row else None
    return row["properties"].get(name)


def _around(row):
    """The objects without which a row of `diff` has no meaning."""
    kind, _, key = row["id"].partition(":")
    edge = row["after"] or row["before"]
    return {edge["from"], edge["to"]} if kind == "relation" else {key.partition(".")[0]}


def _created(rows):
    return {r["id"].partition(":")[2] for r in rows if r["kind"] == "object" and r["op"] == "add"}


def _replay(rows, target):
    """Apply rows of `diff` to another version. The caller has already checked that each one fits."""
    objects = deepcopy(target["objects"])
    edges = {relation(r): r for r in target["relations"]}
    for row in rows:
        key, after = row["id"].partition(":")[2], row["after"]
        if row["kind"] == "relation":
            if row["before"]:
                edges.pop(relation(row["before"]), None)
            if after:
                edges[relation(after)] = after
        elif row["kind"] == "object":
            if after:
                objects[key] = {**after, "properties": objects.get(key, {}).get("properties", {})}
            else:
                objects.pop(key, None)
    for row in rows:
        owner, _, name = row["id"].partition(":")[2].partition(".")
        if row["kind"] == "property" and owner in objects:
            if row["after"]:
                objects[owner]["properties"][name] = row["after"]
            else:
                objects[owner]["properties"].pop(name, None)
    return content({"objects": objects, "relations": list(edges.values())})


def revision(before, after, data):
    """Turn a reviewed proposal on a draft into a suggestion, as a whole or not at all.

    Sending only the parts that happen to fit would change the meaning. A moved field would
    reach the maintainer as a plain removal.
    """
    rows = diff(_outline(before), _outline(after))
    reach = data["objects"].keys() | _created(rows)
    fits, own = [], []
    for row in rows:
        kind, _, key = row["id"].partition(":")
        known = row["op"] == "add" or _found(data, kind, key, row["before"])
        (fits if known and (row["op"] == "delete" or _around(row) <= reach) else own).append(row)
    require(fits, "这次修改没有涉及共用定义")
    require(not own, "这组提案还改了本 Agent 自有的定义，无法整组提给维护人："
            + "、".join(r["title"] for r in own[:6]) + "。请分成两组，或打开共用定义直接修改后再提")
    return _replay(rows, data)


def private(before, after):
    """What a proposal also changes in the Agent's judgements. A shared ontology never holds these."""
    old, new = inventory(before), inventory(after)
    rows = []
    for row in evolution.diff(old, new):
        nodes, node = (new, row["after"]) if row["after"] else (old, row["before"])
        shared = row["kind"] in ("object", "property") or row["kind"] == "relation" and all(
            nodes[node[side]]["kind"] == "object" for side in ("start", "target"))
        if not shared:
            rows.append(node["label"])
    return list(dict.fromkeys(rows))


def _stale(rows, base, current):
    """Why a suggested row no longer fits. Comparing the same definition on both sides is not enough.

    A property or relation takes its meaning from its objects. When one side redefines an object while
    the other changes what hangs on it, neither author has seen the result, whichever came first.
    """
    others = diff(base, current)
    theirs, ours = ({r["id"]: r for r in side} for side in (others, rows))

    def apart(side, other):
        return [r for r in side if r["id"] not in other or other[r["id"]]["after"] != r["after"]]

    moved = {r["id"].partition(":")[2]: r for r in apart(others, ours) if r["kind"] == "object" and r["op"] == "modify"}
    hung = set().union(*(_around(r) for r in apart(others, ours) if r["kind"] != "object"))
    reach = current["objects"].keys() | _created(rows)
    for row in apart(rows, theirs):
        kind, _, key = row["id"].partition(":")
        if row["id"] in theirs:
            yield row, "已删除" if theirs[row["id"]]["after"] is None else "已被另行修改"
        elif kind == "object":
            if row["op"] != "add" and key in hung:
                yield row, "它的属性或关系已有变化"
        elif changed := [moved[k] for k in sorted(_around(row) & moved.keys())]:
            yield row, "、".join(f"“{r['before']['label']}”的{'、'.join(NAMES[n] for n in r['fields'])}已修改" for r in changed)
        elif row["after"] is None:
            continue
        elif not _around(row) <= reach:
            yield row, "所属对象或关系一端已删除"
        elif kind == "relation" and _found(current, kind, key, row["after"]) not in (None, row["after"], row["before"]):
            yield row, "已有同名关系"


def merge(base, proposed, current):
    """Replay a suggestion made on an older version. Refuse to choose between two edits of one item."""
    rows = diff(base, proposed)
    clash = [f"{row['title']}（{why}）" for row, why in _stale(rows, base, current)]
    require(not clash, "建议提出后本体又有变化，请退回后按新版重提：" + "、".join(clash[:6]))
    try:
        return _replay(rows, current)
    except ValueError as exc:
        raise ValueError("建议与现在的版本不相容，请退回后按新版重提：" + str(exc)) from exc


def unmet(base, proposed, final):
    """Suggested changes that a version does not contain. Only a change that landed counts as adopted."""
    titles = []
    for row in diff(base, proposed):
        kind, _, key = row["id"].partition(":")
        found = _found(final, kind, key, row["after"] or row["before"])
        landed = found is None if row["after"] is None else found and all(
            found[n] == row["after"][n] for n in row["fields"] or row["after"])
        if landed and kind == "relation" and "label" in row["fields"]:
            landed = _found(final, kind, key, row["before"]) is None
        if not landed:
            titles.append(row["title"])
    return titles


def amend(data, edits):
    """Apply a maintainer's or a suggester's explicit edits. The host allocates ids of additions."""
    result = deepcopy(data)
    require(type(edits) is list and 1 <= len(edits) <= 100, "请填写 1 至 100 项修改")
    edges = {"relation:" + _edge(r): r for r in result["relations"]}
    for edit in edits:
        require(type(edit) is dict and set(edit) <= {"op", "id", "body"} and edit.get("op") in ("set", "delete")
                and isinstance(edit.get("id"), str), "修改内容无效")
        kind, _, key = edit["id"].partition(":")
        body = edit.get("body", {})
        require(kind in ("object", "property", "relation") and type(body) is dict, "请选择对象、属性或关系")
        require(edit["op"] == "delete" or body, "请填写修改内容")
        if kind == "relation":
            old = edges.pop(edit["id"], None)
            require(old or edit["op"] == "set" and not key, "要修改的关系不存在")
            if edit["op"] == "set":
                row = {**(old or {}), **body}
                require({"from", "to", "label"} <= row.keys(), "请填写关系名称和两端对象")
                edges["relation:" + _edge(row)] = row
            continue
        owner, _, name = key.partition(".")
        if kind == "object":
            table = result["objects"]
            require(not name and (edit["op"] == "set" or owner in table), "要修改的对象不存在")
            if edit["op"] == "delete":
                del table[owner]
                edges = {k: r for k, r in edges.items() if owner not in (r["from"], r["to"])}
            else:
                require("properties" not in body, "属性请逐项填写")
                table[owner] = {**table.get(owner, {"properties": {}}), **body}
            continue
        require(owner in result["objects"] and name, "属性所属的对象不存在")
        table = result["objects"][owner]["properties"]
        if edit["op"] == "delete":
            require(name in table, "要删除的属性不存在")
            del table[name]
        else:
            table[name] = {**table.get(name, {}), **body}
    return content({"objects": result["objects"], "relations": list(edges.values())})


def listing(data):
    """Flat rows with the same ids as `diff` and `amend`, for any host's table."""
    return [{k: v for k, v in row.items() if k in ("id", "kind", "title")} | {"definition": row["after"]}
            for row in diff(EMPTY, data)]


class _Plan:
    """Translate a change of version into the closed edit language used by ontology evolution.

    The migration there already refuses dangling references, keeps the attribution of each
    untouched decision and lists the ones that a change reaches. Only addresses are fixed here.
    """

    def __init__(self, items, old, new, accept=()):
        self.base, self.old, self.new = inventory(items), old, new
        self.accept, self.replaced, self.conflicts, self.withdrawn = set(accept), [], [], set()
        self.cards, self.items = _objects(items), items
        self.edits, self.assigned, self.notes = [], {}, []
        self.confirmed = set()

    def _new(self, op, kind, sources, address, body):
        handle = "+" + str(len(self.assigned) + 1)
        self.assigned[handle] = address
        self.edits.append({"op": op, "kind": kind, "from": sources, "to": [{"id": handle, **body}]})
        return handle

    def _modify(self, kind, key, body):
        patch = {k: v for k, v in body.items() if self.base[key].get(k, "") != v}
        if patch:
            self.edits.append({"op": "modify", "kind": kind, "from": [key], "to": [{"id": key, **patch}]})
        return patch

    def _note(self, op, title):
        self.notes.append({"op": op, "title": title})

    def _adopt(self, kind, key, title, own, shared, *, twin=False):
        """The Agent's own words give way to the shared ones. A person sees each, and accepts a new measure by name.

        A twin has another identity and only the same name. Merging it cannot convert a measure, renaming it can part them.
        """
        fields = [n for n in shared if own[n] != shared[n]]
        self._note("replace" if fields else "adopt", title)
        if fields:
            row = {"id": kind + ":" + key, "kind": kind, "title": title, "op": "modify",
                   "before": own, "after": shared, "fields": fields}
            if kind == "property" and MEASURE & set(fields) and (twin or row["id"] not in self.accept):
                self.conflicts.append({**row, "choice": "rename" if twin else "accept"})
            else:
                self.replaced.append(row)

    def settle(self):
        if self.conflicts:
            raise Measures(self.conflicts)
        known = {r["id"] for r in self.replaced if MEASURE & set(r["fields"])}
        require(self.accept <= known, "差异已变化，请重新核对类型和单位")

    def _properties(self, source, handle, key, shared):
        """Match the Agent's fields by address first, then by an identical name."""
        own = {p["key"]: p for p in self.cards[_local(source)].get("properties", [])} if source else {}
        words = {n: {f: p.get(f) or "" for f in PROPERTY} for n, p in own.items()}
        free = {n for n in own if n not in shared["properties"]}
        for name, field in shared["properties"].items():
            title = shared["label"] + " · " + field["label"]
            if name in own:
                path = source + "." + name
                if name not in self.old["objects"].get(key, {"properties": {}})["properties"]:
                    self._adopt("property", key + "." + name, title, words[name], field)
                patch = self._modify("property", path, field)
                if patch:
                    self.confirmed.add(path)
                    if MEASURE & patch.keys():
                        self._reaffirm(path)
                continue
            twin = next((n for n in own if n in free and _same(own[n]["label"], field["label"])), None)
            if twin:
                free.discard(twin)
                self._adopt("property", key + "." + name, title, words[twin], field, twin=True)
                self.confirmed.add(source + "." + twin)
                self._new("merge", "property", [source + "." + twin], name, {"owner": handle, **field})
            else:
                self._new("add", "property", [], name, {"owner": handle, **field})

    def _reaffirm(self, path):
        """The rules read the same field in a new unit. Name them, so the reviewer checks each one."""
        for key, row in self.base.items():
            body = {}
            for side in ("reads", "writes"):
                if path in row.get(side, ()) and row["kind"] in ("function", "action", "decision"):
                    body[side] = row[side]
            if any(path in link[side] for link in row.get("bindings", ()) for side in link):
                body["bindings"] = row["bindings"]
            if body:
                edit = next((e for e in self.edits if e["kind"] == row["kind"] and e["from"] == [key]), None)
                if edit:
                    edit["to"][0].update(body)
                else:
                    self.edits.append({"op": "modify", "kind": row["kind"], "from": [key],
                                       "to": [{"id": key, **body}]})
                self._note("recheck", row["label"])

    def objects(self):
        labels = {c["title"].strip().casefold(): k for k, c in self.cards.items()}
        decisions = {_local(k) for k, r in self.base.items() if r["kind"] == "decision"}
        for key, shared in self.new["objects"].items():
            require(key not in decisions, f"本 Agent 的决策与共用对象“{shared['label']}”使用了相同标识，请先调整决策")
            address = MODULE + "." + key
            twin = key if key in self.cards else labels.get(shared["label"].strip().casefold())
            require(twin is None or twin == key or twin not in self.new["objects"],
                    f"“{shared['label']}”的名称与另一个共用对象冲突")
            other = labels.get(shared["label"].strip().casefold())
            require(other in (None, twin) or other in self.new["objects"],
                    f"本 Agent 另有同名对象“{shared['label']}”，请先合并或改名")
            body = {n: shared[n] for n in OBJECT}
            if twin is None:
                handle = self._new("add", "object", [], address, body)
                self._properties(None, handle, key, shared)
                continue
            source = self.cards[twin]["key"]
            if source == address:
                self._modify("object", address, body)
                handle = address
            else:
                handle = self._new("merge", "object", [source], address, body)
            if key not in self.old["objects"]:
                own = _definition(self.cards[twin])
                self._adopt("object", key, shared["label"], {n: own[n] for n in OBJECT}, body)
            self._properties(source, handle, key, shared)

    def _drop(self, kind, key):
        self.edits.append({"op": "delete", "kind": kind, "from": [key], "to": []})

    def removals(self):
        """A withdrawn definition that this Agent still uses becomes its own. It is never lost silently."""
        gone = {r["id"].partition(":")[2]: r for r in diff(self.old, self.new) if r["op"] == "delete"}
        used = set()
        for key, row in self.base.items():
            used.update(p for side in ("reads", "writes") for p in row.get(side, ()))
            used.update(p for link in row.get("bindings", ()) for side in link for p in link[side])
            if row["kind"] == "relation":
                a, b = row["start"], row["target"]
                shared = {_local(a), _local(b)} <= self.old["objects"].keys() and any(
                    relation(r) == (_local(a), _local(b), row["label"].strip()) for r in self.old["relations"])
                if not shared:
                    used.update((a, b))
            elif row["kind"] in ("function", "action", "question") and row.get("target"):
                used.add(row["target"])
        for card in self.items.values():
            used.update(card.get("review", {}).get("wikiNeeds", {}).get("fields", ()))
        kept = set()
        for key in self.old["objects"].keys() - self.new["objects"].keys():
            address, shared = MODULE + "." + key, self.old["objects"][key]
            own = {p["key"] for p in self.cards[key]["properties"]} - shared["properties"].keys()
            if own or any(u == address or u.startswith(address + ".") for u in used):
                kept.add(key)
                self.withdrawn.update((address, *(address + "." + n for n in shared["properties"])))
                self._note("keep", shared["label"])
            else:
                self._drop("object", address)
        for row in gone.values():
            if row["kind"] != "property":
                continue
            owner, _, name = row["id"].partition(":")[2].partition(".")
            if owner not in self.new["objects"]:
                continue
            address = f"{MODULE}.{owner}.{name}"
            edit = next((e for e in self.edits if e["kind"] == "property" and e["from"] == [address]), None)
            if edit:
                continue
            if address in used:
                self.withdrawn.add(address)
                self._note("keep", row["title"])
            else:
                self._drop("property", address)
        return kept

    def relations(self, kept):
        def edges(data):
            return {relation(r): r for r in data["relations"]}

        old, new = edges(self.old), edges(self.new)
        moved = {_local(e["from"][0]): _local(self.assigned[e["to"][0]["id"]]) for e in self.edits
                 if e["kind"] == "object" and e["op"] == "merge"}
        current = {}
        for card in _relations(self.items):
            ends = [_local(card[s]) for s in ("start", "target")]
            key = (*(moved.get(v, v) for v in ends), card["title"].strip())
            require(key not in current, "关系重复，请先合并 " + card["title"])
            current[key] = card["id"]
        handles = {self.assigned[e["to"][0]["id"]]: e["to"][0]["id"] for e in self.edits
                   if e["kind"] == "object" and e["to"] and e["to"][0]["id"] in self.assigned}
        for key, row in new.items():
            if key in current:
                own = self.base[current[key]]["description"]
                if key not in old and own != row["qualification"]:
                    ends = " ".join((self.new["objects"][key[0]]["label"], row["label"], self.new["objects"][key[1]]["label"]))
                    self._adopt("relation", _edge(row), ends, {**row, "qualification": own}, row)
                self._modify("relation", current[key], {"description": row["qualification"]})
                continue
            ends = {side: handles.get(MODULE + "." + row[n], MODULE + "." + row[n])
                    for side, n in (("start", "from"), ("target", "to"))}
            self._new("add", "relation", [], f"relation-{MODULE}.shared-{_edge(row)}",
                      {"label": row["label"], "description": row["qualification"], "role": "", **ends})
        for key in old.keys() - new.keys():
            if key in current and not {key[0], key[1]} & kept:
                self._drop("relation", current[key])


def rebase(items, old, new, *, sources=None, origins=None, accept=()):
    """Plan a first reference (old is None) or a change of version. Nothing is written here.

    `accept` names the fields whose shared type or unit a person has chosen over the Agent's own.
    """
    require(all(c.get("origin") != "delivery" for c in items.values()), "绑定交付组件的 Agent 由组件维护者管理本体")
    require(type(accept) in (list, tuple) and all(isinstance(k, str) for k in accept), "请重新核对类型和单位")
    old = old or EMPTY
    if old["objects"]:
        check(items, old)
    work = _Plan(items, old, new, accept)
    work.objects()
    work.settle()
    work.relations(work.removals())
    result = {"items": deepcopy(items), "decisionSources": deepcopy(sources or {}), "origins": deepcopy(origins or {}),
              "changes": [], "migrations": {}}
    mapping = {}
    if work.edits:
        ident = fingerprint([FORMAT, digest(old), digest(new)])
        edits = Edits(work.base, work.edits, work.assigned)
        result = evolution.compiled(items, edits, ident, {}, sources=sources, origins=origins, confirmed=work.confirmed)
        result.pop("digest")
        mapping = edits.mapping()
    check(result["items"], new)
    after = inventory(result["items"])

    def reached(ops):
        # A withdrawn definition stays in the draft unchanged, yet nobody else vouches for it any more.
        touched = {c["id"] for c in result["changes"] if c["op"] in ops} | work.withdrawn
        return evolution.impact.scope(work.base, after, touched, mapping)

    # A pure addition widens what a judgement may look at. It does not change what the judgement says.
    result = {**result, "affected": reached(("add", "modify", "delete")), "recheck": reached(("modify", "delete"))["after"],
              "notes": work.notes, "replaced": work.replaced}
    return {**result, "digest": fingerprint([digest(new), result])}


def preview(items, old, new, **context):
    try:
        plan = rebase(items, old, new, **context)
    except ValueError as exc:
        return {"blocked": str(exc)[:500], "conflicts": exc.rows if isinstance(exc, Measures) else []}
    return {k: plan[k] for k in ("digest", "changes", "migrations", "affected", "recheck", "notes", "replaced")}


def registered(manifest):
    """The exact shared definitions fixed when a study was registered."""
    pin = manifest.get("sharedOntology")
    if not pin:
        return None
    data = content(pin["content"])
    require(data == pin["content"] and digest(data) == pin["digest"], "学习引用的共用本体已变化")
    return data


def register(data):
    data = content(data)
    return {"sharedOntology": {"digest": digest(data), "content": data}}


def seed(data):
    """The learning format of objects and relations. Descriptions of fields follow in `annotate`."""
    return {"objects": [{"id": k, "label": o["label"], "identity": o["identity"], "description": o["description"],
                         "fields": {n: [f["label"], f["type"], f["unit"]] for n, f in o["properties"].items()}}
                        for k, o in data["objects"].items()],
            "relations": [[r["from"], r["label"], r["to"]] for r in data["relations"]]}


def combine(data, extra):
    """Add what learning found beyond the shared version. Reject a redefinition with an actionable message."""
    base = seed(data)
    known = {o["id"]: o for o in base["objects"]}
    labels = {o["label"].strip().casefold(): o["id"] for o in base["objects"]}
    for row in extra["objects"]:
        shared = known.get(row["id"])
        if not shared:
            twin = labels.get(str(row.get("label", "")).strip().casefold())
            require(not twin, f"“{row.get('label')}”已是共用对象 {twin}，请使用该 id，只写新增属性")
            base["objects"].append(row)
            continue
        titles = {f[0].strip().casefold() for f in shared["fields"].values()}
        for name, field in row.get("fields", {}).items():
            if name in shared["fields"]:
                require(list(field)[:2] == shared["fields"][name][:2]
                        and (field[2] if len(field) > 2 else "") == shared["fields"][name][2],
                        f"共用属性 {row['id']}.{name} 不能改写，请移除或换用新的属性标识")
                continue
            require(str(field[0]).strip().casefold() not in titles, f"{row['id']} 已有同名共用属性 {field[0]}")
            shared["fields"][name] = field
    edges = {tuple(r) for r in base["relations"]}
    base["relations"].extend(r for r in extra["relations"] if tuple(r) not in edges)
    return base


def guard(base, data):
    """Check a learned base after any later step that may relabel or extend it."""
    found = {o["id"]: o for o in base["objects"]}
    for shared in seed(data)["objects"]:
        row = found.get(shared["id"])
        require(row and all(row[n] == shared[n] for n in OBJECT)
                and all([*row["fields"].get(k, []), ""][:3] == f for k, f in shared["fields"].items()),
                f"共用对象“{shared['label']}”的名称、含义和属性不能改写，请只补充本次交付另需的内容")
        titles = [f[0].strip().casefold() for f in row["fields"].values()]
        require(len(set(titles)) == len(titles), f"“{shared['label']}”有同名属性，请直接使用共用属性")
    labels = [o["label"].strip().casefold() for o in base["objects"]]
    for shared in data["objects"].values():
        require(labels.count(shared["label"].casefold()) == 1, f"“{shared['label']}”已在共用本体中，请直接使用")
    edges = {tuple(r) for r in base["relations"]}
    require(all((r["from"], r["label"], r["to"]) in edges for r in data["relations"]), "共用关系不能移除")


def annotate(project, data):
    """Restore what the learning format cannot carry, so cards equal the published definitions."""
    target = project["modules"][MODULE]
    for key, shared in data["objects"].items():
        obj = target["objects"][key]
        for name, field in shared["properties"].items():
            if field["description"]:
                obj["properties"][name]["description"] = field["description"]
    notes = {relation(r): r["qualification"] for r in data["relations"]}
    for link in target["links"]:
        edge = *(link[side].rpartition(".")[2] for side in ("from", "to")), link["label"].strip()
        if notes.get(edge):
            link["qualification"] = notes[edge]
    return project
