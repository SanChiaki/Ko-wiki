"""A pinned stock trial. No provider, scheduling knowledge or implicit choices."""

from copy import deepcopy
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from kowiki.agent import cli, definition, delivery, package, prompt_view
from kowiki.agent.authoring import option_study
from kowiki.agent.runtime import Run
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests.test_alternatives import submit, try_one
from kowiki.tests.test_bound_delivery import DONE, INPUT, INSPECT, RECORD, TOOLS, compute
from kowiki.tests.test_historical_reference import QUOTE, project, start, studied
from kowiki.tests.test_option_decisions import advance, ask, spec
from kowiki.workspace import agent_host
from kowiki.workspace.store import Store

FOCUS = {"tool": "inspect", "focus": ["audit"]}
CLEAR = {"tool": "inspect", "focus": []}
STANDARD = {"tool": "inspect", "view": "standard"}
COMPACT = {"tool": "inspect", "view": "compact"}
OUTLINE = {"tool": "inspect", "view": "outline"}
REQUEST = "请复核本批，本次到货与预报分开。"
RULE = "活动日可另列预报，退货批次例外。"
LIMIT = "未核验不能写入。"


def stock(large=True, *, link=None):
    fields = {f"col_{i}": {"label": f"登记项 {i}", "type": "string"} for i in range(20)}
    fields["unit"] = {"label": "盘点单位", "type": "string", "description": "整包" * (11000 if large else 1)}
    graph = {
        "objects": {"item": {"label": "货物", "fields": fields, "identity": "批次及货号"}},
        "decisions": {
            "base": {"label": "盘点范围", "inputs": ["item"], "results": {"count": {"label": "数量"}}},
            "audit": {
                "label": "复核", "goal": "分清实盘和预报", "inputs": ["item"], "outputs": [], "depends": ["base"],
                "functions": [{"id": "check", "kind": "check", "label": "区分预报", "statement": RULE}],
                "actions": [{"id": "lock", "label": "登记", "does": LIMIT}],
                "review": {"elements": [{"name": "现存", "group": "盘点", "listed": True, "results": ["audit.qty"]}],
                           "reads": [f"item.{k}" for k in fields],
                           "rules": {"a"*64: {"reads": [], "writes": ["audit.qty"], "basis": "open"}}},
                "results": {"qty": {"label": "在库量", "type": "integer"}},
            },
        },
        "relations": [], "guidance": "活动经验只供核对，本次委托优先。",
        "requirements": {"ask": {"question": "本次范围", "acceptance": "保留原始单位"}},
    }
    if link:
        audit = graph["decisions"]["audit"]
        audit["results"].update(net={"label": "净量"}, gross={"label": "含预报量"})
        audit["review"]["elements"][0]["results"] = ["audit." + link]
        audit["review"]["reads"].extend(["base.count", "item.unit"])
    binding = spec()
    b = definition.seal(agent_id="stock", edition="0.1.0", name="复核", goal="盘点本批",
                        ontology={}, graph=graph, delivery={"binding": binding, "formats": list(binding["outputs"])})
    return option_study.alternatives(b, pin=b["digest"], scope="试做", request=REQUEST)


def run(b, **kw):
    return Run(b, INPUT, "试做", instruction=REQUEST, pin=b["digest"], allow_trial=True,
               result_tools={TOOLS: compute}, **kw)


def body(task):
    return json.loads(task.prompt().rsplit("\n", 1)[1])


def graph(task):
    return body(task)["job"]["definition"]


class DeliveryContext(unittest.TestCase):
    def test_outline_needs_a_reader_choice_and_can_ride_with_evidence(self):
        b = stock()
        task, normal = run(b), run(b)
        self.assertEqual(task.prompt(), normal.prompt())
        self.assertIn(RULE, task.prompt())
        self.assertEqual(advance(task, {**RECORD, "view": "outline"}), advance(normal, RECORD))
        self.assertEqual(len(task.steps), 1)
        self.assertEqual(task.steps[0]["view"], "outline")
        self.assertEqual(task.bound.recorded, normal.bound.recorded)
        self.assertEqual(body(task)["events"], body(normal)["events"])
        self.assertEqual(body(task)["job"]["producer"], body(normal)["job"]["producer"])
        brief = graph(task)
        self.assertTrue(brief["outline"])
        self.assertEqual(brief["decisions"]["audit"]["functions"], ["区分预报"])
        self.assertIn("登记", brief["decisions"]["audit"]["actions"])
        for k in ("guidance", "requirements"):
            self.assertEqual(brief[k], graph(normal)[k])
        self.assertNotIn(RULE, task.prompt())
        self.assertIn(RULE, normal.prompt())
        self.assertLess(len(task.prompt().encode()), len(normal.prompt().encode()))
        chosen = try_one(task, ask("计入预报"))
        self.assertEqual(chosen, try_one(normal, ask("计入预报")))
        self.assertEqual(graph(task), brief)
        advance(task, FOCUS)
        self.assertIn(RULE, task.prompt())
        advance(task, CLEAR)
        self.assertEqual(graph(task), brief)
        advance(task, COMPACT)
        self.assertEqual(graph(task), graph(normal))
        advance(task, OUTLINE)
        self.assertEqual(graph(task), brief)
        advance(task, STANDARD)
        self.assertEqual(graph(task), task.definitions.index)
        advance(task, OUTLINE)
        other = try_one(task, ask())
        self.assertNotEqual(chosen, other)
        submit(task, chosen)
        for msg in (*INSPECT, DONE):
            advance(task, msg)
        task.finish()

    def test_failed_read_does_not_switch_view_and_retries_restore_rules(self):
        task = run(stock())
        for bad in ({"view": ["outline"]}, {"view": "outline", "focus": ["unknown"]},
                    {"view": "outline", "items": [{"id": "bad", "label": "未知", "sql": "SELECT * FROM T99"}]}):
            self.assertFalse(task.accept({**RECORD, **bad})["ok"])
            self.assertFalse(task.ledger.facts)
            self.assertEqual(task.context_view, "compact")
        for i, query in enumerate(("SELECT _row,A FROM T1 LIMIT 0", "SELECT count(*) FROM T1")):
            advance(task, {"tool": "record", "items": [{"id": f"r{i}", "label": "核对", "sql": query}],
                           "view": "outline"})
            self.assertFalse(task.steps[-1]["reads"])
            self.assertNotIn("view", task.steps[-1])
            self.assertEqual(task.context_view, "compact")
            self.assertIn(RULE, task.prompt())
        advance(task, {**RECORD, "view": "outline"})
        self.assertTrue(graph(task)["outline"])
        self.assertFalse(task.accept({"tool": "inspect", "view": "other"})["ok"])
        self.assertEqual(task.context_view, "outline")
        self.assertIn(RULE, task.prompt())
        advance(task, CLEAR)
        self.assertTrue(graph(task)["outline"])
        last = run(stock(), max_turns=2)
        advance(last, {**RECORD, "view": "outline"})
        self.assertIn(RULE, last.prompt())
        small = run(stock(False))
        advance(small, OUTLINE)
        self.assertIn(RULE, small.prompt())
        self.assertNotIn("outline", graph(small))

    def test_display_retains_prior_candidate_but_does_not_reissue_future_identifiers(self):
        b = stock()
        ref, live = run(b), run(b)
        for task in (ref, live):
            advance(task, RECORD)
        initial = try_one(live, ask())
        self.assertEqual(initial, try_one(ref, ask()))
        future = advance(ref, ask("计入预报"))
        advance(live, OUTLINE)
        advance(live, CLEAR)
        shifted = advance(live, ask("计入预报"))
        self.assertEqual(future["answers"], shifted["answers"])
        self.assertNotEqual(future["decision"], shifted["decision"])
        self.assertFalse(live.accept({"tool": "compute", "decision": future["decision"]})["ok"])
        self.assertIn(initial, body(live)["deliveryProgress"]["candidates"])
        submit(live, initial)
        for msg in (*INSPECT, DONE):
            advance(live, msg)
        live.finish()

    def test_presentation_is_stateless_and_keeps_rules_at_every_judgment(self):
        b = stock()
        task = run(b)
        original = deepcopy(b)
        legacy = run(b, standard_context=True)
        self.assertLess(len(task.prompt().encode()), len(legacy.prompt().encode()))
        index = task.definitions.index
        self.assertEqual(graph(legacy), index)
        for msg in (None, RECORD):
            if msg:
                advance(task, msg)
                advance(legacy, msg)
            self.assertEqual(body(task)["job"]["producer"], body(legacy)["job"]["producer"])
            self.assertEqual(body(task)["requestReview"]["request"], REQUEST)
            self.assertEqual(task.prompt().count(REQUEST), 1)
            self.assertEqual(task.context()["job"]["delivery"]["request"], REQUEST)
            self.assertIn(RULE, task.prompt())
            self.assertIn(LIMIT, task.prompt())
            self.assertIn("保留原始单位", task.prompt())
            self.assertNotIn("item.col_17", task.prompt())
            self.assertIn("item.col_17", legacy.prompt())
            self.assertEqual(graph(task)["decisions"]["audit"]["resultFields"], {"qty": ["在库量", "integer"]})
        decision = advance(task, ask())["decision"]
        self.assertNotIn(RULE, task.prompt())
        self.assertEqual(graph(task)["ruleDetails"], "focus")
        self.assertEqual(graph(task)["guidance"], index["guidance"])
        self.assertEqual(graph(task)["requirements"], index["requirements"])
        self.assertIn("分清实盘和预报", task.prompt())
        before = body(task)["deliveryProgress"]
        for invalid in ({"focus": ["unknown"]}, {"view": "published"}, {"focus": None}):
            self.assertFalse(task.accept({"tool": "inspect", **invalid})["ok"])
            self.assertIn(RULE, task.prompt())
            self.assertEqual(body(task)["deliveryProgress"], before)
        advance(task, FOCUS)
        expanded = graph(task)
        self.assertEqual(set(expanded["expanded"]), {"base", "audit", "item"})
        self.assertEqual(expanded["decisions"], task.definitions.full["decisions"])
        self.assertIn("盘点单位", task.prompt())
        advance(task, CLEAR)
        self.assertNotIn(RULE, task.prompt())
        net = advance(task, {"tool": "compute", "decision": decision})["result"]
        self.assertIn(RULE, task.prompt())
        gross = try_one(task, ask("计入预报"))
        self.assertNotEqual(gross, net)
        self.assertIn(RULE, task.prompt())
        submit(task, net)
        for inspection in INSPECT:
            self.assertNotIn(RULE, task.prompt())
            page = advance(task, inspection)
            self.assertEqual(body(task)["events"][-1]["result"], page)
        self.assertIn(RULE, task.prompt())
        advance(task, DONE)
        task.finish()
        self.assertEqual(b, original)

    def test_small_graph_preserves_custom_metadata_and_provenance(self):
        b = stock(False)
        task = run(b)
        self.assertIs(task.definitions.index, task.definitions.full)
        self.assertIn("盘点单位", task.prompt())
        self.assertIn('"basis":"open"', task.prompt())
        self.assertIn(RULE, task.prompt())
        self.assertEqual(graph(task)["decisions"]["audit"]["review"]["elements"],
                         [{"name": "现存", "group": "盘点", "listed": True, "results": ["audit.qty"]}])
        advance(task, {**RECORD, "focus": ["audit"]})
        self.assertEqual(graph(task), task.definitions.full)
        advance(task, CLEAR)
        advance(task, ask())
        self.assertIn(RULE, task.prompt())
        last = run(stock(), max_turns=3)
        advance(last, RECORD)
        advance(last, ask())
        self.assertIn(RULE, last.prompt())
        self.assertIn("budgetReminder", body(last))

    def test_opposite_field_links_stay_distinguishable_before_the_choice(self):
        for large in (True, False):
            tasks = [run(stock(large, link=key)) for key in ("net", "gross")]
            for request in (None, RECORD):
                for key, task in zip(("net", "gross"), tasks):
                    if request:
                        advance(task, request)
                    source = task.definitions.index["decisions"]["audit"]
                    entry = graph(task)["decisions"]["audit"]
                    review = entry["review"]
                    targets = review["elements"][0]["results"]
                    if "resultFields" in entry:
                        self.assertEqual(targets, [key])
                        self.assertEqual(entry["resultFields"][key][0], source["results"][key])
                        paths = [prefix + "." + name for prefix, names in review["sourceFields"] for name in names]
                        self.assertEqual(paths, source["review"]["reads"])
                    else:
                        self.assertEqual(targets, ["audit." + key])
                self.assertNotEqual(tasks[0].prompt(), tasks[1].prompt())

    def test_view_toggles_are_not_evidence_candidates_or_readback(self):
        task = run(stock())
        advance(task, FOCUS)
        self.assertFalse(task.accept(ask())["ok"])
        advance(task, CLEAR)
        advance(task, RECORD)
        key = try_one(task, ask())
        submit(task, key)
        advance(task, INSPECT[0])
        original = body(task)
        before = task.context()
        for _ in range(6):
            advance(task, STANDARD)
            self.assertEqual(body(task)["events"], before["events"])
            self.assertEqual(graph(task), task.definitions.index)
            advance(task, COMPACT)
        self.assertEqual(body(task)["events"], original["events"])
        self.assertEqual(task.context()["deliveryProgress"], before["deliveryProgress"])
        advance(task, FOCUS)
        self.assertFalse(task.accept(DONE)["ok"])
        for msg in (*INSPECT[1:], CLEAR, DONE):
            advance(task, msg)
        result = task.finish()
        receipt = result["run"]
        for replace in ("mix", "erase", "wrong"):
            altered = deepcopy(receipt)
            step = next(s for s in altered["steps"] if "file" in s)
            if replace == "erase":
                for k in ("offset", "end", "file", "fileDigest"):
                    del step[k]
            step["presentation"] = {"view": "wrong" if replace == "wrong" else "compact"}
            step["resultDigest"] = fingerprint(step["presentation"])
            with self.assertRaises(ValueError):
                delivery.check_handoff(altered, result["project"], result["review"], task.bound.binding)

    def test_invalid_display_receipts_are_rejected_even_for_retained_drafts(self):
        task = run(stock())
        advance(task, {**RECORD, "view": "compact"})
        advance(task, FOCUS)
        submit(task, try_one(task, ask()))
        for msg in (*INSPECT, DONE):
            advance(task, msg)
        saved = task.finish()
        for incomplete in (False, True):
            for damage in ("unknown", "wrong", "record", "digest", "mixed"):
                receipt = deepcopy(saved["run"])
                receipt["incomplete"] = incomplete
                record, display = receipt["steps"][:2]
                if damage == "record":
                    record["view"] = ["compact"]
                elif damage == "mixed":
                    display["file"] = "xlsx"
                elif damage == "digest":
                    display["resultDigest"] = "0" * 64
                else:
                    display["presentation"] = {"focus": ["unknown"]} if damage == "unknown" else {"view": "wrong"}
                    display["resultDigest"] = fingerprint(display["presentation"])
                with self.assertRaises(ValueError):
                    delivery.check_handoff(receipt, saved["project"], saved["review"],
                                           task.bound.binding, graph=task.graph)

    def test_navigation_does_not_discard_evidence_outside_the_current_window(self):
        task = run(stock(), max_turns=32)
        original = advance(task, RECORD)
        key = try_one(task, ask())
        for _ in range(8):
            advance(task, {"tool": "inspect", "result": key, "dataset": "lots"})
        visible = task.context()["events"]
        self.assertEqual(len(visible), 10)
        self.assertNotIn("record", [e["tool"] for e in visible])
        advance(task, STANDARD)
        self.assertEqual(body(task)["events"], visible)
        for _ in range(2):
            self.assertFalse(task.accept({"tool": "inspect", "focus": ["unknown"]})["ok"])
        advance(task, COMPACT)
        self.assertEqual(task.context()["events"], visible)
        advance(task, ask("计入预报"))
        refreshed = body(task)["events"]
        self.assertEqual([e["tool"] for e in refreshed], ["record", "decide"])
        self.assertEqual(refreshed[0]["result"], original)

    def test_compaction_never_lends_the_ledger_or_truncates_values(self):
        rows = [{"original_record_number": n, "actual_observation": v, "measured_unit": "件"}
                for n, v in enumerate([False, 0, None, "", "0", "全角，原始说明", "X"*1500])]
        table = prompt_view._table(rows)
        self.assertEqual(definition.encode([dict(zip(table["columns"], row)) for row in table["rows"]]),
                         definition.encode(rows))
        changed = {**rows[0], "extra": None}
        for sample in ([], rows[:1], rows + [changed], rows + [dict(reversed(rows[-1].items()))],
                       [{"a": 1}, {"a": 2}], [1, 2]):
            self.assertIs(prompt_view._table(sample), sample)
        task = run(stock())
        advance(task, RECORD)
        submit(task, try_one(task, ask()))
        clean = deepcopy(task.memory)
        draft = body(task)["events"][-1]["result"]
        self.assertEqual(draft["evidenceIdsInView"], len(clean[-1]["result"]["evidenceUsed"]))
        self.assertEqual(draft["preview"], clean[-1]["result"]["preview"])
        self.assertEqual(task.memory, clean)

    def test_no_revoked_reference_in_either_view_and_no_cross_session_cache(self):
        b, note = studied()
        packet = project(b, note)
        calls = []
        def read(query):
            calls.append(query["step"])
            return packet if len(calls) == 1 else None
        task = start(b, packet, reference_reader=read)
        advance(task, RECORD)
        self.assertEqual(body(task)["historicalReference"]["quote"], QUOTE)
        for msg in (STANDARD, COMPACT, CLEAR):
            advance(task, msg)
            self.assertNotIn("historicalReference", body(task))
        self.assertEqual(calls, [2, 3, 4, 5])
        self.assertNotIn("historicalReference", body(start(b)))

    def test_view_cannot_smuggle_a_revision_or_receive_credit_for_a_page(self):
        for mixed in ({"file": "xlsx"}, {"result": "1"}, {"answers": {}}, {"items": []}, {"offset": 0}):
            task = run(stock())
            advance(task, RECORD)
            advance(task, ask())
            self.assertFalse(task.accept({**STANDARD, **mixed})["ok"])
            self.assertTrue(task.steps[-1]["invalidRequest"])
            self.assertIsNone(task.bound.selection)
            self.assertFalse(task.standard_context)

    def test_portable_and_workspace_can_expand_retry_and_recheck_the_same_files(self):
        root = Path(self.enterContext(TemporaryDirectory()))
        b = stock()
        for name, data in package.entries(b).items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        (root / INPUT[0][0]).write_bytes(INPUT[0][1])
        task = run(b)
        sequence = [{**RECORD, "view": "outline"}, ask(), {"tool": "inspect", "focus": ["missing"]}, FOCUS, CLEAR]
        for msg in sequence:
            self.assertEqual(task.accept(msg)["ok"], msg.get("focus") != ["missing"])
        call = body(task)["deliveryProgress"]["next"]
        with patch.object(task.bound, "fn", side_effect=lambda req: compute(deepcopy(req))) as operation:
            result = advance(task, call)
        data = operation.call_args.args[0]
        reply = {"request": fingerprint({"id": TOOLS[0], "sha256": TOOLS[1], **data}),
                 "datasets": compute(deepcopy(data))}
        tail = [{"tool": "draft", "result": result["result"]}, INSPECT[0], FOCUS, CLEAR, *INSPECT[1:], DONE]
        core = [sys.executable, "-sB", "-m", "kowiki.agent"]
        pins = ["--agent", "agent.json", "--pin", b["digest"], "--trial"]
        for standard in (False, True):
            name = "standard" if standard else "compact"
            args = [*core, "run", *pins, "--scope", "试做", "--request", REQUEST, "--input", INPUT[0][0],
                    "--stdio", "--result-tool", "@".join(TOOLS), "--out", name]
            if standard:
                args.append("--standard-context")
            steps = [*sequence, call, reply, *tail]
            proc = subprocess.run(args, cwd=root, capture_output=True, timeout=45,
                                  input=b"".join((definition.encode(x) + "\n").encode() for x in steps))
            self.assertEqual(proc.returncode, 0, proc.stderr[-1000:].decode(errors="replace"))
            frames = [json.loads(line) for line in proc.stdout.splitlines()]
            prompts = [f["prompt"] for f in frames if "prompt" in f]
            self.assertEqual("item.col_17" in prompts[0], standard)
            self.assertNotIn(RULE, prompts[1])
            self.assertIn(RULE, prompts[3])
            self.assertIn("item.col_17", prompts[4])
            done = frames[-1]
            verify = subprocess.run([*core, "verify", *pins, "--dir", name, "--run-pin", done["run"],
                                     "--result-pin", done["resultDigest"]], cwd=root, capture_output=True, timeout=45)
            self.assertEqual(verify.returncode, 0, verify.stderr[-800:])
            responses = iter([*sequence, call, *tail])
            observed = []

            def invoke(prompt, **kwargs):
                observed.append(prompt)
                answer = definition.encode(next(responses))
                return answer, {"input_sha256": digest(prompt.encode()), "output_sha256": digest(answer.encode())}

            store = Store(root / ("workspace-" + name))
            with patch("kowiki.agent.dsh.run", side_effect=invoke), patch.object(agent_host.bridge, "enabled", return_value=True):
                saved = agent_host.checkpoint_trial(
                    store, {"checkpointTrial": b, "id": b["id"]}, INPUT, "试做", {"request": REQUEST}, None,
                    result_tools={TOOLS: compute}, standard_context=standard,
                )
            state, previous, _, files, checked, changed = cli.read_result(root / name, b)
            self.assertFalse(changed or previous["incomplete"])
            self.assertEqual(state["deliveryPlan"], saved["deliveryPlan"])
            actual = agent_host.frozen_outputs(store, saved)
            for fmt in files:
                self.assertEqual(saved["agentReview"]["fileCheck"]["files"][fmt]["readback"],
                                 checked["fileCheck"]["files"][fmt]["readback"])
            self.assertEqual(observed, [p.replace(digest(files["pptx"]), digest(actual["pptx"])) for p in prompts])
