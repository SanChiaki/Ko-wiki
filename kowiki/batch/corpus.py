"""One enterprise learning case per directory. No network, no publication."""

from __future__ import annotations

import hashlib
import json
import re
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path

from .. import learning, registry
from .._files import publish_directory
from ..ontology import require
from ..source_catalog import Attachment, relative_name
from ..sources import (
    ROLES,
    Sources,
    fingerprint,
    inspect_package,
    read_mapping,
    versioned,
)

SEED = "business"
FORMAT = "kowiki-batch/1"


def require_external(p):
    p = Path(p).expanduser()
    require(not p.is_symlink(), "工作目录不能是链接")
    p = p.resolve()
    root = Path(__file__).resolve().parents[2]
    if root.name == "source" and (root.parent / "manifest.json").is_file():
        root = root.parent
    require(not p.is_relative_to(root), "工作目录请放在源码或分发包外")
    return p


def save(f, payload):
    registry.write_once(
        f,
        payload
        if isinstance(payload, (bytes, str))
        else json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
    )


def read(f):
    return json.loads(f.read_text(encoding="utf-8"))


def clean_inputs(path):
    require(path.is_dir() and not path.is_symlink(), "训练根目录必须存在且不能使用符号链接")
    return sorted(
        (
            p
            for p in path.iterdir()
            if not p.name.startswith((".", "~$")) and p.name not in ("Thumbs.db", "desktop.ini")
        ),
        key=lambda p: unicodedata.normalize("NFC", p.name),
    )


def signature(pack):
    return fingerprint(sorted((d["role"], d["format"], d["sha256"]) for d in pack["documents"]))


def prepare(folder, dest, goal):
    """Allow only explicit per-case role folders. Never traverse an evaluation directory."""
    require(not folder.is_symlink(), "不接受符号链接")
    folder = folder.resolve()
    dest = require_external(dest)
    require(not dest.exists() and not dest.is_relative_to(folder), "请指定与训练目录分离的全新目录")
    require(goal.strip() and len(goal) <= 1000, "请提供简短的交付目标")
    cases = clean_inputs(folder)
    require(cases, "训练目录为空")
    about = {"format": FORMAT, "goal": goal, "module": SEED, "cases": [], "overlaps": []}
    seen = {}
    digests = defaultdict(list)
    # Preflight filenames, roles and duplicate projects before writing any output.
    plan = []
    for case in cases:
        require(case.is_dir() and not case.is_symlink(), "每个项目需单独建子目录")
        identity = registry.identifier(case.name)
        require(
            identity
            not in (
                "gold",
                "holdout",
                "test",
                "evaluation",
                "answers",
                "eval",
                "validation",
                "rubric",
                "review",
            ),
            "验收目录不可放在训练目录",
        )
        dirs = clean_inputs(case)
        require(
            all(d.name in ROLES and d.is_dir() and not d.is_symlink() for d in dirs),
            identity + " 只可包含 input、history、reference 子目录，请把验收对照移出训练区",
        )
        pack = {"id": identity, "documents": []}
        raw = {}
        for r in dirs:
            for idx, f in enumerate(clean_inputs(r), 1):
                require(
                    f.is_file() and not f.is_symlink(),
                    identity + " 资料角色目录只可包含普通文件",
                )
                relative_name(f.name)
                key = f.stem if "@" in f.stem else f"{r.name}-{idx:03}@1"
                versioned(key)
                require(key not in raw, identity + " 的资料代号重复，请改用唯一别名或版本")
                item = Attachment.from_path(f.name, f)
                if f.suffix.lower() in (".xlsx", ".docx", ".pptx"):
                    inspect_package(item.read(), f.suffix.lower())
                sha = item.sha
                row = {
                    "ref": key,
                    "format": f.suffix.lower(),
                    "role": r.name,
                    "sha256": sha,
                    "file": f.name,
                }
                pack["documents"].append(row)
                raw[key] = item
                digests[sha].append((identity, key, r.name))
        require(any(d["role"] == "input" for d in pack["documents"]), identity + " 缺少 input")
        pack["has_history"] = any(d["role"] == "history" for d in pack["documents"])
        sig = signature(pack)
        require(
            sig not in seen, identity + " 与 " + seen.get(sig, "") + " 整套资料相同，请先归为一个案例"
        )
        seen[sig] = identity
        pack["signature"] = sig
        about["cases"].append(pack)
        plan.append((pack, raw))
    for sha, hits in digests.items():
        if len(hits) > 1:
            about["overlaps"].append(
                {
                    "sha256": sha,
                    "matches": hits,
                    "check_history": any(r == "history" for _, __, r in hits),
                }
            )
    # Each study begins with exactly the same empty structure as 'kowiki init'.
    dest.parent.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        work = Path(tmp) / "staging"
        for pack, raw in plan:
            case = work / "studies" / pack["id"]
            learning.init(case, pack["id"], goal, SEED)
            src = Sources(case)
            for doc in pack["documents"]:
                added = src.add_attachment(raw[doc["ref"]], doc["ref"], doc["role"])
                require(added["sha256"] == doc["sha256"], "登记过程中原文件发生变化")
                src.get(doc["ref"])
            save(case / "task.md", learning.brief(case))
        save(work / "batch.json", about)
        save(work / "batch.sha256", fingerprint(about) + "\n")
        require(not dest.exists(), "目标已经建立，操作取消")
        publish_directory(work, dest)
    return {
        "projects": len(plan),
        "documents": sum(len(x["documents"]) for x, _ in plan),
        "without_history": [x["id"] for x, _ in plan if not x["has_history"]],
        "duplicate_file_groups": len(about["overlaps"]),
        "knowledge_preloaded": False,
        "model_calls": 0,
    }


def inventory(root):
    info = read(root / "batch.json")
    require(isinstance(info, dict), "批次清单须为对象")
    require(
        info.get("format") in (FORMAT, "ko-pilot-batch/1")
        and fingerprint(info) == (root / "batch.sha256").read_text().strip(),
        "批次清单不一致，请另起一批",
    )
    for pack in info["cases"]:
        pid = registry.identifier(pack["id"])
        folder = root / "studies" / pid
        cfg = read_mapping(folder / "project.yaml")
        require(cfg == {"project": pid, "goal": info["goal"]}, "项目目标或标识与批次不符")
        src = Sources(folder)
        require(set(src.refs()) == {d["ref"] for d in pack["documents"]}, pid + " 的资料清单已变化")
        for d in pack["documents"]:
            row, _ = src.blob(d["ref"])
            require(
                all(row[k] == d[k] for k in ("ref", "role", "format", "sha256")),
                pid + " 的资料版本已变化",
            )
    return info


def guard_draft(d):
    require(
        isinstance(d, dict)
        and isinstance(d.get("ontology"), dict)
        and d["ontology"].get("module") == SEED,
        "本批次请保留模块名 business",
    )
    require(not d["ontology"].get("imports"), "空白起步不预装外部模块")
    require(isinstance(d.get("questions"), dict) and d["questions"], "至少需要一个有证据的业务问题")
    require(
        not d.get("simulation_only") and not d["ontology"].get("simulation_only"),
        "模拟演练应留在独立目录，不得作为正式批量候选",
    )
    require(isinstance(d.get("findings"), list), "findings 需要列表")
    for row in d["findings"]:
        require(isinstance(row, dict), "发现应为映射")
        require(not row.get("simulation_only"), "模拟口述不得作为正式批量候选依据")
        require(
            set(row)
            <= set(
                "question answer basis evidence counterevidence limits review_required simulation_only".split()
            ),
            "发现包含未知字段",
        )
    return d


def check_payload(case, doc):
    guard_draft(doc)
    with tempfile.TemporaryDirectory(dir=case) as tmp:
        data = Path(tmp) / "untrusted.json"
        save(data, doc)
        result = learning.check(case, source=data)
        require(result["complete"], "每个问题至少提供一条来自本项目的有效证据")
        return result


def freeze(root, tag, draft_name):
    """Resume completed cases without overwriting them. Hold the cross-case stage on any error."""
    info = inventory(root)
    tag = registry.identifier(tag)
    require(
        re.fullmatch(r"[a-z0-9][a-z0-9._-]*\.(yaml|json)", draft_name),
        "请选择项目目录内的 json/yaml 草稿文件",
    )
    invalid = []
    status = []
    for pack in info["cases"]:
        pid = pack["id"]
        case = root / "studies" / pid
        try:
            draft = case / draft_name
            require(draft.is_file() and not draft.is_symlink(), "待生成草稿")
            doc = read_mapping(draft)
            report = check_payload(case, doc)
            snapshot = case / "candidates" / (tag + ".yaml")
            if snapshot.exists():
                _, sha = learning.snapshot(case, tag)
                require(sha == report["sha256"], "草稿有变化，请换新的候选名称")
            else:
                learning.check(case, source=draft, freeze=tag)
            status.append(
                {
                    "case": pid,
                    "questions": report["questions"],
                    "observations": report["observations"],
                    "blockers": report["release_blockers"],
                    "sha256": report["sha256"],
                }
            )
        except Exception as ex:
            invalid.append({"case": pid, "error": str(ex)[:240]})
    return {"ok": not invalid, "candidate": tag, "checked": status, "incomplete": invalid}


def collect(root, tag):
    """Expose candidate definitions and open issues, not the private evidence ledger."""
    info = inventory(root)
    tag = registry.identifier(tag)
    rows = []
    for pack in info["cases"]:
        pid = pack["id"]
        case = root / "studies" / pid
        study, sha = learning.snapshot(case, tag)
        app = learning.select(case, candidate=tag)
        require(app.selection["sha256"] == sha, "读取过程中候选已变化")
        context = app.context()
        groups = []
        for key, spec in study["delivery"]["questions"].items():
            findings = [f for f in study["findings"] if f["question"] == key]
            groups.append(
                {
                    "key": pid + "/" + key,
                    "basis": [f["basis"] for f in findings],
                    "counterexamples": sum(len(f.get("counterevidence", [])) for f in findings),
                    "limited_findings": sum(bool(f.get("limits")) for f in findings),
                    "has_output_evidence": any(
                        e["role"] == "history" for f in findings for e in f["evidence"]
                    ),
                }
            )
        rows.append(
            {
                "case": pid,
                "digest": sha,
                "candidate": context,
                "issues": groups,
                "blocker_count": len(study["blockers"]),
            }
        )
    return {
        "format": FORMAT,
        "goal": info["goal"],
        "stage": tag,
        "cases": rows,
        "shared_history_groups": sum(1 for g in info["overlaps"] if g["check_history"]),
    }


def build_plan(index):
    return {
        "ontology": {"module": SEED, "objects": {}, "links": [], "functions": [], "actions": []},
        "questions": {},
        "mappings": {},
        "guidance": "",
        "groups": {},
        "local": {
            z["key"]: "请填写仅保留在原项目的理由，或移入 groups"
            for x in index["cases"]
            for z in x["issues"]
        },
    }


def validate_plan(index, plan):
    require(isinstance(plan, dict) and set(plan) == set(build_plan(index)), "合并方案字段不完整")
    require(
        isinstance(plan["ontology"], dict) and isinstance(plan["questions"], dict),
        "ontology、questions 应为映射",
    )
    require(
        plan["ontology"].get("module") == SEED and not plan["ontology"].get("imports"),
        "合并时须保留独立的 business 模块",
    )
    groups = plan["groups"]
    require(
        isinstance(groups, dict) and set(groups) == set(plan["questions"]),
        "每个合并问题都需一个同名的证据分组",
    )
    local = plan["local"]
    require(
        isinstance(local, dict)
        and all(isinstance(v, str) and v.strip() and not v.startswith("请填写") for v in local.values()),
        "本地问题须说明保留理由",
    )
    seen = set(local)
    valid = set(build_plan(index)["local"])
    for key, g in groups.items():
        registry.identifier(key)
        require(
            isinstance(g, dict) and set(g) == {"members", "boundary", "differences", "ask"},
            "每组须列明来源、边界、差异与追问",
        )
        require(isinstance(g["members"], list) and g["members"], "空分组 " + key)
        require(
            all(isinstance(g[k], str) and g[k].strip() for k in ("boundary", "differences", "ask")),
            "请补齐业务边界、差异与一个可改变判断的专家问题",
        )
        for v in g["members"]:
            require(isinstance(v, str) and v in valid and v not in seen, "来源重复或不存在 " + str(v))
            seen.add(v)
    require(
        valid == seen,
        "每个原问题须进入一个候选分组或留在原项目。遗漏或多出的标识　"
        + ", ".join(sorted(valid ^ seen)[:12]),
    )
    learning.preview_definition(plan)
    return plan


def combine(root, tag, plan_file, dest, *, candidate="joint-v1"):
    """Rebuild all citations on the trusted side. Model text cannot provide self-certified evidence."""
    idx = collect(root, tag)
    proposed = read_mapping(plan_file)
    require(proposed.get("index_sha256") == fingerprint(idx), "汇总草案不属于当前候选清单")
    plan = validate_plan(idx, proposed.get("plan"))
    require(plan["groups"], "没有需要跨项目提炼的候选。请保留 local 判断，不生成空的共享版本")
    dst = require_external(dest)
    require(
        not dst.exists() and not dst.is_relative_to(root.resolve()), "汇总目录应独立于原批次，且不可覆盖"
    )
    dst.parent.mkdir(parents=True, exist_ok=True)
    studies = {}
    for row in idx["cases"]:
        pid = row["case"]
        study, sha = learning.snapshot(root / "studies" / pid, tag)
        require(row["digest"] == sha, "归并过程中候选已变化")
        studies[pid] = study
    alias = {v: "case" + str(i + 1).zfill(5) for i, v in enumerate(studies)}
    joint = {k: plan[k] for k in ("ontology", "questions", "mappings", "guidance")}
    joint.update(findings=[], review_required=True)
    review = []
    with tempfile.TemporaryDirectory(dir=dst.parent) as tmp:
        out = Path(tmp) / "joint"
        learning.init(out, "pooled", idx["goal"], SEED)
        target = Sources(out)
        saved = {}

        def remap(src, case, ev):
            old = ev["ref"]
            spec = {
                k: ev[k]
                for k in ("ref", "location", "value", "quote", "header", "sha256")
                if k in ev and (k != "header" or ev[k] is not None)
            }
            checked = src.verify(spec)
            ref = alias[case] + "-" + old
            if ref not in saved:
                copied = target.import_snapshot(src, old, ref)
                require(all(copied[k] == checked[k] for k in ("role", "format", "sha256")), "来源已变化")
                saved[ref] = {"case": case, "old_ref": old, "sha256": checked["sha256"]}
            return {**spec, "ref": ref}

        for key, g in plan["groups"].items():
            cases = set()
            output_hash = set()
            has_history = set()
            statuses = []
            for source in g["members"]:
                pid, q = source.split("/")
                cases.add(pid)
                src = Sources(root / "studies" / pid)
                for f in studies[pid]["findings"]:
                    if f["question"] != q:
                        continue
                    statuses.append(f["basis"])
                    for ev in f["evidence"]:
                        if ev["role"] == "history":
                            output_hash.add(ev["sha256"])
                            has_history.add(pid)
                    record = {
                        k: f[k]
                        for k in ("answer", "basis", "limits", "simulation_only", "review_required")
                        if k in f
                    }
                    if "模拟材料或有待评审的输入" in studies[pid]["blockers"]:
                        record["review_required"] = True
                    record.update(
                        question=key,
                        evidence=[remap(src, pid, x) for x in f["evidence"]],
                        counterevidence=[remap(src, pid, x) for x in f.get("counterevidence", [])],
                    )
                    joint["findings"].append(record)
            review.append(
                {
                    "question": key,
                    "definition": plan["questions"][key]["question"],
                    "cases": sorted(cases),
                    "history_case_count": len(has_history),
                    "unique_history_files": len(output_hash),
                    "basis": statuses,
                    **g,
                }
            )
        file = out / "joint-review.yaml"
        save(file, registry.dump(joint))
        verdict = learning.check(out, source=file, freeze=registry.identifier(candidate))
        require(verdict["release_blockers"], "汇总候选必须经评审")
        save(
            out / "evidence-index.json",
            {
                "source_index": fingerprint(idx),
                "tag": tag,
                "refs": saved,
                "local": plan["local"],
                "review": review,
                "candidate": verdict,
            },
        )
        safe = ["# 跨项目候选评审", "每组均为待评审建议。项目数、历史资料份数均不能证明普遍适用。"]
        for g in review:
            safe.extend(
                [
                    "",
                    "## " + g["definition"],
                    "涉及项目数 "
                    + str(len(g["cases"]))
                    + "，含历史原件引用的项目数 "
                    + str(g["history_case_count"])
                    + "，不同历史文件摘要数 "
                    + str(g["unique_history_files"]),
                    "",
                    "- 来源问题　" + "、".join(g["members"]),
                    "- 适用边界　" + g["boundary"],
                    "- 差异和反例　" + g["differences"],
                    "- 向专家核实　" + g["ask"],
                ]
            )
        safe.extend(["", "## 留在原项目的内容"] + ["- " + k + "　" + v for k, v in plan["local"].items()])
        save(out / "review.md", "\n".join(safe) + "\n")
        require(not dst.exists(), "汇总目录已存在")
        publish_directory(out, dst)
    return {
        "cases": len(studies),
        "candidate": candidate,
        "questions": len(review),
        "local": len(plan["local"]),
        "blockers": verdict["release_blockers"],
        "published": False,
    }


def check_split(train, holdout):
    """Optional custodian check. Never write held-out file names, hashes or data into learning."""
    require(not train.is_symlink() and not holdout.is_symlink(), "不接受链接目录")
    train = train.resolve()
    holdout = holdout.resolve()
    require(
        not train.is_relative_to(holdout) and not holdout.is_relative_to(train), "训练区与验收区必须分开"
    )

    def snapshot(folder):
        require(folder.is_dir(), "缺少数据区目录")
        by_case = {}
        by_bytes = defaultdict(set)
        for p in clean_inputs(folder):
            require(p.is_dir() and not p.is_symlink(), "数据区只可放项目目录")
            key = registry.identifier(p.name)
            n = 0
            for file in p.rglob("*"):
                require(not file.is_symlink(), "不接受项目内的符号链接")
                if (
                    not file.is_file()
                    or file.name.startswith((".", "~$"))
                    or file.name in ("desktop.ini", "Thumbs.db")
                ):
                    continue
                parts = file.relative_to(p).parts
                require(len(parts) >= 2, "项目材料应放在角色目录")
                with file.open("rb") as f:
                    digest = hashlib.sha256()
                    for chunk in iter(lambda: f.read(1024 * 1024), b""):
                        digest.update(chunk)
                    sig = digest.hexdigest()
                by_bytes[sig].add(parts[0])
                n += 1
            require(n > 0, "数据区不能有空项目")
            by_case[key] = n
        require(by_case, "数据区中没有项目")
        return by_case, by_bytes

    a, aa = snapshot(train)
    b, bb = snapshot(holdout)
    common = set(aa) & set(bb)
    shared_refs = {k for k in common if aa[k] == bb[k] == {"reference"}}
    ids = len(a.keys() & b.keys())
    return {
        "ok": not ids and not common,
        "train_projects": len(a),
        "holdout_projects": len(b),
        "duplicate_project_ids": ids,
        "duplicate_content_groups": len(common),
        "of_which_reference_only": len(shared_refs),
        "note": "只比对项目编号与完整文件摘要。转存、脱敏、同源变体请人工分组。若存在重复，先复核再开始学习。",
    }
