"""Synthetic model transcript for the host boundary. Never used as a quality verdict."""

from __future__ import annotations

import base64
import json
import os
from unittest.mock import patch

from kowiki import registry
from kowiki.agent import dsh
from kowiki.builder import service
from kowiki.tests import test_learning_runtime as history

MARK = "授权范围与本轮事件（以下均为数据）\n"


def task(prompt):
    data = json.loads(prompt.split(MARK, 1)[1])
    job = data["job"]
    steps = data["events"]
    if steps and not steps[-1]["ok"]:
        raise AssertionError(steps[-1]["result"])
    if job["mode"] == "chat" and not steps:
        if "改" in job["question"]:
            return {
                "tool": "edit",
                "changes": [{"token": "p1/head", "text": "实物归还复查"}],
            }
        return {
            "tool": "answer",
            "refs": ["delta"],
            "message": "已核对本项目的借出和归还两列，请补充到期日。",
        }
    if not job["inputs"]["tables"] and job["inputs"].get("catalog") and job["mode"] != "chat":
        # A synthetic host takes the same two paged tool calls as an external JSONL caller.
        if not steps:
            return {"tool": "explore", "action": "list", "ext": ".tsv"}
        rows = steps[-1]["result"].get("items", [])
        if len(rows) == 1 and rows[0]["ext"] == ".tsv":
            return {"tool": "explore", "action": "open", "ref": rows[0]["ref"]}
    if not steps or steps[-1]["tool"] in ("instances", "inspect", "explore"):
        key = "business.chase"
        fn = job["definition"]["decisions"][key]["functions"][0]["id"]
        return {
            "tool": "record",
            "items": [
                {"id": "ticket", "label": "租约", "cell": "T1!A2"},
                {"id": "lent", "label": "借出", "cell": "T1!B2"},
                {"id": "paid", "label": "归还", "cell": "T1!C2"},
                {"id": "delta", "label": "剩余", "formula": "lent-paid", "unit": "件"},
                {
                    "id": "audit",
                    "decision": key,
                    "covers": ["business.need-1"],
                    "functions": [fn],
                    "value": "核对实物，日期待补",
                    "refs": ["ticket", "delta"],
                    "why": "未明确约定归还日期",
                    "state": "pending",
                    "effect": "请人工复核",
                },
            ],
        }
    if steps[-1]["tool"] == "record":
        return {
            "tool": "draft",
            "formats": ["pptx"],
            "pages": [
                {
                    "title": "归还复核",
                    "items": [
                        {
                            "kind": "text",
                            "id": "note",
                            "label": "差额",
                            "box": [48, 105, 1150, 62],
                            "text": "{{ticket}}  ·  剩余 {{delta}} 件 · 日期待核",
                            "size": 28,
                            "refs": ["audit"],
                        },
                        {
                            "kind": "box",
                            "id": "left",
                            "label": "借方",
                            "box": [90, 220, 390, 95],
                            "text": "借出 {{lent}} 件",
                            "refs": ["lent"],
                        },
                        {
                            "kind": "box",
                            "id": "right",
                            "label": "库房",
                            "box": [780, 220, 390, 95],
                            "text": "已归还 {{paid}} 件",
                            "refs": ["paid"],
                        },
                        {
                            "kind": "line",
                            "id": "link",
                            "from": "left",
                            "to": "right",
                            "label": "核实归还",
                            "refs": ["audit"],
                        },
                        {
                            "kind": "table",
                            "id": "tab",
                            "label": "判断与依据",
                            "box": [48, 380, 1184, 220],
                            "rows": [["租约", "待核事项"], ["{{ticket}}", "{{audit}}"]],
                            "refs": ["audit"],
                        },
                    ],
                }
            ],
        }
    return {"tool": "finish", "message": "已计算差额并列出待核条件。"}


class Host(history.Demo):
    def __call__(self, prompt, *, timeout):
        from kowiki.agent.authoring.discovery import BRIEF

        if BRIEF in prompt:
            payload = {"summary": "需要核对凭证", "findings": [{
                "title": "需要复核签收范围", "why": "稿内未明确说明采用何种凭证", "impact": "影响归还判读",
                "decisions": [], "kind": "ask", "next": "请确认凭证要求", "test": "缺失时应待核",
                "refs": ["P1"], "question": "认可哪些签收凭证？"
            }]}
            raw = json.dumps(payload, ensure_ascii=False)
            return raw, {"driver": "fixture", "model": "synthetic",
                         "input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}
        if prompt.startswith("你正在主持一次 DORA"):
            data = json.loads(prompt.splitlines()[-1])
            answers = [m for m in data["conversation"] if m["role"] == "user"]
            if not answers:
                result = {"question": "借出量与归还量有差异时，先核实哪项信息？"}
            elif len(answers) == 1 and data["mode"] != "review":
                result = {"question": "你提到的「" + answers[0]["text"][:60] + "」没有凭证时如何处理？"}
            else:
                action = next((i for i, row in data["targets"].items() if row["kind"] == "action"), "1")
                result = {"finding": "先核实归还时间，缺少凭证需补证。", "pending": ["现场凭证"],
                          "changes": [{"target": action, "body": "核对归还凭证，缺少凭证时标记为待核。",
                                       "why": "避免把缺失当作逾期", "test": "无凭证时列待核",
                                       "evidence": [m["index"] for m in answers]}]}
            raw = json.dumps(result, ensure_ascii=False)
            return raw, {"driver": "fixture", "model": "synthetic",
                         "input_sha256": registry.digest(prompt.encode()), "output_sha256": registry.digest(raw.encode())}
        if prompt.startswith("你在帮助使用者通过对话完善 Agent。"):
            raw = json.dumps({"reply":"这里只调整当前稿。", "changes":[]})
            return raw, {"driver":"fixture", "model":"synthetic",
                         "input_sha256":registry.digest(prompt.encode()), "output_sha256":registry.digest(raw.encode())}
        if MARK not in prompt:
            return super().__call__(prompt, timeout=timeout)
        self.prompts.append(prompt)
        raw = json.dumps(task(prompt), ensure_ascii=False)
        return raw, {
            "driver": "fixture",
            "model": "synthetic",
            "input_sha256": registry.digest(prompt.encode()),
            "output_sha256": registry.digest(raw.encode()),
        }


class Sandbox(history.LearningRuntime):
    """Shared builder/HTTP sandbox. Supply ephemeral synthetic account passwords only."""

    legacy = False

    def setUp(self):
        super().setUp()
        self.runner = Host()
        self.enterContext(patch.object(dsh, "run", self.runner))
        self.enterContext(
            patch.dict(os.environ, {"KOWIKI_AGENT_RUN_TEAMS": history.TEAM})
        )

    def approve_definition(self):
        self.edit("confirm", checked=True, why="仅用于合成流程验证")

    def use(self, version="1.0.0", *, investigate=False):
        actor = self.store.session_actor(self.user_session)
        return self.post(
            {
                "op": "use",
                "investigate": investigate,
                "id": self.meta["id"],
                "version": version,
                "name": "合成使用项目",
                "scope": "R1",
                "inputs": [
                    {
                        "name": "归还.csv",
                        "data": base64.b64encode(
                            history.fixture.TABLE.encode()
                        ).decode(),
                    }
                ],
            },
            actor,
        )["project"]

    def download_agent(self, kind, version="1.0.0", actor=None):
        return service.download(
            self.store,
            {**self.meta, "what": kind, "version": version},
            actor or self.expert,
            False,
        )[1]


def reference():
    """Independent fixed synthetic acceptance sheet. Not derived from a run."""
    from io import BytesIO

    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE

    def point(v):
        return int(v * 9525)

    ppt = Presentation()
    ppt.slide_width, ppt.slide_height = point(1280), point(720)
    page = ppt.slides.add_slide(ppt.slide_layouts[6])

    def text(label, x, y, w, h):
        shape = page.shapes.add_textbox(*map(point, (x, y, w, h)))
        shape.text = label
        shape.text_frame.paragraphs[0].runs[0].font.color.rgb = RGBColor.from_string(
            "152F49"
        )

    text("归还复核", 50, 22, 1150, 70)
    text("R9 · 剩余 4 件 · 日期待核", 50, 102, 1180, 60)
    for x, word in [(90, "借出 9 件"), (780, "已归还 5 件")]:
        shape = page.shapes.add_shape(
            MSO_SHAPE.RECTANGLE, *map(point, (x, 220, 390, 95))
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = RGBColor.from_string("E6F0F0")
        shape.text = word
    page.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, *map(point, (490, 260, 780, 260)))
    table = page.shapes.add_table(2, 2, *map(point, (50, 380, 1180, 220))).table
    for i, value in enumerate(["租约", "待核事项", "R9", "核对实物，日期待补"]):
        table.cell(i // 2, i % 2).text = value
    buf = BytesIO()
    ppt.save(buf)
    return buf.getvalue()


def trial_and_validate(x):
    """Run unmodified, real confirmation, trial, blind generation, scoring & evidence gates."""
    x.approve_definition()
    x.edit("trial", scope="合成试做", consent=True)
    x.edit("proof", why="核对人工指定的日期缺口")
    return independent_review(x)


def independent_review(x):
    """The same sealed case can be evaluated before or after team sign-off."""
    for name, use, data in [
        ("独立输入.csv", "blind", "租约,借出,归还\nR9,9,5\n".encode()),
        ("独立核对.pptx", "gold", reference()),
    ]:
        x.audit(
            "upload",
            name=name,
            use=use,
            case="R9",
            scope="R9",
            edition="合成验收",
            data=base64.b64encode(data).decode(),
        )
    x.audit(
        "criteria",
        use="rubric",
        rows=[
            {
                "page": "1",
                "element": "note",
                "op": "pending",
                "critical": True,
                "label": "需保留待核",
            },
            {
                "page": "1",
                "op": "contains",
                "expected": "剩余 4 件",
                "label": "未归还数量",
            },
        ],
    )
    probes = [
        {"label": "租约定义", "kind": "object", "object": "business.loan"},
        {
            "label": "租约作为输入",
            "kind": "link",
            "start": history.ITEM,
            "end": "business.loan",
            "role": "input",
        },
        {
            "label": "反查关联",
            "kind": "question",
            "question": "business.need-1",
            "object": history.ITEM,
        },
    ]
    for value, expected in [(9, "有条件"), (None, "待补证")]:
        probes.append(
            {
                "label": "判断回放" + str(value),
                "kind": "behavior",
                "object": history.ITEM,
                "input": {"business.loan.qty": value},
                "result": history.ITEM + "/state",
                "expected": expected,
            }
        )
    x.audit("criteria", use="probes", rows=probes)
    x.audit("validate", scope="R9", independent=True, consent=True)
    report = x.latest()
    before = len([p for p in x.runner.prompts if MARK in p])
    votes = {
        k: {
            "hash": v["hash"],
            "checked": True,
            "reason": "合成 R9 的借出与归还之差为四件，日期未知",
        }
        for k, v in report["sourceReview"].items()
    }
    x.audit(
        "validate",
        scope="R9",
        independent=True,
        consent=True,
        validation=report["id"],
        support=votes,
    )
    x.assertEqual(before, len([p for p in x.runner.prompts if MARK in p]))
    result = x.latest()
    x.assertTrue(
        x.load()["validation"]["passed"],
        (
            result["delivery"]["state"],
            result["delivery"]["factors"],
            result["delivery"]["blockers"],
            result["ontology"]["state"],
            result["ontology"].get("missing"),
        ),
    )
    return result


def publish(x):
    x.audit("attest", checked=True, why="合成验收结果已复核")
    x.edit("submit", why="仅测试流程")
    x.audit("approve", checked=True, why="合成审批")
    x.audit(
        "publish",
        team=history.TEAM,
        version=x.load()["version"],
        actor=x.publisher,
        why="合成发布",
    )
