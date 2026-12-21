"""Offline launcher for the pinned Ko-wiki pilot. No install into the global Python."""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def env():
    # No demo, model, PYTHONPATH, model credentials or private pip configuration from the host.
    whitelist = (
        "PATH",
        "HOME",
        "TMPDIR",
        "LANG",
        "LC_ALL",
        "LC_CTYPE",
        "SystemRoot",
        "SYSTEMROOT",
        "TEMP",
        "TMP",
        "USERPROFILE",
        "APPDATA",
        "LOCALAPPDATA",
        "COMSPEC",
        "PATHEXT",
        "WINDIR",
        "SystemDrive",
    )
    return {
        **{k: os.environ[k] for k in whitelist if k in os.environ},
        "PYTHONDONTWRITEBYTECODE": "1",
        "PIP_CONFIG_FILE": os.devnull,
        "PYTHONUTF8": "1",
        "PYTHONNOUSERSITE": "1",
    }


def verify():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    commit = (ROOT / "REVISION").read_text(encoding="ascii").strip()
    require(
        re.fullmatch("[a-f0-9]{40}", commit)
        and manifest.get("commit") == commit
        and manifest.get("format") == "kowiki-offline/1"
        and manifest.get("files"),
        "软件版本与清单不一致",
    )
    require(not any(p.is_symlink() for p in ROOT.rglob("*")), "分发目录不接受链接")
    for name, digest in manifest["files"].items():
        f = (ROOT / name).resolve()
        require(
            f.is_relative_to(ROOT)
            and f.is_file()
            and hashlib.sha256(f.read_bytes()).hexdigest() == digest,
            "缺失或改动的文件　" + name,
        )
    extras = [
        str(f.relative_to(ROOT))
        for f in ROOT.rglob("*")
        if f.is_file()
        and f.name not in (".DS_Store", "Thumbs.db")
        and not ("__pycache__" in f.parts and f.suffix == ".pyc")
        and f != ROOT / "manifest.json"
        and f.relative_to(ROOT).as_posix() not in manifest["files"]
    ]
    require(not extras, "分发目录发现清单以外的文件，请使用全新解压目录　" + ", ".join(extras[:3]))
    print(
        "校验通过　Ko-wiki " + commit[:12] + "　共 " + str(len(manifest["files"])) + " 个文件", flush=True
    )


def execute(args, cwd=ROOT):
    subprocess.run([str(i) for i in args], env=env(), cwd=cwd, check=True)


def python(venv):
    return venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")


def fresh(path):
    path = Path(path).expanduser().resolve()
    require(not path.is_relative_to(ROOT), "工作目录请设在分发包以外")
    require(not path.exists(), "为保留历史，输出目录须为新路径　" + str(path))
    return path


def install(path, *, root=ROOT):
    require(
        sys.implementation.name == "cpython" and sys.version_info[:2] == (3, 12),
        "此包需要 CPython 3.12，含 venv 和 ensurepip。Linux 还需 glibc。",
    )
    require(not path.exists(), "请使用空闲的环境路径")
    execute([sys.executable, "-I", "-m", "venv", path])
    exe = python(path)
    execute(
        [
            exe,
            "-I",
            "-m",
            "pip",
            "--isolated",
            "--disable-pip-version-check",
            "install",
            "--no-index",
            "--no-cache-dir",
            "--no-compile",
            "--require-hashes",
            "--only-binary=:all:",
            "--find-links",
            root / "wheels",
            "-r",
            root / "requirements.lock",
        ]
    )
    execute([exe, "-I", "-m", "pip", "--isolated", "--disable-pip-version-check", "check"])
    execute(
        [
            exe,
            "-B",
            "-c",
            "from kowiki.studio import deck, server, station; import sqlite3; assert sqlite3.connect(':memory:').execute(\"select json_valid('{}')\").fetchone()==(1,)",
        ],
        cwd=root / "source",
    )
    execute([exe, "-I", "-B", root / "batch.py", "--help"])
    print("离线环境已安装　" + str(exe), flush=True)
    return exe


def main():
    os.umask(0o077)
    cli = argparse.ArgumentParser(description="Ko-wiki 内网试点工具，默认不连接模型")
    sub = cli.add_subparsers(required=True, dest="cmd")
    sub.add_parser("verify", help="按本地清单校验分发文件")
    p = sub.add_parser("install", help="在分发目录外安装离线虚拟环境")
    p.add_argument("path", type=Path)
    args = cli.parse_args()
    verify()
    if args.cmd == "install":
        install(fresh(args.path))


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        raise SystemExit(130) from None
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
