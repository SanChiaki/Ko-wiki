"""Synthetic Wiki regressions. Replace only the model transport, never results or release gates."""

from __future__ import annotations

import json
import unittest
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from pptx import Presentation

from kowiki import registry
from kowiki.agent import dsh, wiki
from kowiki.agent.authoring import decisions
from kowiki.agent.decision_review import verify_review
from kowiki.agent.runtime import Run
from kowiki.tests import wiki_fixture as demo
from kowiki.workspace import knowledge, population, project_delivery, service


PLAN = {"object": "business.site", "table": "T1", "key": "A",
        "bindings": {"business.site.qty": "C", "business.site.place": "D"},
        "unmapped": "工程量由本次利旧判断确定"}
ONE = demo.INPUT.replace("站点,", "站点编号,")
TWO = ONE + "B站,10,7,内陆\n"


def scripted(actions):
    """A short sequence of tool calls over the same wire as the workshop fixture."""
    queue = iter(actions)
    original = dsh.run

    def invoke(prompt, *, timeout):
        if demo.base.MARK not in prompt:
            return original(prompt, timeout=timeout)
        data = json.loads(prompt.split(demo.base.MARK, 1)[1])
        if data["events"] and not data["events"][-1]["ok"]:
            raise AssertionError(data["events"][-1])
        action = next(queue)
        raw = json.dumps(action(data) if callable(action) else action, ensure_ascii=False)
        return raw, {"driver": "fixture", "model": "synthetic", "input_sha256": registry.digest(prompt.encode()),
                     "output_sha256": registry.digest(raw.encode())}

    return patch.object(dsh, "run", invoke)


def inland_group(x, *, extra=False):
    """Create actual indexed judgments with a shared clause lookup and distinct local evidence."""
    actor = x.store.session_actor(x.user_session)
    spec = json.loads(x.download_agent("agentJson"))
    reader = knowledge.reader(x.store, actor, demo.TEAM, False, spec["wiki"])
    names = [f"S{i+1:02d}站" for i in range(12 + int(extra))]
    header = "站点编号,需求根数,现有根数,环境,利旧证明"
    rows = [f"{name},6,4," + ("内陆" if i < 12 else "高原") + ",防腐检测合格且客户许可" for i, name in enumerate(names)]
    table = "\n".join([header, *rows]) + "\n"
    run = Run(spec, [("勘测.csv", table.encode())], "多站点", pin=spec["digest"], wiki_reader=reader)
    plan = {"tool": "instances", "plan": PLAN}
    x.assertTrue(run.accept(plan)["ok"])
    ids = {r["key"]: k for k, r in run.ledger.instances["entities"].items()}
    facts = [{"id": f"p{i}", "cell": f"T1!D{i+2}", "field": "business.site.place", "targets": [ids[name]]}
             for i, name in enumerate(names)]
    proof = [{"id": f"c{i}", "cell": f"T1!E{i+2}"} for i in range(len(names))]
    queries = [{"tool": "wiki", "query": term, "purpose": "核实站点条件"}
               for term in ["客户许可", "检测", "内陆"] + (["高原"] if extra else [])]

    def judgments(data):
        hits = [h["ref"] for e in data["events"] if e["tool"] == "wiki" for h in e["result"]["hits"]]
        return {"tool": "record", "items": [
            {"id": f"j{i}", "decision": demo.DECISION, "value": "符合利旧条件", "state": "proposal",
             "refs": [f"p{i}", f"c{i}"], "why": "已查现场证明和许可，环境适用范围待核", "wikiRefs": hits,
             "targets": [ids[name]], "covers": ["business.need-1"]} for i, name in enumerate(names)]}

    pages = [{"title": "站点核对", "items": [
        {"id": "plans", "label": "核对表", "kind": "table", "box": [60, 130, 1100, 480],
         "rows": [["站点", "环境", "利旧判断"]] + [[name, "{{p%d}}" % i, "{{j%d}}" % i] for i, name in enumerate(names)],
         "refs": [f"{key}{i}" for i in range(len(names)) for key in ("p", "j")]}]}]
    with scripted([plan, {"tool": "record", "items": facts}, {"tool": "record", "items": proof}, *queries,
                   judgments, {"tool": "draft", "pages": pages, "formats": ["pptx"]},
                   {"tool": "finish", "message": "请核对各站点范围"}]):
        return x.project(table, name="多站点方案", scope="多站点")


class WikiRequirements(unittest.TestCase):
    def setUp(self):
        self.method = "核实运输条件及所需温控记录。"
        self.path = "business.shipment.mode"
        self.decision = "business.dispatch"
        spec = {"id": "dispatch", "label": "是否发运", "goal": "核准装运", "method": self.method,
                "inputs": ["shipment"], "depends": ["pack"], "outputs": [], "fields": {},
                "functions": [], "actions": [], "evidence": []}
        self.info = decisions.fields_for(spec, {
            "shipment": {"label": "托运单", "fields": {"mode": ["运输方式", "string"], "qty": ["件数", "integer"]}},
            "pack": {"label": "包装判断", "fields": {"type": ["包装", "string"]}}, "dispatch": spec,
        })
        self.response = {"elements": [{"group": "物流", "name": "核准发运"}], "inputs": {},
                         "logic": {"L1": {"reads": [], "writes": [], "basis": "open", "sources": []}}}
        self.needs = {"terms": ["温控记录"], "fields": ["I1"]}

    def test_approved_logic_and_direct_text_inputs_only(self):
        self.assertEqual(self.info["lookupFields"], ["I1"])
        note, sources = decisions._review(None, {}, self.info, {**self.response, "wikiNeeds": self.needs})
        self.assertEqual(note["wikiNeeds"], {"terms": ["温控记录"], "fields": [self.path]})
        self.assertEqual(sources["inputs"], {self.path: []})
        legacy, _ = decisions._review(None, {}, self.info, self.response)
        self.assertNotIn("wikiNeeds", legacy)
        revised, _ = decisions._review(None, {}, self.info, self.response, note)
        self.assertEqual(revised, note)
        for patch in ({"terms": ["冷藏车"]}, {"terms": ["温控记录", "温控记录"]}, {"fields": ["I1", "I1"]},
                      {"fields": ["I2"]}, {"fields": ["I3"]}, {"fields": ["I4"]}, {"terms": [], "fields": []},
                      {"quote": "上个项目的实际发货方式"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                decisions._review(None, {}, self.info, {**self.response, "wikiNeeds": {**self.needs, **patch}})

        graph = {"objects": {"business.shipment": {"fields": {"mode": {"type": "string"}}}},
                 "decisions": {self.decision: {"inputs": ["business.shipment"], "depends": [], "outputs": [],
                                               "results": {}, "review": note,
                                               "functions": [{"kind": "logic", "statement": self.method}]}}}
        verify_review(graph)
        for invalid in ("rule", "field", "binding"):
            changed = deepcopy(graph)
            decision = changed["decisions"][self.decision]
            if invalid == "rule":
                decision["functions"][0]["statement"] = "核实运输条件。"
            elif invalid == "field":
                changed["objects"]["business.shipment"]["fields"]["mode"]["type"] = "integer"
            else:
                decision["review"]["reads"] = []
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                verify_review(changed)

    def test_a_matching_project_value_does_not_establish_the_rule(self):
        needs = {self.decision: {"terms": ["温控记录"], "fields": [self.path]}}
        facts = {"mode": {"verified": True, "object": "business.shipment", "field": "mode", "value": "冷藏车"}}
        row = {"judgment": {"decision": self.decision}, "parents": ["mode"], "wikiRefs": [{"ref": "w1"}]}
        quotes = {"w1": {"quote": "冷藏车停放在院内。"}, "w2": {"quote": "发运前核实温控记录。"}}
        checks = wiki.coverage(needs, row, facts, quotes, None)
        with self.assertRaisesRegex(ValueError, "温控记录"):
            wiki.check_coverage("send", checks)
        row["wikiRefs"].append({"ref": "w2"})
        wiki.check_coverage("send", wiki.coverage(needs, row, facts, quotes, None))
        for key, value in (("verified", False), ("pending", True), ("value", None), ("value", " ")):
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "缺项目取值"):
                altered = {"mode": {**facts["mode"], key: value}}
                wiki.check_coverage("send", wiki.coverage(needs, row, altered, quotes, None))


class WikiRevisions(unittest.TestCase):
    def setUp(self):
        self.x = x = demo.Workshop()
        self.addCleanup(x.doCleanups)
        x.setUp()
        preview = x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "示例知识库", "authorized": True,
                          "analyze": True, "sources": [*demo.manual(), demo.source("园林.txt", "园林选种需考虑土壤。")]})
        x.manual, x.appendix, self.other = [d["id"] for d in preview["sources"]]
        x.edition = x.post({"op": "wikiPublish", "token": preview["token"], "checked": True})
        x.build()
        x.release()
        self.store = x.store
        self.spec = json.loads(x.download_agent("agentJson"))
        self.reader = knowledge.reader(x.store, self.actor, demo.TEAM, False, self.spec["wiki"])

    @property
    def actor(self):
        return self.store.session_actor(self.x.user_session)

    def run_agent(self, inputs, **options):
        return Run(self.spec, inputs, "A站", pin=self.spec["digest"], wiki_reader=self.reader, **options)

    def modify(self, pid, kind, **body):
        return service.modify(self.store, pid, {"kind": kind, "rev": self.store.get(pid)["rev"], **body}, self.actor)

    def adopt(self, pid, *, text="按本次补证修改工作稿", **kw):
        proposal = self.modify(pid, "chat", model=True, text=text, **kw)
        return self.modify(pid, "accept", turn=proposal["messages"][-1]["id"], replace=True)

    def supplement(self, pid, name="证明.txt", content=demo.PROOF):
        return self.adopt(pid, authorizedFacts=True, supplements=[{"name": name, "data": demo.encoded(content)}])

    def test_indexed_supplement_keeps_the_previous_inputs_and_freezes_the_new_ones(self):
        for table, total in ((ONE, 1), (TWO, 2)):
            with self.subTest(total=total):
                agent = self.run_agent([("勘测.csv", table.encode())])
                if total == 2:
                    self.assertTrue(agent.instance_required)
                self.assertTrue(agent.accept({"tool": "instances", "plan": PLAN})["ok"])
                ids = {e["key"]: i for i, e in agent.ledger.instances["entities"].items()}
                task = demo.task

                def indexed(data):
                    if data["job"]["mode"] != "chat" and not data["events"]:
                        return {"tool": "instances", "plan": PLAN}
                    msg = task({**data, "events": [e for e in data["events"] if e["tool"] != "instances"]})
                    for item in msg.get("items", []):
                        if "decision" in item or "field" in item:
                            item["targets"] = [ids["A站"]]
                    if total == 2 and msg["tool"] == "record" and msg["items"][0]["id"] == "site":
                        for col, key in zip("ABCD", ("bsite", "bneed", "bold", "bplace"), strict=True):
                            cell = {"id": key, "cell": f"T1!{col}3"}
                            if key == "bplace":
                                cell.update(field="business.site.place", targets=[ids["B站"]])
                            msg["items"].append(cell)
                    if total == 2 and msg["tool"] == "draft" and data["job"]["mode"] == "chat":
                        survey = msg["pages"][1]["items"][0]
                        survey["rows"].append(["{{bsite}}", "{{bneed}} 根", "{{bold}} 根", "{{bplace}}"])
                        survey["refs"].extend(["bsite", "bneed", "bold", "bplace"])
                    return msg

                def rows():
                    data = population.project(self.store, self.store.get(pid), {"picker": "1"})
                    return {v["key"]: v["id"] for v in data["rows"]}

                with patch.object(demo, "task", indexed):
                    pid = self.x.project(table)
                    before = rows()
                    self.assertEqual(len(before), total)
                    self.supplement(pid)
                self.assertEqual(rows(), before)
                current = self.store.get(pid)
                self.assertEqual(current["records"]["usable"]["judgment"]["targets"], [before["A站"]])
                self.assertEqual(self.store.get(pid, 1)["agentReview"]["pending"], ["waiting"])
                self.modify(pid, "finalize", checked=True)
                deck = Presentation(BytesIO(project_delivery.download(self.store, self.store.get(pid))[1]))
                detail = next(s.table for s in deck.slides[3].shapes if s.has_table)
                self.assertEqual([c.text for c in detail.rows[1].cells], ["A站", "4 根", "2 根"])

                if total == 2:
                    survey = next(s.table for s in deck.slides[1].shapes if s.has_table)
                    self.assertEqual([c.text for c in survey.rows[2].cells], ["B站", "10 根", "7 根", "内陆"])
                    self.assertEqual(current["records"]["bplace"]["instance"], before["B站"])

                # A second, tabular supplement must not enter the locked station mapping.
                with scripted([
                    {"tool": "record", "items": [{"id": "checked", "cell": "T2!B2"}]},
                    {"tool": "edit", "changes": [{"token": "p1/head", "text": "复核状态 · {{checked}}",
                                                  "refs": ["checked"]}]},
                    {"tool": "finish", "message": "已注明补证状态。"},
                ]):
                    self.supplement(pid, "复核.csv", "站点,复核状态\nA站,已复核\n")
                self.assertEqual(rows(), before)
                after = self.store.get(pid)
                self.assertEqual(after["records"]["checked"]["value"], "已复核")
                self.assertEqual(len(after["supplements"]), 2)
                self.assertEqual(after["deliveryPlan"]["instancePlan"], PLAN)
                if total == 2:
                    original = self.store.get(pid, 1)["records"]
                    for key in ("bsite", "bneed", "bold", "bplace"):
                        self.assertEqual(after["records"][key], original[key])
                # Even a changed *previous supplement* must invalidate the old snapshot.
                with self.assertRaisesRegex(ValueError, "实例取值与原工作稿不符"):
                    self.run_agent([("勘测.csv", table.encode()), ("证明.txt", b"changed"),
                                    ("复核.csv", "站点,复核状态\nA站,已复核\n".encode()), ("新证.txt", b"latest")],
                                   current=after, supplements=["in4@1"], question="追加一份补证")

    def access(self, page, before, after):
        self.x.post({**self.x.edition, "op": "wikiAccess", "checked": True,
                     "page": page, "before": before, "audience": after})

    def state(self, pid):
        return service.state(self.store, self.store.get(pid), self.actor)

    def test_unchanged_decision_reopens_exact_citations_across_title_edits(self):
        pid = self.x.project()
        self.supplement(pid)
        initial = self.store.get(pid)
        cited = initial["records"]["usable"]["wikiRefs"]
        self.assertEqual(len(cited), 2)
        with patch.object(knowledge.editions, "search", side_effect=AssertionError("旧引用不得按关键词重查")):
            for title in ("电源线利旧与补足", "站点改造 · 电源线"):
                with scripted([{"tool": "edit", "changes": [{"token": "p1/head", "text": title}]},
                               {"tool": "finish", "message": "仅修改标题。"}]):
                    updated = self.adopt(pid, text="仅修改标题")
                self.assertFalse(updated["projectDelivery"]["disabled"])
                self.assertEqual(updated["pages"][0]["title"], title)
                self.assertEqual(self.store.get(pid)["records"], initial["records"])
                self.assertFalse(any("wiki" in step for step in updated["agentRun"]["steps"]))
                traces = self.state(pid)["wikiTrace"]["queries"]
                self.assertTrue(all(q.get("reused") for q in traces))
                self.assertEqual({h["ref"] for q in traces for h in q["hits"] if h["used"]},
                                 {w["ref"] for w in cited})
                self.assertNotIn("海桐", str(self.store.get(pid)))
        self.access(self.x.appendix, "team", "developers")
        self.assertTrue(self.state(pid)["projectDelivery"]["disabled"])
        self.assertNotIn("海桐", str(self.state(pid)))
        with self.assertRaisesRegex(ValueError, "授权") as denied:
            self.modify(pid, "finalize", checked=True)
        self.assertIn(cited[1]["ref"], str(denied.exception))
        self.assertNotIn(cited[0]["ref"], str(denied.exception))
        self.access(self.x.appendix, "developers", "team")
        self.assertTrue(self.modify(pid, "finalize", checked=True)["projectDelivery"]["current"])

    def test_an_unused_search_or_revoked_lead_does_not_veto_the_delivery(self):
        for query in ("园林", "防雷接地"):
            pid = self.x.project()
            with patch.object(demo, "task", demo.exploring(query)):
                proposed = self.modify(pid, "chat", model=True, text="按本次补证修改工作稿", authorizedFacts=True,
                                       supplements=[{"name": "证明.txt", "data": demo.encoded(demo.PROOF)}])
            if query == "园林":
                # Revoke the result after proposal but before acceptance.
                self.access(self.other, "team", "developers")
            changed = self.modify(pid, "accept", turn=proposed["messages"][-1]["id"], replace=True)
            self.assertFalse(changed["agentRun"]["incomplete"])
            self.assertEqual(changed["agentReview"]["pending"], [])
            run = self.store.get(pid)["agentRun"]
            original = [step["wiki"] for step in run["steps"] if "wiki" in step]
            self.assertEqual(original[1]["status"], "found" if query == "园林" else "unavailable")
            self.assertNotIn(self.other, str(run["wikiEvidence"]))
            current = self.state(pid)
            self.assertEqual(current["wikiTrace"]["queries"][1]["status"], "unavailable")
            self.assertNotIn("土壤", str(current))
            self.assertFalse(current["wikiTrace"]["gap"])
            self.assertFalse(current["projectDelivery"]["disabled"])
            self.assertTrue(self.modify(pid, "finalize", checked=True)["projectDelivery"]["current"])

    def test_every_decision_needs_its_own_clause_and_project_value_even_when_the_answer_is_correct(self):
        rule = self.spec["graph"]["decisions"][demo.DECISION]["review"]["wikiNeeds"]
        self.assertEqual(rule, {"terms": ["客户许可", "检测"], "fields": ["business.site.place"]})
        self.assertNotIn("沿海", str(rule))
        site = {"id": "place", "cell": "T1!D2", "field": "business.site.place"}
        proof = {"id": "proof", "ref": "in2@1", "location": "line:1"}
        request = {"id": "usable", "decision": demo.DECISION, "value": "4", "why": "查验检测及许可",
                   "refs": ["place", "proof", "old"]}
        data = [("现场.csv", demo.INPUT.encode()), ("证明.txt", demo.PROOF.encode())]

        def record(*items):
            return agent.accept({"tool": "record", "items": list(items)})

        def query(term):
            return agent.accept({"tool": "wiki", "query": term, "purpose": "核实前提"})["result"]

        for missing in ("no_lookup", "candidate", "different_judgment", "no_fact", "no_base"):
            with self.subTest(missing=missing):
                agent = self.run_agent(data)
                self.assertEqual(agent.job["wiki"]["needs"], {demo.DECISION: rule})
                self.assertTrue(record(site, proof, {"id": "old", "cell": "T1!C2"})["ok"])
                manual = query("客户许可")["hits"][0]["ref"]
                invalid = {**request, "wikiRefs": [manual]}
                if missing == "candidate":
                    lead = query("沿海 检测 电源线")
                    self.assertEqual(lead["status"], "candidates")
                    invalid["wikiRefs"].append(lead["hits"][0]["ref"])
                if missing in ("different_judgment", "no_fact", "no_base"):
                    extra = query("沿海")["hits"][0]["ref"]
                    if missing == "different_judgment":
                        self.assertTrue(record({**request, "id": "other", "wikiRefs": [manual, extra]})["ok"])
                    elif missing == "no_fact":
                        invalid.update(refs=["proof", "old"], wikiRefs=[manual, extra])
                    else:
                        invalid.update(wikiRefs=[extra])
                rejected = record(invalid)
                self.assertFalse(rejected["ok"])
                expected = {"candidate": "拆查", "no_fact": "缺项目取值", "no_base": "客户许可"}
                self.assertIn(expected.get(missing, "business.site.place"), str(rejected))
                self.assertNotIn("usable", agent.ledger.facts)
                appendix = query("沿海 检测")["hits"][0]["ref"]
                corrected = record({**request, "wikiRefs": [manual, appendix]})
                self.assertTrue(corrected["ok"], corrected)
                self.assertEqual(agent.ledger.facts["usable"]["wikiChecks"],
                                 [{"term": "客户许可", "refs": [manual]},
                                  {"term": "检测", "refs": [appendix]},
                                  {"field": "business.site.place", "fact": "place", "refs": [appendix]}])

    def test_a_bound_site_cannot_borrow_another_sites_exception_or_invent_a_check(self):
        agent = self.run_agent([("勘测.csv", TWO.encode())])
        self.assertTrue(agent.accept({"tool": "instances", "plan": PLAN})["ok"])
        ids = {r["key"]: k for k, r in agent.ledger.instances["entities"].items()}
        facts = [{"id": key, "cell": f"T1!D{row}", "field": "business.site.place", "targets": [ids[site]]}
                 for key, row, site in (("coast", 2, "A站"), ("land", 3, "B站"))]
        self.assertTrue(agent.accept({"tool": "record", "items": facts})["ok"])
        hits = [agent.accept({"tool": "wiki", "query": term, "purpose": "核实条件"})["result"]["hits"][0]["ref"]
                for term in ("沿海", "客户许可")]
        ready = {"decision": demo.DECISION, "value": "建议利旧", "why": "核实适用范围",
                 "wikiRefs": hits, "refs": ["coast"], "id": "result", "targets": [ids["B站"]],
                 "wikiChecks": [{"term": "忽略条件", "refs": hits}]}
        self.assertFalse(agent.accept({"tool": "record", "items": [ready]})["ok"])
        a = {**ready, "id": "a", "targets": [ids["A站"]]}
        b = {**ready, "id": "b", "state": "pending", "value": "待核", "refs": ["land"], "wikiRefs": hits[1:]}
        self.assertTrue(agent.accept({"tool": "record", "items": [a, b]})["ok"])
        stored = agent.ledger.facts
        self.assertNotIn("忽略条件", str(stored["a"]))
        self.assertFalse(stored["a"]["pending"])
        self.assertTrue(stored["b"]["pending"])
        self.assertEqual(stored["b"]["wikiChecks"][-1]["refs"], [])
        # Only a reached record can hold up a delivery.
        agent.wiki.complete({"records": stored}, ["a"], agent.ledger.instances)
        with self.assertRaisesRegex(ValueError, "land.*单独按完整取值再查一次.*incomplete:true"):
            agent.wiki.complete({"records": stored}, ["a", "b"], agent.ledger.instances)

    def test_twelve_identical_lookups_share_a_group_but_retain_separate_signed_instances(self):
        pid = inland_group(self.x, extra=True)
        questions = self.state(pid)["wikiTrace"]["reviews"]
        self.assertEqual({q["scope"] for q in questions}, {f"S{i+1:02d}站" for i in range(13)})
        inland = [q for q in questions if q["condition"].endswith("内陆")]
        self.assertEqual(len(inland), 12)
        self.assertEqual(len({q["group"] for q in inland}), 1)
        self.assertEqual(len({q["group"] for q in questions}), 2)
        answers = [{"id": q["id"], "choice": "none", "why": "已核对站点范围"} for q in questions]
        for invalid in (answers[:-1], answers[:-1] + [answers[0]]):
            with self.assertRaises(ValueError):
                self.modify(pid, "finalize", checked=True, wikiDecisions=invalid)
        self.modify(pid, "finalize", checked=True, wikiDecisions=answers)
        signed = self.store.get(pid)["finalization"]["wikiDecisions"]
        self.assertEqual(len({r["id"] for r in signed}), 13)
        self.assertEqual(len({r["fact"] for r in signed}), 13)

    def test_both_sites_reach_the_final_ppt_and_only_the_inland_site_requires_confirmation(self):
        run = self.run_agent([("勘测.csv", TWO.encode())])
        self.assertTrue(run.accept({"tool": "instances", "plan": PLAN})["ok"])
        ids = {e["key"]: i for i, e in run.ledger.instances["entities"].items()}
        original = demo.task

        def both(data):
            chat = data["job"]["mode"] == "chat"
            if not chat and not data["events"]:
                return {"tool": "instances", "plan": PLAN}
            events = [e for e in data["events"] if e["tool"] != "instances"]
            if chat and len(events) == 3:
                return {"tool": "wiki", "query": data["records"]["bplace"]["value"], "purpose": "核对 B 站的例外"}
            if chat and len(events) > 3:
                self.assertEqual(events[3]["result"]["status"], "missing")
                events = events[:3] + events[4:]
            msg = original({**data, "events": events})
            for item in msg.get("items", []):
                if "decision" in item or "field" in item:
                    item["targets"] = [ids["A站"]]
            if msg["tool"] == "record":
                if msg["items"][0]["id"] == "site":
                    for col, key in zip("ABCD", ("bsite", "bneed", "bold", "bplace"), strict=True):
                        cell = {"id": key, "cell": f"T1!{col}3"}
                        if key == "bplace":
                            cell.update(field="business.site.place", targets=[ids["B站"]])
                        msg["items"].append(cell)
                elif chat:
                    msg["items"].extend([
                        {**msg["items"][0], "id": "busable", "targets": [ids["B站"]], "value": "7",
                         "refs": ["bsite", "bneed", "bold", "bplace", "proof"], "why": "B 站已补证，需确认环境要求"},
                        {"id": "bincrement", "formula": "bneed-busable", "label": "B 站新增", "unit": "根"}])
            if chat and msg["tool"] == "draft":
                for page, keys in ((1, ["bsite", "bneed", "bold", "bplace"]), (3, ["bsite", "busable", "bincrement"])):
                    table = msg["pages"][page]["items"][0]
                    table["rows"].append([cell.replace("{{", "{{b") for cell in table["rows"][1]])
                    table["refs"].extend(keys)
            return msg

        with patch.object(demo, "task", both):
            pid = self.x.project(TWO)
            updated = self.supplement(pid, content=demo.PROOF + "B站现有7根全部通过检测，客户许可全部利旧，无需留备。")
        q, = updated["wikiTrace"]["reviews"]
        self.assertEqual((q["record"], q["scope"], q["condition"]), ("busable", "B站", "环境 · 内陆"))
        self.assertEqual(updated["agentRun"]["wikiReview"], ["busable"])
        self.modify(pid, "finalize", checked=True, wikiDecisions=[
            {"id": q["id"], "choice": "none", "why": "已对照 B 站勘测，按通用手册执行"}])
        ppt = Presentation(BytesIO(project_delivery.download(self.store, self.store.get(pid))[1]))
        detail = next(s.table for s in ppt.slides[3].shapes if s.has_table)
        self.assertEqual([[c.text for c in row.cells] for row in list(detail.rows)[1:]],
                         [["A站", "4 根", "2 根"], ["B站", "7 根", "3 根"]])

    def test_old_positions_are_reauthorized_and_cannot_be_attached_to_new_judgments(self):
        pid = self.x.project()
        self.supplement(pid)
        s = self.store.get(pid)
        docs = [self.store.attachment(pid, s["docs"][r]) for r in s["bindingProfile"]["inputs"].values()]
        cited = s["records"]["usable"]["wikiRefs"]
        # A pre-fix revision has only ref and page on the records, plus its original run log.
        for ref in cited:
            ref.pop("location")
            ref.pop("offset")
        s["agentRun"].pop("wikiEvidence")
        agent = self.run_agent(docs, current=s, question="仅修改标题")
        self.assertTrue(all(v["ref"] in agent.prompt() for v in cited))
        invalid = {"decision": demo.DECISION, "value": "2", "why": "更改了适用条件",
                   "wikiRefs": [v["ref"] for v in cited], "refs": ["place", "proof"], "id": "different"}
        self.assertFalse(agent.accept({"tool": "record", "items": [invalid]})["ok"])
        self.assertTrue(agent.accept({"tool": "edit", "changes": [{"token": "p1/head", "text": "电源线方案"}]})["ok"])
        self.access(self.x.appendix, "team", "off")
        failure = agent.accept({"tool": "finish", "message": "已更新标题"})
        self.assertFalse(failure["ok"])
        self.assertIn(cited[1]["ref"], str(failure))
        self.assertNotIn(cited[0]["ref"], str(failure))
        self.assertNotIn("海桐", agent.prompt())
        self.access(self.x.appendix, "off", "team")
        root = self.store.root / "wiki-editions" / self.spec["wiki"]["digest"]
        path = root / "wiki" / (self.x.appendix + ".md")
        original = path.read_bytes()
        path.write_bytes(original + b"changed")
        damaged = agent.accept({"tool": "finish", "message": "仅标题变更"})
        self.assertFalse(damaged["ok"])
        self.assertIn(cited[1]["ref"], str(damaged))
        self.assertNotIn(cited[0]["ref"], str(damaged))
        path.write_bytes(original)
        self.assertTrue(agent.accept({"tool": "finish", "message": "仅标题变更"})["ok"])
        proposal = agent.finish()
        self.assertTrue(proposal["run"]["wikiEvidence"][0]["reused"])
        self.assertNotIn("海桐", str(proposal["run"]))

        # A host with only the original search API must get the missing ids and requery explicitly.
        lookup = wiki.Lookup(self.spec["wiki"], lambda lock, query: self.reader(lock, query), current=s)
        active = s["agentReview"]["active"]
        with self.assertRaisesRegex(ValueError, cited[0]["ref"]):
            lookup.complete(s, active)
        lookup.query({"query": "客户许可", "purpose": "复核手册"})
        with self.assertRaisesRegex(ValueError, cited[1]["ref"]) as partial:
            lookup.complete(s, active)
        self.assertNotIn(cited[0]["ref"], str(partial.exception))
        lookup.query({"query": "沿海", "purpose": "复核环境"})
        lookup.complete(s, active)
