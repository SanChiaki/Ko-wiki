"""Optional review of a completed replay. Do not feed assessment answers into the learner."""

from copy import copy, deepcopy

from ...ontology import require, text
from ...sources import fingerprint
from . import induction, interview
from .evolution import learning
from .trial import compact_results


def workspace(s):
    """A separate DORA transcript; never overwrite the first assessment or its decisions."""
    rect = copy(s)
    rect.path = s.path / "feedback"
    return rect


def for_replay(s, run):
    """Do not mix the follow-up of one delivery with a different replay or a later edit."""
    child = workspace(s)
    project = run.get("project")
    require(project["selection"] == s.get("context-revised")["selection"], "试做候选版本不一致")
    origin = {
        "run": str(run.path.relative_to(s.path)),
        "digest": fingerprint([project, run.get("content"), run.get("turns/outline"), run.get("facts")]),
    }
    if (child.path / "replay.json").is_file():
        require(child.get("replay") == origin, "补访已关联其他试做，请沿用原试做的运行设置")
    else:
        require(
            not (child.path / "turns/interview.json").exists() or origin["run"] == "runs/revised",
            "已有早期补访，无法确认属于本次试做。请另存学习目录后复盘",
        )
        child.put("replay", origin)
    return child


def challenge(s, run, *, expected=None, case=None, assessment=None):
    expected = expected or s.get("context-revised")["selection"]
    require(expected == (assessment["selection"] if assessment else run.get("project")["selection"]), "请对照同一候选的试做")
    original = s.get("revised")
    if assessment is not None:
        examples = assessment["pages"]
    else:
        plan = run.get("turns/outline")
        draft = run.get("content")
        examples = []
        for spec, page in zip(plan["pages"], draft["pages"], strict=True):
            examples.append(
                {
                    "type": spec["type"],
                    "goal": spec["goal"],
                    "title": page["title"],
                    "summary": page["summary"],
                    "items": [[r["label"], r["result"], r["why"]] for r in page["rows"]],
                }
            )
    sections = s.get("families")
    groups = s.manifest.get("groups", {})
    selected = {ref for ref, row in groups.items() if row.get("case") == case}
    input_cases = {groups.get(f["ref"], {}).get("case") for f in s.manifest["files"] if f["role"] == "input"}
    multiple = len(input_cases) > 1
    if multiple:
        require(case in input_cases, "需明确复盘的历史项目")
        # The learned definition stays available. Compare only the paired original,
        # never a different project's figures or examples sharing the same row key.
        sections = {k: v for k, v in s.history.items() if k.partition("/")[0] in selected}
        require(sections, "缺少这组输入的历史交付件")
    answered = {r["decision"] for r in s.get("responses")} if (s.path / "responses.json").exists() else set()
    known = {d["id"] for d in original["decisions"]} - answered
    rect = workspace(s)
    if multiple:
        rect.manifest = {**rect.manifest, "groups": {k: v for k, v in groups.items() if k in selected}}
    rect.put("initial", original)
    rect.put("turns/discover", s.get("turns/discover"))

    def check(resp):
        require(isinstance(resp["gaps"], list) and len(resp["sessions"]) <= 3, "最多三组影响结果的追问")
        interviews = set()
        for item in resp["sessions"]:
            require(
                item["decision"] in known - interviews and text(item["case"]) and text(item["impact"]),
                "每组追问须指向不同的已有判断",
            )
            interview.fields(item)
            interviews.add(item["decision"])
        require(text(resp["guidance"]), "应说明实际交付时应如何补救")
        require(
            all(text(gap["miss"]) and text(gap["cause"]) and text(gap["check"]) for gap in resp["gaps"]),
            "须说明遗漏、原因和验证方式",
        )

    picked = {} if assessment else (run.get("turns/dimensions") if (run.path / "turns/dimensions.json").exists() else {})
    return rect.call(
        "interview",
        """
你正在审阅一份由候选规则实际生成的试做稿。重点核对历史中反复出现的成组方案能否按同一粒度生成。忽略排版和页数。
逐个对照真实选择的案例、选例维度、原始表头、历史中的组合和反例。哪些关键前提或低频组合被选择机制排除了？哪些字段在一个来源空缺，但另一来源有可追溯的观测？哪些处置仅写了原则，没给基于真实数量的条件分支和上下游影响？哪些推测被错写成事实？区分源数据确实不够、已学未用、规则逻辑缺口。
已经访谈过的决策不再提问。其余问题限定在可以实际改变成组案例交付的判断上。只可从 remaining 中选择。若材料已能解释的条件分支没有展开，请写进 guidance。
请针对真正影响多个结果的未解问题发起至多三组新 DORA，只问前次专家确实没讲清楚的取舍。用同一例子的具体数量或动作差异来问。聚焦从实际输入能推到哪一步、缺条件时怎样给出可以核算的条件方案以及反例，避免重复问全局统计问题。不允许为复现某一页事后编造业务规则。实测、规划、假设和未核实分开。
只输出 {"gaps":[{"miss":"历史证据与新稿例子的具体差异","cause":"缺口在哪","check":"如何复验"}],"guidance":"新项目的通用选例与交付方法，约400字，含低频场景、跨来源回补与成组选项如何举证，禁止项目、原案、特定数值、型号、地名、编号、表名和页号","sessions":[{"decision":"已有判断id","case":"原始证据、冲突、初步假设","impact":"影响什么","focus":"最需要请专家澄清的一个问题"}],"pending":["还缺哪些证据"]}。""",
        {
            "remaining": sorted(known),
            "previous": [{"decision": r["decision"], "answer": r["answer"]} for r in s.get("responses")]
            if (s.path / "responses.json").exists()
            else [],
            "candidate": original,
            "outputs": examples,
            "sampling": picked,
            "comparisons": sections,
            "headers": assessment["headers"] if assessment else run.inputs.profile,
            "evidence": assessment["evidence"] if assessment else compact_results(run.get("facts"), 3),
        },
        check=check,
    )


def finish(s, *, capture=True):
    rect = workspace(s)
    result = deepcopy(interview.refine(rect, follow_up=True))
    plan = rect.get("turns/interview")
    result["simulated"] = bool(result.get("simulated") or s.get("revised").get("simulated"))
    # Studio records the effective, edited graph in its own transaction. The
    # standalone host pins the two study projections before advancing.
    if capture and (rect.path / "corrections.json").is_file():
        from ..projection import portable_graph
        from . import corrections, pipeline

        pack = corrections.read(rect)
        before = portable_graph(pipeline.projection(s, "revised"))
        after = portable_graph(induction.application(deepcopy(result), s.goal))
        pin = corrections.capture(rect, before, after, pack)
        rect.put("progress", {"correctionDigest": fingerprint(pack), "correctionReplay": pin})
    s.put("reviewed", result)
    context = induction.freeze(s, result, "reviewed")
    responses = rect.get("responses") if plan["sessions"] else []
    rect.put(
        "receipt",
        {
            "parent": s.get("context-revised")["selection"],
            "child": context["selection"],
            "plan": fingerprint(plan),
            "candidate": fingerprint([result, responses]),
        },
    )
    return result


def completed(s):
    """Recover the follow-up branch without silently rebasing first-round proposals onto it."""
    rect = workspace(s)
    require((rect.path / "receipt.json").is_file(), "请先完成试做复盘和补访")
    receipt = rect.get("receipt")
    plan = rect.get("turns/interview")
    answers = rect.get("responses") if plan["sessions"] else []
    result = s.get("reviewed")
    require(receipt["parent"] == s.get("context-revised")["selection"]
            and receipt["child"] == s.get("context-reviewed")["selection"]
            and receipt["plan"] == fingerprint(plan)
            and rect.get("initial") == s.get("revised")
            and receipt.get("candidate") == fingerprint([result, answers]), "补访候选、答复或版本已变化")
    patches = rect.get("turns/distill") if plan["sessions"] else {}
    proposals = []
    if patches.get("evolution"):
        points = dict(enumerate(learning.answers(answers), 1))
        packet = learning.recover(rect, "distill", patches, points)
        require(packet["base"] == fingerprint(learning.candidate_cards(s, result)), "补访候选与本体提案不一致")
        proposals.append(packet)
    return {"changes": patches, "answers": answers, "evolution": proposals}
