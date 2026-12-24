"""Optional, local checks on text positions after Office lays out a generated PPTX.

The host opts in. Never render a source deck or an arbitrary user-provided package.
Only data prepared by the native exporter is accepted by the runtime.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import threading
import unicodedata
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from ...registry import digest

_LIMIT = threading.BoundedSemaphore(2)


def _norm(text):
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", text or "")).casefold()


def measure(xml, view):
    """Compare rendered word positions with intended cells, including shifted later rows.

    Some engines group neighbouring words. Do not claim a pass for unlocatable
    text. Prefer the nearest matching cell for labels repeated on one slide.
    """
    pages = ElementTree.fromstring(xml).findall(".//{*}page")
    if len(pages) != len(view["pages"]):
        raise ValueError("渲染页数与当前稿不一致")
    rows = []
    mismatches = []
    for pg, page in zip(view["pages"], pages, strict=True):
        sx, sy = 1280 / float(page.get("width")), 720 / float(page.get("height"))
        cells = [
            (i, _norm(i["value"]))
            for i in pg["items"]
            if i.get("cell") and _norm(i["value"])
        ]
        found = set()
        drift = {}
        if cells:
            for word in page.findall(".//{*}word"):
                text = _norm(word.text)
                if not text:
                    continue
                x = (float(word.get("xMin")) + float(word.get("xMax"))) * sx / 2
                y = (float(word.get("yMin")) + float(word.get("yMax"))) * sy / 2
                options = []
                for cell, label in cells:
                    if text not in label or not (
                        cell["x"] - 1 <= x <= cell["x"] + cell["w"] + 1
                    ):
                        continue
                    center = cell["y"] + cell["h"] / 2
                    delta = abs(y - center) - cell["h"] / 2
                    if delta <= min(50, max(19, cell["h"])):
                        options.append((delta, cell["token"]))
                if not options:
                    continue
                delta, token = min(options)
                found.add(token)
                if delta > 3:
                    drift[token] = max(drift.get(token, 0), round(delta, 1))
        rows.append({"page": pg["number"], "matched": len(found), "cells": len(cells)})
        mismatches.extend(
            {"page": pg["number"], "token": key, "offset": n}
            for key, n in sorted(drift.items())
        )
    return {
        "status": "checked",
        "pages": rows,
        "drift": mismatches,
        "matched": sum(r["matched"] for r in rows),
        "cells": sum(r["cells"] for r in rows),
    }


def inspect(raw, view):
    """Run a fixed conversion in a private empty directory, without passing model credentials."""
    tools = (shutil.which("soffice"), shutil.which("pdftotext"))
    if not all(tools):
        return {
            "status": "unavailable",
            "reason": "本机缺少 LibreOffice 或 pdftotext，未检查实际表格行高。",
        }
    try:
        with _LIMIT, TemporaryDirectory(prefix="kowiki-proof-") as temp:
            root = Path(temp).resolve()
            (root / "out.pptx").write_bytes(raw)
            env = {
                k: os.environ[k]
                for k in (
                    "PATH",
                    "LANG",
                    "LC_ALL",
                    "SYSTEMROOT",
                    "SystemRoot",
                    "WINDIR",
                    "TMP",
                    "TEMP",
                )
                if k in os.environ
            }
            env["HOME"] = str(root)

            def invoke(args):
                subprocess.run(
                    args,
                    check=True,
                    timeout=75,
                    cwd=root,
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )

            invoke(
                [
                    tools[0],
                    "-env:UserInstallation=" + (root / "profile").as_uri(),
                    "--headless",
                    "--norestore",
                    "--convert-to",
                    "pdf",
                    "--outdir",
                    str(root),
                    str(root / "out.pptx"),
                ]
            )
            invoke([tools[1], "-bbox", "out.pdf", "boxes.html"])
            output = root / "boxes.html"
            if output.stat().st_size > 40_000_000:
                raise ValueError("渲染结果过大")
            return {
                "engine": "LibreOffice · pdftotext",
                "sha256": digest(raw),
                **measure(output.read_bytes(), view),
            }
    except (
        OSError,
        ValueError,
        TypeError,
        subprocess.SubprocessError,
        ElementTree.ParseError,
        ArithmeticError,
    ):
        return {
            "status": "unavailable",
            "reason": "渲染器未能可靠定位文字，需人工检查原生表格。",
        }
