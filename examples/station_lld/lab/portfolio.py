"""Project-level binding of editable native Studio charts. No action, release or CAD write."""

import hashlib
import json
from collections import Counter, OrderedDict
from copy import deepcopy
from io import BytesIO
from zipfile import ZipFile

from kowiki.ontology import require
from kowiki.studio import assessment, deck, files, model, reports, rubric, station
from kowiki.studio.store import Actor

from .adapter import save
from .studies import fact, fixture_workbook

INK = "#102E42"
MUTED = "#4A6674"
TEAL = "#00695E"
BLUE = "#2052B4"
PALE = "#E5F5F0"
COOL = "#EAF1FD"
LIGHT = "#F3F6F7"
LINE = "#D7E2E6"
AMBER = "#A14B0B"
WARM = "#FFF2E5"
WHITE = "#FFFFFF"


def t(
    p,
    key,
    txt,
    x,
    y,
    w,
    h,
    size=20,
    col=INK,
    *,
    label=None,
    fill="",
    stroke="",
    kind="text",
    deps=None,
    b=False,
    align="left",
    **kw,
):
    return deck.add(
        p,
        key,
        label or txt or key,
        txt,
        x,
        y,
        w,
        h,
        kind=kind,
        size=size,
        color=col,
        bold=b,
        align=align,
        deps=deps,
        fill=fill,
        stroke=stroke,
        **kw,
    )


def box(p, key, x, y, w, h, color):
    return t(p, key, "", x, y, w, h, kind="box", fill=color)


def line(p, key, x, y, w, col=LINE):
    return deck.add(p, key, "分隔线", "", x, y, w, 0, kind="line", stroke=col)


def token(k):
    return "{{" + k + "}}"


def body(p, key, txt, label, x, y, w, h=35, size=21, col=INK, **kwargs):
    return t(p, key, txt, x, y, w, h, size, col, label=label, **kwargs)


def sheet(k, section, title, i, detail, *, deps=None):
    p = deck.page(k, title)
    box(p, "dash", 56, 33, 33, 5, TEAL)
    t(p, "section", section, 104, 18, 988, 34, 16, TEAL, b=True)
    t(p, "index", f"{i:02d}", 1147, 18, 74, 34, 17, MUTED, b=True, align="right", autoPage=True)
    t(p, "title", title, 54, 61, 1173, 62, 39, INK, b=True, deps=deps, label="本页结论")
    t(p, "sub", detail, 56, 128, 1168, 42, 20, MUTED, deps=deps, label="适用条件")
    line(p, "baseline", 56, 658, 1168)
    t(p, "foot", "合成演练稿    /    限于 S1 扇区示意，未通过工程审查", 56, 669, 820, 31, 16, MUTED)
    t(p, "project", "KO-WIKI     /     SITE LLD", 904, 669, 320, 31, 15, MUTED, b=True, align="right")
    return p


def overview(groups, sites):
    p = sheet(
        "overview",
        "项目范围     /     V1",
        "站点方案评审稿",
        1,
        "同版次的站点先对齐三份输入，再按影响方案的条件归组。信息未齐的站点单列。",
    )
    top = [
        ("count", "站点总数", "count", " 站"),
        ("types", "资料齐全", "complete", " 组"),
        ("pending", "待核站点", "pending", " 站"),
    ]
    for i, (code, label, k, unit) in enumerate(top):
        x = 56 + 393 * i
        box(p, code + "bg", x, 194, 380, 110, [LIGHT, PALE, WARM][i])
        t(p, code + "label", label, x + 22, 214, 163, 70, 22, [MUTED, TEAL, AMBER][i], b=True)
        body(
            p,
            code,
            token("all-" + k) + unit,
            label,
            x + 189,
            204,
            162,
            87,
            44,
            [INK, TEAL, AMBER][i],
            b=True,
            align="right",
        )
    widths = [
        (70, 156, "场景"),
        (226, 184, "适用站点"),
        (410, 204, "RRU 现网 → 目标"),
        (614, 220, "电源线处置（根）"),
        (834, 184, "机柜处置"),
        (1018, 195, "给定路径"),
    ]
    for n, (x, w, txt) in enumerate(widths):
        t(p, "h" + str(n), txt, x, 337, w, 38, 17, MUTED, b=True)
    line(p, "table", 56, 383, 1168)
    for i, (name, g) in enumerate(groups.items()):
        row = g[0]
        q = row["prefix"]
        y = 390 + i * 80
        cells = [
            name,
            token("group-" + str(i + 1)),
            token(q + "old") + " → " + token(q + "total") + " 台",
            "利旧 " + token(q + "reuse") + "    新增 " + token(q + "new"),
            token(q + "cabinet"),
            token(q + "distance") + " m",
        ]
        for j, (x, w, _) in enumerate(widths):
            body(
                p,
                "g" + str(i) + "c" + str(j),
                cells[j],
                name + " · " + widths[j][2],
                x,
                y,
                w - 8,
                64,
                21,
                AMBER if row["pending"] else INK,
                b=j == 0,
                deps=["group-" + str(i + 1)] if j == 0 else [],
                compactMissing=True,
                **({"ifMissing": "许可待核"} if j == 3 else {}),
            )
        if i < 2:
            line(p, "r" + str(i), 56, y + 70, 1168)
    return p


def draw(p, key, graph, x, y, dep):
    if graph is None:
        body(
            p,
            key + "missing",
            "资料未齐，暂不出图",
            "待核图纸",
            x,
            y + 70,
            344,
            48,
            21,
            AMBER,
            deps=[dep],
            b=True,
            align="center",
        )
        return
    # Endpoints remain native connectors. Never embed arbitrary SVG or commands from a tool.
    for a in graph["nodes"]:
        style = a["kind"]
        fill, col, edge = {
            "radio": (COOL, BLUE, "#A9C3F1"),
            "panel": (TEAL, WHITE, TEAL),
            "pole": ("#D6E1E6", INK, "#A2B7C2"),
            "from": (COOL, BLUE, "#AEC6EF"),
            "to": (PALE, TEAL, "#A0D7C4"),
        }[style]
        title = {"radio": "射频单元", "panel": "天线", "pole": "杆", "from": "射频端", "to": "天线端"}[
            style
        ]
        text = title + "\n" + a["label"] if style != "pole" else a["label"]
        t(
            p,
            key + "-" + a["id"],
            text,
            x + a["x"],
            y + a["y"],
            a["w"],
            a["h"],
            17 if style != "pole" else 15,
            col,
            label=title + " " + a["label"],
            kind="box",
            fill=fill,
            stroke=edge,
            b=True,
            align="center",
            deps=[dep],
        )
    for n, (a, b) in enumerate(graph["edges"], 1):
        item = deck.wire(
            p,
            key + "-wire" + str(n),
            key + "-" + a,
            key + "-" + b,
            label="挂载关系" if key == "m" else "端口连线 " + str(n),
            color=MUTED if key == "m" else TEAL,
            deps=[dep],
        )
        item["arrow"] = key != "m"


def scene(n, name, g):
    row = g[0]
    q = row["prefix"]
    pending = bool(row["pending"])

    def v(k):
        return token(q + k)

    group = "group-" + str(n)
    title = (
        name
        + "    /    "
        + ("许可与路径待核，保留未决项" if pending else v("cabinet") + "，新增电源线 " + v("new") + " 根")
    )
    p = sheet(
        "scene-" + str(n),
        "典型场景     /     " + token(group),
        title,
        n + 1,
        v("tower")
        + "   ·   "
        + v("environment")
        + "   /   现网 RRU "
        + v("old")
        + " 台，目标 "
        + v("total")
        + " 台   /   天线 "
        + v("antenna")
        + " 面   /   客户许可状态 "
        + v("permission"),
        deps=([q + "permission", q + "distance"] if pending else [group]),
    )
    p["title"] = name + " · S1 扇区示意与处置"
    sections = [(56, 376, "01    抱杆布置"), (450, 376, "02    天线连接"), (844, 380, "03    方案与取舍")]
    for i, (x, w, heading) in enumerate(sections):
        box(p, "panel" + str(i), x, 192, w, 314, LIGHT)
        t(p, "ch" + str(i), heading, x + 19, 204, w - 38, 42, 20, TEAL, b=True)
    draw(p, "m", row["preview"].get("mount-view"), 69, 255, q + "mount")
    draw(p, "a", row["preview"].get("port-view"), 463, 255, q + "ports")
    for i, (key, label, unit) in enumerate(
        [
            ("reuse", "利旧电源线", " 根"),
            ("new", "新增电源线", " 根"),
            ("cabinet", "机柜处置", ""),
            ("alarm", "告警终点", ""),
            ("distance", "拉远距离（沿路径）", " m"),
        ]
    ):
        y = 253 + 48 * i
        t(p, key + "-label", label, 863, y, 198, 38, 18, MUTED)
        body(
            p,
            key,
            v(key) + unit,
            label,
            1043,
            y,
            156,
            38,
            22,
            AMBER if pending and key in ("reuse", "new", "distance") else INK,
            b=True,
            align="right",
            compactMissing=True,
            ifMissing="待核",
        )
    box(p, "notes", 56, 533, 1168, 100, WARM if pending else PALE)
    t(
        p,
        "note-title",
        "待核" if pending else "依据",
        76,
        547,
        113,
        72,
        22,
        AMBER if pending else TEAL,
        b=True,
    )
    txt = (
        "请补充利旧许可、接地复核和 Z 到 W 段的实测长度。\n已有端口图可供核对。暂停电源线估算和整组采用。"
        if pending
        else "用线需求 "
        + v("demand")
        + " 根，核实可用 "
        + v("verified")
        + " 根，预留 "
        + v("reserve")
        + " 根。"
        + v("cabinetReason")
        + "\n路径为 X 至 W 的三段实测值之和，不含材料余量。"
    )
    body(
        p,
        "reason",
        txt,
        "适用理由与限制",
        185,
        542,
        1007,
        82,
        18,
        INK,
        deps=[
            q + k
            for k in (
                ["permission", "groundCheck", "distance"] if pending else ["reuse", "cabinet", "distance"]
            )
        ],
    )
    return p


def audit(sites):
    p = sheet(
        "trace",
        "复核清单     /     输入与工具",
        "拉远距离按给定路径单独核算",
        5,
        "核定单根长度用于演示材料估算。给定路径全长只反映 X 至 W 的距离，两项须分别回查。",
    )
    cols = [
        ("site", "站点", 74, 126),
        ("l1", "X → Y", 200, 120),
        ("l2", "Y → Z", 320, 120),
        ("l3", "Z → W", 440, 120),
        ("distance", "路径全长", 560, 181),
        ("length", "核定单根长度", 741, 223),
        ("meters", "预计新增长度", 964, 233),
    ]
    box(p, "strip", 56, 197, 1168, 54, INK)
    for key, title, x, w in cols:
        t(p, "head-" + key, title, x, 201, w, 47, 18, WHITE, b=True)
    for n, row in enumerate(sites):
        y = 255 + n * 67
        if n % 2:
            box(p, "alt" + str(n), 56, y, 1168, 64, LIGHT)
        for key, title, x, w in cols:
            body(
                p,
                "row" + str(n) + "-" + key,
                token(row["prefix"] + key) + ("" if key == "site" else " m"),
                row["site"] + " · " + title,
                x,
                y,
                w,
                60,
                21,
                TEAL if key == "distance" else INK,
                b=key in ("site", "distance"),
                compactMissing=True,
                ifMissing="待核",
            )
    t(
        p,
        "why",
        "T04 缺少最后一段长度。请交由勘测人员复核，暂不填入估算。",
        56,
        549,
        1168,
        49,
        22,
        AMBER,
        b=True,
        deps=["t4-l3", "t4-permission"],
    )
    t(
        p,
        "how",
        "在血缘页选择距离或图中连线，即可查看输入位置与工具回执编号。",
        56,
        600,
        1168,
        37,
        18,
        MUTED,
    )
    return p


def compose(s, rows):
    rec = s["records"]
    buckets = OrderedDict()
    for row in rows:
        buckets.setdefault(row["signature"], []).append(row)
    require([len(g) for g in buckets.values()] == [2, 1, 1], "此版式只支持随包合成数据")
    groups = OrderedDict()
    for i, g in enumerate(buckets.values(), 1):
        label = "待核组" if g[0]["pending"] else "场景 " + chr(64 + i)
        groups[label] = g
        rec["group-" + str(i)] = fact(
            "覆盖站点",
            "、".join(r["site"] for r in g),
            "portfolio",
            obj=station.SITE,
            parents=[k for r in g for k in r["group_keys"]],
            kind="calc",
            logic="全量比较除站名和站号外的业务输入与版次。全部一致才可共用示意，有待核项的站点单列。仅为合成项目分组示范。",
        )
    parents = ["group-" + str(i + 1) for i in range(len(groups))]
    complete = sum(not g[0]["pending"] for g in groups.values())
    for key, title, val in [
        ("count", "站点总数", len(rows)),
        ("complete", "资料齐全的分组", complete),
        ("pending", "待核站点", sum(bool(r["pending"]) for r in rows)),
    ]:
        rec["all-" + key] = fact(
            title,
            val,
            "portfolio",
            parents=[r["prefix"] + "site" for r in rows] if key == "count" else parents,
            obj=station.SITE,
            kind="calc",
            logic="核对分组前后的站点全集，待核站点另列。",
        )
    for entry in rec.values():
        if entry.get("pending"):
            entry["original_kind"] = entry["kind"]
            entry["kind"] = "pending"
    s["pages"] = (
        [overview(groups, rows)]
        + [scene(i, name, g) for i, (name, g) in enumerate(groups.items(), 1)]
        + [audit(rows)]
    )
    for p in s["pages"]:
        p["template"] = "example-portfolio@1.0.0"
    return {label: [r["site"] for r in items] for label, items in groups.items()}


def contract():
    rows = []
    group = "场景 A"
    for land in ("场景 A", "客户许可", "抱杆布置", "天线连接"):
        rows.append(
            [
                "*",
                "同页呈现" + land,
                "",
                "定位",
                land,
                "",
                0,
                1,
                "是",
                "核对原场景是否在一页表达完整。",
                "",
                group,
            ]
        )
    for label, key, op, want, unit in [
        ("计入利旧", "reuse", "数值", 4, "根"),
        ("新增电源线", "new", "数值", 2, "根"),
        ("路径全长", "distance", "数值", 32, "m"),
        ("告警终点", "alarm", "等于", "新机柜", ""),
        ("抱杆挂载", "m-wire1", "连线", "m-pole→m-panel", ""),
        ("第一对端口", "a-wire1", "连线", "a-source1→a-target1", ""),
        ("第二对端口", "a-wire2", "连线", "a-source2→a-target2", ""),
        ("距离来源", "distance", "有据", "", ""),
        ("端口图来源", "a-wire1", "有据", "", ""),
    ]:
        rows.append(
            ["*", label, key, op, want, unit, 0, 3, "是", "逐项复核范围、单位及端口方向。", "", group]
        )
    rows.append(
        [
            "trace",
            "前后距离一致",
            "trace/row0-distance",
            "一致",
            "scene-1/distance",
            "",
            0,
            2,
            "是",
            "跨页必须引用相同结果。",
            "",
            "",
        ]
    )
    rows.append(
        [
            "scene-3",
            "路径不全时不补零",
            "scene-3/distance",
            "待核",
            "",
            "",
            0,
            2,
            "是",
            "缺段时明确待核。",
            "",
            "",
        ]
    )
    return rubric.parse_rows({"tables": {"要素表": [rubric.COLUMNS, *rows]}})


def deliver(store, s, root):
    folder = root / "project"
    folder.mkdir()
    rules = fixture_workbook(rubric.workbook(contract()))
    (folder / "synthetic-rubric.xlsx").write_bytes(rules)
    assessment.install(store, s, files.register(store, s, "合成同页规则.xlsx", rules, "rubric"))
    store.create(s)
    r = model.resolve(s)
    save(root / "preview.json", r["pages"])
    invalid = [k["token"] for page in r["pages"] for k in page["items"] if k["overflow"]]
    require(not invalid, "排版溢出 " + str(invalid))
    for p in s["pages"]:
        for it in p["items"]:
            deck._validate_item(it, r["facts"])
    pkg = deck.package(s)
    with ZipFile(BytesIO(pkg)) as z:
        for name in ("delivery.pptx", "lineage.html", "lineage.json", "evidence.csv"):
            (folder / name).write_bytes(z.read(name))
        info = json.loads(z.read("lineage.json"))
        require(
            info["pptx_sha256"] == hashlib.sha256(z.read("delivery.pptx")).hexdigest(), "PPT 摘要不符"
        )
    verify_trace = {}
    for token, expected in [
        ("scene-1/distance", ["L", "M", "N"]),
        ("scene-1/a-wire1", ["H", "I", "J", "K"]),
        ("scene-1/m-wire1", ["D", "E", "F", "G"]),
    ]:
        node = info["elements"][token]
        chain = [info["facts"][k] for k in node["path"]]
        addresses = {v.get("location") for f in chain for v in f.get("evidence", [])}
        receipt = next(f["receipt_sha256"] for f in chain if f.get("receipt_sha256"))
        require(
            node["status"] == "linked" and all("扇区明细!" + j + "2" in addresses for j in expected),
            "血缘未到达原始位置 " + token + str(addresses),
        )
        require((root / "receipts" / (receipt + ".json")).is_file(), "缺少工具回执")
        verify_trace[token] = {"path": node["path"], "addresses": sorted(addresses), "receipt": receipt}
    save(folder / "verified-paths.json", verify_trace)
    check = assessment.score(store, s)
    check["target"] = "合成演练 · 当前工作稿"
    store.save_report(s["id"], s["rev"], Actor("合成测试", "reviewer", (s["id"],)), deepcopy(check))
    save(folder / "synthetic-check.json", check)
    (folder / "synthetic-check.html").write_bytes(reports.readable(check))
    summary = check["delivery"]["elements"]
    require(
        all(row["pass"] for row in summary["rows"]),
        "合成规则未通过 "
        + str([(r["label"], r["why"], r["actual"]) for r in summary["rows"] if not r["pass"]]),
    )
    require(check["delivery"]["state"] != "pass", "独立原稿缺失，不能视为通过")
    # Mutate a copy only. An otherwise intact page with a missing connection must fail.
    faulty = deepcopy(s)
    target = faulty["pages"][1]
    target["items"] = [it for it in target["items"] if it["id"] != "a-wire2"]
    wrong = assessment.score(store, faulty)
    wrong["target"] = "合成反例 · 删除第二根端口线"
    (folder / "missing-connection.html").write_bytes(reports.readable(wrong))
    failed = [row for row in wrong["delivery"]["elements"]["rows"] if not row["pass"]]
    require(
        wrong["delivery"]["blockers"] and any(row["label"] == "第二对端口" for row in failed),
        "未检出断线",
    )
    save(
        folder / "missing-connection.json",
        {
            "mutation": "仅删除场景 A 的第二根端口连线",
            "state": wrong["delivery"]["state"],
            "failed": failed,
        },
    )
    return {
        "pages": len(s["pages"]),
        "elements": len(info["elements"]),
        "status": dict(Counter(row["status"] for row in info["elements"].values())),
        "criteria_checked": len(summary["rows"]),
        "delivery": check["delivery"]["state"],
        "with_missing_edge": wrong["delivery"]["state"],
        "paths": list(verify_trace),
    }
