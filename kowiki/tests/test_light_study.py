"""Synthetic trial with a reference, no executable recommendation and no Office requirement."""

import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from kowiki.agent import bindings, cli, definition, delivery, package, runtime
from kowiki.agent.authoring import option_study, passages
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests.test_alternatives import CHECK, NO, PIN, close, coupled, submit, try_one
from kowiki.tests.test_bound_delivery import INPUT, RECORD, TOOLS, compute
from kowiki.tests.test_historical_reference import GROSS, NET, QUOTE, READING, start, studied
from kowiki.tests.test_option_decisions import advance
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store


def prepare():
    base = coupled()
    packet = passages.prepare(base, pin=base["digest"], scope="试做",
                              originals={"旧记录甲": QUOTE, "旧记录乙": "适用范围另定", "旧记录丙": "年度关账另核。"})
    return base, packet


def reconcile(packet, raw, *, pin):
    return passages.reconcile(packet, {"packet": pin, "answer": raw}, pin=pin)


def light(*, request="", **kwargs):
    base, packet = prepare()
    rec = reconcile(packet, '{"keep":["E1","E4"],"review":["E3"]}', pin=fingerprint(packet))
    lock = dict(record=rec, study_pin=fingerprint(rec))
    agent = option_study.alternatives(base, pin=base["digest"], scope="试做", request=request,
                                      passage="E1", **lock, **kwargs)
    args = dict(pin=agent["digest"], scope="试做", request=request, attachments=INPUT, refs=["E1"], **lock)
    return agent, option_study.reference(agent, **args), args


class LightStudy(unittest.TestCase):
    def test_reply_must_belong_to_this_batch_and_stay_out_of_advice(self):
        base, packet = prepare()
        other = passages.prepare(base, pin=base["digest"], scope="试做",
                                 originals={"材料": "另见合同，尚未核实。"})
        raw = '{"keep":["E1"],"review":[]}'
        response = {"packet": fingerprint(packet), "answer": raw}
        for reply in (raw, response):
            with self.subTest(reply=reply), self.assertRaises(ValueError):
                passages.reconcile(other, reply, pin=fingerprint(other))
        _, _, args = light()
        _, policy = studied()
        mixed = {**policy, **args["record"]}
        for approval in ({}, {"passage": "E1"}):
            with self.subTest(approval=approval), self.assertRaises(ValueError):
                option_study.alternatives(base, pin=base["digest"], scope="试做", request="",
                                          record=mixed, study_pin=fingerprint(mixed), **approval)

    def test_reference_waits_for_applicable_evidence_and_errors_never_echo_sql(self):
        agent, packet, args = light()
        extra = [*INPUT, ("其他.csv", "备注\n活动\n".encode())]
        wrong = option_study.reference(agent, **{**args, "attachments": extra})
        reader = Mock(return_value=wrong)
        run = start(agent, wrong, inputs=extra, reference_reader=reader)
        advance(run, {"tool": "record", "items": [{"id": "note", "label": "备注", "sql": "SELECT A FROM T2"}]})
        self.assertNotIn("historicalReference", run.context())
        reader.assert_not_called()
        for standard in (False, True):
            with self.subTest(standard=standard):
                reader = Mock(side_effect=[packet, None])
                run = start(agent, packet, reference_reader=reader, standard_context=standard, stop_at_selection=True)
                advance(run, RECORD)
                self.assertIn("预报库存", run.prompt())
                field = "预报库存"
                failed = run.accept({"tool": "record", "items": [
                    {"id": "tmp", "label": "复查", "sql": f'SELECT "{field}" FROM T1'}]})
                self.assertFalse(failed["ok"])
                self.assertIn("columns", failed["result"]["error"])
                self.assertNotIn(field, str((failed, run.prompt(), run.steps)))
                advance(run, {"tool": "record", "items": [{"id": "again", "label": "复查", "sql": "SELECT A FROM T1"}]})
                self.assertNotIn(field, run.prompt())
                submit(run, try_one(run, NET))
                self.assertNotIn(field, str(run.finish()))

    def test_observation_never_counts_as_a_preview_or_submitted_draft(self):
        agent, _, _ = light()
        with self.assertRaises(ValueError):
            start(agent, stop_at_selection=True, render_check=True)
        for pause in (False, True):
            run = start(agent, stop_at_selection=True)
            advance(run, RECORD)
            if pause:
                advance(run, {"tool": "defer", "questions": ["measure"]})
            else:
                submit(run, try_one(run, NET))
            report = run.diagnostics()
            self.assertIsNone(report["firstPreview"])
            self.assertEqual(report["stop"], "clarification" if pause else "selection")

    def test_observation_and_full_handoff_are_mutually_exclusive(self):
        agent, packet, _ = light()
        def attempt(stop):
            run = start(agent, packet, stop_at_selection=stop)
            advance(run, RECORD)
            run.prompt()
            submit(run, try_one(run, GROSS))
            return run.finish() if stop else close(run)
        observed, delivered = attempt(True), attempt(False)
        run, snapshot = observed["run"], observed["selection"]
        self.assertEqual(snapshot, delivered["project"]["deliveryPlan"]["snapshot"])
        with self.assertRaises(ValueError):
            delivery.check_handoff(run, delivered["project"], delivered["review"], agent["delivery"]["binding"])
        folder = Path(self.enterContext(TemporaryDirectory())) / "mixed"
        cli._save(delivered, folder)
        (folder / "selection.json").write_text(definition.encode(snapshot), encoding="utf-8")
        with self.assertRaises(ValueError):
            cli.read_result(folder, agent)
        spliced = {**run, **{k: delivered["run"][k] for k in ("basis", "sceneDigest", "evaluationDigest")}}
        spliced["id"] = fingerprint({k: v for k, v in spliced.items() if k != "id"})
        other = folder.parent / "spliced"
        cli._save(delivered, other)
        (other / "run.json").write_text(definition.encode(spliced), encoding="utf-8")
        with self.assertRaises(ValueError):
            cli.read_result(other, agent)
        with self.assertRaises(ValueError):
            cli._save({**delivered, "selection": snapshot}, folder.parent / "wrong")
        options = dict(pin=agent["digest"], scope="试做", instruction="", reference_pin=fingerprint(packet),
                       run_pin=run["id"], result_pin=snapshot["digest"])
        def check(record=run, selected=snapshot, inputs=INPUT, **changes):
            return runtime.verify_selection(agent, inputs, record, selected, **{**options, **changes})
        self.assertTrue(check()["observed"])
        for changed in ({"reference_pin": None}, {"run_pin": "0"*64}, {"result_pin": "0"*64},
                        {"instruction": "另一次"}, {"scope": "另一区域"},
                        {"inputs": [("异版.csv", INPUT[0][1])]}):
            with self.subTest(changed=changed), self.assertRaises(ValueError):
                check(**changed)
        for patch_run in ({"mode": "chat"}, {"delivered": True}, {"basis": "0"*64},
                          {"agent": {**run["agent"], "version": "9.0.0"}},
                          {"historicalReference": {**run["historicalReference"], "offers": [{"step": 0, "shown": True}]}}):
            copy = {**run, **patch_run}
            copy["id"] = fingerprint({k: v for k, v in copy.items() if k != "id"})
            with self.subTest(patch=patch_run), self.assertRaises(ValueError):
                check(record=copy, run_pin=copy["id"])

    def test_empty_is_valid_unknown_split_duplicate_and_malformed_are_not(self):
        base, packet = prepare()
        pin = fingerprint(packet)
        rec = reconcile(packet, '{"keep":[],"review":[]}', pin=pin)
        self.assertEqual(rec["keep"], {})
        for raw in ('null', '{}', '{"keep":["E2"],"review":[]}', '{"keep":["E1"],"review":["E1"]}',
                    '{"keep":["E4","E4"],"review":[]}', '{"keep":[],"review":[],"keep":[]}',
                    '{"keep":[],"review":[],"use":"advice"}', '{"keep":[{}],"review":[]}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                reconcile(packet, raw, pin=pin)
        packet["blocks"]["E1"]["display"]["quote"] = "变更"
        with self.assertRaises(ValueError):
            reconcile(packet, '{"keep":["E1"],"review":[]}', pin=pin)
        for text in ["", "甲\n\n例外", "字"*481, "\n".join(["例外"]*7)]:
            with self.assertRaises(ValueError):
                passages.prepare(base, pin=base["digest"], scope="试做", originals={"来源": text})

    def test_indentation_and_windows_breaks_survive_exactly(self):
        base, _ = prepare()
        text = "只在月末使用。\r\n　 例外按本次委托。"
        batch = passages.prepare(base, pin=base["digest"], scope="试做", originals={"条款": text})
        rec = reconcile(batch, '{"keep":["E1"],"review":[]}', pin=fingerprint(batch))
        display = passages.display(rec, pin=fingerprint(rec), agent=base["digest"], scope="试做", key="E1")
        self.assertEqual(display, {"refs": ["E1", "E2"], "quote": text})
        for bad in ("注\r断行", "注\r\n　 ", "注\x00"):
            with self.assertRaises(ValueError):
                passages.prepare(base, pin=base["digest"], scope="试做", originals={"条款": bad})

    def test_per_trial_approval_covers_exact_block_only_and_no_release(self):
        agent, packet, args = light()
        self.assertEqual(packet["display"], {"quote": QUOTE, "refs": ["E1", "E2"]})
        self.assertNotIn("旧记录甲", str(packet))
        self.assertNotIn("适用范围另定", str(packet))
        self.assertNotIn("仅月末关账", str(agent))
        for opts in ({"reading": READING}, {"request": "变更"}, {"study_pin": "8"*64},
                     *({"refs": v} for v in [[], ["E1", "E2"], ["E2"], ["E3"], ["E4"]])):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                option_study.reference(agent, **{**args, **opts})
        base = coupled()
        for opts in ({"passage": "E2"}, {"passage": "E3"}, {"scope": "其他范围"}, {"passage": None}):
            with self.assertRaises(ValueError):
                option_study.alternatives(base, pin=base["digest"], request="", record=args["record"],
                                          study_pin=args["study_pin"], **{"scope": "试做", "passage": "E1", **opts})
        args["record"]["keep"]["E1"]["display"]["quote"] = "截断"
        with self.assertRaises(ValueError):
            option_study.reference(agent, **args)
        agent["status"] = "released"
        agent["digest"] = fingerprint({k: v for k, v in agent.items() if k != "digest"})
        with self.assertRaises(ValueError):
            definition.verify(agent, pin=agent["digest"])

    def test_forged_repin_mismatched_input_and_withdrawal(self):
        agent, packet, _ = light()
        for changes in ({"quote": "少一条\n例外"}, {"refs": ["E3", "E4"]}):
            altered = deepcopy(packet)
            altered["display"].update(changes)
            run = start(agent, altered)
            advance(run, RECORD)
            with self.assertRaises(ValueError):
                run.prompt()
        other = start(agent, packet, inputs=[("其他.csv", INPUT[0][1])])
        advance(other, RECORD)
        with self.assertRaises(ValueError):
            other.prompt()
        reader = Mock(side_effect=[packet, None])
        run = start(agent, packet, stop_at_selection=True, reference_reader=reader)
        self.assertNotIn("仅月末关账", run.prompt())
        advance(run, RECORD)
        self.assertIn("仅月末关账", run.prompt())
        key = try_one(run, GROSS)
        self.assertNotIn("仅月末关账", run.prompt())
        submit(run, key)
        result = run.finish()
        self.assertEqual([o["shown"] for o in result["run"]["historicalReference"]["offers"]], [True, False])
        self.assertNotIn("仅月末关账", str(result))

    def test_selection_is_an_observation_preserves_exploration_and_rejects_relabeling(self):
        agent, packet, _ = light(use="baseline", method=GROSS["answers"], required_trials=[NET["answers"]])
        with self.assertRaises(ValueError):
            start(coupled(), stop_at_selection=True)
        run = start(agent, packet, stop_at_selection=True)
        advance(run, RECORD)
        self.assertFalse(run.accept({"tool": "decide", "use": "advice"})["ok"])
        key = try_one(run, GROSS)
        self.assertFalse(run.accept({"tool": "draft", "result": key})["ok"])
        other = try_one(run, NET)
        self.assertFalse(run.accept({"tool": "draft", "result": other})["ok"])
        with patch.object(bindings, "materialize", side_effect=AssertionError("unexpected rendering")):
            submit(run, key)
            result = run.finish()
        observed, snapshot = result["run"], result["selection"]
        self.assertTrue(observed["incomplete"])
        self.assertFalse(observed["adoption"]["baseline"])
        self.assertFalse(any(result[k] for k in ("files", "project", "review")))
        self.assertEqual(snapshot["digest"], observed["resultDigest"])
        for corrupt in ("baseline", "preview", "result", "answers", "label"):
            changed = deepcopy(observed)
            if corrupt == "baseline":
                changed["adoption"]["baseline"] = True
            elif corrupt == "label":
                changed["businessAccepted"] = True
            elif corrupt == "result":
                changed["resultDigest"] = "c"*64
            elif corrupt == "preview":
                changed["steps"][-1]["preview"] = {}
            else:
                next(s for s in changed["steps"] if s["tool"] == "decide" and s["ok"])["answers"] = NET["answers"]
            with self.subTest(corrupt=corrupt), self.assertRaises(ValueError):
                delivery.check_selection(changed, snapshot, run.bound.binding, run.files.docs, graph=run.graph,
                                         scope="试做", instruction="")

    def test_multi_selection_keeps_the_required_order_and_never_changes_the_use(self):
        agent, packet, _ = light(use="compare", vary=["measure"])
        run = start(agent, packet, stop_at_selection=True)
        advance(run, RECORD)
        first, second = try_one(run, GROSS), try_one(run, NET)
        self.assertFalse(run.accept({"tool": "draft", "result": first})["ok"])
        submit(run, second, first)
        result = run.finish()
        self.assertEqual(result["run"]["adoption"]["use"], "compare")
        self.assertEqual([row["digest"][:16] for row in result["selection"]["results"]], [second, first])

    def test_rejected_check_and_defer_do_not_count_as_selected(self):
        agent, packet, _ = light(use="baseline", check=CHECK)
        run = start(agent, packet, result_checks={PIN: lambda data: NO}, stop_at_selection=True)
        advance(run, RECORD)
        key = try_one(run, NET)
        self.assertFalse(run.accept({"tool": "draft", "result": key})["ok"])
        advance(run, {"tool": "defer", "questions": ["measure"]})
        result = run.finish()
        self.assertNotIn("selection", result)
        self.assertFalse(result["files"])

    def test_diagnostic_retains_static_repairs_after_withdrawal(self):
        agent, packet, _ = light()
        for bad, hint in (({**RECORD, "view": "other"}, "compact"),
                          ({"tool": "record", "items": RECORD["items"] * 65}, "64"),
                          (RECORD, "id")):
            with self.subTest(hint=hint):
                run = start(agent, packet)
                advance(run, RECORD)
                self.assertIn("预报库存", run.prompt())
                event = run.accept(bad)
                self.assertFalse(event["ok"])
                self.assertIn(hint, event["result"]["error"])
                self.assertNotIn("预报库存", str(event))

    def test_selection_verification_normalizes_request_and_scope_like_the_run(self):
        agent, packet, _ = light(request="按现存")
        run = start(agent, packet, stop_at_selection=True, instruction="按现存\n")
        advance(run, RECORD)
        run.prompt()
        submit(run, try_one(run, NET))
        result = run.finish()
        pins = dict(pin=agent["digest"], run_pin=result["run"]["id"], result_pin=result["selection"]["digest"],
                    reference_pin=fingerprint(packet))
        for text in ("按现存", "按现存\n"):
            self.assertTrue(runtime.verify_selection(agent, INPUT, result["run"], result["selection"],
                scope=" 试做 ", instruction=text, **pins)["observed"])
        with self.assertRaises(ValueError):
            runtime.verify_selection(agent, INPUT, result["run"], result["selection"],
                                     scope="试做", instruction="按现存加预报", **pins)

    def test_duplicate_keys_are_rejected_before_verifying_a_receipt(self):
        path = Path(self.enterContext(TemporaryDirectory())) / "run.json"
        for data in ('{"businessAccepted":true,"businessAccepted":false}',
                     '{"adoption":{"use":"baseline","use":"proposal"}}'):
            path.write_text(data, encoding="utf-8")
            with self.assertRaises(ValueError):
                cli._json(path)

    def test_portable_stdio_and_workspace_keep_original_prompts_and_match_full_run(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        request = "按委托核对\n"
        agent, packet, _ = light(request=request.strip())
        pin = fingerprint(packet)
        for name, content in package.entries(agent).items():
            self.assertNotIn("仅月末关账".encode(), content)
            dest = root / name
            dest.parent.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(content)
        (root / INPUT[0][0]).write_bytes(INPUT[0][1])
        normal = start(agent, packet, instruction=request)
        prompts, commands = [], []

        def issue(msg):
            prompts.append(normal.prompt())
            commands.append(msg)
            return advance(normal, msg)

        issue(RECORD)
        decision = issue(GROSS)["decision"]
        key = issue({"tool": "compute", "decision": decision})["result"]
        issue({"tool": "draft", "result": key})
        full = close(normal)
        self.assertTrue(full["files"])
        work = iter(commands)
        mirror = []
        def invoke(prompt, **_):
            mirror.append(prompt)
            answer = definition.encode(next(work))
            return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}
        with (patch.object(agent_host.bridge, "enabled", return_value=True),
              patch("kowiki.agent.dsh.run", side_effect=invoke),
              patch.object(agent_host, "_keep_files", side_effect=AssertionError("unexpected publication"))):
            result = agent_host.checkpoint_trial(Store(root / "workspace"), {"checkpointTrial": agent, "id": agent["id"]},
                                                 INPUT, "试做", {"request": request}, None,
                                                 result_tools={TOOLS: compute}, reference_pin=pin,
                                                 reference_reader=lambda _: packet, stop_at_selection=True)
        self.assertEqual(mirror, prompts)
        cmd = [sys.executable, "-sB", "-m", "kowiki.agent"]
        common = ["--agent", "agent.json", "--pin", agent["digest"], "--trial", "--reference-pin", pin]
        run = [*cmd, "run", *common, "--scope", "试做 ", "--request", request, "--input", INPUT[0][0], "--out", "job",
               "--result-tool", "@".join(TOOLS), "--stdio", "--stop-at-selection"]
        with subprocess.Popen(run, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                for expected, reply in zip(prompts, commands, strict=True):
                    while True:
                        frame = json.loads(proc.stdout.readline())
                        if "prompt" in frame:
                            self.assertEqual(frame["prompt"], expected)
                            break
                        if "reference" in frame:
                            self.assertEqual(frame["request"], fingerprint({"reference": frame["reference"],
                                                                           "nonce": frame["nonce"]}))
                            response = {"packet": packet}
                        else:
                            op = frame["operation"]
                            self.assertEqual(frame["request"], fingerprint(op))
                            response = {"datasets": compute({k: op[k] for k in ("inputs", "options")})}
                        proc.stdin.write((definition.encode({"request": frame["request"], **response})+"\n").encode())
                        proc.stdin.flush()
                    proc.stdin.write((definition.encode(reply)+"\n").encode())
                    proc.stdin.flush()
                out, err = proc.communicate(timeout=45)
                self.assertEqual(proc.returncode, 1, err[-800:])
            finally:
                if proc.poll() is None:
                    proc.kill()
        done = json.loads(out)
        self.assertTrue(done["done"] and done["observed"])
        self.assertFalse(done["ok"] or done["delivered"] or done["businessAccepted"] or done["evaluation"])
        self.assertEqual(done["kind"], "selection")
        self.assertEqual({p.name for p in (root / "job").iterdir()}, {"run.json", "selection.json"})
        snapshot = json.loads((root / "job/selection.json").read_text())
        self.assertEqual(snapshot, result["selection"])
        self.assertEqual(snapshot, full["project"]["deliveryPlan"]["snapshot"])
        with self.assertRaises((ValueError, FileNotFoundError)):
            cli.read_result(root / "job", agent)
        verify = [*cmd, "verify", *common, "--dir", "job", "--run-pin", done["run"], "--result-pin", done["resultDigest"]]
        self.assertNotEqual(subprocess.run(verify, cwd=root, capture_output=True, timeout=45).returncode, 0)
        verify[len(cmd)] = "verify-selection"
        verify.extend(["--scope", "试做 ", "--request", request, "--input", INPUT[0][0]])
        good = subprocess.run(verify, cwd=root, capture_output=True, timeout=45)
        self.assertEqual(good.returncode, 0, good.stderr)
        verdict = json.loads(good.stdout)
        self.assertTrue(verdict["observed"] and verdict["verified"])
        self.assertFalse(verdict["delivered"] or verdict["businessAccepted"])
        for name, original, field, forged in (
            ("run", (root / "job/run.json").read_text(encoding="utf-8"), '"businessAccepted":', 'true'),
            ("selection", definition.encode(snapshot), '"digest":', '"different"'),
        ):
            path = root / "job" / (name + ".json")
            path.write_text(original.replace(field, field + forged + "," + field, 1), encoding="utf-8")
            self.assertNotEqual(subprocess.run(verify, cwd=root, capture_output=True, timeout=45).returncode, 0)
            path.write_text(original, encoding="utf-8")
        (root / "job/delivery.xlsx").write_bytes(full["files"]["xlsx"])
        self.assertNotEqual(subprocess.run(verify, cwd=root, capture_output=True, timeout=45).returncode, 0)
