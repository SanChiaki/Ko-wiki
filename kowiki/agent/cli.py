"""Text and JSONL entry points. File selection is always a host operation."""

from __future__ import annotations

import argparse
import base64
import json
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from .._files import publish_directory
from ..ontology import require
from ..registry import digest
from ..source_catalog import attachments
from ..sources import fingerprint
from . import attributes, canvas, definition, delivery, review, tabulate
from .runtime import Run, _tool_object


def _json(path, limit=64 * 1024 * 1024):
    require(path.is_file() and path.stat().st_size <= limit, "文件不存在或过大")
    return json.loads(path.read_text(encoding="utf-8"))


def _save(result, path):
    require(not path.exists(), "输出目录已存在，请新建目录保存本次记录")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        dest = Path(temp) / "result"
        dest.mkdir(mode=0o700)
        docs = {"run": result["run"]}
        if result["project"]:
            docs.update(
                scene=result["project"],
                evaluation=result["review"],
                lineage=result["view"],
            )
            receipt = result["project"]["deliveryPlan"].get("instanceData")
            if snapshot := result["project"]["deliveryPlan"].get("snapshot"):
                docs["result"] = snapshot
            if receipt:
                index = result.get("instanceData")
                require(index and attributes.receipt(index) == receipt, "缺少对应本次运行的实例取值")
                docs["instance-values"] = index
            for fmt, raw in result["files"].items():
                (dest / ("delivery." + fmt)).write_bytes(raw)
        for name, data in docs.items():
            (dest / (name + ".json")).write_text(
                definition.encode(data), encoding="utf-8"
            )
        require(not path.exists() and not path.is_symlink(), "目标已存在，停止写入")
        publish_directory(dest, path)


def _resume(folder, bundle):
    previous = _json(folder / "run.json")
    require(
        previous["agent"]["digest"] == bundle["digest"]
        and previous["id"]
        == fingerprint({k: v for k, v in previous.items() if k != "id"}),
        "运行记录或 Agent 版本不符",
    )
    state = _json(folder / "scene.json")
    evaluated = _json(folder / "evaluation.json")
    require(
        review.revision(state) == previous["basis"]
        and previous.get("sceneDigest") == fingerprint(state)
        and previous.get("evaluationDigest") == fingerprint(evaluated)
        and evaluated["basis"] == previous["basis"]
        and previous["inputDigest"] == fingerprint(state["docs"]),
        "原工作稿、评测或输入登记已变化",
    )
    plan = state["deliveryPlan"]
    if {"binding", "snapshot"} & plan.keys() or "binding" in bundle["delivery"]:
        delivery.check_handoff(previous, state, evaluated, bundle["delivery"].get("binding"))
        expected = {"delivery." + fmt for fmt in plan["binding"]["outputs"]}
        observed = {p.name for p in folder.iterdir() if p.name.casefold().startswith("delivery.")}
        require(observed == expected, "目录内交付件缺失或多出其他版本文件")
        require(fingerprint(_json(folder / "result.json")) == fingerprint(plan["snapshot"])
                and fingerprint(_json(folder / "lineage.json")) == fingerprint(canvas.resolve(state)),
                "结构化结果或血缘记录与工作稿不符")
    if plan.get("worksheet"):
        require(fingerprint(_json(folder / "lineage.json")) == fingerprint(canvas.resolve(state)),
                "逐行工作表的血缘文件与工作稿不符")
        tabulate.check_handoff(previous, plan["worksheet"], evaluated, bundle["graph"].get("rowPlan"))
    if plan.get("instanceData"):
        path = folder / "instance-values.json"
        require(path.is_file() and path.stat().st_size <= 64*1024**2
                and digest(path.read_bytes()) == plan["instanceData"]["sha"], "实例取值文件缺失或已变化")
        attributes.check(_json(path), plan["instancePlan"], state["docs"].values())
    return state, previous, evaluated


def _step(step):
    print(
        f"{step['step']:02d}  {step['label']}  " + ("完成" if step["ok"] else "需修正"),
        file=sys.stderr,
        flush=True,
    )


def _read_host(prompt, **parts):
    message = {} if prompt is None else {"prompt": prompt}
    print(definition.encode({"done": False, **message, **parts}), flush=True)
    line = sys.stdin.buffer.readline(800002)
    require(
        line and len(line) <= 800001 and line.endswith(b"\n"),
        "宿主已断开或工具请求过长",
    )
    return line


def _result_tools(bundle, pin, stdio):
    if not pin:
        return {}
    op = bundle["delivery"].get("binding", {}).get("source", {}).get("operation")
    require(stdio and op and pin == op["id"] + "@" + op["sha256"], "请用 stdio 明确授权本版的只读工具")

    def execute(data):
        call = {"id": op["id"], "sha256": op["sha256"], **data}
        request = fingerprint(call)
        line = _read_host(None, operation=call, request=request)
        reply = json.loads(line, object_pairs_hook=_tool_object)
        require(type(reply) is dict and set(reply) == {"request", "datasets"} and reply["request"] == request,
                "宿主响应与只读工具请求不匹配")
        return reply["datasets"]

    return {(op["id"], op["sha256"]): execute}


def _host_images(prompt, pages):
    return _read_host(prompt, images=[base64.b64encode(p).decode("ascii") for p in pages]).decode().strip()


def _host_investigation(prompt, *, timeout):
    # The host controls its model and timeout. Receipts attest the exact JSONL payload.
    raw = _read_host(prompt).rstrip(b"\r\n")
    return raw.decode(), {"driver": "stdio", "input_sha256": digest(prompt.encode()),
                          "output_sha256": digest(raw)}


def _stdio(run):
    while not run.result:
        prompt = run.prompt()
        line = _read_host(prompt)
        run.accept(
            line.decode(),
            {"driver": "stdio", "input_sha256": digest(prompt.encode()),
             "output_sha256": digest(line.rstrip(b"\r\n"))},
        )
    return run.finish()


def parser():
    p = argparse.ArgumentParser(prog="kowiki agent", description="调用或检查独立 Agent")
    sub = p.add_subparsers(dest="action", required=True)
    for cmd, desc in (
        ("run", "执行项目或对话"),
        ("verify", "重读实际交付文件"),
        ("investigate", "用原始输入和已提交工作稿自主调查，输出建议"),
        ("inspect", "检查版本与摘要"),
    ):
        q = sub.add_parser(cmd, help=desc)
        q.add_argument("--agent", type=Path, required=True)
        q.add_argument("--pin", required=cmd != "inspect", help="宿主认可的定义摘要")
        q.add_argument("--trial", action="store_true", help="显式允许开发者试做")
        if cmd in ("verify", "investigate"):
            q.add_argument("--dir", required=True, type=Path)
        if cmd == "verify":
            q.add_argument("--result-pin", help="宿主独立保存的完整结果摘要")
        if cmd in ("run", "investigate"):
            group = q.add_mutually_exclusive_group(required=True)
            group.add_argument("--allow-dsh", action="store_true", help="授权使用本机 dsh Flash")
            group.add_argument("--stdio", action="store_true", help="宿主自行调用模型，每行一个 JSON 对象")
        if cmd == "investigate":
            q.add_argument("--input", required=True, type=Path, action="append", help="原始文件或目录，范围与顺序和生成时一致")
            q.add_argument("--out", type=Path, required=True)
        if cmd != "run":
            continue
        q.add_argument(
            "--input",
            required=True,
            type=Path,
            action="append",
            help="可重复指定文件或目录。仅提供本次项目输入，独立验收答案请另存",
        )
        q.add_argument("--allow-images", action="store_true", help="授权所选宿主按需读取本次输入图片")
        q.add_argument("--scope", required=True)
        q.add_argument("--column", action="append", default=[], help="逐行 XLSX 的可选目标列头，可按顺序重复指定")
        q.add_argument("--tabular", action="store_true", help="用同一套逐行推导生成可核对的 XLSX 工作表")
        q.add_argument("--result-tool", help="由 stdio 宿主提供匹配的只读工具，填写 id@sha256")
        q.add_argument("--request", default="")
        q.add_argument(
            "--format", choices=definition.briefing.FORMATS, action="append", default=[]
        )
        q.add_argument("--style", type=Path)
        q.add_argument("--out", type=Path, required=True)
        q.add_argument("--turns", type=int, help="模型调用上限，默认出稿 48 轮，对话 24 轮")
        q.add_argument(
            "--render-check",
            action="store_true",
            default=None,
            help="本机用 LibreOffice 和 pdftotext 核对生成表格的文字位置",
        )
        q.add_argument("--from-run", type=Path)
        q.add_argument("--ask", help="围绕前一版工作稿提问或提交改稿要求")
    return p


def read_result(folder, bundle):
    """Read a frozen result once, verify its manifest and re-inspect the actual bytes."""
    state, previous, saved = _resume(folder, bundle)
    formats = definition.briefing.formats(state["deliveryPlan"]["formats"])
    require(
        formats and set(formats) == set(saved["artifacts"]), "文件清单与评测不一致"
    )
    files = {fmt: (folder / ("delivery." + fmt)).read_bytes() for fmt in formats}
    # A supplied directory is untrusted. Never open it in Office.
    report, _, _ = review.report(
        state, bundle["graph"], exports=files, render_check=False
    )
    changed = [
        k for k, v in report["artifacts"].items() if v != saved["artifacts"].get(k)
    ]
    return state, previous, saved, files, report, changed


def _investigate(args, bundle):
    from . import canvas
    from .authoring import discovery, session

    require(not args.out.exists() and not args.out.is_symlink(), "请使用新的调查目录")
    require(args.allow_dsh != args.stdio, "请选择本次授权的模型宿主")
    state, run, _, _, report, changed = read_result(args.dir, bundle)
    require(not changed, "交付文件已变化，请使用实际提交的原件")
    inputs = list(attachments(args.input, outside=(args.agent, args.out, args.dir)))
    require(definition.Files(inputs, bundle["guards"]).docs == state["docs"], "调查必须使用同次出稿的输入与顺序")
    with session.staging(args.out) as dest:
        source = session.inputs_only(dest, bundle["goal"], inputs,
                                     guards=bundle["guards"], selected=state["deliveryPlan"].get("inputSelection"),
                                     invoke=_host_investigation if args.stdio else None)
        audit = discovery.investigate(
            source, bundle, canvas.resolve(state), run_id=run["id"],
            scope=run["scope"], request=state["deliveryPlan"].get("instruction", ""),
            checks=[{"name": "回读检查", "detail": report["counts"]},
                    {"name": "稿件完成状态", "detail": {"incomplete": run["incomplete"]}}],
        )
        session.save(dest / "investigation.json", audit)
    return {"done": True, "run": run["id"], "digest": audit["digest"],
            "findings": len(audit["findings"]), "summary": audit["summary"]}


def execute(args, *, blocked=()):
    bundle = _json(args.agent, 4_000_000)
    definition.verify(
        bundle, pin=args.pin, allow_trial=args.trial or args.action == "inspect"
    )
    if args.action == "inspect":
        return {
            k: bundle[k]
            for k in ("id", "name", "version", "format", "digest", "status", "ontology")
        }
    if args.action == "investigate":
        return _investigate(args, bundle)
    if args.action == "verify":
        _, previous, saved, _, report, changed = read_result(args.dir, bundle)
        require(not args.result_pin or previous.get("resultDigest") == args.result_pin, "与宿主保存的结果摘要不符")
        return {
            "ok": not changed
            and not previous["incomplete"]
            and saved["status"] != "blocked"
            and report["status"] != "blocked",
            "changed": changed,
            "incomplete": previous["incomplete"],
            "recordedStatus": saved["status"],
            "renderedAgain": False,
            **review.summary(report),
        }
    require(
        not args.out.exists() and not args.out.is_symlink(),
        "输出路径已存在，请另选新目录",
    )
    require(
        bool(args.from_run) == bool(args.ask), "对话需要同时指定 --from-run 与 --ask"
    )
    options = {}
    if args.from_run:
        state, previous, evaluated = _resume(args.from_run, bundle)
        if state["deliveryPlan"].get("binding"):
            require(all(digest((args.from_run / ("delivery." + fmt)).read_bytes()) == meta["sha256"]
                        for fmt, meta in evaluated["artifacts"].items()), "本组成品缺失或改变，请重新生成")
        if state["deliveryPlan"].get("worksheet"):
            raw = args.from_run / "delivery.xlsx"
            expected = evaluated["artifacts"]["xlsx"]
            require(raw.is_file() and raw.stat().st_size == expected["bytes"]
                    and digest(raw.read_bytes()) == expected["sha256"], "逐行成品缺失或改变，请核对后另行试做")
        require(
            previous["scope"] == args.scope, "请保持原项目范围，改变范围需要重新出稿"
        )
        options = {
            "current": {**state, "review": review.summary(evaluated)},
            "question": args.ask,
            "revision": state["rev"] + 1,
        }
    run = Run(
        bundle,
        attachments(args.input, outside=(args.agent, args.out, args.style, args.from_run)),
        args.scope,
        instruction=args.request,
        style=args.style.read_bytes() if args.style else None,
        formats=args.format,
        tabular=args.tabular,
        columns=args.column,
        result_tools=_result_tools(bundle, args.result_tool, args.stdio),
        pin=args.pin,
        allow_trial=args.trial,
        max_turns=args.turns,
        render_check=args.render_check,
        allow_images=args.allow_images,
        extra_guards=blocked,
        image_reader=_host_images if args.stdio and args.allow_images else None,
        **options,
    )
    if args.from_run:
        require(
            run.files.docs == options["current"]["docs"],
            "请提供原工作稿的同一份输入，且保持顺序",
        )
    result = _stdio(run) if args.stdio else run.drive_flash(on_step=_step)
    _save(result, args.out)
    checked = result["review"]
    return {
        "done": True,
        "ok": not result["run"]["incomplete"],
        "kind": result["run"]["kind"],
        "message": result["run"]["message"],
        **({"resultDigest": result["run"]["resultDigest"]} if "resultDigest" in result["run"] else {}),
        **{
            key: result["run"][key]
            for key in ("citations", "unreferencedReason")
            if key in result["run"]
        },
        "evaluation": review.summary(checked) if checked else None,
        "out": str(args.out),
    }


def main(argv=None):
    args = parser().parse_args(argv)
    previous = os.umask(0o077)
    try:
        data = execute(args)
        print(definition.encode(data), flush=True)
        return 1 if data.get("ok") is False else 0
    except (
        ValueError,
        TypeError,
        OSError,
        KeyError,
        RecursionError,
        AttributeError,
    ) as exc:
        print(
            definition.encode({"done": True, "ok": False, "error": str(exc)[:460]}),
            file=sys.stderr,
        )
        return 2
    finally:
        os.umask(previous)
