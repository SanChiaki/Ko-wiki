"""Closed, data-only edit language. The model never assigns persistent keys or approvals."""

from __future__ import annotations

import re
from copy import deepcopy

from ....ontology import property_ref, require, text
from ....sources import fingerprint
from ...decision_review import clauses
from .. import cards

OPS = {"add": "新增", "modify": "修改", "delete": "删除", "merge": "合并", "split": "拆分"}
KINDS = {"object": "对象", "property": "属性", "relation": "关系", "decision": "决策",
         "function": "规则", "action": "动作", "question": "交付问题"}
EXTRA = {
    "object": {"identity"}, "property": {"owner", "type", "unit"},
    "relation": {"start", "target", "role"}, "decision": {"reads"},
    "function": {"target", "functionKind", "reads", "bindings"},
    "action": {"target", "reads", "writes", "outputs"}, "question": {"target"},
}
TYPES = ("string", "integer", "number", "boolean", "array", "object")
NEW = re.compile(r"\+[1-9][0-9]{0,3}")
LIMIT = 64


def inventory(items):
    """Use original addresses, including for same-named properties on different owners."""
    nodes = {}
    for card in items.values():
        kind = card["kind"]
        if kind not in KINDS and kind != "method":
            continue
        ident = card["key"] if kind in ("object", "decision") else card["id"]
        require(ident not in nodes, "定义标识冲突")
        row = nodes[ident] = {"kind": kind, "label": card["title"], "description": card["body"]}
        if kind in ("object", "decision"):
            if kind == "object":
                row["identity"] = card.get("identity", "")
            else:
                row["reads"] = list(card.get("review", {}).get("reads", []))
            for p in card.get("properties", []):
                path = ident + "." + p["key"]
                require(path not in nodes, "属性标识冲突")
                nodes[path] = dict(kind="property", owner=ident, label=p["label"], type=p["type"],
                                   unit=p.get("unit", ""), description=p.get("description", ""))
            continue
        row["target"] = card.get("target", "")
        if kind == "relation":
            row.update(start=card["start"], role=card["role"])
        elif cards.is_logic(card):
            rules = items.get("decision-" + row["target"], {}).get("review", {}).get("rules", {})
            row.update(kind="function", functionKind="logic", bindings=[])
            for part in clauses(card["body"]):
                link = rules.get(fingerprint(part), {})
                row["bindings"].append({k: list(link.get(k, [])) for k in ("reads", "writes")})
        elif kind in ("function", "action"):
            module = card["key"].partition(".")[0]
            row["reads"] = [property_ref(module, p) for p in card.get("reads", [])]
            if kind == "action":
                row.update(outputs=list(card["outputs"]),
                           writes=[property_ref(module, p) for p in card.get("result_fields", [])])
            elif card.get("functionKind"):
                row["functionKind"] = card["functionKind"]
    return nodes


def _ids(values, name):
    require(isinstance(values, list) and len(values) <= 256 and
            all(text(v) and len(v) <= 260 for v in values) and len(set(values)) == len(values),
            name + " 应为不重复的标识列表")
    return values


def _patch(kind, row):
    require(type(row) is dict and text(row.get("id")) and
            set(row) <= {"id", "label", "description"} | EXTRA[kind], "本体提案含未知字段或缺少 id")
    for key, value in row.items():
        if key in ("label", "description", "identity", "unit"):
            limit = {"label": 100, "identity": 280, "unit": 40}.get(key, 320 if kind == "property" else 4000)
            if value != "" or key in ("label", "identity"):
                cards.wording(value, limit)
        elif key in ("reads", "writes"):
            _ids(value, key)
        elif key == "bindings":
            require(type(value) is list and len(value) <= 128, "请逐句指定判断的读写")
            for link in value:
                require(type(link) is dict and set(link) == {"reads", "writes"}, "判断关联只能指定读写")
                for side in link:
                    _ids(link[side], side)
        elif key == "outputs":
            require(type(value) is list and 0 < len(value) <= 36, "请指定动作产出")
            for name in value:
                cards.wording(name, 150)
        else:
            require((text(value) or key in ("role", "target") and value == "") and len(value) <= 260,
                    "本体引用或类型无效 · " + key)


def validate(operations, evidence):
    """Check untrusted replies before persisting even a blocked proposal."""
    require(type(operations) is list and 1 <= len(operations) <= LIMIT, "一组本体提案需包含 1 至 64 项操作")
    for edit in operations:
        require(type(edit) is dict and set(edit) - {"routes"} == {"op", "kind", "from", "to", "why", "test", "evidence"},
                "请核对本体操作、原因、验证方法和依据")
        op, kind = edit["op"], edit["kind"]
        require(text(op) and op in OPS and text(kind) and kind in KINDS, "未知的本体操作或定义类型")
        src = _ids(edit["from"], "from")
        out = edit["to"]
        require(type(out) is list and len(out) <= 32, "请核对变更目标列表")
        for row in out:
            _patch(kind, row)
        dest = _ids([v["id"] for v in out], "to")
        require({"add": not src and len(out) == 1, "modify": len(src) == 1 and src == dest,
                 "delete": len(src) == 1 and not out, "merge": len(src) >= 2 and len(out) == 1,
                 "split": len(src) == 1 and len(out) >= 2}[op], "操作的来源和目标数量不符合要求 · " + op)
        require(all(k in src or NEW.fullmatch(k) for k in dest), "新定义须使用 +1、+2 这样的临时编号")
        routes = edit.get("routes", {})
        require(type(routes) is dict and len(routes) <= 1000 and (not routes or op == "split") and
                all(text(k) and len(k) <= 260 and v in dest for k, v in routes.items()), "拆分去向必须指向本次目标")
        require(all(text(edit[k]) and len(edit[k]) <= 800 for k in ("why", "test")), "每项需提供理由和复验方法")
        refs = edit["evidence"]
        require(type(refs) is list and 0 < len(refs) <= 8 and
                all(type(i) is int and 1 <= i <= len(evidence) for i in refs)
                and len(set(refs)) == len(refs), "每项需引用本次已核实的原文序号")


class Edits:
    """Resolve an atomic set against one base. Never interpret an output as another edit's source."""

    def __init__(self, base, operations, assigned=None):
        """The host may assign the addresses of a published ontology. A proposal never can."""
        self.base, self.after = base, deepcopy(base)
        self.assigned = assigned or {}
        self.operations, self.owners = operations, {}
        self.edits, self.supplied, self.used = {}, {}, set()
        self.reaffirm = set()
        for edit in operations:
            kind, src, targets = edit["kind"], edit["from"], edit["to"]
            for key in src:
                require(key in base and base[key]["kind"] == kind and key not in self.edits,
                        "请复用目录中的同类标识，每项只能改一次 · " + key)
                self.edits[key] = edit
                if not any(t["id"] == key for t in targets):
                    del self.after[key]
            for data in targets:
                key = data["id"]
                require(key not in self.supplied, "变更目标重复 · " + key)
                self.supplied[key] = set(data) - {"id"}
                original = base.get(key, {"kind": kind, "description": ""})
                patch = {k: deepcopy(v) for k, v in data.items() if k != "id"}
                entry = {**original, **patch}
                if edit["op"] == "modify" and original == entry:
                    # Unchanged bindings can explicitly reaffirm a changed unit or
                    # select the branch that keeps its old address during a split.
                    self.reaffirm.add(key)
                if kind == "function" and entry.get("functionKind") == "logic" and (
                        "description" in patch and original["description"] != patch["description"]):
                    require("bindings" in patch, "修改判断逻辑时请给出每句的新读写")
                self.after[key] = entry
        for edit in operations:
            if edit["kind"] != "decision" or edit["op"] not in ("split", "merge"):
                continue
            for target in edit["to"]:
                if edit["op"] == "split":
                    require("reads" in target, "拆分决策请为每个去向显式指定读取属性")
                elif "reads" not in target:
                    inherited = (p for src in edit["from"] for p in base[src]["reads"])
                    self.after[target["id"]]["reads"] = list(dict.fromkeys(inherited))
        self._allocate()

    def _allocate(self):
        """Allocate all references first. New addresses are deterministic and never paths supplied by the model."""
        namespace = fingerprint([self.base, self.operations])
        self.ids = {}
        for key, row in self.after.items():
            if row["kind"] == "property":
                continue
            ident = key
            if NEW.fullmatch(key):
                kind = row["kind"]
                prefix = "" if kind in ("object", "decision") else kind + "-"
                ident = self.assigned.get(key) or (
                    prefix + "business." + kind + "-" + fingerprint([namespace, key])[:16])
                require(ident not in self.base, "分配标识冲突")
            self.ids[key] = ident
        # extension imports business. A cross-module edge must therefore live in extension,
        # including when an existing edge is redirected there by an object split.
        for key, row in self.after.items():
            if row["kind"] != "relation":
                continue
            for side in ("start", "target"):
                require(row.get(side), "关系缺少端点 · " + key)
                target = self.resolve(row[side], key, explicit=side in self.supplied.get(key, ()))
                if self.ids.get(target, "").startswith("extension.") and self.ids[key].startswith("relation-business."):
                    self.ids[key] = "relation-extension.relation-" + fingerprint([namespace, key])[:16]
        # A business object cannot bind an extension rule, and a business rule
        # cannot read extension fields. Keep executable cards in the target module.
        for key, row in self.after.items():
            if row["kind"] not in ("function", "action") or row.get("functionKind") == "logic":
                continue
            require(row.get("target"), "须明确规则或动作的目标")
            dest = self.resolve(row["target"], key, explicit="target" in self.supplied.get(key, ()))
            require(self.after[dest]["kind"] in ("object", "decision"), "规则或动作目标无效")
            module = self.ids[dest].partition(".")[0]
            prefix = row["kind"] + "-" + module + "."
            if not self.ids[key].startswith(prefix):
                self.ids[key] = prefix + row["kind"] + "-" + fingerprint([namespace, key])[:16]
                require(self.ids[key] not in self.base, "分配标识冲突")
        # An owner can disappear with unused properties. Referenced properties
        # must be moved explicitly or every consumer has to be changed too.
        allocated = set(self.ids.values())
        for key, row in list(self.after.items()):
            if row["kind"] != "property":
                continue
            owner = row.get("owner")
            require(owner, "属性必须有归属 · " + key)
            if owner not in self.after and not self.targets(owner) and key not in self.supplied:
                require(owner in self.edits, "属性归属不存在")
                del self.after[key]
                continue
            dest = self.resolve(owner, key, explicit="owner" in self.supplied.get(key, ()))
            require(self.after[dest]["kind"] in ("object", "decision"), "属性只能属于对象或决策")
            self.owners[key] = dest
            name = key.rpartition(".")[2]
            if NEW.fullmatch(key):
                name = self.assigned.get(key) or "field-" + fingerprint([namespace, key])[:16]
            ident = self.ids[dest] + "." + name
            if ident != key and (ident in self.base or ident in allocated):
                # Never steal even a removed field's address in the same revision.
                ident = self.ids[dest] + ".field-" + fingerprint([namespace, key])[:16]
            self.ids[key] = ident
            allocated.add(ident)
        require(len(set(self.ids.values())) == len(self.ids), "迁移后属性地址重复，请显式合并同义属性")

    def targets(self, key):
        if key in self.edits:
            return [v["id"] for v in self.edits[key]["to"]]
        return [key] if key in self.after else []

    def resolve(self, key, consumer, *, explicit=False):
        if explicit and key in self.after:
            if len(self.targets(key)) > 1:
                self.reaffirm.discard(consumer)
            return key
        choices = self.targets(key)
        if not choices:
            raise ValueError(f"{consumer} 仍引用已删除或不存在的定义 {key}，请显式迁移或移除引用")
        if len(choices) == 1:
            return choices[0]
        dest = self.edits[key].get("routes", {}).get(consumer)
        require(dest, f"拆分 {key} 时缺少 {consumer} 的去向")
        self.used.add((key, consumer))
        return dest

    def translated(self, key, consumer, *, explicit=False):
        return self.ids[self.resolve(key, consumer, explicit=explicit)]

    def mapping(self):
        return {key: [self.ids[k] for k in self.targets(key)] for key in self.base}

    def check_routes(self):
        if self.reaffirm:
            raise ValueError("修改前后没有差异 · " + "、".join(sorted(self.reaffirm)))
        for key, edit in self.edits.items():
            for ref in edit.get("routes", {}):
                require((key, ref) in self.used, f"多余或无效的拆分去向 · {ref}")
