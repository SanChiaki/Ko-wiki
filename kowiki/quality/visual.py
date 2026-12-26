"""Optional, local rendering and foreground-aware comparisons of actual page images.

Office is never started for a browser upload. For third-party files, import an
operator's numbered PNGs or explicitly render a trusted file from the CLI.
"""

from __future__ import annotations

import json
import re
import subprocess
from functools import partial
from io import BytesIO
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from PIL import Image, ImageChops, ImageOps

from ..agent.artifacts import fidelity
from ..agent.artifacts.visual import (
    _ink,
    _max_channel,
    _small,
    _sum,
    compare_features,
    features,
    similarity,
)
from ..ontology import require
from ..registry import digest, write_once
from ..sources import inspect_package
from ..workspace import deck
from ..workspace.store import encode
from . import windows_render

__all__ = [
    "_ink",
    "_max_channel",
    "_small",
    "_sum",
    "attach",
    "available",
    "compare_features",
    "enrich",
    "features",
    "image",
    "install_cli",
    "read",
    "render_generated",
    "similarity",
]

_RENDER = BoundedSemaphore(1)


def _bundle(store, pid, sha):
    require(re.fullmatch(r"[a-f0-9]{64}", sha), "文件摘要无效")
    return store.folder(pid) / "rendered" / (sha + ".json")


def read(store, pid, sha):
    if not sha:
        return None
    path = _bundle(store, pid, sha)
    if not path.exists():
        return None
    data = json.loads(path.read_bytes())
    require(data["digest"] == sha, "页面与文稿摘要不符")
    return data


def _renderers():
    for label, program in windows_render.engines():
        yield label, partial(windows_render.export, program=program)
    if which("soffice") and which("pdftoppm"):
        yield "LibreOffice · Poppler", _libreoffice


def available():
    return bool(next(_renderers(), None))


def _png(im):
    buffer = BytesIO()
    im.save(buffer, "PNG", optimize=False)
    return buffer.getvalue()


def attach(store, pid, raw, folder, *, engine="提供的页面图"):
    sha = digest(raw)
    expected = len(fidelity.extract(raw))
    order = {}
    for file in Path(folder).iterdir():
        if file.suffix.lower() not in (".png", ".jpg", ".jpeg"):
            continue
        m = re.search(r"([0-9]+)$", file.stem)
        require(m and int(m[1]) not in order, "请输入以唯一页码结尾的 PNG 或 JPEG 文件")
        order[int(m[1])] = file
    require(
        sorted(order) == list(range(1, expected + 1)),
        f"页面图必须从 1 到 {expected} 连续编号",
    )
    urls = []
    for i in range(1, expected + 1):
        with Image.open(order[i]) as im:
            require(
                im.width * im.height <= 24_000_000 and im.format in ("PNG", "JPEG"),
                "单页图像过大或格式错误",
            )
            im.thumbnail((1440, 1080), Image.Resampling.LANCZOS)
            rgb = Image.new("RGB", im.size, "white")
            rgba = im.convert("RGBA")
            rgb.paste(rgba, mask=rgba.getchannel("A"))
            urls.append(store.put(pid, _png(rgb)))
    info = {"digest": sha, "engine": engine, "pages": urls}
    path = _bundle(store, pid, sha)
    if path.exists():
        require(read(store, pid, sha) == info, "已有另一组页面图，请先复核文稿版本")
    else:
        write_once(path, encode(info))
    return info


def _libreoffice(root):
    subprocess.run(
        [
            which("soffice"),
            "-env:UserInstallation=" + (root / "profile").as_uri(),
            "--headless", "--norestore", "--convert-to",
            'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
            "--outdir", str(root), str(root / "draft.pptx"),
        ],
        check=True, timeout=90, capture_output=True,
    )
    require((root / "draft.pdf").is_file(), "无法生成 PDF，请检查本机字体和渲染器")
    subprocess.run(
        [which("pdftoppm"), "-scale-to", "1280", "-png", str(root / "draft.pdf"), str(root / "page")],
        check=True, timeout=120, capture_output=True,
    )


def _local(store, pid, raw):
    with _RENDER:
        prior = read(store, pid, digest(raw))
        if prior:
            return prior
        inspect_package(raw, ".pptx")
        fidelity.extract(raw)
        failed = []
        for label, render in _renderers():
            # A failed export must never supply missing pages to another renderer.
            with TemporaryDirectory(prefix="kowiki-render-") as tmp:
                root = Path(tmp).resolve()
                (root / "draft.pptx").write_bytes(raw)
                try:
                    render(root)
                    return attach(store, pid, raw, root, engine=label)
                except (OSError, subprocess.SubprocessError, ValueError) as exc:
                    failed.append(label + (" 超时" if isinstance(exc, subprocess.TimeoutExpired) else " 失败"))
        require(failed, "未找到渲染器。Windows 可用桌面版 PowerPoint 或 WPS 演示（需注册 COM），"
                "也可安装 LibreOffice 和 pdftoppm，或导入逐页图片。")
        raise ValueError("、".join(failed) + "。请检查桌面会话、应用授权和字体，或导入逐页图片。")


def render_generated(store, s):
    # Only the bounded native scene made by this application reaches the renderer.
    return _local(store, s["id"], deck.powerpoint(s))


def render_trusted(store, pid, raw):
    """Explicit local CLI trust, or a native deck generated inside the validation service."""
    return _local(store, pid, raw)


def render_trial(store, pid, raw, report):
    require(report.get("artifacts", {}).get("pptx", {}).get("sha256") == digest(raw),
            "试做稿与生成回执不符")
    return _local(store, pid, raw)


def install_cli(store, s, ref, folder=None, trust_local=False):
    if ref == "current":
        raw = deck.powerpoint(s)
    else:
        if ref in ("gold", "submission"):
            ref = s["checks"].get(ref, {}).get("ref")
        doc = s["docs"].get(ref, {})
        require(
            doc.get("ext") == ".pptx" and doc["role"] in ("submission", "gold"),
            "请指定已登记的评测文稿",
        )
        raw = store.blob(s["id"], doc["sha"])
    require(
        bool(folder) != bool(trust_local),
        "请提供逐页图片目录，或显式授权渲染可信的本地文件",
    )
    return (
        attach(store, s["id"], raw, folder) if folder else _local(store, s["id"], raw)
    )


def enrich(store, pid, comparisons, gold, actual):
    from .policy import IMAGE_WEIGHT
    left, right = read(store, pid, gold), read(store, pid, actual)
    mode = bool(left and right)
    for c in comparisons:
        for side, render in (("gold", left), ("actual", right)):
            if c[side] and render:
                c[side]["image"] = render["pages"][c[side]["number"] - 1]
        if not mode or not (c["actual"] and c["gold"]):
            continue
        vis = similarity(*(store.blob(pid, c[k]["image"]) for k in ("gold", "actual")))
        c["visual"] = vis
        c["structural"] = c["score"]
        c["score"] = round((1-IMAGE_WEIGHT) * c["score"] + IMAGE_WEIGHT * vis["score"], 2)
        if vis["score"] < 100:
            c["why"].append(f"渲染相似度 {vis['score']}%，轮廓重合 {vis['edge']}%")
    return {
        "combined": mode,
        "gold": left and left["engine"],
        "actual": right and right["engine"],
    }


def image(store, pid, report, i, side):
    if side == "visual":
        images = report["delivery"].get("visualQuality", {}).get("images", [])
        require(0 <= i < len(images), "此页没有登记渲染结果")
        return store.blob(pid, images[i])
    require(0 <= i < len(report["delivery"]["pages"]), "页码无效")
    row = report["delivery"]["pages"][i]

    def get(k):
        sha = (row.get(k) or {}).get("image")
        require(sha, "此页没有登记渲染结果")
        return store.blob(pid, sha)

    if side in ("gold", "actual"):
        return get(side)
    require(side == "diff", "比较方式无效")
    ref = Image.open(BytesIO(get("gold"))).convert("RGB")
    cur = Image.open(BytesIO(get("actual"))).convert("RGB").resize(ref.size)
    diff = _max_channel(ImageChops.difference(ref, cur)).point(
        lambda p: min(255, max(0, p - 8) * 3)
    )
    gray = ImageOps.colorize(cur.convert("L"), "#aab7ce", "#ffffff")
    return _png(Image.composite(Image.new("RGB", ref.size, "#e4384f"), gray, diff))
