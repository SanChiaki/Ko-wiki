"""Optional, local rendering and foreground-aware comparisons of actual page images.

Office is never started for a browser upload. For third-party files, import an
operator's numbered PNGs or explicitly render a trusted file from the CLI.
"""

from __future__ import annotations

import json
import re
import subprocess
from io import BytesIO
from pathlib import Path
from shutil import which
from tempfile import TemporaryDirectory
from threading import BoundedSemaphore

from PIL import Image, ImageChops, ImageFilter, ImageOps

from ..ontology import require
from ..registry import digest, write_once
from . import deck, fidelity
from .store import encode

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


def available():
    return bool(which("soffice") and which("pdftoppm"))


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
    require(sorted(order) == list(range(1, expected + 1)), f"页面图必须从 1 到 {expected} 连续编号")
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


def _local(store, pid, raw):
    require(available(), "本机缺少 LibreOffice 或 pdftoppm。可显式导入同一份 PPT 的逐页图片。")
    sha = digest(raw)
    with _RENDER, TemporaryDirectory(prefix="kowiki-render-") as tmp:
        prior = read(store, pid, sha)
        if prior:
            return prior
        root = Path(tmp).resolve()
        src = root / "draft.pptx"
        src.write_bytes(raw)
        try:
            subprocess.run(
                [
                    which("soffice"),
                    "-env:UserInstallation=" + (root / "profile").as_uri(),
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    'pdf:impress_pdf_Export:{"ExportHiddenSlides":{"type":"boolean","value":"true"}}',
                    "--outdir",
                    str(root),
                    str(src),
                ],
                check=True,
                timeout=90,
                capture_output=True,
            )
            require((root / "draft.pdf").is_file(), "无法生成 PDF，请检查本机字体和渲染器")
            subprocess.run(
                [
                    which("pdftoppm"),
                    "-scale-to",
                    "1280",
                    "-png",
                    str(root / "draft.pdf"),
                    str(root / "page"),
                ],
                check=True,
                timeout=120,
                capture_output=True,
            )
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("本机渲染失败。请检查字体、页数和本地工具，或使用预先导出的页面图。") from exc
        return attach(store, pid, raw, root, engine="LibreOffice · Poppler")


def render_generated(store, s):
    # Only the bounded native scene made by this application reaches the renderer.
    return _local(store, s["id"], deck.powerpoint(s))


def install_cli(store, s, ref, folder=None, trust_local=False):
    if ref == "current":
        raw = deck.powerpoint(s)
    else:
        if ref in ("gold", "submission"):
            ref = s["checks"].get(ref, {}).get("ref")
        doc = s["docs"].get(ref, {})
        require(
            doc.get("ext") == ".pptx" and doc["role"] in ("submission", "gold"), "请指定已登记的评测文稿"
        )
        raw = store.blob(s["id"], doc["sha"])
    require(bool(folder) != bool(trust_local), "请提供逐页图片目录，或显式授权渲染可信的本地文件")
    return attach(store, s["id"], raw, folder) if folder else _local(store, s["id"], raw)


def _small(raw):
    with Image.open(BytesIO(raw)) as im:
        ratio = im.width / im.height
        return im.convert("RGB").resize((224, 126), Image.Resampling.LANCZOS), ratio


def _ink(im):
    color = max(im.getcolors(maxcolors=im.width * im.height))[1]
    dist = ImageChops.difference(im, Image.new("RGB", im.size, color))
    return _max_channel(dist).point(lambda v: min(255, v * 4))


def _max_channel(rgb):
    r, g, b = rgb.split()
    return ImageChops.lighter(ImageChops.lighter(r, g), b)


def _sum(im):
    return sum(i * n for i, n in enumerate(im.histogram()))


def similarity(a, b):
    """Foreground-weighted colour, edge overlap and aspect ratio. No empty-content bonus."""
    left, ra = _small(a)
    right, rb = _small(b)
    union = ImageChops.lighter(_ink(left), _ink(right))
    delta = _max_channel(ImageChops.difference(left, right))
    foreground = ImageChops.multiply(delta, union)
    color = 1 - _sum(foreground) / (255 * max(1, _sum(union) / 255))

    def edges(im):
        return im.convert("L").filter(ImageFilter.FIND_EDGES).crop((1, 1, im.width - 1, im.height - 1))

    ea, eb = edges(left), edges(right)
    mag = _sum(ea) + _sum(eb)
    common = 2 * _sum(ImageChops.darker(ea, eb)) / mag if mag else color
    backdrop = 1 - _sum(delta) / (255 * left.width * left.height)
    # If both pages are solid, the canvas colour is the only discriminating information.
    if not _sum(union):
        common = color = backdrop
    result = (0.5 * color + 0.35 * common + 0.15 * backdrop) * min(ra, rb) / max(ra, rb)
    return {
        "score": round(100 * result, 2),
        "ink": round(100 * color, 1),
        "edge": round(100 * common, 1),
        "canvas": round(100 * backdrop, 1),
        "ratio": round(100 * min(ra, rb) / max(ra, rb), 1),
    }


def enrich(store, pid, comparisons, gold, actual):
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
        c["score"] = round(0.7 * c["score"] + 0.3 * vis["score"], 2)
        if vis["score"] < 100:
            c["why"].append(f"渲染相似度 {vis['score']}%，轮廓重合 {vis['edge']}%")
    return {"combined": mode, "gold": left and left["engine"], "actual": right and right["engine"]}


def image(store, pid, report, i, side):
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
    diff = _max_channel(ImageChops.difference(ref, cur)).point(lambda p: min(255, max(0, p - 8) * 3))
    gray = ImageOps.colorize(cur.convert("L"), "#aab7ce", "#ffffff")
    return _png(Image.composite(Image.new("RGB", ref.size, "#e4384f"), gray, diff))
