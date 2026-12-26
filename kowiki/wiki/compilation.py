"""Publish dsh-authored articles and their evidence into one private, validated Wiki snapshot."""
from __future__ import annotations

import datetime
import html
import json
import shutil
import tempfile
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import yaml

from .. import _files, registry, sources
from ..common import FRONTMATTER, ID_PATTERN
from ..ontology import require
from ..source_catalog import hash_stream
from . import dashboard, home, infer, lint
from .core import KB, as_list
from .validate import has_errors, validate

LEVELS = ("low", "medium", "high")
LABELS = {"fact": "事实", "rule": "规则", "exception": "例外", "conflict": "冲突", "uncertain": "待核"}


def _checked(path):
    kb = KB(path)
    problems = validate(kb)
    if has_errors(problems):
        raise ValueError("知识库校验未通过 " + "、".join(p.where + " " + p.message for p in problems[:4]))
    return kb


def _files_in(path):
    for entry in sorted(path.rglob("*")):
        require(not entry.is_symlink() and not getattr(entry, "is_junction", lambda: False)(),
                "知识库不能包含链接，请选择独立快照")
        require(entry.is_dir() or entry.is_file(), "知识库包含非常规文件")
        if entry.is_file():
            yield entry.relative_to(path)


def _digest(path):
    return sources.fingerprint({p.as_posix(): registry.digest((path / p).read_bytes()) for p in _files_in(path)})


def snapshot(base, target, study):
    """Copy only the selected Wiki into staging. No ambient home, .git, account or runtime settings."""
    require(home.looks_like_kb(base) and not base.is_symlink()
            and not getattr(base, "is_junction", lambda: False)()
            and not study.resolve().is_relative_to(base.resolve()), "请在已有知识库之外另选学习目录")
    for name in ("wiki", "raw", "schema", "proposals", "log.md", "derived/history.jsonl"):
        src = base / name
        require(not src.is_symlink() and not src.parent.is_symlink()
                and not getattr(src, "is_junction", lambda: False)(), "知识库不能包含链接")
        if not src.exists():
            continue
        for rel in _files_in(src) if src.is_dir() else [Path(".")]:
            item = src / rel
            dst = target / name / rel
            require(item.is_file(), "知识库包含非常规文件")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(item, dst)
    _checked(target)
    return _digest(target)


def selected_notes(root, ids):
    """Resolve ids against the checked copy. Never interpret a page name as a path."""
    require(len(ids) == len(set(ids)), "请勿重复选择同一 Wiki 页面")
    kb = _checked(root)
    for key in ids:
        note = kb.notes.get(key)
        require(note and note.body.strip(), f"选定的 Wiki 页面不存在或正文为空：{key}")
        yield note.path, {"id": key, "type": note.type, "path": kb.rel(note.path)}


def note_identity(raw):
    """A copied Wiki article can provide context but cannot stand in for a real case."""
    match = FRONTMATTER.match(raw.decode("utf-8-sig", errors="replace"))
    if not match:
        return
    try:
        meta = registry.read_yaml(match.group(1))
    except (yaml.YAMLError, ValueError, RecursionError):
        return
    if (isinstance(meta, dict) and isinstance(meta.get("id"), str) and ID_PATTERN.fullmatch(meta["id"])
            and isinstance(meta.get("type"), str) and ("domain" in meta or "relations" in meta)):
        return {"id": meta["id"], "type": meta["type"]}


def revisions(root, keys):
    """Read only version labels, with no automatic schema upgrade or writes to the compared Wiki."""
    require(not root.is_symlink() and not getattr(root, "is_junction", lambda: False)()
            and home.looks_like_kb(root), "请选择有效的 Wiki 目录")
    for name in ("wiki", "schema"):
        folder = root / name
        require(not folder.is_symlink() and not getattr(folder, "is_junction", lambda: False)(),
                "知识库不能包含链接")
        for _ in _files_in(folder):
            pass
    kb = _checked(root)
    return {key: registry.digest(kb.notes[key].path.read_bytes()) for key in keys if key in kb.notes}


def clean(value):
    # Original quotes remain byte-addressable in points/. Text is never an HTML element,
    # Markdown image, embed, frontmatter delimiter, or model-selected output path.
    plain = html.escape(" ".join(str(value).split()), quote=False)
    return plain.translate(str.maketrans({"[": "&#91;", "]": "&#93;", chr(96): "&#96;", "|": "&#124;"}))


def _page(path, meta, body):
    front = yaml.safe_dump(meta, allow_unicode=True, sort_keys=False, width=10000)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("---\n" + front + "---\n\n" + body.strip() + "\n", encoding="utf-8")


def _link(key, title):
    return "[[" + key + "|" + title + "]]"


def _location(point):
    position = point["source"].partition("/")[2]
    if point.get("visual"):
        position += " · " + point["visual"] + " · 读图推断，待核"
    return clean(position) + " +" + str(point["offset"])


def source_id(meta):
    return "source-" + meta["sha256"][:24]


def _topic_id(topic):
    title = unicodedata.normalize("NFKC", " ".join(topic["title"].split())).casefold()
    return "topic-" + sources.fingerprint([topic["type"], title])[:24]


def _block_lines(n, block):
    yield f"## 阅读记录 {n}"
    yield clean(block["summary"])
    yield "材料判断　" + clean(block["reason"])
    for point in block["evidence"]:
        label = "读图推断" if point.get("visual") else LABELS[point["kind"]]
        yield (f"- **{label}**　{clean(point['finding'])}　「{clean(point['quote'])}」"
               f"（{_location(point)}）")


def _image_lines(visuals):
    if visuals:
        yield "## 图像观察"
        for view in visuals:
            label = "模型判读，待复核" if view["state"] == "read" else "未读"
            yield (f"- {clean(view['where'])}（{label}）　" + clean(view.get("observation", ""))
                   + " " + clean(view.get("uncertain", "")))


def working_page(meta, blocks, visuals):
    """No inferred cross-file links or global role until all documents have been checked."""
    lines = [f"# {clean(meta['name'])}", "单份学习记录，跨资料结论待整库核对。",
             f"{clean(meta['ref'])} · {meta['sha256']}"]
    for n, block in enumerate(blocks, 1):
        lines.extend(_block_lines(n, block))
        for topic in block["topics"]:
            points = (block["evidence"][i - 1] for i in dict.fromkeys(topic["support"]))
            lines += ["### " + clean(topic["title"]), clean(topic["body"]),
                      "依据　" + "、".join(_location(p) for p in points)]
    lines.extend(_image_lines(visuals))
    return "\n\n".join(lines) + "\n"


def _write_source(root, s, meta, blocks, topics, source_id, visuals, title):
    ref = meta["ref"]
    original = s.source.attachment(ref, meta["name"])
    raw_dir = "large" if original.size > 20_000_000 else "study"
    # Plain text with a script, HTML or unknown suffix is archived as inert text.
    suffix = s.source.get(ref)[1].get("readAs", meta["format"])
    relative = f"raw/{raw_dir}/{source_id}" + (
        suffix if suffix in sources.FORMATS + sources.STUDY_IMAGES else ".txt"
    )
    dest = root / relative
    if dest.exists():
        with dest.open("rb") as handle:
            require(hash_stream(handle) == original.sha, "已有 Wiki 原件与登记摘要不符")
    else:
        with _files.writer(dest) as handle:
            original.copy_to(handle)
    level = min((n["credibility"] for n in blocks), key=LEVELS.index)
    links = {}
    lines = [f"# {title}", f"[原始资料](../{relative}) · {original.size} 字节 · {meta['sha256']}"]
    for n, block in enumerate(blocks, 1):
        lines.extend(_block_lines(n, block))
        for topic in block["topics"]:
            key = _topic_id(topic)
            links[key] = clean(topic["title"])
            evidence = [block["evidence"][i-1] for i in dict.fromkeys(topic["support"])]
            topics[key].append((source_id, title, topic, evidence, level))
    lines.extend(_image_lines(visuals))
    lines += ["## 相关主题", "　".join(_link(k, v) for k, v in links.items())]
    _page(root / "wiki" / (source_id + ".md"), {
        "id": source_id, "title": title, "type": "source", "domain": ["general"],
        "credibility": level, "verdict": "summary" if level == "low" else "full",
        "summary": clean(blocks[0]["summary"]),
    }, "\n\n".join(lines))
    return list(links)


def _write_topic(root, kb, key, parts, links, current, by_ref):
    _, _, topic, _, _ = parts[0]
    title = clean(topic["title"])
    prior = kb.notes.get(key)
    if prior:
        require(prior.type == topic["type"] and prior.title.casefold() == title.casefold(),
                "同名主题与原页含义不符，请在独立库核对")
        meta, body, path = prior.meta, [prior.body.strip(), "## 新增依据"], prior.path
    else:
        meta = {"id": key, "title": title, "type": topic["type"], "domain": ["general"],
                "summary": clean(topic["body"]), "relations": {}}
        path = root / "wiki" / (key + ".md")
        body = ["# " + title]
    rel = meta.setdefault("relations", {})
    refs = as_list(rel.get("from_source"))
    if current:
        claim = clean(current["claim"])
        if not prior:
            meta["summary"] = claim
        label = "当前结论 · 待核" if current["caution"] else "当前结论"
        body += [f"## {label} · {current['version']}", claim, clean(current["reason"])]
        point = current["basis"]
        origin = by_ref[point["source"].partition("/")[0]]
        if origin["id"] != key:
            if not origin.get("wikiPage") and origin["id"] not in refs:
                refs.append(origin["id"])
            body.append("核对引文　" + _link(origin["id"], clean(origin["name"])) + " · "
                        + _location(point) + "　“" + clean(point["quote"]) + "”")
        body.append("## 各份资料的原始说法与依据")
    for source, label, section, points, level in parts:
        if source not in refs:
            refs.append(source)
        if level == "low" or any(p.get("visual") or p["kind"] in ("uncertain", "conflict") for p in points):
            body.append("**待印证**")
        body += [clean(section["body"]), "依据　" + _link(source, label) + " · "
                 + "、".join(_location(p) for p in points)]
    rel["from_source"] = refs
    for edge in links:
        dest, relation = edge["target"], edge["relation"]
        others = as_list(rel.get(relation))
        if dest not in others:
            others.append(dest)
            rel[relation] = others
        body.append("关联　" + _link(dest, clean(edge["title"])) + "　" + clean(edge["reason"]))
    _page(path, meta, "\n\n".join(body))


def _overview(root, kb, records, sections):
    old = kb.notes.get("overview")
    title = "知识库总览"
    meta = {"id": "overview", "title": title, "type": "synthesis", "domain": ["general"]}
    body = ["# " + title]
    if old:
        require(old.type == "synthesis", "已有总览并非综述页，请先核对")
        meta, body = old.meta, [old.body.strip()]
    meta["summary"] = clean(sections[0]["summary"]) if sections else "本轮材料及其知识主题"
    body.append(f"## {datetime.date.today().isoformat()} 学习记录")
    for section in sections:
        if current := section.get("current"):
            prefix = "待核 · " if current["caution"] else ""
            body.append(prefix + clean(current["title"]) + "　" + clean(current["claim"]))
        elif section["summary"]:
            body.append(clean(section["summary"]))
    body += ["### 资料与出处"] + [
        "- " + _link(item["id"], clean(item["name"])) if item.get("id")
        else "- 未取得可读内容　" + clean(item["name"]) for item in records
    ]
    _page(old.path if old else root / "wiki/overview.md", meta, "\n\n".join(body))


def _build(root, s, plan, sections):
    base = s.manifest["collection"].get("base")
    if base:
        require(_digest(s.path / "base-wiki") == base, "旧知识库快照已改变")
        shutil.copytree(s.path / "base-wiki", root)
    else:
        home.init(root)
    kb = _checked(root)
    by_file, visuals, topics, links = (defaultdict(list) for _ in range(4))
    for block in s.reading["notes"]:
        by_file[block["ref"]].append(block)
    for row in (s.visual or {}).get("rows", []):
        visuals[row["ref"]].append(row)
    conclusions = {}
    for section in sections:
        if current := section.get("current"):
            conclusions[current["topic"]] = current
        for edge in section["links"]:
            links[edge["from"]].append(edge)
    records, known = [], {}
    labels = Counter(clean(meta["name"]) for meta in s.manifest["files"])
    labels.update(note.title for note in kb.notes.values() if note.type == "source")
    for meta in s.manifest["files"]:
        ref = meta["ref"]
        entry = {"ref": ref, "name": meta["name"], "role": plan["roles"][ref], "sha256": meta["sha256"]}
        if "relativePath" in meta:
            entry["relativePath"] = meta["relativePath"]
        records.append(entry)
        if page := meta.get("wikiPage"):
            entry["wikiPage"] = page
            if page.get("path"):
                # Reusing a prior article does not create a new independent source for itself.
                note = kb.notes[page["id"]]
                require(registry.digest(note.path.read_bytes()) == meta["sha256"], "所选 Wiki 页面与登记版本不符")
                entry.update(id=note.id, topics=[note.id])
                continue
        if not by_file[ref]:
            continue
        key = source_id(meta)
        if key not in known:
            if key in kb.notes:
                old = kb.notes[key]
                require(old.type == "source" and meta["sha256"] in old.body, "旧库中发现同名但不同版本的来源")
                known[key] = old.links()
            else:
                title = clean(meta["name"])
                if labels[title] > 1:
                    title += " · " + meta["sha256"][:10]
                known[key] = _write_source(root, s, meta, by_file[ref], topics, key, visuals[ref], title)
        entry.update(id=key, topics=known[key])
    by_ref = {r["ref"]: r for r in records}
    for key, parts in topics.items():
        # A repeated source may already have pages in the old snapshot. Its fresh model
        # descriptions are not new pages and cannot become dangling relation targets.
        _write_topic(root, kb, key, parts, [
            edge for edge in links[key] if edge["target"] in topics or edge["target"] in kb.notes
        ], conclusions.get(key), by_ref)
    if topics or not kb.notes.get("overview"):
        _overview(root, kb, records, sections)
    with (root / "log.md").open("a", encoding="utf-8") as log:
        log.write(f"\n- {datetime.date.today().isoformat()} ingest · {len(records)} 份资料 · {len(topics)} 个主题\n")
    kb = _checked(root)
    infer.write(kb, infer.infer(kb))
    lint.write_index(kb)
    dashboard.record(kb)
    dashboard.write(kb)
    receipt = {
        "root": "knowledge", "overview": "knowledge/" + kb.rel(kb.notes["overview"].path), "sources": len(known),
        "unread": sum("id" not in r for r in records), "topics": len(topics), "pages": len(kb.notes),
        "reading": s.reading["digest"], "route": sources.fingerprint(plan),
    }
    for item in records:
        if item.get("id"):
            path = kb.notes[item["id"]].path
            item["page"] = kb.rel(path)
            item["pageRevision"] = registry.digest(path.read_bytes())
    receipt["indexDigest"] = sources.fingerprint(records)
    (root / "derived/learning.json").write_text(
        json.dumps({**receipt, "files": records}, ensure_ascii=False, indent=2), encoding="utf-8")
    return receipt


def compile_batch(s, plan, *, connect):
    """Validate the whole staged object before making it visible. Never rewrite a reader's edits."""
    target = s.path / "knowledge"
    require(not target.is_symlink() and not getattr(target, "is_junction", lambda: False)(),
            "知识库目标不能是链接")
    if target.exists():
        receipt = json.loads((target / "derived/learning.json").read_text(encoding="utf-8"))
        require(receipt["reading"] == s.reading["digest"] and receipt["route"] == sources.fingerprint(plan),
                "已有其他批次的知识库，请勿覆盖")
        require("indexDigest" not in receipt or receipt["indexDigest"] == sources.fingerprint(receipt["files"]),
                "知识库来源索引已变化")
        _checked(target)
        return {k: v for k, v in receipt.items() if k != "files"}
    s.progress("wiki")
    sections = connect(s, _topic_id)
    with tempfile.TemporaryDirectory(dir=s.path) as tmp:
        root = Path(tmp) / "snapshot"
        receipt = _build(root, s, plan, sections)
        _files.publish_directory(root, target)
    return receipt
