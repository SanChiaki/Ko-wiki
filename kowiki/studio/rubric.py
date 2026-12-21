"""Independent acceptance contracts. No introspection, eval, scripts or model verdicts."""

from __future__ import annotations

import json
import math
import re
import unicodedata
from io import BytesIO

from ..ontology import require
from ..sources import same
from .model import catalog, definition_views, facts, validate_value
from .store import short

COLUMNS = [
    "页码",
    "要素名称",
    "要素代号",
    "判定方式",
    "期望值",
    "单位",
    "容差",
    "权重",
    "关键项",
    "扣分说明",
    "关联对象",
    "同页组",
]
FIELDS = [
    "page",
    "label",
    "element",
    "op",
    "expected",
    "unit",
    "tolerance",
    "weight",
    "critical",
    "hint",
    "object",
    "group",
]
OPS = {
    "等于": "eq",
    "包含": "contains",
    "数值": "number",
    "存在": "exists",
    "不含": "excludes",
    "有据": "grounded",
    "待核": "pending",
    "连线": "connect",
    "一致": "consistent",
    "定位": "anchor",
    "专家判读": "judge",
}
CHECKS = {
    "record_case",
    "mapping_case",
    "discover",
    "link",
    "field",
    "behavior",
    "method",
    "question",
    "action",
    "function",
    "object",
    "mapping",
}
ALIASES = {
    "页": "page",
    "要素": "label",
    "预期": "expected",
    "期望": "expected",
    "评分规则": "op",
    "分值": "weight",
    "要素ID": "element",
    "关键": "critical",
    "页面": "page",
    "说明": "hint",
}


def num(v, name, *, allow_zero=False):
    try:
        n = float(v)
    except (ValueError, TypeError, OverflowError) as exc:
        raise ValueError(f"{name} 需要数值") from exc
    require(math.isfinite(n) and (0 if allow_zero else 0.000001) <= n <= 1000000, f"{name} 超出范围")
    return n


def norm(v):
    return "".join(unicodedata.normalize("NFKC", str(v)).casefold().split())


def common(r, i):
    label = short(r.get("label"), 120)
    critical = str(r.get("critical", "否")).strip().lower()
    require(critical in ("yes", "true", "1", "是", "否", "false", "0", "no"), f"第 {i} 行关键项请填是或否")
    return {
        "label": label,
        "weight": num(r.get("weight", 1), "权重"),
        "critical": critical in ("yes", "true", "1", "是"),
        "hint": short(str(r.get("hint", "")), 240, empty=True),
    }


def parse_rows(data):
    tables = data["tables"]
    grid = tables.get("要素表") or next(iter(tables.values()), [])
    require(1 < len(grid) <= 2001, "要素表需要表头和 1 至 2000 条记录")
    names = {**dict(zip(COLUMNS, FIELDS)), **ALIASES}
    fields = [names.get(str(v).strip(), str(v or "").strip()) for v in grid[0]]
    require({"page", "label", "op"}.issubset(fields), "需要页码、要素名称和判定方式三列，请下载模板")
    used = [k for k in fields if k]
    require(len(used) == len(set(used)), "要素表存在重复列名")
    out = []
    for i, row in enumerate(grid[1:], 2):
        r = {k: v for k, v in zip(fields, row) if k and v not in ("", None)}
        if not r:
            continue
        try:
            base = common(r, i)
            op = OPS.get(str(r.get("op")).strip(), str(r.get("op")).strip())
            require(op in OPS.values(), "判定方式须为 " + "、".join(OPS))
            group = short(str(r.get("group", "")).strip(), 70, empty=True)
            page = short(str(r.get("page", "*" if group else "")).strip(), 90)
            require((page == "*") == bool(group), "同页组请留空页码或填 *，普通要素须给页码或稳定页标")
            require(op != "anchor" or group, "定位只用于同页组")
            require(not page.isdigit() or 1 <= int(page) <= 500, "页码从 1 开始")
            element = short(str(r.get("element", "")), 180, empty=True)
            expected = short(str(r.get("expected", "")), 900, empty=True)
            require(expected or op in ("exists", "grounded", "pending"), "该判定需要期望值")
            require(element or op in ("contains", "excludes", "anchor"), "须指定唯一要素代号或名称")
            require(op != "anchor" or not element, "定位用本页的识别文字，请留空要素代号")
            if op == "number":
                require(math.isfinite(float(expected)), "请填写有限数值")
            out.append(
                {
                    **base,
                    "object": short(str(r.get("object", "")), 180, empty=True),
                    "page": page,
                    "group": group,
                    "element": element,
                    "op": op,
                    "expected": expected,
                    "unit": short(str(r.get("unit", "")), 30, empty=True),
                    "tolerance": num(r.get("tolerance", 0), "容差", allow_zero=True),
                    "row": i,
                }
            )
        except (ValueError, TypeError) as e:
            raise ValueError(f"要素表第 {i} 行 · {e}") from e
    require(out, "要素表没有有效记录")
    for group in {r["group"] for r in out if r["group"]}:
        members = [r for r in out if r["group"] == group]
        require(any(r["op"] == "anchor" for r in members), f"同页组「{group}」需要至少一条定位")
        require(any(r["op"] != "anchor" for r in members), f"同页组「{group}」需要定位以外的验收条目")
    return out


def workbook(rows, targets=None):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation

    book = Workbook()
    sh = book.active
    sh.title = "要素表"
    sh.append(COLUMNS)
    reverse = {v: k for k, v in OPS.items()}
    for row in rows:
        values = {**row, "op": reverse[row["op"]], "critical": "是" if row["critical"] else "否"}
        sh.append([values.get(k, "") for k in FIELDS])
    for i, w in enumerate([16, 30, 31, 15, 24, 10, 11, 10, 12, 60, 35, 23], 1):
        sh.column_dimensions[get_column_letter(i)].width = w
    sh.freeze_panes = "B2"
    sh.auto_filter.ref = f"A1:L{len(rows) + 1}"
    sh.sheet_view.showGridLines = False
    for i, row in enumerate(sh, 1):
        sh.row_dimensions[i].height = 32
        for c in row:
            if c.data_type == "f":
                c.data_type = "s"
            c.font = Font(name="Microsoft YaHei", bold=i == 1, color="FFFFFF" if i == 1 else "173553")
            c.fill = PatternFill(
                "solid", fgColor="153961" if i == 1 else "EDF4FC" if i % 2 == 0 else "FFFFFF"
            )
            c.alignment = Alignment(vertical="center", wrap_text=True)
    for col, options in (("D", list(OPS)), ("I", ["是", "否"])):
        dv = DataValidation(type="list", formula1='"' + ",".join(options) + '"', showErrorMessage=True)
        sh.add_data_validation(dv)
        dv.add(f"{col}2:{col}2001")
    guide = book.create_sheet("填写说明")
    guide.column_dimensions["A"].width = 120
    for x in (
        "验收模板 · 请按专家意见填写或替换示例行。工作表名称为“要素表”。",
        "页码支持从 1 开始的物理页或稳定页面代号。要素代号推荐使用“页面代号/元素代号”。",
        "等于、包含、不含按标准化后的文字判断。只有包含和不含可以不填要素代号，此时在整页查找。",
        "数值要求元素里只有一个数字，单位必须一致。容差为绝对值。存在要求元素仍在文件中。",
        "有据要求本次导出含已绑定的原始依据。待核要求不确定性显式呈现。",
        "连线填写 起点代号→终点代号。一致填写另一个完整要素代号，两者必须非空且相等。",
        "权重必须为正数。关键项未通过会阻断验收，高总分也不能抵消。",
        "关联对象可选填模块名.对象名，帮助联合排查本体覆盖与具体产出。",
        "专家判读须指定唯一要素，期望值填写判读标准。审核人须选择完全、部分或未满足并记录理由。",
        "同一场景要同时出现在一页时，填相同的同页组名，页码留空或填 *。",
        "每组先用一至多行“定位”指定识别文字，留空要素代号。所有定位同时成立的页面必须唯一。",
        "同组余下的条目只核对定位到的那一页。若只在其他页出现，不给本组加分。",
        "未知、缺失及重复要素要区分。导入前删除不需要的示例行。",
    ):
        guide.append([x])
        guide.row_dimensions[guide.max_row].height = 30
    if targets is not None:
        guide.append(
            [
                "要素定位页用于查找受测件的内容和代号。请在要素表中独立填写预期与权重。表格单元格可用 #R行C列。"
            ]
        )
        catalog = book.create_sheet("要素定位")
        catalog.append(
            ["物理页", "页面代号", "要素代号", "原始名称", "类型", "实际内容（非期望）", "连接起止"]
        )
        count = 0
        for pg in targets:
            for obj in pg["items"]:
                for v in [obj, *obj.get("cells", [])]:
                    count += 1
                    require(count <= 50000, "要素目录过大，请拆分文稿")
                    catalog.append(
                        [
                            pg["number"],
                            pg["id"],
                            v["id"],
                            v.get("label") or v["name"],
                            v["kind"],
                            v["text"][:1200],
                            " → ".join(v.get("ends", [])),
                        ]
                    )
        for i, width in enumerate([12, 20, 37, 32, 15, 78, 43], 1):
            catalog.column_dimensions[get_column_letter(i)].width = width
        catalog.freeze_panes = "C2"
        catalog.auto_filter.ref = f"A1:G{catalog.max_row}"
        for row in catalog:
            for c in row:
                if c.data_type == "f":
                    c.data_type = "s"
                if c.row == 1:
                    c.fill = PatternFill("solid", fgColor="153961")
                    c.font = Font(name="Microsoft YaHei", bold=True, color="FFFFFF")
    buf = BytesIO()
    book.save(buf)
    return buf.getvalue()


def example_rows():
    header = [COLUMNS]
    samples = parse_rows(
        {
            "tables": {
                "要素表": header
                + [
                    [
                        "power",
                        "利旧数量",
                        "power/reuse",
                        "数值",
                        4,
                        "根",
                        0,
                        20,
                        "是",
                        "核对同一范围内可用量与预留。",
                    ],
                    [
                        "power",
                        "新增数量",
                        "power/new",
                        "数值",
                        2,
                        "根",
                        0,
                        20,
                        "是",
                        "不能直接用现网量抵扣需求。",
                    ],
                    [
                        "materials",
                        "新增长度",
                        "materials/meters",
                        "数值",
                        76,
                        "米",
                        0,
                        10,
                        "否",
                        "按核定长度和新增根数复算。",
                    ],
                    [
                        "cabinet",
                        "告警端点",
                        "cabinet/alarm-end",
                        "包含",
                        "新机柜",
                        "",
                        0,
                        10,
                        "是",
                        "应与机柜处置保持一致。",
                    ],
                    [
                        "wiring",
                        "告警连接",
                        "wiring/alarm-out",
                        "连线",
                        "alerts→end",
                        "",
                        0,
                        10,
                        "是",
                        "核对起点和终点。",
                    ],
                    [
                        "materials",
                        "跨页一致",
                        "materials/new",
                        "一致",
                        "power/new",
                        "",
                        0,
                        10,
                        "是",
                        "不同章节引用同一份决定。",
                    ],
                    [
                        "power",
                        "新增量有原始依据",
                        "power/new",
                        "有据",
                        "",
                        "",
                        0,
                        10,
                        "是",
                        "人工覆盖的结果需恢复原始来源。",
                    ],
                    [
                        "review",
                        "接地检测闭环",
                        "review/ground",
                        "等于",
                        "通过",
                        "",
                        0,
                        10,
                        "是",
                        "缺少实际检测结论，不允许视为通过。",
                    ],
                ]
            }
        }
    )
    from .station import ALARM, CABLE, ROOM

    for r, obj in zip(samples, [CABLE, CABLE, CABLE, ALARM, ALARM, CABLE, CABLE, ROOM]):
        r["object"] = obj
    return samples


def example_scenes(*, judge=False):
    """A separate contract for review of co-located conditions and decisions."""
    from .station import CABLE

    g = "供电方案"
    rows = [
        [
            "*",
            "同页说明现网",
            "",
            "定位",
            "现网资源",
            "",
            0,
            1,
            "是",
            "确认同页列出现场资源和客户条件。",
            CABLE,
            g,
        ],
        [
            "*",
            "同页说明客户许可",
            "",
            "定位",
            "客户许可",
            "",
            0,
            1,
            "是",
            "在同一个站点核实许可。",
            CABLE,
            g,
        ],
        ["*", "计划利旧量", "reuse", "数值", 4, "根", 0, 3, "是", "核对本页核实可用量。", CABLE, g],
        ["*", "需新增量", "new", "数值", 2, "根", 0, 3, "是", "验收同一页上的新增量。", CABLE, g],
        ["*", "缺口计算", "", "包含", "需求减去计入利旧量", "", 0, 2, "否", "说明计算依据。", CABLE, g],
    ]
    if judge:
        rows.append(
            [
                "*",
                "利旧依据是否说清",
                "reuse-reason",
                "专家判读",
                "说明许可、核实可用量、预留与需求上限的作用。全部说明为满足，仅说明部分前提为部分满足，缺少依据或相互矛盾为未满足。",
                "",
                0,
                2,
                "是",
                "引用本页原话，指出缺少的前提。",
                CABLE,
                g,
            ]
        )
    return parse_rows({"tables": {"要素表": [COLUMNS] + rows}})


def _page_terms(page):
    # Never form a match by joining "1" and "2" from unrelated shapes or cells.
    return [
        (entry["id"], entry["text"], norm(entry["text"]))
        for item in page["items"]
        for entry in (item.get("cells") or [item])
        if entry["text"].strip()
    ]


def _locations(rules, terms):
    """Locate each scene before reading the answers. Do not pick the highest scoring page."""
    hits = {}
    groups = {}
    for r in rules:
        if r.get("group") and r["op"] in ("anchor", "contains") and not r["element"]:
            phrase = norm(r["expected"])
            if phrase not in hits:
                hits[phrase] = {n for n, values in terms.items() if any(phrase in v[2] for v in values)}
            if r["op"] == "anchor":
                found = groups.setdefault(r["group"], set(terms))
                found.intersection_update(hits[phrase])
    return hits, {k: sorted(v) for k, v in groups.items()}


def test_elements(rules, pages, traces):
    all_items = [x for p in pages for item in p["items"] for x in (item, *item.get("cells", []))]
    by_page = {
        p["number"]: [v for item in p["items"] for v in (item, *item.get("cells", []))] for p in pages
    }
    terms = {p["number"]: _page_terms(p) for p in pages}
    hits, groups = _locations(rules, terms)
    results = []
    for r in rules:
        key, want, op, numstr = (r[k] for k in ("element", "expected", "op", "page"))
        group = r.get("group")
        candidates = groups.get(group, [])
        pg = (
            [p for p in pages if p["number"] in candidates]
            if group
            else [
                p for p in pages if (str(p["number"]) == numstr if numstr.isdigit() else p["id"] == numstr)
            ]
        )
        matches = [
            el
            for p in pg
            for el in (by_page[p["number"]] if key else p["items"])
            if not key or key in (el["id"], el["name"], el.get("label"), el["id"].partition("/")[2])
        ]
        val = "\n".join(e["text"] for e in matches)
        passed, why = False, ""
        token = None
        if group and len(pg) != 1:
            why = "同页组没有同时满足全部定位条件的页面" if not pg else "同页组定位不唯一，请细化条件"
            val = "、".join("P" + str(n) for n in candidates[:10]) or "没有匹配页"
        elif not pg:
            why = "缺少目标页"
        elif len(pg) != 1:
            why = "页面代号不唯一"
        elif not matches:
            why = "未找到指定要素"
        elif key and len(matches) != 1:
            why = "要素不唯一，请使用完整代号"
        else:
            token = matches[0]["id"] if key else None
            item = matches[0]
            t = traces.get(token, {})
            if not key and op in ("contains", "excludes", "anchor"):
                found = [row for row in terms[pg[0]["number"]] if norm(want) in row[2]]
                passed = bool(found) if op != "excludes" else not found
                val = " / ".join(row[1] for row in found[:3]) if found else "未出现"
                why = "本页出现了排除项" if op == "excludes" else "本页缺少指定文字"
                if len(found) == 1 and op != "excludes":
                    token = found[0][0]
            elif op in ("eq", "contains", "excludes", "exists"):
                passed = {
                    "eq": norm(val) == norm(want),
                    "contains": norm(want) in norm(val),
                    "excludes": norm(want) not in norm(val),
                    "exists": True,
                }[op]
                why = "文本与专家要求不符"
            elif op == "judge":
                if val.strip() or item.get("kind") in ("picture", "line", "chart", "shape"):
                    passed = None
                    why = "待审核人按表中标准判读"
                else:
                    why = "找到了要素，但内容为空"
            elif op == "number":
                text_value = unicodedata.normalize("NFKC", val).strip()
                unit = unicodedata.normalize("NFKC", r["unit"]).strip()
                m = re.fullmatch(
                    r"\s*([+\-]?(?:\d+(?:\.\d+)?|\.\d+))\s*" + re.escape(unit) + r"\s*", text_value
                )
                passed = bool(m) and abs(float(m[1]) - float(want)) <= r["tolerance"] + 1e-10
                why = "数值偏差超出容差" if m else "数值为空、含多个数字或单位不一致"
            elif op == "grounded":
                passed = t.get("status") == "linked" and bool(t.get("path"))
                val = {
                    "linked": "已核对来源",
                    "edited": "含人工或模型改写",
                    "pending": "依据待核",
                    "template": "版式内容",
                }.get(t.get("status"), "未提供可信血缘")
                why = "缺少可核对的原始依据或存在未复核修改"
                want = "已核对来源"
            elif op == "pending":
                passed = "待核" in val or "待确认" in val
                want, why = "明确待核", "没有说明未知信息"
            elif op == "connect":
                val = "→".join(x.partition("/")[2] or x for x in item.get("ends", []))
                passed = bool(val) and norm(val) == norm(want.replace("->", "→"))
                why = "连接不存在或端点、方向不一致"
            elif op == "consistent":
                other = [it for it in all_items if it["id"] == want]
                passed = len(other) == 1 and bool(norm(val)) and norm(other[0]["text"]) == norm(val)
                want = (other[0]["text"] + " · " + want) if len(other) == 1 else "唯一的 " + want
                why = "关联项缺失、重复或跨页结论不一致"
        other = []
        if group and not passed and not key and op in ("anchor", "contains"):
            other = sorted(hits.get(norm(want), set()) - set(candidates))
            if other:
                why += "。另见 " + "、".join(f"P{n}" for n in other[:8]) + "，不跨页计分"
        results.append(
            {
                **r,
                **({"candidates": candidates, "elsewhere": other} if group else {}),
                "pass": passed,
                "why": "" if passed else why,
                "actual": val[: 3000 if op == "judge" else 420],
                **({"truncated": len(val) > 3000} if op == "judge" else {}),
                "expected": want,
                "token": token,
                "pageNumber": pg[0]["number"] if len(pg) == 1 else None,
            }
        )
    return results


def parse_probes(raw):
    try:
        cases = json.loads(raw, parse_constant=lambda x: (_ for _ in ()).throw(ValueError(x)))
    except (ValueError, TypeError) as e:
        raise ValueError("能力对照须为有效 JSON") from e
    require(isinstance(cases, list) and 0 < len(cases) <= 300, "请提供 1 至 300 条本体能力用例")
    out = []
    for i, r in enumerate(cases, 1):
        require(isinstance(r, dict) and r.get("kind") in CHECKS, f"能力用例 {i} 类型不支持")
        require(
            not any(k in r for k in ("review", "op", "deduction", "pass", "why", "actual")),
            "用例不得指定判读记录或判定结果",
        )
        base = common(r, i)
        kind = r["kind"]
        for k in {
            "discover": ["output", "decision"],
            "link": ["start", "end", "role"],
            "field": ["object", "field"],
            "object": ["object"],
            "question": ["question", "object"],
            "mapping": ["question", "mapping"],
            "function": ["object", "key"],
            "action": ["object", "key"],
            "method": ["object", "key"],
            "behavior": ["object", "result"],
            "record_case": ["object"],
            "mapping_case": ["question"],
        }[kind]:
            short(r.get(k), 180)
        if kind in ("record_case", "mapping_case"):
            require(
                isinstance(r.get("input"), dict) and r["input"] and "expected" in r,
                "回放须提供非空输入和期望结果",
            )
            if kind == "record_case":
                require(type(r["expected"]) is bool, "对象实例的期望须为布尔值")
            else:
                rows = r["input"].get("rows")
                require(
                    isinstance(rows, list)
                    and 0 < len(rows) <= 5000
                    and all(isinstance(row, list) and len(row) <= 300 for row in rows),
                    "映射回放需要带表头的二维 rows",
                )
                for k in ("input", "sheet"):
                    short(r["input"].get(k), 180)
        if kind == "behavior":
            require(
                isinstance(r.get("input"), dict)
                and 0 < len(r["input"]) <= 120
                and "expected" in r
                and all(not isinstance(v, (list, dict)) for v in r["input"].values()),
                "行为用例须提供独立输入与期望结果，可显式给出 null",
            )
        out.append({**r, **base})
    return out


def example_probes():
    from .station import ALARM, CAB, CABLE, DECK, EST

    cases = [
        {
            "kind": "discover",
            "label": "从最终方案反查利旧评估",
            "output": DECK,
            "decision": CABLE,
            "critical": True,
        },
        {"kind": "link", "label": "计入量影响工程量", "start": CABLE, "end": EST, "role": "output"},
        {
            "kind": "field",
            "label": "新增量有确定单位",
            "object": CABLE,
            "field": "new_quantity",
            "unit": "根",
            "type": "integer",
        },
        {"kind": "function", "label": "缺口函数已绑定", "object": CABLE, "key": "solution.cable-reuse-gap"},
        {"kind": "action", "label": "估算提交入口已声明", "object": CABLE, "key": "solution.estimate"},
        {"kind": "method", "label": "业务方法适用于该决策", "object": CABLE, "key": "solution.cable-reuse"},
        {
            "kind": "question",
            "label": "交付问题绑定评估对象",
            "question": "solution.cable",
            "object": CABLE,
        },
    ]
    cable = {"permission": "允许", "existing": 5, "verified": 4, "demand": 6, "reserve": 0}
    cabinet = {"spare": 6, "spaceNeed": 4, "power": 2000, "powerNeed": 1600}
    for label, obj, key, delta, expected in [
        ("客户禁止时全部补新", CABLE, "new", {"permission": "禁止"}, 6),
        ("许可未知不能估为零", CABLE, "new", {"permission": None}, None),
        ("预留一根时额外补一根", CABLE, "new", {"reserve": 1}, 3),
        ("核实数超过现有量时待核", CABLE, "reuse", {"verified": 7}, None),
        ("常规许可下只补缺口", CABLE, "new", {}, 2),
        ("空间不足时需要另选机柜", CAB, "cabinet", {"spare": 2}, "更换机柜"),
        ("充分的空间和供电允许复用", CAB, "cabinet", {}, "复用机柜"),
        ("满足复用条件的告警终点", ALARM, "alarm", {}, "原机柜"),
        ("供电不足改变告警终点", ALARM, "alarm", {"power": 900}, "新机柜"),
    ]:
        cases.append(
            {
                "kind": "behavior",
                "label": label,
                "object": obj,
                "result": key,
                "input": {**(cable if obj == CABLE else cabinet), **delta},
                "expected": expected,
                "critical": True,
                "weight": 2,
            }
        )
    return parse_probes(json.dumps(cases))


class HeldOut:
    def __init__(self, supplied):
        self.table = {supplied["sheet"]: supplied["rows"]}

    def get(self, ref, *, runtime):
        return ({"ref": ref}, {"tables": self.table})


def run_probes(s, cases):
    cat = catalog(s)
    _, agent = definition_views(s)
    results = []
    for r in cases:
        t, obj = r["kind"], r.get("object")
        key = r.get("key")
        actual, want, passed, note = "", "", False, ""
        try:
            if t == "discover":
                ids = [d["object"] for d in cat.discover(r["output"])]
                want, actual, passed = r["decision"], "、".join(ids), r["decision"] in ids
            elif t == "link":
                want = f"{r['start']} → {r['end']} · {r['role']}"
                passed = any(
                    l["from"] == r["start"] and l["to"] == r["end"] and l.get("role") == r["role"]
                    for l in cat.links
                )
                actual = want if passed else "没有匹配方向和角色的关系"
            elif t == "field":
                value = cat.fields.get(obj, {}).get(r["field"])
                specs = {k: r[k] for k in ("type", "unit", "required") if k in r}
                passed = value is not None and all(value.get(k) == v for k, v in specs.items())
                actual, want = value, {r["field"]: specs}
            elif t == "object":
                value = cat.objects.get(obj)
                passed = value is not None and (not r.get("role") or value.get("role") == r["role"])
                want, actual = obj, (value or {}).get("label", obj if value else "缺少对象")
            elif t in ("action", "method", "function"):
                keys = list(cat.context(obj)[t + "s"])
                want, actual, passed = key, "、".join(keys), key in keys
            elif t in ("question", "mapping"):
                field = "object" if t == "question" else "mapping"
                want = r[field]
                actual = agent["questions"].get(r["question"], {}).get(field)
                passed = actual == want
            elif t == "record_case":
                from ..ontology import values_match

                require(obj in cat.objects, "没有此对象的可验证定义")
                schema = cat.fields[obj]
                fields = r["input"]
                missing = [k for k, v in schema.items() if v.get("required") and k not in fields]
                wrong = [
                    k
                    for k, v in fields.items()
                    if k not in schema or not values_match(v, schema[k].get("type"))
                ]
                actual = not (wrong or missing)
                want = r["expected"]
                passed = actual is want
                note = ("缺少必填项 " + ", ".join(missing) + "。" if missing else "") + (
                    "字段不存在或类型不符 " + ", ".join(wrong) if wrong else ""
                )
            elif t == "mapping_case":
                from ..sources import query

                supplied = r["input"]
                spec = agent["questions"].get(r["question"], {}).get("query")
                require(spec, "未声明可回放的交付映射")
                result = query(
                    HeldOut(supplied), {supplied["input"]: "fixture@1"}, spec, supplied.get("scope")
                )
                actual = result["value"]
                want = r["expected"]
                passed = same(actual, want) and ("unit" not in r or result["unit"] == r["unit"])
                note = f"独立输入命中 {len(result['rows'])} 行，缺失 {len(result['missing'])} 行"
            elif t == "behavior":
                # No live values may silently complete an incomplete hold-out case.
                trial = {
                    **s,
                    "fields": {k: {**v, "value": None} for k, v in s["fields"].items()},
                    "records": {},
                }
                for k, v in r["input"].items():
                    require(k in trial["fields"], f"输入 {k} 未定义")
                    trial["fields"][k]["value"] = validate_value(trial["fields"][k], v)
                snapshot = facts(trial)
                row = snapshot.get(r["result"])
                want = r["expected"]
                require(
                    row is not None and row["kind"] not in ("input", "record"),
                    "当前应用未提供该行为的回放实现",
                )
                require(
                    row.get("object") == obj and cat.objects[obj].get("role") == "decision",
                    "行为与预期决策对象未绑定",
                )
                from .model import ancestors

                for k in ancestors(snapshot, [r["result"]]):
                    tr = snapshot[k]
                    if tr["kind"] == "input":
                        require(k in r["input"], f"独立用例缺少输入 {k}")
                    if tr.get("function"):
                        require(
                            tr["function"] in cat.context(tr["object"])["functions"], "计算未绑定到目标对象"
                        )
                actual = row.get("value")
                passed = same(actual, want)
                note = row.get("logic", "")
        except (ValueError, KeyError, TypeError, AttributeError, IndexError) as exc:
            actual, passed, note = str(exc), False, str(exc)
            want = r.get("expected", want)
        reason = "查询或回放结果与独立期望不符"
        if note:
            reason += "。" + note
        results.append(
            {
                **r,
                "pass": passed,
                "actual": actual,
                "expected": want,
                "note": note,
                "why": "" if passed else reason,
            }
        )
    return results


def diagnostics(s):
    cat = catalog(s)
    out = []
    for obj_id, obj in cat.objects.items():
        match = cat.context(obj_id)
        if not match["links"]:
            out.append({"key": obj_id, "detail": "对象没有关系，请核对独立存在的必要性。"})
        if obj.get("role") == "decision":
            for role, label in [("input", "输入"), ("output", "影响对象")]:
                if not any(l.get("role") == role and l.get("from") == obj_id for l in match["links"]):
                    out.append({"key": obj_id, "detail": f"决策缺少明确的{label}关系。"})
            if not match["methods"] and not s.get("guidance"):
                out.append({"key": obj_id, "detail": "未关联业务方法，请确认是否需要补充取舍依据。"})
    for section in ("functions", "actions"):
        bound = {key for obj_id in cat.objects for key in cat.context(obj_id)[section]}
        for key in getattr(cat, section):
            if key not in bound:
                out.append({"key": key, "detail": "此声明未绑定到对象，反查不会命中。"})
    return out
