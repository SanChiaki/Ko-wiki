"""Synthetic regressions for row-bound values. No real project fixtures."""

import json
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from openpyxl import Workbook

from kowiki.agent import cli, definition
from kowiki.agent.runtime import Run
from kowiki.tests.test_delivery_budget import DRAFT, FINISH
from kowiki.workspace import population

OBJECTS = {
    "asset": {
        "label": "设备",
        "identity": "设备编号",
        "fields": {
            "assetId": {"type": "string", "label": "设备编号"},
            "count": {"type": "integer", "label": "数量", "unit": "件"},
            "ready": {"type": "boolean", "label": "就绪"},
            "note": {"type": "string", "label": "说明"},
            "amount": {"type": "integer", "label": "总件数"},
        },
    },
    "part": {"label": "部件", "fields": {"code": {"type": "string", "label": "部件型号"}}},
}
PLAN = {
    "unmapped": "总件数须另行计算",
    "object": "asset",
    "table": "T1",
    "key": "A",
    "sources": {"T2": ["A"]},
    "bindings": {
        "asset.assetId": "A",
        "asset.count": "B",
        "asset.ready": "C",
        "asset.note": "D",
        "part.code": {"table": "T2", "key": "A", "column": "B"},
    },
}


def source(header="设备编号"):
    book = Workbook()
    rows = book.active
    rows.title = "清单"
    for row in [
        [header, "数量", "就绪", "说明"],
        ["X2", 0, False, None],
        ["X1", 3, True, "稍后"],
        ["X1", 5, True, "稍后"],
        [None, 88, True, "无归属"],
    ]:
        rows.append(row)
    rows = book.create_sheet("配件")
    for row in [["归属", "部件型号"], ["X1", "A1"], ["X2", "B1"], ["X1", "A2"], ["X3", "误挂"]]:
        rows.append(row)
    out = BytesIO()
    book.save(out)
    book.close()
    return [("合成.xlsx", out.getvalue())]


def engine(attachments=None, **opts):
    spec = definition.seal(
        agent_id="inventory",
        edition="1.0.0",
        name="盘点",
        goal="逐项核对",
        ontology={},
        graph={
            "objects": OBJECTS,
            "decisions": {"verify": {"label": "复核", "inputs": ["asset"], "results": {}}},
            "relations": [],
        },
        delivery={},
        released=True,
    )
    return Run(spec, attachments or source(), "盘点", pin=spec["digest"], render_check=False, **opts)


def act(run, tool, **msg):
    return run.accept(json.dumps({"tool": tool, **msg}))


class Attributes(unittest.TestCase):
    def test_multiline_delivery_cannot_silently_skip_the_index(self):
        run = engine(source("编号甲"))
        self.assertTrue(act(run, "record", items=[{"id": "n", "cell": "T1!B2"}])["ok"])
        result = act(run, **DRAFT)
        self.assertFalse(result["ok"])
        self.assertIn("instances", result["result"]["error"])
        self.assertIsNone(run.project)
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        self.assertTrue(act(run, **DRAFT)["ok"])

    def test_capture_all_rows_without_sampling_or_model_copying_values(self):
        run = engine()
        self.assertNotIn("population", run.job)
        suggestion = run.job["suggestedInstancePlan"]
        self.assertEqual(suggestion["bindings"]["asset.count"], "B")
        event = act(run, "instances", plan=suggestion)
        self.assertFalse(event["ok"])
        self.assertIn("unmapped", event["result"]["error"])
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        self.assertNotIn("suggestedInstancePlan", run.job)
        self.assertEqual(run.job["population"]["total"], 2)
        self.assertTrue(act(run, "record", items=[{"id": "n", "sql": "SELECT count(*) FROM T1"}])["ok"])
        self.assertTrue(act(run, **DRAFT)["ok"])
        self.assertTrue(act(run, **FINISH)["ok"])
        result = run.finish()
        self.assertEqual(list(result["project"]["records"]), ["n"])
        self.assertEqual(result["project"]["deliveryPlan"]["instanceData"]["total"], 2)
        index = result["instanceData"]
        ids = list(index["entities"])

        def rows(i):
            item = population.selection(index, {"entity": ids[i]})["detail"]
            return {f["path"]: f for f in item["fields"]}

        x, y = rows(0), rows(1)
        self.assertEqual(x["asset.count"]["value"], 0)
        self.assertIs(x["asset.ready"]["value"], False)
        self.assertEqual(x["asset.note"]["status"], "empty")
        self.assertEqual(x["asset.amount"]["status"], "unmapped")
        self.assertEqual(x["asset.amount"]["reason"], PLAN["unmapped"])
        self.assertEqual(y["asset.count"]["status"], "conflict")
        self.assertNotIn("value", y["asset.count"])
        self.assertEqual([v["value"] for v in y["part.code"]["cells"]], ["A1", "A2"])
        self.assertEqual([v["location"] for v in y["part.code"]["cells"]], ["配件!B2", "配件!B4"])
        self.assertEqual(x["part.code"]["value"], "B1")
        self.assertEqual(index["missingKeys"], [5])
        self.assertNotIn("误挂", str(rows(0)) + str(rows(1)))
        with TemporaryDirectory() as td:
            dest = Path(td) / "run"
            cli._save(result, dest)
            cli._resume(dest, run.bundle)
            path = dest / "instance-values.json"
            self.assertEqual(json.loads(path.read_bytes()), index)
            path.write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "实例"):
                cli._resume(dest, run.bundle)

    def test_invalid_column_binding_cannot_replace_an_existing_index(self):
        run = engine()
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        for bindings in (
            {"part.missing": "C"},
            {"asset.count": "ZZ"},
            {"part.code": {"table": "T2", "column": "B"}},
            {"part.code": {"table": "T2", "column": "B", "key": "B"}},
            {"asset.count": {"column": "B", "value": 99}},
        ):
            before = deepcopy(run.job["population"])
            event = act(run, "instances", plan={**PLAN, "bindings": bindings})
            self.assertFalse(event["ok"], bindings)
            self.assertEqual(run.job["population"], before)

    def test_strict_task_scope_and_derived_values_cannot_cross_members(self):
        run = engine()
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        first, second = run.ledger.instances["entities"]
        for target in (None, [second], [first, second], ["bad"]):
            item = {"id": "n", "cell": "T1!B2", "field": "asset.count"}
            if target is not None:
                item["targets"] = target
            self.assertFalse(act(run, "record", items=[item])["ok"])
            self.assertFalse(run.ledger.facts)
        q = {"id": "q", "sql": "SELECT sum(B) FROM T1", "field": "asset.amount", "targets": [first]}
        self.assertFalse(act(run, "record", items=[q])["ok"])
        self.assertTrue(
            act(
                run,
                "record",
                items=[
                    {"id": "n", "cell": "T1!B2", "field": "asset.count", "targets": [first]},
                    {"id": "m", "cell": "T1!B3", "field": "asset.count", "targets": [second]},
                    {"id": "z", "formula": "n*2", "field": "asset.amount", "targets": [first]},
                    {**q, "targets": []},
                ],
            )["ok"]
        )
        self.assertFalse(
            act(
                run,
                "record",
                items=[{"id": "mixed", "formula": "n+m", "field": "asset.amount", "targets": [first]}],
            )["ok"]
        )
        self.assertFalse(act(run, "instances", plan=PLAN)["ok"])
        got = act(run, "inspect", instance=first, properties=["asset.amount"])["result"]["properties"][0]
        self.assertEqual((got["value"], got["records"][0]["record"]), (0, "z"))
        self.assertEqual(act(run, "inspect", record="z")["result"]["z"]["instance"], first)
        self.assertEqual(run._index()["m"]["instance"], second)
        selected = population.selection(run.ledger.instances, {"compare": "asset.amount"}, run.ledger.facts)
        self.assertEqual([row["comparison"]["status"] for row in selected["rows"]], ["value", "unmapped"])
        with self.assertRaises(ValueError):
            population.selection(run.ledger.instances, {"entity": "unknown"})
        with self.assertRaises(ValueError):
            population.selection(run.ledger.instances, {"compare": "part.wrong"})

    def test_scope_text_never_silently_replaces_an_instance_or_project_target(self):
        run = engine()
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        item = {
            "id": "j",
            "decision": "verify",
            "state": "pending",
            "why": "需核实",
            "value": "待核",
            "scope": "X1",
        }
        self.assertFalse(act(run, "record", items=[item])["ok"])
        self.assertFalse(run.ledger.facts)
        first, second = run.ledger.instances["entities"]
        self.assertTrue(
            act(run, "record", items=[{**item, "targets": []}, {**item, "id": "k", "targets": [second]}])[
                "ok"
            ]
        )
        report = population.selection(run.ledger.instances, {}, run.ledger.facts)
        self.assertEqual([row["id"] for row in report["rows"]], [first, second])
        self.assertEqual([len(row["decisions"]) for row in report["rows"]], [0, 1])
        self.assertEqual(report["unassigned"]["total"], 1)

    def test_receipt_is_bound_to_the_current_inputs_and_revisions(self):
        files = source()
        run = engine(files)
        self.assertTrue(act(run, "instances", plan=PLAN)["ok"])
        self.assertTrue(act(run, "record", items=[{"id": "n", "cell": "T1!B3"}])["ok"])
        self.assertTrue(act(run, **DRAFT)["ok"])
        self.assertTrue(act(run, **FINISH)["ok"])
        current = run.finish()["project"]
        next_run = engine(files, current=current, question="核对")
        self.assertEqual(next_run.ledger.instances, run.ledger.instances)
        self.assertFalse(act(next_run, "instances", plan=PLAN)["ok"])
        with self.assertRaises(ValueError):
            engine(source("其他口径"), current=current, question="核对")

    def test_duplicate_headers_and_metadata_are_not_permissions_to_assign(self):
        files = [("设备.csv", "设备编号,数量,数量\nX,1,2\nY,0,0\n".encode())]
        run = engine(files)
        self.assertNotIn("population", run.job)
        base = {"object": "asset", "table": "T1", "key": "A"}
        self.assertFalse(act(run, "instances", plan=base)["ok"])
        self.assertTrue(act(run, "instances", plan={**base, "unmapped": "同名表头，待核"})["ok"])
        entry = population.selection(run.ledger.instances, {"compare": "asset.count"})
        self.assertEqual([v["comparison"]["status"] for v in entry["rows"]], ["unmapped", "unmapped"])
        raw = population.selection(run.ledger.instances, {"compare": "col:C"})
        self.assertEqual([v["comparison"]["cells"][0]["value"] for v in raw["rows"]], ["2", "0"])
        self.assertTrue(
            act(
                run, "instances", plan={**base, "bindings": {"asset.count": "C"}, "unmapped": "无其他属性列"}
            )["ok"]
        )
        row = population.selection(run.ledger.instances, {"compare": "asset.count"})["rows"][-1]
        self.assertEqual(row["comparison"]["value"], 0)
        self.assertIsInstance(row["comparison"]["value"], int)

    def test_blank_is_not_zero_and_worksheet_errors_are_not_evidence_of_a_value(self):
        table = "设备编号,数量\nA,0\nA,\nB,#N/A\nC,\nD,0\nD,0\nE,未查\n"
        run = engine([("清单.csv", table.encode())])
        index = run.ledger.instances
        result = population.selection(index, {"compare": "asset.count"})
        a, b, c, d, e = [v["comparison"] for v in result["rows"]]
        self.assertEqual(
            [v["status"] for v in (a, b, c, d, e)], ["conflict", "error", "empty", "value", "invalid"]
        )
        self.assertNotIn("value", a)
        self.assertEqual(len(a["cells"]), 2)
        self.assertEqual(b["cells"][0]["value"], "#N/A")
        result = act(
            run,
            "record",
            items=[
                {
                    "id": "bad",
                    "cell": "T1!B4",
                    "field": "asset.count",
                    "targets": [list(index["entities"])[1]],
                }
            ],
        )
        self.assertFalse(result["ok"])
        self.assertIn("报错", result["result"]["error"])
        self.assertEqual(d["value"], 0)
        self.assertEqual([v["location"] for v in d["cells"]], ["data!B6", "data!B7"])
        result = population.selection(index, {"picker": "1", "query": "B"})
        self.assertEqual(result, {"total": 1, "rows": [{"id": list(index["entities"])[1], "key": "B"}]})

    def test_typed_csv_records_preserve_the_literal_cell_and_bound_column(self):
        files = [("清单.csv", "设备编号,数量,其他\nX,0,9\nY,8,10\n".encode())]
        run = engine(files)
        plan = {**run.job["suggestedInstancePlan"], "unmapped": "其余属性无直接来源"}
        self.assertTrue(act(run, "instances", plan=plan)["ok"])
        item = {"id": "n", "field": "asset.count", "targets": [next(iter(run.ledger.instances["entities"]))]}
        self.assertFalse(act(run, "record", items=[{**item, "cell": "T1!C2"}])["ok"])
        self.assertTrue(act(run, "record", items=[{**item, "cell": "T1!B2"}])["ok"])
        self.assertEqual(run.ledger.facts["n"]["value"], 0)
        self.assertEqual(run.ledger.facts["n"]["evidence"][0]["value"], "0")

    def test_batch_larger_than_fact_budget_has_no_ledger_truncation(self):
        table = "设备编号,数量\n" + "".join(f"X{i},{i}\n" for i in range(2201))
        run = engine([("清单.csv", table.encode())])
        result = population.selection(run.ledger.instances, {"offset": 2200, "compare": "asset.count"})
        self.assertEqual(result["total"], 2201)
        self.assertEqual(result["rows"][0]["comparison"]["value"], 2200)
        self.assertEqual(result["rows"][0]["comparison"]["cells"][0]["location"], "data!B2202")
        self.assertEqual(run.ledger.facts, {})
        self.assertNotIn("grids", run.job["population"])
        self.assertNotIn("grids", result["population"])


class LegacyRecovery(unittest.TestCase):
    def test_unavailable_current_input_cannot_expose_saved_project_rows(self):
        from kowiki.builder import instance_values

        plan = {"instancePlan": PLAN, "instanceData": {"sha": "saved"}}
        trial = {
            "inputs": [{"id": "file", "sha": "before", "use": "trial", "name": "清单.csv"}],
            "deliveryPlan": plan,
        }
        for docs in ({}, {"file": {"sha": "after"}}):
            self.assertIsNone(
                instance_values.read(None, {"id": "example", "docs": docs}, trial, {"objects": OBJECTS}, ())
            )

    def test_matching_key_not_row_number_legacy_citations_are_input_only(self):
        from kowiki.builder import instance_values

        spec = definition.encode({"objects": OBJECTS})
        main = ("主表.csv", "原编号,件数\nK1,0\nK2,5\nK3,7\n".encode())
        related = ("明细.csv", "归属,型号\nK2,XY\nK1,AB\n".encode())
        citations = (
            ("asset.assetId", "in1@1", "data", "A"),
            ("asset.count", "in1@1", "data", "B"),
            ("asset.assetId", "in2@1", "data", "A"),
            ("part.code", "in2@1", "data", "B"),
        )
        index = instance_values._legacy((main, related), spec, "null", citations)
        self.assertTrue(index["historical"])
        one, two, three = index["entities"]

        def field(entity, path):
            d = population.selection(index, {"entity": entity})["detail"]
            return next(f for f in d["fields"] if f["path"] == path)

        self.assertEqual(field(one, "asset.count")["status"], "source")
        prior = {"object": "asset", "table": "T1", "key": "A", "sources": {"T2": "A"}}
        grouped = instance_values._legacy((main, related), spec, definition.encode(prior), citations)
        self.assertEqual(list(grouped["entities"]), list(index["entities"]))
        grouped_fields = population.selection(grouped, {"entity": one})["detail"]["fields"]
        self.assertEqual(grouped_fields, population.selection(index, {"entity": one})["detail"]["fields"])
        self.assertEqual(field(one, "asset.assetId")["value"], "K1")
        no_key = instance_values._legacy((main, related), spec, definition.encode(prior), citations[1:])
        self.assertNotIn("asset.assetId", no_key["bindings"])
        self.assertNotIn("value", field(one, "asset.count"))
        broken = ("主表.csv", main[1].replace(b"K1,0", b"K1,#N/A"))
        bad = instance_values._legacy((broken, related), spec, "null", citations)
        bad_detail = population.selection(bad, {"entity": one})["detail"]
        count = next(f for f in bad_detail["fields"] if f["path"] == "asset.count")
        self.assertEqual(count["status"], "error")
        self.assertNotIn("value", count)
        self.assertEqual(field(one, "asset.count")["cells"][0]["value"], "0")
        self.assertEqual(field(one, "part.code")["cells"][0]["location"], "data!B3")
        self.assertEqual(field(two, "part.code")["cells"][0]["value"], "XY")
        self.assertEqual(field(three, "part.code")["status"], "unmatched")
        self.assertIsNone(instance_values._legacy((main, related), spec, "null", citations[1:2]))
        self.assertIsNone(instance_values._legacy((main, main), spec, "null", citations))
        self.assertFalse(
            instance_values.available(
                {"docs": {"current": {"sha": "different"}}},
                {"inputs": [{"id": "current", "sha": "original", "use": "pastIn"}]},
            )
        )
