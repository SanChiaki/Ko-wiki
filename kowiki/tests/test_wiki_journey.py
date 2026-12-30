"""The same approved Wiki and portable run, with and without a project host. All data are fictional."""

from __future__ import annotations

import json
import unittest
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from pptx import Presentation

from kowiki import sdk
from kowiki.agent import checkpoint, definition, dsh
from kowiki.agent.runtime import Run
from kowiki.builder import service
from kowiki.tests import wiki_fixture as demo
from kowiki.workspace import commands, knowledge, service as workspace, versions
from kowiki.workspace.store import Forbidden


class WikiJourney(unittest.TestCase):
    def setUp(self):
        self.x = x = demo.Workshop()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.wiki()
        self.actor = sdk.Actor("项目人员", "user", (demo.TEAM,))
        self.lock = {k: x.edition[k] for k in ("book", "digest", "version")} | {"sources": [x.manual]}

    def open(self, actor, **options):
        return service.get(self.x.store, {**self.x.edition, "op": "wikiOpen", **options}, actor, False)

    def permission(self, before, audience):
        self.x.post({**self.x.edition, "op": "wikiAccess", "page": self.x.appendix,
                     "checked": True, "before": before, "audience": audience})

    def lookup(self, actor):
        return knowledge.reader(self.x.store, actor, demo.TEAM, False, self.lock)

    def next_version(self, *, mandatory=False):
        x = self.x
        token = x.post({"op": "wikiPreview", "team": demo.TEAM, "base": x.edition["digest"],
                        "authorized": True, "keep": [x.manual], "reviewPrevious": mandatory,
                        "sources": [demo.source("新附录.txt", "沿海项目增加复核工序。")]})["token"]
        return x.post({"op": "wikiPublish", "token": token, "checked": True})

    def test_team_edition_exists_without_agent_or_project(self):
        x = self.x
        directory = service.get(x.store, {"op": "list"}, x.expert, False)
        self.assertEqual((directory["agents"], directory["releases"], x.store.projects()), ([], [], []))
        book = self.open(self.actor)
        self.assertEqual(book["version"], 1)
        self.assertEqual(book["sources"][0]["notes"][0]["evidence"][0]["quote"], demo.RULE)
        root = x.store.root / "wiki-editions" / book["digest"]
        self.assertIn(demo.APPENDIX, (root / "wiki" / (x.appendix + ".md")).read_text())
        reader = self.lookup(self.actor)
        self.assertEqual(reader(self.lock, "沿海")["hits"][0]["quote"], demo.APPENDIX)
        with self.assertRaises(Forbidden):
            self.open(sdk.Actor("外部", "developer", ("team-other",)))
        with self.assertRaises(Forbidden):
            service.get(x.store, {**book, "op": "wikiOpen"}, self.actor, True)
        with self.assertRaises(Forbidden):
            x.post({"op": "wikiPreview"}, self.actor)
        self.permission("team", "developers")
        with self.assertRaises(ValueError):
            self.permission("team", "off")
        self.assertNotIn("海桐", str(self.open(self.actor)))
        self.assertEqual(reader(self.lock, "沿海")["hits"], [])
        self.assertEqual(self.lookup(x.expert)(self.lock, "沿海")["hits"][0]["location"], "line:1")
        self.permission("developers", "off")
        self.assertEqual(self.lookup(x.expert)(self.lock, "沿海")["hits"], [])
        with self.assertRaises(ValueError):
            reader({**self.lock, "version": 3}, "沿海")
        v2 = self.next_version()
        self.assertEqual(v2["version"], 2)
        self.assertNotIn("海桐", str(self.open(self.actor, digest=v2["digest"])))
        with self.assertRaisesRegex(ValueError, "已有新版"):
            self.next_version()

    def test_retrieval_uses_readable_passages_and_original_offsets_only(self):
        from kowiki.agent.wiki import Lookup

        x = self.x
        text = "开篇\n" + "甲" * 1300 + "沿海码头加固\n沿海大型项目另需证明\n现场情况"
        args = {"op": "wikiPreview", "team": demo.TEAM, "authorized": True,
                "base": x.edition["digest"], "keep": [x.manual, x.appendix],
                "sources": [demo.source("其他规范.md", text)]}
        token = x.post(args)["token"]
        newer = x.post({"op": "wikiPublish", "token": token, "checked": True})
        lock = {**self.lock, "digest": newer["digest"], "version": 2}
        reader = knowledge.reader(x.store, self.actor, demo.TEAM, False, lock)
        self.assertEqual(reader(lock, "原件摘要")["hits"], [])
        self.assertEqual(reader(lock, "沿海 不存在的内容")["hits"], [])
        self.assertEqual(reader(lock, "沿海 证明")["hits"][0]["location"], "line:3")
        receipt = Lookup(lock, reader)
        result = receipt.query({"query": "沿海", "purpose": "核实需要哪些补充证明"})
        self.assertEqual(len(result["hits"]), 3)
        with patch.object(knowledge.editions, "search", side_effect=AssertionError("不能重新搜索代替历史引用")):
            self.assertEqual(receipt.reveal(receipt.log[0]), result)
        for h in result["hits"]:
            original = demo.APPENDIX if h["page"] == x.appendix else text.splitlines()[int(h["location"][5:])-1]
            self.assertTrue(original.startswith(h["quote"], h["offset"]))
            self.assertIn("沿海", h["quote"])
            self.assertLessEqual(len(h["quote"]), 760)
        x.post({**newer, "op": "wikiAccess", "page": x.appendix, "checked": True,
                "before": "team", "audience": "developers"})
        shown = receipt.reveal(receipt.log[0])
        self.assertEqual(shown["status"], "unavailable")
        self.assertNotIn("海桐", str(shown))
        self.assertEqual(len(shown["hits"]), 2)
        with self.assertRaisesRegex(ValueError, "授权"):
            receipt.verify()
        # A damaged page outside the permitted set must not affect this reader.
        root = x.store.root / "wiki-editions" / lock["digest"] / "wiki"
        (root / (x.appendix + ".md")).write_text("资料暂不可读")
        self.assertEqual(len(reader(lock, "沿海")["hits"]), 2)

    def test_document_edition_preserves_pdf_and_word_coordinates(self):
        from kowiki.tests.test_manual_catalog import pdf
        from kowiki.tests.test_office_template import document

        x = self.x
        files = [demo.source("手册.pdf", pdf("第一项", "限于室外")), demo.source("原件.docx", document())]
        token = x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "资料", "authorized": True,
                        "sources": files})["token"]
        entry = x.post({"op": "wikiPublish", "token": token, "checked": True})
        pages = self.open(self.actor, digest=entry["digest"])["sources"]
        pin = {k: entry[k] for k in ("book", "version", "digest")} | {"sources": [pages[0]["id"]]}
        reader = knowledge.reader(x.store, self.actor, demo.TEAM, False, pin)
        hit = reader(pin, "室外")["hits"][0]
        self.assertEqual(hit["location"], "page:2")
        self.assertIn("室外", hit["quote"])
        word = reader(pin, "旧正文")["hits"][0]
        self.assertEqual(word["quote"], "旧正文")
        self.assertTrue(word["location"].startswith("paragraph:"))
        with self.assertRaises(ValueError):
            x.post({"op": "wikiPreview", "team": demo.TEAM, "name": "不可读", "authorized": True,
                    "sources": [demo.source("空白.pdf", pdf(""))]})

    def test_only_authorized_verbatim_text_can_be_published(self):
        x = self.x
        body = {"op": "wikiPreview", "team": demo.TEAM, "name": "示例", "sources": demo.manual()}
        with self.assertRaisesRegex(ValueError, "授权"):
            x.post(body)
        body.update(authorized=True)
        with patch.object(dsh, "run", side_effect=ValueError("模型暂不可用")):
            with self.assertRaisesRegex(ValueError, "模型暂不可用"):
                x.post({**body, "analyze": True})
        preview = x.post(body)
        publish = {"op": "wikiPublish", "token": preview["token"], "checked": True}
        with self.assertRaises(ValueError):
            x.post(publish, x.assessor)
        with self.assertRaises(ValueError):
            x.post({**publish, "checked": False})
        x.post(publish)
        with self.assertRaises(ValueError):
            x.post(publish)
        with self.assertRaisesRegex(ValueError, "内容或同名"):
            x.post({**body, "sources": [demo.manual()[0]]*2})
        root = x.store.root / "wiki-editions" / x.edition["digest"]
        path = root / "wiki" / (x.appendix + ".md")
        path.write_text(path.read_text() + "\n错误的新版\n")
        with self.assertRaisesRegex(ValueError, "不符"):
            self.lookup(self.actor)(self.lock, "沿海")

    def test_model_cannot_supply_a_wiki_receipt_or_use_knowledge_as_a_site_measurement(self):
        graph = {"objects": {}, "decisions": {}, "relations": []}
        spec = definition.seal(agent_id="demo", edition="1.0.0", name="测试", goal="核实环境",
                               graph=graph, ontology=graph, delivery={"formats": ["pptx"]},
                               released=True, wiki_lock=self.lock)
        args = (spec, [("现场.csv", demo.INPUT.encode())], "A站")
        query = {"tool": "wiki", "query": "沿海", "purpose": "核实现场环境"}
        offline = Run(*args, pin=spec["digest"])
        self.assertEqual(offline.accept(query)["result"]["status"], "unavailable")
        run = Run(*args, pin=spec["digest"], wiki_reader=self.lookup(self.actor))
        self.assertNotIn("海桐", run.prompt())
        self.assertFalse(run.accept({**query, "page": self.x.appendix})["ok"])
        hit = run.accept(query)["result"]["hits"][0]
        self.assertIn("海桐", run.prompt())
        fresh = lambda: Run(*args, pin=spec["digest"], wiki_reader=self.lookup(self.actor))
        path, owner = self.x.root / "checkpoint", self.actor.name
        work = fresh()
        with checkpoint.session(work, path, owner=owner) as save:
            self.assertTrue(work.accept(query)["ok"])
            save(work.steps[-1])
        self.assertNotIn("海桐", (path / "state.json").read_text())
        resumed = fresh()
        with checkpoint.session(resumed, path, owner=owner, resume=True):
            self.assertIn("海桐", resumed.prompt())
            self.assertEqual(resumed.wiki.log, work.wiki.log)
        self.assertNotIn("海桐", str(run.steps))
        cell = {"id": "site", "cell": "T1!A2"}
        decision = {"id": "rule", "statement": "核实材料", "why": "现场条件", "refs": ["site"]}
        def add(item):
            return run.accept({"tool": "record", "items": [item]})["ok"]
        self.assertFalse(add({**cell, "wikiRefs": [hit["ref"]]}))
        self.assertTrue(add(cell))
        self.assertFalse(add({**decision, "wikiRefs": ["fabricated"]}))
        self.permission("team", "off")
        self.assertNotIn("海桐", run.prompt())
        with self.assertRaisesRegex(ValueError, "授权"):
            with checkpoint.session(fresh(), path, owner=owner, resume=True):
                self.fail("无权访问的原文不能通过检查点恢复")
        self.assertFalse(add({**decision, "wikiRefs": [hit["ref"]]}))
        with self.assertRaisesRegex(ValueError, "授权"):
            run.wiki.verify()

    def test_builder_separates_case_inputs_and_runtime_wiki_pages(self):
        x = self.x
        x.meta = x.post({"op": "create", "mode": "grow", "name": "方案智能体", "team": demo.TEAM})
        x.edit("contract", deliver="交付方案")
        args = {"authorized": True, "digest": self.lock["digest"], "sources": [x.manual]}
        x.edit("bindWiki", **args)
        self.assertEqual(x.load()["wiki"], self.lock)
        with self.assertRaisesRegex(ValueError, "知识"):
            x.edit("upload", name="现场.txt", use="pastIn", case="A", edition="1", authorized=True,
                   data=demo.encoded(demo.APPENDIX))
        x.edit("bindWiki", clear=True, authorized=True)
        self.assertNotIn("wiki", x.load())
        x.edit("bindWiki", **args)
        self.assertEqual(len(x.load()["docs"]), 1)
        self.permission("team", "developers")
        with self.assertRaisesRegex(ValueError, "团队"):
            x.edit("bindWiki", **{**args, "sources": [x.appendix]})
        self.assertEqual(x.load()["wiki"], self.lock)

    def test_build_release_lookup_supplement_finalize_reopen_and_recheck_grants(self):
        x = self.x
        x.runner.prompts.clear()
        x.build()
        self.assertTrue(any(demo.RULE in p for p in x.runner.prompts))
        self.assertFalse(any("海桐" in p for p in x.runner.prompts))
        x.release()
        self.assertEqual(x.store.projects(), [])
        spec = json.loads(x.download_agent("agentJson"))
        self.assertEqual(spec["wiki"], self.lock)
        self.assertNotIn("海桐", str(spec))
        self.assertNotIn("H站", str(spec))
        with ZipFile(BytesIO(x.download_agent("agentZip"))) as archive:
            self.assertEqual(json.loads(archive.read("agent.json")), spec)
            self.assertIn("kowiki/agent/wiki.py", archive.namelist())
            self.assertIn("wiki_reader", archive.read("README.md").decode())
            for path in archive.namelist():
                self.assertNotIn(demo.APPENDIX.encode(), archive.read(path))
                self.assertNotIn(demo.RULE.encode(), archive.read(path))
        links = service.get(x.store, {"op": "wikiReferences", "id": spec["id"], "version": spec["version"]},
                            self.actor, False)
        self.assertEqual(links["needs"][0]["sources"], [{"page": x.manual, "location": "line:1"}])
        self.assertNotIn("海桐", str(links))
        self.assertNotIn("H站", str(links))
        start = len(x.runner.prompts)
        pid = x.project()
        actor = x.store.session_actor(x.user_session)
        def view(person=actor):
            return workspace.state(x.store, x.store.get(pid), person)
        def modify(kind, **kw):
            return workspace.modify(x.store, pid, {"kind": kind, "rev": x.store.get(pid)["rev"], **kw}, actor)
        first = view()
        self.assertEqual(len(x.store.projects()), 1)
        self.assertIn("waiting", first["agentReview"]["pending"])
        self.assertNotIn("海桐", x.runner.prompts[start])
        self.assertTrue(any("海桐" in p for p in x.runner.prompts[start:]))
        lookups = first["wikiTrace"]["queries"]
        self.assertEqual([q["query"] for q in lookups], ["客户许可", "沿海"])
        self.assertEqual([q["hits"][0]["building"] for q in lookups], [True, False])
        self.assertEqual(lookups[1]["hits"][0]["used"][0]["id"], "waiting")
        self.assertNotIn("海桐", str(x.store.get(pid)))
        # Run exactly the released definition via its standalone interface.
        portable = Run(spec, [("勘测.csv", demo.INPUT.encode())], "A站", pin=spec["digest"], wiki_reader=self.lookup(actor))
        detached = portable.drive(lambda prompt: x.runner(prompt, timeout=180))
        self.assertEqual(detached["project"]["records"], x.store.get(pid)["records"])
        self.assertEqual(detached["project"]["pages"], x.store.get(pid)["pages"])
        self.assertEqual(detached["review"]["active"], first["agentReview"]["active"])
        with self.assertRaisesRegex(ValueError, "待核"):
            modify("finalize", checked=True)
        proof = {"model": True, "text": "按本次补证修改工作稿", "authorizedFacts": True,
                 "supplements": [{"name": "补证.txt", "data": demo.encoded(demo.PROOF)}]}
        with self.assertRaisesRegex(ValueError, "授权"):
            modify("chat", **{**proof, "authorizedFacts": False})
        with patch.object(dsh, "run", side_effect=ValueError("不可用")):
            with self.assertRaises(ValueError):
                modify("chat", **proof)
        self.assertEqual(view()["rev"], 1)
        candidate = modify("chat", **proof)
        self.assertEqual(candidate["docs"], first["docs"])
        turn = candidate["messages"][-1]["id"]
        self.permission("team", "off")
        with self.assertRaises(Forbidden):
            modify("accept", turn=turn, replace=True)
        self.assertEqual(view()["rev"], 2)
        self.assertNotIn("海桐", str(view()))
        self.permission("off", "team")
        changed = modify("accept", turn=turn, replace=True)
        self.assertEqual(changed["projectDelivery"]["supplements"][0]["refs"], ["in2@1"])
        row = x.store.get(pid)["records"]
        self.assertEqual(row["increment"]["value"], 2)
        self.assertEqual(row["increment"]["parents"], ["need", "usable"])
        self.assertIn("proof", row["usable"]["parents"])
        self.assertEqual(row["proof"]["evidence"][0]["location"], "line:1")
        self.assertEqual(len(row["usable"]["wikiRefs"]), 2)
        self.assertEqual(x.store.get(pid, 1)["agentReview"]["pending"], ["waiting"])
        path = x.store.root / "wiki-editions" / self.lock["digest"] / "wiki" / (x.manual + ".md")
        original_page = path.read_bytes()
        path.write_text("已替换原文")
        with self.assertRaisesRegex(ValueError, "知识页"):
            modify("finalize", checked=True)
        self.assertIsNone(view()["projectDelivery"]["final"])
        path.write_bytes(original_page)
        done = modify("finalize", checked=True)
        self.assertEqual(done["projectDelivery"]["final"]["rev"], 3)
        def export():
            return workspace.download(x.store, x.store.get(pid), actor, {"what": "finalPptx"})[1]
        raw = export()
        deck = Presentation(BytesIO(raw))
        self.assertIn("利旧 4 根，新增 2 根", " ".join(s.text for s in deck.slides[0].shapes if s.has_text_frame))
        self.assertEqual(len(deck.slides), 4)
        self.assertIn(demo.PROOF, " ".join(s.text for s in deck.slides[2].shapes if s.has_text_frame))
        table = next(s.table for s in deck.slides[3].shapes if s.has_table)
        self.assertEqual([c.text for c in table.rows[1].cells], ["A站", "4 根", "2 根"])
        with x.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM agent_feedback").fetchone()[0], 0)
        with self.assertRaises(ValueError):
            modify("agentFeedback", share=False, cause="method", why="请核查")
        modify("agentFeedback", share=True, cause="method", why="请保留环境检查")
        with x.store.connection() as db:
            entries = db.execute("SELECT * FROM agent_feedback").fetchall()
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["message"], "请保留环境检查")
            self.assertNotIn("无需留备", str(dict(entries[0])))
        self.next_version()
        reopened = view()
        self.assertEqual(reopened["selection"]["version"], "1.0.0")
        self.assertEqual(reopened["selection"]["wiki"], self.lock)
        self.assertEqual(reopened["wikiTrace"]["latest"], 2)
        self.assertFalse(reopened["wikiTrace"]["mustReview"])
        self.assertEqual(export(), raw)
        project_only = sdk.Actor("协作人", "user", (pid,))
        readonly = view(project_only)
        self.assertNotIn("海桐", str(readonly))
        self.assertTrue(readonly["wikiTrace"]["gap"])
        self.assertFalse(readonly["canRepeatRelease"])
        with self.assertRaises(Forbidden):
            x.post({"op": "use", "id": x.meta["id"], "version": "1.0.0"}, project_only)
        self.permission("team", "developers")
        self.assertNotIn("海桐", str(view()))
        with self.assertRaises(ValueError):
            modify("chat", **proof)
        restricted = x.store.get(x.project())
        self.assertTrue(restricted["agentRun"]["incomplete"])
        self.assertNotIn("海桐", str(restricted))
        self.assertEqual(restricted["agentRun"]["steps"][2]["wiki"]["status"], "unavailable")
        self.assertEqual(x.load()["rev"], x.meta["rev"])

        self.permission("developers", "team")
        restored = modify("restore", revision=1)
        self.assertEqual(restored["projectDelivery"]["supplements"], [])
        self.assertIn("waiting", restored["agentReview"]["pending"])
        self.assertNotIn("in2@1", restored["docs"])
        self.assertFalse(restored["projectDelivery"]["current"])
        self.assertEqual(export(), raw)
        self.assertEqual(view()["projectDelivery"]["final"]["rev"], 3)
        second = modify("chat", **proof)
        verified = modify("accept", turn=second["messages"][-1]["id"], replace=True)
        self.assertIn("in2@1", verified["docs"])
        self.assertEqual(export(), raw)

    def test_supplement_does_not_carry_to_another_project_or_fix_a_quantity(self):
        x = self.x
        x.build()
        x.release()
        original = x.project()
        inputs = demo.INPUT.replace("A站,6,4", "B站,10,7")

        def revise(text):
            pid = x.project(inputs)
            who = x.store.session_actor(x.user_session)
            post = {"kind": "chat", "rev": 1, "text": "按补证改稿", "model": True, "authorizedFacts": True,
                    "supplements": [{"name": "检测证明.txt", "data": demo.encoded(text)}]}
            proposal = workspace.modify(x.store, pid, post, who)
            workspace.modify(x.store, pid, {"kind": "accept", "rev": 2, "replace": True,
                                           "turn": proposal["messages"][-1]["id"]}, who)
            return x.store.get(pid)

        adopted = revise(demo.PROOF.replace("A站现有4根", "B站现有7根"))
        self.assertEqual(adopted["records"]["increment"]["value"], 3)
        self.assertEqual(adopted["records"]["usable"]["value"], "7")
        missing = revise("B站现有7根全部通过防腐检测。")
        self.assertIn("usable", missing["agentReview"]["pending"])
        self.assertNotIn("increment", missing["records"])
        self.assertTrue(missing["agentRun"]["incomplete"])
        self.assertEqual(x.store.get(original)["rev"], 1)
        self.assertNotIn("in2@1", x.store.get(original)["docs"])

    def test_upgrade_only_with_same_edition_and_current_access(self):
        x = self.x
        x.build()
        x.release()
        pid = x.project()
        actor = x.store.session_actor(x.user_session)
        x.seal_fixture("1.1.0")
        body = dict(mode="preview", version="1.1.0", rev=1)

        def upgrade():
            return commands.project(x.store, actor, pid, "upgrade", body, write=True, reauthorize=lambda: actor)

        edition = versions.repo.edition
        def other(*args):
            return {**edition(*args), "wiki": {**self.lock, "version": 2, "digest": "1"*64}}
        with patch.object(versions.repo, "edition", other), self.assertRaisesRegex(ValueError, "沿用原知识版本"):
            upgrade()
        body.update(mode="create", checked=True, proof=upgrade()["proof"])
        self.permission("team", "developers")
        with self.assertRaises(Forbidden):
            upgrade()
        self.assertEqual(len(x.store.projects()), 1)
        self.permission("developers", "team")
        created = x.store.get(upgrade()["project"])
        self.assertEqual(created["selection"]["wiki"], self.lock)
        self.assertEqual(created["selection"]["version"], "1.1.0")
        self.assertEqual(x.store.get(pid)["selection"]["version"], "1.0.0")
        self.assertEqual(x.store.get(pid)["rev"], 1)
        self.next_version(mandatory=True)
        viewer = x.store.session_actor(x.user_session)
        state = workspace.state(x.store, x.store.get(pid), viewer)
        self.assertTrue(state["wikiTrace"]["mustReview"])
        self.assertFalse(state["canRepeatRelease"])
        self.assertIn("海桐", str(state["wikiTrace"]))
        with self.assertRaisesRegex(ValueError, "复核"):
            x.project()
        self.assertEqual(len(x.store.projects()), 2)

    def test_mandatory_update_marks_previous_editions_for_review(self):
        reader = self.lookup(self.actor)
        v2 = self.next_version(mandatory=True)
        with self.assertRaisesRegex(ValueError, "复核"):
            reader(self.lock, "沿海")
        with self.x.store.connection() as db:
            with self.assertRaisesRegex(ValueError, "复核"):
                knowledge.usable(db, self.lock)
            knowledge.usable(db, v2)
            self.assertTrue(knowledge.changes(db, self.lock)["mustReview"])

    def test_partial_matches_are_leads_only_and_strict_search_is_unchanged(self):
        from kowiki.agent.wiki import Lookup

        reader = self.lookup(self.actor)
        lookup = Lookup(self.lock, reader)

        def search(query):
            return lookup.query({"query": query, "purpose": "按现场条件核实附加要求"})

        self.assertEqual(reader(self.lock, "沿海 检测 电源线")["hits"], [])
        result = search("沿海 检测 电源线")
        self.assertEqual(result["status"], "candidates")
        lead = result["hits"][0]
        self.assertEqual((lead["page"], lead["matched"], lead["missing"]),
                         (self.x.appendix, ["沿海", "检测"], ["电源线"]))
        self.assertEqual(lookup.reveal(lookup.log[0]), result)
        self.assertNotIn("海桐", str(lookup.log))
        split = search("客户许可 沿海 检测")
        self.assertEqual([h["page"] for h in split["hits"]], [self.x.appendix, self.x.manual])
        self.assertEqual(search("沿海 防雷接地")["hits"][0]["missing"], ["防雷接地"])
        with self.assertRaisesRegex(ValueError, "拆查"):
            lookup.cite([lead["ref"]])
        exact = search("沿海 检测")
        self.assertEqual(exact["status"], "found")
        self.assertEqual(lookup.cite([exact["hits"][0]["ref"]])[0]["page"], self.x.appendix)
        self.permission("team", "developers")
        self.assertNotIn("海桐", str(lookup.reveal(lookup.log[0])))
        self.assertEqual(search("沿海 防雷接地")["status"], "unavailable")
        self.assertEqual([h["page"] for h in search("沿海 客户许可")["hits"]], [self.x.manual])
        self.assertEqual(search("沿海 a b c d e f g h")["hits"], [])

    def test_withdrawal_is_scoped_audited_and_does_not_rewrite_editions(self):
        x = self.x
        k2 = self.next_version(mandatory=True)

        def update(previous, text, required):
            draft = x.post({"op": "wikiPreview", "team": demo.TEAM, "authorized": True,
                            "base": previous["digest"], "keep": [x.manual], "reviewPrevious": required,
                            "sources": [demo.source("变更.txt", text)]})
            return x.post({"op": "wikiPublish", "token": draft["token"], "checked": True})

        def snapshot():
            with x.store.connection() as db:
                return [tuple(r) for r in db.execute("SELECT * FROM wiki_editions ORDER BY version")]

        k3 = update(k2, "修订术语", False)
        self.assertTrue(self.open(self.actor)["mustReview"])
        k4 = update(k3, "修订范围", True)
        before = snapshot()
        request = {"op": "wikiWithdrawReview", "team": demo.TEAM, "digest": k2["digest"], "checked": True,
                   "reason": "核实为勾选错误，原要求仍适用"}
        for other in (self.actor, sdk.Actor("外部", "developer", ("team-other",))):
            with self.assertRaises(Forbidden):
                x.post(request, other)
        with self.assertRaises(Forbidden):
            service.write(x.store, request, x.expert, True, lambda: x.expert)
        with self.assertRaises(Forbidden):
            service.write(x.store, request, x.expert, False, lambda: self.actor)
        for changes in ({"digest": k3["digest"]}, {"checked": False}, {"reason": " "}, {"reason": "字"*501}):
            with self.assertRaises(ValueError):
                x.post({**request, **changes})
        x.post(request)
        with self.assertRaisesRegex(ValueError, "已撤销"):
            x.post(request)
        self.assertTrue(self.open(self.actor)["mustReview"])
        self.assertTrue(self.open(self.actor, digest=k2["digest"])["mustReview"])
        with self.assertRaisesRegex(ValueError, "复核"):
            self.lookup(self.actor)(self.lock, "沿海")
        x.post({**request, "digest": k4["digest"], "reason": "重新核对后确定可继续沿用"})
        self.assertEqual(before, snapshot())
        status = self.open(x.expert, digest=k2["digest"])
        self.assertFalse(status["reviewPrevious"])
        self.assertEqual(status["withdrawal"]["actor"], x.expert.name)
        self.assertEqual(status["withdrawal"]["reason"], request["reason"])
        self.assertTrue(status["withdrawal"]["time"])
        self.assertNotIn("withdrawal", self.open(self.actor, digest=k2["digest"]))
        self.assertFalse(self.open(self.actor)["mustReview"])
        self.assertEqual(self.open(self.actor)["latest"], 4)
        self.assertEqual(self.lookup(self.actor)(self.lock, "沿海")["hits"][0]["quote"], demo.APPENDIX)
