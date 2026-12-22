"""Trusted input bindings. Payloads never select a file, a column, or executable code."""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from copy import deepcopy
from dataclasses import dataclass, replace

from ...ontology import Catalog, property_ref, require, text
from ...runtime import Host
from ...sources import column, fingerprint
from .. import files
from ..applications import Tool


@dataclass(frozen=True)
class SourceMapping:
    """A host-approved alternate input layout, with the same named operands."""

    sheet: str
    identity: dict
    columns: dict


@dataclass(frozen=True)
class Capability:
    """An optional host contribution. A callable Tool is still needed alongside this contract.

    identity and columns map host operand names to exact column *labels*. A locator can
    reference multiple rows of a single business identity only if many is true.
    load receives only scoped input cells, never the project state or a model's operands.
    verify(params, result) must verify domain invariants and return exactly True.
    """

    catalog: Catalog
    tool: Tool
    sheet: str
    identity: dict
    columns: dict
    relations: tuple[str, ...]
    when: str
    limits: str
    check: str
    format: str
    implementation: str
    verify: Callable
    authorize: Callable
    many: bool = False
    unit: str = ""
    offer_to: Callable | None = None
    standalone: bool = False
    mappings: tuple[SourceMapping, ...] = ()

    def variants(self):
        variants = [self]
        for item in self.mappings:
            require(
                isinstance(item, SourceMapping)
                and item.identity.keys() == self.identity.keys()
                and item.columns.keys() == self.columns.keys(),
                "备选来源应提供相同的标识和输入",
            )
            variants.append(
                replace(self, sheet=item.sheet, identity=item.identity, columns=item.columns, mappings=())
            )
        pins = {v.describe()["pin"]: v for v in variants}
        require(len(pins) == len(variants), "同一工具不能重复声明相同映射")
        return pins

    def describe(self):
        binding = self.tool.binding
        name = binding.partition("@")[0]
        cat = self.catalog
        require(name in cat.functions and Host.binding_ref(cat, name) == binding, "工具版本与函数不符")
        f = cat.functions[name]
        require(
            f.get("kind") == "calculation"
            and f.get("reads")
            and f.get("returns")
            and text(f.get("statement")),
            "工具需要可读取的属性和成果类型",
        )
        mod = name.split(".")[0]
        result = property_ref(mod, f["returns"])
        obj, _, prop = result.rpartition(".")
        field = cat.fields[obj][prop]
        require(
            self.format in ("graph", "scalar")
            and (
                field.get("type") == "object"
                if self.format == "graph"
                else field.get("type") in ("number", "integer", "string", "boolean")
            ),
            "成果类型与展现方式不匹配",
        )
        require((field.get("unit") or "") == self.unit, "返回单位不符")
        require(
            all(map(callable, (self.tool.load, self.tool.calculate, self.verify, self.authorize))),
            "缺少工具或权限实现",
        )
        require(
            self.identity and self.columns and not self.identity.keys() & self.columns.keys(),
            "需要独立的主键和输入列",
        )
        require(
            all(
                text(k)
                for k in (
                    *self.identity,
                    *self.columns,
                    *self.identity.values(),
                    *self.columns.values(),
                    self.sheet,
                    self.tool.label,
                    self.when,
                    self.limits,
                    self.check,
                    self.implementation,
                    *self.relations,
                )
            ),
            "成果契约不完整",
        )
        card = {
            "capability": binding,
            "name": self.tool.label,
            "purpose": f["statement"],
            "relations": list(self.relations),
            "reads": [property_ref(mod, k) for k in f["reads"]],
            "returns": result,
            "result": field.get("label", prop),
            "when": self.when,
            "limits": self.limits,
            "check": self.check,
            "format": self.format,
            "unit": self.unit,
            "implementation": self.implementation,
            "source": {
                "sheet": self.sheet,
                "identity": dict(self.identity),
                "columns": dict(self.columns),
                "many": self.many,
            },
        }
        card["pin"] = fingerprint([card, cat.modules])
        return card


def permitted(spec, actor, pid, scope):
    return (
        actor.role in ("reviewer", "author")
        and actor.allows(pid)
        and (spec.tool.allowed is None or spec.tool.allowed(actor, pid) is True)
        and spec.authorize(actor, pid, dict(scope)) is True
    )


def bindings():
    from ..applications import current

    return current().capabilities


def offers(team):
    result = []
    for spec in bindings().values():
        if spec.offer_to and spec.offer_to(team) is True:
            variants = spec.variants()
            card = spec.describe()
            if len(variants) > 1:
                card["mappings"] = [v.describe() for v in variants.values()]
            result.append(card)
    return result


def selected(key, pin):
    spec = bindings().get(key)
    return spec.variants().get(pin) if spec else None


def allowed_specs(s, actor):
    result = {}
    if actor.role not in ("author", "reviewer") or not actor.allows(s["id"]):
        return result
    lock = s.get("selection", {}).get("capabilities")
    for k, spec in bindings().items():
        if lock is None and (s["selection"].get("agent") or not spec.standalone):
            continue
        if lock is not None:
            spec = selected(k, lock.get(k, {}).get("pin"))
            if spec is None:
                continue
        if spec.tool.allowed is None or spec.tool.allowed(actor, s["id"]) is True:
            result[k] = spec
    return result


def latest_inputs(s):
    result = {}
    for d in s["docs"].values():
        if d["role"] != "input":
            continue
        v = d["ref"].rsplit("@", 1)
        if v[0] not in result or int(result[v[0]]["ref"].rsplit("@", 1)[1]) < int(v[1]):
            result[v[0]] = d
    return list(result.values())


def source(s, spec):
    docs = [d for d in latest_inputs(s) if spec.sheet in d.get("sheets", {})]
    require(len(docs) == 1, "缺少唯一的输入工作表 · " + spec.sheet)
    return docs[0]


def identity_snapshot(s, spec, doc, scope):
    return fingerprint([s["id"], s["selection"], spec.describe()["pin"], doc["ref"], doc["sha"], scope])


def locate(store, s, spec, actor, cache, *, matches=None):
    doc = source(s, spec)
    ref = doc["ref"]
    if ref not in cache:
        cache[ref] = files.read(store, s, ref, runtime=True)["tables"]
    table = cache[ref][spec.sheet]
    require(len(table) > 1, "输入工作表缺少明细")
    header = [str(v).strip() for v in table[0]]
    names = {**spec.identity, **spec.columns}
    require(all(header.count(name) == 1 for name in names.values()), "字段缺失或重名 · " + spec.sheet)
    positions = {k: header.index(name) for k, name in names.items()}
    grouped = defaultdict(list)
    for i, row in enumerate(table[1:], 2):
        values = {k: row[j] if j < len(row) else None for k, j in positions.items()}
        identity = tuple(str(values[k]).strip() if values[k] is not None else "" for k in spec.identity)
        if not all(identity) or (matches and not matches(identity)):
            continue
        grouped[identity].append((i, values))
    for ident, rows in grouped.items():
        scope = dict(zip(spec.identity, ident))
        if not permitted(spec, actor, s["id"], scope):
            continue
        snap = identity_snapshot(s, spec, doc, scope)
        target = "instance-" + fingerprint([s["id"], doc["sha"], spec.sheet, scope])[:24]
        evidence = []
        values = []
        missing = set()
        if not spec.many and len(rows) != 1:
            missing.add("同一标识命中多行，需要明确版本或消除重复")
        if len(rows) > 1000:
            missing.add("实例明细超过单次处理范围")
        for i, row in rows[:1000]:
            for k, v in row.items():
                if v is None or (
                    isinstance(v, str)
                    and (not v.strip() or v.strip().upper() in ("#N/A", "#REF!", "#VALUE!"))
                ):
                    missing.add(names[k])
                evidence.append(
                    {
                        "ref": ref,
                        "name": doc["name"],
                        "sha": doc["sha"],
                        "header": names[k],
                        "location": spec.sheet + "!" + column(positions[k] + 1) + str(i),
                        "value": v,
                    }
                )
            values.append({k: row[k] for k in spec.columns})
        yield {
            "project": s["id"],
            "target": target,
            "scope": scope,
            "snapshot": snap,
            "rows": values,
            "evidence": evidence,
            "missing": sorted(missing),
            "source": ref,
            "binding": spec.tool.binding,
        }


def params(spec, selected):
    require(not selected["missing"], "缺失或冲突的操作数不能提交工具")
    return spec.tool.load({k: deepcopy(selected[k]) for k in ("project", "scope", "snapshot", "rows")})
