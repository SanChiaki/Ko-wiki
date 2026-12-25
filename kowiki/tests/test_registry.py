import contextlib
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

from kowiki import registry
from kowiki.cli import main

EXAMPLES = Path(__file__).resolve().parents[1] / "dora" / "power-cable"


class RegistryTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.folder)
        self.repo = self.folder / "published"
        self.publish(EXAMPLES / "infrastructure.yaml")
        self.publish(EXAMPLES / "detailed-design.yaml")
        self.source = self.folder / "solution.yaml"
        self.source.write_text("""module: solution
imports: {infrastructure: 1.0.0}
objects:
  Assessment:
    role: decision
    properties: {count: {type: integer}}
    actions: [submit]
  Demand: {}
  Deck: {}
links:
  - {name: assesses, from: Assessment, to: infrastructure.CableSpecification}
  - {name: informs, role: output, from: Assessment, to: Demand}
  - {name: appears_in, role: output, from: Demand, to: Deck}
actions:
  - {id: submit, criteria: [capacity], outputs: [summary]}
functions:
  - {id: capacity, kind: check, reads: [infrastructure.CableSpecification.cross_section]}
""", encoding="utf-8")
        self.publish(self.source)
        self.method = self.folder / "method.md"
        self.method.write_text("""---
type: method
module: solution
id: assess
applies_to: [solution.Assessment]
---
先确认适用范围。
""", encoding="utf-8")
        self.page = self.publish(self.method)

    def publish(self, path, ver="1.0.0"):
        return registry.publish(self.repo, path, ver, "reviewer")

    def lock(self, name="a", modules=None, method="1.0.0"):
        return registry.lock_project(self.folder, self.repo, name, modules or ["solution@1.0.0"],
                                     ["solution.assess@" + method] if method else [])

    def load(self, name="a"):
        return registry.load_lock(self.folder, self.repo, name)

    def test_independent_releases_and_adoption(self):
        self.lock()
        self.publish(EXAMPLES / "infrastructure.yaml", "2.0.0")
        self.method.write_text(self.method.read_text().replace("确认适用范围", "核实现场记录"))
        self.publish(self.method, "1.1.0")
        self.lock("b", ["solution@1.0.0", "detailed-design@1.0.0"], "1.1.0")
        old, new = self.load(), self.load("b")
        self.assertEqual(old.modules["infrastructure"]["version"], "1.0.0")
        self.assertNotIn("detailed-design.InstalledCable", old.objects)
        self.assertIn("detailed-design.InstalledCable", new.objects)
        self.assertIn("适用范围", old.methods["solution.assess"]["body"])
        self.assertIn("现场记录", new.methods["solution.assess"]["body"])
        self.assertEqual(old.modules["solution"], new.modules["solution"])

    def test_backward_output_lookup_and_criteria(self):
        self.lock()
        cat = self.load()
        for target in ("solution.Deck", "summary"):
            item, = cat.discover(target)
            self.assertEqual(item["object"], "solution.Assessment")
            self.assertIn("solution.capacity", item["functions"])
            self.assertIn("solution.assess", item["methods"])
            self.assertIn("infrastructure.CableSpecification", item["related"])
        self.assertFalse(cat.discover("infrastructure.Site"))
        self.assertFalse(cat.discover("unknown"))

    def test_compare_only_suggests(self):
        self.lock()
        cat = self.load()
        drafts = {"objects": {"电源线规格": {"identity": "物理编号",
                                             "properties": {"cross_section": {"unit": "m²"}}}}}
        row, = cat.candidates(drafts)
        self.assertEqual(row["different_units"], ["cross_section"])
        self.assertNotEqual(*row["identity"])
        self.assertNotIn("电源线规格", cat.objects)

    def test_conflicts_and_overwrites_are_refused(self):
        self.lock()
        with self.assertRaises(ValueError):
            self.lock()
        with self.assertRaises(ValueError):
            self.publish(self.method)
        with self.assertRaises(ValueError):
            registry.publish(self.repo, self.source, "2.0.0", " ")
        with self.assertRaises(ValueError):
            self.lock("missing", ["infrastructure@1.0.0"])
        self.publish(EXAMPLES / "infrastructure.yaml", "2.0.0")
        with self.assertRaisesRegex(ValueError, "版本冲突"):
            self.lock("mixed", ["infrastructure@2.0.0", "solution@1.0.0"])
        self.assertFalse((self.folder / "locks" / "mixed.yaml").exists())

    def test_lock_detects_drift_including_transitive_dependencies(self):
        self.lock()
        self.page.write_text(self.page.read_text() + "修改")
        with self.assertRaisesRegex(ValueError, "锁文件"):
            self.load()
        path = self.repo / "modules" / "infrastructure" / "1.0.0.yaml"
        path.write_text(path.read_text() + "# 修改\n")
        with self.assertRaisesRegex(ValueError, "依赖内容"):
            self.lock("new")

    def test_invalid_definitions_are_not_released(self):
        original = self.source.read_text()
        for before, after in [
            ("cross_section", "missing"), ("criteria: [capacity]", "criteria: [x]"),
            ("role: decision", "role: decision\n    is_a: Assessment"),
            ("kind: check", "kind: check, level: project"),
            ("kind: check", "kind: calculation"),
            ("infrastructure.CableSpecification}", "other.Unknown}"),
            ("Assessment:", "infrastructure.Site:"), ("module: solution", "module: ../bad"),
            ("module: solution", "module: solution\nmodule: malicious"),
            ("imports: {infrastructure: 1.0.0}", "imports: {}"),
        ]:
            with self.subTest(change=after):
                self.source.write_text(original.replace(before, after))
                with self.assertRaises((ValueError, registry.yaml.YAMLError)):
                    self.publish(self.source, "1.1.0")
        with self.assertRaises(ValueError):
            self.lock("../x")
        with self.assertRaises(ValueError):
            self.publish(self.method, "latest")

    def test_cli_is_independent_of_global_wiki(self):
        self.lock()
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = main(["ontology", "context", "--output", "summary",
                         "--dir", str(self.folder), "--registry", str(self.repo), "--lock", "a"])
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out.getvalue())["contributors"][0]["object"], "solution.Assessment")
        contributors = self.load().contributors("solution.Deck")
        self.assertIn("solution.Demand", {c["object"] for c in contributors})

    def test_existing_wiki_method_can_be_pinned_without_modifying_source(self):
        from kowiki.wiki.core import KB
        from kowiki.wiki.validate import validate

        source = Path(__file__).parent / "fixtures" / "mini"
        kb = self.folder / "kb"
        shutil.copytree(source, kb)
        page = kb / "wiki" / "reuse.md"
        page.write_text("""---
id: reuse
title: 核实来源
type: method
domain: [general]
summary: 单独检查每个范围的输入。
relations:
  from_source: [book]
---
请先核实来源。
""", encoding="utf-8", newline="\r\n")
        original = page.read_bytes()
        self.assertIn(b"\r\n", original)
        self.assertFalse([p for p in validate(KB(kb)) if p.level == "error"])
        with contextlib.redirect_stdout(io.StringIO()):
            code = main(["ontology", "publish", str(page), "--registry", str(self.repo), "--module", "solution",
                         "--applies-to", "solution.Assessment", "--version", "1.0.0", "--approved-by", "reviewer"])
        self.assertEqual(code, 0)
        self.assertEqual(original, page.read_bytes())
        page.write_text("后续编辑", encoding="utf-8")
        registry.lock_project(self.folder, self.repo, "wiki", ["solution@1.0.0"], ["solution.reuse@1.0.0"])
        locked = self.load("wiki").context("solution.Assessment")["methods"]["solution.reuse"]
        self.assertIn("核实来源", locked["body"])
        self.assertEqual(locked["relations"]["from_source"], ["book"])
        self.assertEqual(locked["wiki_revision"], registry.digest(original))
