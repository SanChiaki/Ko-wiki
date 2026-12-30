"""Same meaning, or changed: sentence pairs written before the rule, then whole reruns."""

import json
import re
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from kowiki.builder import runs
from kowiki.quality import stability
from kowiki.tests import wiki_fixture as fixture

PAIRS = Path(__file__).parent / "fixtures" / "stability"
NAMES = {"site": "s1", "need": "n_total", "old": "have", "place": "env", "waiting": "judge1"}
BACK = {v: k for k, v in NAMES.items()}


class Wording(unittest.TestCase):
    def test_no_change_of_meaning_is_missed(self):
        for name in ("wording.json", "traps.json"):
            data = json.loads((PAIRS / name).read_text())
            for kind, rows in data.items():
                for before, after in rows if kind not in ("note", "wording") else ():
                    with self.subTest(kind=kind, before=before, after=after):
                        self.assertEqual(stability.text(before, after), stability.CHANGED)
                        self.assertEqual(stability.text(after, before), stability.CHANGED)

    def test_rewording_is_recognised_only_from_the_closed_list(self):
        rows = json.loads((PAIRS / "wording.json").read_text())["wording"]
        flagged = [r for r in rows if stability.text(*r) == stability.CHANGED]
        # The price of never missing a change. A person glances at these.
        self.assertEqual((len(rows), len(flagged)), (36, 15))

    def test_one_edited_character_counts_unless_it_is_neutral(self):
        sentence = "柜体满足安装条件，利旧 4 根，新增 2 根"
        for i, letter in enumerate(sentence):
            if letter not in " ":
                with self.subTest(dropped=letter, at=i):
                    self.assertEqual(stability.text(sentence, sentence[:i] + sentence[i + 1:]), stability.CHANGED)


def record(change):
    def apply(action):
        if action["tool"] == "record":
            for item in action["items"]:
                change(item)
        return action
    return apply


def judgment(**fields):
    return record(lambda item: item.update(fields) if "decision" in item else None)


def element(name, **fields):
    def apply(action):
        for page in action.get("pages", []):
            for item in page["items"]:
                if item["id"] == name:
                    item.update(fields)
        return action
    return apply


def renamed(action):
    """The same draft from another run: other ids, labels and stacking, and a slight shift."""
    if action["tool"] == "record":
        for item in action["items"]:
            item["id"] = NAMES.get(item["id"], item["id"])
            if "refs" in item:
                item["refs"] = [NAMES.get(r, r) for r in item["refs"]]
            if "label" in item:
                item["label"] += "（本期）"
    for page in action.get("pages", []):
        page["id"] = "main"
        for item in page["items"]:
            x, y, w, h = item["box"]
            item.update(id="x_" + item["id"], label=item["label"] + "栏", box=[x + 6, y + 3, w - 12, h],
                        refs=[NAMES.get(r, r) for r in item["refs"]][::-1],
                        text=re.sub(r"\{\{(\w+)\}\}", lambda m: "{{" + NAMES.get(m[1], m[1]) + "}}", item["text"]))
        page["items"].reverse()
    return action


def swapped(action):
    for page in action.get("pages", []):
        a, b = page["items"][1:3]
        a["box"], b["box"] = b["box"], a["box"]
    return action


def dropped(action):
    for page in action.get("pages", []):
        page["items"].pop()
    return action


def unshown_gap(action):
    """A pending record that neither a page nor a judgment mentions."""
    if any("decision" in i for i in action.get("items", [])):
        action["items"].append({"id": "more", "statement": "接地电阻未测", "why": "没有测试记录", "refs": ["site"],
                                "state": "pending"})
    return action


def unshown_claim(action):
    if any("decision" in i for i in action.get("items", [])):
        action["items"].append({"id": "more", "statement": "接地合格", "why": "按现场环境归纳", "refs": ["site"]})
    return action


def another_gap(action):
    action = unshown_gap(action)
    for page in action.get("pages", []):
        page["items"].append({"kind": "text", "id": "ground", "label": "接地", "box": [60, 480, 1120, 82],
                              "text": "{{more}}", "size": 26, "refs": ["more"]})
    return action


def unseen_gap(action):
    first = next((i for i in action.get("items", []) if "decision" in i), None)
    if first:
        action["items"].append({**first, "id": "second", "value": "另有一项待核", "why": "没有承重报告"})
    return action


def both(*changes):
    def apply(action):
        for change in changes:
            action = change(action)
        return action
    return apply


SAME = {"原样重跑": lambda a: a, "换编号、标签、次序并微移": renamed}
REWORDED = {
    "页面文字": element("reason", text="请补充检测证明和客户许可。"),
    "判断理由": judgment(why="缺少检测、许可或适用依据"),
    "两处一起": both(element("reason", text="请补充检测证明、客户许可"), judgment(why="缺乏检测、许可或者适用依据")),
}
CHANGED = {
    "number": {
        "写死另一个数": element("survey", text="{{site}} · 需求 7 根 · 现有 {{old}} 根"),
        "两个数对调": element("survey", text="{{site}} · 需求 {{old}} 根 · 现有 {{need}} 根"),
    },
    "text": {"单位变了": element("survey", text="{{site}} · 需求 {{need}} 箱 · 现有 {{old}} 根")},
    "conclusion": {
        "结论变了": both(judgment(value="不可利旧"), element("note", text="不可利旧，全部新增")),
        "页面没有写出的结论": judgment(value="不宜利旧"),
        "影响变了": judgment(effect="不影响新增数量"),
        "没有挂到页面的说明": unshown_claim,
    },
    "gap": {
        "页面上多一处待核": another_gap,
        "页面没有写出的待核": unseen_gap,
        "没有挂到页面的待核事实": unshown_gap,
        "少写一项要补的资料": element("reason", text="请补充检测证明"),
        "整句缺口被删": dropped,
        "待核理由变了": judgment(why="缺许可或适用依据"),
        "结论里多一个不字": element("note", text="不利旧待核，新增待核"),
    },
    "basis": {
        "少引用一项输入": record(lambda i: i["refs"].remove("old") if "decision" in i else None),
        "换了取数格": record(lambda i: i.update(cell="T1!B2") if i["id"] == "old" else None),
        "改用查询取同一个数": record(lambda i: (i.pop("cell"), i.update(sql="SELECT B FROM T1")) if i["id"] == "need" else None),
    },
    "layout": {"两句话对调位置": swapped, "底色变红": element("note", fill="#FFD6D6")},
}


def scripted(change):
    """Let the scripted model answer the same task in another way."""
    original = fixture.task

    def task(data, **kwargs):
        seen = deepcopy(data)
        for event in seen["events"]:
            if event["tool"] == "record" and event["ok"]:
                for row in event["result"]:
                    row["id"] = BACK.get(row["id"], row["id"])
        return change(deepcopy(original(seen, **kwargs)))

    return patch.object(fixture, "task", task)


class Reruns(fixture.Workshop):
    def rerun(self, change):
        with scripted(change):
            self.edit("trial", scope="合成试做", consent=True)
        s = self.load()
        return runs.get_json(self.store, s, s["attempts"][-1]["rendered"])

    def test_a_rerun_is_judged_by_what_it_says_and_where_it_comes_from(self):
        self.wiki()
        self.build()
        self.approve_definition()
        signed = self.rerun(lambda a: a)
        for expected, rows in ((stability.SAME, SAME), (stability.REWORDED, REWORDED)):
            for name, change in rows.items():
                with self.subTest(expected=expected, change=name):
                    self.assertEqual(stability.compare(signed, self.rerun(change))["state"], expected)
        for kind, rows in CHANGED.items():
            for name, change in rows.items():
                with self.subTest(kind=kind, change=name):
                    other = self.rerun(change)
                    for found in (stability.compare(signed, other), stability.compare(other, signed)):
                        self.assertEqual(found["state"], stability.CHANGED)
                        self.assertIn(kind, found["kinds"])


def load_tests(loader, _tests, _pattern):
    """The fixture carries tests of its own. Run only the ones defined here."""
    suite = loader.loadTestsFromTestCase(Wording)
    suite.addTest(Reruns("test_a_rerun_is_judged_by_what_it_says_and_where_it_comes_from"))
    return suite
