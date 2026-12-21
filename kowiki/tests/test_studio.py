"""End-to-end checks for the Studio boundary. All data is synthetic and temporary."""

from __future__ import annotations

import base64
import json
import os
import unittest
from copy import deepcopy
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZipFile

from openpyxl import load_workbook
from PIL import Image
from pptx import Presentation

from examples import power_cable
from examples.delivery import FIXTURE, run
from kowiki import delivery, learning, registry
from kowiki.decisions import Book
from kowiki.sources import Sources
from kowiki.studio import (
    assessment,
    assistant,
    deck,
    fidelity,
    files,
    model,
    projects,
    reports,
    rubric,
    server,
    service,
    station,
    visual,
)
from kowiki.studio.store import Actor, Conflict, Forbidden, Store, encode


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = Store(self.root / "work")
        self.pid = "demo"
        self.user = Actor("designer", "author", (self.pid,))
        self.expert = Actor("engineer", "expert", (self.pid,))
        self.reviewer = Actor("office", "reviewer", (self.pid,))
        self.reader = Actor("reader", "viewer", (self.pid,))

    def make(self, kind="station", demo=True):
        self.s = projects.new(self.db, self.pid, "合成测试", kind=kind, demo=demo)
        self.db.create(self.s)
        return self.s

    def change(self, kind, actor=None, **kwargs):
        result = service.modify(
            self.db, self.pid, {"rev": self.s["rev"], "kind": kind, **kwargs}, actor or self.user
        )
        self.s = self.db.get(self.pid)
        return result

    def upload(self, raw, name, role="input", actor=None):
        self.change("upload", actor, role=role, name=name, base64=base64.b64encode(raw).decode())
        return list(self.s["docs"])[-1]

    def score(self, **opts):
        return service.assess(self.db, self.s, {"rev": self.s["rev"], **opts}, self.reviewer)

    def invoke(self, op, actor=None, **options):
        return self.change("interview", actor or self.expert, op=op, **options)

    def serve(self, demo=False):
        http = server.Server(self.db, 0, demo=demo)
        t = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        self.addCleanup(http.server_close)
        self.addCleanup(t.join, 1)
        self.addCleanup(http.shutdown)
        return http


class TestProject(Workspace):
    def test_agent_definition_and_ontology_use_one_selection(self):
        s = self.make()
        before = deepcopy(s)
        view = service.state(self.db, s, self.user)
        context = assistant.context(s)
        self.assertEqual(view["agent"], context["agent"])
        self.assertEqual(view["graph"], context["ontology"])
        self.assertEqual(view["agent"]["questions"]["solution.cable"]["object"], station.CABLE)
        self.assertEqual(view["agent"]["goal"], s["name"])
        self.assertNotIn("questions", view["graph"])
        self.assertNotIn("guidance", view["graph"])
        self.assertEqual(
            [len(view["graph"][k]) for k in ("objects", "links", "functions", "actions")], [12, 16, 3, 3]
        )
        self.assertEqual(view["graph"]["objects"][station.CABLE]["role"], "decision")
        self.assertEqual(view["graph"]["selection"], view["selection"])
        self.assertEqual(s, before)

    def test_graph_scope_distinguishes_results_missing_data_and_violations(self):
        s = self.make()
        g, agent = model.definition_views(s)
        self.assertEqual(agent["questions"]["solution.cable"]["decision"], "电源线利旧")
        self.assertNotIn("decisions", g)
        facts = model.facts(s)
        self.assertEqual(facts["new"]["formula"], "max(6 − 4, 0) = 2 根")
        self.assertEqual(facts["meters"]["formula"], "2 × 38 = 76 米")
        self.assertTrue(facts["reuse"]["methods"])
        self.assertNotIn("methodRefs", facts["reuse"])
        self.assertNotIn("selectedAction", facts["reuse"])
        s["fields"]["verified"]["value"] = 6
        conflict = model.facts(s)
        self.assertTrue(conflict["reuse"]["conflict"])
        self.assertTrue(conflict["new"]["pending"])
        self.assertNotIn("formula", conflict["new"])
        self.assertNotIn("formula", conflict["meters"])
        s["fields"]["verified"]["value"] = None
        unknown = model.facts(s)
        self.assertTrue(unknown["reuse"]["pending"])
        self.assertNotIn("conflict", unknown["reuse"])
        s["fields"]["permission"]["value"] = "禁止"
        blocked = model.facts(s)
        self.assertEqual(blocked["reuse"]["parents"], ["permission"])
        self.assertEqual(blocked["reuse"]["value"], 0)
        self.assertEqual(model.definition_views(s), (g, agent))

    def test_interview_can_follow_a_proposal_without_retyping_its_object(self):
        s = self.make("generic", False)
        oid = "business.Delivery"
        s["questions"]["business.choice"] = {"object": oid, "question": "如何交付？"}
        s["records"]["answer1"] = {"object": oid, "kind": "fact", "question": "business.choice"}
        before = deepcopy(s["modules"])
        from kowiki.studio import interviews

        with self.assertRaisesRegex(ValueError, "决策事项"):
            interviews.start(self.db, s, {"object": oid}, self.expert)
        s["records"]["answer1"]["kind"] = "proposal"
        graph, agent = model.definition_views(s)
        self.assertEqual(agent["questions"]["business.choice"]["decision"], "如何交付？")
        self.assertNotIn("decision", s["questions"]["business.choice"])
        self.assertNotEqual(graph["objects"][oid].get("role"), "decision")
        interviews.start(self.db, s, {"object": oid}, self.expert)
        self.assertEqual(s["conversations"][0]["object"], oid)
        self.assertEqual(s["modules"], before)

    def test_only_verified_record_carries_method_and_choice_to_studio(self):
        sample = self.root / "records-demo"
        repo = power_cable.prepare(sample)
        row = registry.read_yaml((power_cable.EXAMPLE / "draft.yaml").read_text(encoding="utf-8"))
        row.update(status="confirmed", reviewed_by="reviewer")
        path = sample / "records" / "sample.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(registry.dump({"project": "sample", "records": [row]}), encoding="utf-8")
        book = Book(sample, repo, project="sample")
        question = {"object": "CableReuseAssessment", "question": "利旧多少？"}
        app = SimpleNamespace(
            module="solution",
            selection={"lock": "baseline"},
            delivery={"questions": {"cable": question}, "mappings": {}},
        )
        inputs = {e["source"]: e["source"] + "@" + e["version"] for e in row["evidence"]}
        sources = SimpleNamespace(project="sample", verify=lambda ref, runtime: ref)
        record = delivery._decision(book, app, sources, inputs, question, ("scenario", "T1"), row["id"])
        item = dict(record, question="cable", scope="scenario:T1", kind="record")
        s = model.empty("sample", "复核")
        projects._answer(s, "power", item, app, {"sections": {"方案": ["power"]}}, 1)
        f = model.facts(s)["answer1"]
        self.assertEqual(f["methodRefs"], ["solution.cable-reuse@1.0.0"])
        self.assertEqual(f["selectedAction"], "solution.estimate")
        self.assertNotIn("executed", f)
        sources.project = "other"
        with self.assertRaises(ValueError):
            delivery._decision(book, app, sources, inputs, question, ("scenario", "T1"), row["id"])

    def test_question_binding_uses_only_declared_references(self):
        self.assertEqual(model.question_object("stock", {"question": "Batch.total"}), "")
        mapped = {"query": {"property": "Batch.total"}}
        self.assertEqual(model.question_object("stock", mapped), "stock.Batch")
        self.assertEqual(model.question_object("stock", {"object": "shared.Batch"}), "shared.Batch")
        self.assertEqual(
            model.question_object("stock", {}, {"property": "shared.Batch.total"}), "shared.Batch"
        )

    def test_generic_upload_one_cell_and_revision(self):
        self.make("generic", False)
        ref = self.upload("编号,数量\nA1,12\n".encode(), "明细.csv")
        one = self.change("bind", key="units", ref=ref, location="data!B2", unit="件")
        self.assertEqual(str(one["fields"]["units"]["value"]), "12")
        self.assertEqual(one["fields"]["units"]["label"], "数量")
        out = self.change("generate")
        self.assertEqual(len(out["pages"]), 2)
        self.assertEqual(out["trace"]["result-1/answer"]["status"], "linked")
        self.assertEqual(out["trace"]["result-1/answer"]["path"], ["units"])
        second = self.upload("编号,数量\nA1,20\n".encode(), "明细.csv")
        self.assertTrue(second.endswith("@2"))
        self.assertEqual(self.s["fields"]["units"]["source"]["ref"], ref)
        changed = self.change("bind", key="units", ref=second, location="data!B2")
        self.assertEqual(changed["trace"]["result-1/answer"]["value"], "20 件")
        self.assertEqual(len(self.change("generate")["pages"]), 2)
        self.assertEqual(self.score()["delivery"]["state"], "incomplete")

    def test_import_candidate_and_live_delivery(self):
        folder = self.root / "sample"
        learning.init(folder, "sample", "复核物品", "stock")
        src = Sources(folder)
        src.add(FIXTURE / "before.csv", "scan@1", "input")
        src.add(FIXTURE / "history.txt", "report@1", "history")
        learning.check(folder, source=FIXTURE / "draft.yaml", freeze="first")
        src.add(FIXTURE / "after.csv", "scan@2", "input")
        s = projects.ingest(
            self.db, self.pid, "库存核对", folder, candidate="first", case=FIXTURE / "case.yaml"
        )
        self.db.create(s)
        a = service.state(self.db, s, self.user)
        b = service.state(self.db, s, self.reviewer)
        self.assertEqual(a["agent"]["goal"], "复核物品")
        self.assertEqual(a["agent"]["questions"]["stock.counted"]["query"]["property"], "Batch.total")
        self.assertEqual(a["agent"]["questions"]["stock.counted"]["object"], "stock.Batch")
        self.assertNotIn("questions", a["graph"])
        self.assertNotIn("当时的 A 批次", encode(a["agent"]))
        self.assertEqual(a["facts"]["answer1"]["evidence"][0]["ref"], "scan@2")
        self.assertNotIn("report@1", a["docs"])
        self.assertNotIn("scan@1", a["docs"])
        self.assertNotIn("knowledge", a)
        self.assertIn("knowledge-1", b["knowledge"]["index"]["report@1"])
        self.assertIn("knowledge-1", b["knowledge"]["index"]["scan@1"])
        self.assertEqual(len(b["knowledge"]["entries"]["knowledge-1"]["counterevidence"]), 2)
        self.assertNotIn("当时的 A 批次", encode(assistant.context(s)))
        cases = [
            {
                "kind": "mapping_case",
                "question": "stock.counted",
                "label": "跨批次去重",
                "unit": "件",
                "expected": 1,
                "input": {
                    "rows": [
                        ["批次", "编号", "状态"],
                        ["A", "01", "已确认"],
                        ["B", "02", "已确认"],
                        ["A", "01", "已确认"],
                    ],
                    "sheet": "data",
                    "input": "scan",
                    "scope": "A",
                },
            },
            {
                "kind": "record_case",
                "label": "不可用文本代替数值",
                "object": "stock.Batch",
                "input": {"total": "12"},
                "expected": False,
            },
        ]
        checked = rubric.run_probes(s, rubric.parse_probes(encode(cases)))
        self.assertTrue(all(v["pass"] for v in checked), checked)

    def test_imported_nullable_unit_in_exports_and_chat(self):
        s = self.make("generic", False)
        s["records"]["answer1"] = {
            "label": "本期结论",
            "kind": "proposal",
            "parents": [],
            "scope": "batch",
            "value": "待评估",
            "unit": None,
            "logic": "按同批次核对。",
            "verified": False,
            "pending": True,
            "evidence": [],
        }
        s["pages"] = projects.generic(s)
        with ZipFile(BytesIO(deck.package(s))) as z:
            self.assertIn("待评估", z.read("lineage.html").decode())
        self.assertIn("待评估", assistant.explanation(s, "answer1"))
        self.assertIsNone(s["records"]["answer1"]["unit"])

    def test_import_released_version(self):
        run(self.root)
        # The fixture creates an empty consumer with an immutable version selection.
        folder = self.root / "consumer"
        repo = next(p.parent for p in self.root.glob("*/modules"))
        s = projects.ingest(self.db, self.pid, "批次报告", folder, registry_path=repo, lock="selected")
        self.assertIn("stock.Batch", model.catalog(s).objects)
        self.assertIn("answer1", s["fields"])
        self.assertEqual(model.resolve(s)["trace"]["result-1/answer"]["status"], "pending")

    def test_missing_copy_matches_deck_and_chat(self):
        s = self.make(demo=False)
        data = model.resolve(s)
        narration = assistant.local(s, "解释本页", "materials")[0]
        self.assertIn("暂不估算总长", narration)
        self.assertNotIn("待核 米", narration)
        self.assertNotIn("待核 根", narration)
        self.assertIn("new", data["trace"]["power/head"]["direct"])
        self.assertIn("待核", data["trace"]["power/head"]["value"])
        self.assertEqual(data["trace"]["power/head"]["status"], "pending")
        manual = self.change("deck", op="edit", page="power", item="head", props={"text": "待现场确认"})
        self.assertEqual(manual["trace"]["power/head"]["value"], "待现场确认")

    def test_site_unknown_and_branch_scope(self):
        s = self.make(demo=False)
        self.assertFalse(s["docs"])
        self.assertIsNone(model.facts(s)["new"]["value"])
        self.change(
            "fields",
            values={
                "site": "A",
                "demand": "8",
                "existing": "6",
                "verified": "5",
                "reserve": "1",
                "permission": "允许",
            },
        )
        self.assertEqual(model.facts(self.s)["new"]["value"], 4)
        self.change("fields", values={"verified": "99"})
        self.assertIsNone(model.facts(self.s)["new"]["value"])
        self.change("fields", values={"permission": "禁止", "verified": None})
        self.assertEqual(model.facts(self.s)["new"]["value"], 8)
        self.assertEqual(model.facts(self.s)["reuse"]["parents"], ["permission"])
        self.change("fields", values={"permission": "待核"})
        self.assertIsNone(model.facts(self.s)["new"]["value"])
        for bad in [1.3, -2, True, {"value": 4}]:
            with self.assertRaises(ValueError):
                self.change("fields", values={"verified": bad})

    def test_row_bind_scope_all_or_none(self):
        self.make()
        ref = self.upload("站点代号,目标 RRU A,目标 RRU B\nOTHER,5,7\nYL-071,3,5\n".encode(), "其他站.csv")
        first = service.suggestions(self.db, self.s, ref, "data", 2)
        self.assertEqual(len(first), 3)
        with self.assertRaisesRegex(ValueError, "站点"):
            self.change("bulk", entries=first)
        self.assertEqual(self.s, self.db.get(self.pid))
        same = service.suggestions(self.db, self.s, ref, "data", 3)
        result = self.change("bulk", entries=same)
        self.assertEqual(result["facts"]["total"]["value"], 8)
        self.assertEqual(result["facts"]["b"]["source"]["location"], "data!C3")
        view = files.preview(self.db, self.s, ref, "data", query="YL-071")
        self.assertEqual(view["rows"][0]["row"], 3)

    def test_revision_conflict_history_and_content_restore(self):
        self.make()
        self.change("fields", values={"reserve": 1})
        with self.assertRaises(Conflict):
            service.modify(
                self.db, self.pid, {"kind": "fields", "rev": 1, "values": {"reserve": 0}}, self.user
            )
        self.assertEqual(self.db.get(self.pid)["fields"]["reserve"]["value"], 1)
        snap = self.change("restore", revision=1)
        self.assertEqual(snap["rev"], 3)
        self.assertEqual(snap["facts"]["reserve"]["value"], 0)
        self.assertEqual([x["rev"] for x in snap["history"]], [3, 2, 1])

    def test_reference_material_never_binds_gold(self):
        self.make(demo=False)
        history = self.upload(b"private answer\n", "prior.md", "history", self.expert)
        gold = self.upload(deck.powerpoint(self.s), "gold.pptx", "gold", self.reviewer)
        for ref, loc in [(gold, "slide:1"), (history, "line:1")]:
            with self.assertRaises(ValueError):
                self.change("bind", key="site", ref=ref, location=loc)
            with self.assertRaises(Forbidden):
                service.download(self.db, self.s, self.user, {"what": "document", "ref": ref})
        with self.assertRaisesRegex(ValueError, "对照"):
            self.change(
                "knowledge",
                self.expert,
                ref=gold,
                location="slide:1",
                title="禁用",
                answer="拒绝",
                basis="observed",
            )
        self.change(
            "knowledge",
            self.expert,
            ref=history,
            location="line:1",
            title="观察",
            answer="private answer",
            basis="hypothesis",
        )
        self.assertNotIn("private answer", encode(assistant.context(self.s)))
        self.assertNotIn("gold.pptx", encode(service.state(self.db, self.s, self.user)))
        with self.assertRaises(Forbidden):
            self.upload(b"[]", "checks.json", "probes", self.user)


class TestDelivery(Workspace):
    def test_native_export_has_lineage_for_every_shape(self):
        s = self.make()
        raw = deck.powerpoint(s)
        self.assertEqual(raw, deck.powerpoint(s))
        result = model.resolve(s)
        prs = Presentation(BytesIO(raw))
        self.assertEqual(len(prs.slides), 8)
        names = [v.name for slide in prs.slides for v in slide.shapes]
        self.assertEqual({v[3:] for v in names}, set(result["trace"]))
        self.assertEqual(len(names), len(set(names)))
        self.assertIn("power/new", prs.slides[3].notes_slide.notes_text_frame.text)
        with ZipFile(BytesIO(deck.package(s))) as z:
            self.assertEqual(z.read("delivery.pptx"), raw)
            trace = json.loads(z.read("lineage.json"))
            self.assertEqual(len(trace["elements"]), len(names))
            self.assertEqual(set(trace["sources"]), {"plan@1", "survey@1", "design@1"})
            self.assertIn("materials/meters", z.read("evidence.csv").decode("utf-8"))
        self.assertEqual(result["trace"]["materials/meters"]["path"][-1], "meters")
        self.assertEqual(len(result["trace"]["wiring/alarm-out"]["endpoints"]), 2)

    def test_connector_tracks_movement_and_endpoint_removal(self):
        self.make()

        def edit(operation, **kw):
            return self.change("deck", op=operation, page="wiring", **kw)

        before = model.resolve(self.s)["pages"][5]
        changed = edit("edit", item="bbu", props={"x": 28, "y": 395})
        wire = lambda pg: next(i for i in pg["items"] if i["id"] == "fiber-route")
        self.assertNotEqual(wire(before)["points"], wire(changed["pages"][5])["points"])
        edit("add", shape="ellipse", props={"text": "节点 {{a}}", "label": "手画节点", "w": 118})
        node = self.s["pages"][5]["items"][-1]["id"]
        edit("connect", start="bbu", end=node, label="补充连接")
        self.assertEqual(
            fidelity.extract(deck.powerpoint(self.s))[5]["items"][-1]["ends"],
            ["wiring/bbu", "wiring/" + node],
        )
        edit("remove", item=node)
        self.assertFalse(any(x.get("end") == node for x in self.s["pages"][5]["items"]))
        with self.assertRaises(ValueError):
            edit("edit", item="bbu", props={"x": 999999})
        with self.assertRaises(ValueError):
            edit("edit", item="bbu", props={"text": "{{unknown}}"})

    def test_edit_lineage_saved_and_reset_has_history(self):
        self.make()
        view = self.change("deck", op="edit", page="power", item="new", props={"text": "2 根"})
        changed = view["trace"]["power/new"]
        self.assertEqual(changed["status"], "edited")
        self.assertEqual(changed["origin"]["priorKeys"], ["new"])
        self.assertEqual(self.change("generate")["trace"]["power/new"]["status"], "edited")
        self.assertEqual(self.change("generate", reset=True)["trace"]["power/new"]["status"], "linked")
        self.assertIn("{{new}}", self.db.get(self.pid, 1)["pages"][3]["items"][-3]["text"])

    def test_chat_proposal_changes_all_views_only_after_consent(self):
        self.make()
        draft = self.change("chat", text="预留一根备用，会怎样？", page="site")
        self.assertEqual(draft["facts"]["new"]["value"], 2)
        turn = draft["messages"][-1]["id"]
        changed = self.change("accept", turn=turn)
        self.assertEqual(changed["facts"]["meters"]["value"], 114)
        self.assertEqual(changed["trace"]["materials/meters"]["value"], "114 米")
        self.assertEqual(changed["trace"]["scope/power"]["value"], "新增 3 根")
        self.assertEqual(changed["trace"]["wiring/dc"]["status"], "edited")
        self.assertEqual(changed["facts"]["reserve"]["source"]["replaced"]["location"], "客户规划!F2")
        self.assertIn("114 米", fidelity.extract(deck.powerpoint(self.s))[6]["items"][1]["text"])
        with self.assertRaisesRegex(ValueError, "失效"):
            self.change("accept", turn=turn)

    def test_mock_model_receives_no_holdout_and_cannot_publish(self):
        self.make()
        requests = []

        class Completion(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                request = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                requests.append(request)
                proposal = (
                    {"kind": "edit", "item": "count", "page": "site", "text": "新增 {{new}} 根"}
                    if len(requests) == 1
                    else {"kind": "approve", "id": "try"}
                )
                reply = encode(
                    {
                        "choices": [
                            {"message": {"content": encode({"text": "建议预览", "proposal": proposal})}}
                        ]
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

        http = ThreadingHTTPServer(("127.0.0.1", 0), Completion)
        t = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        self.addCleanup(http.server_close)
        self.addCleanup(t.join, 1)
        self.addCleanup(http.shutdown)
        with patch.dict(
            os.environ, KOWIKI_MODEL="mock", KOWIKI_MODEL_URL=f"http://127.0.0.1:{http.server_port}/v1/chat"
        ):
            out = self.change("chat", page="site", model=True, text="提议改写")
            self.assertEqual(out["messages"][-1]["model"], "mock")
            request = json.loads(requests[0]["messages"][1]["content"])
            self.assertFalse(
                {"docs", "checks", "conversations", "findings", "knowledge"}.intersection(
                    request["project"]
                )
            )
            self.assertNotIn("历史方案评审纪要", encode(request))
            with self.assertRaisesRegex(ValueError, "提案"):
                self.change("chat", model=True, page="site", text="非法操作")
            self.assertEqual(len(self.db.get(self.pid)["messages"]), 2)


class TestAssessment(Workspace):
    def test_reference_perfect_but_business_critical_fails(self):
        s = self.make()
        report = self.score()
        d = report["delivery"]
        self.assertGreater(d["score"], 85)
        self.assertEqual(d["factors"]["fidelity"], 100)
        self.assertEqual(d["factors"]["elements"], 90)
        self.assertEqual(d["state"], "blocked")
        self.assertEqual(d["blockers"], ["接地检测闭环"])
        self.assertEqual(report["diagnosis"][0]["group"], "input")
        self.assertTrue(d["regression"])
        self.assertEqual(report["ontology"]["state"], "pass")
        self.assertEqual(report["ontology"]["total"], 16)
        self.assertEqual(self.db.report(self.pid, report["id"]), report)
        self.assertEqual(self.db.get(self.pid)["rev"], s["rev"])
        self.assertIn("关键项阻断", reports.readable(report).decode())
        self.assertIn("接地检测闭环", reports.readable(report).decode())

    def test_score_restoration_requires_real_evidence(self):
        self.make()
        out = self.change("fields", values={"ground": "通过"})
        self.assertEqual(out["trace"]["review/ground"]["status"], "edited")
        r = self.score()
        self.assertLess(r["delivery"]["evidence"]["score"], 100)
        self.assertEqual(r["delivery"]["state"], "blocked")
        ref = self.upload("站点代号,接地复核\nYL-071,通过".encode(), "复测.csv")
        self.change("bind", ref=ref, key="ground", location="data!B2")
        r2 = self.score()
        self.assertEqual(r2["delivery"]["state"], "pass")
        self.assertEqual(r2["delivery"]["evidence"]["score"], 100)
        self.assertEqual(r["basis"], r2["basis"])
        self.assertEqual(len(self.db.reports(self.pid)), 2)
        self.assertEqual(r["rev"], 2)

    def test_missing_page_and_order_one_to_one(self):
        self.make()
        self.change("deck", op="movePage", page="power", index=1)
        content = self.score(alignment="content")
        fixed = self.score(alignment="index")
        self.assertGreater(
            content["delivery"]["factors"]["fidelity"], fixed["delivery"]["factors"]["fidelity"]
        )
        self.assertNotEqual(content["basis"], fixed["basis"])
        self.assertEqual(content["delivery"]["pages"][3]["actual"]["number"], 2)
        self.change("deck", op="removePage", page="power")
        r = self.score()
        self.assertIn("存在缺失的参考页", r["delivery"]["blockers"])
        self.assertIsNone(r["delivery"]["pages"][3]["actual"])
        self.assertEqual(r["delivery"]["pages"][3]["score"], 0)
        self.assertIn("缺少目标页", [row["why"] for row in r["delivery"]["elements"]["rows"]])
        self.assertEqual(sum(1 for p in r["delivery"]["pages"] if p["actual"]), 7)

    def test_alignment_does_not_force_unrelated_pages_together(self):
        def page(name, txt):
            p = deck.page(name, txt)
            deck.add(p, "head", "标题", txt, 30, 30, 400, 100)
            s = model.empty("sample", "回放")
            s["pages"] = [p]
            return fidelity.extract(deck.powerpoint(s))[0]

        left = page("contract", "本期采购范围")
        right = page("antenna", "天线原有数量")
        rows = fidelity.compare([left], [right])
        self.assertEqual([r["match"] for r in rows], ["unmatched", "extra"])
        self.assertTrue(all(r["score"] == 0 for r in rows))
        self.assertEqual(fidelity.compare([left], [right], "index")[0]["match"], "index")
        self.assertEqual(
            fidelity.compare([left], [page("contract", "全部内容被改写")])[0]["match"], "anchor"
        )

    def test_external_pptx_read_back_not_self_report(self):
        self.make()
        deck_copy = Presentation(BytesIO(deck.powerpoint(self.s)))
        el = next(x for x in deck_copy.slides[3].shapes if x.name == "kw:power/new")
        el.text = "19 根"
        buf = BytesIO()
        deck_copy.save(buf)
        ref = self.upload(buf.getvalue(), "外部改稿.pptx", "submission", self.reviewer)
        r = self.score(submission=ref)
        d = r["delivery"]
        self.assertFalse(d["trusted"])
        self.assertIsNone(d["factors"]["evidence"])
        self.assertEqual(d["coverage"], 90)
        self.assertIn("新增数量", d["blockers"])
        self.assertIn("跨页一致", d["blockers"])
        self.assertEqual(d["elements"]["rows"][1]["actual"], "19 根")
        self.assertEqual(r["diagnosis"][0]["group"], "unknown")
        self.assertLess(d["pages"][3]["score"], 100)

    def test_element_table_validates_absence_units_and_duplicate_keys(self):
        rows = rubric.example_rows()
        raw = rubric.workbook(rows)
        data = load_workbook(BytesIO(raw), read_only=True)
        self.assertEqual(data["要素表"]["E2"].value, "4")
        data.close()
        self.assertEqual(rubric.parse_rows(files._tables("sheet", ".xlsx", raw)), rows)
        for grid in [
            [["要素名称", "页码", "要素代号", "判定方式", "权重"], ["P", 1, "x", "存在", 0]],
            [["要素名称", "页码", "要素代号", "判定方式", "权重"], ["P", 1, "x", "未知", 2]],
            [["要素名称", "页码", "页码", "判定方式"], ["P", 1, 2, "包含"]],
        ]:
            with self.assertRaises(ValueError):
                rubric.parse_rows({"tables": {"要素表": grid}})
        rule = rows[1]
        page = {"id": "power", "number": 4, "items": [{"name": "x", "id": "power/new", "text": "2 台"}]}
        self.assertFalse(rubric.test_elements([rule], [page], {})[0]["pass"])
        page["items"][0]["text"] = "2 根"
        self.assertTrue(rubric.test_elements([rule], [page], {})[0]["pass"])
        page["items"] *= 2
        self.assertIn("不唯一", rubric.test_elements([rule], [page], {})[0]["why"])

    def test_scene_groups_pin_before_scoring_and_never_collect_scattered_answers(self):
        self.make()
        _, data = service.download(self.db, self.s, self.reviewer, {"what": "scenes"})
        rules = rubric.parse_rows(files._tables("scenes", ".xlsx", data))
        self.assertEqual(rules, rubric.example_scenes(judge=True))
        self.upload(data, "同页组.xlsx", "rubric", self.reviewer)
        report = self.score()
        result = report["delivery"]["elements"]
        self.assertEqual(result["scenes"][0]["candidates"], [4])
        self.assertIsNone(result["score"])
        self.assertEqual(result["range"], [83.33, 100])
        self.assertEqual(result["awaiting"], 1)
        self.assertEqual(report["delivery"]["state"], "incomplete")
        self.assertIn("供电方案", reports.readable(report).decode())
        rules = rubric.example_scenes()
        pages = deepcopy(fidelity.extract(deck.powerpoint(self.s)))
        page = pages[3]
        sentence = next(it for it in page["items"] if "需求减去计入利旧量" in it["text"])
        page["items"].remove(sentence)
        pages[4]["items"].append(sentence)
        results = rubric.test_elements(rules, pages, {})
        self.assertFalse(results[-1]["pass"])
        self.assertIn("P5", results[-1]["why"])
        self.assertEqual(results[-1]["pageNumber"], 4)
        # Adding a more flattering page cannot silently change the scenario identity.
        pages.append({**deepcopy(page), "number": 9, "id": "copy"})
        pages[-1]["items"].append(sentence)
        bad = rubric.test_elements(rules, pages, {})
        self.assertFalse(any(t["pass"] for t in bad))
        self.assertIn("不唯一", bad[-1]["why"])
        self.assertIsNone(bad[-1]["pageNumber"])
        page["items"] = [it for it in page["items"] if "客户许可" not in it["text"]]
        fixed = rubric.test_elements(rules, pages, {})
        self.assertEqual(fixed[-1]["pageNumber"], 9)
        self.assertTrue(all(t["pass"] for t in fixed))
        missing = rubric.test_elements(rules, pages[:-1], {})
        self.assertFalse(any(t["pass"] for t in missing))

    def test_subjective_review_is_immutable_scoped_and_never_overrides_automatic_items(self):
        self.make()
        self.upload(
            rubric.workbook(rubric.example_scenes(judge=True)), "同页组.xlsx", "rubric", self.reviewer
        )
        pending = self.score()
        self.assertIn("待判读", reports.readable(pending).decode())
        pos = pending["delivery"]["elements"]["rows"][-1]["row"]
        request = {"report": pending["id"], "row": pos, "reason": "仅说明部分条件 <核>", "percent": 50}
        for change in ({"row": 2}, {"percent": 91}, {"percent": False}, {"reason": " "}):
            with self.assertRaises(ValueError):
                self.score(adjudicate={**request, **change})
        with self.assertRaises(Forbidden):
            service.assess(self.db, self.s, {"rev": self.s["rev"], "adjudicate": request}, self.expert)
        half = self.score(adjudicate=request, threshold=1, alignment="index")
        self.assertEqual(half["delivery"]["elements"]["score"], 91.67)
        self.assertEqual(half["reviewParent"], pending["id"])
        self.assertEqual(half["basis"], pending["basis"])
        self.assertEqual(half["delivery"]["state"], "blocked")
        self.assertEqual(half["diagnosis"][0]["group"], "review")
        self.assertIn("&lt;核&gt;", reports.readable(half).decode())
        self.assertEqual(half["delivery"]["elements"]["rows"][-1]["review"]["actor"], self.reviewer.name)
        with self.assertRaises(Conflict):
            self.score(adjudicate=request)
        complete = self.score(
            adjudicate={**request, "report": half["id"], "percent": 100, "reason": "核对四项均已说明"}
        )
        self.assertEqual(complete["delivery"]["elements"]["score"], 100)
        self.assertEqual(complete["delivery"]["state"], "pass")
        self.assertEqual(self.db.report(self.pid, pending["id"]), pending)
        self.assertEqual(self.score()["delivery"]["elements"]["awaiting"], 1)
        self.change("fields", values={"reserve": "1"})
        with self.assertRaises(ValueError):
            self.score(adjudicate={**request, "report": complete["id"]})

    def test_review_needs_unique_existing_target(self):
        self.make()
        rules = rubric.example_scenes(judge=True)
        rules[-1]["element"] = "missing"
        self.upload(rubric.workbook(rules), "test.xlsx", "rubric", self.reviewer)
        rep = self.score()
        row = rep["delivery"]["elements"]["rows"][-1]
        self.assertFalse(row["pass"])
        self.assertEqual(rep["delivery"]["elements"]["awaiting"], 0)
        with self.assertRaises(ValueError):
            self.score(
                adjudicate={"report": rep["id"], "row": row["row"], "reason": "申请修改", "percent": 100}
            )

    def test_separate_text_shapes_do_not_fabricate_one_number(self):
        rows = rubric.parse_rows({"tables": {"要素表": [rubric.COLUMNS, [1, "总量", "", "包含", "12 根"]]}})
        page = {
            "number": 1,
            "id": "a",
            "items": [{"id": str(i), "name": str(i), "text": v} for i, v in enumerate(["1", "2 根"])],
        }
        self.assertFalse(rubric.test_elements(rows, [page], {})[0]["pass"])
        page["items"][0]["text"] = "12 根"
        self.assertTrue(rubric.test_elements(rows, [page], {})[0]["pass"])
        for row in [
            ["*", "范围", "", "包含", "X"],
            ["*", "范围", "", "包含", "X", "", "", 1, "否", "", "", "场景"],
            ["1", "范围", "", "定位", "X"],
        ]:
            with self.assertRaises(ValueError):
                rubric.parse_rows({"tables": {"要素表": [rubric.COLUMNS, row]}})

    def test_native_title_avoids_footer_by_xml_order(self):
        from pptx.util import Inches

        p = Presentation()
        page = p.slides.add_slide(p.slide_layouts[6])
        page.shapes.add_textbox(Inches(1), Inches(7), Inches(2), Inches(0.2)).text = "示例文件"
        page.shapes.add_textbox(Inches(1), Inches(0.2), Inches(8), Inches(0.5)).text = "室外设备改造"
        b = BytesIO()
        p.save(b)
        self.assertEqual(fidelity.extract(b.getvalue())[0]["title"], "室外设备改造")

    def test_ontology_probes_do_not_borrow_live_inputs_and_detect_breaks(self):
        s = self.make()
        cases = rubric.example_probes()
        bad = deepcopy(cases[-1])
        bad["input"].pop("spare")
        result = rubric.run_probes(s, [bad])[0]
        self.assertFalse(result["pass"])
        self.assertIn("缺少输入", result["why"])
        # Remove an output edge on a copy while keeping claims and all counts.
        mutated = deepcopy(s)
        mod = mutated["modules"]["solution"]
        mod["links"] = [
            e for e in mod["links"] if e["to"] != "MaterialEstimate" or e["from"] != "CableReuseAssessment"
        ]
        checked = assessment.ontology_report(mutated, cases, 85)
        self.assertFalse(checked["rows"][1]["pass"])
        self.assertLess(checked["score"], 100)
        self.assertAlmostEqual(
            checked["score"], 100 - sum(v["deduction"] for v in checked["rows"]), places=1
        )
        self.assertEqual(assessment.ontology_report(s, cases[:1], 85)["state"], "incomplete")
        wrong = deepcopy(cases)
        wrong[-1]["expected"] = "原机柜"
        r = assessment.ontology_report(s, wrong, 85)
        self.assertEqual(r["state"], "blocked")
        self.assertGreater(r["score"], 85)
        self.assertEqual(model.facts(s)["alarm"]["value"], "新机柜")

    def test_visual_score_and_immutable_cache(self):
        self.make("generic", False)
        raw = deck.powerpoint(self.s)

        def pages(col, folder):
            path = self.root / folder
            path.mkdir()
            im = Image.new("RGB", (320, 180), "white")
            im.paste(col, (38, 16, 150, 44))
            im.save(path / "slide1.png")
            return path

        folder = pages("#101010", "screens")
        registered = visual.attach(self.db, self.pid, raw, folder)
        self.assertEqual(visual.read(self.db, self.pid, registered["digest"]), registered)
        with self.assertRaises(ValueError):
            visual.attach(self.db, self.pid, raw, pages("#ff0000", "changed"))
        a = (folder / "slide1.png").read_bytes()
        b = (self.root / "changed" / "slide1.png").read_bytes()
        self.assertEqual(visual.similarity(a, a)["score"], 100)
        self.assertLess(visual.similarity(a, b)["score"], 100)
        # The filename and XML digest differ once a new revision is stored.
        self.upload(raw, "original.pptx", "gold", self.reviewer)
        new = deck.powerpoint(self.s)
        visual.attach(self.db, self.pid, new, self.root / "changed")
        r = self.score()
        self.assertTrue(r["delivery"]["rendering"]["combined"])
        self.assertLess(r["delivery"]["pages"][0]["score"], 100)
        img = visual.image(self.db, self.pid, r, 0, "diff")
        self.assertEqual(Image.open(BytesIO(img)).size, (320, 180))

    def test_empty_assessment_never_passes(self):
        self.make("generic", False)
        rep = self.score()
        for side in ["ontology", "delivery"]:
            self.assertEqual(rep[side]["state"], "incomplete")
            self.assertIsNone(rep[side]["score"])
        with self.assertRaises(Forbidden):
            service.assess(self.db, self.s, {"rev": self.s["rev"]}, self.user)


class TestInterviews(Workspace):
    def draft(self):
        doc = self.upload("只有满足适用条件才能给出结论。".encode(), "history.txt", "history", self.expert)
        started = self.invoke("start", object=station.CABLE, ref=doc, location="line:1", title="例外范围")
        thread = started["conversations"][0]
        self.assertEqual(
            thread["prompts"]["D"]["text"], started["agent"]["questions"]["solution.cable"]["question"]
        )
        self.assertIn("Agent 定义", thread["prompts"]["D"]["source"])
        self.assertEqual(thread["prompts"]["R"]["basis"], "doc")
        return thread["id"]

    def confirm(self, key):
        answers = {
            "D": "哪些情况应补线？",
            "O": "从当前规划获取业务需求和许可。",
            "R": "仅在范围相同且许可充分时计入。",
            "A": "缺少信息则保留待核，告知影响。",
        }
        for k, text in answers.items():
            self.invoke(
                "answer",
                id=key,
                step=k,
                answer=text,
                verdict="fixed" if k == "R" else "added",
                note="限定范围，避免推断",
            )
        with self.assertRaisesRegex(ValueError, "逐条"):
            self.invoke("submit", id=key, confirmed={"D": "不一致"}, accept="复核范围")
        self.invoke("submit", id=key, confirmed=answers, accept="复核数量和适用范围")
        row = self.s["conversations"][0]
        self.assertEqual(row["verdicts"]["R"]["category"], "conflict")
        return row

    def test_real_registry_separate_review_adopt_and_restore(self):
        self.make(demo=False)
        key = self.draft()
        other = Actor("outside", "expert", (self.pid,))
        before = service.state(self.db, self.s, other)
        self.assertFalse(before["conversations"])
        self.assertNotIn(key, before["knowledge"]["entries"])
        self.assertNotIn(key, encode(assistant.context(self.s)))
        with self.assertRaises(Forbidden):
            self.invoke("answer", other, id=key, step="D", answer="不应写入")
        row = self.confirm(key)
        with self.assertRaises(Forbidden):
            self.invoke(
                "approve",
                Actor(self.expert.name, "reviewer", (self.pid,)),
                id=key,
                digest=row["digest"],
                checked=True,
                comment="自审",
            )
        with self.assertRaisesRegex(ValueError, "已阅"):
            self.invoke("approve", self.reviewer, id=key, digest="stale", checked=True, comment="不一致")
        with self.assertRaisesRegex(ValueError, "脱敏"):
            self.invoke("approve", self.reviewer, id=key, digest=row["digest"], comment="未勾选")
        self.invoke("return", self.reviewer, id=key, digest=row["digest"], comment="补充来源")
        self.assertEqual(self.s["conversations"][0]["status"], "returned")
        self.invoke("answer", id=key, step="A", answer="请回查输入。")
        self.assertNotIn("digest", self.s["conversations"][0])
        answers = self.s["conversations"][0]["answers"]
        self.invoke("submit", id=key, confirmed=answers, accept="说明范围")
        updated = self.s["conversations"][0]
        self.assertNotEqual(row["digest"], updated["digest"])
        self.invoke(
            "approve",
            self.reviewer,
            id=key,
            digest=updated["digest"],
            checked=True,
            comment="合成用例审核",
            version="1.0.1",
        )
        c = self.s["conversations"][0]
        self.assertEqual(c["status"], "approved")
        self.assertNotIn(c["release"], self.s["methods"])
        self.assertNotIn(key, encode(assistant.context(self.s)))
        name, content = service.download(self.db, self.s, self.reviewer, {"what": "method", "id": key})
        self.assertTrue(name.endswith(".md"))
        self.assertIn("请回查输入。", content.decode())
        active = self.invoke("activate", self.reviewer, id=key)
        self.assertEqual(active["graph"]["methods"][c["release"]]["version"], "1.0.1")
        self.assertIn(key, encode(assistant.context(self.s)))
        self.assertNotIn("补充来源", encode(assistant.context(self.s)))
        out = self.change("generate")
        self.assertEqual(len(out["pages"]), 9)
        self.assertIn("请回查输入。", out["pages"][-1]["items"][3]["value"])
        self.assertEqual(len(self.change("generate")["pages"]), 9)
        with self.assertRaises(ValueError):
            self.invoke("activate", self.reviewer, id=key)
        self.change("restore", revision=1)
        self.assertIn(c["release"], self.s["methods"])

    def test_demo_approvals_isolated(self):
        self.make()
        key = self.draft()
        row = self.confirm(key)
        self.invoke("approve", self.reviewer, id=key, digest=row["digest"], checked=True, comment="测试")
        self.invoke("activate", self.reviewer, id=key)
        self.assertFalse((self.db.folder(self.pid) / "registry").exists())
        _, raw = service.download(self.db, self.s, self.reviewer, {"what": "interview", "id": key})
        c = json.loads(raw)
        self.assertTrue(c["simulation_only"] and c["card"]["simulation_only"])
        self.assertNotIn("proposal", c)
        with self.assertRaises(ValueError):
            service.download(self.db, self.s, self.reviewer, {"what": "method", "id": key})


class TestServer(Workspace):
    def request(self, path, method="GET", payload=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.http.server_port, timeout=12)
        head = {"X-Ko-Studio": "1", "Content-Type": "application/json", **(headers or {})}
        c.request(method, path, encode(payload) if payload is not None else None, head)
        resp = c.getresponse()
        raw = resp.read()
        c.close()
        return resp.status, raw

    def test_project_acl_login_rotation_and_browser_boundary(self):
        self.make("generic", False)
        self.http = self.serve()
        token = self.db.grant("member", "author", [self.pid])
        hdr = {"Authorization": "Bearer " + token}
        self.assertEqual(self.request("/")[0], 200)
        self.assertEqual(self.request("/api/info")[0], 403)
        self.assertEqual(self.request("/api/info", headers=hdr)[0], 200)
        self.assertEqual(self.request("/api/demo/state", headers=hdr)[0], 200)
        self.assertEqual(
            self.request("/api/demo/state", headers={**hdr, "Origin": "https://other.invalid"})[0], 403
        )
        self.assertEqual(self.request("/api/demo/state", headers={**hdr, "X-Ko-Studio": "0"})[0], 403)
        self.assertEqual(self.request("/api/demo/state", headers={**hdr, "Host": "other.invalid"})[0], 403)
        self.assertEqual(self.request("/api/foreign/state", headers=hdr)[0], 403)
        self.assertEqual(self.request("/api/demo/op", "POST", {"rev": 1, "kind": "generate"}, hdr)[0], 200)
        self.assertEqual(self.request("/api/demo/op", "POST", {"rev": 1, "kind": "generate"}, hdr)[0], 409)
        self.assertEqual(self.request("/api/demo/op", "POST", {"rev": 2, "kind": "shell"}, hdr)[0], 400)
        self.db.grant("member", "author", [self.pid])
        self.assertEqual(self.request("/api/info", headers=hdr)[0], 403)

    def test_demo_does_not_expose_private_project(self):
        self.make("generic", False)
        self.db.create(projects.new(self.db, "example", "示例", demo=True))
        self.http = self.serve(demo=True)
        status, data = self.request("/api/info")
        self.assertEqual(status, 200)
        self.assertEqual([p["project"] for p in json.loads(data)["projects"]], ["example"])
        self.assertEqual(self.request("/api/demo/state", headers={"X-Demo-Role": "reviewer"})[0], 403)
        self.assertEqual(self.request("/api/example/assess", "POST", {"rev": 1})[0], 403)
        self.assertEqual(
            self.request(
                "/api/example/assess", "POST", {"rev": 1, "render": True}, {"X-Demo-Role": "reviewer"}
            )[0],
            400,
        )
        with self.assertRaises(ValueError):
            files.inspect_package(b"not zip", ".xlsx")
        with self.assertRaises(ValueError):
            self.upload(b"example", "example.xlsm")


class TestScopeAndAcceptance(Workspace):
    def test_profile_scope_commit_and_recalculation(self):
        from kowiki.studio import bindings

        self.make("station", False)
        ref1 = self.upload("代号,规划值\nA1,5\nA2,99\n".encode(), "规划.csv")
        ref2 = self.upload("站点,设备\nA2,AA\nA1,AA\nA1,BB\nA1,AA\n".encode(), "现场.csv")
        profile = {
            "format": "ko-bindings/1",
            "scope": "A1",
            "inputs": {"design": ref1, "survey": ref2},
            "rules": [
                {
                    "key": "site",
                    "mapping": {
                        "input": "design",
                        "sheet": "data",
                        "field": "代号",
                        "op": "single",
                        "where": {"代号": "$scope"},
                    },
                },
                {
                    "key": "a",
                    "mapping": {
                        "input": "design",
                        "sheet": "data",
                        "field": "规划值",
                        "op": "single",
                        "where": {"代号": "$scope"},
                        "unit": "台",
                    },
                },
                {
                    "key": "old",
                    "mapping": {
                        "input": "survey",
                        "sheet": "data",
                        "op": "count",
                        "where": {"站点": "$scope", "设备": "AA"},
                        "unit": "台",
                    },
                },
                {
                    "key": "variants",
                    "label": "型号数",
                    "mapping": {
                        "input": "survey",
                        "sheet": "data",
                        "field": "设备",
                        "op": "distinct",
                        "where": {"站点": "$scope"},
                    },
                },
            ],
        }
        self.assertEqual(
            [r["after"] for r in bindings.preview(self.db, self.s, profile, self.user)], ["A1", 5, 2, 2]
        )
        self.assertIsNone(self.s["fields"]["site"]["value"])
        with self.assertRaises(Forbidden):
            bindings.preview(self.db, self.s, profile, self.reader)
        broken = deepcopy(profile)
        broken["rules"][-1]["mapping"]["field"] = "未声明字段"
        with self.assertRaises(ValueError):
            self.change("profile", profile=broken)
        self.assertIsNone(self.db.get(self.pid)["fields"]["site"]["value"])
        data = self.change("profile", profile=profile)
        self.assertEqual(data["fields"]["old"]["source"]["rows"], [3, 5])
        self.assertEqual(data["fields"]["a"]["source"]["location"], "data!B2")
        self.assertIn("设备 = AA", data["facts"]["old"]["logic"])
        self.assertIn("old", data["trace"]["site/unit-spec"]["path"])
        with self.assertRaises(ValueError):
            self.change("fields", values={"site": "A2"})
        with self.assertRaises(ValueError):
            self.change("profile", profile={**profile, "scope": "A2"})
        hist = self.upload("站点,设备\nA1,AA\n".encode(), "验收.csv", "history", self.reviewer)
        with self.assertRaises(ValueError):
            self.change("profile", profile={**profile, "inputs": {"survey": hist, "design": ref1}})
        _, raw = service.download(self.db, self.s, self.user, {"what": "profile"})
        self.assertEqual(json.loads(raw), profile)

    def test_example_mapping_and_no_mixed_units(self):
        from kowiki.studio import bindings

        s = self.make()
        spec = bindings.template(s)
        data = self.change("profile", profile=spec)
        self.assertEqual(data["facts"]["meters"]["value"], 76)
        spec["rules"][-1]["mapping"]["unit"] = "错误"
        with self.assertRaisesRegex(ValueError, "单位"):
            self.change("profile", profile=spec)
        spec = bindings.template(s)
        spec["rules"][0]["mapping"]["where"] = {}
        with self.assertRaisesRegex(ValueError, "scope"):
            self.change("profile", profile=spec)

    def test_reference_leakage_and_conditional_probes(self):
        s = self.make()
        cases = rubric.example_probes()
        complete = assessment.ontology_report(s, cases, 85)
        self.assertEqual(complete["state"], "pass")
        self.assertTrue(
            all(all(p["pass"] for p in d["pairs"]) and d["pairs"] for d in complete["decisions"])
        )
        reduced = [c for c in cases if c["label"] != "满足复用条件的告警终点"]
        partial = assessment.ontology_report(s, reduced, 85)
        self.assertEqual(partial["score"], 100)
        self.assertEqual(partial["state"], "incomplete")
        self.assertIn("对照", " ".join(partial["missing"]))
        ref = self.upload("站点代号,接地复核\nYL-071,通过".encode(), "复核.csv")
        self.change("bind", ref=ref, key="ground", location="data!B2")
        gold = self.s["checks"]["gold"]
        self.upload(self.db.blob(self.pid, gold["sha"]), "历史.pptx", "history", self.reviewer)
        d = self.score()["delivery"]
        self.assertTrue(d["trainingOverlap"])
        self.assertEqual(d["state"], "incomplete")
        self.assertGreater(d["score"], 85)

    def test_reuse_second_application(self):
        from kowiki.studio import scenarios

        sample = Path(__file__).resolve().parents[2] / "examples" / "studio-stock"
        self.make("stock", False)
        profile = json.loads((sample / "bindings.json").read_text())
        profile["inputs"]["inventory"] = self.upload((sample / "batches.csv").read_bytes(), "sample.csv")
        data = self.change("profile", profile=profile)
        self.assertEqual(data["trace"]["count/decision"]["value"], "建议复盘")
        self.assertEqual(data["facts"]["decision"]["scope"], "D01")
        for file, role in [("elements.csv", "rubric"), ("probes.json", "probes")]:
            self.upload((sample / file).read_bytes(), file, role, self.reviewer)
        result = self.score()
        self.assertEqual(result["ontology"]["state"], "pass", result["ontology"]["rows"])
        self.assertEqual(result["delivery"]["factors"]["elements"], 100)
        self.assertEqual(result["delivery"]["state"], "incomplete")
        self.assertNotIn("solution.", encode(data["graph"]))
        alternative = scenarios.trial(
            self.s, {"rev": self.s["rev"], "object": "inventory.Recount", "key": "counted", "value": 19}
        )
        self.assertEqual(alternative["outputs"][-1]["after"], "无需复盘")
        self.invoke("start", object="inventory.Recount")
        self.assertIn("盘点批次", self.s["conversations"][0]["prompts"]["O"]["text"])

    def test_readable_exports_isolated_and_escaped(self):
        s = self.make()
        with ZipFile(BytesIO(deck.package(s))) as z:
            offline = z.read("lineage.html").decode()
        self.assertIn("power/new", offline)
        self.assertIn("设计", offline)
        self.assertNotIn("历史方案评审纪要.md", offline)
        for key in model.resolve(s)["trace"]:
            self.assertIn(key, offline)
        _, knowledge = service.download(self.db, s, self.reviewer, {"what": "knowledgeHtml"})
        self.assertIn("历史方案评审纪要.md", knowledge.decode())
        item = self.change(
            "deck", op="edit", page="cover", item="headline", props={"text": "<script>bad()</script>"}
        )
        self.assertEqual(item["trace"]["cover/headline"]["status"], "edited")
        _, html = service.download(self.db, self.s, self.user, {"what": "traceHtml"})
        self.assertNotIn(b"<script>", html)
        self.assertIn(b"&lt;script&gt;", html)
        self.s["demo"] = False
        with self.assertRaises(Forbidden):
            service.download(self.db, self.s, self.user, {"what": "knowledgeHtml"})

    def test_single_input_trials_are_read_only(self):
        from kowiki.studio import scenarios

        s = self.make()
        base = deepcopy(s)
        result = scenarios.trial(s, {"rev": 1, "object": station.CABLE, "key": "reserve", "value": 1})
        self.assertEqual(s, base)
        self.assertEqual({x["key"]: x["after"] for x in result["outputs"]}["meters"], 114)
        self.assertIn("materials", [p["id"] for p in result["pages"]])
        with self.assertRaises(ValueError):
            scenarios.trial(s, {"rev": 1, "object": station.CABLE, "key": "spare", "value": 7})
        with self.assertRaises(ValueError):
            scenarios.trial(s, {"rev": 2, "object": station.CABLE, "key": "reserve", "value": 1})

    def test_long_reviewed_guidance_keeps_complete_provenance(self):
        s = self.make()
        body = "适用范围与例外，请保留完整的确认说明。\n" * 112
        s["records"]["methodTest"] = {
            "value": body,
            "kind": "method",
            "object": station.CABLE,
            "parents": [],
            "label": "长文本测试",
            "fromMethod": "solution.example@1",
            "verified": True,
        }
        projects.regenerate(s)
        slides = model.resolve(s)
        items = [x for p in slides["pages"] for x in p["items"] if x["id"] == "guidance"]
        self.assertGreater(len(items), 2)
        self.assertEqual("".join(i["value"] for i in items), body)
        self.assertFalse(any(i["overflow"] for i in items))
        self.assertTrue(all(slides["trace"][v["token"]]["direct"] == ["methodTest"] for v in items))

    def test_individual_table_cell_and_plain_text_locator_export(self):
        self.make()
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        shape = slide.shapes.add_table(2, 2, 0, 0, 2000000, 2000000)
        shape.table.cell(0, 0).text = "=DoNotEvaluate()"
        shape.table.cell(1, 1).text = "3 根"
        raw = BytesIO()
        prs.save(raw)
        extracted = fidelity.extract(raw.getvalue())
        cell = extracted[0]["items"][0]["cells"][-1]
        self.assertTrue(cell["id"].endswith("#R2C2"))
        book = load_workbook(BytesIO(rubric.workbook([], targets=extracted)))
        catalog = book["要素定位"]
        self.assertEqual(catalog["F3"].data_type, "s")
        self.assertEqual(catalog["F3"].value, "=DoNotEvaluate()")
        self.assertEqual(catalog["C6"].value, cell["id"])
        rows = rubric.parse_rows(
            {"tables": {"要素表": [rubric.COLUMNS, ["1", "表内数量", cell["id"], "数值", 3, "根"]]}}
        )
        self.assertTrue(rubric.test_elements(rows, extracted, {})[0]["pass"])

    def test_new_diagram_and_dynamic_number(self):
        self.make()
        p = self.change("deck", op="page", pageType="wiring", title="补充线路图")
        self.assertEqual(p["pages"][-1]["kind"], "wiring")
        view = self.change("deck", op="movePage", page="power", index=1)
        self.assertEqual(view["trace"]["power/index"]["value"], "02")
        with self.assertRaises(ValueError):
            self.change("deck", op="page", pageType="script", title="无效类型")


class TestFlash(Workspace):
    def test_imported_technical_table_preserves_units_and_ids(self):
        box = {"kind": "text", "size": 20, "w": 235, "h": 165, "keepWords": True}
        for value, token in (
            ("已有3条线路，长度为3000mm待核", "3000mm"),
            ("本次设计需要覆盖S1+S2的设备", "S1+S2"),
            ("材料状态待补，SITE-1234缺资料", "SITE-1234"),
        ):
            lines, _, overflow = deck.wrap(value, box)
            self.assertFalse(overflow)
            self.assertEqual("".join(lines), value)
            self.assertTrue(any(token in line for line in lines))
            self.assertFalse(any(line.startswith("，") for line in lines))
        self.assertTrue(deck.wrap("A" * 80, {**box, "w": 10, "h": 20})[2])

    def test_dsh_is_project_scoped_and_preserves_projection(self):
        from kowiki.studio import dsh

        self.make(demo=False)
        self.s["findings"] = [{"secret": "restricted-learning-observation"}]
        self.s["checks"] = {"gold": {"secret": "restricted-holdout"}}
        self.s["conversations"] = [{"secret": "restricted-interview"}]
        with (
            patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_DSH_PROJECTS": ""}),
            patch.object(dsh, "available", return_value=True),
            patch.object(
                dsh, "run", return_value=('```json\n{"text":"试算建议","proposal":null}\n```', {})
            ) as runner,
        ):
            self.assertFalse(assistant.available(self.s))
            os.environ["KOWIKI_DSH_PROJECTS"] = "unrelated"
            with self.assertRaises(ValueError):
                assistant.prepare(self.s, {"text": "hello", "model": True}, self.user)
            runner.assert_not_called()
            os.environ["KOWIKI_DSH_PROJECTS"] = "other, " + self.pid
            self.assertTrue(assistant.available(self.s))
            self.assertFalse(assistant.available({**self.s, "demo": True}))
            messages = assistant.prepare(self.s, {"text": "hello", "model": True}, self.user)
            self.assertEqual(messages[-1]["model"], "deepseek-flash")
            self.assertEqual(messages[-1]["text"], "试算建议")
            self.assertNotIn("restricted-", runner.call_args.args[0])
            self.assertIn("hello", runner.call_args.args[0])
            key = next(iter(self.s["fields"]))
            template = "{{" + key + "}}"
            proposal = {
                "kind": "slides",
                "pages": [{"title": "核对", "points": [{"text": "项目 " + template, "keys": [key]}]}],
            }
            runner.return_value = (
                encode({"text": template + " / {{missing_field}}", "proposal": proposal}),
                {},
            )
            reply = assistant.prepare(self.s, {"text": "按项目补一页", "model": True}, self.user)[-1]
            self.assertIn(model.display(self.s["fields"][key]["value"]), reply["text"])
            self.assertIn("待核（未绑定字段 missing_field）", reply["text"])
            self.assertEqual(reply["proposal"], proposal)
            runner.return_value = ('{"text":"bad","proposal":{"kind":"publish"}}', {})
            with self.assertRaises(ValueError):
                assistant.prepare(self.s, {"text": "hello", "model": True}, self.user)

    def test_dsh_harness_guards(self):
        from kowiki.studio import dsh

        config = dsh.PATCH.read_text()
        dsh._check(config)
        for bad in (
            config.replace("deepseek-flash", "another"),
            config.replace("deepseek-official", "elsewhere"),
            config.replace("disabled: true", "disabled: false"),
            config + "\n- id: tool-additional\n  name: additional\n",
        ):
            with self.assertRaises(ValueError):
                dsh._check(bad)
        ok = b'{"type":"final","reason":{"kind":"completed"},"text":"valid"}'
        self.assertEqual(
            dsh._events(
                b'{"type":"thinking","text":"ignore"}\n{"type":"status","phase":"step_end","usage":{"inputTokens":12}}\n'
                + ok
            ),
            ("valid", {"inputTokens": 12}),
        )
        for bad in (
            b"",
            b"{}",
            b'{"type":"tool_call"}\n' + ok,
            ok.replace(b"completed", b"cancelled"),
            b"[1]",
        ):
            with self.assertRaises(ValueError):
                dsh._events(bad)

    def test_simulated_private_interview_cannot_become_a_release(self):
        self.make(demo=False)
        thread = self.invoke("start", object=station.CABLE, simulation_only=True)["conversations"][0]
        tid = thread["id"]
        answers = {"D": "是否暂缓？", "O": "来源与范围", "R": "示例假设，需验证", "A": "保留待定"}
        for key, answer in answers.items():
            self.invoke("answer", id=tid, step=key, answer=answer, question=key + " 阶段追问")
        self.invoke("submit", id=tid, confirmed=answers, accept="后续需要真人核对")
        row = self.s["conversations"][0]
        self.assertTrue(row["card"]["simulation_only"])
        self.assertEqual(row["status"], "rehearsed")
        self.assertNotIn("confirmed_by", row["card"])
        self.assertEqual(row["questions"]["R"], "R 阶段追问")
        self.assertEqual(row["verdicts"]["R"]["basis"], "simulation")
        self.assertFalse(self.s["demo"])
        for op in ("approve", "activate", "return"):
            with self.assertRaisesRegex(ValueError, "演练"):
                self.invoke(
                    op, actor=self.reviewer, id=tid, checked=True, digest=row["digest"], comment="不能采用"
                )
        with self.assertRaises(ValueError):
            service.download(self.db, self.s, self.reviewer, {"what": "method", "id": tid})
        _, data = service.download(self.db, self.s, self.reviewer, {"what": "interview", "id": tid})
        self.assertTrue(json.loads(data)["simulation_only"])
        self.assertNotIn("proposal", json.loads(data))
        self.assertFalse(self.s["releases"])


if __name__ == "__main__":
    unittest.main()
