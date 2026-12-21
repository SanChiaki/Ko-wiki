"""A model can request preview of one authorized target; the host owns all operands and writes."""

import unittest
from unittest.mock import Mock

from kowiki.ontology import Catalog
from kowiki.runtime import Host
from kowiki.sources import fingerprint


class RequestTests(unittest.TestCase):
    binding = "inventory.total@1.2.0"
    actor = "analyst"
    request = {"capability": binding, "target": "batch-9"}

    def setUp(self):
        definition = {
            "version": "1.2.0",
            "objects": {
                "Batch": {"properties": {"items": {"type": "array"}, "sum": {"type": "integer"}}}
            },
            "functions": [
                {"id": "total", "kind": "calculation", "reads": ["Batch.items"], "returns": "Batch.sum"},
                {"id": "legacy", "kind": "calculation", "reads": ["Batch.items"], "returns": "Batch.sum"},
                {"id": "guard", "kind": "check"},
            ],
            "actions": [{"id": "accept", "criteria": ["guard"]}],
        }
        self.catalog = Catalog({"inventory": definition}, {})
        self.calculate = Mock(return_value=7)
        self.write = Mock()
        self.host = Host(
            authorize=self.write,
            verify=self.write,
            functions={
                self.binding: self.calculate,
                "inventory.guard@1.2.0": self.write,
                "inventory.legacy@1.1.0": self.write,
            },
            actions={"inventory.accept@1.2.0": self.write},
        )
        self.load = Mock(return_value=("r3", {"items": [1, 2, 4]}))
        self.current = Mock(return_value=True)
        self.record = Mock(return_value="event-1")
        self.tools = self.host.tools(
            self.catalog,
            allowed=lambda actor, binding, handle: actor == self.actor and handle == "batch-9",
            load=self.load,
            current=self.current,
            record=self.record,
        )

    def test_discovery_is_filtered_pinned_and_never_reads_operands(self):
        self.assertEqual(self.tools.describe("guest", "batch-9"), [])
        cards = self.tools.describe(self.actor, "batch-9")
        self.assertEqual([c["capability"] for c in cards], [self.binding])
        self.assertNotIn("items", cards[0])
        self.load.assert_not_called()
        self.catalog.modules["inventory"]["version"] = "1.3.0"
        cards[0]["reads"].clear()
        self.assertEqual(self.tools.describe(self.actor, "batch-9")[0]["reads"], ["Batch.items"])
        result = self.tools.request(self.actor, self.request)
        self.assertEqual(result["status"], "preview")
        self.assertEqual(result["value"], 7)
        self.assertEqual(result["receipt"], "event-1")
        self.calculate.assert_called_once_with({"items": [1, 2, 4]})
        self.record.assert_called_once_with(
            self.actor,
            {
                **self.request,
                "snapshot": "r3",
                "state": "preview",
                "params_sha256": fingerprint({"items": [1, 2, 4]}),
                "result_sha256": fingerprint(7),
            },
        )
        self.write.assert_not_called()

    def test_no_model_arguments_actions_checks_or_cross_scope_targets(self):
        for extra in (
            {"items": [3]},
            {"actor": self.actor},
            {"target": "batch-10"},
            {"capability": "inventory.guard@1.2.0"},
            {"capability": "inventory.accept@1.2.0"},
            {"capability": "inventory.legacy@1.2.0"},
            {"capability": "inventory.total@1.0.0"},
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                self.tools.request(self.actor, {**self.request, **extra})
        with self.assertRaises(ValueError):
            self.tools.request("guest", self.request)
        self.load.assert_not_called()
        self.write.assert_not_called()
        self.calculate.assert_not_called()

    def test_swapped_source_or_revoked_access_drops_result_and_archives_failure(self):
        self.current.side_effect = [True, False]
        with self.assertRaises(ValueError):
            self.tools.request(self.actor, self.request)
        self.assertEqual(self.record.call_args.args[1]["state"], "blocked")
        self.current.side_effect = None
        self.tools.allowed = Mock(side_effect=[True, False])
        with self.assertRaises(ValueError):
            self.tools.request(self.actor, self.request)
        self.assertNotIn("result_sha256", self.record.call_args.args[1])
        self.assertEqual(self.record.call_count, 2)

    def test_unarchived_result_and_malformed_return_are_not_delivered(self):
        self.record.return_value = ""
        with self.assertRaisesRegex(ValueError, "回执"):
            self.tools.request(self.actor, self.request)
        self.calculate.return_value = "7"
        with self.assertRaises(ValueError):
            self.tools.request(self.actor, self.request)
        self.assertEqual(self.record.call_args.args[1]["state"], "blocked")
        self.write.assert_not_called()

    def test_stale_input_rejected_before_tool_call(self):
        self.current.return_value = False
        with self.assertRaises(ValueError):
            self.tools.request(self.actor, self.request)
        self.calculate.assert_not_called()
