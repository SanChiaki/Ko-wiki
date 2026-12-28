"""Real PDF decoding, deterministic and model-assisted study, author review and project use."""

import base64
import json
import unittest
from copy import deepcopy
from unittest.mock import patch
from io import BytesIO

from PIL import Image

from kowiki.agent import dsh
from kowiki.agent.authoring import knowledge, manual, vision
from kowiki.agent.runtime import Run
from kowiki.builder import service
from kowiki.registry import digest
from kowiki.source_pdf import decode
from kowiki.sources import fingerprint
from kowiki.tests import agent_fixture, test_catalog_workspace, test_knowledge, test_shared_catalog as rru
from kowiki.workspace.accounts import Forbidden


def pdf(*pages):
    """Small synthetic text-layer PDF, with no external PDF generator dependency."""
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Count %d /Kids [%s] >>" % (
            len(pages), " ".join(f"{5+2*i} 0 R" for i in range(len(pages)))),
        "<< /Type /Font /Subtype /Type0 /BaseFont /STSong-Light /Encoding /UniGB-UCS2-H /DescendantFonts [4 0 R] >>",
        "<< /Type /Font /Subtype /CIDFontType0 /BaseFont /STSong-Light /CIDSystemInfo "
        "<< /Registry (Adobe) /Ordering (GB1) /Supplement 4 >> >>",
    ]
    for body in pages:
        content = "BT /F 11 Tf 40 720 Td 20 TL " + " ".join(
            "<" + line.encode("utf-16-be").hex() + "> Tj T*" for line in body.splitlines()) + " ET"
        objects.extend(["<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Resources << /Font << /F 3 0 R >> >> "
                        f"/Contents {len(objects)+2} 0 R >>",
                        f"<< /Length {len(content)} >>\nstream\n{content}\nendstream"])
    data, offsets = "%PDF-1.4\n", []
    for i, obj in enumerate(objects, 1):
        offsets.append(len(data))
        data += f"{i} 0 obj\n{obj}\nendobj\n"
    size = len(objects) + 1
    return (data + f"xref\n0 {size}\n0000000000 65535 f \n" +
            "".join("%010d 00000 n \n" % x for x in offsets) +
            f"trailer\n<< /Size {size} /Root 1 0 R >>\nstartxref\n{len(data)}\n%%EOF\n").encode()


def mapping(items, field=rru.FIELD, basis="单台裸机"):
    return {"id": "products", "version": "1.0.0", "selected": [
        {"candidate": r["id"], "path": field, "basis": basis, "required": True} for r in items]}


def report(*pages):
    raw = pdf(*pages)
    return manual.collect(decode(raw), digest(raw), "R3")


HEADER = "厂商：DEMO 型号：RRU-DEMO-A 硬件版次："


class ManualTests(unittest.TestCase):
    def test_real_pdf_to_project(self):
        data = report(HEADER + "Rev1\n标称净重 18600 g",
                      HEADER + "Rev2\n表 1 机械与射频规格\n标称净重 23700 g")
        self.assertEqual([r["value"] for r in data["items"]], ["18600", "23700"])
        bundle = rru.bundle()
        directory = manual.approve(bundle, data, mapping(data["items"]))
        self.assertEqual(directory["keys"], rru.KEYS)
        run = Run(bundle, [rru.sheet()], "D02", pin=bundle["digest"], catalog=directory,
                  catalog_pin=fingerprint(directory))
        steps = rru.transcript()
        out = run.drive(lambda _: next(steps))
        self.assertEqual(out["project"]["records"]["total"]["value"], 71.1)
        proof = out["run"]["catalogReceipts"]["w"]
        self.assertIn("第 2 页", proof["location"])
        self.assertEqual((proof["rawUnit"], proof["rawValue"], proof["source"]), ("g", 23700, data["source"]))
        self.assertNotIn("标称净重 23700 g", json.dumps(out["project"], ensure_ascii=False))

    def test_table_multi_version_missing_and_conflict(self):
        data = report("厂商 型号 硬件版次 标称净重(g)\nDEMO A Rev1 18600\nDEMO A Rev2 23700",
                      "标称净重 30000 g", "厂商：DEMO 型号：A 硬件版次：Rev2\n标称净重 24500 g")
        self.assertEqual([i["value"] for i in data["items"]], ["18600", "23700", "24500"])
        self.assertEqual(data["issues"][0]["page"], 2)
        options = manual.options(data, rru.bundle()["graph"])
        self.assertEqual([r["conflict"] for r in options["items"]], [False, True, True])
        with self.assertRaisesRegex(ValueError, "同一实例"):
            manual.approve(rru.bundle(), data, mapping(data["items"]))
        chosen = manual.approve(rru.bundle(), data, mapping(data["items"][:2]))
        self.assertEqual(len(chosen["entries"]), 2)

    def test_columns_match_exactly_and_no_inheritance_across_pages(self):
        data = report("型号 A B\n硬件版本 Rev1 Rev2\n净重(kg) 18.6 23.7\n功率 100W 150W",
                      "重量 2 kg", "Model: Z\nWeight (kg): 12\nMass 14 kg")
        self.assertEqual([row["value"] for row in data["items"]][:4], ["18.6", "23.7", "100", "150"])
        self.assertEqual(data["items"][1]["keys"], {"型号": "B", "硬件版本": "Rev2"})
        self.assertEqual([row["value"] for row in data["items"]][4:], ["12", "14"])
        self.assertEqual(data["items"][-1]["keys"], {"Model": "Z"})

    def test_vision_is_distinct_and_uncertain_pages_are_blocked(self):
        observation = dict(where="page:1", state="read", observation="型号：A\n净重：24 kg", uncertain="")
        scanned = {"pages": [""]}
        self.assertFalse(manual.collect(scanned, "a"*64, "R3")["items"])
        self.assertFalse(manual.collect(scanned, "a"*64, "R3",
                                        observations=[dict(observation, uncertain="单位不明")])["items"])
        data = manual.collect(scanned, "a"*64, "R3", observations=[observation])
        picked = manual.approve(rru.bundle(), data, mapping(data["items"]))
        self.assertIn("图像判读", picked["entries"][0]["facts"][rru.FIELD]["location"])

    def test_named_variants_preserve_the_original_clause_and_reject_mixed_quotes(self):
        first = "For the DEMO-7, L1 is active and L2 is\ninactive."
        other = "For the DEMO-8, L1 is inactive."
        pair = first + "\n" + other
        inputs = {3: dict(where="第 2 页", quote=pair)}
        item = dict(keys={"型号": "DEMO-7"}, passage=3, quote=first.replace("\n", " "),
                    property="L2", value="is inactive", basis="", unit="")
        hints, skipped = manual.hints([
            item, dict(item, keys={"型号": "DEMO-8"}), dict(item, quote=other),
            dict(item, value="active"), dict(item, property="L1"),
            dict(item, quote=pair), dict(item, quote="L2 is inactive."),
            dict(item, property="接口"), dict(item, value="is unknown"),
            dict(item, keys={"型号": "DEMO-7", "版本": "L2"}),
        ], inputs)
        self.assertEqual((len(hints), skipped), (1, 9))
        self.assertEqual(hints[0]["quote"], first)
        data = manual.collect({"pages": ["cover", pair]}, "a"*64, "R4", suggestions=[
            *hints, dict(hints[0], page=1), dict(hints[0], kind="visual"), dict(hints[0], value="invented")])
        self.assertEqual(len(data["items"]), 1)
        row = data["items"][0]
        self.assertEqual((row["page"], row["keys"], row["value"]), (2, {"型号": "DEMO-7"}, "is inactive"))
        self.assertTrue(row["modelFromContext"])
        self.assertIn("3 条建议", data["issues"][-1]["reason"])

    def test_table_captions_and_line_wraps_are_only_locators(self):
        title = "Table 1-2 Outputs for DEMO-9"
        body = "Mode Signa\nl\nCount Details\nV3 6 Left/\nRight"
        original = title + "\n" + body
        quote = title + " Mode Signal Count Details V3 6 Left/Right"
        item = dict(keys={"型号":"DEMO-9"}, passage=1, quote=quote, property="Count",
                    value="6", basis="V3", unit="")
        def check(raw, *specs):
            return manual.hints(list(specs), {1: dict(where="第 1 页", quote=raw)})[0]
        rows = check(original, item, dict(item, value="3"), dict(item, value="Left/Right"),
                     dict(item, value="2"), dict(item, unit="W"), dict(item, basis="V2"))
        self.assertEqual([r["quote"] for r in rows], [original])
        self.assertEqual(check("Table 1-2 Outputs for DEMO-9.\n" + original,
                               dict(item, quote=title + ". " + quote))[0]["value"], "6")
        for raw in ("DEMO-9 & DEMO-8\n" + body, title + " and DEMO-8\n" + body,
                    title + "\nTable 2-1 Outputs for DEMO-8\n" + body,
                    original.replace("DEMO-9", "DEMO-90"), original.replace(" 6 ", " 6.5 ")):
            self.assertEqual(check(raw, dict(item, quote=raw)), [])
        self.assertFalse(check(original.replace("6", "60"), dict(item, quote=quote.split(" Left")[0])))

    def test_two_unique_lines_retain_intervening_rows_and_check_the_selected_number(self):
        title = "Table 1-2 Outputs for DEMO-9"
        row = "Mode B 6 kg optional"
        body = title + "\nMode Weight Notes\nPlatform R3\nMode A 4 kg standard\n" + row
        item = dict(keys={"型号":"DEMO-9"}, passage=1, line=5,
                    property="Weight", value="6", unit="kg", basis="Mode B")

        def resolve(text, *specs):
            return manual.hints(list(specs), {1: dict(where="第 1 页", quote=text)})[0]

        indexed = manual.table_index({2: dict(quote=body+"\nFigure 3-1 Next\nOther 9 kg"),
                                      3: dict(quote=body, kind="visual"),
                                      4: dict(quote=body, uncertain="页码不确定")})
        self.assertEqual(indexed, [dict(passage=2, caption=title, model="DEMO-9",
                                        lines=[dict(line=4, text="Mode A 4 kg standard"), dict(line=5, text=row)])])
        result = resolve(body, item, dict(item,value="4"), dict(item,basis="Mode A"),
                         dict(item,line=4), dict(item,quote=title+" "+row),
                         dict(item,caption="Table 1-2"), dict(item,line=True), dict(item,line=77), dict(item,keys={"型号":"DEMO-8"}))
        self.assertEqual([r["quote"] for r in result], [body])
        raw = {k:v for k,v in item.items() if k not in ("keys", "basis")}
        self.assertEqual(resolve(body, raw)[0]["keys"], {"型号":"DEMO-9"})
        self.assertFalse(resolve(body, dict(item, keys={"型号":"DEMO-9", "版次":"R3"})))
        report = manual.collect({"pages":[body]}, "a"*64, "R2", suggestions=result)
        self.assertEqual([r["value"] for r in report["items"]], ["6"])
        for ambiguous in (body+"\n"+row, title+"\n"+body, body.replace(row, "Table 2-1 Other\n"+row),
                          body.replace(row, row.replace("6 kg", "60 kg"))):
            self.assertEqual(resolve(ambiguous, item), [])
        self.assertEqual(resolve(body, dict(item, value="optional", unit="")), [])
        self.assertEqual(resolve(body, dict(item, property="optional")), [])

    def test_caption_never_inherits_another_model_or_footer(self):
        head = "Table 1-2 Outputs for DEMO-9\nMode Weight Notes\nMode A 4 kg standard\n"
        for tail in ("For DEMO-8, Weight is 9 kg.", "对于 DEMO-8，重量为 9 kg",
                     "DEMO-8 9 kg", "XTS-8 9 kg standard", "Issue 9 kg", "9"):
            text = head + tail
            passages = {1: dict(where="第 1 页", quote=text)}
            item = dict(property="Weight", value="9", unit="kg" if "kg" in tail else "")
            old = dict(item, quote=text, keys={"型号":"DEMO-9"}, basis="")
            self.assertEqual(manual.hints([dict(item, passage=1, line=4), dict(old, passage=1)], passages), ([], 2))
            data = manual.collect({"pages":[text]}, "a"*64, "R2",
                                  suggestions=[dict(old, page=1, kind="text")])
            self.assertFalse(any(r["value"] == "9" for r in data["items"]))

    def test_cannot_bind_a_different_configuration_at_extraction_or_approval(self):
        title = "Table 1-2 Outputs for DEMO-9\nMode Weight Notes\nPlatform R3\n"
        text = title + "Mode A 4 kg standard\nMode B 9 kg optional"
        spec = dict(passage=1, property="Weight", value="9", unit="kg")
        old = dict(spec, quote=text, keys={"型号":"DEMO-9"}, basis="Mode B")
        passages = {1: dict(where="第 1 页", quote=text)}
        suggestions = [dict(spec,line=5), dict(old,value="4"), dict(old,basis="Mode A"),
                       dict(spec,line=5,property="standard")]
        rows, skipped = manual.hints(suggestions, passages)
        self.assertEqual((len(rows),skipped), (1,3))
        data = manual.collect({"pages":[text]}, "a"*64, "R2", suggestions=rows)
        view = manual.options(data, rru.bundle()["graph"])
        self.assertEqual(view["items"][0]["targetLine"], "Mode B 9 kg optional")
        choice = mapping(data["items"])
        choice["selected"][0]["checks"] = "模式=Mode A"
        with self.assertRaisesRegex(ValueError, "其他配置行"):
            manual.approve(rru.bundle(), data, choice)
        choice["selected"][0]["checks"] = "平台=R3\n模式=Mode B"
        spec = manual.approve(rru.bundle(), data, choice)
        self.assertEqual(spec["entries"][0]["facts"][rru.FIELD]["when"], {"平台":"R3","模式":"Mode B"})
        data["items"][0]["value"] = "4"  # An older candidate still needs the same recheck.
        with self.assertRaises(ValueError):
            manual.approve(rru.bundle(), data, choice)

    def test_caption_units_split_rows_and_equal_measurements(self):
        title = "Table 1-2 Outputs for DEMO-9\nMode Weight (kg) Notes\n"
        text = title + "Mode A 9 standard\nMode B 9 optional"
        def study(raw, unit="kg", value="9", line=4):
            suggestion = dict(passage=1, property="Weight", value=value, unit=unit)
            rows, _ = manual.hints([dict(suggestion,line=i) for i in range(line, 2, -1)],
                                   {1:dict(where="第 1 页", quote=raw)})
            return manual.collect({"pages":[raw]}, "a"*64, "R2", suggestions=rows)["items"]
        self.assertEqual(len(study(text)), 2)
        for unit in ("kg", "g", ""):
            self.assertFalse(study(title + "Mode A 4 standard\nMode B 9 g optional",unit))
        split = title + "Mode A\n4 kg standard\nMode B\n9 kg optional"
        self.assertFalse(study(split,line=6))
        self.assertFalse(study(title + "1 x 2T4R 9 optional",value="1",line=3))

    def test_review_configurations_together_and_take_the_value_from_the_matched_row(self):
        text = ("Table 1-2 Weights for DEMO-9\nMode Weight Notes\nPlatform R3\n"
                "Mode A 4 kg standard\nMode B 9 kg optional")
        specs = [dict(passage=1, line=i, property="Weight", value=v, unit="kg")
                 for i, v in ((4, "4"), (5, "9"))]
        rows, skipped = manual.hints(specs, {1: dict(where="第 1 页", quote=text)})
        self.assertEqual((len(rows), skipped), (2, 0))
        data = manual.collect({"pages":[text]}, "a"*64, "R3", suggestions=rows)
        spec = rru.bundle()
        review = mapping(data["items"])
        for i, mode in enumerate(("Mode A", "Mode B")):
            review["selected"][i].update(basis=mode + " 单台裸机", checks="平台=R3\n模式=" + mode)
        directory = manual.approve(spec, data, review)
        self.assertEqual(len(directory["entries"]), 1)
        variants = directory["entries"][0]["facts"][rru.FIELD]["variants"]
        self.assertEqual([x["value"] for x in variants], [4, 9])
        self.assertEqual(len({x["location"] for x in variants}), 2)
        for k, v in (("checks","平台=R3"), ("checks","模式=Mode A\n平台=R3"), ("required",False)):
            changed = deepcopy(review)
            changed["selected"][1][k] = v
            with self.assertRaises(ValueError):
                manual.approve(spec, data, changed)
        for entry in review["selected"]:
            entry["checks"] = "平台=R3"
        with self.assertRaisesRegex(ValueError, "重复"):
            manual.approve(spec, data, review)

    def test_later_versions_require_explicit_text_and_reviewer_opt_in(self):
        def extract(phrase, prefix="", tail=""):
            text = ("Table 2-1 Weights for DEMO-9\nMode Weight Notes\n" + prefix + "BOX7 REF\n"
                    "V101R009C09" + phrase + "\nMode A 4 kg standard" + tail + "\nMode B 9 kg optional")
            specs = [dict(passage=1, line=i, property="Weight", value=v, unit="kg")
                     for i, v in zip((len(text.splitlines())-1, len(text.splitlines())), ("4", "9"))]
            rows, skipped = manual.hints(specs, {1:dict(where="第 1 页", quote=text)})
            self.assertEqual((len(rows), skipped), (2, 0))
            return manual.collect({"pages":[text]}, "a"*64, "R3", suggestions=rows)

        data = extract(" and\nlater versions")
        spec = rru.bundle()
        version = "BOX7 REF V101R009C09"
        review = mapping(data["items"])
        for choice, mode in zip(review["selected"], ("A", "B")):
            choice.update(checks="模式=Mode "+mode+"\n平台="+version)
        for item in manual.options(data, spec["graph"])["items"]:
            self.assertEqual(item["versionOffer"]["minimum"], version)
        legacy = manual.approve(spec, data, review)
        self.assertEqual(legacy["format"], "ko-catalog/2")
        # Removing the version from "checks" must not silently authorize every release.
        incomplete = deepcopy(review)
        incomplete["selected"][0]["checks"] = "模式=Mode A"
        with self.assertRaisesRegex(ValueError, "版本列名"):
            manual.approve(spec, data, incomplete)
        review["selected"][1]["allowLater"] = True
        directory = manual.approve(spec, data, review)
        self.assertEqual(directory["format"], "ko-catalog/3")
        a, b = directory["entries"][0]["facts"][rru.FIELD]["variants"]
        self.assertNotIn("versionFloor", a)
        self.assertEqual(b["versionFloor"], dict(column="平台", quote=version+" and later versions"))
        for patch in ({"checks":"模式=Mode B"}, {"checks":"平台="+version+"\n备用="+version},
                      {"allowLater":"true"}, {"versionFloor":{"column":"模式"}}):
            changed = deepcopy(review)
            changed["selected"][1].update(patch)
            with self.assertRaises(ValueError):
                manual.approve(spec, data, changed)
        rejected = [extract(phrase) for phrase in (
            "", " and later versions excluded", " or earlier", " and V101R010C00 and later versions")]
        rejected.extend(extract(" and later versions", prefix) for prefix in (
            "Not for\n", "EXCLUDING\n", "Except\n", "Not\nsupported for\n", "不适用于\n"))
        rejected.append(extract(" and later versions", tail=" only for AC power"))
        for other in rejected:
            view = manual.options(other, spec["graph"])
            self.assertTrue(all("versionOffer" not in x for x in view["items"]))
            bad = mapping(other["items"])
            bad["selected"][0].update(allowLater=True, checks="模式=Mode A\n平台="+version)
            with self.assertRaisesRegex(ValueError, "扩展匹配"):
                manual.approve(spec, other, bad)
            if "and later versions" in other["items"][0]["quote"]:
                self.assertIn("versionIssue", view["items"][0])
                bad["selected"][0].update(allowLater=False, checks="模式=Mode A")
                with self.assertRaisesRegex(ValueError, "不能采纳"):
                    manual.approve(spec, other, bad)

    def test_later_versions_must_keep_the_end_of_the_source_line(self):
        quote = ("Table 2-1 Weights for DEMO-9\nMode Weight Notes\n"
                 "BOX7 REF V101R009C09 and later versions\nMode A 4 kg")
        page = quote + " except for AC power"
        spec = dict(passage=1, quote=quote, keys={"型号":"DEMO-9"}, property="Weight",
                    value="4", unit="kg", basis="")
        def hints(text):
            return manual.hints([spec], {1:dict(where="第 1 页", quote=text)})
        self.assertEqual(hints(page), ([], 1))
        rows, skipped = hints(quote + "  \n")
        self.assertEqual((len(rows), skipped), (1, 0))
        self.assertFalse(manual.collect({"pages":[page]}, "a"*64, "R3", suggestions=rows)["items"])
        old = manual.collect({"pages":[quote]}, "a"*64, "R3", suggestions=rows)
        review = mapping(old["items"])
        for extend in [False, True]:
            review["selected"][0].update(allowLater=extend, checks="模式=Mode A\n平台=BOX7 REF V101R009C09")
            with self.assertRaisesRegex(ValueError, "完整取值行"):
                manual.approve(rru.bundle(), old, review, load_pages=lambda: [page])

    def test_broad_explicit_quote_cannot_authorize_multiple_conditions(self):
        header = "型号：DEMO-9\nMode Weight Notes\nPlatform R3\n"
        lines = ["Mode A 4 kg standard", "Mode B 9 kg optional"]
        for quotes, ambiguous in [
            ([header + "\n".join(lines)] * 2, True),
            ([header + lines[0], header + "\n".join(lines)], True),
            ([header + line for line in lines], False),
        ]:
            suggestions = [dict(passage=n, quote=q, keys={"型号": "DEMO-9"}, property="Weight",
                                value=v, unit="kg", basis="") for n, (q, v) in enumerate(zip(quotes, ("4", "9")), 1)]
            rows, skipped = manual.hints(suggestions, {
                n: dict(where=f"第 {n} 页", quote=q) for n, q in enumerate(quotes, 1)})
            self.assertEqual((len(rows), skipped), (2, 0))
            data = manual.collect({"pages": quotes}, "a"*64, "R3", suggestions=rows)
            review = mapping(data["items"])
            for choice, mode in zip(review["selected"], ("A", "B")):
                choice["checks"] = "平台=R3\n模式=Mode " + mode
            if ambiguous:
                with self.assertRaisesRegex(ValueError, "无法区分"):
                    manual.approve(rru.bundle(), data, review)
            else:
                directory = manual.approve(rru.bundle(), data, review)
                self.assertEqual(directory["format"], "ko-catalog/2")
            first, second = review["selected"]
            first["checks"], second["checks"] = second["checks"], first["checks"]
            with self.assertRaises(ValueError):
                manual.approve(rru.bundle(), data, review)

    def test_long_table_condition_needs_a_short_reviewed_scope(self):
        long_scope = " ".join("version-" + str(i) for i in range(25))
        raw = "Table 1-2 Weight for DEMO-9\nMode Weight\n" + long_scope + " 6 kg"
        item = dict(passage=1, quote=raw, keys={"型号":"DEMO-9"}, property="Weight",
                    value="6", unit="kg", basis=long_scope)
        rows, skipped = manual.hints([item, dict(item, basis=long_scope + " Other")],
                                     {1:dict(where="第 1 页", quote=raw)})
        self.assertEqual(skipped, 1)
        report = manual.collect({"pages":[raw]}, "a"*64, "R2", suggestions=rows)
        data = manual.options(report, rru.bundle()["graph"])
        self.assertEqual(data["items"][0]["basis"], long_scope)
        self.assertTrue(data["items"][0]["needsSummary"])
        with self.assertRaisesRegex(ValueError, "180"):
            manual.approve(rru.bundle(), data, mapping(data["items"], basis=long_scope))
        spec = manual.approve(rru.bundle(), data, mapping(data["items"], basis="仅已核对的版本"))
        self.assertEqual(spec["entries"][0]["facts"][rru.FIELD]["value"], 6)

    def test_pdf_uses_field_names_as_search_hints_only(self):
        cards = {"foo":dict(kind="object", key="demo.Box", title="箱型", body="包装箱", properties=[
            dict(key="quantity", label="容量", type="integer", unit="件", value="秘密值", description="私有描述")])}
        def invoke(prompt, *, timeout):
            requests.append(json.loads(prompt.removeprefix(knowledge.INSTRUCTIONS)))
            return test_knowledge.reply(prompt, timeout=timeout)
        requests = []
        for ext in (".pdf", ".txt"):
            document = dict(name="合成资料"+ext, edition="R1", scope="箱体", ext=ext)
            result = knowledge.learn({}, cards, document, [dict(where="第 1 页", quote="适用说明")], invoke=invoke)
            self.assertFalse(result.get("specs"))
        self.assertEqual(requests[0]["specificationFields"],
                         [dict(object="箱型", label="容量", type="integer", unit="件")])
        self.assertNotIn("specificationFields", requests[1])
        self.assertNotIn("秘密值", str(requests))

    def test_optional_table_index_preserves_passages_in_a_large_knowledge_request(self):
        page = "Table 1-2 Outputs for DEMO-9\nMode Weight\n" + "模式 A 4 kg 适用\n" * 29
        entries = [dict(where=f"第 {i} 页", quote=page) for i in range(1, 131)]
        cards = {str(i): dict(kind="guidance", title="说明", body="mode " * 362) for i in range(145)}
        document = dict(name="合成资料.pdf", edition="R1", scope="箱体", ext=".pdf")
        requests = []

        def invoke(prompt, *, timeout):
            self.assertLessEqual(len(prompt.encode()), 400_000)
            requests.append(json.loads(prompt.removeprefix(knowledge.INSTRUCTIONS)))
            return test_knowledge.reply(prompt, timeout=timeout)

        knowledge.learn({}, cards, document, entries, invoke=invoke)
        request, = requests
        self.assertEqual(len(request["targets"]), len(cards))
        self.assertEqual([p["quote"] for p in request["passages"].values()], [page] * len(entries))
        tables = manual.table_index(dict(enumerate(entries, 1)))
        shown = request["specificationTables"]
        self.assertTrue(0 < len(shown) < len(tables))
        self.assertEqual(shown, tables[:len(shown)])

    def test_pdf_can_propose_ontology_and_shared_facts_in_one_pass(self):
        from kowiki.tests.test_evolution import edit, entity
        cards = {"foo":dict(kind="object", key="demo.Box", title="箱型", body="包装箱", properties=[])}
        page = "Table 1-2 Weights for DEMO-9\nMode Weight\nMode A 4 kg"
        document = dict(name="合成手册.pdf", id="doc1", sha="a"*64, edition="R1", scope="箱体", ext=".pdf")
        def invoke(prompt, *, timeout):
            reply, receipt = test_knowledge.reply(prompt, timeout=timeout)
            data = json.loads(reply)
            data.update(evolution=[edit("add", "object", [], entity("+1", "签收回单"))],
                        specs=[dict(passage=1, line=3, property="Weight", value="4", unit="kg")])
            raw = json.dumps(data, ensure_ascii=False)
            return raw, {**receipt, "output_sha256": digest(raw.encode())}
        result = knowledge.learn({}, cards, document, [dict(where="第 1 页", quote=page)], invoke=invoke)
        self.assertEqual(len(result["evolution"]), 1)
        self.assertEqual(result["specs"][0]["value"], "4")
        self.assertEqual(result["skippedSpecs"], 0)
        self.assertNotIn("specs", result["notes"][0])
        self.assertNotIn("evolution", result["notes"][0])

    def test_unlabelled_model_is_not_a_document_wide_default(self):
        raw = "DEMO-7 & DEMO-8\nAccessories\nWeight 45 kg"
        item = dict(passage=1, quote=raw, property="Weight", value="45", unit="kg",
                    keys={"型号":"DEMO-7"}, basis="")
        self.assertEqual(manual.hints([item], {1:dict(where="第 1 页", quote=raw)}), ([], 1))
        raw = "对于 DEMO-7，净重为 20 kg。"
        rows, skipped = manual.hints([dict(item, quote=raw, property="净重", value="20")],
                                     {1:dict(where="第 1 页", quote=raw)})
        self.assertEqual((len(rows), skipped), (1, 0))

    def test_require_literal_conditions_in_matched_row_and_verify_on_reopen(self):
        raw = HEADER + "Rev2 适用模式：M-10 组合 B7\n标称净重 23700 g"
        data = report(raw)
        bundle = rru.bundle()
        selection = mapping(data["items"])
        choice = selection["selected"][0]
        for invalid in ("", "模式=M-1", "模式=M-10\n模式=B7", "模式=M-8", "x=3700", {"模式": "M-10"}):
            choice["checks"] = invalid
            with self.assertRaises(ValueError):
                manual.approve(bundle, data, selection)
        choice["checks"] = "模式=M-10\n组合=B7"
        snapshot = manual.approve(bundle, data, selection)
        self.assertEqual(snapshot["entries"][0]["facts"][rru.FIELD]["when"], {"模式":"M-10", "组合":"B7"})

        def project(header="模式,组合", first="M-10,B7", **kw):
            csv = ("站点,厂商,型号,硬件版次,数量," + header + "\nD02,DEMO,RRU-DEMO-A,Rev2,3," + first +
                   "\nD03,DEMO,RRU-DEMO-A,Rev2,2,M-10,B7")
            return Run(bundle, [("测试.csv", csv.encode())], "D02", pin=bundle["digest"], catalog=snapshot,
                       catalog_pin=fingerprint(snapshot), **kw)

        for header, values in [("模式,组合", "M-10,B8"), ("模式,组合", ",B7"),
                               ("模式,组合", "m-10,B7"), ("模式,组合", "M-10,"),
                               ("模式,组合,模式", "M-10,B7,M-10"), ("其他,组合", "M-10,B7")]:
            run = project(header, values)
            result = run.accept(next(rru.transcript()))
            self.assertFalse(result["ok"], result)
            self.assertFalse(run.ledger.facts)
            self.assertNotIn("23.7", run.prompt())
        steps = rru.transcript()
        out = project().drive(lambda _: next(steps))
        checks = out["run"]["catalogReceipts"]["w"]["checks"]
        self.assertEqual([(r["address"], r["value"]) for r in checks], [("F2","M-10"), ("G2","B7")])
        self.assertEqual(snapshot["format"], "ko-catalog/1")
        run = project()
        reply = run.accept(next(rru.transcript()))
        read = next(item for item in reply["result"] if item["id"] == "w")
        detail = run.accept(dict(tool="inspect", record="w"))["result"]["w"]
        prior = project(current=out["project"], question="回查依据")
        for record in (read, detail, prior.context()["records"]["w"]):
            self.assertEqual(record["catalogSelection"], "exact")
            self.assertEqual(record["checks"], checks)
            self.assertNotIn("versionSeries", record)
        self.assertNotIn("catalogSelection", out["run"]["catalogReceipts"]["w"])
        self.assertEqual(out["project"]["records"]["total"]["value"], 71.1)
        with self.assertRaises(ValueError):
            project(first="M-10,B8", current=out["project"], question="回查依据")
        out["project"]["records"]["w"]["catalog"]["checks"][0]["address"] = "F3"
        with self.assertRaises(ValueError):
            project(current=out["project"], question="回查依据")

    def test_values_and_units_must_belong_to_the_same_clause(self):
        item = dict(keys={"型号":"MX-7"}, passage=1, property="X1", value="6", unit="", basis="")
        for sentence, value, unit, valid in (
            ("X1 is 14 and X2 is 1 or 2.", "1", "", False),
            ("X1 is 6 kW and X2 is 8 W.", "6", "W", False),
            ("X1 is 6 kW and X2 is 8 W.", "6", "kW", True),
            ("X1 is 6.1 and X2 is 6.", "6", "", False),
            ("X1 is 6.", "6", "", True),
            ("X1 is 1,200 W.", "1", "", False),
            ("X1 is 6-8 kW.", "6", "kW", False),
            ("X1 is 6 kW to 8 kW.", "6", "kW", False),
            ("X1 is active while for the MX-8 X1 is inactive.", "inactive", "", False),
        ):
            raw = "For the MX-7, " + sentence
            hints, _ = manual.hints([dict(item, quote=raw, value=value, unit=unit)],
                                    {1:dict(where="第 1 页", quote=raw)})
            self.assertEqual(bool(hints), valid, sentence)
        quote = "For the MX-7, X1 is 6"
        row = dict(item, quote=quote, page=1, kind="text")
        for suffix in (".5 kW.", "-8 kW.", " – 8 kW.", " to 10 kW.", "0 kW.", " kW."):
            raw = quote + suffix
            self.assertEqual(manual.hints([row], {1:dict(where="第 1 页", quote=raw)}), ([], 1))
            self.assertFalse(manual.collect({"pages":[raw]}, "a"*64, "R4", suggestions=[row])["items"])

        quote = "For the MX-7, X1 is active"
        row = dict(row, quote=quote, value="active")
        for suffix, valid in ((" only for mode A.", False), ("", True), (". Other notes.", True)):
            raw = quote + suffix
            hints, _ = manual.hints([row], {1:dict(where="第 1 页", quote=raw)})
            self.assertEqual(bool(hints), valid)
            data = manual.collect({"pages":[raw]}, "a"*64, "R4", suggestions=[row])
            self.assertEqual(bool(data["items"]), valid)

    def test_table_ranges_are_not_individual_measurements(self):
        for text in ("5 - 10", "5 to 10", "5 V – 10 V", "5~10"):
            raw = "Table 1-2 Voltage for MX-7\nMode Voltage (V)\nR30 " + text
            for value in ("5","10"):
                item = dict(keys={"型号":"MX-7"}, passage=1, property="Voltage", value=value,
                            unit="V", basis="R30", quote=raw)
                self.assertEqual(manual.hints([item], {1:dict(where="第 1 页", quote=raw)}), ([], 1))
        single = raw.replace("5~10", "10")
        item.update(quote=single)
        rows, skipped = manual.hints([item, dict(item, basis="R3")], {1:dict(where="第 1 页", quote=single)})
        self.assertEqual((len(rows), skipped), (1, 1))

    def test_indented_table_and_wrapped_multi_model_titles_are_excluded(self):
        for extra in ("Variant X1\nMX-7 active\n  Table 2-1 Status for MX-8\nMX-8 inactive",
                      "and MX-8\nVariant X1\nMX-8 inactive", "  & MX-8\nVariant X1\nMX-8 inactive"):
            raw = "Table 1-3 Status for MX-7\n" + extra
            item = dict(keys={"型号":"MX-7"}, passage=1, property="X1", value="inactive",
                        unit="", basis="", quote=raw)
            self.assertEqual(manual.hints([item], {1:dict(where="第 1 页", quote=raw)}), ([], 1))

    def test_invalid_source_and_manual_overrides(self):
        quote = "型号 A 的标称净重为 23.7 kg"
        item = dict(passage=1, quote=quote, keys={"型号": "A"}, property="标称净重",
                    value="23.7", unit="kg", basis="")
        hints, skipped = manual.hints([item, dict(item, quote="虚构"), dict(item, value="3.7"),
                                      dict(item, unit="g"), dict(item, passage=9)],
                                     {1: dict(where="第 1 页", quote=quote)})
        self.assertEqual((len(hints), skipped), (1, 4))
        data = manual.collect({"pages": [quote]}, "a"*64, "R3", suggestions=hints)
        for change in (dict(value=55), dict(path="x"), dict(candidate="fake"), dict(basis="")):
            review = mapping(data["items"])
            review["selected"][0].update(change)
            with self.assertRaises(ValueError):
                manual.approve(rru.bundle(), data, review)
        watts = report("型号：A\n额定输出功率 240 W")
        with self.assertRaisesRegex(ValueError, "单位"):
            manual.approve(rru.bundle(), watts, mapping(watts["items"]))


SENTENCE = "对于租约 R1，单笔租约的数量为 12 件。"
OTHER = "对于租约 R2，单笔租约的数量为 36 件。"
QUARTER = "季度方案。" + SENTENCE
YEAR = "年度方案。对于租约 R1，单笔租约的数量为 36 件。"
TABLE_RELEASE = "Table 1-2 Quota for R1\nMode Quantity\nBOX7 REF\nV101R009C09 and\nlater versions\n"


def learn_reply(prompt, *, timeout):
    raw, receipt = test_knowledge.reply(prompt, timeout=timeout)
    result = json.loads(raw)
    result["specs"] = [dict(passage=1, quote=SENTENCE, keys={"租约": "R1"},
                            property="数量", value="12", unit="件", basis="单笔租约")]
    if QUARTER in prompt and YEAR in prompt:
        result["specs"][0]["quote"] = QUARTER
        result["specs"].append(dict(result["specs"][0], passage=3, quote=YEAR, value="36"))
    if OTHER in prompt:
        result["specs"].append(dict(result["specs"][0], passage=3, quote=OTHER, keys={"租约": "R2"}, value="36"))
    if "Table 1-2 Quota for R1" in prompt:
        result["specs"] = [dict(passage=i, line=6, property="Quantity", value=v, unit="件")
                           for i, v in [(1, "12"), (3, "36")]]
        if "EXCLUDING" in prompt:
            result["specs"].append(dict(passage=4, line=7, property="Quantity", value="18", unit="件"))
    raw = json.dumps(result, ensure_ascii=False)
    return raw, {**receipt, "output_sha256": digest(raw.encode())}


def add_pdf(x, *pages, first=SENTENCE):
    with patch.object(dsh, "run", learn_reply):
        x.edit("addKnowledge", name="产品手册.pdf", edition="R3", authorized=True,
               data=base64.b64encode(pdf(first, "适用范围请核对上一页原文。", *pages)).decode())
    return x.meta["document"]


class ImageManual(unittest.TestCase):
    def test_scanned_manual_requires_separate_consent_and_carries_a_visual_receipt(self):
        x = agent_fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        scan = BytesIO()
        with Image.open(BytesIO(decode(pdf("型号：A\n净重：24 kg"), page=1))) as page:
            page.save(scan, format="PDF")
        raw = scan.getvalue()
        self.assertFalse(decode(raw)["pages"][0].strip())
        request = dict(name="扫描手册.pdf", edition="R1", authorized=True, data=base64.b64encode(raw).decode())
        with self.assertRaisesRegex(ValueError, "授权"):
            x.edit("addKnowledge", **request)
        images_seen = []

        def reply(prompt, *, timeout, images=None):
            if not images:
                return test_knowledge.reply(prompt, timeout=timeout)
            images_seen.extend(images)
            response = json.dumps({"observation": "型号：A\n净重：24 kg", "uncertain": "", "zoom": []})
            return response, dict(driver="dsh", model=dsh.MODEL, provider=dsh.PROVIDER,
                                  input_sha256=digest(prompt.encode()), output_sha256=digest(response.encode()),
                                  image_sha256=[digest(p) for p in images], image_config=dsh.image_config())

        with patch.object(dsh, "run", reply), patch.object(vision, "available", return_value=True):
            x.edit("addKnowledge", allowImages=True, **request)
        self.assertEqual(len(images_seen), 1)
        view = service.get(x.store, dict(id=x.meta["id"], op="catalogManual", manualId=x.meta["document"]),
                           x.expert, False)
        self.assertEqual(view["source"], digest(raw))
        self.assertEqual(view["items"][0]["kind"], "visual")
        self.assertEqual(view["items"][0]["value"], "24")


class PublishedManual(unittest.TestCase):
    def setUp(self):
        self.x = x = agent_fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        self.key = add_pdf(x)
        self.user = x.store.session_actor(x.user_session)
        self.meta = {"id": x.meta["id"], "manualId": self.key}
        self.assertEqual(x.load()["docs"][self.key]["manual"]["count"], 1)
        self.report = self.read("catalogManual")
        self.assertEqual(self.report["items"][0]["quote"], SENTENCE)
        agent_fixture.trial_and_validate(x)
        agent_fixture.publish(x)
        self.meta["version"] = "1.0.0"
        self.report = self.read("catalogManual")
        self.request = dict(self.meta, manualRevision=self.report["revision"], manualDigest=self.report["digest"],
                            authorized=True, mapping=mapping(self.report["items"], test_catalog_workspace.FIELD, "单笔租约"))

    def read(self, op, actor=None, **kw):
        return service.get(self.x.store, dict(self.meta, op=op, **kw), actor or self.x.expert, False)

    def test_manual_requires_bound_approval_and_is_readable_in_project(self):
        x = self.x
        self.assertIn(self.key, self.read("catalogs")["manuals"])
        with self.assertRaises(Forbidden):
            self.read("catalogManual", self.user)
        image = self.read("catalogManualPage", page=1, manualDigest=self.report["digest"])
        self.assertTrue(image["image"].startswith("data:image/png;base64,iVBOR"))
        with self.assertRaisesRegex(ValueError, "预览"):
            x.post(dict(self.request, op="catalogPublish", checked=True, proof="invented"))
        preview = x.post(dict(self.request, op="catalogPreview"))
        self.assertEqual(self.read("catalogs")["catalogs"], [])
        publish = dict(self.request, op="catalogPublish", proof=preview["proof"], checked=True)
        changed = deepcopy(publish)
        changed["mapping"]["selected"][0]["basis"] = "不同的口径"
        with self.assertRaisesRegex(ValueError, "预览"):
            x.post(changed)
        with self.assertRaisesRegex(ValueError, "复核"):
            x.post(dict(publish, checked=False))
        self.assertTrue(x.post(publish)["active"])
        with x.store.connection() as db:
            audit = db.execute("SELECT * FROM catalog_manual_reviews WHERE approved IS NOT NULL").fetchall()
            self.assertEqual(len(audit), 1)
            self.assertEqual(json.loads(audit[0]["review"])["document"], self.key)
        with patch.object(agent_fixture, "task", test_catalog_workspace.task):
            pid = x.post(dict(id=self.meta["id"], version="1.0.0", op="use", scope="R1", name="手册取值",
                              inputs=[test_catalog_workspace.upload("归还.csv", agent_fixture.history.fixture.TABLE)],
                              catalogDigest=preview["digest"]), self.user)["project"]
        project = x.store.get(pid)
        self.assertEqual(project["records"]["quota"]["value"], 12)
        self.assertIn("第 1 页", project["records"]["quota"]["catalog"]["location"])
        self.assertNotIn(SENTENCE, json.dumps(project, ensure_ascii=False))

    def test_new_manual_for_existing_agent_and_stale_review(self):
        x = self.x
        original = x.download_agent("agentJson")
        x.edit("fork", version="1.1.0")
        with patch.object(dsh, "run", test_knowledge.reply):
            x.edit("addKnowledge", name="设备手册.pdf", edition="R4", authorized=True,
                   data=base64.b64encode(pdf("型号：DEMO-NEW\n数量 15 件")).decode())
        key = x.meta["document"]
        view = self.read("catalogManual", manualId=key)
        self.assertEqual(view["edition"], "R4")
        request = dict(self.request, manualId=key, manualRevision=view["revision"], manualDigest=view["digest"],
                       mapping=mapping(view["items"], test_catalog_workspace.FIELD, "单台配置"))
        preview = x.post(dict(request, op="catalogPreview"))
        self.assertEqual(preview["snapshot"]["entries"][0]["facts"][test_catalog_workspace.FIELD]["value"], 15)
        x.edit("tagKnowledge", key=key, tag="历史方案")
        with self.assertRaises(ValueError):
            x.post(dict(request, op="catalogPublish", checked=True, proof=preview["proof"]))
        self.assertNotIn(key, self.read("catalogs")["manuals"])
        self.assertEqual(original, x.download_agent("agentJson"))

    def test_unlearned_or_unapproved_sources_cannot_be_substituted(self):
        x = self.x
        hidden = next(k for k, doc in x.load()["docs"].items() if doc["use"] == "blind")
        with self.assertRaises(ValueError):
            self.read("catalogManual", manualId=hidden)
        for changed in (dict(authorized=False), dict(manualDigest="bad"), dict(manualId=hidden),
                        dict(manualRevision=0), dict(sourceId=self.key)):
            with self.assertRaises(ValueError):
                x.post(dict(self.request, op="catalogPreview", **changed))
        with self.assertRaises(Forbidden):
            x.post(dict(self.request, op="catalogPreview"), self.user)
        self.assertEqual(self.read("catalogs")["catalogs"], [])
