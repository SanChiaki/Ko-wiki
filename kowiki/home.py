"""Where the knowledge base lives, and how to create one.

The tools and rules in this folder can be dropped into any project, while the
knowledge base itself (raw/, wiki/, schema/, derived/, log.md) is a single
directory shared by all of them. This module finds that directory.
"""
from __future__ import annotations

import datetime
import os
import shutil
from pathlib import Path

import yaml

from .core import LOCAL_PATH, LOCAL_SECTIONS, ONTOLOGY_PATH

ENV_VAR = "KOWIKI_HOME"
TEMPLATE = Path(__file__).resolve().parent / "template"


def config_file() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or str(Path.home() / ".config")
    return Path(base) / "kowiki" / "home"


def looks_like_kb(path: Path) -> bool:
    return (path / "wiki").is_dir() and (path / "schema" / "ontology.yaml").is_file()


def resolve(explicit: str | None = None) -> tuple[Path | None, str]:
    """Return (root, where the answer came from). First match wins:
    --root, $KOWIKI_HOME, the remembered path in the config file, the current directory."""
    if explicit:
        return Path(explicit).expanduser(), "--root"
    env = os.environ.get(ENV_VAR, "").strip()
    if env:
        return Path(env).expanduser(), f"环境变量 {ENV_VAR}"
    cfg = config_file()
    try:
        remembered = cfg.read_text(encoding="utf-8").strip()
    except OSError:
        remembered = ""
    if remembered:
        return Path(remembered).expanduser(), str(cfg)
    if looks_like_kb(Path.cwd()):
        return Path.cwd(), "当前目录"
    return None, ""


def init(target: Path) -> list[str]:
    """Copy the template into `target`. Existing files are never overwritten. Returns what was created."""
    created: list[str] = []
    for src in sorted(TEMPLATE.rglob("*")):
        rel = src.relative_to(TEMPLATE)
        dst = target / rel
        if src.is_dir():
            dst.mkdir(parents=True, exist_ok=True)
        elif not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            created.append(rel.as_posix())
    return created


def remember(target: Path) -> Path:
    cfg = config_file()
    cfg.parent.mkdir(parents=True, exist_ok=True)
    cfg.write_text(str(target.resolve()) + "\n", encoding="utf-8")
    return cfg


def _version(data) -> int:
    try:
        return int((data or {}).get("version") or 0)
    except (TypeError, ValueError, AttributeError):
        return 0


def _load(path: Path):
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None
    return data if isinstance(data, dict) else None


LOCAL_HEADER = """# 这个知识库自己的本体补充：领域，以及人批准的子类型、关系、规则。
# 它叠加在标准本体 ontology.yaml 之上。工具升级时只替换 ontology.yaml，这个文件不会被动。
# 可以写的部分：domains、types、relations、defined_classes、rules、disjoint。
"""


def upgrade_ontology(root: Path) -> str | None:
    """Bring the knowledge base's standard ontology up to the version shipped with the tools.

    Runs only when the shipped `version` is higher than the knowledge base's. The standard file is
    replaced as a whole (the old one is kept as a backup); whatever the knowledge base had added to
    it is moved to schema/local.yaml first, so nothing of its own is lost. Returns a report, or None.
    """
    shipped_path, current_path = TEMPLATE / ONTOLOGY_PATH, root / ONTOLOGY_PATH
    shipped, current = _load(shipped_path), _load(current_path)
    if shipped is None or current is None or _version(shipped) <= _version(current):
        return None
    local_path = root / LOCAL_PATH
    local = _load(local_path) or {}
    moved: list[str] = []
    replaced: list[str] = []
    for key, shape in LOCAL_SECTIONS.items():
        old, new = current.get(key), shipped.get(key)
        if not isinstance(old, shape):
            continue
        if shape is dict:
            new = new if isinstance(new, dict) else {}
            for name, spec in old.items():
                if name not in new:
                    if name not in (local.get(key) or {}):
                        local.setdefault(key, {})[name] = spec
                        moved.append(f"{key}.{name}")
                elif spec != new[name]:
                    replaced.append(f"{key}.{name}")
        else:
            new = new if isinstance(new, list) else []
            for item in old:
                if item not in new and item not in (local.get(key) or []):
                    same_id = isinstance(item, dict) and any(isinstance(n, dict) and n.get("id") == item.get("id") for n in new)
                    if same_id:
                        replaced.append(f"{key}.{item.get('id')}")
                    else:
                        local.setdefault(key, []).append(item)
                        moved.append(f"{key}：{item.get('id') if isinstance(item, dict) else item}")
    backup = current_path.with_name(f"ontology.v{_version(current)}.bak.yaml")
    shutil.copyfile(current_path, backup)
    if moved or not local_path.exists():
        body = yaml.safe_dump(local, allow_unicode=True, sort_keys=False) if local else "domains: {}\n"
        local_path.write_text(LOCAL_HEADER + body, encoding="utf-8")
    shutil.copyfile(shipped_path, current_path)
    lines = [
        f"标准本体从版本 {_version(current)} 自动更新到版本 {_version(shipped)}。旧文件备份在 {backup.relative_to(root).as_posix()}。",
        f"挪到 {LOCAL_PATH} 的本库自有内容：{'、'.join(moved) if moved else '无'}。",
        f"被新版本替换的标准定义：{'、'.join(replaced) if replaced else '无'}。",
    ]
    log = root / "log.md"
    if log.exists():
        with log.open("a", encoding="utf-8") as handle:
            handle.write(f"\n## [{datetime.date.today().isoformat()}] ontology | 工具升级，标准本体自动更新\n\n" + "".join(f"- {line}\n" for line in lines))
    return "\n".join(lines)
