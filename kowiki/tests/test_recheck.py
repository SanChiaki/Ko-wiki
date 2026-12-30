"""Edit, rerun once, look only at what changed. Independent acceptance always needs a person."""

import unittest

from kowiki.builder import gates, recheck, service, workflow
from kowiki.tests import wiki_fixture as fixture
from kowiki.tests.test_stability import element, judgment, scripted, unshown_gap


def also_workbook(action):
    if "pages" in action or "formats" in action:
        action["formats"] = ["pptx", "xlsx"]
    return action


def three_pages(action):
    """Two more pages of open conclusions. Skipping the last one, with a single item, still scores well."""
    if action.get("pages"):
        first = action["pages"][0]
        note = next(i for i in first["items"] if i["id"] == "note")
        for n, (title, texts) in enumerate(fixture.PARTS, 2):
            action["pages"].append({**first, "id": f"p{n}", "title": title, "items": [
                {**note, "id": f"n{n}{i}", "box": [60, 120 + 90 * i, 1120, 82], "text": text}
                for i, text in enumerate(texts)]})
    return action


class Recheck(fixture.Workshop):
    def signed_trial(self):
        self.wiki()
        self.build()
        self.approve_definition()
        self.edit("trial", scope="合成试做", consent=True)
        self.edit("proof", why="检查演示稿的判断与来源")

    def signed_draft(self):
        """Everything a person signs before release, on synthetic material."""
        self.signed_trial()
        self.assessment_inputs()
        self.audit("validate", scope="V", independent=True, consent=True)
        self.sign()

    def sign(self, pages=None, **fields):
        report = self.latest()
        self.audit("signoff", checked=True, why="已核对独立性与边界", consent=True, validation=report["id"],
                   support={k: {"hash": v["hash"], "checked": True, "reason": "未提交证明，不应断定可利旧"}
                            for k, v in report["sourceReview"].items() if pages is None or k in pages}, **fields)

    def reword(self, text="核定可以利旧的数量"):
        items = self.load()["items"]
        key = next(k for k, v in items.items() if v["kind"] == "action")
        self.edit("change", key=key, editAs="wording", title=items[key]["title"], body=text, why="说清楚")
        change = next(k for k, c in self.load()["changes"].items() if c["status"] == "pending")
        self.edit("review", key=change, outcome="merge", why="同意")

    def state(self, *, validation=False):
        section = {"section": "validation"} if validation else {}
        return service.get(self.store, {"op": "detail", "id": self.meta["id"], **section}, self.expert, False)

    def rerun(self, change=lambda a: a):
        with scripted(change):
            self.edit("recheck", stage="trial", basis=self.state()["recheck"]["basis"], checked=True, consent=True)
        return self.state()["recheck"]

    def refused(self, words, op, **fields):
        with self.assertRaisesRegex(ValueError, words):
            self.edit(op, **fields)

    def test_a_gap_or_a_file_that_no_page_shows_still_ends_the_signature(self):
        self.signed_trial()
        self.reword()
        view = self.rerun(unshown_gap)
        self.assertEqual((view["next"], view["trial"]["state"], view["trial"]["kept"]), ("sign", "changed", False))
        found = recheck.report(self.store, self.load(), "trial")
        self.assertEqual([(d["after"], d["kinds"]) for d in found["decisions"]], [("接地电阻未测 · 没有测试记录", ["gap"])])
        self.edit("proof", why="已知接地电阻未测")
        # The reverse is news as well: a known gap that silently went away.
        self.reword("核定可用的数量")
        view = self.rerun()
        self.assertEqual((view["next"], view["trial"]["kept"]), ("sign", False))
        found = recheck.report(self.store, self.load(), "trial")
        self.assertEqual([(d["before"], d["after"]) for d in found["decisions"]], [("接地电阻未测 · 没有测试记录", "")])
        self.edit("proof", why="接地电阻已另行处理")
        # The run itself decides what it hands over unless the contract fixes the formats.
        self.reword("核定可沿用的数量")
        view = self.rerun(also_workbook)
        self.assertEqual(self.load()["attempts"][-1]["deliveryPlan"]["formats"], ["pptx", "xlsx"])
        self.assertEqual((view["next"], view["trial"]["kept"]), ("sign", False))
        found = recheck.report(self.store, self.load(), "trial")
        self.assertEqual([(d["label"], d["before"], d["after"], d["kinds"]) for d in found["decisions"]],
                         [("交付文件", "PPTX", "PPTX、XLSX", ["files"])])

    def test_one_unread_page_blocks_the_signature_the_review_and_the_release(self):
        with scripted(three_pages):
            self.signed_trial()
            self.assessment_inputs(parts=fixture.PARTS)
            self.audit("validate", scope="V", independent=True, consent=True)
            report = self.latest()
            pages = sorted(report["sourceReview"], key=lambda k: report["sourceReview"][k]["page"])
            self.assertEqual([len(report["sourceReview"][k]["items"]) for k in pages], [2, 4, 1])
            self.sign(pages[:2])
            told = self.meta["message"]
            s = self.load()
            self.assertEqual((s["validation"]["passed"], s["validation"]["delivery"]["unreviewed"]), (True, 1))
            self.assertNotIn("witness", s)
            self.assertIn("还有 1 页来源没有核对", told)
            state = self.state()
            self.assertFalse(state["gates"]["canAttestReport"])
            self.assertTrue(state["gates"]["needsReading"])
            self.assertEqual(state["recheck"]["next"], "signoff")
            with self.assertRaisesRegex(ValueError, "未通过独立验收"):
                self.audit("attest", checked=True, why="只看了前两页")
            # A signature given before this rule existed does not carry an unread page to release.
            old = {**s, "witness": {"by": "甲", "report": s["validation"]["id"], "why": "旧签认"}}
            self.assertFalse(gates.ready(old))
            for op in ("submit", "approve", "publish"):
                status = {"submit": "draft", "approve": "review", "publish": "approved"}[op]
                with self.subTest(op), self.assertRaisesRegex(ValueError, "还有 1 页来源没有核对"):
                    workflow._seal(None, {**old, "status": status}, {"op": op, "why": "送审"}, self.assessor, None)
            # Pages read earlier stay read. Only the last one is left.
            self.sign(pages[2:])
        s = self.load()
        self.assertEqual((s["validation"]["delivery"]["unreviewed"], s["witness"]["by"]), (0, self.assessor.name))
        self.edit("submit", why="固定合成版本")

    def test_an_edit_that_changes_nothing_in_the_draft_keeps_the_trial_signature_only(self):
        self.signed_draft()
        before = self.load()
        self.assertIsNone(self.state()["recheck"]["next"])
        self.reword()
        view = self.state()["recheck"]
        self.assertEqual(view["next"], "trial")
        self.assertEqual([(r["title"], r["fields"]) for r in view["changes"]],
                         [("核实", [{"field": "说明", "before": "核定利旧量", "after": "核定可以利旧的数量"}])])
        self.refused("核对本次改动", "recheck", stage="trial", basis=view["basis"], consent=True)
        self.refused("核对本次改动", "recheck", stage="trial", basis="旧清单", checked=True, consent=True)
        self.refused("允许模型", "recheck", stage="trial", basis=view["basis"], checked=True)

        view = self.rerun()
        proof = self.load()["proof"]
        self.assertEqual(proof["kept"]["trial"], before["proof"]["id"])
        self.assertEqual({k: proof[k] for k in ("by", "time", "why")}, {k: before["proof"][k] for k in ("by", "time", "why")})
        self.assertEqual((view["trial"]["state"], view["next"]), ("same", "validate"))

        self.edit("recheck", stage="validate", consent=True)
        s = self.load()
        self.assertNotIn("witness", s)
        self.assertFalse(s["validation"]["passed"], "没有人签认之前不能算通过")
        self.assertNotIn("validation", self.state()["recheck"], "独立验收的对照只在验收页给出")
        self.assertEqual(self.state(validation=True)["recheck"]["validation"]["state"], "same")
        self.sign()
        self.assertEqual(self.load()["witness"]["by"], self.assessor.name)
        self.assertIsNone(self.state()["recheck"]["next"])
        self.edit("submit", why="固定合成版本")
        self.audit("approve", checked=True, why="仅限合成验证")
        self.post({**self.meta, "op": "publish", "version": "1.0.0", "team": fixture.TEAM, "why": "合成发布"}, self.publisher)
        self.assertEqual(self.load()["status"], "published")

    def test_any_difference_goes_back_to_the_person(self):
        self.signed_draft()
        self.reword()
        rows = {"结论": judgment(value="不宜利旧"), "缺口": judgment(why="缺许可或适用依据"),
                "只换说法": element("reason", text="请补充检测证明和客户许可")}
        for name, change in rows.items():
            with self.subTest(name):
                view = self.rerun(change)
                self.assertEqual(view["next"], "sign")
                self.assertNotIn("proof", self.load())
                found = service.get(self.store, {"op": "recheck", "id": self.meta["id"], "part": "trial"}, self.expert, False)
                self.assertEqual(found["state"], "reworded" if name == "只换说法" else "changed")
                self.refused("草稿状态已变化", "recheck", stage="validate", consent=True)
                self.reword("核定利旧数量，第 " + name + " 次")
        # An unsigned rerun is never the baseline. The original comes back, so its signature holds.
        self.assertEqual(self.rerun()["next"], "validate")

    def test_a_kept_signature_never_becomes_the_next_baseline(self):
        self.signed_draft()
        original = self.load()["proof"]["id"]
        for text in ("核定可以利旧的数量", "核定能利旧的数量"):
            self.reword(text)
            self.rerun()
            self.assertEqual(self.load()["proof"]["kept"]["trial"], original)
        self.assertEqual([r["fields"][0]["before"] for r in self.state()["recheck"]["changes"]], ["核定利旧量"])

    def test_a_reported_fault_voids_the_baseline(self):
        self.signed_draft()
        trial = self.load()["attempts"][-1]
        self.edit("issue", attempt=trial["id"], variant="", token="p1/survey", fact="need", expected="9", cause="data",
                  why="取数有误")
        self.assertIsNone(self.state()["recheck"])

    def test_new_acceptance_material_needs_a_new_statement(self):
        self.signed_draft()
        self.audit("criteria", use="rubric", rows=[
            {"page": "1", "element": "note", "op": "pending", "critical": True, "label": "缺证明不能断定数量"}])
        self.assertEqual(self.state()["recheck"]["next"], "start")
        self.refused("草稿状态已变化", "recheck", stage="validate", consent=True)

    def test_drafts_signed_before_this_feature_still_open(self):
        self.signed_draft()
        s = self.load()
        for key in ("signed", "witnessed"):
            s.pop(key)
        for run in s["sealedRuns"]:
            run.pop("materials")
        with self.store.connection() as db:
            self.assertIsNone(recheck.view(db, s, self.expert)["next"])
            s.pop("proof")
            self.assertIsNone(recheck.view(db, s, self.expert))

    def test_signing_reports_what_still_blocks(self):
        self.signed_draft()
        self.reword()
        self.rerun()
        self.edit("recheck", stage="validate", consent=True)
        self.audit("signoff", checked=True, why="先存一部分", consent=True, validation=self.latest()["id"], support={})
        self.assertNotIn("witness", self.load())


def load_tests(loader, _tests, _pattern):
    """The fixture carries tests of its own. Run only the ones defined here."""
    return unittest.TestSuite(Recheck(name) for name in vars(Recheck) if name.startswith("test_"))
