"""Assemble the self-contained guide from the reviewed manual and this build's synthetic run."""

import base64
import json
import re
from html import escape
from pathlib import Path

ASSETS = Path(__file__).resolve().parent / "manual"


def inline(value):
    """The manual uses a small Markdown subset. No raw HTML, remote scripts or image fetching."""
    pattern = r"`[^`\n]+`|\*\*[^*\n]+\*\*|\[[^\]\n]+\]\(https?://[^\s)]+\)"
    markup = []
    start = 0
    for match in re.finditer(pattern, value):
        markup.append(escape(value[start : match.start()]))
        text = match[0]
        if text.startswith("`"):
            markup.append("<code>" + escape(text[1:-1]) + "</code>")
        elif text.startswith("**"):
            markup.append("<strong>" + inline(text[2:-2]) + "</strong>")
        else:
            title, url = text[1:-1].split("](", 1)
            markup.append(f'<a href="{escape(url)}" target="_blank" rel="noreferrer">{escape(title)}</a>')
        start = match.end()
    return "".join(markup) + escape(value[start:])


def blocks(source):
    parts = re.split(r"^```([\w-]*)\n(.*?)^```\s*$", source, flags=re.M | re.S)
    for i, section in enumerate(parts):
        if i % 3 == 1:
            continue
        if i % 3 == 2:
            yield (
                f'<div class="codewrap"><div class="codehead"><span>{escape(parts[i - 1])}</span>'
                f'<button class="copy">复制</button></div><pre><code>{escape(section.rstrip())}</code></pre></div>'
            )
            continue
        for chunk in re.split(r"\n\s*\n", section.strip()):
            lines = chunk.splitlines()
            if not chunk:
                continue
            if chunk.startswith("### "):
                yield f"<h3>{inline(chunk[4:])}</h3>"
            elif chunk.startswith("|"):
                yield '<div class="tablebox" tabindex="0"><table>'
                for n, row in enumerate(lines):
                    if n == 1:
                        yield "</thead><tbody>"
                        continue
                    if not n:
                        yield "<thead>"
                    tag = "th" if n == 0 else "td"
                    cells = row.strip("|").split("|")
                    if n and len(cells) != len(lines[0].strip("|").split("|")):
                        raise ValueError("指南表格列数不一致")
                    yield "<tr>" + "".join(f"<{tag}>{inline(c.strip())}</{tag}>" for c in cells) + "</tr>"
                yield "</tbody></table></div>"
            elif re.match(r"(-|\d+\.) ", chunk):
                tag = "ul" if chunk.startswith("- ") else "ol"
                yield f"<{tag}>"
                for row in lines:
                    yield "<li>" + inline(row.split(" ", 1)[1]) + "</li>"
                yield f"</{tag}>"
            else:
                yield f"<p>{inline(chunk)}</p>"


def chapters(manual):
    result = []
    for n, content in enumerate(manual.split("\n## ")[1:], 1):
        header, body = content.split("\n", 1)
        number, title = header.split("　", 1)
        if n != int(number):
            raise ValueError("指南章节编号有误")
        result.append(
            f'<section id="s{n}" class="chapter"><div class="eyebrow">第 {number} 节</div>'
            f"<h2>{escape(title)}</h2>" + "\n".join(blocks(body)) + "</section>"
        )
    if len(result) != 9:
        raise ValueError("请同步更新手册导航")
    return "\n".join(result)


def slide(page):
    """Vector preview of the same resolved items the fixture sent to the PPTX exporter."""
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1280 720" width="1280" height="720">',
        f'<rect width="1280" height="720" fill="{page["bg"]}"/>',
        '<g font-family="Arial, PingFang SC, Microsoft YaHei, Noto Sans CJK SC, sans-serif">',
    ]
    for item in page["items"]:
        x, y, w, h = (item[k] for k in ("x", "y", "w", "h"))
        border = f'stroke="{item["stroke"] or "none"}" stroke-width="{item.get("weight", 3)}"'
        if item["kind"] == "line":
            x1, y1, x2, y2 = item["points"]
            svg.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" {border}/>')
            continue
        svg.append(
            f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{item["fill"] or "none"}" {border}/>'
        )
        inset = 0 if item["kind"] == "text" else 10
        anchor, xpos = {
            "left": ("start", x + inset),
            "right": ("end", x + w - inset),
            "center": ("middle", x + w / 2),
        }[item["align"]]
        size, lines = item["fit"], item["lines"]
        for index, text in enumerate(lines):
            ypos = y + h / 2 + (index - (len(lines) - 1) / 2) * size * 1.25 + size * 0.34
            svg.append(
                f'<text x="{xpos}" y="{ypos}" font-size="{size}" fill="{item["color"]}" '
                f'font-weight="{700 if item["bold"] else 400}" text-anchor="{anchor}" '
                f'xml:space="preserve">{escape(text)}</text>'
            )
    svg.append("</g></svg>")
    return "data:image/svg+xml;base64," + base64.b64encode("".join(svg).encode()).decode()


def render(manual, lab, commit, links):
    def read(name):
        return json.loads((lab / name).read_text(encoding="utf-8"))

    receipt = read("lab-receipt.json")
    data = {}
    for row in receipt["sites"]:
        sha = row["receipt"]
        data[row["site"]] = {**read("receipts/" + sha + ".json"), "sha": sha}
    pages = read("preview.json")
    project = receipt["project"]
    downloads = []
    for name, (title, size, sha) in links.items():
        label = f"{size / 1024**2:.1f} MiB" if size >= 1024**2 else f"{max(1, round(size / 1024))} KiB"
        downloads.append(
            f'<a class="download" href="{escape(name)}"><div class="fihead">'
            f"<b>{escape(title)} ↗</b><span>{label}</span></div><code>SHA-256　{sha}</code></a>"
        )
    fields = {
        "STYLE": (ASSETS / "style.css").read_text(encoding="utf-8"),
        "SCRIPT": (ASSETS / "guide.js").read_text(encoding="utf-8"),
        "REVISION": commit,
        "SHORT": commit[:12],
        "BODY": chapters(manual),
        "PAGES": json.dumps([slide(pages[i]) for i in (1, 3, 4)]),
        "DATA": json.dumps(data, ensure_ascii=False).replace("<", "\\u003c"),
        "LINKS": "\n".join(downloads),
        "CRITERIA": str(project["criteria_checked"]),
        "REPORT": f"合成项目稿共 {project['pages']} 页，{project['elements']} 个要素。"
        f"可追到依据的有 {project['status']['linked']} 个，"
        f"待核的有 {project['status']['pending']} 个，"
        f"其余 {project['status']['template']} 个为版式。"
        "缺独立参考稿，交付评测保持未完成。刻意删除第二根端口线后，系统阻断该稿。",
    }
    return re.sub(
        r"@@(\w+)@@", lambda m: fields[m[1]], (ASSETS / "template.html").read_text(encoding="utf-8")
    )
