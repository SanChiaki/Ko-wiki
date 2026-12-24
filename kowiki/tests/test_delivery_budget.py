"""Scope, evidence visibility and per-call budgets, with no live provider."""

from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Barrier
from unittest import TestCase
from unittest.mock import patch

from kowiki.agent import definition, dsh
from kowiki.agent.prompt_view import draft_content, other_page_text
from kowiki.agent.runtime import Run
from kowiki.quality import hosts
from kowiki.registry import digest
from kowiki.sources import fingerprint


def example():
    function = {"label": "核对实物", "statement": "未归还时须核对实物。"}
    graph = {
        "objects": {
            "ticket": {
                "label": "租约",
                "fields": {
                    "status": {"label": "状态", "description": "说明" * 11000},
                },
                "properties": {"status": "状态"},
            },
        },
        "decisions": {
            "base": {"label": "范围", "inputs": ["ticket"], "results": {"count": {}}},
            "audit": {
                "label": "复核",
                "depends": ["base"],
                "functions": [{"id": "check", **function}],
            },
        },
        "functions": {"check": function, "other": {"label": "仅绑定到对象"}},
        "relations": [],
    }
    return definition.seal(
        agent_id="returns",
        edition="1.0.0",
        name="归还登记",
        goal="交付租约全量报表",
        ontology={},
        graph=graph,
        delivery={},
        released=True,
    )


def run(bundle, **options):
    return Run(
        bundle,
        [("登记.csv", "租约,数量\nR2,5\n".encode())],
        "一次复核",
        pin=bundle["digest"],
        instruction="只取一条登记的数量",
        **options,
    )


RECORD = {
    "tool": "record",
    "focus": ["audit"],
    "nextEffort": "high",
    "items": [{"id": "n", "label": "数量", "cell": "T1!B2"}],
}
DRAFT = {
    "tool": "draft",
    "pages": [
        {
            "title": "登记复核",
            "items": [
                {
                    "id": "amount",
                    "kind": "text",
                    "label": "登记",
                    "text": "登记数量 {{n}}",
                    "box": [48, 110, 650, 60],
                    "refs": ["n"],
                }
            ],
        }
    ],
}
FINISH = {"tool": "finish", "message": "保留一条登记。日后归还情况待核。"}


class DeliveryBudget(TestCase):
    def test_chat_sees_other_pages_and_refreshes_them_when_preview_changes(self):
        spec = example()
        r = run(spec)
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertTrue(r.accept({**DRAFT, "pages": DRAFT["pages"] * 2})["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])
        chat = run(spec, current=r.finish()["project"], question="修订第二页", page="p1")
        index = chat.context()["job"]["otherPageText"]
        self.assertFalse(index["truncated"])
        self.assertFalse(any(row[0].startswith("p1/") for row in index["rows"]))
        self.assertIn(["p2/amount", "登记数量 {{n}}", "登记数量 5"], index["rows"])
        change = {"token": "p2/amount", "text": "复核数量 {{n}}"}
        self.assertTrue(chat.accept({"tool": "edit", "changes": [change]})["ok"])
        updated = chat.context()["job"]["otherPageText"]
        self.assertIn(["p2/amount", "复核数量 {{n}}", "复核数量 5"], updated["rows"])
        self.assertNotIn("登记数量", str(updated))
        self.assertTrue(other_page_text(chat.view, 1, limit=5)["truncated"])
        self.assertTrue(chat.accept(DRAFT)["ok"])
        self.assertEqual(chat.context()["job"]["otherPageText"]["rows"], [])

    def test_earlier_evidence_stays_discoverable_after_many_batches_and_in_followup(self):
        spec = example()
        r = run(spec)
        statement = "先核对归还凭证，未核实时不能据此扣款。" * 4
        records = [
            {**RECORD["items"][0], "unit": "件"},
            {
                "id": "old", "label": "归还凭证", "state": "pending",
                "statement": statement, "why": "尚未收到凭证。", "refs": ["n"],
            },
        ]
        self.assertTrue(r.accept({"tool": "record", "items": records})["ok"])
        for batch in range(4):
            items = [{"id": f"k{batch}_{i}", "cell": "T1!B2"} for i in range(64)]
            self.assertTrue(r.accept({"tool": "record", "items": items})["ok"])
        for _ in range(10):
            self.assertTrue(r.accept({"tool": "inspect", "record": "k3_0"})["ok"])
        ctx = r.context()
        self.assertEqual(set(ctx["records"]), set(r.ledger.facts))
        self.assertEqual(ctx["records"]["n"], {"label": "数量", "value": "5", "unit": "件"})
        self.assertTrue(ctx["records"]["old"]["pending"])
        self.assertTrue(ctx["records"]["old"]["inspect"])
        self.assertNotIn("value", ctx["records"]["old"])
        self.assertTrue(r.accept(DRAFT)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])
        chat = run(spec, current=r.finish()["project"], question="回看首批证据")
        self.assertEqual(set(chat.context()["records"]), set(r.ledger.facts))
        detail = chat.accept({"tool": "inspect", "record": "old"})
        self.assertEqual(detail["result"]["old"]["value"], statement)

    def test_long_delivery_keeps_outline_without_replacing_an_explicit_budget(self):
        bundle = example()
        self.assertEqual(run(bundle).context()["turnsLeft"], 48)
        r = run(bundle, max_turns=5)
        self.assertTrue(r.accept({**RECORD, "remaining": "还需核对清单"})["ok"])
        self.assertTrue(r.accept(DRAFT)["ok"])
        self.assertTrue(r.accept({**DRAFT, "append": True, "remaining": "检查末页"})["ok"])
        before = r.context()["deliveryProgress"]
        self.assertEqual(before["pages"], [["p1", "登记复核"], ["p2", "登记复核"]])
        self.assertEqual(before["remaining"], "检查末页")
        self.assertEqual(before["records"], 1)
        self.assertFalse(r.accept({"tool": "draft", "pages": [], "remaining": "未生效"})["ok"])
        self.assertEqual(r.context()["deliveryProgress"], before)
        self.assertIn("最后一轮", r.context()["budgetReminder"])
        self.assertTrue(r.accept(FINISH)["ok"])
        result = r.finish()
        self.assertNotIn("stopReason", result["run"])
        self.assertEqual(len(result["run"]["steps"]), 5)
        chat = run(bundle, current=result["project"], question="解释本页")
        self.assertEqual(chat.context()["turnsLeft"], 24)
        self.assertNotIn("deliveryProgress", chat.context())

    def test_last_readback_is_incomplete_at_limit_without_a_fabricated_model_step(self):
        r = run(example(), max_turns=3)
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertTrue(r.accept(DRAFT)["ok"])
        original = deepcopy((r.project, r.outputs, r.checked))
        self.assertFalse(r.accept({"tool": "edit", "changes": [{"token": "absent"}]})["ok"])
        result = r.finish()
        receipt = result["run"]
        self.assertTrue(receipt["incomplete"])
        self.assertEqual(receipt["stopReason"], "turn_limit")
        self.assertEqual([x["tool"] for x in receipt["steps"]], ["record", "draft", "edit"])
        self.assertEqual(original, (result["project"], result["files"], result["review"]))
        self.assertFalse(result["review"]["businessAccepted"])
        hosts.bound_report(receipt, result["review"], result["files"], "未完成")

    def test_no_artifact_or_no_finished_chat_never_becomes_a_delivery(self):
        bundle = example()
        r = run(bundle, max_turns=1)
        with self.assertRaisesRegex(ValueError, "未生成可保留"):
            r.drive(lambda _: RECORD)
        self.assertIsNone(r.result)
        first = run(bundle, max_turns=2)
        result = first.drive(lambda _: RECORD if not first.steps else DRAFT)
        self.assertTrue(result["run"]["incomplete"])
        chat = run(bundle, question="请修改", current=result["project"], max_turns=1)
        with self.assertRaisesRegex(ValueError, "已用完"):
            chat.drive(lambda _: {"tool": "inspect", "page": 1})
        self.assertIsNone(chat.result)

    def test_scope_review_repeats_user_request_beside_the_resolved_current_draft(self):
        spec = example()
        request = "只交付一条登记，排除跨批次对比。"
        r = Run(
            spec,
            [("登记.csv", "租约,数量\nR2,5\n".encode())],
            "局部",
            pin=spec["digest"],
            instruction=request,
        )
        for task in (RECORD, DRAFT):
            self.assertEqual(r.context()["requestReview"]["request"], request)
            self.assertTrue(r.accept(task)["ok"])
        prompt = r.prompt()
        self.assertGreater(prompt.rindex(request), prompt.index('"draftContent"'))
        self.assertFalse(r.context()["draftContent"]["truncated"])
        self.assertIn(
            ["p1/amount", "登记数量 5", ["n"]], r.context()["draftContent"]["rows"]
        )
        self.assertTrue(draft_content(r.view, limit=8)["truncated"])
        self.assertTrue(
            r.accept(
                {
                    "tool": "edit",
                    "changes": [{"token": "p1/amount", "text": "还需核实 {{n}}"}],
                }
            )["ok"]
        )
        current = r.context()["draftContent"]["rows"]
        self.assertIn(["p1/amount", "还需核实 5", ["n"]], current)
        self.assertNotIn("登记数量 5", definition.encode(current))
        self.assertEqual(r.context()["requestReview"]["request"], request)
        self.assertNotIn("passed", r.context()["requestReview"])
        self.assertFalse(r.checked["businessAccepted"])
        self.assertEqual(len(r.steps), 3)

    def test_prompt_indexes_definitions_and_can_expand_without_a_separate_call(self):
        bundle = example()
        r = run(bundle)
        first = r.prompt()
        self.assertLess(first.index("只取一条登记"), first.index("交付租约全量"))
        self.assertEqual(first.count("未归还时须核对实物"), 1)
        self.assertIn("仅绑定到对象", first)
        self.assertNotIn("说明" * 100, first)
        self.assertFalse(r.accept({**RECORD, "focus": ["unknown"]})["ok"])
        self.assertFalse(r.ledger.facts)
        self.assertNotIn("nextEffort", r.steps[-1])
        self.assertTrue(r.accept(RECORD)["ok"])
        context = r.context()
        self.assertEqual(
            context["job"]["definition"]["expanded"], ["audit", "base", "ticket"]
        )
        self.assertNotIn("n", context["records"])
        self.assertIn("说明" * 100, r.prompt())
        self.assertNotIn("rejectedRequest", r.prompt())
        self.assertEqual(context["events"][-1]["result"][0]["value"], "5")
        self.assertTrue(r.accept({"tool": "inspect", "focus": []})["ok"])
        self.assertNotIn("说明" * 100, r.prompt())
        for _ in range(10):
            r.accept({"tool": "inspect", "record": "n"})
        self.assertEqual(r.context()["records"]["n"]["value"], "5")
        self.assertEqual(r.bundle, bundle)
        self.assertEqual(definition.verify(bundle), bundle["digest"])

    def test_reject_foreign_call_syntax_and_avoid_persisting_failure_in_context(self):
        r = run(example())
        attempted = definition.encode(RECORD) + "\n<runtime-call />"
        self.assertFalse(r.accept(attempted)["ok"])
        self.assertFalse(r.ledger.facts)
        self.assertIn("合法的 JSON", r.prompt())
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertNotIn("合法的 JSON", r.prompt())
        self.assertFalse(r.steps[0]["ok"])

    def test_low_high_low_replay_and_tamper_detection(self):
        bundle = example()
        tasks = iter([RECORD, DRAFT, FINISH])
        observed = []

        def synthesize(prompt, *, timeout):
            effort = dsh._EFFORT.get()
            observed.append(effort)
            text = definition.encode(next(tasks))
            return text, {
                "driver": "dsh",
                "model": dsh.MODEL,
                "provider": dsh.PROVIDER,
                "version": "synthetic",
                "input_sha256": digest(prompt.encode()),
                "output_sha256": digest(text.encode()),
                "reasoning_effort": effort,
                "patch_sha256": digest(dsh.patch_bytes(effort)),
                "headless_seconds": 1.23,
                "preflight_seconds": 0.1,
            }

        with (
            patch.dict(os.environ, KOWIKI_DELIVERY_EFFORT="low"),
            patch.object(dsh, "run", synthesize),
        ):
            result = run(bundle).drive_flash()
        self.assertEqual(observed, ["low", "high", "low"])
        self.assertIsNone(dsh._EFFORT.get())
        receipt = result["run"]
        self.assertEqual(receipt["steps"][1]["receipt"]["headless_seconds"], 1.23)
        self.assertIn("tool_seconds", receipt["steps"][1])

        def pair(modified):
            modified["id"] = fingerprint(
                {k: v for k, v in modified.items() if k != "id"}
            )
            return modified, result["review"], result["files"]["pptx"]

        initial = pair(receipt)
        second = deepcopy(receipt)
        second["steps"][0]["receipt"]["headless_seconds"] += 1
        self.assertTrue(
            hosts.compare(bundle, initial, pair(second), flash=True)["flashChecked"]
        )
        for which in ("patch_sha256", "reasoning_effort"):
            bad = deepcopy(second)
            bad["steps"][1]["receipt"][which] = bad["steps"][0]["receipt"][which]
            with self.subTest(which=which), self.assertRaises(ValueError):
                hosts.compare(bundle, initial, pair(bad), flash=True)
        old = deepcopy(receipt)
        for step in old["steps"]:
            step.pop("nextEffort", None)
            step["receipt"].pop("reasoning_effort")
            step["receipt"]["patch_sha256"] = digest(dsh.PATCH.read_bytes())
        second = deepcopy(old)
        second["steps"][0]["receipt"]["headless_seconds"] += 1
        self.assertTrue(
            hosts.compare(bundle, pair(old), pair(second), flash=True)["flashChecked"]
        )

    def test_effort_is_config_checked_and_never_leaks_to_authoring_or_another_request(
        self,
    ):
        original = dsh.PATCH.read_bytes()
        for effort in dsh.EFFORTS:
            dsh._check(dsh.patch_bytes(effort).decode(), effort=effort)
        with self.assertRaises(ValueError):
            dsh._check(original.decode(), effort="low")
        with self.assertRaises(ValueError):
            dsh._check(dsh.patch_bytes("high").decode(), effort="low")
        with self.assertRaises(ValueError):
            dsh.patch_bytes("high\nother: true")
        with (
            patch.object(dsh, "run", side_effect=ValueError("模拟中断")),
            self.assertRaisesRegex(ValueError, "模拟中断"),
        ):
            run(example()).drive_flash()
        self.assertIsNone(dsh._EFFORT.get())
        self.assertEqual(dsh.patch_bytes(), original)

    def test_explicit_provider_fallback_and_escalation_floor(self):
        with patch.dict(os.environ):
            os.environ.pop("KOWIKI_DELIVERY_EFFORT", None)
            self.assertIsNone(dsh.delivery_budget())
            self.assertEqual(
                dsh.patch_bytes(dsh.delivery_budget()), dsh.PATCH.read_bytes()
            )
        with patch.dict(os.environ, KOWIKI_DELIVERY_EFFORT="provider"):
            self.assertIsNone(dsh.delivery_budget())
        with (
            patch.dict(os.environ, KOWIKI_DELIVERY_EFFORT="unexpected"),
            self.assertRaises(ValueError),
        ):
            dsh.delivery_budget()
        previous = {"ok": True, "tool": "record", "nextEffort": "low"}
        self.assertEqual(dsh.turn_effort("off", previous), "low")
        self.assertEqual(dsh.turn_effort("high", previous), "high")
        self.assertIsNone(dsh.turn_effort(None, previous))
        self.assertEqual(dsh.turn_effort("off", {"ok": True, "tool": "draft"}), "off")
        with self.assertRaises(ValueError):
            dsh.turn_effort("off", {**previous, "ok": False})
        with self.assertRaises(ValueError):
            dsh.turn_effort("off", {**previous, "tool": "finish"})

    def test_budget_is_local_to_the_delivery_worker(self):
        barrier = Barrier(3, timeout=5)

        def worker(value):
            with dsh.delivery_turn(value):
                barrier.wait()
                actual = dsh._EFFORT.get()
                barrier.wait()
            return actual, dsh._EFFORT.get()

        with ThreadPoolExecutor(max_workers=3) as pool:
            observed = list(pool.map(worker, ("off", "high", None)))
        self.assertEqual(observed, [("off", None), ("high", None), (None, None)])

    def test_flash_receipt_rejection_happens_before_tool_application(self):
        r = run(example())

        def wrong_config(prompt, *, timeout):
            text = definition.encode(RECORD)
            return text, {
                "driver": "dsh",
                "model": dsh.MODEL,
                "provider": dsh.PROVIDER,
                "reasoning_effort": "high",
                "patch_sha256": digest(dsh.patch_bytes("high")),
                "input_sha256": digest(prompt.encode()),
                "output_sha256": digest(text.encode()),
            }

        with (
            patch.dict(os.environ, KOWIKI_DELIVERY_EFFORT="off"),
            patch.object(dsh, "run", wrong_config),
            self.assertRaisesRegex(ValueError, "推理配置与回执不符"),
        ):
            r.drive_flash()
        self.assertFalse(r.ledger.facts)
        self.assertFalse(r.steps)

    def test_usage_counts_all_steps_and_rejects_ambiguous_final(self):
        end = b'{"type":"status","phase":"step_end","usage":{"outputTokens":12}}\n'
        final = b'{"type":"final","text":"ok","reason":{"kind":"completed"}}\n'
        self.assertEqual(dsh._events(end + end + final), ("ok", {"outputTokens": 24}))
        with self.assertRaisesRegex(ValueError, "多份最终答复"):
            dsh._events(final + final)

    def test_source_tools_follow_actual_inputs_and_preflight_does_not_commit_rows(self):
        bundle = example()
        r = run(bundle)
        self.assertIn('"cell":"T1!A2"', r.prompt())
        self.assertNotIn('"location":"', r.instructions)
        self.assertNotIn('"skill":"', r.instructions)
        bad_rows = [
            {"id": "one", "label": "说明", "ref": "in1@1", "why": "位置"},
            {"id": "two", "ref": "in1@1", "location": "sheet:1"},
            {"id": "three", "ref": "in1@1", "location": "sheet:2"},
            {"id": "four", "cell": "T1!B2", "formula": "n*2"},
        ]
        with patch.object(
            r.ledger.inputs, "run", side_effect=AssertionError("不应先执行 SQL")
        ):
            response = r.accept(
                {
                    "tool": "record",
                    "items": [{"id": "query", "sql": "SELECT A FROM T1"}, *bad_rows],
                }
            )
        self.assertFalse(response["ok"])
        error = response["result"]["error"]
        for expected in ("ref, why", "第 3,4 条", "sql", "cell, formula", "新增 0 条"):
            self.assertIn(expected, error)
        self.assertFalse(r.ledger.facts)
        self.assertEqual(r.context()["retry"]["savedRecords"], 0)
        invalid = r.accept(
            {
                "tool": "record",
                "items": [{"id": "copy", "value": "占位", "pending": True}],
            }
        )
        self.assertIn("value 只用于 decision", invalid["result"]["error"])
        self.assertNotIn("rejectedRequest", invalid)
        self.assertEqual(r.context()["retry"]["consecutiveFailures"], 2)
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertNotIn("retry", r.context())
        invalid = r.accept(
            {"tool": "record", "items": [{"id": "const", "formula": "8-5"}]}
        )
        self.assertIn("不接受纯常量", invalid["result"]["error"])
        self.assertEqual(list(r.ledger.facts), ["n"])
        doc = Run(
            bundle, [("说明.txt", "仅作示例".encode())], "范围", pin=bundle["digest"]
        )
        self.assertNotIn('"cell":', doc.instructions)
        self.assertIn('"ref":"in1@1","location":"line:1"', doc.instructions)
        self.assertTrue(
            doc.accept(
                {
                    "tool": "record",
                    "items": [{"id": "a", "ref": "in1@1", "location": "line:1"}],
                }
            )["ok"]
        )

    def test_escalation_after_repeated_rejections_is_bounded_and_audited(self):
        bundle = example()
        tasks = iter(
            [
                "{",
                "{}",
                '{"tool":"record","items":[]}',
                definition.encode({**RECORD, "nextEffort": "low"}),
                definition.encode(DRAFT),
                definition.encode(FINISH),
            ]
        )
        observed = []

        def synthesize(prompt, *, timeout):
            text = next(tasks)
            effort = dsh._EFFORT.get()
            observed.append(effort)
            return text, {
                "driver": "dsh",
                "model": dsh.MODEL,
                "provider": dsh.PROVIDER,
                "version": "synthetic",
                "reasoning_effort": effort,
                "effort_policy": dsh.EFFORT_POLICY,
                "patch_sha256": digest(dsh.patch_bytes(effort)),
                "input_sha256": digest(prompt.encode()),
                "output_sha256": digest(text.encode()),
            }

        with (
            patch.dict(os.environ, KOWIKI_DELIVERY_EFFORT="off"),
            patch.object(dsh, "run", synthesize),
        ):
            result = run(bundle).drive_flash()
        self.assertEqual(observed, ["off", "off", "low", "high", "low", "off"])
        payload = (result["run"], result["review"], result["files"]["pptx"])
        self.assertTrue(hosts.compare(bundle, payload, payload)["conditionsMatch"])
        changed = deepcopy(result["run"])
        step = changed["steps"][2]["receipt"]
        step.update(reasoning_effort="off", patch_sha256=digest(dsh.patch_bytes("off")))
        changed["id"] = fingerprint({k: v for k, v in changed.items() if k != "id"})
        with self.assertRaisesRegex(ValueError, "步骤或模型发生变化"):
            hosts.compare(bundle, payload, (changed, *payload[1:]))
