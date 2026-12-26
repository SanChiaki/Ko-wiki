/* Synthetic images and a fixed model transcript. The selected files travel through real Studio requests. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import base64,json,os,sys,tempfile,threading
from kowiki.agent import dsh
from kowiki.workspace import applications
from kowiki.workspace.store import Actor, Store
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_multimodal_study import bitmap,Reader
from kowiki.tests.test_complete_study import answer
from kowiki.agent.authoring import reading
from kowiki.tests.test_growth import TABLE, TEAM
from kowiki.studio.server import Server
from kowiki.builder import service
from unittest.mock import patch

os.environ.update(KOWIKI_MODEL_PROVIDER="dsh",KOWIKI_BUILDER_MODEL_TEAMS=TEAM,KOWIKI_STUDY_WORKERS="3")
allow_zoom = threading.Event()
class StudyReader(Reader):
    def __call__(self,prompt,**kw):
        if len(kw.get("images", ())) == 2:
            assert allow_zoom.wait(25), "expected in-progress reading coverage"
        if reading.READ in prompt:
            entries=json.loads(prompt.split("\\n材料\\n")[1])["passages"]
            last=next(reversed(entries))
            quote=entries[last]["text"][-32:]
            kind="exception" if "冻结" in quote else "fact"
            return answer(prompt,{"summary":"逐项核实","points":[{"id":int(last),"quote":quote,
                "kind":kind, "finding":"核对约定及暂停条件"}]})
        return super().__call__(prompt,**kw)
reader=StudyReader()
with tempfile.TemporaryDirectory() as td, applications.Registry(examples=False).activate(), patch.object(dsh,'available',return_value=True), patch.object(dsh,'run',reader):
    store=Store(td)
    user=account(store,'开发者','developer',[TEAM])
    actor=Actor('开发者','developer',(TEAM,))
    def post(op,**kw):
        return service.write(store,dict(op=op,**kw),actor,False,lambda:actor)
    meta=post('create',mode='grow',name='凭证核对',team=TEAM)
    meta=post('contract',**meta,deliver='逐笔核对凭证')
    text="签收后归还。"*9000+"遇到冻结时暂停登记。"
    for name, body in [('核对手册',text),('分支规则','分批借出需按批次核实'),('通用规则','缺失签收记录需补核')]:
        meta=post('upload',**meta,use='guide',name=name+'.txt',scope='借还',edition='1',authorized=True,
                  data=base64.b64encode(body.encode()).decode())
    with Server(store) as http:
        payload=[base64.b64encode(bitmap(color=c)).decode() for c in ('blue','green')]
        print(json.dumps([http.server_port,user,meta["id"],TABLE,*payload]))
        threading.Thread(target=http.serve_forever,daemon=True).start()
        sys.stdin.readline()
        allow_zoom.set()
        sys.stdin.readline()
        http.shutdown()
`], {stdio:['pipe','pipe','inherit']});

let browser, page;
const errors = [];
async function main() {
  const line = (await once(createInterface({input:server.stdout}), 'line'))[0];
  const [port, user, id, table, past, addition] = JSON.parse(line);
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  page = await browser.newPage({viewport:{width:1440, height:960}});
  page.setDefaultTimeout(12500);
  page.on('pageerror', err=>errors.push(err.message));
  checkResponses(page,errors);
  const click = action=>page.locator(`[data-act="${action}"]:visible`).first().click();
  const field = name=>page.locator(`dialog[open] [name="${name}"]`);
  const submit = async form=>{
    await page.locator(`form[data-form="${form}"] button[type=submit]`).click();
    await page.locator('body:not([aria-busy=true])').waitFor({timeout:150000});
  };
  const pic = (name,data)=>({name,mimeType:'image/png',buffer:Buffer.from(data,'base64')});
  await page.goto(`http://127.0.0.1:${port}/?agent=${id}#work`);
  await signIn(page,user);
  await page.locator('[data-act=upload][data-arg=past]').first().click();
  await field('case').fill('甲');
  await field('edition').fill('1');
  await field('files').setInputFiles([{name:'输入.csv', mimeType:'text/csv', buffer:Buffer.from(table)},pic('历史凭证.png',past)]);
  await field('purpose1').selectOption('pastOut');
  await field('authorized').check();
  await submit('upload');
  await click('askGrowth');
  await field('authorized').check();
  assert.equal(await field('allowImages').isChecked(),false);
  assert.notEqual(await field('allowImages').getAttribute('required'),null);
  await field('allowImages').check();
  const learning = submit('continueGrowth');
  try {
    await page.locator('#progress span').filter({hasText:'已通读 4 / 5 份 · 已检查 0 / 1 图 · 当前并发 1 / 3'}).waitFor();
  } finally {
    server.stdin.write('continue\n');
  }
  await learning;
  const coverage = page.locator('.study-coverage');
  await coverage.locator(':scope > summary').click();
  assert.match(await coverage.innerText(),/5 \/ 5 份/);
  await coverage.locator('.study-file').filter({hasText:'核对手册.txt'}).locator('[data-act=studyFindings]').click();
  const note = page.locator('dialog[open] .study-figure').first();
  assert.match(await note.innerText(),/遇到冻结时暂停登记/);
  await note.locator('[data-act=readQuote]').click();
  assert.match(await page.locator('dialog[open] .doc-body').innerText(),/遇到冻结时暂停登记/);
  await page.keyboard.press('Escape');
  await coverage.locator('.study-file details > summary').click();
  await coverage.locator('[data-act=readQuote]').click();
  assert.match(await page.locator('.study-inspect').innerText(), /三件未归还/);
  assert.equal(await page.locator('.study-inspect img').count(),2);
  await page.keyboard.press('Escape');
  const files = [pic('补充材料.png',addition)];
  const count = Number(process.env.KOWIKI_TEST_MANY || 3);
  for(let i=1;i<count;i++) files.push({name:`补充条款${i}.txt`,mimeType:'text/plain',buffer:Buffer.from(`第${i}份资料：未签收时保留疑点。`)});
  await click('addKnowledge');
  await field('attachment').setInputFiles(files);
  await field('authorized').check();
  await field('allowImages').check();
  let active=0, peak=0;
  const study = r=>r.method()==='POST' && r.url().endsWith('/builder') && r.postDataJSON().op==='addKnowledge';
  page.on('request',r=>{if(study(r)){active++; peak=Math.max(peak,active);}});
  page.on('response',r=>{if(study(r.request())) active--;});
  await submit('newKnowledge');
  await page.locator('.ki-result[open]').waitFor();
  assert.equal(await page.locator('.ki-result').count(),count);
  assert.ok(peak > 1 && peak <= 3);
  const extra=page.locator('.ki-result[open]');
  await extra.locator('details > summary').first().click();
  await extra.locator('.study-figure [data-act=readQuote]').first().click();
  assert.match(await page.locator('.study-inspect').innerText(),/凭证/);
  await page.locator('.study-inspect img').evaluateAll(images=>Promise.all(images.map(image=>image.decode())));
  assert.deepEqual(errors,[]);
  console.log('OK full study, approved image and crop, concurrent files',count, 'peak',peak);
}
main().catch(async error=>{
  console.error(error,errors);
  if(page) console.error((await page.locator('body').innerText()).slice(-790));
  process.exitCode=1;
}).finally(async()=>{await browser?.close();server.stdin.end();});
