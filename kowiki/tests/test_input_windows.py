"""Read-ahead in native inputs. All material and the author are synthetic."""

import unittest
from types import SimpleNamespace

from pptx import Presentation
from pptx.util import Inches

from kowiki import sources
from kowiki.adaptive import author
from kowiki.agent.authoring import trial
from kowiki.agent.evidence import Inputs
from kowiki.tests.test_native_inputs import binary, grid, page, question


def fixture(deck, extra=None, groups=None):
    docs = {"in@1": ("input", ".pptx", binary(deck)), **(extra or {})}

    def get(ref, runtime):
        role, ext, raw = docs[ref]
        assert runtime and role == "input"
        return {"format": ext}, sources._decode(raw, ext)

    return Inputs(
        SimpleNamespace(refs=docs.keys, metadata=lambda ref: {"role": docs[ref][0]}, get=get), groups
    )


def query(inputs, **args):
    return inputs.run([question("check", **args)])["check"]


class InputWindows(unittest.TestCase):
    def test_search_preserves_all_locations_and_prioritizes_narrative_over_repeated_keys(self):
        deck = Presentation()
        table = grid(page(deck), [["货号", "库位"]] + [["Q8", str(i)] for i in range(45)])
        for _ in range(3):
            page(deck, "Q8")
        page(deck, "Q8 请复核库存，暂缓发货")
        inputs = fixture(deck)
        request = {"ref": "in@1", "search": "Q8"}
        host = query(inputs, **request)
        self.assertFalse(host["complete"])
        self.assertEqual(len(host["rows"]), 40)
        self.assertEqual(host["next"], {**request, "offset": 40})
        self.assertEqual(host["rows"][0][2], "Q8 请复核库存，暂缓发货")
        self.assertTrue(host["rows"][0][1].startswith("slide:5/shape:"))
        tail = query(inputs, **host["next"])
        self.assertTrue(tail["complete"])
        self.assertNotIn("next", tail)
        self.assertNotEqual(host["digest"], tail["digest"])

        rows = []
        for n in range(7):
            raw = query(inputs, **request)
            shown = trial.compact_results({"q": raw}, 7)["q"]
            self.assertEqual(shown["source"], request)
            self.assertEqual(shown["truncated"], n < 6)
            for ref, location, quote, _ in shown["rows"]:
                self.assertIn(quote, inputs.read(ref, location)["text"])
            rows.extend(shown["rows"])
            if n < 6:
                request = shown["next"]
                self.assertEqual(request["offset"], len(rows))
                self.assertIn("next", shown["hint"])
            else:
                self.assertNotIn("next", shown)
                self.assertNotIn("hint", shown)
        self.assertEqual(rows, host["rows"] + tail["rows"])
        self.assertEqual(len({r[1] for r in rows}), 49)
        self.assertEqual(rows[-1][1], f"slide:1/table:{table.shape_id}/R46C1")

    def test_repeated_notes_cannot_hide_a_table_exception_and_deep_offsets_are_stable(self):
        deck = Presentation()
        slide = page(deck, None)
        for _ in range(44):
            slide.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text = "Q8 按常规处理"
        rows = [["备注"]] + [["Q8"]] * 130 + [["Q8 暂停出货"]] + [[f"Q8 区域 {i}"] for i in range(112)]
        table = grid(page(deck), rows)
        inputs = fixture(deck)
        first = inputs.search("Q8", limit=2)
        self.assertEqual([hit["quote"] for hit in first], ["Q8 按常规处理", "Q8 暂停出货"])
        self.assertEqual(first[1]["location"], f"slide:2/table:{table.shape_id}/R132C1")
        all_hits = [hit for n in range(0, 287, 17) for hit in inputs.search("Q8", limit=17, offset=n)]
        self.assertEqual(len(all_hits), 287)
        self.assertEqual(len({hit["location"] for hit in all_hits}), 287)
        self.assertEqual(inputs.search("Q8", limit=89, offset=143), all_hits[143:232])
        self.assertEqual(inputs.search("Q8", offset=2**31 - 1), [])

    def test_page_and_shape_continuations_have_distinct_units_and_keep_original_locations(self):
        deck = Presentation()
        long = "甲" * 1000 + "乙" * 1000 + "核对原件"
        slide = page(deck, long)
        for n in range(43):
            slide.shapes.add_textbox(0, 0, Inches(1), Inches(1)).text = f"说明 {n}"
        inputs = fixture(deck)
        self.assertFalse(inputs.tables)
        result = query(inputs, ref="in@1", location="slide:1")
        self.assertFalse(result["complete"])
        self.assertEqual(result["next"]["offset"], 40)
        self.assertEqual(query(inputs, **result["next"])["rows"][-1][2], "说明 42")
        shown = trial.compact_results({"q": result}, 3)["q"]
        self.assertEqual(shown["next"], {"ref": "in@1", "location": "slide:1", "offset": 3})
        self.assertEqual(query(inputs, **shown["next"])["rows"][0][2], "说明 2")
        _, loc, first, details = shown["rows"][0]
        self.assertEqual(details["next"], {"ref": "in@1", "location": loc, "offset": 1000})
        middle = query(inputs, **details["next"])
        self.assertEqual(middle["next"]["offset"], 2000)
        end = query(inputs, **middle["next"])
        self.assertTrue(end["complete"])
        self.assertEqual(end["evidence"], [{"ref": "in@1", "location": loc, "quote": "核对原件"}])
        self.assertEqual(first + middle["rows"][0][2] + end["rows"][0][2], long)

    def test_author_can_read_a_table_to_the_end_using_only_displayed_continuations(self):
        deck = Presentation()
        table = grid(page(deck, None), [["编号", "处理"], ["甲", "有" * 5000 + "暂缓"]])
        inputs = fixture(deck)
        original = inputs.read("in@1", f"slide:1/table:{table.shape_id}")["text"]
        facts = {"first": query(inputs, ref="in@1", location="slide:1")}

        def call(tag, prompt, data, *, check):
            if tag == "answer":
                first = data["initial"]["first"]
                self.assertTrue(first["truncated"])
                answer = {"readMore": [question("second", **first["rows"][0][3]["next"])]}
            elif tag == "answer-read-1":
                second = data["additionalEvidence"]["second"]
                self.assertEqual(second["next"]["offset"], 5000)
                answer = {"readMore": [question("third", **second["next"])]}
            else:
                last = data["additionalEvidence"]["third"]
                self.assertFalse(last["truncated"])
                answer = {"status": last["rows"][0][2][-2:]}
            check(answer)
            return answer

        session = SimpleNamespace(inputs=inputs, call=call, put=lambda path, value: None)
        answer, extra = author.collect(
            session,
            "answer",
            "请核对处理要求",
            {"initial": trial.compact_results(facts)},
            lambda reply, _: self.assertEqual(reply["status"], "暂缓"),
            facts,
        )
        self.assertEqual(answer, {"status": "暂缓"})
        self.assertEqual("".join(item["rows"][0][2] for item in [*facts.values(), *extra.values()]), original)

    def test_bounds_and_isolation_hold_for_all_windows_and_sql_output_is_unchanged(self):
        deck = Presentation()
        page(deck, "Q8")
        inputs = fixture(
            deck,
            {
                "out@1": ("history", ".txt", b"Q8 prior"),
                "doc@1": ("input", ".txt", b"Q8" * 2000 + b" last"),
                "tab@1": ("input", ".csv", b"code\nQ8\nQ9"),
            },
            {"in@1": {"case": "a"}, "doc@1": {"case": "b"}},
        )
        first = query(inputs, ref="doc@1", location="line:1")
        self.assertEqual(query(inputs, **first["next"])["rows"][0][2], " last")
        for req in [
            {"search": "Q8", "offset": 1},
            {"ref": "out@1", "search": "Q8", "offset": 1},
            {"ref": "out@1", "location": "line:1", "offset": 1},
            {"ref": "in@1", "location": "slide:1", "offset": 1},
            {"ref": "in@1", "location": "slide:1/shape:2", "offset": 2},
            *({"ref": "doc@1", "location": "line:1", "offset": n} for n in (-1, True, "1", 4005)),
        ]:
            with self.subTest(request=req):
                self.assertIn("error", query(inputs, **req))
        sql = "SELECT A FROM T1 ORDER BY _row"
        self.assertEqual(
            trial.compact_results({"q": query(inputs, sql=sql)}, 1)["q"],
            {"purpose": "核实原文", "sql": sql, "columns": ["A"], "rows": [["Q8"]], "truncated": True},
        )
