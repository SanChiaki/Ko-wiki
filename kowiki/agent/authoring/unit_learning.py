"""Learn and replay proposed PPT delivery units on visible, historical examples only."""

from __future__ import annotations

from collections import Counter
from functools import lru_cache

from ...ontology import require
from ..artifacts import fidelity, unit_review, units

SCHEMA = """{"name":"单元名称","purpose":"读者要核实什么","repeat":"何时另做一个，何时只改内容","parts":[{"name":"区域名称","kind":"diagram/table/text/chart/image/other","box":[左,上,宽,高],"show":"专家能读懂的呈现要求","anchors":["必须可见的短标题原文，非固定项留空"],"columns":["按顺序的表头，非表留空"],"subjects":["第一列中稳定的项目类别，非表留空"]}],"ties":["哪些结果要在不同区域同步变化"],"reject":["能在成品中发现的缺陷"]}"""

INSTRUCTION = (
    "ties 和 reject 分别最多 16 条，合并同类项并保留例外。"
    """从同组实际成品归纳一张可修改的交付说明。不要仅据标题归纳。位置以左上角为原点，单位为百分数。text 是横坐标、纵坐标和片段。drawing 是左、上、宽、高、颜色和种类。理解由矢量图形和散文字构成的表格，避免将空间接近误当作真实物理连接。每个部分只写一大块，同组并排的可编辑示意图列出各图标题。图形、图片、原生图表分别叫 diagram、image、chart。表头和行名只写原件逐字可见的稳定名称，不能将具体型号、样例数量、页码、客户或历史答案变成验收要求。别名用 / 分隔。有疑问的部分只写在 show 里，勿发明标题。以最少结构保留专家可修改的意图。输出 """
    + SCHEMA
)


def illustrations(session, keys):
    """Preserve the spatial distribution of non-text marks without embedding media."""

    @lru_cache(maxsize=2)
    def slides(ref):
        return fidelity.extract(session.source.blob(ref)[1])

    result = {}
    for key in keys:
        ref, sep, number = key.rpartition("/slide:")
        require(
            key in session.examples and sep and number.isdigit() and int(number) > 0,
            "只能读取可见的历史样例",
        )
        page = slides(ref)[int(number) - 1]
        result[key] = page
    return result


def sample_group(session, keys):
    """Bound the optional drawing context. Never fill gaps with withheld pages."""
    if len(keys) < 2:
        return {}
    sample = [keys[round(i * (len(keys) - 1) / 11)] for i in range(12)] if len(keys) > 12 else keys
    try:
        return illustrations(session, sample)
    except (ValueError, LookupError, OSError):
        # Older or oversized decks may be usable solely via the text extractor.
        return {}


def sketches(pages):
    from .session import encode

    result = {}
    for key, page in pages.items():
        items = page["items"]
        result[key] = {
            "text": [
                [round(x["box"][0] * 100), round(x["box"][1] * 100), x["text"][:160]]
                for x in items
                if x["text"] and x["kind"] != "table"
            ][:180],
            "tables": [
                {"box": [round(v * 100, 1) for v in x["box"]], "rows": x["text"][:1200]}
                for x in items
                if x["kind"] == "table"
            ][:4],
            "drawing": [
                [*[round(v * 100, 1) for v in x["box"]], x["color"], x["kind"]]
                for x in items
                if not x["text"] and x["kind"] != "text"
            ][:180],
        }
        if len(encode(result).encode()) > 120000:
            del result[key]
            break
    return result


def _scattered(page, part):
    """Labels inside one drawing can be dispersed along two axes, unlike parallel panel headings."""
    words = unit_review.observe(page, part)["items"]
    points = []
    for label in part["anchors"]:
        hits = [
            unit_review._center(item)
            for item in words
            if units.normalize(label) == units.normalize(item["text"])
        ]
        if len(hits) != 1:
            return False
        points.append(hits[0])
    return all(max(axis) - min(axis) > 0.06 for axis in zip(*points))


def propose(raw, pages):
    """Interpret *new* model suggestions only. Never infer a weaker rule from the file under test."""
    spec = units.unit(raw)
    annotations = []
    for part in spec["parts"]:
        if part["kind"] != "diagram" or "singleDiagram" in part or len(part["anchors"]) < 3:
            continue
        if len(pages) >= 2 and all(_scattered(page, part) for page in pages.values()):
            part["singleDiagram"] = True
            annotations.append(
                part["name"] + "的标注在图内分散出现。暂按同一张图内的标注核对，请确认是否需要拆成独立分图。"
            )
    return {**calibrate(spec, pages), "interpretation": annotations}


def calibrate(proposal, pages):
    """Match every proposal back to its examples. Keep disagreements for humans, never silently approve them."""
    spec = units.unit(proposal)
    summary = []
    for part in spec["parts"]:
        support = {}
        alternatives = Counter()
        for key, page in pages.items():
            seen = unit_review.observe(page, part)
            for label, match in unit_review.inspect_part(seen, part):
                record = support.setdefault(label, {"label": label, "support": 0, "exceptions": []})
                if match:
                    record["support"] += 1
                else:
                    record["exceptions"].append(key)
            if part["kind"] == "table":
                for table in seen["tables"]:
                    if len(table) > 1:
                        data = table[1:] if part["columns"] else table
                        alternatives.update({r[0].strip()[:48] for r in data if r and r[0].strip()})
        summary.append(
            {
                "name": part["name"],
                "checks": list(support.values()),
                "observed": [
                    {"label": k, "count": n}
                    for k, n in sorted(alternatives.items(), key=lambda it: (-it[1], it[0]))[:24]
                ],
            }
        )
    rows = [unit_review.page_checks(v, spec) for v in pages.values()]
    return {
        "unit": spec,
        "examples": list(pages),
        "support": summary,
        "matched": sum(not r["missing"] for r in rows),
    }


def study(session, keys, tag):
    """Standalone learning for an existing project, without rebuilding its ontology."""
    require(
        2 <= len(keys) <= 40 and len(set(keys)) == len(keys),
        "请选取 2 至 40 页不重复的同类历史样例",
    )
    pages = illustrations(session, keys)
    result = session.call(tag, INSTRUCTION, {"pages": sketches(pages)}, check=units.unit)
    return propose(result, pages)


def _common(pages):
    """Show the model where recurring exact captions actually live."""
    found = {}
    for index, page in enumerate(pages.values()):
        for item in page["items"]:
            text = item["text"].strip()
            if item["kind"] not in ("shape", "text") or not 2 <= len(text) <= 22:
                continue
            point = [round(c * 100, 1) for c in unit_review._center(item)]
            found.setdefault(text, {})[index] = point
    return {
        k: list(points.values())[:4] for k, points in list(found.items())[:400] if len(points) == len(pages)
    }


def revise(session, candidate, tag):
    """Retry on observable counterexamples. Only the reviewer can adopt the result."""
    pages = illustrations(session, candidate["examples"])
    before = calibrate(candidate["unit"], pages)
    if before["matched"] == len(pages):
        return before
    guide = (
        """阅读初稿与历史样例的实测差异，提出修订。必须保留同类样例共同的结构和分项，不能为了通过而删项或扩大到整页。
anchors 按区域内完整短标题逐字核对，图中的每个标题代表一幅独立的图，从左到右或从上到下。把图的标题包在区域内。变动的标题只写在 show 里。
表格 anchors 留空。columns 只列实际表头。subjects 保留每个稳定项目，照抄首列名称，允许用斜杠注明等价写法，包括多提取的重复字、字母脚注和常见简写。不得把不等价的项目合并。
按跨页共同内容与条件内容分开。common 是每页都出现过的短句和实际中心点，尽量选其中真正的标题或区标。每个样例应能按共同结构检查。必要部分至少包括真实的对照内容和能区分本类的标识，禁止退化为仅检查页脚或标题。没有首行表头的清单和图示中散落的引线、端点、图注都不是有表头的表，不能强加表头，按图或文字区域核对。
只在部分页面出现的特殊区域，在该 part 增加 "conditional":true，show 写明出现的条件，交给人核实。不得把共同要求标为可选。按栏目稳定而表头存在简写或等价词时，用斜杠并列各写法。凡无法在成品逐字核对的含义用 show 表达。不要自造标题。
unit 中不得引用具体页号、样本编号或历史结论，不要要求照抄或猜测示例答案。每个 show 不超过 120 字。仅在 review 列出原文位置、仍需确认的条件和修订原因，至多 6 条。
ties 和 reject 分别最多 16 条，合并同类项并保留例外。
返回一个 JSON 对象，含 unit（完整修订后的说明）和 review（中文短句数组）。unit 的结构为 """
        + SCHEMA
    )

    def check(obj):
        units.unit(obj["unit"])
        notes = obj["review"]
        require(
            isinstance(notes, list)
            and len(notes) <= 20
            and all(isinstance(v, str) and 0 < len(v) <= 500 for v in notes),
            "请说明调整理由和待确认内容",
        )

    result = session.call(
        tag,
        guide,
        {"draft": before, "pages": sketches(pages), "common": _common(pages)},
        check=check,
    )
    return {
        **propose(result["unit"], pages),
        "review": result["review"],
        "original": before["unit"],
        "previousMatched": before["matched"],
    }
