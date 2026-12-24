"""Studio extension contracts. Only the host supplies code, never a project, request or model."""

from __future__ import annotations

import re
from collections.abc import Callable
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from functools import lru_cache
from types import MappingProxyType

from ..ontology import require
from ..registry import digest, identifier, version

API = 1


@dataclass(frozen=True)
class Tool:
    """A pinned calculation. The model can only select a card, not supply its operands."""

    binding: str  # module.function@x.y.z
    label: str
    load: Callable  # (facts) -> named operands
    calculate: Callable  # (operands) -> value of the declared return property
    allowed: Callable | None = None  # (actor, project_id) -> bool, additional host restriction


@dataclass(frozen=True)
class UI:
    """All executable assets are static, reviewed host bytes. No project URLs or scripts."""

    assistant: str = "项目助手"
    prompts: tuple = ("解释本页", "列出待核项", "本次采用了哪些函数定义？")
    heading: str = ""
    metrics: tuple = ()  # (fact key, caption) pairs
    diagrams: tuple = (("site", "示意图", "box"), ("wiring", "接线图", "wire"))
    trace: str = ""
    landing: str = ""
    panel: str = ""  # an optional custom editor tab
    tour: str = ""  # an optional presentation route
    module: bytes = b""
    style: bytes = b""


@dataclass(frozen=True)
class Export:
    key: str
    label: str
    description: str
    filename: str
    render: Callable  # (public work data) -> bytes
    area: str = "export"  # export or inputs


@dataclass(frozen=True)
class Check:
    """An extra acceptance constraint. It cannot raise the built-in score or clear blockers."""

    label: str
    passed: bool | None
    reason: str
    track: str = "delivery"  # delivery or ontology


@dataclass(frozen=True)
class Workshop:
    """Declarative choices in a delivery extension. Only host code interprets a choice."""

    version: str
    description: str
    # (key, caption, explanatory text, ((id, label), ...)). First option is the default.
    options: tuple = ()
    configure: Callable | None = None  # (empty project, choices) -> None
    checks: Callable | None = None  # (facts, choices) -> list[Check] for preflight regression


@dataclass(frozen=True)
class Delivery:
    build: Callable  # (state) -> editable pages
    exports: tuple[Export, ...] = ()
    evaluate: Callable | None = None  # (context) -> list[Check]
    samples: Callable | None = None  # () -> rubric / probes / scenes, for examples only
    workshop: Workshop | None = None
    presentation: dict | None = None  # Optional, versioned presentation contract for build(state)


@dataclass(frozen=True)
class Application:
    key: str
    label: str
    version: str
    init: Callable
    derive: Callable
    delivery: Delivery
    api: int = API
    demo: str = ""
    ui: UI = UI()
    tools: tuple[Tool, ...] = ()
    profile: Callable | None = None  # (state, empty_profile) -> profile
    validate: Callable | None = None  # (store, state) -> None
    scope: str = ""  # optional field that must match the binding profile
    reply: Callable | None = None  # (state, message, page) -> (answer, proposal) | None
    legacy: tuple[str, ...] = ()  # exact pre-SDK template versions that can be read

    def pin(self):
        return {"id": self.key, "version": self.version, "api": self.api}


def _label(value):
    require(isinstance(value, str) and value.strip() and len(value) <= 150, "扩展名称无效")


def _field(key):
    require(isinstance(key, str) and re.fullmatch(r"[a-zA-Z][a-zA-Z0-9_-]{0,79}", key), "字段标识无效")


def _check(app):
    require(isinstance(app, Application) and type(app.api) is int and app.api == API, "不兼容的 Studio SDK")
    identifier(app.key)
    version(app.version)
    _label(app.label)
    require(app.key not in ("generic", "constructor", "prototype"), "应用标识已预留")
    require(isinstance(app.delivery, Delivery) and isinstance(app.ui, UI), "请使用受支持的界面与交付接口")
    ui, delivery = app.ui, app.delivery
    if delivery.presentation is not None:
        from .publication import check_catalog

        check_catalog(delivery.presentation)
    w = delivery.workshop
    if w is not None:
        require(isinstance(w, Workshop) and callable(app.profile), "开发工作台需要已注册的取数方案")
        version(w.version)
        _label(w.description)
        require(isinstance(w.options, tuple) and (not w.options or callable(w.configure)), "构建选项未绑定")
        require(w.configure is None or callable(w.configure), "构建配置入口无效")
        require(w.checks is None or callable(w.checks), "复验入口无效")
        keys = set()
        for key, label, note, choices in w.options:
            identifier(key)
            _label(label)
            _label(note)
            require(key not in keys and isinstance(choices, tuple) and choices, "选项为空或重复")
            keys.add(key)
            ids = set()
            for value, caption in choices:
                identifier(value)
                _label(caption)
                require(value not in ids, "构建选项重复")
                ids.add(value)
    require(all(callable(fn) for fn in (app.init, app.derive, delivery.build)), "缺少应用入口")
    for fn in (app.validate, app.profile, app.reply, delivery.samples, delivery.evaluate):
        require(fn is None or callable(fn), "扩展入口不可调用")
    require(
        isinstance(app.legacy, tuple) and all(isinstance(item, str) and item for item in app.legacy),
        "旧版模板清单无效",
    )
    if app.demo:
        _label(app.demo)
    if app.scope:
        _field(app.scope)
    _label(ui.assistant)
    require(
        all(isinstance(items, tuple) for items in (ui.prompts, ui.metrics, ui.diagrams)),
        "界面选项必须使用不可变元组",
    )
    for word in (ui.heading, ui.panel, ui.tour):
        if word:
            _label(word)
    for word in ui.prompts:
        _label(word)
    for key, caption in ui.metrics:
        _field(key)
        _label(caption)
    require(len(ui.metrics) <= 3 and len(ui.prompts) <= 6, "工作台摘要过长")
    page_types = set()
    for key, caption, icon in ui.diagrams:
        identifier(key)
        _label(caption)
        identifier(icon)
        require(key not in ("slide", "form", "ppt", "extension") and key not in page_types, "画布名称冲突")
        page_types.add(key)
    require(not ui.landing or ui.landing in page_types, "未声明默认画布")
    require(isinstance(ui.style, bytes) and isinstance(ui.module, bytes), "请提供受信任的静态资源")
    require(not (ui.panel or ui.tour) or ui.module, "缺少界面模块")
    for content in (ui.style, ui.module):
        require(len(content) <= 1024 * 1024, "单个界面模块不能超过 1 MiB")
        content.decode("utf-8")
    require(isinstance(app.tools, tuple) and isinstance(delivery.exports, tuple), "扩展项必须使用不可变元组")
    bindings = set()
    for tool in app.tools:
        require(isinstance(tool, Tool), "工具注册无效")
        name, _, ver = tool.binding.partition("@")
        module, _, fn = name.partition(".")
        identifier(module)
        identifier(fn)
        version(ver)
        _label(tool.label)
        require(tool.binding not in bindings, "工具重复登记")
        require(callable(tool.load) and callable(tool.calculate), "工具缺少取值或执行接口")
        require(tool.allowed is None or callable(tool.allowed), "工具授权接口错误")
        bindings.add(tool.binding)
    exports = set()
    for item in delivery.exports:
        require(isinstance(item, Export) and callable(item.render), "交付格式注册无效")
        identifier(item.key)
        _label(item.label)
        require(item.area in ("inputs", "export") and item.key not in exports, "导出入口重复或无效")
        require(re.fullmatch(r"[\w .-]{1,100}\.[A-Za-z0-9]{1,8}", item.filename), "导出文件名无效")
        exports.add(item.key)


class Registry:
    """Construct once per host. Each HTTP request sees only its own server's registry."""

    def __init__(self, *extensions, examples=True, capabilities=(), legacy_builds=False):
        from ..tasks.catalog import Capability

        # Hosts may explicitly replay the historical builder protocol.
        # An HTTP request cannot enable this option.
        self.legacy_builds = legacy_builds
        contracts = {}
        for spec in capabilities:
            require(isinstance(spec, Capability), "请使用受支持的成果能力")
            spec.variants()
            key = spec.describe()["capability"]
            require(key not in contracts, "不能重复注册同版能力")
            contracts[key] = spec
        self.capabilities = MappingProxyType(contracts)
        if examples:
            from ..samples import stock

            extensions = (*extensions, stock.application())
        by_key = {}
        assets = {}
        for app in extensions:
            _check(app)
            require(app.key not in by_key, "应用重复登记 " + app.key)
            by_key[app.key] = app
            for name, data in (("ui.js", app.ui.module), ("ui.css", app.ui.style)):
                if data:
                    assets[asset_path(app, name)] = data
        self.apps = MappingProxyType(by_key)
        self.assets = MappingProxyType(assets)

    @contextmanager
    def activate(self):
        token = _installed.set(self)
        try:
            yield self
        finally:
            _installed.reset(token)


def asset_path(app, name):
    data = app.ui.module if name == "ui.js" else app.ui.style
    return f"/extensions/{app.key}/{digest(data)}/{name}" if data else ""


_installed = ContextVar("studio_registry", default=None)


@lru_cache(maxsize=1)
def _default():
    return Registry()


def current():
    return _installed.get() or _default()


def choices():
    return [[a.key, a.label] for a in current().apps.values()] + [["generic", "通用工作台 · 从资料起步"]]


def select(kind):
    require(kind in current().apps, f"当前宿主未注册应用 {kind}，请使用对应的启动程序")
    return current().apps[kind]


def is_compatible(kind, application, template):
    if kind == "generic":
        return True
    app = current().apps.get(kind)
    if app is None:
        return False
    if application is None:
        return template in app.legacy
    return application == app.pin()


def for_state(s):
    if s["kind"] == "generic":
        return None
    app = select(s["kind"])
    pin = s.get("application")
    require(
        is_compatible(s["kind"], pin, s["selection"].get("template")),
        "项目应用版本不匹配，请加载原版或先迁移副本",
    )
    return app


def pin_for_write(s):
    """Pin supported pre-SDK snapshots only in a new revision. The historic hash stays valid."""
    app = for_state(s)
    if app:
        s["application"] = app.pin()


def ui_for(s):
    app = for_state(s)
    return app.ui if app else UI()


def validate(store, s):
    app = for_state(s)
    if app and app.validate:
        app.validate(store, s)


def describe(s):
    app = for_state(s)
    ui = app.ui if app else UI()
    return {
        "pin": app.pin() if app else None,
        "assistant": ui.assistant,
        "prompts": (
            "这页的结论依据是什么？",
            "检查这页还有哪些待核项。",
            "把当前页标题改成一句业务结论，保留其他内容。",
        ) if s.get("agentRun") else ui.prompts,
        "heading": ui.heading,
        "metrics": ui.metrics,
        "diagrams": ui.diagrams,
        "landing": ui.landing,
        "trace": ui.trace,
        "panel": ui.panel,
        "tour": ui.tour,
        "module": asset_path(app, "ui.js") if app else "",
        "style": asset_path(app, "ui.css") if app else "",
        "samples": bool(app and app.delivery.samples),
        "exports": [
            {
                "key": "ext." + item.key,
                "area": item.area,
                "label": item.label,
                "description": item.description,
            }
            for item in (app.delivery.exports if app else ())
        ],
    }
