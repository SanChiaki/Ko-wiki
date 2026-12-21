"""Read-only requests for calculations bound by a trusted host.

There is no workflow engine here. One function may be requested at a time, in any order.
The caller authenticates the session, pins the catalog and creates all callbacks server-side.
An Agent never supplies its actor, permissions, credentials, command, endpoint or raw operands.
"""

from copy import deepcopy

from .ontology import require, text
from .sources import fingerprint


class ReadOnlyTools:
    """The host owns identity, record durability, evidence storage and permission checks.

    load(actor, binding, handle) returns a version and server-resolved operands.
    record(actor, event) archives the event and returns the receipt id. The host
    should retain original artifacts separately for replay under its access policy.
    """

    def __init__(self, host, catalog, *, allowed, load, current, record):
        require(
            all(callable(f) for f in (allowed, load, current, record)), "缺少授权、读取、版本或回执接口"
        )
        self.catalog = deepcopy(catalog)
        self.host = host
        self.allowed = allowed
        # load(actor, binding, opaque_handle) must perform scoped lookup from authorized evidence.
        self.load = load
        self.current = current
        self.record = record
        self.bindings = {}
        for name, spec in self.catalog.functions.items():
            binding = host.binding_ref(self.catalog, name)
            if (
                spec.get("kind") == "calculation"
                and spec.get("returns")
                and callable(self.host.functions.get(binding))
            ):
                self.bindings[binding] = name

    def describe(self, actor, handle):
        require(text(actor) and text(handle) and len(handle) <= 160, "需要有效身份和对象引用")
        cards = []
        for binding, name in self.bindings.items():
            if self.allowed(actor, binding, handle) is not True:
                continue
            spec = self.catalog.functions[name]
            cards.append(
                {
                    "capability": binding,
                    "target": handle,
                    "purpose": spec.get("statement", name),
                    "reads": deepcopy(spec.get("reads", [])),
                    "returns": spec["returns"],
                }
            )
        return cards

    def request(self, actor, model_request):
        require(
            text(actor)
            and type(model_request) is dict
            and set(model_request) == {"capability", "target"}
            and all(text(v) and len(v) <= 160 for v in model_request.values()),
            "只允许能力标识和已授权对象引用",
        )
        binding, handle = model_request["capability"], model_request["target"]
        require(
            binding in self.bindings and self.allowed(actor, binding, handle) is True,
            "能力不存在或当前身份无权使用",
        )
        # Resolve only once from trusted data. The version pin is not supplied by the model.
        version, params = self.load(actor, binding, handle)
        require(
            text(version) and self.current(actor, binding, handle, version) is True,
            "输入已变化，请重新读取",
        )
        params = deepcopy(params)
        name = self.bindings[binding]
        event = {
            "capability": binding,
            "target": handle,
            "snapshot": version,
            "params_sha256": fingerprint(params),
        }
        try:
            result = deepcopy(self.host.calculate(self.catalog, name, params))
            require(
                self.allowed(actor, binding, handle) is True
                and self.current(actor, binding, handle, version) is True,
                "完成时权限或输入已变化，丢弃本次预览",
            )
            event["result_sha256"] = fingerprint(result)
        except Exception as exc:
            self.record(actor, {**event, "state": "blocked", "type": type(exc).__name__})
            raise ValueError("工具预览未通过。保留待核并检查权限、版本和输入。") from exc
        receipt = self.record(actor, {**event, "state": "preview"})
        require(text(receipt), "必须先归档回执")
        return {
            "capability": binding,
            "target": handle,
            "receipt": receipt,
            "value": result,
            "status": "preview",
        }
