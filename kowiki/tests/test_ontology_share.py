"""The shared ontology core, without a workspace, an account or a model."""

from __future__ import annotations

import unittest
from copy import deepcopy

from kowiki.agent.authoring import cards, induction
from kowiki.agent.authoring import ontology_share as share
from kowiki.agent.authoring.evolution import inventory


def record(label, identity="编号", **fields):
    return {"label": label, "identity": identity, "description": label + "的含义", "properties": {
        k: {"label": v[0], "type": v[1], "unit": v[2], "description": ""} for k, v in fields.items()}}


SITE = share.content({
    "objects": {"site": record("站点", "站号", qty=("现有根数", "integer", "根"), place=("环境", "string", "")),
                "plan": record("工程量", "方案号", state=("利旧判断", "string", ""))},
    "relations": [{"from": "plan", "to": "site", "label": "对应"}]})
DECISION = {"id": "reuse", "label": "哪些可以利旧", "goal": "核定利旧量", "fields": {}, "inputs": ["site"],
            "outputs": ["plan"], "depends": [], "method": "按环境核实。证据不足待核。",
            "functions": [{"label": "核量", "kind": "check", "statement": "数量非负", "reads": ["site.qty"]}],
            "actions": [{"label": "核实", "does": "核定利旧量", "outputs": ["工程量"], "reads": ["site.qty"],
                         "result_fields": ["plan.state"]}], "evidence": []}


def agent(base=None, decisions=(DECISION,)):
    skills = {"base": base or share.seed(SITE), "decisions": list(decisions), "guidance": "缺许可须追问"}
    return cards.from_project(induction.application(skills, "改造方案"))


def objects(items):
    return {c["key"]: c for c in items.values() if c["kind"] == "object"}


def changed(plan):
    return {(row["op"], row["id"]) for row in plan["changes"]}


class Content(unittest.TestCase):
    def test_only_business_definitions_leave_an_agent(self):
        items = agent()
        data = share.extract(items, ["business.site", "business.plan"])
        self.assertEqual(data, SITE)
        self.assertNotIn("利旧量", str(data))
        self.assertEqual(share.extract(items, ["site"])["relations"], [])
        with self.assertRaisesRegex(ValueError, "已有的对象"):
            share.extract(items, ["reuse"])

    def test_unknown_or_ambiguous_definitions_are_refused(self):
        def broken(message, edit):
            data = deepcopy(SITE)
            edit(data)
            with self.subTest(message), self.assertRaisesRegex(ValueError, message):
                share.content(data)

        broken("未知字段", lambda d: d["objects"]["site"].update(evidence="H站原文"))
        broken("对象重名", lambda d: d["objects"]["plan"].update(label="站点"))
        broken("同名属性", lambda d: d["objects"]["site"]["properties"]["place"].update(label="现有根数"))
        broken("关系重复", lambda d: d["relations"].append(d["relations"][0]))
        broken("不同对象", lambda d: d["relations"].append({"from": "site", "to": "room", "label": "包含"}))
        broken("标识无效", lambda d: d["objects"].update({"a.b": record("其他")}))
        with self.assertRaises(ValueError):
            share.content({"objects": {}})

    def test_edits_are_explicit_and_removing_an_object_removes_its_relations(self):
        room = share.amend(SITE, [
            {"op": "set", "id": "object:room", "body": {"label": "机房", "identity": "房号", "description": "设备间"}},
            {"op": "set", "id": "property:room.size", "body": {"label": "面积", "type": "number", "unit": "平方米"}},
            {"op": "set", "id": "relation:", "body": {"from": "site", "to": "room", "label": "包含"}}])
        rows = share.diff(SITE, room)
        self.assertEqual([r["op"] for r in rows], ["add"] * 3)
        self.assertFalse(share.breaking(rows))
        less = share.amend(room, [{"op": "delete", "id": "object:room"}])
        self.assertEqual(less, SITE)
        self.assertTrue(share.breaking(share.diff(room, less)))
        renamed = share.amend(SITE, [{"op": "set", "id": next(r["id"] for r in share.listing(SITE) if r["kind"] == "relation"),
                                      "body": {"label": "服务于"}}])
        self.assertEqual([r["op"] for r in share.diff(SITE, renamed)], ["delete", "add"])
        for edit in ({"op": "delete", "id": "property:site.none"}, {"op": "set", "id": "object:site", "body": {"note": "x"}},
                     {"op": "set", "id": "decision:reuse", "body": {"label": "x"}}):
            with self.assertRaises(ValueError):
                share.amend(SITE, [edit])

    def test_a_suggestion_on_an_old_version_keeps_later_edits_or_is_returned(self):
        mine = share.amend(SITE, [{"op": "set", "id": "property:site.owner", "body": {"label": "归属", "type": "string"}}])
        theirs = share.amend(SITE, [{"op": "set", "id": "property:site.qty", "body": {"unit": "条"}}])
        both = share.merge(SITE, mine, theirs)
        self.assertEqual({r["id"] for r in share.diff(SITE, both)}, {"property:site.owner", "property:site.qty"})
        other = share.amend(SITE, [{"op": "set", "id": "property:site.qty", "body": {"unit": "米"}}])
        with self.assertRaisesRegex(ValueError, "另行修改.*现有根数"):
            share.merge(SITE, other, theirs)


class Reference(unittest.TestCase):
    def test_an_agent_extends_but_never_redefines(self):
        items = agent({"objects": [*share.seed(SITE)["objects"],
                                   {"id": "permit", "label": "许可", "identity": "证号", "description": "客户许可",
                                    "fields": {"valid": ["有效", "boolean", ""]}}],
                       "relations": [["plan", "对应", "site"], ["permit", "针对", "site"]]})
        card = objects(items)["business.site"]
        card["properties"].append({"key": "field-a", "label": "海拔", "type": "number", "unit": "米", "description": ""})
        share.check(items, SITE)
        self.assertEqual([r["title"] for r in share.extensions(items, SITE)], ["站点 · 海拔", "许可", "许可 针对 站点"])
        for change, message in (
            (lambda c: c.update(title="局点"), "名称已改变"),
            (lambda c: c.update(body="另一种边界"), "含义已改变"),
            (lambda c: c["properties"].pop(0), "缺少共用属性"),
            (lambda c: c["properties"][0].update(unit="条"), "已改变"),
            (lambda c: c["properties"][-1].update(label="环境"), "请直接使用"),
        ):
            edited = deepcopy(items)
            change(objects(edited)["business.site"])
            with self.subTest(message), self.assertRaisesRegex(ValueError, message + ".*修改建议"):
                share.check(edited, SITE)
        twin = deepcopy(items)
        objects(twin)["business.permit"]["title"] = "站点"
        with self.assertRaisesRegex(ValueError, "已在共用本体中"):
            share.check(twin, SITE)
        alone = {k: v for k, v in items.items() if not (v["kind"] == "relation" and v["title"] == "对应")}
        with self.assertRaisesRegex(ValueError, "缺少共用关系"):
            share.check(alone, SITE)

    def test_a_suggestion_carries_only_the_chosen_extension(self):
        items = agent({"objects": [*share.seed(SITE)["objects"],
                                   {"id": "permit", "label": "许可", "identity": "证号", "description": "客户许可", "fields": {}}],
                       "relations": [["plan", "对应", "site"], ["permit", "针对", "site"]]})
        edge = next(c["id"] for c in items.values() if c["kind"] == "relation" and c["title"] == "针对")
        offered = share.proposal(items, SITE, ["business.permit", edge])
        self.assertEqual([r["title"] for r in share.diff(SITE, offered)], ["许可", "许可 针对 站点"])
        with self.assertRaisesRegex(ValueError, "不同对象"):
            share.proposal(items, SITE, [edge])
        with self.assertRaisesRegex(ValueError, "自己补充"):
            share.proposal(items, SITE, ["business.site"])

    def test_learning_receives_shared_definitions_and_adds_only_its_own(self):
        extra = {"objects": [{"id": "site", "fields": {"owner": ["归属", "string", ""]}},
                             {"id": "permit", "label": "许可", "identity": "证号", "description": "许可", "fields": {}}],
                 "relations": [["permit", "针对", "site"]]}
        base = share.combine(SITE, extra)
        share.guard(base, SITE)
        self.assertEqual([o["id"] for o in base["objects"]], ["site", "plan", "permit"])
        self.assertIn("owner", base["objects"][0]["fields"])
        self.assertEqual(share.combine(SITE, {"objects": [], "relations": []}), share.seed(SITE))
        for row in ({"id": "place2", "label": "站点", "fields": {}}, {"id": "site", "fields": {"qty": ["数量", "integer", "根"]}},
                    {"id": "site", "fields": {"env": ["环境", "string", ""]}}):
            with self.assertRaises(ValueError):
                share.combine(SITE, {"objects": [row], "relations": []})
        base["objects"][0]["label"] = "局点"
        with self.assertRaisesRegex(ValueError, "不能改写"):
            share.guard(base, SITE)

    def test_field_notes_survive_the_learning_format(self):
        data = deepcopy(SITE)
        data["objects"]["site"]["properties"]["place"]["description"] = "沿海或内陆"
        data["relations"][0]["qualification"] = "一个方案对应一个站点"
        data = share.content(data)
        p = induction.application({"base": share.seed(data), "decisions": [DECISION], "guidance": "x"}, "目标")
        share.check(cards.from_project(share.annotate(p, data)), data)

    def test_a_registered_study_detects_altered_definitions(self):
        manifest = share.register(SITE)
        self.assertEqual(share.registered(manifest), SITE)
        self.assertIsNone(share.registered({}))
        manifest["sharedOntology"]["content"]["objects"]["site"]["label"] = "局点"
        with self.assertRaisesRegex(ValueError, "已变化"):
            share.registered(manifest)


class ChangeVersion(unittest.TestCase):
    def test_unchanged_first_reference_touches_nothing(self):
        items = agent()
        plan = share.rebase(items, None, SITE)
        self.assertEqual(plan["items"], items)
        self.assertEqual(plan["changes"], [])

    def test_additions_and_a_new_unit_name_the_rules_to_recheck(self):
        items = agent()
        new = share.amend(SITE, [
            {"op": "set", "id": "property:site.qty", "body": {"unit": "条"}},
            {"op": "set", "id": "object:room", "body": {"label": "机房", "identity": "房号", "description": "设备间"}},
            {"op": "set", "id": "relation:", "body": {"from": "site", "to": "room", "label": "包含"}}])
        plan = share.rebase(items, SITE, new)
        share.check(plan["items"], new)
        self.assertEqual({(op, key.split("-")[0]) for op, key in changed(plan)},
                         {("modify", "business.site.qty"), ("add", "business.room"), ("add", "relation")})
        self.assertEqual((plan["affected"]["after"], plan["recheck"]), (["business.reuse"], ["business.reuse"]))
        self.assertEqual({n["title"] for n in plan["notes"] if n["op"] == "recheck"}, {"核量", "核实"})
        # The judgement itself is untouched, and going back restores every definition.
        back = share.rebase(plan["items"], new, SITE)
        self.assertEqual(inventory(back["items"]), inventory(items))

    def test_an_unrelated_addition_affects_no_judgement(self):
        new = share.amend(SITE, [{"op": "set", "id": "object:room",
                                  "body": {"label": "机房", "identity": "房号", "description": "设备间"}}])
        self.assertEqual(share.rebase(agent(), SITE, new)["affected"], {"before": [], "after": []})
        # A new neighbour is worth showing, but it changes no definition that the judgement relies on.
        beside = share.amend(new, [{"op": "set", "id": "relation:", "body": {"from": "site", "to": "room", "label": "包含"}}])
        plan = share.rebase(agent(), SITE, beside)
        self.assertEqual((plan["affected"]["after"], plan["recheck"]), (["business.reuse"], []))

    def test_a_withdrawn_definition_in_use_becomes_the_agents_own(self):
        items = agent()
        new = share.amend(SITE, [{"op": "delete", "id": "property:site.qty"}, {"op": "delete", "id": "property:site.place"}])
        plan = share.rebase(items, SITE, new)
        self.assertEqual(changed(plan), {("delete", "business.site.place")})
        self.assertEqual([n["title"] for n in plan["notes"]], ["站点 · 现有根数"])
        self.assertEqual([r["title"] for r in share.extensions(plan["items"], new)], ["站点 · 现有根数"])
        gone = share.rebase(items, SITE, share.amend(SITE, [{"op": "delete", "id": "object:site"}]))
        self.assertIn("business.site", objects(gone["items"]))
        self.assertEqual({n["op"] for n in gone["notes"]}, {"keep"})

    def test_the_agents_own_twin_is_merged_and_its_references_follow(self):
        own = {"objects": [{"id": "loc", "label": "站点", "identity": "编号", "description": "自学的定义",
                            "fields": {"n": ["现有根数", "integer", "根"], "h": ["海拔", "number", "米"]}},
                           {"id": "out", "label": "加固表", "identity": "表号", "description": "结论", "fields": {"s": ["结论", "string"]}}],
               "relations": [["out", "说明", "loc"]]}
        decision = {**DECISION, "id": "fix", "label": "是否加固", "inputs": ["loc"], "outputs": ["out"], "actions": [],
                    "functions": [{"label": "核量", "kind": "check", "statement": "数量非负", "reads": ["loc.n"]}]}
        plan = share.rebase(agent(own, [decision]), None, SITE)
        items = plan["items"]
        self.assertEqual(plan["migrations"]["business.loc"], ["business.site"])
        self.assertEqual(items["function-business.fix-f1"]["reads"], ["site.qty"])
        self.assertCountEqual([r["title"] for r in share.extensions(items, SITE)], ["站点 · 海拔", "加固表", "加固表 说明 站点"])
        other = deepcopy(own)
        other["objects"][0]["fields"]["n"][2] = "米"
        blocked = share.preview(agent(other, [decision]), None, SITE)
        self.assertIn("类型或单位不同", blocked["blocked"])

    def test_a_shared_id_never_overwrites_a_judgement(self):
        clash = share.content({"objects": {"reuse": record("复用登记")}})
        self.assertIn("相同标识", share.preview(agent(), None, clash)["blocked"])

    def test_edited_shared_definitions_block_the_move(self):
        items = agent()
        objects(items)["business.site"]["title"] = "局点"
        self.assertIn("已改变", share.preview(items, SITE, share.amend(
            SITE, [{"op": "set", "id": "property:site.qty", "body": {"unit": "条"}}]))["blocked"])


if __name__ == "__main__":
    unittest.main()
