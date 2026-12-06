"""Loading the knowledge base: ontology (TBox/RBox) + notes (ABox).

Nothing here calls an LLM or the network. Loading never raises on bad content;
it records problems so that `validate` can report all of them at once.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

FRONTMATTER = re.compile(r"\A---\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n(.*))?\Z", re.S)
WIKILINK = re.compile(r"(!?)\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")
# An embed such as ![[chart.webp]] shows a file, not a note: it is not a link to another page.
FILE_EMBED = re.compile(r"\.(?!md$)[A-Za-z0-9]{1,5}$")
ID_PATTERN = re.compile(r"^[a-z0-9][a-z0-9-]*$")

ONTOLOGY_PATH = "schema/ontology.yaml"
LOCAL_PATH = "schema/local.yaml"
LOCAL_SECTIONS = {"domains": dict, "types": dict, "relations": dict, "defined_classes": dict, "rules": list, "disjoint": list}
WIKI_DIR = "wiki"
DERIVED_DIR = "derived"
INFERRED_PATH = "derived/inferred.yaml"
INDEX_PATH = "derived/index.md"
PROPOSALS_DIR = "proposals"
SKIP_NAMES = {"README.md"}
RAW_DIR = "raw"
LARGE_DIR = "raw/large"  # big originals: kept on disk and in backups, never in git


@dataclass
class Problem:
    level: str  # "error" | "warning" | "info"
    code: str
    where: str
    message: str

    def as_dict(self) -> dict:
        return {"level": self.level, "code": self.code, "where": self.where, "message": self.message}

    def __str__(self) -> str:
        return f"[{self.level}] {self.where}: {self.message} ({self.code})"


@dataclass
class Note:
    id: str
    path: Path
    meta: dict
    body: str
    types: list[str] = field(default_factory=list)  # primary type first, then `also`
    domains: list[str] = field(default_factory=list)
    edges: list[tuple[str, str, str]] = field(default_factory=list)  # (relation, target, comment)

    @property
    def title(self) -> str:
        return str(self.meta.get("title") or self.id)

    @property
    def type(self) -> str:
        return self.types[0] if self.types else ""

    def links(self) -> list[str]:
        """Targets of [[wikilinks]] in the body, in order, de-duplicated."""
        seen: dict[str, None] = {}
        for m in WIKILINK.finditer(self.body):
            target = m.group(2).strip()
            if m.group(1) and FILE_EMBED.search(target):
                continue
            seen.setdefault(target, None)
        return list(seen)


def as_list(value) -> list:
    if value is None:
        return []
    return list(value) if isinstance(value, (list, tuple)) else [value]


class Ontology:
    def __init__(self, data: dict):
        self.data = data if isinstance(data, dict) else {}
        self.shape_errors: list[str] = []
        self.types: dict = self._section("types", dict, dict)
        self.relations: dict = self._section("relations", dict, dict)
        self.domains: dict = self._section("domains", dict, dict)
        self.rules: list = self._section("rules", list, dict)
        self.disjoint: list = self._section("disjoint", list, list)
        self.defined_classes: dict = self._section("defined_classes", dict, dict)
        self.governance: dict = self._section("governance", dict, None)

    def _section(self, key: str, shape: type, item_shape: type | None):
        """Return the section if it has the expected shape, else an empty one (and remember why).

        Items that are null are treated as empty; items of the wrong shape are dropped.
        """
        value = self.data.get(key)
        if value is None:
            return shape()
        if not isinstance(value, shape):
            self.shape_errors.append(f"{key} 的格式不对，应为{'映射' if shape is dict else '列表'}")
            return shape()
        if item_shape is None:
            return value
        if shape is dict:
            clean = {}
            for name, item in value.items():
                if item is None:
                    item = item_shape()
                if isinstance(item, item_shape):
                    clean[str(name)] = item
                else:
                    self.shape_errors.append(f"{key}.{name} 的格式不对")
            return clean
        clean = [item for item in value if isinstance(item, item_shape)]
        if len(clean) != len(value):
            self.shape_errors.append(f"{key} 里有格式不对的条目")
        return clean

    def ancestors(self, type_id: str) -> list[str]:
        """The type itself followed by its parents, root last. Cycle-safe."""
        chain: list[str] = []
        current = type_id
        while current in self.types and current not in chain:
            chain.append(current)
            current = (self.types[current] or {}).get("parent")
        return chain

    def is_a(self, type_id: str, target: str) -> bool:
        return target in self.ancestors(type_id)

    def matches(self, types: list[str], allowed) -> bool:
        """True if any of the note's types is (a subtype of) one of `allowed`. Empty = anything."""
        allowed = as_list(allowed)
        if not allowed:
            return True
        return any(self.is_a(t, a) for t in types for a in allowed)

    def top_level(self) -> list[str]:
        return [t for t, spec in self.types.items() if not (spec or {}).get("parent")]

    def type_label(self, type_id: str) -> str:
        return (self.types.get(type_id) or {}).get("label") or type_id

    def relation_label(self, rel: str) -> str:
        return (self.relations.get(rel) or {}).get("label") or rel


class KB:
    """A knowledge base rooted at a directory containing schema/ and wiki/."""

    def __init__(self, root: str | Path = "."):
        self.root = Path(root)
        self.problems: list[Problem] = []
        self.ontology = self._load_ontology()
        self.notes: dict[str, Note] = {}
        self._load_notes()

    # -- loading ---------------------------------------------------------
    def _load_ontology(self) -> Ontology:
        path = self.root / ONTOLOGY_PATH
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            self.problems.append(Problem("error", "ontology-missing", ONTOLOGY_PATH, "找不到本体文件"))
            return Ontology({})
        except yaml.YAMLError as exc:
            self.problems.append(Problem("error", "ontology-yaml", ONTOLOGY_PATH, f"YAML 解析失败：{exc}"))
            return Ontology({})
        if not isinstance(data, dict):
            self.problems.append(Problem("error", "ontology-yaml", ONTOLOGY_PATH, "本体文件的顶层必须是映射"))
            return Ontology({})
        self._merge_local(data)
        onto = Ontology(data)
        self.problems += [Problem("error", "ontology-shape", ONTOLOGY_PATH, m) for m in onto.shape_errors]
        return onto

    def _merge_local(self, data: dict) -> None:
        """Lay this knowledge base's own additions (schema/local.yaml) over the standard ontology.

        The standard file is replaced when the tools are upgraded; local.yaml is never touched by an upgrade.
        """
        try:
            local = yaml.safe_load((self.root / LOCAL_PATH).read_text(encoding="utf-8"))
        except FileNotFoundError:
            return
        except yaml.YAMLError as exc:
            self.problems.append(Problem("error", "ontology-yaml", LOCAL_PATH, f"YAML 解析失败：{exc}"))
            return
        if local is None:
            return
        if not isinstance(local, dict):
            self.problems.append(Problem("error", "ontology-yaml", LOCAL_PATH, "文件的顶层必须是映射"))
            return
        for key, value in local.items():
            shape = LOCAL_SECTIONS.get(key)
            if shape is None:
                self.problems.append(Problem("error", "ontology-shape", LOCAL_PATH, f"这里不能写 {key}，只能写：{'、'.join(LOCAL_SECTIONS)}"))
            elif value is None:
                continue
            elif not isinstance(value, shape) or not isinstance(data.get(key) or shape(), shape):
                self.problems.append(Problem("error", "ontology-shape", LOCAL_PATH, f"{key} 的格式不对"))
            elif shape is dict:
                data[key] = {**(data.get(key) or {}), **value}
            else:
                data[key] = [*(data.get(key) or []), *value]

    def note_files(self) -> list[Path]:
        wiki = self.root / WIKI_DIR
        if not wiki.is_dir():
            return []
        return sorted(
            p for p in wiki.rglob("*.md")
            if p.name not in SKIP_NAMES and not p.name.startswith("_")
        )

    def rel(self, path: Path) -> str:
        return path.relative_to(self.root).as_posix()

    def _load_notes(self) -> None:
        for path in self.note_files():
            where = self.rel(path)
            match = FRONTMATTER.match(path.read_text(encoding="utf-8"))
            if not match:
                self.problems.append(Problem("error", "frontmatter-missing", where, "缺少 YAML frontmatter（文件须以 --- 开头）"))
                continue
            try:
                meta = yaml.safe_load(match.group(1))
            except yaml.YAMLError as exc:
                self.problems.append(Problem("error", "frontmatter-yaml", where, f"frontmatter 解析失败：{exc}"))
                continue
            if not isinstance(meta, dict):
                self.problems.append(Problem("error", "frontmatter-yaml", where, "frontmatter 必须是键值对"))
                continue
            note_id = str(meta.get("id") or path.stem)
            note = Note(id=note_id, path=path, meta=meta, body=match.group(2) or "")
            note.types = [str(t) for t in as_list(meta.get("type")) + as_list(meta.get("also"))]
            note.domains = [str(d) for d in as_list(meta.get("domain"))]
            relations = meta.get("relations")
            if relations is None:
                relations = {}
            if not isinstance(relations, dict):
                self.problems.append(Problem("error", "relations-shape", where, "relations 必须是“关系名: [目标列表]”的映射"))
                relations = {}
            for rel_name, targets in relations.items():
                for target in as_list(targets):
                    comment = ""
                    if isinstance(target, dict):
                        comment = str(target.get("note") or "")
                        target = target.get("to")
                    if not isinstance(target, str) or not target:
                        self.problems.append(Problem("error", "relation-target-shape", where, f"关系 {rel_name} 的目标必须是笔记 id，或 {{to: id, note: 说明}}"))
                        continue
                    note.edges.append((str(rel_name), target, comment))
            if note_id in self.notes:
                other = self.rel(self.notes[note_id].path)
                self.problems.append(Problem("error", "id-duplicate", where, f"id “{note_id}” 与 {other} 重复"))
                continue
            self.notes[note_id] = note

    # -- convenience -----------------------------------------------------
    def asserted_triples(self) -> list[tuple[str, str, str]]:
        """Human-written edges whose endpoints both exist, sorted and de-duplicated."""
        triples = {
            (note.id, rel, target)
            for note in self.notes.values()
            for rel, target, _ in note.edges
            if target in self.notes
        }
        return sorted(triples)
