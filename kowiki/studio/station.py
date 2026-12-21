"""Site LLD adapter. All examples, expectations and design policies here are synthetic."""

from __future__ import annotations

from io import BytesIO
from pathlib import Path

from .. import acquisition, registry
from ..ontology import Catalog
from . import files
from .deck import BLUE, GRAY, INK, LIGHT, TEAL, WHITE, add, heading, page, wire
from .model import bind, empty

FIXTURES = Path(__file__).parents[1] / "dora" / "power-cable"
CABLE = "solution.CableReuseAssessment"
CAB = "solution.CabinetAssessment"
ALARM = "solution.AlarmRouting"
RF = "solution.RadioPlan"
REQ = "solution.SolutionItem"
RESOURCE = "solution.CableResourceSummary"
ROOM = "solution.CabinetSurvey"
SITE = "infrastructure.Site"
DECK = "solution.SolutionDeck"
EST = "solution.MaterialEstimate"
AMBER = "#A9571B"

# Sheet contracts are local to this adapter. No site assumptions live in the studio shell.
SHEETS = [
    (
        "plan",
        "客户规划",
        [
            ("site", "站点代号", "", SITE, "YL-071"),
            ("name", "站点名称", "", SITE, "云岭北站"),
            ("environment", "安装环境", "", SITE, "室外"),
            ("tower", "站型", "", SITE, "单管塔"),
            ("permission", "利旧许可", "", RESOURCE, "允许"),
            ("reserve", "预留可用线", "根", REQ, 0),
        ],
    ),
    (
        "design",
        "产品配置",
        [
            ("a", "目标 RRU A", "台", REQ, 3),
            ("b", "目标 RRU B", "台", REQ, 3),
            ("bbu", "目标 BBU", "台", REQ, 1),
            ("antenna", "目标天线", "面", REQ, 3),
            ("demand", "用线需求", "根", REQ, 6),
            ("spaceNeed", "所需空间", "U", REQ, 4),
            ("powerNeed", "所需余量", "W", REQ, 1600),
            ("fiber", "目标光纤", "条", REQ, 6),
            ("alarmCount", "告警线需求", "条", REQ, 2),
        ],
    ),
    (
        "survey",
        "现场勘测",
        [
            ("old", "现网 RRU", "台", RF, 5),
            ("existing", "现有电源线", "根", RESOURCE, 5),
            ("verified", "核实可用量", "根", RESOURCE, 4),
            ("spare", "剩余空间", "U", ROOM, 2),
            ("power", "供电余量", "W", ROOM, 1900),
            ("oldCab", "现有机柜", "", ROOM, "CAB-A"),
            ("length", "核定单根长度", "m", RESOURCE, 38),
            ("ground", "接地复核", "", ROOM, "待核"),
        ],
    ),
]


def build_catalog():
    infra = registry.read_yaml((FIXTURES / "infrastructure.yaml").read_text())
    infra["objects"]["CableSpecification"]["label"] = "电源线规格"
    generated = acquisition.propose(FIXTURES / "solution")
    sol = registry.read_yaml(generated["ontology.yaml"])
    obj = sol["objects"]
    obj.update(
        {
            "CabinetSurvey": {"label": "机柜与电源现状", "identity": "站点与机柜编号", "properties": {}},
            "RadioPlan": {
                "label": "射频配置",
                "properties": {"total": {"type": "integer", "unit": "台", "label": "目标设备数"}},
            },
            "CabinetAssessment": {
                "label": "机柜处置",
                "role": "decision",
                "description": "按可用空间和供电余量判断复用条件。",
                "properties": {"choice": {"label": "机柜选择", "type": "string"}},
                "functions": ["cabinet-fit"],
            },
            "AlarmRouting": {
                "label": "告警端点选择",
                "role": "decision",
                "description": "机柜处置变化时，复核告警线落点和物料。",
                "properties": {"endpoint": {"type": "string", "label": "告警终点"}},
                "actions": ["review-route"],
            },
            "WiringPlan": {"label": "设备接线图", "description": "记录设备间的连接关系与信号方向。"},
        }
    )
    for alias, _, specs in SHEETS:
        for k, label, unit, oid, default in specs:
            if k in ("demand", "permission", "verified", "existing"):
                continue
            owner = (sol if oid.startswith("solution.") else infra)["objects"][oid.split(".")[1]]
            owner.setdefault("properties", {})[k] = dict(
                label=label, type="integer" if unit else "string", **({"unit": unit} if unit else {})
            )
    obj["CableReuseAssessment"]["description"] = (
        "按同一范围核对需求、许可、核实可用量和预留量，再估算补线数量。"
    )
    for link in sol["links"]:
        if link.get("from") == "CableReuseAssessment" and link.get("to") == "SolutionItem":
            link["fields"]["reserve"] = "根"
    sol["links"] += [
        dict(name="located", label="所属站点", **{"from": "CabinetSurvey", "to": SITE}),
        dict(name="at", label="所属站点", **{"from": "CableResourceSummary", "to": SITE}),
        dict(name="feed", role="input", label="配置需求", **{"from": "RadioPlan", "to": "SolutionItem"}),
        dict(
            name="receives",
            role="input",
            label="当前机柜",
            **{"from": "CabinetAssessment", "to": "CabinetSurvey"},
        ),
        dict(
            name="requires",
            role="input",
            label="目标需求",
            **{"from": "CabinetAssessment", "to": "SolutionItem"},
        ),
        dict(
            name="changes",
            role="output",
            label="改变告警落点",
            **{"from": "CabinetAssessment", "to": "AlarmRouting"},
        ),
        dict(
            name="reads-cabinet",
            role="input",
            label="依据机柜选择",
            **{"from": "AlarmRouting", "to": "CabinetAssessment"},
        ),
        dict(
            name="radio", role="output", label="影响配套", **{"from": "RadioPlan", "to": "MaterialEstimate"}
        ),
        dict(name="draw", role="output", label="修订接线", **{"from": "AlarmRouting", "to": "WiringPlan"}),
        dict(
            name="feed-wire",
            role="output",
            label="配线数量",
            **{"from": "CableReuseAssessment", "to": "WiringPlan"},
        ),
        dict(
            name="appears", role="output", label="纳入方案", **{"from": "WiringPlan", "to": "SolutionDeck"}
        ),
    ]
    sol["functions"].append(
        {
            "id": "cabinet-fit",
            "kind": "calculation",
            "label": "核对空间与供电",
            "statement": "可用空间与供电余量均满足需求时才考虑复用。未核实保留待核。",
            "reads": [
                "CabinetSurvey.spare",
                "CabinetSurvey.power",
                "SolutionItem.spaceNeed",
                "SolutionItem.powerNeed",
            ],
            "returns": "CabinetAssessment.choice",
        }
    )
    sol["actions"].append(
        {
            "id": "review-route",
            "label": "复核告警端点",
            "does": "提交接线方案给评审人",
            "outputs": ["接线复核意见"],
            "only_outputs": True,
        }
    )
    for mod in (infra, sol):
        mod["version"] = "1.0.0"
    m, body = registry.parse_document(generated["methods/cable-reuse.md"], True)
    methods = {"solution.cable-reuse": {**m, "body": body, "version": "1.0.0"}}
    modules = {"solution": sol, "infrastructure": infra}
    Catalog(modules, methods)
    return modules, methods


def sheet_bytes(title, specs, *, blank=False):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    sheet = book.active
    sheet.title = title
    sheet.append([r[1] for r in specs])
    if not blank:
        sheet.append([r[4] for r in specs])
    sheet.freeze_panes = "B2"
    sheet.sheet_view.showGridLines = False
    for i, cell in enumerate(sheet[1], 1):
        cell.fill = PatternFill("solid", fgColor="18395D")
        cell.font = Font(name="Microsoft YaHei", color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center")
        sheet.column_dimensions[get_column_letter(i)].width = 22
    sheet.row_dimensions[1].height = 27
    out = BytesIO()
    book.save(out)
    return out.getvalue()


def init(store, pid, name, demo=True):
    s = empty(pid, name, "station", demo)
    s["modules"], s["methods"] = build_catalog()
    s["selection"] = {"template": "station@1.0.1", "methods": {"solution.cable-reuse": "1.0.0"}}
    s["questions"] = {
        "solution.cable": {
            "topic": "电源配套",
            "decision": "电源线利旧",
            "question": "本场景利旧和新增电源线各多少？",
            "object": CABLE,
            "acceptance": "列明需求、许可、核实量、预留和新增缺口，未知显式保留。",
        },
        "solution.cabinet": {
            "topic": "电源配套",
            "decision": "机柜处置",
            "question": "原柜能否复用？",
            "object": CAB,
            "acceptance": "分别核对空间与供电余量。",
        },
        "solution.alarm": {
            "topic": "信号接入",
            "decision": "告警端点选择",
            "question": "告警线接到哪里？",
            "object": ALARM,
            "acceptance": "终点与本场景采用的机柜一致。",
        },
    }
    s["guidance"] = (
        "站点示例仅演示如何把有依据的数量、适用条件与未决项放到同一场景。需按项目正式设计规范复核。"
    )
    for alias, title, specs in SHEETS:
        for k, label, unit, oid, _ in specs:
            field = {
                "label": label,
                "unit": unit,
                "type": "integer" if unit else "string",
                "group": title,
                "value": None,
                "object": oid,
                "min": 0,
                "max": 999999,
            }
            if k in ("permission", "ground"):
                field.update(
                    type="choice",
                    choices=["允许", "禁止", "待核"] if k == "permission" else ["通过", "未通过", "待核"],
                )
            s["fields"][k] = field
        if demo:
            rows = specs if alias == "plan" else [SHEETS[0][2][0], *specs]
            doc = files.register(store, s, title + ".xlsx", sheet_bytes(title, rows), "input", alias + "@1")
            for i, (k, *_) in enumerate(rows):
                if alias != "plan" and k == "site":
                    continue
                bind(store, s, k, doc["ref"], f"{title}!{files.column(i + 1)}2", "fixture")
    if demo:
        _history(store, s)
    s["announcement"] = (
        "站点方案示例使用合成资料。调整输入，检查联动结果，再决定是否导出。"
        if demo
        else "请先导入并绑定本站授权资料。"
    )
    s["pages"] = build(s)
    return s


def _history(store, s):
    rows = [
        ("数量与范围", "利旧核验", CABLE, "同一站点的清单数量还要扣除未核实部分与项目预留。", "observed"),
        (
            "许可与例外",
            "客户许可",
            CABLE,
            "技术可用与客户允许使用需要分别核实。缺失许可时应保留待核。",
            "observed",
        ),
        ("柜体适配", "机柜处置", CAB, "安装空间和供电余量需要分别满足目标要求。", "observed"),
        (
            "同场景联动",
            "告警接线",
            ALARM,
            "更换机柜时，告警接线终点是否随之变化，须对照同站接线图复核。",
            "hypothesis",
        ),
        ("现场风险", "接地与防护", ROOM, "缺少接地检测记录时，谁负责补录并复核？", "open"),
    ]
    history = "\n".join(r[3] for r in rows)
    doc = files.register(store, s, "历史方案评审纪要.md", history.encode(), "history", "history@1")
    for idx, (title, topic, obj, body, status) in enumerate(rows, 1):
        ev = files.evidence(store, s, doc["ref"], f"line:{idx}", runtime=False)
        s["findings"].append(
            {
                "id": "case-" + str(idx),
                "title": title,
                "question": topic,
                "answer": body,
                "basis": status,
                "object": obj,
                "evidence": [ev],
                "counterevidence": [],
                "limits": "只在合成示例中观测，需专家确认适用条件。" if status != "observed" else "",
            }
        )


def derive(f):
    """Explicit site-only example policy. Never infer permission or infer cable count from radios."""

    def value(k):
        return f[k]["value"]

    def complete(*ks):
        return all(value(k) not in (None, "", "待核") for k in ks)

    def emit(k, label, val, parents, obj, logic, unit="", kind="decision", fn=None):
        require_parents = [f[p] for p in parents]
        f[k] = {
            "label": label,
            "value": val,
            "unit": unit,
            "parents": parents,
            "object": obj,
            "logic": logic,
            "kind": kind,
            "verified": all(row["verified"] for row in require_parents),
            "pending": val is None,
            "scope": value("site"),
            "function": fn,
            "evidence": [],
        }

    total = value("a") + value("b") if complete("a", "b") else None
    emit(
        "total",
        "目标 RRU 总量",
        total,
        ["a", "b"],
        RF,
        "同一站点、同一设计版本下两类目标 RRU 数量相加。",
        "台",
        "calc",
    )
    parents = ["demand", "permission", "existing", "verified", "reserve"]
    reason = "客户许可未明确，保留待核。"
    reuse = None
    conflict = False
    if value("permission") == "禁止":
        reuse, reason = 0, "客户明确禁止利旧，技术可用的线也不计入。"
        parents = ["permission"]
    elif value("permission") == "允许":
        if not complete(*parents):
            reason = "需求、现网数量、核实量或预留量缺失，不能按零计算。"
        elif value("verified") > value("existing") or value("reserve") > value("verified"):
            conflict = True
            reason = "核实量超过现有量，或预留量超过核实量。请核对范围。"
        else:
            reuse = min(value("demand"), value("verified") - value("reserve"))
            reason = f"已获许可。核实 {value('verified')} 根，预留 {value('reserve')} 根，计入量不超过需求 {value('demand')} 根。"
    emit("reuse", "计入利旧", reuse, parents, CABLE, reason, "根", fn="solution.cable-reuse-quantity")
    if conflict:
        f["reuse"]["conflict"] = True
    emit("reuseReason", "利旧说明", reason, ["reuse"], CABLE, "复用本场景利旧判断的条件说明。", kind="note")
    gap = max(0, value("demand") - reuse) if complete("demand", "reuse") else None
    emit(
        "new",
        "新增电源线",
        gap,
        ["demand", "reuse"],
        CABLE,
        "新增量取需求减计入量与零的较大值。" if gap is not None else "缺少需求或可采用的数量，不计算缺口。",
        "根",
        "calc",
        "solution.cable-reuse-gap",
    )
    if gap is not None:
        f["new"]["formula"] = f"max({value('demand')} − {reuse}, 0) = {gap} 根"
    meters = value("length") * gap if complete("new", "length") else None
    emit(
        "meters",
        "预计新增长度",
        meters,
        ["new", "length"],
        EST,
        "核定单根长度乘以新增根数。未计施工损耗。",
        "m",
        "calc",
    )
    if meters is not None:
        f["meters"]["formula"] = f"{gap} × {value('length')} = {meters} 米"
    args = ["spare", "spaceNeed", "power", "powerNeed"]
    choice, why = None, "空间或供电数据未齐，无法判定原柜是否适用。"
    if complete(*args):
        failed = [
            l
            for l, k, t in [("空间", "spare", "spaceNeed"), ("供电", "power", "powerNeed")]
            if value(k) < value(t)
        ]
        choice = "更换机柜" if failed else "复用机柜"
        why = (
            "、".join(failed) + "不足，示例建议另选机柜并复核供电。"
            if failed
            else "空间与供电余量都满足本次需求，示例建议保留原柜。"
        )
    emit("cabinet", "机柜处置", choice, args, CAB, why, fn="solution.cabinet-fit")
    emit("cabinetReason", "机柜说明", why, ["cabinet"], CAB, "复用本场景机柜选择的理由。", kind="note")
    endpoint = {"复用机柜": "原机柜", "更换机柜": "新机柜"}.get(choice)
    emit(
        "alarm",
        "告警终点",
        endpoint,
        ["cabinet"],
        ALARM,
        "告警线连接本方案采用的机柜。机柜待核时不指定终点。",
    )
    check = None if not complete("ground") else value("ground")
    emit(
        "groundCheck",
        "接地复核结果",
        check,
        ["ground"],
        ROOM,
        "引用同站检测记录。缺失时保留待核。",
        "",
        "fact",
    )


def _table(p, cols, headings, rows, y=186, height=66):
    x = 64
    for j, (w, h) in enumerate(zip(cols, headings)):
        add(p, "col-" + str(j), h, h, x, y, w, 54, kind="box", fill=INK, color=WHITE, bold=True, size=19)
        x += w
    for i, row in enumerate(rows):
        x = 64
        for j, (w, cell) in enumerate(zip(cols, row)):
            k, v, *rest = cell if isinstance(cell, tuple) else (f"r{i}-c{j}", cell)
            add(
                p,
                k,
                headings[j] + " · " + str(i + 1),
                v,
                x,
                y + 54 + height * i,
                w,
                height,
                kind="box",
                fill="#F1F5FB" if i % 2 == 0 else "#FAFBFD",
                size=21,
                bold=j == 0,
                color=BLUE if j == 1 else INK,
                deps=rest,
            )
            x += w


def _footer(p, text, deps=None):
    add(p, "note", "适用条件", text, 65, 637, 1150, 48, size=18, color=GRAY, deps=deps or [])


def _device(p, key, name, v, x, y, w, h, color=LIGHT, deps=None, **kwargs):
    return add(
        p,
        key,
        name,
        v,
        x,
        y,
        w,
        h,
        kind="box",
        fill=color,
        stroke=kwargs.get("stroke", ""),
        bold=True,
        align="center",
        size=kwargs.get("size", 22),
        color=WHITE if color in (INK, BLUE, TEAL) else INK,
        deps=deps or [],
    )


def _tower(p, offset, top, scale=1, dark=False):
    """Native editable schematic. Input is site type, not a claim about construction dimensions."""
    shade = "#75A6F9" if dark else "#6B89B5"
    i = 0

    def segment(a, b, c, d, weight=3):
        nonlocal i
        i += 1
        add(
            p,
            "mast-" + str(i),
            "站点示意结构",
            "",
            offset + a * scale,
            top + b * scale,
            (c - a) * scale,
            (d - b) * scale,
            kind="line",
            stroke=shade,
            weight=weight,
        )

    # Symbolic support and antenna mounts. Quantities and dimensions come from the adjacent labels.
    segment(114, 53, 103, 407, 4)
    segment(128, 53, 139, 407, 4)
    segment(28, 32, 215, 32, 4)
    segment(28, 75, 215, 75, 4)
    segment(61, 76, 113, 126)
    segment(181, 76, 129, 126)
    segment(99, 408, 99, 384, 5)
    segment(143, 408, 143, 384, 5)
    segment(89, 405, 153, 405, 5)
    for y in (133, 242, 351):
        span = 10 + (y - 53) * 0.031
        segment(121 - span, y, 121 + span, y, 5)
    segment(2, 411, 242, 411, 5)
    for n, x in enumerate((19, 112, 206)):
        add(
            p,
            "antenna-" + str(n),
            "天线示意 " + str(n + 1),
            "",
            offset + x * scale,
            top,
            19 * scale,
            86 * scale,
            kind="box",
            fill="#95F1DA" if dark else TEAL,
            deps=[],
        )


def build(s):
    suffix = "合成演示" if s["demo"] else "待评审"
    p = page("cover", "封面", bg="#102C52")
    add(
        p,
        "eyebrow",
        "专业范围",
        "无线网络    /    站点详细设计",
        72,
        72,
        760,
        52,
        size=24,
        bold=True,
        color="#92C8FF",
    )
    add(
        p,
        "headline",
        "交付名称",
        "{{name}}\n站点改造方案",
        68,
        201,
        795,
        222,
        size=74,
        bold=True,
        color=WHITE,
    )
    add(
        p,
        "context",
        "适用站点",
        "{{site}}    ·    {{environment}}    ·    {{tower}}",
        75,
        468,
        750,
        70,
        size=30,
        color="#ADD4FF",
    )
    add(
        p,
        "mode",
        "使用说明",
        "LLD    /    " + suffix + "    /    供方案评审",
        74,
        607,
        790,
        53,
        size=20,
        color="#9CE9DB",
    )
    _tower(p, 867, 96, 1.23, True)
    pages = [p]
    p = page("scope", "改造范围")
    heading(p, "01   /   站点与目标", "{{name}} 的改造范围", 2)
    _table(
        p,
        [244, 268, 640],
        ["项目", "本期方案", "核对口径"],
        [
            ["站点", "{{site}}", "{{environment}} · {{tower}}，按站点代号核对资料"],
            ["射频配置", ("radios", "{{total}} 台"), "A 类 {{a}} 台，B 类 {{b}} 台。现网合计 {{old}} 台"],
            ["配套设备", "BBU {{bbu}} 台", "天线目标 {{antenna}} 面。安装位置和方向由现场核准"],
            ["机柜处置", ("cabinet", "{{cabinet}}"), "现网型号 {{oldCab}}，告警终点为{{alarm}}"],
            ["电源线", ("power", "新增 {{new}} 根"), "计划利旧 {{reuse}} 根，按需求 {{demand}} 根核算"],
        ],
    )
    _footer(p, "设备目标量、利旧量与采购量分别核对。未核实的数量应留待评审。")
    pages.append(p)
    p = page("site", "站点布置图", "site")
    heading(p, "02   /   站点布置", "{{site}} 的设备布置示意", 3)
    _tower(p, 140, 198, 1.0)
    _device(p, "rru-a", "A 类射频设备", "RRU A × {{a}}", 439, 205, 220, 66, BLUE)
    _device(p, "rru-b", "B 类射频设备", "RRU B × {{b}}", 439, 303, 220, 66, BLUE)
    _device(p, "cab", "设备机柜", "{{alarm}}\n{{cabinet}}", 436, 490, 226, 120, TEAL)
    wire(p, "feeder-a", "antenna-2", "rru-a", "天线到 A 类设备", GRAY)
    wire(p, "dc-a", "rru-b", "cab", "设备至机柜示意", TEAL)
    add(p, "meta", "环境说明", "{{tower}}  ·  {{environment}}", 752, 192, 446, 67, size=35, bold=True)
    add(
        p,
        "unit-spec",
        "设备配置",
        "现场 RRU {{old}} 台\n目标 RRU {{total}} 台\n目标天线 {{antenna}} 面\n目标 BBU {{bbu}} 台",
        754,
        279,
        440,
        210,
        size=27,
    )
    add(
        p,
        "count",
        "配线数量",
        "电源线利旧 {{reuse}} 根，新增 {{new}} 根",
        754,
        506,
        434,
        74,
        size=24,
        color=BLUE,
        bold=True,
    )
    _footer(p, "站点图用于说明设备位置与连接关系。符号数量不代表物料数量，尺寸、挂高与承重待现场复核。")
    pages.append(p)
    p = page("power", "电源线利旧")
    heading(p, "03   /   配套决策", "需求 {{demand}} 根，计划利旧 {{reuse}} 根，新增 {{new}} 根", 4)
    _table(
        p,
        [245, 259, 648],
        ["依据", "数量或状态", "判断说明"],
        [
            ["设计需求", "{{demand}} 根", "使用设计核定需求，不能由设备台数替代"],
            ["现网资源", "{{existing}} 根", "现场核实可用 {{verified}} 根，预留 {{reserve}} 根"],
            ["客户许可", ("permission", "{{permission}}"), "许可和技术适配分别核查"],
            ["本期采用", ("reuse", "{{reuse}} 根"), ("reuse-reason", "{{reuseReason}}")],
            ["新增缺口", ("new", "{{new}} 根"), "需求减去计入利旧量，最低为零"],
        ],
    )
    _footer(p, "只有适用范围、版本和许可都清楚后，估算才可进入后续复核。")
    pages.append(p)
    p = page("cabinet", "机柜与告警")
    heading(p, "04   /   机柜适配", "{{cabinet}}，告警线接至{{alarm}}", 5)
    _table(
        p,
        [228, 246, 235, 443],
        ["判断依据", "现网可用", "本次需求", "影响"],
        [
            ["机柜空间", "{{spare}} U", "{{spaceNeed}} U", "复核安装空间和散热条件"],
            ["供电余量", "{{power}} W", "{{powerNeed}} W", "复核配电能力和分路保护"],
            ["告警线缆", "原柜 {{oldCab}}", "{{alarmCount}} 条", ("alarm-end", "BBU → {{alarm}}")],
        ],
        height=79,
    )
    add(p, "why", "判断依据", "{{cabinetReason}}", 65, 507, 1150, 85, size=30, bold=True, color=TEAL)
    _footer(p, "换柜同时复核告警端点、路由、线长、接地与保护。机柜处置属于建议，须按设计规范评审。")
    pages.append(p)
    p = page("wiring", "设备接线图", "wiring")
    heading(p, "05   /   连接关系", "电源、光纤与告警端点", 6)
    _device(p, "supply", "配电端", "直流配电\n{{power}} W 余量", 68, 203, 241, 102, INK)
    _device(p, "bbu", "基带设备", "BBU × {{bbu}}", 68, 453, 241, 104, INK)
    _device(p, "dc", "电源线", "电源线 {{demand}} 根\n新增 {{new}} 根", 465, 203, 294, 102, BLUE)
    _device(p, "radio", "射频终端", "RRU × {{total}}", 927, 203, 285, 102, TEAL)
    _device(p, "alerts", "告警电缆", "告警线 {{alarmCount}} 条", 465, 453, 294, 104, BLUE)
    _device(p, "end", "告警终点", "{{alarm}}\n{{cabinet}}", 927, 453, 285, 104, TEAL)
    for k, start, end, title, shade in [
        ("dc-in", "supply", "dc", "直流出线", BLUE),
        ("dc-out", "dc", "radio", "电源至 RRU", BLUE),
        ("alarm-in", "bbu", "alerts", "告警起点", TEAL),
        ("alarm-out", "alerts", "end", "告警至采用机柜", TEAL),
    ]:
        wire(p, k, start, end, title, shade)
    wire(p, "fiber-route", "bbu", "radio", "BBU 至 RRU 光纤", GRAY, deps=["fiber"])
    add(p, "fiber", "光纤说明", "光纤 {{fiber}} 条", 760, 344, 260, 44, size=21, color=GRAY, bold=True)
    _footer(p, "箭头表示接线关系。数量由设计输入和本场景决定，端口、极性与实际路由须按现场图复核。")
    pages.append(p)
    p = page("materials", "工程量清单")
    heading(p, "06   /   工程量", "新增电源线 {{new}} 根，估算总长 {{meters}} 米", 7)
    _table(
        p,
        [283, 223, 646],
        ["要素", "计划量", "核算依据"],
        [
            [
                "电源线利旧",
                ("old", "{{reuse}} 根"),
                "可用 {{verified}} 根，预留 {{reserve}} 根，许可为{{permission}}",
            ],
            ["电源线新增", ("new", "{{new}} 根"), "需求 {{demand}} 根，计划计入已有 {{reuse}} 根"],
            ["新增线缆长度", ("meters", "{{meters}} 米"), "新增根数 × 核定单根长度 {{length}} 米"],
            ["光纤目标", "{{fiber}} 条", "目标配置数量，新增量需核对原有链路"],
            ["告警线目标", "{{alarmCount}} 条", "目标连接至{{alarm}}"],
        ],
    )
    _footer(p, "本页为工程量估算。施工损耗、路径变化和正式采购量仍需独立确认。")
    pages.append(p)
    p = page("review", "评审与待核")
    heading(p, "07   /   设计复核", "{{site}} 的评审依据与待核事项", 8)
    _table(
        p,
        [256, 270, 626],
        ["复核项", "当前结果", "评审依据"],
        [
            ["资源许可", "{{permission}}", "核对授权范围和有效版本，确认预留依据"],
            ["机柜选择", "{{cabinet}}", "复核所需空间、供电和可用分路"],
            ["告警终点", "{{alarm}}", "与设备接线图及最终机柜选择交叉核对"],
            ["接地检查", ("ground", "{{groundCheck}}"), "检查接地记录。缺少原始检测资料时不得标为通过"],
        ],
        height=77,
    )
    _footer(p, "本次评审使用项目当前版本。未核实的数字、现场条件与设计变更需要补充证据。")
    pages.append(p)
    annotate_templates(pages)
    return pages


def annotate_templates(pages):
    """Template-owned missing-data copy. Keep dependencies even when a value must be withheld."""
    fallback = {
        "cover/headline": "站点改造方案\n站名待核",
        "scope/head": "本站改造范围待核",
        "scope/r3-c2": "原柜 {{oldCab}}，告警终点 {{alarm}}",
        "scope/r4-c2": "复核需求、可用线缆和预留量后再确定新增量",
        "site/head": "设备布置示意，站点编号待核",
        "site/cab": "机柜方案\n选型待核",
        "site/count": "电源线配套数量待核",
        "power/head": "电源线新增量待核，需确认利旧条件和设计需求",
        "cabinet/head": "机柜复用条件待核，暂不指定告警终点",
        "wiring/supply": "直流配电\n余量待核",
        "wiring/end": "告警终点\n待确认机柜",
        "wiring/dc": "电源线\n新增量待核",
        "materials/head": "根数或单根长度待核，暂不估算总长",
        "materials/r2-c2": "按新增根数及核定的单根长度计算",
        "materials/r4-c2": "机柜方案确定后复核告警终点",
    }
    for p in pages:
        for item in p["items"]:
            if "{{" not in item["text"]:
                continue
            item["compactMissing"] = True
            msg = fallback.get(p["id"] + "/" + item["id"])
            if msg:
                item["ifMissing"] = msg
