"""Resolve explicitly labelled learning folders without guessing roles or sampling files."""

from pathlib import Path
from typing import NamedTuple

from ...source_catalog import check_link as _check_link, children as _children, walk
from ...ontology import require

FOLDERS = {"历史输入": "input", "历史交付": "history", "通用参考": "reference"}


class Material(NamedTuple):
    path: Path
    relative: str

    @property
    def names(self):
        labels = {"name": self.path.name}
        if self.relative != self.path.name:
            labels["relativePath"] = self.relative
        return labels


def expand(paths, destination):
    """Retain the authorized relative path even when two folders use the same basename."""
    if isinstance(paths, (str, Path, Material)):
        paths = [paths]
    for root in paths:
        if isinstance(root, Material):
            yield root
            continue
        for name, path in walk(root, outside=(destination,)):
            yield Material(path, name)


def resolve(destination, folder, *, inputs, history, references, elements):
    """Preserve argument order and use deterministic relative order within each directory."""
    destination = Path(destination).resolve()
    groups = {"input": inputs, "history": history, "reference": references, "elements": elements}
    if folder is not None:
        require(not (inputs or history or references), "--folder 与手工指定的输入、交付、参考不能混用")
        _check_link(folder)
        require(folder.is_dir(), "请提供包含历史输入和历史交付的实际资料目录")
        require(not destination.is_relative_to(folder.resolve()), "请将学习目录放在资料目录之外")
        for path in _children(folder):
            require(
                path.is_dir() and path.name in FOLDERS,
                f"未指定用途：{path.name}。请明确资料角色，独立验收件须另存",
            )
            groups[FOLDERS[path.name]] = [path]

    seen = set()
    result = {}
    for role, paths in groups.items():
        files = list(expand(paths, destination))
        for item in files:
            key = item.path.resolve()
            require(key not in seen, f"资料路径重复，请核对登记范围：{item.relative}")
            seen.add(key)
        result[role] = files
    require(result["input"] and result["history"], "同一项目的历史输入和历史交付各需至少一份文件")
    return result


def materials(paths, destination):
    """Expand the complete unlabelled batch. Do not silently skip possible evaluation material."""
    destination = Path(destination).resolve()
    selected, seen = list(expand(paths, destination)), set()
    for item in selected:
        key = item.path.resolve()
        require(key not in seen, f"资料路径重复，请核对登记范围：{item.relative}")
        seen.add(key)
    require(selected, "请至少登记一份可读取的学习资料")
    return selected
