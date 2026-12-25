"""The semantic action card has no implementation text or implicit bindings."""

from copy import deepcopy
from unittest import TestCase

from kowiki.agent import projection
from kowiki.agent.authoring.induction import catalog
from kowiki.agent.reading import action_text, field_labels, prose, reading


class ActionReading(TestCase):
    def test_action_fields_and_decision_evidence_do_not_leak_between_siblings(self):
        graph = {
            "objects": {
                "a.batch": {"label": "盘点批次", "properties": {
                    "qty": {"label": "数量", "unit": "件"}, "state": {"label": "状态"},
                }},
                "b.note": {"label": "复核单", "properties": {"state": {"label": "状态"}}},
            },
            "functions": {
                "a.gate": {"kind": "check", "statement": "数量大于零", "reads": ["a.batch.qty"]},
                "a.bound": {"kind": "check", "statement": "qty=1", "reads": ["a.batch.state"]},
            },
            "actions": {
                "a.submit": {
                    "label": "提交", "does": "有差异时提交",
                    "reads": ["a.batch.qty"], "criteria": ["a.gate"], "uses": ["a.batch"],
                    "edits": ["b.note.state"], "creates": ["b.note"],
                },
                "a.hold": {"label": "暂缓", "only_outputs": True, "outputs": ["待核清单"],
                           "reads": ["a.batch.未登记的属性"]},
            },
        }
        agent = {"decisions": {"a.review": {
            "actions": list(graph["actions"]), "functions": ["a.bound"], "description": "核对状态",
        }}}
        snapshot = deepcopy((graph, agent))
        view = reading(graph, agent)
        submit, hold = view["actions"].values()
        self.assertEqual(submit["checks"], ["数量大于零"])
        self.assertEqual(submit["reads"], [
            {"owner": "a.batch", "object": "盘点批次", "property": "数量", "unit": "件", "result": False}
        ])
        self.assertEqual(submit["edits"][0]["object"], "复核单")
        self.assertEqual(submit["edits"][0]["property"], "状态")
        self.assertEqual(submit["creates"][0]["property"], "")
        self.assertEqual(hold["reads"], [])
        self.assertTrue(hold["onlyOutputs"])
        self.assertFalse(hold["edits"] or hold["creates"] or hold["results"])
        context = view["actionContext"]["a.review"]
        self.assertEqual([r["property"] for r in context["reads"]], ["状态"])
        self.assertNotIn("qty=1", str(view))
        self.assertEqual((graph, agent), snapshot)

    def test_annotated_action_compiles_and_round_trips_without_write_permission(self):
        base = {"objects": [
            {"id": "item", "identity": "编号", "label": "物品", "description": "台账",
             "fields": {"qty": ["数量", "integer", "件"]}},
            {"id": "note", "identity": "单号", "label": "复核单", "description": "结论",
             "fields": {"reason": ["原因", "string"]}},
        ], "relations": []}
        action = {"label": "复核", "does": "数量不足时标记待核", "outputs": ["复核单"],
                  "reads": ["item.qty"], "result_fields": ["review.state", "note.reason"]}
        decision = {
            "id": "review", "label": "是否复盘", "goal": "确认缺口", "method": "核对计量口径",
            "fields": {"state": ["结论", "string"]}, "inputs": ["item"], "outputs": ["note"],
            "depends": [], "functions": [], "actions": [action],
        }
        module = dict(catalog(base, [decision]), version="1.0.0")
        project = projection.separate_decisions({
            "modules": {"business": deepcopy(module)}, "selection": {}, "questions": {},
            "methods": {}, "name": "复核", "guidance": "核实后提交",
        })
        self.assertEqual(projection.reference_modules(project)["business"], module)
        graph, agent = projection.definition_views(project)
        key = "business.review-a1"
        detail = reading(graph, agent)["actions"][key]
        self.assertEqual(detail["reads"][0]["property"], "数量")
        self.assertEqual([(x["object"], x["property"], x["result"]) for x in detail["results"]],
                         [("是否复盘", "结论", True), ("复核单", "原因", False)])
        self.assertTrue(detail["onlyOutputs"])
        self.assertFalse(detail["edits"] or detail["creates"])
        self.assertEqual(detail, reading(projection.portable_graph(project), {})["actions"][key])
        for field, path in (("reads", "item.unknown"), ("reads", "note.reason"),
                            ("result_fields", "review.unknown"), ("result_fields", "item.qty")):
            with self.subTest(field=field, path=path), self.assertRaises(ValueError):
                catalog(base, [dict(decision, actions=[{**action, field: [path]}])])

    def test_reading_preserves_real_wording_and_does_not_expose_the_engine(self):
        row = {
            "label": "请求复核",
            "does": "核对 batch_key 和批次标识，将差异交给负责人。",
            "applies_when": ["凭证不完整", "凭证不完整"],
            "exceptions": ["已撤销的单据"],
            "outputs": ["任务清单", "owner.queue"],
            "criteria": ["internal.check"],
            "statement": "应隐藏的策略",
        }
        graph = {
            "objects": {
                "main.batch": {"properties": {"batch_key": {"label": "批次编号"}}}
            },
            "functions": {"internal.check": {"statement": "应隐藏的判断"}},
            "actions": {"notify": row},
        }
        before = deepcopy(graph)
        got = reading(graph, {"decisions": {"choose": {"description": "是否需要复核"}}})
        action = got["actions"]["notify"]
        self.assertEqual(
            action["description"], "核对 批次编号 和批次标识，将差异交给负责人。"
        )
        self.assertEqual(action["conditions"], ["凭证不完整"])
        self.assertEqual(action["exceptions"], ["已撤销的单据"])
        self.assertEqual(action["outputs"], ["任务清单"])
        self.assertNotIn("应隐藏", str(got))
        self.assertNotIn("internal", str(got))
        self.assertEqual(graph, before)

    def test_only_unambiguous_numeric_comparisons_are_read_as_business_thresholds(self):
        row = {
            "label": "补发通知",
            "does": "等待天数≥5且剩余时间 < 2小时时，补发通知。",
        }
        self.assertEqual(
            action_text(row)["description"],
            "等待天数不低于5且剩余时间小于2小时时，补发通知。",
        )
        self.assertEqual(prose("比例<=3.5%时保留"), "比例不高于3.5%时保留")
        self.assertFalse(prose("x >= 2"))
        self.assertFalse(prose("容量 >= sum(count)"))
        self.assertFalse(prose("容量 >= 2*n"))
        self.assertFalse(prose("容量 >= 2+5"))
        self.assertFalse(prose("申请量<可用量"))

    def test_legacy_assignment_keeps_only_independently_stated_condition_and_title(
        self,
    ):
        row = {"label": "登记缺口", "does": "库存不足时登记D=N-S件"}
        action = action_text(row)
        self.assertEqual(action["description"], "库存不足时，登记缺口")
        self.assertTrue(action["needsWording"])
        self.assertNotIn("N-S", str(action))
        self.assertEqual(row["does"], "库存不足时登记D=N-S件")
        for extra in ["，清仓除外", "；库存为负时需审批", "。另有其他要求"]:
            self.assertFalse(
                action_text({**row, "does": row["does"] + extra})["description"]
            )

    def test_portable_projection_has_plain_property_names(self):
        graph = {
            "objects": {"demo.order": {"properties": {"batch_id": "批次编号"}}},
            "actions": {"check": {"label": "核对", "does": "检查 batch_id"}},
        }
        self.assertEqual(
            reading(graph, {})["actions"]["check"]["description"], "检查 批次编号"
        )

    def test_ambiguous_names_and_formulas_are_never_guessed_or_decoupled_from_conditions(
        self,
    ):
        labels = field_labels(
            [
                ("demo.one", {"properties": [{"key": "doc_key", "label": "合同编号"}]}),
                ("demo.two", {"properties": [{"key": "doc_key", "label": "凭证编号"}]}),
            ]
        )
        self.assertEqual(prose("核对 demo.one.doc_key", labels), "核对 合同编号")
        for body in (
            "若 doc_key 缺失就重查",
            "命中则取min(A,B)",
            "数量 = a+b",
            "when a > 3",
            "a*b",
            "按需补发B-A件",
            "补足B−A",
            "doc_key/2",
        ):
            card = action_text({"title": "补查", "body": body}, labels)
            self.assertTrue(card["needsWording"])
            self.assertFalse(card["description"])
        self.assertEqual(
            prose("只处理 AC/DC 柜，3-5 台需复查"), "只处理 AC/DC 柜，3-5 台需复查"
        )
        self.assertEqual(prose("核对 DC-02 和 T-100"), "核对 DC-02 和 T-100")
        self.assertEqual(
            prose("两侧都满足要求后才允许复用。"), "两侧都满足要求后才允许复用。"
        )
