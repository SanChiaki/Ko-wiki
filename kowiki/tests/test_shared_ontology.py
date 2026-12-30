"""One published ontology, several Agents, all through the real workspace and builder."""

from __future__ import annotations

import json
import sys
import unittest
from io import StringIO
from unittest.mock import patch

from kowiki import sdk
from kowiki.agent.authoring import __main__ as authoring, evolution, ontology_share as share
from kowiki.builder import bridge, definitions, recheck, repository, runs, service
from kowiki.sources import fingerprint
from kowiki.tests import shared_ontology_fixture as fixture
from kowiki.tests.studio_accounts import account
from kowiki.workspace import center
from kowiki.workspace.agent_host import _package_for
from kowiki.workspace.store import Conflict, Forbidden, encode

TEAM = fixture.TEAM


class Case(unittest.TestCase):
    """Drive the sandbox without inheriting its own tests."""

    def setUp(self):
        self.x = fixture.Pair()
        self.addCleanup(self.x.doCleanups)
        self.x.setUp()

    def __getattr__(self, name):
        if "x" not in vars(self):
            raise AttributeError(name)
        return getattr(self.x, name)

    def waiting(self, actor=None):
        """What the first page lists about shared ontologies, by the name on its card."""
        return {row["name"]: [(i["title"], i["act"], i["arg"], i.get("owner")) for i in row["now"]
                              if row.get("book") or "共用本体" in i["title"]]
                for row in self.get("inbox", actor)["drafts"]}


class SharedOntology(Case):
    def sealed(self, meta, version="1.0.0"):
        """Everything an old release is signed by."""
        with self.store.connection() as db:
            payload = repository.edition(db, self.expert, False, meta["id"], version)
        return fingerprint(payload), _package_for(self.store, payload)["digest"], payload["ontologyLock"]

    def project(self, meta, version="1.0.0"):
        with self.acting(meta):
            pid = self.use(version)
        project = self.store.get(pid)
        self.assertFalse(project["agentRun"]["incomplete"])
        return pid, fingerprint(project)

    def test_two_agents_hold_one_version_and_move_separately(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        second = self.second(ref)
        old = {}
        for name, meta in (("first", self.first), ("second", second)):
            self.release(meta)
            old[name] = self.sealed(meta), self.project(meta)
        locks = [old[name][0][2] for name in old]
        self.assertEqual(locks[0]["shared"], locks[1]["shared"])
        self.assertEqual([lock["modules"]["business"]["version"] for lock in locks], ["1.0.0", "1.0.0"])
        self.assertNotEqual(*(lock["modules"]["business"]["hash"] for lock in locks))
        # The second Agent's own object and field never reach the first one.
        self.assertNotIn("object-business.notice", self.draft(self.first)["items"])
        self.assertIn("object-business.notice", self.draft(second)["items"])

        request = self.post(self.asking(second, "通知需要联系方式", "business.loan.phone"), self.other)
        self.assertEqual([r["title"] for r in request["changes"]], ["租约 · 联系方式"])
        self.assertEqual(self.newer(ref["book"], requests=[request["id"]])["version"], "1.1")
        self.assertEqual(self.newer(ref["book"], edits=[
            {"op": "set", "id": "property:loan.qty", "body": {"unit": "个"}}])["version"], "2.0")
        for name, meta in (("first", self.first), ("second", second)):
            self.assertEqual(self.sealed(meta), old[name][0])
            pid, digest = old[name][1]
            self.assertEqual(fingerprint(self.store.get(pid)), digest)
            self.project(meta)
            self.assertEqual(self.get("detail", id=meta["id"])["ontologyUpdate"], "2.0")
            self.assertEqual(self.waiting()[self.draft(meta)["name"]],
                             [("共用本体“租借记录”已有 2.0，另开新版后可以换用", "step", 5, None)])

        with self.acting(self.first):
            self.edit("fork", version="1.1.0")
            plan = self.move(ref, "2.0")
        self.assertEqual([(c["op"], c["title"]) for c in plan["changes"]],
                         [("modify", "租约 · 数量"), ("add", "租约 · 联系方式")])
        self.assertEqual(plan["plan"]["recheck"], ["business.chase"])
        self.release(self.first)
        lock = self.sealed(self.first, "1.1.0")[2]
        self.assertEqual((lock["shared"]["version"], lock["modules"]["business"]["version"]), ("2.0", "1.0.1"))
        self.project(self.first, "1.1.0")
        # Its own field was accepted unchanged, so this Agent moves without any change of definition.
        with self.acting(second):
            self.edit("fork", version="1.1.0")
            before = self.load()
            plan = self.move(ref, "1.1")
            self.assertEqual(plan["plan"]["changes"], [])
            self.assertFalse(self.load().get("evolutionHead"))
            # The person who confirms it still sees that the version moved.
            self.assertEqual([(c["title"], c["fields"][0]["before"], c["fields"][0]["after"])
                              for c in recheck.changes(before, self.load())],
                             [("共用本体版本", "租借记录 1.0", "租借记录 1.1")])
        self.release(second)
        self.assertEqual(self.sealed(second, "1.1.0")[2]["modules"], old["second"][0][2]["modules"])
        self.assertEqual({(a["name"], a["version"], a["ontology"]) for a in
                          self.get("ontologyOpen", team=TEAM, book=ref["book"])["agents"]},
                         {("归还复核", "1.0.0", "1.0"), ("归还复核", "1.1.0", "2.0"),
                          ("催还通知", "1.0.0", "1.0"), ("催还通知", "1.1.0", "1.1")})
        for name, meta in (("first", self.first), ("second", second)):
            self.assertEqual(self.sealed(meta), old[name][0])

    def test_a_shared_definition_is_changed_by_suggestion_only(self):
        ref = self.extract(objects=["loan"])
        with self.acting(self.first):
            self.move(ref, "1.0")
            before = self.load()
            loan = before["items"]["object-business.loan"]
            props = loan["properties"]
            for edit in ({"title": "借据"}, {"properties": [{**props[0], "label": "件数"}, *props[1:]]}):
                with self.assertRaisesRegex(ValueError, "修改建议"):
                    self.edit("change", **{"key": loan["id"], "title": loan["title"], "body": loan["body"],
                                           "identity": loan["identity"], "properties": props, "why": "换个叫法", **edit})
            self.assertEqual(self.load(), before)
            self.edit("change", key=loan["id"], title=loan["title"], body=loan["body"], identity=loan["identity"],
                      properties=[*props, {"label": "备注", "type": "string"}], why="本 Agent 需要")
            self.audit("review", key=next(iter(self.load()["changes"])), outcome="merge", why="已核对")
            self.assertEqual([r["title"] for r in self.get("ontologyExtensions", id=self.meta["id"])["extensions"]],
                             ["租约 · 备注", "核对单", "核对单 关联 租约"])
            with self.assertRaisesRegex(ValueError, "已在共用本体中"):
                self.edit("change", kind="object", title="租约", body="另建一个", identity="号", properties=[], why="重名")

    def test_moving_needs_the_reviewed_plan_and_repeats_confirmation(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
            self.approve_definition()
            self.newer(ref["book"], edits=[{"op": "set", "id": "property:loan.qty", "body": {"unit": "个"}}])
            self.meta["rev"] = self.load()["rev"]
            plan = self.get("ontologyPlan", id=self.meta["id"], book=ref["book"], version="2.0")["plan"]
            body = {"book": ref["book"], "version": "2.0", "why": "换版"}
            for wrong, message in (({"plan": plan["digest"]}, "先核对"), ({"plan": "x", "checked": True}, "重新核对变化")):
                with self.assertRaisesRegex(ValueError, message):
                    self.edit("bindOntology", **body, **wrong)
            self.assertEqual(self.load()["ontologyRef"]["version"], "1.0")
            self.edit("bindOntology", **body, plan=plan["digest"], checked=True)
            s = self.load()
            self.assertNotIn("ack", s)
            self.assertEqual({c["ontology"]["version"] for c in s["changes"].values()}, {"2.0"})
            self.assertEqual(s["growth"]["source"], bridge.source_key(s))
            self.approve_definition()
            with self.assertRaisesRegex(ValueError, "已引用这个版本"):
                self.get("ontologyPlan", id=self.meta["id"], book=ref["book"], version="2.0")

    def test_a_first_reference_asks_before_it_changes_a_measure(self):
        """The Agent counts pieces, the published version weighs tons. Nothing may turn one into the other unasked."""
        ref = self.extract()
        self.newer(ref["book"], edits=[{"op": "set", "id": "property:loan.qty", "body": {"unit": "吨"}}])
        with self.acting(self.first):
            before = self.load()
            ask = {"id": self.meta["id"], "book": ref["book"], "version": "2.0"}
            plan = self.get("ontologyPlan", **ask)["plan"]
            self.assertEqual([(r["title"], r["fields"], r["before"]["unit"], r["after"]["unit"]) for r in plan["conflicts"]],
                             [("租约 · 数量", ["unit"], "件", "吨")])
            bind = {"book": ref["book"], "version": "2.0", "why": "首次引用", "checked": True}
            with self.assertRaisesRegex(ValueError, "不会自动改写"):
                self.edit("bindOntology", **bind)
            self.assertEqual(self.load(), before)
            accept = ["property:loan.qty"]
            plan = self.get("ontologyPlan", **ask, accept=",".join(accept))["plan"]
            self.assertEqual(([r["id"] for r in plan["replaced"]], plan["recheck"]), (accept, ["business.chase"]))
            with self.assertRaisesRegex(ValueError, "不会自动改写"):
                self.edit("bindOntology", **bind, plan=plan["digest"])
            self.edit("bindOntology", **bind, plan=plan["digest"], accept=accept)
            props = {p["key"]: p for p in self.load()["items"]["object-business.loan"]["properties"]}
            self.assertEqual(props["qty"]["unit"], "吨")

    def test_a_withdrawn_field_in_use_names_the_judgement_that_reads_it(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
            self.newer(ref["book"], edits=[{"op": "delete", "id": "property:loan.qty"}])
            self.meta["rev"] = self.load()["rev"]
            plan = self.move(ref, "2.0")
            self.assertEqual([n["title"] for n in plan["plan"]["notes"] if n["op"] == "keep"], ["租约 · 数量"])
            self.assertEqual((plan["plan"]["affected"]["after"], plan["plan"]["recheck"]), (["business.chase"],) * 2)
            self.assertEqual(plan["names"]["business.chase"], "是否追查")
            self.assertIn("qty", [p["key"] for p in self.load()["items"]["object-business.loan"]["properties"]])

    def test_learning_starts_from_the_shared_version_and_only_then(self):
        self.second(name="从零学习")
        self.assertNotIn("sharedOntology", next(p for p in self.runner.prompts if "你已试做" in p))
        ref = self.extract(objects=["loan"])
        second = self.second(ref)
        prompt = next(p for p in reversed(self.runner.prompts) if "你已试做" in p)
        self.assertIn('"sharedOntology"', prompt)
        s = self.draft(second)
        self.assertEqual(s["ontologySeed"], s["ontologyRef"])
        self.assertEqual({k for k, v in s["items"].items() if v["kind"] == "object"},
                         {"object-business.loan", "object-business.notice"})
        with self.acting(second):
            self.edit("resetGrowth", why="换一份本体再学")
            self.edit("bindOntology", clear=True)
            self.assertNotIn("ontologySeed", self.load())
            with self.assertRaisesRegex(ValueError, "没有引用本体"):
                self.edit("bindOntology", clear=True)

    def test_a_new_agent_names_its_ontology_at_once(self):
        ref = self.extract()
        body = {"op": "create", "mode": "grow", "name": "催还通知", "team": TEAM}
        for wrong in ({"book": ref["book"], "version": "9.0"}, {"book": "ontology-none", "version": "1.0"}):
            with self.assertRaises(ValueError):
                self.post({**body, "ontology": wrong})
        self.assertEqual(len(self.get("list")["agents"]), 1)
        s = self.draft(self.post({**body, "ontology": {"book": ref["book"], "version": "1.0"}}))
        self.assertEqual(s["ontologyRef"], s["ontologySeed"])
        self.assertEqual((s["ontologyRef"]["version"], s["items"]), ("1.0", {}))

    def test_a_learning_proposal_on_a_shared_definition_goes_to_the_maintainer(self):
        ref = self.extract(objects=["loan"])
        with self.acting(self.first):
            self.move(ref, "1.0")
        with self.store.connection(write=True) as db:
            s = repository.load(db, self.first["id"], self.expert, False)
            quote = {"kind": "reference", "ref": "合成", "location": "1", "quote": "按箱登记", "sha": "0" * 64}
            why = {"why": "台账按箱登记", "test": "核对单位", "evidence": [1]}
            named = {"op": "modify", "kind": "property", "from": ["business.loan.qty"],
                     "to": [{"id": "business.loan.qty", "label": "箱数"}], **why}
            own = {"op": "modify", "kind": "object", "from": ["business.memo"], "to": [{"id": "business.memo", "label": "复核单"}], **why}
            packets = [evolution.propose(s["items"], [edit], [quote]) for edit in (named, own)]
            s["evolutionState"] = {"proposals": {p["id"]: p for p in packets}}
            repository.save(db, s, self.expert, "合成提案")
        shared, private = (self.get("evolution", id=self.first["id"], key=p["id"]) for p in packets)
        self.assertIn("“租约 · 数量”已改变", shared["preview"]["blocked"])
        self.assertTrue(shared["preview"]["shared"])
        self.assertFalse(shared["canReplay"] or shared["canMerge"])
        self.assertNotIn("blocked", private["preview"])
        ask = self.asking(self.first, "学习资料的口径不同")
        with self.assertRaisesRegex(ValueError, "没有涉及共用定义"):
            self.post({**ask, "evolution": packets[1]["id"]})
        done = self.post({**ask, "evolution": packets[0]["id"]})
        self.assertEqual([(c["op"], c["id"], c["fields"], c["after"]["label"]) for c in done["changes"]],
                         [("modify", "property:loan.qty", ["label"], "箱数")])
        self.assertEqual(self.newer(ref["book"], requests=[done["id"]])["version"], "2.0")

    def test_a_renamed_relation_reaches_the_maintainer_as_a_rename(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        with self.store.connection(write=True) as db:
            s = repository.load(db, self.first["id"], self.expert, False)
            link = next(k for k, c in s["items"].items() if c["kind"] == "relation" and c["title"] == "关联")
            quote = {"kind": "reference", "ref": "合成", "location": "1", "quote": "核对单复核租约", "sha": "0" * 64}
            packet = evolution.propose(s["items"], [{"op": "modify", "kind": "relation", "from": [link], "to": [
                {"id": link, "label": "复核"}], "why": "用词", "test": "核对", "evidence": [1]}], [quote])
            s["evolutionState"] = {"proposals": {packet["id"]: packet}}
            repository.save(db, s, self.expert, "合成提案")
        done = self.post({**self.asking(self.first, "用词不准"), "evolution": packet["id"]})
        self.assertEqual(done["kept"], [])
        request = self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"][0]
        self.assertEqual([(r["op"], r["before"]["label"], r["after"]["label"]) for r in request["changes"]],
                         [("modify", "关联", "复核")])
        self.assertNotIn("stale", request)
        self.newer(ref["book"], requests=[done["id"]])
        self.assertEqual([r["label"] for r in self.get("ontologyOpen", team=TEAM, book=ref["book"])["content"]["relations"]],
                         ["复核"])
        with self.acting(self.first):
            self.move(ref, "2.0")
            self.assertEqual([c["title"] for c in self.load()["items"].values() if c["kind"] == "relation"
                              and {c["start"], c["target"]} == {"business.memo", "business.loan"}], ["复核"])

    def test_letting_go_keeps_the_definitions_as_the_agents_own(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
            items = self.load()["items"]
            self.edit("bindOntology", clear=True)
            self.assertEqual(self.load()["items"], items)
            loan = items["object-business.loan"]
            self.edit("change", key=loan["id"], title="借据", body=loan["body"], identity=loan["identity"],
                      properties=loan["properties"], why="不再共用")

    def test_trial_answers_never_become_a_formal_ontology(self):
        self.first["rev"] = self.draft(self.first)["rev"]
        with self.store.connection(write=True) as db:
            s = repository.load(db, self.first["id"], self.expert, False)
            s["simulationOnly"] = True
            repository.save(db, s, self.expert, "合成标记")
        with self.assertRaisesRegex(ValueError, "只能用于演练"):
            self.extract()

    def test_release_copies_carry_the_agents_own_modules(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        self.release(self.first)
        pid, digest = self.project(self.first)
        other = sdk.Store(self.root / "review")
        other.copy_release(self.store, pid, 1)
        with other.connection() as db:
            lock = self.sealed(self.first)[2]
            scope = {"id": self.first["id"], "team": TEAM, "lab": False}
            self.assertEqual(list(center.resolve(db, scope, lock)), ["business"])
            with self.assertRaisesRegex(ValueError, "另一个 Agent"):
                center.resolve(db, {**scope, "id": "agent-other"}, lock)


class Headless(Case):
    """The same reference from the command line. There is no workspace and no account."""

    def call(self, folder, *args, text=""):
        argv = ["agent.authoring", "--dir", str(self.root / folder), *map(str, args)]
        with patch.object(sys, "argv", argv), patch.object(sys, "stdin", StringIO(text)):
            return authoring.main()

    def study(self, folder, *extra):
        files = {"in.csv": fixture.history.fixture.TABLE, "out.txt": fixture.history.fixture.HISTORY}
        for name, text in files.items():
            (self.root / name).write_text(text, encoding="utf-8")
        self.call(folder, "init", "--goal", folder, "--input", self.root / "in.csv", "--history", self.root / "out.txt", *extra)
        for decision, field in self.call(folder, "learn", "--allow-dsh")["waiting"]:
            self.call(folder, "answer", "--decision", decision, "--field", field, "--by", "演练人", "--simulated", text="合成演练")
        self.assertIsNone(self.call(folder, "learn", "--allow-dsh")["next"])

    def test_a_file_carries_the_ontology_from_one_study_to_the_next(self):
        self.study("first")
        out = self.root / "shared.json"
        self.assertEqual(self.call("first", "share", "--object", "loan", "--out", out)["objects"], 1)
        with self.assertRaisesRegex(ValueError, "不能覆盖"):
            self.call("first", "share", "--out", out)
        self.runner.second = True
        self.study("second", "--ontology", out)
        self.assertIn('"sharedOntology"', next(p for p in reversed(self.runner.prompts) if "你已试做" in p))
        data = json.loads(out.read_text("utf-8"))
        self.assertEqual(self.call("second", "share", "--against", out)["changes"], [])
        newer = self.root / "newer.json"
        newer.write_text(encode(share.amend(data, [{"op": "set", "id": "property:loan.qty", "body": {"unit": "个"}}])), "utf-8")
        self.assertEqual(self.call("second", "share", "--against", newer)["recheck"], ["business.remind"])
        with self.assertRaisesRegex(ValueError, "不能混用"):
            self.call("third", "init", "--materials", self.root / "in.csv", "--ontology", out)


class VersionLines(Case):
    def unmark(self):
        """The shape of a draft made before this capability."""
        with self.store.connection(write=True) as db:
            s = repository.load(db, self.meta["id"], self.expert, False)
            s.pop("ownLine")
            repository.save(db, s, self.expert, "旧草稿")
        self.meta["rev"] = s["rev"]

    def lock(self):
        s = self.load()
        return definitions.assemble(self.store, s, s["id"], s["name"])["selection"]["ontology"]

    def test_an_old_draft_keeps_the_team_line_until_it_references_an_ontology(self):
        with self.acting(self.first):
            self.unmark()
            self.assertNotIn("agent", self.lock()["modules"]["business"])
            self.assertNotIn("ownLine", runs.snapshot(self.load()))
        second = self.second()
        with self.acting(second):
            self.unmark()
        first = self.release(self.first)["ontologyLock"]
        self.assertEqual(self.release(second)["ontologyLock"]["modules"]["business"]["version"], "1.0.1")
        with self.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM agent_modules").fetchone()[0], 0)
        ref = self.extract()
        with self.acting(second):
            self.edit("fork", version="1.1.0")
            self.move(ref, "1.0")
        lock = self.release(second)["ontologyLock"]["modules"]["business"]
        self.assertEqual((lock["version"], lock["agent"]), ("1.0.2", second["id"]))
        self.assertEqual(self.get("edition", id=self.first["id"], version="1.0.0")["ontologyLock"], first)


class Center(Case):
    def test_only_the_maintainer_publishes_and_exactly_what_was_previewed(self):
        ref = self.extract()
        opened = self.get("ontologyOpen", team=TEAM, book=ref["book"])
        self.assertTrue(opened["canEdit"])
        edit = {"book": ref["book"], "base": opened["digest"], "team": TEAM, "op": "ontologyPreview",
                "edits": [{"op": "set", "id": "property:loan.+1", "body": {"label": "备注", "type": "string"}}]}
        self.assertFalse(self.get("ontologyOpen", self.other, team=TEAM, book=ref["book"])["canEdit"])
        with self.assertRaisesRegex(Forbidden, "维护人"):
            self.post(edit, self.other)
        preview = self.post(edit)
        self.assertRegex(preview["changes"][0]["id"], r"^property:loan\.field-[0-9a-f]{10}$")
        for body, actor in (({"token": preview["token"], "checked": True}, self.other), ({"token": preview["token"]}, None),
                            ({"token": "x", "checked": True}, None)):
            with self.assertRaises(ValueError):
                self.post({"op": "ontologyPublish", **body}, actor)
        self.post({"op": "ontologyPublish", "token": preview["token"], "checked": True})
        with self.assertRaisesRegex(ValueError, "预览已更新"):
            self.post({"op": "ontologyPublish", "token": preview["token"], "checked": True})
        with self.assertRaisesRegex(ValueError, "已有新版"):
            self.post(edit)
        with self.assertRaisesRegex(ValueError, "同名本体"):
            self.extract()
        current = self.get("ontologyOpen", team=TEAM, book=ref["book"])
        self.assertEqual([v["version"] for v in current["versions"]], ["1.1", "1.0"])
        self.assertEqual([c["title"] for c in current["changes"]], ["租约 · 备注"])
        self.assertEqual(self.get("ontologyOpen", team=TEAM, book=ref["book"], version="1.0")["content"], opened["content"])

    def test_teams_roles_and_rehearsals_are_separate(self):
        ref = self.extract()
        outsider = sdk.Actor("异队开发者", "developer", ("team-other",))
        user = sdk.Actor("使用人", "user", (TEAM,))
        for actor in (outsider, user):
            with self.assertRaises(Forbidden):
                self.get("ontologyOpen", actor, team=TEAM, book=ref["book"])
        self.assertEqual(self.get("ontologyList", outsider)["ontologies"], [])
        self.assertEqual(service.get(self.store, {"op": "ontologyList"}, self.expert, True)["ontologies"], [])

    def test_a_request_is_answered_once_and_survives_other_edits(self):
        ref = self.extract(objects=["loan"])
        with self.acting(self.first):
            self.move(ref, "1.0")
        ask = self.asking(self.first, "其他 Agent 也要用")
        memo = self.asking(self.first, "其他 Agent 也要用", "business.memo")
        one = self.post(memo, self.other)
        two = self.post({**ask, "edits": [{"op": "set", "id": "property:loan.qty", "body": {"unit": "个"}}]}, self.other)
        with self.assertRaisesRegex(ValueError, "相同的修改建议"):
            self.post(memo, self.other)
        self.newer(ref["book"], edits=[{"op": "set", "id": "property:loan.qty", "body": {"unit": "台"}}])
        current = self.get("ontologyOpen", team=TEAM, book=ref["book"])
        self.assertEqual([r["status"] for r in current["requests"]], ["open", "open"])
        with self.assertRaisesRegex(ValueError, "另行修改"):
            self.newer(ref["book"], requests=[two["id"]])
        self.assertEqual(self.newer(ref["book"], requests=[one["id"]])["version"], "2.1")
        reply = {"op": "ontologyReturn", "team": TEAM, "book": ref["book"], "key": two["id"], "checked": True, "why": "单位已统一为台"}
        with self.assertRaises(Forbidden):
            self.post(reply, self.other)
        self.post(reply)
        with self.assertRaisesRegex(ValueError, "已处理"):
            self.post(reply)
        states = {r["id"]: (r["status"], r["answer"].get("version")) for r in
                  self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"]}
        self.assertEqual(states, {one["id"]: ("accepted", "2.1"), two["id"]: ("returned", None)})
        self.assertEqual(self.get("ontologyList")["ontologies"][0]["requests"], 0)

    def test_an_outdated_request_is_never_recorded_as_adopted(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        ask = self.asking(self.first, "需要留痕")
        grow = self.post({**ask, "edits": [{"op": "set", "id": "property:memo.+1", "body": {"label": "复核人", "type": "string"}}]})
        drop = self.post({**ask, "edits": [{"op": "delete", "id": "object:memo"}]})
        note = {"op": "set", "id": "property:loan.+1", "body": {"label": "备注", "type": "string"}}

        def stale():
            rows = self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"]
            return {r["id"] for r in rows if r["status"] == "open" and "stale" in r}

        with self.assertRaisesRegex(ValueError, "没有需要提交的变化"):
            self.post({**ask, "edits": [{"op": "set", "id": "object:loan", "body": {"label": "租约"}}]})
        self.assertEqual(stale(), set())
        # Two requests that contradict each other cannot enter one version either.
        for pair in ([grow["id"], drop["id"]], [drop["id"], grow["id"]]):
            with self.assertRaisesRegex(ValueError, "退回后按新版重提.*核对单"):
                self.newer(ref["book"], requests=pair)
        # An edit in the same version must not quietly undo a request that it claims to adopt.
        with self.assertRaisesRegex(ValueError, "没有进入新版.*复核人"):
            self.newer(ref["book"], requests=[grow["id"]], edits=[{"op": "delete", "id": "object:memo"}])
        self.newer(ref["book"], edits=[{"op": "set", "id": "property:memo.+1", "body": {"label": "归档号", "type": "string"}}])
        self.assertEqual(stale(), {drop["id"]})
        with self.assertRaisesRegex(ValueError, "退回后按新版重提"):
            self.newer(ref["book"], requests=[drop["id"]], edits=[note])
        self.newer(ref["book"], edits=[{"op": "delete", "id": "object:memo"}])
        self.assertIn(grow["id"], stale())
        with self.assertRaisesRegex(ValueError, "退回后按新版重提.*复核人"):
            self.newer(ref["book"], requests=[grow["id"]], edits=[note])
        opened = self.get("ontologyOpen", team=TEAM, book=ref["book"])
        self.assertEqual((opened["version"], {r["status"] for r in opened["requests"]}), ("2.0", {"open"}))

    def test_requests_on_an_object_that_was_redefined_are_returned(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        ask = self.asking(self.first, "核对单需要留痕")
        link = next(r["id"] for r in self.get("ontologyOpen", team=TEAM, book=ref["book"])["rows"] if r["kind"] == "relation")
        field = {"label": "复核人", "type": "string"}
        old = [self.post({**ask, "edits": [edit]})["id"] for edit in (
            {"op": "set", "id": "property:memo.+1", "body": field}, {"op": "set", "id": link, "body": {"label": "核对"}})]
        apart = self.post({**ask, "edits": [{"op": "set", "id": "property:loan.+1", "body": {**field, "label": "经手人"}}]})["id"]
        self.newer(ref["book"], edits=[{"op": "set", "id": "property:memo.+1", "body": {**field, "label": "归档号"}}])
        requests = {r["id"]: r for r in self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"]}
        self.assertFalse(any("stale" in r for r in requests.values()))
        self.newer(ref["book"], edits=[{"op": "set", "id": "object:memo", "body": {
            "label": "仓库", "identity": "库房编号", "description": "收货地址对应的仓库"}}])
        requests = {r["id"]: r for r in self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"]}
        for key in old:
            self.assertIn("“核对单”的名称、唯一标识、含义已修改", requests[key]["stale"])
            with self.assertRaisesRegex(ValueError, "退回后按新版重提"):
                self.newer(ref["book"], requests=[key, apart])
        self.assertNotIn("stale", requests[apart])
        self.assertEqual(self.newer(ref["book"], requests=[apart])["version"], "2.1")

    def test_a_suggestion_from_an_outdated_page_never_restores_old_words(self):
        """The page shows 1.0 in pieces. The Agent moves to 2.0 in tons before the page is submitted."""
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
            page = self.asking(self.first, "补充含义")
            self.newer(ref["book"], edits=[{"op": "set", "id": "property:loan.qty", "body": {"unit": "吨"}}])
            self.meta["rev"] = self.load()["rev"]
            self.move(ref, "2.0")
        row = {"label": "数量", "type": "number", "unit": "件", "description": "按台账登记"}
        with self.assertRaisesRegex(Conflict, "已换为 租借记录 2.0，请按新版核对"):
            self.post({**page, "edits": [{"op": "set", "id": "property:loan.qty", "body": row}]})
        with self.assertRaisesRegex(ValueError, "版本摘要"):
            self.post({k: v for k, v in page.items() if k != "base"})
        opened = self.get("ontologyOpen", team=TEAM, book=ref["book"])
        self.assertEqual(opened["requests"], [])
        # Sent again from the version in use, only the word that was typed changes.
        done = self.post({**self.asking(self.first, "补充含义"), "edits": [
            {"op": "set", "id": "property:loan.qty", "body": {"description": "按台账登记"}}]})
        self.assertEqual([(r["title"], r["fields"]) for r in done["changes"]], [("租约 · 数量", ["description"])])
        self.newer(ref["book"], requests=[done["id"]])
        field = self.get("ontologyOpen", team=TEAM, book=ref["book"])["content"]["objects"]["loan"]["properties"]["qty"]
        self.assertEqual((field["unit"], field["description"]), ("吨", "按台账登记"))
        with self.assertRaisesRegex(Conflict, "已有新版"):
            self.post({"op": "ontologyPreview", "team": TEAM, "book": ref["book"], "base": opened["digest"], "edits": [
                {"op": "delete", "id": "object:memo"}]})

    def test_a_chosen_definition_is_the_one_that_was_shown(self):
        """The shared version stays 1.0. Only the Agent's own object changes its meaning under the same id."""
        ref = self.extract(objects=["loan"])
        with self.acting(self.first):
            self.move(ref, "1.0")
        page = self.asking(self.first, "核对单是各 Agent 公用的复核记录", "business.memo")
        self.rewrite(self.first, "business.memo", title="仓库", identity="库房编号")
        self.assertEqual(self.draft(self.first)["ontologyRef"]["version"], "1.0")
        with self.assertRaisesRegex(Conflict, "重新勾选"):
            self.post(page)
        for items in (["business.memo"], [{"id": "business.memo"}]):
            with self.assertRaisesRegex(ValueError, "标识和内容摘要"):
                self.post({**page, "items": items})
        self.assertEqual(self.get("ontologyOpen", team=TEAM, book=ref["book"])["requests"], [])
        # A property of the chosen object is part of what was shown. An unrelated edit is not.
        page = self.asking(self.first, "仓库是公用的主数据", "business.memo")
        props = self.draft(self.first)["items"]["object-business.memo"]["properties"]
        self.rewrite(self.first, "business.memo", properties=[*props, {"label": "地址", "type": "string"}])
        with self.assertRaisesRegex(Conflict, "重新勾选"):
            self.post(page)
        page = self.asking(self.first, "仓库是公用的主数据", "business.memo")
        loan = self.draft(self.first)["items"]["object-business.loan"]["properties"]
        self.rewrite(self.first, "business.loan", properties=[*loan, {"label": "备注", "type": "string"}])
        self.assertEqual([r["title"] for r in self.post(page)["changes"]], ["仓库", "仓库 · 追查状态", "仓库 · 地址"])

    def test_the_maintainer_hands_over_and_a_lost_one_can_be_replaced(self):
        for name in ("建模人", "接手人", "第三人"):
            account(self.store, name, "developer", (TEAM,))
        ref = self.extract()
        heir, third = (sdk.Actor(n, "developer", (TEAM,)) for n in ("接手人", "第三人"))
        move = {"op": "ontologyOwner", "team": TEAM, "book": ref["book"], "checked": True, "why": "分工调整"}
        with self.assertRaisesRegex(ValueError, "仍在团队内"):
            self.post({**move, "owner": "第三人"}, third)
        with self.assertRaises(Forbidden):
            self.post({**move, "owner": "接手人"}, third)
        with self.assertRaisesRegex(ValueError, "另一位开发者"):
            self.post({**move, "owner": "不存在"})
        self.post({**move, "owner": "接手人"})
        with self.assertRaises(Forbidden):
            self.newer(ref["book"], edits=[{"op": "delete", "id": "object:memo"}])
        self.assertEqual(self.newer(ref["book"], actor=heir, edits=[{"op": "delete", "id": "object:memo"}])["version"], "2.0")
        with self.store.connection(write=True) as db:
            db.execute("UPDATE users SET projects=? WHERE name=?", (encode([]), "接手人"))
        self.assertTrue(self.get("ontologyOpen", third, team=TEAM, book=ref["book"])["canClaim"])
        self.post({**move, "owner": "第三人"}, third)
        self.assertTrue(self.get("ontologyOpen", third, team=TEAM, book=ref["book"])["canEdit"])

    def test_the_maintainer_and_each_agent_find_their_own_item_on_the_first_page(self):
        ref = self.extract()
        second = self.second(ref)
        self.assertNotIn(ref["name"], self.waiting())
        self.assertEqual(self.waiting()[fixture.SECOND], [])
        asked = [self.post(self.asking(second, why, key), self.other)["id"] for why, key in
                 [("通知需要联系方式", "business.loan.phone"), ("通知单也通用", "business.notice")]]
        item = ("2 条修改建议等待处理", "ontology", ref["book"])
        self.assertEqual(self.waiting()[ref["name"]], [(*item, None)])
        self.assertEqual(self.waiting(self.other)[ref["name"]], [(*item, self.expert.name)])
        self.newer(ref["book"], requests=asked[:1])
        self.assertEqual(self.waiting()[ref["name"]][0][0], "1 条修改建议等待处理")
        self.assertEqual(self.waiting()[fixture.SECOND], [("共用本体“租借记录”已有 1.1，请决定是否换用", "library", "ontology", None)])
        self.post({"op": "ontologyReturn", "team": TEAM, "book": ref["book"], "key": asked[1], "checked": True, "why": "先不共用"})
        for actor in (self.expert, self.other):
            self.assertNotIn(ref["name"], self.waiting(actor))
        with self.acting(second):
            self.move(ref, "1.1")
        self.assertEqual(self.waiting()[fixture.SECOND], [])

    def test_an_altered_edition_is_never_used(self):
        ref = self.extract()
        with self.acting(self.first):
            self.move(ref, "1.0")
        with self.store.connection(write=True) as db:
            row = db.execute("SELECT data FROM shared_ontologies").fetchone()
            data = json.loads(row["data"])
            data["content"]["objects"]["loan"]["label"] = "借据"
            db.execute("UPDATE shared_ontologies SET data=?", (encode(data),))
        s = self.draft(self.first)
        with self.assertRaisesRegex(ValueError, "登记摘要不符"):
            definitions.assemble(self.store, s, s["id"], s["name"])


if __name__ == "__main__":
    unittest.main()
