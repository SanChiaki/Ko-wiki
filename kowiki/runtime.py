"""Explicit, versioned host bindings. No execution of YAML, Markdown or model text."""
from __future__ import annotations

from copy import deepcopy

from .ontology import property_ref, qualify, require, text, values_match


class Host:
    """The embedding application owns identity, permissions, evidence and writes.

    Callbacks receive a copy. Verification must cover the exact scope, decision,
    evidence versions and result, including project-specific rules. At dispatch
    it must also verify the stored approval against the authoritative system.
    """

    def __init__(self, *, authorize, verify, functions=None, actions=None):
        self.authorize = authorize
        self.verify = verify
        self.functions = dict(functions or {})
        self.actions = dict(actions or {})

    @staticmethod
    def binding_ref(catalog, key):
        module = key.split(".")[0]
        return f"{key}@{catalog.modules[module]['version']}"

    @staticmethod
    def _binding(table, catalog, key):
        ref = Host.binding_ref(catalog, key)
        require(callable(table.get(ref)), f"宿主未登记 {ref}")
        return table[ref]

    def tools(self, catalog, *, allowed, load, current, record):
        """Offer the model only bound calculations, never checks or actions."""
        from .tools import ReadOnlyTools

        return ReadOnlyTools(self, catalog, allowed=allowed, load=load, current=current, record=record)

    def calculate(self, catalog, name, facts):
        require(name in catalog.functions, f"当前版本没有函数 {name}")
        spec = catalog.functions[name]
        implementation = self._binding(self.functions, catalog, name)
        if spec["kind"] == "check":
            verdict = implementation(deepcopy(facts))
            require(type(verdict) is bool, f"{name} 校验必须返回布尔值")
            return verdict

        def field(ref):
            obj, _, key = property_ref(name.split(".")[0], ref).rpartition(".")
            return catalog.fields[obj][key]

        reads = spec.get("reads", [])
        keys = [ref.rpartition(".")[2] for ref in reads]
        # Repeated local names require full references to avoid losing one operand.
        if len(set(keys)) < len(keys):
            keys = reads
        require(isinstance(facts, dict) and set(facts) == set(keys) and len(keys) == len(facts),
                f"{name} 实际输入必须与声明一致 {keys}")
        for ref, key in zip(reads, keys):
            require(facts[key] is not None and values_match(facts[key], field(ref).get("type")),
                    f"{name} 输入 {ref} 缺失或类型错误")
        result = implementation(deepcopy(facts))
        if "returns" in spec:
            require(result is not None and values_match(result, field(spec["returns"]).get("type")),
                    f"{name} 返回类型错误")
        return result

    def validate(self, book, key, actor, operation):
        require(key in book.catalogs and key not in book.invalid, "需要严格检查过的决策记录")
        row = book.rows[key]
        require(text(actor) and self.authorize(actor, operation, key[0], deepcopy(row)) is True, "宿主未授权")
        todo, seen = [key], set()
        while todo:
            current = todo.pop()
            if current in seen:
                continue
            seen.add(current)
            record = book.rows[current]
            require(book.current(current) or (current == key and operation == "revoked"), "记录或前提未生效")
            require(self.verify(key[0], deepcopy(record)) is True, "宿主未确认依据、审批或项目条件")
            if record["status"] == "revoked":
                continue
            catalog = book.catalogs[current]
            if record.get("chose"):
                action = qualify(record["decision"].split(".")[0], record["chose"])
                for ref in catalog.actions[action].get("criteria", []):
                    name = qualify(action.split(".")[0], ref)
                    require(self.calculate(catalog, name, record) is True, f"提交条件未通过 {name}")
            todo.extend(book.premises[current])

    def dispatch(self, folder, releases, project, rid, actor):
        """Read fresh state before the authorized handler. The host owns transactional writes."""
        from .decisions import Book

        book = Book(folder, releases, project=project)
        key = project, rid
        require(book.current(key), "只能对当前有效的决策执行动作")
        row = book.rows[key]
        require(text(row.get("chose")), "该记录没有选择可执行的动作")
        action = qualify(row["decision"].split(".")[0], row["chose"])
        self.validate(book, key, actor, action)
        handler = self._binding(self.actions, book.catalogs[key], action)
        return handler(project, deepcopy(row))
