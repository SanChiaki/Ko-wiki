"""Four definition kinds. Decisions use ordinary object properties and links."""
from __future__ import annotations

import math
from difflib import SequenceMatcher
from graphlib import TopologicalSorter


def require(condition, message: str) -> None:
    if not condition:
        raise ValueError(message)


def text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def names(items, field: str) -> list[str]:
    require(isinstance(items, list) and all(text(s) for s in items), f"{field} 应为名称列表")
    return items


def local(name) -> str:
    require(text(name) and name.strip() == name and "." not in name and "@" not in name,
            f"定义必须使用本模块的局部名称 {name!r}")
    return name


def qualify(module: str, name: str) -> str:
    require(text(name), f"{module} 中引用名称为空")
    return name if "." in name else f"{module}.{name}"


def property_ref(module: str, name: str) -> str:
    require(text(name), "需要 对象.属性 引用")
    obj, _, field = name.rpartition(".")
    return qualify(module, obj) + "." + local(field)


def entries(data: dict, section: str) -> list:
    items = data.get(section, [])
    require(isinstance(items, list) and all(isinstance(x, dict) for x in items), f"{section} 应为定义列表")
    return items


def values_match(value, kind: str) -> bool:
    return {
        "string": text(value), "boolean": type(value) is bool, "integer": type(value) is int,
        "number": type(value) is int or (type(value) is float and math.isfinite(value)), "array": isinstance(value, list),
        "object": isinstance(value, dict), None: True,
    }.get(kind, False)


class Catalog:
    """Read-only view of a coherent selection of modules and independent methods."""

    def __init__(self, modules: dict, methods: dict):
        self.modules = modules
        self.methods = methods
        self.objects: dict[str, dict] = {}
        self.actions: dict[str, dict] = {}
        self.functions: dict[str, dict] = {}
        self.links: list[dict] = []
        self.fields: dict[str, dict] = {}
        parents = {}
        dependencies = {}
        for module, data in modules.items():
            require(not ({"jobs", "principles", "decisions", "decision_order", "rules", "classes"} & data.keys()),
                    f"{module} 请将业务含义写入 objects、links、functions、actions，移除旧格式")
            imports = data.get("imports", {})
            require(isinstance(imports, dict), f"{module} 的 imports 应为映射")
            dependencies[module] = set(imports)
            for dep, version in imports.items():
                require(dep in modules and modules[dep].get("version") == version, f"{module} 缺少 {dep}@{version}")
            objects = data.get("objects")
            require(isinstance(objects, dict), f"{module} 缺少 objects 映射")
            for name, obj in objects.items():
                oid = qualify(module, local(name))
                require(isinstance(obj, dict), f"{oid} 应为对象定义")
                names(obj.get("aliases", []), oid + ".aliases")
                self.objects[oid] = obj
                bases = obj.get("is_a", [])
                bases = [bases] if isinstance(bases, str) else names(bases, oid + ".is_a")
                parents[oid] = [self._ref(module, b) for b in bases]
            for section, target in (("functions", self.functions), ("actions", self.actions)):
                for item in entries(data, section):
                    key = qualify(module, local(item.get("id")))
                    require(key not in target, f"重复的 {section} 定义 {key}")
                    target[key] = item
            for link in entries(data, "links"):
                require(text(link.get("name")), f"{module} 缺少关系名")
                self.links.append({**link, "module": module,
                                   **{k: self._ref(module, link.get(k)) for k in ("from", "to")}})
        tuple(TopologicalSorter(dependencies).static_order())
        for oid in TopologicalSorter(parents).static_order():
            require(oid in self.objects, f"缺少父对象 {oid}")
            fields = self.objects[oid].get("properties", {})
            require(isinstance(fields, dict), f"{oid}.properties 应为映射")
            merged: dict[str, dict] = {}
            for props in [*(self.fields[base] for base in parents[oid]), fields]:
                for name, spec in props.items():
                    local(name)
                    require(isinstance(spec, dict), f"{oid}.{name} 需要属性定义")
                    require(spec.get("type") in (None, "string", "boolean", "integer", "number", "array", "object"),
                            f"{oid}.{name} 未知类型")
                    require(spec.get("unit") is None or text(spec["unit"]), f"{oid}.{name} 单位需要文字")
                    require(type(spec.get("required", False)) is bool, f"{oid}.{name} 的 required 应是布尔值")
                    require(name not in merged or spec == merged[name], f"{oid} 不能覆盖继承的属性 {name}")
                    merged[name] = spec
            self.fields[oid] = merged
        self._validate()

    def _ref(self, module, name):
        key = qualify(module, name)
        owner = key.split(".")[0]
        require(owner == module or owner in self.modules[module].get("imports", {}),
                f"{module} 没有显式引用模块 {owner}")
        return key

    def _validate(self):
        for link in self.links:
            for side in ("from", "to"):
                require(link[side] in self.objects, f"关系 {link['name']} 未知对象 {link[side]}")
            required = link.get("fields", {})
            require(isinstance(required, dict), "关系 fields 应声明读取的字段与单位")
            available = self.fields[link["to"]]
            for name, unit in required.items():
                require(name in available, f"关系 {link['name']} 引用未知属性 {link['to']}.{name}")
                expected = available[name].get("unit")
                require(not unit or not expected or unit == expected, f"属性 {link['to']}.{name} 单位不符")
        for oid, obj in self.objects.items():
            owner = oid.split(".")[0]
            for section, target in (("actions", self.actions), ("functions", self.functions)):
                for name in names(obj.get(section, []), section):
                    require(self._ref(owner, name) in target, f"{oid} 引用未知 {section} {name}")
        for section, items in (("functions", self.functions), ("actions", self.actions)):
            for key, item in items.items():
                owner = key.split(".")[0]
                require(item.get("level") != "project", f"{key} 是项目约束，请保留在项目中")
                if section == "functions":
                    require(item.get("kind") in ("check", "calculation"), f"{key} 缺少规则类型")
                    if "returns" in item:
                        obj, _, prop = property_ref(owner, item["returns"]).rpartition(".")
                        require(item["kind"] == "calculation" and prop in self.fields.get(self._ref(owner, obj), {}),
                                f"{key} 无效的计算返回属性")
                else:
                    names(item.get("outputs", []), "outputs")
                    require(not (item.get("only_outputs") and (item.get("edits") or item.get("creates"))),
                            f"{key} 只输出结果的动作不能修改对象")
                    for field in ("creates", "uses"):
                        for name in names(item.get(field, []), field):
                            require(self._ref(owner, name) in self.objects, f"{key} 未知对象 {name}")
                    for criterion in names(item.get("criteria", []), "criteria"):
                        check = self.functions.get(self._ref(owner, criterion))
                        require(check is not None and check.get("kind") == "check",
                                f"{key} 前提须引用校验规则 {criterion}")
                fields = ("reads",) if section == "functions" else ("reads", "result_fields", "edits")
                for field in fields:
                    for value in names(item.get(field, []), field):
                        obj, _, prop = property_ref(owner, value).rpartition(".")
                        require(prop in self.fields.get(self._ref(owner, obj), {}), f"{key} 未知属性 {value}")
        for key, page in self.methods.items():
            for oid in names(page.get("applies_to"), "applies_to"):
                require(oid in self.objects, f"{key} 适用对象不存在 {oid}")

    def binding(self, oid: str, section: str) -> list[str]:
        return [qualify(oid.split(".")[0], name) for name in self.objects[oid].get(section, [])]

    def context(self, oid: str) -> dict:
        require(oid in self.objects, f"未找到对象 {oid}")
        links = [link for link in self.links if oid in (link["from"], link["to"])]
        actions = {key: self.actions[key] for key in self.binding(oid, "actions")}
        functions = set(self.binding(oid, "functions"))
        for aid, action in actions.items():
            functions.update(qualify(aid.split(".")[0], k) for k in action.get("criteria", []))
        nearby = {link[k] for link in links for k in ("from", "to")} - {oid}
        return {
            "object": oid, "definition": self.objects[oid], "properties": self.fields[oid],
            "versions": {k: v["version"] for k, v in self.modules.items()},
            "links": links, "related": {k: self.fields[k] for k in sorted(nearby)},
            "actions": actions, "functions": {k: self.functions[k] for k in sorted(functions)},
            "methods": {k: v for k, v in self.methods.items() if oid in v["applies_to"]},
        }

    def contributors(self, output: str) -> list[dict]:
        """Walk declared output links backwards. This is discovery, never a schedule."""
        seen, todo = set(), [output]
        for target in todo:
            if target in seen:
                continue
            seen.add(target)
            for link in self.links:
                if link.get("role") == "output" and link["to"] == target:
                    todo.append(link["from"])
            for oid in self.objects:
                if any(target in self.actions[a].get("outputs", []) for a in self.binding(oid, "actions")):
                    todo.append(oid)
        return [self.context(oid) for oid in sorted(seen) if oid in self.objects]

    def discover(self, output: str) -> list[dict]:
        return [info for info in self.contributors(output) if info["definition"].get("role") == "decision"]

    def candidates(self, draft: dict) -> list[dict]:
        """Recall by names, aliases and fields. No automatic identity or mapping."""
        result = []
        require(isinstance(draft.get("objects"), dict), "草案缺少对象定义")
        for name, obj in draft["objects"].items():
            local(name)
            require(isinstance(obj, dict), f"{name} 需要对象定义")
            query = {name, *names(obj.get("aliases", []), "aliases")}
            fields = obj.get("properties", {})
            require(isinstance(fields, dict) and all(text(k) and isinstance(s, dict) for k, s in fields.items()),
                    f"{name} 需要属性映射")
            for oid, candidate in self.objects.items():
                shared = sorted(fields.keys() & self.fields[oid].keys())
                labels = {oid.partition(".")[2], *candidate.get("aliases", [])}
                similarity = max(SequenceMatcher(None, a.lower(), b.lower()).ratio() for a in query for b in labels)
                if not shared and similarity < 0.6:
                    continue
                units = [k for k in shared if fields[k].get("unit") != self.fields[oid][k].get("unit")]
                result.append({"candidate": name, "existing": oid, "common_fields": shared,
                               "different_units": units, "new_fields": sorted(fields.keys() - self.fields[oid].keys()),
                               "identity": [obj.get("identity"), candidate.get("identity")],
                               "review": "核对对象粒度、身份依据、单位、来源和写入权，再决定引用、扩展或提炼"})
        return result
