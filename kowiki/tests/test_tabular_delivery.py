"""Actor-independent XLSX checks. Synthetic work packages, never business answers."""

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

from openpyxl import load_workbook

from kowiki.agent import algebra, cli, definition, review, row_plan
from kowiki.agent.artifacts import output_review
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store

DATA = "已用,工作包,计划,签字\n5,001,5,收到\n4,003,7,未收\n3,002,6,收到\n"
COLUMNS = ["工作包", "剩余", "结论", "缺口", "依据"]
STEPS = [
    {"name": "有效", "expr": ["=", "$签字", "收到"]},
    {"name": "待办", "expr": ["if", "$有效", ["-", "$计划", "$已用"], None]},
    {"name": "结论", "expr": ["if", "$有效", "可用", "待补"]},
]
PLAN = {
    "format": row_plan.FORMAT, "study": "7" * 64, "version": "contrasted", "untested": 1,
    "key": "工作包",
    "inputs": {
        "计划": {"type": "number", "nullable": False, "categories": []},
        "已用": {"type": "number", "nullable": False, "categories": []},
        "签字": {"type": "text", "nullable": False, "categories": [fingerprint(x) for x in ("收到", "未收")]},
    },
    "steps": STEPS, "outputs": [{"name": "待办", "type": "number"}, {"name": "结论", "type": "text"}],
}
SOURCE = {"tool": "record", "items": [{"id": "raw", "label": "取证", "sql": "SELECT * FROM T1"}]}
TRIAL = {"tool": "derive", "table": "T1", "key": "工作包", "use": "trial"}
PROPOSAL = {"tool": "derive", "table": "T1", "key": "工作包", "steps": STEPS, "outputs": ["待办", "结论"]}
SHEET = {"title": "计划差额", "rename": {"待办": "剩余"},
         "flags": [{"name": "缺口", "fields": {"签字": "未收"},
                    "by": "结论", "show": {"待补": True, "可用": False}, "none": "无"}],
         "explain": {"name": "依据", "notes": [{"when": {"结论": "待补"}, "text": "签字未收到，余额待复核"}]}}
DRAFT = {"tool": "draft", "sheet": SHEET}
DONE = {"tool": "finish", "summary": "worksheet"}


def bundle(plan=PLAN, **options):
    return definition.seal(
        agent_id="trial", name="计划试算", edition="0.1.0", goal="制作计划复核表",
        graph={"objects": {}, "decisions": {}, "relations": [], "actions": {}, "functions": {},
               **({"rowPlan": plan} if plan else {})}, ontology={}, delivery={}, **options,
    )


def host(messages):
    it = iter(messages)

    def reply(prompt, **kw):
        raw = definition.encode(next(it))
        return raw, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(raw.encode())}

    return reply


def inputs(data=DATA):
    return [("计划.csv", data.encode())]


def run(data=DATA, *, plan=PLAN, **options):
    spec = bundle(plan)
    return Run(spec, inputs(data), "核对范围", pin=spec["digest"], allow_trial=True, **options)


def send(task, message):
    return task.accept(definition.encode(message))


def output(data=DATA, plan=PLAN):
    task = run(data, plan=plan, columns=COLUMNS, tabular=True)
    return task.drive(host([SOURCE, TRIAL if plan else PROPOSAL, DRAFT, DONE]))


class Tabular(unittest.TestCase):
    def test_trial_and_new_proposal_use_the_same_records(self):
        for plan in (PLAN, None):
            result = output(plan=plan)
            report = result["review"]
            self.assertFalse(result["run"]["incomplete"])
            self.assertFalse(report["businessAccepted"])
            self.assertEqual(report["status"], "review")
            self.assertEqual([s["tool"] for s in result["run"]["steps"]], ["record", "derive", "draft", "finish"])
            spec = result["project"]["deliveryPlan"]["worksheet"]
            self.assertEqual(result["run"]["steps"][1]["coreDigest"], spec["coreDigest"])
            tab, = report["fileCheck"]["files"]["xlsx"]["tables"]
            self.assertEqual(tab["columns"], COLUMNS)
            self.assertEqual([r[:4] for r in tab["rows"]],
                             [["001", 0, "可用", "无"], ["003", None, "待补", "签字"], ["002", 3, "可用", "无"]])
            self.assertIn("剩余 待核", tab["rows"][1][-1])
            self.assertIn("签字未收到", tab["rows"][1][-1])
            facts = result["project"]["records"]
            for keys in spec["links"]:
                self.assertEqual(facts[keys[0]]["scope"], facts[keys[1]]["scope"])
            # The unselected arithmetic branch cannot supply evidence for a withheld result.
            self.assertEqual([facts[k]["label"] for k in facts[spec["links"][1][1]]["parents"]], ["工作包", "签字"])
            self.assertEqual(facts[spec["links"][0][0]]["evidence"][0]["location"], "data!B2")

    def test_cli_stdio_and_private_host(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        store = Store(root / "store")
        spec = bundle()
        pack = root / "agent.json"
        pack.write_text(definition.encode(spec), encoding="utf8")
        path = root / inputs()[0][0]
        path.write_bytes(inputs()[0][1])
        sequence = [SOURCE, TRIAL, DRAFT, DONE]
        folder = root / "delivery"
        args = [sys.executable, "-B", "-X", "utf8", "-m", "kowiki.agent", "run",
                "--agent", str(pack), "--pin", spec["digest"], "--scope", "核对范围",
                "--input", str(path), "--out", str(folder), "--trial", "--stdio", "--tabular"]
        for name in COLUMNS:
            args.extend(["--column", name])
        proc = subprocess.run(args, input="".join(definition.encode(m) + "\n" for m in sequence),
                              capture_output=True, encoding="utf8", timeout=35)
        self.assertEqual(proc.returncode, 0, proc.stderr[-600:])
        scene, previous, _, files, checked, changed = cli.read_result(folder, spec)
        self.assertFalse(changed or previous["incomplete"])
        requests = [json.loads(row) for row in proc.stdout.splitlines()]
        self.assertEqual(len(requests), len(sequence) + 1)
        for message, prompt, step in zip(sequence, requests[:-1], previous["steps"], strict=True):
            self.assertEqual(step["receipt"]["input_sha256"], digest(prompt["prompt"].encode()))
            self.assertEqual(step["receipt"]["output_sha256"], digest(definition.encode(message).encode()))
        with patch("kowiki.agent.dsh.run", side_effect=host(sequence)), patch.object(agent_host.bridge, "enabled", return_value=True):
            saved = agent_host.checkpoint_trial(store, {"checkpointTrial": spec, "id": spec["id"]},
                                               inputs(), "核对范围", {"columns": COLUMNS}, None)
        self.assertEqual(saved["deliveryPlan"], scene["deliveryPlan"])
        self.assertEqual(saved["records"], scene["records"])
        self.assertEqual(saved["agentReview"]["fileCheck"], checked["fileCheck"])
        self.assertEqual(store.blob(saved["id"], checked["artifacts"]["xlsx"]["sha256"]), files["xlsx"])
        (folder / "delivery.xlsx").write_bytes(b"broken")
        *_, newer, changes = cli.read_result(folder, spec)
        self.assertEqual(changes, ["xlsx"])
        self.assertEqual(newer["status"], "blocked")

    def test_scope_and_override_fail_closed(self):
        with self.assertRaises(ValueError):
            bundle(released=True)
        with self.assertRaises(ValueError):
            bundle({**PLAN, "steps": [*STEPS, {"name": "伪", "expr": ["eval", "$签字"]}]})
        with self.assertRaises(ValueError):
            run(formats=["pptx"])
        for data in (DATA.replace("003", "001"), DATA.replace("003", ""), DATA.replace("未收", "其他"),
                     DATA.replace("4,003", ",003"), DATA.replace("计划", "已用")):
            with self.subTest(data=data):
                self.assertFalse(send(run(data), TRIAL)["ok"])
        task = run(columns=COLUMNS)
        for bad in (PROPOSAL, {**TRIAL, "steps": STEPS}, {**TRIAL, "key": "计划"}, DRAFT):
            self.assertFalse(send(task, bad)["ok"])
        self.assertTrue(send(task, TRIAL)["ok"])
        for bad in ({"tool": "draft", "pages": []}, {**DRAFT, "pages": []},
                    {"tool": "draft", "sheet": {**SHEET, "flags": []}},
                    {"tool": "draft", "sheet": {**SHEET, "rename": {"待办": "结论"}}},
                    {"tool": "draft", "sheet": {**SHEET, "explain": {"name": "依据", "notes": [{"text": "余4"}]}}},
                    {"tool": "draft", "sheet": {**SHEET, "flags": [{**SHEET["flags"][0], "show": {"待补": True}}]}}):
            self.assertFalse(send(task, bad)["ok"])
        self.assertTrue(send(task, DRAFT)["ok"])
        self.assertFalse(send(task, {**TRIAL, "table": "T2"})["ok"])
        self.assertFalse(send(task, DONE)["ok"])
        self.assertTrue(send(task, TRIAL)["ok"])
        self.assertTrue(send(task, DRAFT)["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        task.outputs["xlsx"] += b"changed"
        with self.assertRaises(ValueError):
            task.finish()

    def test_missing_class_can_return_to_the_model_calculation(self):
        task = run(plan=None, tabular=True, columns=COLUMNS)
        missing = {**PROPOSAL, "steps": STEPS[:-1], "outputs": ["待办"]}
        self.assertTrue(send(task, missing)["ok"])
        self.assertIn("结论", task.context()["requestReview"]["unassignedColumns"])
        self.assertNotIn("supplement", task.context()["requestReview"])
        self.assertFalse(send(task, DRAFT)["ok"])
        repair = task.context()["requestReview"]
        self.assertEqual(repair["previousCalculation"], missing)
        self.assertIn("重做 derive", repair["next"])
        self.assertTrue(send(task, PROPOSAL)["ok"])
        self.assertTrue(send(task, DRAFT)["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        self.assertFalse(task.finish()["run"]["incomplete"])
        locked = run(columns=COLUMNS)
        self.assertTrue(send(locked, TRIAL)["ok"])
        self.assertFalse(send(locked, {"tool": "draft", "sheet": {}})["ok"])
        self.assertNotIn("previousCalculation", locked.context()["requestReview"])

    def test_failed_revision_invalidates_before_focus_and_parsing(self):
        for attempted, requires_calc in [
            (definition.encode({**TRIAL, "table": "T2", "focus": ["bad"]}), True),
            (definition.encode({**DRAFT, "focus": ["bad"]}), False),
            (definition.encode({"tool": "edit", "focus": ["bad"]}), False),
            ('{"tool":"derive","table":', True),
            ('{"tool":"derive","tool":"finish","summary":"worksheet"}', True),
            (definition.encode({**DRAFT, "tool": "draft.sheet", "sheet": {**SHEET, "title": "修正"}}), True),
            (definition.encode({**TRIAL, "tool": "derive "}), True),
            (definition.encode({**DONE, "sheet": {"title": "修正"}}), True),
            (definition.encode({**DONE, "steps": STEPS, "focus": ["bad"]}), True),
            (definition.encode({**DONE, "remaining": {"sheet": {"title": "修正"}}}), True),
            (definition.encode({"tool": "inspect", "page": 1, "changes": []}), True),
            (definition.encode({"tool": "explore", "action": "list", "outputs": ["剩余"]}), True),
            (definition.encode({"tool": "instances", "plan": {}}), True),
            (definition.encode(SOURCE), True),
        ]:
            with self.subTest(attempted=attempted):
                task = run(columns=COLUMNS)
                for msg in [TRIAL, DRAFT]:
                    self.assertTrue(send(task, msg)["ok"])
                self.assertFalse(task.accept(attempted)["ok"])
                self.assertFalse(send(task, DONE)["ok"])
                self.assertFalse(send(task, {"tool": "inspect", "worksheet": True})["ok"])
                self.assertNotIn("file", task.context()["requestReview"])
                if requires_calc:
                    self.assertFalse(send(task, DRAFT)["ok"])
                    self.assertTrue(send(task, TRIAL)["ok"])
                self.assertTrue(send(task, DRAFT)["ok"])
                self.assertTrue(send(task, DONE)["ok"])
                self.assertFalse(task.finish()["run"]["incomplete"])
        result = run().drive(host([TRIAL, DRAFT, {**TRIAL, "focus": ["bad"]},
                                   {"tool": "finish", "incomplete": True, "message": "修改未生效，原稿待核"}]))
        self.assertTrue(result["run"]["incomplete"])

    def test_only_read_requests_can_leave_a_verified_draft_intact(self):
        task = run()
        for msg in (TRIAL, DRAFT):
            self.assertTrue(send(task, msg)["ok"])
        for msg in ({"tool": "inspect", "worksheet": True, "offset": -1},
                    {"tool": "inspect", "record": "missing"},
                    {"tool": "explore", "action": "list", "offset": -1}):
            self.assertFalse(send(task, msg)["ok"])
        self.assertTrue(send(task, {"tool": "inspect", "worksheet": True})["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        self.assertFalse(task.finish()["run"]["incomplete"])
        task = run()
        for msg in (TRIAL, DRAFT):
            self.assertTrue(send(task, msg)["ok"])
        self.assertFalse(send(task, {"tool": "explore", "action": "open", "ref": "missing"})["ok"])
        self.assertFalse(send(task, DONE)["ok"])
        self.assertTrue(send(task, {"tool": "finish", "message": "未能打开新输入", "incomplete": True})["ok"])
        self.assertTrue(task.finish()["run"]["incomplete"])

    def test_summary_title_accepts_scope_identifier_but_no_handwritten_result(self):
        spec = bundle()
        task = Run(spec, inputs(), "T02", pin=spec["digest"], allow_trial=True, columns=COLUMNS)
        self.assertTrue(send(task, TRIAL)["ok"])
        for text in ("工作包剩余合计 1234（共 24 行）", "T02 结果 ０", "T020", "{{raw}}"):
            self.assertFalse(send(task, {**DRAFT, "sheet": {**SHEET, "title": text}})["ok"])
        self.assertTrue(send(task, {**DRAFT, "sheet": {**SHEET, "title": "T02 计划差额"}})["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        result = task.finish()
        self.assertIn("T02 计划差额", result["run"]["message"])
        self.assertIn("共 3 行", result["run"]["message"])

    def test_reopen_requires_each_delivery_component_and_the_adopted_calculation(self):
        spec = bundle()
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root / "result"
        result = output()
        cli._save(result, folder)
        cli.read_result(folder, spec)
        lineage = folder / "lineage.json"
        before = lineage.read_bytes()
        changed = json.loads(before)
        changed["facts"]["ws2o1"]["value"] = 23
        lineage.write_text(definition.encode(changed), encoding="utf8")
        with self.assertRaisesRegex(ValueError, "血缘"):
            cli.read_result(folder, spec)
        lineage.write_bytes(before)
        for mistake in ("message", "derive", "stale", "rejected", "unknown", "mixed", "source"):
            with self.subTest(mistake=mistake):
                report = deepcopy(result["run"])
                if mistake == "message":
                    report["message"] = "本次结果 23"
                elif mistake == "derive":
                    report["steps"][1]["coreDigest"] = "0" * 64
                elif mistake == "stale":
                    report["steps"].insert(-1, report["steps"][1])
                elif mistake == "unknown":
                    report["steps"].insert(-1, {"tool": "draft.sheet", "ok": False})
                elif mistake == "mixed":
                    report["steps"].insert(-1, {"tool": "finish", "ok": False, "invalidRequest": True})
                elif mistake == "source":
                    report["steps"].insert(-1, {"tool": "explore", "action": "open", "ok": True})
                else:
                    report["steps"].insert(-1, {"tool": "edit", "ok": False})
                report.pop("id")
                report["id"] = fingerprint(report)
                (folder / "run.json").write_text(definition.encode(report), encoding="utf8")
                with self.assertRaisesRegex(ValueError, "逐行"):
                    cli.read_result(folder, spec)
        (folder / "run.json").write_text(definition.encode(result["run"]), encoding="utf8")
        (folder / "delivery.xlsx").write_bytes(b"edited")
        path = root / "source.csv"
        path.write_bytes(inputs()[0][1])
        agent = root / "agent.json"
        agent.write_text(definition.encode(spec), encoding="utf8")
        args = cli.parser().parse_args(["run", "--agent", str(agent), "--pin", spec["digest"], "--scope", "核对范围",
            "--input", str(path), "--from-run", str(folder), "--ask", "请复查", "--out", str(root / "new"), "--trial", "--stdio"])
        with patch.object(cli.host.Host, "__call__", side_effect=AssertionError("changed file")), self.assertRaisesRegex(ValueError, "成品"):
            cli.execute(args)

    def test_bound_workbook_can_be_discussed_but_not_rewritten_by_chat(self):
        for plan in (None, PLAN):
            original = output(plan=plan)
            project = original["project"]
            task = run(plan=plan, current=project, question="请检查并更改剩余量")
            self.assertIn("仅供答疑", task.prompt())
            for msg in [{"tool": "edit", "changes": [{"token": "p1/head", "text": "已重算剩余 1234"}]},
                        DRAFT, DONE, {"tool": "finish", "message": "已重算剩余 1234"}]:
                self.assertFalse(send(task, msg)["ok"])
            self.assertTrue(send(task, {"tool": "answer", "message": "只能复查，请用原输入重新试做。",
                                        "refs": ["ws2o1"]})["ok"])
            result = task.finish()
            self.assertEqual(result["run"]["kind"], "answer")
            self.assertFalse(result["files"] or result["project"])
            with self.assertRaises(ValueError):
                run(plan=plan, current=project)
            project["pages"][0]["items"][0]["text"] = "已重算剩余 1234"
            with self.assertRaises(ValueError):
                review.report(project, bundle(plan)["graph"])

    def test_no_match_is_not_an_unknown_amount(self):
        draft = deepcopy(DRAFT)
        del draft["sheet"]["flags"][0]["none"]
        root = run(columns=COLUMNS)
        self.assertTrue(send(root, TRIAL)["ok"])
        for invalid in ("", "  ", None):
            bad = deepcopy(draft)
            bad["sheet"]["flags"][0]["none"] = invalid
            self.assertFalse(send(root, bad)["ok"])
        result = root.drive(host([draft, DONE]))
        table, = result["review"]["fileCheck"]["files"]["xlsx"]["tables"]
        self.assertEqual(table["rows"][0][3], "无")
        self.assertIn("缺口 无", table["rows"][0][-1])
        self.assertNotIn("待核", table["rows"][0][-1])
        self.assertEqual(table["rows"][1][3], "签字")
        self.assertIsNone(table["rows"][1][1])
        self.assertIn("剩余 待核", table["rows"][1][-1])

    def test_proposed_flag_conditions_call_out_unobserved_values(self):
        task = run(plan=None, tabular=True, columns=COLUMNS)
        self.assertTrue(send(task, PROPOSAL)["ok"])
        draft = deepcopy(DRAFT)
        field = draft["sheet"]["flags"][0]["fields"]
        field["签字"] = False
        self.assertFalse(send(task, draft)["ok"])
        field["签字"] = "尚未收到"
        self.assertTrue(send(task, draft)["ok"])
        warnings = task.context()["requestReview"]["unmatched"]
        self.assertIn("签字", warnings[0])
        self.assertIn("尚未收到", warnings[0])
        self.assertIn("未收", warnings[0])
        self.assertTrue(any(i["kind"] == "unmatched" for i in task.checked["issues"]))
        self.assertTrue(send(task, DRAFT)["ok"])
        self.assertNotIn("unmatched", task.context()["requestReview"])
        self.assertTrue(send(task, DONE)["ok"])
        accepted = task.finish()
        self.assertEqual(accepted["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"][1][3], "签字")
        # A legitimate category may simply be absent from this batch.
        current = run(DATA.replace("未收", "收到"), plan=None, tabular=True, columns=COLUMNS)
        result = current.drive(host([PROPOSAL, DRAFT, DONE]))
        self.assertFalse(result["run"]["incomplete"])
        self.assertIn("未命中", result["run"]["message"])

    def test_composite_label_requires_explicit_choice_without_splitting_real_data(self):
        task = run(plan=None, tabular=True, columns=COLUMNS)
        self.assertTrue(send(task, PROPOSAL)["ok"])
        bad = deepcopy(DRAFT)
        conditions = bad["sheet"]["flags"][0]["fields"]
        for delimiter in ("、", ",", "，", ";", "|"):
            conditions["签字"] = "未收" + delimiter + "收到"
            outcome = send(task, bad)
            self.assertFalse(outcome["ok"])
            self.assertIn("JSON 数组", outcome["result"]["error"])
            self.assertIsNone(task.project)
        conditions["签字"] = ["未收", "收到"]
        self.assertTrue(send(task, bad)["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        self.assertFalse(task.finish()["run"]["incomplete"])
        # A source category may itself contain a delimiter. Preserve literal matching.
        source = DATA + "3,004,5,未收、收到\n"
        conditions["签字"] = "未收、收到"
        result = run(source, plan=None, tabular=True).drive(host([PROPOSAL, bad, DONE]))
        grid = result["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"]
        self.assertEqual([r[3] for r in grid], ["无", "无", "无", "签字"])
        conditions["签字"] = ["未收、收到"]
        result = run(plan=None, tabular=True).drive(host([PROPOSAL, bad, DONE]))
        self.assertIn("未命中", result["run"]["message"])

    def test_identical_draft_does_not_restart_readback(self):
        data = DATA.splitlines()[0] + "\n" + "".join(f"2,P{i},4,收到\n" for i in range(27))
        task = run(data, columns=COLUMNS)
        for msg in [SOURCE, TRIAL, DRAFT, {"tool": "inspect", "worksheet": True, "offset": 12}]:
            self.assertTrue(send(task, msg)["ok"])
        original = task.outputs["xlsx"]
        for n in (1, 2):
            self.assertTrue(send(task, DRAFT)["ok"])
            self.assertEqual(task.outputs["xlsx"], original)
            self.assertEqual(task.steps[-1]["unchanged"], n)
            guide = task.context()["requestReview"]
            self.assertEqual(guide["coverage"]["modelShown"], 24)
            self.assertIn("未改变", guide["unchanged"])
            self.assertIn("24", guide["next"])
        self.assertTrue(send(task, {"tool": "inspect", "worksheet": True, "offset": 24})["ok"])
        self.assertEqual(task.context()["requestReview"]["coverage"]["modelShown"], 27)
        amended = {"tool": "draft", "sheet": {**SHEET, "title": "本次缺口"}}
        self.assertTrue(send(task, amended)["ok"])
        self.assertNotEqual(task.outputs["xlsx"], original)
        self.assertNotIn("unchanged", task.context()["requestReview"])
        self.assertEqual(task.context()["requestReview"]["coverage"]["modelShown"], 12)
        self.assertTrue(send(task, DONE)["ok"])
        self.assertFalse(task.finish()["run"]["incomplete"])

    def test_every_cell_and_column_identity_checked(self):
        result = output()
        project, view = result["project"], result["view"]
        file = result["files"]["xlsx"]

        def change(edit):
            workbook = load_workbook(BytesIO(file))
            edit(workbook.worksheets[0])
            buf = BytesIO()
            workbook.save(buf)
            workbook.close()
            return output_review.inspect_files(project, view, {"xlsx": buf.getvalue()})

        self.assertTrue(change(lambda s: None)["ok"])
        for edit in (lambda s: s.__setitem__("B3", 0), lambda s: s.__setitem__("B2", "0"),
                     lambda s: s.__setitem__("C1", "错列"), lambda s: s.delete_rows(4),
                     lambda s: s.__setitem__("A4", "001"), lambda s: s.__setitem__("B4", "=6-3"),
                     lambda s: setattr(s, "sheet_state", "hidden"), lambda s: setattr(s.row_dimensions[2], "hidden", True),
                     lambda s: setattr(s.column_dimensions["C"], "hidden", True), lambda s: s.merge_cells("A2:B2"),
                     lambda s: setattr(s["B4"], "number_format", ";;;")):
            with self.subTest(edit=edit):
                self.assertFalse(change(edit)["ok"])
        swapped = deepcopy(project)
        # C2 and C4 have the same value. Substituting their bindings must still fail.
        links = swapped["deliveryPlan"]["worksheet"]["links"]
        cell = next(c for c in swapped["pages"][0]["items"] if c.get("text") == "{{" + links[0][2] + "}}")
        cell["text"] = "{{" + links[2][2] + "}}"
        with self.assertRaisesRegex(ValueError, "逐格绑定"):
            review.report(swapped, bundle()["graph"])
        stale = deepcopy(project)
        stale["records"][links[2][1]]["value"] = 4
        with self.assertRaisesRegex(ValueError, "记录已改变"):
            review.report(stale, bundle()["graph"])

    def test_bind_once_and_repair_the_file_after_readback(self):
        columns = ["工作包", "待办", "结论", "依据"]
        task = run(plan=None, tabular=True, columns=columns)
        repeated = {**PROPOSAL, "steps": STEPS + [{"name": "依据", "expr": "$结论"}],
                    "outputs": [*PROPOSAL["outputs"], "依据"]}
        self.assertTrue(send(task, repeated)["ok"])
        self.assertIn("全部列已经计算", task.context()["requestReview"]["next"])
        sheet = {"tool": "draft", "sheet": {"title": "计划差额", "explain": {"name": "依据"}}}
        collision = send(task, sheet)
        self.assertFalse(collision["ok"])
        self.assertIn("已经自动落表", collision["result"]["error"])
        self.assertEqual(task.context()["requestReview"]["previousCalculation"], repeated)
        self.assertTrue(send(task, PROPOSAL)["ok"])
        self.assertTrue(send(task, sheet)["ok"])
        guide = task.context()["requestReview"]
        self.assertEqual(guide["previousSheet"], sheet["sheet"])
        self.assertEqual(guide["previousCalculation"], PROPOSAL)
        self.assertTrue(send(task, {**PROPOSAL, "steps": [STEPS[0],
            {"name": "待办", "expr": ["-", "$计划", "$已用"]}, STEPS[2]]})["ok"])
        self.assertFalse(send(task, DONE)["ok"])
        self.assertTrue(send(task, sheet)["ok"])
        self.assertFalse(send(task, {"tool": "finish", "message": "待办 22"})["ok"])
        self.assertFalse(send(task, {**DONE, "message": "待办 22"})["ok"])
        self.assertTrue(send(task, DONE)["ok"])
        check = task.finish()
        cells = check["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"]
        self.assertEqual(cells[1][1], 3)
        self.assertIn("待办 3", cells[1][-1])
        self.assertNotIn("22", check["run"]["message"])
        partial = run(columns=COLUMNS)
        for msg in [TRIAL, DRAFT, {"tool": "finish", "message": "适用范围不明", "incomplete": True}]:
            self.assertTrue(send(partial, msg)["ok"])
        self.assertTrue(partial.finish()["run"]["incomplete"])

    def test_large_table_all_rows_read_despite_preview_limit(self):
        data = DATA.splitlines()[0] + "\n" + "".join(f"2,P{i},4,收到\n" for i in range(27))
        result = output(data)
        self.assertGreater(len(result["project"]["pages"]), 1)
        sheet, = result["review"]["fileCheck"]["files"]["xlsx"]["tables"]
        self.assertTrue(sheet["partial"])
        self.assertEqual(len(sheet["rows"]), 12)
        self.assertEqual(sheet["checked"], 27)
        self.assertEqual(len(result["project"]["deliveryPlan"]["worksheet"]["links"]), 27)
        task = run(data, columns=COLUMNS)
        finish = {"tool": "finish", "summary": "worksheet"}
        self.assertFalse(send(task, finish)["ok"])
        check = task.drive(host([SOURCE, TRIAL, DRAFT, finish]))
        self.assertIn("27 行", check["run"]["message"])
        self.assertIn("1 项", check["run"]["message"])

    def test_paginate_only_the_current_verified_file(self):
        data = DATA.splitlines()[0] + "\n" + "".join(f"2,P{i},4,收到\n" for i in range(27))
        task = run(data, columns=COLUMNS)
        read = {"tool": "inspect", "worksheet": True, "offset": 12}
        self.assertFalse(send(task, read)["ok"])
        for item in [SOURCE, TRIAL, DRAFT]:
            self.assertTrue(send(task, item)["ok"])
        def coverage():
            return task.context()["requestReview"]["coverage"]
        self.assertEqual(coverage()["fileChecked"], 27)
        self.assertEqual(coverage()["notShown"], 15)
        for offset in (-1, 27, "12", True):
            self.assertFalse(send(task, {**read, "offset": offset})["ok"])
        for _ in range(2):
            middle = send(task, read)["result"]
            self.assertEqual(middle["rows"][0][0], "P12")
            self.assertEqual(middle["firstExcelRow"], 14)
            self.assertEqual(coverage()["notShown"], 3)
        end = send(task, {**read, "offset": 24})["result"]
        self.assertEqual(end["rows"][-1][0], "P26")
        self.assertEqual(task.steps[-1]["resultDigest"], fingerprint(end))
        self.assertEqual(task.steps[-1]["xlsxDigest"], digest(task.outputs["xlsx"]))
        self.assertEqual(coverage()["modelShown"], 27)
        self.assertIn("全部 27 条", task.context()["requestReview"]["next"])
        self.assertTrue(send(task, TRIAL)["ok"])
        self.assertFalse(send(task, read)["ok"])
        self.assertTrue(send(task, DRAFT)["ok"])
        self.assertEqual(coverage()["modelShown"], 12)
        self.assertFalse(any("xlsxDigest" in e["result"] for e in task.context()["events"] if e["ok"]))
        task.outputs["xlsx"] += b"altered"
        self.assertFalse(send(task, read)["ok"])

    def test_ordinary_canvas_table_keeps_native_grid_and_types(self):
        task = run(plan=None, formats=["xlsx"])
        source = {"tool": "record", "items": [{"id": "n", "label": "已用", "cell": "T1!A2"}]}
        grid = {"kind": "table", "label": "小表", "id": "row", "box": [40, 120, 880, 210],
                "rows": [["项目", "内容"], ["=1+1", "{{n}}"]]}
        msg = {"tool": "draft", "formats": ["xlsx"], "pages": [{"title": "核对", "items": [grid]}]}
        result = task.drive(host([source, msg, {"tool": "finish", "message": "已按范围试算，口径待复核。"}]))
        sheet, = result["review"]["fileCheck"]["files"]["xlsx"]["tables"]
        self.assertEqual(sheet["rows"], [["=1+1", "5"]])
        self.assertEqual(sheet["columns"], ["项目", "内容"])

    def test_exact_arithmetic_null_and_branch_dependencies(self):
        deps = {}
        steps = [{"name": "净值", "expr": ["-", "$甲", "$乙"]},
                 {"name": "核定", "expr": ["if", ["isNull", "$丙"], None, "$净值"]}]
        self.assertEqual(algebra.exact(steps, {"甲": 0.3, "乙": 0.1, "丙": None},
                                      ["净值", "核定"], set(), dependencies=deps),
                         {"净值": 0.2, "核定": None})
        self.assertEqual(deps, {"净值": ["甲", "乙"], "核定": ["丙"]})
        for expr in (["-", True, 1], ["*", "$甲", 5], ["call", "$甲"]):
            with self.assertRaises(ValueError):
                algebra.exact([{"name": "差", "expr": expr}], {"甲": 7}, ["差"], set())


class MentionTrial(unittest.TestCase):
    """A separate scheduling example. Interview or business approval is never inferred."""

    def setUp(self):
        from kowiki.agent.authoring import record_mentions

        self.compiler = record_mentions
        self.plan = {
            **PLAN, "inputs": {
                "草案": {"type": "number", "nullable": False, "categories": []},
                "实测": {"type": "number", "nullable": True, "categories": []},
                **{key: {"type": "text", "nullable": False, "categories": sorted(map(fingerprint, values))}
                   for key, values in {"评议": ["通过", "否决", "未议"], "测算": ["进行", "结束"],
                                       "批次": ["锁定", "模拟", "取消"]}.items()},
            },
            "steps": [
                {"name": "停止", "expr": ["or", ["=", "$批次", "取消"], ["=", "$评议", "否决"]]},
                {"name": "不全", "expr": ["or", ["!=", "$测算", "结束"], ["!=", "$评议", "通过"]]},
                {"name": "延后", "expr": ["and", "$不全", ["=", "$批次", "锁定"]]},
                {"name": "依据值", "expr": ["if", ["isNull", "$实测"], "$草案", "$实测"]},
                {"name": "工时", "expr": ["if", "$停止", 0, ["if", "$延后", None, "$依据值"]]},
                {"name": "结论", "expr": ["if", "$停止", "定案",
                                       ["if", "$延后", "未定", ["if", "$不全", "预估", "定案"]]]},
            ],
            "outputs": [{"name": "工时", "type": "number"}, {"name": "结论", "type": "text"}],
        }
        self.targets = {"targets": [{"slot": 1}, {"slot": 2}]}
        self.data = {
            "inputs": {k: v["type"] for k, v in self.plan["inputs"].items()},
            "outputs": {"工时": "number", "结论": "text"}, "records": [],
        }
        for case, measured, check, status, amount, outcome, mark in (
            ("模拟", None, "通过", "进行", 6, "预估", "等测算"),
            ("锁定", None, "通过", "进行", None, "未定", "等测算"),
            ("模拟", 4, "未议", "结束", 4, "预估", "等评议"),
            ("取消", None, "未议", "进行", 0, "定案", "无"),
            ("锁定", 5, "通过", "结束", 5, "定案", "按实"),
            ("模拟", 5, "否决", "结束", 0, "定案", "略"),
        ):
            x = dict(草案=6, 实测=measured, 评议=check, 测算=status, 批次=case)
            y = dict(工时=amount, 结论=outcome)
            self.assertEqual(row_plan.calculate(self.plan, x), y)
            self.data["records"].append({"x": x, "y": y, "context": [str(amount), outcome, mark]})
        self.profile = self.compiler.project(self.data, self.targets, self.plan)
        self.plan["mentions"] = self.profile
        row_plan.check(self.plan)
        self.data_csv = "工作包,草案,实测,评议,测算,批次\nM7,9,,未议,进行,模拟\nJ2,8,,未议,进行,取消\nR1,6,,未议,进行,锁定"
        self.sheet = {"title": "工作量核实", "flags": [{"name": "需核实", "use": "observed", "none": "无"}],
                      "explain": {"name": "依据"}}

    def test_replay_every_marker_and_join_new_conditions(self):
        self.assertEqual(self.profile["active"], ["未定", "预估"])
        self.assertEqual(self.profile["assumptions"], {
            "评议": {"value": "通过", "fill": {}}, "测算": {"value": "结束", "fill": {"实测": "草案"}}})
        self.assertNotIn("等测算", str(self.profile))
        draft = {"tool": "draft", "sheet": self.sheet}
        task = run(self.data_csv, plan=self.plan)
        result = task.drive(host([SOURCE, TRIAL, draft, DONE]))
        rows = result["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"]
        self.assertEqual([r[:4] for r in rows], [["M7", 9, "预估", "评议、测算"], ["J2", 0, "定案", "无"],
                                                ["R1", None, "未定", "评议、测算"]])
        self.assertIn("实测按草案 9 计", rows[0][-1])
        self.assertIn("评议为“通过”", rows[0][-1])
        self.assertNotIn("假设", rows[1][-1])
        self.assertIn("工时暂不确定", rows[2][-1])
        self.assertFalse(result["review"]["businessAccepted"])
        self.assertIsNone(result["project"]["records"]["ws2i2"]["value"])

    def test_empty_observed_set_and_unknown_value_are_distinct(self):
        sheet = deepcopy(self.sheet)
        del sheet["flags"][0]["none"]
        task = run(self.data_csv, plan=self.plan)
        result = task.drive(host([TRIAL, {"tool": "draft", "sheet": sheet}, DONE]))
        rows = result["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"]
        self.assertEqual(rows[1][3], "无")
        self.assertIn("需核实 无", rows[1][-1])
        self.assertNotIn("需核实 待核", rows[1][-1])
        self.assertIsNone(rows[2][1])
        self.assertEqual(rows[2][3], "评议、测算")

    def test_ambiguous_or_inconsistent_marks_never_adopted(self):
        for duplicate in (True, False):
            data = deepcopy(self.data)
            if duplicate:
                for r in data["records"]:
                    r["context"].append(r["context"][-1])
            else:
                data["records"][-1]["context"][-1] = "等评议"
            self.assertIsNone(self.compiler.project(data, self.targets, self.plan))
        self.assertFalse(row_plan.reproduces(self.plan, self.profile,
                                            dict(草案=9, 实测=None, 评议="未议", 测算="进行", 批次="模拟"),
                                            dict(工时=7, 结论="预估"), self.profile["assumptions"]))
        with self.assertRaises(ValueError):
            row_plan.check({**self.plan, "mentions": {**self.profile, "triggers": {"评议": "empty"}}})
        # A validated joint result is needed even when each example worked by itself.
        bad = deepcopy(self.plan)
        bad["mentions"]["assumptions"]["评议"]["value"] = "否决"
        task = run(self.data_csv, plan=bad)
        self.assertTrue(send(task, TRIAL)["ok"])
        self.assertTrue(send(task, {"tool": "draft", "sheet": self.sheet})["ok"])
        self.assertEqual(task.checked["status"], "blocked")
        self.assertFalse(send(task, DONE)["ok"])

    def test_optional_text_cannot_hide_a_failed_joint_assumption(self):
        plan = deepcopy(self.plan)
        plan["steps"].append({"name": "备注", "expr": ["if", ["=", "$批次", "取消"], "暂停", None]})
        plan["outputs"].append({"name": "备注", "type": "text"})
        data = deepcopy(self.data)
        data["outputs"]["备注"] = "text"
        for item in data["records"]:
            item["y"]["备注"] = "暂停" if item["x"]["批次"] == "取消" else None
        draft = {"tool": "draft", "sheet": self.sheet}
        for conflict in [False, True]:
            if conflict:
                plan["steps"][4]["expr"][3][3] = ["if", ["and", ["=", "$评议", "未议"], ["=", "$测算", "进行"]],
                                                   ["+", "$依据值", 1], "$依据值"]
            for item in data["records"]:
                self.assertEqual(row_plan.calculate(plan, item["x"]), item["y"])
            plan["mentions"] = self.compiler.project(data, self.targets, plan)
            self.assertEqual(plan["mentions"]["assumptions"], self.profile["assumptions"])
            task = run(self.data_csv, plan=plan)
            self.assertTrue(send(task, TRIAL)["ok"])
            self.assertTrue(send(task, draft)["ok"])
            self.assertEqual(send(task, DONE)["ok"], not conflict)
            if not conflict:
                self.assertIn("若评议", task.checked["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"][0][-1])
            else:
                self.assertEqual(task.checked["status"], "blocked")

    def test_same_category_with_and_without_mark_has_no_automatic_candidate(self):
        self.plan["steps"][-1]["expr"][3][3] = [
            "if", ["or", "$不全", ["=", "$批次", "模拟"]], "预估", "定案"]
        x = dict(草案=6, 实测=5, 评议="通过", 测算="结束", 批次="模拟")
        self.data["records"].append(dict(x=x, y=dict(工时=5, 结论="预估"), context=["5", "预估", "无"]))
        for row in self.data["records"]:
            self.assertEqual(row_plan.calculate(self.plan, row["x"]), row["y"])
        self.assertIsNone(self.compiler.project(self.data, self.targets, self.plan))

    def test_known_amount_in_a_partly_withheld_row(self):
        plan = deepcopy(self.plan)
        plan["steps"].append({"name": "限额", "expr": "$草案"})
        plan["outputs"].append({"name": "限额", "type": "number"})
        draft = {"tool": "draft", "sheet": self.sheet}
        data = self.data_csv.splitlines()[0] + "\n" + self.data_csv.splitlines()[-1]
        result = run(data, plan=plan).drive(host([TRIAL, draft, DONE]))
        cells, = result["review"]["fileCheck"]["files"]["xlsx"]["tables"][0]["rows"]
        self.assertIsNone(cells[1])
        self.assertEqual(cells[3], 6)
        self.assertIn("工时暂不确定", cells[-1])
        self.assertNotIn("限额暂不确定", cells[-1])
        plan["steps"][-1]["expr"] = ["if", ["=", "$评议", "未议"], ["+", "$草案", 1], "$草案"]
        task = run(data, plan=plan)
        for message in [TRIAL, draft]:
            self.assertTrue(send(task, message)["ok"])
        self.assertEqual(task.checked["status"], "blocked")
        self.assertFalse(send(task, DONE)["ok"])
