"""One frozen, synthetic agent, different input carriers and a different request each time."""

from __future__ import annotations

import json
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile

from openpyxl import Workbook
from pptx import Presentation

from kowiki.adaptive import author, briefing, companion, pages, planning, scope
from kowiki.agent.authoring import interview, pipeline
from kowiki.agent.authoring.session import Session, encode, historical_preview, start
from kowiki.tests.test_growth import HISTORY, TABLE, Fake
from kowiki.tests.test_native_inputs import binary, grid, page
from kowiki.workspace import deck, files
from kowiki.workspace.store import Store


def register(sql="SELECT A AS number, B-C AS outstanding FROM T1 ORDER BY _row"):
    return {
        "id": "listAll",
        "title": "实物清单",
        "key": "number",
        "condition": "借出减去已归还",
        "purpose": "核对实物",
        "scope": "所有租约",
        "sql": sql,
    }


class TableRun(Fake):
    def answer(self, p):
        x = super().answer(p)
        if "仅用本次输入与候选" in p:
            x["registers"] = [register()]
        return x


class TextOnly(Fake):
    def __init__(self):
        super().__init__()
        self.read = 0

    def answer(self, p):
        if "从交付要求反查实际" in p:
            x = super().answer(p)
            x["fields"] = [
                {
                    "property": "business.loan.qty",
                    "ref": "in1@1",
                    "location": "slide:1",
                    "grain": "汇总",
                    "unit": "件",
                }
            ]
            x["needs"]["business.need-1"]["level"] = "project"
            return x
        if "仅用本次输入与候选" in p:
            return {
                "queries": [{"id": "all", "purpose": "查全量", "ref": "in1@1", "location": "slide:1"}],
                "match": {},
            }
        if "先规划各页" in p:
            x = super().answer(p)
            x["formats"] = ["docx"]
            x["pages"][0].update(type="analysis", entity="", queries=["all"], decisions=[])
            return x
        if "对项目级要求逐项" in p:
            return {
                "results": {
                    "business.chase": {
                        "outcome": "未提供逐项期限",
                        "effect": "须补租约明细",
                        "status": "unknown",
                        "premises": "仅有总数",
                        "queries": ["all"],
                        "checks": [],
                    }
                }
            }
        if "逐页完成分配" in p:
            self.read += 1
            if self.read == 1:
                return {
                    "readMore": [
                        {"id": "missing", "purpose": "查明细是否提供", "ref": "in1@1", "location": "slide:2"}
                    ]
                }
            return {
                "pages": {
                    "1": {
                        "title": "总数与缺口",
                        "scope": "全部租约",
                        "summary": "需补各租约明细",
                        "rows": [
                            {
                                "label": "核对范围",
                                "result": "仅有合计",
                                "why": "未提供逐笔归还期限",
                                "state": "fact",
                                "queries": ["missing"],
                                "decision": "business.chase",
                            }
                        ],
                    }
                }
            }
        return super().answer(p)


class Adaptive(unittest.TestCase):
    def setUp(self):
        d = TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.work = Path(d.name)
        inputs, history = self.work / "original.csv", self.work / "history.txt"
        inputs.write_text(TABLE, encoding="utf8")
        history.write_text(HISTORY, encoding="utf8")
        start(self.work / "build", "租借实物复核", [inputs], [history], hold=["out1@1/line:2"])
        self.s = Session(self.work / "build", invoke=Fake())
        pipeline.advance(self.s)
        for dim in "DORA":
            interview.record(self.s, "chase", dim, "内部答复仅供归纳", by="测试", simulated=True)
        pipeline.advance(self.s)
        self.ctx = self.s.get("context-revised")

    def test_history_uses_real_cell_location_including_typed_value_and_respects_hold(self):
        book = Workbook()
        book.active.title = "交付明细"
        book.active.append(["租约", "待归还", "复核记录"])
        book.active.append(["R1", 3, "保留给独立检查"])
        workbook = self.work / "交付.xlsx"
        workbook.write_bytes(binary(book))
        address = "out1@1/交付明细!B2"

        class TypedHistory(Fake):
            def answer(self, p):
                out = super().answer(p)
                for row in out.get("requirements", []) + out.get("contrasts", []):
                    row["sources"] = [address]
                if "归纳需要业务权衡" in p:
                    out["decisions"][0]["evidence"] = [{"source": address, "quote": "3"}]
                return out

        dest = self.work / "typed"
        with self.assertRaisesRegex(ValueError, "隔离位置"):
            start(dest, "租约", [self.work / "original.csv"], [workbook], hold=["out1@1/交付明细!Z8"])
        self.assertFalse(dest.exists())
        start(dest, "租约", [self.work / "original.csv"], [workbook], hold=["out1@1/交付明细!C2"])
        s = Session(dest, invoke=TypedHistory())
        pipeline.advance(s)
        self.assertTrue(all("保留给独立检查" not in q for q in s.invoke.prompts))
        self.assertEqual(s.history[address], "3")
        self.assertEqual(
            s.source.verify({"ref": "out1@1", "location": "交付明细!B2", "value": 3})["value"], 3
        )
        self.assertTrue((dest / "context-initial.json").is_file())

    def test_large_history_samples_original_locations_and_marks_scope(self):
        data = {f"out1@1/明细!A{i}": "示例" + str(i) for i in range(1, 1800)}
        data["out2@1/line:1"] = "说明"
        result = historical_preview({"materials": data}, budget=8200)
        rows = result["materials"]
        self.assertIn("out1@1/明细!A1", rows)
        self.assertIn("out1@1/明细!A1799", rows)
        self.assertIn("out2@1/line:1", rows)
        self.assertTrue(set(rows) <= set(data))
        self.assertEqual(len(result["historyPreview"]["sources"]), 2)
        self.assertLessEqual(len(encode(rows).encode()), 8200)
        self.assertEqual(len(data), 1800)

    def test_failed_import_can_retry_without_crossing_runs(self):
        dest = self.work / "attempt"
        with self.assertRaises(ValueError):
            author.inputs_only(dest, "租约", [("a.csv", TABLE.encode()), ("../b.docx", b"broken")])
        self.assertFalse(dest.exists())
        run = author.inputs_only(dest, "租约", [("a.csv", TABLE.encode())])
        self.assertEqual(run.source.refs(), ["in1@1"])
        with self.assertRaises(ValueError):
            author.inputs_only(dest, "租约", [("a.csv", (TABLE + "R3,8,7").encode())])
        self.assertEqual(run.source.blob("in1@1")[1], TABLE.encode())

    def test_corrupt_document_is_a_gap_beside_usable_inputs(self):
        run = author.inputs_only(self.work / "mixed", "租约", [("a.csv", TABLE.encode()), ("b.docx", b"broken")])
        self.assertEqual(run.source.refs(), ["in1@1", "in2@1"])
        self.assertIn("tables", run.source.get("in1@1")[1])
        self.assertIn("unreadable", run.source.get("in2@1")[1])
        self.assertNotIn("in2@1", run.inputs.documents)

    def test_same_projection_two_carriers_and_exact_native_addresses(self):
        deck_in = Presentation()
        tab = grid(page(deck_in, "租约复核"), [line.split(",") for line in TABLE.splitlines()])
        selected = briefing.options({"formats": ["xlsx"]}, required=["pptx", "docx"], request="附全量清单")
        workbook = ("输入.csv", TABLE.encode())
        native = ("输入.pptx", binary(deck_in))
        runs = []
        for file in [workbook, native]:
            self.s.invoke = TableRun()
            clean, p = author.replay(self.s, "revised", files=[file], preferences=selected)
            author.produce(clean, p, preferences=selected)
            store = Store(clean.path / "studio")
            rendered = pages.attach(store, p, clean)
            self.assertEqual(p["deliveryPlan"]["formats"], ["xlsx", "pptx", "docx"])
            self.assertEqual(len(p["registers"][0]["rows"]), 2)
            self.assertEqual(p["deliveryCoverage"]["coverage"][0]["rows"], 2)
            self.assertEqual({t["entity"] for t in clean.get("decisionBook").values()}, {"R1"})
            self.assertNotIn("封存金标", json.dumps(p, ensure_ascii=False))
            for fmt in ["xlsx", "docx"]:
                raw = companion.export(p, fmt)
                with ZipFile(BytesIO(raw)) as z:
                    self.assertIsNone(z.testzip())
            self.assertTrue(deck.inspect_pptx(deck.powerpoint(p, rendered), rendered)["ok"])
            self.assertTrue(
                all("内部答复仅供归纳" not in q and "历史承诺" not in q for q in self.s.invoke.prompts)
            )
            runs.append((clean, p))
        a, b = runs
        self.assertNotEqual(a[0].path, b[0].path)
        self.assertEqual(a[1]["selection"], b[1]["selection"])
        self.assertEqual(a[1]["registers"][0]["digest"], b[1]["registers"][0]["digest"])
        self.assertEqual(self.s.get("context-revised"), self.ctx)
        addr = f"slide:1/table:{tab.shape_id}/R2C3"
        ev = next(iter(b[0].get("decisionBook").values()))["cells"][0]
        self.assertEqual(ev["location"], addr)
        result = files.preview(store, b[1], "in1@1", location=addr)
        self.assertEqual(result["focused"], {"header": "归还", "value": "5", "location": addr})
        preview = files.preview(store, b[1], "in1@1", sheet=next(iter(b[1]["docs"]["in1@1"]["grids"])))
        self.assertEqual(preview["rows"][1]["cells"][2]["location"], addr)

    def test_document_only_narrows_scope_and_can_reopen_source_while_writing(self):
        doc = Presentation()
        page(doc, "本批共借出11件")
        page(doc, "无逐笔记录及归还期限")
        self.s.invoke = TextOnly()
        clean, p = author.replay(self.s, "revised", files=[("汇总.pptx", binary(doc))])
        author.produce(clean, p)
        pages.attach(Store(clean.path / "studio"), p, clean)
        self.assertEqual(clean.inputs.tables, {})
        self.assertEqual(p["deliveryPlan"]["formats"], ["docx"])
        self.assertEqual(p["mappingReview"]["fields"][0]["kind"], "document")
        self.assertTrue(p["records"]["p1r1"]["pending"])
        self.assertEqual(clean.get("workScopes")["scopes"][0]["entity"], "")
        self.assertIn("business.need-1", clean.get("workScopes")["scopes"][0]["requiredBy"])
        text = next(v for v in p["records"].values() if v.get("queryId") == "read-1-missing")
        self.assertRegex(text["evidence"][0]["location"], r"^slide:2/shape:\d+$")
        self.assertEqual(self.s.invoke.read, 2)
        self.assertEqual(len(clean.get("decisionBook")), 1)

    def test_mixed_inputs_style_guard_and_isolated_run(self):
        sample = Presentation()
        page(sample, "样本秘密旧答案")
        raw = binary(sample)
        style = briefing.reference(raw)
        opts = briefing.options({"criteria": "留原文", "formats": []}, request="两页以内", sample=style)
        self.assertNotIn("样本秘密旧答案", str(opts))
        self.assertNotIn("source", briefing.direction(opts)["style"])
        self.assertNotIn("guard", str(briefing.direction(opts)))
        with self.assertRaises(ValueError):
            author.replay(self.s, "revised", files=[("普通.pptx", raw)], preferences=opts)
        with self.assertRaises(ValueError):
            author.replay(self.s, "revised", files=[("普通.txt", HISTORY.encode())])
        with self.assertRaises(ValueError):
            author.replay(self.s, "revised", files=[("普通.md", b"  " + HISTORY.encode() + b" ")])
        x = [("记录.csv", TABLE.encode()), ("补充.txt", "已说明不代表确认".encode())]
        clean, _ = author.replay(self.s, "revised", files=x, preferences=opts)
        self.assertEqual(clean.source.refs(), ["in1@1", "in2@1"])
        self.assertEqual(set(clean.inputs.overview()), {"tables", "documents"})
        again, _ = author.replay(self.s, "revised", files=x, preferences=opts)
        self.assertEqual(clean.path, again.path)
        other, _ = author.replay(self.s, "revised", files=x, preferences={})
        self.assertNotEqual(clean.path, other.path)
        self.assertTrue(all(t["role"] == "input" for t in clean.manifest["files"]))

    def test_reject_ambiguous_key_and_missing_register(self):
        clean, _ = author.replay(self.s, "revised")
        j = register("SELECT 'one' AS number FROM T1")
        result = scope.registers(clean, {"registers": [j]}, {})
        self.assertFalse(result["items"])
        self.assertTrue(result["gaps"])
        expected = {"k": {"level": "register", "result": "逐笔"}}
        unmet = scope.registers(clean, {}, {}, needs=expected)
        self.assertEqual(unmet["gaps"][0]["id"], "k")
        verify = dict(register(), population="SELECT A FROM T1")
        ok = scope.registers(clean, {"registers": [verify]}, {}, needs=expected)
        self.assertTrue(ok["items"][0]["population"]["checked"])
        self.assertFalse(ok["gaps"])
        outside = scope.registers(
            clean, {"registers": [{**verify, "sql": verify["sql"] + " LIMIT 1"}]}, {}, needs=expected
        )
        self.assertTrue("漏了 1 项" in outside["gaps"][0]["reason"])
        with self.assertRaises(ValueError):
            scope.audit_registers([{**j, "key": ""}])
        with self.assertRaises(ValueError):
            briefing.policy({"formats": ["bad"]})
        self.assertEqual(briefing.policy({"formats": [], "expression": "  "}), {})

    def test_example_requirements_are_applied_to_the_right_subject(self):
        clean, _ = author.replay(self.s, "revised")
        clean.put("turns/survey", {"match": {"T1": "A"}})
        needs = {
            "counts": {"level": "project", "decisions": ["aggregate"]},
            "loan": {"level": "example", "decisions": ["verify", "collect"]},
            "every": {"level": "register", "decisions": ["all"]},
        }
        plan = {
            "work": [{"entity": "R1", "decisions": ["read"]}],
            "pages": [
                {"entity": "R1", "decisions": ["verify"], "needs": list(needs)},
                {"entity": "R1", "decisions": [], "needs": ["loan"]},
                {"entity": "R2", "decisions": ["read"], "needs": ["counts"]},
                {"entity": "", "decisions": [], "needs": ["loan"]},
            ],
        }
        result = scope.snapshot(clean, plan, needs)
        items = {x["entity"]: x for x in result["scopes"]}
        self.assertEqual(items["R1"]["decisions"], ["read", "verify", "collect"])
        self.assertEqual(items["R1"]["requiredBy"].count("loan"), 1)
        self.assertEqual(items["R2"]["decisions"], ["read"])
        self.assertEqual(items[""]["decisions"], ["aggregate"])

    def test_editable_example_index_only_counts_same_case_and_exposes_withdrawn_judgments(self):
        selected = {
            "pool": [
                {"entity": "B", "topics": ["说明"]},
                {"entity": "A", "topics": ["一", "二"]},
                {"entity": "C", "topics": []},
            ]
        }

        def decided(code, subject="A"):
            return {"judgment": {"entity": subject, "decision": code, "status": "conditional"}}

        view = {
            "pages": [
                {"number": 1, "entity": "", "title": "A 和 B 的汇总"},
                {"number": 2, "entity": "A"},
                {"number": 3, "entity": "A"},
                {"number": 4, "entity": "B"},
            ],
            "facts": {
                "item": {"parents": ["d"]},
                "d": {**decided("差额"), "parents": ["p", "e"]},
                "p": decided("总量"),
                "e": decided("备用"),
                "x": decided("引用在别处"),
                "summary": decided("汇总"),
                "stale": {**decided("已变"), "staleBy": "修订"},
                "old": {**decided("已替换"), "supersededBy": "新判断"},
                "b": decided("处置", "B"),
                "other": decided("抽样", "C"),
            },
            "trace": {
                "summary": {"page": 1, "direct": ["summary"], "path": ["summary"]},
                "result": {"page": 2, "direct": ["item"], "path": ["item", "d", "p", "e"]},
                "balance": {"page": 3, "direct": ["e", "stale", "old"], "path": ["e", "stale", "old"]},
                "other": {"page": 4, "direct": ["x", "b"], "path": ["b", "x"]},
            },
        }
        a, b = planning.example_usage(selected, view)
        self.assertEqual(a["pages"], [2, 3])
        self.assertEqual(b["pages"], [4])
        self.assertEqual(
            [v["usage"] for v in a["judgments"]],
            ["direct", "via", "direct", "unused", "unused", "withdrawn", "withdrawn"],
        )
        self.assertEqual(a["judgments"][2]["direct"], [3])
        self.assertEqual(a["judgments"][2]["via"], [2])
        self.assertEqual(b["judgments"][0]["direct"], [4])
        view["pages"].pop()
        view["trace"].pop("other")
        _, removed = planning.example_usage(selected, view)
        self.assertEqual(removed["pages"], [])
        self.assertEqual(removed["judgments"][0]["usage"], "unused")
        self.assertEqual(planning.example_usage({}, view), [])

    def test_repeated_conditions_are_not_evidence_of_a_body_citation(self):
        view = {
            "pages": [],
            "facts": {
                "d": {
                    "object": "rule",
                    "judgment": {"status": "conditional", "entity": "A", "decision": "rule"},
                },
                "row": {"parents": ["d"]},
            },
            "trace": {},
        }
        for n, name in enumerate(["r1c1", "limits", "title", "scope", "limit2", "narrative", "summary"], 1):
            token = str(n) + "/" + name
            view["pages"].append(
                {
                    "number": n,
                    "entity": "A",
                    "outline": 1,
                    "deliveryNeeds": ["need"],
                    "items": [{"id": name, "token": token, "deps": ["row"]}],
                }
            )
            view["trace"][token] = {"page": n, "direct": ["row"], "path": ["row", "d"]}
        selected = {"pool": [{"entity": "A", "topics": ["示例"]}]}
        project = {"mappingReview": {"needs": {"need": {"level": "example", "decisions": ["rule"]}}}}
        requirement = project["mappingReview"]["needs"]["need"]
        planning.link_pages(project, view)
        self.assertEqual(requirement["coverage"]["directPages"], [1])
        checked = planning.example_usage(selected, view)[0]["judgments"][0]
        self.assertEqual(checked["direct"], [1])
        self.assertEqual(checked["context"], list(range(2, 8)))
        view["trace"].pop("1/r1c1")
        view["pages"][0]["items"] = []
        planning.link_pages(project, view)
        self.assertEqual(requirement["coverage"]["examples"][0]["missingDecisions"], ["rule"])
        self.assertEqual(planning.example_usage(selected, view)[0]["judgments"][0]["usage"], "context")
        item = view["pages"][1]["items"][0]
        item.update(origin={"priorKeys": ["row"]}, text="改写适用条件，沿用原关联")
        self.assertFalse(planning.judgment_pages(view)["d"]["direct"])
        item["text"] = "绑定结果 {{row}}"
        self.assertEqual(planning.judgment_pages(view)["d"]["direct"], [2])

    def test_other_entities_and_summary_do_not_cover_example(self):
        from kowiki.adaptive import planning

        def fact(entity):
            return {"object": "charge", "judgment": {"status": "fact", "entity": entity}}

        view = {
            "pages": [
                {"number": i, "entity": entity, "deliveryNeeds": ["check"]}
                for i, entity in enumerate(["R1", "R2", "", "R1"], 1)
            ],
            "facts": {"first": fact("R1"), "second": fact("R2"), "batch": fact("")},
            "trace": {
                "1": {"page": 1, "direct": ["second"], "path": ["second"]},
                "2": {"page": 2, "direct": ["second"], "path": ["second"]},
                "3": {"page": 3, "direct": ["batch"], "path": ["batch"]},
                "4": {"page": 4, "direct": ["first"], "path": ["first"]},
            },
        }
        need = {"level": "example", "decisions": ["charge"]}
        project = {"mappingReview": {"needs": {"check": need}}}
        planning.link_pages(project, view)
        self.assertEqual(need["coverage"]["directPages"], [2, 4])
        self.assertEqual(need["coverage"]["examples"][0]["pages"], [1, 4])
        self.assertEqual(need["coverage"]["counts"], {"fact": 2})
        view["facts"]["first"]["staleBy"] = ["change"]
        planning.link_pages(project, view)
        self.assertEqual(need["coverage"]["examples"][0]["missingDecisions"], ["charge"])
        self.assertFalse(need["coverage"]["examples"][1]["missingDecisions"])
        self.assertEqual(need["coverage"]["directPages"], [2])
        self.assertEqual(need["coverage"]["counts"], {"fact": 1})

    def test_invalid_scope_feedback_returns_all_affected_rows(self):
        class NeedsRepair(TableRun):
            def answer(self, p):
                d = super().answer(p)
                if "逐页完成分配" in p:
                    unit = d["pages"]["1"]
                    row = unit["rows"][0]
                    if "只能引用同一主体" not in self.prompts[-1]:
                        unit["rows"] = [dict(row, decision=k) for k in ("outside.one", "outside.two")]
                    else:
                        row["why"] = "关键条件" * 28
                return d

        self.s.invoke = NeedsRepair()
        clean, project = author.replay(self.s, "revised")
        author.produce(clean, project)
        tries = [p for p in self.s.invoke.prompts if "逐页完成分配" in p]
        self.assertEqual(len(tries), 2)
        message = tries[1].split("错误：")[-1].split("先前输出：")[0]
        self.assertIn("1 行 outside.one", message)
        self.assertIn("2 行 outside.two", message)
        view = pages.attach(Store(clean.path / "studio"), project, clean)
        self.assertTrue(project["layoutReview"]["ok"])
        self.assertIn("关键条件" * 28, str(view))

    def test_reflect_keeps_the_same_candidate_inputs_and_request(self):
        from unittest.mock import patch

        from kowiki.adaptive import __main__ as cli

        self.s.put("intake", {**self.s.manifest, "contract": {"formats": ["docx"]}})
        base = ["--dir", str(self.s.path)]
        native = Presentation()
        grid(page(native, "租约复核"), [line.split(",") for line in TABLE.splitlines()])
        path = self.work / "new.pptx"
        path.write_bytes(binary(native))
        run = [
            "--allow-dsh",
            "--run",
            "B",
            "--input",
            str(path),
            "--request",
            "附明细",
            "--format",
            "pptx",
        ]
        driver = TableRun()
        with (
            patch.object(cli.dsh, "configured", return_value=True),
            patch.object(cli.dsh, "available", return_value=True),
            patch.object(cli.dsh, "run", driver),
        ):
            with self.assertRaisesRegex(ValueError, "相同的运行名"):
                cli.main([*base, "reflect", *run])
            self.assertFalse((self.s.path / "runs").exists())
            cli.main([*base, "replay", *run, "--out", str(self.work / "B")])
            cli.main([*base, "replay", "--allow-dsh", "--out", str(self.work / "default")])
            cli.main([*base, "reflect", *run])
            root = self.s.path / self.s.get("feedback/replay")["run"]
            self.assertEqual(Session(root).manifest["files"][0]["name"], path.name)
            self.assertEqual(self.s.get("feedback/receipt")["parent"], self.ctx["selection"])
            prompt = next(p for p in driver.prompts if "你正在审阅" in p)
            self.assertEqual(
                json.loads(prompt.split("\n材料\n")[1])["headers"],
                Session(root).inputs.profile,
            )
            with self.assertRaisesRegex(ValueError, "补访已关联"):
                cli.main([*base, "reflect", "--allow-dsh"])
            value = Session(root)
            value.put("content", {**value.get("content"), "title": "改动后的草稿"})
            with self.assertRaisesRegex(ValueError, "补访已关联"):
                cli.main([*base, "reflect", *run])
            self.assertEqual(self.ctx, self.s.get("context-revised"))

    def test_default_replay_blocks_history_as_a_formal_template(self):
        from kowiki.adaptive import template_export

        history = Presentation()
        page(history, "历史审批结论")
        path = self.work / "record.pptx"
        path.write_bytes(binary(history))
        self.s.manifest["files"].append({**self.s.source.add(path, "out2@1", "history"), "name": path.name})
        self.s.put("intake", self.s.manifest)
        clean, project = author.replay(Session(self.s.path), "revised")
        self.assertEqual(clean.source.refs(), ["in1@1"])
        self.assertNotIn("历史审批结论", str(project))
        with self.assertRaisesRegex(ValueError, "空白正式模板"):
            template_export.verify_layout(project, path.read_bytes(), "pptx")
        layout = Presentation()
        page(layout, "说明占位")
        self.assertTrue(template_export.verify_layout(project, binary(layout), "pptx")["regions"])

    def test_single_history_retains_material_purpose_and_scope(self):
        from unittest.mock import Mock

        from kowiki import registry
        from kowiki.builder import bridge
        from kowiki.source_catalog import Attachment

        store = Mock(root=self.work)
        data = {"pastIn": TABLE, "pastOut": HISTORY, "guide": "只适用长租"}
        content = {registry.digest(text.encode()): text.encode() for text in data.values()}
        store.blob.side_effect = lambda _, sha: content[sha]
        store.attachment.side_effect = lambda _, doc: Attachment.from_bytes(doc["name"], content[doc["sha"]])
        docs = {}
        for key, text in data.items():
            ext = ".csv" if key == "pastIn" else ".txt"
            docs[key] = {
                "id": key,
                "name": key + ext,
                "sha": registry.digest(text.encode()),
                "use": key,
                "ext": ext,
                "case": "第一个项目" if key != "guide" else "",
                "edition": "更新版",
                "scope": "长租",
            }
        state = {
            "id": "leases",
            "contract": {"deliver": "租约核对"},
            "docs": docs,
            "studies": {},
        }
        session = bridge._session(store, state)
        fake = Fake()
        session.invoke = fake
        session.call("first", "你从空白开始", {})
        received = json.loads(fake.prompts[0].split("\n材料\n")[1])["scopeBySource"]
        self.assertEqual(received["in1@1"]["case"], "第一个项目")
        self.assertEqual(received["out1@1"]["purpose"], "历史交付件")
        self.assertEqual(
            received["ref1@1"],
            {
                "use": "guide",
                "purpose": "指导手册",
                "edition": "更新版",
                "scope": "长租",
                "case": "",
            },
        )

    def test_cli_receipt_and_explicit_office_binding(self):
        from unittest.mock import patch

        from kowiki.adaptive import __main__ as cli

        d = self.work / "result"
        with (
            patch.object(cli.dsh, "configured", return_value=True),
            patch.object(cli.dsh, "available", return_value=True),
            patch.object(cli.dsh, "run", TableRun()),
        ):
            cli.main(
                [
                    "--dir",
                    str(self.s.path),
                    "replay",
                    "--allow-dsh",
                    "--input",
                    str(self.work / "original.csv"),
                    "--request",
                    "请附明细",
                    "--format",
                    "pptx",
                    "--format",
                    "docx",
                    "--format",
                    "xlsx",
                    "--out",
                    str(d),
                ]
            )
        receipt = json.loads((d / "delivery.json").read_text())
        choices = json.loads((d / "case-review.json").read_text())
        self.assertEqual(choices["exampleUsage"][0]["entity"], "R1")
        self.assertEqual(choices["exampleUsage"][0]["judgments"][0]["usage"], "direct")
        self.assertEqual(set(receipt["exports"]), {"xlsx", "docx", "pptx"})
        self.assertTrue(receipt["simulated"])
        self.assertTrue(receipt["checked"])
        self.assertIn("intent", receipt["calls"])
        self.assertTrue(all(v["key"] == v["receipt"]["input_sha256"] for v in receipt["calls"].values()))
        self.assertTrue(all(r["role"] == "input" for r in receipt["inputs"]))
        self.assertEqual(self.ctx, self.s.get("context-revised"))
        form = Presentation()
        page(form, "空白位置")
        path = self.work / "marks.pptx"
        path.write_bytes(binary(form))
        spec, filled = self.work / "proposed.json", self.work / "bound.zip"
        params = ["--template", str(path)]
        cli.main(["--dir", str(d), "regions", *params, "--out", str(spec)])
        items = json.loads(spec.read_text())
        self.assertFalse(items["approved"])
        items["bindings"][items["regions"][0]["id"]] = items["choices"][0]["key"]
        cmd = [
            "--dir",
            str(d),
            "fill",
            *params,
            "--mapping",
            str(spec),
            "--by",
            "使用人",
            "--out",
            str(filled),
        ]
        with self.assertRaises(ValueError):
            cli.main(cmd)
        items["approved"] = True
        spec.write_text(json.dumps(items), encoding="utf8")
        cli.main(cmd)
        with ZipFile(filled) as z:
            self.assertEqual(set(z.namelist()), {"delivery.pptx", "region-lineage.json"})
            self.assertEqual(len(json.loads(z.read("region-lineage.json"))["trace"]), 1)
