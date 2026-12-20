import shutil
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
REPO = PKG.parent
sys.path.insert(0, str(REPO))

class SkillTests(unittest.TestCase):
    def test_every_skill_is_exposed_in_both_skill_directories(self):
        names = sorted(p.name for p in (PKG / "skills").iterdir() if (p / "SKILL.md").is_file())
        self.assertEqual(names, ["kowiki-apply", "kowiki-evaluate", "kowiki-interview", "kowiki-learn"])
        for folder in (".agents", ".claude"):
            for name in names:
                text = (REPO / folder / "skills" / name / "SKILL.md").read_text(encoding="utf-8")
                self.assertEqual(text, (PKG / "skills" / name / "SKILL.md").read_text(encoding="utf-8"))
                self.assertIn(f"name: {name}\n", text)


class DoraTests(unittest.TestCase):
    EXAMPLE = PKG / "dora" / "example-cabinet-reuse.yaml"

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.dir = self.tmp / "dora"
        (self.dir / "cards").mkdir(parents=True)
        shutil.copy(self.EXAMPLE, self.dir / "cards" / "cabinet-reuse.yaml")

    def card(self, card_id, text):
        (self.dir / "cards" / f"{card_id}.yaml").write_text(text, encoding="utf-8")

    def check_codes(self):
        from kowiki import dora
        return {p.code for p in dora.check(self.dir)[0] if p.level == "error"}

    def test_example_and_template_pass(self):
        from kowiki import dora
        problems, summary = dora.check(self.dir)
        self.assertEqual([p.code for p in problems], ["card-depends"])  # its upstream card is not written yet
        cats = summary["cabinet-reuse.yaml"]["categories"]
        self.assertEqual({k: v for k, v in cats.items() if v}, {"both": 8, "expert_only": 3, "doc_only": 1, "conflict": 1})
        shutil.copy(PKG / "dora" / "card-template.yaml", self.dir / "cards" / "example-decision.yaml")
        self.assertEqual(self.check_codes(), set())

    def test_confirmed_card_needs_every_item_answered(self):
        text = self.EXAMPLE.read_text(encoding="utf-8").replace("    verdict: ok\n  - name: 新增设备", "    verdict: \"\"\n  - name: 新增设备", 1)
        self.card("cabinet-reuse", text)
        self.assertIn("card-unconfirmed", self.check_codes())

    def test_fixed_needs_was_and_note(self):
        self.card("x", "id: x\ndecision: d\nstatus: interviewing\nobjects:\n  - {name: A, basis: doc, ref: r, verdict: fixed}\n")
        self.assertIn("card-verdict", self.check_codes())
