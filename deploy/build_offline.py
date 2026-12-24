"""Build a release from a trusted Git revision, never from a developer's working tree."""

import argparse
import os
import re
import subprocess
import sys
import tarfile
import tempfile
from io import BytesIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INCLUDE = (
    "AGENTS.md", "CLAUDE.md", "README.md", "kowiki", "docs", "examples", "deploy/offline",
    "ci", ".github/CODEOWNERS", ".github/PULL_REQUEST_TEMPLATE.md",
)


def git(*args):
    return subprocess.check_output(["git", "-C", ROOT, *args])


def checkout(commit, dest):
    data = git("archive", "--format=tar", commit, "--", *INCLUDE)
    with tarfile.open(fileobj=BytesIO(data)) as archive:
        for entry in archive:
            if not (entry.isfile() or entry.isdir()):
                raise ValueError(f"发行源码不能包含链接或特殊文件 {entry.name}")
        archive.extractall(dest, filter="data")
    if not (dest / "deploy/offline/assemble.py").is_file():
        raise ValueError("该提交没有离线构建入口，请选择支持发行的版本")


def main():
    parser = argparse.ArgumentParser(description="从指定 Git 提交构建 Ko-wiki 内网移交包")
    parser.add_argument("--ref", default="HEAD", help="受信任的 Git 提交、分支或标签。默认 HEAD")
    parser.add_argument("--out", type=Path, default=ROOT / "dist", help="存放发行包和摘要的目录")
    parser.add_argument("--wheelhouse", type=Path, help="只用该目录中符合锁定哈希的 wheel，完全断网构建")
    args = parser.parse_args()
    if sys.implementation.name != "cpython" or sys.version_info[:2] != (3, 12):
        parser.error("构建机需要 CPython 3.12 和 venv")
    commit = git("rev-parse", "--verify", "--end-of-options", args.ref + "^{commit}").decode().strip()
    if not re.fullmatch("[0-9a-f]{40}", commit):
        parser.error("需要确切的 Git 提交")
    print("构建版本", commit, "（仅已提交内容）", flush=True)
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="kowiki-release-") as work:
        tree = Path(work) / "tree"
        checkout(commit, tree)
        command = [
            sys.executable,
            "-I",
            "-B",
            tree / "deploy/offline/assemble.py",
            commit,
            args.out.expanduser().resolve(),
        ]
        if args.wheelhouse:
            command.append(args.wheelhouse.expanduser().resolve())
        # Even the file list, locks, guide and assembly logic come from the selected revision.
        subprocess.run(command, cwd=tree, check=True)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, tarfile.TarError) as exc:
        raise SystemExit(str(exc)) from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
