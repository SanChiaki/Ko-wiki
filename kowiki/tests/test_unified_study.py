"""Same request, different contents. Model doubles exercise scope, coverage and persistence."""
from __future__ import annotations

import io
import json
import os
import shlex
import sys
import threading
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from kowiki import registry
from kowiki.agent import definition, dsh, package
from kowiki.agent.authoring import __main__ as author
from kowiki.agent.authoring import selection, synthesis, vision
from kowiki.agent.authoring.session import Session, load
from kowiki.tests import test_growth as fx
from kowiki.tests.test_complete_study import Reader, answer
from kowiki.tests.test_multimodal_study import bitmap, flash
from kowiki.wiki import infer, lint
from kowiki.wiki.core import KB
from kowiki.wiki.search import search
from kowiki.wiki.validate import validate


class Transcript(Reader):
    def __init__(self):
        super().__init__()
        self.pairs = []
        self.wikis = []
        self.images = 0
        self.bad = None
        self.refuse = False
        self.exclude = None
        self.fail_links = False
        self.barrier = None
        self.lock = threading.Lock()
        self.roles = {}
        self.reference_citation = None
        self.projects = []
        self.history_projects = []
        self.common_goal = True

    def __call__(self, prompt, **kwargs):
        if "images" in kwargs:
            self.images += 1
            return flash(prompt, **kwargs)
        head, raw = prompt.split("\n材料\n", 1)
        payload = json.JSONDecoder().raw_decode(raw)[0]
        if selection.READ in head:
            with self.lock:
                self.chunks.append(payload)
                n = len(self.chunks)
            if self.barrier and n <= self.barrier.parties:
                self.barrier.wait(8)
            items = list(payload["passages"].values())
            first = items[0]
            words = first["text"]
            role = "reference"
            if words == "租约":
                role = "input"
            if words.startswith("历史承诺"):
                role = "history"
            role = self.roles.get(words, role)
            projects = self.history_projects if self.history_projects and role == "history" else self.projects
            return answer(prompt, {
                "project": next((k for k in projects if any(k in p["text"] for p in items)), ""),
                "role": role, "basis": 1, "reason": "本块用途由正文确认。", "credibility": "medium",
                "summary": "资料归纳 " + words[:32],
                "points": [{"id": 1, "quote": "伪造引文" if self.bad == "quote" else words[:20],
                            "kind": "uncertain" if first.get("visual") else "fact",
                            "finding": "仅核实对应项目。"}],
                "topics": [{"title": "归还核对", "body": "逐项复核 " + words[:28], "type": "method",
                            "support": [20 if self.bad == "support" else 1]}],
            })
        if selection.CHECK in head:
            self.pairs.append(payload["parts"])
            return answer(prompt, {
                "mode": "knowledge" if self.refuse or self.exclude in payload["parts"] else "ability",
                "goal": "核对借还登记",
                "reason": "记录范围不一致" if self.refuse else "编号与报告一致",
                "support": ["invalid"] if self.bad == "part" else list(payload["parts"]),
            })
        if selection.COMMON in head:
            return answer(prompt, {
                "mode": "ability" if self.common_goal else "knowledge", "goal": "分别复核租约",
                "reason": "核对共同交付要求", "covered": list(map(int, payload["goals"])),
            })
        if synthesis.LINK in head:
            if self.fail_links:
                raise ValueError("模拟 dsh 不可用")
            self.wikis.append(payload["items"])
            result = {"summary": "对照各份资料的限制。", "links": [], "covered": list(map(int, payload["items"]))}
            if synthesis.DELTA in head:
                by_topic = {}
                for i, item in payload["items"].items():
                    by_topic.setdefault(item["topic"], []).append(int(i))
                result["updates"] = [
                    {"topic": key, "support": ids, "reason": "逐份核对。", "claim": "依据原件逐项复核。",
                     "change": "confirm" if key in payload["prior"] else "new"} for key, ids in by_topic.items()
                ]
            return answer(prompt, result)
        return super().__call__(prompt, **kwargs)

    def answer(self, directive):
        value = super().answer(directive)
        if self.reference_citation and "归纳需要业务权衡" in directive:
            value["decisions"][0]["evidence"].append(self.reference_citation)
        return json.loads(json.dumps(value).replace("out1@1", "doc2@1"))


class UnifiedStudy(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.study = self.tmp / "学习"
        self.root = self.tmp / "合成 资料"
        self.root.mkdir()
        self.transport = Transcript()
        self.enterContext(patch.dict(os.environ, KOWIKI_MODEL_PROVIDER="dsh", KOWIKI_STUDY_WORKERS="4",
                                     KOWIKI_STUDY_VISION_CALLS="0", KOWIKI_HOME=str(self.tmp / "private")))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.mock = self.enterContext(patch.object(dsh, "run", side_effect=self.transport))

    def put(self, name, data):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data.encode() if isinstance(data, str) else data)
        return path

    def call(self, *args, folder=None, stdin=""):
        argv = ["authoring", "--dir", str(folder or self.study), *map(str, args)]
        with (patch.object(sys, "argv", argv), patch.object(sys, "stdin", io.StringIO(stdin)),
              redirect_stderr(io.StringIO())):
            return author.main()

    def register(self, *args, **kw):
        return self.call("init", "--materials", self.root, "--summary", *args, **kw)

    def learn(self, *args, **kw):
        return self.call("learn", "--allow-dsh", "--allow-images", "--summary", *args, **kw)

    def pair(self):
        self.put("A.csv", fx.TABLE)
        self.put("B.txt", fx.HISTORY.splitlines()[0])
        self.put("C.txt", "仅参考的通用原则，不可混入试做。")

    def assert_wiki(self, path):
        kb = KB(path)
        self.assertEqual(validate(kb), [])
        self.assertTrue(infer.is_current(kb))
        self.assertTrue(lint.index_is_current(kb))
        self.assertTrue(search(kb, "归还核对"))
        self.assertIn("overview", kb.notes)
        self.assertTrue((path / "derived/dashboard.html").exists())
        self.assertFalse((self.tmp / "private").exists())
        return kb

    def test_automatic_skill_recipe_ignores_misleading_folder_names(self):
        self.put("历史输入/报告.txt", "理论概述与教学案例")
        self.put("历史交付/结项.txt", "操作步骤和适用边界")
        script = Path(__file__).resolve().parents[1] / "skills/kowiki-learn/SKILL.md"
        line, = (x for x in script.read_text(encoding="utf-8").splitlines() if " init --materials " in x)
        values = {"<资料路径>": self.root, "<学习目录>": self.study}
        argv = [values.get(arg, arg) for arg in shlex.split(line)]
        self.assertEqual(argv[1:4], ["-m", "kowiki.agent.authoring", "--dir"])
        result = self.call(*argv[5:])
        self.assertEqual(result["registered"], {"materials": 2})
        self.assertEqual(result, self.call("status", "--summary"))
        with self.assertRaises(SystemExit):
            self.call("learn")
        self.mock.assert_not_called()
        first = self.learn("--once")
        self.assertEqual(first["route"]["mode"], "knowledge")
        self.assertFalse((self.study / "knowledge").exists())
        self.assertFalse((self.study / "ability").exists())
        self.assertNotIn("name", self.transport.chunks[0])
        self.assertNotIn("role", self.transport.chunks[0])
        report = self.learn()
        self.assertEqual(report["status"], "complete")
        self.assertEqual(report["wiki"]["sources"], 2)
        self.assertEqual(self.call("status", "--summary"), report)
        self.assertEqual(self.call("notes", "--ref", "doc2@1")["total"], 1)
        self.assert_wiki(self.study / "knowledge")
        self.mock.reset_mock()
        self.assertEqual(self.learn(), report)
        self.mock.assert_not_called()
        with self.assertRaisesRegex(ValueError, "尚无能力"):
            self.call("export", "--id", "test", "--name", "演示", "--out", self.tmp / "forbidden.json")

    def test_ability_uses_the_same_reading_and_a_clean_trial_then_exports_a_directory(self):
        self.pair()
        self.register()
        result = self.learn()
        self.assertEqual(result["route"]["mode"], "ability")
        self.assertEqual(result["route"]["counts"], {"input": 1, "history": 1, "reference": 1})
        self.assertEqual(result["next"], "distill")
        self.assertEqual(len(result["waiting"]), 4)
        self.assertEqual(result, self.call("status", "--summary"))
        self.assertEqual(len(self.transport.chunks), 3)
        self.assert_wiki(self.study / "knowledge")
        cite = self.call("status")["knowledgeTrace"]["business.chase"][0]
        self.assertEqual(cite["location"], "line:1")
        self.assertEqual(cite["quote"], "三件未归还")
        self.assertIn(cite["sha256"], (self.study / cite["page"]).read_text(encoding="utf-8"))
        trial = next(p for p in self.transport.prompts if "还没有任何本体" in p)
        for forbidden in ["三件未归还", "仅参考的通用原则", "doc2@1", "doc3@1"]:
            self.assertNotIn(forbidden, trial)
        for dim in "DORA":
            self.call("answer", "--decision", "chase", "--field", dim, "--by", "演练",
                      "--simulated", stdin="模拟回答：需要核实期限。")
        done = self.learn()
        self.assertEqual(done["status"], "complete")
        self.assertEqual(done["version"], "revised")
        self.assertEqual(len(self.transport.chunks), 3)
        folder = self.tmp / "独立 Agent"
        options = ["export", "--id", "loan", "--name", "归还核对"]
        out = self.call(*options, "--out-dir", folder)
        definition_data = load(folder / "agent.json")
        definition.verify(definition_data, allow_trial=True)
        self.assertEqual(out["digest"], load(folder / "manifest.json")["agentDigest"])
        self.assertEqual(out["status"], "trial")
        self.assertIn("observations.jsonl", (folder / "AGENTS.md").read_text(encoding="utf-8"))
        with ZipFile(io.BytesIO(package.portable(definition_data))) as archived:
            self.assertEqual(sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if p.is_file()),
                             sorted(archived.namelist()))
            for name in archived.namelist():
                self.assertEqual((folder / name).read_bytes(), archived.read(name))
        for name in ("sources", "turns", "knowledge", "responses.json", "observations.jsonl"):
            self.assertFalse((folder / name).exists())
        with self.assertRaisesRegex(ValueError, "空目录"):
            self.call(*options, "--out-dir", folder)
        self.call(*options, "--out", self.tmp / "same.json")
        self.assertEqual(definition_data, load(self.tmp / "same.json"))

    def test_different_projects_explicit_scope_and_missing_evidence(self):
        self.pair()
        self.transport.refuse = True
        self.register("--mode", "ability", "--goal", "评估借还")
        result = self.learn()
        self.assertEqual(result["status"], "needs_examples")
        self.assertEqual(len(self.transport.pairs), 1)
        self.assertIn("不一致", result["route"]["reason"])
        self.assertFalse((self.study / "ability").exists())
        self.transport.refuse = False
        other = self.tmp / "只建库"
        self.register("--mode", "knowledge", folder=other)
        self.assertEqual(self.learn(folder=other)["route"]["mode"], "knowledge")
        self.assertEqual(len(self.transport.pairs), 1)
        (self.root / "B.txt").unlink()
        new = self.tmp / "单侧证据"
        self.register("--goal", "掌握按租约核对归还的方法", folder=new)
        result = self.learn(folder=new)
        self.assertEqual(result["status"], "needs_examples")
        self.assertIn("交付", result["route"]["reason"])
        self.assertFalse((new / "ability").exists())
        self.mock.reset_mock()
        self.assertEqual(result, self.learn(folder=new))
        with self.assertRaisesRegex(ValueError, "空目录"):
            self.register("--mode", "ability", folder=new)
        self.mock.assert_not_called()
        self.assertEqual(result, self.call("status", "--summary", folder=new))

    def test_independent_gold_quarantine_empty_and_roles_do_not_bypass_consent(self):
        guide = self.put("手册.txt", "资料")
        with self.assertRaisesRegex(ValueError, "不能混用"):
            self.register("--history", guide)
        bad = self.put("独立验收/对照.csv", fx.TABLE)
        with self.assertRaisesRegex(ValueError, "独立验收"):
            self.register()
        bad.unlink()
        bad.parent.rmdir()
        with self.assertRaisesRegex(ValueError, "重复"):
            self.register("--materials", guide)
        self.mock.assert_not_called()
        self.transport.roles = {"资料": "holdout"}
        self.register()
        with self.assertRaisesRegex(ValueError, "隔离"):
            self.learn()
        self.assertFalse((self.study / "knowledge").exists())
        self.assertFalse((self.study / "ability").exists())

    def test_reject_each_out_of_scope_action_together_without_rewriting(self):
        from copy import deepcopy

        from kowiki.agent.authoring.induction import catalog

        fake = fx.Fake()
        base = fake.answer("你已试做")
        proposal = fake.answer("归纳需要业务权衡 result_fields")["decisions"]
        action = proposal[0]["actions"][0]
        action["reads"] = ["memo.state", "chase.state"]
        proposal[0]["actions"].append({**action, "reads": ["loan.qty"], "result_fields": ["loan.qty"]})
        before = deepcopy(proposal)
        with self.assertRaises(ValueError) as caught:
            catalog(base, proposal)
        for key in ("chase-a1", "memo.state", "chase.state", "chase-a2", "loan.qty"):
            self.assertIn(key, str(caught.exception))
        self.assertEqual(before, proposal)

    def test_rejects_bad_quotes_and_unsupported_pairs(self):
        self.pair()
        for fault in ("quote", "support", "part"):
            folder = self.tmp / fault
            self.transport.bad = fault
            self.register(folder=folder)
            with self.assertRaisesRegex(ValueError, "校验"):
                self.learn(folder=folder)
            self.assertFalse((folder / "knowledge").exists())
            self.assertFalse((folder / "ability").exists())

    def test_verified_images_survive_role_binding(self):
        self.put("A.csv", fx.TABLE)
        self.put("B.png", bitmap())
        self.transport.roles = {"图片仅供参考，须核对签收凭证": "history"}
        self.register()
        once = self.learn("--once")
        self.assertEqual(once["vision"]["zoomed"], 1)
        self.assertEqual(once["route"]["mode"], "ability")
        self.learn("--once")
        from kowiki.agent.authoring import collection

        s = Session(self.study)
        state = s.get("batch")
        plan = collection._restore(s, state)
        collection._project(s, state, plan)
        child = collection.ability(s)
        vis = vision.restore(child.path, child.get("progress")["visualDigest"])
        row = vis["rows"][0]
        proof = {"ref": "doc2@1", "location": "visual:1", "quote": "核对签收凭证", "visualDigest": vis["digest"]}
        self.assertEqual(vision.verify(child.source, proof, vis)["role"], "history")
        self.assertEqual(self.transport.images, 2)
        self.assertIn("待核", next(p.read_text(encoding="utf-8") for p in (self.study / "knowledge/wiki").glob("source*.md")
                               if "B.png" in p.read_text(encoding="utf-8")))
        row["where"] = "page:999"
        with self.assertRaisesRegex(ValueError, "观察不符"):
            vision.verify(child.source, proof, vis)

    def test_private_wiki_extension_and_failed_synthesis_resume(self):
        self.put("one.md", "逐次核对归还，见 ![说明](https://example.org/fake) [[伪造链接]]")
        self.register()
        self.transport.fail_links = True
        with self.assertRaisesRegex(ValueError, "dsh"):
            self.learn()
        self.assertFalse((self.study / "knowledge").exists())
        self.transport.fail_links = False
        self.learn()
        self.assertEqual(len(self.transport.chunks), 1)
        base = self.study / "knowledge"
        first = self.assert_wiki(base)
        before = {p: registry.digest(p.read_bytes()) for p in base.rglob("*") if p.is_file()}
        second = self.tmp / "新一轮"
        extra = self.put("two.md", "缺失不等于零。")
        self.call("init", "--base-wiki", base, "--materials", extra, folder=second)
        result = self.learn(folder=second)
        self.assertEqual(result["wiki"]["sources"], 1)
        combined = self.assert_wiki(second / "knowledge")
        self.assertEqual(len(combined.notes), len(first.notes) + 1)
        method = next(n for n in combined.notes.values() if n.type == "method")
        self.assertEqual(len(method.meta["relations"]["from_source"]), 2)
        self.assertNotIn("伪造链接", method.links())
        self.assertEqual(before, {p: registry.digest(p.read_bytes()) for p in base.rglob("*") if p.is_file()})
        self.assertFalse((second / "ability").exists())

    def test_old_method_is_versioned_reference_never_input_or_history(self):
        page = self.put("经验.md", "---\nid: manual\ntype: method\ndomain: [general]\n---\n历史承诺示例")
        self.put("A.csv", fx.TABLE)
        self.transport.roles["---"] = "history"
        self.register("--mode", "ability")
        result = self.learn()
        self.assertEqual(result["route"]["counts"], {"input": 1, "reference": 1})
        self.assertEqual(result["status"], "needs_examples")
        self.assertEqual(result["wikiReferences"], ["manual"])
        self.assertFalse(self.transport.pairs)
        impact = self.call("impact")["references"][0]
        self.assertEqual(impact["revision"], registry.digest(page.read_bytes()))
        self.assertEqual(impact["direct"], [])
        with self.assertRaisesRegex(ValueError, "同时指定"):
            self.register("--wiki-ref", "manual", folder=self.tmp / "no-base")

    def test_explicit_old_method_forms_a_citation_and_changed_versions_are_flagged(self):
        source = self.tmp / "原理.md"
        source.write_text("归还须逐项查验凭证。", encoding="utf-8")
        old = self.tmp / "旧知识"
        self.call("init", "--materials", source, folder=old)
        self.learn(folder=old)
        base = old / "knowledge"
        method = next(n for n in KB(base).notes.values() if n.type == "method")
        lines = method.path.read_text(encoding="utf-8").splitlines()
        line = lines.index("# 归还核对") + 1
        pin = registry.digest(method.path.read_bytes())
        self.pair()
        with self.assertRaisesRegex(ValueError, "页面不存在"):
            self.register("--base-wiki", base, "--wiki-ref", "../资料")
        self.assertFalse(self.study.exists())
        self.transport.reference_citation = {"source": f"doc4@1/line:{line}", "quote": "归还核对"}
        self.transport.roles["---"] = "input"
        self.register("--base-wiki", base, "--wiki-ref", method.id)
        result = self.learn()
        self.assertEqual(result["route"]["counts"], {"input": 1, "history": 1, "reference": 2})
        self.assertEqual(result["coverage"]["files"], 4)
        self.assertEqual(result["wiki"]["sources"], 3)
        trace = self.call("status")["knowledgeTrace"]["business.chase"]
        ref = next(t for t in trace if t["knowledgeId"] == method.id)
        self.assertEqual(registry.digest((self.study / ref["page"]).read_bytes()), pin)
        trial = next(p for p in self.transport.prompts if "还没有任何本体" in p)
        self.assertNotIn("doc4@1", trial)
        self.assertNotIn("归还须逐项查验凭证", trial)
        self.mock.reset_mock()
        current = self.call("impact", "--wiki", self.study / "knowledge")
        linked = next(t for t in current["references"] if t["id"] == method.id)
        self.assertEqual(linked["state"], "changed")
        self.assertEqual(linked["revision"], pin)
        self.assertEqual(linked["direct"], current["review"])
        self.assertEqual(current["review"], ["business.chase"])
        before = self.call("impact", "--wiki", base)
        self.assertEqual(next(t for t in before["references"] if t["id"] == method.id)["state"], "unchanged")
        self.assertEqual(registry.digest(method.path.read_bytes()), pin)
        self.mock.assert_not_called()
        index = self.study / "knowledge/derived/learning.json"
        data = load(index)
        data["files"][0]["pageRevision"] = "changed"
        index.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "来源索引"):
            self.call("impact")

    def test_coverage_including_interior_rule_and_last_file_and_real_threads(self):
        long_line = "说明" * 27000 + "独立例外" + "其他" * 27000
        self.put("000/原文.md", long_line)
        for n in range(1, 300):
            self.put(f"{n:03d}/原文.md", f"条款第{n}项")
        self.transport.barrier = threading.Barrier(4)
        self.register()
        result = self.learn()
        self.assertEqual(result["wiki"]["sources"], 300)
        self.assertEqual(result["coverage"]["withContent"], 300)
        self.assertEqual(result["coverage"]["blocks"], len(self.transport.chunks))
        self.assertEqual(sum(map(len, self.transport.wikis)), result["coverage"]["blocks"])
        blocks = [v for raw in self.transport.chunks for v in raw["passages"].values()]
        self.assertIn("条款第299项", [v["text"] for v in blocks])
        pieces = [(v["offset"], v["text"]) for v in blocks if v["source"] == "doc1@1/line:1"]
        self.assertEqual("".join(v for _, v in sorted(pieces)), long_line)

    def test_multiple_projects_have_separate_paired_checks_and_no_cross_project_joins(self):
        self.transport.projects = ["枫林007", "平湖438"]
        self.put("A.csv", fx.TABLE.replace("R1", "枫林007"))
        self.put("B.txt", "历史承诺平湖438三件未归还")
        self.put("C.csv", fx.TABLE.replace("R1", "平湖438"))
        self.put("D.txt", "历史承诺枫林007三件未归还")
        self.register()
        first = self.learn("--once")
        self.assertEqual(first["route"]["mode"], "ability")
        self.assertEqual(first["route"]["cases"], 2)
        self.assertEqual(len(self.transport.pairs), 2)
        for parts in self.transport.pairs:
            self.assertEqual(len({p["project"]["key"] for p in parts.values()}), 1)
            self.assertEqual({p["role"] for p in parts.values()}, {"input", "history"})
        self.learn("--once")
        self.learn("--once")
        self.learn("--once")
        child = Session(self.study / "ability")
        groups = child.manifest["groups"]
        self.assertEqual(groups["doc1@1"]["case"], groups["doc4@1"]["case"])
        self.assertEqual(groups["doc2@1"]["case"], groups["doc3@1"]["case"])
        self.assertNotEqual(groups["doc1@1"]["case"], groups["doc3@1"]["case"])
        joined = child.inputs.run([{"id": "wrong", "sql": "SELECT T1.A,T2.A FROM T1 JOIN T2 ON T1.A=T2.A",
                                    "purpose": "越界反例"}])
        self.assertIn("不同项目", joined["wrong"]["error"])
        trial = next(p for p in self.transport.prompts if "还没有任何本体" in p)
        for forbidden in ("doc2@1", "doc4@1", "历史承诺平湖438", "历史承诺枫林007"):
            self.assertNotIn(forbidden, trial)
        self.transport.history_projects = ["007", "438"]
        abbreviated = self.tmp / "原文可核实的简写"
        self.register(folder=abbreviated)
        self.assertEqual(self.learn("--once", folder=abbreviated)["route"]["cases"], 2)
        (self.root / "B.txt").write_text("历史承诺异地438三件未归还", encoding="utf-8")
        unrelated = self.tmp / "不同原文下的相同数字"
        self.register(folder=unrelated)
        self.assertEqual(self.learn("--once", folder=unrelated)["route"]["mode"], "knowledge")
        (self.root / "B.txt").write_text("历史承诺平湖438三件未归还", encoding="utf-8")
        self.transport.common_goal = False
        other = self.tmp / "不同业务"
        self.register("--mode", "ability", folder=other)
        result = self.learn(folder=other)
        self.assertEqual(result["status"], "needs_examples")
        self.assertFalse((other / "ability").exists())
        (self.root / "B.txt").write_text("历史承诺未写项目代号", encoding="utf-8")
        missing = self.tmp / "部分缺少对应"
        self.register(folder=missing)
        result = self.learn("--once", folder=missing)
        self.assertEqual(result["route"]["mode"], "knowledge")
        self.assertIn("标识", result["route"]["reason"])

    def test_large_pair_check_rejects_a_single_incompatible_project_in_the_middle(self):
        self.put("00.csv", fx.TABLE)
        for i in range(1, 115):
            self.put(f"{i:03}.txt", f"历史承诺 第{i}个实际交付件")
        self.transport.exclude = "read-file-73-1"
        self.register("--mode", "ability")
        result = self.learn("--once")
        self.assertEqual(result["route"]["mode"], "knowledge")
        self.assertTrue(result["route"]["needsExamples"])
        self.assertGreater(len(self.transport.pairs), 2)
        seen = set()
        for parts in self.transport.pairs:
            self.assertLessEqual(len(parts), 48)
            self.assertTrue({"read-file-1-1", "read-file-2-1"} <= set(parts))
            seen.update(parts)
        self.assertEqual(seen, {f"read-file-{n}-1" for n in range(1, 116)})
        self.assertFalse((self.study / "ability").exists())

    def test_blind_trial_never_receives_a_document_with_a_second_unidentified_role(self):
        self.put("A.txt", "原始观测\n" + "甲" * 65000 + "\n未分离的答案")
        self.put("B.txt", "历史承诺 核对后给出实际成品")
        self.transport.roles.update({"原始观测": "input", "甲" * 8000: "unclear"})
        self.register()
        result = self.learn("--once")
        self.assertGreater(result["coverage"]["blocks"], 2)
        self.assertEqual(result["route"]["mode"], "knowledge")
        self.assertEqual(result["route"]["counts"]["unclear"], 1)
        self.assertFalse(self.transport.pairs)

    def test_unread_is_reported_and_never_fills_the_missing_side(self):
        doc = self.put("A.txt", "")
        only = self.tmp / "只有空文件"
        self.assertEqual(self.register(folder=only)["registered"]["materials"], 1)
        with self.assertRaisesRegex(ValueError, "没有可读内容"):
            self.learn(folder=only)
        self.mock.assert_not_called()
        doc.write_text("  \n\t", encoding="utf-8")
        self.put("B.txt", "简单概念")
        self.register()
        report = self.learn()
        self.assertEqual(report["status"], "complete_with_gaps")
        self.assertEqual(report["wiki"]["unread"], 1)
        self.assertEqual(report["coverage"]["withContent"], 1)
        self.assertEqual(report["route"]["mode"], "knowledge")
        self.assertIn("未取得可读内容", (self.study / report["wiki"]["overview"]).read_text(encoding="utf-8"))

    def test_directory_paths_and_mixed_unread_sources_without_image_consent(self):
        self.put("甲组/说明.log", "文本里有可核对的归还要求")
        self.put("乙组/说明.log", "另一份说明避免混淆同名文件")
        picture = self.put("纯图片.unknown", bitmap())
        self.put("附件.dat", b"\0opaque")
        self.register("--mode", "knowledge")
        with self.assertRaisesRegex(ValueError, "授权"):
            self.call("learn", "--allow-dsh", "--summary")
        self.mock.assert_not_called()
        picture.unlink()
        self.study = self.tmp / "text-only"
        self.register("--mode", "knowledge")
        self.assertEqual(self.call("learn", "--allow-dsh", "--summary")["wiki"]["unread"], 1)
        manifest = Session(self.study).manifest["files"]
        paths = {f["relativePath"] for f in manifest if f["name"] == "说明.log"}
        self.assertEqual(paths, {self.root.name + "/" + k + "/说明.log" for k in ("甲组", "乙组")})
        self.assertEqual(self.transport.images, 0)
        state = self.call("status")["coverage"]["files"]
        self.assertEqual(sum(bool(f.get("unreadable")) for f in state), 1)

    def test_an_identical_snapshot_does_not_duplicate_knowledge_or_modify_the_base(self):
        self.put("A.txt", "核查凭证")
        self.put("B.txt", "核查凭证")
        self.register()
        initial = self.learn()
        self.assertEqual(initial["coverage"]["withContent"], 2)
        self.assertEqual(initial["wiki"]["sources"], 1)
        prior = self.study / "knowledge"
        first = self.assert_wiki(prior)
        dest = self.tmp / "再次学习"
        self.register("--base-wiki", prior, folder=dest)
        report = self.learn(folder=dest)
        self.assertEqual(report["wiki"]["topics"], 0)
        current = self.assert_wiki(dest / "knowledge")
        self.assertEqual(set(first.notes), set(current.notes))
        for key in first.notes:
            self.assertEqual(first.notes[key].body, current.notes[key].body)

    def test_checksum_resume_refuses_fake_pairing_and_new_permissions(self):
        self.pair()
        self.register()
        result = self.call("learn", "--allow-dsh", "--once")
        self.assertEqual(result["route"]["mode"], "ability")
        with self.assertRaisesRegex(ValueError, "授权范围"):
            self.learn()
        (self.study / "route.json").write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "分流记录"):
            self.call("learn", "--allow-dsh")
        self.assertFalse((self.study / "ability").exists())
