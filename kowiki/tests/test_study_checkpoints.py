"""Synthetic dsh responses exercise real versions, artifact creation, recovery and source checks."""
from __future__ import annotations

import json
import os
import subprocess
import sys
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from kowiki.agent.authoring import checkpoint_store, collection, decisions, figures, reading, selection, synthesis, vision
from kowiki.agent.authoring.session import Session, load, save
from kowiki.tests import agent_fixture, test_growth as growth, test_unified_study as unified
from kowiki.tests.test_complete_study import Reader, answer
from kowiki.tests.test_multimodal_study import bitmap, flash

OLD = "原版规定归还后 30 天复核。"
NEW = "新版明文取代原版，归还后 15 天复核。"
DISPUTE = "同版附件规定归还后 7 天复核，效力待核。"


class Revisions(unified.Transcript):
    """Revise only when the supplied source explicitly supersedes the earlier rule."""
    def __init__(self):
        super().__init__()
        self.jobs = []
        self.inductions = []
        self.blind = []

    def __call__(self, prompt, **kw):
        if "images" in kw:
            return super().__call__(prompt, **kw)
        if agent_fixture.MARK in prompt:
            job = json.loads(prompt.split(agent_fixture.MARK, 1)[1])["job"]
            self.jobs.append(job)
            event = agent_fixture.task(prompt)
            if event["tool"] == "draft":
                event["pages"][0]["title"] = "归还复核 · " + ("15 天" if "15 天" in str(job["definition"]) else "30 天")
            return answer(prompt, event)
        head, raw = prompt.split("\n材料\n", 1)
        data = json.JSONDecoder().raw_decode(raw)[0]
        if decisions.MATCH in head:
            keep = [k for k, v in data["evidence"].items() if
                    (k.startswith("H") and "借出" in v) or (k.startswith("P") and any(
                        word in str(v) for word in ("三件未归还", "归还后 15 天", "归还后 30 天")))]
            return answer(prompt, {"keep": keep, "reason": "核对实际引用"})
        if "还没有任何本体" in head or "你是出稿人" in head:
            self.blind.append(data)
        raw, receipt = super().__call__(prompt, **kw)
        value = json.loads(raw)
        if decisions.INSTRUCTION in head:
            cited = [k for k, v in data["evidence"].items() if k.startswith("P")
                     and ("三件未归还" in str(v) or "归还后 " in str(v))]
            for row in value["reviews"]:
                template = row["logic"]["L1"]
                row["logic"] = {k: {**template, "sources": cited} for k in data["decisions"][0]["logic"]}
            return answer(prompt, value)
        if selection.READ in head:
            first = data["passages"]["1"]["text"]
            if value["role"] == "reference" and not any(k in first for k in ("复核。", "效力待核", "新版明文")):
                value["topics"][0]["title"] = "档案管理"
            if "新版明文" in first:
                value["points"][0].update(quote=NEW, kind="rule")
                value["topics"][0]["body"] = NEW
                for index, point in data["passages"].items():
                    if point.get("visual"):
                        value["points"].append({"id": int(index), "kind": "uncertain", "quote": point["text"][:36],
                                                "finding": "附图需复核。"})
                        value["topics"][0]["support"].append(2)
                        break
            return answer(prompt, value)
        if synthesis.DELTA in head:
            for update in value["updates"]:
                group = [data["items"][str(i)] for i in update["support"]]
                if group[0]["title"] != "归还核对":
                    continue
                prior = data["prior"].get(update["topic"])
                claim = prior["claim"] if prior else "按项目条款复核归还时间。"
                reason = "沿用当前规则"
                change = "confirm" if prior else "new"
                if "效力待核" in str(group):
                    claim = "7 天和当前期限不一致，须核实附件效力。"
                    reason = "缺少优先级"
                    change = "conflict"
                elif NEW in str(group):
                    claim, reason = "归还后 15 天复核。", "新版明确取代原版。"
                    change = "revise" if prior else "new"
                elif "30 天" in str(group) and "15 天" not in claim:
                    claim, reason = "归还后 30 天复核。", "原版条款。"
                    change = "revise" if prior else "new"
                direct = [i for i in update["support"] if "天" in str(data["items"][str(i)]["evidence"])]
                update.update(change=change, claim=claim, reason=reason, support=direct or update["support"])
            return answer(prompt, value)
        if "归纳需要业务权衡" in head:
            facts = data.get("checkpointKnowledge", [])
            self.inductions.append(facts)
            if facts:
                choice = value["decisions"][0]
                choice["method"] = facts[0]["claim"].rstrip("。") + "，无日期时先标记待核。"
                if "归还后" in facts[0]["basis"]["quote"]:
                    choice["evidence"].append({k: facts[0]["basis"][k] for k in ("source", "quote")})
            return answer(prompt, value)
        return raw, receipt


def try_project(fx, name, *args):
    fresh = fx.tmp / "新项目.csv"
    fresh.write_text("租约,借出,归还\nA88,9,7\n", encoding="utf-8")
    return fx.call("trial", "--allow-dsh", "--scope", "新项目", "--input", fresh,
                   "--out", fx.tmp / name, "--format", "pptx", *args)


class Checkpoints(unittest.TestCase):
    def setUp(self):
        self.fx = unified.UnifiedStudy()
        self.addCleanup(self.fx.doCleanups)
        self.fx.setUp()
        self.fx.transport = self.model = Revisions()
        self.fx.mock.side_effect = self.model
        self.study = self.fx.study
        self.enterContext(patch.dict(os.environ, KOWIKI_STUDY_CHECKPOINT_FILES="3",
                                     KOWIKI_STUDY_CHECKPOINT_SECONDS="600", KOWIKI_STUDY_WORKERS="1"))

    def pair(self):
        self.fx.pair()
        self.fx.put("C.txt", OLD)
        self.fx.put("D.txt", NEW)
        self.fx.register()

    def wait(self, future, at_least=1, *, trial=False):
        deadline = time.monotonic() + 12
        while time.monotonic() < deadline:
            if future.done():
                self.fail(str(future.result()["status"]))
            status = self.fx.call("status", "--summary")
            if status.get("checkpoint", {}).get("covered", 0) >= at_least and (
                    not trial or status["checkpoint"]["trials"]):
                return status
            time.sleep(0.01)
        self.fail(str(status))

    def test_live_query_run_revise_and_pin_old_trial(self):
        fx = self.fx
        self.pair()
        self.assertEqual(fx.call("checkpoint")["status"], "waiting")
        release = threading.Event()

        def pause(prompt, **kw):
            if selection.READ in prompt and NEW in prompt:
                self.assertTrue(release.wait(15))
            return self.model(prompt, **kw)

        fx.mock.side_effect = pause
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, Session(self.study), allow_images=True)
            try:
                live = self.wait(future, 3, trial=True)
                self.assertEqual(live["status"], "incomplete")
                self.assertEqual(live["checkpoint"]["trials"], 1)
                self.assertFalse((self.study / "ability").exists())
                first = fx.call("checkpoint", "--query", "归还核对")
                before = first["checkpoint"]["id"]
                old, = first["rows"]
                self.assertIn("30 天", old["claim"])
                rule, = fx.call("checkpoint", "--case", first["trials"][0]["case"])["rows"]
                self.assertIn("30 天", rule["method"])
                self.assertEqual(rule["evidence"][0]["source"], "doc2@1/line:1")
                run = try_project(fx, "old")
                self.assertTrue(run["ok"])
                self.assertEqual(run["agentDigest"], first["trials"][0]["digest"])
                self.assertEqual(load(fx.tmp / "old/checkpoint.json")["checkpoint"], before)
            finally:
                release.set()
            final = future.result()
        self.assertEqual(final["status"], "waiting")
        now = fx.call("checkpoint", "--topic", old["topic"])
        current, = now["rows"]
        self.assertEqual(current["change"], "revise")
        self.assertEqual(current["evidence"][0]["quote"], NEW)
        self.assertIn("15 天", current["claim"])
        self.assertEqual(fx.call("checkpoint", "--topic", old["topic"], "--history")["rows"], [old, current])
        self.assertEqual(first, fx.call("checkpoint", "--at", before, "--query", "归还核对"))
        decision, = fx.call("checkpoint", "--case", "batch")["rows"]
        self.assertIn("15 天", decision["method"])
        self.assertIn(NEW, [r["quote"] for r in decision["evidence"]])
        newer = try_project(fx, "new")
        self.assertNotEqual(newer["agentDigest"], run["agentDigest"])
        replay = try_project(fx, "again", "--at", before)
        self.assertEqual(replay["agentDigest"], run["agentDigest"])
        for name, term in (("old", "30 天"), ("new", "15 天"), ("again", "30 天")):
            with ZipFile(fx.tmp / name / "delivery.pptx") as deck:
                self.assertIn(term, deck.read("ppt/slides/slide1.xml").decode())
        self.assertTrue(self.model.blind)
        self.assertNotIn("checkpointKnowledge", str(self.model.blind))
        self.assertNotIn("历史承诺", str(self.model.jobs))
        self.assertEqual(sum(map(len, self.model.wikis)), 4)
        self.assertEqual([v["added"] for v in fx.call("checkpoint", "--list")["rows"]], [3, 0, 1, 0, 0, 0])
        self.assertIn("15 天", (self.study / f"knowledge/wiki/{old['topic']}.md").read_text(encoding="utf-8"))
        fx.mock.reset_mock()
        self.assertEqual(fx.learn()["checkpoint"], now["checkpoint"])
        fx.mock.assert_not_called()

    def test_forced_exit_resume_only_missing_documents_and_receipts(self):
        fx = self.fx
        fx.put("1.md", OLD)
        fx.put("2.md", NEW)
        fx.put("3.md", "普通资料")
        fx.register()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"
        # Terminate during a merge, bypassing every finally block, including marker cleanup.
        script = """
import os, sys
from kowiki.agent.authoring import collection, synthesis
from kowiki.agent.authoring.session import Session
from kowiki.tests.test_study_checkpoints import Revisions

model = Revisions()
def invoke(prompt, **kw):
    if synthesis.LINK in prompt and model.wikis:
        os._exit(73)
    return model(prompt, **kw)
collection.advance(Session(sys.argv[1], invoke=invoke), allow_images=False)
"""
        killed = subprocess.run([sys.executable, "-B", "-c", script, str(self.study)],
                                cwd=Path(__file__).resolve().parents[2], timeout=30, capture_output=True)
        self.assertEqual(killed.returncode, 73, killed.stderr)
        self.assertTrue((self.study / ".learning").exists())
        book = checkpoint_store.Archive(Session(self.study))
        self.assertEqual(list(book.files), ["doc1@1"])
        self.assertEqual(fx.call("checkpoint")["checkpoint"]["covered"], 1)
        fx.mock.reset_mock()
        root = self.study / "checkpoints"
        for file in (root / "building.json", root / "materials" / (book.files["doc1@1"] + ".json"),
                     self.study / "receipts/read-file-1-1.json", root / "integration/receipts/wiki-links-CP-0001-1.json"):
            original = load(file)
            save(file, {**original, "corrupt": True})
            with self.assertRaises(ValueError):
                fx.call("learn", "--allow-dsh")
            save(file, original)
        with self.assertRaisesRegex(ValueError, "授权范围"):
            fx.learn()
        fx.mock.assert_not_called()
        result = fx.call("learn", "--allow-dsh", "--summary")
        self.assertEqual(result["status"], "complete")
        self.assertFalse((self.study / ".learning").exists())
        self.assertEqual(len(self.model.chunks), 1)
        self.assertEqual(len(self.model.wikis), 2)
        self.assertIn("15 天", fx.call("checkpoint", "--query", "归还核对")["rows"][0]["claim"])

    def test_timed_flush_is_queryable_while_the_last_file_is_blocked(self):
        fx = self.fx
        fx.put("A.txt", OLD)
        fx.put("B.png", bitmap())
        fx.register()
        release = threading.Event()
        os.environ.update(KOWIKI_STUDY_WORKERS="3", KOWIKI_STUDY_CHECKPOINT_SECONDS="1")

        def slow(prompt, **kw):
            if "images" in kw:
                self.assertTrue(release.wait(15))
            return self.model(prompt, **kw)

        fx.mock.side_effect = slow
        with ThreadPoolExecutor(1) as pool:
            future = pool.submit(collection.advance, Session(self.study), allow_images=True)
            try:
                status = self.wait(future)
                self.assertEqual(status["checkpoint"]["covered"], 1)
                self.assertEqual(status["checkpoint"]["trials"], 0)
                self.assertIn("30 天", fx.call("checkpoint")["rows"][0]["claim"])
                with self.assertRaisesRegex(ValueError, "候选"):
                    try_project(fx, "not-ready")
                with self.assertRaises(FileExistsError):
                    fx.learn()
            finally:
                release.set()
            self.assertEqual(future.result()["checkpoint"]["covered"], 2)
        self.assertEqual(len(self.model.wikis), 2)

    def test_conflict_suspends_dependent_trial_until_explicit_revision(self):
        fx = self.fx
        fx.pair()
        fx.put("C.txt", OLD)
        fx.put("D.txt", DISPUTE)
        fx.put("E.txt", NEW)
        fx.register()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"
        fx.learn()
        versions = fx.call("checkpoint", "--list")["rows"]
        disputed_at = next(row["id"] for row in versions if row["conflicts"])
        disputed = fx.call("checkpoint", "--at", disputed_at)
        self.assertEqual(disputed["checkpoint"]["conflicts"], 1)
        self.assertEqual(disputed["checkpoint"]["pendingCases"], 1)
        self.assertFalse(disputed["trials"])
        self.assertTrue(disputed["rows"][0]["caution"])
        earlier = next(row["id"] for row in versions if row["covered"] == 3 and row["trials"])
        self.assertIn("30 天", fx.call("checkpoint", "--at", earlier)["rows"][0]["claim"])
        self.assertTrue(any(row["covered"] == 5 and row["trials"] for row in versions))
        with self.assertRaisesRegex(ValueError, "候选"):
            try_project(fx, "suspended", "--at", disputed_at)
        self.assertEqual(fx.call("checkpoint")["checkpoint"]["conflicts"], 0)

    def test_trial_is_pinned_and_cannot_write_training_data_or_reuse_an_answer(self):
        self.pair()
        fx = self.fx
        fx.learn()
        fx.mock.reset_mock()
        with self.assertRaisesRegex(ValueError, "重叠"):
            fx.call("trial", "--allow-dsh", "--input", fx.root / "B.txt", "--scope", "测试", "--out", fx.tmp / "bad")
        with self.assertRaisesRegex(ValueError, "学习目录外"):
            try_project(fx, "学习/overwrite")
        with self.assertRaises(SystemExit):
            fx.call("trial", "--input", fx.root / "A.csv", "--scope", "测试", "--out", fx.tmp / "bad")
        with self.assertRaisesRegex(ValueError, "找不到"):
            fx.call("checkpoint", "--at", "../CP-0001")
        book = checkpoint_store.Archive(Session(self.study))
        bundle = book.root / "agents" / (book.drafts[0]["object"] + ".json")
        save(bundle, {"changed": True})
        with self.assertRaisesRegex(ValueError, "记录已改变"):
            try_project(fx, "bad")
        save(book.root / "versions" / (book.pin + ".json"), {"changed": True})
        with self.assertRaisesRegex(ValueError, "记录已改变"):
            fx.call("checkpoint")
        self.assertFalse((fx.tmp / "bad").exists())
        fx.mock.assert_not_called()

    def test_directory_trial_excludes_study_files_and_preserves_the_checkpoint(self):
        self.pair()
        fx = self.fx
        fx.learn()
        before = fx.call("checkpoint")
        fx.mock.reset_mock()
        inputs = fx.tmp / "本期项目"
        nested = inputs / "分部"
        nested.mkdir(parents=True)
        (nested / "本期.tsv").write_text("租约\t借出\t归还\nA88\t9\t7\n", encoding="utf-8")
        out = fx.tmp / "本期结果"

        def trial(folder, destination):
            return fx.call("trial", "--allow-dsh", "--allow-images", "--scope", "本期",
                           "--input", folder, "--out", destination, "--format", "pptx")

        with self.assertRaisesRegex(ValueError, "学习目录外"):
            trial(inputs, inputs / "输出")
        with self.assertRaisesRegex(ValueError, "学习目录外"):
            trial(fx.tmp, out)
        copied = nested / "重命名.txt"
        copied.write_bytes((fx.root / "B.txt").read_bytes())
        with self.assertRaisesRegex(ValueError, "重叠"):
            trial(inputs, out)
        self.assertFalse(out.exists())
        fx.mock.assert_not_called()
        copied.unlink()
        result = trial(inputs, out)
        self.assertTrue(result["ok"])
        self.assertEqual(result["agentDigest"], before["trials"][0]["digest"])
        self.assertEqual(self.model.jobs[-1]["inputs"]["catalog"]["total"], 1)
        self.assertEqual(fx.call("checkpoint"), before)

    def test_knowledge_only_or_unverified_pairs_never_implicitly_train(self):
        fx = self.fx
        fx.pair()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"
        fx.register("--mode", "knowledge")
        self.assertEqual(fx.learn()["checkpoint"]["trials"], 0)
        self.assertFalse(self.model.pairs)
        fx.study = fx.tmp / "unverified"
        self.model.refuse = True
        fx.register("--mode", "ability")
        self.assertEqual(fx.learn()["status"], "needs_examples")
        self.assertTrue(self.model.pairs)
        self.assertFalse(self.model.inductions)
        self.assertTrue(all(not row["trials"] for row in fx.call("checkpoint", "--list")["rows"]))

    def test_explicit_pair_small_and_streamed_inputs_have_real_trials(self):
        fx = self.fx
        given, past = fx.put("input.csv", growth.TABLE), fx.put("history.txt", growth.HISTORY)
        model = Reader()

        def invoke(prompt, **kw):
            if agent_fixture.MARK in prompt:
                return self.model(prompt, **kw)
            if "images" in kw:
                return flash(prompt, **kw)
            return model(prompt, **kw)

        fx.mock.side_effect = invoke
        for mode in ("inline", "text", "illustrated"):
            with self.subTest(mode=mode):
                fx.study = fx.tmp / mode
                args = ["init", "--goal", "归还复核", "--input", given, "--history", past,
                        "--hold", "out1@1/line:2"]
                if mode != "inline":
                    for k in range(3):
                        args.extend(("--reference", fx.put(f"{k}.md", f"规则 {k}")))
                if mode == "illustrated":
                    args.extend(("--reference", fx.put("ref.png", bitmap())))
                fx.call(*args)
                recap = fx.call("learn", "--allow-dsh", "--summary", *(["--allow-images"] if mode == "illustrated" else []))
                self.assertEqual(recap["checkpoint"]["trials"], 1)
                self.assertEqual(recap["checkpoint"], fx.call("status", "--summary")["checkpoint"])
                versions = fx.call("checkpoint", "--list")["rows"]
                earliest = next(v for v in versions if v["trials"])
                if mode != "inline":
                    self.assertEqual(earliest["covered"], 3)
                    self.assertEqual(versions[0]["training"], 1)
                self.assertTrue(try_project(fx, "trial-" + mode, "--at", earliest["id"])["ok"])
                self.assertNotIn("封存金标", str(model.prompts))

    def test_knowledge_remains_available_if_case_induction_stops_and_then_resumes(self):
        self.pair()
        fx = self.fx
        stopped = []

        def stop(prompt, **kw):
            if "归纳需要业务权衡" in prompt and not stopped:
                stopped.append(prompt)
                raise ValueError("模拟归纳服务中断")
            return self.model(prompt, **kw)

        fx.mock.side_effect = stop
        with self.assertRaisesRegex(ValueError, "归纳服务中断"):
            fx.learn()
        entry = fx.call("checkpoint")
        self.assertEqual(entry["checkpoint"]["covered"], 3)
        self.assertEqual(entry["checkpoint"]["training"], 1)
        self.assertEqual(entry["trials"], [])
        self.assertIn("30 天", entry["rows"][0]["claim"])
        self.assertEqual(len(self.model.wikis), 1)
        self.assertEqual(len(self.model.blind), 2)
        fx.learn()
        self.assertEqual(len(self.model.chunks), 4)
        self.assertEqual(len(self.model.wikis), 2)
        self.assertEqual(len(self.model.blind), 2)  # The same verified input-only attempts remain valid.
        self.assertEqual(Session(self.study / "ability").verified_turn("trial")["sections"][0]["draft"], "缺口待核")
        versions = fx.call("checkpoint", "--list")["rows"]
        self.assertEqual(versions[1]["trials"], 1)
        self.assertEqual(versions[1]["training"], 0)
        self.assertEqual(entry, fx.call("checkpoint", "--at", entry["checkpoint"]["id"]))

    def test_cross_title_correction_is_grounded_and_weak_evidence_cannot_override(self):
        fx = self.fx
        fx.put("1.txt", OLD)
        fx.put("2.txt", "《归还核对》现按新版执行，时限缩至 15 天。")
        fx.put("3.txt", "《归还核对》疑似另有七天期限。")
        fx.register()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"

        def supplement(prompt, **kw):
            raw, receipt = self.model(prompt, **kw)
            obj = json.loads(raw)
            if selection.READ in prompt and "《归还核对》" in prompt:
                obj["topics"][0]["title"] = "补充通知"
                if "疑似" in prompt:
                    obj["credibility"] = "low"
                return answer(prompt, obj)
            if synthesis.DELTA in prompt:
                data = json.loads(prompt.split("\n材料\n")[1])
                if data["related"]:
                    old, = data["related"]
                    self.assertEqual(data["related"][old]["title"], "归还核对")
                    obj["updates"].append({"topic": old, "change": "revise", "reason": "通知指明适用的原条款",
                                           "claim": "7 天" if "疑似" in str(data["items"]) else "15 天",
                                           "support": [1]})
                    return answer(prompt, obj)
            return raw, receipt

        fx.mock.side_effect = supplement
        fx.learn()
        point, = fx.call("checkpoint", "--at", "CP-0001")["rows"]
        rows = fx.call("checkpoint", "--history", "--topic", point["topic"])["rows"]
        self.assertEqual([r["change"] for r in rows], ["new", "revise", "conflict"])
        self.assertEqual(rows[1]["previous"]["claim"], point["claim"])
        self.assertIn("15 天", rows[1]["claim"])
        self.assertEqual(rows[1]["evidence"][0]["source"], "doc2@1/line:1")
        self.assertEqual(rows[-1]["claim"], rows[1]["claim"])
        self.assertTrue(rows[-1]["caution"])
        self.assertEqual(sum(map(len, self.model.wikis)), 3)

    def test_only_the_affected_case_is_rebuilt_and_each_can_be_selected(self):
        fx = self.fx
        self.model.projects = ["项目甲", "项目乙"]
        for prefix, label in (("1", "项目甲"), ("2", "项目乙")):
            fx.put(prefix + "a.csv", growth.TABLE.replace("R1", label))
            fx.put(prefix + "b.txt", growth.HISTORY.splitlines()[0].replace("R1", label))
        fx.put("3.md", NEW)
        fx.register()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "2"

        def projects(prompt, **kw):
            if selection.COMMON in prompt and self.model.common_goal:
                raise ValueError("模拟在全批共同目标复核前暂停")
            raw, receipt = self.model(prompt, **kw)
            if selection.READ in prompt and "项目乙" in prompt:
                block = json.loads(raw)
                block["topics"][0]["title"] = "独立签收"
                return answer(prompt, block)
            if "doc4@1" in prompt and "doc2@1" not in prompt and "doc2@1" in raw:
                return answer(prompt, json.loads(raw.replace("doc2@1", "doc4@1")))
            return raw, receipt

        fx.mock.side_effect = projects
        with self.assertRaisesRegex(ValueError, "共同目标复核前暂停"):
            fx.learn()
        history = fx.call("checkpoint", "--list")["rows"]
        earlier = next(row["id"] for row in history if row["covered"] == 4 and row["trials"] == 2)
        old = {c["case"]: c["digest"] for c in fx.call("checkpoint", "--at", earlier)["trials"]}
        current = {c["case"]: c["digest"] for c in fx.call("checkpoint")["trials"]}
        self.assertEqual(current.keys(), old.keys())
        self.assertEqual(len(old), 2)
        changed, = [k for k in current if old[k] != current[k]]
        self.assertEqual(len(self.model.inductions), 3)
        self.assertIn("15 天", fx.call("checkpoint", "--case", changed)["rows"][0]["method"])
        with self.assertRaisesRegex(ValueError, "多个"):
            try_project(fx, "ambiguous")
        for case in current:
            run = try_project(fx, case, "--case", case)
            self.assertEqual(run["agentDigest"], current[case])
        self.model.common_goal = False
        report = fx.learn()
        self.assertEqual(report["route"]["mode"], "knowledge")
        self.assertEqual(report["checkpoint"]["trials"], 2)
        self.assertFalse((self.study / "ability").exists())

    def test_large_dependency_graph_is_bounded_and_each_neighbor_is_compared(self):
        fx = self.fx
        fx.put("source.md", NEW)
        fx.register()
        s = Session(self.study)
        seen, sizes = [], []

        def inspect(prompt, **kw):
            sizes.append(len(prompt.encode()))
            if synthesis.RECHECK in prompt or synthesis.DELTA in prompt:
                related = json.loads(prompt.split("\n材料\n")[1])["related"]
                seen.extend(related)
                if synthesis.RECHECK in prompt:
                    return answer(prompt, {"covered": list(related), "updates": []})
            return self.model(prompt, **kw)

        s.invoke = inspect
        basis = {"source": "doc1@1/line:1", "kind": "rule", "quote": NEW, "offset": 0, "finding": "新规"}
        current = {f"old-{i}": {"topic": f"old-{i}", "title": f"历史规定{i}", "type": "method",
                                "change": "new", "claim": "逐一核对适用条件，保留例外。" * 25,
                                "caution": False, "basis": basis}
                   for i in range(1641)}
        items = {1: {"topic": "new", "title": "修订附件", "type": "method", "part": "read-file-1-1",
                     "ordinal": 1, "evidence": [basis], "caution": False, "credibility": "high"}}
        edges = {("new", k): {"relation": "uses"} for k in current}
        self.assertGreater(reading.size(current), 1_200_000)
        section = synthesis.integrate(s, "wiki-links-CP-0001-1", items, current, edges)
        self.assertEqual(section["covered"], [["read-file-1-1", 1]])
        self.assertEqual(seen, list(current))
        self.assertTrue(section["additional"])
        s.manifest["checkpointKnowledge"] = list(current.values())
        self.assertLessEqual(reading.size(s.checkpoint_context), 96_000)
        self.assertCountEqual([k for k in self.model.sources if k.startswith("old-")], list(current))
        self.assertLess(max(sizes), 1_200_000)

    def test_completed_multimodal_checkpoint_resumes_without_rendering_or_sending_it_again(self):
        fx = self.fx
        fx.put("first.png", bitmap())
        fx.put("second.png", bitmap(color="green"))
        fx.register()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"
        with patch.dict(os.environ, KOWIKI_STUDY_VISION_CALLS="2"):
            with self.assertRaises(vision.BudgetReached):
                fx.learn()
        checkpoint = fx.call("checkpoint")
        self.assertEqual(checkpoint["checkpoint"]["covered"], 1)
        self.assertTrue(checkpoint["rows"][0]["basis"]["visual"])
        self.assertTrue(checkpoint["rows"][0]["caution"])
        book = checkpoint_store.Archive(Session(self.study))
        record = load(book.root / "materials" / (next(iter(book.files.values())) + ".json"))
        png = self.study / "vision" / (record["visuals"][0]["image"] + ".png")
        original = png.read_bytes()
        png.write_bytes(b"modified")
        fx.mock.reset_mock()
        with self.assertRaises(ValueError):
            fx.learn()
        fx.mock.assert_not_called()
        png.write_bytes(original)
        with patch.object(figures, "render", wraps=figures.render) as render:
            result = fx.learn()
        self.assertEqual(render.call_count, 1)
        self.assertEqual(result["checkpoint"]["covered"], 2)
        self.assertEqual(len(self.model.chunks), 2)
        self.assertEqual(self.model.images, 4)

    def test_single_step_keeps_the_authorized_stage_boundary(self):
        self.pair()
        os.environ["KOWIKI_STUDY_CHECKPOINT_FILES"] = "1"
        step = self.fx.learn("--once")
        self.assertEqual(step["done"], ["read", "classify"])
        self.assertEqual(self.fx.call("checkpoint")["status"], "waiting")
        self.assertFalse(self.model.wikis or self.model.inductions)
        step = self.fx.learn("--once")
        self.assertEqual(step["done"][-1], "wiki")
        self.assertEqual(step["checkpoint"]["covered"], 4)
        self.assertEqual(step["checkpoint"]["trials"], 0)
        self.assertFalse(self.model.inductions)
