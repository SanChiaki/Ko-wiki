"""End-to-end checks for the Studio boundary. All data is synthetic and temporary."""

from __future__ import annotations

import base64
import json
import unittest
from contextlib import redirect_stderr
from copy import deepcopy
from http.client import HTTPConnection
from io import BytesIO, StringIO
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from types import SimpleNamespace
from zipfile import ZipFile

from PIL import Image
from pptx import Presentation

from examples import power_cable
from examples.delivery import FIXTURE, run
from kowiki import delivery, learning, registry
from kowiki.adaptive import assistant
from kowiki.agent.artifacts import fidelity
from kowiki.decisions import Book
from kowiki.quality import rubric, visual
from kowiki.sources import Sources
from kowiki.studio import server
from kowiki.tests.stock_fixture import stock_project
from kowiki.tests.studio_accounts import account, session
from kowiki.workspace import deck, files, model, projects, service
from kowiki.workspace.store import Actor, Conflict, Forbidden, Store, encode


class Workspace(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.db = Store(self.root / "work")
        self.pid = "batch"
        self.user = Actor("designer", "user", (self.pid,))
        self.expert = Actor("engineer", "developer", (self.pid,))
        self.reviewer = Actor("office", "developer", (self.pid,))
        self.reader = Actor("reader", "viewer", (self.pid,))

    def make(self, kind="stock", *, populated=False):
        if populated:
            self.s = stock_project(self.db, self.pid, "合成测试")
        else:
            self.s = projects.new(self.db, self.pid, "合成测试", kind=kind)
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

    def serve(self):
        http = server.Server(self.db)
        t = Thread(target=http.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        t.start()
        self.addCleanup(http.server_close)
        self.addCleanup(t.join, 1)
        self.addCleanup(http.shutdown)
        return http


class TestProject(Workspace):
    def test_judgement_and_managed_record_are_distinct_after_reopen(self):
        from kowiki.workspace import confirmation

        s = self.make()
        saved = self.db.get(self.pid)
        decision = "inventory.Recount"
        self.assertNotIn("Recount", saved["modules"]["inventory"]["objects"])
        self.assertIn(decision, saved["decisions"])
        graph, agent = model.definition_views(saved)
        self.assertEqual(set(graph["objects"]), {"inventory.Batch", "inventory.ReviewNote"})
        self.assertFalse(graph["links"])
        self.assertEqual(agent["questions"]["inventory.review"]["decisionRef"], decision)
        self.assertNotIn("object", agent["questions"]["inventory.review"])
        self.assertEqual(set(agent["decisions"][decision]["results"]), {"variance", "decision"})
        self.assertEqual(len(agent["dependencies"]), 2)
        self.assertEqual(model.ontology(s), graph)
        # A pinned v1 execution snapshot has the same audit digest and is never rewritten.
        legacy = model.editable_template(deepcopy(saved))
        before = deepcopy(legacy)
        self.assertEqual(confirmation.snapshot(legacy), confirmation.snapshot(saved))
        self.assertEqual(model.definition_views(legacy), (graph, agent))
        self.assertEqual(legacy, before)
        self.assertEqual(model.separate_decisions(legacy), saved)
        self.assertEqual(model.separate_decisions(legacy), saved)

    def test_same_named_logic_and_calculation_never_share_receipts_or_edits(self):
        from kowiki.builder.graph import _item_ids

        s = self.make()
        name, target = "inventory.variance", "inventory.Recount"
        # Both the display name and local id are identical in two pinned sources.
        s["methods"][name] = {
            "id": "variance",
            "module": "inventory",
            "version": "1.3.2",
            "title": "绝对差额",
            "body": "先核实盘点范围",
            "applies_to": [target],
        }
        before = deepcopy(s)
        graph, agent = model.definition_views(s)
        self.assertNotIn("methods", graph)
        self.assertIn(name, model.versioned_views(s)[0]["methods"])
        logic = name + "~logic"
        self.assertEqual(agent["decisions"][target]["functions"], [name, logic])
        self.assertEqual(graph["functions"][logic]["sourceRef"], name)
        self.assertEqual(graph["functions"][logic]["version"], "1.3.2")
        self.assertEqual(graph["functions"][logic]["reads"], [])
        self.assertEqual(graph["functions"][name]["version"], "1.0.0")
        self.assertEqual(graph["functions"][name]["kind"], "calculation")
        self.assertEqual(s, before)
        # The graph adapter resolves ids at the edit boundary too.
        items = {k: {"id": k, "key": name, "kind": k} for k in ("function", "method")}
        ids = _item_ids({"items": items}, graph, {"dependencies": {}})
        self.assertEqual(ids["functions"], {name: "function", logic: "method"})
        probes = [
            {"kind": "function", "object": target, "key": name},
            {"kind": "function", "object": target, "key": logic},
            {"kind": "function", "object": "inventory.Batch", "key": logic},
            {"kind": "method", "object": target, "key": name},
        ]
        self.assertEqual([r["pass"] for r in rubric.run_probes(s, probes)], [True, True, False, True])
        # A v1 replay queries the original two namespaces. It cannot pass the
        # new logic-only probe by assuming a same-named calculation is a match.
        historical = rubric.run_probes(s, probes, probe_schema=1)
        self.assertEqual([r["pass"] for r in historical], [True, False, False, True])
        self.assertEqual(historical[0]["actual"], name)
        self.assertNotIn("methods", ids)
        findings = projects.bundle_findings(s)
        entries = [findings["entries"][k] for k in findings["index"]["functions"]]
        self.assertEqual({v["function"] for v in entries}, {name, logic})
        self.assertEqual({v["basis"] for v in entries}, {"function"})
        text, _ = assistant.local(s, "项目中有哪些规则", None)
        self.assertEqual(text, assistant.local(s, "项目中有哪些函数", None)[0])
        self.assertIn("判断 · 绝对差额 v1.3.2", text)
        self.assertIn("计算 · 绝对差额 v1.0.0", text)
        text, _ = assistant.local(s, "本次实际用了哪些规则", None)
        self.assertEqual(text, assistant.local(s, "本次实际用了哪些函数", None)[0])
        self.assertNotIn("v1.3.2", text)
        for ref in [name + "@1.3.2", [{"key": name, "version": "1.3.2"}]]:
            self.assertEqual(
                list(model.function_citations({"judgment": {"methodRefs": ref}})), [name + "@1.3.2"]
            )
        self.assertFalse(list(model.function_citations({"methods": [name + "@1.3.2"]})))

    def test_function_proposals_keep_execution_separate_from_reviewed_text(self):
        from kowiki.builder import definitions

        draft = {"items": {"item": {"key": "inventory.Recount", "kind": "decision"}}}
        data = {
            "kind": "function",
            "title": "复盘条件",
            "body": "同一范围",
            "target": "inventory.Recount",
            "implementation": "unregistered",
            "version": "9.9.9",
        }
        for variant in ("check", "logic", "calculation"):
            row = definitions.proposed(draft, dict(data, functionKind=variant))
            self.assertEqual((row["kind"], row["functionKind"]), ("function", variant))
            self.assertNotIn("implementation", row)
            self.assertNotIn("version", row)
            edited = definitions.proposed(draft, dict(data, functionKind="unknown"), row)
            self.assertEqual(edited["functionKind"], variant)
        legacy = definitions.proposed(draft, dict(data, kind="method"))
        self.assertTrue(definitions.is_logic(legacy))
        self.assertEqual(legacy["kind"], "function")
        with self.assertRaisesRegex(ValueError, "请选择判断"):
            definitions.proposed(draft, dict(data, functionKind="unknown"))

    def test_renaming_object_types_keeps_property_diffs(self):
        from kowiki.workspace import versions

        old = {"objects": {"Batch": {"label": "批次", "properties": {}}}}
        new = deepcopy(old)
        new["objects"]["Batch"]["properties"]["note"] = {"label": "复盘说明"}
        self.assertEqual(
            versions.changes(old, new), [{"title": "新增属性 · 批次 · 复盘说明", "description": ""}]
        )

    def test_decision_roles_are_bound_by_id_not_by_label(self):
        s = self.make()
        s["modules"]["inventory"]["objects"]["ReviewNote"]["label"] = "是否复盘"
        s["questions"]["inventory.note"] = {"object": "inventory.ReviewNote", "question": "记录在哪里？"}
        graph, agent = model.definition_views(s)
        self.assertEqual(agent["questions"]["inventory.note"]["object"], "inventory.ReviewNote")
        self.assertNotIn("inventory.ReviewNote", agent["decisions"])
        self.assertIn("inventory.ReviewNote", graph["objects"])
        s["questions"]["inventory.note"] = {"decisionRef": "inventory.Missing", "question": "还需复核吗？"}
        with self.assertRaisesRegex(ValueError, "决策事项不存在"):
            model.definition_views(s)

    def test_interview_can_follow_a_proposal_without_retyping_its_object(self):
        s = self.make("generic")
        oid = "business.Delivery"
        s["questions"]["business.choice"] = {"object": oid, "question": "如何交付？"}
        s["records"]["answer1"] = {"object": oid, "kind": "fact", "question": "business.choice"}
        before = deepcopy(s["modules"])
        from kowiki.workspace import interviews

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
        self.make("generic")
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
        s = self.make("generic")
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

    def test_revision_conflict_history_and_content_restore(self):
        self.make(populated=True)
        self.change("fields", values={"limit": 8})
        with self.assertRaises(Conflict):
            service.modify(self.db, self.pid, {"kind": "fields", "rev": 1, "values": {"limit": 0}}, self.user)
        self.assertEqual(self.db.get(self.pid)["fields"]["limit"]["value"], 8)
        snap = self.change("restore", revision=1)
        self.assertEqual(snap["rev"], 3)
        self.assertEqual(snap["facts"]["limit"]["value"], 1)
        self.assertEqual([x["rev"] for x in snap["history"]], [3, 2, 1])

    def test_reference_material_never_binds_gold(self):
        self.make()
        history = self.upload(b"private answer\n", "prior.md", "history", self.expert)
        gold = self.upload(deck.powerpoint(self.s), "gold.pptx", "gold", self.reviewer)
        for ref, loc in [(gold, "slide:1"), (history, "line:1")]:
            with self.assertRaises(ValueError):
                self.change("bind", key="booked", ref=ref, location=loc)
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


class TestAssessment(Workspace):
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
        self.assertEqual(fidelity.compare([left], [page("contract", "全部内容被改写")])[0]["match"], "anchor")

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

    def test_visual_score_and_immutable_cache(self):
        self.make("generic")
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
        self.make("generic")
        rep = self.score()
        for side in ["ontology", "delivery"]:
            self.assertEqual(rep[side]["state"], "incomplete")
            self.assertIsNone(rep[side]["score"])
        with self.assertRaises(Forbidden):
            service.assess(self.db, self.s, {"rev": self.s["rev"]}, self.user)


class TestServer(Workspace):
    def request(self, path, method="GET", payload=None, headers=None):
        c = HTTPConnection("127.0.0.1", self.http.server_port, timeout=12)
        head = {"X-Ko-Studio": "1", "Content-Type": "application/json", **(headers or {})}
        c.request(method, path, encode(payload).encode("utf-8") if payload is not None else None, head)
        resp = c.getresponse()
        raw = resp.read()
        c.close()
        return resp.status, raw

    def test_legacy_roles_require_explicit_reissue_and_retain_chosen_scope(self):
        from secrets import token_urlsafe

        from kowiki import sdk
        from kowiki.workspace import ROLES

        self.assertEqual(ROLES, {"developer": "开发者", "user": "用户"})
        self.assertEqual(sdk.ROLE_IDS, frozenset(ROLES))
        scope = ("team-test", self.pid, "created-project")
        for old in ("author", "viewer", "expert", "reviewer", "publisher"):
            with self.subTest(old=old):
                password = token_urlsafe(24)
                with self.assertRaises(ValueError):
                    self.db.set_password("existing", password, old, scope)
                previous = session(self.db, "existing", "user", scope)
                with self.db.connection(write=True) as conn:
                    conn.execute("UPDATE users SET role=? WHERE name='existing'", (old,))
                with self.assertRaises(Forbidden):
                    self.db.session_actor(previous)
                with self.assertRaises(ValueError):
                    self.db.set_password("existing", password, "developer", ("*",), keep_projects=True)
                self.db.set_password("existing", password, "developer", keep_projects=True)
                fresh = self.db.sign_in("existing", password)
                self.assertEqual(self.db.session_actor(fresh), Actor("existing", "developer", scope))
                with self.assertRaises(Forbidden):
                    self.db.session_actor(previous)
        with self.assertRaises(ValueError):
            self.db.set_password("unknown", token_urlsafe(24), "user", keep_projects=True)

    def test_failed_password_change_preserves_session_and_project_grant(self):
        user = account(self.db, "member", "user", [self.pid])
        old = self.db.sign_in("member", user["password"])
        with self.assertRaises(ValueError):
            self.db.set_password("member", "", "developer", keep_projects=True)
        actor = Actor("member", "user", (self.pid,))
        self.assertEqual(self.db.session_actor(old), actor)
        renewed = self.db.sign_in("member", user["password"])
        self.assertEqual(self.db.session_actor(renewed), actor)

    def test_startup_keeps_empty_workspace_empty_and_lab_local(self):
        with self.assertRaisesRegex(ValueError, "本机"):
            server.Server(self.db, builder_lab=True, origin="https://studio.example.invalid")
        self.assertFalse((self.db.root / ".builder-lab").exists())
        self.http = self.serve()
        self.assertEqual(self.request("/api/info")[0], 401)
        self.assertEqual(self.db.projects(), [])
        self.assertEqual(json.loads(self.request("/api/studio/laboratory")[1]), {"users": {}})

    def test_serve_rejects_removed_demo_option(self):
        from kowiki import cli

        parser = cli.build_parser(studio=True)
        with redirect_stderr(StringIO()) as stderr, self.assertRaises(SystemExit) as exit_info:
            parser.parse_args(["studio", "serve", "--dir", str(self.db.root), "--demo"])
        self.assertEqual(exit_info.exception.code, 2)
        self.assertIn("--demo", stderr.getvalue())

    def test_legacy_demo_project_requires_login_and_keeps_approval_simulated(self):
        project = projects.new(self.db, self.pid, "历史盘点示例", kind="stock")
        project["demo"] = True
        self.db.create(project)
        self.http = self.serve()
        for path in ("/api/info", "/api/batch/state"):
            self.assertEqual(self.request(path)[0], 401)
            self.assertEqual(self.request(path, headers={"X-Demo-Role": "developer"})[0], 401)

        cookie = session(self.db, "editor", "developer", [self.pid])
        headers = {"Cookie": "ko_studio=" + cookie}
        status, raw = self.request("/api/batch/state", headers=headers)
        self.assertEqual(status, 200)
        state = json.loads(raw)
        self.assertTrue(state["demo"])

        def interview(op, **options):
            nonlocal state
            body = {"rev": state["rev"], "kind": "interview", "op": op, **options}
            status, raw = self.request("/api/batch/op", "POST", body, headers)
            self.assertEqual(status, 200, raw)
            state = json.loads(raw)
            return state["conversations"][0]

        tid = interview("start", object="inventory.Recount")["id"]
        answers = {"D": "是否复盘？", "O": "同一批次", "R": "检查差异", "A": "暂缓入账"}
        for step, answer in answers.items():
            interview("answer", id=tid, step=step, answer=answer)
        draft = interview("submit", id=tid, confirmed=answers, accept="复核差异及处理依据")
        row = interview("approve", id=tid, digest=draft["digest"], checked=True, comment="已核对")
        self.assertEqual(row["status"], "approved")
        release, = self.db.get(self.pid)["releases"]
        self.assertEqual(release["reviewer"], "editor")
        self.assertTrue(release["method"]["simulation_only"])
        self.assertFalse((self.db.folder(self.pid) / "registry").exists())
        status, raw = self.request(f"/api/batch/file?what=method&id={tid}", headers=headers)
        self.assertEqual(status, 400)
        self.assertIn("仅可导出真实审核通过的规则定义", json.loads(raw)["error"])

    def test_user_cannot_read_or_modify_developer_data(self):
        self.make(populated=True)
        self.http = self.serve()
        cookie = session(self.db, "member", "user", [self.pid])
        headers = {"Cookie": "ko_studio=" + cookie}
        status, raw = self.request("/api/batch/state", headers=headers)
        self.assertEqual(status, 200)
        state = json.loads(raw)
        self.assertEqual(state["role"], "user")
        self.assertFalse(state["checks"] or state["reports"] or state["conversations"])
        self.assertNotIn("knowledge", state)
        for what in (
            "knowledgeHtml",
            "interview",
            "method",
            "report",
            "reportHtml",
            "rubric",
            "probes",
            "scenes",
            "locations",
        ):
            with self.subTest(download=what):
                self.assertEqual(self.request("/api/batch/file?what=" + what, headers=headers)[0], 403)
        for op, payload in (
            ("assess", {}),
            ("op", {"kind": "interview", "op": "start", "object": "inventory.Recount"}),
            ("op", {"kind": "definitionReview", "role": "developer"}),
            ("op", {"kind": "knowledge"}),
            ("op", {"kind": "upload", "role": "gold"}),
            ("op", {"kind": "reviewImpact"}),
            ("op", {"kind": "adoptResult"}),
        ):
            with self.subTest(payload=payload):
                status, _ = self.request("/api/batch/" + op, "POST", {"rev": 1, **payload}, headers)
                self.assertEqual(status, 403)
        self.assertEqual(self.db.get(self.pid)["rev"], 1)

    def test_project_acl_login_rotation_and_browser_boundary(self):
        self.make("generic")
        self.http = self.serve()
        cookie = session(self.db, "member", "user", [self.pid])
        hdr = {"Cookie": "ko_studio=" + cookie}
        self.assertEqual(self.request("/")[0], 200)
        self.assertEqual(self.request("/api/info")[0], 401)
        self.assertEqual(self.request("/api/info", headers=hdr)[0], 200)
        self.assertEqual(self.request("/api/batch/state", headers=hdr)[0], 200)
        self.assertEqual(
            self.request("/api/batch/state", headers={**hdr, "Origin": "https://other.invalid"})[0], 403
        )
        self.assertEqual(self.request("/api/batch/state", headers={**hdr, "X-Ko-Studio": "0"})[0], 403)
        self.assertEqual(self.request("/api/batch/state", headers={**hdr, "Host": "other.invalid"})[0], 403)
        self.assertEqual(self.request("/api/foreign/state", headers=hdr)[0], 403)
        self.assertEqual(self.request("/api/batch/op", "POST", {"rev": 1, "kind": "generate"}, hdr)[0], 200)
        self.assertEqual(self.request("/api/batch/op", "POST", {"rev": 1, "kind": "generate"}, hdr)[0], 409)
        self.assertEqual(self.request("/api/batch/op", "POST", {"rev": 2, "kind": "shell"}, hdr)[0], 400)
        account(self.db, "member", "user", [self.pid])
        self.assertEqual(self.request("/api/info", headers=hdr)[0], 401)

    def test_only_signed_in_accounts_can_open_authorized_projects(self):
        self.make("generic")
        self.db.create(projects.new(self.db, "other", "其他项目"))
        self.http = self.serve()
        self.assertEqual(self.request("/api/info")[0], 401)
        self.assertEqual(self.request("/api/batch/state")[0], 401)
        self.assertEqual(self.request("/api/batch/assess", "POST", {"rev": 1})[0], 401)
        cookie = session(self.db, "editor", "developer", [self.pid])
        headers = {"Cookie": "ko_studio=" + cookie}
        status, data = self.request("/api/info", headers=headers)
        self.assertEqual(status, 200)
        self.assertEqual([p["project"] for p in json.loads(data)["projects"]], [self.pid])
        self.assertEqual(self.request("/api/other/state", headers=headers)[0], 403)
        self.assertEqual(self.request("/api/batch/assess", "POST", {"rev": 1, "render": True}, headers)[0], 400)

    def test_unreadable_and_macro_files_cannot_run(self):
        self.make("generic")
        with self.assertRaises(ValueError):
            files.inspect_package(b"not zip", ".xlsx")
        ref = self.upload(b"example", "example.xlsm")
        self.assertIn("宏", self.s["docs"][ref]["unreadable"])
        with self.assertRaisesRegex(ValueError, "宏"):
            files.read(self.db, self.s, ref, runtime=True)


class TestScopeAndAcceptance(Workspace):
    def test_reuse_second_application(self):
        from kowiki.workspace import scenarios

        sample = Path(__file__).resolve().parents[2] / "examples" / "studio-stock"
        project = self.make()
        self.assertFalse(project["docs"] or project["checks"])
        self.assertTrue(all(field["value"] is None for field in project["fields"].values()))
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


class TestFlash(Workspace):
    def test_default_chat_does_not_grant_model_access(self):
        import os
        from unittest.mock import patch

        project = self.make()
        env = {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_DSH_PROJECTS": self.pid}

        def view(who=self.user):
            return service.state(self.db, project, who)

        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(assistant.dsh, "available", return_value=True),
            patch.object(assistant.dsh, "run") as invoke,
        ):
            self.assertFalse(view()["preferDshChat"])
            os.environ["KOWIKI_DSH_DEFAULT"] = "1"
            self.assertTrue(view()["preferDshChat"])
            self.assertTrue(view(self.reviewer)["preferDshChat"])
            self.assertTrue(view(self.expert)["preferDshChat"])
            with self.assertRaises(Forbidden):
                view(self.reader)
            self.assertEqual(view()["modelName"], "deepseek-flash")
            os.environ["KOWIKI_DSH_PROJECTS"] = "other"
            self.assertFalse(view()["preferDshChat"])
            self.assertFalse(view()["model"])
            os.environ["KOWIKI_DSH_PROJECTS"] = self.pid
            project["demo"] = True
            self.assertFalse(view()["preferDshChat"])
            invoke.assert_not_called()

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

    def test_dsh_harness_guards(self):
        from kowiki.agent import dsh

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

    def test_interview_options_are_shared_and_do_not_confirm_a_guess(self):
        from kowiki.workspace import interviews

        self.make()
        draft = self.invoke("start", object="inventory.Recount")["conversations"][0]
        form = draft["responseOptions"]["D"]
        self.assertEqual(form["choices"]["ok"], {"label": "确认草稿", "copy": True})
        self.assertTrue(form["choices"]["fixed"]["note"])
        self.assertEqual(draft["verdicts"], {})
        self.assertNotIn("responseOptions", self.s["conversations"][0])
        self.assertEqual(list(interviews.response_options("R", {"text": ""})["choices"]), ["added"])
        for seed in ({"text": "部分", "clipped": True}, {"text": "长" * 301}):
            self.assertNotIn("ok", interviews.response_options("D", seed)["choices"])
        with self.assertRaisesRegex(ValueError, "请保留原文"):
            self.invoke("answer", id=draft["id"], step="D", answer="另一种说法", verdict="ok")
        with self.assertRaisesRegex(ValueError, "理由"):
            self.invoke("answer", id=draft["id"], step="D", answer="另一种说法", verdict="fixed")

    def test_interview_action_heading_preserves_previously_submitted_text(self):
        from kowiki.sources import fingerprint
        from kowiki.workspace import interviews

        self.make()
        tid = self.invoke("start", object="inventory.Recount")["conversations"][0]["id"]
        answers = {"D": "是否暂缓？", "O": "来源与范围", "R": "检查差异", "A": "保留待定"}
        for key, answer in answers.items():
            self.invoke("answer", id=tid, step=key, answer=answer)
        self.invoke("submit", id=tid, confirmed=answers, accept="复核差异及处理依据")
        row = self.s["conversations"][0]
        self.assertIn("输出与后续动作", row["proposal"])
        for heading in ("输出与后续动作", "输出与后续操作"):
            with self.subTest(heading=heading), TemporaryDirectory() as folder:
                workspace = deepcopy(self.s)
                draft = workspace["conversations"][0]
                if heading == "输出与后续操作":
                    # The complete signed-off document also contains a revision of the original card.
                    draft["card"], draft["proposal"] = interviews._proposal(draft, legacy=True)
                    draft["digest"] = fingerprint([draft["proposal"], draft["base"]])
                review = {
                    "op": "approve",
                    "id": tid,
                    "digest": draft["digest"],
                    "checked": True,
                    "comment": "已核对",
                }
                interviews.update(Store(folder), workspace, review, self.reviewer)
                self.assertIn(heading, workspace["releases"][-1]["method"]["body"])
                self.assertEqual(draft["digest"], review["digest"])

    def test_single_developer_can_review_verified_interview(self):
        self.make()
        tid = self.invoke("start", object="inventory.Recount")["conversations"][0]["id"]
        answers = {"D": "是否暂缓？", "O": "来源与范围", "R": "检查差异", "A": "保留待定"}
        for key, answer in answers.items():
            self.invoke("answer", id=tid, step=key, answer=answer)
        self.invoke("submit", id=tid, confirmed=answers, accept="复核差异及处理依据")
        digest = self.s["conversations"][0]["digest"]
        approval = {"id": tid, "digest": digest, "checked": True, "comment": "人工核实"}
        for op in ("approve", "return", "activate"):
            with self.assertRaises(Forbidden):
                self.invoke(op, self.user, **approval)
        with self.assertRaises(ValueError):
            self.invoke("approve", **{**approval, "checked": False})
        with self.assertRaises(ValueError):
            self.invoke("approve", **{**approval, "digest": "obsolete"})
        self.invoke("approve", **approval)
        self.invoke("activate", id=tid)
        result = self.s["conversations"][0]
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["reviewer"], self.expert.name)
        self.assertEqual(result["author"], self.expert.name)
        self.assertEqual(len(self.s["releases"]), 1)

    def test_simulated_private_interview_cannot_become_a_release(self):
        self.make()
        thread = self.invoke("start", object="inventory.Recount", simulation_only=True)["conversations"][0]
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
