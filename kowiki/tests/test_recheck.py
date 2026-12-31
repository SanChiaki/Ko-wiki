"""Edit, rerun once, look only at what changed. Independent acceptance always needs a person."""

import json
import time
import unittest
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
from unittest.mock import patch

from PIL import Image

from kowiki import registry
from kowiki.agent import dsh
from kowiki.builder import gates, recheck, repository, service, workflow
from kowiki.tests import wiki_fixture as fixture
from kowiki.tests.test_page_vision import flash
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


@contextmanager
def looking(host, scope="V", seen=None):
    """The scripted model asks for the picture of one project once, then writes the same draft."""
    asked, original = [], fixture.task

    def task(data, **kwargs):
        if data["job"]["scope"] == scope and "inputs" in data["job"] and not data["events"]:
            ref, = [d["ref"] for d in data["job"]["inputs"]["catalog"]["items"] if d["ext"] == ".png"]
            return {"tool": "explore", "action": "visual", "ref": ref, "index": 1}
        if data["events"] and data["events"][-1]["tool"] == "explore":
            last = data["events"][-1]
            asked.append("读到" if last["ok"] else last["result"]["error"])
        rest = deepcopy(data)
        rest["events"] = [e for e in rest["events"] if e["tool"] != "explore"]
        return original(rest, **kwargs)

    def run(prompt, *, timeout, images=()):
        if not images:
            return host(prompt, timeout=timeout)
        if seen is not None:
            seen.extend(registry.digest(raw) for raw in images)
        _, receipt = flash(prompt, images=images, timeout=timeout)
        text = json.dumps({"observation": "合成现场照片", "uncertain": "", "zoom": []}, ensure_ascii=False)
        return text, {**receipt, "output_sha256": registry.digest(text.encode())}

    with patch.object(fixture, "task", task), patch.object(dsh, "run", run):
        yield asked


def picture(color="white"):
    stream = BytesIO()
    Image.new("RGB", (320, 240), color).save(stream, format="PNG")
    return stream.getvalue()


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

    def pictured_draft(self, asked, **choice):
        """Signed in two visits. Neither the reading nor the signature mentions pictures again."""
        self.signed_trial()
        self.audit("upload", name="现场.png", use="blind", case="V", scope="V", edition="合成验收",
                   data=fixture.encoded(picture()))
        self.assessment_inputs()
        self.audit("validate", scope="V", independent=True, consent=True, **choice)
        report = self.latest()
        self.audit("validate", scope="V", independent=True, consent=True, validation=report["id"], support={
            k: {"hash": v["hash"], "checked": True, "reason": "已核对"} for k, v in report["sourceReview"].items()})
        self.assertNotIn("witness", self.load())
        self.sign()
        self.assertEqual(len(asked), 1, "判读和签认沿用封存稿，不再调用模型")

    def test_pictures_stay_readable_through_reading_signing_and_the_next_round(self):
        with looking(self.runner) as asked:
            self.pictured_draft(asked, allowImages=True)
            self.assertIs(self.load()["validation"]["allowImages"], True)
            self.reword()
            self.edit("recheck", stage="trial", basis=self.state()["recheck"]["basis"], checked=True, consent=True)
            self.assertEqual(self.state()["recheck"]["sight"], {"pictures": True, "allowed": True})
            self.edit("recheck", stage="validate", consent=True)
            self.assertEqual(asked, ["读到", "读到"])
            self.assertIs(self.load()["validation"]["allowImages"], True)

    def test_a_refusal_is_kept_and_can_be_changed_for_the_next_round(self):
        with looking(self.runner) as asked:
            self.pictured_draft(asked)
            self.assertIn("未获读图授权", asked[0])
            self.reword()
            self.edit("recheck", stage="trial", basis=self.state()["recheck"]["basis"], checked=True, consent=True)
            self.assertEqual(self.state()["recheck"]["sight"], {"pictures": True, "allowed": False})
            self.edit("recheck", stage="validate", consent=True, allowImages=True)
            self.assertEqual(asked[1], "读到")

    def test_a_permission_given_after_the_draft_was_frozen_is_not_taken_silently(self):
        with looking(self.runner) as asked:
            self.pictured_draft(asked)
            with self.assertRaisesRegex(ValueError, "生成时没有允许识别图片"):
                self.audit("validate", scope="V", independent=True, consent=True, allowImages=True)
            self.assertIs(self.load()["validation"]["allowImages"], False)
            self.assertEqual(len(asked), 1)

    def test_an_old_report_without_the_choice_asks_before_the_model_runs(self):
        with looking(self.runner) as asked:
            self.pictured_draft(asked, allowImages=True)
            self.reword()
            self.edit("recheck", stage="trial", basis=self.state()["recheck"]["basis"], checked=True, consent=True)
            load = repository.load

            def older(*args, **kwargs):
                s = load(*args, **kwargs)
                for row in s.get("sealedRuns", []):
                    row.pop("allowImages", None)
                return s

            with patch.object(repository, "load", older):
                self.assertEqual(self.state()["recheck"]["sight"], {"pictures": True, "allowed": None})
                self.refused("请先选择是否识别", "recheck", stage="validate", consent=True)
                self.assertEqual(len(asked), 1)
                self.edit("recheck", stage="validate", consent=True, allowImages=True)
            self.assertEqual(asked, ["读到", "读到"])

    def pictured_trial(self):
        """The trial has a table and a picture. The person allowed the model to look at that picture."""
        self.wiki()
        self.build()
        self.approve_definition()
        table = "站点,需求根数,现有根数,环境\nH站,8,3,沿海\n"
        self.edit("upload", name="试做.csv", use="trial", case="T", data=fixture.encoded(table))
        self.photo("前图.png", "white")
        self.edit("trial", scope="合成试做", consent=True, allowImages=True)
        self.edit("proof", why="检查演示稿的判断与来源")

    def photo(self, name, color):
        self.edit("upload", name=name, use="trial", case="T", data=fixture.encoded(picture(color)))

    def withdraw(self, name):
        key = next(k for k, d in self.load()["docs"].items() if d["name"] == name)
        self.edit("retire", key=key, why="换一份")

    def swapped_picture(self, choice):
        """Everything up to the rerun with another picture. Returns the pictures that the model was given."""
        seen = []
        with looking(self.runner, "合成试做", seen) as asked:
            self.pictured_trial()
            self.assertEqual((asked, len(seen)), (["读到"], 1))
            self.reword()
            before = self.state()["recheck"]
            self.assertEqual((before["input"]["changed"], before["input"]["allowed"]), (False, True))
            self.withdraw("前图.png")
            self.photo("后图.png", "black")
            view = self.state()["recheck"]
            self.assertEqual({f["name"]: (f["use"], f["state"]) for f in view["input"]["files"]},
                             {"试做.csv": ("draft", "same"), "后图.png": ("draft", "added"), "前图.png": ("", "removed")})
            self.assertEqual([view["input"][k] for k in ("changed", "pictures", "allowed")], [True, True, None])
            calls, tried = len(self.runner.prompts), len(self.load()["attempts"])
            ask = {"stage": "trial", "checked": True, "consent": True}
            # Neither the page opened before the swap nor one without an answer reaches the model.
            self.refused("请核对本次改动后再重跑", "recheck", basis=before["basis"], trialImages=True, **ask)
            self.refused("请先选择是否识别试做输入", "recheck", basis=view["basis"], **ask)
            self.assertEqual((len(self.runner.prompts), len(self.load()["attempts"]), len(seen)), (calls, tried, 1))
            self.edit("recheck", basis=view["basis"], trialImages=choice, **ask)
        view = self.state()["recheck"]
        self.assertEqual((view["next"], view["trial"]["kept"]), ("sign", False))
        found = recheck.report(self.store, self.load(), "trial")
        self.assertIn("试做输入与上次签认时不同", found["notes"]["added"])
        return asked, set(seen)

    def test_a_replaced_trial_picture_stays_unread_without_a_new_permission(self):
        asked, seen = self.swapped_picture(False)
        self.assertEqual(len(seen), 1)
        self.assertIn("未获读图授权", asked[1])

    def test_a_replaced_trial_picture_is_read_only_after_the_person_allows_it(self):
        asked, seen = self.swapped_picture(True)
        self.assertEqual((asked, len(seen)), (["读到", "读到"], 2))

    def test_the_same_trial_picture_keeps_its_permission_and_the_signature(self):
        seen = []
        with looking(self.runner, "合成试做", seen) as asked:
            self.pictured_trial()
            self.reword()
            # Registered again, it is still the file that was signed.
            self.withdraw("前图.png")
            self.photo("前图.png", "white")
            view = self.state()["recheck"]
            self.assertEqual((view["input"]["changed"], view["input"]["allowed"]), (False, True))
            self.edit("recheck", stage="trial", basis=view["basis"], checked=True, consent=True)
        self.assertEqual((asked, len(set(seen))), (["读到", "读到"], 1))
        self.assertTrue(self.state()["recheck"]["trial"]["kept"])

    def table(self, name, site, need=8):
        self.edit("upload", name=name, use="trial", case="T", data=fixture.encoded(
            f"站点,需求根数,现有根数,环境\n{site},{need},3,沿海\n"))

    def questioned_trial(self):
        """A question about the old table: expectation corrected, reviewed, run again, closed and signed."""
        self.wiki()
        self.build()
        self.approve_definition()
        self.table("旧表.csv", "旧版甲站")
        self.edit("trial", scope="合成试做", consent=True)
        run = self.load()["attempts"][-1]["id"]
        shown = service.get(self.store, {"op": "attempt", "id": self.meta["id"], "key": run}, self.expert, False)
        token = next(k for k, v in shown["trace"].items() if "need" in v["path"])
        self.edit("issue", attempt=run, token=token, fact="need", cause="data", expected="9", why="取数有误")
        issue = next(iter(self.load()["issues"]))
        self.edit("amend", key=issue, expected="8", why="复查原表，应为 8")
        self.edit("decideAmend", key=issue, outcome="accept", why="已复算")
        self.edit("trial", scope="合成试做", consent=True)
        self.edit("close", key=issue, why="已重新验证")
        time.sleep(1.1)  # A signature counts only if it is later than the question, by the second.
        self.edit("proof", why="检查演示稿的判断与来源")
        return issue

    def handed_over(self, before):
        """The files in each run that the scripted model was asked to do, with the sites it could read."""
        runs = []
        for prompt in self.runner.prompts[before:]:
            if fixture.base.MARK in prompt:
                data = json.loads(prompt.split(fixture.base.MARK, 1)[1])
                if not data["events"]:
                    text = json.dumps(data["job"]["inputs"], ensure_ascii=False)
                    runs.append(([d["name"] for d in data["job"]["inputs"]["catalog"]["items"]],
                                 [site for site in ("旧版甲站", "新版乙站") if site in text]))
        return runs

    def test_the_list_names_every_file_the_model_reads_and_what_for(self):
        issue = self.questioned_trial()
        self.reword()
        # The same input answers the question as well, so nothing else is sent.
        view = self.state()["recheck"]
        self.assertEqual(view["input"]["files"], [{"name": "旧表.csv", "use": "draft", "state": "same"}])
        self.withdraw("旧表.csv")
        self.table("新表.csv", "新版乙站", 6)
        view = self.state()["recheck"]
        self.assertEqual(view["input"]["files"], [{"name": "新表.csv", "use": "draft", "state": "added"},
                                                  {"name": "旧表.csv", "use": "replay", "state": ""}])
        before = len(self.runner.prompts)
        self.edit("recheck", stage="trial", basis=view["basis"], checked=True, consent=True)
        self.assertEqual(self.handed_over(before), [(["新表.csv"], ["新版乙站"]), (["旧表.csv"], ["旧版甲站"])])
        self.assertEqual(self.load()["attempts"][-1]["replays"][issue], {"actual": "8", "passed": True})
        self.assertFalse(self.state()["recheck"]["trial"]["kept"])

    def test_a_file_under_its_old_name_and_one_out_of_use_are_told_apart(self):
        self.questioned_trial()
        self.withdraw("旧表.csv")
        self.table("中表.csv", "中间丙站")
        self.edit("trial", scope="合成试做", consent=True)
        self.edit("proof", why="换过输入，已重新核对")
        self.reword()
        # Unchanged since the signature, but the question still brings back its own table.
        view = self.state()["recheck"]
        self.assertFalse(view["input"]["changed"])
        self.assertEqual(view["input"]["files"], [{"name": "中表.csv", "use": "draft", "state": "same"},
                                                  {"name": "旧表.csv", "use": "replay", "state": ""}])
        self.withdraw("中表.csv")
        self.table("旧表.csv", "新版乙站", 6)
        view = self.state()["recheck"]
        self.assertEqual(view["input"]["files"], [{"name": "旧表.csv", "use": "draft", "state": "added"},
                                                  {"name": "旧表.csv", "use": "replay", "state": "earlier"},
                                                  {"name": "中表.csv", "use": "", "state": "removed"}])
        before = len(self.runner.prompts)
        self.edit("recheck", stage="trial", basis=view["basis"], checked=True, consent=True)
        self.assertEqual([sites for _, sites in self.handed_over(before)], [["新版乙站"], ["旧版甲站"]])

    def test_a_missing_trial_input_is_named_before_the_rerun(self):
        with looking(self.runner, "合成试做"):
            self.pictured_trial()
            self.edit("upload", name="别处.csv", use="trial", case="T2", data=fixture.encoded(
                "站点,需求根数,现有根数,环境\nJ站,2,1,内陆\n"))
            self.reword()
            view = self.state()["recheck"]
            self.assertIn("同一项目的一组输入", view["input"]["problem"])
            self.refused("同一项目的一组输入", "recheck", stage="trial", basis=view["basis"], checked=True, consent=True)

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
