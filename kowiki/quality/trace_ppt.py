"""Read physical PPTX text and positions. No Office process, media, macros or linked files."""
from __future__ import annotations

from io import BytesIO
from zipfile import ZipFile

from .. import source_documents as docs
from ..ontology import require
from ..sources import inspect_package


def _box(item, width, height):
    t = item.get("transform", {})
    if item.get("parent") or t.get("rot", "0") != "0" or not {"off", "ext"} <= t.keys():
        return None  # Group and rotated coordinates are not page coordinates.
    x, y = (int(t["off"][k]) for k in ("x", "y"))
    w, h = (int(t["ext"][k]) for k in ("cx", "cy"))
    if not (0 <= x < width and 0 <= y < height and 0 < w <= width and 0 <= h <= height):
        return None
    return [x / width, y / height, w / width, h / height]


def _text_style(node, width):
    props = node.find(".//" + docs.A + "rPr")
    p = node.find(".//" + docs.A + "pPr")
    style = {}
    if props is not None:
        size = props.get("sz", "")
        if size.isdigit() and len(size) <= 6:
            # Font size in hundredths of a point, expressed as a fraction of slide width.
            style["size"] = int(size) * 127 / width
        style["bold"] = props.get("b") in ("1", "true")
        color = props.find(f"./{docs.A}solidFill/{docs.A}srgbClr")
        if color is not None:
            value = color.get("val", "")
            if len(value) == 6 and all(c in "0123456789abcdefABCDEF" for c in value):
                style["color"] = value
    if p is not None:
        style["align"] = {"ctr": "center", "r": "right"}.get(p.get("algn"), "left")
    return style


def _cells(node, item, grid, box):
    tbl = node.find(".//" + docs.A + "tbl")
    heights = [int(row.get("h", 0)) for row in tbl.findall(docs.A + "tr")]
    widths = [int(col.get("w", 0)) for col in tbl.iter(docs.A + "gridCol")]
    if (item.get("merged") or not widths or len(grid) != len(heights)
            or any(len(row) != len(widths) for row in grid) or min(widths + heights) <= 0):
        box = None
    if box:
        x, y, w, h = box
        sw, sh = sum(widths), sum(heights)
    for i, row in enumerate(grid):
        if box:
            left = x
            ch = h * heights[i] / sh
        for j, value in enumerate(row):
            loc = f"/R{i + 1}C{j + 1}"
            cell = {"name": item["name"] + loc, "location": item["location"] + loc,
                    "text": value or "", "box": None, "kind": "cell"}
            if box:
                cw = w * widths[j] / sw
                cell["box"] = [left, y, cw, ch]
                left += cw
            yield cell
        if box:
            y += ch


def read(raw):
    """Use Ko-wiki's native slide order and stable shape/table locations, never text matching."""
    try:
        inspect_package(raw, ".pptx")
        pages, count, chars = [], 0, 0
        with ZipFile(BytesIO(raw)) as archive:
            size = docs._xml(archive, "ppt/presentation.xml").find(docs.P + "sldSz")
            width, height = (int(size.get(k)) for k in ("cx", "cy"))
            require(width > 0 and height > 0, "PPT 页面尺寸无效")
            for number, tree in enumerate(docs._slides(archive), 1):
                require(number <= 150, "请选用 150 页以内的成品")
                native = {}
                _, items = docs._page(tree, number, native, [])
                nodes = [n for n in tree.iter() if n.tag in {
                    docs.P + key for key in ("sp", "pic", "grpSp", "cxnSp", "graphicFrame")
                }]
                require(len(items) == len(nodes), "PPT 含无法准确定位的对象")
                objects = []
                for item, node in zip(items, nodes):
                    box = _box(item, width, height)
                    if item["kind"] == "table":
                        grid = native[item["location"]]
                        require(sum(map(len, grid)) <= 5000, "原生表格太大，请拆分")
                        objects.extend(_cells(node, item, grid, box))
                    elif item["kind"] == "shape" and "text" in item:
                        objects.append({"name": item["name"], "text": item["text"], "kind": "text",
                                        "location": item["location"], "box": box, **_text_style(node, width)})
                count += len(objects)
                chars += sum(len(o["text"]) + len(o["name"]) for o in objects)
                require(count <= 10000 and chars <= 1500000, "成品文字对象过多，请分批核对")
                pages.append({"number": number, "objects": objects})
        require(pages, "PPT 没有可读取的页面")
        return {"ratio": width / height, "pages": pages}
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError("无法回读 PPTX，请检查成品文件") from exc
