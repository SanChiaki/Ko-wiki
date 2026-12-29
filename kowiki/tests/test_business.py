"""Independent business checks. None of these tests need an LLM or a desktop."""
import json
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from kowiki.quality import business, cli, rubric


def checks():
    return [
        {"kind": "business", "axis": "calculation", "label": "总数复算",
         "path": ["facts", "total"], "op": "eq", "expected": 7},
        {"kind": "business", "axis": "constraint", "label": "资源上限",
         "path": ["facts", "used"], "op": "le", "expected": 4},
        {"kind": "business", "axis": "decision", "label": "同样可行时选最低成本",
         "path": ["facts", "choice"], "op": "oneOf", "expected": ["甲", "乙"]},
        {"kind": "business", "axis": "consistency", "label": "结论和交付相符",
         "path": ["facts", "choice"], "op": "eq", "other": ["delivery", "title"]},
    ]


def sample():
    return {"facts": {"total": 7, "used": 3, "choice": "甲"}, "delivery": {"title": "甲"}}


class BusinessTest(unittest.TestCase):
    def test_each_axis_can_reject_a_submission(self):
        self.assertTrue(business.evaluate(sample(), checks())["passed"])
        for axis, updates, title in (
            ("calculation", {"total": 6}, "甲"), ("constraint", {"used": 5}, "甲"),
            ("decision", {"choice": "丙"}, "丙"), ("consistency", {}, "丙"),
        ):
            data = sample()
            data["facts"].update(updates)
            data["delivery"]["title"] = title
            report = business.evaluate(data, checks())
            self.assertFalse(report["passed"])
            self.assertFalse(report["businessAccepted"])
            self.assertEqual([k for k, v in report["axes"].items() if v["state"] != "pass"], [axis])
            self.assertEqual(report["state"], "failed")

    def test_missing_distinct_from_null_or_false(self):
        data = sample()
        data["facts"]["used"] = False
        data["facts"]["total"] = None
        del data["delivery"]["title"]
        report = business.evaluate(data, checks())
        self.assertEqual(report["axes"]["consistency"]["missing"], 1)
        self.assertEqual(report["axes"]["constraint"]["failed"], 1)
        self.assertEqual(report["axes"]["calculation"]["failed"], 1)
        missing = business.evaluate(sample(), checks()[:-1])
        self.assertEqual(missing["state"], "incomplete")
        self.assertEqual(missing["axes"]["consistency"]["total"], 0)
        data, spec = sample(), checks()
        data["facts"]["total"] = spec[0]["expected"] = None
        self.assertTrue(business.evaluate(data, spec)["passed"])
        del data["facts"]["total"]
        self.assertFalse(business.evaluate(data, spec)["passed"])

    def test_blocked_cli_still_records_a_report(self):
        from contextlib import redirect_stdout
        from io import StringIO

        with TemporaryDirectory() as t, redirect_stdout(StringIO()):
            a, b, out = (Path(t) / p for p in ("a.json", "b.json", "r.json"))
            a.write_text(json.dumps(sample()), encoding="utf8")
            b.write_text(json.dumps(checks()[:2]), encoding="utf8")
            self.assertEqual(cli.main(["business", "--actual", str(a), "--checks", str(b), "--out", str(out)]), 2)
            self.assertEqual(json.loads(out.read_text("utf8"))["state"], "incomplete")
        with self.assertRaises(ValueError):
            business.decode('{"facts":{},"facts":{"different":0}}')

    def test_numeric_edge_cases_never_manufacture_success(self):
        for raw in (b"1e999", b"NaN", b"-Infinity", b'{"status":0,"status":1}'):
            with self.assertRaises(ValueError):
                business.decode(raw)
        data, spec = sample(), checks()
        data["facts"].update(used=3.0, a=10**36, b=1, total=10**36)
        spec[1].update(op="notIn", expected=[3])
        spec[0].pop("expected")
        spec[0].update(op="sum", terms=[["facts", "a"], ["facts", "b"]])
        axes = business.evaluate(data, spec)["axes"]
        self.assertEqual(axes["constraint"]["failed"], 1)
        self.assertEqual(axes["calculation"]["failed"], 1)
        data["facts"].update(a=0.1, b=0.2, total=0.3)
        self.assertEqual(business.evaluate(data, spec)["axes"]["calculation"]["passed"], 1)
        spec[0]["terms"][1] = ["facts", "a"]
        with self.assertRaises(ValueError):
            business.evaluate(data, spec)

    def test_invalid_contract(self):
        for n, patch in ((0, {"pass": True}), (3, {"other": ["facts", "choice"]}),
                         (1, {"expected": True}), (3, {"expected": "甲"}),
                         (2, {"expected": []}), (0, {"expected": float("inf")}),
                         (1, {"path": ["delivery", "title"]}), (0, {"path": ["facts", -1]})):
            spec = checks()
            spec[n].update(patch)
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                business.evaluate(sample(), spec)
        with self.assertRaises(ValueError):
            business.evaluate(sample(), checks() * 2)

    def test_cli_reproducible_without_agent_and_no_overwrite(self):
        with TemporaryDirectory() as t:
            a, b, out = (Path(t) / p for p in ("a.json", "b.json", "r.json"))
            a.write_text(json.dumps(sample()), encoding="utf8")
            b.write_text(json.dumps(checks()), encoding="utf8")
            args = cli.arguments().parse_args(["business", "--actual", str(a), "--checks", str(b), "--out", str(out)])
            self.assertTrue(cli.execute(args)["passed"])
            self.assertEqual(json.loads(out.read_text("utf8")), business.evaluate(sample(), checks()))
            with self.assertRaises(ValueError):
                cli.execute(args)

    def test_artifact_values_bound_to_real_extracted_text(self):
        pages = [{"items": [{"id": "title", "text": "甲"}]}]
        data = {"facts": {k: {"value": v} for k, v in sample()["facts"].items()}}
        spec = rubric.parse_probes(json.dumps(checks()))
        self.assertTrue(business.from_delivery(data, pages, spec, trusted=True)["passed"])
        self.assertFalse(business.from_delivery(data, pages, spec, trusted=False)["passed"])
        pages[0]["items"].append(deepcopy(pages[0]["items"][0]))
        self.assertFalse(business.from_delivery(data, pages, spec, trusted=True)["passed"])

    def test_calendar_arithmetic_and_strict_status(self):
        spec, data = checks(), sample()
        spec[0].pop("expected")
        spec[0].update(op="sum", terms=[["facts", "base"], ["facts", "extra"]])
        data["facts"].update(base=4, extra=3, early="2028-02-29", finish="2028-03-01")
        spec.append({"kind": "business", "axis": "constraint", "label": "先后顺序", "op": "gt",
                     "path": ["facts", "finish"], "other": ["facts", "early"]})
        self.assertTrue(business.evaluate(data, spec)["passed"])
        data["facts"]["early"] = "2028-02-31"
        self.assertFalse(business.evaluate(data, spec)["passed"])
        case = {"kind": "behavior", "object": "a", "result": "a.v", "label": "边界",
                "input": {"i.x": 3}, "expected": None, "expectedStatus": "unknown"}
        rubric.parse_probes(json.dumps([case]))
        self.assertFalse(rubric.matches_replay({"value": None, "status": "outside"}, case))
        self.assertTrue(rubric.matches_replay({"value": None, "status": "unknown"}, case))
        with self.assertRaises(ValueError):
            rubric.parse_probes(json.dumps([{**case, "expected": 0}]))

    def test_stable_decision_resolution_refuses_duplicate_scopes(self):
        from copy import deepcopy

        data = {"facts": {}}
        for i, scope in enumerate(("合同甲", "合同乙")):
            data["facts"]["runtime-id" + str(i)] = {
                "object": "choose", "judgment": {"decision": "choose", "entity": scope,
                "results": {"rate": i}, "status": "fact"}, "value": str(i)}
        check = checks()[0]
        check.update(path=["facts", "@decision", "choose", "results", "rate"], expected=1)
        def axis():
            return business.from_delivery(data, [], [check], trusted=True)["axes"]["calculation"]
        self.assertEqual(axis()["missing"], 1)
        check.update(path=["facts", "@scope", "合同乙", "choose", "results", "rate"])
        self.assertEqual(axis()["passed"], 1)
        data["facts"]["ambiguous"] = deepcopy(data["facts"]["runtime-id1"])
        self.assertEqual(axis()["missing"], 1)

    def test_document_only_submission_cannot_borrow_an_internal_slide(self):
        from io import BytesIO
        from openpyxl import Workbook

        pages = [{"items": [{"id": "title", "text": "甲"}]}]
        data = {"facts": {k: {"value": v} for k, v in sample()["facts"].items()}}
        wb = Workbook()
        wb.active.title = "清单"
        wb.active.append(["甲"])
        stream = BytesIO()
        wb.save(stream)
        raw = {"xlsx": stream.getvalue()}
        spec = checks()
        self.assertFalse(business.from_delivery(data, pages, spec, trusted=True, artifacts=raw)["passed"])
        spec[-1]["other"] = ["delivery", "xlsx", "清单", 0, 0]
        self.assertTrue(business.from_delivery(data, pages, spec, trusted=True, artifacts=raw)["passed"])
        spec[-1]["other"][-1] = 1
        self.assertFalse(business.from_delivery(data, pages, spec, trusted=True, artifacts=raw)["passed"])


    def test_word_table_is_reopened_and_uncalculated_formula_is_not_explicit_null(self):
        from io import BytesIO
        from openpyxl import Workbook
        from zipfile import ZipFile

        data = {"facts": {k: {"value": v} for k, v in sample()["facts"].items()}}
        stream = BytesIO()
        with ZipFile(stream, "w") as doc:
            doc.writestr(
                "word/document.xml",
                """<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
                <w:body><w:p><w:r><w:t>乙</w:t></w:r></w:p>
                <w:tbl><w:tr><w:tc><w:p><w:r><w:t>甲</w:t></w:r></w:p></w:tc></w:tr></w:tbl>
                </w:body></w:document>""",
            )
        raw, spec = {"docx": stream.getvalue()}, checks()
        spec[-1]["other"] = ["delivery", "docx", 1]
        self.assertTrue(business.from_delivery(data, [], spec, trusted=True, artifacts=raw)["passed"])
        spec[-1]["other"][-1] = 0
        self.assertFalse(business.from_delivery(data, [], spec, trusted=True, artifacts=raw)["passed"])
        wb, stream = Workbook(), BytesIO()
        wb.active.append(["=2+2"])
        wb.save(stream)
        data["facts"]["blank"] = {"value": None}
        spec[-1].update(path=["facts", "blank"], other=["delivery", "xlsx", wb.active.title, 0, 0])
        r = business.from_delivery(data, [], spec, trusted=True, artifacts={"xlsx": stream.getvalue()})
        self.assertEqual(r["axes"]["consistency"]["missing"], 1)


class ProjectBusinessTest(unittest.TestCase):
    def setUp(self):
        from kowiki.workspace import projects
        from kowiki.workspace.store import Store

        self.db = Store(self.enterContext(TemporaryDirectory()))
        self.s = projects.new(self.db, "demo", "合成盘点", kind="stock", demo=True)
        self.db.create(self.s)

    @staticmethod
    def spec():
        rows = checks()
        rows[0].update(path=["facts", "variance"], expected=2)
        rows[1].update(path=["facts", "counted"], expected=20)
        rows[2].update(path=["facts", "decision"], expected=["建议复盘"])
        rows[3].update(path=["facts", "decision"], other=["delivery", "count/decision"])
        return rows

    def test_real_pptx_checks_split_from_ontology_and_no_compensation(self):
        from kowiki.workspace import files
        from kowiki.quality import assessment, reports

        spec = self.spec()
        spec.insert(0, {"kind": "object", "object": "inventory.Batch", "label": "对象有定义"})

        def run():
            data = json.dumps(spec, ensure_ascii=False).encode()
            doc = files.register(self.db, self.s, "独立判据.json", data, "probes")
            assessment.install(self.db, self.s, doc)
            return assessment.score(self.db, self.s)

        ok = run()
        self.assertTrue(ok["business"]["passed"])
        self.assertEqual(ok["ontology"]["total"], 1)
        self.assertEqual(ok["business"]["files"]["pptx"], ok["fileDigest"])
        self.assertIn("独立业务验收", reports.readable(ok).decode())
        spec[3]["expected"] = ["继续放行"]
        bad = run()
        self.assertNotEqual(ok["basis"], bad["basis"])
        self.assertEqual(bad["delivery"]["state"], "blocked")
        self.assertEqual(bad["business"]["axes"]["decision"]["failed"], 1)
        self.assertEqual(bad["business"]["axes"]["consistency"]["passed"], 1)
        self.assertIn("决策合理未通过", bad["delivery"]["blockers"])
        self.assertEqual(ok["ontology"]["score"], bad["ontology"]["score"])
        # The stock workspace has decision facts but no Agent receipt.
        self.assertNotIn("agentRun", self.s)
        self.assertEqual([layer["state"] for layer in bad["layerReview"]["layers"]],
                         ["different", "checked", "missing"])
        self.assertIn("建议复盘", str(bad["layerReview"]["layers"][0]))
        self.assertEqual(bad["layerReview"]["firstDifference"], "L1")
        self.assertIn("L3", bad["layerReview"]["gaps"])
        html = reports.readable(bad).decode()
        self.assertIn("独立业务验收 · 未通过", html)
        self.assertNotIn("本次没有记录", html.split("03　联合诊断")[1].split("04　验收依据")[0])
        self.assertIn('href="#check-decision-0"', html)
        self.assertIn('id="check-decision-0"', html)
        self.assertIn('href="#L1"', html)
        self.assertEqual(html.count("继续放行"), 1)
        self.assertNotIn('href="#check-decision-0"', reports.readable(
            {k: v for k, v in bad.items() if k != "layerReview"}).decode())

    def test_project_cli_reports_business_failure_to_its_caller(self):
        path, out = (Path(self.db.root) / k for k in ("spec.json", "report.json"))
        spec = self.spec()
        spec[2]["expected"] = ["未获准的选择"]
        path.write_text(json.dumps(spec), encoding="utf8")
        argv = ["project", "--dir", str(self.db.root), "--id", "demo", "--probes", str(path), "--out", str(out)]
        self.assertEqual(cli.main(argv), 2)
        self.assertEqual(json.loads(out.read_text("utf8"))["business"]["axes"]["decision"]["failed"], 1)

    def test_workbook_and_json_use_identical_immutable_checks(self):
        from kowiki.quality import probes
        from io import BytesIO
        from openpyxl import load_workbook

        book = load_workbook(BytesIO(probes.probe_template(self.s)))
        sheet = book["业务验收"]
        for r in self.spec():
            sheet.append([r["label"], business.AXES[r["axis"]], r["path"][1], r["op"],
                          json.dumps(r["expected"]) if "expected" in r else None,
                          r.get("other", [None])[-1]])
        self.assertEqual(probes.probe_from_sheet(self.s, {"tables": {sheet.title: list(sheet.values)}}), self.spec())


def portable_example():
    """Run the normal offline comparison over a real (synthetic) frozen submission."""
    from kowiki.tests.test_quality_cli import OfflineQuality

    fx = OfflineQuality()
    try:
        fx.setUp()
        fx.run_agent()
        rows = checks()
        rows[0].update(label="待归还件数", path=["facts", "delta"], expected=3)
        rows[1].update(label="剩余不得为负", path=["facts", "delta"], op="ge", expected=0)
        rows[2].update(label="凭证不全时的处理", path=["facts", "@decision", "business.chase", "value"],
                       expected=["催还"])
        rows[3].update(label="交付表格的租约", path=["facts", "ticket"], other=["delivery", "p1/tabr1c0"])
        path = fx.root / "business.json"
        path.write_text(json.dumps(rows), encoding="utf8")
        argv = ["run", *fx.options, "--dir", str(fx.dest), "--business", str(path)]
        cli.execute(cli.arguments().parse_args(argv))
        return json.loads(fx.out.read_text("utf8"))
    finally:
        fx.doCleanups()


class EndToEndTest(unittest.TestCase):
    def test_blind_project_receives_no_business_checks_and_no_votes_override_them(self):
        from kowiki.tests.test_learning_runtime import LearningRuntime

        fx = LearningRuntime()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        original = fx.audit

        def audit(op, **params):
            if op == "criteria" and params.get("use") == "probes":
                rows = checks()
                rows[0].update(label="保密数量复算", path=["facts", "p1r1"], expected="四件")
                rows[1].update(label="没有期限必须待核", path=["facts", "@meta", "p1r1", "pending"], op="eq", expected=True)
                rows[2].update(label="合成错误的验收预期", path=["facts", "@decision", "business.chase", "value"], expected=["私有判据禁止外发"])
                rows[3].update(label="最终表格单元格", path=["facts", "p1r1"], other=["delivery", "part1-1/r1c1"])
                params["rows"].extend(rows)
            return original(op, **params)

        fx.audit = audit
        report = fx.sealed_case()
        axes = report["business"]["axes"]
        self.assertEqual(axes["calculation"]["passed"], 1)
        self.assertEqual(axes["constraint"]["passed"], 1)
        self.assertEqual(axes["consistency"]["passed"], 1)
        self.assertEqual(axes["decision"]["failed"], 1)
        self.assertEqual(report["layerReview"]["firstDifference"], "L1")
        # The private comparison is stored only on the original evaluator row.
        link = report["layerReview"]["layers"][0]["rows"][0]
        self.assertEqual(link["check"], ["decision", 0])
        self.assertEqual(link["state"], "different")
        self.assertEqual(axes["decision"]["rows"][0]["reference"], ["私有判据禁止外发"])
        self.assertNotIn("私有判据禁止外发", str(report["layerReview"]))
        self.assertNotIn("没有期限必须待核", str(report["layerReview"]))
        self.assertIn(["consistency", 0], [v.get("check") for v in report["layerReview"]["layers"][2]["rows"]])
        self.assertNotIn("私有判据禁止外发", str(fx.runner.prompts))
        from kowiki.quality import reports
        html = reports.readable(report).decode()
        self.assertEqual(html.count("私有判据禁止外发"), 1)
        self.assertIn('href="#check-consistency-0"', html)
        self.assertIn('id="check-constraint-0"', html)
        self.assertNotIn('href="#check-constraint-0"', html)
        votes = {k: {"hash": v["hash"], "checked": True, "reason": "已核实合成事实"}
                 for k, v in report["sourceReview"].items()}
        fx.audit("validate", scope="R9", independent=True, consent=True, validation=report["id"], support=votes)
        state = fx.load()["validation"]
        self.assertFalse(state["passed"])
        self.assertEqual(state["business"]["state"], "failed")
        self.assertNotIn("私有判据禁止外发", str(state))
        with self.assertRaises(ValueError):
            fx.audit("attest", checked=True, why="不能覆盖独立验收")

    def test_frozen_portable_run_uses_the_same_four_axis_evaluator(self):
        from kowiki.tests.test_quality_cli import OfflineQuality
        fx = OfflineQuality()
        self.addCleanup(fx.doCleanups)
        fx.setUp()
        fx.run_agent()
        path = fx.root / "business.json"
        path.write_text(json.dumps(checks()), encoding="utf8")
        argv = ["run", *fx.options, "--dir", str(fx.dest), "--business", str(path)]
        summary = cli.execute(cli.arguments().parse_args(argv))
        self.assertEqual(summary["business"], "incomplete")
        report = json.loads(fx.out.read_text("utf8"))
        self.assertEqual(report["business"]["files"]["pptx"], report["fileDigest"])
        self.assertEqual(report["layerReview"]["run"], report["run"])
        self.assertEqual(report["layerReview"]["layers"][2]["state"], "matched")
        self.assertEqual(report["delivery"]["state"], "blocked")
