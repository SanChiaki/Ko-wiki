/* Exercise the actual developer workflow. The only examiner in this isolated study is synthetic. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { checkResponses, signIn } = require('./browser_accounts.cjs');

const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import json, sys, threading
from kowiki.tests.test_evolution_builder import Builder
from kowiki.tests.test_growth import TEAM
from kowiki.tests.studio_accounts import account
from kowiki.studio.server import Server
fixture = Builder()
try:
    fixture.setUp()
    x = fixture.f
    user = account(x.store,'核对人','developer',[TEAM])
    http = Server(x.store)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    print(json.dumps([http.server_port,user,x.meta["id"]]))
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
finally:
    fixture.doCleanups()
`], {stdio:['pipe','pipe','inherit']});

let browser,page;
const errors=[];
async function main(){
  const [line] = await once(createInterface({input:server.stdout}), 'line');
  const [port,user,id] = JSON.parse(line);
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  page = await browser.newPage({viewport:{width:1440,height:900}});
  page.setDefaultTimeout(9500);
  page.on('pageerror', err=>errors.push(err.message));
  checkResponses(page,errors);
  const root = `http://127.0.0.1:${port}/?agent=${id}#work/knowledge`;
  const panel=page.locator('.ev-home');
  const dialog=page.locator('dialog.ev-dialog[open]');
  const row=state=>panel.locator('[data-ev='+state+']');
  const submit=async (key,name)=>{
    const form=page.locator('dialog[open] form[data-form='+key+']');
    if(name) await form.locator('[name=why]').fill(name);
    await form.locator('input[type=checkbox]').check();
    await form.locator('button.primary[type=submit]').click();
    await page.locator('body:not([aria-busy=true])').waitFor();
  };
  await page.goto(root);
  await signIn(page,user);
  await panel.waitFor();
  assert.match(await panel.innerText(),/1 组待复核/);
  const changeCount=()=>panel.locator('.ev-counts tbody tr').filter({hasText:'对象'}).locator('td').allTextContents();
  assert.deepEqual(await changeCount(),['0','1','0','0','0']);
  assert.match(await row('pending').innerText(),/修改对象 · 租约 → 合同凭证/);
  await row('pending').getByText('查看提案').click();
  await dialog.waitFor();
  assert.match(await dialog.innerText(),/合同凭证/);
  assert.match(await dialog.innerText(),/签收凭证必须留存/);
  assert.equal(await dialog.getByText('整组合入草稿').count(),0);
  await submit('replayEvolution');
  await dialog.getByText('回放未发现退化',{exact:true}).waitFor();
  await dialog.locator('.ev-run summary').click();
  assert.match(await dialog.locator('.ev-run').innerText(),/一致 2 → 一致 2/);
  assert.match(await dialog.locator('.ev-run').innerText(),/实测字段/);
  await dialog.getByText('逐案核对原文和作答').click();
  await dialog.locator('.ev-cases article').waitFor();
  const evidence=await dialog.locator('.ev-cases').innerText();
  assert.match(evidence,/归还5件/);
  assert.match(evidence,/存量共8件/);
  assert.match(evidence,/候选　一致 · 3/);
  assert.equal(await dialog.locator('.ev-cases [data-act=readQuote]').count(),3);
  assert.equal(await dialog.evaluate(el=>el.scrollWidth<=el.clientWidth+2),true);
  await submit('reviewEvolution','归属与留存依据已核实');
  await panel.getByText(/0 组待复核/).waitFor();
  await panel.locator('details summary').click();
  assert.deepEqual(await changeCount(),['0','1','0','0','0']);
  assert.match(await row('merge').innerText(),/修改对象 · 租约 → 合同凭证/);
  await row('merge').getByText('查看提案').click();
  await dialog.getByText('归属与留存依据已核实',{exact:true}).waitFor();
  assert.equal(await dialog.locator('form').count(),0);
  await page.keyboard.press('Escape');
  await row('stale').getByText('查看提案').click();
  assert.match(await dialog.innerText(),/本体已变化/);
  assert.equal(await dialog.locator('[data-form=replayEvolution]').count(),0);
  await page.keyboard.press('Escape');
  await panel.getByText('复查已有知识').click();
  await submit('proposeEvolution');
  await row('pending').getByText('查看提案').click();
  assert.match(await dialog.innerText(),/签收回单/);
  await submit('replayEvolution');
  await dialog.getByText('仅结构验证',{exact:true}).waitFor();
  const review = dialog.locator('form[data-form=reviewEvolution]');
  await review.locator('[name=why]').fill('暂不新增');
  await review.locator('[name=confirmed]').check();
  await review.getByText('拒绝提案').click();
  await panel.getByText(/0 组待复核/).waitFor();
  await panel.locator('details summary').click();
  await row('dismiss').waitFor();
  await page.goto(root.replace('#work/knowledge','#work'));
  await page.locator('#job-rail [data-arg="2"]').first().click();
  await page.locator('.lp-topic').filter({hasText:'归还管理'}).waitFor();
  await page.locator('[data-act=dnToggle]').click();
  await page.locator('.dn-object:visible').filter({hasText:'合同凭证'}).first().click();
  await page.locator('[data-act=map-proof]').first().click();
  assert.match(await page.locator('dialog[open]').last().innerText(),/签收凭证必须留存/);
  assert.deepEqual(errors,[]);
  console.log('OK ontology evolution draft, receipt, stale edit and rescan');
}
main().catch(async err=>{
  console.error(err,errors);
  if(page)console.error((await page.locator('body').innerText()).slice(-1300));
  process.exitCode=1;
}).finally(async ()=>{
  await browser?.close();
  server.stdin.end('\n');
});
