import contextlib
import io
import json
import shutil
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path

from examples import power_cable
from kowiki import dora, registry
from kowiki.cli import main
from kowiki.decisions import Book, append
from kowiki.runtime import Host


class DecisionTests(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        self.registry = power_cable.prepare(self.dir)
        self.draft = registry.read_yaml((power_cable.EXAMPLE / "draft.yaml").read_text(encoding="utf-8"))
        self.approved = {**self.draft, "id": "a", "status": "confirmed", "reviewed_by": "R"}
        self.host = Host(authorize=lambda actor, op, pid, row: actor == "R",
                         verify=lambda pid, row: True,
                         functions={"solution.cable-reuse-quantity@1.0.0": power_cable.check_quantity},
                         actions={"solution.estimate@1.0.0": lambda project, row: row["result"]})

    def save(self, rows, project="P"):
        path = self.dir / "records" / f"{project}.yaml"
        path.parent.mkdir(exist_ok=True)
        path.write_text(registry.dump({"project": project, "records": rows}), encoding="utf-8")
        return Book(self.dir, self.registry)

    def issues(self, rows):
        return {p.code for p in self.save(rows).problems if p.level == "error"}

    def cli(self, *args, status=0):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["decision", *args, "--dir", str(self.dir), "--registry", str(self.registry)])
        self.assertEqual(code, status, err.getvalue())
        return json.loads(out.getvalue()) if out.getvalue() else None

    def test_full_demo(self):
        with tempfile.TemporaryDirectory() as target:
            result = power_cable.run(Path(target))
        self.assertEqual(result["before"]["new_quantity"], 3)
        self.assertEqual(result["after"]["new_quantity"], 2)
        self.assertEqual(result["action"]["estimate"], result["after"])

    def test_records_need_no_cards_or_jobs_at_runtime(self):
        shutil.rmtree(self.dir / "cards")
        shutil.rmtree(self.dir / "proposal")
        (self.dir / "ontology.yaml").unlink()
        self.save([self.approved])
        self.assertTrue(self.cli("check")["ok"])
        shown = self.cli("show", "--project", "P", "--id", "a")
        self.assertTrue(shown["effective"])
        self.assertEqual(shown["context"]["methods"]["solution.cable-reuse"]["version"], "1.0.0")
        self.assertIn("许可不明", shown["context"]["methods"]["solution.cable-reuse"]["body"])
        for output in ("solution.SolutionDeck", "电源线工程量估算"):
            value = self.cli("export", "--project", "P", "--lock", "baseline", "--scope", "scenario:T1",
                             "--output", output)
            self.assertEqual(value["records"][0]["record"], self.approved)
        for scope, output in (("scenario:T2", "solution.SolutionDeck"), ("scenario:T1", "方案待确认事项")):
            self.cli("export", "--project", "P", "--lock", "baseline", "--scope", scope,
                     "--output", output, status=2)

    def test_explicit_prohibition_and_unknown_permission_are_distinct(self):
        row = deepcopy(self.approved)
        row["evidence"][2]["value"] = None
        row["evidence"][3]["value"] = "禁止"
        row["result"].update(reuse_quantity=0, new_quantity=6)
        self.assertTrue(power_cable.check_quantity(row))
        row["evidence"][3]["value"] = None
        self.assertFalse(power_cable.check_quantity(row))

    def test_unknown_is_not_zero(self):
        self.assertEqual(power_cable.new_quantity({"required_quantity": 6, "reuse_quantity": 0}), 6)
        with self.assertRaises(ValueError):
            power_cable.new_quantity({"required_quantity": 6, "reuse_quantity": None})
        row = deepcopy(self.draft)
        row["evidence"][2]["value"] = None
        row.update(chose="request-review", result={"conclusion": "待核", "reuse_quantity": None})
        self.assertFalse(self.issues([row]))
        self.assertIsNone(self.cli("show", "--project", "P", "--id", row["id"])["record"]["result"]["reuse_quantity"])
        self.cli("export", "--project", "P", "--lock", "baseline", "--scope", "scenario:T1",
                 "--output", "solution.SolutionDeck", status=2)
        row["result"]["reuse_quantity"] = 0
        self.assertFalse(self.issues([row]))
        self.assertEqual(self.cli("show", "--project", "P", "--id", row["id"])["record"]["result"]["reuse_quantity"], 0)

    def test_malformed_or_inconsistent_rows_fail_strictly(self):
        for code, changes in (
            ("scope", {"scope": {}}), ("scope", {"scope": {"kind": "project", "id": "Q"}}),
            ("scope", {"site": "S"}), ("source", {"evidence": []}),
            ("source", {"evidence": [{"source": "s", "version": "v1"}]}),
            ("rationale", {"rationale": ""}), ("field", {"reviewed_by": None}),
            ("choice", {"chose": ""}), ("choice", {"chose": "invented"}),
            ("method", {"methods": ["solution.cable-reuse@8.0.0"]}),
            ("result", {"result": {"conclusion": "a", "new_quantity": True}}),
            ("result", {"result": {"conclusion": "a", "extra": 6}}),
            ("result", {"result": {}}), ("decision", {"decision": "solution.SolutionItem"}),
            ("lock", {"lock": "bad"}), ("premise", {"premises": ["unknown"]}),
            ("premise", {"premises": [{"project": "Q", "id": "a"}]}),
            ("status", {"status": "reported"}), ("review", {"review": {"verdict": "rejected"}}),
            ("revision", {"status": "revoked"}), ("project", {"project": "Q"}),
        ):
            with self.subTest(changes=changes):
                self.assertIn("record-" + code, self.issues([{**self.approved, **changes}]))
        for code, changes in (("unit", {"unit": "米"}), ("evidence", {"property": "wrong"}),
                              ("project", {"project": "Q"}), ("evidence", {"value": "6"})):
            row = deepcopy(self.approved)
            row["evidence"][0].update(changes)
            self.assertIn("record-" + code, self.issues([row]))
        self.assertFalse(self.cli("check", status=1)["ok"])

    def test_scope_identity_conflict_cycles_and_revision(self):
        a = self.approved
        b = {**a, "id": "b"}
        self.assertIn("record-id", self.issues([a, a]))
        book = self.save([a, b])
        self.assertIn("record-conflict", {p.code for p in book.problems})
        self.assertFalse(any(book.current(k) for k in book.rows))
        self.assertIn("record-cycle", self.issues([{**a, "premises": ["a"]}]))
        self.assertIn("record-cycle", self.issues([{**a, "supersedes": "b"}, {**b, "supersedes": "a"}]))
        self.assertIn("record-revision", self.issues([a, {**b, "supersedes": "a",
                                                        "scope": {"kind": "site", "id": "S2"}}]))
        old = self.save([a, {**self.draft, "supersedes": "a"}])
        self.assertTrue(old.current(("P", "a")))  # a pending correction has no effect
        new = self.save([a, {**self.draft, "supersedes": "a"}, {**b, "supersedes": self.draft["id"]}])
        self.assertFalse(new.current(("P", "a")))
        self.assertTrue(new.current(("P", "b")))

    def test_one_cycle_does_not_invalidate_independent_records(self):
        cycle = {**self.approved, "id": "cycle", "premises": ["cycle"], "scope": {"kind": "site", "id": "S"}}
        downstream = {**self.approved, "id": "b", "premises": ["cycle"], "scope": {"kind": "site", "id": "B"}}
        book = self.save([cycle, downstream, self.approved])
        self.assertTrue(book.current(("P", "a")))
        self.assertFalse(book.current(("P", "cycle")))
        self.assertFalse(book.current(("P", "b")))

    def test_revocation_and_transitive_impact_stay_local(self):
        a = self.approved
        b = {**a, "id": "b", "premises": ["a"], "scope": {"kind": "site", "id": "B"}}
        c = {**a, "id": "c", "premises": ["b"], "scope": {"kind": "site", "id": "C"}}
        d = {**a, "id": "d", "scope": {"kind": "site", "id": "D"}}
        self.save([a, b, c, d])
        self.save([a], project="Q")
        self.assertFalse(self.issues([a, b, c, d]))
        rev = {**a, "id": "rev", "supersedes": "a", "status": "revoked", "rationale": "发现重复来源"}
        del rev["result"], rev["chose"]
        append(self.dir, self.registry, "P", rev, actor="R", host=self.host)
        book = Book(self.dir, self.registry)
        self.assertEqual(book.stale, {("P", "b"), ("P", "c")})
        self.assertTrue(book.current(("Q", "a")))
        self.assertTrue(book.current(("P", "d")))
        self.assertFalse(book.current(("P", "a")))
        self.assertFalse(book.current(("P", "c")))
        impacted = self.cli("impact", "--project", "P", "--id", "a")["affected"]
        self.assertEqual([r["record"]["id"] for r in impacted], ["a", "b", "c"])
        with self.assertRaises(ValueError):
            self.host.dispatch(self.dir, self.registry, "P", "c", "R")

    def test_unknown_other_project_and_pending_premises_block(self):
        self.save([self.approved], project="Q")
        against = {**self.approved, "id": "b", "premises": ["a"]}
        self.assertIn("record-premise", self.issues([against]))
        self.assertIn("record-rests-on", self.issues([against, {**self.draft, "id": "a"}]))
        self.assertIn("record-stale", self.issues(
            [against, {**self.approved, "chose": "bad", "scope": {"kind": "site", "id": "B"}}]))

    def test_authorized_actions_require_live_evidence_and_registered_checks(self):
        self.save([self.approved])
        def dispatch():
            return self.host.dispatch(self.dir, self.registry, "P", "a", "R")
        self.assertEqual(dispatch(), self.approved["result"])
        with self.assertRaisesRegex(ValueError, "未授权"):
            self.host.dispatch(self.dir, self.registry, "P", "a", "other")
        self.host.verify = lambda pid, record: False
        with self.assertRaisesRegex(ValueError, "未确认"):
            dispatch()
        self.host.verify = lambda pid, record: True
        for invalid in (None, 2, 5, True):
            row = deepcopy(self.approved)
            row["evidence"][2]["value"] = invalid
            self.save([row])
            with self.assertRaises(ValueError):
                dispatch()
        self.save([self.approved])
        self.host.actions.clear()
        with self.assertRaisesRegex(ValueError, "未登记"):
            dispatch()
        self.host.functions.clear()
        with self.assertRaisesRegex(ValueError, "未登记"):
            dispatch()

    def test_only_a_draft_can_be_appended_by_cli(self):
        draft = power_cable.EXAMPLE / "draft.yaml"
        self.cli("propose", str(draft), "--project", "P")
        self.cli("propose", str(draft), "--project", "P", status=2)
        with self.assertRaisesRegex(ValueError, "宿主授权"):
            append(self.dir, self.registry, "P", self.approved)
        with self.assertRaisesRegex(ValueError, "宿主授权"):
            append(self.dir, self.registry, "P", self.approved, actor="other", host=self.host)
        with self.assertRaisesRegex(ValueError, "未生效|有效"):
            self.host.dispatch(self.dir, self.registry, "P", self.draft["id"], "R")
        self.assertEqual(len(Book(self.dir, self.registry).rows), 1)


class LegacyRecordTests(unittest.TestCase):
    def setUp(self):
        root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, root)
        self.folder = root
        (root / "records").mkdir()
        (root / "cards").mkdir()
        for part in ("ontology", "jobs"):
            shutil.copy(power_cable.EXAMPLE.parent / f"example-{part}.yaml", root / f"{part}.yaml")
        self.a = {"id": "one", "site": "S", "decision": "cabinet-reuse", "status": "settled",
                  "chose": "利旧机柜", "source": "test", "settled_by": "actor"}

    def check(self, rows, project="P", strict=True):
        (self.folder / "records" / "p.yaml").write_text(registry.dump({"project": project, "records": rows}))
        return {p.code: p.level for p in dora.check(self.folder, strict=strict)[0] if p.code.startswith("record")}

    def test_strict_legacy_compatibility(self):
        self.assertFalse(self.check([self.a]))
        self.assertEqual(self.check([self.a], None)["record-project"], "error")
        for field, code in (("site", "scope"), ("source", "source"), ("chose", "choice")):
            row = {**self.a, field: ""}
            self.assertEqual(self.check([row], strict=False)["record-" + code], "warning")
            self.assertEqual(self.check([row])["record-" + code], "error")
        self.assertIn("record-conflict", self.check([self.a, {**self.a, "id": "two"}]))

    def test_card_alone_cannot_authorize_a_choice(self):
        for part in ("ontology", "jobs"):
            (self.folder / f"{part}.yaml").unlink()
        card = self.folder / "cards/cabinet-reuse.yaml"
        shutil.copy(power_cable.EXAMPLE.parent / "example-cabinet-reuse.yaml", card)
        self.assertEqual(self.check([self.a])["record-decision"], "error")
        self.assertFalse(self.check([self.a], strict=False))
        card.write_text(card.read_text().replace("status: confirmed", "status: interviewing"))
        self.assertEqual(self.check([self.a], strict=False)["record-decision"], "warning")
