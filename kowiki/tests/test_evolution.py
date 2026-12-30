"""End-to-end migrations on synthetic, unrelated records. No network or HTTP server required."""

from __future__ import annotations

from copy import deepcopy
import unittest

from kowiki.agent import definition, projection
from kowiki.agent.authoring import cards, evolution, induction, reflection, remediation
from kowiki.sources import fingerprint


def edit(op, kind, src, *dest, **extra):
    return dict(op=op, kind=kind, **{"from": src}, to=list(dest), why="同一凭证有多种叫法。",
                test="两次记录不得重复统计。", evidence=[1]) | extra


def entity(key, name):
    return dict(id=key, label=name, description="按每张凭证登记。", identity="单号")


def new_field(key, owner, name, **extra):
    return dict(id=key, owner=owner, label=name, description="按单据核实。", type="integer", unit="份") | extra


POINT = {"ref": "ref1@1", "location": "line:1", "quote": "两个名称指同一份凭证。", "kind": "reference"}
A, B, C = "business.form", "business.note", "business.book"
QTY, COUNT = A + ".qty", B + ".num"
D, D2 = "business.total", "business.verify"
ANSWER = D + ".answer"
METHOD = "method-business.total-method"
ACTION = "action-business.total-a1"
CHECK = "function-business.total-f1"
LINK, FIRST, SECOND = ("relation-business." + str(i) for i in range(3))


def sample():
    specs = [
        ("form", "送货单", "qty", "交货数量"),
        ("note", "收货单", "num", "签收数量"),
        ("book", "登记簿", "used", "登记数量"),
    ]
    objects = [dict(id=key, label=title, description="按单据登记", identity="单号",
                    fields={field: [label, "integer", "份"]}) for key, title, field, label in specs]
    first = dict(id="total", label="汇总", goal="核实入账数量", fields={"answer": ["合计", "integer", "份"]},
                 method="按原始凭证核对。", depends=[], inputs=["form", "note"], outputs=["book"],
                 functions=[dict(kind="check", label="核量", statement="按单核实数量", reads=["form.qty"])],
                 actions=[dict(label="入账", does="核对后登记", reads=["note.num", "form.qty"],
                               result_fields=["book.used", "total.answer"], outputs=["账簿"])])
    second = dict(id="verify", label="验证", goal="再次复核数量", fields={"ok": ["通过", "boolean", ""]},
                  method="复核结果。", depends=["total"], inputs=["note"], outputs=["book"], functions=[], actions=[])
    review = {"reads": [QTY, COUNT], "rules": {fingerprint(first["method"]):
        {"reads": [QTY], "writes": [ANSWER], "basis": "stated"}},
        "elements": [{"name": "合计", "group": "登记", "listed": False, "results": [ANSWER]}]}
    data = dict(base=dict(objects=objects, relations=[["book", "凭据", "form"]]),
                decisions=[first, second], guidance="核对凭证", decisionNotes={D: review})
    return induction.application(data, "核对登记")


def split():
    return edit("split", "object", [A], entity("+1", "货运凭证"), entity("+2", "归档凭证"),
                routes={QTY: "+1", LINK: "+2", FIRST: "+1"})


class Migration(unittest.TestCase):
    def setUp(self):
        self.base = sample()
        self.items = cards.from_project(self.base)
        self.origins = {QTY: [POINT]}
        self.sources = {D: {"inputs": {QTY: [POINT]}, "elements": [[]],
                            "logic": {fingerprint("按原始凭证核对。"): [POINT]}}}

    def run_plan(self, *ops):
        frozen = deepcopy([self.items, self.sources, self.origins, ops])
        packet = evolution.propose(self.items, list(ops), [POINT])
        result = evolution.plan(self.items, packet, sources=self.sources, origins=self.origins)
        self.assertEqual(frozen, [self.items, self.sources, self.origins, ops])
        self.assertEqual(result, evolution.plan(self.items, packet, sources=self.sources, origins=self.origins))
        p = cards.materialize(self.base, result["items"], "1.0.0")
        bundle = definition.seal(agent_id="check", name="核查", edition="1.0.0", goal=p["goal"],
                                 graph=projection.portable_graph(p), ontology=p["modules"], delivery={})
        definition.verify(bundle, allow_trial=True)
        self.assertNotIn(POINT["quote"], str(bundle))
        return result, bundle["graph"]

    def test_split_routes_every_use_including_proofs_and_downstream(self):
        plan, graph = self.run_plan(split())
        left, right = plan["migrations"][A]
        path, = plan["migrations"][QTY]
        self.assertIn("qty", graph["objects"][left]["fields"])
        self.assertEqual(graph["relations"], [[C, "凭据", right]])
        self.assertNotIn(A, graph["objects"])
        self.assertEqual(graph["decisions"][D]["inputs"], [left, B])
        self.assertEqual(graph["decisions"][D]["review"]["reads"], [path, COUNT])
        self.assertEqual(graph["functions"]["business.total-f1"]["reads"], [path])
        self.assertEqual(graph["actions"]["business.total-a1"]["reads"], [COUNT, path])
        self.assertEqual(plan["decisionSources"][D]["inputs"][path], [POINT])
        self.assertEqual(plan["origins"][path], [POINT])
        self.assertNotIn(QTY, str(graph))
        self.assertEqual(plan["affected"], {"before": [D, D2], "after": [D, D2]})

    def test_mandatory_lookup_follows_a_moved_input_but_cannot_guess_a_split(self):
        path = A + ".transport"
        self.items["object-" + A]["properties"].append(
            dict(key="transport", label="运输方式", type="string", unit="", description=""))
        review = self.items["decision-" + D]["review"]
        review["reads"].append(path)
        review["wikiNeeds"] = {"terms": ["原始凭证"], "fields": [path]}
        move = split()
        move["routes"][path] = "+1"
        plan, graph = self.run_plan(move)
        self.assertEqual(graph["decisions"][D]["review"]["wikiNeeds"],
                         {"terms": ["原始凭证"], "fields": plan["migrations"][path]})
        with self.assertRaisesRegex(ValueError, "必查条件"):
            self.run_plan(edit("split", "property", [path],
                               new_field("+1", A, "干线", type="string", unit=""),
                               new_field("+2", A, "末段", type="string", unit=""), routes={D: "+1"}))

    def test_add_modify_merge_delete_and_export_without_baseline_resurrection(self):
        plan, graph = self.run_plan(
            edit("add", "object", [], entity("+1", "签收凭证")),
            edit("add", "property", [], new_field("+2", "+1", "签收份数")),
            edit("modify", "object", [C], dict(id=C, label="归档簿", identity="归档号")),
            edit("merge", "object", [A, B], dict(id=B, label="原始凭证")),
            edit("merge", "property", [QTY, COUNT], dict(id=COUNT, label="数量")),
            edit("merge", "relation", [FIRST, SECOND], dict(id=SECOND)),
            edit("delete", "relation", [LINK]))
        self.assertEqual(plan["migrations"][A], [B])
        self.assertNotIn(A, graph["objects"])
        self.assertEqual(graph["objects"][C]["identity"], "归档号")
        self.assertEqual(graph["objects"][B]["properties"], {"num": "数量"})
        self.assertIn("签收份数", str(graph))
        self.assertEqual(graph["relations"], [])
        self.assertEqual(graph["decisions"][D]["inputs"], [B])
        self.assertEqual(graph["actions"]["business.total-a1"]["reads"], [COUNT])
        self.assertEqual(plan["decisionSources"][D]["inputs"][COUNT], [POINT])
        self.assertEqual(plan["migrations"][LINK], [])

    def test_explicit_delete_checks_every_reference_and_omits_orphan_properties(self):
        with self.assertRaisesRegex(ValueError, "仍引用"):
            self.run_plan(edit("delete", "object", [A]))
        with self.assertRaisesRegex(ValueError, "仍引用"):
            self.run_plan(edit("delete", "property", [QTY]))
        plan, graph = self.run_plan(edit("delete", "object", [A]), edit("delete", "relation", [FIRST]),
                                    edit("modify", "relation", [LINK], dict(id=LINK, target=B)),
                                    edit("modify", "property", [QTY], dict(id=QTY, owner=B)))
        self.assertEqual(plan["migrations"][A], [])
        self.assertEqual(graph["decisions"][D]["inputs"], [B])
        self.assertNotIn(A, graph["objects"])
        self.assertEqual(graph["functions"]["business.total-f1"]["reads"], [B + ".qty"])

    def test_atomic_rejection_of_ambiguous_routes_units_cycles_dangling_reads_and_evidence(self):
        missing = split()
        del missing["routes"][FIRST]
        invalid = [
            [missing], [edit("modify", "action", [ACTION], dict(id=ACTION, reads=["ghost"]))],
            [edit("add", "relation", [], dict(id="+9", label="前提", start=D, target=D2, role="input"))],
            [edit("merge", "property", [QTY, COUNT], dict(id=COUNT, unit="吨"))],
            [edit("delete", "property", [QTY], evidence=[True])],
            [edit("modify", "object", [A], dict(id=A, label="新名字", approved=True))],
            [edit("delete", "object", [A]), edit("delete", "object", [A])],
            [edit("modify", "object", [B], dict(id=B, label="新名字"), evidence=[2])],
            [edit("modify", "function", [METHOD], dict(id=METHOD, description="新判断。"))],
            [edit("add", "property", [], new_field("+4", A, "交货数量"))],
        ]
        for group in invalid:
            with self.subTest(group=group), self.assertRaises(ValueError):
                self.run_plan(*group)
        self.assertEqual(cards.from_project(self.base), self.items)

    def test_split_property_routes_decision_index_action_checks_and_logic(self):
        routes = {D: "+1", METHOD: "+1", ACTION: "+2", CHECK: "+1"}
        plan, graph = self.run_plan(edit("split", "property", [QTY], new_field("+1", A, "发出份数"),
                                          new_field("+2", A, "实收份数"), routes=routes))
        sent, received = plan["migrations"][QTY]
        self.assertEqual(graph["functions"]["business.total-f1"]["reads"], [sent])
        self.assertEqual(graph["actions"]["business.total-a1"]["reads"], [COUNT, received])
        self.assertEqual(graph["decisions"][D]["review"]["reads"], [sent, COUNT, received])
        self.assertNotIn(QTY, str(graph))
        self.assertEqual(plan["origins"][sent], [POINT])
        self.assertNotIn(POINT, plan["decisionSources"][D]["inputs"][received])
        with self.assertRaisesRegex(ValueError, "单位改变"):
            self.run_plan(edit("modify", "property", [QTY], dict(id=QTY, unit="箱")))

    def test_merge_decisions_retains_results_actions_and_two_logics(self):
        plan, graph = self.run_plan(
            edit("merge", "decision", [D, D2], dict(id=D, label="汇总与验证")),
            edit("merge", "relation", [SECOND, "relation-business.4"], dict(id=SECOND)),
            edit("merge", "relation", ["relation-business.3", "relation-business.5"], dict(id="relation-business.3")),
            edit("delete", "relation", ["relation-business.6"]))
        self.assertEqual(plan["migrations"][D2], [D])
        self.assertEqual(plan["migrations"][D2 + ".ok"], [D + ".ok"])
        self.assertEqual(set(graph["decisions"]), {D})
        self.assertEqual(set(graph["decisions"][D]["results"]), {"answer", "ok"})
        self.assertEqual(len(graph["decisions"][D]["methodRefs"]), 2)
        self.assertEqual(graph["decisions"][D]["actions"][0]["id"], "business.total-a1")

    def test_input_semantics_changed_at_same_address_do_not_inherit_old_column(self):
        routes = {consumer: QTY for consumer in (D, METHOD, ACTION, CHECK)}
        plan, _ = self.run_plan(edit("split", "property", [QTY], dict(id=QTY, label="退货数量"),
                                     new_field("+1", A, "补发份数"), routes=routes))
        self.assertEqual(plan["decisionSources"][D]["inputs"][QTY], [])
        plan, _ = self.run_plan(edit("modify", "property", [QTY], dict(id=QTY, label="已核实数量")))
        self.assertEqual(plan["decisionSources"][D]["inputs"][QTY], [])

    def test_background_edges_and_decision_requirements_survive_compilation(self):
        for role in ("context", ""):
            with self.subTest(role=role):
                _, graph = self.run_plan(
                    edit("add", "relation", [], dict(id="+1", start=D, target=D2, label="回看说明", role=role)),
                    edit("add", "question", [], dict(id="+2", target=D, label="是否已确认", description="核对用途。")))
                question, = graph["requirements"].values()
                self.assertEqual(question["decisionRef"], D)
                self.assertEqual(question["acceptance"], "核对用途。")
                self.assertEqual(graph["decisions"][D]["depends"], [])

    def test_extension_owns_cross_module_relations_after_new_and_redirected_edge(self):
        extra = "extension.invoice"
        self.items["object-" + extra] = dict(id="object-" + extra, kind="object", key=extra, title="发票",
                                               body="按单据登记。", origin="expert", identity="号码", properties=[])
        plan, graph = self.run_plan(edit("modify", "relation", [LINK], dict(id=LINK, target=extra)),
                                    edit("add", "relation", [], dict(id="+1", start=extra, target=B,
                                                                       label="相关单据", role="relation")))
        self.assertTrue(plan["migrations"][LINK][0].startswith("relation-extension."))
        self.assertEqual(graph["relations"], [[C, "凭据", extra], [extra, "相关单据", B]])

    def test_rule_and_action_follow_an_extension_object_and_its_fields(self):
        extra = "extension.invoice"
        self.items["object-" + extra] = dict(id="object-" + extra, kind="object", key=extra, title="发票",
                                              body="按单据登记。", origin="expert", identity="号码", properties=[])
        field = edit("add", "property", [], new_field("+1", extra, "开票数量"))
        check = edit("add", "function", [], dict(id="+2", label="核对发票", description="核对开票数量。",
                     target=extra, functionKind="check", reads=["+1"]))
        write = edit("add", "action", [], dict(id="+3", label="签收", description="按张登记。",
                     target=extra, reads=["+1"], writes=["+1"], outputs=["收条"]))
        _, graph = self.run_plan(field, check, write)
        for kind in ("functions", "actions"):
            key, = graph["objects"][extra][kind]
            self.assertTrue(key.startswith("extension."))
            self.assertTrue(graph[kind][key]["reads"][0].startswith(extra + "."))
        check["to"][0]["target"] = A
        with self.assertRaisesRegex(ValueError, "反向引用"):
            self.run_plan(field, check)

    def test_new_logic_keeps_clause_bindings_for_the_next_historical_review(self):
        plan, graph = self.run_plan(edit("delete", "function", [METHOD]),
            edit("add", "function", [], dict(id="+1", label="核实签收", target=D, functionKind="logic",
                 description="按签收单核实。", bindings=[dict(reads=[QTY], writes=[ANSWER])])))
        audit = {"definition": reflection.describe(graph, D, plan["decisionSources"])}
        _, reads, writes, _, targets = remediation._index(plan["items"], graph, D, audit)
        link = remediation._links(plan["items"], D, targets["L1"], reads, writes)
        self.assertEqual(link["text"], audit["definition"]["logic"]["L1"]["text"])
        self.assertEqual([reads[k] for k in link["reads"]], [QTY])
        self.assertEqual([writes[k] for k in link["writes"]], [ANSWER])

    def test_object_action_cannot_write_an_unrelated_object_or_consume_a_decision(self):
        for field, path, reason in (("writes", ANSWER, "只能写入本对象"),
                                    ("writes", COUNT, "只能写入本对象"),
                                    ("reads", ANSWER, "隐式依赖决策")):
            action = dict(id="+2", target="+1", label="核定", description="按单据核定。", reads=[],
                          writes=[], outputs=["待核结果"])
            action[field] = [path]
            with self.subTest(path=path, field=field), self.assertRaisesRegex(ValueError, reason):
                self.run_plan(edit("add", "object", [], entity("+1", "归档副本")), edit("add", "action", [], action))

    def test_unchanged_bindings_may_explicitly_reaffirm_unit_but_cannot_create_noop(self):
        before = evolution.inventory(self.items)
        unit = edit("modify", "property", [QTY], dict(id=QTY, unit="箱"))
        confirmations = []
        for key in (D, ACTION, METHOD, CHECK):
            side = "bindings" if key == METHOD else "reads"
            confirmations.append(edit("modify", before[key]["kind"], [key], {"id": key, side: before[key][side]}))
        with self.assertRaisesRegex(ValueError, "没有差异"):
            self.run_plan(*confirmations)
        with self.assertRaisesRegex(ValueError, "须显式复核"):
            self.run_plan(unit, *confirmations[:-1])
        plan, graph = self.run_plan(unit, *confirmations)
        self.assertEqual(graph["objects"][A]["fields"]["qty"]["unit"], "箱")
        self.assertEqual(plan["decisionSources"][D]["inputs"][QTY], [])

    def test_stale_or_altered_packet(self):
        packet = evolution.propose(self.items, [split()], [POINT])
        modified = deepcopy(self.items)
        modified[A.split(".")[0] + "fake"] = {}
        with self.assertRaisesRegex(ValueError, "本体已变化"):
            evolution.plan(modified, packet)
        packet["evidence"][0]["quote"] = "伪造"
        with self.assertRaisesRegex(ValueError, "依据已变化"):
            evolution.plan(self.items, packet)
