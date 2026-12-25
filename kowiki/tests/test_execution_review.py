"""Synthetic input only. Verify the same trace is usable without the server and in the desk."""

import json
import tempfile
import unittest
from contextlib import contextmanager
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

from PIL import Image, ImageDraw

from kowiki.agent import canvas, definition, dsh, instances
from kowiki.agent.evidence import Inputs
from kowiki.agent.runtime import Run, parse
from kowiki.agent.tools import Ledger
from kowiki.builder import service
from kowiki.quality import cli as quality_cli
from kowiki.quality import element_review, page_review
from kowiki.registry import digest
from kowiki.tests import agent_fixture as fixture
from kowiki.workspace import population
from kowiki.workspace.store import Forbidden, Store

PLAN = {"object": "business.loan", "table": "T1", "key": "A",
        "fields": {"out": {"label": "借出", "column": "B"}, "sum": {"label": "经手", "sum": ["B","C"]}},
        "views": [{"label": "借出与合计", "by": ["out", "sum"]}]}


class Populations(unittest.TestCase):
    def test_group_page_and_overlapping_judgment(self):
        raw = "id,n,m\n" + "".join(f"R{i},{i},1\n" for i in range(105))
        data = Inputs(definition.Files([("a.csv", raw.encode())], []))
        graph = {"objects": {"business.loan": {"label": "合同"}}}
        plan = {**PLAN, "views": [*PLAN["views"], {"label": "只按数量", "by": ["out"]}]}
        index = instances.build(data, graph, plan)
        row = list(index["entities"].values())[-1]
        group = row["groups"][1]
        facts = {"a": {"label":"查验", "scope":"样本", "judgment":{"decision":"d", "status":"unknown",
                          "targets": row["groups"], "outcome": "需确认"}}}
        record = population.selection(index, {"group": group}, facts)
        self.assertEqual(record["association"],{"individual":0,"groupOnly":1,"linked":1,"unlinked":104})
        self.assertEqual(population.selection(index, {"association":"linked"}, facts)["total"],1)
        self.assertEqual(population.selection(index, {"association":"unlinked"}, facts)["total"],104)
        self.assertEqual(population.selection(index, {"group":group,"association":"unlinked"},facts)["total"],0)
        view = record["population"]["views"][1]
        self.assertEqual((view["start"], len(view["groups"])), (100,5))
        self.assertIn(group, [v["id"] for v in view["groups"]])
        checks = record["rows"][0]["decisions"]
        self.assertEqual(len(checks), 1)
        self.assertEqual((checks[0]["scope"], checks[0]["via"]), ("样本",row["groups"]))
        self.assertTrue(checks[0]["pending"])
        self.assertEqual(population.selection(index, {"view":"1","groupStart":"100"})["population"]["views"][1],view)
        for args in ({"group":group, "view":0}, {"view":2}, {"groupStart":-1}, {"association":"other"}):
            with self.assertRaises(ValueError):
                population.selection(index, args)
        facts["a"]["judgment"]["targets"]=[row["id"],*row["groups"]]
        direct=population.selection(index, {"association":"linked"},facts)
        self.assertEqual(direct["association"],{"individual":1,"groupOnly":0,"linked":1,"unlinked":104})
        self.assertEqual(len(direct["rows"][0]["decisions"]),1)

    def test_typed_reply_does_not_need_a_duplicate_summary(self):
        files = definition.Files([("a.csv", b"key,count\nR,0\nS,2\n")], [])
        fields = {"quantity":{"label":"数量","type":"integer"},"ready":{"label":"已到","type":"boolean"}}
        graph = {"decisions":{"d":{"label":"核实交付","results":fields}}}
        ledger = Ledger(files,graph,"实例")
        ledger.record([{"id":"input","cell":"T1!B2"},{"id":"rows","sql":"SELECT A,B FROM T1"}])
        self.assertFalse(ledger.facts["rows"]["sample"]["partial"])
        self.assertEqual(len(ledger.facts["rows"]["sample"]["rows"]),2)
        base = {"id":"result","decision":"d","why":"依据交付清单","refs":["input"]}
        for result in ({"ready":None},{"quantity":"0"},{"unknown":2}):
            with self.assertRaises(ValueError):
                ledger.record([{**base,"results":result}])
        self.assertNotIn("result", ledger.facts)
        ledger.record([{**base,"results":{"quantity":0,"ready":False}}])
        self.assertEqual(ledger.facts["result"]["value"],"数量 0，已到 false")
        ledger.record([{**base,"id":"later","results":{"quantity":0,"ready":None}}])
        self.assertTrue(ledger.facts["later"]["pending"])

    def test_nulls_duplicates_joins_and_project_scope(self):
        raw = "合同,出,入\nC1,3,2\nC1,3,2\nC2,2,\nC3,1,0\nC3,5,0\n,3,5\n".encode()
        files = definition.Files([("a.csv", raw), ("b.csv", b"a,b\nX,C1\nX,C1\nC2,C2\n")], [])
        graph = {"objects": {"business.loan": {"label": "合同"}}}
        idx = instances.build(Inputs(files), graph, {**PLAN,"sources":{"T2":["A","B"]}})
        summary = instances.summary(idx)
        self.assertEqual((summary["total"],summary["duplicates"],summary["missingKeys"]), (3,2,1))
        self.assertEqual([v["matched"] for v in summary["sources"]], [1,2])
        self.assertEqual(summary["views"][0]["unclassified"], 2)
        self.assertEqual(instances.page(idx, query="c2")["rows"][0]["values"], ["2",None])
        row = instances.page(idx, limit=1)["rows"][0]
        self.assertEqual(row["links"], {"T2!B":[2,3]})
        self.assertEqual(row["values"], ["3",5])
        self.assertEqual(instances.find_groups(idx, ["3",5])["groups"][0]["id"],row["groups"][0])
        self.assertEqual(instances.find_groups(idx, ["unknown"])["groups"],[])
        self.assertEqual(instances.find_groups(idx, [], offset=1,limit=1)["total"],3)
        self.assertEqual(instances.page(idx,group=row["groups"][0])["total"], 1)
        self.assertEqual(instances.page(idx, offset=2)["rows"][0]["disputed"], ["out","sum"])
        for opts in ({"offset":-2},{"limit":101},{"group":"other"}):
            with self.assertRaises(ValueError):
                instances.page(idx, **opts)
        with self.assertRaises(ValueError):
            instances.targets(idx, ["not-in-this-project"])
        with self.assertRaises(ValueError):
            instances.build(Inputs(files), graph, {**PLAN,"key":"ZZ"})

    def test_suggest_better_key_without_implicitly_using_it(self):
        primary = "k\n" + "".join(f"A{i}\n" for i in range(10))
        other = "x,id\n" + "".join(f"X{i},A{i}\n" for i in range(10))
        data = Inputs(definition.Files([("main.csv",primary.encode()),("detail.csv",other.encode())], []))
        idx = instances.build(data, {"objects":{"record":{"label":"记录"}}},
                              {"table":"T1","key":"A","object":"record","sources":{"T2":["A"]}})
        self.assertEqual(idx["alternatives"][0]["column"], "B")
        self.assertEqual(idx["sources"][0]["matched"], 0)
        self.assertFalse(any(row["links"] for row in idx["entities"].values()))

    def test_explicit_coverage_not_inferred_from_text(self):
        doc={"name":"清单.txt","id":"R1"}
        data={"lines":["No.1 | 分类：领用"," 1、数量"," 2、签字","No.2 | 分类：退回"," 1、数量"]}
        q={"name":"数量","group":"领用","listed":True,"results":["d.count"]}
        d={"label":"领用记录","review":{"elements":[q]},"results":{"count":{"label":"数量","type":"integer"}}}
        graph={"decisions":{"d":d,"other":{"label":"退回签字","review":{"elements":[{**q,"name":"签字","listed":False}]}}}}
        fact={"label":"记录","object":"d","kind":"decision","pending":True,"judgment":{
            "decision":"d","results":{"count":0},"outcome":"待查","premises":"需复核"}}
        view={"facts":{"k":fact},"trace":{"p/title":{"direct":["k"],"path":["k"],"page":2},
                                         "p/other":{"direct":[],"path":["k"],"page":3}}}
        report=element_review.report(graph,view,documents=[(doc,data)])
        cat=report["catalog"]
        self.assertEqual((cat["total"],cat["mapped"],len(cat["additional"])),(3,1,1))
        self.assertEqual(cat["withValues"],1)
        self.assertEqual(report["counts"]["withValues"],1)
        self.assertEqual(report["counts"]["missing"],1)
        self.assertEqual(report["counts"]["pending"],1)
        row=report["decisions"][0]
        self.assertEqual(row["elements"][0]["values"][0]["value"],0)
        self.assertEqual((row["pages"],row["indirect"]),([2],[3]))
        for wrong in (True,2.5,"3"):
            with self.assertRaises(ValueError):
                instances.result_fields(d,"d",{"count":wrong})
        self.assertEqual(instances.result_fields(d,"d",{"d.count":None}),{"count":None})
        sheet={"tables":{"清单":[["分组","要素"],["领用","数量"],[None,"签字"],["退回","数量"]]}}
        self.assertEqual(element_review.inventory(graph["decisions"],[(doc,sheet)])["total"],3)

    def test_transport_is_exactly_one_unambiguous_message(self):
        msg=('<｜｜DSML｜｜ calls>\n<｜｜DSML｜｜ invoke name="record">'
             '<｜｜DSML｜｜ parameter name="items" string="false">[]</｜｜DSML｜｜ parameter>'
             '</｜｜DSML｜｜ invoke></｜｜DSML｜｜ calls>')
        self.assertEqual(parse(msg), {"tool":"record","items":[]})
        for invalid in (msg+msg, "remark"+msg, msg+"{}", msg.replace("items","tool")):
            with self.assertRaises(ValueError):
                parse(invalid)


class ExecutionParity(unittest.TestCase):
    def test_frozen_trial_matches_standalone_and_keeps_project_private(self):
        x=fixture.Sandbox()
        self.addCleanup(x.doCleanups)
        x.setUp()
        x.approve_definition()
        spec=json.loads(x.download_agent("trialJson"))
        def model(prompt, *, timeout=None):
            body=json.loads(prompt.split(fixture.MARK,1)[1])
            events=body["events"]
            if not events:
                request={"tool":"instances","plan":{**PLAN,"bindings":{"business.loan.qty":"B"}}}
            elif events[-1]["tool"]=="instances":
                group=events[-1]["result"]["views"][0]["groups"][0]["id"]
                body["events"]=[]
                request=fixture.task(fixture.MARK+json.dumps(body))
                request["items"][-1]["targets"]=[group]
                request["items"][-1]["scope"]="已选经手量"
            else:
                request=fixture.task(prompt)
            raw=json.dumps(request)
            return raw, {"driver":"fixture", "input_sha256":digest(prompt.encode()),"output_sha256":digest(raw.encode())}
        with patch.object(dsh,"run",model):
            x.edit("trial",scope="分组试算",consent=True)
            state=x.load()
            inputs=state["attempts"][-1]["inputs"]
            run=Run(spec,[(d["name"],x.store.blob(state["id"],d["sha"])) for d in inputs],
                    "分组试算",pin=spec["digest"],allow_trial=True)
            local=run.drive_flash()
        def get(op,**args):
            return service.get(x.store,{"op":op,"id":state["id"],**args},x.expert,False)
        trial=get("trialOverview")
        separate=element_review.report(spec["graph"],canvas.resolve(local["project"]))
        self.assertEqual(trial["counts"],separate["counts"])
        self.assertEqual(trial["counts"]["targeted"],1)
        self.assertEqual(trial["targets"][trial["decisions"][0]["targets"][0]]["count"],1)
        self.assertEqual(trial["decisions"][0]["cases"],separate["decisions"][0]["cases"])
        self.assertEqual(trial["inputDocuments"]["in1@1"], inputs[0]["id"])
        self.assertEqual({v["sourceTag"] for v in trial["population"]["tables"].values()}, {"一线输入"})
        self.assertEqual(trial["population"]["total"],2)
        members=get("trialInstances",key=trial["trial"])["rows"]
        self.assertEqual([len(v["decisions"]) for v in members],[1,0])
        self.assertEqual(get("trialInstances",query="R2")["total"],1)
        detail=get("trialInstances",key=trial["trial"],entity=members[1]["id"])["detail"]
        self.assertEqual(next(f["value"] for f in detail["fields"] if f["path"]=="business.loan.qty"),3)
        self.assertFalse(detail["historical"])
        from zipfile import ZipFile

        from kowiki.builder.runs import trial_receipt
        with ZipFile(BytesIO(trial_receipt(x.store,state,state["attempts"][-1],archive=True))) as zipped:
            self.assertEqual(json.loads(zipped.read("instance-values.json")),local["instanceData"])
        self.assertEqual(get("trialPages")["pages"][0]["semantic"],"extra")
        with self.assertRaises(ValueError):
            get("trialPages",key="wrong")
        with self.assertRaises(ValueError):
            get("trialPages",original="unrelated")
        with self.assertRaises(ValueError):
            get("trialInstances",rev=0)
        with self.assertRaises((Forbidden,ValueError)):
            service.get(x.store,{"id":state["id"],"op":"trialOverview"},x.store.session_actor(x.user_session),False)
        with self.assertRaises(ValueError):
            x.edit("trialVision",key=trial["trial"],confirm=False)
        self.assertEqual(x.load()["rev"],state["rev"])
        row = next(iter(run.ledger.instances["entities"].values()))
        a = population.selection(run.ledger.instances,{"group":row["groups"][0]},run.ledger.facts)
        self.assertEqual(a["total"],1)
        self.assertFalse(run.ledger.instances["entities"][row["id"]].get("decisions"))


class Meaning(unittest.TestCase):
    def test_attach_rendered_images_only_to_matching_owner_and_deck(self):
        with tempfile.TemporaryDirectory() as directory:
            store = Store(Path(directory))
            pptx = Path(directory)/"frozen.pptx"
            from pptx import Presentation
            p = Presentation()
            p.slides.add_slide(p.slide_layouts[6])
            p.save(pptx)
            store.put("team1", pptx.read_bytes())
            pics = Path(directory)/"pics"
            pics.mkdir()
            args = quality_cli.arguments().parse_args([
                "attach-images","--dir",directory,"--id","team1","--pptx",str(pptx),"--images",str(pics)])
            with self.assertRaises(ValueError):
                quality_cli.execute(args)
            Image.new("RGB",(160,90),"white").save(pics/"page-1.png")
            self.assertEqual(quality_cli.execute(args)["pages"],1)
            args.id = "team2"
            with self.assertRaises(ValueError):
                quality_cli.execute(args)
            self.assertFalse(store.folder(args.id).exists())

    def test_unmatched_review_keeps_hash_and_does_not_promote_candidate(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory))
            def picture(color):
                b=BytesIO()
                Image.new("RGB",(90,50),color).save(b,format="PNG")
                return store.put("a",b.getvalue())
            gold=picture("white")
            actual=picture("blue")
            def pairs():
                return [{"gold":{"number":1,"image":gold},"actual":None,"score":0},
                        {"gold":None,"actual":{"number":1,"image":actual},"score":0}]
            seen=[]
            @contextmanager
            def fake():
                def ask(images, task, *args):
                    seen.append(len(images))
                    if len(images)==2:
                        return json.dumps({"reference":"标题", "actual":"标题", "verdict":"一致","reason":"读数相同"})
                    return "单页意见"
                yield ask
            opts={"factory":fake,"model":{"model":"test-model"}}
            doc=[{"title":"库存对照","items":[]}]
            for _ in range(2):
                rows=pairs()
                report=page_review.review_pairs(store,"a",rows,doc,doc,run=True,**opts)
                self.assertEqual(report["matched"],0)
                self.assertIsNone(report["matchedScore"])
                self.assertEqual(report["semantic"],{"missing":1,"extra":1})
                self.assertIsNone(rows[0]["actual"])
                self.assertEqual(rows[0]["alternative"]["semantic"],"review")
                self.assertEqual(rows[1]["multimodal"]["actual"],actual)
                self.assertEqual(rows[1]["multimodal"]["observation"],"单页意见")
            self.assertEqual(seen,[1,2])
            rows=pairs()
            page_review.review_pairs(store,"a",rows,doc,doc,inspect=(1,1))
            self.assertTrue(rows[0]["alternative"]["manual"])
            with self.assertRaises(ValueError):
                page_review.review_pairs(store,"a",pairs(),doc,doc,inspect=(1,2))
            other = {"model": "new-reader"}
            report=page_review.review_pairs(store,"a",pairs(),doc,doc,model=other)
            self.assertEqual(report["comparisons"],0)
            rows=pairs()
            single=page_review.review_pairs(store,"a",rows,doc,doc,model=other,factory=fake,run=True,inspect=(1,1))
            self.assertEqual((single["modelPages"], single["comparisons"]), (1,1))
            self.assertIsNone(rows[1]["multimodal"])
            self.assertEqual(rows[0]["alternative"]["multimodal"]["model"],other)
            self.assertEqual(seen,[1,2,2])
            rows=pairs()
            page_review.review_pairs(store,"a",rows,doc,doc,**opts)
            self.assertEqual(rows[0]["alternative"]["multimodal"]["model"],opts["model"])

    def test_grid_disappearing_across_different_layouts(self):
        matrix = {"items": [{"kind":"text","text":f"{i} {j}", "box":[.05+i*.12,.1+j*.08,.09,.04]}
                            for i in range(4) for j in range(7)]}
        slide = {"items":[{"kind":"text","text":"摘要","box":[.08,.1,.5,.2]}]}
        alternate = {"items":[{"kind":"table","text":"另排表格","cells":[{}]*20,"box":[.1,.3,.75,.6]}]}
        self.assertEqual(page_review.local_checks(matrix,slide)[0]["kind"],"tabular")
        self.assertFalse(page_review.local_checks(matrix,alternate))
        self.assertFalse(page_review.local_checks({"items":matrix["items"][:7]},slide))
        self.assertEqual(page_review.local_checks(alternate,slide)[0]["kind"],"tabular")

    def test_swaps_and_missing_drawing_have_independent_findings(self):
        def slide(labels, graphics=6):
            return {"items":[{"kind":"text","text":s,"box":[i*.3,0,.2,.1]} for i,s in enumerate(labels)]
                    +[{"kind":"shape","text":"","box":[.05*i,.3,.03,.1]} for i in range(graphics)]}
        ref=slide(["借出 2","归还 1"])
        for expected,other in (("quantity",slide(["借出 1","归还 2"])),("position",slide(["归还 1","借出 2"])),
                               ("graphics",slide(["借出 2","归还 1"],0))):
            self.assertEqual(page_review.local_checks(ref,other)[0]["kind"],expected)
        self.assertEqual(page_review.local_checks(ref,ref),[])

    def test_model_blind_to_file_names_and_no_default_pass(self):
        with tempfile.TemporaryDirectory() as directory:
            store=Store(Path(directory))
            def make(color):
                im=Image.new("RGB",(600,350),"white")
                ImageDraw.Draw(im).rectangle((80,80,125,111),fill=color)
                b=BytesIO()
                im.save(b,format="PNG")
                return store.put("a",b.getvalue())
            src=make("black")
            row={"gold":{"number":1,"image":src},"actual":{"number":1,"image":make("green")}}
            pages=[{"items":[]}]
            self.assertEqual(page_review.assess(store,"a",[row],pages,pages),{"unmeasured":1})
            calls=[]
            @contextmanager
            def fake():
                def infer(images, task, *args):
                    calls.append(len(images))
                    if len(images)==2:
                        return json.dumps(dict(reference="同版式",actual="同版式",verdict="一致",reason="未见整体差异"))
                    return "甲1 乙2" if len(calls)==2 else "甲2 乙1"
                yield infer
            with patch.object(page_review.vision_model,"identity",return_value=None):
                with self.assertRaisesRegex(ValueError,"尚未配置"):
                    page_review.execute(store,"a",[row])
            opts={"factory":fake,"model":{"model":"synthetic"}}
            for _ in range(2):
                page_review.execute(store,"a",[row],**opts)
            self.assertEqual(calls,[2,1,1])
            self.assertEqual(page_review.assess(store,"a",[row],pages,pages),{"different":1})
            self.assertEqual(row["multimodal"]["whole"]["verdict"],"same")
            row["actual"]["image"]=make("blue")
            self.assertEqual(page_review.assess(store,"a",[row],pages,pages),{"unmeasured":1})
            self.assertIsNone(row["multimodal"])
            with self.assertRaisesRegex(ValueError,"登记"):
                page_review.execute(store,"a",[{"gold":{},"actual":{"number":1}}],**opts)
            raw=store.blob("a",src)
            self.assertEqual(page_review.judge(lambda *_:"不符合格式",raw,raw)["verdict"],"review")
