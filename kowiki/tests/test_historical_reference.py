"""A stocktaking example where one answer has evidence and the joint method does not."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch

from kowiki.agent import cli, definition, package
from kowiki.agent.authoring import option_study
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests.test_alternatives import EXTRA, close, coupled, submit, trial, try_one
from kowiki.tests.test_bound_delivery import DONE, INPUT, INSPECT, RECORD, TOOLS, compute
from kowiki.tests.test_option_decisions import advance, answers
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store

QUOTE = "仅月末关账，排除预报库存。\n平时如何清点未定。"
READING = {"when": "仅已关账的月末库存", "preference": "不纳入预报库存", "limits": "不能据此推定平时的口径"}
NET = {"tool": "decide", "answers": {"measure": "仅现存", "cutoff": "排除"}}
GROSS = {"tool": "decide", "answers": {"measure": EXTRA, "cutoff": "保留"}}


def studied(*, source=QUOTE, request="", invalid=False, **options):
    base = coupled()
    args = dict(pin=base["digest"], scope="试做", request=request)
    packet = option_study.prepare(base, **args, originals={"私有来源甲": source, "乙": "另一记录"},
                                  confirmations={"复核": "不对外披露"})
    replies = answers(packet, [{"measure": None, "cutoff": "排除"}] * 2)
    for reply in replies:
        reply["answer"] = reply["answer"].replace('"E1"', '"E2"')
    if invalid:
        replies[0]["answer"] = "null"
    _, record = option_study.reconcile(packet, replies, pin=fingerprint(packet), withhold_invalid=True)
    agent = option_study.alternatives(base, **args, record=record, study_pin=fingerprint(record), **options)
    return agent, record


def project(agent, record, **options):
    args = dict(pin=agent["digest"], scope="试做", request="", attachments=INPUT, study_pin=fingerprint(record),
                refs=["E2", "E3"])
    return option_study.reference(agent, record=record, **{**args, **options})


def start(agent, packet=None, *, inputs=INPUT, **kw):
    options = {} if packet is None else dict(reference_pin=fingerprint(packet), reference_reader=lambda _: packet)
    return Run(agent, inputs, "试做", pin=agent["digest"], allow_trial=True,
               result_tools={TOOLS: compute}, **{**options, **kw})


class Reference(unittest.TestCase):
    def test_quote_and_conditional_reading_come_from_pinned_study_without_promoting_answers(self):
        for invalid in (False, True):
            b, record = studied(invalid=invalid)
            unchanged = deepcopy(b)
            self.assertEqual(record["rules"], {})
            self.assertEqual(set(record["pending"]), {"measure", "cutoff"})
            for reading in (None, READING):
                p = project(b, record, reading=reading)
                self.assertEqual(p["display"], {"refs": ["E2", "E3"], **(
                    {"reading": READING} if reading else {"quote": QUOTE})})
                self.assertEqual(p["target"]["study"], fingerprint(record))
                self.assertNotIn("私有来源", str(p))
                self.assertNotIn("不对外披露", str(p))
                run = start(b, p)
                advance(run, RECORD)
                ctx = run.context()
                self.assertEqual(ctx["historicalReference"]["refs"], ["E2", "E3"])
                ctx["historicalReference"].clear()
                self.assertIn("E2", run.prompt())
                self.assertFalse(run.accept({"tool": "decide", "use": "advice"})["ok"])
                self.assertFalse(run.accept({"tool": "decide", "use": "historicalReference"})["ok"])
                self.assertFalse(run.accept({"tool": "decide", "answers": {"cutoff": "排除"}})["ok"])
                self.assertEqual(run.bound.pool.cfg["advice"]["rules"], {})
            self.assertEqual(b, unchanged)

    def test_cherry_picked_sources_and_unreviewed_shapes_are_refused(self):
        b, record = studied()
        for refs in ([], "E2", ["E0"], ["E1"], ["E5"], ["E2", "E4"], ["E3", "E2"], ["E2", "E2"]):
            with self.subTest(refs=refs), self.assertRaises(ValueError):
                project(b, record, refs=refs)
        gap, sparse = studied(source=QUOTE.replace("\n", "\n\n"))
        with self.assertRaises(ValueError):
            project(gap, sparse)
        for opts in ({"request": "变更"}, {"scope": "其他"}, {"pin": "0"*64}, {"study_pin": "0"*64},
                     *({"reading": value} for value in [
                         "", {}, {**READING, "limits": ""}, {**READING, "when": "a"*475},
                         {**READING, "use": "advice"}, {**READING, "preference": "甲\n乙"},
                     ])):
            with self.subTest(opts=opts), self.assertRaises(ValueError):
                project(b, record, **opts)
        other, other_record = studied(source="限同一条件，保留预报。\n不涉及平时清点。")
        with self.assertRaises(ValueError):
            project(b, other_record)
        with self.assertRaises(ValueError):
            project(other, record)
        record["evidence"]["E2"]["text"] = "伪造"
        with self.assertRaises(ValueError):
            project(b, record)

    def test_reauthorization_is_per_prompt_and_withholding_never_invalidates_prior_calculations(self):
        b, record = studied()
        p = project(b, record)
        reader = Mock(side_effect=[p, None, None])
        run = start(b, p, reference_reader=reader)
        plain = start(b)
        self.assertEqual(plain.prompt(), run.prompt())
        self.assertFalse(reader.called)
        for item in (plain, run):
            advance(item, RECORD)
        context = run.context()
        self.assertEqual(context.pop("historicalReference")["quote"], QUOTE)
        self.assertEqual(context, plain.context())
        self.assertEqual(run.prompt(), plain.prompt())
        choice = advance(run, GROSS)
        self.assertNotIn("historicalReference", run.prompt())
        result = advance(run, {"tool": "compute", "decision": choice["decision"]})["result"]
        self.assertNotIn("historicalReference", run.prompt())
        self.assertIn(result, run.bound.pool.items)
        submit(run, result)
        self.assertNotIn("historicalReference", run.prompt())
        done = close(run)
        self.assertEqual(done["run"]["historicalReference"], {"pin": fingerprint(p), "offers": [
            {"step": 2, "shown": True}, {"step": 2, "shown": False}, {"step": 4, "shown": False}]})
        for call in reader.call_args_list:
            q, = call.args
            self.assertEqual(q, {**p["target"], "pin": fingerprint(p), "step": q["step"]})
        self.assertNotIn("预报库存", str(done))
        self.assertNotIn("预报库存", str(run.memory))
        self.assertNotIn("预报库存", str(run.job))

    def test_rejected_call_cannot_republish_the_reference_after_withdrawal(self):
        agent, record = studied()
        packet = project(agent, record)
        for name in ("decide", QUOTE):
            reader = Mock(side_effect=[packet, None])
            run = start(agent, packet, reference_reader=reader)
            advance(run, RECORD)
            echo = run.context()["historicalReference"]
            rejected = run.accept({"tool": name, "historicalReference": echo})
            self.assertFalse(rejected["ok"])
            self.assertNotIn("预报库存", str((rejected, run.prompt(), run.steps)))
            advance(run, {"tool": "defer", "gap": "待核范围"})
            self.assertNotIn("预报库存", str(run.finish()))

    def test_both_choices_survive_either_projection_and_nothing_is_forced(self):
        b, record = studied()
        for choice in (NET, GROSS):
            outputs = []
            for packet in (None, project(b, record), project(b, record, reading=READING)):
                run = start(b, packet)
                advance(run, RECORD)
                run.prompt()
                submit(run, try_one(run, choice))
                out = close(run)
                self.assertEqual("historicalReference" in out["run"], bool(packet))
                self.assertNotIn("预报库存", str(out))
                self.assertEqual(out["run"]["steps"][1]["answers"], choice["answers"])
                outputs.append((out["project"], out["run"]["adoption"], out["files"]))
            self.assertEqual(outputs[0], outputs[1])
            self.assertEqual(outputs[0], outputs[2])

    def test_authority_never_extends_to_other_versions_inputs_or_uses(self):
        b, record = studied()
        p = project(b, record)
        for bad in ({"reference_pin": fingerprint(p)}, {"reference_reader": lambda _: p},
                    {"reference_pin": "", "reference_reader": lambda _: p}):
            with self.assertRaises(ValueError):
                start(b, **bad)
        with self.assertRaises(ValueError):
            start(trial(), p)
        with self.assertRaises(ValueError):
            start(coupled(), p)
        changed, same = studied(use="baseline", method=GROSS["answers"])
        self.assertEqual(same, record)
        other, _ = studied(source="其他。\n新资料。")
        fake = deepcopy(p)
        fake["display"]["reading"] = {"options": {"basis": "gross"}}
        for run in (start(b, p, inputs=[("异版.csv", INPUT[0][1])]), start(changed, p), start(other, p),
                    start(b, p, reference_pin="1"*64), start(b, fake), start(b, p, reference_reader=lambda _: {})):
            advance(run, RECORD)
            with self.assertRaises(ValueError):
                run.prompt()
        run = start(changed, project(changed, same))
        advance(run, RECORD)
        run.prompt()
        key = try_one(run, NET)
        self.assertFalse(run.accept({"tool": "draft", "result": key})["ok"])
        submit(run, try_one(run, GROSS))
        self.assertTrue(close(run)["run"]["adoption"]["baseline"])

    def test_stdio_rejects_misdirected_or_replayed_host_frames(self):
        host = Mock(driver="stdio")
        read = cli._reference_reader("1"*64, host)
        def respond(query, req, nonce):
            self.assertEqual(req, fingerprint({"reference": query, "nonce": nonce}))
            return definition.encode({"request": req, "packet": None})
        host.reference.side_effect = respond
        self.assertIsNone(read({}))
        host.reference.side_effect = None
        host.reference.return_value = respond(*host.reference.call_args.args)
        with self.assertRaises(ValueError):
            read({})
        with self.assertRaises(ValueError):
            cli._reference_reader("1"*64, Mock(driver="host"))
        with self.assertRaises(ValueError):
            cli._reference_reader("1"*64, None)


    def test_portable_stdio_and_workspace_show_the_same_reference_and_keep_the_same_artifacts(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        b, record = studied()
        packet = project(b, record, reading=READING)
        pin = fingerprint(packet)
        for name, content in package.entries(b).items():
            self.assertNotIn(READING["when"].encode(), content)
            self.assertNotIn("私有来源甲".encode(), content)
            path = root / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(content)
        (root / INPUT[0][0]).write_bytes(INPUT[0][1])
        probe = start(b)
        advance(probe, RECORD)
        decision = advance(probe, GROSS)["decision"]
        calculation = {"tool": "compute", "decision": decision}
        key = advance(probe, calculation)["result"]
        steps = [RECORD, GROSS, calculation, {"tool": "draft", "result": key}, *INSPECT, DONE]
        cmd = [sys.executable, "-sB", "-m", "kowiki.agent"]
        common = ["--agent", "agent.json", "--pin", b["digest"], "--trial"]
        release = ["--reference-pin", pin]
        command = [*cmd, "run", *common, "--scope", "试做", "--input", INPUT[0][0], "--out", "job",
                   "--stdio", "--result-tool", "@".join(TOOLS), *release]
        prompts, queries = [], []
        with subprocess.Popen(command, cwd=root, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE) as proc:
            try:
                for step in steps:
                    raw = proc.stdout.readline()
                    while raw and "prompt" not in (frame := json.loads(raw)):
                        if "reference" in frame:
                            q = frame["reference"]
                            self.assertEqual(q, {**packet["target"], "pin": pin, "step": len(prompts) + 1})
                            queries.append(q)
                            self.assertEqual(frame["request"], fingerprint({"reference": q, "nonce": frame["nonce"]}))
                            reply = {"request": frame["request"], "packet": packet}
                        else:
                            op = frame["operation"]
                            self.assertEqual(frame["request"], fingerprint(op))
                            reply = {"request": frame["request"],
                                     "datasets": compute({k: op[k] for k in ("inputs", "options")})}
                        proc.stdin.write((definition.encode(reply) + "\n").encode())
                        proc.stdin.flush()
                        raw = proc.stdout.readline()
                    self.assertTrue(raw)
                    prompts.append(frame["prompt"])
                    proc.stdin.write((definition.encode(step) + "\n").encode())
                    proc.stdin.flush()
                out, err = proc.communicate(timeout=45)
                self.assertEqual(proc.returncode, 0, err[-900:])
            finally:
                if proc.poll() is None:
                    proc.kill()
        done = json.loads(out)
        self.assertEqual([i+1 for i, p in enumerate(prompts) if READING["when"] in p], [2, 4])
        self.assertEqual([q["step"] for q in queries], [2, 4])
        self.assertEqual(done["historicalReference"]["pin"], pin)
        self.assertTrue(all(pin not in p and "私有来源甲" not in p and QUOTE.splitlines()[0] not in p for p in prompts))
        for item in (root / "job").iterdir():
            self.assertNotIn(READING["when"].encode(), item.read_bytes())
        verify = [*cmd, "verify", *common, "--dir", "job", "--run-pin", done["run"],
                  "--result-pin", done["resultDigest"]]
        for extra in ([], ["--reference-pin", "1"*64], release):
            check = subprocess.run([*verify, *extra], cwd=root, capture_output=True, timeout=45)
            self.assertEqual(check.returncode, 0 if extra == release else 2, check.stderr[-900:])
        workspace_steps = iter(steps)
        observed = []
        def invoke(prompt, **_):
            observed.append(prompt)
            answer = definition.encode(next(workspace_steps))
            return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

        store = Store(root / "workspace")
        reader = Mock(return_value=packet)
        with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
            saved = agent_host.checkpoint_trial(store, {"checkpointTrial": b, "id": b["id"]}, INPUT, "试做", {}, None,
                                               result_tools={TOOLS: compute}, reference_pin=pin, reference_reader=reader)
        self.assertEqual([call.args[0] for call in reader.call_args_list], queries)
        self.assertEqual(saved["agentRun"]["historicalReference"], done["historicalReference"])
        self.assertEqual(saved["agentRun"]["adoption"], done["adoption"])
        state, run, _, files, checked, changed = cli.read_result(root / "job", b)
        self.assertFalse(changed)
        self.assertEqual(run["id"], done["run"])
        self.assertEqual(state["deliveryPlan"], saved["deliveryPlan"])
        actual = agent_host.frozen_outputs(store, saved)
        # The workspace assigns a project id and title to presentation properties and notes.
        for fmt in files:
            self.assertEqual(saved["agentReview"]["fileCheck"]["files"][fmt]["readback"],
                             checked["fileCheck"]["files"][fmt]["readback"])
            if fmt != "pptx":
                self.assertEqual(actual[fmt], files[fmt])
        self.assertEqual(observed, [p.replace(digest(files["pptx"]), digest(actual["pptx"])) for p in prompts])
        self.assertNotIn(READING["when"], str(saved))
