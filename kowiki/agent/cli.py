"""Text and JSONL entry points. File selection is always a host operation."""

from __future__ import annotations

import argparse
import json
import os
import secrets
import sys
from contextlib import nullcontext
from pathlib import Path
from tempfile import TemporaryDirectory

from .._files import publish_directory, writer
from ..ontology import require
from ..registry import digest
from ..source_catalog import attachments
from ..sources import fingerprint
from . import attributes, canvas, checkpoint, definition, delivery, host, impact, review, tabulate
from .runtime import Run, _tool_object, verify_selection
from .catalog import LIMIT as CATALOG_LIMIT


def _json(path, limit=64 * 1024 * 1024):
    require(path.is_file() and path.stat().st_size <= limit, "文件不存在或过大")
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=_tool_object)


def _save(result, path):
    if "selection" in result or result["run"].get("kind") == "selection":
        require("selection" in result and result["run"]["kind"] == "selection"
                and not any(result.get(k) for k in ("project", "files", "review", "view")),
                "选案须单独保存，不能包含交付件")
    require(not path.exists(), "输出目录已存在，请新建目录保存本次记录")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with TemporaryDirectory(dir=path.parent) as temp:
        dest = Path(temp) / "result"
        dest.mkdir(mode=0o700)
        docs = {"run": result["run"]}
        if "selection" in result:
            docs["selection"] = result["selection"]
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
    require(previous.get("kind") in ("delivery", "proposal") and not (folder / "selection.json").exists(),
            "只能从实际交付稿继续，选案观察须独立保存")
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
        delivery.check_handoff(previous, state, evaluated, bundle["delivery"].get("binding"), graph=bundle["graph"])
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


def _result_tools(bundle, pin, invoke, *, assessment=False):
    if not pin:
        return {}
    op = bundle["delivery"].get("binding", {}).get("source", {}).get("operation")
    if assessment:
        op = (op or {}).get("decision", {}).get("adoption", {}).get("check")
    require(invoke and invoke.driver == "stdio" and op and pin == op["id"] + "@" + op["sha256"],
            "请用 stdio 明确授权本版的采用检查" if assessment else "请用 stdio 明确授权本版的只读工具")

    def execute(data):
        call = {"id": op["id"], "sha256": op["sha256"], **data}
        if assessment:
            # The selection itself is reproducible. Each exchange must still
            # match its own response, including a retry of the same selection.
            nonce = secrets.token_hex(16)
            request = fingerprint({"assessment": call, "nonce": nonce})
            line = invoke.assessment(call, request, nonce)
        else:
            request = fingerprint(call)
            line = invoke.operation(call, request)
        key = "verdict" if assessment else "datasets"
        reply = json.loads(line, object_pairs_hook=_tool_object)
        require(type(reply) is dict and set(reply) == {"request", key} and reply["request"] == request,
                "宿主响应与只读工具请求不匹配")
        return reply[key]

    return {(op["id"], op["sha256"]): execute}


def _reference_reader(pin, invoke):
    if pin is None:
        return None
    require(invoke and invoke.driver == "stdio", "历史参考须单独授权 stdio 宿主")

    def read(query):
        nonce = secrets.token_hex(16)
        request = fingerprint({"reference": query, "nonce": nonce})
        raw = invoke.reference(query, request, nonce)
        reply = json.loads(raw, object_pairs_hook=_tool_object)
        require(type(reply) is dict and set(reply) == {"request", "packet"} and reply["request"] == request,
                "宿主响应与本轮历史参考请求不符")
        return reply["packet"]

    return read


def parser():
    p = argparse.ArgumentParser(prog="kowiki agent", description="调用或检查独立 Agent")
    sub = p.add_subparsers(dest="action", required=True)
    for cmd, desc in (
        ("run", "执行项目或对话"),
        ("verify-selection", "核对首次选案及原表，不作业务验收"),
        ("verify", "重读实际交付文件"),
        ("returned", "列出在 Office 里改过的 PPT 与本次交付的全部差异"),
        ("investigate", "用原始输入和已提交工作稿自主调查，输出建议"),
        ("inspect", "检查版本与摘要"),
    ):
        q = sub.add_parser(cmd, help=desc)
        q.add_argument("--agent", type=Path, required=True)
        q.add_argument("--pin", required=cmd != "inspect", help="宿主认可的定义摘要")
        q.add_argument("--trial", action="store_true", help="显式允许开发者试做")
        if cmd in ("run", "verify", "verify-selection"):
            q.add_argument("--reference-pin", help="宿主独立核准的试做历史参考摘要")
        if cmd in ("verify", "verify-selection", "investigate", "returned"):
            q.add_argument("--dir", required=True, type=Path)
        if cmd == "returned":
            q.add_argument("--file", required=True, type=Path, help="改过的 .pptx")
        if cmd in ("verify", "verify-selection"):
            q.add_argument("--result-pin", required=cmd == "verify-selection", help="宿主独立保存的完整结果摘要")
            q.add_argument("--run-pin", required=cmd == "verify-selection", help="宿主独立保存的完整运行回执摘要")
        if cmd == "verify":
            q.add_argument("--explain", action="store_true", help="在本地列出待核来源、引用页及前置判断编号，含项目标识")
        if cmd == "verify-selection":
            q.add_argument("--scope", required=True)
            q.add_argument("--request", default="")
            q.add_argument("--input", required=True, type=Path, action="append", help="试做时的原表，保持原顺序")
        if cmd in ("run", "investigate"):
            host.options(q)
        if cmd == "investigate":
            q.add_argument("--input", required=True, type=Path, action="append", help="原始文件或目录，范围与顺序和生成时一致")
            q.add_argument("--out", type=Path, required=True)
        if cmd != "run":
            continue
        q.add_argument("--standard-context", action="store_true", help="多件绑定从标准上下文开始，不折叠字段映射和样例列名")
        q.add_argument("--stop-at-selection", action="store_true", help="仅多方案试做，首次通过采用检查即停，未交付")
        q.add_argument(
            "--input",
            required=True,
            type=Path,
            action="append",
            help="可重复指定文件或目录。仅提供本次项目输入，独立验收答案请另存",
        )
        q.add_argument("--catalog", type=Path, help="已授权的共享实例目录快照")
        q.add_argument("--catalog-pin", help="宿主独立核准的目录摘要")
        q.add_argument("--allow-images", action="store_true", help="授权所选宿主按需读取本次输入图片")
        q.add_argument("--scope", required=True)
        q.add_argument("--column", action="append", default=[], help="逐行 XLSX 的可选目标列头，可按顺序重复指定")
        q.add_argument("--tabular", action="store_true", help="用同一套逐行推导生成可核对的 XLSX 工作表")
        q.add_argument("--result-tool", help="由 stdio 宿主提供匹配的只读工具，填写 id@sha256")
        q.add_argument("--result-check", help="另行授权 stdio 宿主的只读采用检查，填写 id@sha256")
        q.add_argument("--request", default="")
        q.add_argument(
            "--format", choices=definition.briefing.FORMATS, action="append", default=[]
        )
        q.add_argument("--style", type=Path)
        q.add_argument("--out", type=Path, required=True)
        q.add_argument("--turns", type=int, help="模型调用上限，默认出稿 48 轮，对话 24 轮")
        q.add_argument("--diagnostics", type=Path, help="将不含原文的逐轮统计另存为新 JSON 文件，宿主中断时也保留")
        recovery = q.add_mutually_exclusive_group()
        recovery.add_argument("--checkpoint", type=Path, help="普通新稿每轮存入单独的受信私有新目录，含原文")
        recovery.add_argument("--resume-checkpoint", type=Path, help="用同一输入、范围、授权和版本继续普通出稿")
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
    invoke = host.select(args)
    state, run, _, _, report, changed = read_result(args.dir, bundle)
    require(not changed, "交付文件已变化，请使用实际提交的原件")
    inputs = list(attachments(args.input, outside=(args.agent, args.out, args.dir)))
    require(definition.Files(inputs, bundle["guards"]).docs == state["docs"], "调查必须使用同次出稿的输入与顺序")
    with session.staging(args.out) as dest:
        source = session.inputs_only(dest, bundle["goal"], inputs,
                                     guards=bundle["guards"], selected=state["deliveryPlan"].get("inputSelection"),
                                     invoke=invoke)
        audit = discovery.investigate(
            source, bundle, canvas.resolve(state), run_id=run["id"],
            scope=run["scope"], request=state["deliveryPlan"].get("instruction", ""),
            checks=[{"name": "回读检查", "detail": report["counts"]},
                    {"name": "稿件完成状态", "detail": {"incomplete": run["incomplete"]}}],
        )
        session.save(dest / "investigation.json", audit)
    return {"done": True, "run": run["id"], "digest": audit["digest"],
            "findings": len(audit["findings"]), "summary": audit["summary"]}


def _returned(args, bundle):
    from .artifacts import returned

    state, run, _, files, _, changed = read_result(args.dir, bundle)
    require(not changed and "pptx" in files, "交付文件缺失或已变化，请使用实际提交的原件")
    require(args.file.is_file() and args.file.stat().st_size <= 64 * 1024 * 1024, "文件不存在或超过 64 MB")
    raw = args.file.read_bytes()
    mark = returned.stamp(raw)
    require(mark in (None, returned.stamp(files["pptx"])), "这份文件不是由本次交付的 PPT 修改而来")
    report = returned.compare(files["pptx"], canvas.resolve(state), raw)
    # Listing is not acceptance. A person still decides on the result.
    return {"done": True, "ok": not report["conflicts"], "run": run["id"], "stamped": bool(mark), **report}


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
    if args.action == "returned":
        return _returned(args, bundle)
    if args.action == "verify-selection":
        require({p.name for p in args.dir.iterdir()} == {"run.json", "selection.json"},
                "请单独提供选案目录，不能混入交付稿或其他文件")
        checked = verify_selection(
            bundle, attachments(args.input, outside=(args.agent, args.dir)),
            _json(args.dir / "run.json"), _json(args.dir / "selection.json"),
            pin=args.pin, scope=args.scope, instruction=args.request, run_pin=args.run_pin,
            result_pin=args.result_pin, reference_pin=args.reference_pin, extra_guards=blocked,
        )
        return {"done": True, "verified": True, **checked}
    if args.action == "verify":
        state, previous, saved, _, report, changed = read_result(args.dir, bundle)
        require(args.result_pin is None or previous.get("resultDigest") == args.result_pin, "与宿主保存的结果摘要不符")
        require(args.run_pin is None or previous["id"] == args.run_pin, "与宿主保存的运行回执不符")
        if "adoption" in previous:
            require(args.result_pin and args.run_pin, "核对采用记录须提供宿主另存的 --result-pin 与 --run-pin")
        if "historicalReference" in previous or args.reference_pin is not None:
            require(args.run_pin and args.reference_pin
                    and previous.get("historicalReference", {}).get("pin") == args.reference_pin,
                    "核对历史参考须提供宿主另存的 --reference-pin 与 --run-pin")
        ok = (not changed and not previous["incomplete"] and saved["status"] != "blocked"
              and report["status"] != "blocked")
        return {
            "ok": ok,
            "changed": changed,
            "incomplete": previous["incomplete"],
            "recordedStatus": saved["status"],
            "renderedAgain": False,
            **({"adoption": previous["adoption"]} if ok and "adoption" in previous else {}),
            **review.summary(report),
            **({"impact": impact.explain(canvas.resolve(state), bundle["graph"],
                                         projected=report["fileCheck"].get("projectedRecords", []))}
               if getattr(args, "explain", False) and not changed else {}),
        }
    require(
        not args.out.exists() and not args.out.is_symlink(),
        "输出路径已存在，请另选新目录",
    )
    require(
        bool(args.from_run) == bool(args.ask), "对话需要同时指定 --from-run 与 --ask"
    )
    options = {}
    audit = getattr(args, "diagnostics", None)
    resume = getattr(args, "resume_checkpoint", None)
    store = resume or getattr(args, "checkpoint", None)
    stop = getattr(args, "stop_at_selection", False)
    require(not stop or (args.trial and not (store or args.from_run or args.render_check)),
            "选案试验限新试做，不接受续稿、检查点或渲染检查")
    if audit:
        require(not audit.exists() and not audit.is_symlink()
                and not audit.resolve().is_relative_to(args.out.resolve())
                and not args.out.resolve().is_relative_to(audit.resolve())
                and not (args.from_run and audit.resolve().is_relative_to(args.from_run.resolve())),
                "诊断须另存为输出目录之外的新文件")
    if store:
        root = store.resolve()
        require(all(not (p.resolve().is_relative_to(root) or root.is_relative_to(p.resolve()))
                    for p in [args.agent, args.out, args.style, args.from_run, args.catalog, audit, *args.input] if p),
                "请将检查点与输入、成品、定义和诊断分开保存")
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
    invoke = host.select(args)
    run = Run(
        bundle,
        attachments(args.input, outside=(args.agent, args.out, args.style, args.from_run, audit, store, args.catalog)),
        args.scope,
        instruction=args.request,
        style=args.style.read_bytes() if args.style else None,
        formats=args.format,
        tabular=args.tabular,
        columns=args.column,
        result_tools=_result_tools(bundle, args.result_tool, invoke),
        result_checks=_result_tools(bundle, args.result_check, invoke, assessment=True),
        reference_pin=args.reference_pin,
        reference_reader=_reference_reader(args.reference_pin, invoke),
        standard_context=getattr(args, "standard_context", False),
        stop_at_selection=stop,
        pin=args.pin,
        allow_trial=args.trial,
        max_turns=args.turns,
        render_check=args.render_check,
        catalog=_json(args.catalog, CATALOG_LIMIT) if args.catalog else None,
        catalog_pin=args.catalog_pin,
        allow_images=args.allow_images,
        extra_guards=blocked,
        image_reader=invoke.read_images if invoke and args.allow_images else None,
        **options,
    )
    if args.from_run:
        require(
            run.files.docs == options["current"]["docs"],
            "请提供原工作稿的同一份输入，且保持顺序",
        )
    session = checkpoint.session(run, store, owner=host.flag(args), resume=bool(resume),
                                 keep_budget=args.turns is None) if store else nullcontext()
    with session as save:
        def on_step(step):
            if save:
                save(step)
            if not invoke:
                _step(step)

        try:
            result = run.drive(invoke, on_step=on_step) if invoke else run.drive_flash(on_step=on_step)
            _save(result, args.out)
        finally:
            if audit:
                try:
                    with writer(audit, encoding="utf-8") as handle:
                        handle.write(definition.encode(run.diagnostics()))
                except OSError:
                    # An unavailable telemetry sink must not overwrite the host failure
                    # or turn a successfully published delivery into a failed run.
                    print("未能另存诊断文件，请检查保存位置。", file=sys.stderr, flush=True)
    checked = result["review"]
    return {
        "done": True,
        "ok": not result["run"]["incomplete"],
        **({"observed": "selection" in result, "delivered": False, "businessAccepted": False} if stop else {}),
        "run": result["run"]["id"],
        "kind": result["run"]["kind"],
        "message": result["run"]["message"],
        **({"resultDigest": result["run"]["resultDigest"]} if "resultDigest" in result["run"] else {}),
        **{
            key: result["run"][key]
            for key in ("citations", "unreferencedReason", "adoption", "gap", "historicalReference")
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
        host.emit(data)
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
