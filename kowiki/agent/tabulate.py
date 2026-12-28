"""A model-selected, one-row-per-identity XLSX execution path.

A draft describes columns instead of supplying answers by position. Each run reads
the selected table; frozen trials and model proposals use the same row algebra.
The authoring system, business evaluator and their examples are not dependencies.
"""

from __future__ import annotations

import re
import unicodedata
from copy import deepcopy
from dataclasses import dataclass

from openpyxl.utils import get_column_letter

from ..ontology import require
from ..sources import fingerprint
from . import algebra, row_plan
from .artifacts import scene, worksheet
from .definition import encode
from .instances import _key

MAX_ROWS = 250
MAX_CELLS = 8000
BINDING = re.compile(r"\{\{([^{}]+)\}\}")

# Only a known, unmixed query or completion can preserve an adopted worksheet.
# Editing and recalculating have their own (stricter) schema checks.
_FIELDS = {
    "record": {"items", "nextEffort"},
    "instances": {"plan"},
    "inspect": {"worksheet", "offset", "groups", "group", "instance", "properties", "record", "page", "nextEffort"},
    "explore": {"action", "name", "offset", "ext", "state", "folder", "query", "ref", "refs",
                "start", "column", "index"},
    "finish": {"summary", "incomplete", "message"},
}


def valid_request(msg):
    tool = msg["tool"]
    if "remaining" in msg and not isinstance(msg["remaining"], str):
        return False
    if tool in ("derive", "draft", "edit"):
        return True
    if tool == "inspect" and "record" in msg and ("column" in msg or "start" in msg):
        return msg.keys() <= {"tool", "record", "offset", "column", "start", "focus", "remaining", "nextEffort"}
    if tool not in _FIELDS or not msg.keys() <= _FIELDS[tool] | {"tool", "focus", "remaining"}:
        return False
    if tool == "explore":
        return msg.get("action", "list") in ("list", "folders", "find", "open", "figures", "visual")
    return tool != "finish" or type(msg.get("incomplete", False)) is bool


def revision(event):
    """Classify a validated request or its persisted step, fail closed on unknown tools."""
    if event.get("invalidRequest"):
        return "derive"
    tool = event["tool"]
    if tool in ("edit", "draft"):
        return "draft"
    if tool in ("finish", "inspect") or (tool == "explore" and event.get("action") != "open"):
        return None
    return "derive"


SOURCE = """
本次生成一张逐行 Excel 清单。按顺序调用取证、derive、draft、finish 工具。模型决定本次规则和表述，工具按同一主键批量取数、执行、写表和回读。切勿逐个填写数值、抄写整张表或绘制页面。
先 {"tool":"record","items":[{"id":"raw","label":"核对原行","sql":"SELECT * FROM T1 LIMIT 20"}]}。job.instanceRequirement 存在且无 population 时还要调用 instances，instances 的 plan.key 是物理列字母（如 A），plan.unmapped 要用一段非空文字说明未绑定属性和原因。只有取证用 record，逐行数量、分类和依据一律用下面两个工具。
第一步。核对输入表号和标识列，derive.key 用表头文字。只核算数值、类别等核心结果。可多选的条件标签留给 draft 的 flags，逐行说明留给 draft 的 explain。
""".strip()

TRIAL = """
当前版本提供可复算的逐行试算。使用 {"tool":"derive","table":"T1","key":"标识表头","use":"trial"}，复用当前试算的全部已覆盖列，保留待核限制。
""".strip()
PROPOSE = """
根据本次任务，提出统一适用的逐行表达式。格式为 {"tool":"derive","table":"T1","key":"标识表头","steps":[{"name":"小计","expr":["*","$单价","$数量"]}],"outputs":["小计"]}。先确定业务关系，每个量只定义一次，计算与分类共用中间量。outputs 按需求列出 steps 的核心结果名（数值与分类），不含主键和补充文字列。规范数字串读为数字，空格读为 null。可以先用中间量把长的嵌套 if 拆开。直接引用写 "$列名"，不要写成 ["$列名"]。
表达式用 "$原表头" 或 "$前序名称" 引用，允许 0、1、true、false、null、短类别词。二元 + - * min max = != < <= > >=，一元 isNull、not，and/or 多参数。分支用 ["if",["isNull","$数量"],null,["max",0,"$小计"]]。空值参与运算仍为空，用 isNull 判断。禁止代码、逐行列举和复制答案。
""".strip()
DRAFT = """
第二步。已试算，不要重录。核对适用性和结果，用 draft 选择列与说明。参数示例仅演示语法。
{"tool":"draft","sheet":{"title":"计价单","rename":{"含税小计":"金额"},"flags":[{"name":"缺项","by":"分类","show":{"已结":false,"待定":true,"暂计":true},"fields":{"附件":"缺失","单价":null},"none":"无"}],"explain":{"name":"依据","notes":[{"when":{"分类":"待定"},"text":"待补件后核定"}]}}}
原标识和 outputs 自动落表。rename 只改列头。遵守 requiredColumns 的顺序。禁止手填结果、传 pages 或计算式。没有要求的列不要加。
多选标签用 flags，每个标签列只写一项。fields 的键是要列出的原输入字段名，值是该字段应命中的实际原值，多项独立匹配，用顿号连接。例 {"附件":"缺失"} 表示当附件列取值为缺失时填入附件，不是 {"附件":"附件"}。没有命中填 none。
有分类结果时用 by 指定那一列，show 将每种结果类别分别映射到布尔值。需要逐项列出的类别填 true，不会影响本项结论的类别填 false，不确定时审慎核实。对所有结果类别分别判断，不能漏掉仍有前提的类别。无分类结果时省略 by 与 show。
逐行依据用 explain，只需 name 和 notes。工具自动组合本行原值及所有结果。notes 仅写简短定性理由、限制和前提，不重复已列原值、公式或数字。when 列出同时成立的条件，数组表示任选。按顺序取首条匹配，具体条件写在通用条件前。暂估必须说明假设什么会成立，只说明现状尚未核实不算前提。按需用 {{列名}} 引用本行内容。可用 inputs 选取输入字段，默认全部。
收到实际工作表回读后检查。改说明重新 draft，改推导先重新 derive。禁止人工确认或发布。
""".strip()
FINISH = """
第三步。按回读结果核对要求。改文字重新 draft，改推导先重新 derive。完成后 {"tool":"finish","summary":"worksheet"} 使用本次回读的交付摘要，不另报逐行数值。如未完成，用 {"tool":"finish","message":"说明缺口","incomplete":true}。试算与复核不授予审批权，不为补覆盖率虚构额外判断。
""".strip()
OBSERVED = """
本版有一项与历史成品逐行对过的列名引用候选。检查 observed 的字段、类别和本次试算是否适合任务。若任务要求列出这些条件名，请直接选用。
{"tool":"draft","sheet":{"title":"交接清单","rename":{"审核分类":"类别"},"flags":[{"name":"需补事项","use":"observed","none":"无"}],"explain":{"name":"依据"}}}
主键和计算列自动写入，按 requiredColumns 选择列名。rename 只改表头。flags 选用 observed 后，工具按本次输入和结果同时生成命中项与依据。明确前提只代表试算，不代表补证完成。explain 只需 name，不要另写说明、条件或数字。无关的列请省略。其他独立标签可按 fields 另行定义。
""".strip()


def guide(trial):
    if not trial:
        return {"mode": "rows", "next": "核实输入，按本次任务提出逐行推导"}
    return {
        "mode": "rows",
        "trial": {
            "key": trial["key"],
            "inputs": list(trial["inputs"]),
            "outputs": [item["name"] for item in trial["outputs"]],
            "version": trial["version"],
            "untested": trial["untested"],
            "scope": "仅本次试算。保留待核问题，未证明在新数据中适用，需人工复核。",
        },
    }


def _identity(v):
    require(_key(v) and (algebra.numeric(v) or type(v) is str and v == v.strip() and len(v) <= 120),
            "标识须为无前后空格的短文本或可精确保存的数字")
    return scene.display(v)


def _proposal(msg, headers):
    steps, outputs = msg.get("steps"), msg.get("outputs")
    require(isinstance(steps, list) and isinstance(outputs, list) and 0 < len(outputs) <= 16
            and all(algebra.plain(k) and k not in headers for k in outputs) and len(set(outputs)) == len(outputs),
            "请提供 steps 和不重复的核心结果列名 outputs，不能重写原列")
    require(len(outputs) <= len(steps) <= len(outputs) + 16
            and all(type(s) is dict and "expr" in s and algebra.plain(s.get("name")) for s in steps),
            "每个结果都要定义，最多另设 16 个中间量")
    vocab = set()
    for step in steps:
        try:
            vocab.update(row_plan.literals(step["expr"]))
        except ValueError as e:
            raise ValueError(f"请核对「{step['name']}」。{e}") from e
    return steps, outputs, vocab


def _typed(values):
    numbers = {k for k in values[0] if all(r[k] is None or algebra.as_number(r[k]) is not None for r in values)}
    return [{k: algebra.as_number(v) if k in numbers else v for k, v in r.items()} for r in values]


@dataclass
class Calculation:
    source: dict
    headers: list
    outputs: list
    rows: list
    result: list
    policy: dict
    dependencies: list
    core_digest: str
    annotations: list

    def classes(self):
        classes = {}
        for key in self.outputs:
            values = list(dict.fromkeys(row[key] for row in self.result))
            if 1 <= len(values) <= 24 and all(type(v) is str and algebra.plain(v) for v in values):
                classes[key] = values
        return classes

    def preview(self):
        rows = [{**row, **out} for row, out in zip(self.rows, self.result)]
        categories = {}
        for k in [*self.headers[1:], *self.outputs]:
            vals = list(dict.fromkeys(r[k] for r in rows))
            if len(vals) <= 16 and all(v is None or isinstance(v, str) and len(v) <= 42 for v in vals):
                categories[k] = vals
        preview = {
            "categories": categories, "outputClasses": self.classes(),
            "table": self.source["table"], "key": self.source["key"], "outputs": self.outputs,
            "total": len(rows), "rows": rows[:12], "partial": len(rows) > 12,
            "digest": fingerprint(rows), "coreDigest": self.core_digest,
            "next": "核对结果。调用 draft.sheet，补充列只写规则，无需逐行填写。",
        }
        if self.annotations:
            rule = self.policy["plan"]["mentions"]
            preview["observed"] = {
                "by": rule["by"], "active": rule["active"], "fields": list(rule["triggers"]),
                "reference": "在历史成品同一位置观察到这些输入列名。仅供选择，含义和适用性待核。",
                "historicalRows": rule["rows"], "markedRows": rule["marked"],
                "annotations": self.annotations[:12],
            }
        return preview


def _annotation(trial, row, result, dependencies):
    rule = trial["mentions"]
    if result[rule["by"]] not in rule["active"] + rule["inactive"]:
        return {"fields": [], "note": "未覆盖的新类别，须核对引用范围", "unresolved": True}
    flagged = row_plan.mentions(rule, row, result)
    if not flagged and result[rule["by"]] not in rule["active"]:
        return {"fields": [], "note": ""}
    if not flagged:
        return {"fields": [], "note": "分类与列名引用不一致，须核对新组合", "unresolved": True}
    # A missing text label cannot exempt a populated estimate. With mixed
    # quantities, the known ones may skip the joint check only if none of
    # their actual inputs would change under the stated assumptions.
    numbers = [v["name"] for v in trial["outputs"] if v["type"] == "number"]
    unknown = [k for k in numbers if result[k] is None]
    changed = set(flagged)
    for k in flagged:
        changed.update(rule["assumptions"].get(k, {}).get("fill", {}))
    affected = any(result[k] is not None and changed.intersection(dependencies[k]) for k in numbers)
    if unknown and not affected:
        return {"fields": flagged,
                "note": "、".join(flagged) + "待补，" + "、".join(unknown) + "暂不确定，补齐后重新核算"}
    assumptions = {k: rule["assumptions"][k] for k in flagged if k in rule["assumptions"]}
    if len(assumptions) != len(flagged) or not row_plan.reproduces(trial, rule, row, result, assumptions):
        return {"fields": flagged, "note": "未得到能共同复现本行数值的前提，须人工核对", "unresolved": True}
    examples = []
    for name, item in assumptions.items():
        examples.append(name + "为“" + item["value"] + "”")
        for target, source in item["fill"].items():
            examples.append(target + "按" + source + " " + scene.display(row[source]) + " 计")
    return {"fields": flagged, "note": "若" + "，".join(examples) + "，则可复算得本行数值。前提尚未核实，变化后须重算"}


def derive(ledger, msg, trial):
    table, key = msg.get("table"), msg.get("key")
    require(isinstance(table, str) and table in ledger.inputs.tables, "选择已打开的实际表号")
    header, *body = ledger.inputs.tables[table]
    require(1 <= len(body) <= MAX_ROWS and 2 <= len(header) <= 64 and len(header) * len(body) <= MAX_CELLS,
            "本次逐行工作表支持 1 至 250 行、2 至 64 列、最多八千格，请缩小范围")
    require(all(algebra.plain(k) for k in header) and len(set(header)) == len(header),
            "请核对原表，所有列都须有不重复的短表头")
    require(key in header, "key 填原标识表头文字，不是列字母")
    require(all(len(row) == len(header) for row in body), "原始表行宽不一致，请核对空列")
    require(len(encode(msg).encode()) <= 32000, "请精简逐行规则")
    key_col = get_column_letter(header.index(key) + 1)
    if ledger.instances:
        require(ledger.instances["table"] == table and ledger.instances["column"] == key_col,
                "逐行标识必须与本次实例索引的主表和主键列一致")
    common = {"tool", "table", "key", "remaining", "focus"}
    if trial:
        require(msg.keys() <= common | {"use"} and msg.get("use") == "trial",
                '绑定试算必须用 use:"trial"，不能另写 steps 或替换结果')
        require(key == trial["key"] and set(trial["inputs"]) <= set(header), "当前主键或列与试算范围不一致")
        inputs = list(trial["inputs"])
        outputs = [s["name"] for s in trial["outputs"]]
        policy = {"kind": "trial", "plan": trial}
    else:
        require(msg.keys() <= common | {"steps", "outputs"}, "本版无绑定试算，请只用 steps、outputs 提供推导")
        inputs = [k for k in header if k != key]
        steps, outputs, vocab = _proposal(msg, header)
        policy = {"kind": "proposal", "steps": steps, "outputs": outputs}
    fields = [key, *inputs]
    require(not set(outputs).intersection(header), "结果列与本次输入重名，请检查是否误用了成品或已有答案")
    loc = {k: header.index(k) for k in fields}
    source = {"table": table, "key": key, "columns": {k: get_column_letter(i + 1) for k, i in loc.items()}}
    rows, ids, seen = [], [], set()
    for i, raw in enumerate(body, 2):
        try:
            identity = raw[loc[key]]
            ident = _identity(identity)
            require(ident not in seen, "逐行标识重复，请先澄清多行关系")
            seen.add(ident)
            ids.append(identity)
            values = {k: raw[loc[k]] for k in inputs}
            for k, v in values.items():
                require(v is None or algebra.numeric(v) or type(v) is bool
                        or type(v) is str and len(v) <= 256 and _key(v), "请检查「" + k + "」的取值或错误标记")
            rows.append(row_plan.normalize(trial["inputs"], values) if trial else values)
        except ValueError as e:
            raise ValueError(f"{table} 第 {i} 行，{e}") from e
    if not trial:
        rows = _typed(rows)
    result, dependencies = [], []
    for i, row in enumerate(rows, 2):
        try:
            used = {}
            values = (row_plan.calculate(trial, row, dependencies=used) if trial
                      else algebra.exact(steps, row, outputs, vocab, dependencies=used))
            result.append(values)
            dependencies.append(used)
        except (ValueError, ArithmeticError) as e:
            raise ValueError(f"{table} 第 {i} 行试算失败，{e}") from e
    require(all(len({algebra.kind(algebra.convert(r[k])) for r in result if r[k] is not None}) <= 1 for k in outputs),
            "同一结果列存在不同类型，请统一数值、条件和空值的处理")
    core_digest = fingerprint([[key, *outputs], [[v, *r.values()] for v, r in zip(ids, result, strict=True)]])
    annotations = []
    if trial and "mentions" in trial:
        annotations = [_annotation(trial, raw, out, deps) for raw, out, deps in zip(rows, result, dependencies, strict=True)]
    calc = Calculation(source, fields, outputs, [{key: v, **r} for v, r in zip(ids, rows)],
                       result, policy, dependencies, core_digest, annotations)
    require(len(encode(calc.preview()).encode()) <= 72000, "试算预览太大，请缩小输入")
    return calc


def _matches(value, expected):
    choices = expected if type(expected) is list else [expected]
    require(0 < len(choices) <= 32 and all(v is None or type(v) in (str, bool) or algebra.numeric(v)
                                         for v in choices), "条件只接受单值或非空枚举")
    return any(algebra.convert(value) == algebra.convert(v)
               and algebra.kind(algebra.convert(value)) == algebra.kind(algebra.convert(v)) for v in choices)


def _select(mapping, env):
    require(type(mapping) is dict, "when 应是由列名和取值组成的对象")
    unknown = mapping.keys() - env.keys()
    require(not unknown, "找不到条件字段 " + "、".join(sorted(unknown))[:100] + "。可用 " + "、".join(env)[:200])
    return [k for k, v in mapping.items() if _matches(env[k], v)]


def _applies(rule, env):
    conditions = rule.get("when", {})
    return len(_select(conditions, env)) == len(conditions)


def _check_choice(name, target, seen):
    """Reject ambiguous shorthand, never guess which observed values were intended."""
    if not isinstance(target, str) or target in seen:
        return
    parts = [v.strip() for v in re.split(r"[,，、;；|]", target)]
    if len(set(parts)) > 1 and all(v and v in seen for v in parts):
        raise ValueError(
            f"flags.fields 的「{name}」没有单个取值 {encode(target)[:110]}，其中几项各自是本批原值。"
            "请重新 draft。只需一个类别时填实际原词，多选时用 JSON 数组，"
            "逐个核对是否需要列出，不要把多个类别拼成一个字符串。"
            f"若确实只匹配这个本批未出现的整体名称，用单元素数组。实际值示例 {encode(seen[:12])[:135]}"
        )


def _validate_fields(calc, flags, aliases):
    # A typo that never matches is otherwise indistinguishable from "no flags".
    trial = calc.policy.get("plan", {})
    classes = calc.classes()
    unmatched = []
    for item in flags:
        if item.get("use") == "observed":
            continue
        by, show = item.get("by"), item.get("show")
        if classes or "by" in item or "show" in item:
            require(type(by) is str, "by 须指定分类结果列名")
            source = aliases.get(by, by)
            if source not in classes and calc.policy["kind"] == "proposal":
                raise ValueError(
                    f"「{by[:42]}」不是已有的分类结果。若缺少分类，请先重做 derive，保留所需数量，"
                    "把分类也定义为步骤并列入 outputs。rename 不能补算列。无需分类时省略 by、show。"
                )
            require(source in classes and isinstance(show, dict) and set(classes[source]) <= show.keys()
                    and all(type(flag) is bool for flag in show.values()),
                    "请用 flags.by 指定一项分类结果，show 对实际每种类别分别填 true 或 false。可选列及类别 "
                    + encode(classes)[:265])
        for name, targets in item["fields"].items():
            seen = list(dict.fromkeys(row[name] for row in calc.rows))
            kinds = {algebra.kind(algebra.convert(v)) for v in seen if v is not None}
            field = trial.get("inputs", {}).get(name)
            if not field:
                _check_choice(name, targets, seen)
            missed = []
            for val in targets if isinstance(targets, list) else [targets]:
                if field:
                    valid = (field["nullable"] if val is None else
                             fingerprint(val) in field["categories"] if field["type"] == "text"
                             else algebra.numeric(val))
                else:
                    valid = val is None or not kinds or algebra.kind(algebra.convert(val)) in kinds
                    if type(val) is str and (val in calc.headers or val in calc.outputs):
                        valid = val in seen
                require(valid, f"flags.fields 的「{name}」须填同类型实际命中值，不能填列名。本批出现 {encode(seen[:12])[:150]}")
                if not any(_matches(v, val) for v in seen):
                    missed.append(val)
            if missed:
                unmatched.append(f"「{item['name']}」中「{name}」的条件 {encode(missed)[:110]} 本批未命中。"
                                 f"请核对拼写和类型，本批取值示例 {encode(seen[:12])[:140]}")
    return unmatched


def _flags(spec, env):
    selected = _select(spec["fields"], env)
    if "by" in spec and not spec["show"][env[spec["by"]]]:
        selected = []
    return selected


def _columns(calc, sheet):
    require(type(sheet) is dict and sheet.keys() <= {"title", "rename", "flags", "explain"}
            and len(encode(sheet).encode()) <= 24000, "draft.sheet 只接受 title、rename、flags、explain")
    title = scene.short(sheet.get("title"), 85)
    names = [calc.source["key"], *calc.outputs]
    rename, flags, explain = sheet.get("rename", {}), sheet.get("flags", []), sheet.get("explain")
    require(isinstance(rename, dict) and all(k in names or k == v for k, v in rename.items()),
            "rename 的键只接受已算出的列 " + encode(names)[:200]
            + "。表头已对齐请直接省略 rename。flags 与 explain 用各自的 name，不能把原始输入改名冒充结果")
    require(all(algebra.plain(v) and (v == k or v not in set(names + calc.headers)) for k, v in rename.items()),
            "不可把一列改成其他原字段名，避免错列")
    labels = [rename.get(k, k) for k in names]
    require(type(flags) is list and all(type(v) is dict and "name" in v for v in flags), "flags 应为具名标签列数组")
    observed = 0
    for flag in flags:
        if "none" in flag:
            # The renderer reserves blank values for unknown results, never an empty set.
            scene.short(flag["none"], 24)
        if flag.get("use") == "observed":
            observed += 1
            require(calc.annotations and observed == 1 and flag.keys() <= {"name", "use", "none"},
                    "请核对当前试算是否支持 observed，仅提供一次 name、use 和 none")
            continue
        require("fields" in flag and flag.keys() <= {"name", "fields", "by", "show", "none"}
                and type(flag["fields"]) is dict and flag["fields"] and flag["fields"].keys() <= set(calc.headers[1:]),
                '自定 flags 需 name、fields 和可选的 by、show、none')
    if "explain" in sheet:
        require(type(explain) is dict and set(explain) <= {"name", "inputs", "notes"} and "name" in explain,
                "explain 需要 name，可指定 inputs 和 notes")
        inputs = explain.get("inputs", calc.headers[1:])
        require(isinstance(inputs, list) and inputs and len(inputs) == len(set(inputs)) and set(inputs) <= set(calc.headers),
                "explain.inputs 选用实际输入列名，不含推导结果")
        notes = explain.get("notes", [])
        require(not observed or not notes, "选用 observed 后，explain 只指定 name 和可选的 inputs，前提随试算自动生成")
        require(type(notes) is list and len(notes) <= 30 and all(type(n) is dict and "text" in n
                and n.keys() <= {"text", "when"} for n in notes), "notes 每项填写 text 与可选的 when 条件")
    added = [v["name"] for v in flags] + ([] if explain is None else [explain["name"]])
    titles = labels + added
    for name in added:
        if name in labels or name in names:
            reason = ("。需要联动的补充列请先重做 derive，从 outputs 移除该列，再用 flags 或 explain"
                      if calc.policy["kind"] == "proposal" else "。绑定的计算列须保留，不能改写为补充列")
            raise ValueError("「" + name + "」已经自动落表，不可再添加同名列" + reason)
    require(len(titles) <= 20 and all(algebra.plain(k) for k in titles) and len(set(titles)) == len(titles)
            and not set(added).intersection(names + calc.headers), "列名须简短且不能重名或覆盖原列，最多二十列")
    require(rename.keys() <= set(names + added), "rename 中有未声明的列，请用 flags 或 explain 明确列的来源")
    unmatched = _validate_fields(calc, flags, dict(zip(labels, names)))
    return title, names, titles, unmatched


def _description(spec, row, env, columns, values, annotation):
    def render(m):
        name = m[1]
        require(name in env, "说明中引用了未定义字段 " + name[:42])
        return scene.display(env[name])

    base = [k + " " + ("未提供" if row[k] is None else scene.display(row[k]))
            for k in spec.get("inputs", list(row)[1:])]
    conclusions = [k + " " + scene.display(v) for k, v in zip(columns[1:], values[1:])]
    notes = [annotation["note"]] if annotation and annotation["note"] else []
    for rule in spec.get("notes", []):
        raw = scene.short(rule["text"], 160)
        literal = BINDING.sub("", raw)
        require("{" not in literal and "}" not in literal and not any(c.isdigit() for c in literal),
                "说明中仍有手填数字或孤立大括号。请删去这一句或改成无数字的理由，原数值已绑定。原句 " + raw[:130])
        text = BINDING.sub(render, raw)
        matches = _applies(rule, env)
        if matches and not notes:
            notes.append(text)
    return "。".join(["，".join(base), "，".join(conclusions), *(v.strip("。") for v in notes)])


def _fact(label, value, identity, *, parents=(), cell=None, logic="", member=None):
    return {
        "kind": "input" if cell else "mapping",
        "label": label, "scope": identity, "value": value, "unit": "", "object": None,
        "evidence": [cell] if cell else [], "parents": list(parents),
        "logic": "读取 " + cell["location"] if cell else logic,
        "verified": bool(cell and value is not None), "pending": value is None,
        **({"instance": member} if member else {}),
    }


def _draw(title, labels, links, rows):
    # Pagination is presentation only. XLSX always contains one ordered data grid.
    def span(v):
        return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in scene.display(v))

    widths = [max(10, min(84, max(map(span, col)) + 3)) for col in zip(labels, *rows)]
    line_count = max(
        1 + int(span(v) / max(1, (1140 * w / sum(widths) - 20) / 9))
        for row in rows for v, w in zip(row, widths)
    )
    chunk = max(1, min(8, int(550 / (24 + 21 * line_count)) - 1))
    pages = []
    for offset in range(0, len(rows), chunk):
        body = [["{{" + k + "}}" for k in line] for line in links[offset:offset + chunk]]
        pages.append({"title": title, "items": [{
            "kind": "table", "id": "grid", "label": title, "box": [48, 110, 1184, 558],
            "size": 14, "widths": widths, "rows": [labels, *body],
        }]})
    require(len(pages) <= 160, "试算说明过长，请精简文字或缩小输入范围")
    return pages


def _check_title(title, scope):
    # This text is also used in the tab name, lineage and final message.
    # Only the host-provided scope prefix may supply a numeric identifier.
    require(not any(c.isdigit() for c in title.removeprefix(scope))
            and "{" not in title and "}" not in title,
            "标题只写用途，不填写数字或引用。若需编号或日期，可在标题开头原样引用本次范围。")


def materialize(ledger, calc, sheet, existing, required):
    title, names, columns, unmatched = _columns(calc, sheet)
    _check_title(title, ledger.scope)
    require(not required or required == columns, "按要求依次填写 " + encode(required) + "，当前 " + encode(columns)
            + "。核对 rename、flags 和 explain 的列名，缺列须明确提供。")
    ref, primary = calc.source["table"], calc.source["key"]
    old = existing.get("deliveryPlan", {}).get("worksheet") if existing else None
    facts = dict(ledger.facts)
    if old:
        for k in old["records"]:
            del facts[k]
    additions, links, data = {}, [], []
    entities = {}
    if ledger.instances:
        entities = {position: key for key, item in ledger.instances["entities"].items() for position in item["rows"]}
    for i, (row, outcome) in enumerate(zip(calc.rows, calc.result, strict=True), 2):
        identity = _identity(row[primary])
        env = {**row, **outcome}
        for name, label in zip(names, columns):
            env[label] = env[name]
        values = [env[k] for k in names]
        annotation = None
        try:
            for rule in sheet.get("flags", []):
                if rule.get("use") == "observed":
                    annotation = calc.annotations[i - 2]
                    matched = annotation["fields"]
                else:
                    matched = _flags(rule, env)
                value = scene.short("、".join(matched) if matched else rule.get("none", "无"), 360)
                env[rule["name"]] = value
                values.append(value)
            if "explain" in sheet:
                description = _description(sheet["explain"], row, env, columns, values, annotation)
                values.append(scene.short(description, 550))
        except ValueError as e:
            raise ValueError(f"{ref} 第 {i} 行补充文字有误，{e}") from e
        source_keys = []
        member = entities.get(i)
        for j, field in enumerate(calc.headers):
            key = f"ws{i}i{j}"
            cell = ledger.cell(f"{ref}!{calc.source['columns'][field]}{i}")
            additions[key] = _fact(field, row[field], identity, cell=cell, member=member)
            source_keys.append(key)
        keys = [source_keys[0]]
        for j, value in enumerate(values[1:], 1):
            key = f"ws{i}o{j}"
            is_core = j < len(names)
            logic = ("逐行试算 · " + names[j] if is_core else "按本行原值与结果补充 · " + columns[j])
            if is_core:
                used = calc.dependencies[i - 2][names[j]]
                parents = [source_keys[0], *(key_id for field, key_id in zip(calc.headers, source_keys)
                                            if field in used)]
            else:
                parents = source_keys + keys[1:]
            additions[key] = _fact(columns[j], value, identity, parents=parents, logic=logic, member=member)
            keys.append(key)
        links.append(keys)
        data.append(values)
    require(not set(facts).intersection(additions), "已有记录占用工作表记录名，请更换原记录 id")
    require(len(additions) <= 16000 and len(encode(additions).encode()) <= 12_000_000, "本次工作表过大，请缩小范围")
    facts.update(additions)
    spec = {
        "format": "ko-worksheet/1", "title": title, "source": calc.source, "policy": calc.policy,
        "presentation": deepcopy(sheet), "columns": columns, "links": links,
        "records": list(additions), "data": fingerprint(data), "coreDigest": calc.core_digest,
    }
    if any(f.get("use") == "observed" for f in sheet.get("flags", [])):
        spec["annotations"] = calc.annotations
    if unmatched:
        spec["unmatched"] = unmatched
    spec["pin"] = worksheet.seal(spec, facts)
    return {"formats": ["xlsx"], "pages": _draw(title, columns, links, data)}, spec, facts


def summary(checked, trial):
    """Count read-back rows, never the preview sample or a proposed output."""
    table, = checked["fileCheck"]["files"]["xlsx"]["tables"]
    require(table["checked"] == table["expected"], "请核对交付行数")
    limits = (f"本次采用学习快照试算，尚未复测的判断有 {trial['untested']} 项。" if trial
              else "本次采用模型提出的逐行推导。")
    if checked.get("unmatched"):
        limits += "部分条件在本批未命中，请核对复查清单。"
    return (f"已生成并回读 XLSX 工作表“{table['sheet']}”，共 {table['checked']} 行，"
            f"{len(table['columns'])} 列。{limits}请核对适用范围、假设与缺证事项，尚未经业务签认。")


def check_handoff(run, sheet, checked, trial):
    """Recheck the adopted calculation and actual finish, not just individual file hashes."""
    if run.get("incomplete") is True:
        return
    _check_title(sheet["title"], run["scope"])
    steps = run["steps"]
    attempts = [s for s in steps if revision(s)]
    calc = next((s for s in reversed(attempts) if revision(s) == "derive"), None)
    require(checked["status"] != "blocked" and run["kind"] == "delivery"
            and steps and steps[-1]["tool"] == "finish" and steps[-1]["ok"]
            and calc and calc["tool"] == "derive" and calc["ok"] and calc["coreDigest"] == sheet["coreDigest"]
            and attempts[-1]["ok"] and attempts[-1]["tool"] == "draft"
            and run["message"] == summary(checked, trial),
            "逐行成品与最后采用的推导、出稿记录或完稿摘要不符，请重新试做")


def focus(context, calc, project, pending, checked, columns, failures, shown):
    """Keep the physical readback adjacent to the next action, not a second copy of every cell."""
    guide = context["requestReview"]
    if project:
        for k in project["deliveryPlan"]["worksheet"]["records"]:
            context["records"].pop(k, None)
        context.pop("draftContent", None)
    proposal = calc and calc.policy["kind"] == "proposal"
    if proposal and (project or failures or (columns and not calc.classes())):
        # A repair needs the actual source of each column, even when the
        # derive or draft event has scrolled out of the recent window.
        guide["previousCalculation"] = {
            "tool": "derive", "key": calc.source["key"], "table": calc.source["table"],
            "steps": calc.policy["steps"], "outputs": calc.outputs,
        }
        context["instructions"] += "\n" + PROPOSE
    if not pending and project:
        context["instructions"] += "\n" + FINISH + "\n当前已有工作表，请先核对本轮实际回读。"
        guide["file"] = checked["fileCheck"]["files"]["xlsx"].get("tables", [])
        if checked.get("unmatched"):
            guide["unmatched"] = checked["unmatched"][:12]
            context["instructions"] += "\n先核对 unmatched 中的条件原词，若拼写有误请修正 draft 再提交。"
        if proposal:
            guide["previousSheet"] = project["deliveryPlan"]["worksheet"]["presentation"]
            guide["repair"] = (
                "回读后若有可据现有资料纠正的错误，请先修正并回读，不能只在交付消息里写正确答案。"
                "计算或分类错误，修改 previousCalculation 后重做 derive，再重新 draft。"
                "标签或解释错误，修改 previousSheet 后用 draft 的 sheet 提交。"
                "若缺少规则且没有依据修正，请保留未完稿并说明。"
            )
        if checked["status"] != "blocked":
            guide["next"] = (
                '文件已回读，review 是保留人审，不能自动签认，也不必补录覆盖率。若已满足任务，'
                '直接 {"tool":"finish","summary":"worksheet"}。切勿重复提交相同 draft。'
            )
            table, = guide["file"]
            if table["partial"]:
                total = table["checked"]
                unseen = [i for i in range(total) if i not in shown]
                guide["coverage"] = {
                    "expected": table["expected"], "fileChecked": total,
                    "modelShown": total - len(unseen), "notShown": len(unseen),
                    "note": "文件已按原始标识、顺序和单元格核对全表。partial 仅指首屏节选，不能据此判断缺行。"
                }
                if unseen:
                    guide["next"] = (
                        f"成品已逐格核对 {total} 条。其中 {len(unseen)} 条尚未向你展示。"
                        "请先查看实际文件的下一段，核查依据、限制及结果。offset 从零计，不含表头。"
                        + encode({"tool": "inspect", "worksheet": True, "offset": unseen[0]})
                    )
                else:
                    guide["next"] = f"已分段展示全部 {total} 条，首屏只是节选。" + guide["next"]
        else:
            guide["next"] = "先根据文件回读的错误修正，再提交。"
            guide["errors"] = [i["reason"] for i in checked["issues"] if i["severity"] == "error"][:5]
    elif calc:
        context["instructions"] += "\n" + (OBSERVED if calc.annotations else DRAFT)
        guide["calculated"] = [calc.source["key"], *calc.outputs]
        guide["outputClasses"] = calc.classes()
        if columns:
            guide["headers"] = columns
            # Unassigned headers might still require calculation. Do not tell
            # the model a missing quantity or category is a text annotation.
            extra = columns[len(guide["calculated"]):]
            if calc.policy["kind"] == "trial":
                guide["supplement"] = extra
            else:
                guide["unassignedColumns"] = extra
        guide["next"] = (
            "批量试算已完成。接下来使用 draft.sheet，不抄数值，原标识和结果自动保留。"
            "rename 必要时只改列头，补充多选字段用 flags，逐行依据用 explain。"
            "explain 只需 name 和按条件选择的 notes。让工具自行填全部原值和结论。"
            "notes.text 只写简短前提和影响，禁止数字和公式。"
        )
        if calc.annotations:
            guide["next"] = (
                '检查 observed，任务需要该列名集合时用 flags 的 use:"observed"。'
                '检查假设能否共同复算。说明只给 explain.name，不能手填前提或附加 notes。'
            )
        if proposal and "previousCalculation" in guide:
            guide["next"] = (
                "先核对已计算列与要求。缺少数量或分类时，本轮直接重做 derive，基于 previousCalculation "
                "提交修正后的完整 steps 与 outputs。不能用 rename、flags 或 inspect 补算。"
                "仅表头、标签和说明有误时，再改 draft.sheet。"
            )
        if proposal and columns and guide["calculated"] == columns[:len(guide["calculated"])]:
            guide["next"] += " 已计算表头与要求对齐，省略 rename。"
            if not guide["unassignedColumns"]:
                guide["next"] = (
                    "全部列已经计算，表头也完全一致。任务要求联动标签或说明时，请先重做 derive，"
                    "保留计算与分类，从 outputs 去掉这些补充文字列，再由 draft.sheet 补齐。"
                    '确实只需已算出的列时仅用 {"tool":"draft","sheet":{"title":"表名"}}。'
                    "不可再次声明已落表的列，也无需 rename。"
                )
    else:
        guide["next"] = "完成取证与必要的实例索引后调用 derive，步骤逐个定义；多选标签和文字依据留到 draft。"
    if failures:
        last = context["events"][-1]
        guide["retry"] = last["result"]
        if failures > 1:
            context["events"][-1] = {k: v for k, v in last.items() if k != "rejectedRequest"}
            guide["retryHint"] = "请不要复述失败的请求。简化参数，修正错误，只发合法的工具 JSON。"
