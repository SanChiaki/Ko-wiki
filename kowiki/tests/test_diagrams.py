"""Synthetic drawing adapters can share a native node without rebinding it by label."""

import unittest
from copy import deepcopy

from kowiki import sdk
from kowiki.workspace import deck


class DrawingTest(unittest.TestCase):
    def setUp(self):
        self.state = sdk.empty("routing", "转运演练")
        self.sheet = sdk.page("plan", "转运路线")
        self.state["pages"].append(self.sheet)
        self.state["fields"]["manifest"] = {"label": "清单", "value": "A, B"}
        self.state["records"]["routing"] = {
            "label": "核实路线",
            "kind": "calc",
            "value": "已核对",
            "parents": ["manifest"],
        }
        self.graph = {
            "nodes": [
                {"id": "base", "label": "库房", "x": 0, "y": 50, "w": 90, "h": 50},
                {"id": "a", "label": "站点", "x": 170, "y": 0, "w": 90, "h": 50},
                {"id": "b", "label": "站点", "x": 170, "y": 100, "w": 90, "h": 50},
            ],
            "edges": [["base", "a"], ["base", "b"]],
        }

    def draw(self, key="plan", frame=(60, 80, 260, 150)):
        return sdk.add_diagram(
            self.sheet, key, self.graph, frame=frame, deps=["routing"], fact_map=sdk.facts(self.state)
        )

    def test_shared_endpoints_preserve_identity_and_lineage_through_export(self):
        graph = deepcopy(self.graph)
        nodes, wires = self.draw()
        self.assertEqual(len(nodes), 3)
        self.assertEqual(len(wires), 2)
        self.assertEqual(nodes["base"]["x"], 60)
        nodes["base"]["x"] += 8
        self.assertEqual(graph, self.graph)
        view = sdk.resolve(self.state)
        for i, end in enumerate(("a", "b"), 1):
            tr = view["trace"][f"plan/plan-wire{i}"]
            self.assertEqual(tr["endpoints"], ["plan/plan-base", "plan/plan-" + end])
            self.assertEqual(tr["path"], ["manifest", "routing"])
        report = deck.inspect_pptx(deck.powerpoint(self.state), view)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["connectors"], 2)
        self.draw("other", (490, 80, 260, 150))
        self.assertEqual(len(self.sheet["items"]), 10)

    def test_invalid_drawing_leaves_valid_page_unchanged(self):
        self.draw()
        before = deepcopy(self.sheet)
        with self.assertRaisesRegex(ValueError, "重复"):
            self.draw()
        original = deepcopy(self.graph)
        for patch in (
            {"x": float("nan")},
            {"w": 91},
            {"id": "base"},
            {"label": "{{manifest}}"},
            {"id": "wire1"},
            {"url": "file:example"},
            {"deps": ["other"]},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                self.graph = deepcopy(original)
                self.graph["nodes"][-1].update(patch)
                self.draw("other")
        for edge in (["base", "no-such-node"], ["base", "base"], [], ["a", "b", "c"]):
            self.graph = deepcopy(original)
            self.graph["edges"][-1] = edge
            with self.subTest(edge=edge), self.assertRaises(ValueError):
                self.draw("other")
        self.assertEqual(before, self.sheet)

    def test_missing_or_conflicting_ancestor_prevents_drawing(self):
        self.state["fields"]["manifest"]["value"] = None
        with self.assertRaisesRegex(ValueError, "待核"):
            self.draw()
        self.state["fields"]["manifest"].update(value="A", conflict=True)
        with self.assertRaisesRegex(ValueError, "冲突"):
            self.draw()
        del self.state["fields"]["manifest"]
        with self.assertRaisesRegex(ValueError, "不存在"):
            self.draw()
        self.assertFalse(self.sheet["items"])
