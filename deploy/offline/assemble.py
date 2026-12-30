"""Internal release step. Run only through deploy/build_offline.py in a temporary Git export."""

import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
TREE = HERE.parents[1]
WORK = TREE.parent
sys.path.insert(0, str(HERE))

import run
import wheels

RUNTIME = "Ko-wiki-运行包.zip"
EMPTY = "空白业务项目.zip"
MANUAL = "内网落地指南.md"


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as f:
        f.write(data.encode("utf-8") if isinstance(data, str) else data)


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def entries(root):
    result = {}
    for path in sorted(root.rglob("*")):
        relative = path.relative_to(root)
        if (
            path.is_symlink()
            or any(name in relative.parts for name in ("__pycache__", ".git", ".env", ".venv", ".ssh"))
            or path.suffix.lower() in (".sqlite", ".key", ".pem", ".pyc", ".db", ".env", ".log", ".p12")
        ):
            raise ValueError(f"拒绝分发 {relative}")
        if path.is_file():
            result[relative.as_posix()] = path
    return result


def pack(root, target):
    with ZipFile(target, "x") as z:
        for name, path in entries(root).items():
            info = ZipInfo(root.name + "/" + name, (2000, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            info.compress_type = ZIP_STORED if path.suffix in (".zip", ".whl") else ZIP_DEFLATED
            z.writestr(info, path.read_bytes())
    with ZipFile(target) as check:
        if check.testzip() is not None:
            raise ValueError("压缩包完整性检查失败")


def manifest(root, commit):
    save(root / "REVISION", commit + "\n")
    files = {name: digest(path) for name, path in entries(root).items()}
    data = {"format": "kowiki-offline/1", "commit": commit, "files": files}
    save(root / "manifest.json", json.dumps(data, ensure_ascii=False, sort_keys=True, indent=2) + "\n")


def stage(runtime):
    source = runtime / "source"
    source.mkdir(parents=True)
    for name in ("README.md", "AGENTS.md", "CLAUDE.md"):
        shutil.copyfile(TREE / name, source / name)
    for name in ("kowiki", "docs"):
        shutil.copytree(TREE / name, source / name)
    # The source copy includes the review contract, never developer caches,
    # downloaded browsers, or Node modules. Serving a release needs none of these.
    for name in (
        "ci/boundaries.py", "ci/check.py", "ci/quick.py", "ci/web-boundaries.cjs",
        "ci/test_boundaries.py", "ci/test_validation.py",
        "ci/package.json", "ci/package-lock.json",
        ".github/CODEOWNERS", ".github/PULL_REQUEST_TEMPLATE.md",
    ):
        save(source / name, (TREE / name).read_bytes())
    # Fail closed on project assets accidentally tracked in a source directory.
    for library in ("kowiki", "docs", "examples"):
        for name, path in entries(TREE / library).items():
            if path.suffix.lower() in (
                ".xlsx",
                ".pptx",
                ".xls",
                ".ppt",
                ".zip",
                ".whl",
                ".heic",
                ".docx",
            ):
                raise ValueError(f"源码目录包含待复核的二进制交付件 {library}/{name}")
    shutil.copytree(TREE / "examples", source / "examples")
    # Populate both clients from the canonical skills without requiring symlinks.
    for client in (".agents", ".claude"):
        shutil.copytree(source / "kowiki/skills", source / client / "skills")
    for name in ("README.md", "run.py", "batch.py"):
        shutil.copyfile(HERE / name, runtime / name)
    shutil.copytree(HERE / "ops", runtime / "ops")


def checks(runtime, blank, commit):
    """The core release is built, installed and tested without any enterprise repository."""
    env = run.env()
    exe = run.install(WORK / "build-venv", root=runtime)
    source = runtime / "source"

    def command(*args):
        subprocess.run([exe, "-B", "-m", "kowiki", *args], cwd=source, env=env, check=True)

    command("init", blank, "--project", "business", "--goal", "根据获准的业务输入制作可追溯的交付件。")
    shutil.copytree(blank, runtime / "blank")
    manifest(runtime, commit)
    verify = [exe, "-I", "-B", runtime / "run.py", "verify"]
    subprocess.run(verify, env=env, check=True)
    subprocess.run(
        [exe, "-I", "-B", source / "examples/check_batch.py", "--runtime", runtime],
        env=env,
        check=True,
        cwd=WORK,
    )
    for kind in ("generic", "stock"):
        project = ("--dir", WORK / "work", "--id", kind)
        command("studio", "create", *project, "--type", kind, "--name", "合成回放")
        command("studio", "export", *project, "--out", WORK / f"{kind}.zip")
    subprocess.run(verify, env=env, check=True)


def build(commit, out, cache):
    out.mkdir(parents=True, exist_ok=True)
    title = f"Ko-wiki-{commit[:12]}-内网移交包"
    target = out / (title + ".zip")
    sidecar = target.with_suffix(".zip.sha256")
    if target.exists() or sidecar.exists():
        raise ValueError("发行文件已存在。请换用新的 --out 目录。")
    bundle = WORK / title
    bundle.mkdir()
    runtime, blank = WORK / "ko-runtime", WORK / "business"
    stage(runtime)
    manual = (TREE / "docs/intranet.md").read_text(encoding="utf-8")
    manual = manual.replace("/blob/main/", f"/blob/{commit}/")
    save(runtime / "GUIDE.md", manual)
    save(bundle / MANUAL, manual)
    save(bundle / "应用扩展接口.md", (TREE / "docs/extensions.md").read_bytes())
    wheels.provision(runtime, cache)
    checks(runtime, blank, commit)
    pack(runtime, bundle / RUNTIME)
    pack(blank, bundle / EMPTY)
    save(bundle / "REVISION", commit + "\n")
    save(
        bundle / "先读我.txt",
        (HERE / "start.txt").read_text(encoding="utf-8").replace("@COMMIT@", commit),
    )
    save(bundle / "SHA256SUMS.txt", "".join(f"{digest(p)}  {k}\n" for k, p in entries(bundle).items()))
    packed = WORK / target.name
    pack(bundle, packed)
    checksum = f"{digest(packed)}  {target.name}\n"
    save(target, packed.read_bytes())
    save(sidecar, checksum)
    print("发行完成", target, "\nSHA-256", checksum)


if __name__ == "__main__":
    COMMIT, output, *wheelhouse = sys.argv[1:]
    try:
        build(COMMIT, Path(output), Path(wheelhouse[0]) if wheelhouse else None)
    except subprocess.CalledProcessError as exc:
        raise SystemExit(exc.returncode) from None
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from None
