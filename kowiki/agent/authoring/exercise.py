"""Run a selected decision from the current inputs. No history or scoring dependencies."""

from __future__ import annotations

from ...ontology import require, text, values_match
from ...sources import fingerprint
from ..decision_review import clauses
from ..prompt_view import RESULT_SCOPE, DefinitionView
from . import trial
from .session import QUERY, check_queries, encode

SURVEY = """
只回放一项决策。取证以 subject 和 scopes 的每组限定为准。先逐一对照表头和样值识别各限定的字段及取值，留意别名、外语与缩写。
第一优先是按这些限定共同筛选，交叉统计本要素所需的现状与目标。尽可能一条查询覆盖多组，在结果中保留条件列、组内分布与例外。
条件只能部分匹配时先用能识别的限定联合取证，注明剩余限制。全表各列的独立统计无法代替对各题的联合取证。
再按需跨来源核实对象身份、粒度、单位与可用性。不要把相似对象的数量当作另一种资源的可用量，不要展开无关要素。
用不超过 16 项查询取证，统一为 {"queries":[...]}。只查输入，不能猜历史答案。"""

ANSWER = """
基于本次只读查询和给定的决策定义，逐个范围给出可复核的决策结果。仅使用这些事实和输入中的条件。
""" + RESULT_SCOPE + """
若有实际单例或组内分布支持代表配置，可按该配置给出条件值，说明假设、代表范围和例外。整组统计写入 reason。
禁止把简单平均当成实际实例。数量换算、跨对象映射和资格条件未经证实的部分只能作为条件测算或待核。
区分本次直接核实、假设成立时的数值和未知。尽量保留有依据的条件测算，同时逐项写明成立条件和还欠缺的证据。
不能把数量匹配直接视为可用或许可，不能把组内某一个对象的取值当作全部对象的事实。多种情况不能确定唯一值时填 null。
只输出 {"answers":{"C1":{"reason":"本次依据、关键取舍和局限","used":["成功的查询id"],
"values":{"O1":{"value":符合字段类型的单值或null,"status":"fact或conditional或unknown","condition":"成立条件或缺口"}}}}}。
answers 必须包含 scopes 中每一个题号，不能省略相似或待核的组。values 只填写 outputs 的字段编号，使用定义中的单位，未知不得补零。
fact 只用于查询已经证实的结果，conditional 需要明确假设并提供条件值，unknown 须返回 null。"""


def _validate(obj, scopes, outputs, evidence):
    answers = obj["answers"]
    require(isinstance(answers, dict) and set(answers) == set(scopes), "请逐个题号返回答案")
    for row in answers.values():
        require(text(row["reason"]) and len(row["reason"]) <= 1200, "说明回放依据和局限")
        used = row["used"]
        require(isinstance(used, list) and set(used) <= set(evidence), "请只引用成功查询的编号")
        require(isinstance(row["values"], dict) and row["values"].keys() <= outputs.keys(),
                "结果须使用给出的输出编号")
        for key, item in row["values"].items():
            status = item["status"]
            require(status in ("unknown", "conditional", "fact"), "判断状态无效")
            require(item["value"] is None if status == "unknown"
                    else values_match(item["value"], outputs[key]["type"]), f"请核对 {key} 类型和状态")
            if status == "fact":
                require(any(evidence[k]["rows"] for k in used), "确定结果缺少本次输入依据")
            else:
                require(text(item["condition"]), f"{key} 请声明成立条件或待核原因")


def _logic(row, outputs):
    """Keep unlinked rules visible, but skip clauses bound exclusively to other results."""
    fields = {o["field"] for o in outputs.values()}
    rules = row.get("review", {}).get("rules", {})
    lines = []
    for fn in row.get("functions", []):
        if not isinstance(fn, dict) or fn.get("kind") != "logic":
            continue
        for line in clauses(fn["statement"]):
            writes = rules.get(fingerprint(line), {}).get("writes", [])
            if not writes or fields.intersection(writes):
                lines.append(line)
    return lines


def visible_facts(valid):
    """Preserve complete group sets when they fit, including less frequent cases at the tail."""
    for count in (70, 24, 4, 1):
        facts = trial.compact_results(valid, count)
        if len(encode(facts).encode()) <= 280000:
            return facts
    raise ValueError("查询结果过长，请缩小回放范围")


def run(session, graph, decision, scopes, outputs, *, element=None):
    require(not session.history and all(d["role"] == "input" for d in session.manifest["files"]),
            "回放只接受独立输入目录")
    view = DefinitionView(graph).select([decision])
    selected = {decision}
    todo = [decision]
    while todo:
        for parent in graph["decisions"][todo.pop()].get("depends", []):
            if parent not in selected:
                selected.add(parent)
                todo.append(parent)
    brief = {k: v for k, v in view["decisions"].items() if k in selected}
    inputs = {k: view["objects"][k] for row in brief.values() for k in row.get("inputs", [])}
    question = {"subject": element or brief[decision]["label"], "scopes": scopes, "outputs": outputs}
    survey = {**question, "logic": _logic(brief[decision], outputs), **session.inputs.overview()}
    chosen = session.call("exercise-queries", QUERY + SURVEY, survey,
                          check=lambda o: check_queries(o["queries"], 16))
    result = trial.query_batch(session, "exercise", chosen["queries"])
    valid = {k: v for k, v in result.items() if "error" not in v}
    require(valid, "回放未能读取本次原始输入")
    session.put("exercise-facts", result)
    facts = visible_facts(valid)
    assignment = {**question, "decision": decision, "definitions": brief,
                  "guidance": graph.get("guidance", ""), "inputs": inputs, "facts": facts}
    reply = session.call("exercise", ANSWER, assignment,
                         check=lambda o: _validate(o, scopes, outputs, valid))
    return reply["answers"], result, facts
