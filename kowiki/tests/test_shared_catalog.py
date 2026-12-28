"""Synthetic shared facts. The model never gets the source manual or the catalogue rows."""

import json
import tempfile
import unittest
from copy import deepcopy
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from openpyxl import Workbook

from examples.jsonl_host import run_agent
from kowiki.agent import definition, package
from kowiki.agent.runtime import Run
from kowiki.agent.authoring.catalog import extract
from kowiki.registry import digest
from kowiki.sources import fingerprint

FIELD = "radio.RRUVariant.netMass"
KEYS = ["厂商", "型号", "硬件版次"]
CELLS = [dict(id=k, cell=f"T1!{col}2") for k, col in zip(("vendor", "model", "rev", "qty"), "BCDE")]
MATCH = dict(id="prod", catalog="match", refs=["vendor", "model", "rev"])
READ = dict(id="w", catalog="read", refs=["prod"], field=FIELD, targets=[])
TOTAL = dict(id="total", formula="qty*w", unit="kg")
DRAFT = dict(tool="draft", pages=[dict(title="合成规格", items=[
    dict(id="weight", label="净重", kind="text", box=[50, 120, 1100, 110],
         text="单台 {{w}} kg，{{qty}} 台合计 {{total}} kg", refs=["w", "total"])
])], formats=["pptx"])
FINISH = dict(tool="finish", message="已列出标称净重合计")


def catalog():
    data = dict(format="ko-catalog/1", id="radio-products", version="3.2.0", keys=KEYS,
                fields={FIELD: dict(unit="kg", type="number", basis="单台裸机，不含安装件或包装", required=True)},
                entries=[])
    for i, value in enumerate((18.6, 23.7), 1):
        data["entries"].append(dict(
            id=f"demo-rev{i}", key=["DEMO", "RRU-DEMO-A", f"Rev{i}"], facts={
                FIELD: dict(value=value, source=digest(b"synthetic handbook"),
                            edition="R3", location=f"第 32 页 表 4 第 {i} 行")
            }))
    return data


def bundle():
    graph = {"objects": {"radio.RRUVariant": {"label": "产品版本", "fields": {
        "netMass": {"type": "number", "label": "标称净重", "unit": "kg"}}}},
        "relations": [], "decisions": {}}
    return definition.seal(agent_id="demo", edition="1.0.0", name="规格演练", goal="核实规格",
                           graph=graph, ontology=graph, delivery={"formats": ["pptx"]}, released=True)


def sheet(rev="Rev2"):
    book = Workbook()
    book.active.append(["站点", *KEYS, "数量"])
    book.active.append(["D02", "DEMO", "RRU-DEMO-A", rev, 3])
    book.active.append(["D03", "DEMO", "RRU-DEMO-A", "Rev1", 5])
    buf = BytesIO()
    book.save(buf)
    return ("清单.xlsx", buf.getvalue())


def transcript():
    return iter([dict(tool="record", items=[*CELLS, MATCH, READ, TOTAL]), DRAFT, FINISH])


class SharedCatalog(unittest.TestCase):
    def setUp(self):
        self.spec, self.data, self.site = bundle(), catalog(), sheet()

    def run_project(self, *, pin=None, **kw):
        return Run(self.spec, [self.site], "D02", pin=self.spec["digest"], catalog=self.data,
                   catalog_pin=pin or fingerprint(self.data), **kw)

    def deliver(self, run):
        for request in transcript():
            result = run.accept(deepcopy(request))
            self.assertTrue(result["ok"], result)
        return run.finish()

    def test_catalog_keys_are_input_cells_and_not_ontology_fields(self):
        prompt = self.run_project().prompt()
        self.assertIn('"catalog":"match"', prompt)
        self.assertIn("匹配键是表头", prompt)
        self.assertNotIn("批量业务对象须用 instances", prompt)
        self.assertNotIn('"decision":"定义里的完整决策id"', prompt)
        self.assertNotIn("<decision-example>", prompt)
        self.assertNotIn("业务对象完整id.qty", prompt)

    def test_lookup_and_revision(self):
        run = self.run_project()
        self.assertNotIn("23.7", run.prompt())
        self.assertNotIn("demo-rev1", run.prompt())
        out = self.deliver(run)
        records = out["project"]["records"]
        self.assertEqual(records["w"]["value"], 23.7)
        self.assertEqual(records["w"]["unit"], "kg")
        self.assertEqual(records["total"]["value"], 71.1)
        self.assertEqual(records["prod"]["catalog"]["input"]["row"], 2)
        self.assertIn("rev", out["view"]["trace"]["p1/weight"]["path"])
        self.assertIn("第 2 行", out["run"]["catalogReceipts"]["w"]["location"])
        with ZipFile(BytesIO(out["files"]["pptx"])) as ppt:
            self.assertIn(b"71.1", ppt.read("ppt/slides/slide1.xml"))
            self.assertNotIn("第 32 页".encode(), ppt.read("ppt/notesSlides/notesSlide1.xml"))
        chat = self.run_project(current=out["project"], question="合计如何得到")
        result = chat.accept(dict(tool="answer", refs=["total"], message="3 台合计 71.1 kg"))
        self.assertTrue(result["ok"], result)
        answer = chat.finish()["run"]
        self.assertEqual(answer["catalogReceipts"], out["run"]["catalogReceipts"])
        self.assertEqual(answer["citations"][0]["catalog"][0], records["w"]["catalog"])
        self.site = sheet("Rev1")
        self.assertEqual(self.deliver(self.run_project())["project"]["records"]["total"]["value"], 55.8)

    def test_same_value_different_evidence_and_pins(self):
        out = self.deliver(self.run_project())
        pin = fingerprint(self.data)
        self.data["entries"][1]["facts"][FIELD]["edition"] = "R4"
        self.data["version"] = "3.3.0"
        with self.assertRaisesRegex(ValueError, "授权摘要"):
            self.run_project(pin=pin)
        with self.assertRaisesRegex(ValueError, "原工作稿"):
            self.run_project(current=out["project"], question="复查")
        with self.assertRaisesRegex(ValueError, "原工作稿"):
            Run(self.spec, [self.site], "D02", pin=self.spec["digest"], current=out["project"], question="复查")
        new = self.deliver(self.run_project())
        self.assertNotEqual(out["run"]["id"], new["run"]["id"])
        self.assertNotEqual(out["project"]["records"]["w"]["resultHash"], new["project"]["records"]["w"]["resultHash"])
        self.data = catalog()
        out["project"]["records"]["w"]["value"] = 42
        with self.assertRaisesRegex(ValueError, "取值"):
            self.run_project(current=out["project"], question="复查")

    def test_forgery_wrong_row_missing_and_batch_atomicity(self):
        for items in (
            [*CELLS, MATCH, READ, dict(id="bad", formula="unknown*2")],
            [*CELLS, dict(id="prod", statement="demo-rev2", refs=["rev"], why="手填"), READ],
            [*CELLS, dict(id="fake", formula="qty*0+23.7", field=FIELD)],
            [*CELLS, dict(id="other", cell="T1!D3"), dict(MATCH, refs=["vendor", "model", "other"])],
            [*CELLS, dict(MATCH, refs=["vendor", "rev", "model"])],
            [*CELLS, MATCH, dict(READ, unit="g")],
            [*CELLS, MATCH, READ, dict(id="q3", cell="T1!E3"), dict(TOTAL, formula="q3*w")],
        ):
            run = self.run_project()
            self.assertFalse(run.accept(dict(tool="record", items=items))["ok"], items)
            self.assertEqual(run.ledger.facts, {})
        for rev in [None, "Rev9"]:
            self.site = sheet(rev)
            run = self.run_project()
            self.assertTrue(run.accept(dict(tool="record", items=CELLS))["ok"])
            self.assertFalse(run.accept(dict(tool="record", items=[MATCH]))["ok"])
            draft = deepcopy(DRAFT)
            draft["pages"][0]["items"][0].update(text="{{qty}} 台，净重待核", refs=["qty"])
            self.assertTrue(run.accept(draft)["ok"])
            self.assertFalse(run.accept(FINISH)["ok"])
            self.assertTrue(run.accept(dict(FINISH, incomplete=True))["ok"])
            self.assertEqual(run.finish()["run"]["catalogReceipts"], {})

    def test_handbook_cells_units_and_separation(self):
        book = Workbook()
        book.active.title = "表4"
        book.active.append(["编号", *KEYS, "净重(g)"])
        book.active.append(["a1", "DEMO", "RRU-DEMO-A", "Rev1", 18600])
        book.active.append(["a2", "DEMO", "RRU-DEMO-A", "Rev2", 23700])
        file = BytesIO()
        book.save(file)
        raw = file.getvalue()
        mapping = dict(id="rru", version="3.2.0", edition="R3", identity="编号", keys=KEYS,
                       fields={FIELD: dict(column="净重(g)", unit="g", required=True, basis="单台裸机")})
        self.data = extract(self.spec, "手册.xlsx", raw, mapping)
        project = self.deliver(self.run_project())["project"]
        self.assertEqual(project["records"]["total"]["value"], 71.1)
        receipt = project["records"]["w"]["catalog"]
        self.assertEqual((receipt["rawValue"], receipt["rawUnit"]), (23700, "g"))
        self.assertEqual((receipt["location"], receipt["source"]), ("表4!E3", digest(raw)))
        self.assertEqual(len(project["docs"]), 1)
        self.data["entries"][1]["facts"][FIELD]["rawValue"] = 23701
        with self.assertRaisesRegex(ValueError, "换算"):
            self.run_project()
        self.spec["guards"] = [{"sha": digest(raw), "purpose": "sealed"}]
        with self.assertRaises(ValueError):
            extract(self.spec, "手册.xlsx", raw, mapping)

    def test_reopen_rechecks_input_quantity_even_when_the_total_was_also_changed(self):
        project = self.deliver(self.run_project())["project"]
        records = project["records"]
        records["qty"]["value"] = 30
        records["total"]["value"] = 711
        with self.assertRaisesRegex(ValueError, "输入单元格"):
            self.run_project(current=project, question="检查用量")
        records["qty"]["evidence"][0]["value"] = 30
        with self.assertRaisesRegex(ValueError, "输入单元格"):
            self.run_project(current=project, question="检查用量")

    def test_quantity_wrapped_in_formula_still_uses_its_input_row(self):
        run = self.run_project()
        answer = run.accept(dict(tool="record", items=[
            *CELLS, MATCH, READ, dict(id="q3", cell="T1!E3"), dict(id="tmp", formula="q3*1"),
            dict(id="incorrect", formula="tmp*w"),
        ]))
        self.assertFalse(answer["ok"])
        self.assertEqual(run.ledger.facts, {})
        result = run.accept(dict(tool="record", items=[
            *CELLS, MATCH, READ, TOTAL,
            *[dict(item, id=item["id"] + "3", cell=item["cell"][:-1] + "3") for item in CELLS],
            dict(MATCH, id="prod3", refs=["vendor3", "model3", "rev3"]),
            dict(READ, id="w3", refs=["prod3"]), dict(id="line3", formula="qty3*w3"),
            dict(id="grand", formula="total+line3"), dict(id="via_sum", formula="sum(total,line3)"),
        ]))
        self.assertTrue(result["ok"], result)
        for name in ("grand", "via_sum"):
            self.assertEqual(run.ledger.facts[name]["value"], 164.1)
        for formula in ("tmp*w", "tmp*total", "total+tmp*w", "grand*w", "sum(total,tmp*w)"):
            attack = run.accept(dict(tool="record", items=[
                dict(id="tmp", formula="qty3+0*w3"), dict(id="incorrect", formula=formula),
            ]))
            self.assertFalse(attack["ok"], formula)
            self.assertNotIn("tmp", run.ledger.facts)
        sql = run.accept(dict(tool="record", items=[
            dict(id="other", sql="SELECT E FROM T1 WHERE _row=3"), dict(id="wrong", formula="other*w"),
        ]))
        self.assertFalse(sql["ok"])
        self.assertIn("同一配置行", sql["result"]["error"])
        self.assertNotIn("other", run.ledger.facts)
        current = self.deliver(self.run_project())["project"]
        current["records"]["total"]["value"] = 0
        with self.assertRaisesRegex(ValueError, "原工作稿的算式"):
            self.run_project(current=current, question="重查")

    def test_shared_attribute_excluded_from_instance_mapping(self):
        graph = self.spec["graph"]
        graph["objects"]["radio.RRUVariant"]["fields"]["itemId"] = {"type": "string", "label": "配置编号"}
        self.spec = definition.seal(agent_id="demo", edition="1.0.1", name="规格演练", goal="核实规格",
                                    graph=graph, ontology=graph, delivery={"formats": ["pptx"]}, released=True)
        self.site = ("配置.csv", "配置编号,厂商,型号,硬件版次,标称净重\nL1,DEMO,RRU-DEMO-A,Rev2,999\nL2,DEMO,RRU-DEMO-A,Rev1,888\n".encode())
        run = self.run_project()
        self.assertIn("批量业务对象须用 instances", run.prompt())
        self.assertNotIn(FIELD, run.job["instanceFields"])
        self.assertNotIn(FIELD, run.job.get("suggestedInstancePlan", {}).get("bindings", {}))
        plan = dict(object="radio.RRUVariant", table="T1", key="A",
                    bindings={"radio.RRUVariant.itemId": "A", FIELD: "E"})
        self.assertFalse(run.accept(dict(tool="instances", plan=plan))["ok"])
        with self.assertRaises(ValueError):
            self.run_project(current={"deliveryPlan":{"instancePlan":plan, "catalog":run.catalog.lock},
                                      "records":{}})
        plan["bindings"].pop(FIELD)
        if not run.ledger.instances:
            self.assertTrue(run.accept(dict(tool="instances", plan=plan))["ok"])
        self.assertNotIn(FIELD, run.ledger.instances["catalog"])
        self.assertNotIn(FIELD, run.ledger.instances["bindings"])

    def test_schema_conflicts(self):
        self.data["entries"].append(deepcopy(self.data["entries"][0]))
        with self.assertRaisesRegex(ValueError, "冲突"):
            self.run_project()
        self.data = catalog()
        self.data["fields"][FIELD]["unit"] = "g"
        with self.assertRaisesRegex(ValueError, "单位"):
            self.run_project()

    def configure(self, first="A", second="B", header="模式,平台"):
        self.data = catalog()
        self.data["format"] = "ko-catalog/2"
        item = self.data["entries"][1]["facts"]
        base = item[FIELD]
        item[FIELD] = {"variants":[
            dict(base, when={"模式":"A", "平台":"R3"}, basis="窄版裸机"),
            dict(base, when={"平台":"R3", "模式":"B"}, basis="宽版裸机",
                 value=28.5, rawUnit="g", rawValue=28500, location="第 33 页"),
        ]}
        csv = (f"站点,厂商,型号,硬件版次,数量,{header}\nD02,DEMO,RRU-DEMO-A,Rev2,3,{first},R3\n"
               f"D03,DEMO,RRU-DEMO-A,Rev2,5,{second},R3\n")
        self.site = ("配置.csv", csv.encode())
        return item[FIELD]["variants"]

    def test_configuration_is_selected_only_from_the_physical_row(self):
        self.configure()
        run = self.run_project()
        for hidden in ("23.7", "28500", "窄版裸机", "第 33 页"):
            self.assertNotIn(hidden, run.prompt())
        result = run.accept(dict(tool="record", items=[
            *CELLS, MATCH, READ, TOTAL,
            *[dict(item, id=item["id"]+"3", cell=item["cell"][:-1]+"3") for item in CELLS],
            dict(MATCH, id="p3", refs=["vendor3","model3","rev3"]),
            dict(READ, id="w3", refs=["p3"]), dict(id="t3", formula="qty3*w3"),
            dict(id="grand", formula="total+t3")]))
        self.assertTrue(result["ok"], result)
        records = run.ledger.facts
        self.assertEqual(records["grand"]["value"], 213.6)
        first, second = (records[k]["catalog"] for k in ("w", "w3"))
        self.assertEqual(first["subject"], second["subject"])
        self.assertNotEqual(first["variant"], second["variant"])
        self.assertEqual((first["basis"],second["basis"]), ("窄版裸机","宽版裸机"))
        self.assertEqual(second["rawValue"], 28500)
        self.assertEqual({c["address"] for c in second["checks"]}, {"F3","G3"})
        self.assertFalse(run.accept(dict(tool="record",items=[dict(id="wrong",formula="qty*w3")]))["ok"])
        self.assertTrue(run.accept(deepcopy(DRAFT))["ok"])
        self.assertFalse(run.accept(FINISH)["ok"])  # Referencing one station cannot cover the other.
        out = self.deliver(self.run_project())
        out["project"]["records"]["w"]["catalog"]["variant"] = second["variant"]
        with self.assertRaisesRegex(ValueError, "取值"):
            self.run_project(current=out["project"], question="复核")

    def test_configuration_fail_closed_and_transactional(self):
        for first, header in (("", "模式,平台"), ("C","模式,平台"), ("a","模式,平台"),
                              ("B","模式,模式"), ("A","系列,平台")):
            self.configure(first=first,header=header)
            run = self.run_project()
            self.assertFalse(run.accept(next(transcript()))["ok"])
            self.assertEqual(run.ledger.facts, {})
        for update in (dict(when={"模式":"A","平台":"R3"}), dict(when={}), dict(when={"模式":"B"}),
                       dict(value="bad"),dict(source="missing"),dict(location=""),dict(rawUnit="W")):
            self.data = catalog()
            self.configure()[1].update(update)
            with self.assertRaises(ValueError):
                self.run_project()
        self.data = catalog()
        self.configure()
        for extra in ({"when":{"模式":"B"}}, {"variant":"other"}, {"checks":[]}, {"value":28.5}):
            run = self.run_project()
            self.assertFalse(run.accept(dict(tool="record",items=[*CELLS,MATCH,dict(READ,**extra)]))["ok"])
            self.assertFalse(run.ledger.facts)

    def test_only_selected_applicability_visible_on_read_and_inspect(self):
        self.data["format"] = "ko-catalog/2"
        self.data["fields"][FIELD]["basis"] = "标称净重"
        for item, basis in zip(self.data["entries"], ("限三季度", "限一季度")):
            item["facts"][FIELD]["basis"] = basis
        for grouped in (False, True):
            if grouped:
                self.configure()
            run = self.run_project()
            visible, hidden = ("窄版裸机", "宽版裸机") if grouped else ("限一季度", "限三季度")
            result = run.accept(dict(tool="record", items=[*CELLS, MATCH, READ]))
            self.assertTrue(result["ok"], result)
            read = result["result"][-1]
            detail = run.accept(dict(tool="inspect", record="w"))["result"]["w"]
            for reply in (read, detail):
                self.assertEqual(reply["basis"], visible)
                self.assertNotIn(hidden, str(reply))
                if grouped:
                    self.assertEqual({c["address"] for c in reply["checks"]}, {"F2", "G2"})
                else:
                    self.assertNotIn("checks", reply)
            self.assertNotIn(hidden, run.prompt())

    def test_exact_and_range_applicability_survive_event_expiry_in_the_same_project(self):
        actual = "BOX7 REF V101R010C01"
        rows = self.versioned(actual, first="A")
        del rows[0]["versionFloor"]
        rows[0]["when"]["平台"] = actual
        run = self.run_project()
        result = run.accept(dict(tool="record", items=[
            *CELLS, MATCH, READ,
            *[dict(item, id=item["id"]+"3", cell=item["cell"][:-1]+"3") for item in CELLS],
            dict(MATCH, id="p3", refs=["vendor3","model3","rev3"]),
            dict(READ, id="w3", refs=["p3"])]))
        self.assertTrue(result["ok"], result)
        run.memory.clear()
        records = run.context()["records"]
        for key, mode in (("w", "exact"), ("w3", "versionFloor")):
            direct = next(item for item in result["result"] if item["id"] == key)
            detail = run.accept(dict(tool="inspect", record=key))["result"][key]
            for view in (direct, detail, records[key]):
                self.assertEqual(view["catalogSelection"], mode)
                self.assertEqual(view["checks"], run.ledger.facts[key]["catalog"]["checks"])
                self.assertEqual("versionSeries" in view, mode == "versionFloor")
            self.assertNotIn("catalogSelection", run.ledger.facts[key]["catalog"])

    def test_unsupported_configuration_points_to_input_without_disclosing_other_options(self):
        self.configure(first="C")
        result = self.run_project().accept(next(transcript()))
        self.assertFalse(result["ok"])
        message = result["result"]["error"]
        for hint in ("T1!F2（模式）", "T1!G2（平台）", "移除此项 read", "incomplete:true"):
            self.assertIn(hint, message)
        for hidden in ("23.7", "28.5", "宽版裸机", "第 33 页"):
            self.assertNotIn(hidden, message)

    def test_configured_portable_jsonl(self):
        self.configure(first="B")
        self.test_portable_jsonl()

    def test_checkpoint_pins_catalog_and_rechecks_values_before_resuming(self):
        from kowiki.agent.checkpoint import session
        self.versioned()
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "checkpoint"
            run = self.run_project()
            with session(run, root, owner="test") as save:
                for msg in (next(transcript()), DRAFT):
                    self.assertTrue(run.accept(deepcopy(msg))["ok"])
                    save(run.steps[-1])
            restored = self.run_project()
            with session(restored, root, owner="test", resume=True):
                self.assertEqual(restored.ledger.facts, run.ledger.facts)
                self.assertEqual(restored.outputs, run.outputs)
                self.assertTrue(restored.accept(FINISH)["ok"])
                self.assertEqual(restored.finish()["run"]["catalog"], run.catalog.lock)

            original = deepcopy(self.data)
            others = [Run(self.spec, [self.site], "D02", pin=self.spec["digest"])]
            self.data["version"] = "3.3.0"
            others.append(self.run_project())
            self.data = deepcopy(original)
            self.data["entries"][1]["facts"][FIELD]["variants"][0]["edition"] = "changed"
            others.append(self.run_project())
            for other in others:
                with self.assertRaisesRegex(ValueError, "共享目录"):
                    with session(other, root, owner="test", resume=True):
                        self.fail()
                self.assertEqual(other.ledger.facts, {})

            self.data = original
            head = root / "state.json"
            saved = json.loads(head.read_text(encoding="utf-8"))
            saved["state"]["facts"]["w"]["value"] = 0
            saved["id"] = digest(definition.encode(saved["state"]).encode())
            head.write_text(json.dumps(saved), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "共享目录取值"):
                with session(self.run_project(), root, owner="test", resume=True):
                    self.fail()

    def test_checkpoint_preserves_missing_configurations_and_repair(self):
        from kowiki.agent.checkpoint import session
        self.versioned(first="C")
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "checkpoint"
            first = self.run_project()
            with session(first, root, owner="test") as save:
                self.assertFalse(first.accept(next(transcript()))["ok"])
                save(first.steps[-1])
            current = self.run_project()
            with session(current, root, owner="test", resume=True):
                self.assertEqual(current.prompt(), first.prompt())
                self.assertEqual(current.ledger.facts, {})
                self.assertEqual(current.context()["catalogGaps"]["unavailable"][0]["field"], FIELD)
                self.assertTrue(current.accept(dict(tool="record", items=[*CELLS, MATCH]))["ok"])

    def test_sealed_computation_modes_cannot_silently_ignore_a_shared_catalog(self):
        from kowiki.tests.test_bound_delivery import runner
        with self.assertRaisesRegex(ValueError, "共享目录"):
            self.run_project(tabular=True)
        with self.assertRaisesRegex(ValueError, "共享目录"):
            runner(catalog=self.data, catalog_pin=fingerprint(self.data))

    def test_unavailable_selectors_survive_retries_without_entering_the_ledger(self):
        self.configure(first="C", second="D")
        run = self.run_project()
        invalid = dict(READ, refs=["model"])
        self.assertFalse(run.accept(dict(tool="record", items=[*CELLS, MATCH, invalid]))["ok"])
        self.assertNotIn("catalogGaps", run.context())
        for row in (2, 3, 2):
            cells = [dict(item, cell=item["cell"][:-1] + str(row)) for item in CELLS]
            self.assertFalse(run.accept(dict(tool="record", items=[*cells, MATCH, READ]))["ok"])
            self.assertEqual(run.ledger.facts, {})
        self.assertTrue(run.accept(dict(tool="record", items=[*CELLS, MATCH]))["ok"])
        gaps = run.context()["catalogGaps"]
        self.assertEqual(gaps["unavailable"], [
            dict(table="T1", row=i, field=FIELD, required=True) for i in (2, 3)])
        self.assertIn("incomplete:true", gaps["next"])
        gaps["unavailable"][0]["row"] = 4
        self.assertEqual(run.context()["catalogGaps"]["unavailable"][0]["row"], 2)
        self.assertNotIn("宽版裸机", run.prompt())
        self.assertNotIn("catalogGaps", self.run_project().context())

    def versioned(self, actual="BOX7 REF V101R010C01", first="B"):
        rows = self.configure(first=first)
        self.data["format"] = "ko-catalog/3"
        minimum = "BOX7 REF V101R009C09"
        for row in rows:
            row["when"]["平台"] = minimum
            row["versionFloor"] = dict(column="平台", quote=minimum+" and later versions")
        self.site = self.site[0], self.site[1].replace(b",R3\n", (","+actual+"\n").encode())
        return rows

    def test_version_selection_receipt_and_reopen(self):
        keys = set()
        for actual in ("BOX7 REF V101R009C09", "BOX7 REF V101R009C10", "BOX7 REF V101R010C00"):
            self.versioned(actual)
            run = self.run_project()
            self.assertNotIn("and later versions", run.prompt())
            result = run.accept(next(transcript()))
            self.assertTrue(result["ok"], result)
            read = run.ledger.facts["w"]
            self.assertEqual(read["value"], 28.5)
            proof = read["catalog"]
            version, = [c for c in proof["checks"] if c["address"] == "G2"]
            self.assertEqual((version["value"], version["minimum"]), (actual, "BOX7 REF V101R009C09"))
            self.assertEqual(version["quote"], version["minimum"] + " and later versions")
            self.assertIn(version, result["result"][-2]["checks"])
            self.assertEqual(result["result"][-2]["versionSeries"], "BOX7 REF V101")
            view = run.accept(dict(tool="inspect", record="w"))["result"]["w"]
            self.assertIn(version, view["checks"])
            self.assertEqual(view["versionSeries"], "BOX7 REF V101")
            keys.add(proof["variant"])
        self.assertEqual(len(keys), 1)
        project = self.deliver(self.run_project())["project"]
        self.run_project(current=project, question="核查")
        evidence = project["records"]["w"]["catalog"]["checks"]
        next(c for c in evidence if "minimum" in c)["minimum"] = actual
        with self.assertRaisesRegex(ValueError, "取值"):
            self.run_project(current=project, question="核查")

    def test_series_change_malformed_older_and_wrong_configuration(self):
        for text in ("BOX7 REF V101R009C08", "BOX7 REF V101R008C99", "BOX7 REF V102R010C01",
                     "BOX8 REF V101R010C01", "BOX7 TEST V101R010C01", "BOX7 REF V101R010C01SP1",
                     "BOX7 REF V101R10C01", "BOX7 REF V101R010C９９", "V101R010C01"):
            self.versioned(text)
            run = self.run_project()
            self.assertFalse(run.accept(next(transcript()))["ok"], text)
            self.assertFalse(run.ledger.facts)
        self.versioned(first="C")
        self.assertFalse(self.run_project().accept(next(transcript()))["ok"])
        for extra in ({"minimum": "edited"}, {"versionFloor": {}}, {"allowLater": True}):
            self.versioned()
            run = self.run_project()
            self.assertFalse(run.accept(dict(tool="record", items=[*CELLS, MATCH, dict(READ, **extra)]))["ok"])
            self.assertFalse(run.ledger.facts)

    def test_version_ranges_cannot_overlap_or_bypass_validation(self):
        for reverse in (False, True):
            for remove in (False, True):
                choices = self.versioned()
                exact = choices[0]
                exact["when"] = {"模式":"B", "平台":"BOX7 REF V101R010C00"}
                if remove:
                    del exact["versionFloor"]
                else:
                    exact["versionFloor"]["quote"] = exact["when"]["平台"]+" and later versions"
                if reverse:
                    choices.reverse()
                with self.assertRaisesRegex(ValueError, "重叠"):
                    self.run_project()
                if remove:
                    exact["when"]["平台"] = "BOX7 REF V101R008C00"
                    self.assertEqual(self.deliver(self.run_project())["project"]["records"]["w"]["value"], 28.5)
        for patch in ({"quote":"无依据"}, {"column":"厂商"}, {"column":"模式"}, {"comparison":"guess"}):
            self.versioned()[0]["versionFloor"].update(patch)
            with self.assertRaises(ValueError):
                self.run_project()
        self.versioned()
        self.data["format"] = "ko-catalog/2"
        with self.assertRaisesRegex(ValueError, "新版目录"):
            self.run_project()

    def test_versioned_portable_jsonl(self):
        self.versioned()
        self.test_portable_jsonl()

    def test_portable_jsonl(self):
        with tempfile.TemporaryDirectory() as root:
            folder = Path(root)
            with ZipFile(BytesIO(package.portable(self.spec))) as z:
                z.extractall(folder / "runtime")
            path = folder / self.site[0]
            path.write_bytes(self.site[1])
            data = folder / "shared.json"
            data.write_text(json.dumps(self.data))
            requests = transcript()
            out = folder / "out"
            result = run_agent(folder / "runtime", pin=self.spec["digest"], scope="D02", inputs=[path],
                               catalog=data, catalog_pin=fingerprint(self.data), out=out,
                               call_model=lambda _: next(requests))
            self.assertTrue(result["ok"], result)
            run = json.loads((out / "run.json").read_text())
            self.assertEqual(run["catalogReceipts"], self.deliver(self.run_project())["run"]["catalogReceipts"])
