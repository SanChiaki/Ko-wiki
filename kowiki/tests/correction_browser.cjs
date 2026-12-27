/* A real local Studio, a synthetic model transport and no external calls. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import json, threading, sys
from kowiki.tests.test_corrections import BuilderTest
from kowiki.tests.test_growth import TEAM
from kowiki.tests.studio_accounts import account
from kowiki.studio.server import Server
x = BuilderTest()
try:
    x.setUp()
    x.answer(trial=True)
    user = account(x.store, '合成复核', 'developer', [TEAM])
    http = Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port, user, x.meta['id']]))
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`], {stdio:['pipe','pipe','inherit']});

let browser, page;
const ended = once(server, 'exit');
async function run() {
  const lines = createInterface({input:server.stdout});
  const [line] = await Promise.race([once(lines,'line'),ended.then(()=>{throw Error('test server failed')})]);
  const [port, user, id] = JSON.parse(line);
  const errors = [];
  browser = await chromium.launch({headless:true,executablePath:process.env.CHROMIUM_PATH || undefined});
  page = await browser.newPage({viewport:{width:1440,height:930}});
  page.setDefaultTimeout(6900);
  page.on('pageerror', e => errors.push(e.message));
  checkResponses(page, errors);
  const click = act => page.locator('[data-act="' + act + '"]:visible').first().click();
  const field = name => page.locator('dialog[open] [name="' + name + '"]:visible').first();
  const submit = name => page.locator('[data-form="' + name + '"] [type=submit]').first().click();
  const step = n => page.locator('#job-rail [data-arg="' + n + '"]').click();
  await page.goto('http://127.0.0.1:' + port + '/?agent=' + id + '#work');
  await signIn(page, user);
  await page.locator('[data-act=workPane][data-arg=learn]:visible').first().click();
  await click('askGrowth');
  await field('authorized').check();
  await submit('continueGrowth');
  const panel = page.locator('[data-panel=corrections]:visible').first();
  await panel.waitFor();
  assert.match(await panel.innerText(), /已修正 1.*保持正确 1/);
  assert.match(await panel.innerText(), /仅限本轮试验/);
  await panel.locator('summary').first().click();
  assert.match(await panel.innerText(), /按三件分界/);
  assert.match(await panel.innerText(), /修订前/);
  await click('changeCase');
  await field('value-0-0').fill('"复核请求"');
  await field('why').fill('合成负例，验证不允许跳过错误');
  await field('confirmed').check();
  await submit('amendCorrections');
  await panel.getByText('待复测',{exact:true}).waitFor();
  await click('repeatCases');
  await field('authorized').check();
  await submit('retestCorrections');
  await panel.getByText('未通过',{exact:true}).waitFor();
  assert.equal(await page.locator('[data-act=confirmCases]').count(),0);
  await click('changeCase');
  await field('value-0-0').fill('"免查"');
  await field('why').fill('复核原答后更正预期');
  await field('confirmed').check();
  await submit('amendCorrections');
  await panel.getByText('待复测',{exact:true}).waitFor();
  await click('repeatCases');
  await field('authorized').check();
  await submit('retestCorrections');
  await click('confirmCases');
  await field('why').fill('核实条件、例外与原答');
  await field('confirmed').check();
  await submit('reviewCorrections');
  await panel.getByText('已核对',{exact:true}).waitFor();
  await step(4);
  await page.locator('[data-act=criteria][data-arg=probes]:visible').first().click();
  for (const [axis,label] of [['calculation','复算'],['constraint','约束'],['decision','取舍'],['consistency','对照']]) {
    await field('label').fill(label);
    await field('testKind').selectOption('business');
    await field('axis').selectOption(axis);
    await field('fact').fill(axis === 'consistency' ? 'decision' : axis);
    if (axis === 'consistency') await field('other').fill('result');
    else await field('reference').fill('7');
    await submit('rule');
    await page.locator('#rules-list').getByText(label,{exact:true}).first().waitFor();
  }
  assert.equal(await page.locator('#criteria-count').innerText(),'4');
  await click('save-rules');
  await page.locator('#save-rules').waitFor({state:'hidden'});
  await page.locator('[data-act=criteria][data-arg=probes]:visible').first().click();
  await page.locator('#criteria-count').getByText('4',{exact:true}).waitFor();
  assert.match(await page.locator('#rules-list').innerText(), /交付一致/);
  assert.deepEqual(errors, []);
  console.log('OK paired corrections, reviewed amendments, sealed business checks');
}
run().catch(async err => {
  console.error(err);
  if (page) console.error((await page.locator('body').innerText()).slice(-920));
  process.exitCode=1;
}).finally(async () => {
  if (browser) await browser.close();
  server.stdin.end('\n');
  await ended;
});
