"""Import and export the independent reviewer workbook."""

from ..ontology import require
from ..workspace import model
from ..workspace.store import encode
from . import business, rubric


def _facts(p):
    return {k: v["label"] for k, v in model.facts(p).items() if v.get("kind") not in ("input", "note")}


def probe_from_sheet(p, source):
    """Translate reviewer-authored XLSX labels into native engine cases."""
    graph, agent = model.reference_views(p)

    def lookup(mapping, value):
        hits = [key for key, label in mapping.items() if label == value or key == value]
        require(len(hits) == 1, "请在用例中核对名称「" + str(value) + "」，有重名时可用代号")
        return hits[0]

    objs = {k: v.get("label", k) for k, v in graph["objects"].items()}
    qs = {k: v["question"] for k, v in agent["questions"].items()}
    fields = {k: v["label"] for k, v in p["fields"].items()}
    results = _facts(p)
    from .validation import describe

    given, answers = describe(p)
    if answers:
        fields = {k: v["label"] for k, v in given.items()}
        results = {k: v["label"] for k, v in answers.items()}
    rows = source["tables"]
    cases = []
    for sheet, table in rows.items():
        # Existing assessment workbooks keep their original sheet names.
        if sheet not in ("定义", "决策依赖", "关系", "业务问题", "行为回放", "业务验收"):
            continue
        require(table and len(table[0]) == len(set(table[0])), "请核对能力表的列名")
        for cells in table[1:]:
            if not any(x is not None for x in cells):
                continue
            r = dict(zip(table[0], cells))
            if sheet == "业务验收":
                axis = {name: code for code, name in business.AXES.items()}.get(r.get("维度"), r.get("维度"))
                field = r.get("事实代号")
                row = {"kind": "business", "label": r.get("用例"), "axis": axis, "op": r.get("核对方式"),
                       "path": (business.decode(field) if isinstance(field, str) and field.lstrip().startswith("[")
                                else ["facts", field])}
                if r.get("对照代号") is not None:
                    require(r.get("预期 JSON") is None, "对照代号与预期 JSON 请只填写一项")
                    ref = r["对照代号"]
                    row["other"] = (business.decode(ref) if isinstance(ref, str) and ref.lstrip().startswith("[")
                                    else ["delivery" if axis == "consistency" else "facts", ref])
                else:
                    raw = r.get("预期 JSON")
                    require(raw is not None, "请明确填写预期，空值填 null")
                    row["terms" if row["op"] == "sum" else "expected"] = business.decode(raw) if isinstance(raw, str) else raw
                cases.append(row)
                continue
            # Accept the SDK v1 column name in previously exported workbooks.
            ref = r.get("决策事项", r.get("对象或决策", r.get("对象")))
            case = {"critical": True, "label": r["用例"], "object": lookup(objs, ref)}
            if sheet == "定义":
                case["kind"] = "object"
                if r.get("属性"):
                    props = graph["objects"][case["object"]]["properties"]
                    case.update(
                        kind="field",
                        field=lookup({k: v.get("label", k) for k, v in props.items()}, r["属性"]),
                    )
                    if r.get("单位"):
                        case["unit"] = r["单位"]
            if sheet in ("决策依赖", "关系"):
                require(r["用途"] in ("输入", "输出"), "依赖用途请填输入或输出")
                case.update(
                    kind="link",
                    start=case["object"],
                    end=lookup(objs, r.get("关联对象或决策", r.get("关联对象"))),
                    role="input" if r["用途"] == "输入" else "output",
                )
            if sheet == "业务问题":
                case.update(kind="question", question=lookup(qs, r["问题"]))
            if sheet == "行为回放":

                def parse(v):
                    return None if v in ("空值", "待核") else v

                inputs = {
                    lookup(fields, key): parse(value)
                    for key, value in r.items()
                    if key not in ("对象", "决策事项", "用例", "结果项", "期望", "预期状态码") and value is not None
                }
                require(r.get("期望") is not None, "缺失期望请显式填入待核")
                case.update(
                    kind="behavior",
                    result=lookup(results, r["结果项"]),
                    input=inputs,
                    expected=parse(r["期望"]),
                    **({"expectedStatus": r["预期状态码"]} if r.get("预期状态码") else {}),
                )
            cases.append(case)
    return rubric.parse_probes(encode(cases))


def probe_template(p):
    from io import BytesIO

    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill
    from openpyxl.utils import get_column_letter

    from .validation import describe

    given, answers = describe(p)
    inputs = given if answers else p["fields"]
    result_fields = answers or {k: {"label": v} for k, v in _facts(p).items()}
    labels = [f["label"] for f in inputs.values()]
    headers = [k if labels.count(v["label"]) > 1 else v["label"] for k, v in inputs.items()]
    book = Workbook()
    book.remove(book.active)
    for name, header in [
        ("定义", ["用例", "对象", "属性", "单位"]),
        ("决策依赖", ["用例", "决策事项", "用途", "关联对象或决策"]),
        ("业务问题", ["用例", "对象或决策", "问题"]),
        ("行为回放", ["用例", "决策事项", "结果项", "期望", *headers, "预期状态码"]),
        ("业务验收", ["用例", "维度", "事实代号", "核对方式", "预期 JSON", "对照代号"]),
        ("填写说明", ["内容", "名称", "代号"]),
    ]:
        sheet = book.create_sheet(name)
        sheet.append(header)
        sheet.freeze_panes = "B2"
        for i, c in enumerate(sheet[1], 1):
            c.data_type = "s"
            c.fill = PatternFill("solid", fgColor="204F9C")
            c.font = Font(bold=True, color="FFFFFF")
            sheet.column_dimensions[get_column_letter(i)].width = 34 if i < 4 else 20
    for code, title in business.AXES.items():
        sheet.append(["业务验收", title, " / ".join(business.OPS[code])])
    sheet.append(["业务验收", "数值直接填，文字加英文双引号，未知填 null，备选用 JSON 数组。", "交付一致须填成品要素代号"])
    sheet.append(["决策依赖", "决策事项为起点，用途填输入或输出"])
    sheet.append(["回放", "为每个决策提供一组只改一个输入的对照"])
    sheet.append(["回放", "无关留空，刻意缺失填空值，期望未知填待核"])
    if answers:
        sheet.append(
            ["规则回放", "判断状态填写有依据、有条件、待补证或不适用。只填写当前决策可读取的业务输入。"]
        )
    graph, agent = model.definition_views(p)
    for tag, values in (
        ("对象", graph["objects"]),
        ("决策事项", agent["decisions"]),
        ("问题", agent["questions"]),
        ("结果", result_fields),
    ):
        for key, value in values.items():
            sheet.append([tag, value.get("label") or value.get("question"), key])
            for c in sheet[sheet.max_row]:
                c.data_type = "s"
    raw = BytesIO()
    book.save(raw)
    return raw.getvalue()
