"""Public SDK contracts using a second, independently registered application."""

import json
import tempfile
import unittest
from dataclasses import replace
from http.client import HTTPConnection
from pathlib import Path
from threading import Thread
from unittest.mock import Mock, patch

from kowiki import sdk
from kowiki.adaptive import assistant
from kowiki.quality import assessment, reports
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import session
from kowiki.workspace import applications, model, projects, service, tooling
from kowiki.workspace.store import Actor, Conflict, Forbidden, Store

BINDING = "order.double@2.1.0"


def init(store, pid, name, demo):
    s = sdk.empty(pid, name, "order", demo)
    s["modules"] = {
        "order": {
            "module": "order",
            "version": "2.1.0",
            "objects": {
                "Lot": {"properties": {"count": {"type": "integer"}, "total": {"type": "integer"}}}
            },
            "functions": [
                {"id": "double", "kind": "calculation", "reads": ["Lot.count"], "returns": "Lot.total"},
                {"id": "gate", "kind": "check"},
            ],
        }
    }
    s["fields"] = {"count": {"label": "份数", "value": 7, "type": "integer", "unit": "份"}}
    s["selection"] = {"template": "order@2.1.0"}
    return s


def build(s):
    page = sdk.page("bill", "复核结果")
    sdk.add(page, "amount", "数量", "{{count}} 份", 30, 30, 260, 90)
    return [page]


def contract():
    return sdk.Application(
        "order",
        "配货",
        "1.0.0",
        init,
        lambda f: None,
        sdk.Delivery(
            build,
            exports=(
                sdk.Export(
                    "order",
                    "清单",
                    "当期数量",
                    "order.txt",
                    lambda work: str(work["facts"]["count"]["value"]).encode(),
                ),
            ),
        ),
        ui=sdk.UI(module=b"export function mount() {return {panel:()=>''}}", panel="配货预览"),
        tools=(
            sdk.Tool(
                BINDING,
                "复算件数",
                lambda f: {"count": f["count"]["value"]},
                lambda args: args["count"] * 2,
            ),
        ),
    )


class Extensions(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = Store(Path(temp.name))
        self.actor = Actor("member", "user", ("lot",))
        self.expert = Actor("expert", "developer", ("lot",))
        self.reviewer = Actor("reviewer", "developer", ("lot",))
        self.app = contract()
        self.apps = sdk.Registry(self.app, examples=False)
        self.active = self.apps.activate()
        self.active.__enter__()
        self.addCleanup(self.active.__exit__, None, None, None)
        self.s = self.store.create(projects.new(self.store, "lot", "配货", kind="order"))
        self.body = {"capability": BINDING, "rev": 1, "target": "lot"}

    def change(self, **options):
        return sdk.Registry(replace(self.app, **options), examples=False).activate()

    def test_duplicate_or_unsupported_plugins_fail_at_boot(self):
        for base in (
            replace(self.app, api=0),
            replace(self.app, key="generic"),
            replace(self.app, key="../order"),
            replace(self.app, tools=self.app.tools * 2),
            replace(self.app, ui=sdk.UI(panel="no-module")),
            replace(self.app, delivery=replace(self.app.delivery, exports=self.app.delivery.exports * 2)),
            replace(self.app, tools=(replace(self.app.tools[0], binding="order.double"),)),
        ):
            with self.subTest(key=base.key), self.assertRaises(ValueError):
                sdk.Registry(base)
        with self.assertRaises(ValueError):
            sdk.Registry(self.app, self.app)

    def test_only_explicit_apps_and_project_version(self):
        self.assertEqual([row[0] for row in applications.choices()], ["order", "generic"])
        self.assertEqual(self.s["application"], self.app.pin())
        with sdk.Registry().activate(), self.assertRaisesRegex(ValueError, "未注册"):
            model.resolve(self.s)
        with self.change(version="1.1.0"), self.assertRaisesRegex(ValueError, "不匹配"):
            model.resolve(self.s)
        with self.assertRaises(ValueError):
            projects.new(self.store, "x", "test", kind="os.system")
        self.assertEqual(model.resolve(self.s)["trace"]["bill/amount"]["value"], "7 份")

    def test_http_registry_is_per_server_not_per_process(self):
        remote = Server(self.store)
        with sdk.Registry().activate():
            other = Server(self.store)
        for srv in (remote, other):
            t = Thread(target=srv.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
            t.start()
            self.addCleanup(srv.server_close)
            self.addCleanup(t.join, 1)
            self.addCleanup(srv.shutdown)
        cookie = session(self.store, "member", "user", ["lot"])

        def fetch(server, path, body=None):
            client = HTTPConnection("127.0.0.1", server.server_port, timeout=4)
            client.request(
                "POST" if body else "GET",
                path,
                json.dumps(body) if body else None,
                headers={
                    "X-Ko-Studio": "1",
                    "Content-Type": "application/json",
                    "Cookie": "ko_studio=" + cookie,
                },
            )
            res = client.getresponse()
            data = res.read()
            client.close()
            return res.status, data

        status, data = fetch(remote, "/api/lot/state")
        self.assertEqual(status, 200)
        asset = json.loads(data)["extension"]["module"]
        self.assertEqual(fetch(remote, asset), (200, self.app.ui.module))
        self.assertEqual(fetch(other, asset)[0], 404)
        self.assertEqual(fetch(remote, asset + "/../sdk.py")[0], 404)
        self.assertEqual(fetch(other, "/api/lot/state")[0], 400)
        self.assertEqual(json.loads(fetch(other, "/api/info")[1])["projects"], [])
        self.assertEqual(json.loads(fetch(other, "/api/info")[1])["unavailable"], 1)
        self.assertEqual(json.loads(fetch(remote, "/api/info")[1])["unavailable"], 0)
        self.assertEqual(fetch(remote, "/api/lot/tool", {**self.body, "args": {"count": 20}})[0], 400)
        self.assertEqual(fetch(remote, "/api/lot/tool", self.body)[0], 200)

    def test_tool_preview_has_receipt_and_never_changes_the_work(self):
        self.assertEqual(tooling.cards(self.s, self.expert)[0]["capability"], BINDING)
        self.assertEqual(tooling.cards(self.s, self.actor)[0]["capability"], BINDING)
        result = tooling.preview(self.store, self.s, self.body, self.actor)
        self.assertEqual(result["value"], 14)
        saved = tooling.receipt(self.store, "lot", result["receipt"], self.reviewer)
        self.assertEqual(saved["rev"], 1)
        self.assertNotIn("params", saved)
        self.assertIn("params_sha256", saved)
        self.assertEqual(self.store.get("lot"), self.s)
        with self.assertRaises(Forbidden):
            tooling.receipt(self.store, "lot", result["receipt"], Actor("other", "user", ("lot",)))

    def test_tool_refuses_forged_scope_raw_values_and_mismatched_bindings(self):
        for body in (
            {"params": {}},
            {"capability": "order.gate@2.1.0"},
            {"rev": False},
            {"target": "other"},
            {"actor": "developer"},
        ):
            with self.assertRaises(ValueError):
                tooling.preview(self.store, self.s, {**self.body, **body}, self.actor)
        for actor in (
            Actor("developer", "developer", ("foreign",)),
            Actor("reader", "viewer", ("lot",)),
            Actor("member", "user", ("foreign",)),
        ):
            with self.assertRaises(Forbidden):
                tooling.preview(self.store, self.s, self.body, actor)
        for tool in (
            replace(self.app.tools[0], binding="order.double@2.2.0"),
            replace(self.app.tools[0], binding="order.gate@2.1.0"),
            replace(self.app.tools[0], allowed=lambda *_: False),
        ):
            with self.change(tools=(tool,)):
                self.assertFalse(tooling.cards(self.s, self.actor))
                with self.assertRaises(Forbidden):
                    tooling.preview(self.store, self.s, self.body, self.actor)

    def test_midflight_change_rejects_preview(self):
        def update(args):
            service.modify(
                self.store, "lot", {"rev": 1, "kind": "fields", "values": {"count": 2}}, self.actor
            )
            return 14

        with (
            self.change(tools=(replace(self.app.tools[0], calculate=update),)),
            self.assertRaises(ValueError),
        ):
            tooling.preview(self.store, self.s, self.body, self.actor)
        with self.store.connection() as db:
            self.assertEqual(
                json.loads(db.execute("SELECT data FROM tool_receipts").fetchone()[0])["state"], "blocked"
            )
        with self.assertRaises(Conflict):
            tooling.preview(self.store, self.store.get("lot"), self.body, self.actor)

    def test_model_can_propose_but_not_execute_a_registered_tool(self):
        calculate = Mock(return_value=14)
        proposal = {"kind": "tool", "capability": BINDING, "target": "lot"}
        with (
            self.change(tools=(replace(self.app.tools[0], calculate=calculate),)),
            patch.object(assistant, "available", return_value=True),
            patch.object(assistant, "complete", return_value=("预览", proposal)) as ask,
        ):
            ask_body = {"text": "复算", "model": True}
            answer = assistant.prepare(self.s, ask_body, self.actor)
            self.assertEqual(ask.call_args.args[-1][0]["capability"], BINDING)
            self.assertEqual(answer[-1]["proposal"], proposal)
            with self.assertRaises(ValueError):
                assistant.apply_proposal(self.s, proposal, "member")
            ask.return_value = ("伪造", dict(proposal, params={"count": 9}))
            with self.assertRaises(ValueError):
                assistant.prepare(self.s, ask_body, self.actor)
            calculate.assert_not_called()

    def test_delivery_is_namespaced_and_export_safe(self):
        self.assertEqual(
            service.download(self.store, self.s, self.actor, {"what": "ext.order"}), ("order.txt", b"7")
        )
        for name in ("ext.other", "ext.unknown", "ext.__dict__"):
            with self.assertRaises(ValueError):
                service.download(self.store, self.s, self.actor, {"what": name})
        with self.assertRaises(Forbidden):
            service.download(self.store, self.s, Actor("guest", "viewer", ()), {"what": "ext.order"})

    def test_evaluation_hook_can_only_restrict_the_verdict(self):
        reference = assessment.score(self.store, self.s)

        def stricter(data):
            self.assertNotIn("checks", data)
            self.assertNotIn("docs", data)
            data["facts"]["count"]["value"] = 0
            return [
                sdk.Check("复核", False, "未通过<script>"),
                sdk.Check("本体补证", None, "待补", "ontology"),
            ]

        with self.change(delivery=replace(self.app.delivery, evaluate=stricter)):
            result = assessment.score(self.store, self.s)
        self.assertEqual(result["delivery"]["state"], "blocked")
        self.assertEqual(result["delivery"]["score"], reference["delivery"]["score"])
        self.assertEqual(result["ontology"]["state"], "incomplete")
        self.assertEqual(self.s["fields"]["count"]["value"], 7)
        self.assertIn("未通过&lt;script&gt;", reports.readable(result).decode())
        with self.change(
            delivery=replace(self.app.delivery, evaluate=lambda _: [sdk.Check("完整", True, "已过")])
        ):
            self.assertEqual(assessment.score(self.store, self.s)["delivery"]["state"], "incomplete")
        with (
            self.change(delivery=replace(self.app.delivery, evaluate=lambda _: [{"score": 100}])),
            self.assertRaises(ValueError),
        ):
            assessment.score(self.store, self.s)

    def test_confirmation_is_developer_only_and_scoped_to_definitions(self):
        review = service.state(self.store, self.s, self.expert)["definitionReview"]
        request = {
            "kind": "definitionReview",
            "rev": 1,
            "digest": review["digest"],
            "status": "confirmed",
            "items": list(review["items"]),
            "note": "仅专家核对记录",
        }
        with self.assertRaises(Forbidden):
            service.modify(self.store, "lot", request, self.actor)
        with self.assertRaises(ValueError):
            service.modify(self.store, "lot", dict(request, items=[]), self.expert)
        with self.assertRaises(Conflict):
            service.modify(self.store, "lot", dict(request, digest="changed"), self.expert)
        valid = service.modify(self.store, "lot", request, self.expert)
        self.assertEqual(valid["definitionReview"]["records"][-1]["by"], "expert")
        changed = service.modify(
            self.store, "lot", {"rev": 2, "kind": "fields", "values": {"count": 3}}, self.actor
        )
        self.assertEqual(changed["definitionReview"]["status"], "confirmed")
        self.assertNotIn("仅专家核对记录", json.dumps(changed, ensure_ascii=False))
        current = self.store.get("lot")
        self.assertNotIn("仅专家核对记录", json.dumps(assistant.context(current), ensure_ascii=False))
        current["guidance"] = "变更适用范围"
        self.assertEqual(
            service.state(self.store, current, self.reviewer)["definitionReview"]["status"], "outdated"
        )
