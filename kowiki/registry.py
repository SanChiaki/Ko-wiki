"""Immutable, local releases of ontology modules and Markdown methods.

A lock is an explicit project choice. Neither a new draft nor publishing another
version can change it. No network, dynamic imports or global KB are involved.
"""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
from pathlib import Path

import yaml

from .common import FRONTMATTER, ID_PATTERN
from .ontology import Catalog, names, require, text

VERSION = re.compile(r"(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)")


class UniqueLoader(yaml.SafeLoader):
    """Duplicate keys must never silently hide a definition or a review."""
    def construct_mapping(self, node, deep=False):
        value = super().construct_mapping(node, deep)
        if len(value) != len(node.value):
            raise yaml.YAMLError(f"重复键或有歧义的 YAML 合并，行 {node.start_mark.line + 1}")
        return value


def read_yaml(source: str):
    return yaml.load(source, Loader=UniqueLoader)


def dump(value) -> str:
    return yaml.safe_dump(value, allow_unicode=True, sort_keys=False, width=120)


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def identifier(name) -> str:
    require(text(name) and ID_PATTERN.fullmatch(name), f"无效标识 {name!r}")
    return name


def version(value) -> str:
    require(text(value) and VERSION.fullmatch(value), f"请指定准确版本 x.y.z，收到 {value!r}")
    return value


def write_once(path: Path, content: str | bytes) -> None:
    """Link a complete file into place, including on a race with another publisher."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(content.encode("utf-8") if isinstance(content, str) else content)
            tmp.flush()
            os.link(tmp.name, path)
        except FileExistsError:
            raise ValueError(f"已存在，不能覆盖 {path}") from None
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def parse_document(source: str, method: bool, *, module=None, applies_to=None):
    if method:
        match = FRONTMATTER.match(source)
        if not match or not text(match.group(2)):
            raise ValueError("Method 需要 frontmatter 和非空正文")
        data, body = read_yaml(match.group(1)), match.group(2)
    else:
        data, body = read_yaml(source), None
    require(isinstance(data, dict), "文件必须包含 YAML 映射")
    if module is not None or applies_to is not None:
        require(method and module and applies_to, "绑定已有 Wiki 方法页需同时提供 --module 和 --applies-to")
        require("module" not in data and "applies_to" not in data, "不可覆盖页面已有的模块或作用域")
        relations = data.get("relations")
        require(isinstance(relations, dict) and relations.get("from_source"), "Wiki 方法页缺少 from_source 出处")
        data.update(module=module, applies_to=applies_to, wiki_revision=digest(source.encode("utf-8")))
    identifier(data.get("module"))
    if method:
        identifier(data.get("id"))
        require(data.get("type") == "method", "Method 缺少 type: method")
        targets = names(data.get("applies_to"), "applies_to")
        require(targets and all(len(k.split(".")) == 2 and text(k.partition(".")[2]) for k in targets),
                "Method 需要完整的 模块.对象 引用")
    return data, body


def release_path(registry: Path, key: str, ver: str, method: bool) -> Path:
    require(text(key), "发布名必须是文本")
    parts = key.split(".")
    require(len(parts) == (2 if method else 1), f"无效发布名 {key}")
    for part in parts:
        identifier(part)
    kind, ext = ("methods", ".md") if method else ("modules", ".yaml")
    return registry / kind / key / (version(ver) + ext)


def publish(registry: Path, source: Path, ver: str, approved_by: str, *, module=None, applies_to=None) -> Path:
    """Record the review attribution. The host/repository controls who may publish."""
    require(text(approved_by), "必须记录审批人代号")
    method = source.suffix == ".md"
    data, body = parse_document(source.read_text(encoding="utf-8"), method, module=module, applies_to=applies_to)
    if not method:
        return release_module(registry, data, ver, approved_by)
    target = release_path(registry, data["module"] + "." + data["id"], ver, True)
    require(not data.get("simulation_only"), "模拟访谈不能发布")
    require(not data.get("review_required"), "先处理草稿中的 review_required 再发布")
    data.update(version=ver, approved_by=approved_by.strip())
    write_once(target, f"---\n{dump(data)}---\n{body}")
    return target


def release_module(registry, module, ver, approved_by, *, expected=None):
    require(text(approved_by), "必须记录审批人代号")
    key = identifier(module.get("module"))
    target = release_path(registry, key, ver, False)
    require(not module.get("simulation_only"), "模拟访谈不能发布")
    require(not module.get("review_required"), "先处理草稿中的 review_required 再发布")
    require(not module.keys() & {"findings", "questions", "evidence", "records", "study"},
            "项目材料不可作为公共模块发布")
    if "delivery" in module:
        require(expected is not None, "含交付要求的应用请通过 learn publish 完成候选回放")
    require(isinstance(module.get("imports", {}), dict), "imports 应为模块名到版本的映射")
    catalog, lock = resolve(registry, module.get("imports", {}), {})
    require(expected is None or lock == expected, "回放后依赖内容变化")
    require(key not in catalog.modules, f"{key} 的 imports 存在自引用或循环")
    data = dict(module, version=ver, approved_by=approved_by.strip(), dependencies=lock["modules"])
    Catalog({**catalog.modules, key: data}, {})
    write_once(target, dump(data))
    return target


def resolve(registry: Path, modules: dict, methods: dict) -> tuple[Catalog, dict]:
    """Resolve exact dependencies, refusing conflicting transitive pins."""
    queue = list(modules.items())
    lock: dict[str, dict] = {"modules": {}, "methods": {}}
    definitions: dict[str, dict] = {}
    pages = {}

    def read(key, ver, method):
        path = release_path(registry, key, ver, method)
        raw = path.read_bytes()
        data, body = parse_document(raw.decode("utf-8"), method)
        expected = data["module"] + ("." + data["id"] if method else "")
        require(key == expected and ver == data.get("version") and text(data.get("approved_by")),
                f"发布名、版本或审批记录不匹配 {path}")
        lock["methods" if method else "modules"][key] = {"version": ver, "sha256": digest(raw)}
        return data, body

    while queue:
        key, ver = queue.pop()
        if key in definitions:
            require(definitions[key]["version"] == ver, f"依赖版本冲突 {key}，请拆分锁或迁移调用方")
            continue
        data, _ = read(key, ver, False)
        definitions[key] = data
        require(isinstance(data.get("imports", {}), dict), f"{key} 引用列表无效")
        queue.extend(data.get("imports", {}).items())
    for key, data in definitions.items():
        pins = data.get("dependencies")
        if not isinstance(pins, dict) or not set(data.get("imports", {})) <= pins.keys():
            raise ValueError(f"发布文件缺少依赖摘要 {key}")
        for name, pin in pins.items():
            require(lock["modules"].get(name) == pin, f"依赖内容变化 {key} → {name}")
    for key, ver in methods.items():
        data, body = read(key, ver, True)
        pages[key] = {**data, "body": body}
    return Catalog(definitions, pages), lock


def selections(specs: list[str]) -> dict:
    out = {}
    for spec in specs:
        name, _, ver = spec.partition("@")
        require(name not in out, f"重复选择 {name}")
        out[name] = version(ver)
    return out


def lock_project(folder: Path, registry: Path, name: str, modules: list[str], methods: list[str]) -> Path:
    require(modules, "至少选择一个已发布模块")
    _, lock = resolve(registry, selections(modules), selections(methods))
    path = folder / "locks" / (identifier(name) + ".yaml")
    write_once(path, dump(lock))
    return path


def load_lock(folder: Path, registry: Path, name: str) -> Catalog:
    path = folder / "locks" / (identifier(name) + ".yaml")
    data = read_yaml(path.read_text(encoding="utf-8"))
    require(isinstance(data, dict) and data.get("modules"), f"无效锁文件 {path}")

    def pins(kind):
        entries = data.get(kind)
        require(isinstance(entries, dict) and all(isinstance(p, dict) for p in entries.values()),
                f"无效锁文件 {path} 的 {kind}")
        return {k: p.get("version") for k, p in entries.items()}

    catalog, actual = resolve(registry, pins("modules"), pins("methods"))
    require(data == actual, f"锁文件与发布内容不符 {path}")
    return catalog
