"""Version-bound project facts. No interview cards, model or ordering engine at runtime."""
from __future__ import annotations

from collections import defaultdict
from graphlib import CycleError, TopologicalSorter
from pathlib import Path

import yaml

from . import registry
from .core import Problem
from .ontology import Catalog, qualify, require, text, values_match

PENDING = ("draft", "assumed")
APPROVED = ("confirmed", "settled")
Key = tuple[str, str]


def scope_of(row: dict) -> tuple[str, str]:
    scope = row.get("scope")
    if scope is None and text(row.get("site")):
        return ("site", row["site"])
    if isinstance(scope, dict) and text(scope.get("kind")) and text(scope.get("id")):
        return (scope["kind"], scope["id"])
    return ("", "")


def evidence_of(row):
    return row.get("evidence") if isinstance(row.get("evidence"), list) else []


def read_records(folder: Path):
    for path in sorted((folder / "records").glob("*.yaml")):
        try:
            yield path, registry.read_yaml(path.read_text(encoding="utf-8"))
        except (OSError, ValueError, yaml.YAMLError) as exc:
            yield path, exc


class Book:
    """One row per revision. Identity and all edges are scoped to a project."""

    def __init__(self, folder: Path, releases: Path | None = None, *, strict=True,
                 legacy_options=None, project=None, extra=()):
        self.folder, self.releases, self.strict = folder, releases, strict
        self.problems: list[Problem] = []
        self.rows: dict[Key, dict] = {}
        self.paths: dict[Key, str] = {}
        self.catalogs: dict[Key, Catalog] = {}
        self.versions: dict[str, Catalog] = {}
        self.premises: dict[Key, set[Key]] = {}
        self.replaces: dict[Key, Key] = {}
        self.retired: set[Key] = set()
        self.stale: set[Key] = set()
        self.pending: set[Key] = set()
        self.invalid: set[Key] = set()
        self.legacy_options = legacy_options
        for path, data in [*read_records(folder), *extra]:
            where = f"records/{path.name}"
            if isinstance(data, Exception) or not isinstance(data, dict) or not isinstance(data.get("records"), list):
                self.problems.append(Problem("error", "record-yaml", where, f"需要 project 和 records 列表，{data!s}"[:240]))
                continue
            pid = data.get("project")
            if not text(pid):
                self.problems.append(Problem("error" if strict else "warning", "record-project", where, "缺少项目代号 project"))
                pid = "?" + path.name
            if project is not None and project != pid:
                continue
            for i, row in enumerate(data["records"], 1):
                if not isinstance(row, dict) or not text(row.get("id")):
                    self.problems.append(Problem("error", "record-field", where, f"records[{i}] 缺少文本 id"))
                    continue
                key = (str(pid), row["id"])
                if key in self.rows:
                    self.invalid.add(key)
                    self.problems.append(Problem("error", "record-id", where,
                                                 f"{pid}/{row['id']} 与 {self.paths[key]} 的记录重复"))
                    continue
                self.rows[key] = {**row, "lock": row.get("lock", data.get("lock"))}
                self.paths[key] = where
        for key, row in self.rows.items():
            self._validate(key, row)
        self._history()

    def _issue(self, key, code, message, level=None):
        if level != "info":
            self.invalid.add(key)
        self.problems.append(Problem(level or ("error" if self.strict else "warning"), "record-" + code,
                                     self.paths[key], f"{key[0]}/{key[1]} {message}"))

    def _validate(self, key, row):
        dec, chosen, status = row.get("decision"), row.get("chose"), row.get("status")
        scope = scope_of(row)
        if not scope[0] or (scope[0] == "project" and scope[1] != key[0]) or (
                "site" in row and scope != ("site", row["site"])):
            self._issue(key, "scope", "请写清一致的 scope.kind 和 scope.id，或旧格式 site")
        if row.get("project", key[0]) != key[0]:
            self._issue(key, "project", "记录内项目代号与文件不一致", "error")
        if not text(dec):
            self._issue(key, "decision", "缺少决策对象")
            return
        old = self.legacy_options is not None and not row.get("lock") and "." not in dec
        if status not in (("settled", "assumed") if old else ("draft", "confirmed", "revoked")):
            self._issue(key, "status", f"无效状态 {status}", "error")
        if status in APPROVED + ("revoked",) and not text(row.get("settled_by" if old else "reviewed_by")):
            self._issue(key, "field", "缺少确认主体", "error")
        review = row.get("review") or {}
        if review and (not isinstance(review, dict) or review.get("verdict") not in ("accepted", "edited", "rejected")):
            self._issue(key, "review", "无效 review.verdict", "error")
        elif review.get("verdict") == "rejected" and status in APPROVED:
            self._issue(key, "review", "驳回的建议不能作为生效结论")
        if old:
            if not text(row.get("source")):
                self._issue(key, "source", "缺少来源 source")
            if dec not in self.legacy_options:
                self._issue(key, "decision", f"没有已确认的决策 {dec}")
            elif not text(chosen) or chosen not in self.legacy_options[dec]:
                self._issue(key, "choice", f"缺少或未知的候选动作 {chosen}")
            return

        if not text(row.get("rationale")):
            self._issue(key, "rationale", "请说明理由 rationale")
        evidence = evidence_of(row)
        if not evidence or not all(isinstance(e, dict) and all(text(e.get(k)) for k in
                                   ("source", "version", "location")) for e in evidence):
            self._issue(key, "source", "evidence 需要 source、version 和 location")
        for field in ("assumptions", "uncertainties", "methods"):
            values = row.get(field, [])
            if not isinstance(values, list) or not all(text(v) for v in values):
                self._issue(key, "field", f"{field} 必须是文本列表")
        lock = row.get("lock")
        if not text(lock) or not self.releases:
            self._issue(key, "lock", "需要项目版本锁 lock 和 --registry")
            return
        try:
            if lock not in self.versions:
                self.versions[lock] = registry.load_lock(self.folder, self.releases, lock)
        except (ValueError, OSError, yaml.YAMLError) as exc:
            self._issue(key, "lock", str(exc), "error")
            return
        catalog = self.catalogs[key] = self.versions[lock]
        if catalog.objects.get(dec, {}).get("role") != "decision":
            self._issue(key, "decision", f"{dec} 不是版本锁中的决策对象")
            return
        allowed = {f"{name}@{m['version']}" for name, m in catalog.methods.items() if dec in m["applies_to"]}
        if isinstance(row.get("methods"), list):
            for name in row["methods"]:
                if not text(name) or name not in allowed:
                    self._issue(key, "method", f"未知或不适用的 Method {name}")
        for item in evidence:
            if not isinstance(item, dict):
                continue
            if item.get("project", key[0]) != key[0]:
                self._issue(key, "project", "证据属于其他项目")
            if "property" in item:
                prop = item["property"]
                obj, _, field = prop.rpartition(".") if text(prop) else ("", "", "")
                spec = catalog.fields.get(obj, {}).get(field)
                if spec is None:
                    self._issue(key, "evidence", f"未知证据属性 {prop}")
                elif item.get("value") is not None:
                    if spec.get("unit") and spec["unit"] != item.get("unit"):
                        self._issue(key, "unit", f"{prop} 需要单位 {spec['unit']}")
                    if not values_match(item["value"], spec.get("type")):
                        self._issue(key, "evidence", f"{prop} 取值类型错误")
        if status == "revoked":
            if not text(row.get("supersedes")) or row.get("result") or chosen:
                self._issue(key, "revision", "撤销需要 supersedes，不能产生新的业务结果")
            return
        options = catalog.binding(dec, "actions")
        if options or chosen:
            if not text(chosen) or qualify(dec.split(".")[0], chosen) not in options:
                self._issue(key, "choice", f"未在 {dec} 中声明的动作 {chosen}")
        result = row.get("result")
        if not isinstance(result, dict):
            self._issue(key, "result", "缺少 result 映射")
            return
        fields = catalog.fields[dec]
        for field in result.keys() - fields.keys():
            self._issue(key, "result", f"{dec} 未定义 {field}")
        for field, spec in fields.items():
            value = result.get(field)
            if value is None:
                if spec.get("required"):
                    self._issue(key, "result", f"缺少 {field}")
            elif not values_match(value, spec.get("type")):
                self._issue(key, "result", f"{field} 类型不符")

    def _slot(self, key):
        row = self.rows[key]
        return key[0], str(row.get("decision")), scope_of(row)

    def _history(self):
        graph = {}
        for key, row in self.rows.items():
            premises = row.get("premises", [])
            if not isinstance(premises, list) or not all(text(p) for p in premises):
                self._issue(key, "premise", "premises 只能引用本项目的记录号列表")
                premises = []
            deps = self.premises[key] = set()
            for rid in premises:
                upstream = (key[0], rid)
                if upstream not in self.rows:
                    self._issue(key, "premise", f"本项目内不存在前提 {rid}")
                else:
                    deps.add(upstream)
            graph[key] = set(deps)
            previous = row.get("supersedes")
            if previous is not None:
                old = (key[0], str(previous))
                if not text(previous) or old not in self.rows or self._slot(old) != self._slot(key):
                    self._issue(key, "revision", "替代项须引用本项目同一决策、同一作用域的记录")
                    continue
                if row.get("status") == "revoked" and self.rows[old].get("status") not in APPROVED:
                    self._issue(key, "revision", "只能撤销已确认的决定")
                self.replaces[key] = old
                graph[key].add(old)
        sorter = TopologicalSorter(graph)
        try:
            sorter.prepare()
        except CycleError:
            # get_ready still yields independent components. Isolate the affected
            # records, including descendants, without disabling other projects.
            pass
        order = []
        while sorter.is_active():
            ready = sorter.get_ready()
            order.extend(ready)
            sorter.done(*ready)
        for key in sorted(graph.keys() - set(order)):
            self._issue(key, "cycle", "前提或替代关系成环，或依赖循环中的记录")
        for key in reversed(order):
            if key in self.replaces and (key in self.retired or self.rows[key].get("status") not in PENDING):
                self.retired.add(self.replaces[key])
        active = {}
        for key in order:
            if key not in self.retired and self.rows[key].get("status") in APPROVED + ("revoked",):
                slot = self._slot(key)
                if slot in active:
                    self.invalid.add(active[slot])
                    self._issue(key, "conflict", f"与 {active[slot][1]} 冲突，请通过 supersedes 明确替代关系")
                active[slot] = key
        for key in order:
            row, deps = self.rows[key], self.premises[key]
            if row.get("status") in PENDING:
                self.pending.add(key)
                if key not in self.retired:
                    self._issue(key, "assumed", "待确认", "info")
            if deps & self.pending:
                self.pending.add(key)
                if key not in self.retired:
                    assumed = "、".join(sorted(k[1] for k in deps & self.pending))
                    self._issue(key, "rests-on", f"以假定的 {assumed} 为前提",
                                "error" if self.strict and row.get("status") in APPROVED else "info")
            if deps & (self.retired | self.stale | self.invalid) or any(self.rows[k].get("status") == "revoked" for k in deps):
                self.stale.add(key)
                if key not in self.retired and row.get("status") != "revoked":
                    self._issue(key, "stale", "前提已经撤销、被取代或需要复核")

    def affected(self, project: str, *, record=None, source=None) -> list[str]:
        """Direct and indirect dependents, including historical rows, within one project."""
        roots = {(project, record)} if record is not None else {
            key for key, row in self.rows.items() if key[0] == project and
            any(isinstance(e, dict) and e.get("source") == source for e in evidence_of(row))}
        require(roots and roots <= self.rows.keys(), "未找到指定的记录或证据")
        children = defaultdict(set)
        for key, deps in self.premises.items():
            for parent in deps:
                children[parent].add(key)
        seen, todo = set(), list(roots)
        while todo:
            key = todo.pop()
            if key not in seen:
                seen.add(key)
                todo.extend(children[key])
        return sorted(key[1] for key in seen)

    def current(self, key):
        return (key in self.catalogs and self.rows[key].get("status") == "confirmed"
                and key not in self.retired | self.stale | self.pending | self.invalid
                and not any(p.code == "record-yaml" for p in self.problems))

    def describe(self, key):
        require(key in self.rows, "找不到指定的项目记录")
        return {"project": key[0], "record": self.rows[key], "effective": self.current(key),
                "superseded": key in self.retired, "needs_review": key in self.stale or key in self.pending}

    def export(self, project, lock, scope, output):
        """Provide the same projected values and citations to downstream consumers."""
        catalog = registry.load_lock(self.folder, self.releases, lock)
        types = {info["object"] for info in catalog.discover(output)}
        require(types, f"没有为 {output} 声明决策来源")
        results = []
        for key, row in self.rows.items():
            if (key[0] != project or row.get("decision") not in types or row.get("lock") != lock
                    or scope_of(row) != scope or not self.current(key)):
                continue
            if row.get("chose"):
                selected = qualify(row["decision"].split(".")[0], row["chose"])
                if output not in catalog.objects and output not in catalog.actions[selected].get("outputs", []):
                    continue
            results.append(self.describe(key))
        require({r["record"]["decision"] for r in results} == types,
                f"{output} 缺少对应范围内已确认且有效的决策，请先复核")
        return {"output": output, "lock": lock, "records": results}


def append(folder, releases, project, record, *, host=None, actor=None):
    """Validate an immutable revision. CLI callers can only propose drafts.

    Confirmation and revocation require explicit host authorization. Invalidating
    a premise may intentionally leave downstream records flagged for review.
    """
    require(text(project) and isinstance(record, dict) and text(record.get("id")), "需要项目代号和记录号")
    key = project, record["id"]
    path = folder / "records" / (registry.digest(registry.dump(list(key)).encode()) + ".yaml")
    data = {"project": project, "records": [record]}
    path.parent.mkdir(parents=True, exist_ok=True)
    writer = path.parent / ".writing"
    with writer.open("x", encoding="utf-8"):
        try:
            book = Book(folder, releases, project=project, extra=[(path, data)])
            errors = [str(p) for p in book.problems if p.level == "error" and
                      (p.where == book.paths.get(key) or p.code not in ("record-stale", "record-rests-on"))]
            require(not errors, "\n".join(errors))
            require(key not in book.retired, "不能追加已被取代的记录")
            if record.get("status") != "draft":
                require(host is not None and text(actor) and actor == record.get("reviewed_by"),
                        "确认或撤销须由宿主授权，确认主体须匹配")
                host.validate(book, key, actor, record["status"])
            registry.write_once(path, registry.dump(data))
        finally:
            writer.unlink(missing_ok=True)
    return path
