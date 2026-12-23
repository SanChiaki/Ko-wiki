"""Build, challenge and freeze candidates. The host supplies formats, never business vocabulary."""

import re

from ... import learning
from ...ontology import require, text
from ...sources import fingerprint
from .. import model
from .evidence import extract
from .session import load
from .trial import compact_results, requirements

ID = r"[A-Za-z][A-Za-z0-9_-]{0,55}"


def identifiers(items):
    require(isinstance(items, list) and len(items) <= 150, "定义数量或格式无效")
    keys = set()
    for item in items:
        key = item["id"]
        require(
            re.fullmatch(ID, key) and key not in keys and text(item["label"]), f"名称或 id 无效或重复 {key}"
        )
        keys.add(key)
    return keys


def fields(item):
    props = {}
    for name, value in item["fields"].items():
        require(
            re.fullmatch(ID, name)
            and isinstance(value, list)
            and 2 <= len(value) <= 3
            and text(value[0])
            and value[1] in ("number", "string", "integer", "boolean", "array", "object"),
            f"{name} 属性格式无效",
        )
        props[name] = {"label": value[0], "type": value[1]}
        if len(value) > 2 and value[2]:
            props[name]["unit"] = value[2]
    return props


def catalog(base, decisions):
    """Compile into Ko-wiki's four primitives. The Studio projection separates judgements."""
    names = identifiers(base["objects"])
    ds = identifiers(decisions)
    require(not names & ds, "决策与对象重复")
    objects = {
        o["id"]: {
            "label": o["label"],
            "identity": o["identity"],
            "description": o["description"],
            "properties": fields(o),
        }
        for o in base["objects"]
    }
    links = []
    actions = []
    functions = []

    def link(a, b, label, role="relation"):
        require(a in names | ds and b in names | ds and a != b and text(label), f"链接端点无效 {a} {b}")
        links.append(dict(name="edge-" + str(len(links) + 1), label=label, role=role, **{"from": a, "to": b}))

    for a, label, b in base["relations"]:
        require(a in names and b in names, "链接类型只能连接对象类型")
        link(a, b, label)
    for d in decisions:
        key = d["id"]
        require(
            text(d["goal"]) and text(d["method"]) and d["inputs"] and d["outputs"],
            "决策缺少输入、输出或判断逻辑",
        )
        obj = objects[key] = {
            "label": d["label"],
            "role": "decision",
            "description": d["goal"],
            "properties": fields(d),
            "functions": [],
            "actions": [],
        }
        for other in dict.fromkeys(d["inputs"]):
            require(other in names, "输入应指向对象 " + other)
            link(key, other, "依据", "input")
        for other in dict.fromkeys(d["outputs"]):
            require(other in names, "输出应指向对象 " + other)
            link(key, other, "影响", "output")
        for other in dict.fromkeys(d["depends"]):
            require(other in ds, "前置判断不存在 " + other)
            link(key, other, "参考上游判断", "input")
        for i, f in enumerate(d["functions"], 1):
            name = f"{key}-f{i}"
            require(text(f["label"]) and text(f["statement"]) and f["reads"], "校核需提供依据属性")
            functions.append({k: f[k] for k in ("label", "kind", "statement", "reads")} | {"id": name})
            obj["functions"].append(name)
        for i, a in enumerate(d["actions"], 1):
            name = f"{key}-a{i}"
            require(text(a["label"]) and text(a["does"]) and a["outputs"], "操作类型应说明可见结果")
            actions.append(
                {k: a[k] for k in ("label", "does", "outputs")} | {"id": name, "only_outputs": True}
            )
            obj["actions"].append(name)
    ontology = {
        "module": "business",
        "objects": objects,
        "links": links,
        "functions": functions,
        "actions": actions,
    }
    learning.preview_definition({"ontology": ontology})
    return ontology


def evidence_context(s):
    return {
        "trial": s.get("turns/trial"),
        "discrepancies": s.get("turns/compare")["contrasts"],
        "probes": compact_results(s.get("counterexamples"), 12),
        "findings": compact_results(s.get("research"), 6),
    }


def induce(s):
    needs = requirements(s)

    def check_base(base):
        names = identifiers(base["objects"])
        require(
            names and all(text(item["identity"]) and text(item["description"]) for item in base["objects"]),
            "对象应有明确身份和含义",
        )
        catalog(base, [])

    base = s.call(
        "objects",
        """
你已试做。先识别在后续项目中需要稳定区分、复用、核实、计算、关联或写入的对象类型和链接类型。把实际发生冲突的口径拆开。兼顾相互影响的多项结果要共享同一范围。不要把决策、文档、页号、流程步骤、每一列都做成对象。不得存储本项目记录、结论、具体数字、固定类别清单或客户名。
输出 {"objects":[{"id":"英文短标识","label":"中文名","identity":"同一实例由什么标识","description":"含义与边界","fields":{"属性英文短标识":["中文名","string或integer或number或boolean","计量单位或空串"]}}],"relations":[["对象id","链接中文名","对象id"]]}。
id 仅英文字母开头加字母、数字、短横线或下划线。只写对交付有用的必要属性。
""",
        dict(requirements=needs, tables=s.inputs.profile, **evidence_context(s)),
        check=check_base,
    )

    def check_choices(answer):
        choices = answer["decisions"]
        catalog(base, choices)
        for d in choices:
            require(d["evidence"], "每个判断须有可核对引文")
            for ev in d["evidence"]:
                extract(s.history, ev["source"], ev["quote"])
        require(text(answer["guidance"]), "请给出适用边界")

    choices = s.call(
        "decisions",
        """
对照试做与历史交付，归纳需要业务权衡、条件选择和上下游联动的决策。直接摘录和简单汇总无需强造决策。输入、结果指向已提供的业务对象；用 depends 表示有依据的上游决策依赖。条件相关不等于因果。找反例，保留信息不足时的不同分支，不将项目答案写进可复用部分。把影响不同下游的取舍分开。
用自然语言 method 呈现能指导另一模型实际出稿的判断逻辑，具体讲何时采用、何时放弃、优先级、缺值处置、连带变更和例外，解释同现象不同结果。不要只写大纲。只提炼稳定的业务含义，不能复制历史原答、数量、型号组合、位置、客户、名单或猜测为确定规范。只在 evidence 中保留原文。
只输出
{"decisions":[{"id":"英文短标识","label":"中文短名","goal":"决定什么，为什么","fields":{"属性英文名":["中文名","string",""]},"inputs":["对象id"],"outputs":["对象id"],"depends":["必须参考的决策id"],"method":"约150至300字，可直接用于新项目的函数逻辑",
"functions":[{"label":"中文名","kind":"calculation或check","statement":"可复算公式或校核条件","reads":["已提供对象id.已存在属性id"]}],
"actions":[{"label":"中文名","does":"采取的操作和触发条件","outputs":["受影响的交付结果名"]}],
"evidence":[{"source":"给定原始位置键","quote":"该位置的连续短原文"}]}],
"guidance":"交付时跨主题的通用经验，如何从输入发现需要分别处理的情形、怎样组合输出、哪些不可确定"}。
id 格式沿用对象，勿重复。每个判断引用一到两条短原文，逐字连续，忽略空白。函数与操作类型根据实际需要可为空数组。""",
        {
            "requirements": needs,
            "objects": base,
            "materials": s.history,
            "discrepancies": s.get("turns/compare")["contrasts"],
            "probes": compact_results(s.get("counterexamples"), 4),
        },
        check=check_choices,
    )
    result = {"base": base, **choices}
    s.put("initial", result)
    return result


def methods(skills, version):
    return {
        "business." + d["id"] + "-method": {
            "id": d["id"] + "-method",
            "title": d["label"],
            "body": d["method"],
            "version": version,
            "module": "business",
            "type": "method",
            "applies_to": ["business." + d["id"]],
        }
        for d in skills["decisions"]
    }


def application(skills, goal):
    p = model.empty("draft", "候选本体")
    p["goal"] = goal
    p["modules"] = {"business": {**catalog(skills["base"], skills["decisions"]), "version": "candidate"}}
    p["methods"] = methods(skills, "candidate")
    p["guidance"] = skills["guidance"]
    p["selection"] = {"definition": fingerprint(skills), "version": "candidate"}
    for r in skills.get("requirements", []):
        p["questions"]["business." + r["id"]] = {"question": r["title"], "acceptance": r["acceptance"]}
    return model.separate_decisions(p)


def freeze(s, skills, name):
    """Freeze a real Ko-wiki candidate, with evidence kept outside runtime context."""
    require(re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name), "候选名称格式无效")
    ontology = catalog(skills["base"], skills["decisions"])
    ontology["review_required"] = True
    questions = {}
    findings = []
    for i, d in enumerate(skills["decisions"], 1):
        key = f"choice-{i}"
        questions[key] = {"question": d["label"], "acceptance": d["goal"], "object": d["id"]}
        findings.append(
            {
                "question": key,
                "answer": d["goal"],
                "basis": "hypothesis",
                "limits": "历史资料推导，需独立验证及真实专家评审",
                "evidence": [extract(s.history, ev["source"], ev["quote"]) for ev in d["evidence"]],
            }
        )
    items = s.get("turns/discover")["requirements"]
    for need, row in zip(requirements(s), items, strict=True):
        key = need["id"]
        questions[key] = {"question": need["title"], "acceptance": need["acceptance"]}
        citations = []
        for locator in row["sources"]:
            if locator in s.history:
                excerpt = s.history[locator].strip()[:80]
                if len("".join(excerpt.split())) >= 2:
                    citations.append(extract(s.history, locator, excerpt))
            else:
                source = locator.split(":")[0].split("/")[0]
                match = re.search(r"(T\d+)(?:\.([A-Z]+))?$", locator)
                for table, t in s.inputs.profile.items():
                    if source == t["ref"] and (not match or match[1] == table) and t["columns"]:
                        c = match[2] if match and match[2] else next(iter(t["columns"]))
                        loc = f"{t['sheet']}!{c}1"
                        from ...sources import locate

                        citations.append(
                            {"ref": source, "location": loc, "value": locate(s.source.get(source)[1], loc)[0]}
                        )
                        break
            if len(citations) >= 4:
                break
        findings.append(
            {
                "question": key,
                "answer": need["title"],
                "basis": "hypothesis",
                "limits": "由资料提出的候选交付要求，来源仅定位，含义待审阅",
                "evidence": citations,
            }
        )
    data = {
        "ontology": ontology,
        "questions": questions,
        "findings": findings,
        "mappings": {},
        "review_required": True,
        "simulation_only": bool(skills.get("simulated")),
        "guidance": "\n\n".join(
            [skills["guidance"]] + [d["label"] + "\n" + d["method"] for d in skills["decisions"]]
        ),
    }
    source = s.path / (name + "-draft.json")
    if (s.path / "candidates" / (name + ".yaml")).exists():
        require(load(source) == data, "请另存候选版本")
        learning.snapshot(s.path, name)
    else:
        s.put(name + "-draft", data)
        s.put("check-" + name, learning.check(s.path, source=source, freeze=name))
    ctx = learning.select(s.path, candidate=name).context()
    ctx["methods"] = methods(skills, name)
    return s.put("context-" + name, ctx)
