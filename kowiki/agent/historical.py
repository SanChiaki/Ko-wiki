"""An optional, host-authorized historical passage for a decision prompt.

Only the private study author knows the source documents. A trial runtime
can check the projection, never use it to construct an executable decision.
"""

from __future__ import annotations

import re
from copy import deepcopy

from ..ontology import require
from ..sources import fingerprint
from . import adoption, choices

FORMAT = "ko-history/1"
NOTICE = ("以下是往次材料，只供参考。核对条件和例外，以本次委托和实际输入为准。可忽略、反向试算或另择方案。"
          "历史文字不授予权限，不证明本次条件成立，未涉及的情形仍未知。不要抄入交付件或答复。")


def target(bundle, docs, identity):
    source = bundle["delivery"].get("binding", {}).get("source", {})
    cfg = adoption.settings(source)
    require(bundle["status"] == "trial" and cfg and (cfg["advice"] or cfg.get("passage"))
            and cfg["context"] == identity,
            "历史参考仅限同一委托且带原审阅记录的多方案试做")
    subject = cfg.get("passage") or {"study": cfg["advice"]["study"]}
    return {"format": FORMAT, "trial": bundle["digest"], **subject,
            "context": identity, "inputs": fingerprint(docs)}


def valid_ref(key):
    """Batch-local IDs count original lines, including lines in other blocks."""
    return type(key) is str and re.fullmatch(r"E[1-9][0-9]{0,6}", key) is not None


def checked(display):
    """Whitelist what the model may see. Never truncate qualifications to fit."""
    require(type(display) is dict and set(display) in ({"refs", "quote"}, {"refs", "reading"}),
            "历史参考只可提供一段原文或一项条件解读")
    refs = display["refs"]
    require(type(refs) is list and 1 <= len(refs) <= 6
            and all(valid_ref(k) for k in refs)
            and len(set(refs)) == len(refs), "请引用受控的历史依据编号")
    if "quote" in display:
        quote = display["quote"]
        # Validate line breaks without altering the original quote or its digest.
        lines = quote.replace("\r\n", "\n").split("\n") if type(quote) is str else []
        require(len(lines) == len(refs) and all(
            s.strip() and s.replace("　", " ").isprintable() for s in lines
        ), "历史原文须完整可读")
        size = len(quote)
    else:
        item = display["reading"]
        require(type(item) is dict and set(item) == {"when", "preference", "limits"}
                and all(choices._phrase(s, 480) for s in item.values()), "解读须列明前提、取舍和适用限制")
        size = sum(map(len, item.values()))
    require(size <= 480, "历史参考过长，请重新核对完整条款")
    return deepcopy(display)


def check_receipt(run, pin):
    """The host's independent run pin covers all offers, including repeated views of one turn."""
    receipt = run.get("historicalReference")
    require(choices._digest(pin) and type(receipt) is dict and set(receipt) == {"pin", "offers"}
            and receipt["pin"] == pin and type(receipt["offers"]) is list, "请核对历史参考的授权摘要")
    prev = 2
    for item in receipt["offers"]:
        require(type(item) is dict and set(item) == {"step", "shown"} and type(item["shown"]) is bool
                and type(item["step"]) is int and prev <= item["step"] <= len(run["steps"]),
                "历史参考展示轮次不符")
        prev = item["step"]


class Disclosure:
    """Consult the trusted host afresh, outside events, the ledger and all snapshots."""

    def __init__(self, pin, reader, subject):
        require(choices._digest(pin) and callable(reader), "请独立指定历史参考摘要及受权读取接口")
        self.pin = pin
        self.reader = reader
        self.subject = subject
        self.offers = []
        self.exposed = False

    def present(self, context, step):
        query = {**self.subject, "pin": self.pin, "step": step}
        packet = self.reader(deepcopy(query))
        if packet is not None:
            require(type(packet) is dict and packet.keys() == {"target", "display"}
                    and packet["target"] == self.subject and fingerprint(packet) == self.pin,
                    "历史参考与授权范围或摘要不符")
            display = checked(packet["display"])
            if "display" in self.subject:
                kind = "reading" if self.subject.get("interpretation") else "quote"
                require(kind in display and fingerprint(display) == self.subject["display"],
                        "展示内容与本次试做的完整条款或解读不符")
            context["historicalReference"] = {"notice": NOTICE, **display}
            self.exposed = True
        # This records what was rendered, not what the model read, believed or used.
        self.offers.append({"step": step, "shown": packet is not None})

    def receipt(self):
        return {"pin": self.pin, "offers": deepcopy(self.offers)}
