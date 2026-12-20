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

from .core import FRONTMATTER, ID_PATTERN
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


def write_once(path: Path, content: str) -> None:
    """Link a complete file into place, including on a race with another publisher."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(content.encode("utf-8"))
            tmp.flush()
            os.link(tmp.name, path)
        except FileExistsError:
            raise ValueError(f"已存在，不能覆盖 {path}") from None
        finally:
            Path(tmp.name).unlink(missing_ok=True)


def parse_document(source: str, method: bool):
    if method:
        match = FRONTMATTER.match(source)
        require(match and text(match.group(2)), "Method 需要 frontmatter 和非空正文")
        data, body = read_yaml(match.group(1)), match.group(2)
    else:
        data, body = read_yaml(source), None
    require(isinstance(data, dict), "文件必须包含 YAML 映射")
    identifier(data.get("module"))
    if method:
        identifier(data.get("id"))
        require(data.get("type") == "method", "Method 缺少 type: method")
        require(names(data.get("applies_to"), "applies_to"), "Method 需要声明适用的对象")
    return data, body


def release_path(registry: Path, key: str, ver: str, method: bool) -> Path:
    parts = key.split(".")
    require(len(parts) == (2 if method else 1), f"无效发布名 {key}")
    for part in parts:
        identifier(part)
    kind, ext = ("methods", ".md") if method else ("modules", ".yaml")
    return registry / kind / key / (version(ver) + ext)


def publish(registry: Path, source: Path, ver: str, approved_by: str) -> Path:
    """Record the review attribution. The host/repository controls who may publish."""
    require(text(approved_by), "必须记录审批人代号")
    method = source.suffix == ".md"
    data, body = parse_document(source.read_text(encoding="utf-8"), method)
    key = data["module"] + ("." + data["id"] if method else "")
    target = release_path(registry, key, ver, method)
    require(not data.get("review_required"), "先处理草稿中的 review_required 再发布")
    data.update(version=ver, approved_by=approved_by.strip())
    if method:
        content = f"---\n{dump(data)}---\n{body}"
    else:
        require(isinstance(data.get("imports", {}), dict), "imports 应为模块名到版本的映射")
        catalog, lock = resolve(registry, data.get("imports", {}), {})
        require(key not in catalog.modules, f"{key} 的 imports 存在自引用或循环")
        data["dependencies"] = lock["modules"]
        Catalog({**catalog.modules, key: data}, {})
        content = dump(data)
    write_once(target, content)
    return target


def resolve(registry: Path, modules: dict, methods: dict) -> tuple[Catalog, dict]:
    """Resolve exact dependencies, refusing conflicting transitive pins."""
    queue = list(modules.items())
    lock = {"modules": {}, "methods": {}}
    definitions, pages = {}, {}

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
        queue.extend(data.get("imports", {}).items())
    for key, data in definitions.items():
        pins = data.get("dependencies")
        require(isinstance(pins, dict) and set(data.get("imports", {})) <= pins.keys(),
                f"发布文件缺少依赖摘要 {key}")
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
