"""Synthetic study, no HTTP host or model service. Include the same history as the decision examiner."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation

from kowiki import registry
from kowiki.agent import definition, dsh, projection
from kowiki.agent.authoring import (
    cards, checkpoint_query, checkpoints, evolution, induction, interview, knowledge, pipeline, review,
)
from kowiki.agent.authoring.__main__ import summary
from kowiki.agent.authoring.candidate import candidate
from kowiki.agent.authoring.evolution import learning
from kowiki.agent.authoring.session import Session, start
from kowiki.quality import cli, evolution_cli, ontology_replay
from kowiki.tests import test_decision_cases as decision
from kowiki.tests.test_evolution import ANSWER, D, D2, POINT, SECOND, edit, entity, new_field, sample
from kowiki.tests.test_growth import HISTORY, TABLE
from kowiki.tests.test_native_inputs import binary, page


def modification(label="合同凭证"):
    return [edit("modify", "object", ["business.loan"], dict(id="business.loan", label=label))]


class Learner(decision.Reader):
    scans = None
    next_values = None

    def answer(self, p):
        if "请对已有 Agent 进行本体复查" in p:
            return {"evolution": self.scans or [edit("add", "object", [], entity("+1", "签收回单"))]}
        result = super().answer(p)
        if "你负责向专家请教" in p:
            result["evolution"] = modification("租约条款")
        if "仅将本次 DORA" in p:
            result["evolution"] = modification()
        if "逐个范围给出可复核" in p:
            counts = self.next_values.pop(0) if self.next_values else [5, 3]
            fields = json.loads(self.prompts[-1].split("\n材料\n")[1])["outputs"]
            result["answers"]["C1"]["values"] = {k: decision.fact(counts[int(k[1:])-1]) for k in fields}
        return result


def study(root, reader):
    loan, text, pptx, topics = (root / k for k in ("清单.csv", "承诺.txt", "成品.pptx", "要素.txt"))
    slides = Presentation()
    page(slides, decision.TITLE + "\n" + decision.BLOCK)
    pptx.write_bytes(binary(slides))
    text.write_text(HISTORY)
    loan.write_text(TABLE)
    topics.write_text("归还管理\n跟进")
    folder = root / "learn"
    start(folder, "逐项核对借还", [loan], [text, pptx], elements=[topics], hold=["out1@1/line:2"])
    source = Session(folder, invoke=reader)
    initial = pipeline.advance(source)
    if initial.get("waiting"):
        for k in "DORA":
            interview.record(source, "chase", k, "签收凭证必须留存", simulated=False, by="专家")
    final = pipeline.advance(source)
    return source, initial, final


class PairedStudy(unittest.TestCase):
    def test_evolution_binds_recalculated_requirements_and_keeps_trial_scope_on_import(self):
        from kowiki.builder import handoff
        from kowiki.tests import test_record_learning as records

        class Proposer(records.PairedFake):
            def answer(self, prompt):
                result = super().answer(prompt)
                if "你负责向专家请教" in prompt or "仅将本次 DORA" in prompt:
                    result["evolution"] = modification()
                return result

        root = Path(self.enterContext(TemporaryDirectory()))
        table, history = root / "借出.csv", root / "清单.txt"
        table.write_text(records.INPUT, encoding="utf8")
        history.write_text(records.HISTORY, encoding="utf8")
        start(root / "study", "借还核对", [table], [history])
        session = Session(root / "study", invoke=Proposer())
        initial = pipeline.advance(session)
        interview.record(session, "chase", interview.NOTE, "按三件分界。", by="甲", simulated=False, trial_only=True)
        status = pipeline.advance(session)
        self.assertEqual(status["recordLearning"]["revised"]["matchedCells"], 4)
        self.assertTrue(status["corrections"]["trialOnly"])
        self.assertTrue(status["evolution"][-1]["evidence"][0]["trialOnly"])
        for version, result in (("contrasted", initial), ("revised", status)):
            base = cards.from_project(pipeline.projection(session, version))
            preview = evolution.preview(base, result["evolution"][-1])
            self.assertNotIn("blocked", preview)
            self.assertEqual(preview["changes"][0]["after"]["label"], "合同凭证")

        copy = root / "copy"
        copy.mkdir()
        handoff._records(session, copy)
        restored = pipeline.describe(Session(copy), status["done"], verified_import=True)
        for field in ("evolution", "recordLearning", "corrections"):
            self.assertEqual(restored[field], status[field])
        self.assertFalse((copy / "calls").exists())


class IndependentStudy(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.reader = Learner()
        self.enterContext(patch.object(dsh, "run", self.reader))
        self.source, self.contrasted, self.final = study(self.root, self.reader)
        self.ident = self.final["evolution"][-1]["id"]

    def run_cli(self, step, *params):
        argv = ["evolution", step, "--dir", str(self.source.path), *map(str, params)]
        return cli.execute(cli.arguments().parse_args(argv))

    def approve(self, pin, *extra):
        return self.run_cli("approve", "--proposal", self.ident, "--confirmed", "--by", "专家",
                            "--reason", "按签收核对", "--replay", pin, *extra)

    def test_current_session_owns_proposals_and_all_replay_turns(self):
        from kowiki.agent import host

        def exchange(prompt, images, timeout):
            self.assertFalse(images)
            return self.reader(prompt, timeout=timeout)[0].encode()

        with (patch.object(host, "_files", exchange),
              patch.object(dsh, "run", side_effect=AssertionError("unexpected adapter"))):
            self.assertTrue(self.run_cli("propose", "--host")["proposals"])
            result = self.run_cli("replay", "--proposal", self.ident, "--host")
            self.assertEqual(result["status"], "passed")
            self.assertEqual(result["runs"][0]["compared"], 2)
            self.assertEqual(self.run_cli("list")["version"], 0)

    def test_automatic_proposals_pinned_questions_and_stale_previous_turn(self):
        self.assertEqual(self.contrasted["evolution"], self.final["evolution"][:1])
        compact = summary(self.source, self.final)
        self.assertEqual(compact["evolutionCounts"]["object"]["modify"], 2)
        self.assertNotIn("evolution", compact["interview"])
        self.assertEqual(self.final["evolution"][1]["evidence"][0]["quote"], "签收凭证必须留存")
        self.assertNotIn("封存金标", str(self.reader.prompts))
        self.assertEqual(self.source.verified_turn("distill")["evolution"], modification())
        result = self.run_cli("list")
        stale, active = result["proposals"]
        self.assertIn("本体已变化", stale["preview"]["blocked"])
        self.assertEqual(active["preview"]["affected"], {"before": [decision.KEY], "after": [decision.KEY]})
        with self.assertRaisesRegex(ValueError, "授权"):
            self.run_cli("replay", "--proposal", self.ident)
        with self.assertRaisesRegex(ValueError, "回放"):
            self.approve("forged")

    def test_reviewed_branch_replays_follow_up_without_replacing_first_version(self):
        with self.assertRaisesRegex(ValueError, "补访"):
            self.run_cli("list", "--reviewed")

        class FollowUp(Learner):
            def answer(self, prompt):
                if "为每项访谈设计能推翻" in prompt:
                    return {"rules": [{"decision": "chase", "pending": "尚未说明双方凭证不一致时的处理"}]}
                result = super().answer(prompt)
                if "你负责向专家请教" in prompt:
                    result.update(sessions=[], evolution=[])
                if "你正在审阅一份" in prompt:
                    result["sessions"] = [dict(decision="chase", case="签收条件", focus="以什么为准", impact="凭证")]
                return result

        folder = self.root / "second"
        folder.mkdir()
        self.source, _, _ = study(folder, FollowUp())
        expected = self.source.get("context-revised")["selection"]
        review.challenge(self.source, None, assessment={"selection": expected, "pages": [], "headers": {}, "evidence": []})
        rect = review.workspace(self.source)
        interview.record(rect, "chase", "dialogue", "应以双方留存的签收凭证为准", simulated=False, by="核对人")
        review.finish(self.source)
        self.assertIn("correctionReplay", rect.get("progress"))
        self.assertIn("pending", rect.get("corrections")["rules"][0])
        branch = self.run_cli("list", "--reviewed")
        self.assertEqual(branch["base"], "reviewed")
        row, = branch["proposals"]
        self.assertEqual(row["status"], "pending")
        self.assertEqual(row["proposal"]["evidence"][0]["quote"], "应以双方留存的签收凭证为准")
        self.ident = row["proposal"]["id"]
        replay = self.run_cli("replay", "--proposal", self.ident, "--reviewed", "--allow-dsh")
        self.assertEqual(replay["status"], "passed")
        self.approve(replay["id"], "--reviewed")
        self.assertEqual(self.run_cli("list", "--reviewed")["version"], 1)
        self.assertEqual(self.run_cli("list")["version"], 0)
        self.assertEqual(self.run_cli("list")["proposals"], [])
        rect.put("responses", [])
        with self.assertRaisesRegex(ValueError, "已变化"):
            self.run_cli("list", "--reviewed")

    def test_replay_approval_and_new_trial_preserve_frozen_definition_and_answers(self):
        original = self.source.get("revised")
        result = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["runs"][0]["compared"], 2)
        prediction = [p for p in self.reader.prompts if "逐个范围给出可复核" in p]
        self.assertEqual(len(prediction), 2)
        self.assertTrue(all(decision.BLOCK not in p and "签收凭证必须留存" not in p for p in prediction))
        self.assertIn("合同凭证", prediction[-1])
        args = ("--proposal", self.ident, "--replay", result["id"])
        case = self.run_cli("cases", *args, "--run", 1)
        self.assertEqual(case["baseline"], result["runs"][0]["baseline"])
        row, = case["cases"]
        self.assertEqual((row["source"], row["title"]), (decision.CASE["source"], decision.TITLE))
        self.assertEqual(row["expected"][0]["quote"], "归还5件")
        self.assertEqual(row["expected"][0]["previous"]["actual"], decision.fact(5))
        self.assertEqual(row["constraints"][0]["actual"], "8")
        self.assertNotIn("receipts", str(case))
        self.assertNotIn("queries", str(case))
        for number in (0, -1, 2):
            with self.assertRaisesRegex(ValueError, "案例组"):
                self.run_cli("cases", *args, "--run", number)
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.run_cli("cases", "--proposal", self.ident, "--replay", "old", "--run", 1)
        with self.assertRaisesRegex(ValueError, "已变化"):
            self.approve("fake")
        out = self.root / "new.agent.json"
        self.approve(result["id"], "--out", out)
        trial = json.loads(out.read_text())
        definition.verify(trial, pin=result["after"], allow_trial=True)
        self.assertEqual(trial["graph"]["objects"]["business.loan"]["label"], "合同凭证")
        self.assertEqual(trial["status"], "trial")
        self.assertNotIn("签收凭证必须留存", str(trial))
        self.assertEqual(original, self.source.get("revised"))
        self.assertEqual(self.run_cli("list")["version"], 1)
        with self.assertRaisesRegex(ValueError, "复核结论"):
            self.approve(result["id"])
        key, = self.run_cli("propose", "--allow-dsh")["proposals"]
        self.ident = key
        again = self.run_cli("replay", "--proposal", key, "--allow-dsh")
        self.assertEqual(again["before"], trial["digest"])
        self.assertEqual(again["status"], "structural")
        self.assertFalse(again["runs"])
        self.approve(again["id"])
        self.assertEqual(self.run_cli("list")["version"], 2)

    def split_decision(self):
        key, qty = "business.chase", "business.loan.qty"
        self.reader.scans = [
            edit("split", "decision", [key], dict(id=key, label="归还核对", reads=[qty]),
                 dict(id="+1", label="待核登记", description="核对缺少凭据的事项。", reads=[qty]),
                 routes={key+".returned":key, key+".missing":"+1", "relation-business.1":key,
                         "relation-business.2":key, "method-business.chase-method":key,
                         "action-business.chase-a1":key, "function-business.chase-f1":key}),
            edit("add", "relation", [], dict(id="+2", label="凭据", start="+1", target="business.loan", role="input")),
            edit("add", "relation", [], dict(id="+3", label="复核", start="+1", target="business.memo", role="output")),
            edit("add", "function", [], dict(id="+4", label="核对记录", target="+1", functionKind="logic",
                description="按签收记录逐项核对待核数量。", bindings=[{"reads":[qty], "writes":[key+".missing"]}]))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]

    def test_split_decision_replays_original_fields_with_joint_constraint(self):
        self.split_decision()
        report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["status"], "passed")
        self.assertEqual(len(report["runs"]), 1)
        run, = report["runs"]
        self.assertEqual(len(run["targets"]), 2)
        self.assertEqual(run["after"]["constraints"]["match"], 1)
        trial = self.root / "split.agent.json"
        self.approve(report["id"], "--out", trial)
        bundle = json.loads(trial.read_text())
        self.assertEqual(set(bundle["graph"]["decisions"]), set(run["targets"]))
        self.assertEqual(set(bundle["graph"]["decisions"][decision.KEY]["results"]), {"returned"})

    def test_split_with_unobserved_result_branch_is_blocked(self):
        self.split_decision()
        case = deepcopy(decision.CASE)
        del case["expected"]["O2"]
        case["constraints"] = []
        self.reader.next_values = [[5, 3], [5, 3], [5, 99999]]
        with patch.object(decision, "CASE", case):
            result = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(result["status"], "blocked")
        self.assertIn("没有可比", str(result["issues"]))
        self.assertIn([], result["runs"][0]["tested"].values())
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            self.approve(result["id"])

    def test_changed_output_cannot_borrow_another_fields_coverage(self):
        path = decision.KEY + ".missing"
        self.reader.scans = [edit("modify", "property", [path], dict(id=path, description="尚待确认签收的数量"))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        case = deepcopy(decision.CASE)
        del case["expected"]["O2"]
        case["constraints"] = []
        with patch.object(decision, "CASE", case):
            report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["status"], "blocked")
        self.assertIn(path, str(report["issues"]))
        self.assertNotIn(path, report["runs"][0]["tested"][decision.KEY])
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            self.approve(report["id"])

    def test_one_sided_property_addition_replays_same_project_on_both_sides(self):
        self.reader.scans = [edit("add", "property", [],
            dict(id="+1", label="条款类别", owner="business.loan", type="string", description="核对类别"))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        self.reader.next_values = [[5, 3], [7, 1]]
        result = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(result["affected"], {"before":[decision.KEY], "after":[decision.KEY]})
        self.assertEqual(result["runs"][0]["before"]["history"]["match"], 2)
        self.assertEqual(result["status"], "blocked")

    def test_replay_sees_output_identity_object_rules_relations_and_requirements(self):
        self.reader.scans = [
            edit("modify", "object", ["business.memo"], dict(id="business.memo", identity="核对人和签收单号")),
            edit("modify", "relation", ["relation-business.0"], dict(id="relation-business.0", label="凭证归属")),
            edit("add", "function", [], dict(id="+1", target="business.memo", label="核对要求",
                 description="核实签收的具体时间。", functionKind="check", reads=["business.loan.qty"])),
            edit("add", "question", [], dict(id="+2", label="时间如何确认", description="应明确时间来源。",
                                             target=decision.KEY))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        before, after = [p for p in self.reader.prompts if "逐个范围给出可复核" in p]
        for text in ("核对人和签收单号", "凭证归属", "核实签收的具体时间", "应明确时间来源"):
            self.assertNotIn(text, before)
            self.assertIn(text, after)
        self.assertNotIn(decision.BLOCK, after)
        self.assertNotIn("签收凭证必须留存", after)

    def test_conditions_and_neighbor_visible_in_successive_migrations(self):
        link = "relation-business.1"
        self.reader.scans = [
            edit("modify", "relation", [link], dict(id=link, description="仅适用于有效借据")),
            edit("add", "object", [], entity("+1", "担保单")),
            edit("add", "relation", [], dict(id="+2", start="business.loan", target="+1",
                                                 role="relation", label="关联依据", description="限已签收凭据"))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        out = self.root / "next.agent.json"
        self.approve(report["id"], "--out", out)
        graph = json.loads(out.read_text())["graph"]
        prompt = [p for p in self.reader.prompts if "逐个范围给出可复核" in p][-1]
        for text in ("仅适用于有效借据", "限已签收凭据", "担保单"):
            self.assertIn(text, str(graph))
            self.assertIn(text, prompt)
        key, = [k for k, v in graph["objects"].items() if v["label"] == "担保单"]
        self.reader.scans = [edit("modify", "object", [key], dict(id=key, label="登记担保单"))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        expected = {"before": [decision.KEY], "after": [decision.KEY]}
        preview = self.run_cli("list", "--proposal", self.ident)["proposals"][0]["preview"]
        self.assertEqual(preview["affected"], expected)
        self.reader.next_values = [(5, 3), (2, 6)]
        report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["affected"], expected)
        self.assertEqual(report["status"], "blocked")

    def test_added_complex_output_cannot_piggyback_on_scalar_results(self):
        self.reader.scans = [edit("add", "property", [],
            new_field("+1", decision.KEY, "逾期清单", type="array", unit=""))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["status"], "blocked")
        self.assertIn("复合结果", str(report["issues"]))
        self.assertEqual(len(report["unsupported"]), 1)
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            self.approve(report["id"])

    def test_final_checkpoint_contains_both_proposals_outside_trial(self):
        checkpoints.paired(self.source, once=False, allow_images=False)
        args = SimpleNamespace(start=0, case="batch", at=None, list=False, history=False)
        detail = checkpoint_query.query(self.source, args)
        self.assertEqual(detail["evolution"], self.final["evolution"])
        self.assertNotIn("签收凭证必须留存", str(detail["rows"]))

    def test_two_prior_decisions_cannot_claim_the_same_merged_result(self):
        project = sample()
        project["decisions"][D2]["results"]["ok"] = deepcopy(project["decisions"][D]["results"]["answer"])
        items = cards.from_project(project)
        ops = [edit("merge", "decision", [D, D2], dict(id=D, label="合并核对")),
               edit("merge", "property", [ANSWER, D2 + ".ok"], dict(id=ANSWER)),
               edit("merge", "relation", [SECOND, "relation-business.4"], dict(id=SECOND)),
               edit("merge", "relation", ["relation-business.3", "relation-business.5"], dict(id="relation-business.3")),
               edit("delete", "relation", ["relation-business.6"])]
        plan = evolution.plan(items, evolution.propose(items, ops, [POINT]))
        before = definition.seal(agent_id="check", name="核对", edition="1.0.0", goal="签收核对",
            graph=projection.portable_graph(project), ontology=project["modules"], delivery={})
        after = evolution_cli._compile(project, before, plan["items"], 1)
        prompts = len(self.reader.prompts)
        report = ontology_replay.run(before, after, plan, self.source, self.root / "merge")["summary"]
        self.assertEqual(report["status"], "blocked")
        self.assertIn("多个决策", str(report["issues"]))
        self.assertEqual(len(self.reader.prompts), prompts)

    def test_added_output_only_checks_new_fields_and_joint_limits(self):
        self.reader.scans = [edit("add", "property", [], new_field("+1", decision.KEY, "存量", unit="件"))]
        self.ident, = self.run_cli("propose", "--allow-dsh")["proposals"]
        self.reader.next_values = [[4, 4, 8]] * 3
        original = self.reader.answer

        def read(prompt):
            if "你只负责从历史成品" in prompt:
                row = deepcopy(decision.CASE)
                row["constraints"] = []
                if "O3" in json.loads(self.reader.prompts[-1].split("\n材料\n")[1])["outputs"]:
                    row["expected"]["O3"] = {"value": 8, "quote": "存量共8件"}
                return {"cases": [row], "gaps": []}
            return original(prompt)

        with patch.object(self.reader, "answer", read):
            report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["status"], "passed")
        old, added = report["runs"]
        self.assertEqual(old["before"]["history"], old["after"]["history"])
        self.assertEqual(old["after"]["history"]["mismatch"], 2)
        self.assertEqual(added["after"]["history"], {"total": 1, "match": 1})
        self.assertEqual(added["after"]["constraints"]["total"], 0)
        detail = self.run_cli("cases", "--proposal", self.ident, "--replay", report["id"], "--run", 2)
        field, = detail["cases"][0]["expected"]
        self.assertEqual(field["key"], "O3")
        self.assertIsNone(field["previous"])
        self.assertEqual(field["actual"], decision.fact(8))

    def test_refreshing_after_another_project_benchmark_reuses_only_its_own_input_directory(self):
        class Multiple(Learner):
            def answer(self, prompt):
                if "你只负责从历史成品" in prompt:
                    ref = "out2" if "out2@1" in self.prompts[-1] else "out1"
                    return {"cases": [{**decision.CASE, "source": ref + "@1/slide:1"}], "gaps": []}
                return super().answer(prompt)

        inputs, history = [], []
        for key in ("A", "B"):
            slides = Presentation()
            page(slides, decision.TITLE + "\n" + decision.BLOCK)
            file = self.root / (key + ".pptx")
            file.write_bytes(binary(slides))
            history.append(file)
            source = self.root / (key + ".csv")
            source.write_text(TABLE.replace("R", key))
            inputs.append(source)
        start(self.root / "multi", "逐项核对借还", inputs, history)
        source = Session(self.root / "multi", invoke=Multiple())
        source.manifest["groups"] = {f["ref"]: {"use": "pastOut" if f["role"] == "history" else "pastIn",
                                      "case": f["name"][0]} for f in source.manifest["files"]}
        before = candidate(self.source, name="单据", agent_id="bill", version="1.0.0")
        project = pipeline.projection(self.source, "revised")
        plan = evolution.plan(cards.from_project(project), self.final["evolution"][-1])
        after = evolution_cli._compile(project, before, plan["items"], 1)
        args = before, after, plan, source, self.root / "replay"
        first = ontology_replay.run(*args)
        rerun = ontology_replay.run(*args, reports=[first["artifacts"][-1]["before"]])
        self.assertEqual([r["case"] for r in first["summary"]["runs"]], ["A", "B"])
        self.assertEqual(first["summary"]["status"], "passed")
        self.assertEqual(first["summary"], rerun["summary"])

    def test_completed_rescan_after_rejection_uses_new_model_turn(self):
        self.reader.scans = [edit("delete", "object", ["business.loan"])]
        first, = self.run_cli("propose", "--allow-dsh")["proposals"]
        self.run_cli("reject", "--confirmed", "--proposal", first, "--by", "专家", "--reason", "保留旧凭证")
        self.assertEqual(self.run_cli("propose", "--allow-dsh")["proposals"], [])
        self.reader.scans = [edit("add", "object", [], entity("+1", "新凭证"))]
        turns = len(self.reader.prompts)
        current = self.run_cli("propose", "--allow-dsh")
        self.assertEqual(len(self.reader.prompts), turns + 1)
        self.assertNotIn("保留旧凭证", self.reader.prompts[-1])
        self.assertEqual(current["round"], 3)
        self.assertNotEqual(current["proposals"], [first])
        self.assertEqual(self.run_cli("list", "--proposal", first)["proposals"][0]["status"], "reject")

    def test_model_reply_answer_and_base_tampering_prevent_reconstruction(self):
        for key, change in (
            ("turns/distill", lambda data: data["evolution"][0]["to"][0].update(label="替换定义")),
            ("responses", lambda data: data[0].update(answer="伪造签收证明")),
            ("revised", lambda data: data["base"]["objects"][0].update(label="旧名已变化")),
            ("receipts/distill", lambda data: data["receipt"].update(output_sha256="0" * 64)),
        ):
            with self.subTest(key=key):
                original = self.source.get(key)
                data = deepcopy(original)
                change(data)
                self.source.put(key, data)
                with self.assertRaises(ValueError):
                    self.run_cli("list")
                self.source.put(key, original)
        self.assertEqual(len(self.run_cli("list")["proposals"]), 2)

    def test_new_query_is_exercised_and_cannot_be_rescued_by_a_passing_control(self):
        original = self.reader.answer
        self.reader.next_values = [[5, 3], [4, 4], [5, 3]]

        def read(prompt):
            result = original(prompt)
            if "只回放一项决策" in prompt and "合同凭证" in self.reader.prompts[-1]:
                result["queries"] = [{**decision.QUERY, "sql": "SELECT [A],[B],[C] FROM T1 ORDER BY _row"}]
            return result

        with patch.object(self.reader, "answer", read):
            report = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(report["status"], "blocked")
        autonomous, control = report["runs"]
        self.assertEqual([autonomous["mode"], control["mode"]], ["autonomous", "fixed"])
        self.assertEqual(autonomous["after"]["history"]["mismatch"], 2)
        self.assertEqual(control["after"]["history"]["match"], 2)
        self.assertEqual(autonomous["baseline"], control["baseline"])
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            self.approve(report["id"])

    def test_regression_is_not_hidden_by_unchanged_total(self):
        self.reader.next_values = [(5, 3), (4, 4)]
        result = self.run_cli("replay", "--proposal", self.ident, "--allow-dsh")
        self.assertEqual(result["status"], "blocked")
        self.assertEqual(len(result["issues"]), 2)
        self.assertEqual(result["runs"][0]["after"]["constraints"]["match"], 1)
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            self.approve(result["id"])
        self.assertEqual(self.run_cli("list")["version"], 0)

    def test_one_property_change_reaches_the_end_of_a_large_dependency_chain(self):
        ledgers = [dict(id=f"ledger{i}", label=f"登记簿{i}", description="按单登记。", identity="凭证编号",
                        fields={f"col{j}": [f"数量{j}", "integer", "件"] for j in range(9)}) for i in range(28)]
        steps = []
        for i in range(40):
            owner = ledgers[i % len(ledgers)]["id"]
            checks = [dict(kind="check", label=f"核量{j}", statement="核实该批签收条件及适用范围。" * 6,
                           reads=[owner + f".col{j % 9}"]) for j in range(i, 437, 40)]
            steps.append(dict(id=f"record{i}", label=f"核对凭证{i}", goal="核实入账数量",
                depends=[f"record{i-1}"] if i else [], fields={"result": ["归还", "integer", "件"]},
                inputs=[owner], outputs=[ledgers[(i+1) % len(ledgers)]["id"]],
                method="按原始凭证核对。", functions=checks, actions=[]))
        project = induction.application(dict(base=dict(objects=ledgers, relations=[]), decisions=steps,
                                             guidance="逐项核对凭证"), "登记核对")
        items = cards.from_project(project)
        self.assertIn("ontology", learning.context(items))
        path = "business.ledger0.col0"
        text = "只计已确认的归还数量。"
        op = edit("modify", "property", [path], dict(id=path, description=text))
        plan = evolution.plan(items, evolution.propose(items, [op], [POINT]))
        self.assertEqual([c["id"] for c in plan["changes"]], [path])
        before = definition.seal(agent_id="record", name="登记", edition="1.0.0", goal="登记核对",
            graph=projection.portable_graph(project), ontology=project["modules"], delivery={})
        after = evolution_cli._compile(project, before, plan["items"], 1)
        case = deepcopy(decision.CASE)
        del case["expected"]["O2"]
        case["constraints"] = []
        original = self.reader.answer

        def solve(prompt):
            result = original(prompt)
            if "逐个范围给出可复核" in prompt:
                data = json.loads(self.reader.prompts[-1].split("\n材料\n")[1])
                if data["decision"] == "business.record39" and text in str(data["inputs"]):
                    result["answers"]["C1"]["values"]["O1"] = decision.fact(50)
            return result

        with patch.object(decision, "CASE", case), patch.object(self.reader, "answer", solve):
            result = ontology_replay.run(before, after, plan, self.source, self.root / "chain")
        report = result["summary"]
        self.assertEqual(report["status"], "blocked")
        self.assertEqual(len(report["runs"]), 40)
        issue, = report["issues"]
        self.assertIn("核对凭证39", issue)
        with self.assertRaisesRegex(ValueError, "尚未通过"):
            ontology_replay.verify(result, before, after, plan, self.source, report["id"])

    def test_existing_agent_scan_uses_only_visible_material_and_all_windows(self):
        with self.assertRaisesRegex(ValueError, "授权"):
            self.run_cli("propose")
        items = cards.from_project(pipeline.projection(self.source, "revised"))
        points = list(learning.evidence(self.source))
        self.assertNotIn("封存金标", str(points))
        self.assertNotIn("归还管理", str(points))
        rows = [{**points[0], "quote": "凭证" * 6000} for _ in range(4)]
        calls = []

        def analyze(prompt, **kw):
            data = json.loads(prompt.split("\n材料\n")[1])
            ids = list(map(int, data["evolutionEvidence"]))
            calls.extend(ids)
            last = {**modification()[0], "evidence": ids[-1:]}
            raw = json.dumps({"evolution": [last]})
            return raw, {"input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}

        self.source.invoke = analyze
        scanned = learning.scan(self.source, self.root / "rescan", items, rows)
        self.assertEqual(calls, [1, 2, 3, 4])
        self.assertEqual(scanned["passages"], 4)


class Incremental(unittest.TestCase):
    def test_dora_reindexes_edge_after_same_turn_input_addition(self):
        edge = "relation-business.2"

        class Revised(Learner):
            def answer(self, prompt):
                result = super().answer(prompt)
                if "仅将本次 DORA" in prompt:
                    result["patches"][0]["inputs"] = ["memo"]
                    result["evolution"] = [edit("modify", "relation", [edge], dict(id=edge, label="形成核对单"))]
                return result

        with TemporaryDirectory() as folder:
            source, _, status = study(Path(folder), Revised())
            proposal = status["evolution"][-1]
            self.assertEqual(source.verified_turn("distill")["evolution"][0]["from"], [edge])
            items = cards.from_project(pipeline.projection(source, "revised"))
            change, = evolution.plan(items, proposal)["changes"]
            self.assertEqual(items[edge]["role"], "input")
            self.assertEqual(change["id"], "relation-business.3")
            self.assertEqual(change["before"]["role"], "output")
            self.assertEqual(change["after"]["target"], "business.memo")

    def test_original_number_and_chunk_validation(self):
        items = cards.from_project(sample())
        body = [edit("modify", "object", ["business.form"], dict(id="business.form", label="新凭证"))]
        doc = {"id": "extra", "name": "细则", "scope": "现行", "edition": "一", "sha": "a"*64}
        entries = [{"where": "line:" + str(i), "quote": str(i) + "文" * 19000} for i in (1, 2)]
        proposal = deepcopy(body)

        def model(prompt, **kw):
            data = json.loads(prompt.removeprefix(knowledge.INSTRUCTIONS))
            self.assertIn("business.form.qty", data["ontology"])
            n, = data["passages"].keys()
            raw = json.dumps({"reply": "核对凭证", "tag": "产品文档", "reason": "规定",
                              "support": [int(n)], "changes": [], "evolution": proposal if n == "2" else []})
            return raw, {"input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}

        proposal[0]["evidence"] = [2]
        result = knowledge.learn({}, items, doc, entries, invoke=model)
        packet, = result["evolution"]
        self.assertEqual(packet["evidence"][0]["location"], "line:2")
        self.assertEqual(packet["evidence"][0]["ref"], doc["id"])
        self.assertEqual(packet["operations"], body)
        with self.assertRaisesRegex(ValueError, "原文"):
            learning.packet(items, {"evolution": body}, {2: packet["evidence"][0]})

    def test_empty_and_unknown_cannot_pass(self):
        report = {"cases": []}
        self.assertTrue(ontology_replay.compare(report, report)[-1])
