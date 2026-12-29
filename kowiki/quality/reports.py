"""Standalone, printable assessment record. No remote assets or scripts."""

from __future__ import annotations

import json
from html import escape

VERDICTS = {"pass": "通过", "blocked": "关键项阻断", "incomplete": "覆盖不完整", "failed": "未达标"}
TRACE = {"linked": "已关联", "template": "版式", "pending": "待核", "edited": "含改写", "unbound": "缺证据"}
CSS = """
:root{font:15px/1.65 -apple-system,BlinkMacSystemFont,'PingFang SC','Microsoft YaHei',sans-serif;color:#193453;background:#f5f7fc}
body{margin:26px auto;padding:32px 42px;max-width:1120px;background:white;border:1px solid #e5eaf1;border-radius:14px}
h1{font-size:29px;margin:7px 0;line-height:1.45}h2{font-size:21px;margin:29px 0 10px;border-top:1px solid #dce4ef;padding-top:19px}
h3{font-size:16px}p{margin:7px 0;color:#465e77}small,footer{font-size:12px;color:#667994}
strong{font-size:31px;display:block;line-height:1.35}b{font-weight:620}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:16px;margin:20px 0}
.metric{background:#f0f5ff;padding:17px 21px;border-radius:10px}td,th{text-align:left;vertical-align:top;overflow-wrap:anywhere;padding:9px 11px;border-bottom:1px solid #e5ebf2}
th{font-size:13px;background:#eef3fa}table{font-size:13px;width:100%;border-collapse:collapse;margin-bottom:19px}
.bad{color:#ad3f2c}.ok{color:#05766a}.warning{background:#fff6e6;padding:10px 16px;border-radius:7px;margin:14px 0}
a{color:#245bb1;text-underline-offset:3px}tr:target,section:target{background:#fff3d6}
tr[id],section[id]{scroll-margin:18px}.joint{padding:10px 14px;border-left:3px solid #809ecc;margin:10px 0;background:#f6f9fe}
.joint p{margin:3px 0}.joint a{margin-right:12px}
code{font-size:12px;overflow-wrap:anywhere;color:#344b68;display:block}
tr,.metric,h2,h3{break-inside:avoid}h2,h3{break-after:avoid}footer{margin-top:22px}
@media(max-width:720px){body{margin:0;padding:15px}th,td{padding:6px;font-size:12px}.overflow{overflow:auto}table{min-width:570px}}
@media print{body{margin:0;padding:0;border:none}*{print-color-adjust:exact}table{font-size:11px}td{padding:5px 7px}@page{size:A4;margin:15mm}}
"""


def h(x):
    if isinstance(x, (dict, list)):
        x = json.dumps(x, ensure_ascii=False)
    return escape(str(x if x is not None else "未测"))


def n(x):
    return "未测" if x is None else f"{x:g}"


def table(headers, rows, *, anchors=None):
    if not rows:
        return "<p>本次没有记录。</p>"
    head = "".join(f"<th>{h(v)}</th>" for v in headers)

    def row(i, values):
        cells = [h(x) for x in values]
        attr = ""
        if anchors:
            key, link = anchors[i]
            attr = f' id="{h(key)}"'
            if link:
                cells[1] += f' <a href="#{h(link)}">查看 {h(link)} 证据</a>'
        return f"<tr{attr}>" + "".join(f"<td>{x}</td>" for x in cells) + "</tr>"

    body = "".join(row(i, values) for i, values in enumerate(rows))
    return f'<div class="overflow"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _display(v):
    if v is None:
        return "未知（空值）"
    if type(v) is bool:
        return "是" if v else "否"
    return str(v)


def _scorecard(card):
    if not card:
        return ""
    f, d = card["facts"], card["decisions"]

    def value(name, track, key):
        rate = track[key]
        counts = (track["covered"], track["required"]) if key == "coverage" else (track["passed"], track["covered"])
        return name, n(rate) + "%" if rate is not None else "未测", f"{counts[0]} / {counts[1]}" if counts[1] else "—"

    return (
        "<h2>Agent 能力总分　" + n(card["total"]) + " / 100</h2>"
        + "".join("<p>" + h(v) + "</p>" for v in card["reasons"])
        + table(["独立用例", "结果", "项数"], [
            value("事实覆盖率", f, "coverage"), value("事实准确率", f, "accuracy"),
            value("决策覆盖率", d, "coverage"), value("决策用例通过率", d, "accuracy"),
        ]) + "<p>" + h(card["rule"]) + "</p>"
    )


def visual_rows(quality):
    if not quality:
        return []
    native, advice = quality["native"], quality["modelReview"]
    review = quality.get("review")
    sections = [
        "<h3>视觉质量 · " + h(quality["task"]["label"]) + "</h3>",
        "<p>" + h(quality["task"]["goal"]) + " " + h(quality["note"]) + "</p>",
        f"<p>原生检查发现 {native['total']} 处提示。已登记页图 {len(quality['images'])} / {quality['total']} 页。"
        f"模型已读 {advice['read']} 页。{h(native['note'])}</p>",
    ]
    if review:
        sections.append(f"<p>人工判读 {n(review['percent'])} 分　{h(review['actor'])} · {h(review['time'])}</p>")
    if native["findings"]:
        sections.append(table(["页码", "要素", "观察", "建议"], [
            (row["page"], row["label"], row["reason"], row["fix"]) for row in native["findings"]
        ]))
    if advice["read"]:
        whole = "单页不适用" if quality["total"] == 1 else n(advice["deckScore"])
        sections.append(f"<p>模型逐页均分 {n(advice['pageMean'])}　整稿 {whole}。{h(advice['rule'])}</p>")
        for page in [*advice["pages"], advice["deck"]]:
            if not page:
                continue
            label = "第 " + str(page["page"]) + " 页" if "page" in page else "整稿"
            sections.append("<h4>" + label + " · " + h(page["topic"]) + "</h4>")
            sections.append(table(["维度", "意见", "位置", "可见依据", "建议"], [
                (item["label"], item["status"], item["where"], item["reason"], item["fix"])
                for item in page["checks"]
            ]))
            if page.get("detail"):
                sections.append("<p>局部复核　" + h(page["detail"]["observation"]) + "</p>")
    return sections


def _evidence(report):
    """Link to the original checks and the two tracks in this printable report."""
    review = report.get("layerReview")
    if not review:
        return "", {}
    labels = {"different": "有差异", "pending": "待独立核验", "missing": "缺证未判", "stale": "待复查",
              "skipped": "未运行", "checked": "所列项相符", "matched": "回读一致"}
    sections = [("业务决策", "ontology", "本体能力用例"), ("本体实例", "sources", "原始依据"),
                ("文件忠实度", "delivery", "交付物")]
    links, targets = [], {}
    axes = report.get("business", {}).get("axes", {})
    for i, (layer, (title, anchor, name)) in enumerate(zip(review["layers"], sections), 1):
        refs = []
        for row in layer["rows"]:
            if "check" not in row:
                continue
            key, index = row["check"]
            items = axes.get(key, {}).get("rows", [])
            if 0 <= index < len(items) and items[index]["label"] == row["label"]:
                target = f"check-{key}-{index}"
                targets[target] = f"L{i}"
                refs.append(f'<a href="#{h(target)}">{h(row["label"])}</a>')
        links.append(
            f'<section class="joint" id="L{i}"><b>L{i}　{title} · {h(labels[layer["state"]])}</b>'
            f'<p>{h(layer["summary"])}。{h(layer["note"])}</p>'
            + "".join(refs) + f'<a href="#{anchor}">查看{name}</a></section>'
        )
    scope = "仅列可直接定位的检查，完整判据见独立业务验收。" if axes else "本稿未登记独立业务判据。"
    return f"<p>按环节查证。{scope}回读一致不代表业务通过。</p>" + "".join(links), targets


def _business(result, targets):
    if not result:
        return ""
    states = {"pass": "通过", "failed": "未通过", "incomplete": "未测全"}
    rows, anchors = [], []
    for key, a in result["axes"].items():
        for index, item in enumerate(a["rows"]):
            token = f"check-{key}-{index}"
            anchors.append((token, targets.get(token)))
            other = item.get("other", item.get("terms"))
            location = [item["path"], other] if other else item["path"]
            rows.append((a["label"], item["label"], location, item["op"],
                         _display(item["reference"]) if "reference" in item else "缺少对照",
                         _display(item["actual"]) if "actual" in item else "缺少观测",
                         {True: "通过", False: "未通过", None: "未测全"}[item["pass"]]))
    return (
        "<h2>独立业务验收 · " + h(states[result["state"]]) + "</h2><p>" + h(result["scope"]) + "</p>" +
        table(["维度", "状态", "通过", "未通过", "缺少观测", "总项"],
              [(a["label"], states[a["state"]], a["passed"], a["failed"], a["missing"], a["total"])
               for a in result["axes"].values()]) +
        table(["维度", "核对项", "定位", "方式", "对照", "实际", "结果"], rows, anchors=anchors)
    )


def readable(r):
    d, o = r["delivery"], r["ontology"]
    evidence, targets = _evidence(r)
    defined = d.get("alignment") == "definition"
    document = d.get("documentComparison")
    autonomous = d.get("deliveryMode") == "autonomous"

    def metric(title, data):
        state = data["state"]
        return (
            f'<div class="metric"><b>{title}</b><strong>{n(data["score"])}</strong>'
            f'<b class="{"ok" if state == "pass" else "bad"}">{VERDICTS[state]}</b></div>'
        )

    def tests(values):
        def result(v):
            if v["pass"] is None:
                return "待判读"
            if v.get("review"):
                review = v["review"]
                return f"判读 {review['percent']}% · {review['actor']} · {review['time']}" + (
                    "（关键项未通过）" if v["critical"] and not v["pass"] else ""
                )
            return "通过" if v["pass"] else "关键项未通过" if v["critical"] else "未通过"

        def value(v, k):
            item = v.get("reading", {}).get(k, v[k])
            if item is None:
                return "未知（空值）"
            return (str(item) + v.get("unit", "")) if k == "expected" and v.get("op") == "number" else item

        return table(
            ["条目", "定位", "期望", "实测", "结论", "扣分", "原因及审阅提示"],
            [
                (
                    v["label"],
                    (
                        (v["group"] + " · " + ("P" + str(v["pageNumber"]) if v["pageNumber"] else "待定位"))
                        if v.get("group")
                        else v.get("token") or v.get("family") or v.get("page")
                    ),
                    value(v, "expected"),
                    value(v, "actual"),
                    result(v),
                    v["deduction"],
                    " ".join(
                        filter(None, [v.get("why") or v.get("note"), v.get("hint") if not v["pass"] else ""])
                    ),
                )
                for v in values
            ],
        )

    messages = [
        "合成示例，不代表真实项目验收。" if r["demo"] else "",
        d.get("referenceCaution") or (
            "参照与已登记的学习或业务输入文件相同，仅作回归观察。" if d.get("trainingOverlap") else ""
        ),
        "参照稿取自合成初版，只检验版式回归。" if d.get("regression") else "",
        "外部文稿未绑定当前血缘，不能核实原始依据。" if not d["trusted"] else "",
        *d.get("referenceNotes", []),
        "自主出稿。原稿还原度仅供排查。" if autonomous else
        "指定模板还原。" if d.get("deliveryMode") == "template" else "",
        "按所选交付定义核对原生内容与页序，未与指定参考稿逐页比对。"
        if defined
        else "" if document
        else "未登记参考原稿，原稿还原度未测。" if not d["pages"]
        else "两侧均有页面图，使用结构 70% 加渲染 30%。"
        if d["rendering"]["combined"]
        else "未同时取得两侧渲染图，逐页还原只计原生结构。",
    ]
    output = [
        '<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">',
        "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none';style-src 'unsafe-inline'\">",
        f"<title>Ko-wiki 评测记录 · {h(r['target'])}</title><style>{CSS}</style><body>",
        f"<small>Ko-wiki Studio　/　双轨评测　/　{h(r['engine'])}</small><h1>{h(r['target'])}</h1>",
        f"<p>修订 r{h(r.get('rev', '离线'))}　·　{h(r.get('time', '离线回放'))}　·　{h(r.get('actor', '本机'))}　·　通过线 {n(r['threshold'])} 分</p>",
        _scorecard(o.get("capability")),
        '<section class="metrics">' + metric("交付物", d) + metric("本体能力", o) + "</section>",
        _business(r.get("business"), targets),
        '<div class="warning">' + h(" ".join(x for x in messages if x)) + "</div>",
        "<p>两轨单独验收。按已测权重归一，未测分项不补分。关键项失败、模板还原缺页或内部稿文字溢出阻断交付。未达到覆盖要求或任一必测分项低于通过线时，不予通过。</p>",
        '<h2 id="delivery">01　交付物</h2>',
        f"<p>已测权重 {d['coverage']}%　·　专家要素表逐项扣分按分项满分 100 折算。</p>",
        table(
            ["分项", "权重", "得分"],
            [
                (name, str(d["weights"][k]) + "%", d["factors"][k])
                for k, name in [
                    ("elements", "专家要素"),
                    ("visual", "视觉质量（人工判读）"),
                    ("fidelity", "同格式文件对照" if document else "编排与样式" if defined else "逐页还原"),
                    ("evidence", "原始依据"),
                ]
                if k in d["weights"]
            ],
        ),
        table(["维度", "结果", "分数", "范围"], [
            (v["label"], v["status"], n(v["score"]), v["detail"]) for v in d["dimensions"]
        ]) if d.get("dimensions") else "",
        '<p class="bad">' + h("、".join(d["blockers"])) + "</p>",
        *visual_rows(d.get("visualQuality")),
        *composition_rows(r),
        "<h3>专家要素</h3>",
        *(
            [
                "<h3>同一场景是否在一页交代完整</h3><p>先用识别条件定位唯一页面。各组复用要素表的扣分，不另加权。</p>",
                table(
                    ["同页组", "定位条件", "候选页", "通过项"],
                    [
                        (
                            sc["name"],
                            "、".join(sc["anchors"]),
                            "、".join(f"P{n}" for n in sc["candidates"]) or "没有匹配",
                            f"{sc['passed']} / {len(sc['rows'])}",
                        )
                        for sc in d["elements"]["scenes"]
                    ],
                ),
            ]
            if d["elements"].get("scenes")
            else []
        ),
        (
            f'<div class="warning">尚有 {d["elements"]["awaiting"]} 项待判读。完成前本分项范围为 {d["elements"]["range"][0]} 至 {d["elements"]["range"][1]} 分，暂不纳入诊断总分。</div>'
            if d["elements"].get("awaiting")
            else ""
        ),
        tests(d["elements"]["rows"]),
        *(
            [
                "<h3>同格式文件对照</h3><p>以下各项由开发者核对实际文件，等权计分。工作稿要素和来源单独计分。</p>",
                f'<p>格式 {h(document["format"])}<br>参照 {h(document["reference"])}<br>成品 {h(document["actual"])}</p>',
                table(["项目","得分","依据","判读人"], [
                    (item["label"],vote.get("percent","未判读"),vote.get("reason",""),vote.get("actor",""))
                    for item in document["items"].values() for vote in [item.get("review",{})]
                ]),
            ] if document else []
            if defined or not d["pages"]
            else [
                ("<h3>原稿对照 · 仅参考</h3>" if autonomous else "<h3>逐页还原</h3>") +
                "<p>" + h(r.get("policy",{}).get("structure","请查看当次评测规则。")) + "</p>",
                table(
                    ["参考页", "实际页", "标题", "结构", "渲染", "分数", "变化"],
                    [
                        (
                            (p["gold"] or {}).get("number", "—"),
                            (p["actual"] or {}).get("number", "—"),
                            (p["gold"] or p["actual"])["title"],
                            p.get("structural", p["score"]),
                            p.get("visual", {}).get("score"),
                            p["score"],
                            "。".join(p["why"]),
                        )
                        for p in d["pages"]
                    ],
                ),
            ]
        ),
        '<h3 id="sources">需要核对依据的要素</h3>',
        f"<p>有原文的业务要素共 {d['evidence']['passed']} / {d['evidence']['total']} 项。下表仅列未通过项。</p>",
        table(
            ["页码", "要素", "代号", "状态", "原因"],
            [
                (v["pageNumber"], v["label"], v["token"], TRACE.get(v["actual"]), v["why"])
                for v in d["evidence"]["rows"]
                if not v["pass"]
            ],
        ),
        '<h2 id="ontology">02　本体能力</h2>',
        "<p>组内按用例权重计算，下表用例扣分已换算到本体总分。决策回放同时检验宿主实现。</p>",
        '<p class="bad">' + h("、".join(o["missing"] + o["critical"])) + "</p>",
        table(
            ["维度", "权重", "通过数", "得分"],
            [
                (v["name"], str(v["weight"]) + "%", f"{v['passed']}/{v['count']}", v["score"])
                for v in o["coverage"]
            ],
        ),
        tests(
            [
                {**row, "reading": r.get("probeReadings", {}).get(str(i), row.get("reading", {}))}
                for i, row in enumerate(o["rows"])
            ]
        ),
        "<h3>单一条件变化时，判断是否随之改变</h3>",
        "<p>每组只改变一项输入，期望结果应不同。对照重用上表的独立用例，不重复加减分。</p>",
        table(
            ["决策", "变化字段", "取值变化", "预期变化", "实际变化", "结论"],
            [
                (
                    decision["name"],
                    pair["key"],
                    f"{_display(a['input'][pair['key']])} → {_display(b['input'][pair['key']])}",
                    f"{_display(a['expected'])} → {_display(b['expected'])}",
                    f"{_display(a['actual'])} → {_display(b['actual'])}",
                    "通过" if pair["pass"] else "未通过",
                )
                for decision in o["decisions"]
                for pair in decision.get("pairs", [])
                for a, b in [(o["rows"][pair["a"]], o["rows"][pair["b"]])]
            ],
        ),
        "<h3>结构提醒</h3>",
        table(["定义", "复核事项"], [(v["key"], v["detail"]) for v in o["diagnostics"]]),
        "<h2>03　联合诊断</h2><p>列出可验证的复查方向，不能据此断言模型的内部决策过程。</p>",
        evidence,
        table(
            ["未通过的要素", "复查方向", "关联用例失败数"],
            [(v["label"], v["why"], len(v["failed"])) for v in r["diagnosis"]],
        ) if r["diagnosis"] or not evidence else "",
        *(
            [
                "<h2>应用补充验收</h2>",
                table(
                    ["范围", "检查项", "判定", "说明"],
                    [
                        (
                            "交付物" if x["track"] == "delivery" else "本体",
                            x["label"],
                            "待核" if x["pass"] is None else "通过" if x["pass"] else "阻断",
                            x["reason"],
                        )
                        for x in r["applicationChecks"]
                    ],
                ),
            ]
            if r.get("applicationChecks")
            else []
        ),
        "<h2>04　验收依据</h2>",
        *[
            f"<code>{h(key)}　{h(value)}</code>"
            for key, value in {
                **r["sources"],
                "本次评测": r.get("id", "离线"),
                **({"判读前报告": r["reviewParent"]} if r.get("reviewParent") else {}),
                "受测文件": r["fileDigest"],
                "本体与规则定义": r["ontologyDigest"],
                "口径": r["basis"],
            }.items()
        ],
        "<footer>该文件包含项目评测依据和审阅意见，应按原资料权限保管。</footer></body></html>",
    ]
    return "".join(output).encode("utf-8")


def composition_rows(report):
    c = report["delivery"].get("composition")
    if not c:
        return []
    rc = c["receipt"]
    rows = [
        f"<h3>{h(rc['name'])}　/　{h(rc['style']['name'])}</h3>",
        (
            f"<p>参考字体　{h(rc['style'].get('sourceFont') or '未指定')}　　导出字体　{h(rc['style']['font'])}</p>"
            if rc["style"].get("font")
            else ""
        ),
        f"<p>{h(rc['purpose'])}　必答项 {c['passed']} / {c['total']}。业务结果摘要 {h(rc['factsHash'][:16])}。</p>",
        "<p>按每页的章节顺序、交付项、原生内容与连线、版面与可读性四项等权核对，取各页平均。缺页和额外页为零。任一必答项缺失或原生检查失败会阻断交付。此项无法替代专家判读。</p>",
        table(
            ["页码", "交付页", "通过的检查", "分数", "需复核"],
            [
                [
                    v["number"],
                    v["title"],
                    "、".join(ch["label"] for ch in v["checks"] if ch["passed"]),
                    v["score"],
                    "；".join(v["why"]) or "无",
                ]
                for v in c["rows"]
            ],
        ),
        table(
            ["必答项", "项目值", "引用页", "核对"],
            [
                [
                    it["label"],
                    _display(it["value"]),
                    "、".join(map(str, it["pages"])),
                    "通过" if it["passed"] else "待核",
                ]
                for it in c["items"]
            ],
        ),
    ]
    if report.get("variants"):
        rows.extend(
            [
                "<h3>同一输入的其他交付方式</h3><p>默认版另按独立原件核对。其他版本只验证交付约束及业务结果一致性。</p>",
                table(
                    ["版本", "页数", "必答项", "编排与样式", "状态"],
                    [
                        [
                            v["name"],
                            v["pages"],
                            f"{v['passed']} / {v['total']}",
                            v["score"],
                            "通过" if v["ok"] else "待核",
                        ]
                        for v in report["variants"]
                    ],
                ),
            ]
        )
    return rows
