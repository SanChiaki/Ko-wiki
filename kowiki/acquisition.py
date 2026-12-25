"""Project-local DORA proposals. Cards are acquisition evidence, never a runtime plan."""
from __future__ import annotations

import shutil
import tempfile
from copy import deepcopy
from pathlib import Path

import yaml

from . import dora
from ._files import publish_directory
from .ontology import local, names, qualify, require, text
from .registry import digest, dump, identifier


def _stable(value) -> str:
    return digest(yaml.safe_dump(value, sort_keys=True, allow_unicode=True).encode())


def _source(card, section, item, key) -> dict:
    return {
        "card": card["id"], "revision": _stable(card), "section": section, "item": key,
        "confirmed_by": card["confirmed_by"], "confirmed_on": str(card["confirmed_on"]),
        **{k: item[k] for k in ("basis", "ref", "verdict", "was", "note") if k in item},
    }


def _method(card, module, oid, review) -> str:
    """Keep advice readable. The project review file retains the verbatim evidence."""
    meta = {"id": card["id"], "type": "method", "module": module, "applies_to": [qualify(module, oid)],
            "title": card["decision"], "source_card": card["id"], "revision": _stable(card)}
    if review:
        meta["review_required"] = review
    lines = [f"# {card['decision']}", "", str(card.get("done_when") or "")]

    def paragraph(title, value):
        if value:
            lines.extend(["", f"## {title}", "", str(value)])

    paragraph("判断思路", card.get("method"))
    paragraph("目标", card.get("goal"))
    paragraph("需要沟通的对象", card.get("persuade"))
    paragraph("参考原则", card.get("principle"))
    if card.get("depends_on"):
        paragraph("上游依据", _describe(card["depends_on"]))
    for obj in dora._live(card.get("objects")):
        keys = [f"- {k['name']} {k.get('unit') or ''}　{k.get('source') or ''}".rstrip()
                for k in obj.get("keys") or []]
        paragraph(f"核对{obj['name']}", "\n".join(keys + [str(obj.get("note") or "")]).strip())
    for rel in dora._live(card.get("relations")):
        if rel["level"] == "project":
            continue
        details = [rel["statement"]]
        for key, label in (("applies_when", "适用条件"), ("exceptions", "例外"), ("note", "理由"),
                           ("ref", "出处")):
            if rel.get(key):
                details.append(f"{label}　{_describe(rel[key])}")
        title = {"preference": "取舍", "hard": "约束", "calculation": "计算口径"}[rel["kind"]]
        paragraph(title, "\n\n".join(details))
    for _, act in dora.action_ids(card):
        paragraph("可选处理", f"{act['when']}，{act['do']}。\n\n{act.get('note') or ''}".strip())
    for example in card.get("examples") or []:
        paragraph(f"案例 {example['case']}", _describe({k: v for k, v in example.items() if k != "case"}))
    paragraph("待核实", _describe(card.get("open_questions")))
    return f"---\n{dump(meta)}---\n\n" + "\n".join(lines).strip() + "\n"


def _describe(value) -> str:
    if isinstance(value, dict):
        return "\n".join(f"- {k}　{_describe(v)}" for k, v in value.items())
    if isinstance(value, list):
        return "\n".join(f"- {_describe(v)}" for v in value)
    return str(value) if value is not None else ""


class Proposal:
    """Convert reviewed statements into candidate business definitions."""

    def __init__(self, module, base):
        self.module = identifier(module)
        self.issues, self.notes, self.local_rules = [], [], []
        self.methods, self.provenance = {}, {}
        self.types = {}
        self.objects = deepcopy(base.get("objects", {}))
        self.links = list(base.get("links") or [])
        self.imports = base.get("imports") or {}
        self.functions, self.actions = {}, {}
        self.originals = {"ontology": base}
        if any(source.get("simulation_only") for source in self.originals.values()):
            self.issues.append("输入含模拟材料，不能用于正式发布")
        self.aliases = dora._class_lookup(self.objects)
        self.seen = set()

    def _link(self, name, start, end, **extra):
        for link in self.links:
            if (link["name"], link["from"], link["to"], link.get("as_role")) != (
                    name, start, end, extra.get("as_role")):
                continue
            if any(link.get(k) != v for k, v in extra.items()):
                self.issues.append(f"关系 {start} → {end} ({name}) 与已有定义或限定条件不同")
            return
        self.links.append({"name": name, "from": start, "to": end, **extra})

    def _input(self, card, obj, oid, roles):
        cls = roles[dora._norm(obj["name"])]
        fields_read = {k["name"]: k.get("unit") or None for k in obj.get("keys") or []}
        self._link("assesses", oid, cls, role="input", as_role=obj["name"], fields=fields_read)
        if "." in cls:  # imported definition belongs to its owner
            return
        if cls not in self.objects:
            self.notes.append(f"提议新增对象 {cls}，核对它的身份和粒度")
        fields = self.objects.setdefault(cls, {}).setdefault("properties", {})
        for k in obj.get("keys") or []:
            name, unit = k["name"], k.get("unit")
            if name in fields and unit and fields[name].get("unit") not in (unit, None, ""):
                self.issues.append(f"{card['id']} 的 {cls}.{name} 单位不一致，请核对")
            if name not in fields and dora._norm(name) not in dora._properties(self.objects, cls):
                fields[name] = {"unit": unit} if unit else {}
                self.notes.append(f"提议新增属性 {cls}.{name}")

    def add(self, card):
        cid = identifier(card["id"])
        oid = local(card.get("object_type") or cid)
        require(oid not in self.seen, f"两张卡指向同一个决策 {oid}，请先合并访谈意见")
        self.seen.add(oid)
        self.types[cid] = oid
        before = len(self.issues)
        if card.get("simulation_only") or any(source.get("simulation_only") for source in self.originals.values()):
            self.issues.append(f"{cid} 是模拟访谈，不能用于正式发布")
        if oid in self.objects and self.objects[oid].get("role") != "decision":
            raise ValueError(f"决策 {oid} 与现有资源同名，请指定独立的 object_type")
        previous = self.objects.get(oid, {})
        self.objects[oid] = obj = {
            **previous, "role": "decision", "description": card["decision"],
            **({"label": card["label"]} if text(card.get("label")) else {}),
            "properties": card.get("result_properties") or previous.get("properties")
                          or {"conclusion": {"type": "string", "required": True}},
            "actions": [], "functions": [], "source_card": cid,
        }
        self.provenance[cid] = {"revision": _stable(card), "card": card}
        for section in dora.SECTIONS:
            for item in card.get(section) or []:
                if item.get("basis") in ("doc", "case") and not text(item.get("ref")):
                    self.issues.append(f"{cid} 的 {section} 缺少来源 ref")

        roles = dora._card_roles(card, self.aliases)

        def role(name):
            ref = roles.get(dora._norm(name))
            require(ref, f"{cid} 引用了不存在或已移除的对象 {name}")
            return ref

        def to_props(values):
            return [f"{role(v.partition('.')[0])}.{v.partition('.')[2]}" for v in values or []]

        for entry in dora._live(card.get("objects")):
            self._input(card, entry, oid, roles)
        for link in dora._live(card.get("links")):
            self._link(link["link"], role(link["from"]), role(link["to"]),
                       **{k: link[k] for k in ("qualification", "cardinality") if k in link})
        for target in names(card.get("impacts", []), "impacts"):
            self._link("informs", oid, target, role="output")

        by_statement, by_id = {}, {}
        for rel in dora._live(card.get("relations")):
            reads = to_props(rel.get("properties"))
            for field in names(rel.get("result_inputs", []), "result_inputs"):
                require(field in obj["properties"], f"{cid} 未定义结果属性 {field}")
                reads.append(f"{oid}.{field}")
            content = {k: rel.get(k) for k in ("statement", "kind", "level", "applies_when", "exceptions")}
            content["reads"] = reads
            key = local(rel.get("id") or "r-" + _stable(content)[:16])
            require(key not in by_id, f"{cid} 的关系标识重复 {key}")
            fid = f"{cid}-{key}"
            by_id[key] = fid
            by_statement.setdefault(rel["statement"], []).append(fid)
            source = _source(card, "relations", rel, key)
            if rel["level"] == "project":
                self.local_rules.append({"source": source, "constraint": rel})
                continue
            if rel["kind"] == "preference":
                continue
            require(fid not in self.functions, f"规则标识冲突 {fid}")
            self.functions[fid] = {
                "id": fid, **content, "kind": "check" if rel["kind"] == "hard" else "calculation",
                **({"label": rel["label"]} if text(rel.get("label")) else {}),
                "source": source,
            }
            if "returns" in rel:
                field = rel["returns"]
                require(text(field) and field in obj["properties"], f"{cid} 未定义返回属性 {field}")
                self.functions[fid]["returns"] = f"{oid}.{field}"
            obj["functions"].append(fid)
        for _, action in dora.action_ids(card):
            aid = local(action.get("id") or cid + "-" + _stable(action["do"])[:16])
            criteria = []
            for token in action.get("requires") or []:
                matches = [by_id[token]] if token in by_id else by_statement.get(token, [])
                if len(matches) != 1 or matches[0] not in self.functions:
                    self.issues.append(f"{cid}/{aid} 的提交条件 {token} 不唯一、未定义或仅适用于项目，须先处理")
                    continue
                criteria.append(matches[0])
            item = {"id": aid, "does": action["do"], "criteria": criteria,
                    "edits": to_props(action.get("edits")), "creates": action.get("adds") or [],
                    "uses": action.get("equipment") or [], "outputs": action.get("writes") or [],
                    "only_outputs": bool(action.get("only_outputs"))}
            existing = self.actions.setdefault(aid, {**item, "sources": []})
            if any(existing[k] != v for k, v in item.items()):
                self.issues.append(f"{cid} 的动作 {aid} 有不同定义，请拆分或统一")
            existing["sources"].append(_source(card, "actions", action, aid))
            obj["actions"].append(aid)

        self.methods[cid] = _method(card, self.module, oid, self.issues[before:])

    def render(self) -> dict[str, str]:
        base = self.originals["ontology"]
        for kind, target in (("functions", self.functions), ("actions", self.actions)):
            for item in base.get(kind, []):
                key = item["id"]
                if key in target and item != target[key]:
                    self.issues.append(f"{kind} {key} 与已有定义有差异，须核对")
                target.setdefault(key, item)
        for cid, evidence in self.provenance.items():
            for upstream in evidence["card"].get("depends_on") or []:
                source = self.types.get(upstream["card"])
                if source:
                    self._link("uses_result", self.types[cid], source, role="input", takes=upstream.get("takes"))
                else:
                    self.notes.append(f"{cid} 使用 {upstream['card']} 的结果，可在下次访谈或项目内核对")
        if base.get("review_required"):
            self.issues.extend(names(base["review_required"], "review_required"))
        if not self.objects:
            self.issues.append("没有可用定义，检查卡片的确认状态")
        onto = {**base, "module": self.module, "imports": self.imports,
                "objects": self.objects, "links": self.links,
                "functions": list(self.functions.values()), "actions": list(self.actions.values())}
        if self.issues:
            onto["review_required"] = self.issues
        review = {"inputs": self.originals, "confirmed": self.provenance, "project_only": self.local_rules}
        report = [
            f"# {self.module} 本体提案", "",
            f"确认卡 {len(self.provenance)} 张，Method {len(self.methods)} 篇，项目限定条目 {len(self.local_rules)} 项。",
            "原始版本、专家逐条改判、移除理由留在项目 review.yaml。发布前检查来源与脱敏范围。",
            "", "## 发布前须处理", "", *[f"- {s}" for s in self.issues or ["无阻断项，仍需人工审核"]],
            "", "## 对齐提示", "", *[f"- {s}" for s in self.notes or ["无"]],
        ]
        if self.local_rules:
            report += ["", "项目限制和例外详见 project-notes.md。宿主须在项目内核对，禁止直接提升为通用规则。"]
        files = {"ontology.yaml": dump(onto), "review.yaml": dump(review),
                 "report.md": "\n".join(report) + "\n"}
        if self.local_rules:
            files["project-notes.md"] = "# 项目限定知识\n\n" + _describe(self.local_rules) + "\n"
        files.update({f"methods/{key}.md": page for key, page in self.methods.items()})
        return files


def propose(folder: Path, module: str | None = None) -> dict[str, str]:
    """No writes. All files in the result are local candidates for review."""
    base = dora._read_yaml(folder / dora.APPROVED)
    require(not module or module == base.get("module", module), "模块名与现有定义不同，请先核对所有权")
    proposal = Proposal(module or base.get("module", "business"), base)
    for path, card in dora.load(folder):
        errors = [str(p) for p in dora.check_card(path, card) if p.level == "error"]
        if errors or not isinstance(card, dict):
            raise ValueError("\n".join(errors))
        if card.get("status") == "confirmed":
            proposal.add(card)
    return proposal.render()


def write_proposal(target: Path, files: dict[str, str]) -> None:
    """Never overwrite approved data, previous proposals or a reviewer's edits."""
    if target.exists():
        require(target.is_dir() and all((target / name).is_file() and
                (target / name).read_text(encoding="utf-8") == content for name, content in files.items())
                and {p.relative_to(target).as_posix() for p in target.rglob("*") if p.is_file()} == set(files),
                f"{target} 中有其他内容，请用 --out 指定新的评审目录")
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(dir=target.parent))
    try:
        for name, content in files.items():
            path = tmp / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        publish_directory(tmp, target)
    finally:
        if tmp.exists():
            shutil.rmtree(tmp)
