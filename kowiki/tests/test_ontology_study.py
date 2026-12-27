"""The Agent reads the scope. Fixtures exercise the ordinary dsh transport and real checkpoint store."""
from __future__ import annotations

import io
import json
import os
import shutil
import unittest
from unittest.mock import patch

from openpyxl import Workbook

from kowiki import learning, sources
from kowiki.agent.authoring import checkpoint_store, collection, ontology_impact, ontology_scope, selection
from kowiki.agent.authoring.session import Session, load, save
from kowiki.builder import bridge, definitions, handoff, repository, service
from kowiki.workspace import model
from kowiki.workspace.store import Actor, Store
from kowiki.tests import test_study_checkpoints as cp, test_unified_study as unified
from kowiki.tests.test_complete_study import answer


def workbook(reverse=False):
    book = Workbook()
    sheet = book.active
    sheet.title = "原表"
    sheet.append(["阅读范围", ""])
    for row in (["L0", "L1"], ["归还", "复核期限"], [None, "凭证"], ["出借", "凭证"]):
        sheet.append(["关注项", "业务环节"] if reverse and row[0] == "L0" else row[::-1] if reverse else row)
    column = 2 if reverse else 1
    sheet.merge_cells(start_row=3, end_row=4, start_column=column, end_column=column)
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()


class Model(cp.Revisions):
    def __init__(self):
        super().__init__()
        self.inventories, self.maps = [], []
        self.invalid = None

    def __call__(self, prompt, **kw):
        if "images" in kw:
            return super().__call__(prompt, **kw)
        head, raw = prompt.split("\n材料\n", 1)
        data = json.JSONDecoder().raw_decode(raw)[0]
        if ontology_scope.SCOPE in head:
            self.inventories.append(data)
            points = data["passages"]

            def ids(label):
                return [int(k) for k, v in points.items() if v["text"] == label]

            groups = [ids("归还")[0], ids("出借")[0]]
            first, other = ids("凭证")
            label = ids("复核期限")[0]

            def item(g, i):
                return {"group": g, "name": i, "input": "原始记录", "result": "核实结论"}

            decisions = [
                {"label": "归还复核", "goal": "核实归还登记", "elements": [item(groups[0], label), item(groups[0], first)]},
                {"label": "出借核验", "goal": "核实出借记录", "elements": [item(groups[1], other)]},
            ]
            excluded = set(map(int, points)) - {*groups, first, other, label}
            if extra := ids("借用条款"):
                excluded.remove(extra[0])
                decisions[-1]["elements"].append(item(groups[1], extra[0]))
            if self.invalid == "missing":
                decisions.pop()
            if self.invalid == "forged":
                decisions[0]["elements"][0]["nameText"] = "原文没有此词"
            return answer(prompt, {"decisions": decisions, "excluded": [{"ids": sorted(excluded), "reason": "标题"}]})
        if ontology_impact.MAP in head:
            self.maps.append(data)
            ids = list(map(int, data["topics"]))
            rows = [{"topic": i, "element": 1, "evidence": 1, "impact": "refine",
                     "scope": "general", "confidence": "high", "reason": "原文明确适用期限",
                     "proposal": "不能把模型改写的 99 天当成依据"} for i in ids]
            if self.invalid == "example":
                rows.append({**rows[0], "evidence": 2, "scope": "example"})
            if self.invalid == "map":
                ids.pop()
            if self.invalid == "location":
                rows[0]["evidence"] = 999
            return answer(prompt, {"covered": ids, "elements": list(map(int, data["elements"])), "matches": rows})
        if ontology_impact.REVIEW in head:
            return answer(prompt, {"covered": list(map(int, data["rules"])), "compatible": False, "reason": "期限冲突"})
        raw, receipt = super().__call__(prompt, **kw)
        if selection.READ in head:
            obj = json.loads(raw)
            first = data["passages"]["1"]["text"]
            if first == "阅读范围" and selection.INVENTORY in head:
                obj["inventory"] = True
            if first in (cp.OLD, cp.NEW, cp.DISPUTE) or first.startswith("假设"):
                obj.update(credibility="high")
                obj["points"][0].update(quote=first, kind="rule")
            if first == cp.OLD and self.invalid == "example":
                obj["credibility"] = "medium"
                obj["points"].append({"id": 2, "kind": "exception", "quote": data["passages"]["2"]["text"],
                                      "finding": "培训示例不能推广"})
                obj["topics"][0]["support"].append(2)
            if first.startswith("另一项"):
                obj["credibility"] = "high"
                obj["points"][0].update(kind="rule", quote=first)
                obj["topics"][0].update(type="constraint", title="核验时限")
            if first.startswith("假设"):
                obj["topics"][0].update(type="case", title="仅限个案")
            return answer(prompt, obj)
        return raw, receipt


class OntologyStudy(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.fx.mock.side_effect = self.model = Model()
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="1",
                                     KOWIKI_STUDY_CHECKPOINT_SECONDS="600", KOWIKI_STUDY_WORKERS="1"))
        self.root = self.fx.study

    def test_agent_recognizes_layout_and_groups_several_elements_in_one_decision(self):
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                folder = self.fx.tmp / str(reverse)
                self.fx.put("普通资料.xlsx", workbook(reverse))
                self.fx.put("A.txt", cp.OLD)
                self.fx.put("B.txt", "用途待定")
                self.model.roles["用途待定"] = "unclear"
                registered = self.fx.register("--agent-name", "核验", folder=folder)
                result = self.fx.learn(folder=folder)
                self.assertEqual(result["route"]["mode"], "knowledge")
                self.assertEqual(result["status"], "needs_examples")
                self.assertEqual(result["agent"], registered["agent"])
                self.assertFalse((folder / "ability").exists())
                pointer = result["ontology"]
                self.assertEqual([pointer[k] for k in ("groups", "elements", "decisions", "withRules", "notCovered")],
                                 [2, 3, 2, 1, 2])
                snapshot = self.fx.call("ontology", "--element", "凭证", "--graph", folder=folder)
                self.assertEqual(snapshot["ontology"], pointer)
                self.assertEqual(len(snapshot["graph"]["decisions"]), 2)
                self.assertEqual({r["group"] for r in snapshot["elements"]}, {"归还", "出借"})
                origin = snapshot["elements"][0]["sources"][0]
                self.assertEqual(origin["groupLocation"], "原表!B3" if reverse else "原表!A3")
                self.assertEqual(origin["location"], "原表!A4" if reverse else "原表!B4")
                self.assertIn(cp.OLD, str(snapshot["graph"]))
                self.assertNotIn("99 天", str(snapshot["graph"]))
                traced = self.fx.call("impact", folder=folder)
                self.assertEqual(traced["ontology"], pointer)
                self.assertEqual(traced["references"][0]["direct"], [snapshot["elements"][0]["decision"]])
                for name in ("impact.json", "ontology-draft.json", "proposed.patch.yaml", "ontology-draft.yaml"):
                    data = sources.read_mapping(folder / "knowledge/derived" / name)
                    self.assertEqual(data["ontology"], pointer)
                    if name == "ontology-draft.yaml":
                        self.assertTrue(learning.preview_definition(data["study"])[0]["review_required"])
                impact = load(folder / result["ontologyFiles"] / "impact.json")
                citation = impact["elements"][0]["matches"][0]
                self.assertTrue((folder / citation["topicPage"]).is_file())
                self.assertTrue((folder / citation["sourcePage"]).is_file())
                self.fx.mock.reset_mock()
                self.assertEqual(self.fx.learn(folder=folder)["ontology"], pointer)
                self.fx.mock.assert_not_called()

    def test_explicit_scope_alone_then_no_inferred_ability(self):
        path = self.fx.put("A.xlsx", workbook())
        enrolled = self.fx.call("init", "--elements", path, "--summary")
        self.assertIn("agent", enrolled)
        self.fx.mock.assert_not_called()
        result = self.fx.learn()
        self.assertEqual((result["ontology"]["elements"], result["ontology"]["supported"]), (3, 0))
        self.assertFalse(self.model.maps)
        self.assertFalse(self.fx.call("checkpoint")["trials"])

    def test_correction_and_conflict_retain_evidence_in_pinned_older_graph(self):
        table = self.fx.put("A.xlsx", workbook())
        for name, text in (("B", cp.OLD), ("C", cp.NEW), ("D", cp.DISPUTE)):
            self.fx.put(name + ".txt", text)
        self.assertEqual(self.fx.register("--elements", table)["registered"]["materials"], 4)
        result = self.fx.call("learn", "--allow-dsh", "--summary")
        history = self.fx.call("checkpoint", "--list")["rows"]
        versions = {row["covered"]: row["id"] for row in history}
        views = [self.fx.call("ontology", "--element", "复核期限", "--graph", "--at", versions[i])
                 for i in (1, 2, 3, 4)]
        self.assertEqual([r["ontology"]["withRules"] for r in views], [0, 1, 1, 0])
        self.assertIn(cp.OLD, str(views[1]["graph"]))
        self.assertIn(cp.NEW, str(views[2]["graph"]))
        self.assertNotIn(cp.OLD, str(views[2]["graph"]))
        self.assertEqual(result["ontology"]["conflicts"], 1)
        self.assertNotIn(cp.NEW, str(views[3]["graph"]))
        self.assertEqual({r["evidence"]["quote"] for r in views[3]["elements"][0]["matches"]}, {cp.NEW, cp.DISPUTE})

    def test_interruption_leaves_previous_head_and_reuses_turns(self):
        self.fx.put("A.xlsx", workbook())
        self.fx.put("B.txt", cp.OLD)
        self.fx.register("--goal", "核实记录")
        self.model.invalid = "map"
        with self.assertRaisesRegex(ValueError, "全部主题"):
            self.fx.call("learn", "--allow-dsh", "--summary")
        self.assertEqual(self.fx.call("ontology")["ontology"]["topics"], 1)
        counts = len(self.model.chunks), len(self.model.inventories), len(self.model.wikis)
        self.model.invalid = None
        self.assertEqual(self.fx.call("learn", "--allow-dsh", "--summary")["ontology"]["withRules"], 1)
        self.assertEqual((len(self.model.chunks), len(self.model.inventories), len(self.model.wikis)), counts)
        path = next((self.root / "checkpoints/ontology-study/turns").glob("*.json"))
        save(path, {})
        with self.assertRaisesRegex(ValueError, "原始答复"):
            self.fx.call("learn", "--allow-dsh", "--summary")

    def test_attach_elements_in_current_session_after_knowledge_is_ready(self):
        from kowiki.agent import host

        self.fx.put("A.txt", cp.OLD)
        path = self.fx.tmp / "清单.xlsx"
        path.write_bytes(workbook())
        collection.register(self.root, [self.fx.root], goal="核验", ontology_study=False)

        def exchange(prompt, images, timeout):
            return self.model(prompt, timeout=timeout)[0].encode()

        with patch.object(host, "_files", exchange):
            self.fx.call("learn", "--host", "--summary")
            seen = len(self.model.chunks)
            result = self.fx.call("learn", "--host", "--elements", path, "--summary")
        self.assertTrue(result["done"])
        self.assertEqual(result["result"]["ontology"]["withRules"], 1)
        self.assertEqual(len(self.model.chunks), seen)
        self.fx.mock.assert_not_called()

    def test_legacy_adds_only_dsh_scope_and_impact_turns(self):
        self.fx.put("A.txt", cp.OLD)
        path = self.fx.tmp / "原件.xlsx"
        path.write_bytes(workbook())
        collection.register(self.root, [self.fx.root], goal="核验", ontology_study=False)
        self.fx.learn()
        protected = ("intake.json", "route.json", "knowledge/derived/learning.json", "knowledge/wiki/overview.md")
        before = [(self.root / f).read_bytes() for f in protected]
        count = len(self.model.chunks), len(self.model.wikis), self.model.images
        cp_id = self.fx.call("checkpoint")["checkpoint"]["id"]
        result = self.fx.learn("--elements", path)
        self.assertEqual(result["ontology"]["withRules"], 1)
        self.assertEqual((len(self.model.chunks), len(self.model.wikis), self.model.images), count)
        self.assertEqual([(self.root / f).read_bytes() for f in protected], before)
        self.assertNotIn("ontology", self.fx.call("checkpoint", "--at", cp_id)["checkpoint"])
        self.fx.mock.reset_mock()
        self.assertEqual(self.fx.learn("--elements", path)["ontology"], result["ontology"])
        self.fx.mock.assert_not_called()
        path.write_bytes(workbook(True))
        with self.assertRaisesRegex(ValueError, "不同的要素"):
            self.fx.learn("--elements", path)

    def test_resume_rechecks_attached_inventory_bytes_without_a_model_call(self):
        self.fx.put("A.txt", cp.OLD)
        self.fx.register()
        self.fx.learn()
        path = self.fx.tmp / "原件.xlsx"
        path.write_bytes(workbook())
        self.fx.learn("--elements", path)
        original, = (self.root / "checkpoints/element-sources").iterdir()
        original.write_bytes(workbook(True))
        self.fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "原始快照"):
            self.fx.learn()
        self.fx.mock.assert_not_called()

    def test_scope_omission_and_invented_text_cannot_create_a_checkpoint(self):
        for invalid in ("missing", "forged"):
            self.model.invalid = invalid
            self.fx.put("A.xlsx", workbook())
            folder = self.fx.tmp / invalid
            self.fx.register(folder=folder)
            with self.assertRaisesRegex(ValueError, "漏掉|连续原文"):
                self.fx.learn(folder=folder)
            self.assertIsNone(checkpoint_store.latest(Session(folder)))

    def test_studio_syncs_the_same_non_executable_projection(self):
        self.fx.put("A.xlsx", workbook())
        self.fx.put("B.txt", cp.OLD)
        team = "team-harness"
        key = self.fx.register("--agent-name", "核对归还")["agent"]["id"]
        store = Store(self.fx.tmp / "work")
        actor = Actor("开发甲", "developer", (team,))
        self.assertEqual(handoff.Study(self.root, team).open(store, actor, False, lambda: actor), key)
        report = self.fx.learn()
        view = service.write(store, {"op": "syncStudy", "id": key}, actor, False, lambda: actor)
        self.assertEqual(view["id"], key)
        self.assertEqual(view["learning"]["trials"], [])
        self.assertEqual(view["learning"]["ontology"]["digest"], report["ontology"]["digest"])
        self.assertIn(cp.OLD, view["learning"]["ontology"]["items"][0]["rules"])
        with store.connection() as db:
            draft = repository.load(db, key, actor, False)
        project = bridge.template_project(draft, "draft", "核对归还")
        cards = definitions._cards(model.editable_template(project), None)
        self.assertEqual(draft["items"], cards)
        self.assertEqual(draft["componentHash"], sources.fingerprint([cards, draft["intake"]]))
        self.assertEqual(len(draft["learned"]["decisions"]), 2)
        self.assertFalse(store.projects())

    def test_recognized_scope_informs_ability_but_never_the_blind_turn(self):
        self.fx.pair()
        self.fx.put("C.txt", cp.OLD)
        self.fx.put("D.xlsx", workbook(True))
        self.fx.register("--agent-name", "核实借还")
        result = self.fx.learn()
        self.assertEqual(result["route"]["mode"], "ability")
        session = collection.ability(Session(self.root))
        self.assertEqual(session.manifest["elementRefs"], ["doc4@1"])
        self.assertTrue(any(cp.OLD in row["quote"] for item in session.manifest["checkpointOntology"]["items"]
                            for row in item["rules"]))
        self.assertTrue(self.model.blind)
        self.assertNotIn("checkpointOntology", str(self.model.blind))
        self.assertNotIn("复核期限", str(self.model.blind))
        session.visual = {"rows": [
            {"source": "doc4@1/image:1", "state": "read", "role": "reference", "observation": "清单原图"},
            {"source": "doc3@1/image:1", "state": "read", "role": "reference", "observation": "规范原图"},
        ]}
        self.assertFalse(any(key.startswith("doc4@1/") for key in session.citable))
        self.assertIn("doc3@1/image:1", session.citable)
        induction = [a.args[0] for a in self.fx.mock.call_args_list if "归纳需要业务权衡" in a.args[0]]
        self.assertTrue(any("checkpointOntology" in prompt and "复核期限" in prompt for prompt in induction))

    def test_same_passage_interface_for_non_tabular_scope_and_mixed_evidence(self):
        self.fx.put("A.txt", "阅读范围\n归还\n复核期限\n凭证\n出借\n凭证")
        self.fx.put("B.txt", cp.OLD + "\n培训示例中采用了九日，不适用于通用业务。")
        self.model.invalid = "example"
        self.fx.register()
        summary = self.fx.learn()["ontology"]
        self.assertEqual((summary["withRules"], summary["examples"], summary["verifySource"]), (1, 1, 1))
        full = self.fx.call("ontology", "--element", "复核期限", "--graph")
        item, = full["elements"]
        self.assertEqual(item["sources"][0]["location"], "line:3")
        self.assertEqual(item["rules"], [cp.OLD])
        self.assertNotIn("九日", str(full["graph"]))
        self.assertNotIn("99 天", str(full["graph"]))

    def test_case_and_cross_topic_conflicts_do_not_become_rules(self):
        self.fx.put("A.xlsx", workbook())
        self.fx.put("B.txt", cp.OLD)
        self.fx.put("C.txt", "假设应当次日核实凭证。")
        self.fx.put("D.txt", "另一项规定要求 45 天复核。")
        self.fx.register()
        pointer = self.fx.call("learn", "--allow-dsh", "--summary")["ontology"]
        self.assertEqual((pointer["conflicts"], pointer["withRules"], pointer["examples"]), (1, 0, 1))
        final = self.fx.call("ontology", "--element", "复核期限", "--graph")
        row, = final["elements"]
        self.assertTrue(row["conflict"])
        self.assertFalse(row["supported"])
        self.assertNotIn(cp.OLD, str(final["graph"]))
        self.assertEqual({m["status"] for m in row["matches"]}, {"review", "example"})

    def test_never_promote_model_suggestions_cases_images_or_unverified_sources(self):
        match = dict(impact="refine", scope="general", confidence="high", evidence=1, reason="判定", proposal="改写")
        source = dict(kind="rule", credibility="high", role="reference", priorPage=False, sourceType="constraint")
        for change, evidence in ((dict(impact="new"), {}), (dict(scope="uncertain"), {}),
                                 (dict(confidence="medium"), {}), ({}, dict(visual="第 1 页")),
                                 ({}, dict(role="history")), ({}, dict(role="input")), ({}, dict(role="unclear")),
                                 ({}, dict(kind="exception")), ({}, dict(kind="fact")), ({}, dict(priorPage=True)),
                                 ({}, dict(credibility="low")), ({}, dict(sourceType="case"))):
            with self.subTest(change=change, evidence=evidence):
                topic = dict(topic="t", title="规定", change="new", type="constraint", unresolved=False,
                             caution=False, evidence=[{**source, **evidence}])
                actual = ontology_impact._match({**match, **change}, topic, {"id": "e"})
                self.assertNotEqual(actual["status"], "applied")

    def test_add_to_pre_checkpoint_wiki_and_reject_swapped_source_index(self):
        self.fx.put("A.txt", cp.OLD)
        path = self.fx.tmp / "原件.xlsx"
        path.write_bytes(workbook())
        collection.register(self.root, [self.fx.root], ontology_study=False)
        self.fx.learn()
        old = self.fx.tmp / "更早批次"
        shutil.copytree(self.root, old, ignore=shutil.ignore_patterns("checkpoints"))
        self.assertEqual(self.fx.learn("--elements", path, folder=old)["ontology"]["withRules"], 1)
        self.assertTrue(self.fx.call("ontology", folder=old)["ontology"]["elements"])
        index = self.root / "knowledge/derived/learning.json"
        content = load(index)
        content["files"][0]["role"] = "history"
        save(index, content)
        self.fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "索引"):
            self.fx.learn("--elements", path)
        self.fx.mock.assert_not_called()

    def test_agent_can_carry_one_group_across_passage_windows(self):
        self.fx.put("A.txt", "\n".join(f"原文{i}" for i in range(1, 99)))
        self.fx.register()
        s = Session(self.root)

        def respond(prompt, **kw):
            data = json.JSONDecoder().raw_decode(prompt.split("\n材料\n", 1)[1])[0]
            passages = data["passages"]
            if "0" in passages:
                self.assertEqual(passages["0"]["source"], "doc1@1/line:96")
                return answer(prompt, {"decisions": [{"label": "核对", "goal": "核对凭证", "elements": [
                    {"group": 0, "name": 1, "aliases": [2], "input": "原件", "result": "结果"},
                ]}], "excluded": []})
            return answer(prompt, {"decisions": [], "carry": 96, "excluded": [
                {"ids": list(range(1, 96)), "reason": "不是判断范围"},
            ]})

        self.fx.mock.side_effect = respond
        items, pins = ontology_scope.extract(s, ontology_scope.documents(s, s.manifest["files"]))
        self.assertEqual(len(pins), 2)
        self.assertEqual(items[0]["sources"][0]["groupLocation"], "line:96")
        self.assertEqual(items[0]["sources"][0]["location"], "line:97")
        self.assertEqual(items[0]["aliases"], ["原文98"])

    def test_multiple_named_inventories_define_one_initial_scope(self):
        a, b = self.fx.tmp / "甲.txt", self.fx.tmp / "乙.txt"
        a.write_text("阅读范围\n归还\n复核期限\n凭证\n出借\n凭证", encoding="utf-8")
        b.write_text(a.read_text(encoding="utf-8") + "\n借用条款", encoding="utf-8")
        self.fx.call("init", "--elements", a, "--elements", b)
        result = self.fx.learn()["ontology"]
        self.assertEqual((result["elements"], result["rows"]), (4, 7))
        self.assertNotIn("newElements", result)
        self.assertEqual(self.fx.call("ontology", "--element", "借用条款")["elements"][0]["sources"][0]["file"],
                         b.name)

    def test_later_inventory_proposes_new_boundary_without_changing_prior_coverage(self):
        first = "阅读范围\n归还\n复核期限\n凭证\n出借\n凭证"
        self.fx.put("A.txt", first)
        self.fx.put("B.txt", first + "\n借用条款")
        self.fx.register()
        report = self.fx.learn()
        self.assertEqual(report["ontology"]["elements"], 3)
        self.assertEqual(report["ontology"]["newElements"], 1)
        result = self.fx.call("ontology", "--graph")
        self.assertNotIn("借用条款", str(result["graph"]))
        self.assertEqual(result["scopeReview"][0]["name"], "借用条款")
        self.assertFalse(self.model.maps)

    def test_existing_human_impact_report_survives_and_auto_copy_is_idempotent(self):
        self.fx.put("A.xlsx", workbook())
        self.fx.put("B.txt", cp.OLD)
        self.fx.register()
        original = self.fx.learn()
        target = self.root / original["ontologyFiles"] / "impact.json"
        target.write_text("用户原有分析", encoding="utf-8")
        self.fx.mock.reset_mock()
        report = self.fx.learn()
        self.assertNotEqual(report["ontologyFiles"], original["ontologyFiles"])
        self.assertEqual(target.read_text(encoding="utf-8"), "用户原有分析")
        path = self.root / report["ontologyFiles"]
        self.assertEqual(load(path / "impact.json")["ontology"], original["ontology"])
        self.assertEqual(self.fx.learn()["ontologyFiles"], report["ontologyFiles"])
        self.fx.mock.assert_not_called()

    def test_late_scope_sees_confirmations_from_intermediate_checkpoints(self):
        for i in range(3):
            self.fx.put(str(i) + ".txt", "归还后统一复核。\n附件 " + str(i))
        self.fx.register()
        self.fx.learn()
        table = self.fx.tmp / "范围.xlsx"
        table.write_bytes(workbook())
        self.fx.learn("--elements", table)
        topic = self.model.maps[0]["topics"]["1"]
        self.assertEqual(len(topic["evidence"]), 3)
        self.assertTrue(all("file" not in p and "sha256" not in p for p in topic["evidence"].values()))

    def test_misaddressed_evidence_cannot_replace_a_valid_scope(self):
        self.fx.put("A.xlsx", workbook())
        self.fx.put("B.txt", cp.OLD)
        self.fx.register()
        self.model.invalid = "location"
        with self.assertRaisesRegex(ValueError, "对应原文"):
            self.fx.call("learn", "--allow-dsh")
        snapshot = self.fx.call("ontology", "--graph")
        self.assertEqual(snapshot["ontology"]["withRules"], 0)
        self.assertNotIn(cp.OLD, str(snapshot["graph"]))
