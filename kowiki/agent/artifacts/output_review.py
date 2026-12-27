"""Read back actual Office files. A successful check proves consistency, never business correctness."""

from __future__ import annotations

import math
from collections import defaultdict
from contextlib import closing
from io import BytesIO
from itertools import islice, zip_longest
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile, ZipFile

from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils.exceptions import InvalidFileException
from pptx.exc import PythonPptxError

from ... import registry, sources
from ...ontology import require
from . import companion, fidelity, layout, native, worksheet
from . import formats as briefing

_LIMITS = [
    "核对的是本次可见工作稿、登记记录和导出文件之间的一致性。不能据此判定来源真实、计算口径正确或业务方案可执行。",
    "版式仅作结构检查，字体替换、图片内容和最终投影效果仍需目视检查。逐格导出的表格按列名与顺序核对。",
    "原始位置按登记的文档和地址核对，不代替回到原件重新取数。逐项清单只在已选择 XLSX 时核对全量。",
]


def _error(out, problem):
    out["mismatches"] = out.get("mismatches", 0) + 1
    if len(out["errors"]) < 20:
        out["errors"].append(problem)


def _equal(actual, expected, *, exact=False):
    if exact and expected is None:
        return actual is None
    if expected in ("", None):
        return actual in ("", None)
    if type(expected) is int and abs(expected) >= 10**15 and isinstance(actual, str):
        return actual == str(expected)
    if type(expected) in (int, float) and type(actual) in (float, int):
        # Excel serializes ordinary numeric cells with finite decimal precision.
        return (
            actual == expected
            if exact or type(expected) is int
            else math.isclose(actual, expected, rel_tol=1e-14)
        )
    return type(actual) is type(expected) and actual == expected


def _matrix(out, name, actual, expected, *, exact=False):
    """Compare values and dimensions by stable field order. Ignore localized display headings."""
    count = 0
    for i, (observed, target) in enumerate(zip_longest(actual, expected), 1):
        if observed is None or target is None:
            _error(out, f"{name} 从第 {i} 条起记录数不一致")
            break
        if len(observed) != len(target):
            _error(out, f"{name} 第 {i} 条列数不一致")
        for j, (value, expected_value) in enumerate(zip(observed, target), 1):
            if not _equal(value, expected_value, exact=exact):
                _error(out, f"{name} 第 {i} 条第 {j} 列与工作稿不一致")
        count += 1
    out["rowsChecked"] = out.get("rowsChecked", 0) + count
    return count


def _records(project, view, out):
    """Keep business claim, review status and deliberate manual edits distinct."""
    entries, positions, unchecked, anchored = set(), set(), set(), set()
    edits = 0
    for page in view["pages"]:
        for item in page["items"]:
            key = item.get("entry")
            if not key:
                continue
            entries.add(key)
            record = project["records"].get(key)
            if not record or key not in view["facts"]:
                _error(out, f"缺少分项对应记录 {key}")
                continue
            if item.get("origin"):
                edits += 1
                continue
            field = item["field"]
            target = {
                "result": record.get("value"),
                "why": record.get("logic"),
                "label": record.get("label"),
                "status": layout.STATUS.get(record.get("claim")),
            }.get(field)
            if target is None:
                continue
            actual = item["value"]
            if (
                field == "label"
                and actual != layout.clean(target)
                and actual.startswith(tuple(v + " · " for v in layout.STATUS.values()))
            ):
                claim = layout.STATUS.get(record.get("claim"))
                if claim and not actual.startswith(claim + " · "):
                    _error(out, f"分项 {item['token']} 的业务状态与记录 {key} 不一致")
                actual = actual.partition(" · ")[2]
            if actual != layout.clean(target):
                _error(out, f"分项 {item['token']} 与记录 {key} 不一致")
    active = {k for item in view["trace"].values() for k in item["path"]}
    active.update(r["record"] for r in project.get("registers", []) if r.get("record"))
    for key in active:
        fact = view["facts"].get(key, {})
        record = project["records"].get(key)
        if record and any(
            record.get(field) != fact.get(field)
            for field in (
                "value",
                "logic",
                "pending",
                "claim",
                "scope",
                "evidence",
                "parents",
            )
        ):
            _error(out, f"记录 {key} 的原值、条件或来源与当前工作稿版本不一致")
        for ev in fact.get("evidence", []):
            ref = ev.get("ref")
            if not ref:
                continue
            doc = project["docs"].get(ref)
            positions.add((ref, ev.get("location")))
            if not doc or not ev.get("sha"):
                unchecked.add(ref)
            elif (
                ev["sha"] != doc.get("sha")
                or ev.get("name", doc["name"]) != doc["name"]
            ):
                _error(out, f"资料 {ref} 的名称或摘要与项目登记不一致")
            elif ev.get("location"):
                anchored.add(key)
    # Trace reachability is distinct from file consistency. In particular a
    # documented lack of evidence must not turn into either a fact or a false link.
    total, missing = 0, []
    for token, item in view["trace"].items():
        if item["status"] == "template":
            continue
        total += 1
        if anchored.isdisjoint(item["path"]):
            missing.append(
                {"token": token, "page": item["page"], "status": item["status"]}
            )
    out["traceability"] = {
        "elements": total,
        "linked": total - len(missing),
        "excludedTemplates": len(view["trace"]) - total,
        "withoutSource": missing,
    }
    if missing:
        pages = sorted({v["page"] for v in missing})
        names = "、".join(str(n) for n in pages[:10]) + (
            " 等" if len(pages) > 10 else ""
        )
        pending = sum(v["status"] == "pending" for v in missing)
        out["warnings"].append(
            f"工作稿第 {names} 页有 {len(missing)} 个非模板要素未关联原始资料位置，其中 {pending} 个已标待核。"
            "请在血缘中核对缺口。文件一致性不代表业务依据齐全。"
        )
    if edits:
        out["warnings"].append(
            f"{edits} 个要素有编辑记录，按可见改稿核对，仍需复核原判断。"
        )
    if unchecked:
        out["warnings"].append(
            f"{len(unchecked)} 份引用缺少完整登记或摘要，不能核实原始版本。"
        )
    out.update(records=len(entries), sourcePositions=len(positions), edits=edits)


def _visible_grid(sheet, size):
    """Read-only worksheets omit dimensions and merged ranges from their cell API."""
    ns = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
    problem = f"工作表 {sheet.title} 的行列有隐藏、合并、过滤或越界"
    require(sheet.sheet_state == "visible", f"工作表 {sheet.title} 不可见")
    require((sheet.max_row, sheet.max_column) == size, problem)
    with sheet._get_source() as stream:
        for _, node in etree.iterparse(stream, events=("end",), load_dtd=False,
                                       no_network=True, resolve_entities=False):
            if node.tag in (ns + "row", ns + "col"):
                require(node.get("hidden", "0") in ("0", "false")
                        and float(node.get("ht", 1)) > 0 and float(node.get("width", 1)) > 0, problem)
                if node.tag == ns + "row":
                    require(1 <= int(node.get("r", "0")) <= size[0], problem)
            elif node.tag == ns + "sheetFormatPr":
                require(node.get("zeroHeight", "0") in ("0", "false"), problem)
            elif node.tag in (ns + "mergeCell", ns + "filterColumn", ns + "conditionalFormatting"):
                raise ValueError(problem)
            node.clear()


def _sheet_rows(sheet, long_text=None, *, grid=False):
    """Read data-only cells without trusting formula caches or worksheet hyperlinks."""
    for cells in sheet:
        row = []
        for cell in cells:
            require(cell.data_type != "f", f"{sheet.title} 含未声明的公式")
            if grid and cell.value is not None:
                require(cell.data_type != "e" and cell.number_format == "General",
                        f"{sheet.title} 含错误值或改变显示值的格式")
            value = cell.value
            if (
                long_text
                and isinstance(value, str)
                and value.startswith("完整内容见“长文本”")
            ):
                key = f"{sheet.title}!{cell.coordinate}"
                if key in long_text:
                    require(value.endswith(key), "长文本原单元格与引用不一致")
                    value = "".join(long_text.pop(key))
            row.append(value)
        yield row


def worksheet_page(raw, checked, offset):
    """Read a bounded page from the verified grid, never from an earlier scene or a second file."""
    require(checked and checked["status"] != "blocked" and raw
            and registry.digest(raw) == checked["artifacts"]["xlsx"]["sha256"],
            "请先生成并核对当前工作表，文件变化后不能继续查看原版")
    table, = checked["fileCheck"]["files"]["xlsx"]["tables"]
    total = table["checked"]
    require(type(offset) is int and 0 <= offset < total == table["expected"],
            "offset 是从零开始的数据行偏移，须在已核对范围内")
    with closing(load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)) as book:
        data = _sheet_rows(book[table["sheet"]], grid=True)
        require(next(data, None) == table["columns"], "核对表头已改变")
        rows, size = [], 0
        for row in islice(data, offset, offset + 12):
            size += sum(len(str(v)) for v in row)
            if rows and size > 12000:
                break
            rows.append(row)
    require(rows, "没有读到当前数据行")
    return {"worksheet": table["sheet"], "columns": table["columns"], "offset": offset,
            "rows": rows, "total": total, "firstExcelRow": offset + 2,
            "xlsxDigest": checked["artifacts"]["xlsx"]["sha256"]}


def _spreadsheet(project, view, pages, out, raw):
    with closing(
        load_workbook(BytesIO(raw), read_only=True, data_only=False, keep_links=False)
    ) as book:
        out["sheets"] = len(book.sheetnames)
        out["registers"] = []
        known = set()
        long_text = defaultdict(list)

        def read(name, skip=1, *, grid=None):
            require(name in book.sheetnames, f"缺少工作表 {name}")
            known.add(name)
            if grid:
                _visible_grid(book[name], grid)
            data = _sheet_rows(book[name], long_text, grid=bool(grid))
            for _ in range(skip):
                require(next(data, None) is not None, f"工作表 {name} 缺少表头或内容")
            return data

        if "长文本" in book.sheetnames:
            for address, ordinal, value in read("长文本"):
                require(
                    ordinal == len(long_text[address]) + 1 and isinstance(value, str),
                    "长文本分段顺序异常",
                )
                long_text[address].append(value)
        out["tables"] = []
        for name, labels, rows in worksheet.tables(project, view):
            data = read(name, 0, grid=(len(rows) + 1, len(labels)))
            require(next(data, None) == labels, f"工作表 {name} 的表头或列序不同")
            sample = []

            def observed():
                for position, row in enumerate(data):
                    # Offsets in later inspect calls refer to a contiguous prefix.
                    if position == len(sample) < 12 and sum(len(str(v)) for v in row) <= 2000:
                        sample.append(row)
                    yield row

            count = _matrix(out, name, observed(), rows, exact=True)
            out["tables"].append({"sheet": name, "columns": labels, "checked": count, "expected": len(rows),
                                  "rows": sample, "partial": count != len(sample)})
        registers = project.get("registers", [])
        if registers:
            index = list(read("清单来源"))
            require(len(index) == len(registers), "清单来源与本次登记的清单数量不一致")
            for reg, meta in zip(registers, index):
                name = meta[0]
                require(name not in known, "清单工作表重复使用")
                fact = view["facts"].get(reg.get("record"), {})
                locations = companion._unique(
                    companion._source(e)
                    for e in reg.get("evidence") or fact.get("evidence", [])
                )
                digests = reg.get("sourceDigest", {})
                if isinstance(digests, dict):
                    for ref, digest in digests.items():
                        require(
                            project["docs"].get(ref, {}).get("sha") == digest,
                            "清单引用的输入版本不一致",
                        )
                    digests = "\n".join(
                        f"{project['docs'][ref]['name']}  ·  {ref}  ·  {sha}"
                        for ref, sha in sorted(digests.items())
                    )
                expected = [
                    name,
                    reg.get("id"),
                    reg.get("record"),
                    reg.get("key"),
                    len(reg["rows"]),
                    locations,
                    reg.get("query") or fact.get("logic"),
                    reg.get("digest"),
                    reg.get("resultSha"),
                    digests,
                ]
                _matrix(out, "清单来源", [meta], [expected])
                if reg.get("digest") and reg["digest"] != sources.fingerprint(
                    [reg["columns"], reg["rows"]]
                ):
                    _error(out, f"清单 {name} 的登记摘要与数据不一致")
                data = read(name, 0)
                for note in [
                    reg["title"],
                    companion._unique([reg.get("scope"), f"{len(reg['rows'])} 条"]),
                    reg.get("condition"),
                    "依据    " + locations if locations else "",
                ]:
                    if note and next(data, [None])[0] != note:
                        _error(out, f"清单 {name} 的范围、条件或原文位置不一致")
                labels = next(data, [])
                require(len(labels) == len(reg["columns"]), f"清单 {name} 列数不符")
                if labels != reg["columns"]:
                    out["warnings"].append(
                        f"清单 {name} 的列头有变化，已按登记列序核对。"
                    )
                count = _matrix(out, name, data, reg["rows"])
                out["registers"].append(
                    {
                        "id": reg["id"],
                        "sheet": name,
                        "checked": count,
                        "expected": len(reg["rows"]),
                    }
                )
        if pages:
            _matrix(
                out,
                "交付范围",
                read("交付范围"),
                (
                    [
                        p["number"],
                        p["section"],
                        p["title"],
                        p["summary"],
                        p["scope"],
                        "\n".join(p["limits"]),
                    ]
                    for p in pages
                ),
            )
        if any(p["rows"] for p in pages):
            _matrix(
                out,
                "交付明细",
                read("交付明细"),
                (
                    [
                        p["number"],
                        p["title"],
                        p["scope"],
                        *(
                            row.get(k)
                            for k in (
                                "status",
                                "label",
                                "before",
                                "after",
                                "result",
                                "why",
                            )
                        ),
                        companion._references(view, row["tokens"]),
                        "、".join(row["tokens"]),
                    ]
                    for p in pages
                    for row in p["rows"]
                ),
            )
        if any(p["edges"] for p in pages):
            _matrix(
                out,
                "关系",
                read("关系"),
                ([p["number"], p["title"], *r] for p in pages for r in p["edges"]),
            )
        if any(p["points"] for p in pages):
            _matrix(
                out,
                "图表数据",
                read("图表数据"),
                ([p["number"], *r] for p in pages for r in p["points"]),
            )
        if view["trace"]:
            _matrix(
                out,
                "要素血缘",
                read("要素血缘"),
                (
                    [
                        t["page"],
                        token,
                        t["label"],
                        t["value"],
                        companion._STATUS[t["status"]],
                        companion._references(view, [token]),
                        companion._unique(
                            view["facts"][k].get("logic") for k in t["direct"]
                        ),
                        companion._unique(t["direct"]),
                    ]
                    for token, t in view["trace"].items()
                ),
            )
        if long_text:
            _error(out, "存在未与原单元格对应的长文本")
        if set(book.sheetnames) - known:
            _error(out, "工作簿含登记范围外的工作表")


def _word(project, view, pages, out, raw):
    w = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"

    def paragraph(p):
        return "".join(
            el.text or "" if el.tag == w + "t" else "\n" if el.tag == w + "br" else ""
            for el in p.iter()
        )

    with ZipFile(BytesIO(raw)) as z:
        xml = etree.fromstring(
            z.read("word/document.xml"),
            parser=etree.XMLParser(resolve_entities=False, no_network=True),
        )
    blocks, intro, section = [], [], ""
    for child in xml.find(w + "body"):
        if child.tag == w + "p":
            text = paragraph(child)
            level = child.find(w + "pPr/" + w + "outlineLvl")
            depth = level.get(w + "val") if level is not None else None
            if depth == "0":
                section = text
            elif depth == "1":
                blocks.append(
                    {"title": text, "section": section, "body": [], "tables": []}
                )
            elif blocks:
                blocks[-1]["body"].append(text)
            else:
                intro.append(text)
        if child.tag == w + "tbl":
            require(blocks, "正文外出现未登记的表格")
            rows = [
                [
                    "\n".join(paragraph(p) for p in tc.findall(w + "p"))
                    for tc in row.findall(w + "tc")
                ]
                for row in child.findall(w + "tr")
            ]
            blocks[-1]["tables"].append(rows)
    cover = pages[0] if pages and pages[0]["cover"] else {}
    require(
        intro and intro[0] == cover.get("title", project["name"]), "DOCX 标题不一致"
    )
    require(
        any("待复核" in text and str(project["rev"]) in text for text in intro),
        "DOCX 复核状态或修订号不一致",
    )
    if cover.get("summary") and cover["summary"] not in intro:
        _error(out, "DOCX 交付范围不一致")
    expected = [p for p in pages if not p["cover"]]
    out.update(sections=len(blocks), tables=sum(len(b["tables"]) for b in blocks))
    require(len(blocks) == len(expected), "DOCX 章节数量与工作稿不一致")
    for page, block in zip(expected, blocks):
        tag = f"第 {page['number']} 页对应章节"
        if (
            page["title"] != block["title"]
            or page["section"]
            and page["section"] != block["section"]
        ):
            _error(out, tag + "标题不一致")
        for value in [
            page["scope"],
            page["summary"],
            *page["limits"],
            *(k + "    " + v for k, v in page["extra"]),
        ]:
            if value and value not in block["body"]:
                _error(out, tag + "范围、概要或条件不一致")
        tokens = [k for k, v in view["trace"].items() if v["page"] == page["number"]]
        refs = companion._references(view, tokens)
        if refs and not any(text.endswith(refs) for text in block["body"]):
            _error(out, tag + "来源位置不一致")
        tables = []
        if page["rows"]:
            fields = [
                k
                for k in ("status", "label", "before", "after", "result", "why")
                if any(k in r for r in page["rows"])
            ]
            tables.append([[row.get(k, "") for k in fields] for row in page["rows"]])
        for data in (page["edges"], page["points"]):
            if data:
                tables.append([[str(v) for v in row[:4]] for row in data])
        if len(tables) != len(block["tables"]):
            _error(out, tag + "明细、图表数据或关系表数量不一致")
        for n, (observed, target) in enumerate(zip(block["tables"], tables), 1):
            _matrix(out, f"{tag}表 {n}", observed[1:], target)


def _pptx(project, view, pages, out, raw):
    from pptx import Presentation

    review = native.inspect_pptx(raw, view)
    out.update(
        {k: v for k, v in review.items() if k not in ("ok", "errors", "warnings")}
    )
    out["warnings"].extend(review["warnings"])
    for issue in review["errors"]:
        if "binding" not in (project.get("deliveryPlan") or {}) and any(
            t in issue for t in ("文本溢出", "越界", "内容重叠", "要素位置发生变化")
        ):
            out["warnings"].append(issue)
        else:
            _error(out, issue)
    prs = Presentation(BytesIO(raw))
    partial = notes = 0
    for page, saved, slide in zip(view["pages"], fidelity.extract(raw), prs.slides):
        actual = {
            x["id"] for obj in saved["items"] for x in (obj.get("cells") or [obj])
        }
        if actual != {v["token"] for v in page["items"]}:
            _error(out, f"第 {page['number']} 页有额外或缺失的要素")
        shapes = {s.name: s for s in slide.shapes}
        text = slide.notes_slide.notes_text_frame.text
        for item in page["items"]:
            token = item["token"]
            trace = view["trace"][token]
            refs = list(
                dict.fromkeys(
                    f"{ev.get('name', ev.get('ref', ''))} {ev.get('location', '')}"
                    for k in trace["path"]
                    for ev in view["facts"][k].get("evidence", [])
                    if ev.get("ref")
                )
            )
            expected = f"{item['label']} · {trace['status']} · " + "、".join(refs[:12])
            if len(refs) > 12 or len(expected) > 500:
                partial += 1
            if token + "  " + expected[:500] not in text:
                _error(out, f"{token} 备注中的来源位置或复核状态不一致")
            notes += 1
            if "chart" in item:
                shape = shapes.get("kw:" + token)
                require(shape is not None and shape.has_chart, f"{token} 缺少原生图表")
                part = shape.chart.part.chart_workbook.xlsx_part
                require(part is not None, f"{token} 缺少内嵌数据")
                sources.inspect_package(part.blob, ".xlsx")
                chart = item["chart"]
                with closing(
                    load_workbook(
                        BytesIO(part.blob),
                        read_only=True,
                        data_only=False,
                        keep_links=False,
                    )
                ) as book:
                    values = [
                        ["项目", chart["unit"] or chart["title"]],
                        *([v["label"], v["value"]] for v in chart["points"]),
                    ]
                    if source := native.chart_source(chart["points"]):
                        values.extend([[None, None], [source, None]])
                    _matrix(
                        out, token + " 图表原始数据", _sheet_rows(book.active), values
                    )
                if (
                    any(v["value"] < 0 for v in chart["points"])
                    and shape.chart.series[0].invert_if_negative
                ):
                    out["warnings"].append(
                        f"{token} 部分软件可能把负数画为正数，需目视核对"
                    )
            if "start" in item and item.get("arrow"):
                shape = shapes.get("kw:" + token)
                if (
                    shape is None
                    or not shape._element.xpath(".//a:tailEnd[@type='triangle']")
                    or shape._element.xpath(".//a:headEnd[not(@type='none')]")
                ):
                    _error(out, f"{token} 连线箭头方向不一致")
    out["notesChecked"] = notes
    if partial:
        out["warnings"].append(
            f"{partial} 项备注只展示部分来源，已按实际可见范围核对。完整来源请查看血缘记录。"
        )


def inspect_files(project, rendered, exports):
    """Reopen each selected artifact and compare with this revision, without calling a model."""
    expected = briefing.formats(
        (project.get("deliveryPlan") or {}).get("formats") or ["pptx"]
    )
    result = {
        "errors": [],
        "warnings": [],
        "files": {},
        "formats": expected,
        "limitations": list(_LIMITS),
    }
    _records(project, rendered, result)
    plan = project.get("deliveryPlan") or {}
    bound = "binding" in plan or "snapshot" in plan
    model = None
    if bound:
        from .. import bindings
        from . import readback

        try:
            model = bindings.validate(project)
        except (ValueError, TypeError, LookupError, AttributeError, ArithmeticError) as exc:
            _error(result, "交付绑定或结果不符 · " + str(exc)[:180])
    pages = [companion._page(pg) for pg in rendered["pages"]]
    files = {}
    for key, raw in exports.items():
        fmt = str(key).rsplit(".", 1)[-1].lower()
        if fmt not in briefing.FORMATS:
            if bound:
                _error(result, "存在未声明文件")
            continue
        if fmt in files:
            _error(result, f"收到重复的 {fmt.upper()} 文件")
        files[fmt] = raw
        if fmt not in expected:
            result["errors" if bound else "warnings"].append(f"未选择 {fmt.upper()}，未核对该文件。")
    for fmt in expected:
        out = result["files"][fmt] = {"errors": [], "warnings": []}
        raw = files.get(fmt)
        try:
            require(isinstance(raw, bytes) and raw, "缺少已选文件或文件为空")
            out.update(sha256=registry.digest(raw), bytes=len(raw))
            sources.inspect_package(raw, "." + fmt)
            if bound:
                require(model, "缺少可信的结果版本")
                readback.inspect(raw, fmt, plan, model, out)
                if fmt == "pptx":
                    _pptx(project, rendered, pages, out, raw)
            else:
                {"pptx": _pptx, "docx": _word, "xlsx": _spreadsheet}[fmt](
                    project, rendered, pages, out, raw
                )
        except (
            ValueError,
            TypeError,
            LookupError,
            OSError,
            RuntimeError,
            OverflowError,
            AttributeError,
            InvalidFileException,
            PythonPptxError,
            ParseError,
            BadZipFile,
            etree.LxmlError,
        ) as exc:
            # A broken package must not prevent the remaining independent checks.
            reason = (
                str(exc)[:200] if isinstance(exc, ValueError) else type(exc).__name__
            )
            _error(out, "未能完成文件核对 · " + reason)
        out["ok"] = not out["errors"]
        for bucket in ("errors", "warnings"):
            result[bucket].extend(fmt.upper() + " · " + msg for msg in out[bucket])
    # The package may be internally consistent even when the model omitted
    # something the reader needs. Check the pre-existing definition separately.
    if model:
        readback.compare(plan, result, model)
    result["fileConsistent"] = not result["errors"]
    rules = (project.get("deliveryPlan") or {}).get("units")
    if rules:
        from . import units

        if result["files"].get("pptx", {}).get("ok"):
            try:
                inspection = units.audit(files["pptx"], rules)
            except (
                ValueError,
                TypeError,
                LookupError,
                OSError,
                OverflowError,
                AttributeError,
                etree.LxmlError,
            ) as exc:
                reason = (
                    str(exc)[:200]
                    if isinstance(exc, ValueError)
                    else type(exc).__name__
                )
                result["errors"].append("无法完成交付单元核对 · " + reason)
            else:
                result["unitReview"] = inspection
                result["errors"].extend(inspection["blockers"])
        else:
            result["errors"].append("无法按交付单元检查，缺少可回读的 PPT 成品")
    result["ok"] = not result["errors"]
    return result
