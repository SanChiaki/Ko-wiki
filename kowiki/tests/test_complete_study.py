"""Coverage, deterministic synthesis and back-pressure for mixed document study."""

import json
import os
import threading
import unittest
from collections import defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from kowiki.agent.authoring import (
    decisions,
    families,
    knowledge,
    parallel,
    pipeline,
    reading,
)
from kowiki.agent.authoring.session import Session, encode, start
from kowiki.builder import materials, study
from kowiki.registry import digest
from kowiki.tests import test_growth as growth


def answer(prompt, obj):
    raw = encode(obj)
    return raw, {
        "input_sha256": digest(prompt.encode()),
        "output_sha256": digest(raw.encode()),
        "driver": "test",
        "model": "synthetic",
    }


class Reader(growth.Fake):
    """A deterministic transport double. Every note must point inside the current window."""

    def __init__(self):
        super().__init__()
        self.chunks, self.sources = [], []
        self.reductions = 0

    def __call__(self, prompt, *, timeout):
        directive, body = prompt.split("\n材料\n", 1)
        if reading.READ in directive:
            data = json.loads(body)
            self.chunks.append(data)
            passages = data["passages"]
            k = next(iter(passages))
            quote = passages[k]["text"][:45]
            return answer(
                prompt,
                {
                    "summary": "条件与例外" * 65,
                    "points": [{"id": int(k), "quote": quote, "kind": "fact", "finding": "逐件核实"}],
                },
            )
        if reading.MERGE in directive:
            self.reductions += 1
            notes = json.loads(body)["notes"]
            self.sources.extend(notes[k]["part"] for k in notes)
            return answer(
                prompt, {"summary": "整合约定与争议", "covered": list(map(int, notes)), "keep": [1]}
            )
        if decisions.MATCH in directive:
            evidence = json.loads(body)["evidence"]
            return answer(prompt, {"keep": [next(reversed(evidence))], "reason": "核查分段末尾"})
        return super().__call__(prompt, timeout=timeout)


class CompleteStudy(unittest.TestCase):
    def setUp(self):
        self.temp = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"KOWIKI_STUDY_WORKERS": "4"}))

    def session(self, ref_texts, invoke=None):
        def put(name, body):
            path = self.temp / name
            path.write_text(body, encoding="utf-8")
            return path

        history = put("deliver.txt", growth.HISTORY)
        refs = [put(f"ref-{k}.txt", v) for k, v in enumerate(ref_texts)]
        folder = self.temp / "study"
        start(
            folder,
            "租借复核",
            [put("input.csv", growth.TABLE)],
            [history],
            references=refs,
            hold=["out1@1/line:2"],
        )
        return Session(folder, invoke=invoke or Reader())

    def test_lossless_hundreds_including_interior_clause_and_resumable_receipts(self):
        texts = ["普通说明" * 12000 + "未签收则暂停" + "普通说明" * 14000 + "末尾冲突"] + [
            f"第{i}份参考资料，逐项核查相应例外。" for i in range(297)
        ]
        s = self.session(texts)
        status = pipeline.advance(s, once=True)
        self.assertEqual(len(status["coverage"]["files"]), 300)
        self.assertEqual(status["coverage"]["mode"], "blocks")
        self.assertGreater(s.invoke.reductions, 0)
        self.assertTrue(set(s.accepted).issuperset(set(s.invoke.sources)))
        observed = defaultdict(list)
        for job in s.invoke.chunks:
            for r in job["passages"].values():
                observed[r["source"]].append((r["offset"], r["text"]))
        self.assertNotIn("out1@1/line:2", observed)
        self.assertIn("in1@1/data!C3", observed)
        for i, original in enumerate(texts, 1):
            source = f"ref{i}@1/line:1"
            value = ""
            for pos, data in sorted(observed[source]):
                self.assertEqual(pos, len(value))
                value += data
            self.assertEqual(value, original)
        self.assertEqual(sum(f["blocks"] for f in status["coverage"]["files"]), len(s.invoke.chunks))
        self.assertEqual(set(s.invoke.sources), {key for key in s.accepted if key.startswith("read-file-")})
        resumed = Session(s.path, invoke=Reader())
        pipeline.advance(resumed, once=True)
        self.assertFalse(resumed.invoke.chunks)
        self.assertEqual(s.reading, resumed.reading)
        self.assertNotIn("pointIndex", status["coverage"])
        pin = s.reading["digest"]
        final = reading.findings(s.path, pin, "ref298@1")
        self.assertTrue(final["rows"])
        self.assertTrue(all(r["source"].startswith("ref298@1/") for r in final["rows"]))
        with self.assertRaisesRegex(ValueError, "没有逐块笔记"):
            reading.findings(s.path, pin, "../intake")
        (s.path / "points" / (s.reading["pointIndex"]["ref298@1"] + ".json")).write_text("[]")
        with self.assertRaisesRegex(ValueError, "引用已改变"):
            reading.findings(s.path, pin, "ref298@1")
        for prompt in resumed.invoke.prompts:
            self.assertNotIn("未签收则暂停", prompt)
            self.assertNotIn("out1@1", prompt)
        p = s.path / ("reading-" + s.reading["digest"] + ".json")
        p.write_text("{}")
        with self.assertRaisesRegex(ValueError, "学习记录已改变"):
            pipeline.advance(Session(s.path, invoke=Reader()), once=True)

    def test_merge_cannot_drop_an_interior_exception_or_feed_it_to_the_blind_trial(self):
        s = self.session([])
        notes = [
            {
                "part": f"read-file-{n + 1}-1",
                "role": "history",
                "summary": "常规情况" * 112,
                "evidence": [{"source": f"out{n + 1}@1/line:1", "quote": "日常签收", "kind": "fact"}],
            }
            for n in range(180)
        ]
        exception = "冻结时即便签收也不能放款"
        notes[91]["evidence"].append({"source": "out92@1/line:9", "quote": exception, "kind": "exception"})
        files = [{"ref": "out92@1"}]
        reduced, merges, cautions = reading._summarize(s, notes, files)
        self.assertGreater(merges, 0)
        self.assertEqual(files[0]["cautions"], 1)
        self.assertNotIn(exception, str(reduced))  # The simulated reducer only keeps the first quote.
        s.reading = {"mode": "blocks", "notes": reduced, "cautions": cautions}
        self.assertIn(exception, str(reading.context(s, "复核", {})[1]))
        self.assertNotIn(exception, str(reading.context(s, "试做", {}, blind=True)[1]))
        self.assertNotIn(exception, str(reading.public(s)))

    def test_invalid_last_window_blocks_checkpoint_retry_only_reads_gap(self):
        reader = Reader()
        failed = []

        def unreliable(prompt, **kw):
            if "文档尾段不能省" in prompt:
                failed.append(prompt)
                raise TimeoutError("interrupted")
            return reader(prompt, **kw)

        s = self.session(["规则甲", "规则乙", "文档尾段不能省"], unreliable)
        with self.assertRaises(TimeoutError):
            pipeline.advance(s, once=True)
        self.assertTrue(failed)
        self.assertFalse((s.path / "progress.json").exists())
        saved = len(reader.chunks)
        recovered = Reader()
        pipeline.advance(Session(s.path, invoke=recovered), once=True)
        self.assertGreater(saved, 0)
        self.assertEqual(saved + len(recovered.chunks), 5)
        self.assertIn("文档尾段不能省", str(recovered.chunks))

    def test_concern_first_ledger_allows_continuation_and_rejects_wrong_cursors(self):
        class Ledger(Reader):
            def __call__(self, prompt, **kw):
                if reading.READ in prompt and "单条暂停例外" in prompt:
                    passages = json.loads(prompt.split("\n材料\n")[1])["passages"]
                    return answer(
                        prompt,
                        {
                            "summary": "登记清单",
                            "points": [
                                {
                                    "id": int(key),
                                    "quote": entry["text"],
                                    "finding": "核对登记",
                                    "kind": "exception" if "暂停" in entry["text"] else "fact",
                                }
                                for key, entry in passages.items()
                            ],
                        },
                    )
                return super().__call__(prompt, **kw)

        rows = [f"第{n}种单位" for n in range(56)] + ["单条暂停例外"]
        s = self.session(["\n".join(rows), "指南甲", "指南乙"], Ledger())
        info = pipeline.advance(s, once=True)["coverage"]

        def query(start):
            return reading.findings(s.path, info["digest"], "ref1@1", start)

        first = query(0)
        self.assertEqual(first["rows"][0]["quote"], rows[-1])
        self.assertIsNone(first["previous"])
        middle = query(first["next"])
        last = query(middle["next"])
        self.assertEqual(first["next"], last["previous"])
        self.assertIsNone(last["next"])
        self.assertCountEqual([r["quote"] for p in (first, middle, last) for r in p["rows"]], rows)
        for bad in (-1, True, 57, "24"):
            with self.assertRaises(ValueError):
                query(bad)

    def test_partial_reduction_and_foreign_quote_rejected(self):
        s = self.session(["已授权资料甲", "已授权资料乙", "已授权资料丙"])
        with self.assertRaises(ValueError):
            reading._notes(
                {"summary": "例外", "points": [{"id": 1, "quote": "乙", "finding": "核对", "kind": "fact"}]},
                [{"source": "ref1@1/line:1", "text": "甲"}],
            )
        s.invoke = lambda prompt, **kw: answer(prompt, {"summary": "有意漏读", "covered": [1], "keep": [1]})
        note = {
            "part": "read-file-1-1",
            "summary": "逐项",
            "evidence": [{"source": "ref1@1/line:1", "quote": "甲"}],
        }
        with self.assertRaisesRegex(ValueError, "整合每一份"):
            reading._merge(s, ("read-merge-1-1", "reference", [note, note]))

    def test_independent_decision_batches_overlap_and_keep_original_order(self):
        barrier = threading.Barrier(2, timeout=5)

        def reply(prompt, **kwargs):
            data = json.loads(prompt.split("\n材料\n")[1])
            barrier.wait()
            return answer(
                prompt,
                {
                    "reviews": [
                        {
                            "id": item["id"],
                            "inputs": {},
                            "elements": [{"name": "核实", "group": "收件"}],
                            "logic": {
                                key: {"basis": "open", "sources": [], "reads": [], "writes": []}
                                for key in item["logic"]
                            },
                        }
                        for item in reversed(data["decisions"])
                    ]
                },
            )

        s = self.session([], invoke=reply)
        rows = [
            {
                "id": f"example-{n}",
                "label": "确认",
                "goal": "核对",
                "method": "核实条件。",
                "inputs": [],
                "outputs": [],
                "depends": [],
                "fields": {},
                "functions": [],
                "actions": [],
                "evidence": [],
            }
            for n in range(8)
        ]
        result = decisions.organize(s, {"base": {"objects": []}, "decisions": rows})
        self.assertEqual(list(result["decisionNotes"]), ["business." + row["id"] for row in rows])
        self.assertEqual(s.get("reading-progress")["completed"], 2)
        self.assertEqual(set(s.accepted), {"review-index-1", "review-index-2"})

    def test_every_index_window_checked(self):
        s = self.session([])
        rows = {f"P{n}": ["out1@1/line:1", "内容" * 85] for n in range(1000)}
        selected = decisions._match(s, 1, [], rows)
        self.assertTrue(set(selected) < set(rows))
        self.assertIn("P999", selected)
        seen = []
        for p in s.path.glob("calls/match-*/call.json"):
            data = json.loads(p.read_text())
            seen += list(json.loads(data["prompt"].split("\n材料\n")[1])["evidence"])
        self.assertCountEqual(seen, list(rows))

    def test_600_related_slides_in_stable_bounded_groups(self):
        rows = {
            f"out{n // 12 + 1}@1/slide:{n % 12 + 1}": "逐项核对触发条件、执行依据及复核情形。" * 10 + str(n)
            for n in range(600)
        }
        batches = list(families.batches(rows))
        self.assertEqual([k for group in batches for k in group], list(rows))
        self.assertTrue(all(2 <= len(group) <= 12 for group in batches))
        self.assertEqual(len(batches), 50)
        del rows[next(iter(rows))]
        self.assertEqual(sum(map(len, families.batches(rows))), 599)

    def test_later_rows_get_their_headers_and_large_schemas_are_not_sampled(self):
        s = self.session([])
        ref = "in1@1"
        value = growth.TABLE.splitlines()[0].split(",")[1]
        cells = [{"source": ref + "/data!B372"}]
        self.assertEqual(reading._headers(s, ref, cells), {ref + "/data!B1": value})
        s.manifest["hold"] = [ref + "/data!B1"]
        self.assertEqual(reading._headers(s, ref, cells), {})
        s.reading = {"mode": "blocks"}
        s.inputs.profile = {
            f"T{i}": {
                "ref": f"in{i}@1",
                "sheet": "data",
                "rows": 41,
                "columns": {"A": ["列头", 41, 3, ["不同" * 130]]},
            }
            for i in range(400)
        }
        _, view = reading.catalog(s, "核对列名", s.inputs.overview())
        self.assertEqual(len(view["tables"]), 400)
        self.assertEqual(len(view["tableSchemas"]), 1)
        self.assertEqual(view["tableSchemas"][view["tables"]["T399"]["schema"]], {"A": "列头"})
        self.assertLess(reading.size(view), 50_000)

    def test_bounded_workers_do_not_wait_for_slowest_and_commit_in_order(self):
        ready = threading.Event()
        lock = threading.Lock()
        active = peak = 0

        def work(i):
            nonlocal active, peak
            with parallel.slot():
                with lock:
                    active += 1
                    peak = max(peak, active)
                try:
                    if i == 0:
                        self.assertTrue(ready.wait(5))
                    if i == 3:
                        ready.set()
                    return i
                finally:
                    with lock:
                        active -= 1

        with patch.dict(os.environ, {"KOWIKI_STUDY_WORKERS": "2"}):
            self.assertEqual(parallel.ordered(work, range(9)), list(range(9)))
            self.assertEqual(peak, 2)
        with patch.dict(os.environ, {"KOWIKI_STUDY_WORKERS": "1"}):
            self.assertEqual(parallel.ordered(str, [1, 2]), ["1", "2"])
        with patch.dict(os.environ, {"KOWIKI_STUDY_WORKERS": "15"}), self.assertRaises(ValueError):
            parallel.workers()

    def test_connector_uses_all_dsh_windows_and_resolves_local_indices(self):
        from types import SimpleNamespace

        original = "按期检查" * 43000 + "随后撤回时需重新开单"
        file = {"id": "book", "use": "guide", "scope": "通用", "edition": "1"}
        seen = []

        def model(prompt):
            window = json.loads(prompt.split("\n")[-2])["evidence"]
            seen.extend(window)
            return answer(
                prompt,
                {
                    "suggestions": [
                        {
                            "kind": "guidance",
                            "title": "核实材料",
                            "body": "按原件复查末条",
                            "evidence": [window[-1]["index"]],
                        }
                    ]
                },
            )

        with (
            patch.object(study, "enabled", return_value=True),
            patch.object(study.dsh, "configured", return_value=True),
            patch.object(study.dsh, "run", side_effect=model),
            patch.object(materials, "read", return_value={"lines": [original]}),
            patch("kowiki.builder.delivery.learn", return_value=[]),
        ):
            result = study.learn(
                None, {"contract": {"deliver": "核实"}}, [file], "model", SimpleNamespace(name="test")
            )
        self.assertEqual(len(seen), result["count"])
        self.assertGreater(len(result["receipt"]["blocks"]), 3)
        self.assertEqual(
            "".join(x["quote"] for x in sorted(seen, key=lambda r: r.get("offset", 0))), original
        )
        self.assertIn("随后撤回", result["suggestions"][-1]["evidence"][0]["quote"])

    def test_long_line_last_quote_resolves_at_the_source_offset(self):
        data = {"lines": ["  " + "前" * 42000 + "核实末尾例外  "]}
        doc = {"id": "file", "use": "knowledge", "scope": "", "edition": "1"}
        entries = list(study.passages(data, doc))
        quote, position = list(decisions._spans(data["lines"][0]))[-1]
        self.assertEqual(data["lines"][0][position["offset"] :].strip(), quote)
        self.assertIn("核实末尾例外", quote)
        last = entries[-1]
        self.assertGreater(last["offset"], 12000)
        with patch.object(materials, "read", return_value=data):
            head = materials.inspect(None, {}, doc, location=last["where"])
            self.assertEqual(head["textNext"], 12000)
            tail = materials.inspect(None, {}, doc, start=last["offset"], location=last["where"])
            self.assertIn(last["quote"], tail["rows"][0]["value"])
            self.assertIn("核实末尾例外", tail["rows"][0]["value"])

    def test_incremental_over_twelve_windows_cache_and_final_exception(self):
        entries = [{"where": f"第{i}行", "quote": str(i) + "核验签字" * 6300} for i in range(15)]
        entries[-1]["quote"] += "末段另有例外"
        called = []
        reject = True

        def model(prompt, **kw):
            payload = json.loads(prompt.removeprefix(knowledge.INSTRUCTIONS))
            target = next(iter(payload["passages"]))
            called.append(target)
            if "末段另有例外" in prompt and reject:
                raise TimeoutError("interrupt")
            return answer(
                prompt,
                {
                    "tag": "",
                    "reason": "范围待核",
                    "support": [int(target)],
                    "reply": "资料已提交核实",
                    "changes": [],
                },
            )

        doc = {"name": "合成资料.txt", "edition": "1", "scope": ""}
        with self.assertRaises(TimeoutError):
            knowledge.learn({}, {}, doc, entries, invoke=model, cache=self.temp)
        reject = False
        result = knowledge.learn({}, {}, doc, entries, invoke=model, cache=self.temp)
        self.assertEqual(len(called), 16)
        self.assertEqual(len(result["notes"]), 15)
        self.assertIn("末段另有例外", result["notes"][-1]["support"][0]["quote"])
