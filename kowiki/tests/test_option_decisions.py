"""Business intent at the read-only tool boundary, using a synthetic inventory."""

import json
from copy import deepcopy
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from kowiki.agent import choices, cli, definition, delivery, package, results
from kowiki.agent.authoring import option_study
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests.test_bound_delivery import (
    DONE, INPUT, INSPECT, RECORD, TOOLS, bundle, compute, host_spec, runner,
)
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store


def prepare(cfg):
    b = bundle(cfg)
    return option_study.prepare(b, pin=b["digest"], scope="试做", request="",
                                originals={"登记": "\n未公开材料，按获准取值执行。"})


def answers(packet, readings):
    return [{"prompt": prompt, "answer": definition.encode(
        {k: {"answer": v, "refs": ["E1"]} if v else None for k, v in item.items()})}
        for prompt, item in zip(packet["prompts"], readings, strict=True)]


def agreed(packet, answer="仅现存"):
    return option_study.reconcile(packet, answers(packet, [{"measure": answer}] * 2), pin=fingerprint(packet))


def spec():
    item = deepcopy(host_spec())
    item["source"]["operation"]["decision"] = {
        "questions": {"measure": {"prompt": "只需盘点现存量，本批是否叠加预报量？",
                                  "answers": ["计入预报", "仅现存"]}},
        "effects": {"basis": {"net": {"measure": "仅现存"}, "gross": {"measure": "计入预报"}}},
    }
    return item


def ask(answer="仅现存"):
    return {"tool": "decide", "answers": {"measure": answer}}


def advance(trial, msg):
    event = trial.accept(msg)
    assert event["ok"], event
    return event["result"]


def finish(trial, answer="仅现存"):
    advance(trial, RECORD)
    choice = advance(trial, ask(answer))
    result = advance(trial, {"tool": "compute", "decision": choice["decision"]})
    advance(trial, {"tool": "draft", "result": result["result"]})
    for msg in (*INSPECT, DONE):
        advance(trial, msg)
    return trial.finish()


class Decisions(unittest.TestCase):
    def test_applying_business_intent_is_independent_of_enum_order_or_spelling(self):
        for rename in (False, True):
            cfg = spec()
            op = cfg["source"]["operation"]
            if rename:
                op["options"]["basis"] = {"z9": "总量", "a5": "净量"}
                op["decision"]["effects"]["basis"] = {"z9": {"measure": "计入预报"}, "a5": {"measure": "仅现存"}}
            got = []

            def provider(request):
                got.append(deepcopy(request))
                if rename:
                    request["options"]["basis"] = {"z9": "gross", "a5": "net"}[request["options"]["basis"]]
                return compute(request)

            trial = runner(cfg, result_tools={TOOLS: provider})
            self.assertNotIn('"basis":', trial.prompt())
            self.assertFalse(trial.accept({"tool": "compute", "options": {"basis": "gross"}})["ok"])
            self.assertFalse(got)
            result = finish(trial)
            self.assertEqual(len(got), 1)
            self.assertEqual(got[0]["options"], {"basis": "a5" if rename else "net"})
            self.assertEqual(set(got[0]), {"inputs", "options"})
            snapshot = result["project"]["deliveryPlan"]["snapshot"]
            self.assertEqual(snapshot["datasets"]["lots"][1]["数量"], 38)
            self.assertEqual(snapshot["decision"]["answers"], ask()["answers"])
            self.assertEqual(snapshot["decision"]["unbound"], ["measure"])
            self.assertFalse(result["run"]["incomplete"])
            delivery.check_handoff(result["run"], result["project"], result["review"], cfg)

    def test_schema_rejects_ambiguous_and_overlapping_wiring(self):
        item = spec()
        op = item["source"]["operation"]
        decision = op["decision"]
        rows = decision["effects"]["basis"]
        mutations = [
            lambda o, d: d["questions"].update(extra=deepcopy(d["questions"]["measure"])),
            lambda o, d: d["effects"]["basis"].pop("net"),
            lambda o, d: d["effects"]["basis"]["net"].update(extra="仅现存"),
            lambda o, d: d["questions"]["measure"]["answers"].append("临时增加"),
            lambda o, d: d["questions"]["measure"]["answers"].append("仅现存"),
            lambda o, d: d["questions"]["measure"].update(prompt=""),
            lambda o, d: (o["options"]["basis"].update(copy="净量"),
                          d["effects"]["basis"].update(copy=rows["net"])),
            lambda o, d: (o["options"].update(alias=o["options"]["basis"]),
                          d["effects"].update(alias=rows)),
            lambda o, d: d.update(preset="net"),
        ]
        for change in mutations:
            case = deepcopy(item)
            target = case["source"]["operation"]
            change(target, target["decision"])
            with self.assertRaises(ValueError):
                bundle(case)
        self.assertEqual(decision["effects"]["basis"], rows)

    def test_measure_true_tool_effect_including_other_argument_combinations(self):
        src = spec()["source"]
        op = src["operation"]
        data = {"measure": {"lots": [{"仓库": "西", "货号": "012", "入库日": None, "数量": "8"}]}}

        def observe(key, tables):
            self.assertEqual(key, "measure")
            return {8: "仅现存", 16: "计入预报"}[tables["lots"][0]["数量"]]

        def run(tools):
            return option_study.calibrate(src, tools=tools, examples=data, observe=observe)

        self.assertEqual(len(run({TOOLS: compute})["checks"]), 2)
        self.assertEqual(data["measure"]["lots"][0]["数量"], "8")
        with self.assertRaises(ValueError):
            run({})
        with self.assertRaisesRegex(ValueError, "字段"):
            run({TOOLS: lambda req: {"lots": [{"数量": 8 if req["options"]["basis"] == "net" else 16}]}})
        op["options"]["edition"] = {"only": "唯一已核版本"}
        op["decision"]["effects"]["edition"] = {"only": {}}
        self.assertEqual(len(run({TOOLS: compute})["checks"]), 2)
        rows = op["decision"]["effects"]["basis"]
        rows["net"], rows["gross"] = rows["gross"], rows["net"]
        with self.assertRaisesRegex(ValueError, "measure"):
            run({TOOLS: compute})

    def test_record_decide_and_compute_are_distinct_and_fail_closed(self):
        cfg = spec()
        fn = Mock(side_effect=compute)
        trial = runner(cfg, result_tools={TOOLS: fn}, max_turns=40)
        self.assertFalse(trial.accept(ask())["ok"])
        advance(trial, RECORD)
        for answers in (None, {"measure": "net"}, {}, {"measure": "仅现存", "extra": 4}):
            self.assertFalse(trial.accept({"tool": "decide", "answers": answers})["ok"])
        selection = advance(trial, ask())
        msg = {"tool": "compute", "decision": selection["decision"]}
        for wrong in ({"decision": ""}, {"focus": ["missing"]}, {"options": {"basis": "gross"}}):
            advance(trial, ask())
            self.assertFalse(trial.accept({**msg, **wrong})["ok"])
            self.assertFalse(trial.accept(msg)["ok"])
        advance(trial, ask())
        self.assertFalse(trial.accept(ask("未列出"))["ok"])
        self.assertFalse(trial.accept(msg)["ok"])
        advance(trial, ask())
        advance(trial, {**RECORD, "items": [{**RECORD["items"][0], "id": "again"}]})
        self.assertFalse(trial.accept(msg)["ok"])
        picked = advance(trial, ask())
        self.assertNotEqual(picked["decision"], msg["decision"])
        self.assertFalse(trial.accept(msg)["ok"])
        pick = advance(trial, ask())
        msg["decision"] = pick["decision"]
        original = trial.ledger.inputs.tables["T1"]
        replacement = deepcopy(original)
        replacement[2][3] = "37"
        with patch.dict(trial.ledger.inputs.tables, {"T1": replacement}):
            self.assertFalse(trial.accept(msg)["ok"])
        fn.assert_not_called()
        advance(trial, ask())
        old = advance(trial, msg)
        self.assertFalse(trial.accept(msg)["ok"])
        self.assertFalse(trial.accept({"tool": "draft", "result": old["result"]})["ok"])
        fn.assert_called_once()

    def test_revise_after_physical_read_and_replay_rejects_forged_steps(self):
        cfg = spec()
        trial = runner(cfg, result_tools={TOOLS: compute})
        advance(trial, RECORD)
        for value in ("仅现存", "计入预报"):
            pick = advance(trial, ask(value))
            self.assertFalse(trial.outputs)
            self.assertFalse(trial.accept(DONE)["ok"])
            new = advance(trial, {"tool": "compute", "decision": pick["decision"]})
            advance(trial, {"tool": "draft", "result": new["result"]})
            for msg in INSPECT:
                advance(trial, msg)
        advance(trial, DONE)
        saved = trial.finish()
        state = saved["project"]
        self.assertEqual(state["deliveryPlan"]["snapshot"]["datasets"]["lots"][1]["数量"], 76)
        self.assertIn("计入预报", saved["run"]["message"])
        for field, value in (("decisionDigest", "0" * 64), ("answers", ask()["answers"])):
            run = deepcopy(saved["run"])
            step = next(s for s in reversed(run["steps"]) if s["tool"] == "decide")
            step[field] = value
            with self.assertRaisesRegex(ValueError, "业务判断"):
                delivery.check_handoff(run, state, saved["review"], cfg)
        for tool in ("compute", "record"):
            run = deepcopy(saved["run"])
            next(s for s in reversed(run["steps"]) if s["tool"] == tool)["ok"] = False
            with self.assertRaises(ValueError):
                delivery.check_handoff(run, state, saved["review"], cfg)
        changed = deepcopy(state["deliveryPlan"]["snapshot"])
        changed["options"]["basis"] = "net"
        changed["digest"] = fingerprint({k: v for k, v in changed.items() if k != "digest"})
        with self.assertRaisesRegex(ValueError, "判断"):
            results.check(changed, cfg["source"], state["docs"])

    def test_private_evidence_reordered_readings_and_trial_scope(self):
        packet = prepare(spec())
        prompts = packet["prompts"]
        for prompt in prompts:
            self.assertIn("未公开材料", prompt)
            for word in ('"net"', '"gross"', '"basis"'):
                self.assertNotIn(word, prompt)
        self.assertNotEqual(*prompts)
        evidence = packet["evidence"]
        self.assertEqual(evidence["E1"]["line"], 2)
        cfg, proof = agreed(packet)
        rule = cfg["source"]["operation"]["decision"]["policy"]
        self.assertEqual(rule["study"], fingerprint(proof))
        self.assertEqual(rule["record"], fingerprint({k: v for k, v in rule.items() if k != "record"}))
        self.assertEqual(rule["rules"], ask()["answers"])
        self.assertFalse(rule["pending"])
        self.assertTrue(rule["trialOnly"])
        b = bundle(cfg)
        portable = package.entries(b)
        self.assertFalse(any(b"option_study" in file or "未公开材料".encode() in file
                             for file in portable.values()))
        for update in ({"goal": "再核对另一目标"}, {"status": "released"}, {"version": "0.2.0"},
                       {"graph": {**b["graph"], "guidance": ["不同含义"]}}):
            modified = {**b, **update}
            modified["digest"] = fingerprint({k: v for k, v in modified.items() if k != "digest"})
            with self.assertRaises(ValueError):
                definition.verify(modified, allow_trial=True)
        altered = deepcopy(cfg)
        altered["source"]["operation"]["sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "选参依据"):
            bundle(altered)
        for scope, request in (("生产", ""), ("试做", "要求不同")):
            with self.assertRaisesRegex(ValueError, "本次范围"):
                Run(b, INPUT, scope, pin=b["digest"], allow_trial=True,
                    instruction=request, result_tools={TOOLS: compute})
        trial = runner(cfg, result_tools={TOOLS: compute})
        self.assertNotIn("未公开材料", trial.prompt())
        self.assertNotIn('"policy":', trial.prompt())
        self.assertNotIn(proof["calls"], trial.prompt())
        self.assertNotIn(b["digest"], trial.prompt())
        self.assertEqual(trial.job["edition"]["digest"], b["digest"])
        self.assertEqual(trial.context()["job"]["producer"]["applicable"],
                         [{"meaning": "净量", "answers": {"measure": "仅现存"}}])

    def test_confirm_the_whole_selection_only_if_available_and_in_scope(self):
        apply = {"tool": "decide", "use": "policy"}
        for answer in ("仅现存", "计入预报"):
            cfg, _ = agreed(prepare(spec()), answer)
            host = Mock(side_effect=compute)
            trial = runner(cfg, result_tools={TOOLS: host})
            self.assertFalse(trial.accept(apply)["ok"])
            advance(trial, RECORD)
            self.assertEqual(trial.context()["deliveryProgress"]["next"], apply)
            for bad in ({**apply, "answers": ask()["answers"]}, {**apply, "use": "default"}):
                self.assertFalse(trial.accept(bad)["ok"])
            host.assert_not_called()
            choice = advance(trial, apply)
            self.assertEqual(choice["answers"], ask(answer)["answers"])
            self.assertEqual(trial.steps[-1]["decisionMode"], "policy")
            self.assertNotIn(trial.bundle["digest"], trial.prompt())
            advance(trial, {"tool": "compute", "decision": choice["decision"]})
            self.assertEqual(host.call_args.args[0]["options"], {"basis": "net" if answer == "仅现存" else "gross"})
        unbound = runner(spec(), result_tools={TOOLS: compute})
        advance(unbound, RECORD)
        self.assertFalse(unbound.accept(apply)["ok"])
        self.assertFalse(unbound.accept({"tool": "decide", "answers": {"measure": "无关的敏感取值"}})["ok"])
        self.assertNotIn("无关的敏感取值", definition.encode(unbound.steps))

    def test_version_only_noise_never_changes_business_prompt_or_loses_the_receipt_pin(self):
        first = prepare(spec())
        # Use a second authentic packet with different private metadata.
        b = bundle(spec())
        second = option_study.prepare(b, pin=b["digest"], scope="试做", request="", originals={"说明": "同一口径"})
        pairs = [runner(agreed(p)[0], result_tools={TOOLS: compute}) for p in (first, second)]
        self.assertNotEqual(pairs[0].bundle["digest"], pairs[1].bundle["digest"])
        self.assertEqual(pairs[0].prompt(), pairs[1].prompt())
        for trial in pairs:
            advance(trial, RECORD)
        self.assertEqual(pairs[0].prompt(), pairs[1].prompt())
        accepted = [advance(trial, {"tool": "decide", "use": "policy"}) for trial in pairs]
        self.assertNotEqual(accepted[0]["digest"], accepted[1]["digest"])

    def test_study_includes_current_goal_effective_request_and_acceptance(self):
        data = bundle(spec())
        data["goal"] = "只列实物，禁止计入预测"
        data["delivery"]["requirements"] = {"criteria": "按截至日审核", "boundary": "限本仓"}
        data["digest"] = fingerprint({k: v for k, v in data.items() if k != "digest"})
        for request in ("", "请核对上周的账"):
            p = option_study.prepare(data, pin=data["digest"], scope="试做", request=request,
                                     originals={"旧件": "过去计入预测"})
            for prompt in p["prompts"]:
                for clause in ("限本仓", "按截至日审核", data["goal"], "过去计入预测"):
                    self.assertIn(clause, prompt)
                self.assertIn('"request":"' + (request or data["goal"]) + '"', prompt)
            self.assertEqual({r["source"] for r in p["evidence"].values() if r["kind"] == "当前"},
                             {"goal", "delivery/requirements"} | ({"request"} if request else set()))

    def test_study_pin_and_portable_receipt_reject_policy_drift(self):
        cfg, proof = agreed(prepare(spec()))
        pin = fingerprint(proof)
        option_study.check_record(cfg, proof, pin=pin)
        with self.assertRaisesRegex(ValueError, "原始审阅"):
            option_study.check_record(cfg, {**proof, "rules": ask("计入预报")["answers"]}, pin=pin)
        for change in ({"rules": ask("计入预报")["answers"]}, {"rules": {}, "pending": ["measure"]},
                       {"study": "e" * 64}, {"trialOnly": False}, {"context": "a" * 64}):
            altered = deepcopy(cfg)
            rule = choices.stated(altered["source"])["policy"]
            rule.update(change)
            with self.assertRaisesRegex(ValueError, "核对回执"):
                bundle(altered)
            # A changed portable checksum still cannot substitute for a separately held study.
            rule["record"] = fingerprint({k: v for k, v in rule.items() if k != "record"})
            with self.assertRaisesRegex(ValueError, "审阅记录"):
                option_study.check_record(altered, proof, pin=pin)

    def test_only_actual_observations_count_before_selection(self):
        cfg, _ = agreed(prepare(spec()))
        provider = Mock(side_effect=compute)
        task = runner(cfg, result_tools={TOOLS: provider}, max_turns=32)
        confirm = {"tool": "decide", "use": "policy"}
        for i, query in enumerate(({"sql": "SELECT * FROM T1 WHERE 0"}, {"sql": "SELECT 1 FROM T1"},
                                   {"sql": "SELECT _row FROM T1"}, {"cell": "T1!C2"}, {"cell": "T1!A1"})):
            advance(task, {"tool": "record", "items": [{"id": "probe" + str(i), **query}]})
            self.assertEqual(task.steps[-1]["reads"], [])
            self.assertFalse(task.accept(confirm)["ok"])
        provider.assert_not_called()
        advance(task, {"tool": "record", "items": [{"id": "actual", "cell": "T1!D2"}]})
        self.assertEqual(task.steps[-1]["reads"][0]["id"], "actual")
        chosen = advance(task, confirm)
        advance(task, {"tool": "compute", "decision": chosen["decision"]})
        provider.assert_called_once()

    def test_visible_source_column_values_are_required_in_decision_queries(self):
        cfg, _ = agreed(prepare(spec()))
        provider = Mock(side_effect=compute)
        task = runner(cfg, result_tools={TOOLS: provider}, max_turns=32)
        confirm = {"tool": "decide", "use": "policy"}
        for i, sql in enumerate((
            "SELECT 入库日,入库日 FROM T1 WHERE 货号='002'",
            "SELECT _row,入库日 FROM T1 WHERE 货号='002'",
            "SELECT 1 FROM T1 ORDER BY 数量",
            "SELECT 999 AS 数量 FROM T1 WHERE 数量=0",
            "SELECT COUNT(数量) FROM T1",
        )):
            advance(task, {"tool": "record", "items": [{"id": f"check{i}", "sql": sql}]})
            self.assertEqual(task.steps[-1]["reads"], [])
            self.assertIn("原列", task.memory[-1]["next"])
            self.assertFalse(task.accept(confirm)["ok"])
        provider.assert_not_called()
        for i, sql in enumerate(("SELECT 数量 FROM T1 WHERE 货号='002'", "SELECT C,D FROM T1 WHERE _row=2",
                                 "SELECT 入库日 FROM T1")):
            advance(task, {"tool": "record", "items": [{"id": f"raw{i}", "sql": sql}]})
            self.assertEqual(task.steps[-1]["reads"][0]["id"], f"raw{i}")
            advance(task, confirm)

    def test_a_wide_preview_only_counts_fully_visible_original_cells(self):
        cfg = spec()
        columns = cfg["source"]["inputs"]["lots"] + [f"note{i}" for i in range(6)]
        cfg["source"]["inputs"]["lots"] = columns
        cfg, _ = agreed(prepare(cfg))
        padded = ["x" * 300] * 6
        rows = [["R", f"K{i}", "", "0", *padded] for i in range(40)]
        # If truncation is ignored, the first visible prefix can match a real,
        # different value from the end of the table.
        rows[-1][4] = "x" * 60 + "…"
        data = "\n".join(",".join(row) for row in [columns, *rows])
        task = runner(cfg, inputs=[("rows.csv", data.encode())], result_tools={TOOLS: compute})
        confirm = {"tool": "decide", "use": "policy"}
        for key, selected in [("unseen", "E,F,G,H,I,J"), ("seen", "A,B,C,D,E,F,G,H,I,J")]:
            advance(task, {"tool": "record", "items": [{"id": key, "sql": f"SELECT {selected} FROM T1"}]})
            page = task.memory[-1]["result"][0]
            self.assertTrue(page["previewOnly"])
            self.assertIn("shortenedCells", page)
            self.assertEqual(bool(task.steps[-1]["reads"]), key == "seen")
            self.assertEqual(task.accept(confirm)["ok"], key == "seen")

    def test_hidden_oversize_query_does_not_count_towards_choice(self):
        cfg, _ = agreed(prepare(spec()))
        task = runner(cfg, result_tools={TOOLS: compute})
        advance(task, RECORD)
        # Two individually admissible pages, together larger than the visible event.
        fields = ",".join(["'" + ("x" * 187) + "' AS v"] * 7)
        sql = (f"SELECT T1.仓库,{fields} FROM T1 CROSS JOIN T1 b CROSS JOIN T1 c "
               "CROSS JOIN T1 d CROSS JOIN T1 e CROSS JOIN T1 f")
        event = task.accept({"tool": "record", "items": [{"id": name, "sql": sql} for name in ("p", "q")]})
        self.assertTrue(event["ok"], str(event)[:160])
        self.assertIsInstance(event["result"], str, str(event)[:160])
        self.assertEqual(task.steps[-1]["reads"], [])
        self.assertFalse(task.accept({"tool": "decide", "use": "policy"})["ok"])

    def test_follow_up_uses_original_decision_scope_and_request(self):
        for cfg in (spec(), agreed(prepare(spec()))[0]):
            task = runner(cfg, result_tools={TOOLS: compute})
            state = finish(task)["project"]

            def chat(scope="试做", instruction=""):
                return Run(task.bundle, INPUT, scope, pin=task.bundle["digest"], allow_trial=True,
                           current=state, question="原稿使用了哪一项数量？", instruction=instruction)

            self.assertTrue(chat().bound_chat)
            with self.assertRaisesRegex(ValueError, "答疑须沿用"):
                chat(scope="其他仓库")
            with self.assertRaisesRegex(ValueError, "答疑须沿用"):
                chat(instruction="本次请以预报量为准")
            state["deliveryPlan"]["scope"] = "其他仓库"
            with self.assertRaisesRegex(ValueError, "答疑须沿用"):
                chat()

    def test_replay_validates_mode_reads_and_superseded_successes_and_run_pin(self):
        cfg, _ = agreed(prepare(spec()))
        task = runner(cfg, result_tools={TOOLS: compute})
        advance(task, RECORD)
        picks = []
        for msg in (ask(), {"tool": "decide", "use": "policy"}):
            chosen = advance(task, msg)
            picks.append(chosen["decision"])
            selected = advance(task, {"tool": "compute", "decision": chosen["decision"]})
        self.assertNotEqual(*picks)
        advance(task, {"tool": "draft", "result": selected["result"]})
        for msg in (*INSPECT, DONE):
            advance(task, msg)
        result = task.finish()
        root = Path(self.enterContext(TemporaryDirectory()))
        folder = root / "trial"
        cli._save(result, folder)
        path = root / "agent.json"
        path.write_text(definition.encode(task.bundle), encoding="utf8")
        run = result["run"]
        base = ["verify", "--trial", "--agent", str(path), "--dir", str(folder),
                "--pin", task.bundle["digest"], "--result-pin", run["resultDigest"]]

        def verify(extra=()):
            return cli.execute(cli.parser().parse_args([*base, *extra]))

        self.assertTrue(verify(["--run-pin", run["id"]])["ok"])
        with self.assertRaisesRegex(ValueError, "运行回执"):
            verify(["--run-pin", "0" * 64])
        for mutate in (
            lambda s: s[0].update(records=["other"]),
            lambda s: s[0]["reads"][0].update(digest="0" * 64),
            lambda s: s[0]["reads"][0]["sources"][0].update(ref="other"),
            lambda s: s[1].update(decisionMode="policy"),
            lambda s: s[2].update(options={"basis": "gross"}),
            lambda s: s[3].pop("decisionMode"),
            lambda s: s[3].update(decisionMode="answers"),
            lambda s: s.insert(1, {"tool": "defer", "questions": ["measure"], "ok": True}),
            lambda s: s.insert(1, deepcopy(s[2])),
            lambda s: s.insert(3, deepcopy(s[2])),
        ):
            changed = deepcopy(run)
            mutate(changed["steps"])
            for index, step in enumerate(changed["steps"], 1):
                step["step"] = index
            changed["id"] = fingerprint({k: v for k, v in changed.items() if k != "id"})
            (folder / "run.json").write_text(definition.encode(changed), encoding="utf8")
            with self.assertRaises(ValueError):
                verify()

    def test_trial_resists_bad_citations_malformed_duplicate_or_changed_reply(self):
        packet = prepare(spec())
        pin = fingerprint(packet)
        sample = answers(packet, [ask()["answers"]] * 2)
        invalid = [
            "{}", "null", "[]", '{"measure":null,"measure":null}',
            '{"measure":{"answer":"仅现存","refs":["E999"]}}',
            '{"measure":{"answer":"仅现存","refs":["E1","E1"]}}',
            '{"measure":{"answer":"仅现存","refs":[]}}',
            '{"measure":{"answer":"net","refs":["E1"]}}',
            '{"measure":{"answer":"仅现存","refs":["E1"],"extra":1}}',
        ]
        for text in invalid:
            with self.assertRaises(ValueError):
                option_study.reconcile(packet, [{**sample[0], "answer": text}, sample[1]], pin=pin)
        for bad in (sample[:1], sample[::-1], sample + sample):
            with self.assertRaises(ValueError):
                option_study.reconcile(packet, bad, pin=pin)
        packet["evidence"]["E1"]["text"] = "改了原件"
        with self.assertRaises(ValueError):
            option_study.reconcile(packet, sample, pin=pin)

    def test_nonseparable_rules_keep_entire_group_pending(self):
        cfg = spec()
        op = cfg["source"]["operation"]
        dec = op["decision"]
        dec["questions"]["second"] = {"prompt": "月份封账时如何处理？", "answers": ["保留", "排除"]}
        op["options"]["basis"]["alt"] = "仅在结算前计入预报"
        dec["effects"]["basis"] = {
            "net": {"measure": "仅现存", "second": "排除"},
            "gross": {"measure": "计入预报", "second": "保留"},
            "alt": {"measure": "计入预报", "second": "排除"},
        }
        packet = prepare(cfg)
        valid = dec["effects"]["basis"]["net"]
        invalid = {"measure": "仅现存", "second": "保留"}
        with self.assertRaisesRegex(ValueError, "不能同时实现"):
            choices.resolve(cfg["source"], invalid)
        for other in (invalid, dec["effects"]["basis"]["alt"], {"measure": None, "second": "排除"}):
            binding, proof = option_study.reconcile(packet, answers(packet, [valid, other]), pin=fingerprint(packet))
            self.assertFalse(proof["rules"])
            self.assertEqual(set(proof["pending"]), {"measure", "second"})
            fn = Mock()
            trial = runner(binding, result_tools={TOOLS: fn})
            advance(trial, RECORD)
            self.assertFalse(trial.accept({"tool": "decide", "use": "policy"})["ok"])
            self.assertFalse(trial.accept({"tool": "decide", "answers": valid})["ok"])
            self.assertFalse(trial.accept({"tool": "defer", "questions": ["measure"]})["ok"])
            advance(trial, {"tool": "defer", "questions": ["measure", "second"]})
            self.assertTrue(trial.finish()["run"]["incomplete"])
            self.assertIsNone(trial.finish()["project"])
            self.assertFalse(trial.outputs)
            fn.assert_not_called()
            policy = binding["source"]["operation"]["decision"]["policy"]
            policy.update(rules={"measure": "仅现存"}, pending=["second"])
            with self.assertRaisesRegex(ValueError, "一起确认"):
                bundle(binding)

    def test_rule_rejects_conflict_before_tool_and_accepts_opposite_policy(self):
        for good, bad in (("仅现存", "计入预报"), ("计入预报", "仅现存")):
            cfg, _ = agreed(prepare(spec()), good)
            fn = Mock(side_effect=compute)
            trial = runner(cfg, result_tools={TOOLS: fn})
            advance(trial, RECORD)
            wrong = trial.accept(ask(bad))
            self.assertFalse(wrong["ok"])
            self.assertEqual(trial.steps[-1]["proposed"], ask(bad)["answers"])
            self.assertIn(good, wrong["result"]["error"])
            self.assertFalse(trial.accept({"tool": "compute", "options": {"basis": "net"}})["ok"])
            fn.assert_not_called()
            pick = advance(trial, ask(good))
            result = advance(trial, {"tool": "compute", "decision": pick["decision"]})
            self.assertEqual(result["answers"], ask(good)["answers"])
            self.assertEqual(fn.call_args.args[0]["options"]["basis"], "net" if good == "仅现存" else "gross")
            self.assertFalse(trial.bound.snapshot["decision"]["unbound"])

    def test_standalone_and_workspace_delivery_or_defer_without_writing_files(self):
        for stop in (False, True):
            root = Path(self.enterContext(TemporaryDirectory()))
            packet = prepare(spec())
            readings = [ask()["answers"], {"measure": None} if stop else ask()["answers"]]
            cfg, _ = option_study.reconcile(packet, answers(packet, readings), pin=fingerprint(packet))
            b = bundle(cfg)
            for name, data in package.entries(b).items():
                path = root / name
                path.parent.mkdir(exist_ok=True, parents=True)
                path.write_bytes(data)
            (root / INPUT[0][0]).write_bytes(INPUT[0][1])
            steps = [RECORD, ask("计入预报")]
            if stop:
                steps.append({"tool": "defer", "questions": ["measure"]})
                seq = steps
            else:
                payloads = []

                def provider(payload):
                    payloads.append(deepcopy(payload))
                    return compute(payload)

                trial = runner(cfg, result_tools={TOOLS: provider})
                advance(trial, RECORD)
                confirm = {"tool": "decide", "use": "policy"}
                choice = advance(trial, confirm)
                msg = {"tool": "compute", "decision": choice["decision"]}
                selected = advance(trial, msg)
                payload, = payloads
                request = fingerprint({**payload, "id": TOOLS[0], "sha256": TOOLS[1]})
                response = {"request": request, "datasets": compute(payload)}
                steps[:0] = [{"tool": "record", "items": [{"id": "sorted", "sql": "SELECT 1 FROM T1 ORDER BY 数量"}]},
                             confirm]
                steps += [confirm, msg, {"tool": "draft", "result": selected["result"]}, *INSPECT, DONE]
                seq = [*steps[:6], response, *steps[6:]]
            args = [sys.executable, "-sB", "-m", "kowiki.agent", "run", "--agent", "agent.json",
                    "--pin", b["digest"], "--scope", "试做", "--input", INPUT[0][0], "--trial",
                    "--stdio", "--result-tool", "@".join(TOOLS), "--out", "frozen"]
            proc = subprocess.run(args, cwd=root, input="".join(definition.encode(x) + "\n" for x in seq),
                                  capture_output=True, encoding="utf8", timeout=45)
            self.assertEqual(proc.returncode, int(stop), proc.stderr[-800:])
            frames = [json.loads(line) for line in proc.stdout.splitlines()]
            self.assertFalse(any("未公开材料" in frame["prompt"] for frame in frames if "prompt" in frame))
            self.assertEqual(sum("request" in frame for frame in frames), int(not stop))
            folder = root / "frozen"
            store = Store(root / "workspace")
            scripted = iter(steps)
            host = Mock(side_effect=compute)

            def invoke(prompt, **kwargs):
                answer = definition.encode(next(scripted))
                return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

            def trial_run():
                return agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]},
                                                   INPUT, "试做", {}, None, result_tools={TOOLS: host})

            with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(
                    agent_host.bridge, "enabled", return_value=True):
                if stop:
                    self.assertEqual([f.name for f in folder.iterdir()], ["run.json"])
                    self.assertEqual(frames[-1]["kind"], "clarification")
                    with self.assertRaisesRegex(ValueError, "需确认"):
                        trial_run()
                    host.assert_not_called()
                    continue
                saved = trial_run()
            host.assert_called_once()
            state, previous, _, files, checked, changed = cli.read_result(folder, b)
            self.assertFalse(changed or previous["incomplete"])
            for chain in (previous["steps"], saved["agentRun"]["steps"]):
                self.assertEqual(chain[0]["reads"], [])
                self.assertFalse(chain[1]["ok"])
                self.assertFalse(chain[3]["ok"])
                self.assertEqual(chain[4]["decisionMode"], "policy")
            self.assertEqual(previous["agent"]["digest"], b["digest"])
            self.assertEqual(state["deliveryPlan"], saved["deliveryPlan"])
            self.assertEqual(checked["fileCheck"]["alignment"], saved["agentReview"]["fileCheck"]["alignment"])
            self.assertEqual(saved["agentRun"]["resultDigest"], previous["resultDigest"])
            self.assertEqual(agent_host.frozen_outputs(store, saved)["xlsx"], files["xlsx"])


if __name__ == "__main__":
    unittest.main()
