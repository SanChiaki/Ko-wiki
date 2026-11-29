"""Where the knowledge base lives, and how to create one.

The tools and rules in this folder can be dropped into any project, while the
knowledge base itself (raw/, wiki/, schema/, derived/, log.md) is a single
directory shared by all of them. This module finds that directory.
"""
from __future__ import annotations

import os
import shutil
from pathlib import Path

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
