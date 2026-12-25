"""Bounded PDF text and page decoding. No Office process, OCR engine, network or user file paths."""

from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path


def decode(raw, page=0):
    """Isolate PDFium's state, time and native failures from other Studio requests."""
    if not raw.startswith(b"%PDF-") or not 0 < len(raw) <= 24 * 1024**2 or not 0 <= page <= 600:
        raise ValueError("PDF 文件或页码无效")
    try:
        result = subprocess.run(
            [sys.executable, "-IB", str(Path(__file__).resolve()), str(page)],
            input=raw,
            capture_output=True,
            timeout=40,
            check=True,
            env={
                k: v
                for k, v in os.environ.items()
                if k.upper() in ("PATH", "HOME", "TMP", "TEMP", "TMPDIR", "SYSTEMROOT", "USERPROFILE", "LANG")
            },
        )
        if page:
            if not result.stdout.startswith(b"\x89PNG\r\n\x1a\n"):
                raise ValueError("PDF 页面解码失败")
            return result.stdout
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError("无法解析 PDF。请检查文件、页数和 pypdfium2 依赖，必要时按章节拆分。") from exc


def _main():
    import pypdfium2 as pdf

    n = int(sys.argv[1])
    payload = sys.stdin.buffer.read(24 * 1024**2 + 1)
    with pdf.PdfDocument(payload) as document:
        if not 1 <= len(document) <= 600 or not 0 <= n <= len(document):
            raise ValueError("PDF 页数超出范围")
        if n:
            page = document[n - 1]
            size = page.get_size()
            if not all(math.isfinite(x) and 0 < x < 1e6 for x in size):
                raise ValueError("PDF 页面尺寸无效")
            bitmap = page.render(scale=2400 / max(size), draw_annots=True, may_draw_forms=False)
            bitmap.to_pil().convert("RGB").save(sys.stdout.buffer, "PNG")
            return
        pages, figures, total = [], [], 0
        for i in range(len(document)):
            page = document[i]
            text = page.get_textpage()
            if text.count_chars() > 2_000_000:
                raise ValueError("PDF 文字过长")
            value = text.get_text_bounded().replace("\r\n", "\n")
            total += len(value.encode())
            if total > 10 * 1024**2:
                raise ValueError("PDF 文字过长")
            pages.append(value)
            shapes = pictures = 0
            for obj in page.get_objects():
                pictures += int(obj.type == pdf.raw.FPDF_PAGEOBJ_IMAGE)
                shapes += int(obj.type in (pdf.raw.FPDF_PAGEOBJ_PATH, pdf.raw.FPDF_PAGEOBJ_SHADING))
                if pictures or shapes:
                    break
            if pictures or shapes or len(value.strip()) < 24:
                figures.append(i + 1)
            text.close()
            page.close()
        sys.stdout.buffer.write(
            json.dumps({"pages": pages, "figurePages": figures}, ensure_ascii=False).encode()
        )


if __name__ == "__main__":
    _main()
