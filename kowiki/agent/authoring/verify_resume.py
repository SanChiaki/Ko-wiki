"""Verify a stopped study's visual evidence offline, optionally preparing an independent copy."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from collections import Counter
from pathlib import Path

from ... import sources
from ...source_catalog import relative_name
from . import collection, intake, vision
from .session import Session, staging


class Stop(Exception):
    pass


def ensure(ok, message):
    if not ok:
        raise Stop(message)


def no_model(*args, **kwargs):
    raise Stop("意外进入模型调用路径，已在发送前拦截。")


def linked(path):
    return path.is_symlink() or getattr(path, "is_junction", lambda: False)()


def inventory(root):
    ensure(root.is_dir() and not linked(root), "需要真实的学习根目录。")
    ensure(not os.path.lexists(root / ".learning"), "检测到 .learning。先确认原写入进程完全退出，不要删锁。")
    result = {}
    todo = [root]
    while todo:
        folder = todo.pop()
        for p in folder.iterdir():
            meta = p.lstat()
            ensure(not linked(p), "学习目录中存在链接，停止复制。")
            if stat.S_ISDIR(meta.st_mode):
                todo.append(p)
            else:
                ensure(stat.S_ISREG(meta.st_mode), "学习目录中存在特殊文件，停止复制。")
            result[p.relative_to(root)] = (
                meta.st_dev,
                meta.st_ino,
                meta.st_size,
                meta.st_mtime_ns,
                meta.st_ctime_ns,
            )
    return result


def sha(path):
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1024 * 1024), b""):
            h.update(block)
    return h.digest()


def copy_verified(src, dst):
    src, dst = Path(src), Path(dst)
    shutil.copyfile(src, dst)
    ensure(sha(src) == sha(dst), "副本与原目录文件字节不一致。")
    return dst


class MissingReceipt(FileNotFoundError):
    pass


class ReceiptError(ValueError):
    """Expose a local content key, never a prompt, image, original filename or model response."""


def checked_receipt(key, operation, *args):
    try:
        return operation(*args)
    except FileNotFoundError as exc:
        raise MissingReceipt("缺少视觉回执或关联 PNG，请从可信备份核对。") from exc
    except (ValueError, KeyError, TypeError, AttributeError, OSError) as exc:
        code = key if isinstance(key, str) and re.fullmatch("[0-9a-f]{64}", key) else "编号无效"
        raise ReceiptError("请从可信备份核对该视觉回执及其 PNG，回执编号 " + code) from exc


class Miss(Exception):
    """A cache miss is a prediction. Never execute the uncached model request."""


def audit(root, count, floor, *, registered_from=None):
    required = (
        ("intake.json", "project.yaml") if registered_from else ("intake.json", "project.yaml", "batch.json")
    )
    ensure(
        all((root / n).is_file() for n in required) and (root / "vision").is_dir(),
        "缺少批次清单、登记文件或 vision 目录。",
    )
    s = Session(root, invoke=no_model)
    if registered_from is None:
        state = s.get("batch")
        ensure(
            s.manifest.get("collection")
            and state.get("images") is True
            and state.get("scope") == sources.fingerprint(s.manifest),
            "需要原始图文授权的 --materials 批次，且学习范围必须一致。",
        )
    else:
        ensure(not (root / "batch.json").exists() and "agent" in s.manifest, "新登记不应携带旧批次状态。")
    files = s.manifest["files"]
    ensure(count is None or len(files) == count, "批次材料总数与指定值不一致。")
    report = collection.describe(s)
    baseline = registered_from or report.get("activity", {})
    old = baseline.get("completed") if baseline.get("phase") == "images" else None
    folder = root / "vision"
    stored = {p.stem for p in folder.glob("*.json") if not p.name.endswith(".report.json")}
    ensure(all(re.fullmatch("[0-9a-f]{64}", k) for k in stored), "存在无法识别的视觉回执文件。")
    matched = set()
    tasks = Counter(
        total=0,
        fullyCached=0,
        needsOriginal=0,
        needsZoomOnly=0,
        noReadableImage=0,
        cachedPending=0,
        cachedUncertain=0,
    )
    receipts = Counter(stored=len(stored), original=0, zoom=0)

    def hit(key, n):
        ensure(key in stored and key not in matched, "回执缺失或重复绑定。")
        matched.add(key)
        receipts["original" if n == 1 else "zoom"] += 1

    def done(row):
        tasks["total"] += 1
        if not row.get("calls"):
            tasks["noReadableImage"] += 1
        else:
            tasks["fullyCached"] += 1
            tasks["cachedPending"] += int(row["state"] == "pending")
            tasks["cachedUncertain"] += int(row["state"] == "read" and bool(row.get("uncertain")))

    historical = set()

    def replay(materials, *, hosted, archive=False):
        # Repeat inventory, rendering, zoom and validation. The offline reader cannot
        # turn a cache miss into a live request, even when a provider is configured.
        class CachedOnly(vision.Study):
            def _ready(self, invoke):
                return invoke is no_model

            def _ask(self, scope, prompt, check, pages):
                key = vision._request(scope, prompt, pages)
                if key not in stored or (archive and key in matched):
                    raise Miss(len(pages))
                result, used = checked_receipt(key, super()._ask, scope, prompt, check, pages)
                ensure(key == used, "请求编号不一致。")
                if archive:
                    historical.add(used)
                else:
                    hit(used, len(pages))
                return result, used

        s.hosted = hosted
        reader = vision.reader_for(s, authorized=True, reader_type=CachedOnly)
        for index, m in enumerate(materials, 1):
            if not archive and sys.stderr.isatty() and (index == 1 or index % 50 == 0):
                print(f"离线核对材料 {index}/{len(files)}，已命中 {len(matched)} 条回执", file=sys.stderr)
            try:
                for job in vision.jobs_for(s, reader, m):
                    try:
                        row = reader.read(job)
                    except Miss as exc:
                        if not archive:
                            tasks["total"] += 1
                            tasks["needsOriginal" if exc.args[0] == 1 else "needsZoomOnly"] += 1
                    else:
                        if not archive:
                            done(row)
            finally:
                s.source.cache.pop(m["ref"], None)
        ensure(reader.calls == 0, "预检未能维持离线状态。")

    for meta in files:
        s.source.attachment(meta["ref"], meta["name"])
    if s.visual:
        # The engine restores the sealed report directly, without re-encoding its PNGs.
        meta = {m["ref"]: m for m in files}
        for row in s.visual["rows"]:
            m = meta[row["ref"]]
            ensure(row["role"] == m["role"] and row["file"] == m["sha256"], "总报告的原件绑定不符。")
            if row.get("calls"):
                held = sorted(
                    k.split("/", 1)[1] for k in s.manifest["hold"] if k.startswith(row["ref"] + "/")
                )
                checked_receipt(row["calls"][0], vision.verify_calls, folder, row, m["role"], held)
                for index, key in enumerate(row["calls"], 1):
                    hit(key, index)
            done(row)
    else:
        # Legacy progress has no driver field. Only the active channel counts toward resumption.
        replay(files, hosted=baseline.get("driver") == "host")

    # Switching channels before the report was sealed can leave valid older
    # observations. Use each scope only to locate the document, then recompute
    # the full request from its snapshot. Never count these toward the reuse floor.
    active = {row["source"]: row.get("driver") == "host" for row in s.visual["rows"]} if s.visual else {}
    previous = {False: set(), True: set()}
    for key in stored - matched:
        scope = checked_receipt(key, lambda: s.get("vision/" + key)["scope"])
        if not isinstance(scope, dict) or not isinstance(scope.get("ref"), str):
            continue
        hosted = scope.get("driver") == "host"
        current = active.get(scope.get("source")) if s.visual else s.hosted
        if current is not None and current != hosted:
            previous[hosted].add(scope["ref"])
    for hosted, refs in previous.items():
        if refs:
            replay((m for m in files if m["ref"] in refs), hosted=hosted, archive=True)
    receipts.update(matched=len(matched), historical=len(historical), unmatched=len(stored - matched - historical))
    warnings = []
    if receipts["unmatched"]:
        warnings.append("有旧回执未命中。请核对宿主、图像配置、原件、编号、提示词、图片渲染和放大依赖。")
    if len(matched) < floor:
        warnings.append("可复用回执少于指定下限。")
    if old is not None and tasks["fullyCached"] < old:
        warnings.append("完整命中数低于旧图片进度。原来就无法读取的图也可能计入旧进度，需先核对。")
    return {
        "ok": not warnings,
        "liveDshCalls": 0,
        "materials": len(files),
        "status": report["status"],
        "phase": baseline.get("phase"),
        "oldCompletedImageTasks": old,
        "agentRegistered": "agent" in s.manifest,
        "pinnedVisionReport": bool(s.visual),
        "imageTasks": dict(tasks),
        "receipts": dict(receipts),
        "minimumNewImageCalls": tasks["needsOriginal"] + tasks["needsZoomOnly"],
        "warnings": warnings,
    }


def new_ability_agent(src, dst, name):
    """Optional fresh enrollment via the official entry point. Never re-sign an old manifest."""
    old = Session(src, invoke=no_model)
    m = old.manifest
    opts = m.get("collection", {})
    ensure(
        not m.get("agent")
        and not m.get("hold")
        and opts.get("mode") in ("auto", "ability")
        and "base" not in opts,
        "仅支持无 Agent ID、无基础 Wiki、未指定仅知识的旧图文批次。",
    )
    ensure(
        sources.same(old.get("batch"), {"scope": sources.fingerprint(m), "images": True}),
        "学习已进入后续阶段或旧范围不符，请保留原登记走完整副本路径。",
    )
    progress = old.get("reading-progress")
    allowed = {
        "project.yaml",
        "draft.yaml",
        "sources",
        "intake.json",
        "batch.json",
        "reading-progress.json",
        "vision",
        ".DS_Store",
        "desktop.ini",
        "Thumbs.db",
    }
    ensure(
        progress.get("phase") == "images"
        and progress.get("files") == len(m["files"])
        and {p.name for p in src.iterdir()} <= allowed
        and not any((src / "vision").glob("*.report.json")),
        "仅适用旧版第一轮读图中断且没有其他学习产物的目录。请改用完整副本路径。",
    )
    # Changing decoders can change image coordinates and invalidate a previously valid receipt.
    catalogue = m["files"][0].get("catalogue", False)
    ensure(
        type(catalogue) is bool and all(f.get("catalogue", False) is catalogue for f in m["files"]),
        "资料读取方式不一致，请改用完整副本路径。",
    )
    # One private subdirectory per input preserves both order and duplicate basenames.
    with tempfile.TemporaryDirectory(dir=dst.parent) as scratch:
        paths = []
        for i, f in enumerate(m["files"]):
            filename = f["name"]
            ensure(
                isinstance(filename, str)
                and filename not in ("", ".", "..")
                and not any(c in filename for c in ("/", "\\", ":", "\0"))
                and Path(filename).name == filename
                and f["role"] == "reference",
                "资料名称或角色不适合重新登记，请改用完整副本路径。",
            )
            relative = relative_name(f.get("relativePath", filename))
            ensure(relative.rsplit("/", 1)[-1] == filename, "资料路径与名称不符，请改用完整副本路径。")
            stored = Path(scratch) / str(i) / filename
            stored.parent.mkdir(mode=0o700)
            with stored.open("xb") as handle:
                old.source.attachment(f["ref"], filename).copy_to(handle)
            paths.append(intake.Material(stored, relative))
        collection.register(
            dst, paths, goal=opts["goal"], mode=opts["mode"], agent_name=name, catalogue=catalogue,
            ontology_study=opts.get("ontologyStudy", False),
        )
    new = Session(dst, invoke=no_model)
    expected = {**opts, "mode": opts["mode"] if opts["goal"] else "ability"}
    ensure(
        sources.same(new.manifest, {**m, "collection": expected, "agent": new.manifest["agent"]})
        and all(sha(src / n) == sha(dst / n) for n in ("project.yaml", "draft.yaml")),
        "原件、引用顺序、角色、项目或目标与新登记不一致。",
    )
    shutil.copytree(src / "vision", dst / "vision", copy_function=copy_verified, symlinks=True)
    inventory(dst)
    return progress, {"newAgentEnrollment": True, "previousMode": opts["mode"], "newMode": expected["mode"]}


def check(args):
    ensure(args.min_receipts >= 0, "回执下限不可为负。")
    ensure(not linked(args.source), "请指定真实学习目录。")
    src = args.source.resolve(strict=True)
    before = inventory(src)

    def unchanged():
        ensure(inventory(src) == before, "检查或复制过程中原目录发生变化，请等写入完全停止后重试。")

    name = getattr(args, "new_ability_agent", None)
    if args.copy_to is None:
        ensure(name is None, "新登记需要独立的新目录。")
        result = audit(src, args.expect_materials, args.min_receipts)
        unchanged()
        return {**result, "copyCreated": False}
    dst = args.copy_to
    ensure(not os.path.lexists(dst) and not linked(dst), "副本必须使用全新的不存在路径。")
    dst = dst.resolve()
    ensure(not dst.is_relative_to(src) and not src.is_relative_to(dst), "副本和原目录不可互相包含。")
    with staging(dst) as base:
        if name is None:
            shutil.copytree(src, base, copy_function=copy_verified, symlinks=True)
            base.chmod(0o700)
            ensure(inventory(base).keys() == before.keys(), "副本文件列表不一致。")
            result = audit(base, args.expect_materials, args.min_receipts)
        else:
            prior, info = new_ability_agent(src, base, name)
            result = {**audit(base, args.expect_materials, args.min_receipts, registered_from=prior), **info}
        unchanged()
        ensure(not os.path.lexists(dst), "副本目标已被占用。")
        if not result["ok"]:
            raise Rejected(result)
    return {**result, "copyCreated": True}


class Rejected(Exception):
    pass


def main(argv=None):
    parser = argparse.ArgumentParser(description="核验旧批次视觉回执。可选生成独立的全量副本。")
    parser.add_argument("--source", type=Path, required=True, help="已停写的原批次目录，内含 intake.json")
    parser.add_argument("--copy-to", type=Path, help="外部全新目录，只在核验通过后生成")
    parser.add_argument(
        "--new-ability-agent",
        metavar="NAME",
        help="可选，在独立新目录登记具名 Agent，未指定目标的 auto 将转为 ability。只适用于旧版首轮读图阶段。",
    )
    parser.add_argument("--expect-materials", type=int)
    parser.add_argument("--min-receipts", type=int, default=0)
    args = parser.parse_args(argv)
    try:
        result = check(args)
    except Rejected as exc:
        result = {**exc.args[0], "copyCreated": False}
    except (Stop, ReceiptError, MissingReceipt) as exc:
        result = {"ok": False, "error": str(exc)}
    except (OSError, ValueError, TypeError, LookupError, AttributeError, OverflowError, RecursionError) as exc:
        # Do not print a material path, rendered text or a model answer in a shared report.
        result = {
            "ok": False,
            "error": type(exc).__name__ + "。请在受控环境核对原件、回执、PNG、批次完整性和读写权限。",
        }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
