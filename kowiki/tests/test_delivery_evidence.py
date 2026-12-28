"""Optional input diagnostics and lossless evidence in ordinary, standalone delivery."""

from copy import deepcopy
from unittest import TestCase

from kowiki.agent.runtime import Run
from kowiki.tests.test_delivery_budget import example, DRAFT, FINISH, RECORD
from kowiki.tests.test_instance_attributes import engine


def make(raw):
    spec = example()
    return Run(spec, [("sheet.csv", raw.encode())], "校对", pin=spec["digest"], render_check=False)


def query(r, key, sql):
    return r.accept({"tool": "record", "items": [{"id": key, "sql": sql}]})


def late(r):
    for request in [
        {"tool": "explore", "action": "open", "ref": "in1@1"},
        {"tool": "record", "items": RECORD["items"]}, DRAFT,
        {"tool": "explore", "action": "open", "ref": "in2@1"},
    ]:
        event = r.accept(request)
        if not event["ok"]:
            raise AssertionError(event)


FILES = [("input/01.csv", b"x,y\nsummary,3\n"), ("input/02.csv", "设备编号,数量\nA,2\nB,1\n".encode())]
INDEX = {"tool": "instances", "plan": {"object": "asset", "table": "T2", "key": "A",
                                       "unmapped": "仅有编号和数量"}}
REFRESH = {"tool": "edit", "refresh": True}


class InputLocation(TestCase):
    def test_physical_anomalies_are_advisory_and_never_move_a_value(self):
        r = make("one,one,last\nx,0\ny,1,\nz,2,3,extra\n")
        info = r.context()["job"]["inputs"]["tables"]["T1"]
        self.assertEqual(info["structure"]["duplicateHeaders"], [["A", "B"]])
        self.assertEqual(info["structure"]["shortRows"]["examples"], [2])
        self.assertEqual(info["structure"]["wideRows"]["examples"], [4])
        read = r.accept({"tool": "record", "items": [
            {"id": "n", "cell": "T1!B2"}, {"id": "absent", "cell": "T1!C2"},
            {"id": "blank", "cell": "T1!C3"}]})
        self.assertTrue(read["ok"])
        value, absent, blank = read["result"]
        self.assertEqual(value["value"], "0")
        self.assertEqual(value["sourceHeader"], "one")
        self.assertEqual(absent["cellState"], "absent")
        self.assertEqual(blank["cellState"], "blank")
        self.assertTrue(absent["pending"] and blank["pending"])
        self.assertTrue(r.accept(DRAFT)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])

    def test_normal_inputs_need_no_new_declarations(self):
        r = make("a,b\n1,2\n3,4\n")
        self.assertNotIn("structure", r.context()["job"]["inputs"]["tables"]["T1"])
        spec = example()
        text = Run(spec, [("notes.txt", b"general note")], "校对", pin=spec["digest"])
        self.assertNotIn("instanceRequirement", text.job)
        self.assertEqual(text.job["inputs"]["tables"], {})

    def test_late_first_index_requires_new_readback_and_cannot_be_swapped(self):
        r = engine(FILES)
        late(r)
        old = deepcopy(r.project)
        self.assertTrue(r.instance_required)
        self.assertTrue(r.accept(INDEX)["ok"])
        self.assertEqual(r.project, old)
        self.assertFalse(r.accept(INDEX)["ok"])
        self.assertFalse(r.accept(FINISH)["ok"])
        self.assertIn("refresh", r.context()["requiredBeforeFinish"])
        self.assertTrue(r.accept(REFRESH)["ok"])
        self.assertIn("instanceData", r.project["deliveryPlan"])
        self.assertEqual(r.project["pages"], old["pages"])
        self.assertTrue(r.accept(FINISH)["ok"])
        self.assertEqual(r.finish()["project"]["deliveryPlan"]["inputSelection"], ["in1@1", "in2@1"])

    def test_new_evidence_after_early_draft_is_no_longer_stranded(self):
        r = engine(FILES)
        late(r)
        self.assertTrue(r.accept({"tool": "record", "items": [{"id": "new", "cell": "T2!B3"}]})["ok"])
        self.assertFalse(r.accept(REFRESH)["ok"])
        self.assertTrue(r.accept(INDEX)["ok"])
        self.assertTrue(r.accept(REFRESH)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])
        self.assertIn("new", r.finish()["project"]["records"])

    def test_optional_first_index_is_allowed_even_without_a_suggested_identity(self):
        spec = example()
        r = Run(spec, [FILES[0], ("input/02.csv", b"code,status\nx,open\ny,closed")], "test", pin=spec["digest"])
        late(r)
        self.assertFalse(r.instance_required)
        index = {"tool": "instances", "plan": {"object": "ticket", "table": "T2", "key": "A"}}
        self.assertTrue(r.accept(index)["ok"])
        self.assertFalse(r.accept(index)["ok"])
        self.assertFalse(r.accept(FINISH)["ok"])
        self.assertTrue(r.accept(REFRESH)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])

    def test_opening_a_table_for_reference_alone_does_not_force_an_index(self):
        r = engine(FILES)
        late(r)
        self.assertTrue(r.accept(FINISH)["ok"])
        self.assertNotIn("instanceData", r.finish())

    def test_turn_limit_never_attaches_unpreviewed_index_to_old_draft(self):
        r = engine(FILES, max_turns=5)
        late(r)
        self.assertTrue(r.accept(INDEX)["ok"])
        result = r.finish()
        self.assertTrue(result["run"]["incomplete"])
        self.assertNotIn("instanceData", result)
        self.assertNotIn("instanceData", result["project"]["deliveryPlan"])



class QueryEvidence(TestCase):
    def test_only_sql_replays_queries_and_keeps_the_table_set_at_registration(self):
        spec = example()
        wide = ("h," * 2100 + "z\n10,20").encode()
        r = Run(spec, [FILES[0], ("input/02.csv", wide)], "test", pin=spec["digest"])
        self.assertTrue(r.accept({"tool": "explore", "action": "open", "ref": "in1@1"})["ok"])
        self.assertTrue(query(r, "old", "SELECT A,B FROM T1")["ok"])
        self.assertTrue(r.accept(RECORD)["ok"])
        self.assertEqual(r.accept({"tool": "inspect", "record": "n", "offset": 0})["result"]["n"]["value"], "3")
        self.assertTrue(r.accept({"tool": "explore", "action": "open", "ref": "in2@1"})["ok"])
        later = r.accept({"tool": "inspect", "record": "old", "offset": 0})
        self.assertEqual(later["result"]["old"]["window"]["rows"], [["summary", "3"]])
        self.assertTrue(query(r, "new", "SELECT A,B FROM T1")["ok"])
        self.assertIn("cell", query(r, "wide", "SELECT A FROM T2")["result"]["error"])
        self.assertTrue(r.accept({"tool": "record", "items": [{"id": "val", "cell": "T2!B2"}]})["ok"])

    def test_long_scalar_is_exact_and_preview_size_does_not_change_its_meaning(self):
        value = "x" * 243 + "!"
        r = make("a\n" + value)
        read = query(r, "q", "SELECT A FROM T1")
        self.assertTrue(read["ok"])
        self.assertEqual(read["result"][0]["value"], value)
        self.assertEqual(r.ledger.facts["q"]["value"], value)
        self.assertEqual(r.ledger.facts["q"]["queryBasis"], "columnsRead")
        self.assertTrue(r.ledger.facts["q"]["verified"])
        self.assertTrue(query(r, "n", "SELECT length(A) FROM T1")["ok"])
        self.assertEqual(r.ledger.facts["n"]["value"], 244)

    def test_literal_star_column_is_not_a_columnless_read(self):
        r = make("*,n\n9,7")
        self.assertTrue(query(r, "star", 'SELECT "*" FROM T1')["ok"])
        self.assertTrue(query(r, "constant", "SELECT 1 FROM T1")["ok"])
        star, constant = r.ledger.facts["star"], r.ledger.facts["constant"]
        self.assertEqual((star["queryBasis"], star["value"]), ("columnsRead", "9"))
        self.assertEqual(constant["queryBasis"], "rowSet")
        self.assertEqual(r.ledger.inputs.read_columns("T1", star["evidence"][0]["columns"]), ["A"])
        self.assertEqual(r.ledger.inputs.read_columns("T1", constant["evidence"][0]["columns"]), [])

    def test_table_access_alone_does_not_attest_a_field_or_block_valid_row_counts(self):
        r = make("h\nabc")
        self.assertTrue(query(r, "constant", "SELECT 1 FROM T1")["ok"])
        fact = r.ledger.facts["constant"]
        self.assertFalse(fact["verified"])
        self.assertEqual(fact["queryBasis"], "rowSet")
        self.assertTrue(query(r, "n", "SELECT count(*) FROM T1")["ok"])
        self.assertEqual(r.ledger.facts["n"]["value"], 1)
        self.assertFalse(r.ledger.facts["n"]["pending"])
        self.assertTrue(r.accept(DRAFT)["ok"])
        self.assertTrue(r.accept(FINISH)["ok"])

    def test_large_accepted_batch_is_recoverable_by_record_and_page(self):
        rows = [[f"{i}-{c}" + "x" * 94 for c in range(14)] for i in range(38)]
        r = make(",".join("h" + str(c) for c in range(14)) + "\n" + "\n".join(",".join(row) for row in rows))
        sql = "SELECT A,B,C,D,E,F,G,H,I,J,K,L,M,N FROM T1 ORDER BY _row"
        event = r.accept({"tool": "record", "items": [{"id": k, "sql": sql} for k in ["a", "b"]]})
        self.assertTrue(event["ok"])
        self.assertEqual(event["result"]["registered"], ["a", "b"])
        self.assertIn("a", r.context()["records"])
        peek = r.accept({"tool": "inspect", "record": "a"})["result"]["a"]
        self.assertTrue(peek["sample"]["partial"])
        action = peek["readRows"]
        seen = [[] for row in rows]
        while action:
            page = r.accept(action)["result"]["a"]["window"]
            for pos, row in enumerate(page["rows"], page["offset"]):
                seen[pos].extend(row)
            action = page.get("next")
        self.assertEqual(seen, rows)
        self.assertEqual(list(r.ledger.facts), ["a", "b"])
        r.ledger.facts["a"]["logic"] = "SELECT 2 FROM T1"
        self.assertFalse(r.accept({"tool": "inspect", "record": "a", "offset": 0})["ok"])

    def test_row_limit_and_preview_limit_are_different(self):
        r = make("a,b\n" + "\n".join(f"v{i},{'y' * 2000}" for i in range(45)))
        out = query(r, "rows", "SELECT A,B FROM T1 ORDER BY _row")
        self.assertTrue(out["ok"])
        self.assertFalse(out["result"][0]["complete"])
        self.assertTrue(out["result"][0]["previewOnly"])
        self.assertFalse(r.ledger.facts["rows"]["verified"])
        page = r.accept({"tool": "inspect", "record": "rows", "offset": 35})["result"]["rows"]["window"]
        self.assertEqual(len(page["rows"][0][1]), 2000)
        self.assertNotIn("next", page)
        self.assertFalse(page["complete"])
        for key in (-1, 40, True, "2"):
            self.assertFalse(r.accept({"tool": "inspect", "record": "rows", "offset": key})["ok"])


    def test_large_cell_can_be_inspected_in_full_without_clipping_other_fields(self):
        text = "长" * 30000 + "。"
        r = make("a,b\nitem," + text)
        read = query(r, "q", "SELECT A,B FROM T1")
        self.assertTrue(read["ok"], read)
        page = r.accept(read["result"][0]["next"])["result"]["q"]["window"]
        self.assertEqual(page["longCells"], [[0, 1]])
        position = {"tool": "inspect", "record": "q", "offset": 0, "column": 1, "start": 0}
        pieces = []
        while position:
            part = r.accept(position)["result"]["q"]["window"]
            pieces.append(part["text"])
            position = part.get("next")
        self.assertEqual("".join(pieces), text)
        self.assertEqual(r.ledger.facts["q"]["value"], "1 行")

    def test_spreadsheet_mode_accepts_its_own_returned_paging_steps(self):
        spec = example()
        r = Run(spec, [("sheet.csv", b"a,b\nr,1")], "test", pin=spec["digest"], tabular=True)
        self.assertTrue(query(r, "q", "SELECT A,B FROM T1")["ok"])
        event = r.accept({"tool": "inspect", "record": "q", "offset": 0, "column": 1})
        self.assertTrue(event["ok"], event)
        self.assertEqual(event["result"]["q"]["window"]["rows"], [["1"]])

    def test_indexed_values_never_present_a_prefix_as_the_original(self):
        value = "x" * 270 + "!"
        r = make("a\n" + value)
        self.assertTrue(query(r, "q", "SELECT A FROM T1")["ok"])
        for _ in range(10):
            r.accept({"tool": "inspect", "focus": []})
        brief = r.context()["records"]["q"]
        self.assertNotIn("value", brief)
        self.assertTrue(brief["inspect"])
        self.assertEqual(brief["queryBasis"], "columnsRead")
        self.assertEqual(r.accept({"tool": "inspect", "record": "q"})["result"]["q"]["value"], value)
        self.assertTrue(r.ledger.answer_sources(["q"])[0]["valueTruncated"])
        for n in range(4):
            self.assertTrue(r.accept({"tool": "record", "items": [
                {"id": f"r{n}_{i}", "cell": "T1!A1"} for i in range(64)]})["ok"])
        self.assertEqual(r.context()["records"]["q"]["queryBasis"], "columnsRead")

    def test_batch_size_is_limited_by_the_preview_not_duplicate_copies_of_full_values(self):
        for size, count, width in [(1000, 64, 1), (5200, 4, 8), (61000, 1, 1)]:
            with self.subTest(size=size, count=count, width=width):
                text = "v" * size + "!"
                r = make("a\n" + text)
                statement = "SELECT " + ",".join(["A"] * width) + " FROM T1"
                read = r.accept({"tool": "record", "items": [
                    {"id": f"r{i}", "sql": statement} for i in range(count)]})
                self.assertTrue(read["ok"], str(read)[:300])
                self.assertEqual(len(r.ledger.facts), count)
                if width == 1:
                    self.assertEqual(r.ledger.facts["r0"]["value"], text)
                    self.assertEqual(r.accept({"tool": "inspect", "record": "r0"})["result"]["r0"]["value"], text)
