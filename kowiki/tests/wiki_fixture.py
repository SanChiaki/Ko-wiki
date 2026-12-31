"""Fictional cable dossier and a deterministic transport for protocol tests only."""

from __future__ import annotations

import base64
import json
import os
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from pptx import Presentation
from pptx.dml.color import RGBColor

from kowiki import registry, sdk
from kowiki.agent import dsh
from kowiki.agent.authoring import reading
from kowiki.tests import agent_fixture as base

TEAM = base.history.TEAM
RULE = "第4条 技术合格且得到客户许可后方可利旧。按站点环境另核例外。"
APPENDIX = "沿海站点须核实防腐检测报告，材料代号为海桐。"
INPUT = "站点,需求根数,现有根数,环境\nA站,6,4,沿海\n"
PROOF = "A站现有4根全部通过防腐检测，客户许可全部利旧，无需留备。"
DECISION = "business.reuse"
LOC = "out1@1/slide:1"
QUERY = {"id": "survey", "purpose": "核对需求和环境", "sql": "SELECT A,B,C,D,_row FROM T1"}


def encoded(value):
    return base64.b64encode(value.encode() if isinstance(value, str) else value).decode()


def source(name, text, audience="team"):
    return {"name": name, "edition": "2026", "scope": "站点改造", "audience": audience, "data": encoded(text)}


def manual():
    return [source("手册.txt", RULE), source("附录.txt", APPENDIX)]


PARTS = (("第 2 部分", ("载重待核", "走线待核", "防护待核", "余量待核")), ("第 3 部分", ("接地是否合格待核",)))


def reference(history=False, parts=()):
    """A separate, hand-specified historical or sealed reference. Never reads a model output."""
    deck = Presentation()
    deck.slide_width, deck.slide_height = 1280*9525, 720*9525
    first = [(30, "电源线改造方案"),
             (116, "H站 · 需求 8 根 · 现有 3 根" if history else "V站 · 需求 9 根 · 现有 5 根"),
             (224, "利旧待核，新增待核"), (360, "请补充检测证明与客户许可")]
    for rows in [first, *([(30, title), *((120 + 90 * i, t) for i, t in enumerate(texts))] for title, texts in parts)]:
        page = deck.slides.add_slide(deck.slide_layouts[6])
        for y, text in rows:
            shape = page.shapes.add_textbox(60*9525, y*9525, 1120*9525, 82*9525)
            shape.text = text
            shape.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string("152F49")
    buf = BytesIO()
    deck.save(buf)
    return buf.getvalue()


def learn(p):
    if "专家审阅索引" in p:
        return {"reviews": [{
            "id": "reuse", "elements": [{"group": "工程量", "name": "利旧根数"}],
            "inputs": {"I1": ["H3"]},
            "logic": {"L1": {"basis": "inferred", "reads": ["I1"], "writes": ["O1"], "sources": ["P2"]}},
        }]}
    if "你从空白开始" in p:
        return {"requirements": [{"title": "电源线改造", "acceptance": "说明工程量与待核项", "sources": [LOC]}],
                "queries": [QUERY], "observations": []}
    if "你是出稿人" in p:
        return {"queries": [QUERY]}
    if "还没有任何本体" in p:
        return {"sections": [{"id": "need-1", "scope": "全部", "draft": "利旧待核", "queries": ["survey"]}],
                "examples": [], "limits": []}
    if "评审第一次试做" in p:
        return {"contrasts": [{"difference": "还缺客户许可", "sources": [LOC], "next": "核对手册"}],
                "queries": [QUERY]}
    if "你已试做" in p:
        return {"objects": [
            {"id": "site", "label": "站点", "description": "现场勘测", "identity": "站号",
             "fields": {"qty": ["现有根数", "integer", "根"]}},
            {"id": "plan", "label": "工程量", "description": "站点方案", "identity": "方案号",
             "fields": {"state": ["利旧判断", "string"]}}],
            "relations": [["plan", "对应", "site"]]}
    if "归纳需要业务权衡" in p:
        return {"decisions": [{
            "id": "reuse", "label": "哪些电源线可以利旧", "goal": "核定利旧与新增量", "fields": {},
            "inputs": ["site"], "outputs": ["plan"], "depends": [],
            "method": "按环境核实技术合格性和客户许可，证据不足时待核。",
            "functions": [{"label": "核量", "kind": "check", "statement": "数量非负", "reads": ["site.qty"]}],
            "actions": [{"label": "核实", "does": "核定利旧量", "outputs": ["工程量"],
                         "reads": ["site.qty"], "result_fields": ["plan.state"]}],
            "evidence": [{"source": LOC, "quote": "利旧待核"}]}], "guidance": "缺少许可须追问"}
    if "你负责向专家请教" in p:
        return {"sessions": [{"decision": "reuse", "case": "环境限制", "impact": "利旧根数",
                              "questions": {"D": "如何判断？", "O": "依据？", "R": "限制？", "A": "结果？"}}],
                "pending": []}
    if "仅将本次 DORA" in p:
        return {"patches": [{"id": "reuse", "method": "核实环境、检测和客户许可，缺证据待核。", "change": "核实许可",
                             "wikiNeeds": {"terms": ["客户许可", "检测"], "fields": ["business.site.place"]}}],
                "addFields": [{"object": "site", "key": "place", "spec": ["环境", "string", ""]}], "unresolved": []}
    raise AssertionError(p[:150])


def task(data, *, check_scope=False):
    job, events = data["job"], data["events"]
    if events and not events[-1]["ok"]:
        raise AssertionError(events[-1]["result"])
    if not events:
        return {"tool": "record", "items": [
            {"id": key, "cell": f"T1!{col}2", "label": label,
             **({"field": "business.site.place"} if key == "place" else {})}
            for col, key, label in zip("ABCD", ("site", "need", "old", "place"), ("站点", "需求", "已有", "环境"))
        ]}
    if len(events) == 1:
        decision = job["definition"]["decisions"][DECISION]
        method = next(f["statement"] for f in decision["functions"] if f["kind"] == "logic")
        # First take a condition from the released method. The clause number is not a model input.
        condition = method.split("和")[-1].split("，")[0]
        return {"tool": "wiki", "query": condition, "purpose": "核实" + decision["label"] + "的前提"}
    wiki = [q["result"] for q in events if q["tool"] == "wiki"]
    if len(wiki) == 1:
        site = data["records"]["place"]["value"] if job["mode"] == "chat" else next(
            row["value"] for row in events[0]["result"] if row["id"] == "place")
        return {"tool": "wiki", "query": site, "purpose": "按现场环境核对附加要求"}
    hits = list(dict.fromkeys(h["ref"] for q in wiki if q["status"] == "found" for h in q["hits"]))
    valid = len(wiki) == 2 and all(q["status"] == "found" and q["hits"] for q in wiki)
    revised = job["mode"] == "chat"
    scope_review = check_scope and (wiki[1]["status"] == "missing" or wiki[1].get("strictMissing"))
    if scope_review and len(wiki) == 2:
        term = job["wiki"]["needs"][DECISION]["terms"][-1]
        return {"tool": "wiki", "query": term, "purpose": "核实通用条件，另请用户判断站点例外"}
    if scope_review:
        valid = len(wiki) == 3 and bool(wiki[0]["hits"] and wiki[2]["hits"])
    if revised and valid:
        receipt = events[0]["result"][0]
        proof = receipt["rows"][0][receipt["columns"].index("quote")]
        available = str(data["records"]["old"]["value"])
        valid = (available + "根全部通过防腐检测" in proof and "客户许可全部利旧" in proof and "无需留备" in proof)
    if events[-1]["tool"] == "wiki":
        refs = ["site", "need", "old", "place"]
        if revised:
            refs.append("proof")
        decision = {"id": "usable" if revised else "waiting", "decision": DECISION, "covers": ["business.need-1"],
                    "functions": [job["definition"]["decisions"][DECISION]["functions"][0]["id"]],
                    "value": available if revised and valid else "待核", "refs": refs,
                    "state": "proposal" if revised and valid else "pending",
                    "effect": "核算新增数量", "why": "技术与许可已核实" if revised and valid else "缺检测、许可或适用依据",
                    **({"wikiRefs": hits} if hits else {})}
        items = [decision]
        if scope_review and valid and revised:
            decision["why"] = "已核对现场证明与许可，环境例外仍需用户确认"
        if revised and valid:
            items.append({"id": "attested", "statement": proof, "why": "本次用户补证原文", "refs": ["proof"]})
            items.append({"id": "increment", "label": "新增", "unit": "根", "formula": "need-usable"})
        return {"tool": "record", "items": items}
    if events[-1]["tool"] == "record":
        ready = revised and valid
        refs = ["usable", "increment"] if ready else ["usable" if revised else "waiting"]
        rows = [("{{site}} · 需求 {{need}} 根 · 现有 {{old}} 根", ["site", "need", "old"]),
                ("利旧 {{usable}} 根，新增 {{increment}} 根" if ready else "利旧待核，新增待核", refs),
                ("已核对技术合格证明与许可" if ready else "请补充检测证明与客户许可", refs)]
        pages = [{"title": "电源线改造方案", "items": [
            {"kind": "text", "id": key, "label": label, "box": [60, y, 1120, 82], "text": text,
             "size": 26, "refs": ids}
            for (text, ids), key, label, y in zip(rows, ("survey", "note", "reason"), ("勘测", "工程量", "条件"),
                                                 (116, 224, 360))
        ]}]
        if ready:
            pages.append({"title": "站点勘测", "items": [
                {"kind": "table", "id": "surveydata", "label": "勘测记录", "box": [60, 140, 1100, 180],
                 "rows": [["站点", "需求", "现场已有", "环境"],
                          ["{{site}}", "{{need}} 根", "{{old}} 根", "{{place}}"]],
                 "refs": ["site", "need", "old", "place"]}
            ]})
            pages.append({"title": "利旧判断与现场补证", "items": [
                {"kind": "text", "id": "evidence", "label": "项目补证", "box": [60, 138, 1120, 148],
                 "text": "{{attested}}", "size": 26, "refs": ["attested"]},
                {"kind": "text", "id": "reuse", "label": "利旧结论", "box": [60, 334, 1120, 100],
                 "text": "本项目确认利旧 {{usable}} 根", "size": 30, "refs": ["usable"]}
            ]})
            pages.append({"title": "工程量明细", "items": [
                {"kind": "table", "id": "detail", "label": "数量明细", "box": [60, 140, 1100, 180],
                 "rows": [["站点", "利旧", "新增"], ["{{site}}", "{{usable}} 根", "{{increment}} 根"]], "refs": refs}
            ]})
        return {"tool": "draft", "formats": ["pptx"], "pages": pages}
    return {"tool": "finish", "message": "待补证或核实权限。" if not (revised and valid) else "根据补证同步更新摘要与工程量明细。",
            "incomplete": not valid}


def exploring(query):
    """Ask an extra question before looking up the site. Never cite the exploratory hits."""
    original = task

    def with_extra(data):
        events = data["events"]
        if data["job"]["mode"] != "chat" or len(events) < 2:
            return original(data)
        if len(events) == 2:
            return {"tool": "wiki", "query": query, "purpose": "核实其他适用条件"}
        assert events[2]["ok"] and events[2]["tool"] == "wiki"
        return original({**data, "events": events[:2] + events[3:]})

    return with_extra


class Host(base.Host):
    def __call__(self, prompt, *, timeout):
        if base.MARK in prompt:
            data = json.loads(prompt.split(base.MARK, 1)[1])
            if data["job"]["mode"] == "chat":
                events = data["events"]
                if not events:
                    action = {"tool": "record", "items": [{"id": "proof", "ref": "in2@1",
                                                          "location": "line:1", "label": "现场补证"}]}
                else:
                    action = task(data)
            else:
                action = task(data)
        elif prompt.startswith(reading.READ):
            line = json.loads(prompt.splitlines()[-1])["passages"]["1"]["text"]
            action = {"summary": "适用条件", "points": [
                {"id": 1, "kind": "rule", "quote": line, "finding": "核实适用范围和条件"}]}
        elif "独立回放一个业务判断" in prompt:
            absent = json.loads(prompt.split("\n材料\n")[-1])["input"]["business.site.qty"]["value"] is None
            action = {"status": "unknown" if absent else "conditional", "value": None,
                      "reason": "需核实现场情况", "used": ["business.site.qty"]}
        elif prompt.startswith("你在帮助使用者通过对话完善 Agent。"):
            return super().__call__(prompt, timeout=timeout)
        else:
            action = learn(prompt.split("\n材料\n")[0])
        self.prompts.append(prompt)
        raw = json.dumps(action, ensure_ascii=False)
        return raw, {"driver": "fixture", "model": "synthetic", "input_sha256": registry.digest(prompt.encode()),
                     "output_sha256": registry.digest(raw.encode())}


class Workshop(base.Sandbox):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.runner = Host()
        self.enterContext(sdk.Registry(examples=False, legacy_builds=False).activate())
        self.enterContext(patch.dict(os.environ, {"KOWIKI_MODEL_PROVIDER": "dsh", "KOWIKI_BUILDER_MODEL_TEAMS": TEAM,
                                                  "KOWIKI_AGENT_RUN_TEAMS": TEAM}))
        self.enterContext(patch.object(dsh, "available", return_value=True))
        self.enterContext(patch.object(dsh, "run", self.runner))
        self.store = sdk.Store(self.root / "sandbox")
        self.expert = sdk.Actor("建模人", "developer", (TEAM,))
        self.assessor = sdk.Actor("独立判读", "developer", (TEAM,))
        self.publisher = sdk.Actor("发布演练", "developer", (TEAM,))

    def wiki(self):
        preview = self.post({"op": "wikiPreview", "team": TEAM, "name": "线缆知识库", "authorized": True,
                             "analyze": True, "sources": manual()})
        self.manual, self.appendix = [v["id"] for v in preview["sources"]]
        self.edition = self.post({"op": "wikiPublish", "token": preview["token"], "checked": True})

    def build(self, place="沿海"):
        self.meta = self.post({"op": "create", "mode": "grow", "name": "方案智能体", "team": TEAM})
        self.edit("contract", deliver="电源线改造方案")
        self.edit("bindWiki", digest=self.edition["digest"], sources=[self.manual], authorized=True)
        self.study(place)

    def study(self, place="沿海"):
        for name, use, data in [("勘测.csv", "pastIn", f"站点,需求根数,现有根数,环境\nH站,8,3,{place}\n"),
                                ("历史.pptx", "pastOut", reference(True))]:
            self.edit("upload", name=name, use=use, case="H", scope="通用", edition="1",
                      data=encoded(data), authorized=True)
        for _ in range(7):
            self.edit("grow", authorized=True)
        self.edit("replyGrowth", key="reuse", fields={"D": "核量", "O": "手册", "R": "环境合格且许可", "A": "计算新增"})
        self.edit("grow", authorized=True)

    def assessment_inputs(self, place="沿海", parts=()):
        for name, use, raw in [("独立输入.csv", "blind", f"站点,需求根数,现有根数,环境\nV站,9,5,{place}\n"),
                               ("独立预期.pptx", "gold", reference(parts=parts))]:
            self.audit("upload", name=name, use=use, case="V", scope="V", edition="合成验收", data=encoded(raw))
        self.audit("criteria", use="rubric", rows=[
            {"page": "1", "element": "note", "op": "pending", "critical": True, "label": "缺证明不能断定数量"},
            {"page": "1", "op": "contains", "expected": "需求 9 根", "label": "需求数量"}])
        probes = [{"label": "站点定义", "kind": "object", "object": "business.site"},
                  {"label": "站点作为输入", "kind": "link", "start": DECISION, "end": "business.site", "role": "input"},
                  {"label": "反查关联", "kind": "question", "question": "business.need-1", "object": DECISION}]
        for value, expected in [(9, "有条件"), (None, "待补证")]:
            probes.append({"label": "判断回放" + str(value), "kind": "behavior", "object": DECISION,
                           "input": {"business.site.qty": value}, "result": DECISION + "/state", "expected": expected})
        self.audit("criteria", use="probes", rows=probes)

    def release(self, choose=None):
        self.approve_definition()
        self.edit("trial", scope="合成试做", consent=True)
        trial = self.load()["attempts"][-1]
        self.edit("proof", why="检查演示稿的判断与来源",
                  **(choose("attempt", trial["id"], self.expert) if choose else {}))
        self.assessment_inputs()
        self.audit("validate", scope="V", independent=True, consent=True)
        report = self.latest()
        self.audit("validate", scope="V", independent=True, consent=True, validation=report["id"],
                   **(choose("reportReview", report["id"], self.assessor) if choose else {}),
                   support={k: {"hash": v["hash"], "checked": True, "reason": "未提交证明，不应断定可利旧"}
                            for k, v in report["sourceReview"].items()})
        self.assertTrue(self.load()["validation"]["passed"], self.latest()["delivery"]["blockers"])
        base.publish(self)

    def project(self, data=INPUT, *, name="A站方案", scope="A站"):
        return self.post({"op": "use", "id": self.meta["id"], "name": name, "scope": scope, "version": "1.0.0",
                          "inputs": [{"name": "勘测.csv", "data": encoded(data)}]},
                         self.store.session_actor(self.user_session))["project"]
