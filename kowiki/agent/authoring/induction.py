"""Build, challenge and freeze candidates. The host supplies formats, never business vocabulary."""

import re

from ... import learning
from ...ontology import names, property_ref, require, text
from ...sources import fingerprint
from ..definition import check_prerequisites
from ..evidence import extract
from ..projection import separate_decisions
from . import ontology_share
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
    object_ids = identifiers(base["objects"])
    ds = identifiers(decisions)
    require(not object_ids & ds, "决策与对象重复")
    check_prerequisites({row["id"]: row for row in decisions})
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
    invalid_scope = []

    def link(a, b, label, role="relation"):
        require(a in object_ids | ds and b in object_ids | ds and a != b and text(label), f"关系端点无效 {a} {b}")
        links.append(dict(name="edge-" + str(len(links) + 1), label=label, role=role, **{"from": a, "to": b}))

    for a, label, b in base["relations"]:
        require(a in object_ids and b in object_ids, "关系的两端必须是对象")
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
            require(other in object_ids, "输入应指向对象 " + other)
            link(key, other, "依据", "input")
        for other in dict.fromkeys(d["outputs"]):
            require(other in object_ids, "输出应指向对象 " + other)
            link(key, other, "影响", "output")
        for other in dict.fromkeys(d["depends"]):
            link(key, other, "参考上游判断", "input")
        for i, f in enumerate(d["functions"], 1):
            name = f"{key}-f{i}"
            require(text(f["label"]) and text(f["statement"]) and f["reads"], "校核需提供依据属性")
            functions.append({k: f[k] for k in ("label", "kind", "statement", "reads")} | {"id": name})
            obj["functions"].append(name)
        for i, a in enumerate(d["actions"], 1):
            name = f"{key}-a{i}"
            require(text(a["label"]) and text(a["does"]) and a["outputs"], "动作应说明可见结果")
            action = {k: a[k] for k in ("label", "does", "outputs")} | {"id": name, "only_outputs": True}
            for field, allowed in (
                ("reads", {*d["inputs"], *d["depends"]}),
                ("result_fields", {*d["outputs"], key}),
            ):
                if field not in a:
                    continue
                paths = names(a[field], field)
                owners = {"business." + k for k in allowed}
                invalid = [path for path in paths if property_ref("business", path).rpartition(".")[0] not in owners]
                if invalid:
                    invalid_scope.append(f"{name} 的 {field} 超出决策范围 " + "、".join(invalid))
                action[field] = list(dict.fromkeys(paths))
            actions.append(action)
            obj["actions"].append(name)
    # Let the model correct the whole proposal together. Never strip invalid paths or expand its scope.
    require(not invalid_scope, "\n".join(invalid_scope) +
            "\n请同时核对所有动作。reads 只取本决策的 inputs 与 depends，result_fields 只取 outputs 与本决策自身。")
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


def _decision_evidence(history, choices):
    """Reject synthetic addresses together, without suggesting unexamined evidence."""
    invalid = []
    for decision in choices:
        require(decision["evidence"], "每个判断须有可核对引文")
        for ev in decision["evidence"]:
            require(isinstance(ev, dict), "引文须含可核对的 source 和 quote")
            try:
                extract(history, ev["source"], ev["quote"])
            except (KeyError, TypeError, ValueError):
                invalid.append(f"{decision['id']} → {str(ev.get('source', ''))[:64]}")
    require(
        not invalid,
        f"共 {len(invalid)} 处引文未命中可用原件。仅可使用已展示的历史或参考证据中"
        "完整位置键和对应的连续原文。没有依据的判断先移出候选。请逐一核对 "
        + "、".join(invalid[:12]),
    )


def induce(s):
    needs = requirements(s)
    shared = ontology_share.registered(s.manifest)

    def check_base(base):
        if shared:
            base = ontology_share.combine(shared, base)
        names = identifiers(base["objects"])
        require(
            names and all(text(item["identity"]) and text(item["description"]) for item in base["objects"]),
            "对象应有明确身份和含义",
        )
        catalog(base, [])

    base = s.study(
        "objects",
        """
你已试做。先识别在后续项目中需要稳定区分、复用、核实、计算、关联或写入的对象和关系。把实际发生冲突的口径拆开。兼顾相互影响的多项结果要共享同一范围。不要把决策、文档、页号、流程步骤、每一列都做成对象。不得存储本项目记录、结论、具体数字、固定类别清单或客户名。
输出 {"objects":[{"id":"英文短标识","label":"中文名","identity":"同一实例由什么标识","description":"含义与边界","fields":{"属性英文短标识":["中文名","string或integer或number或boolean","计量单位或空串"]}}],"relations":[["对象id","关系中文名","对象id"]]}。
id 仅英文字母开头加字母、数字、短横线或下划线。只写对交付有用的必要属性。
""" + (ontology_share.LEARN if shared else ""),
        dict(requirements=needs, **({"sharedOntology": shared} if shared else {}),
             **s.inputs.overview(), **evidence_context(s)),
        check=check_base,
    )
    if shared:
        base = ontology_share.combine(shared, base)

    def check_choices(answer):
        choices = answer["decisions"]
        catalog(base, choices)
        _decision_evidence(s.citable, choices)
        require(text(answer["guidance"]), "请给出适用边界")

    choices = s.study(
        "decisions",
        """
对照试做与历史交付，归纳需要业务权衡、条件选择和上下游联动的决策。直接摘录和简单汇总无需强造决策。输入、结果指向已提供的业务对象；用 depends 表示有依据的上游决策依赖。条件相关不等于因果。找反例，保留信息不足时的不同分支，不将项目答案写进可复用部分。把影响不同下游的取舍分开。
当一个数量有多种口径时，写清计数对象、去重依据、排除条件、许可与合格性。保留会影响下游使用的结果、成立条件和状态，直接读取或可计算的量不必单独增加决策。用自然语言 method 呈现能指导另一模型实际出稿的判断逻辑，具体讲何时采用、何时放弃、优先级、缺值处置、连带变更和例外，解释同现象不同结果。不要只写大纲。只提炼稳定的业务含义，不能复制历史原答、数量、型号组合、位置、客户、名单或猜测为确定规范。只在 evidence 中保留原文。
只输出
{"decisions":[{"id":"英文短标识","label":"中文短名","goal":"决定什么，为什么","fields":{"属性英文名":["中文名","string",""]},"inputs":["对象id"],"outputs":["对象id"],"depends":["必须参考的决策id"],"method":"约150至300字，可直接用于新项目的规则逻辑",
"functions":[{"label":"中文名","kind":"calculation或check","statement":"可复算公式或校核条件","reads":["已提供对象id.已存在属性id"]}],
"actions":[{"label":"中文名","does":"采取的动作和触发条件","outputs":["受影响的交付结果名"]}],
"evidence":[{"source":"给定原始位置键","quote":"该位置的连续短原文"}]}],
"guidance":"交付时跨主题的通用经验，如何从输入发现需要分别处理的情形、怎样组合输出、哪些不可确定"}。
id 格式沿用对象，勿重复。每个判断引用一到两条短原文，逐字连续，忽略空白。规则与动作根据实际需要可为空数组。
evidence.source 必须逐字复制已展示的 materials、referenceMaterials 或笔记 evidence 中的历史交付、参考资料完整位置键。
quote 仅截取该位置对应文本中的连续原句。已获准的历史或参考图像可引用 visualReadings 中的 source 和 observation 连续短句，标为待复核推断。
requirements、试做稿、差异、查询结果和文件代号可供分析，均不能充当原文位置。没有原文支持的推测请保留为未证实的问题，不要编造引文或借用无关原文。""",
        {
            "requirements": needs,
            "objects": base,
            "materials": s.examples,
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
    p = {"questions": {}}
    p["goal"] = goal
    p["modules"] = {"business": {**catalog(skills["base"], skills["decisions"]), "version": "candidate"}}
    p["methods"] = methods(skills, "candidate")
    p["guidance"] = skills["guidance"]
    if skills.get("decisionNotes"):
        p["decisionNotes"] = skills["decisionNotes"]
    p["selection"] = {"definition": fingerprint(skills), "version": "candidate"}
    for r in skills.get("requirements", []):
        p["questions"]["business." + r["id"]] = {"question": r["title"], "acceptance": r["acceptance"]}
    return separate_decisions(p)


def freeze(s, skills, name):
    """Freeze a real Ko-wiki candidate, with evidence kept outside runtime context."""
    require(re.fullmatch(r"[a-z][a-z0-9-]{0,39}", name), "候选名称格式无效")
    ontology = catalog(skills["base"], skills["decisions"])
    ontology["review_required"] = True
    questions = {}
    findings = []
    citable = s.citable
    for i, d in enumerate(skills["decisions"], 1):
        key = f"choice-{i}"
        questions[key] = {"question": d["label"], "acceptance": d["goal"], "object": d["id"]}
        findings.append(
            {
                "question": key,
                "answer": d["goal"],
                "basis": "hypothesis",
                "limits": "历史资料推导，需独立验证及真实专家评审",
                "evidence": [extract(citable, ev["source"], ev["quote"]) for ev in d["evidence"]],
            }
        )
    if s.visual:
        # Input observations may locate requirements, never serve as a historical decision quote.
        citable = {**citable, **{r["source"]:r["observation"] for r in s.visual["rows"]
                                 if r["state"] == "read" and r["role"] == "input"}}
    items = s.get("turns/discover")["requirements"]
    for need, row in zip(skills.get("requirements", requirements(s)), items, strict=True):
        key = need["id"]
        questions[key] = {"question": need["title"], "acceptance": need["acceptance"]}
        citations = []
        for locator in row["sources"]:
            if locator in citable:
                excerpt = citable[locator].strip()[:80]
                if len("".join(excerpt.split())) >= 2 or "!" in locator:
                    citations.append(extract(citable, locator, excerpt))
            else:
                source = locator.split(":")[0].split("/")[0]
                if source in s.inputs.documents and (
                    re.match(r"^[^/]+/(slide|line|paragraph|page):", locator)
                    or (
                        source == locator
                        and s.inputs.documents[source]["preview"]
                        and not s.inputs.documents[source]["tables"]
                    )
                ):
                    position = (
                        locator.split("/", 1)[1]
                        if "/" in locator
                        else s.inputs.documents[source]["preview"][0]["location"]
                    )
                    raw = s.inputs.read(source, position)["text"]
                    citations.append({"ref": source, "location": position, "quote": raw.strip()[:100]})
                    continue
                match = re.search(r"(T\d+)(?:\.([A-Z]+))?$", locator)
                for table, t in s.inputs.profile.items():
                    if source == t["ref"] and (not match or match[1] == table) and t["columns"]:
                        c = match[2] if match and match[2] else next(iter(t["columns"]))
                        original = s.inputs.origin(table, 1, c)
                        citations.append({k: original[k] for k in ("ref", "location", "value")})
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
    # A numerical workbook cell is a typed value, not a quote from a sentence.
    for item in findings:
        for ev in item["evidence"]:
            if ev["location"].startswith("visual:"):
                ev["visualDigest"] = s.visual["digest"]
            if "quote" in ev and "!" in ev["location"]:
                from ...sources import locate

                value, _ = locate(s.source.get(ev["ref"])[1], ev["location"])
                if not isinstance(value, str):
                    require(str(value) == ev.pop("quote"), "数值型单元格须精确引用完整原值")
                    ev["value"] = value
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
