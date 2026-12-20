import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PKG = Path(__file__).resolve().parents[1]
REPO = PKG.parent
sys.path.insert(0, str(REPO))

from kowiki import graph as graph_mod  # noqa: E402
from kowiki import infer as infer_mod  # noqa: E402
from kowiki import lint as lint_mod  # noqa: E402
from kowiki.cli import main  # noqa: E402
from kowiki.core import KB  # noqa: E402
from kowiki.search import search  # noqa: E402
from kowiki.validate import validate  # noqa: E402

FIXTURE = PKG / "tests" / "fixtures" / "mini"
TEMPLATE = PKG / "template"


def run(*argv):
    out = io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(io.StringIO()):
        code = main(list(argv))
    return code, out.getvalue()


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.root = self.tmp / "kb"
        shutil.copytree(FIXTURE, self.root)
        self.addCleanup(shutil.rmtree, self.tmp)

    def write(self, note_id, frontmatter, body="正文"):
        (self.root / "wiki" / f"{note_id}.md").write_text(f"---\n{frontmatter}\n---\n\n{body}\n", encoding="utf-8")

    def edit(self, rel_path, old, new):
        path = self.root / rel_path
        text = path.read_text(encoding="utf-8")
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding="utf-8")

    def codes(self, level="error"):
        return {p.code for p in validate(KB(self.root)) if p.level == level}


class ValidateTests(Base):
    def test_fixture_is_valid(self):
        self.assertEqual([str(p) for p in validate(KB(self.root))], [])

    def test_shipped_knowledge_base_is_valid(self):
        self.assertEqual([p for p in validate(KB(TEMPLATE)) if p.level == "error"], [])

    def test_unknown_type_relation_domain_and_target(self):
        self.write("x", "id: x\ntitle: X\ntype: gizmo\ndomain: [mars]\nrelations:\n  loves: [book]\n  from_source: [nope]")
        self.assertEqual(
            self.codes(), {"type-unknown", "domain-unknown", "relation-unknown", "relation-target-missing"}
        )

    def test_missing_frontmatter_and_id_mismatch(self):
        (self.root / "wiki" / "bare.md").write_text("no frontmatter", encoding="utf-8")
        self.write("y", "id: other\ntitle: Y\ntype: concept\ndomain: [general]")
        self.assertEqual(self.codes(), {"frontmatter-missing", "id-filename"})

    def test_duplicate_id_across_folders(self):
        (self.root / "wiki" / "sub").mkdir()
        shutil.copy(self.root / "wiki" / "book.md", self.root / "wiki" / "sub" / "book.md")
        self.assertIn("id-duplicate", self.codes())

    def test_range_and_domain_are_enforced_with_subtypes(self):
        # constrained_by must end at a constraint; supports must start at evidence (case is a subtype, so ok)
        self.write("z", "id: z\ntitle: Z\ntype: concept\ndomain: [general]\nrelations:\n  constrained_by: [platform]\n  supports: [platform]")
        self.assertEqual(self.codes(), {"relation-range", "relation-domain"})
        self.write("z", "id: z\ntitle: Z\ntype: case\ndomain: [general]\nrelations:\n  supports: [platform]\n  from_source: [book]")
        self.assertEqual(self.codes(), set())

    def test_about_links_evidence_or_decision_to_entity(self):
        self.write("z", "id: z\ntitle: Z\ntype: case\ndomain: [general]\nrelations:\n  about: [platform]\n  from_source: [book]")
        self.assertEqual(self.codes(), set())
        self.write("z", "id: z\ntitle: Z\ntype: concept\ndomain: [general]\nrelations:\n  about: [feedback-loop]")
        self.assertEqual(self.codes(), {"relation-range", "relation-domain"})

    def test_necessary_conditions(self):
        self.write("d", "id: d\ntitle: D\ntype: decision\ndomain: [general]")
        self.write("t", "id: t\ntitle: T\ntype: tradeoff\ndomain: [general]\nrelations:\n  trades_off: [platform]")
        self.write("e", "id: e\ntitle: E\ntype: case\ndomain: [general]")  # inherited from evidence
        problems = [p for p in validate(KB(self.root)) if p.code == "requires-unmet"]
        self.assertEqual(len(problems), 3)

    def test_disjoint_types(self):
        self.write("m", "id: m\ntitle: M\ntype: person\nalso: [mechanism]\ndomain: [general]")
        self.assertEqual(self.codes(), {"type-disjoint"})
        self.write("m", "id: m\ntitle: M\ntype: concept\nalso: [mechanism]\ndomain: [general]")
        self.assertEqual(self.codes(), set())

    def test_self_reference_asymmetry_and_cycles(self):
        self.write("a", "id: a\ntitle: A\ntype: concept\ndomain: [general]\nrelations:\n  part_of: [a, b]")
        self.write("b", "id: b\ntitle: B\ntype: concept\ndomain: [general]\nrelations:\n  part_of: [a]")
        self.assertEqual(self.codes(), {"relation-self", "relation-asymmetric"})
        self.write("a", "id: a\ntitle: A\ntype: concept\ndomain: [general]\nrelations:\n  part_of: [b]")
        self.write("b", "id: b\ntitle: B\ntype: concept\ndomain: [general]\nrelations:\n  part_of: [c]")
        self.write("c", "id: c\ntitle: C\ntype: concept\ndomain: [general]\nrelations:\n  part_of: [a]")
        self.assertEqual(self.codes(), {"relation-cycle"})

    def test_broken_wikilink_is_a_warning(self):
        self.write("w", "id: w\ntitle: W\ntype: concept\ndomain: [general]", "见 [[ghost]] 和 [[book|那本书]]")
        self.assertEqual(self.codes("error"), set())
        self.assertEqual(self.codes("warning"), {"link-broken"})

    def test_top_level_types_are_frozen(self):
        self.edit("schema/ontology.yaml", "\n  case:\n", "\n  vibe:\n    label: 感觉\n  case:\n")
        self.assertIn("top-level-frozen", self.codes())

    def test_subtype_may_be_added(self):
        self.edit("schema/ontology.yaml", "\n  case:\n", "\n  experiment:\n    label: 实验\n    parent: evidence\n  case:\n")
        self.assertEqual(self.codes(), set())

    def test_broken_ontology_is_reported_not_raised(self):
        self.edit("schema/ontology.yaml", "chain: [instance_of, specializes]", "chain: [instance_of, nope]")
        self.edit("schema/ontology.yaml", "parent: evidence", "parent: missing")
        self.assertTrue({"rule-relation-unknown", "type-parent-unknown"} <= self.codes())
        (self.root / "schema" / "ontology.yaml").write_text("types: [", encoding="utf-8")
        self.assertEqual(self.codes(), {"ontology-yaml"})

    def test_malformed_ontology_sections_do_not_crash(self):
        import yaml
        path = self.root / "schema" / "ontology.yaml"
        good = yaml.safe_load(path.read_text(encoding="utf-8"))
        mutations = [
            lambda d: d["rules"].append("oops"),
            lambda d: d["rules"].append({"kind": "chain"}),
            lambda d: d["rules"].append({"id": "r", "kind": "chain", "chain": ["part_of"], "infer": "part_of"}),
            lambda d: d.update(types=["a"]),
            lambda d: d.update(relations="x"),
            lambda d: d["types"].update(case="evidence"),
            lambda d: d["types"]["case"].update(requires=["bad"]),
            lambda d: d["types"]["decision"].update(requires=[{"relation": "based_on", "min": "many"}]),
            lambda d: d["defined_classes"].update(x={"base": "concept", "where": ["bad"]}),
            lambda d: d["defined_classes"]["bottleneck"]["where"][0].update(min="x"),
            lambda d: d["disjoint"].append("concept"),
            lambda d: d["disjoint"].append([{"a": 1}]),
            lambda d: d["governance"].update(frozen_top_level="concept"),
            lambda d: d["governance"].update(prune_below_instances="two"),
        ]
        for i, mutate in enumerate(mutations):
            data = yaml.safe_load(yaml.safe_dump(good))
            mutate(data)
            path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
            with self.subTest(mutation=i):
                self.assertTrue(self.codes(), "a malformed ontology must produce an error")
                self.assertEqual(run("--root", str(self.root), "infer")[0], 2)
                self.assertEqual(run("--root", str(self.root), "lint")[0], 2)

    def test_null_relation_spec_is_allowed(self):
        self.edit("schema/ontology.yaml", "  contradicts:\n    label: 矛盾\n    description: A 与 B 不能同时成立。\n    symmetric: true\n", "  contradicts:\n")
        self.assertEqual(self.codes(), set())

    def test_missing_ontology_reports_one_cause(self):
        (self.root / "schema" / "ontology.yaml").unlink()
        self.assertEqual([p.code for p in validate(KB(self.root))], ["ontology-missing"])

    def test_fixture_ontology_matches_shipped_ontology(self):
        shipped = (TEMPLATE / "schema" / "ontology.yaml").read_text(encoding="utf-8")
        self.assertEqual(shipped, (FIXTURE / "schema" / "ontology.yaml").read_text(encoding="utf-8"))

    def test_local_additions_are_laid_over_the_standard_ontology(self):
        (self.root / "schema" / "local.yaml").write_text(
            "domains:\n  biology: {label: 生物}\n  business: {label: 商业}\n  cooking: {label: 烹饪}\n"
            "types:\n  recipe:\n    label: 菜谱\n    parent: method\n", encoding="utf-8")
        self.write("x", "id: x\ntitle: X\ntype: recipe\ndomain: [cooking]\nsummary: s\nrelations:\n  from_source: [book]")
        self.assertEqual(self.codes(), set())

    def test_local_file_cannot_change_governance_or_add_top_level_types(self):
        local = self.root / "schema" / "local.yaml"
        local.write_text("governance: {}\n", encoding="utf-8")
        self.assertEqual(self.codes(), {"ontology-shape"})
        local.write_text("domains:\n  biology: {label: 生物}\n  business: {label: 商业}\ntypes:\n  rogue:\n    label: 新顶层\n", encoding="utf-8")
        self.assertIn("top-level-frozen", self.codes())


class InferTests(Base):
    def edges(self):
        return {(e["from"], e["rel"], e["to"]): e for e in infer_mod.infer(KB(self.root))["edges"]}

    def test_chain_co_target_and_symmetry(self):
        edges = self.edges()
        # population-boom is an instance of compound-growth, which specializes feedback-loop
        self.assertEqual(edges[("population-boom", "instance_of", "feedback-loop")]["rule"], "inherited-instance")
        # ... so it shares an abstraction with network-effect, from another domain
        iso = edges[("network-effect", "isomorphic_to", "population-boom")]
        self.assertEqual(iso["rule"], "shared-abstraction")
        self.assertEqual(len(iso["because"]), 2)
        self.assertIn(("population-boom", "isomorphic_to", "network-effect"), edges)
        self.assertEqual(edges[("network-effect", "constrained_by", "attention")]["rule"], "inherited-constraint")
        self.assertEqual(len(edges), 4)

    def test_same_domain_instances_are_not_isomorphic(self):
        self.edit("wiki/population-boom.md", "biology", "business")
        self.assertFalse([k for k in self.edges() if k[1] == "isomorphic_to"])

    def test_transitive_closure(self):
        self.write("ads", "id: ads\ntitle: 广告\ntype: concept\ndomain: [business]\nrelations:\n  part_of: [network-effect]")
        edges = self.edges()
        self.assertEqual(edges[("ads", "part_of", "platform")]["rule"], "transitive")
        self.assertIn(("ads", "constrained_by", "attention"), edges)

    def test_defined_classes(self):
        classes = {(c["note"], c["class"]) for c in infer_mod.infer(KB(self.root))["classes"]}
        self.assertEqual(classes, {("feedback-loop", "cross_domain_pattern"), ("go-platform", "grounded_decision")})

    def test_output_is_deterministic_and_separate_from_notes(self):
        before = {p: p.read_bytes() for p in (self.root / "wiki").glob("*.md")}
        code, _ = run("--root", str(self.root), "infer")
        self.assertEqual(code, 0)
        first = (self.root / "derived" / "inferred.yaml").read_text(encoding="utf-8")
        run("--root", str(self.root), "infer")
        self.assertEqual(first, (self.root / "derived" / "inferred.yaml").read_text(encoding="utf-8"))
        self.assertEqual(before, {p: p.read_bytes() for p in (self.root / "wiki").glob("*.md")})
        self.assertEqual(run("--root", str(self.root), "infer", "--check")[0], 0)

    def test_check_detects_staleness(self):
        self.edit("wiki/population-boom.md", "biology", "business")
        self.assertEqual(run("--root", str(self.root), "infer", "--check")[0], 1)

    def test_infer_refuses_invalid_knowledge_base(self):
        self.write("bad", "id: bad\ntitle: Bad\ntype: gizmo\ndomain: [general]")
        stale = (self.root / "derived" / "inferred.yaml").read_text(encoding="utf-8")
        self.assertEqual(run("--root", str(self.root), "infer")[0], 2)
        self.assertEqual(stale, (self.root / "derived" / "inferred.yaml").read_text(encoding="utf-8"))


class OtherCommandTests(Base):
    def test_search(self):
        kb = KB(self.root)
        self.assertEqual(search(kb, "网络效应")[0]["id"], "network-effect")
        self.assertEqual([h["id"] for h in search(kb, "平台", type_filter="entity")], ["platform"])
        self.assertEqual(search(kb, "平台", domain="biology"), [])
        self.assertEqual(search(kb, "不存在的词"), [])

    def test_graph_export_and_neighbourhood(self):
        data = graph_mod.build(KB(self.root))
        self.assertEqual(len(data["nodes"]), 8)
        self.assertEqual(sum(e["inferred"] for e in data["edges"]), 4)
        noted = [e for e in data["edges"] if e.get("note")]
        self.assertEqual([(e["from"], e["note"]) for e in noted], [("go-platform", "类比")])
        sub = graph_mod.neighbourhood(data, "attention", 1)
        self.assertEqual({n["id"] for n in sub["nodes"]}, {"attention", "platform", "network-effect", "book"})
        self.assertIn("-.->|受限于|", graph_mod.to_mermaid(sub))
        self.assertIn("style=dashed", graph_mod.to_dot(sub))
        code, out = run("--root", str(self.root), "graph", "--node", "platform")
        self.assertEqual(code, 0)
        self.assertIn("platform", {n["id"] for n in json.loads(out)["nodes"]})
        self.assertEqual(run("--root", str(self.root), "graph", "--node", "ghost")[0], 2)

    def test_lint_findings(self):
        self.assertEqual(run("--root", str(self.root), "lint")[0], 0)
        self.write("lonely", "id: lonely\ntitle: 平台\ntype: concept\ndomain: [general]")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0]}
        self.assertTrue({"orphan", "no-source", "duplicate-name", "no-summary", "derived-stale", "index-stale", "link-untyped"} <= codes)
        self.assertEqual(run("--root", str(self.root), "lint")[0], 1)

    def test_source_pages_carry_an_assessment(self):
        self.write("paper", "id: paper\ntitle: 一篇文章\ntype: source\ndomain: [general]\nsummary: 一篇文章")
        self.assertEqual(self.codes(), {"field-required"})
        self.write("paper", "id: paper\ntitle: 一篇文章\ntype: source\ndomain: [general]\nsummary: 一篇文章\ncredibility: great\nverdict: full")
        self.assertEqual(self.codes(), {"field-value"})
        self.write("paper", "id: paper\ntitle: 一篇文章\ntype: source\ndomain: [general]\nsummary: 一篇文章\ncredibility: low\nverdict: summary")
        self.assertEqual(self.codes(), set())
        self.write("claim", "id: claim\ntitle: 一个说法\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [paper]")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0] if "claim" in p.where}
        self.assertIn("weak-source", codes)
        self.write("claim", "id: claim\ntitle: 一个说法\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [paper, book]")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0] if "claim" in p.where}
        self.assertNotIn("weak-source", codes)
        run("--root", str(self.root), "index")
        index = (self.root / "derived" / "index.md").read_text(encoding="utf-8")
        self.assertIn("可信度 low", index)
        self.assertIn("2 份资料", index)

    def test_index_shows_aliases_and_contradictions(self):
        self.write("certain", "id: certain\ntitle: 确定的反馈\ntype: concept\ndomain: [general]\nsummary: 一句话\naliases: [上瘾, 即时反馈]\nrelations:\n  contradicts: [random]\n  from_source: [book]")
        self.write("random", "id: random\ntitle: 随机的奖励\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [book]")
        run("--root", str(self.root), "index")
        index = (self.root / "derived" / "index.md").read_text(encoding="utf-8")
        self.assertIn("[[certain]] 确定的反馈（又名：上瘾、即时反馈）", index)
        self.assertIn("⚠ 与 [[random]] 矛盾", index)
        # 矛盾只写在一边，另一边的索引行也要标。
        self.assertIn("⚠ 与 [[certain]] 矛盾", index)

    def test_lint_checks_pictures_and_big_files(self):
        def found(name):
            return {p.code for p in lint_mod.lint(KB(self.root))[0] if name in p.where}

        body = "![](https://example.com/a.png)\n\n![增长曲线](../raw/assets/chart.webp)\n\n![[photo.jpg]]"
        self.write("pics", "id: pics\ntitle: 带图的页面\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [book]", body=body)
        # 嵌入的图片不算指向笔记的链接，不应报 link-broken。
        self.assertNotIn("link-broken", {p.code for p in validate(KB(self.root))})
        self.assertEqual(found("pics"), {"image-external", "image-missing"})
        problems = [p for p in lint_mod.lint(KB(self.root))[0] if p.code == "image-missing"]
        self.assertEqual(len(problems), 2)
        assets = self.root / "raw" / "assets"
        assets.mkdir(parents=True)
        (assets / "chart.webp").write_bytes(b"x" * 1000)
        (assets / "photo.jpg").write_bytes(b"x" * 600 * 1024)
        self.assertEqual(found("pics"), {"image-external"})
        self.assertEqual(found("raw/assets"), {"file-large"})
        self.write("pics", "id: pics\ntitle: 带图的页面\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [book]", body="![](../raw/assets/chart.webp)")
        self.assertEqual(found("pics"), {"image-no-text"})
        large = self.root / "raw" / "large"
        large.mkdir(parents=True)
        (assets / "photo.jpg").rename(large / "photo.jpg")
        self.assertEqual(found("raw/"), set())

    def test_lint_summarises_untyped_links(self):
        self.write("essay", "id: essay\ntitle: 随笔\ntype: concept\ndomain: [general]\nsummary: 一句话\nrelations:\n  from_source: [book]",
                   body="顺带提到 [[platform]]。")
        code, out = run("--root", str(self.root), "lint")[:2]
        self.assertNotIn("link-untyped", out)
        self.assertIn("--links", out)
        self.assertIn("link-untyped", run("--root", str(self.root), "lint", "--links")[1])

    def test_synthesis_pages_cite_by_link(self):
        self.write("answer", "id: answer\ntitle: 平台为什么难迁移\ntype: synthesis\ndomain: [general]\nsummary: 一次问答的存档",
                   body="依据 [[platform]] 和 [[network-effect]]。")
        self.assertEqual(self.codes(), set())
        found = {(p.code, p.where) for p in lint_mod.lint(KB(self.root))[0] if "answer" in p.where}
        self.assertEqual({c for c, _ in found} & {"no-source", "link-untyped", "orphan"}, set())
        self.write("answer", "id: answer\ntitle: 平台为什么难迁移\ntype: synthesis\ndomain: [general]\nsummary: 一次问答的存档", body="没有引用。")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0] if "answer" in p.where}
        self.assertTrue({"no-source", "orphan"} <= codes)

    def test_lint_checks_proposals(self):
        (self.root / "proposals").mkdir()
        (self.root / "proposals" / "experiment.md").write_text(
            "---\nproposed: experiment\nkind: type\nparent: nothing\nstatus: open\ncandidates: [book, ghost]\n---\n", encoding="utf-8")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0]}
        self.assertTrue({"proposal-parent", "proposal-threshold"} <= codes)

    def test_relation_proposal_needs_no_parent(self):
        (self.root / "proposals").mkdir()
        (self.root / "proposals" / "about.md").write_text(
            "---\nproposed: about\nkind: relation\nstatus: open\ncandidates: [book, ghost]\n---\n", encoding="utf-8")
        codes = {p.code for p in lint_mod.lint(KB(self.root))[0]}
        self.assertNotIn("proposal-parent", codes)
        self.assertIn("proposal-threshold", codes)

    def test_index(self):
        self.assertEqual(run("--root", str(self.root), "index", "--check")[0], 0)
        self.edit("wiki/platform.md", "title: 平台", "title: 平台型产品")
        self.assertEqual(run("--root", str(self.root), "index", "--check")[0], 1)
        run("--root", str(self.root), "index")
        self.assertIn("平台型产品", (self.root / "derived" / "index.md").read_text(encoding="utf-8"))

    def test_validate_cli_json_and_exit_code(self):
        code, out = run("--root", str(self.root), "validate", "--json")
        self.assertEqual((code, json.loads(out)["ok"]), (0, True))
        self.write("bad", "id: bad\ntitle: Bad\ntype: gizmo\ndomain: [general]")
        code, out = run("--root", str(self.root), "validate", "--json")
        self.assertEqual((code, json.loads(out)["counts"]["error"]), (1, 1))


class AdapterTests(Base):
    def test_mcp_server_round_trip(self):
        requests = [
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2024-11-05"}},
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
            {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "kb_search", "arguments": {"query": "网络效应"}}},
            {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "kb_graph", "arguments": {}}},
            {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "kb_search", "arguments": {"query": "--help --limit"}}},
            {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "kb_graph", "arguments": {"node": "--output", "format": "mermaid"}}},
        ]
        proc = subprocess.run(
            [sys.executable, str(PKG / "adapters" / "mcp" / "server.py"), "--root", str(self.root)],
            input="\n".join(json.dumps(r) for r in requests) + "\n", capture_output=True, text=True, encoding="utf-8", timeout=60,
        )
        replies = [json.loads(line) for line in proc.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [1, 2, 3, 4, 5, 6])
        # option-looking input is treated as data, never as a command line option
        self.assertEqual(replies[4]["result"]["content"][0]["text"], "[]")
        self.assertIn("--output 不存在", replies[5]["result"]["content"][0]["text"])
        self.assertEqual(len(replies[1]["result"]["tools"]), 6)
        hits = json.loads(replies[2]["result"]["content"][0]["text"])
        self.assertEqual(hits[0]["id"], "network-effect")
        self.assertIn("error", replies[3])


class HomeTests(unittest.TestCase):
    """Finding and creating the single, shared knowledge base directory."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.tmp)
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config")}

    def run_cli(self, *argv, env=None, cwd=None):
        full = {k: v for k, v in os.environ.items() if k != "KOWIKI_HOME"}
        full.update(self.env, PYTHONPATH=str(REPO), PYTHONIOENCODING="utf-8", **(env or {}))
        return subprocess.run([sys.executable, "-m", "kowiki", *argv], env=full, cwd=cwd or self.tmp,
                              capture_output=True, text=True, encoding="utf-8", timeout=60)

    def test_init_creates_a_valid_knowledge_base_and_never_overwrites(self):
        home = self.tmp / "kb"
        self.assertEqual(self.run_cli("init", str(home)).returncode, 0)
        for rel in ("schema/ontology.yaml", "schema/local.yaml", "wiki", "raw", "log.md", "derived/index.md", "derived/inferred.yaml"):
            self.assertTrue((home / rel).exists(), rel)
        self.assertEqual(self.run_cli("--root", str(home), "validate").returncode, 0)
        self.assertEqual(self.run_cli("--root", str(home), "index", "--check").returncode, 0)
        (home / "log.md").write_text("mine\n", encoding="utf-8")
        self.assertEqual(self.run_cli("init", str(home)).returncode, 0)
        self.assertEqual((home / "log.md").read_text(encoding="utf-8"), "mine\n")

    def test_lookup_order_root_then_env_then_remembered_then_cwd(self):
        a, b, c = (self.tmp / n for n in "abc")
        for path in (a, b, c):
            self.run_cli("init", str(path))
        where = lambda *argv, **kw: self.run_cli(*argv, "where", "-q", **kw).stdout.strip()
        self.assertEqual(where(cwd=c), str(c.resolve()))                       # cwd is a knowledge base
        self.run_cli("init", str(b), "--remember")
        self.assertEqual(where(cwd=c), str(b.resolve()))                       # remembered beats cwd
        self.assertEqual(where(env={"KOWIKI_HOME": str(a)}), str(a.resolve()))  # env beats remembered
        self.assertEqual(where("--root", str(c), env={"KOWIKI_HOME": str(a)}), str(c.resolve()))

    def test_upgrade_replaces_the_standard_ontology_and_keeps_local_content(self):
        import yaml
        home = self.tmp / "kb"
        self.run_cli("init", str(home))
        onto, local = home / "schema" / "ontology.yaml", home / "schema" / "local.yaml"
        shipped = onto.read_text(encoding="utf-8")
        # an older knowledge base: lower version, its own domain and subtype inline, one standard type edited by hand
        old = yaml.safe_load(shipped)
        old["version"] = 1
        old["domains"]["cooking"] = {"label": "烹饪"}
        old["types"]["recipe"] = {"label": "菜谱", "parent": "method"}
        old["types"]["concept"]["label"] = "想法"
        onto.write_text(yaml.safe_dump(old, allow_unicode=True, sort_keys=False), encoding="utf-8")
        local.unlink()
        (home / "wiki" / "x.md").write_text("---\nid: x\ntitle: X\ntype: recipe\ndomain: [cooking]\nsummary: s\n---\n\n正文\n", encoding="utf-8")
        proc = self.run_cli("--root", str(home), "validate")
        self.assertIn("自动更新", proc.stderr)
        self.assertEqual(onto.read_text(encoding="utf-8"), shipped)
        kept = yaml.safe_load(local.read_text(encoding="utf-8"))
        self.assertEqual(kept["domains"], {"cooking": {"label": "烹饪"}})
        self.assertEqual(list(kept["types"]), ["recipe"])
        self.assertTrue((home / "schema" / "ontology.v1.bak.yaml").exists())
        self.assertIn("types.concept", (home / "log.md").read_text(encoding="utf-8"))
        self.assertNotIn("domain-unknown", proc.stdout)
        self.assertNotIn("type-unknown", proc.stdout)
        # same version: nothing happens again, and hand edits are left alone
        self.assertEqual(self.run_cli("--root", str(home), "validate").stderr, "")

    def test_no_knowledge_base_is_a_clear_refusal(self):
        proc = self.run_cli("validate")
        self.assertEqual(proc.returncode, 2)
        self.assertIn("init", proc.stderr)


class DashboardTests(Base):
    def page_data(self, html):
        start = html.index("const KOWIKI = ") + len("const KOWIKI = ")
        return json.loads(html[start:html.index(";\n", start)])

    def test_dashboard_writes_a_self_contained_page(self):
        code, out = run("--root", str(self.root), "dashboard")
        self.assertEqual(code, 0)
        html = (self.root / "derived" / "dashboard.html").read_text(encoding="utf-8")
        self.assertNotIn("/*__KOWIKI_DATA__*/", html)
        self.assertNotIn("http://", html.replace("http://www.w3.org/2000/svg", ""))
        self.assertNotIn("https://", html)
        data = self.page_data(html)
        kb = KB(self.root)
        self.assertEqual(len(data["nodes"]), len(kb.notes))
        self.assertEqual(data["types"]["pattern"]["total"], sum(n.type == "pattern" for n in kb.notes.values()))
        self.assertEqual(data["types"]["entity"]["total"], sum(kb.ontology.is_a(n.type, "entity") for n in kb.notes.values()))
        self.assertEqual(sum(r["asserted"] for r in data["relations"].values()), len(kb.asserted_triples()))
        self.assertTrue(any(e["rel"] == "isomorphic_to" and e["inferred"] for e in data["edges"]))
        self.assertEqual(data["history"][-1]["notes"], len(kb.notes))

    def test_page_text_cannot_break_out_of_the_script(self):
        self.write("evil", "id: evil\ntitle: \"</script><b>x\"\ntype: concept\ndomain: [business]\nsummary: s\nrelations:\n  from_source: [book]")
        run("--root", str(self.root), "dashboard")
        html = (self.root / "derived" / "dashboard.html").read_text(encoding="utf-8")
        self.assertEqual(html.count("</script>"), 1)
        self.assertIn("<\\/script><b>x", html)

    def test_history_keeps_one_snapshot_per_day(self):
        from kowiki import dashboard as dash
        kb = KB(self.root)
        dash.record(kb, "2026-01-01")
        dash.record(kb, "2026-01-02")
        self.write("extra", "id: extra\ntitle: Extra\ntype: concept\ndomain: [business]\nsummary: s\nrelations:\n  from_source: [book]")
        dash.record(KB(self.root), "2026-01-02")
        rows = dash.read_history(KB(self.root))
        self.assertEqual([r["date"] for r in rows], ["2026-01-01", "2026-01-02"])
        self.assertEqual(rows[1]["notes"], rows[0]["notes"] + 1)

    def test_index_records_a_snapshot(self):
        run("--root", str(self.root), "index")
        self.assertTrue((self.root / "derived" / "history.jsonl").is_file())
        self.assertTrue((self.root / "derived" / "dashboard.html").is_file())
        run("--root", str(self.root), "index", "--check")
        self.assertEqual(len((self.root / "derived" / "history.jsonl").read_text(encoding="utf-8").splitlines()), 1)

    def test_backfill_from_git(self):
        if shutil.which("git") is None:
            self.skipTest("git not installed")
        from kowiki import dashboard as dash
        env = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@t"}
        git = lambda *a, **kw: subprocess.run(["git", "-C", str(self.tmp), *a], check=True, capture_output=True, env={**env, **kw})
        # the knowledge base sits in a subfolder of the repository, as it may in practice
        git("init", "-q")
        (self.root / "wiki" / "book.md").rename(self.tmp / "book.md")
        git("add", "-A")
        git("commit", "-qm", "one", GIT_AUTHOR_DATE="2026-03-01T10:00:00", GIT_COMMITTER_DATE="2026-03-01T10:00:00")
        (self.tmp / "book.md").rename(self.root / "wiki" / "book.md")
        git("add", "-A")
        git("commit", "-qm", "two", GIT_AUTHOR_DATE="2026-03-05T10:00:00", GIT_COMMITTER_DATE="2026-03-05T10:00:00")
        self.assertEqual(dash.backfill_from_git(KB(self.root)), 2)
        rows = dash.read_history(KB(self.root))
        self.assertEqual([r["date"] for r in rows], ["2026-03-01", "2026-03-05"])
        self.assertEqual(rows[1]["notes"], rows[0]["notes"] + 1)
        self.assertEqual(dash.backfill_from_git(KB(self.root)), 0)

    def test_log_events_are_parsed(self):
        from kowiki import dashboard as dash
        (self.root / "log.md").write_text("# 日志\n\n## [2026-02-03] ingest | 某本书\n- x\n## [2026-02-04] lint\n", encoding="utf-8")
        self.assertEqual(dash.log_events(KB(self.root)), [
            {"date": "2026-02-03", "op": "ingest", "target": "某本书"},
            {"date": "2026-02-04", "op": "lint", "target": ""},
        ])


class SkillTests(unittest.TestCase):
    def test_every_skill_is_exposed_in_both_skill_directories(self):
        names = sorted(p.name for p in (PKG / "skills").iterdir() if (p / "SKILL.md").is_file())
        self.assertEqual(names, ["kowiki-ingest", "kowiki-interview", "kowiki-lint", "kowiki-query"])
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

    def test_merge_refuses_broken_cards(self):
        self.card("bad", "id: other\ndecision: d\nstatus: draft\n")
        code, _ = run("dora", "merge", "--legacy", "--dir", str(self.dir))
        self.assertEqual(code, 2)
        self.assertFalse((self.dir / "ontology.draft.yaml").exists())
        self.assertFalse((self.dir / "jobs.draft.yaml").exists())

    def test_merge_joins_aliases_and_reports_duplicates_and_conflicts(self):
        import yaml
        self.card("power-reuse", """id: power-reuse
decision: 原电源能否利旧
status: confirmed
done_when: 给出利旧或扩容
confirmed_by: [E2]
confirmed_on: 2026-12-02
objects:
  - name: 旧机柜
    keys: [{name: 空开路数与规格, source: 勘测}, {name: 散热能力, unit: kW}]
    basis: expert
    verdict: added
  - name: 原电源
    keys: [{name: 剩余容量, unit: A}]
    basis: doc
    ref: 指导书
    verdict: ok
  - name: 原电源模块
    keys: [{name: 剩余容量, unit: A}, {name: 模块数}]
    basis: guess
    verdict: ok
  - name: 草稿里猜错的
    basis: guess
    verdict: removed
    note: 不用看
relations:
  - statement: 新增设备热耗之和 <=  原机柜散热能力
    objects: [旧机柜]
    kind: hard
    level: company
    basis: expert
    verdict: added
actions: []
""")
        code, out = run("dora", "merge", "--legacy", "--dir", str(self.dir))
        self.assertEqual(code, 0)
        onto = yaml.safe_load((self.dir / "ontology.draft.yaml").read_text(encoding="utf-8"))
        jobs = yaml.safe_load((self.dir / "jobs.draft.yaml").read_text(encoding="utf-8"))
        self.assertEqual(set(onto) - {"version", "generated_on", "generated_from"}, {"objects", "links", "actions", "functions"})
        self.assertNotIn("decisions", onto)                 # decisions live in the job layer
        power = next(d for d in jobs["decisions"] if d["id"] == "power-reuse")
        names = [o["name"] for o in power["where"]["objects"]]
        self.assertIn("原机柜", names)                      # 旧机柜 is an alias on the first card
        self.assertNotIn("旧机柜", names)
        self.assertNotIn("草稿里猜错的", names)
        func = next(f for f in onto["functions"] if f["statement"].startswith("新增设备热耗"))
        self.assertEqual(func["used_by"], ["cabinet-reuse"])
        self.assertEqual(func["kind"], "check")
        # The second card uses a different level and input contract.
        other = next(f for f in onto["functions"] if f["used_by"] == ["power-reuse"])
        self.assertNotEqual(func["id"], other["id"])
        self.assertNotIn(func["id"], power["how"]["bottom_lines"])
        self.assertIn(other["id"], power["how"]["bottom_lines"])
        self.assertNotIn("原机柜锈蚀等级 >= 3 级时不利旧", [f["statement"] for f in onto["functions"]])
        report = (self.dir / "merge-report.md").read_text(encoding="utf-8")
        self.assertIn("“原电源”和“原电源模块”", report)
        self.assertIn("层级不一致", report)
        self.assertIn("单位不一致", report)
        self.assertEqual(onto["version"], 1)
        self.assertEqual(jobs["version"], 1)

    def test_merge_diffs_against_approved_version(self):
        import yaml
        run("dora", "merge", "--legacy", "--dir", str(self.dir))
        (self.dir / "ontology.draft.yaml").rename(self.dir / "ontology.yaml")
        (self.dir / "jobs.draft.yaml").rename(self.dir / "jobs.yaml")
        code, out = run("dora", "merge", "--legacy", "--dir", str(self.dir))
        onto = yaml.safe_load((self.dir / "ontology.draft.yaml").read_text(encoding="utf-8"))
        jobs = yaml.safe_load((self.dir / "jobs.draft.yaml").read_text(encoding="utf-8"))
        self.assertEqual((onto["version"], jobs["version"]), (2, 2))
        self.assertIn("## 新函数（0）", out)
        self.assertIn("## 新动作类型（0）", out)
        self.assertIn("## 新决策（0）", out)

    def test_examples_are_what_merge_produces(self):
        import yaml
        from kowiki import dora
        onto_ex = yaml.safe_load((PKG / "dora" / "example-ontology.yaml").read_text(encoding="utf-8"))
        jobs_ex = yaml.safe_load((PKG / "dora" / "example-jobs.yaml").read_text(encoding="utf-8"))
        shutil.copy(PKG / "dora" / "example-ontology.yaml", self.dir / "ontology.yaml")
        shutil.copy(PKG / "dora" / "example-jobs.yaml", self.dir / "jobs.yaml")
        shutil.copy(PKG / "dora" / "example-power-check.yaml", self.dir / "cards" / "power-check.yaml")
        self.assertEqual([p for p in dora.check(self.dir)[0] if p.code != "card-depends"], [])
        drafts, _ = dora.merge(self.dir)
        for part in ("objects", "links", "actions", "functions"):
            self.assertEqual(drafts["ontology"][part], onto_ex[part], part)
        for part in ("principles", "decisions", "decision_order"):
            self.assertEqual(drafts["jobs"][part], jobs_ex[part], part)
        node = drafts["jobs"]["decisions"][0]               # a decision only references the ontology
        self.assertIn("机柜.散热能力", node["where"]["reads"])
        self.assertEqual(node["what"]["options"], ["利旧机柜", "加小机柜", "加装热交换器"])
        self.assertEqual(node["why"]["principle"], "reuse-first")
        self.assertEqual(node["who"], "客户")
        actions = {a["id"]: a for a in drafts["ontology"]["actions"]}
        self.assertEqual(actions["加装热交换器"]["edits"], ["机柜.散热能力"])
        self.assertEqual(actions["利旧机柜"]["criteria"], ["F1", "F2", "F3"])   # checks that must pass first

    def test_old_format_ontology_is_migrated(self):
        import yaml
        from kowiki import dora
        (self.dir / "ontology.yaml").write_text(yaml.safe_dump({
            "version": 3,
            "classes": {"机柜": {"properties": {"剩余U数": {}, "散热能力": {}}}},
            "rules": [{"id": "R1", "statement": "新增设备热耗之和 <= 原机柜散热能力"}, {"id": "R9", "statement": "已经不用的规则"}],
            "decisions": [{"id": "cabinet-reuse", "decision": "原站机柜能否利旧"}],
        }, allow_unicode=True), encoding="utf-8")
        self.assertIn("ontology-old-format", {p.code for p in dora.check(self.dir)[0]})
        drafts, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertEqual(list(drafts["ontology"]["objects"]), ["机柜"])
        self.assertNotIn("classes", drafts["ontology"])
        self.assertEqual(drafts["ontology"]["version"], 4)
        self.assertIn("还是旧格式", report)
        self.assertIn("## 新决策（0）", report)            # the decision moved to the job layer, it is not new
        self.assertIn("## 已批准版本里有、草稿里没有了（1）\n\n- 已经不用的规则", report)

    def test_preferences_stay_with_the_decision(self):
        from kowiki import dora
        text = self.EXAMPLE.read_text(encoding="utf-8").replace(
            "relations:\n", "relations:\n  - {statement: 能加小机柜就不换柜, kind: preference, level: company, basis: expert, verdict: added}\n", 1)
        self.card("cabinet-reuse", text)
        drafts, _ = dora.merge(self.dir)
        self.assertNotIn("能加小机柜就不换柜", [f["statement"] for f in drafts["ontology"]["functions"]])
        self.assertEqual(drafts["jobs"]["decisions"][0]["how"]["prefer"], ["能加小机柜就不换柜"])

    def test_missing_principles_and_links_are_gaps(self):
        from kowiki import dora
        (self.dir / "ontology.yaml").write_text("version: 1\nobjects:\n  设备: {properties: {高度: {}}}\n  机柜: {}\nlinks: []\n", encoding="utf-8")
        (self.dir / "jobs.yaml").write_text("version: 1\nprinciples: {}\n", encoding="utf-8")
        problems = dora.check(self.dir)[0]
        self.assertIn("job-gap", {p.code for p in problems})
        self.assertTrue(any("链接类型“装在”（设备 → 机柜" in p.message for p in problems if p.code == "ontology-gap"))
        _, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertIn("总原则“reuse-first”", report)
        self.assertIn("链接类型“装在”", report)

    def test_records_list_what_is_assumed_and_what_rests_on_it(self):
        from kowiki import dora
        shutil.copy(PKG / "dora" / "example-power-check.yaml", self.dir / "cards" / "power-check.yaml")
        (self.dir / "records").mkdir()
        shutil.copy(PKG / "dora" / "example-records.yaml", self.dir / "records" / "P-01.yaml")
        problems = dora.check(self.dir)[0]
        codes = [p.code for p in problems if p.code.startswith("record")]
        self.assertEqual(sorted(codes), ["record-assumed", "record-rests-on"])
        rests = next(p.message for p in problems if p.code == "record-rests-on")
        self.assertIn("s01-power 以假定的 s01-cabinet 为前提", rests)
        text = (PKG / "dora" / "example-records.yaml").read_text(encoding="utf-8")
        text = text.replace("chose: 加整流模块", "chose: 换柜").replace("    settled_by: 方案\n", "").replace("premises: [s01-cabinet]", "premises: [s01-battery]")
        (self.dir / "records" / "P-01.yaml").write_text(text, encoding="utf-8")
        found = {p.code: p.level for p in dora.check(self.dir)[0]}
        self.assertEqual(found["record-choice"], "warning")     # 换柜 is not an option of power-check
        self.assertEqual(found["record-field"], "error")        # settled without settled_by
        self.assertEqual(found["record-premise"], "warning")    # s01-battery does not exist

    def test_legacy_knowledge_file_is_folded_into_the_ontology(self):
        from kowiki import dora
        (self.dir / "knowledge.yaml").write_text("version: 1\nclasses:\n  机柜: {properties: {剩余U数: {unit: U}}}\n", encoding="utf-8")
        problems, _ = dora.check(self.dir)
        self.assertIn("ontology-legacy", {p.code for p in problems})
        self.assertTrue(any("机柜.散热能力" in p.message for p in problems if p.code == "ontology-gap"))
        drafts, lines = dora.merge(self.dir)
        self.assertEqual(list(drafts["ontology"]["objects"]), ["机柜"])
        self.assertIn("可以删掉 knowledge.yaml", "\n".join(lines))

    def test_order_is_derived_from_what_actions_edit(self):
        from kowiki import dora
        self.card("heat-check", """id: heat-check
decision: 机柜散热够不够
status: confirmed
done_when: 给出够或不够
confirmed_by: [E4]
confirmed_on: 2026-12-03
objects:
  - {name: 机柜, class: 机柜, keys: [{name: 散热能力, unit: W}], basis: doc, ref: 产品文档, verdict: ok}
relations: []
actions:
  - {when: 总是, do: 输出结论, reads: [机柜], writes: [散热结论], basis: doc, ref: 产品文档, verdict: ok}
""")
        drafts, lines = dora.merge(self.dir)
        self.assertEqual(drafts["jobs"]["decision_order"], ["cabinet-reuse", "heat-check"])   # no depends_on says so
        self.assertIn("- cabinet-reuse → heat-check：机柜.散热能力", lines)
        text = self.EXAMPLE.read_text(encoding="utf-8").replace("edits: [原机柜.散热能力]", "edits: [柜子.散热能力]")
        self.card("cabinet-reuse", text)
        self.assertTrue(any(p.code == "card-property-ref" for p in dora.check(self.dir)[0]))

    def test_added_things_reach_the_decisions_that_must_count_them(self):
        """The cabinet decision adds a heat exchanger; the power decision reads 设备.功耗 and must come after."""
        import yaml
        from kowiki import dora
        shutil.copy(PKG / "dora" / "example-ontology.yaml", self.dir / "ontology.yaml")
        shutil.copy(PKG / "dora" / "example-power-check.yaml", self.dir / "cards" / "power-check.yaml")
        drafts, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertEqual(drafts["jobs"]["decision_order"], ["cabinet-reuse", "power-check"])   # neither card names the other
        self.assertIn("- cabinet-reuse → power-check：新增的热交换器要算进 设备.功耗", lines)
        self.assertIn("动作一共 6 个，6 个写清了", report)
        actions = drafts["ontology"]["actions"]
        self.assertEqual(actions[0]["only_outputs"], True)
        self.assertEqual(actions[2]["creates"], ["热交换器"])

        # without is_a the tool cannot know a heat exchanger is a device: the loophole stays hidden
        onto = yaml.safe_load((self.dir / "ontology.yaml").read_text(encoding="utf-8"))
        del onto["objects"]["热交换器"]["is_a"]
        (self.dir / "ontology.yaml").write_text(yaml.safe_dump(onto, allow_unicode=True), encoding="utf-8")
        self.assertFalse(any("power-check：" in line for line in dora.merge(self.dir)[1]))
        onto["objects"]["热交换器"]["is_a"] = "用电设备"
        (self.dir / "ontology.yaml").write_text(yaml.safe_dump(onto, allow_unicode=True), encoding="utf-8")
        self.assertIn("ontology-is-a", {p.code for p in dora.check(self.dir)[0]})

    def test_actions_that_only_have_text_are_listed(self):
        from kowiki import dora
        text = self.EXAMPLE.read_text(encoding="utf-8")
        self.card("cabinet-reuse", text.replace("    only_outputs: true\n", "").replace("adds: [热交换器]", "adds: [热交换器]\n    only_outputs: true"))
        self.assertIn("card-action-effect", {p.code for p in dora.check(self.dir)[0]})
        _, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertIn("动作一共 3 个，2 个写清了", report)
        self.assertIn("- cabinet-reuse：利旧，输出空开分配表", lines)

    def test_results_nobody_writes_and_actions_that_reach_back(self):
        from kowiki import dora
        self.card("product-config", """id: product-config
decision: 新增哪些设备
status: confirmed
done_when: 给出新增设备清单
confirmed_by: [E3]
confirmed_on: 2026-12-02
objects:
  - {name: 新增设备, class: 设备, keys: [{name: 功耗, unit: W}], basis: doc, ref: HLD, verdict: ok}
relations: []
actions:
  - {when: 总是, do: 输出清单, reads: [新增设备], writes: [设备清单], only_outputs: true, basis: doc, ref: HLD, verdict: ok}
""")
        (self.dir / "ontology.yaml").write_text(
            "version: 1\nobjects:\n  设备: {properties: {功耗: {}, 高度: {}, 热耗: {}, 最大电流: {}}}\n"
            "  热交换器: {is_a: 设备}\n  机柜: {properties: {剩余U数: {}, 散热能力: {}, 空开路数与规格: {}}}\n"
            "  蓄电池: {properties: {容量: {}, 已用年限: {}}}\n", encoding="utf-8")
        drafts, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        # the cabinet card takes 新增设备清单, the upstream card writes 设备清单
        self.assertIn("- cabinet-reuse 要用 product-config 的“新增设备清单”，但 product-config 没有哪个动作的 writes 写出它", lines)
        # the cabinet card depends on product-config, yet it adds a device that product-config's list should hold
        # the order written on the cards stands; the reach back is listed for a person
        self.assertEqual(drafts["jobs"]["decision_order"], ["product-config", "cabinet-reuse"])
        self.assertNotIn("循环依赖", report)
        self.assertIn("- cabinet-reuse 动了 product-config 读过的：新增的热交换器要算进 设备.功耗", lines)

    def test_ontology_gaps_unused_types_and_order(self):
        from kowiki import dora
        shutil.copy(PKG / "dora" / "example-ontology.yaml", self.dir / "ontology.yaml")
        problems, _ = dora.check(self.dir)
        self.assertNotIn("ontology-gap", {p.code for p in problems})
        self.card("product-config", """id: product-config
decision: 新增哪些设备
status: confirmed
done_when: 给出新增设备清单
confirmed_by: [E3]
confirmed_on: 2026-12-02
objects:
  - {name: 目标配置, class: 小区规划, keys: [{name: 小区数}], basis: doc, ref: HLD, verdict: ok}
  - {name: 新增设备, class: 设备, keys: [{name: 重量, unit: kg}], basis: expert, verdict: added}
relations:
  - statement: 新增设备热耗 <= 1000
    objects: [新增设备]
    properties: [新增设备.热耗]
    kind: hard
    level: project
    basis: expert
    verdict: added
actions:
  - {when: 总是, do: 输出新增设备清单, reads: [目标配置], writes: [新增设备清单], equipment: [合路器], basis: doc, ref: HLD, verdict: ok}
""")
        gaps = {p.message for p in dora.check(self.dir)[0] if p.code == "ontology-gap"}
        self.assertTrue(any("对象类型“小区规划”" in g for g in gaps))
        self.assertTrue(any("属性“设备.重量”" in g for g in gaps))
        self.assertTrue(any("对象类型“合路器”" in g for g in gaps))
        drafts, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertEqual(drafts["jobs"]["decision_order"], ["product-config", "cabinet-reuse"])
        self.assertIn("- 电源", report)                       # no decision looks at it
        objects = drafts["jobs"]["decisions"][0]["where"]["objects"]
        self.assertEqual(next(o["class"] for o in objects if o["name"] == "新增设备"), "设备")
        self.assertIn("设备.热耗：卡片", report)                 # two cards, same property, same conditions
        self.assertIn("新增设备热耗 <= 1000（product-config）", report)   # project-level check flagged

    def test_first_definitions_are_proposed_from_cards(self):
        from kowiki import dora
        _, lines = dora.merge(self.dir)
        report = "\n".join(lines)
        self.assertIn("第一批定义", report)
        self.assertIn("对象类型“机柜”", report)
        self.assertIn("对象类型“热交换器”", report)
        self.assertIn("属性“机柜.散热能力”，单位 W", report)
        self.assertIn("属性“设备.最大电流”", report)   # only named in a relation
        self.assertIn("链接类型“装在”（设备 → 机柜", report)

    def test_dora_does_not_need_a_knowledge_base(self):
        env = {k: v for k, v in os.environ.items() if k != "KOWIKI_HOME"}
        result = subprocess.run([sys.executable, "-m", "kowiki", "dora", "check", "--dir", str(self.dir)],
                                cwd=REPO, capture_output=True, text=True, env={**env, "HOME": str(self.tmp)})
        self.assertEqual(result.returncode, 0, result.stderr)


if __name__ == "__main__":
    unittest.main()
