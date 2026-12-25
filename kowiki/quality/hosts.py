"""Compare receipts from two independently executed hosts without resending private inputs."""

from __future__ import annotations

import re
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from ..agent import canvas, cli, dsh, review
from ..agent.artifacts import native
from ..ontology import require
from ..registry import digest
from ..sources import fingerprint, inspect_package

MODEL_FIELDS = ("driver", "provider", "model", "version", "patch_sha256")


def bound_report(run, review, files, label):
    """Verify frozen bytes before export or comparison. Never regenerate a trial."""

    def check(value, reason):
        require(value, f"{label} · {reason}")

    check(
        run["id"] == fingerprint({k: v for k, v in run.items() if k != "id"}),
        "运行回执已变化",
    )
    check(run["mode"] == "create" and run["kind"] == "delivery", "请选择首次交付的记录")
    check(
        run["evaluationDigest"] == fingerprint(review)
        and review["basis"] == run["basis"],
        "请提供与该次运行绑定的原始评测",
    )
    for fmt, raw in files.items():
        check(
            review["artifacts"].get(fmt) == {"sha256": digest(raw), "bytes": len(raw)},
            ("PPT" if fmt == "pptx" else fmt.upper()) + " 与评测记录不一致",
        )
    return {"run": run, "review": review}


def _record(bundle, run, review, pptx, label):
    def check(value, reason):
        require(value, f"{label} · {reason}")

    bound_report(run, review, {"pptx": pptx}, label)
    check(
        run["agent"]["digest"] == bundle["digest"]
        and run["ontology"] == bundle["ontology"],
        "定义版本不符",
    )
    inspect_package(pptx, ".pptx")
    doc = native.inspect_pptx(pptx)
    check(doc["pages"] and doc["pages"] == review["layout"]["pages"], "页数与实物不符")
    steps = run["steps"]
    check(steps, "缺少模型调用记录")
    model = {key: steps[0]["receipt"].get(key) for key in MODEL_FIELDS}
    check(model["driver"] and model["model"], "未标明模型")
    # Older runs used one unmodified patch throughout. For a budgeted Flash
    # run bind *each* actual patch to the preceding, successful tool request.
    budgeted = "reasoning_effort" in steps[0]["receipt"]
    policy = steps[0]["receipt"].get("effort_policy")
    check(
        policy is None or (budgeted and policy == dsh.EFFORT_POLICY), "推理预算策略无效"
    )
    if policy:
        model["effort_policy"] = policy
    failures = 0
    if budgeted:
        check(model["driver"] == "dsh", "未知的推理档位来源")
        effort = model["reasoning_effort"] = steps[0]["receipt"]["reasoning_effort"]
        check(effort in dsh.EFFORTS, "推理档位无效")
    for i, step in enumerate(steps, 1):
        receipt = step["receipt"]
        check(receipt.get("effort_policy") == policy, "推理预算策略变化")
        expected = model
        if budgeted:
            expected = {
                **model,
                "reasoning_effort": effort,
                "patch_sha256": digest(dsh.patch_bytes(effort)),
            }
            failures = failures + 1 if policy and not step["ok"] else 0
            effort = dsh.turn_effort(model["reasoning_effort"], step, failures=failures)
        else:
            check("reasoning_effort" not in receipt, "推理档位记录不完整")
        check(
            step["step"] == i and all(receipt.get(k) == v for k, v in expected.items()),
            "步骤或模型发生变化",
        )
        check(
            all(
                re.fullmatch("[0-9a-f]{64}", receipt[k])
                for k in ("input_sha256", "output_sha256")
            ),
            "缺少请求或答复摘要",
        )
    return {
        "run": run["id"],
        "inputDigest": run["inputDigest"],
        "model": model,
        "firstRequest": steps[0]["receipt"]["input_sha256"],
        "calls": len(steps),
        "protocol": run["protocol"],
        "scopeDigest": fingerprint(run["scope"]),
        "fileDigest": digest(pptx),
        "status": review["status"],
        "counts": review["counts"],
        "complete": not run["incomplete"]
        and doc["ok"]
        and review["status"] != "blocked",
        "file": {k: doc[k] for k in ("pages", "tables", "charts", "connectors", "ok")},
        "decisions": {d["id"]: d["status"] for d in review["decisions"]},
        "unmapped": [r["id"] for r in review["requirements"] if not r["records"]],
    }


def result_zip(receipt, scene, files, *, instance_data=None):
    """Package the exact run in CLI format. Never include workspace data or exam files."""
    run = receipt["run"]
    require(
        run["sceneDigest"] == fingerprint(scene)
        and run["inputDigest"] == fingerprint(scene["docs"])
        and run["basis"] == review.revision(scene),
        "原始工作稿与运行回执不一致",
    )
    require(
        set(files) == set(receipt["review"]["artifacts"]) <= {"pptx", "docx", "xlsx"},
        "成品清单不一致",
    )
    payload = {
        **receipt,
        "files": files,
        "project": scene,
        "instanceData": instance_data,
        "view": canvas.resolve(scene),
    }
    data = BytesIO()
    with TemporaryDirectory() as temp, ZipFile(data, "w") as archive:
        folder = Path(temp) / "result"
        cli._save(payload, folder)
        for path in sorted(folder.iterdir()):
            archive.writestr(
                ZipInfo(path.name), path.read_bytes(), compress_type=ZIP_DEFLATED
            )
    return data.getvalue()


def compare(bundle, standalone, hosted, *, flash=False):
    """Validate recorded conditions, not numerical equality or independent authorship."""
    a = _record(bundle, *standalone, "独立运行")
    b = _record(bundle, *hosted, "网页下载")
    for key, label in (
        ("protocol", "运行协议"),
        ("scopeDigest", "项目范围"),
        ("inputDigest", "输入资料"),
        ("model", "模型配置"),
        ("firstRequest", "首轮模型请求"),
    ):
        require(a[key] == b[key], f"两个入口的{label}不一致")
    if flash:
        m = a["model"]
        require(
            m["driver"] == "dsh"
            and m["model"] == dsh.MODEL
            and m["provider"] == dsh.PROVIDER
            and m["version"]
            and m["patch_sha256"] == digest(dsh.patch_bytes(m.get("reasoning_effort"))),
            "回执不是当前配置的 dsh Flash",
        )
        require(a["run"] != b["run"], "两份回执完全相同，不能作为两次独立调用的证据")
    return {
        "format": "ko-host-comparison/1",
        "agent": bundle["digest"],
        "trial": bundle["status"] == "trial",
        "standalone": a,
        "studio": b,
        "conditionsMatch": True,
        "bothComplete": a["complete"] and b["complete"],
        "sameReceipt": a["run"] == b["run"],
        "flashChecked": flash,
        "businessAccepted": False,
        "scope": "仅核对初始运行条件与成品绑定。摘要不能证明来源身份，独立执行、决策内容和可读性需另行核实。",
    }
