"""Real local files and deterministic readers. Never uses a deployment token or model."""

from __future__ import annotations

import base64
import json
import os
import re
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from PIL import Image

from kowiki import source_catalog, sources
from kowiki.agent import briefing, definition, separation
from kowiki.agent.runtime import Run
from kowiki.quality import job_trace
from kowiki.source_text import BLOCK, Lines
from kowiki.tests import test_job_trace
from kowiki.workspace import commands, uploads


class ProjectInputs(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.spec = json.loads(test_job_trace.trial()[0]["agent.json"])

    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.inputs = self.root / "原始资料"
        self.inputs.mkdir()

    def run_for(self, files, **options):
        return Run(self.spec, files, "inventory", pin=self.spec["digest"], allow_trial=True, **options)

    def test_folder_pages_paths_find_and_stable_table_aliases(self):
        for n in range(75):
            child = self.inputs / f"站点{n:02}"
            child.mkdir()
            (child / "同名.log").write_text(f"仅按需读取区段{n}", encoding="utf-8")
        last = self.inputs / "站点74"
        (last / "表.tsv").write_text("编号\t数量\nX\t13", encoding="utf-8")
        other = self.root / "另选.csv"
        other.write_bytes(b"Key,Qty\nY,20")
        with patch.object(sources, "read_document", wraps=sources.read_document) as reader:
            runtime = self.run_for([self.inputs, other])
            self.assertFalse(reader.called)
            self.assertNotIn(str(self.root), runtime.prompt())
            self.assertNotIn("仅按需读取区段", runtime.prompt())
            self.assertEqual(runtime.job["inputs"]["catalog"]["total"], 77)
            call = runtime.explorer.execute
            nested = call({"action": "folders", "folder": "原始资料"})
            self.assertEqual(nested["total"], 75)
            end = call(call(nested["next"])["next"])
            self.assertEqual(end["items"][-1]["files"], 2)
            page = call({"action": "list", "folder": "原始资料/站点74"})
            self.assertEqual([p["ref"] for p in page["items"]], ["in75@1", "in76@1"])
            self.assertFalse(reader.called)
            hits = call({"action": "find", "query": "区段74", "ext": ".log"})
            self.assertEqual(hits["hits"], [])
            hits = call(hits["next"])
            self.assertEqual(hits["hits"][0]["location"], "line:1")
            self.assertEqual(hits["hits"][0]["ref"], "in75@1")
            self.assertFalse(runtime.ledger.inputs.tables)
            call({"action": "open", "refs": ["in77@1", "in76@1"]})
            call({"action": "open", "ref": "in76@1"})
            self.assertEqual(runtime.ledger.inputs.tables["T1"][1][1], "20")
            self.assertEqual(runtime.ledger.inputs.tables["T2"][1][1], "13")
            self.assertEqual(runtime.explorer.report()["opened"], ["in77@1", "in76@1"])
            self.assertLessEqual(len(runtime.files._cache), 4)
            with self.assertRaises(ValueError):
                call({"action": "open", "ref": str(other)})
            with self.assertRaises(ValueError):
                call({"action": "list", "folder": "../private"})

    def test_hit_pagination_and_column_pagination(self):
        rows = [("x/trace.cfg", b"\n".join(f"id{i} log".encode() for i in range(71))),
                ("x/table.tsv", ("\t".join(f"h{i}" for i in range(44))+"\n1\t2").encode())]
        runtime = self.run_for(rows)
        call = runtime.explorer.execute
        find = {"action": "find", "ref": "in1@1", "query": "log"}
        hits = []
        while find:
            result = call(find)
            hits.extend(h["location"] for h in result["hits"])
            find = result.get("next")
        self.assertEqual(hits, [f"line:{i+1}" for i in range(71)])
        data = call({"action": "open", "ref": "in2@1"})["items"][0]["tables"]["T1"]
        self.assertEqual(len(data["columns"]), 20)
        data = call(data["next"])["items"][0]["tables"]["T1"]
        self.assertIn("U", data["columns"])
        self.assertEqual(call(data["next"])["items"][0]["tables"]["T1"]["columns"]["AR"][0], "h43")

    def test_scope_no_answers_no_links_and_no_changed_bytes(self):
        f = self.inputs / "one.txt"
        f.write_bytes(b"abc")
        for name in ("x/../../one", "/tmp/one", "x/.private/data", "x\\one", "x/gold/result",
                     "项目/评分标准.xlsx", "测试/参考答案.docx", "项目/验收要素表.csv"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                definition.Files([(name, b"secret")], ())
        with self.assertRaisesRegex(ValueError, "重复"):
            definition.Files([self.inputs, f], ())
        with self.assertRaisesRegex(ValueError, "分开"):
            list(source_catalog.attachments(self.inputs, outside=(self.inputs / "result",)))
        with self.assertRaisesRegex(ValueError, "旧结果"):
            list(source_catalog.attachments(f, outside=(self.inputs,)))
        with self.assertRaisesRegex(ValueError, "分开"):
            list(source_catalog.attachments(self.inputs, outside=(self.root,)))
        with self.assertRaisesRegex(ValueError, "资料|输入"):
            definition.Files(self.inputs, [{"sha": source_catalog.digest(b"abc")}])
        protected = separation.input_signature({"lines": [" A B C "]})
        runtime = definition.Files(self.inputs, [protected])
        with self.assertRaisesRegex(ValueError, re.escape(briefing.CONFLICT)):
            runtime.get("in1@1", runtime=True)
        self.assertFalse(runtime.checked)
        clean = definition.Files(self.inputs, ())
        f.write_bytes(b"xyz123")
        with self.assertRaisesRegex(ValueError, "变化"):
            clean.get("in1@1", runtime=True)
        if os.name != "nt":
            (self.inputs / "alias").symlink_to(f)
            with self.assertRaisesRegex(ValueError, "链接"):
                definition.Files(self.inputs, ())

    def test_windows_path_and_handle_can_report_different_ctimes(self):
        shared = dict(st_dev=1, st_ino=2, st_size=3, st_mtime_ns=4, st_birthtime_ns=5)
        by_path = SimpleNamespace(**shared, st_ctime_ns=5)
        by_handle = SimpleNamespace(**shared, st_ctime_ns=6)
        with patch.object(source_catalog, "os", SimpleNamespace(name="nt")):
            self.assertEqual(source_catalog._identity(by_path), source_catalog._identity(by_handle))
        with patch.object(source_catalog, "os", SimpleNamespace(name="posix")):
            self.assertNotEqual(source_catalog._identity(by_path), source_catalog._identity(by_handle))

    def test_same_size_same_mtime_replacement_cannot_pass_as_original(self):
        source, other = self.inputs / "one.txt", self.inputs / "two.txt"
        source.write_bytes(b"abc")
        other.write_bytes(b"xyz")
        os.utime(other, ns=(source.stat().st_atime_ns, source.stat().st_mtime_ns))
        item = source_catalog.Attachment.from_path(source.name, source)
        self.assertEqual(item.read(), b"abc")
        original_open = os.open
        # Simulate a different file being opened after the initial path check.
        with patch.object(os, "open", side_effect=lambda path, flags: original_open(other, flags)):
            with self.assertRaisesRegex(ValueError, "输入已变化"), item.stream():
                self.fail("不应把已替换的文件交给读取方")
        os.replace(other, source)
        with self.assertRaisesRegex(ValueError, "输入已变化"):
            item.verify()

    def test_no_count_or_total_size_rejection_and_no_eager_parsing(self):
        # Multiple references to the same content do not multiply test memory use.
        raw = b"\x00" * (25 * 1024**2)
        item = source_catalog.Attachment.from_bytes("sample.bin", raw)
        from dataclasses import replace

        inputs = [replace(item, name=f"folder/{i}.bin") for i in range(7)]
        inputs.extend((f"other/{i}.ini", b"A=1") for i in range(501))
        runtime = self.run_for(inputs)
        self.assertEqual(runtime.explorer.report()["unexamined"], 508)
        self.assertLess(len(runtime.prompt().encode()), 50000)
        bad = runtime.explorer.execute({"action": "open", "ref": "in7@1"})["items"][0]
        self.assertEqual(bad["state"], "unreadable")
        self.assertNotIn("in7@1", runtime.ledger.inputs._data)
        self.assertEqual(runtime.explorer.report()["unexamined"], 507)

    def test_unknown_types_are_data_never_programs(self):
        run = self.run_for([("empty", b""), ("broken.pptx", b"abc"), ("output.xlsm", b"abc"),
                            ("notes.json", b'{"x":1}'), ("log", "编号\n文字".encode("utf-16")),
                            ("run.sh", b"exit 99"), ("binary.bin", b"\0ELF\x03")])
        call = run.explorer.execute
        for n in range(1, 8):
            call({"action": "open", "ref": f"in{n}@1"})
        self.assertEqual(set(run.files.errors), {"in1@1","in2@1","in3@1","in7@1"})
        self.assertEqual(run.ledger.inputs.read("in5@1", "line:2")["text"], "文字")
        self.assertEqual(run.ledger.inputs.read("in6@1", "line:1")["text"], "exit 99")
        self.assertEqual(run.explorer.report()["unexamined"], 0)

    def test_large_text_native_addresses_and_content_guards(self):
        body = "a"*(BLOCK-2)+"跨块查找" + "b"*(BLOCK*8) + "\r\n第二行\r\n\r\nEND"
        expected = body.splitlines()
        for codec in ("utf-8-sig", "utf-16"):
            path = self.inputs / "trace"
            path.write_bytes(body.encode(codec))
            run = self.run_for(self.inputs)
            result = run.explorer.execute({"action": "find", "query": "跨块查找"})
            hit, = result["hits"]
            self.assertEqual(hit["location"], "line:1")
            self.assertEqual(hit["offset"], BLOCK-82)
            run.explorer.execute({"action": "open", "ref": "in1@1"})
            data = run.ledger.inputs._data["in1@1"]
            self.assertIsInstance(data["lines"], Lines)
            parts = [(pos, part) for line, pos, part in data["lines"].segments(8000) if line == 1]
            self.assertEqual([p for p, _ in parts], list(range(0, len(expected[0]), 8000)))
            self.assertEqual("".join(s for _, s in parts), expected[0])
            self.assertEqual(sources.locate(data, "line:4")[0], "END")
            self.assertEqual(separation.input_signature(data), separation.input_signature({"lines": expected}))
            self.assertEqual(run.ledger.inputs.search("第二行")[0]["location"], "line:2")
            event = run.accept({"tool": "record", "items": [{
                "id": "quote", "ref": hit["ref"], "location": hit["location"], "offset": hit["offset"]}]})
            self.assertTrue(event["ok"], event)
            self.assertIn("跨块查找", str(event))

    def test_file_name_and_unreadable_file_do_not_authorize_a_draft(self):
        run = self.run_for([("目录/原表.dat", b"\0xx"), ("目录/后续.txt", b"only on demand")])
        for info in ({}, {"action": "open", "ref": "in1@1"}):
            if info:
                run.explorer.execute(info)
            with self.assertRaisesRegex(ValueError, "可读的本次输入"):
                run._preview({"tool": "draft"})
        self.assertEqual(run.explorer.report()["unexamined"], 1)
        self.assertNotIn("only on demand", run.prompt())

    def test_renamed_answer_is_not_exposed_even_through_search(self):
        signature = separation.input_signature({"lines": ["invisible answer"]})
        run = self.run_for([("目录/改名.txt", b"INVISIBLE    ANSWER")], extra_guards=[signature])
        for args in ({"action": "find", "query": "invisible"}, {"action": "open", "ref": "in1@1"}):
            response = run.accept({"tool": "explore", **args})
            self.assertFalse(response["ok"])
            self.assertIn(briefing.CONFLICT, str(response))
            self.assertNotIn("INVISIBLE    ANSWER", run.prompt())
        self.assertFalse(run.ledger.inputs.opened)

    def test_image_read_and_zoom_require_consent_and_keep_reviewable_receipts(self):
        stream = BytesIO()
        Image.new("RGB", (320, 240), "white").save(stream, format="PNG")
        attachments = [("图片/原图.unknown", stream.getvalue())]
        calls = []

        def host(prompt, images):
            calls.append(images)
            return json.dumps({"observation": "需复核图中文字", "uncertain": "未确认",
                               "zoom": [100, 200, 800, 900] if len(images) == 1 else []})

        request = {"action": "visual", "ref": "in1@1", "index": 1}
        blocked = self.run_for(attachments, image_reader=host)
        with self.assertRaisesRegex(ValueError, "授权"):
            blocked.explorer.execute(request)
        self.assertFalse(calls)
        self.assertIn("未授权", blocked.explorer.report()["pendingImages"]["in1@1"])
        run = self.run_for(attachments, allow_images=True, image_reader=host)
        catalog = run.explorer.execute({"action": "figures", "ref": "in1@1"})
        self.assertEqual(catalog["total"], 1)
        self.assertFalse(calls)
        for _ in range(2):
            result = run.explorer.execute(request)
            self.assertTrue(result["reviewRequired"])
        self.assertEqual([len(x) for x in calls], [1, 2])
        self.assertEqual(len(run.explorer.report()["imageCalls"]), 2)
        self.assertNotIn("pendingImages", run.explorer.report())
        self.assertEqual(run.explorer.report()["opened"], ["in1@1"])
        proof = {"id": "view", "ref": "in1@1", "location": "visual:1"}
        self.assertFalse(blocked.accept({"tool": "record", "items": [proof]})["ok"])
        event = run.accept({"tool": "record", "items": [proof]})
        self.assertTrue(event["ok"], event)
        self.assertTrue(run.ledger.facts["view"]["pending"])
        self.assertEqual(run.ledger.facts["view"]["evidence"][0]["image"],
                         source_catalog.digest(calls[0][0]))

    def test_trace_reads_more_than_forty_referenced_tables(self):
        files, rows = test_job_trace.trial()
        for i in range(52):
            name = f"资料/补充{i}.tsv"
            files[name] = "编号\t数量\nX-17\t7\n".encode()
            rows.insert(0, dict(rows[0], id=f"extra{i}", source=name+"#B2"))
            rows[-2]["inputs"].append(f"extra{i}")
        test_job_trace.write_case(self.root, files, rows)
        report = job_trace.directory(self.root, pptx=test_job_trace.PPT)
        self.assertEqual(report["nodes"]["extra51"]["cell"]["value"], "7")
        self.assertEqual(len(report["digests"]), len(files)+1)


class StagedInputs(unittest.TestCase):
    def setUp(self):
        self.store = SimpleNamespace(root=Path(self.enterContext(tempfile.TemporaryDirectory())))

    def chunk(self, data, **body):
        response = commands.append_upload(self.store, "user1", {"data": base64.b64encode(data).decode(),
                                                               "offset": 0, **body})
        return response["upload"]

    def test_session_one_use_exact_size_and_cleanup(self):
        key = self.chunk(b"123")
        ticket = {"upload": key, "size": 6}

        def claim(session, data=ticket):
            return commands.bind_uploads(self.store, session, {"op": "use", "inputs": [{"name":"foo/one", "data":data}]})

        for wrong in (0, 2, 4):
            with self.assertRaises(ValueError):
                self.chunk(b"x", upload=key, offset=wrong)
        with self.assertRaises(ValueError), claim("user1"):
            pass
        self.chunk(b"456", offset=3, upload=key, final=True)
        with self.assertRaises(ValueError), claim("user2"):
            pass
        row = {"name": "folder/one", "data": ticket}
        with commands.bind_uploads(self.store, "user1", {"op": "conversation", "inputs": [row]}):
            self.assertEqual(row["data"].read(), b"123456")
            with self.assertRaises(ValueError), claim("user1"):
                pass
        self.assertFalse(row["data"].source.exists())
        with self.assertRaises(ValueError), claim("user1"):
            pass
        other = self.chunk(b"short", final=True)
        with self.assertRaisesRegex(ValueError, "完整"), claim("user1", {"upload": other, "size": 8}):
            pass
        self.assertFalse(list(self.store.root.rglob("*.active")))

    def test_templates_and_evaluation_images_redeem_only_their_own_fields(self):
        def ticket(blob):
            return {"upload": self.chunk(blob, final=True), "size": len(blob)}

        preview = {"op": "previewUnits", "file": ticket(b"deck"), "renders": [ticket(b"page")],
                   "looks": [ticket(b"first"), ticket(b"second")]}
        with commands.bind_uploads(self.store, "user1", preview):
            self.assertEqual(preview["file"].read(), b"deck")
            self.assertEqual([im.read() for im in preview["looks"]], [b"first", b"second"])
            self.assertEqual(preview["renders"][0].read(), b"page")
        added = {"op": "addCase", "inputs": [{"name": "a", "data": ticket(b"in")}], "outputs": [{"name": "b", "data": ticket(b"out")}]}
        with commands.bind_uploads(self.store, "user1", added):
            self.assertEqual([added[k][0]["data"].read() for k in ("inputs", "outputs")], [b"in", b"out"])
        for op in ("export", "inspect"):
            form = {"op": op, "format": "docx", "data": ticket(b"doc")}
            with commands.bind_uploads(self.store, "user1", form):
                self.assertEqual(form["data"].read(), b"doc")
        self.assertFalse(list(self.store.root.rglob("*.active")))

    def test_bad_tokens_cancel_and_failure_do_not_leave_active_bytes(self):
        with self.assertRaises(ValueError):
            self.chunk(b"x", upload="../another")
        with self.assertRaises(ValueError):
            self.chunk(b"x"*(uploads.CHUNK+1), final=True)
        key = self.chunk(b"abc", final=True)
        commands.append_upload(self.store, "user1", {"upload":key, "cancel":True})
        self.assertFalse(list(self.store.root.rglob("*.ready")))
        key = self.chunk(b"abc", final=True)
        body = {"op":"upload", "data":{"upload":key, "size":3}, "name":"a.txt"}
        with self.assertRaisesRegex(ValueError, "mock"), commands.bind_uploads(self.store, "user1", body):
            raise ValueError("mock")
        self.assertFalse(list(self.store.root.rglob("*.active")))
