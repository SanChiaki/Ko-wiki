"""Exercise reference-only delivery on a synthetic inventory, independently of scheduling."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import load_workbook

from kowiki.agent import bindings, cli, definition, delivery, package, review
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.workspace import agent_host, service
from kowiki.workspace.store import Store

DATA = "仓库,货号,入库日,数量\n西区,002,,0\n西区,007,2026-04-08,38\n"
INPUT = [("库存.csv", DATA.encode())]
COLUMNS = ["仓库", "货号", "入库日", "数量"]
FIELDS = {"仓库": "text", "货号": "text", "入库日": "date?", "数量": "integer"}
OP = {"id": "stock", "sha256": "b" * 64, "options": {"basis": {"net": "净量", "gross": "总量"}}}
TOOLS = (OP["id"], OP["sha256"])
SPEC = {
    "source": {"inputs": {"lots": COLUMNS}, "datasets": {
        "lots": {"key": "货号", "fields": FIELDS, "covers": ["lots", "货号"]}}},
    "intro": {"dataset": "lots", "title": "{{仓库}}库存复核", "statement": "仅列出{{仓库}}本次已登记的库存。"},
    "views": {"明细": {"dataset": "lots", "columns": ["货号", "入库日", "数量"]},
              "存量": {"dataset": "lots", "columns": ["货号", "数量"]}},
    "outputs": {"xlsx": ["明细", "存量"], "docx": ["明细"], "pptx": ["明细"]},
}
RECORD = {"tool": "record", "items": [{"id": "raw", "label": "原始凭据", "sql": "SELECT * FROM T1"}]}
COMPUTE = {"tool": "compute", "options": {}}
HOST = {"tool": "compute", "options": {"basis": "net"}}
INSPECT = [{"tool": "inspect", "file": f} for f in SPEC["outputs"]]
DONE = {"tool": "finish", "summary": "bound"}


def bundle(spec=SPEC):
    return definition.seal(
        agent_id="stock", name="复核", edition="0.1.0", goal="交付复核清单",
        graph={"objects": {}, "decisions": {}, "relations": [], "actions": {}, "functions": {}},
        ontology={}, delivery={"binding": spec, "formats": list(spec["outputs"])},
    )


def runner(spec=SPEC, inputs=INPUT, **options):
    item = bundle(spec)
    return Run(item, inputs, "试做", pin=item["digest"], allow_trial=True, **options)


def host_spec():
    spec = deepcopy(SPEC)
    spec["source"]["operation"] = OP
    return spec


def compute(request):
    assert set(request) == {"inputs", "options"}
    rows = request["inputs"]["lots"]
    for row in rows:
        row["数量"] = int(row["数量"]) * (2 if request["options"]["basis"] == "gross" else 1)
    return {"lots": rows}


def draft(task, choice=COMPUTE):
    event = task.accept(choice)
    assert event["ok"], event
    return {"tool": "draft", "result": event["result"]["result"]}


def full(task):
    for msg in (draft(task), *INSPECT, DONE):
        event = task.accept(msg)
        assert event["ok"], event
    return task.finish()


def edit(raw, part, old, new):
    buf = BytesIO()
    with ZipFile(BytesIO(raw)) as source, ZipFile(buf, "w") as target:
        for name in source.namelist():
            data = source.read(name)
            if name == part:
                assert old in data
                data = data.replace(old, new)
            target.writestr(name, data)
    assert part in source.namelist()
    return buf.getvalue()


class TestBinding(unittest.TestCase):
    def test_typed_source_and_projection(self):
        task = runner()
        result = full(task)
        plan = result["project"]["deliveryPlan"]
        self.assertEqual(plan["snapshot"]["datasets"]["lots"][0],
                         {"仓库": "西区", "货号": "002", "入库日": None, "数量": 0})
        with BytesIO(result["files"]["xlsx"]) as stream:
            wb = load_workbook(stream)
            self.assertEqual(wb["明细"]["A5"].value, "002")
            self.assertIsNone(wb["明细"]["B5"].value)
            self.assertTrue(wb["明细"]["B6"].is_date)
            self.assertEqual(wb["明细"]["C5"].value, 0)
            wb.close()
        review_data = result["review"]
        proof = review_data["fileCheck"]["alignment"]
        self.assertTrue(proof["consistent"] and proof["matchesResult"])
        self.assertEqual(proof["fields"], 22)
        self.assertEqual([p["shared"] for p in proof["pairs"]], [6] * 3)
        self.assertFalse(review_data["businessAccepted"])
        self.assertIn("待复核", result["run"]["message"])
        self.assertIn("data!B2", str(result["view"]["facts"]))
        # Reproject, no solver and no Office path in the result.
        spec = {**SPEC, "outputs": {"docx": ["存量", "明细"]}}
        pages, facts, data = bindings.materialize(spec, plan["snapshot"], result["project"]["docs"])
        state = {**result["project"], "pages": pages, "records": facts, "deliveryPlan": {**data, "formats": ["docx"]}}
        audit, files, _ = review.report(state, {})
        self.assertEqual(list(files), ["docx"])
        self.assertIsNone(audit["fileCheck"]["alignment"]["consistent"])
        self.assertEqual(proof["resultDigest"], audit["fileCheck"]["alignment"]["resultDigest"])

    def test_invalid_sources_and_projections(self):
        for alteration in [
            {"intro": {**SPEC["intro"], "statement": "手填 42 {{仓库}}"}},
            {"intro": {**SPEC["intro"], "statement": "{{入库日}}"}},
            {"outputs": {"xlsx": ["明细"], "pptx": ["存量"]}},
            {"views": {"明细": {"dataset": "lots", "columns": ["数量", "货号"]}}},
            {"views": {"明细": {"dataset": "lots", "columns": ["货号"], "where": "数量"}}},
        ]:
            with self.assertRaises(ValueError):
                bundle({**SPEC, **alteration})
        for src in [DATA.replace("007", "002"), DATA.replace("007", ""), DATA.replace("38", "3.1"),
                    DATA.replace("2026-04-08", "2026-02-29"), DATA.replace("38", "1e2"),
                    DATA.replace("西区,007", "东区,007"), DATA.replace("数量", "标称")]:
            self.assertFalse(runner(inputs=[("新.csv", src.encode())]).accept(COMPUTE)["ok"])
        with self.assertRaises(ValueError):
            runner(tabular=True)

    def test_non_slide_deliveries_are_independent_of_slide_limits(self):
        spec = deepcopy(SPEC)
        del spec["outputs"]["pptx"]
        rows = DATA.splitlines()[0] + "\n" + "".join(
            f"西区,K{n:03d}" + "货" * 150 + ",,0\n" for n in range(200)
        )
        task = runner(spec, inputs=[("清单.csv", rows.encode())], max_turns=25)
        response = task.accept(draft(task))
        self.assertTrue(response["ok"], response)
        self.assertEqual(len(task.project["pages"]), 2)
        with self.subTest("full readback"):
            while unread := task.bound.pending(task.checked):
                fmt, offset = next(iter(unread.items()))
                event = task.accept({"tool": "inspect", "file": fmt, "offset": offset})
                self.assertTrue(event["ok"], event)
            self.assertTrue(task.accept(DONE)["ok"])
        result = task.finish()
        self.assertEqual(set(result["files"]), {"xlsx", "docx"})
        self.assertEqual(len(result["review"]["pending"]), 200)
        proof = result["review"]["fileCheck"]["alignment"]
        self.assertEqual(proof["fields"], 1600)
        self.assertTrue(proof["consistent"] and proof["matchesResult"])

    def test_handoff_rejects_an_unrelated_choice_or_scope(self):
        result = full(runner())
        for change in ({"options": {"choice": "other"}}, {"rows": {"lots": 1}}, {"step": 2}):
            run = deepcopy(result["run"])
            run["steps"][0].update(change)
            with self.assertRaises(ValueError):
                delivery.check_handoff(run, result["project"], result["review"], SPEC)

    def test_layout_can_change_without_recalculating_or_reusing_a_submission(self):
        rows = DATA.splitlines()[0] + "\n" + "".join(f"西区,K{i:03d},,0\n" for i in range(10))
        result = full(runner(inputs=[("库存.csv", rows.encode())]))
        state = result["project"]
        snapshot = deepcopy(state["deliveryPlan"]["snapshot"])
        layout = {"xlsx": {"paper": "A3"}, "docx": {"pageBefore": ["明细"]}, "pptx": {"maxRows": 7}}
        spec = {**SPEC, "layout": layout}
        pages, facts, data = bindings.materialize(spec, snapshot, state["docs"])
        current = {**state, "pages": pages, "records": facts, "deliveryPlan": {**state["deliveryPlan"], **data}}
        report, files, _ = review.report(current, {})
        self.assertEqual(report["status"], "review", report["fileCheck"]["errors"])
        self.assertEqual(report["fileCheck"]["alignment"]["resultDigest"], result["run"]["resultDigest"])
        self.assertNotEqual(result["review"]["basis"], report["basis"])
        self.assertEqual([len(t["rows"]) for t in report["fileCheck"]["files"]["pptx"]["readback"]], [5, 5])
        self.assertEqual(state["deliveryPlan"]["snapshot"], snapshot)
        for fmt in files:
            self.assertNotEqual(result["files"][fmt], files[fmt])
            mixed = {**files, fmt: result["files"][fmt]}
            mismatch, _, _ = review.report(current, {}, exports=mixed)
            self.assertEqual(mismatch["status"], "blocked", fmt)
        with self.assertRaises(ValueError):
            delivery.check_handoff(result["run"], current, report, spec)
        for bad in ({"pptx": {"maxRows": True}}, {"docx": {"pageBefore": ["无"]}},
                    {"xlsx": {"paper": "letter"}}, {"docx": {"text": "改写"}}):
            with self.assertRaises(ValueError):
                bundle({**SPEC, "layout": bad})

    def test_distinct_labels_do_not_hide_a_conflict(self):
        spec = deepcopy(SPEC)
        spec["views"]["摘要"] = {"dataset": "lots", "columns": ["货号", "数量"],
                                "labels": ["批次", "净存量"]}
        spec["outputs"]["docx"].append("摘要")
        result = full(runner(spec))
        files = result["files"]
        self.assertIn("净存量", str(result["review"]["fileCheck"]["files"]["docx"]["readback"]))
        raw = files["docx"]
        with ZipFile(BytesIO(raw)) as z:
            xml = z.read("word/document.xml")
        head, tail = xml.rsplit(b">38<", 1)
        wrong = edit(raw, "word/document.xml", xml, head + b">83<" + tail)
        audit, _, _ = review.report(result["project"], {}, exports={**files, "docx": wrong})
        self.assertEqual(audit["status"], "blocked")
        self.assertFalse(audit["fileCheck"]["alignment"]["consistent"])
        spec["views"]["摘要"]["labels"] = ["批次", "批次"]
        with self.assertRaises(ValueError):
            bundle(spec)

    def test_authorized_provider_has_no_format_or_definition(self):
        spec = host_spec()
        for funcs in ({}, {("stock", "c" * 64): compute}):
            with self.assertRaises(ValueError):
                runner(spec, result_tools=funcs)
        task = runner(spec, result_tools={TOOLS: compute})
        self.assertFalse(task.accept({"tool": "compute", "options": {"basis": "other"}})["ok"])
        first = draft(task, HOST)
        self.assertEqual(task.bound.snapshot["sources"]["lots"]["rows"][1]["数量"], "38")
        second = draft(task, {"tool": "compute", "options": {"basis": "gross"}})
        self.assertNotEqual(first, second)
        self.assertFalse(task.accept(first)["ok"])
        self.assertTrue(task.accept(second)["ok"])
        self.assertEqual(task.bound.snapshot["datasets"]["lots"][1]["数量"], 76)
        for msg in [*INSPECT, DONE]:
            self.assertTrue(task.accept(msg)["ok"])
        self.assertEqual(task.finish()["run"]["resultDigest"], task.bound.snapshot["digest"])
        for fn in (lambda d: {}, lambda d: {"lots": compute(d)["lots"][:-1]},
                   lambda d: {"lots": list(reversed(compute(d)["lots"]))},
                   lambda d: {"lots": [{**r, "数量": True} for r in compute(d)["lots"]]}):
            self.assertFalse(runner(spec, result_tools={TOOLS: fn}).accept(HOST)["ok"])

    def test_no_stale_or_handwritten_handoff(self):
        for invalid in ({"tool": "compute", "options": {"other": 1}},
                        {"tool": "edit", "changes": []}, {"tool": "draft", "result": "old"},
                        {"tool": "finish", "summary": "bound", "pages": []}, "broken"):
            task = runner()
            task.accept(draft(task))
            self.assertFalse(task.accept(DONE)["ok"])
            for msg in INSPECT:
                self.assertTrue(task.accept(msg)["ok"])
            self.assertFalse(task.accept({**DONE, "message": "错误主张"})["ok"])
            self.assertFalse(task.accept(invalid)["ok"])
            self.assertFalse(task.accept(DONE)["ok"])
        task = runner()
        task.accept(draft(task))
        task.outputs["xlsx"] += b"x"
        self.assertFalse(task.accept(INSPECT[0])["ok"])

    def test_all_physical_rows_are_shown_before_finish(self):
        rows = DATA.splitlines()[0] + "\n" + "".join(f"西区,K{n:03d},,0\n" for n in range(53))
        task = runner(inputs=[("新.csv", rows.encode())])
        task.accept(draft(task))
        first = task.accept(INSPECT[0])
        self.assertTrue(first["ok"], first)
        self.assertEqual(first["result"]["end"], 50)
        self.assertFalse(task.accept({**INSPECT[0], "offset": 51})["ok"])
        self.assertFalse(task.accept(DONE)["ok"])
        while pending := task.bound.pending(task.checked):
            fmt, offset = next(iter(pending.items()))
            event = task.accept({"tool": "inspect", "file": fmt, "offset": offset})
            self.assertTrue(event["ok"], event)
        self.assertTrue(task.accept(DONE)["ok"])
        result = task.finish()
        result["run"]["steps"].pop(-2)
        with self.assertRaises(ValueError):
            delivery.check_handoff(result["run"], result["project"], result["review"], SPEC)

    def test_cross_file_disagreement_and_same_error_are_distinct(self):
        result = full(runner())
        originals = result["files"]
        corrupt = {}
        for fmt, part in (("docx", "word/document.xml"), ("pptx", "ppt/slides/slide1.xml"),
                          ("xlsx", "xl/worksheets/sheet1.xml")):
            corrupt[fmt] = edit(originals[fmt], part, b">38<", b">39<")
            checked, _, _ = review.report(result["project"], {}, exports={**originals, fmt: corrupt[fmt]})
            self.assertEqual(checked["status"], "blocked")
            self.assertFalse(checked["fileCheck"]["alignment"]["consistent"])
        corrupt["xlsx"] = edit(corrupt["xlsx"], "xl/worksheets/sheet2.xml", b">38<", b">39<")
        checked, _, _ = review.report(result["project"], {}, exports=corrupt)
        self.assertEqual(checked["status"], "blocked")
        proof = checked["fileCheck"]["alignment"]
        self.assertTrue(proof["consistent"])
        self.assertFalse(proof["matchesResult"])
        for fmt in originals:
            checked, _, _ = review.report(result["project"], {}, exports={k: v for k, v in originals.items() if k != fmt})
            self.assertEqual(checked["status"], "blocked")

    def test_hidden_and_altered_adoption(self):
        result = full(runner())
        files = result["files"]
        for fmt, path, before, after in [
            ("docx", "word/document.xml", b"<w:rPr>", b"<w:rPr><w:vanish/>"),
            ("xlsx", "xl/worksheets/sheet1.xml", b'<row r="6"', b'<row hidden="1" r="6"'),
            ("pptx", "ppt/slides/slide1.xml", b"<p:sld ", b'<p:sld show="0" '),
        ]:
            extra = edit(files[fmt], path, before, after)
            audit, _, _ = review.report(result["project"], {}, exports={**files, fmt: extra})
            self.assertEqual(audit["status"], "blocked")
        state = result["project"]
        state["pages"][0]["items"][0]["text"] = "手动改写"
        self.assertEqual(review.report(state, {}, exports=files)[0]["status"], "blocked")
        with self.assertRaises(ValueError):
            bindings.validate(state)

    def test_readable_values_cannot_be_removed_by_formatting(self):
        result = full(runner())
        files = result["files"]
        for fmt, path, before, after in [
            ("docx", "word/document.xml", b'<w:color w:val="152F49"', b'<w:color w:val="FFFFFF"'),
            ("docx", "word/document.xml", b'<w:trPr>', b'<w:trPr><w:trHeight w:val="1" w:hRule="exact"/>'),
            ("docx", "word/document.xml", b'w:line="245" w:lineRule="auto"', b'w:line="1" w:lineRule="exact"'),
            ("xlsx", "xl/styles.xml", b'<color rgb="FF173B4D"', b'<color rgb="FFFFFFFF"'),
            ("xlsx", "xl/worksheets/sheet1.xml", b'<sheetView ', b'<sheetView showZeros="0" '),
            ("xlsx", "xl/worksheets/sheet1.xml", b'width="35.7109375"', b'width="4.5"'),
            ("pptx", "ppt/slides/slide1.xml", b'<a:srgbClr val="163C50"', b'<a:srgbClr val="FFFFFF"'),
            ("pptx", "ppt/slides/slide1.xml", b'<p:xfrm><a:off x="457200"', b'<p:xfrm><a:off x="18450000"'),
        ]:
            with self.subTest(fmt=fmt, attribute=before):
                raw = edit(files[fmt], path, before, after)
                audit, _, _ = review.report(result["project"], {}, exports={**files, fmt: raw})
                self.assertEqual(audit["status"], "blocked")
                self.assertFalse(audit["fileCheck"]["files"][fmt]["ok"])

    def test_nullable_statement_and_independent_date_axis(self):
        spec = host_spec()
        spec["source"]["datasets"]["lots"]["fields"].update(出库日="date?", 展示="bool")
        spec["source"]["datasets"]["days"] = {"key": "开放日", "fields": {"开放日": "date"}}
        spec["views"]["区间"] = {"dataset": "lots", "columns": ["货号", "入库日", "出库日"],
                                "timeline": {"axis": "days", "start": "入库日", "end": "出库日"}}
        spec["outputs"]["xlsx"].append("区间")
        spec["intro"].update(where="展示", statement={"ifPresent": "出库日", "present": "{{出库日}} 出库。",
                                                    "absent": "{{货号}} 未安排出库。"})

        def make(visible, end="2026-04-10"):
            def compute_spans(data):
                rows = compute(data)["lots"]
                for i, row in enumerate(rows):
                    row.update(出库日=end if i else None, 展示=i == visible)
                return {"lots": rows, "days": [{"开放日": "2026-04-08"}, {"开放日": "2026-04-10"}]}
            return runner(spec, result_tools={TOOLS: compute_spans})

        self.assertFalse(make(1, "2026-04-09").accept(HOST)["ok"])
        for i, statement in enumerate(("002 未安排出库。", "2026-04-10 出库。")):
            task = make(i)
            for msg in [draft(task, HOST), *INSPECT, DONE]:
                self.assertTrue(task.accept(msg)["ok"], task.memory[-1])
            result = task.finish()
            self.assertIn(statement, result["run"]["message"])
            table = result["review"]["fileCheck"]["files"]["xlsx"]["readback"][-1]
            self.assertEqual(table["spans"], [[], ["2026-04-08", "2026-04-10"]])
            files = result["files"]
            modified = edit(files["xlsx"], "xl/sharedStrings.xml", "●".encode(), "○".encode())
            changed = review.report(result["project"], {}, exports={**files, "xlsx": modified})[0]
            self.assertEqual(changed["status"], "blocked")

    def test_portable_stdio_pinned_host_and_studio(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        b = bundle(host_spec())
        for name, data in package.entries(b).items():
            target = root / name
            target.parent.mkdir(exist_ok=True, parents=True)
            target.write_bytes(data)
        (root / INPUT[0][0]).write_bytes(INPUT[0][1])
        draft_action = draft(runner(host_spec(), result_tools={TOOLS: compute}), HOST)
        steps = [RECORD, HOST, draft_action, *INSPECT, DONE]
        payload = {"inputs": {"lots": [{"仓库": "西区", "货号": "002", "入库日": None, "数量": "0"},
                                        {"仓库": "西区", "货号": "007", "入库日": "2026-04-08", "数量": "38"}]},
                   "options": HOST["options"]}
        request = fingerprint({**payload, "id": TOOLS[0], "sha256": TOOLS[1]})
        provider = {"request": request, "datasets": compute(payload)}
        args = [sys.executable, "-sB", "-m", "kowiki.agent", "run", "--agent", "agent.json",
                "--pin", b["digest"], "--scope", "试做", "--input", INPUT[0][0], "--trial",
                "--stdio", "--result-tool", "@".join(TOOLS), "--out", "frozen"]
        seq = [*steps[:2], provider, *steps[2:]]
        proc = subprocess.run(args, cwd=root, input="".join(definition.encode(x) + "\n" for x in seq),
                              capture_output=True, encoding="utf8", timeout=35)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        frames = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertNotIn("prompt", frames[2])
        self.assertEqual(frames[2]["request"], request)
        folder = root / "frozen"
        scene, previous, _, files, checked, changed = cli.read_result(folder, b)
        self.assertFalse(changed or previous["incomplete"])
        self.assertEqual(len(previous["steps"]), len(steps))
        for message, step in zip([f for f in frames if "prompt" in f], previous["steps"], strict=True):
            self.assertEqual(step["receipt"]["input_sha256"], digest(message["prompt"].encode()))
        store = Store(root / "store")
        answers = iter(steps)

        def invoke(prompt, **kwargs):
            message = definition.encode(next(answers))
            return message, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(message.encode())}

        with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
            saved = agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]},
                                                INPUT, "试做", {}, None, result_tools={TOOLS: compute})
        for k in ("records", "deliveryPlan", "pages"):
            self.assertEqual(saved[k], scene[k])
        self.assertEqual(saved["agentReview"]["fileCheck"]["alignment"], checked["fileCheck"]["alignment"])
        for fmt, file in saved["agentReview"]["artifacts"].items():
            raw = store.blob(saved["id"], file["sha256"])
            self.assertEqual(digest(raw), file["sha256"])
            if fmt != "pptx":  # the deck records the host's project id
                self.assertEqual(raw, files[fmt])
        saved["rev"] += 1
        saved["name"] = "已更名"
        actor = type("Reader", (), {"allows": lambda _, pid: pid == saved["id"]})()
        downloads = agent_host.frozen_outputs(store, saved)
        for fmt in downloads:
            self.assertEqual(service.download(store, saved, actor, {"what": fmt})[1], downloads[fmt])
        archive = service.download(store, saved, actor, {"what": "bundle"})[1]
        with ZipFile(BytesIO(archive)) as z:
            for fmt in downloads:
                self.assertEqual(z.read("delivery." + fmt), downloads[fmt])
        with patch.object(agent_host, "_pinned", return_value=b):
            self.assertEqual(agent_host.check(store, saved), saved["agentReview"])
        changed = deepcopy(saved)
        changed["pages"][0]["items"][1]["text"] = "改写"
        with self.assertRaises(ValueError):
            service.download(store, changed, actor, {"what": "docx"})
        with patch.object(store, "blob", side_effect=FileNotFoundError):
            with self.assertRaises(ValueError):
                service.download(store, saved, actor, {"what": "xlsx"})
        (folder / "result.json").write_text("{}", encoding="utf8")
        with self.assertRaises(ValueError):
            cli.read_result(folder, b)
