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

import guide
import run
import wheels

RUNTIME = "Ko-wiki-运行包.zip"
EXAMPLE = "站点LLD-工具与出稿示例.zip"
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


def stage(runtime, example):
    source = runtime / "source"
    source.mkdir(parents=True)
    for name in ("README.md", "AGENTS.md", "CLAUDE.md"):
        shutil.copyfile(TREE / name, source / name)
    for name in ("kowiki", "docs"):
        shutil.copytree(TREE / name, source / name)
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
    shutil.copytree(
        TREE / "examples",
        source / "examples",
        ignore=shutil.ignore_patterns("station_lld", "check_batch.py"),
    )
    # Expand the repository's skill links to ordinary files on platforms without symlinks.
    for client in (".agents", ".claude"):
        shutil.copytree(source / "kowiki/skills", source / client / "skills")
    for name in ("README.md", "run.py", "batch.py"):
        shutil.copyfile(HERE / name, runtime / name)
    shutil.copytree(HERE / "ops", runtime / "ops")
    shutil.copytree(TREE / "examples/station_lld", example)
    shutil.copyfile(TREE / "examples/check_batch.py", example / "check_batch.py")


def checks(runtime, example, lab, blank, commit):
    """Run the same public launchers that the recipient will receive, with a disposable environment."""
    py = runtime / "run.py"
    # Wheels were checked by provision(). Install using the recipient's exact bootstrap function.
    env = run.env()
    venv = WORK / "build-venv"
    exe = run.install(venv, root=runtime)
    subprocess.run(
        [
            exe,
            "-B",
            "-m",
            "kowiki",
            "init",
            blank,
            "--project",
            "site-lld",
            "--goal",
            "编制项目级站点方案 LLD PPT，供设计评审。",
        ],
        env=env,
        cwd=runtime / "source",
        check=True,
    )
    shutil.copytree(blank, runtime / "blank")
    manifest(runtime, commit)
    manifest(example, commit)
    subprocess.run([exe, "-I", "-B", py, "verify"], env=env, check=True)
    env["KOWIKI_PPT_EA_FONT"] = "Noto Sans CJK SC"
    for name, extra in (("check_batch", []), ("check_host", []), ("pilot", ["--example", "--out", lab])):
        subprocess.run(
            [exe, "-I", "-B", example / (name + ".py"), "--runtime", runtime, *extra],
            env=env,
            check=True,
            cwd=WORK,
        )


def public_sample(lab, bundle):
    """Positive list. The synthetic workspace, tokens, simulation registry and logs never leave WORK."""
    report = json.loads((lab / "lab-receipt.json").read_text(encoding="utf-8"))
    if not (
        report["fixture_only"]
        and not report["external_access"]
        and not report["customer_approved"]
        and report["standard"]["dora"] == "rehearsed"
        and report["project"]["with_missing_edge"] == "blocked"
    ):
        raise ValueError("合成演练未满足发行条件")
    artifacts = ["lab-receipt.json", "inputs/design@1.xlsx", "inputs/survey@1.xlsx", "inputs/plan@1.xlsx"]
    artifacts += [
        "project/" + name
        for name in (
            "delivery.pptx",
            "evidence.csv",
            "lineage.html",
            "lineage.json",
            "verified-paths.json",
            "missing-connection.html",
            "missing-connection.json",
            "synthetic-rubric.xlsx",
            "synthetic-check.html",
            "synthetic-check.json",
        )
    ]
    for row in report["sites"]:
        sha = row["receipt"]
        name = "receipts/" + sha + ".json"
        if (
            not len(sha) == 64
            or hashlib.sha256((lab / name).read_bytes().rstrip(b"\n")).hexdigest() != sha
        ):
            raise ValueError("合成回执与演练记录不一致")
        artifacts.append(name)
    for name in artifacts:
        save(bundle / "合成演练" / name, (lab / name).read_bytes())


def build(commit, out, cache):
    out.mkdir(parents=True, exist_ok=True)
    title = f"Ko-wiki-{commit[:12]}-内网移交包"
    target = out / (title + ".zip")
    sidecar = target.with_suffix(".zip.sha256")
    if target.exists() or sidecar.exists():
        raise ValueError("发行文件已存在。请换用新的 --out 目录。")
    bundle = WORK / title
    bundle.mkdir()
    runtime, example = WORK / "ko-runtime", WORK / "ko-example"
    lab, blank = WORK / "lab", WORK / "site-lld"
    stage(runtime, example)
    manual = (TREE / "docs/intranet.md").read_text(encoding="utf-8")
    manual = manual.replace("/blob/main/", f"/blob/{commit}/")
    save(runtime / "GUIDE.md", manual)
    save(bundle / MANUAL, manual)
    chapter = manual.split("## 02　")[1].split("## 03　")[0]
    save(bundle / "工程工具接入.md", "# " + chapter)
    wheels.provision(runtime, cache)
    checks(runtime, example, lab, blank, commit)
    public_sample(lab, bundle)
    pack(runtime, bundle / RUNTIME)
    pack(example, bundle / EXAMPLE)
    pack(blank, bundle / EMPTY)
    save(bundle / "REVISION", commit + "\n")
    save(
        bundle / "先读我.txt",
        (HERE / "start.txt").read_text(encoding="utf-8").replace("@COMMIT@", commit),
    )
    links = {
        RUNTIME: "运行包",
        EMPTY: "空白项目",
        EXAMPLE: "工具与出稿示例",
        MANUAL: "Markdown 手册",
        "工程工具接入.md": "工程工具接入",
        "合成演练/project/synthetic-check.html": "合成评测报告",
    }
    links = {k: (v, (bundle / k).stat().st_size, digest(bundle / k)) for k, v in links.items()}
    save(bundle / "内网落地指南.html", guide.render(manual, lab, commit, links))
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
