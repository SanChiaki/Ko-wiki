"""Exercise independent exploration and host-scoped adoption on a synthetic stock report."""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from kowiki.agent import adoption, bindings, cli, definition, delivery, package
from kowiki.agent.authoring import option_study
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests.test_bound_delivery import DONE, INPUT, INSPECT, RECORD, TOOLS, bundle, compute
from kowiki.tests.test_option_decisions import advance, agreed, answers, ask, prepare, spec
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store

CHECK = {"id": "count", "sha256": "6" * 64, "description": "各项与本次实物清点一致"}
PIN = CHECK["id"], CHECK["sha256"]
EXTRA = "计入预报"
QUESTION = "是否已允许将预报计入可用数量？"
YES = {"status": "satisfied", "detail": "与清点逐项一致"}
NO = {"status": "rejected", "detail": "数量与清点不同"}
LACK = {"status": "unproven", "detail": "尚无独立清点记录"}


def trial(*, item=None, **kwargs):
    b = item or bundle(spec())
    return option_study.alternatives(b, pin=b["digest"], scope="试做", request="", **kwargs)


def begin(b, *, inputs=INPUT, tool=compute, checker=None, turns=24):
    run = Run(b, inputs, "试做", pin=b["digest"], allow_trial=True, max_turns=turns,
              result_tools={TOOLS: tool}, result_checks={PIN: checker} if checker else None)
    advance(run, RECORD)
    return run


def try_one(run, msg):
    decision = advance(run, msg)["decision"]
    return advance(run, {"tool": "compute", "decision": decision})["result"]


def submit(run, *keys):
    return advance(run, {"tool": "draft", **({"result": keys[0]} if len(keys) == 1 else {"results": list(keys)})})


def close(run):
    for request in [*INSPECT, DONE]:
        advance(run, request)
    return run.finish()


def count(payload):
    item, = payload["candidates"]
    expected = [int(row["数量"]) for row in payload["inputs"]["lots"]]
    return YES if [row["数量"] for row in item["datasets"]["lots"]] == expected else NO


def coupled():
    cfg = spec()
    decision = cfg["source"]["operation"]["decision"]
    decision["questions"]["cutoff"] = {"prompt": "结算后如何处理？", "answers": ["保留", "排除"]}
    decision["effects"]["basis"]["net"]["cutoff"] = "排除"
    decision["effects"]["basis"]["gross"]["cutoff"] = "保留"
    return bundle(cfg)


class Alternatives(unittest.TestCase):
    def test_host_observations_cannot_rewrite_an_authorized_use_or_observations(self):
        b = trial(use="baseline", method=ask()["answers"], required_trials=[{"measure": EXTRA}])
        run = begin(b)
        before = run.prompt()
        ctx = run.context()
        exposed = ctx["job"]["producer"]["delivery"]
        exposed["method"]["measure"] = EXTRA
        exposed["requiredTrials"].clear()
        ctx["job"]["producer"]["questions"].clear()
        ctx["job"]["outputs"].clear()
        self.assertEqual(before, run.prompt())
        first = try_one(run, ask())
        self.assertFalse(run.accept({"tool": "draft", "result": first})["ok"])
        second = try_one(run, ask(EXTRA))
        self.assertFalse(run.accept({"tool": "draft", "result": second})["ok"])
        submit(run, first)
        run.context()["deliveryProgress"]["chosen"].clear()
        done = close(run)
        self.assertTrue(done["run"]["adoption"]["baseline"])
        self.assertEqual(done["run"]["adoption"]["selected"][0][:16], first)
        self.assertEqual(run.bound.binding, b["delivery"]["binding"])
        compare = begin(trial(use="compare", vary=["measure"]))
        compare.context()["job"]["producer"]["delivery"]["vary"].clear()
        self.assertEqual(compare.bound.pool.cfg["vary"], ["measure"])

    def test_finish_rechecks_working_binding_and_sealed_bundle(self):
        for source in ("working", "sealed"):
            with self.subTest(source=source):
                run = begin(trial(use="baseline", method=ask()["answers"]))
                submit(run, try_one(run, ask()))
                for item in [*INSPECT, DONE]:
                    advance(run, item)
                contract = run.bound.binding if source == "working" else run.bundle["delivery"]["binding"]
                contract["source"]["operation"]["decision"]["adoption"]["method"]["measure"] = EXTRA
                with self.assertRaises(ValueError):
                    run.finish()

    def test_unavailable_observation_does_not_claim_a_method_is_prescribed(self):
        target = {"measure": EXTRA, "cutoff": "排除"}
        run = begin(trial(item=coupled(), use="proposal", required_trials=[target]))
        problem = run.context()["deliveryProgress"]["unavailable"]
        self.assertEqual(problem["source"], "必需试算")
        self.assertFalse(problem["methodQuestions"])
        self.assertEqual(problem["trials"], [{"trial": target, "questions": ["cutoff", "measure"]}])
        candidate = try_one(run, {"tool": "decide", "answers": {**target, "cutoff": "保留"}})
        self.assertFalse(run.accept({"tool": "draft", "result": candidate})["ok"])
        self.assertIn("无法实现", run.steps[-1]["error"])
        self.assertNotIn("可补算", run.steps[-1]["error"])
        self.assertIn(candidate, run.context()["deliveryProgress"]["candidates"])
        advance(run, problem["clarify"])
        self.assertFalse(run.finish()["files"])

    def test_documented_effort_never_invalidates_the_candidate_or_files(self):
        b = trial()
        run = Run(b, INPUT, "试做", pin=b["digest"], allow_trial=True, result_tools={TOOLS: compute})
        advance(run, {**RECORD, "nextEffort": "low"})
        self.assertEqual(run.steps[-1]["nextEffort"], "low")
        key = try_one(run, ask())
        advance(run, {"tool": "inspect", "result": key, "dataset": "lots", "nextEffort": "high"})
        submit(run, key)
        for request in INSPECT:
            advance(run, {**request, "nextEffort": "high"})
            self.assertEqual(run.steps[-1]["nextEffort"], "high")
        advance(run, DONE)
        self.assertFalse(run.finish()["run"]["incomplete"])
        for msg in ({**RECORD, "nextEffort": 1}, {**INSPECT[0], "nextEffort": "other"},
                    {**ask(), "nextEffort": "low"}):
            self.assertEqual(delivery.change(msg, decisions=True, alternatives=True), "invalid")

    def test_unavailable_method_is_a_reason_to_clarify_without_stopping_other_trials(self):
        both = {"measure": EXTRA, "cutoff": "排除"}
        b = trial(item=coupled(), use="baseline", method=both)
        producer = Mock(side_effect=compute)
        run = begin(b, tool=producer)
        progress = run.context()["deliveryProgress"]
        self.assertEqual(progress["unavailable"]["questions"], ["cutoff", "measure"])
        self.assertFalse(run.accept({"tool": "decide", "answers": both})["ok"])
        self.assertEqual(run.steps[-1]["unavailable"], ["cutoff", "measure"])
        producer.assert_not_called()
        alternate = try_one(run, {"tool": "decide", "answers": {**both, "cutoff": "保留"}})
        producer.assert_called_once()
        self.assertFalse(run.accept({"tool": "draft", "result": alternate})["ok"])
        self.assertFalse(run.outputs)
        advance(run, {**progress["unavailable"]["clarify"], "gap": "需核对依据。" * 80})
        self.assertTrue(run.finish()["run"]["incomplete"])

        # An unsupported hypothesis alone must not become a permanent constraint.
        free = begin(trial(item=coupled()))
        self.assertFalse(free.accept({"tool": "decide", "answers": both})["ok"])
        self.assertIn("unavailable", free.context()["deliveryProgress"])
        valid = try_one(free, {"tool": "decide", "answers": {**both, "cutoff": "保留"}})
        self.assertNotIn("unavailable", free.context()["deliveryProgress"])
        submit(free, valid)
        self.assertFalse(close(free)["run"]["incomplete"])

    def test_requested_hypotheses_need_observations_but_neither_fixed_order_nor_publication(self):
        conditions = [ask()["answers"], ask(EXTRA)["answers"]]
        b = trial(use="baseline", check=CHECK, required_trials=conditions)
        for reverse in (True, False):
            checker = Mock(side_effect=count)
            run = begin(b, checker=checker)
            a, z = conditions[::-1] if reverse else conditions
            first = try_one(run, {"tool": "decide", "answers": a})
            self.assertEqual(run.context()["deliveryProgress"]["remainingTrials"], [z])
            self.assertFalse(run.accept({"tool": "draft", "result": first})["ok"])
            checker.assert_not_called()
            second = try_one(run, {"tool": "decide", "answers": z})
            selected, other = (second, first) if reverse else (first, second)
            submit(run, selected)
            saved = close(run)
            self.assertEqual(len(run.bound.snapshot["results"]), 1)
            self.assertEqual([k[:16] for k in run.bound.snapshot["adoption"]["witnesses"]], [selected, other])
            self.assertEqual(len(checker.call_args.args[0]["candidates"]), 1)
            damaged = deepcopy(saved["run"])
            adoption_step = next(s for s in damaged["steps"] if s["tool"] == "draft" and s["ok"])
            adoption_step["adoption"]["witnesses"].reverse()
            with self.assertRaises(ValueError):
                delivery.check_handoff(damaged, saved["project"], saved["review"], run.bound.binding)

        # One observation may cover multiple explicitly requested properties.
        overlapping = trial(item=coupled(), required_trials=[{"cutoff": "排除"}, ask()["answers"]])
        run = begin(overlapping)
        self.assertIn("cutoff", run.context()["deliveryProgress"]["next"])
        rejected = run.accept(ask())
        self.assertFalse(rejected["ok"])
        self.assertIn("cutoff", rejected["result"]["error"])
        self.assertFalse(run.bound.pool.items)
        key = try_one(run, {"tool": "decide", "answers": {"cutoff": "排除", **ask()["answers"]}})
        submit(run, key)
        self.assertEqual(len(set(run.bound.snapshot["adoption"]["witnesses"])), 1)
        self.assertFalse(close(run)["run"]["incomplete"])

    def test_reselect_without_recomputing_or_forcing_exploration(self):
        b = trial()
        host = Mock(side_effect=compute)
        run = begin(b, tool=host)
        earlier = try_one(run, {**ask(), "purpose": "explore"})
        page = {"tool": "inspect", "result": earlier, "dataset": "lots"}
        self.assertEqual(advance(run, page)["rows"][1]["数量"], 38)
        self.assertFalse(run.accept({**page, "offset": -1})["ok"])
        self.assertFalse(run.accept({**page, "file": "docx"})["ok"])
        advance(run, {"tool": "record", "items": [{"id": "more", "label": "核对", "cell": "T1!B2"}]})
        other = try_one(run, ask(EXTRA))
        self.assertNotEqual(other, earlier)
        submit(run, other)
        advance(run, INSPECT[0])
        submit(run, earlier)
        self.assertFalse(run.accept(page)["ok"])
        self.assertFalse(run.accept(DONE)["ok"])
        result = close(run)
        self.assertEqual(host.call_count, 2)
        shot = result["project"]["deliveryPlan"]["snapshot"]
        self.assertEqual(shot["results"][0]["datasets"]["lots"][1]["数量"], 38)
        self.assertFalse(result["run"]["adoption"]["baseline"])
        self.assertEqual(shot["adoption"]["selected"][0][:16], earlier)
        self.assertIn("试算建议", result["run"]["message"])
        followup = Run(b, INPUT, "试做", pin=b["digest"], allow_trial=True, current=result["project"], question="口径？")
        self.assertTrue(followup.bound_chat)
        self.assertFalse(followup.accept(ask())["ok"])
        single = begin(b)
        submit(single, try_one(single, ask()))
        self.assertEqual(len(close(single)["run"]["steps"]), 8)

    def test_goal_may_be_met_by_another_method_but_a_named_method_is_required(self):
        zeros = [(name, data.replace(b",38", b",0")) for name, data in INPUT]
        checker = Mock(side_effect=count)
        b = trial(use="baseline", check=CHECK)
        run = begin(b, inputs=zeros, checker=checker)
        other = try_one(run, {**ask(EXTRA), "purpose": "explore"})
        checker.assert_not_called()
        submit(run, other)
        self.assertTrue(close(run)["run"]["adoption"]["baseline"])
        checker.assert_called_once()
        self.assertEqual(checker.call_args.args[0]["candidates"][0]["options"]["basis"], "gross")
        self.assertNotIn(CHECK["sha256"], begin(b, checker=checker).prompt())
        both = trial(use="baseline", check=CHECK, method=ask()["answers"])
        run = begin(both, inputs=zeros, checker=checker)
        key = try_one(run, ask(EXTRA))
        rejected = run.accept({"tool": "draft", "result": key})
        self.assertFalse(rejected["ok"])
        self.assertIn("指定方法", rejected["result"]["error"])
        checker.assert_called_once()
        self.assertFalse(run.outputs)
        submit(run, try_one(run, ask()))
        self.assertTrue(close(run)["run"]["adoption"]["baseline"])

    def test_trial_need_not_populate_a_delivery_filter(self):
        cfg = spec()
        cfg["source"]["datasets"]["lots"]["fields"]["展示"] = "bool"
        cfg["views"]["明细"]["where"] = cfg["intro"]["where"] = "展示"

        def filtered(data):
            result = compute(data)
            for r in result["lots"]:
                r["展示"] = data["options"]["basis"] == "net"
            return result

        run = begin(trial(item=bundle(cfg)), tool=filtered)
        first = try_one(run, ask())
        other = try_one(run, ask(EXTRA))
        page = advance(run, {"tool": "inspect", "result": other, "dataset": "lots"})
        self.assertEqual(page["rows"][1]["数量"], 76)
        self.assertFalse(run.accept({"tool": "draft", "result": other})["ok"])
        self.assertFalse(run.outputs)
        submit(run, first)
        self.assertTrue(close(run)["review"]["fileCheck"]["alignment"]["matchesResult"])

    def test_colliding_and_long_view_names_are_still_valid_native_sheets(self):
        cfg = spec()
        long = "长" * 23 + "'附注内容"
        cfg["views"][long] = cfg["views"].pop("存量")
        cfg["views"]["方案与口径"] = cfg["views"].pop("明细")
        cfg["outputs"] = {"xlsx": ["方案与口径", long], "docx": ["方案与口径"], "pptx": ["方案与口径"]}
        run = begin(trial(item=bundle(cfg), use="compare"))
        submit(run, try_one(run, ask()), try_one(run, ask(EXTRA)))
        sheets = close(run)["review"]["fileCheck"]["files"]["xlsx"]["readback"]
        self.assertEqual(len({r["name"].casefold() for r in sheets}), 5)
        self.assertTrue(all(len(r["name"]) <= 30 and not r["name"].endswith("'") for r in sheets))

    def test_checker_can_decline_without_selecting_a_better_result(self):
        b = trial(use="baseline", check=CHECK)
        checker = Mock(side_effect=[NO, LACK, RuntimeError("/private"), {"status": "satisfied"}, YES])
        run = begin(b, checker=checker)
        earlier = try_one(run, ask())
        later = try_one(run, ask(EXTRA))
        for key, reason in [(later, NO["detail"]), (earlier, "尚无充分依据"), (earlier, "不可用"), (earlier, "未返回")]:
            event = run.accept({"tool": "draft", "result": key})
            self.assertFalse(event["ok"] or run.project or run.outputs)
            self.assertIn(reason, event["result"]["error"])
            self.assertNotIn("/private", str(event))
            self.assertFalse(run.accept(DONE)["ok"])
        submit(run, earlier)
        result = close(run)
        self.assertEqual(len(run.bound.pool.items), 2)
        self.assertEqual(result["run"]["adoption"]["selected"][0][:16], earlier)
        self.assertEqual(run.steps[5]["nominated"][0][:16], later)
        self.assertEqual(checker.call_count, 5)
        for step in (4, 13):
            changed = deepcopy(result["run"])
            s = changed["steps"][step]
            if step == 4:
                s["options"]["basis"] = "net"
            else:
                s["adoption"]["assessment"]["verdict"] = LACK
            with self.assertRaises(ValueError):
                delivery.check_handoff(changed, result["project"], result["review"], run.bound.binding)

    def test_declines_follow_the_exact_selection_without_forcing_a_route_or_caching_a_verdict(self):
        checker = Mock(side_effect=[NO, LACK, YES])
        run = begin(trial(check=CHECK), checker=checker)
        first = try_one(run, ask())
        self.assertNotIn("recentChecks", run.context()["deliveryProgress"])
        for verdict in (NO, LACK):
            self.assertFalse(run.accept({"tool": "draft", "result": first})["ok"])
            ctx = run.context()
            self.assertNotIn("直接用于 draft", ctx["retry"]["hint"])
            info = ctx["deliveryProgress"]
            self.assertEqual(info["recentChecks"], [{"results": [first], **verdict, "attempts": checker.call_count}])
            self.assertEqual(info["untriedByGroup"], [[ask(EXTRA)["answers"]]])
            info["recentChecks"][0]["results"].clear()
            self.assertEqual(run.context()["deliveryProgress"]["recentChecks"][0]["results"], [first])
        try_one(run, ask(EXTRA))
        info = run.context()["deliveryProgress"]
        self.assertEqual(info["recentChecks"][0]["results"], [first])
        self.assertNotIn("untriedByGroup", info)
        submit(run, first)
        self.assertFalse(run.bound.pool.declined)
        receipt = run.context()["deliveryProgress"]["assessment"]
        self.assertEqual(receipt["goal"], CHECK["description"])
        self.assertEqual(receipt["detail"], YES["detail"])
        receipt.clear()
        self.assertEqual(close(run)["run"]["adoption"]["selected"][0][:16], first)
        self.assertEqual(checker.call_count, 3)

    def test_declining_a_comparison_does_not_reject_either_candidate(self):
        checker = Mock(side_effect=[NO, YES])
        run = begin(trial(use="compare", check=CHECK), checker=checker)
        a, b = try_one(run, ask()), try_one(run, ask(EXTRA))
        self.assertFalse(run.accept({"tool": "draft", "results": [a, b]})["ok"])
        self.assertEqual(run.context()["deliveryProgress"]["recentChecks"][0]["results"], [a, b])
        submit(run, b, a)
        self.assertEqual([d[:16] for d in close(run)["run"]["adoption"]["selected"]], [b, a])
        run.bound.pool.clear()
        self.assertFalse(run.bound.pool.declined)

    def test_repeated_calculation_is_visible_but_a_new_observation_is_still_allowed(self):
        run = begin(trial(check=CHECK), checker=Mock(side_effect=[NO, YES]))
        first = try_one(run, ask())
        self.assertFalse(run.accept({"tool": "draft", "result": first})["ok"])
        second = try_one(run, {**ask(), "purpose": "explore"})
        self.assertNotEqual(second, first)
        info = run.context()["deliveryProgress"]
        self.assertEqual(info["candidates"][second]["sameCalculationAs"], first)
        self.assertEqual(info["recentChecks"][0]["results"], [first])
        submit(run, second)
        self.assertEqual(close(run)["run"]["adoption"]["selected"][0][:16], second)

    def test_missing_checker_cannot_be_replaced_by_the_producer_or_the_model(self):
        b = trial(use="baseline", check=CHECK)
        run = begin(b)
        key = try_one(run, ask())
        for fields in ({}, {"assessment": YES}, {"use": "proposal"}, {"results": [key]}):
            self.assertFalse(run.accept({"tool": "draft", "result": key, **fields})["ok"])
        self.assertFalse(run.outputs)
        for extra in ({}, {"gap": ""}, {"gap": "  "}, {"gap": "缺口", "questions": ["unknown"]}):
            self.assertFalse(run.accept({"tool": "defer", **extra})["ok"])
        advance(run, {"tool": "defer", "gap": "清点尚未完成"})
        saved = run.finish()
        self.assertTrue(saved["run"]["incomplete"])
        self.assertEqual(saved["run"]["questions"], [])
        self.assertNotIn("预报", saved["run"]["message"])
        self.assertEqual(saved["run"]["gap"], "清点尚未完成")
        self.assertIsNone(saved["project"])
        self.assertNotIn("adoption", saved["run"])

    def test_gap_only_pause_cannot_discard_old_pending_rules(self):
        strict, _ = agreed(prepare(spec()), None)
        for b in (bundle(spec()), bundle(strict)):
            previous = begin(b)
            self.assertFalse(previous.accept({"tool": "defer", "gap": "缺依据"})["ok"])
            self.assertFalse(previous.accept({"tool": "defer", "questions": []})["ok"])
            advance(previous, {"tool": "defer", "questions": ["measure"]})
            self.assertTrue(previous.finish()["run"]["incomplete"])
        run = begin(trial(use="baseline", check=CHECK), checker=lambda data: LACK)
        key = try_one(run, ask())
        self.assertFalse(run.accept({"tool": "draft", "result": key})["ok"])
        self.assertIn("missingEvidence", run.context()["deliveryProgress"])
        advance(run, {"tool": "defer", "questions": [], "gap": "需要清点记录"})
        self.assertFalse(run.finish()["files"])

    def test_incomplete_is_never_a_commitment(self):
        b = trial(use="baseline", method=ask()["answers"])
        for turns in (4, 8):
            run = begin(b, turns=turns)
            submit(run, try_one(run, ask()))
            if turns > 4:
                advance(run, {"tool": "finish", "incomplete": True, "message": "自行批准"})
            saved = run.finish()["run"]
            self.assertTrue(saved["incomplete"])
            self.assertNotIn("批准", saved["message"])
            self.assertFalse(saved["adoption"]["baseline"])

    def test_compare_keeps_distinct_methods_and_physical_readbacks(self):
        for use, question in (("compare", None), ("conditional", QUESTION)):
            b = trial(use=use, vary=["measure"], question=question)
            run = begin(b)
            one, again = (try_one(run, ask()) for _ in range(2))
            self.assertNotEqual(one, again)
            self.assertFalse(run.accept({"tool": "draft", "result": one})["ok"])
            for pair in [[one, one], [one, again], [one, "lost"]]:
                self.assertFalse(run.accept({"tool": "draft", "results": pair})["ok"])
            two = try_one(run, ask(EXTRA))
            submit(run, two, one)
            saved = close(run)
            self.assertIn(question or "不作承诺", saved["run"]["message"])
            self.assertFalse(saved["run"]["adoption"]["baseline"])
            self.assertEqual([k[:16] for k in saved["run"]["adoption"]["selected"]], [two, one])
            self.assertTrue(saved["review"]["fileCheck"]["alignment"]["matchesResult"])
            for doc in saved["review"]["fileCheck"]["files"].values():
                read = doc["readback"]
                self.assertEqual([row[1] for row in read[0]["rows"]], ["总量", "净量"])
                details = [t for t in read if len(t["columns"]) == 3 and t is not read[0]]
                self.assertEqual([str(v["rows"][1][-1]) for v in details], ["76", "38"])
            shot = deepcopy(run.bound.snapshot)
            shot["results"].reverse()
            shot["digest"] = fingerprint({k: v for k, v in shot.items() if k != "digest"})
            with self.assertRaises(ValueError):
                adoption.validate(shot, run.bound.source, run.files.docs)
            with self.assertRaises(ValueError):
                bindings.materialize(run.bound.binding, adoption.unpack(shot)[0], run.files.docs)

    def test_study_is_optional_and_even_an_incomplete_one_does_not_veto_a_trial(self):
        packet = prepare(spec())
        for answer in (None, "仅现存"):
            strict, record = agreed(packet, answer)
            b = trial(record=record, study_pin=fingerprint(record))
            option_study.check_record(b["delivery"]["binding"], record, pin=fingerprint(record))
            run = begin(b)
            self.assertNotIn("未公开材料", run.prompt())
            suggestion = {"tool": "decide", "use": "advice"}
            self.assertFalse(run.accept({**suggestion, **ask()})["ok"])
            if answer:
                try_one(run, suggestion)
            else:
                self.assertFalse(run.accept(suggestion)["ok"])
            key = try_one(run, ask(EXTRA))
            submit(run, key)
            self.assertFalse(close(run)["run"]["adoption"]["baseline"])
            with self.assertRaises(ValueError):
                trial(item=bundle(strict))
            with self.assertRaises(ValueError):
                trial(item=b)
            with self.assertRaises(ValueError):
                trial(record=record, study_pin="0" * 64)
            with self.assertRaises(ValueError):
                Run(b, INPUT, "试做", pin=b["digest"], instruction="换个范围", allow_trial=True, result_tools={TOOLS: compute})

    def test_source_and_replay_boundaries(self):
        b = trial()
        run = begin(b)
        key = try_one(run, ask())
        advance(run, {"tool": "inspect", "dataset": "lots", "result": key})
        self.assertFalse(run.accept({"tool": "compute", "decision": run.steps[1]["decisionDigest"][:16]})["ok"])
        submit(run, key)
        result = close(run)
        for index, field, value in [(1, "purpose", "explore"), (1, "decisionMode", "advice"),
                                    (3, "end", 1), (5, "resultDigest", "0" * 64), (6, "candidate", key)]:
            changed = deepcopy(result["run"])
            changed["steps"][index][field] = value
            with self.assertRaises(ValueError):
                delivery.check_handoff(changed, result["project"], result["review"], run.bound.binding)
        other = begin(b)
        first = try_one(other, ask())
        other.accept({"tool": "explore", "action": "open", "refs": ["unknown"]})
        self.assertFalse(other.bound.pool.items)
        self.assertFalse(other.accept({"tool": "draft", "result": first})["ok"])

    def test_withholding_bad_readings_cannot_repair_or_promote_a_choice(self):
        packet = prepare(spec())
        replies = answers(packet, [ask()["answers"], {"measure": "只有现存"}])
        pin = fingerprint(packet)
        with self.assertRaises(ValueError):
            option_study.reconcile(packet, replies, pin=pin)
        strict, record = option_study.reconcile(packet, replies, pin=pin, withhold_invalid=True)
        self.assertEqual(record["rejectedReadings"], [2])
        self.assertEqual(record["calls"], fingerprint(replies))
        self.assertIsNone(record["readings"][1])
        self.assertFalse(record["rules"])
        self.assertIn("measure", record["pending"])
        self.assertFalse(begin(bundle(strict)).accept(ask())["ok"])
        run = begin(trial(record=record, study_pin=fingerprint(record)))
        self.assertFalse(run.accept({"tool": "decide", "use": "advice"})["ok"])
        self.assertTrue(try_one(run, ask(EXTRA)))
        with self.assertRaises(ValueError):
            option_study.reconcile(packet, replies[::-1], pin=pin, withhold_invalid=True)

    def test_malformed_or_contradictory_terms_are_rejected(self):
        for config in ({"use": "baseline"}, {"use": []}, {"use": "conditional"}, {"question": QUESTION},
                       {"required_trials": [ask()["answers"]] * 2}, {"required_trials": [{}]},
                       {"required_trials": [{"secret": "未知"}]}, {"required_trials": "net"},
                       {"use": "conditional", "question": QUESTION, "method": ask()["answers"]},
                       {"vary": ["measure"]}, {"vary": "measure"}, {"use": "compare", "vary": ["unknown"]},
                       {"method": {"measure": "未列出的方法"}}, {"check": {**CHECK, "sha256": "unknown"}},
                       {"check": {**CHECK, "command": "bad"}}, {"use": "compare", "vary": ["measure"] * 2}):
            with self.subTest(config=config), self.assertRaises(ValueError):
                trial(**config)


    def test_portable_and_workspace_have_separate_identical_assessment_frames(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        b = trial(use="baseline", check=CHECK)
        for name, data in package.entries(b).items():
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
        self.assertEqual(json.loads((root / "manifest.json").read_bytes())["requiredCheck"], CHECK)
        (root / INPUT[0][0]).write_bytes(INPUT[0][1])
        operation, assessment = Mock(side_effect=lambda data: compute(deepcopy(data))), Mock(side_effect=count)
        run = begin(b, tool=operation, checker=assessment)
        steps, seq = [RECORD], [RECORD]
        for msg in (ask(EXTRA), ask()):
            selected = advance(run, msg)
            call = {"tool": "compute", "decision": selected["decision"]}
            response = advance(run, call)
            raw = operation.call_args.args[0]
            frame = {"request": fingerprint({"id": TOOLS[0], "sha256": TOOLS[1], **raw}),
                     "datasets": compute(deepcopy(raw))}
            draft = {"tool": "draft", "result": response["result"]}
            result = run.accept(draft)
            inputs = assessment.call_args.args[0]
            status = count(inputs)
            self.assertEqual(result["ok"], status == YES)
            receipt = {"verdict": status}
            seq.extend((msg, call, frame, draft, receipt))
            steps.extend((msg, call, draft))
        seq.extend([*INSPECT, DONE])
        steps.extend([*INSPECT, DONE])
        args = [sys.executable, "-sB", "-m", "kowiki.agent"]
        pinned = ["--agent", "agent.json", "--pin", b["digest"], "--trial"]
        command = [*args, "run", *pinned, "--scope", "试做", "--input", INPUT[0][0], "--stdio",
                   "--result-tool", "@".join(TOOLS), "--result-check", "@".join(PIN), "--out", "job"]
        frames = []
        with subprocess.Popen(command, cwd=root, stdout=subprocess.PIPE, stdin=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                for reply in seq:
                    frame = json.loads(proc.stdout.readline())
                    self.assertFalse(frame["done"])
                    frames.append(frame)
                    if "verdict" in reply:
                        expected = fingerprint({k: frame[k] for k in ("assessment", "nonce")})
                        self.assertEqual(frame["request"], expected)
                        reply = {"request": expected, **reply}
                    proc.stdin.write((definition.encode(reply) + "\n").encode())
                    proc.stdin.flush()
                output, errors = proc.communicate(timeout=45)
                self.assertEqual(proc.returncode, 0, errors[-800:])
                frames.append(json.loads(output))
            finally:
                if proc.poll() is None:
                    proc.kill()
        self.assertEqual(sum("operation" in f for f in frames), 2)
        self.assertEqual([f["assessment"] for f in frames if "assessment" in f],
                         [{"id": PIN[0], "sha256": PIN[1], **row.args[0]} for row in assessment.call_args_list])
        self.assertTrue(all(CHECK["sha256"] not in f["prompt"] for f in frames if "prompt" in f))
        done = frames[-1]
        self.assertTrue(done["ok"] and done["adoption"]["baseline"])
        verify = [*args, "verify", *pinned, "--dir", "job", "--result-pin", done["resultDigest"]]
        self.assertNotEqual(subprocess.run(verify, cwd=root, capture_output=True, timeout=45).returncode, 0)
        proc = subprocess.run([*verify, "--run-pin", done["run"]], cwd=root, capture_output=True,
                              encoding="utf8", timeout=45)
        self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
        self.assertEqual(json.loads(proc.stdout)["adoption"], done["adoption"])
        store = Store(root / "workspace")
        scripted = iter(steps)
        other = Mock(side_effect=count)

        def invoke(prompt, **kwargs):
            answer = definition.encode(next(scripted))
            return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

        with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
            saved = agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]}, INPUT, "试做", {}, None,
                                                result_tools={TOOLS: compute}, result_checks={PIN: other})
        self.assertEqual(other.call_args_list, assessment.call_args_list)
        state, previous, _, files, checked, changed = cli.read_result(root / "job", b)
        self.assertFalse(changed or previous["incomplete"])
        self.assertEqual(state["deliveryPlan"], saved["deliveryPlan"])
        self.assertEqual(previous["adoption"], saved["agentRun"]["adoption"])
        self.assertEqual(checked["fileCheck"]["alignment"], saved["agentReview"]["fileCheck"]["alignment"])
        self.assertEqual(agent_host.frozen_outputs(store, saved)["xlsx"], files["xlsx"])
        with (root / "job" / "delivery.docx").open("ab") as output:
            output.write(b"changed")
        altered = subprocess.run([*verify, "--run-pin", done["run"]], cwd=root, capture_output=True,
                                 encoding="utf8", timeout=45)
        self.assertEqual(altered.returncode, 1)
        self.assertNotIn("adoption", json.loads(altered.stdout))

    def test_workspace_preserves_clarification_without_writing_a_delivery(self):
        b = trial()
        root = Path(self.enterContext(TemporaryDirectory()))
        store = Store(root / "workspace")
        gap = "缺少允许纳入预报量的依据"

        def invoke(prompt, **kwargs):
            answer = definition.encode({"tool": "defer", "questions": ["measure"], "gap": gap})
            return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

        with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
            with self.assertRaises(agent_host.ClarificationRequired) as ctx:
                agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]}, INPUT, "试做", {}, None,
                                            result_tools={TOOLS: compute})
        self.assertEqual(ctx.exception.questions, ["measure"])
        self.assertEqual(ctx.exception.gap, gap)
        self.assertEqual(len(ctx.exception.run_id), 64)
        self.assertEqual(ctx.exception.run_id, ctx.exception.run["id"])
        self.assertEqual(ctx.exception.run["questions"], ["measure"])
        ctx.exception.questions.clear()
        self.assertEqual(ctx.exception.run["questions"], ["measure"])

    def test_workspace_gap_carries_full_failed_attempt_without_saving_an_adoption(self):
        b = trial(use="baseline", check=CHECK)
        reference = begin(b)
        choice = advance(reference, ask())
        call = {"tool": "compute", "decision": choice["decision"]}
        key = advance(reference, call)["result"]
        draft = {"tool": "draft", "result": key}
        self.assertFalse(reference.accept(draft)["ok"])
        stop = {"tool": "defer", "gap": "尚未取得独立清点记录"}
        advance(reference, stop)
        expected = reference.finish()["run"]
        seq = iter([RECORD, ask(), call, draft, stop])

        def invoke(prompt, **kwargs):
            answer = definition.encode(next(seq))
            return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

        root = Path(self.enterContext(TemporaryDirectory()))
        store = Store(root / "workspace")
        before = {p for p in root.rglob("*") if p.is_file()}
        with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
            with self.assertRaises(agent_host.ClarificationRequired) as ctx:
                agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]}, INPUT, "试做", {}, None,
                                            result_tools={TOOLS: compute})
        actual = ctx.exception.run
        self.assertEqual(fingerprint({k: v for k, v in actual.items() if k != "id"}), ctx.exception.run_id)
        self.assertEqual({p for p in root.rglob("*") if p.is_file()}, before)
        for field in ("gap", "questions", "message", "incomplete", "kind"):
            self.assertEqual(actual[field], expected[field])
        self.assertNotIn("adoption", actual)
        for x, y in zip(actual["steps"], expected["steps"], strict=True):
            for field in ("tool", "ok", "resultDigest", "error", "nominated", "decisionDigest"):
                self.assertEqual(x.get(field), y.get(field))

    def test_stdio_previous_satisfaction_cannot_pass_a_new_check_of_the_same_selection(self):
        b = trial(use="baseline", check=CHECK)
        host = Mock(driver="stdio")
        seen = []

        def replay(data, request, nonce):
            self.assertEqual(request, fingerprint({"assessment": data, "nonce": nonce}))
            seen.append(request)
            return definition.encode({"request": seen[0], "verdict": YES})

        host.assessment.side_effect = replay
        check = cli._result_tools(b, "@".join(PIN), host, assessment=True)[PIN]
        for i in range(2):
            run = begin(b, checker=check)
            key = try_one(run, ask())
            if i == 0:
                submit(run, key)
            self.assertFalse(run.accept({"tool": "draft", "result": key})["ok"])
            self.assertFalse(run.outputs)
        self.assertEqual(len(set(seen)), 3)
        self.assertTrue(all(c.args[0] == host.assessment.call_args_list[0].args[0]
                            for c in host.assessment.call_args_list))

    def test_stdio_checker_does_not_accept_an_operation_response_or_wrong_request(self):
        b = trial(use="baseline", check=CHECK)
        host = Mock(driver="stdio")
        with self.assertRaises(ValueError):
            cli._result_tools(b, "@".join(TOOLS), host, assessment=True)
        check = cli._result_tools(b, "@".join(PIN), host, assessment=True)[PIN]
        request = fingerprint({"id": PIN[0], "sha256": PIN[1]})
        for malformed in ({"request": "0" * 64, "verdict": YES}, {"request": request, "datasets": YES}):
            host.assessment.return_value = definition.encode(malformed)
            with self.assertRaises(ValueError):
                check({})
        host.operation.assert_not_called()


if __name__ == "__main__":
    unittest.main()
