"""Resolve explicitly labelled learning folders without guessing roles or sampling files."""

from pathlib import Path

from ... import sources
from ...ontology import require

FOLDERS = {"历史输入": "input", "历史交付": "history", "通用参考": "reference"}


def _check_link(path):
    require(
        not path.is_symlink() and not getattr(path, "is_junction", lambda: False)(),
        f"资料目录不能包含链接，请核对原件范围：{path}",
    )


def _children(folder):
    # Only skip known filesystem metadata. An unexpected source must not quietly disappear.
    for path in sorted(folder.iterdir()):
        _check_link(path)
        if path.name in (".DS_Store", "Thumbs.db", "desktop.ini") and path.is_file():
            continue
        require(not path.name.startswith((".", "~$")), f"请移出隐藏项或临时文件：{path}")
        yield path


def _expand(path, destination):
    if path.is_dir():
        require(not destination.is_relative_to(path.resolve()), "请将学习目录放在资料目录之外")
        for child in _children(path):
            yield from _expand(child, destination)
    else:
        require(path.is_file(), f"找不到普通文件：{path}")
        require(
            path.suffix.lower() in sources.FORMATS + sources.STUDY_IMAGES,
            f"不支持该文件，请转换格式或核对登记范围：{path}",
        )
        yield path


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
        files = []
        for path in paths:
            _check_link(path)
            for item in _expand(path, destination):
                key = item.resolve()
                require(key not in seen, f"资料路径重复，请核对登记范围：{item}")
                seen.add(key)
                files.append(item)
        result[role] = files
    require(result["input"] and result["history"], "同一项目的历史输入和历史交付各需至少一份文件")
    return result
