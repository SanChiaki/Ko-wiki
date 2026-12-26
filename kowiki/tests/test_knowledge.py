"""No business fixtures or deployment credentials. Both entry points study the same evidence."""

import base64
import json
import unittest
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.agent.authoring import knowledge as author
from kowiki.agent.provenance import bound_inputs
from kowiki.agent.reading import reading
from kowiki.builder import knowledge, materials, overview, runs, service
from kowiki.quality import element_review
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host
from kowiki.workspace.store import Actor, Conflict, Forbidden


def reply(prompt, *, timeout):
    data = json.loads(prompt.removeprefix(author.INSTRUCTIONS))
    index = int(next(iter(data["passages"])))
    action = next((k for k, v in data["targets"].items() if v["kind"] == "action"), "new")
    result = {"tag": "产品文档", "reason": "原文是适用规范。", "support": [index],
              "reply": "核对签收日期。", "changes": [
                  {"target": action, "title": "核实记录", "body": "核实签收凭证后再判定是否归还。",
                   "evidence": [index], "why": "不能将空白当成已签收。", "test": "空白保持待核。"},
                  {"target": "new", "title": "日期缺失",
                   "body": "缺少签收日时应明确标为待核。", "why": "无日期不能推定已归还。",
                   "test": "检查未填写日期的记录。", "evidence": [index]}]}
    raw = json.dumps(result, ensure_ascii=False)
    return raw, {"model": "synthetic", "input_sha256": digest(prompt.encode()),
                 "output_sha256": digest(raw.encode())}


def material(text="签收规范规定应核实凭证和日期。\n空白应待核。", **kw):
    return {"authorized": True, "name": "合成规范.txt", "scope": "租借", "edition": "一",
            "data": base64.b64encode(text.encode()).decode(), **kw}


class IncrementalStudy(unittest.TestCase):
    def setUp(self):
        self.x = fixture.Sandbox()
        self.addCleanup(self.x.doCleanups)
        self.x.setUp()

    def read(self, op="detail"):
        x = self.x
        return service.get(x.store, {**x.meta, "op": op}, x.expert, False)

    def add(self):
        with patch.object(dsh, "run", reply):
            self.x.edit("addKnowledge", **material())
        return self.x.meta["document"]

    def test_blind_separation_and_independent_report_stays_frozen(self):
        x = self.x
        fixture.trial_and_validate(x)
        baseline = x.load()
        detail = self.read()
        self.assertEqual(set(detail["knowledgeSources"]), knowledge.learned(baseline))
        self.assertEqual({baseline["docs"][i]["use"] for i in detail["knowledgeSources"]}, {"pastIn", "pastOut"})
        self.assertTrue(set(detail["knowledgeSources"]).isdisjoint(
            d["id"] for d in materials.pick(baseline, {"trial", *materials.SEALED})))
        test = self.read("overview")["series"][0]["points"][-1]
        self.assertEqual(test["sizes"]["knowledge"], 2)
        self.assertEqual(test["scores"]["total"], self.read()["scorecard"]["total"])
        self.assertTrue(test["current"])
        self.assertNotIn("独立输入.csv", json.dumps(test, ensure_ascii=False))
        with patch.object(dsh, "run", side_effect=AssertionError("不允许读取验收材料")):
            with self.assertRaisesRegex(ValueError, "独立验收"):
                x.edit("addKnowledge", **material("租约,借出,归还\nR9,9,5\n", name="假名.csv"))
        ident = self.add()
        self.assertEqual(self.read()["sizes"]["tags"], {"产品文档": 1, "历史方案": 1, "一线输入": 1})
        self.assertEqual(self.read("overview")["series"][0]["points"][-1], test)
        self.assertEqual(runs.verified(x.load()), baseline["validation"])
        self.assertEqual(runs.trial_now(x.load()), runs.trial_now(baseline))
        x.edit("tagKnowledge", key=ident, tag="历史方案")
        self.assertEqual(self.read()["sizes"]["tags"]["历史方案"], 2)
        self.assertEqual(self.read("overview")["series"][0]["points"][-1], test)
        self.assertEqual(x.load()["docs"][ident]["use"], "knowledge")
        with self.assertRaises(ValueError):
            x.edit("tagKnowledge", key=ident, tag="虚构")
        with self.assertRaises(ValueError):
            x.edit("tagKnowledge", key=materials.pick(x.load(), {"gold"})[0]["id"], tag="一线输入")

    def test_standalone_and_workspace_agree_confirmed_change_reaches_portable_agent(self):
        x = self.x
        baseline = x.load()
        ident = self.add()
        s = x.load()
        self.assertEqual(s["items"], baseline["items"])
        self.assertEqual(s["growth"], baseline["growth"])
        self.assertEqual(runs.definition(s), runs.definition(baseline))
        self.assertEqual(runs.snapshot(s), runs.snapshot(baseline))
        self.assertEqual(s["supplements"][ident]["state"], "ready")
        doc = s["docs"][ident]
        entries = [{"where": "第 1 行", "label": "", "quote": "签收规范规定应核实凭证和日期。"},
                   {"where": "第 2 行", "label": "", "quote": "空白应待核。"}]
        standalone = author.learn(s["contract"], s["items"], doc, entries, invoke=reply)
        batch = s["supplements"][ident]
        self.assertEqual(batch["notes"], standalone["notes"])
        self.assertNotIn("receipt", self.read()["supplements"][ident]["notes"][0])
        self.assertEqual(doc["sourceTag"], standalone["sourceTag"])
        self.assertEqual(len(batch["suggestions"]), 2)
        row, new = batch["suggestions"]
        self.assertEqual(row["evidence"][0]["where"], "第 1 行")
        self.assertEqual(row["kind"], "action")
        self.assertNotEqual(row["target"], "")
        self.assertEqual(row["body"], standalone["suggestions"][0]["body"])
        with self.assertRaises(ValueError):
            x.edit("reviewKnowledge", key=ident, suggestion=row["id"], outcome="merge", body=row["body"])
        x.edit("reviewKnowledge", key=ident, suggestion=row["id"], confirmed=True,
               outcome="merge", body=row["body"])
        self.assertEqual(x.load()["items"][row["target"]]["body"], row["body"])
        self.assertIn(ident, {v["document"] for v in self.read()["readingIndex"]})
        action_owner = x.load()["items"][row["target"]]["target"]
        self.assertIn("actions", knowledge.origins(x.load())[action_owner])
        review = self.read("graph")["reading"]["reviews"][action_owner]
        source = review["actionSources"][x.load()["items"][row["target"]]["key"]][0]
        self.assertEqual((source["ref"], source["sourceTag"]), (ident, "产品文档"))
        x.edit("reviewKnowledge", key=ident, suggestion=new["id"], confirmed=True,
               outcome="merge", body="缺少签收日时，保持待核并列明原因。")
        bundle = agent_host._package_for(x.store, runs.snapshot(x.load()))
        text = json.dumps(bundle, ensure_ascii=False)
        self.assertIn(row["body"], text)
        self.assertIn("保持待核并列明原因", text)
        self.assertNotIn("签收规范规定", text)
        self.assertNotIn(doc["name"], text)
        self.assertNotIn("proof", x.load())
        self.assertNotEqual(runs.definition(x.load()), runs.definition(baseline))
        self.assertIn(doc["sha"], [v["sha"] for v in runs.snapshot(x.load())["inputGuards"]])
        with self.assertRaises(ValueError):
            x.edit("reviewKnowledge", key=ident, suggestion=row["id"], confirmed=True,
                   outcome="merge", body="不得重复写入")

    def test_authorization_duplicate_retry_and_rejection(self):
        x = self.x
        before = x.load()
        with patch.object(dsh, "run", side_effect=ValueError("不可泄漏的模型原文")) as run:
            with self.assertRaises(Forbidden):
                x.post({**x.meta, "op": "addKnowledge", **material()}, Actor("普通", "user", (fixture.history.TEAM,)))
            with self.assertRaises(ValueError):
                x.edit("addKnowledge", **material(authorized=False))
            with self.assertRaises(ValueError):
                x.edit("upload", use="knowledge", **material())
            run.assert_not_called()
            x.edit("addKnowledge", **material())
            run.assert_called_once()
        key = x.meta["document"]
        detail = self.read()
        self.assertEqual(detail["supplements"][key]["state"], "failed")
        self.assertNotIn("不可泄漏", str(detail))
        self.assertEqual(detail["sizes"], overview.counts(before))
        with patch.object(dsh, "run", reply):
            with self.assertRaisesRegex(ValueError, "已登记"):
                x.edit("addKnowledge", **material(name="改名.txt"))
            x.edit("retryKnowledge", key=key, authorized=True)
        detail = self.read()
        self.assertEqual(detail["sizes"]["knowledge"], 3)
        row = detail["supplements"][key]["suggestions"][0]
        x.edit("reviewKnowledge", key=key, suggestion=row["id"], confirmed=True, outcome="dismiss")
        self.assertEqual(before["items"], x.load()["items"])
        self.assertEqual(runs.snapshot(before), runs.snapshot(x.load()))
        self.assertEqual(self.read()["supplements"][key]["suggestions"][0]["status"], "dismiss")

    def test_competing_reviews_and_stale_target(self):
        x = self.x
        prior = dict(x.meta)
        key = self.add()
        with patch.object(dsh, "run", reply):
            second = x.post({**prior, "op": "addKnowledge", **material("合成补充凭证规范", name="补充.txt")})
        self.assertTrue(second["updated"])
        x.meta.update(second)
        old = dict(x.meta)
        row = x.load()["supplements"][key]["suggestions"][0]
        x.edit("reviewKnowledge", key=key, suggestion=row["id"], confirmed=True, outcome="merge", body=row["body"])
        with self.assertRaises(Conflict):
            x.post({**old, "op": "tagKnowledge", "key": key, "tag": "一线输入"})
        other = self.read()["supplements"][second["document"]]["suggestions"][0]
        self.assertFalse(other["canMerge"])
        with self.assertRaisesRegex(ValueError, "冲突"):
            x.edit("reviewKnowledge", key=second["document"], suggestion=other["id"],
                   confirmed=True, outcome="merge", body=other["body"])


class TagIsolation(unittest.TestCase):
    def test_exact_text_locations_and_scoped_sheet_pagination(self):
        for content, label, expected in [
            ("lines", "第 1 行", "line:1"), ("paragraphs", "第 1 段", "paragraph:1"),
            ("pages", "第 1 页", "page:1"), ("slides", "第 1 页", "slide:1"),
        ]:
            with patch.object(materials, "read", return_value={content: ["原文", "其他"]}):
                item = materials.inspect(None, {}, {}, location=label)
                self.assertEqual(item["rows"], [{"where": expected, "value": "原文", "label": ""}])
        tables = {"主表": [[str(i)] for i in range(64)], "主表附录": [["不应出现"]]}
        with patch.object(materials, "read", return_value={"tables": tables}):
            first = materials.inspect(None, {}, {}, location="主表")
            second = materials.inspect(None, {}, {}, location=first["sheet"], start=first["more"])
            self.assertEqual([len(first["rows"]), len(second["rows"])], [60, 4])
            self.assertFalse(second["more"])
            self.assertEqual(materials.inspect(None, {}, {}, location="主表!A1")["rows"][0]["value"], "0")
            with self.assertRaises(ValueError):
                materials.inspect(None, {}, {}, location="主")

    def test_conflicting_sections_preserve_citations_and_require_label_confirmation(self):
        doc = {"name": "参考资料.txt", "edition": "1", "scope": ""}
        entries = [{"where": f"第 {i} 节", "quote": "资料" * 11000} for i in (1, 2)]

        def different_tags(prompt, **kw):
            raw, receipt = reply(prompt, **kw)
            data = json.loads(raw)
            if data["support"] == [2]:
                data["tag"] = "一线输入"
            data["changes"] = []
            raw = json.dumps(data)
            return raw, {**receipt, "output_sha256": digest(raw.encode())}

        result = author.learn("核对登记", {}, doc, entries, invoke=different_tags)
        self.assertEqual(result["sourceTag"], "")
        self.assertEqual([n["support"][0]["where"] for n in result["notes"]], ["第 1 节", "第 2 节"])
        self.assertEqual(result["suggestions"], [])

    def test_invalid_citations_and_receipts_never_create_knowledge(self):
        doc = {"name": "资料.txt", "edition": "1", "scope": ""}
        for kind in ("invented", "sha", "type"):
            def bad(prompt, **kw):
                raw, receipt = reply(prompt, **kw)
                if kind == "sha":
                    return raw, {**receipt, "input_sha256": "-"}
                data = json.loads(raw)
                if kind == "type":
                    data["tag"] = "试做输入"
                else:
                    data["changes"][0]["evidence"] = [25]
                raw = json.dumps(data)
                return raw, {**receipt, "output_sha256": digest(raw.encode())}
            with self.assertRaises(ValueError):
                author.learn("目标", {}, doc, [{"where": "第 1 行", "quote": "内容"}], invoke=bad)

    def test_object_identity_keeps_same_named_fields_separate(self):
        obj = {"label": "记录", "properties": {"qty": {"label": "数量"}}}
        graph = {"objects": {"a.log": obj, "b.log": obj}, "actions": {
            "write": {"reads": ["a.log.qty", "b.log.qty", "a.log.qty", "d.state"]}}}
        view = reading(graph, {"decisions": {"d": {"label": "记录", "results": {"state": "状态"}}}})
        rows = view["actions"]["write"]["reads"]
        self.assertEqual([x["owner"] for x in rows], ["a.log", "b.log", "d"])
        self.assertTrue(rows[-1]["result"])

    def test_same_ref_different_namespaces(self):
        graph = {"decisions": {"d": {"label":"判断", "review":{"reads":["a.qty"]}}}}
        proof = {"ref":"in1@1", "location":"第 1 行", "sha":"abc"}
        data = {"facts":{"in":{"label":"实测", "evidence":[proof]},
                         "out":{"label":"结果", "parents":["in"], "judgment":{"decision":"d"}}}}
        report = element_review.report(graph, data, origins={"d":{"inputs":{"a.qty":[
            {**proof,"sourceTag":"产品文档"}]}}}, sources={"in1@1":"手册"}, input_tags={"abc":"一线输入"})
        d = report["decisions"][0]
        self.assertEqual(d["reads"][0]["sources"][0]["sourceTag"], "产品文档")
        self.assertEqual(d["cases"][0]["evidence"][0]["sourceTag"], "一线输入")
        docs = bound_inputs([{"sha":"abc", "id":"current-input"}], data["facts"])
        self.assertEqual(docs["in1@1"]["id"], "current-input")
        self.assertEqual(bound_inputs([{"sha":"unrelated"}], data["facts"]), {})
        self.assertNotEqual(d["cases"][0]["evidence"][0]["name"], "手册")
