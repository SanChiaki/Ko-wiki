"""Portable reading copies. Keep project learning material out of delivery exports."""

from __future__ import annotations

from collections import Counter

from ..quality.reports import CSS, TRACE, h, table
from .model import display

STYLES = """
*{box-sizing:border-box;scroll-margin-top:14px}
body{overflow-wrap:anywhere}
a{color:#2156be;text-decoration:none}a:hover{text-decoration:underline}
nav{display:flex;flex-wrap:wrap;gap:8px;margin:15px 0}
nav a,.tag{font-size:13px;border-radius:6px;background:#eff4ff;padding:5px 9px}
.wrap{display:grid;grid-template-columns:minmax(192px,24%) minmax(0,1fr);align-items:start;gap:32px}
aside{position:sticky;top:15px;max-height:92vh;overflow:auto;padding:16px;background:#f6f8fc;border-radius:12px}
aside a{display:block;padding:9px 4px;font-size:14px;border-bottom:1px solid #e2e9f5}
article{padding:19px 0;border-bottom:1px solid #e0e6f1;break-inside:avoid}
article:target,section:target h2{background:#fff7e2}
article h3{margin:8px 0;font-size:18px;line-height:1.5}
article p{white-space:pre-wrap}article p.result{font-size:17px;color:#153a67}
article small{display:block}code{white-space:pre-wrap}
article b.tag{font-weight:540;color:#2856a7}article b.pending,article b.edited,article b.unbound{background:#fff2db;color:#924b16}
.path{border-left:3px solid #3d68c3;padding:0 0 0 13px;margin:16px 0}
.path p{font-size:14px;margin:3px 0}
.evidence{margin:8px 0;border-radius:7px;padding:9px 12px;background:#f2f7fb;white-space:pre-wrap;font-size:13px}
em{font-style:normal;font-size:12px;color:#667994;float:right}
@media(max-width:740px){.wrap{display:block}aside{position:static;max-height:none}em{float:none;display:block}article h3{font-size:16px}}
@media print{aside,nav{display:none}.wrap{display:block}article{padding:8px 0}}
"""
BASIS = {
    "shared": "共享事实",
    "selection": "选用关系",
    "fact": "原始事实",
    "record": "决定记录",
    "observed": "案例观察",
    "mapping": "映射计算",
    "hypothesis": "待验证假设",
    "open": "未决问题",
    "function": "规则定义",
    "interview": "访谈记录",
    "pending": "待核",
    "proposal": "方案建议",
    "doc": "原文支持",
    "expert": "专家补充",
}


def _book(s, title, intro, parts):
    headings = "".join(f'<a href="#part-{i}">{h(name)}</a>' for i, (name, _) in enumerate(parts))
    body = "".join(
        f'<section id="part-{i}"><h2>{h(name)}</h2>{content}</section>'
        for i, (name, content) in enumerate(parts)
    )
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>{h(s["name"])} · {title}</title><style>{CSS}{STYLES}</style><body id="top">
<small>Ko-wiki Studio　/　{title}　/　修订 r{s["rev"]}　{"·　合成示例" if s["demo"] else ""}</small>
<h1>{h(s["name"])}</h1>{intro}<div class="wrap"><aside><b>{title}</b>{headings}<a href="#top">返回顶部 ↑</a></aside>
<main>{body}</main></div><footer>本文件包含项目内容和证据位置，请按项目原权限范围保管。</footer></body></html>""".encode()


def _ev(e, docs):
    ref = e.get("ref")
    name = e.get("name") or docs.get(ref, {}).get("name") or e.get("by") or ref or "项目修订"
    address = " · ".join(str(v) for v in (ref, e.get("location"), e.get("header")) if v)
    value = e.get("value", e.get("quote"))
    row_info = ""
    if "rows" in e:
        rows = e["rows"]
        detail = "、".join(str(i) for i in rows[:50]) + ("…" if len(rows) > 50 else "")
        row_info = f"<small>命中 {len(rows)} 行 · 行号 {detail} · 缺失 {len(e.get('missing', []))} 行</small>"
    excerpt = h(str(value)[:700]) + ("…" if len(str(value)) > 700 else "") if value is not None else ""
    prior = f"<small>修订前的原文</small>{_ev(e['replaced'], docs)}" if e.get("replaced") else ""
    return (
        f'<div class="evidence"><b>{h(name)}</b><small>{h(address)}</small>{excerpt}{row_info}{prior}</div>'
    )


def trace(s, resolved):
    tags = resolved["trace"]
    facts = resolved["facts"]
    anchor = {token: f"el-{i + 1}" for i, token in enumerate(tags)}
    counts = Counter(v["status"] for v in tags.values())
    where = (
        "可在浏览器中查找 PPT 备注中的要素代号。"
        if "pptx" in (s.get("deliveryPlan") or {}).get("formats", ["pptx"])
        else "可按要素代号、名称或原文位置查找对应的依据。"
    )
    intro = (
        f"<p>{len(resolved['pages'])} 页　·　{len(tags)} 个要素　·　可查原文 {counts['linked']} 项　·　待核 {counts['pending']} 项</p>"
        f"<p>按页查看每个要素。点击输入或计算项可反查影响。{where}</p>"
    )

    if s.get("presentation"):
        from .publication import receipt

        rc = receipt(s, facts)
        ref = rc["style"].get("sha") or "组件主题"
        intro += f"<p>{h(rc['name'])}　·　{h(rc['style']['name'])}　·　交付定义 v{h(rc['version'])}　·　业务结果摘要 {h(rc['factsHash'][:16])}</p>"
        intro += f"<p>样式来源　{h(ref)}。参考样式仅影响呈现，业务依据列在各要素下方。</p>"

    def step(key, i):
        row = facts[key]
        value = display(row["value"]) + (row.get("unit", "") if row.get("value") is not None else "")
        citations = "".join(_ev(e, s["docs"]) for e in row.get("evidence", []))
        if proof := row.get("catalog"):
            details = [proof["subject"], proof["lock"]["id"], proof["lock"]["version"]]
            if proof["action"] == "read":
                details.extend(proof[k] for k in ("basis", "edition", "location", "assertion"))
                if proof.get("variant"):
                    details.append("匹配配置 " + proof["variant"][:16])
                for check in proof.get("checks", []):
                    details.append(f"{check['address']} {check['header']}={check['value']}")
                    if "minimum" in check:
                        details.append(f"同系列版本下限 {check['minimum']}（含） · 原文 {check['quote']}")
            citations += '<div class="evidence">共享目录 · ' + h(" · ".join(details)) + "</div>"
        return (
            f'<div class="path"><a href="#field-{h(key)}">{i:02}　{h(row["label"])}　{h(value)}</a>'
            f"<p>{h(row.get('logic') or '')}</p>{citations}</div>"
        )

    parts = []
    for p in resolved["pages"]:
        entries = []
        static = []
        for item in p["items"]:
            t = tags[item["token"]]
            c = t["status"]
            if c == "template":
                static.append((t["id"], t["label"], t["value"] or "图形", t["origin"].get("ref", "模板")))
                continue
            path = "".join(step(k, i) for i, k in enumerate(t["path"], 1))
            changed = t["origin"].get("type") in ("manual", "model")
            origin = t["origin"]
            note = (
                (
                    f'<div class="warning">{h(origin.get("by", ""))} · {h(origin.get("reason", ""))}'
                    f"<p>原表述　{h(origin.get('prior', ''))}</p></div>"
                )
                if changed
                else ""
            )
            links = "".join(
                f'<a href="#{anchor[x]}">{h(tags[x]["label"])}</a>'
                for x in t["endpoints"]
                if tags[x]["status"] != "template"
            )
            entries.append(
                f'<article id="{anchor[t["id"]]}"><em>{h(t["id"])}</em><b class="tag {c}">{TRACE[c]}</b>'
                f'<h3>{h(t["label"])}</h3><p class="result">{h(t["value"] or "图形或连线")}</p>'
                f"<code>{h(t['expression'])}</code>{note}<nav>{links}</nav>{path}</article>"
            )
        if static:
            entries += ["<h3>版式与固定说明</h3>", table(["代号", "名称", "内容", "模板版本"], static)]
        parts.append((f"P{p['number']:02}　{p['title']}", "".join(entries)))
    reverse = []
    for key, row in facts.items():
        linked = [t for t in tags.values() if key in t["path"]]
        if linked:
            nav = "".join(f'<a href="#{anchor[t["id"]]}">P{t["page"]} · {h(t["label"])}</a>' for t in linked)
            reverse.append(
                f'<article id="field-{h(key)}"><h3>{h(row["label"])} · {len(linked)} 处引用</h3>'
                f"<p>{h(row.get('logic', ''))}</p><nav>{nav}</nav></article>"
            )
    parts.append(("反查影响", "".join(reverse) or "<p>目前没有字段被引用。</p>"))
    return _book(s, "交付血缘", intro, parts)


def knowledge(s, visible):
    lib = visible["knowledge"]
    docs = visible["docs"]
    entries = lib["entries"]
    index = lib["index"]
    labels = {"shared": "共享实例目录", "interviews": "专家访谈", "functions": "已选规则定义", "orphan": "尚未关联原件"}
    sources = {k: list(v) for k, v in index.items()}
    seen = {k for ids in index.values() for k in ids}
    if any(k not in seen for k in entries):
        sources["orphan"] = [k for k in entries if k not in seen]
    parts = []
    for ref, ids in sources.items():
        name = docs.get(ref, {}).get("name") or labels.get(ref, ref)
        rows = [f"<small>{h(ref)}　·　{len(ids)} 条关联记录</small>"]
        for key in ids:
            item = entries[key]
            status = item.get("basis", "")
            obj = item.get("object")
            subject = visible["graph"]["objects"].get(obj) or visible["agent"]["decisions"].get(obj, {})
            label = subject.get("label", obj or "")
            yes = "".join(_ev(v, docs) for v in item.get("evidence", []))
            no = "".join(_ev(v, docs) for v in item.get("counterevidence", []))
            rows.append(
                f'<article><em>{h(label)}</em><b class="tag">{h(BASIS.get(status, status))}</b>'
                f'<h3>{h(item["title"])}</h3><p class="result">{h(item.get("answer", ""))}</p>'
                f"<p>{h(item.get('limits', ''))}</p>{yes}"
                + ("<b>反向证据</b>" + no if no else "")
                + "</article>"
            )
        parts.append((name, "".join(rows)))
    intro = (
        f"<p>共 {len(entries)} 条去重记录。按文档分组，同一条记录可以有多个依据。</p>"
        '<div class="warning">包含当前身份获准查看的学习记录。观察、未决问题和访谈草稿需要分别核实。请勿随交付稿分发。</div>'
    )
    return _book(s, "知识总览", intro, parts)
