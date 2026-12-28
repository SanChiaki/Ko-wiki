"""Publish a synthetic table, opt in from a released Agent, then revoke it."""

import base64
import json
import unittest
from unittest.mock import patch

from kowiki.agent import dsh
from kowiki.agent.runtime import Run
from kowiki.builder import service as builder
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import agent_host, catalogs, commands, model, projects, reading, service
from kowiki.workspace.accounts import Actor, Forbidden

FIELD = "business.loan.qty"
MANUAL = "标识,租约,定额\na,R1,12\nb,R2,15\n"


def upload(name, text):
    return {"name": name, "data": base64.b64encode(text.encode()).decode()}


def request(x):
    return {
        "id": x.meta["id"], "version": "1.0.0", "table": upload("规格.csv", MANUAL), "authorized": True,
        "mapping": {"id": "quotas", "version": "1.0.0", "identity": "标识", "keys": ["租约"],
                    "edition": "R3", "fields": {FIELD: {"column": "定额", "unit": "件",
                                                       "basis": "单笔租约", "required": True}}},
    }


def task(prompt):
    data = json.loads(prompt.split(fixture.MARK, 1)[1])
    if data["job"]["mode"] == "chat" and not data["events"] and "改" not in data["job"]["question"]:
        return dict(tool="answer", message="定额见已引用的规格表", refs=["quota"])
    answer = base_task(prompt)
    if answer["tool"] == "record":
        answer["items"].extend([
            dict(id="product", catalog="match", refs=["ticket"]),
            dict(id="quota", catalog="read", refs=["product"], field=FIELD, targets=[]),
        ])
    if answer["tool"] == "draft":
        answer["pages"][0]["items"][0]["text"] += " · 定额 {{quota}} 件"
        answer["pages"][0]["items"][0]["refs"].append("quota")
    return answer


base_task = fixture.task


class WorkspaceCatalog(unittest.TestCase):
    def setUp(self):
        self.x = x = fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        from kowiki.tests import test_knowledge

        with patch.object(dsh, "run", test_knowledge.reply):
            x.edit("addKnowledge", **test_knowledge.material(MANUAL, name="规格.csv", edition="R3"))
        self.document = x.meta["document"]
        fixture.trial_and_validate(x)
        fixture.publish(x)
        self.user = x.store.session_actor(x.user_session)
        self.payload = request(x)
        self.edition = {"id": self.payload["id"], "version": self.payload["version"]}
        self.preview = x.post(dict(self.payload, op="catalogPreview"))

    def publish(self):
        return self.x.post(dict(self.payload, op="catalogPublish", checked=True, proof=self.preview["proof"]))

    def use(self):
        return self.x.post(dict(self.edition, op="use", scope="R1", name="目录演练",
                                inputs=[upload("归还.csv", fixture.history.fixture.TABLE)],
                                catalogDigest=self.preview["digest"]), self.user)["project"]

    def test_learned_source_permissions_and_original_edition(self):
        x = self.x
        listing = builder.get(x.store, dict(self.edition, op="catalogs"), x.expert, False)
        self.assertEqual(list(listing["sources"]), [self.document])
        body = dict(self.payload, op="catalogPreview", sourceId=self.document)
        del body["table"]
        body["mapping"]["edition"] = "伪造版次"
        preview = x.post(body)
        self.assertEqual(preview["snapshot"], self.preview["snapshot"])
        with self.assertRaises(ValueError):
            x.post(dict(body, authorized=False))
        hidden = next(k for k, doc in x.load()["docs"].items() if doc["use"] == "blind")
        with self.assertRaisesRegex(ValueError, "已学习"):
            x.post(dict(body, sourceId=hidden))
        renamed = upload("规格.csv", "租约,借出,归还\nR9,9,5\n")
        with self.assertRaisesRegex(ValueError, "隔离|参考|验收|重复|资料"):
            x.post(dict(self.payload, op="catalogPreview", table=renamed))

    def test_authorization_checks_and_immutable_publication(self):
        x = self.x
        self.assertEqual(self.preview["snapshot"]["entries"][0]["facts"][FIELD]["value"], 12)
        with self.assertRaises(Forbidden):
            x.post(dict(self.payload, op="catalogPreview"), self.user)
        with self.assertRaises(Forbidden):
            self.use()
        with self.assertRaisesRegex(ValueError, "复核"):
            x.post(dict(self.payload, op="catalogPublish", proof="wrong", checked=True))
        self.assertTrue(self.publish()["active"])
        with self.assertRaisesRegex(ValueError, "已授权"):
            self.publish()
        opts = builder.get(x.store, {"op": "list"}, self.user, False)["releases"][0]["catalogs"]
        self.assertEqual([o["digest"] for o in opts], [self.preview["digest"]])
        self.assertNotIn("snapshot", opts[0])
        with x.store.connection() as db:
            with self.assertRaises(Forbidden):
                catalogs.choices(db, self.user, "team-other", False, "bad")
            self.assertEqual(catalogs.choices(db, self.user, fixture.history.TEAM, True, "bad"), [])
        with x.store.connection(write=True) as db:
            db.execute("UPDATE shared_catalogs SET snapshot='{}'")
        with self.assertRaisesRegex(ValueError, "摘要"):
            self.use()

    def test_concurrent_creation_rechecks_grants_and_accepts_only_own_new_projects(self):
        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        before = self.user
        first = self.use()
        params = dict(self.edition, op="use", scope="R1", name="并行出稿",
                      inputs=[upload("归还.csv", fixture.history.fixture.TABLE)], catalogDigest=self.preview["digest"])

        def finish(callback):
            return builder.write(x.store, params, before, False, callback)

        def fresh():
            return x.store.session_actor(x.user_session)

        second = finish(fresh)["project"]
        self.assertNotEqual(first, second)
        self.assertTrue(all(fresh().allows(k) for k in (first, second)))
        self.assertEqual(x.store.get(second)["selection"]["catalog"]["digest"], self.preview["digest"])
        for other in (fresh()._replace(name="另一个人"), fresh()._replace(role="developer"),
                      fresh()._replace(projects=(first,)), fresh()._replace(projects=before.projects+("team-other",)),
                      fresh()._replace(projects=before.projects+("project-missing",))):
            with self.assertRaises(Forbidden):
                finish(lambda: other)
        original = builder.runs.release_project

        def revoke(*args, **kwargs):
            draft = original(*args, **kwargs)
            x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=self.preview["digest"]))
            return draft

        from kowiki.workspace import investigations

        params["investigate"] = True
        with patch.object(builder.runs, "release_project", revoke), patch.object(investigations, "inspect") as inspect:
            with self.assertRaises(Forbidden):
                finish(fresh)
            inspect.assert_not_called()
        again = x.post(dict(self.edition, op="catalogPreview", digest=self.preview["digest"]))
        x.post(dict(self.edition, op="catalogPublish", checked=True, digest=self.preview["digest"], proof=again["proof"]))
        params["investigate"] = False
        with patch.object(builder.runs, "release_project", revoke), self.assertRaises(Forbidden):
            finish(fresh)
        self.assertEqual(fresh().projects, before.projects + (first, second))

    def test_catalog_chat_rechecks_project_and_grant_during_parallel_creation(self):
        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        pid = self.use()
        before = x.store.session_actor(x.user_session)
        other_pid = self.use()
        current = x.store.session_actor(x.user_session)
        self.assertEqual(current.projects, before.projects + (other_pid,))

        def send(fresh):
            return service.modify(x.store, pid, dict(kind="chat", rev=x.store.get(pid)["rev"],
                                  text="改标题", model=True), before, reauthorize=lambda: fresh)

        reply = send(current)
        self.assertEqual(reply["messages"][-1]["proposal"]["kind"], "agentDraft")
        saved = x.store.get(pid)
        for changed in (current._replace(projects=self.user.projects + (other_pid,)),
                        current._replace(projects=before.projects + ("team-other",)),
                        current._replace(role="developer"), current._replace(name="另一个人")):
            with self.assertRaises(Forbidden):
                send(changed)
        original = agent_host.chat

        def revoke(*args, **kwargs):
            draft = original(*args, **kwargs)
            x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=self.preview["digest"]))
            return draft

        from kowiki.builder import harness_changes

        with patch.object(agent_host, "chat", revoke), patch.object(harness_changes, "summarize") as summarize:
            with self.assertRaises(Forbidden):
                send(current)
            summarize.assert_not_called()
        self.assertEqual(x.store.get(pid), saved)

    def test_upgrade_rechecks_both_catalog_grants_before_saving_previews_or_inputs(self):
        from kowiki.builder import repository
        from kowiki.workspace import versions

        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        pid = self.use()
        actor = x.store.session_actor(x.user_session)
        x.seal_fixture("1.1.0")
        with x.store.connection() as db:
            target = repository.edition(db, x.expert, False, self.edition["id"], "1.1.0")
        spec = agent_host._package_for(x.store, target)
        digest = self.preview["digest"]
        body = dict(mode="preview", version="1.1.0", rev=1)

        def review(op, **kwargs):
            with x.store.connection(write=True) as db:
                return catalogs.review(db, x.expert, target, spec, dict(op=op, digest=digest, **kwargs))

        def grant_target():
            review("catalogPublish", proof=review("catalogPreview")["proof"], checked=True)

        def upgrade():
            return commands.project(x.store, actor, pid, "upgrade", body, write=True, reauthorize=lambda: actor)

        compare = versions._compare

        def revoke(before, after):
            result = compare(before, after)
            if body["mode"] == "preview":
                review("catalogRevoke", checked=True)
            else:
                x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=digest))
            return result

        grant_target()
        with patch.object(versions, "_compare", revoke), patch.object(x.store, "put", wraps=x.store.put) as put:
            with self.assertRaises(Forbidden):
                upgrade()
            put.assert_not_called()
        with x.store.connection() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM upgrade_previews").fetchone()[0], 0)
        grant_target()
        body.update(mode="create", checked=True, proof=upgrade()["proof"])
        with patch.object(versions, "_compare", revoke), patch.object(x.store, "put", wraps=x.store.put) as put:
            with self.assertRaises(Forbidden):
                upgrade()
            put.assert_not_called()
        self.assertEqual(x.store.session_actor(x.user_session), actor)
        again = x.post(dict(self.edition, op="catalogPreview", digest=digest))
        x.post(dict(self.edition, op="catalogPublish", checked=True, digest=digest, proof=again["proof"]))
        created = x.store.get(upgrade()["project"])
        self.assertEqual(created["selection"]["catalog"]["digest"], digest)
        self.assertEqual(created["records"]["quota"]["value"], 12)

    def test_revoked_during_investigation_does_not_store_or_return_feedback(self):
        from kowiki.workspace import investigations

        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        pid = self.use()
        actor = x.store.session_actor(x.user_session)
        inspect = investigations.inspect

        def revoke(*args):
            inspect(*args)
            x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=self.preview["digest"]))

        body = dict(action="investigate", rev=1, serial=0, authorized=True)
        with patch.object(investigations, "inspect", revoke), self.assertRaises(Forbidden):
            commands.project(x.store, actor, pid, "conversation", body, write=True, reauthorize=lambda: actor)
        with x.store.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM project_conversations WHERE project=?", (pid,)).fetchone())

    def test_revoked_during_assessment_does_not_store_or_return_report(self):
        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        pid = self.use()
        actor = x.expert._replace(projects=x.expert.projects + (pid,))
        score = service.assessment.score

        def revoke(*args, **kwargs):
            report = score(*args, **kwargs)
            x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=self.preview["digest"]))
            return report

        with patch.object(service.assessment, "score", revoke), self.assertRaises(Forbidden):
            commands.project(x.store, actor, pid, "assess", {"rev": 1}, write=True, reauthorize=lambda: actor)
        with x.store.connection() as db:
            self.assertIsNone(db.execute("SELECT 1 FROM reports WHERE project=?", (pid,)).fetchone())

    def test_workspace_portable_parity_reuse_and_revocation(self):
        self.publish()
        x = self.x
        self.enterContext(patch.object(fixture, "task", task))
        pid = self.use()
        actor = x.store.session_actor(x.user_session)
        project = x.store.get(pid)
        self.assertEqual(project["records"]["quota"]["value"], 12)
        self.assertEqual(project["records"]["quota"]["catalog"]["location"].split("!")[-1], "C2")
        self.assertEqual(project["selection"]["catalog"]["digest"], self.preview["digest"])
        self.assertEqual(len(project["docs"]), 1)
        self.assertIn("rec-quota", projects.bundle_findings(project)["index"]["shared"])
        self.assertIn("单笔租约", reading.trace(project, model.resolve(project)).decode())
        standalone = json.loads(x.download_agent("agentJson"))
        inputs = [("归还.csv", fixture.history.fixture.TABLE.encode())]
        out = Run(standalone, inputs, "R1", pin=standalone["digest"],
                  catalog=self.preview["snapshot"], catalog_pin=self.preview["digest"]).drive(task)
        self.assertEqual(out["project"]["records"], project["records"])
        self.assertEqual(out["run"]["catalogReceipts"], project["agentRun"]["catalogReceipts"])
        self.assertEqual(out["project"]["pages"], project["pages"])

        def action(kind, **kwargs):
            return service.modify(x.store, pid, {"kind": kind, "rev": x.store.get(pid)["rev"], **kwargs}, actor)

        answer = action("chat", text="定额依据", model=True)
        self.assertEqual(answer["messages"][-1]["run"]["catalog"], project["selection"]["catalog"])
        turn = action("chat", text="改标题", model=True)["messages"][-1]["id"]
        outsider = Actor("受邀人", "developer", (pid,))
        with self.assertRaises(Forbidden):
            agent_host.chat(x.store, project, {"text": "查询"}, outsider)
        x.post(dict(self.edition, op="catalogRevoke", checked=True, digest=self.preview["digest"]))
        original = x.store.get(pid)
        with self.assertRaises(Forbidden):
            action("accept", turn=turn)
        with self.assertRaises(Forbidden):
            action("chat", text="定额依据", model=True)
        for params in ("agentReview", "lineage", "traceHtml", "bundle"):
            with self.assertRaises(Forbidden):
                service.download(x.store, project, actor, {"what": params})
        for member in (actor, outsider):
            with self.assertRaises(Forbidden):
                commands.project(x.store, member, pid, "state", {"rev": 1}, write=False, reauthorize=None)
        self.assertEqual(original, x.store.get(pid))
        again = x.post(dict(self.edition, op="catalogPreview", digest=self.preview["digest"]))
        x.post(dict(self.edition, op="catalogPublish", checked=True, digest=again["digest"], proof=again["proof"]))
        applied = action("accept", turn=turn)
        self.assertEqual(applied["agentRun"]["catalog"], project["selection"]["catalog"])
