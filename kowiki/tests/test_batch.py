"""Synthetic projects only. No gateway, workstation state or network required."""

import json
import os
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from kowiki import learning
from kowiki.batch import agent, corpus
from kowiki.sources import Sources, fingerprint, read_mapping


class BatchTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.train = self.root / "train"
        self.batch = self.root / "batch"
        for pid in ("first", "second"):
            self.source(pid, "input/scan@1.csv", f"箱号,状态\n{pid},未出库\n")
            self.source(pid, "history/report@1.txt", f"原单号-{pid}\n")
        self.doc = {
            "ontology": {
                "module": "business",
                "objects": {},
                "functions": [],
                "links": [],
                "actions": [],
            },
            "questions": {"count": {"question": "是否计入？", "acceptance": "说明依据"}},
            "mappings": {},
            "guidance": "先核对状态。",
        }

    def source(self, pid, name, text):
        path = self.train / pid / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def prepared(self):
        report = corpus.prepare(self.train, self.batch, "盘点存货")
        self.assertFalse(report["knowledge_preloaded"])
        self.assertEqual(report["model_calls"], 0)
        self.assertEqual(report["projects"], 2)
        return self.batch / "studies" / "first"

    def draft(self, pid):
        return {
            **deepcopy(self.doc),
            "findings": [
                {
                    "question": "count",
                    "basis": "observed",
                    "answer": "本地私有结论",
                    "limits": "项目私有细节",
                    "evidence": [{"ref": "report@1", "location": "line:1", "quote": "原单号-" + pid}],
                    "counterevidence": [{"ref": "scan@1", "location": "data!B2", "value": "未出库"}],
                }
            ],
        }

    def frozen(self):
        self.prepared()
        for pid in ("first", "second"):
            corpus.save(self.batch / "studies" / pid / "draft.json", self.draft(pid))
        frozen = corpus.freeze(self.batch, "v1", "draft.json")
        self.assertTrue(frozen["ok"], frozen)
        return corpus.collect(self.batch, "v1")

    def proposal(self, idx):
        return {
            "index_sha256": fingerprint(idx),
            "plan": {
                **deepcopy(self.doc),
                "groups": {
                    "count": {
                        "members": ["first/count", "second/count"],
                        "boundary": "库存盘点",
                        "differences": "未验证在途物料",
                        "ask": "在途物料是否计入？",
                    }
                },
                "local": {},
            },
        }

    def test_split_compares_bytes_even_if_renamed_and_returns_counts_only(self):
        test = self.root / "holdout"
        hidden = test / "independent" / "input" / "private-file.txt"
        hidden.parent.mkdir(parents=True)
        hidden.write_bytes((self.train / "first/history/report@1.txt").read_bytes())
        result = corpus.check_split(self.train, test)
        self.assertFalse(result["ok"])
        self.assertEqual(result["duplicate_content_groups"], 1)
        for private in ("independent", "private-file", "原单号"):
            self.assertNotIn(private, str(result))
        hidden.write_bytes(b"new")
        self.assertTrue(corpus.check_split(self.train, test)["ok"])
        hidden.parent.parent.rename(test / "second")
        self.assertEqual(corpus.check_split(self.train, test)["duplicate_project_ids"], 1)
        with self.assertRaises(ValueError):
            corpus.check_split(self.train, self.train / "first")

    def test_invalid_roles_duplicate_projects_and_bad_office_leave_no_batch(self):
        for name in ("gold/answer.txt", "input/invalid.xlsx", "input/invalid.pptx"):
            path = self.source("second", name, "not an Office document")
            with self.assertRaises(ValueError):
                self.prepared()
            self.assertFalse(self.batch.exists())
            path.unlink()
            if name.startswith("gold"):
                path.parent.rmdir()
        for name in ("input/scan@1.csv", "history/report@1.txt"):
            (self.train / "second" / name).write_bytes((self.train / "first" / name).read_bytes())
        with self.assertRaisesRegex(ValueError, "整套资料相同"):
            self.prepared()

    def test_empty_start_bounded_reads_and_evidence_isolation(self):
        case = self.prepared()
        draft = read_mapping(case / "draft.yaml")
        self.assertFalse(draft["ontology"]["objects"] or draft["questions"] or draft["findings"])
        src = Sources(case)
        data = agent.execute(src, {"op": "read", "ref": "scan@1", "sheet": "data", "start": 2})
        self.assertEqual(data["values"][2]["A"], "first")
        for q in ({"op": "read", "ref": "secret@1"}, {"op": "send", "ref": "scan@1"}):
            with self.assertRaises(ValueError):
                agent.execute(src, q)
        with self.assertRaises(ValueError):
            corpus.check_payload(case, self.draft("second"))
        with self.assertRaises(ValueError):
            corpus.check_payload(case, {**self.draft("first"), "simulation_only": True})
        with self.assertRaises(ValueError):
            src.get("report@1", runtime=True)
        (self.train / "first/input/scan@1.csv").write_bytes(b"changed")
        self.assertEqual(Sources(case).get("scan@1")[1]["tables"]["data"][1][0], "first")

    def test_resume_requires_matching_receipt_and_never_rewrites_changed_drafts(self):
        case = self.prepared()
        args = SimpleNamespace(origin="https://model.invalid", draft="test.json", rounds=1)
        env = {"KOWIKI_MODEL": "test", "KOWIKI_MODEL_URL": args.origin + "/v1/chat/completions"}
        with (
            patch.dict(os.environ, env, clear=True),
            patch.object(
                agent, "ask", return_value={"mode": "draft", "draft": self.draft("first")}
            ) as call,
        ):
            self.assertFalse(agent.learn_one(case, args)["resumed"])
            self.assertTrue(agent.learn_one(case, args)["resumed"])
            with patch.dict(os.environ, KOWIKI_MODEL="other"):
                with self.assertRaises(ValueError):
                    agent.learn_one(case, args)
            file = case / args.draft
            changed = {**self.draft("first"), "guidance": "复核后变更"}
            file.write_text(json.dumps(changed), encoding="utf-8")
            with self.assertRaises(ValueError):
                agent.learn_one(case, args)
            self.assertEqual(read_mapping(file), changed)
            file.unlink()
            with self.assertRaises(ValueError):
                agent.learn_one(case, args)
            call.assert_called_once()

    def test_unapproved_gateways_and_duplicate_fields_fail_closed(self):
        for url in (
            "http://model.invalid/api",
            "https://other.invalid/api",
            "https://model.invalid/api?key=x",
            "https://u@model.invalid/api",
        ):
            with patch.dict(os.environ, {"KOWIKI_MODEL": "test", "KOWIKI_MODEL_URL": url}, clear=True):
                with self.assertRaises(ValueError):
                    agent.gateway(SimpleNamespace(origin="https://model.invalid"))
        with self.assertRaises(ValueError):
            json.loads('{"mode":"draft","mode":"read"}', object_pairs_hook=agent.unique)

    def test_index_omits_answers_while_join_rebuilds_evidence_and_keeps_review(self):
        idx = self.frozen()
        for term in ("原单号", "本地私有结论", "项目私有细节", "data!B2", "未出库", "report@1"):
            self.assertNotIn(term, str(idx))
        dest, plan = self.root / "joint", self.root / "plan.json"
        corpus.save(plan, self.proposal(idx))
        result = corpus.combine(self.batch, "v1", plan, dest)
        self.assertFalse(result["published"])
        self.assertTrue(result["blockers"])
        draft = read_mapping(dest / "joint-review.yaml")
        self.assertTrue(draft["review_required"])
        self.assertEqual(len(draft["findings"]), 2)
        self.assertEqual(len(Sources(dest).refs()), 4)
        for row in draft["findings"]:
            self.assertEqual(len(row["counterevidence"]), 1)
            for ev in row["evidence"] + row["counterevidence"]:
                self.assertEqual(Sources(dest).verify(ev)["project"], "pooled")
        with self.assertRaisesRegex(ValueError, "核对"):
            learning.publish(dest, self.root / "registry", "joint-v1", "missing", "1.0.0", "test")
        self.assertNotIn("本地私有结论", str(learning.select(dest, candidate="joint-v1").context()))

    def test_missing_repeated_invented_and_stale_members_cannot_form_a_candidate(self):
        idx = self.frozen()
        dst = self.root / "pooled"
        for i, broken in enumerate(("missing", "duplicate", "invented", "stale", "undefined", "empty")):
            proposal = self.proposal(idx)
            plan = proposal["plan"]
            if broken == "missing":
                plan["groups"]["count"]["members"].pop()
            elif broken == "duplicate":
                plan["local"]["first/count"] = "已归在组内"
            elif broken == "invented":
                plan["findings"] = []
            elif broken == "stale":
                proposal["index_sha256"] = "0" * 64
            elif broken == "undefined":
                plan["questions"]["count"]["object"] = "undefined"
            else:
                plan.update(
                    groups={}, questions={}, local={"first/count": "只在甲用", "second/count": "只在乙用"}
                )
            file = self.root / f"group-{i}.json"
            corpus.save(file, proposal)
            with self.assertRaises(ValueError, msg=broken):
                corpus.combine(self.batch, "v1", file, dst)
            self.assertFalse(dst.exists())

    def test_changed_snapshots_are_detected_before_cross_case_processing(self):
        self.frozen()
        info = self.batch / "studies" / "second" / "sources" / "blobs"
        next(info.iterdir()).write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "快照"):
            corpus.collect(self.batch, "v1")
