"""Synthetic evidence with no required option, threshold, provider or live project."""

from __future__ import annotations

import base64
import json
import subprocess
import sys
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from kowiki import sdk
from kowiki.agent import definition, dsh
from kowiki.agent.authoring import option_study, progressive as study
from kowiki.builder import harness_changes, materials, run_history, runs, service
from kowiki.builder import study as previous_study
from kowiki.registry import digest
from kowiki.sources import fingerprint
from kowiki.tests import test_harness as harness
from kowiki.tests.test_alternatives import coupled, submit, try_one
from kowiki.tests.test_bound_delivery import INPUT, RECORD
from kowiki.tests.test_historical_reference import GROSS, NET, QUOTE, READING, start
from kowiki.tests.test_knowledge import material, reply as knowledge_reply
from kowiki.tests.test_option_decisions import advance
from kowiki.workspace import agent_host, learning
from kowiki.workspace.store import Forbidden


def prepare(rows=None, agent="a" * 64):
    source = {"event": "私有线索", "revision": "某版", "location": "内部地址",
              "text": "本系列未上传显示空白，零读数才写零。"}
    return study.prepare(agent=agent, scope="试做", goal="解释术语", audience="3" * 64,
                         sources=[source] if rows is None else rows)


def ask(packet, answer):
    raw = json.dumps(answer, ensure_ascii=False)
    return study.reconcile(packet, {"packet": fingerprint(packet), "answer": raw}, pin=fingerprint(packet))


def investigate(p):
    return study.investigate(p, pin=fingerprint(p), refs=list(p["blocks"]), question="适用于哪些情况？")


def reference(deep):
    base = coupled()
    p = prepare([dict(event="私有原件", revision="2", location="月末", text=QUOTE)], base["digest"])
    if deep:
        p = investigate(p)
        r, key = ask(p, {"reading": READING, "counter": "核对年末情况"}), "reading"
    else:
        r, key = ask(p, {"keep": ["E1"]}), "E1"
    offer = study.offer(p, r, pin=fingerprint(r), key=key)
    args = dict(record=offer, study_pin=fingerprint(offer), scope="试做", request="")
    trial = option_study.alternatives(base, pin=base["digest"], passage=key, **args)
    packet = option_study.reference(trial, pin=trial["digest"], attachments=INPUT, refs=[key], **args)
    return trial, packet, offer, (p, r)


class Progressive(unittest.TestCase):
    def test_glossary_uses_whole_visible_blocks_only_and_may_keep_nothing(self):
        p = prepare()
        source = p["blocks"]["E1"]
        clone = prepare([source] * 100)
        self.assertEqual(p, clone)
        for hidden in ("私有线索", "某版", "内部地址", p["agent"], p["audience"]):
            self.assertNotIn(hidden, study.prompt(p))
        empty = ask(p, {})
        self.assertEqual("empty", empty["status"])
        self.assertEqual(["E1"], study.coverage(p, empty, pin=fingerprint(empty))["unmentioned"])
        self.assertEqual("insufficient", ask(p, {"review": ["E1"]})["status"])
        with self.assertRaises(ValueError):
            prepare([source, {**source, "text": "另稿"}])
        with self.assertRaises(ValueError):
            prepare([{**source, "rights": True}])
        self.assertEqual(p, prepare([source]))

    def test_missing_is_not_a_failed_review_and_inquiry_is_never_automatic(self):
        p = prepare()
        raw = '{"study":[{"refs":["E1"],"why":"一次异常也值得复查"}]}'
        invoke = Mock(return_value=(raw, {"input_sha256": digest(study.prompt(p).encode()),
                                         "output_sha256": digest(raw.encode())}))
        none = prepare([])
        self.assertEqual("empty", study.consider(none, pin=fingerprint(none), invoke=invoke)["status"])
        self.assertEqual("unsupported", study.consider(p, pin=fingerprint(p))["status"])
        self.assertEqual("proposed", study.consider(p, pin=fingerprint(p), invoke=invoke)["status"])
        invoke.assert_called_once_with(study.prompt(p))
        q = investigate(p)  # also possible without a preceding model result
        self.assertEqual("insufficient", ask(q, {"open": "例外没有定义"})["status"])
        self.assertEqual("empty", ask(q, {})["status"])
        for stub, why in ((Mock(side_effect=OSError), "transport"), (Mock(return_value=(raw, {})), "response"),
                          (Mock(return_value=("oops", {})), "response")):
            failed = study.consider(p, pin=fingerprint(p), invoke=stub)
            self.assertEqual((failed["status"], failed["reason"]), ("failed", why))
            self.assertNotIn("oops", str(failed))

    def test_short_evidence_after_many_lines_is_addressable_in_both_stages(self):
        source = prepare()["blocks"]["E1"]
        first = dict(source, location="汇总", text="一行\n" * 998 + "末行")
        p = prepare([first, source])
        self.assertEqual(list(p["blocks"]), ["E1", "E1000"])
        r = ask(p, {"keep": ["E1000"]})
        quote = study.offer(p, r, pin=fingerprint(r), key="E1000")
        self.assertEqual(quote["display"], {"quote": source["text"], "refs": ["E1000"]})
        # A separate investigation may start with the identified gap, without adopting it.
        pending = ask(p, {"review": ["E1000"]})
        with self.assertRaises(ValueError):
            study.offer(p, pending, pin=fingerprint(pending), key="E1000")
        q = study.investigate(p, pin=fingerprint(p), refs=pending["review"], question="本系列能确定什么？")
        self.assertNotIn("末行", study.prompt(q))
        item = dict(when="在本系列", preference="零和空白含义不同", limits="其他机型未知")
        answer = ask(q, {"reading": item})
        partial = study.offer(q, answer, pin=fingerprint(answer), key="reading")
        self.assertEqual(partial["display"], {"reading": item, "refs": ["E1000"]})

    def test_stale_mixed_or_incomplete_answers_do_not_create_an_offer(self):
        p = prepare()
        for raw in ('{"keep":["E1"],"review":["E1"]}', '{"keep":["E2"]}', '{"policy":true}',
                    '{"keep":[],"keep":["E1"]}', '{"study":[{"refs":[],"why":"?"}]}'):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                study.reconcile(p, {"packet": fingerprint(p), "answer": raw}, pin=fingerprint(p))
        for bad in ({"when": "通常"}, {"reading": {"when": "通常", "preference": "默认"}},
                    {"reading": READING, "open": "有疑问"}):
            with self.assertRaises(ValueError):
                ask(investigate(p), bad)
        r = ask(p, {"keep": ["E1"]})
        altered = deepcopy(p)
        altered["blocks"]["E1"]["text"] = "换另一套定义"
        with self.assertRaises(ValueError):
            study.offer(altered, r, pin=fingerprint(r), key="E1")
        with self.assertRaises(ValueError):
            study.offer(p, {**r, "keep": []}, pin=fingerprint(r), key="E1")
        with self.assertRaises(ValueError):
            study.prompt({**p, "blocks": {"E1": {"text": "无来源"}}})
        with self.assertRaises(ValueError):
            study.reconcile(altered, {"packet": fingerprint(p), "answer": "{}"}, pin=fingerprint(altered))
        with self.assertRaises(ValueError):
            study.investigate(p, pin=fingerprint(p), refs=["E2"], question="？")

    def test_stdio_matches_api_and_does_not_change_the_working_folder(self):
        with TemporaryDirectory() as folder:
            p = prepare()
            file = Path(folder) / "packet.json"
            file.write_text(json.dumps(p), encoding="utf8")
            cmd = [sys.executable, "-B", "-m", "kowiki.agent.authoring", "--dir", folder,
                   "consider", "--pin", fingerprint(p), "--stdio"]
            raw = json.dumps({"keep": ["E1"]})
            run = subprocess.run(cmd, input=(raw + "\n").encode(), capture_output=True, check=True)
            frame, result = map(json.loads, run.stdout.splitlines())
            self.assertEqual(frame, {"done": False, "prompt": study.prompt(p)})
            self.assertEqual(result, {"done": True, "result": ask(p, json.loads(raw))})
            broken = subprocess.run(cmd, input=b"", capture_output=True, check=True)
            self.assertEqual(json.loads(broken.stdout.splitlines()[-1])["result"]["status"], "failed")
            self.assertEqual(list(Path(folder).iterdir()), [file])
            self.assertEqual(json.loads(file.read_bytes()), p)

    def test_authorization_is_per_display_not_per_session_and_cannot_grant_a_method(self):
        permissions = {"E1": False, "reading": True}
        for deep in (False, True):
            agent, packet, offer, current = reference(deep)
            def refresh(target, pin, key):
                self.assertEqual((target, pin), (packet["target"], offer["study"]))
                return current if permissions[key] else None

            read = learning.reader(packet, pin=fingerprint(packet), record=offer, refresh=refresh)
            run = start(agent, packet, reference_reader=read, stop_at_selection=True)
            self.assertNotIn("historicalReference", run.context())
            advance(run, RECORD)
            self.assertEqual("historicalReference" in run.context(), deep)
            permissions[offer["key"]] = False
            self.assertNotIn("historicalReference", run.context())
            # Both opposing strategies remain callable, including the contrary final choice.
            try_one(run, NET)
            submit(run, try_one(run, GROSS))
            finished = run.finish()
            self.assertNotIn("私有原件", str(finished))
            self.assertNotIn("年末情况", str(finished))
            self.assertNotIn("预报库存", str(finished))
            with self.assertRaises(ValueError):
                read({**packet["target"], "pin": fingerprint(packet), "step": 2, "inputs": "different"})
            with self.assertRaises(ValueError):
                option_study.reference(agent, pin=agent["digest"], attachments=INPUT, scope="试做",
                                       request="另一委托", refs=[offer["key"]], record=offer,
                                       study_pin=fingerprint(offer))

    def test_previously_approved_offer_fails_closed_after_source_change(self):
        _, packet, offer, (p, r) = reference(False)
        read = learning.reader(packet, pin=fingerprint(packet), record=offer,
                               refresh=lambda *_: ({**p, "scope": "已过期"}, r))
        with self.assertRaises(ValueError):
            read({**packet["target"], "pin": fingerprint(packet), "step": 2})


class PrivateProposals(unittest.TestCase):
    def setUp(self):
        self.h = harness.Conversations()
        self.addCleanup(self.h.doCleanups)
        self.h.setUp()
        self.x = self.h.x
        self.x.approve_definition()
        self.s = self.x.load()
        doc = next(k for k, d in self.s["docs"].items() if d["use"] == "pastOut")
        self.cmd = dict(id=self.s["id"], rev=self.s["rev"])
        self.selection = dict(authorized=True, scope="试做", goal="核实哪些记录需补证",
                              evidence=[dict(material=doc, location="第 1 行")])
        self.wording = dict(confirmed=True, title="缺证的处理", body="未核实的事实标为待核。", why="避免误述")

    def call(self, op, actor=None, **kwargs):
        return self.x.post(dict(self.cmd, op=op, **kwargs), actor=actor)

    def save(self, selection, answer, actor=None):
        prompt = self.call("proposalPrompt", actor, **selection)
        reply = {"packet": prompt["packet"], "answer": json.dumps(answer, ensure_ascii=False)}
        out = self.call("saveProposal", actor, **selection, reply=reply)
        self.assertEqual(out, self.call("saveProposal", actor, **selection, reply=reply))
        return out["proposal"], prompt

    def test_reviewed_wording_only_enters_original_pending_review(self):
        key, frame = self.save(self.selection, {"keep": ["E1"]})
        self.assertIn("历史承诺", frame["prompt"])
        self.assertNotIn("封存金标", frame["prompt"])
        with self.assertRaises(Forbidden):
            self.call("readProposal", self.x.assessor, proposal=key)
        with self.assertRaises(Forbidden):
            self.call("dismissProposal", self.x.assessor, proposal=key)
        with self.assertRaises(Forbidden):
            service.write(self.x.store, {**self.cmd, "op": "proposalPrompt", **self.selection},
                          self.x.expert, False, lambda: self.x.assessor)
        item = self.call("readProposal", proposal=key)
        post = dict(proposal=key, pin=item["pin"], **self.wording)
        for alt in (dict(confirmed=False), dict(reportRef="f" * 64), dict(pin="f" * 64)):
            with self.assertRaises(ValueError):
                self.call("submitProposal", **{**post, **alt})
        self.assertEqual(self.s, self.x.load())
        out = self.call("submitProposal", **post)
        self.assertEqual("submitted", out["state"])
        live = self.x.load()
        change = live["changes"][out["change"]]
        self.assertEqual("pending", change["status"])
        self.assertEqual(change["after"]["kind"], "guidance")
        self.assertNotIn(key, str(live))
        self.assertNotIn("历史承诺", str(change))
        self.assertEqual(self.s["items"], live["items"])
        with self.assertRaises(ValueError):
            self.call("submitProposal", **post)
        self.call("review", self.x.assessor, rev=out["rev"], key=out["change"], outcome="merge", why="已查证")
        self.assertEqual(self.wording["body"], self.x.load()["items"][change["item"]]["body"])

    def test_inquiry_hold_and_rejection_leave_a_confirmed_draft_alone(self):
        key, frame = self.save(self.selection, {"study": [{"refs": ["E1"], "why": "原表未述原因"}]})
        prompt = self.call("readProposal", proposal=key)
        with self.assertRaises(ValueError):
            self.call("submitProposal", proposal=key, pin=prompt["pin"], **self.wording)
        selection = {**self.selection, "inquiry": dict(pin=frame["packet"], refs=["E1"], question="原因是什么？")}
        deep, request = self.save(selection, {"open": "仍须核实原因"})
        self.assertNotEqual(request["packet"], frame["packet"])
        held = self.call("readProposal", proposal=deep)
        self.assertEqual(held["result"]["status"], "insufficient")
        self.call("dismissProposal", proposal=deep)
        with self.assertRaises(Forbidden):
            self.call("readProposal", proposal=deep)
        for bad in ({"evidence": [{"project": "另一个任务"}]}, {"authorized": False}):
            with self.assertRaises(ValueError):
                self.call("proposalPrompt", **{**self.selection, **bad})
        self.assertEqual(self.s, self.x.load())
        self.x.edit("note", why="这是一版新稿", step=1)
        with self.assertRaises(ValueError):
            self.call("readProposal", proposal=key, rev=self.x.load()["rev"])

    def test_shared_projection_stops_at_withdrawal_even_if_the_draft_has_not_changed(self):
        self.enterContext(patch("kowiki.builder.run_history.now", return_value="2035-11-13T10:10:20+00:00"))
        actor = self.x.assessor
        t = self.h.do(inputs=harness.SAMPLE, text="个人备注不可发送")
        source = dict(self.selection, evidence=[{"run": t["runAccess"]["id"], "fact": "delta"}])
        with self.assertRaises(Forbidden):
            self.call("proposalPrompt", actor, **source)
        self.h.visibility(t)
        key, frame = self.save(source, {"keep": ["E1"]}, actor)
        self.assertNotIn("个人备注", str(frame))
        self.assertNotIn("R1", str(frame))
        pin = self.call("readProposal", actor, proposal=key)["pin"]
        self.h.visibility(t, op="withdrawRun")
        with self.assertRaises(Forbidden):
            self.call("submitProposal", actor, proposal=key, pin=pin, **self.wording)
        self.assertEqual(self.s, self.x.load())
        self.h.visibility(t)
        with self.assertRaises(ValueError):
            self.call("readProposal", actor, proposal=key)
        newer, _ = self.save(source, {"keep": ["E1"]}, actor)
        pin = self.call("readProposal", actor, proposal=newer)["pin"]
        out = self.call("submitProposal", actor, proposal=newer, pin=pin, **self.wording)
        self.h.visibility(t, op="withdrawRun")
        with self.assertRaises(ValueError):
            self.call("review", rev=out["rev"], key=out["change"], outcome="merge", why="依据已撤")
        self.call("review", rev=out["rev"], key=out["change"], outcome="return", why="依据已撤")
        self.assertEqual(self.s["items"], self.x.load()["items"])

    def test_inbox_read_never_takes_the_feedback_or_follows_it_to_a_private_project(self):
        with self.x.store.connection(write=True) as db:
            db.execute("""INSERT INTO agent_feedback(id,agent,team,lab,project,message,version)
                          VALUES('fb-1',?,?,0,'仅私有项目编号','请查空值含义','1.0')""",
                       (self.s["id"], self.s["team"]))
            db.executemany("""INSERT INTO agent_feedback(id,agent,team,lab,message,submitted)
                              VALUES(?,?,?,0,'别的建议','2036')""",
                           [(str(i), self.s["id"], self.s["team"]) for i in range(101)])
        key, frame = self.save(dict(self.selection, evidence=[{"feedback": "fb-1"}]), {})
        self.assertIn("请查空值含义", frame["prompt"])
        self.assertNotIn("仅私有项目编号", frame["prompt"])
        with self.x.store.connection() as db:
            self.assertIsNone(db.execute("SELECT issue FROM agent_feedback WHERE id='fb-1'").fetchone()[0])
        self.call("dismissProposal", proposal=key)
        self.assertEqual(self.s, self.x.load())

    def test_projection_rechecks_while_reading_materials(self):
        t = self.h.do(inputs=harness.SAMPLE, text="仅本人")
        self.h.visibility(t)
        doc, = self.selection["evidence"]
        evidence = [{"run": t["runAccess"]["id"], "fact": "delta"}, doc, {**doc, "location": "第 2 行"}, doc]
        load = materials.read

        def concurrent(*args, **kw):
            self.h.visibility(t, op="withdrawRun")
            return load(*args, **kw)

        with patch.object(materials, "read", side_effect=concurrent) as read, self.assertRaisesRegex(
                ValueError, "原依据已变化"):
            self.call("proposalPrompt", self.x.assessor, **dict(self.selection, evidence=evidence))
        self.assertEqual(read.call_count, 1)
        with self.assertRaises(Forbidden):
            service.write(self.x.store, {**self.cmd, "op": "proposalPrompt", **self.selection},
                          self.x.expert, False, Mock(side_effect=[self.x.expert, self.x.assessor]))
        self.assertEqual(self.s, self.x.load())

    def test_one_projection_cannot_straddle_two_grants_in_the_same_second(self):
        self.enterContext(patch.object(run_history, "now", return_value="2036-04-01T12:00:01+00:00"))
        t = self.h.do(inputs=harness.SAMPLE, text="仅本人")
        self.h.visibility(t)
        evidence = [{"run": t["runAccess"]["id"], "fact": "delta"}]
        project = run_history.project_view

        def revoke_and_restore(*args, **kw):
            self.h.visibility(t, op="withdrawRun")
            self.h.visibility(t)
            return project(*args, **kw)

        with patch.object(run_history, "project_view", side_effect=revoke_and_restore), self.assertRaisesRegex(
                ValueError, "原依据已变化"):
            self.call("proposalPrompt", self.x.assessor, **dict(self.selection, evidence=evidence))
        self.assertEqual(self.s, self.x.load())

    def test_equal_text_in_distinct_scopes_keeps_distinct_registered_sources(self):
        self.x.meta = self.x.post(dict(op="create", team=self.s["team"], name="区分范围"))
        self.x.edit("contract", users="用户", deliver="对照", boundary="本案", criteria="可查")
        self.cmd.update(id=self.x.meta["id"])
        refs = []
        for scope in ("甲区", "乙区"):
            self.x.edit("upload", use="pastOut", case=scope,
                        **material("前文\n   仅当 15 日前。  \n后文", name=scope + ".txt", scope=scope))
            key = next(k for k, d in self.x.load()["docs"].items() if d.get("case") == scope)
            refs.append(dict(material=key, location="第 2 行"))
        self.cmd.update(rev=self.x.load()["rev"])
        a, one = self.save(dict(self.selection, evidence=refs[:1]), {"keep": ["E1"]})
        self.call("dismissProposal", proposal=a)
        b, two = self.save(dict(self.selection, evidence=refs[1:]), {"keep": ["E1"]})
        self.assertNotEqual(one["packet"], two["packet"])
        self.assertNotEqual(a, b)
        self.assertEqual(one["prompt"], two["prompt"])
        both = self.call("proposalPrompt", **dict(self.selection, evidence=refs + refs))
        blocks = json.loads(both["prompt"].splitlines()[-1])["blocks"]
        self.assertEqual(list(blocks.values()), ["   仅当 15 日前。  "] * 2)

    def test_unavailable_source_stops_merge_but_not_return(self):
        key, _ = self.save(self.selection, {"keep": ["E1"]})
        receipt = self.call("readProposal", proposal=key)
        out = self.call("submitProposal", proposal=key, pin=receipt["pin"], **self.wording)
        review = dict(rev=out["rev"], key=out["change"], why="找不到原件")
        with patch.object(self.x.store, "attachment", side_effect=FileNotFoundError):
            with self.assertRaisesRegex(ValueError, "无法复核提议来源"):
                self.call("review", self.x.assessor, outcome="merge", **review)
            self.call("review", self.x.assessor, outcome="return", **review)
        self.assertEqual(runs.snapshot(self.s), runs.snapshot(self.x.load()))

    def test_retiring_approved_evidence_reuses_the_existing_impact_review(self):
        self.enterContext(sdk.Registry(examples=True).activate())
        x = self.x
        x.meta = x.post(dict(op="create", team=self.s["team"], name="来源变更"))
        x.edit("contract", users="盘点员", deliver="清点建议", boundary="本地", criteria="可查")
        x.edit("upload", use="guide", **material("当差额超过允许范围时，应当复盘。", name="盘点.md"))
        x.edit("upload", use="standard", **material("外区清点需要隔日复核。", name="范围.md"))
        doc = next(d["id"] for d in x.load()["docs"].values() if d["use"] == "standard")
        for group in materials.groups(x.load()):
            x.edit("learn", key=group, mode="local")
        x.edit("connect", kind="stock")
        for hint in previous_study.suggestions(x.load()).values():
            x.edit("resolve", key=hint["id"], outcome="link", item="decision-inventory.Recount", why="差异处理")
        self.cmd = dict(id=x.meta["id"], rev=x.load()["rev"])
        key, _ = self.save(dict(self.selection, evidence=[dict(material=doc, location="第 1 行")]), {"keep": ["E1"]})
        receipt = self.call("readProposal", proposal=key)
        out = self.call("submitProposal", proposal=key, pin=receipt["pin"], confirmed=True,
                        title="外区", body="外区清点隔日复核。", why="按适用范围")
        self.call("review", rev=out["rev"], key=out["change"], outcome="merge", why="核实")
        item = x.load()["changes"][out["change"]]["item"]
        x.meta["rev"] = x.load()["rev"]
        x.approve_definition()
        x.edit("retire", key=doc, why="取消本版要求")
        self.assertIn(item, x.load()["impacts"])
        with self.assertRaises(ValueError):
            x.approve_definition()
        for changed in x.load()["impacts"]:
            x.edit("impact", key=changed, why="复核后认可原定义")
        x.approve_definition()

    def test_only_adopted_learning_material_enters_the_portable_input_guard(self):
        refs, originals = [], []
        with patch.object(dsh, "run", knowledge_reply):
            for index in range(3):
                args = material(f"规定第{index}条，应核实凭证和日期。\n签收不可空白。", name=f"规程{index}.txt")
                originals.append((args["name"], base64.b64decode(args["data"])))
                self.x.edit("addKnowledge", **args)
                refs.append(dict(material=self.x.meta["document"], location="第 1 行"))
        before = self.x.load()
        self.cmd.update(rev=before["rev"])
        key, _ = self.save(dict(self.selection, evidence=refs), {"keep": ["E1", "E3"]})
        private = self.call("readProposal", proposal=key)
        out = self.call("submitProposal", proposal=key, pin=private["pin"], **self.wording)
        self.assertEqual(runs.snapshot(self.x.load()), runs.snapshot(before))
        self.call("review", self.x.assessor, rev=out["rev"], key=out["change"], outcome="merge", why="逐项核实")
        after = self.x.load()
        bundle = agent_host._package_for(self.x.store, runs.snapshot(after))
        self.assertNotIn(key, str(bundle))
        self.assertIn(self.wording["body"], str(bundle))
        for index in (0, 2):
            with self.assertRaises(ValueError):
                definition.Files([("改名.txt", originals[index][1])], bundle["guards"])
        definition.Files([originals[1]], bundle["guards"])
        fresh = {"items": deepcopy(before["items"])}
        harness_changes.preserve(after, fresh, self.x.expert)
        self.assertEqual(after["items"], fresh["items"])

    def test_validation_can_be_linked_but_not_used_as_learning_input(self):
        self.x.edit("trial", scope="合成试做", consent=True)
        self.x.edit("proof", why="核对人工指定的日期缺口")
        harness.fixture.independent_review(self.x)
        current = self.x.load()
        self.cmd.update(rev=current["rev"])
        report = runs.verified(current)["report"]
        with patch.object(materials, "read") as read:
            for use in ("blind", "gold"):
                doc = next(key for key, d in current["docs"].items() if d["use"] == use)
                with self.subTest(use=use), self.assertRaises(ValueError):
                    self.call("proposalPrompt", **dict(self.selection, evidence=[dict(material=doc, location="第 1 行")]))
            read.assert_not_called()
        for op in ("dismissProposal", "readProposal"):
            with self.assertRaises(ValueError):
                self.call(op, proposal=[])
        key, frame = self.save(self.selection, {"keep": ["E1"]})
        self.assertNotIn("独立核对", str(frame))
        pin = self.call("readProposal", proposal=key)["pin"]
        result = self.call("submitProposal", proposal=key, pin=pin, reportRef=report, **self.wording)
        after = self.x.load()
        self.assertEqual(current["validation"], after["validation"])
        self.assertNotIn(report, str(after["changes"][result["change"]]))
        with self.x.store.connection() as db:
            self.assertEqual(db.execute("SELECT report FROM learning_proposals WHERE id=?", (key,)).fetchone()[0], report)
