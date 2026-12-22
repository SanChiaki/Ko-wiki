"""Isolated learned-agent runtime. This fixture has no registered business application."""

from __future__ import annotations

import base64
import json
import os
import unittest
from copy import deepcopy
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from openpyxl import load_workbook

from kowiki.studio import center, deck, dsh, rubric, sdk, versions
from kowiki.studio.builder import definitions, repository, runs, service
from kowiki.studio.growth import author, validation
from kowiki.studio.tasks import catalog
from kowiki.tests import test_growth as fixture

TEAM = fixture.TEAM
ITEM = "business.chase"


def capability():
    schema = sdk.Catalog(
        {
            "loans": {
                "version": "1.0.0",
                "objects": {
                    "Record": {
                        "properties": {
                            "lent": {"type": "integer"},
                            "back": {"type": "integer"},
                            "delta": {"type": "integer", "label": "差额"},
                        }
                    }
                },
                "functions": [
                    {
                        "id": "balance",
                        "kind": "calculation",
                        "statement": "核对租借差额",
                        "reads": ["Record.lent", "Record.back"],
                        "returns": "Record.delta",
                    }
                ],
            }
        },
        {},
    )

    def load(entry):
        row = entry["rows"][0]
        return {"lent": int(row["lent"]), "back": int(row["back"])}

    def run(row):
        return row["lent"] - row["back"]

    return sdk.Capability(
        schema,
        sdk.Tool("loans.balance@1.0.0", "核对差额", load, run),
        "data",
        {"key": "租约"},
        {"lent": "借出", "back": "归还"},
        ("按租约汇总",),
        "核实原始流水",
        "只限一个租约",
        "借出减归还",
        "scalar",
        "sample-v1",
        lambda row, v: v == run(row),
        lambda actor, pid, scope: scope == {"key": "R1"},
        offer_to=lambda team: team == TEAM,
    )


class Demo(fixture.Fake):
    unseen = False

    def __call__(self, prompt, *, timeout):
        if "独立回放一个业务判断" in prompt:
            self.absent = (
                json.loads(prompt.split("\n材料\n")[-1])["input"]["business.loan.qty"]["value"] is None
            )
        return super().__call__(prompt, timeout=timeout)

    def answer(self, p):
        if "独立回放一个业务判断" in p:
            return {
                "status": "unknown" if self.absent else "conditional",
                "value": None,
                "reason": "尚待核对日期",
                "used": ["business.loan.qty"],
            }
        if "先按 returns" in p:
            return {
                "requests": [
                    {
                        "returns": "loans.Record.delta",
                        "capability": "loans.balance@1.0.0",
                        "reason": "核实差额",
                    }
                ],
                "gaps": [],
            }
        value = super().answer(p)
        return (
            json.loads(json.dumps(value, ensure_ascii=False).replace("R1", "R9").replace("三件", "四件"))
            if self.unseen
            else value
        )


class LearningRuntime(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.runner = Demo()
        self.spec = capability()
        self.enterContext(sdk.Registry(examples=False, capabilities=(self.spec,)).activate())
        self.enterContext(
            patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM})
        )
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.enterContext(patch.object(dsh, "run", self.runner))
        self.store = sdk.Store(self.root / "sandbox")
        self.expert = sdk.Actor("建模人", "expert", (TEAM,))
        self.assessor = sdk.Actor("独立判读", "reviewer", (TEAM,))
        self.publisher = sdk.Actor("发布演练", "publisher", (TEAM,))
        self.user_key = self.store.grant("使用演练", "author", (TEAM,))
        self.meta = self.post({"op": "create", "mode": "grow", "name": "归还复核", "team": TEAM})
        self.edit("contract", deliver="租借核对")
        for name, use, raw in [
            ("借出.csv", "pastIn", fixture.TABLE),
            ("清单.txt", "pastOut", fixture.HISTORY),
        ]:
            self.edit(
                "upload",
                name=name,
                use=use,
                case="S1",
                scope="通用",
                edition="1",
                authorized=True,
                data=base64.b64encode(raw.encode()).decode(),
            )
        for _ in range(7):
            self.edit("grow", authorized=True)
        self.edit("replyGrowth", key="chase", fields={x: "合成演练" for x in "DORA"})
        self.edit("grow", authorized=True)

    def post(self, b, actor=None):
        actor = actor or self.expert
        return service.write(self.store, b, actor, False, lambda: actor)

    def edit(self, op, **payload):
        self.meta.update(self.post({**self.meta, "op": op, **payload}))

    def load(self):
        with self.store.connection() as db:
            return repository.load(db, self.meta["id"], self.expert, False)

    def generate(self):
        return runs.generate(
            self.store,
            runs.snapshot(self.load()),
            "样例",
            [("借出.csv", fixture.TABLE.encode())],
            self.expert,
        )

    def seal_fixture(self, version):
        # Storage replay fixture only. No validation verdicts are created.
        draft = self.load()
        draft["version"] = version
        p = definitions.assemble(self.store, draft, draft["id"], draft["name"])
        draft["submission"] = {"ontology": p["selection"]["ontology"]}
        with self.store.connection(write=True) as db:
            center.freeze(db, draft, p, self.publisher, "test")
            repository.publish(db, draft, self.publisher, runs.snapshot(draft))

    def bind(self):
        s = self.load()
        card = catalog.offers(TEAM)[0]
        self.assertEqual(catalog.offers("team-other"), [])
        target = lambda kind: next(k for k, v in s["items"].items() if v["kind"] == kind)
        data = {
            "key": card["capability"],
            "pin": card["pin"],
            "question": target("question"),
            "object": target("object"),
            "why": "检查租约差额",
        }
        with self.assertRaises(ValueError):
            self.edit("bindCapability", **data)
        with self.assertRaises(ValueError):
            self.edit("bindCapability", **{**data, "pin": "changed"}, confirmed=True)
        self.edit("bindCapability", **data, confirmed=True)
        return data["key"]

    def test_release_pin_and_replay_have_no_app(self):
        self.assertEqual(self.generate()["selection"]["capabilities"], {})
        binding = self.bind()
        self.seal_fixture("1.0.0")
        payload = {
            "op": "use",
            "name": "记录甲",
            "id": self.meta["id"],
            "version": "1.0.0",
            "scope": "范围",
            "inputs": [{"name": "实际.csv", "data": base64.b64encode(fixture.TABLE.encode()).decode()}],
        }
        pid = self.post(payload, self.store.login(self.user_key))["project"]
        actor = self.store.login(self.user_key)
        original = self.store.get(pid)
        self.assertIn("bindingProfile", original)
        self.assertEqual(original["selection"]["capabilities"][binding]["columns"]["借出"], "B")
        self.assertEqual(set(catalog.allowed_specs(original, actor)), {binding})
        self.assertFalse(original["selection"].get("app"))
        self.edit("bindCapability", key=binding, remove=True)
        self.seal_fixture("1.0.1")
        body = {"mode": "preview", "version": "1.0.1", "rev": 1}
        compare = versions.upgrade(self.store, pid, body, actor, lambda: actor)
        body.update(mode="create", proof=compare["proof"], checked=True)
        project = versions.upgrade(self.store, pid, body, actor, lambda: actor)
        self.assertEqual(self.store.get(pid), original)
        newer = self.store.get(project["project"])
        self.assertEqual(newer["selection"]["capabilities"], {})
        self.assertEqual(newer["bindingProfile"], original["bindingProfile"])
        other = replace(self.spec, implementation="sample-v2")
        with sdk.Registry(examples=False, capabilities=(other,)).activate():
            self.assertFalse(catalog.allowed_specs(original, actor))
            self.assertEqual(self.store.get(pid), original)

    def test_exercise_separates_given_facts_expected_results_and_old_work(self):
        p = self.generate()
        given, answers = validation.describe(p)
        self.assertIn("business.loan.qty", given)
        key = ITEM + "/state"
        self.assertIn(key, answers)
        book = load_workbook(BytesIO(runs.probe_template(p)))
        tab = book["行为回放"]
        names = [c.value for c in tab[1]]
        tab.append(
            [
                "判据禁止入模",
                ITEM,
                key,
                "有条件",
                *[3 if col == given["business.loan.qty"]["label"] else None for col in names[4:]],
            ]
        )
        rows = runs.probe_from_sheet(p, {"tables": {tab.title: list(tab.values)}})
        other = {**rows[0], "label": "反转判据", "expected": "不适用"}
        cases = [
            *rows,
            other,
            {**other, "object": "business.loan"},
            {**other, "input": {"x": 2}},
            {**other, "input": {"business.loan.qty": "3"}},
        ]
        cases[0]["hint"] = "秘密的评分提示"
        n = len(self.runner.prompts)
        traces = validation.replay(self.store, self.load(), p, cases)
        self.assertEqual(len(self.runner.prompts) - n, 1)
        self.assertEqual(traces[0], traces[1])
        for hidden in ["判据禁止入模", "反转判据", "秘密的评分提示", "封存金标", "R1,8,5", "历史承诺"]:
            self.assertNotIn(hidden, self.runner.prompts[-1])
        task = json.loads(self.runner.prompts[-1].split("\n材料\n")[-1])
        self.assertEqual(task["input"]["business.loan.qty"]["value"], 3)
        scored = rubric.run_probes(p, cases, replays=traces)
        self.assertEqual([v["pass"] for v in scored], [True, False, False, False, False])
        brief = author.project(p)
        brief["decisions"][ITEM]["methodRefs"][0]["version"] = "2.0.0"
        with patch.object(author, "project", return_value=brief):
            validation.replay(self.store, self.load(), p, cases[:1])
        self.assertEqual(len(self.runner.prompts) - n, 2)

    def test_evidence_bound_to_page_proof_and_generated_bytes(self):
        s = self.load()
        p = self.generate()
        generated = deck.powerpoint(p)
        prompts = validation.support(p)
        key = next(iter(prompts))
        group = prompts[key]
        self.assertTrue(group["sources"] and all(r["sources"] for r in group["items"]))
        self.assertEqual(
            len({json.dumps(v, sort_keys=True) for v in group["sources"]}), len(group["sources"])
        )
        s["validation"] = {
            "basis": runs.validation_key(s),
            "id": "trial",
            "scope": "复验",
            "deck": self.store.put(s["id"], generated),
            "report": runs.put_json(self.store, s, {"sourceReview": prompts}),
        }

        def sig(vote, blob=generated):
            body = {"validation": "trial", "scope": "复验", "support": {key: vote}}
            return validation.sign(self.store, s, body, self.assessor, blob, deepcopy(prompts))

        vote = {"hash": group["hash"], "reason": "逐项核对，缺失日期不作承诺", "checked": True}
        for bad in [{**vote, "hash": "x"}, {**vote, "checked": False}, {**vote, "reason": ""}]:
            with self.assertRaises(ValueError):
                sig(bad)
        with self.assertRaises(ValueError):
            sig(vote, b"changed")
        self.assertEqual(set(sig(vote)), {i["token"] for i in group["items"]})
        self.assertTrue(any(i["status"] == "pending" for i in group["items"]))
        signed = deepcopy(prompts)
        saved = {
            "reason": "留存的来源核验",
            "by": self.assessor.name,
            "hash": group["hash"],
            "time": "2026-01-01T00:00:00Z",
        }
        signed[key]["review"] = saved
        s["validation"]["report"] = runs.put_json(self.store, s, {"sourceReview": signed})
        carried = validation.sign(
            self.store,
            s,
            {"validation": "trial", "scope": "复验"},
            self.assessor,
            generated,
            deepcopy(prompts),
        )
        self.assertEqual(carried[group["items"][0]["token"]], saved)
        prompts[key]["items"][0]["eligible"] = False
        with self.assertRaises(ValueError):
            sig(vote)

    def gold(self):
        # Fixed, independently specified fixture for R9. Never read any generated deck or output.
        from kowiki.studio.growth import pages

        project = sdk.empty("sample-reference", "租借清单")
        cover = sdk.page("cover", "对照")
        for n, (x, y, w, h, label) in enumerate(
            [
                (68, 70, 1080, 40, "技术评审稿 / 方案待核"),
                (66, 209, 1144, 161, "租借核对"),
                (69, 379, 1110, 112, "实物复核"),
                (69, 621, 1100, 40, "供内部核对，所列建议及未决条件须经业务复核"),
            ]
        ):
            sdk.add(cover, "t" + str(n), "说明", label, x, y, w, h, size=16, color=pages.WHITE)
        project["pages"] = [cover]
        project["records"]["balance"] = {
            "value": "四件",
            "label": "剩余",
            "object": None,
            "kind": "record",
            "scope": "R9",
            "parents": [],
            "logic": "9-5",
            "pending": False,
            "verified": True,
            "evidence": [],
        }
        pages._layout(
            project,
            {
                "title": "租借实物复核",
                "scope": "R9",
                "summary": "需要补证",
                "rows": [{"label": "剩余", "result": "四件", "state": "pending", "why": "核实实物"}],
                "connections": [["借方", "归还", "库房"]],
            },
            {"type": "case", "section": "分项", "entity": "R9"},
            1,
            ["balance"],
        )
        return deck.powerpoint(project)

    def audit(self, op, *, actor=None, **params):
        self.meta.update(self.post({**self.meta, "op": op, **params}, actor or self.assessor))

    def sealed_case(self):
        self.bind()
        self.edit("trial", scope="历史示例", consent=True)
        self.edit("proof", why="仅在合成流程内检查")
        for name, use, blob in [
            ("R9.csv", "blind", "租约,借出,归还\nR9,9,5\n".encode()),
            ("参考.pptx", "gold", self.gold()),
        ]:
            self.audit(
                "upload",
                name=name,
                use=use,
                case="R9",
                scope="R9",
                edition="独立",
                data=base64.b64encode(blob).decode(),
            )
        self.audit(
            "criteria",
            use="rubric",
            rows=[
                {"page": "2", "element": "r1c0", "op": "pending", "critical": True, "label": "明确缺口待核"},
                {"page": "2", "op": "contains", "expected": "四件", "label": "独立交付数量"},
            ],
        )

        def contrast(v, expected):
            return {
                "label": "对照" + str(v),
                "kind": "behavior",
                "object": ITEM,
                "input": {"business.loan.qty": v},
                "result": ITEM + "/state",
                "expected": expected,
            }

        self.audit(
            "criteria",
            use="probes",
            rows=[
                {"label": "租约定义", "kind": "object", "object": "business.loan"},
                {"label": "输入关系", "kind": "link", "start": ITEM, "end": "business.loan", "role": "input"},
                {"label": "反查关联", "kind": "question", "question": "business.need-1", "object": ITEM},
                contrast(9, "有条件"),
                contrast(None, "待补证"),
            ],
        )
        self.runner.unseen = True
        with self.assertRaises(ValueError):
            self.audit("validate", scope="R9", independent=True)
        self.audit("validate", scope="R9", independent=True, consent=True)
        return self.latest()

    def latest(self):
        s = self.load()
        return runs.get_json(self.store, s, s["validation"]["report"])

    def test_web_acceptance_to_clean_project_and_verified_capability(self):
        report = self.sealed_case()
        self.assertEqual(report["ontology"]["state"], "pass", report["ontology"]["missing"])
        self.assertNotEqual(report["delivery"]["state"], "pass")
        with self.assertRaises(ValueError):
            self.edit("submit", why="不能跳过复核")
        votes = {
            k: {"hash": v["hash"], "checked": True, "reason": "合成资料中 R9 有未归还件，未给出到期日"}
            for k, v in report["sourceReview"].items()
        }
        self.audit(
            "validate", scope="R9", independent=True, consent=True, validation=report["id"], support=votes
        )
        updated = self.latest()
        self.assertEqual(
            updated["delivery"]["state"],
            "pass",
            (updated["delivery"]["blockers"], updated["delivery"]["factors"]),
        )
        self.assertTrue(self.load()["validation"]["passed"])
        self.audit("attest", checked=True, why="合成两轨验证")
        self.edit("submit", why="合成验收")
        self.audit("approve", checked=True, why="合成演练审核")
        self.audit("publish", team=TEAM, version="1.0.0", actor=self.publisher, why="临时库角色演练")
        self.runner.unseen = False
        n = len(self.runner.prompts)
        pid = self.post(
            {
                "op": "use",
                "id": self.meta["id"],
                "version": "1.0.0",
                "name": "租借复核",
                "scope": "范围",
                "inputs": [{"name": "租约.csv", "data": base64.b64encode(fixture.TABLE.encode()).decode()}],
            },
            self.store.login(self.user_key),
        )["project"]
        self.assertNotIn("R9", str(self.runner.prompts[n:]))
        self.assertNotIn("validation", self.store.get(pid))
        actor = self.store.login(self.user_key)
        from kowiki.studio import assistant

        with patch.dict(
            os.environ, {"KOWIKI_DSH_PROJECTS": "", "KOWIKI_DSH_RELEASES": self.meta["id"] + "@1.0.1"}
        ):
            self.assertFalse(assistant.available(self.store.get(pid)))
        with patch.dict(
            os.environ, {"KOWIKI_DSH_PROJECTS": "", "KOWIKI_DSH_RELEASES": self.meta["id"] + "@1.0.0"}
        ):
            self.assertTrue(assistant.available(self.store.get(pid)))
            sdk.update_project(
                self.store,
                pid,
                {
                    "kind": "planResult",
                    "goal": "给出 R1 租约的差额",
                    "requirement": "business.need-1",
                    "authorized": True,
                    "rev": 1,
                },
                actor,
            )
        result = self.store.get(pid)
        artifact = next(iter(result.get("artifacts", {}).values()), {})
        self.assertEqual(artifact.get("value"), 3, result["workOrders"][-1]["items"])
        self.assertEqual(artifact["links"]["requirement"], "business.need-1")
        self.assertEqual(artifact["status"], "preview")
        order = result["workOrders"][-1]["items"][0]
        self.assertEqual(order["reason"], "核实差额")
        self.assertEqual(order["bindingReason"], "检查租约差额")
        self.assertTrue(all("R2" != e["value"] for e in artifact["evidence"]))
        reviewer = sdk.Actor("复核差额", "reviewer", (pid,))
        sdk.update_project(
            self.store,
            pid,
            {
                "kind": "adoptResult",
                "rev": 2,
                "key": artifact["key"],
                "receipt": artifact["receipt"],
                "digest": artifact["digest"],
                "why": "R1 的三件实物待核实",
            },
            reviewer,
        )
        final = self.store.get(pid)
        self.assertEqual(len(final["pages"]), 4)
        sdk.verify_results(final, deck.powerpoint(final))

    def test_two_history_groups_never_share_instance_keys_or_trial_inputs(self):
        from kowiki.studio.growth import bridge

        self.edit("resetGrowth", why="增加独立历史项目")
        for name, use, raw in [
            ("核对.csv", "pastIn", "租约,归还,借出\nR1,90,85\nR2,3,3\n"),
            ("第二原稿.txt", "pastOut", "本项目流水与归还记录不符，暂停处理。"),
        ]:
            self.edit(
                "upload",
                name=name,
                use=use,
                case="S2",
                scope="通用",
                edition="1",
                authorized=True,
                data=base64.b64encode(raw.encode()).decode(),
            )
        for _ in range(7):
            self.edit("grow", authorized=True)
        self.edit("replyGrowth", key="chase", fields={x: "合成演练" for x in "DORA"})
        self.edit("grow", authorized=True)
        state = self.load()
        self.assertEqual(len(state["intake"]), 1)
        session = bridge._session(self.store, state)
        result = session.inputs.run(
            [
                {"sql": "SELECT T1.B,T2.B FROM T1 JOIN T2 ON T1.A=T2.A", "id": "mix", "purpose": "非法拼接"},
                fixture.QUERY,
            ]
        )
        self.assertIn("不同项目", result["mix"]["error"])
        self.assertNotIn("rows", result["mix"])
        self.assertTrue(result["summary"]["rows"])
        with self.assertRaisesRegex(ValueError, "请选择一个历史项目"):
            self.edit("trial", scope="R1", consent=True)
        card = catalog.offers(TEAM)[0]
        choices = service.get(
            self.store,
            {"id": state["id"], "op": "sourceOptions", "key": card["capability"], "pin": card["pin"]},
            self.expert,
            False,
        )
        self.assertEqual(choices["total"], 2)
        self.assertEqual([v["sample"]["借出"]["address"] for v in choices["projects"]], ["B2", "C2"])
        binding = self.bind()
        self.assertEqual(self.load()["capabilityPins"][binding]["columns"]["借出"], ["B", "C"])
        self.edit("trial", scope="R1", historicalCase="S1", consent=True)
        attempt = self.load()["attempts"][-1]
        self.assertEqual([d["case"] for d in attempt["inputs"]], ["S1"])
        self.edit("reflectGrowth", authorized=True)
        prompt = json.loads(self.runner.prompts[-1].split("\n材料\n")[-1])
        self.assertNotIn("暂停处理", str(prompt["evidence"]["comparisons"]))
        self.assertIn("三件未归还", str(prompt["evidence"]["comparisons"]))
        self.assertEqual(len(prompt["evidence"]["headers"]), 1)

    def test_pinned_source_variants_and_case_observations(self):
        from kowiki.studio.growth import case_audit

        original = capability()
        alternate = sdk.SourceMapping("新版流水", {"key": "合同"}, {"lent": "领用", "back": "归库"})
        changed = replace(original, mappings=(alternate,))
        variants = changed.variants()
        self.assertEqual(len(variants), 2)
        self.assertIn(original.describe()["pin"], variants)
        with self.assertRaises(ValueError):
            sdk.Registry(
                examples=False,
                capabilities=(replace(original, mappings=(replace(alternate, columns={"new": "额外"}),)),),
            )
        self.bind()
        with sdk.Registry(examples=False, capabilities=(changed,)).activate():
            self.assertEqual(len(catalog.offers(TEAM)[0]["mappings"]), 2)
            self.edit("trial", scope="R1", consent=True)
            state = self.load()
            t = state["attempts"][-1]
            self.assertIn("caseIndex", t)
            self.assertEqual(case_audit.find(self.store, state["id"], t["caseIndex"], "R")["count"], 2)

            def find(v):
                return service.get(
                    self.store,
                    {"op": "caseEvidence", "id": state["id"], "key": t["id"], "entity": v},
                    self.expert,
                    False,
                )

            self.assertTrue(find("R1")["topics"])
            self.assertFalse(find("R2")["topics"])
            self.assertFalse(find("??")["matches"])
            self.assertIn("B2", str(find("R1")["observations"]))
            self.assertNotIn("B2", str(find("R2")["observations"]))
            with self.assertRaises(ValueError):
                self.edit(
                    "bindCapability",
                    **{
                        "key": changed.tool.binding,
                        "pin": list(variants)[1],
                        "question": "question-business.need-1",
                        "object": "object-business.loan",
                        "confirmed": True,
                        "why": "无匹配",
                    },
                )
        self.assertTrue(runs.trial_now(self.load()))

    def test_first_cited_judgment_and_inherited_pages_are_distinct(self):
        from kowiki.studio.growth import planning

        view = {
            "facts": {
                "row": {"parents": ["b"]},
                "a": {"object": "base", "judgment": {"status": "fact"}, "parents": []},
                "b": {"object": "derived", "judgment": {"status": "conditional"}, "parents": ["a"]},
            },
            "trace": {
                "1": {"page": 1, "direct": ["a"], "path": ["a"]},
                "2": {"page": 2, "direct": ["row"], "path": ["row", "b", "a"]},
                "3": {"page": 3, "direct": ["row", "a"], "path": ["row", "b", "a"]},
            },
        }
        usage = planning.judgment_pages(view)
        self.assertEqual(usage["a"], {"direct": [1, 3], "via": [2]})
        self.assertEqual(usage["b"], {"direct": [2, 3], "via": []})
        needs = {"scope": {"decisions": ["base"]}}
        planning.link_pages({"mappingReview": {"needs": needs}}, view, usage)
        self.assertEqual(needs["scope"]["coverage"]["directPages"], [1, 3])
        self.assertEqual(needs["scope"]["coverage"]["indirectPages"], [2])

    def test_cycles_and_only_referenced_question_paths(self):
        from kowiki.studio.growth import planning

        chain, loop = planning.order({"a": {"depends": ["b"]}, "b": {"depends": ["a"]}}, ["a"])
        self.assertEqual(chain, ["b", "a"])
        self.assertEqual(loop, ["a", "b"])
        with self.assertRaises(ValueError):
            planning.order({}, ["missing"])
        p = self.generate()
        paths = planning.trace_question(p, "business.need-1")
        self.assertEqual(paths[ITEM], [2, 3])
        self.assertIn("business.loan", paths)
        self.assertNotIn("business.memo", paths)
        for row in p["records"].values():
            if row.get("judgment"):
                row["staleBy"] = "edit"
        self.assertFalse(planning.trace_question(p, "business.need-1"))
