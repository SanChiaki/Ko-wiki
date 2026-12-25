"""Learn from historical answers. Only a reviewed, reusable projection can be released."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from . import registry
from .ontology import Catalog, require, text
from .sources import Sources, fingerprint, query, read_mapping, validate_mapping

PROTOCOLS = Path(__file__).parent / "protocols"


def init(folder: Path, project: str, goal: str, module="business"):
    require(text(project) and text(goal), "需要项目标识和交付目标")
    require(not folder.exists() or (folder.is_dir() and not any(folder.iterdir())), "请使用空目录")
    draft = {"ontology": {"module": registry.identifier(module), "objects": {}, "links": [],
                         "functions": [], "actions": []},
             "questions": {}, "guidance": "", "mappings": {}, "findings": []}
    registry.write_once(folder / "project.yaml", registry.dump({"project": project, "goal": goal}))
    registry.write_once(folder / "draft.yaml", registry.dump(draft))
    return {"project": project, "dir": str(folder), "draft": "draft.yaml"}


def brief(folder):
    goal = read_mapping(folder / "project.yaml").get("goal")
    sources = Sources(folder)
    inventory = "\n".join(f"- {ref}  {sources.metadata(ref)['role']}" for ref in sources.refs())
    return "\n\n".join([f"# 目标\n{goal}\n\n## 项目资料\n{inventory}",
                        *(PROTOCOLS.joinpath(f).read_text(encoding="utf-8")
                          for f in ("learn.md", "draft.md"))])


def check_delivery(catalog, module, definition):
    questions = definition.get("questions")
    require(isinstance(questions, dict), "questions 必须按问题 id 索引")
    for key, q in questions.items():
        registry.identifier(key)
        require(isinstance(q, dict) and text(q.get("question")) and text(q.get("acceptance")),
                f"{key} 需要 question 和 acceptance")
        require(not q.keys() - {"question", "acceptance", "object", "scope", "mapping"},
                f"{key} 交付要求中请勿夹带项目答案")
        if "object" in q:
            require(catalog._ref(module, q["object"]) in catalog.objects, f"{key} 对象不存在")
        if "scope" in q:
            require(text(q["scope"]), f"{key} 缺少范围类别")
    require(isinstance(definition.get("guidance"), str), "guidance 应为自然语言")
    mappings = definition.get("mappings")
    require(isinstance(mappings, dict), "mappings 必须按映射 id 索引")
    for key, spec in mappings.items():
        registry.identifier(key)
        validate_mapping(spec)
        if "property" in spec:
            entity, _, name = spec["property"].rpartition(".")
            prop = catalog.fields.get(catalog._ref(module, entity), {}).get(name)
            require(prop is not None, f"未知属性 {spec['property']}")
            require(prop.get("unit") == spec.get("unit"), f"映射 {key} 单位和属性不一致")
    for key, q in questions.items():
        if "mapping" in q:
            require(text(q["mapping"]) and q["mapping"] in mappings, f"{key} 映射不存在")
            if "object" in q:
                owner = catalog._ref(module, q["object"])
                require(catalog.objects[owner].get("role") != "decision", f"{key} 不能以映射直接代替决策")
                prop = mappings[q["mapping"]].get("property")
                require(not prop or catalog._ref(module, prop.rpartition(".")[0]) == owner,
                        f"{key} 映射属性不属于指定对象")


@dataclass
class Application:
    catalog: Catalog
    module: str
    selection: dict

    @property
    def delivery(self):
        return self.catalog.modules[self.module]["delivery"]

    def context(self):
        return {"selection": self.selection, "module": self.module, **self.delivery,
                "ontology": {k: {name: value for name, value in mod.items()
                                  if name in ("version", "objects", "links", "functions", "actions", "imports")}
                             for k, mod in self.catalog.modules.items()}, "methods": self.catalog.methods}


def _preview(ontology, delivery, releases):
    module = registry.identifier(ontology.get("module"))
    imports = ontology.get("imports", {})
    require(isinstance(imports, dict) and (not imports or releases), "导入模块需要 imports 和发布目录")
    base, lock = registry.resolve(releases, imports, {})
    require(module not in base.modules, "不能导入正在编辑的模块")
    catalog = Catalog({**base.modules, module: {**ontology, "version": "candidate", "delivery": delivery}}, {})
    check_delivery(catalog, module, delivery)
    return catalog, lock


def _probe(sources, mappings, blockers):
    """Test a unique matching input, without guessing versions or scope."""
    refs = sources.refs()
    checks = {}
    for key, spec in mappings.items():
        alias = spec["input"]
        choices = [r for r in refs if r.split("@")[0] == alias and sources.metadata(r)["role"] != "history"]
        if len(choices) != 1 or "$scope" in spec.get("where", {}).values():
            checks[key] = {"deferred": "请在回放时明确绑定输入版本和范围"}
            continue
        try:
            trace = query(sources, {alias: choices[0]}, spec)
            checks[key] = {"source": trace["source"], "rows": len(trace["rows"]),
                           "missing": len(trace["missing"]), "column": trace["column"],
                           "value_sha256": fingerprint(trace["value"])}
        except ValueError as exc:
            blockers.append(f"{key} 复算失败 {exc}")
            checks[key] = {"error": str(exc)}
    return checks


def preview_definition(draft, releases=None):
    """Validate the reusable definition without loading project answers or accepting evidence."""
    ontology = draft.get("ontology")
    require(isinstance(ontology, dict), "需要 ontology")
    require(not ontology.keys() - {"module", "objects", "imports", "links", "functions", "actions",
                                   "simulation_only", "review_required"}, "请只提交四类定义及模块说明")
    delivery = {"questions": draft.get("questions", {}), "mappings": draft.get("mappings", {}),
                "guidance": draft.get("guidance", "")}
    _, dependencies = _preview(ontology, delivery, releases)
    return ontology, delivery, dependencies


def inspect_draft(folder, releases=None, *, source=None):
    """The study may remain incomplete. Invalid evidence can never become a snapshot."""
    draft = read_mapping(source or folder / "draft.yaml")
    require(not draft.keys() - {"ontology", "questions", "mappings", "guidance", "findings",
                                "simulation_only", "review_required"}, "draft.yaml 含未知顶层字段")
    ontology, delivery, dependencies = preview_definition(draft, releases)
    questions = delivery["questions"]
    sources = Sources(folder)
    findings = draft.get("findings", [])
    require(isinstance(findings, list), "findings 需要列表")
    seen, blockers, review = set(), [], []
    if any(d.get("simulation_only") or d.get("review_required") for d in [draft, ontology]):
        blockers.append("模拟材料或有待评审的输入")
    for name, obj in ontology["objects"].items():
        if any(spec.get("role") == "decision" for spec in obj.get("properties", {}).values()):
            blockers.append(f"{name} 将决策角色写在属性上，请核对是否应由对象承载")
    probes = _probe(sources, delivery["mappings"], blockers)
    visual_reports = {}

    def checked(item, basis):
        if not isinstance(item, dict) or "visualDigest" not in item:
            return sources.verify(item)
        from .agent.authoring import vision

        pin = item["visualDigest"]
        require(basis == "hypothesis" and text(pin), "图像判读仅可作为待复核的假设")
        if pin not in visual_reports:
            visual_reports[pin] = vision.restore(folder, pin)
        return vision.verify(sources, item, visual_reports[pin])

    for row in findings:
        require(isinstance(row, dict) and text(row.get("question")) and row["question"] in questions,
                "发现条目应引用已定义的问题")
        key = row["question"]
        require(text(row.get("answer")) and row.get("basis") in ("observed", "hypothesis", "open"),
                f"{key} 需要历史 answer 和依据类型 basis")
        require(isinstance(row.get("evidence"), list) and row["evidence"], f"{key} 缺少原始依据")
        require(isinstance(row.get("counterevidence", []), list), f"{key} 反证需要列表")
        evidence = [checked(e, row["basis"]) for e in row["evidence"]]
        counter = [checked(e, row["basis"]) for e in row.get("counterevidence", [])]
        if row["basis"] != "observed":
            require(text(row.get("limits")), f"{key} 请保留待核原因 limits")
            blockers.append(f"{key} 仍为 {row['basis']}")
        if row.get("simulation_only") or row.get("review_required"):
            blockers.append(f"{key} 待核或仅为模拟")
        review.append({**row, "evidence": evidence, "counterevidence": counter})
        seen.add(key)
    missing = sorted(questions.keys() - seen)
    if not questions or missing:
        blockers.append(f"尚缺业务问题或证据 {missing}")
    return {"project": sources.project, "ontology": ontology, "delivery": delivery,
            "dependencies": dependencies, "findings": review, "probes": probes, "blockers": list(dict.fromkeys(blockers)),
            "complete": bool(questions) and not missing}


def check(folder, releases=None, *, source=None, freeze=None):
    study = inspect_draft(folder, releases, source=source)
    sha = fingerprint(study)
    if freeze:
        require(study["complete"], "至少提出一个交付问题，并为每个问题保留可核对的原始证据")
        path = folder / "candidates" / (registry.identifier(freeze) + ".yaml")
        registry.write_once(path, registry.dump({"sha256": sha, "study": study}))
    return {"ok": True, "complete": study["complete"], "questions": len(study["delivery"]["questions"]),
            "observations": len(study["findings"]), "release_blockers": study["blockers"],
            "mapping_checks": study["probes"], "candidate": freeze, "sha256": sha}


def snapshot(folder, name):
    data = read_mapping(folder / "candidates" / (registry.identifier(name) + ".yaml"))
    study = data.get("study")
    require(isinstance(study, dict) and data.get("sha256") == fingerprint(study),
            "候选快照内容变化，请从草稿另存一版")
    project = read_mapping(folder / "project.yaml").get("project")
    require(study.get("project") == project, "候选不属于本项目")
    return study, data["sha256"]


def select(folder, releases=None, *, candidate=None, lock=None):
    require(bool(candidate) != bool(lock), "选择单个候选或已发布锁")
    if candidate:
        study, sha = snapshot(folder, candidate)
        catalog, deps = _preview(study["ontology"], study["delivery"], releases)
        require(study["dependencies"] == deps, "候选所用依赖已变化")
        return Application(catalog, study["ontology"]["module"], {"candidate": candidate, "sha256": sha})
    require(releases is not None, "版本锁需要发布目录")
    catalog = registry.load_lock(folder, releases, lock)
    modules = [k for k, m in catalog.modules.items() if "delivery" in m]
    require(len(modules) == 1, "请锁定一个带交付要求的应用模块及其依赖")
    module = modules[0]
    check_delivery(catalog, module, catalog.modules[module]["delivery"])
    return Application(catalog, module, {"lock": lock, "sha256": fingerprint(
        {"modules": catalog.modules, "methods": catalog.methods})})


def publish(folder, releases, candidate, evaluation, version, reviewer):
    """Only the reusable part crosses the project boundary. Auth is enforced by the host."""
    from .evaluation import verify_run

    study, sha = snapshot(folder, candidate)
    require(study.get("complete") and not study["blockers"], f"候选尚未完成核对 {study['blockers']}")
    app = select(folder, releases, candidate=candidate)
    report = verify_run(folder, releases, app, evaluation)
    require(report["ok"] and not report["pending"], "须通过完整且无待核项的回放")
    sources = Sources(folder)
    for probe in study["probes"].values():
        if "source" in probe:
            original = probe["source"]
            require(sources.get(original["ref"])[0] == original, "候选复算的原资料已变化")
    for row in study["findings"]:
        for ref in row["evidence"] + row["counterevidence"]:
            meta, _ = sources.get(ref["ref"])
            require(all(ref.get(k) == v for k, v in meta.items()), "历史依据已变化")
    module = {**study["ontology"], "delivery": study["delivery"], "candidate_sha256": sha,
              "evaluation_sha256": fingerprint(report)}
    return registry.release_module(releases, module, version, reviewer, expected=study["dependencies"])
