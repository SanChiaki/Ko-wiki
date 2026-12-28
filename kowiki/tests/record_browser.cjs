/* A real local Studio, a synthetic model transport and no external calls. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import json, threading, sys
from unittest.mock import patch
from kowiki.agent import dsh
from kowiki.tests.test_record_learning import builder, row_calls
from kowiki.tests.test_growth import TEAM
from kowiki.tests.studio_accounts import account
from kowiki.studio.server import Server
x = builder()
try:
    x.answer(trial=True)
    delivery = row_calls()
    def transport(prompt, *, timeout):
        if '"worksheet":{"mode":"rows"' in prompt:
            return delivery(prompt)
        return x.fake(prompt, timeout=timeout)
    x.enterContext(patch.object(dsh, "run", transport))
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
  await page.goto('http://127.0.0.1:' + port + '/?agent=' + id + '#work');
  await signIn(page, user);
  await page.locator('[data-act=workPane][data-arg=learn]:visible').first().click();
  const panel = page.locator('section.card:visible').filter({has: page.getByRole('heading', {name: '历史结果复算'})}).last();
  await panel.waitFor();
  assert.match(await panel.innerText(), /逐项吻合 4 行，共 4 个结果/);
  assert.match(await panel.innerText(), /独立验收/);
  assert.doesNotMatch(await panel.innerText(), /R0[1-4]|原话|私有纪要/);
  await click('askGrowth');
  await field('authorized').check();
  await submit('continueGrowth');
  await panel.getByText('访谈后候选', {exact:true}).first().waitFor();
  assert.equal(await panel.locator('article').count(), 2);
  await page.reload();
  await page.locator('[data-act=workPane][data-arg=learn]:visible').first().click();
  await panel.getByText('访谈后候选', {exact:true}).first().waitFor();
  assert.equal(await panel.locator('article').count(), 2);
  await click('compareRecords');
  const method = page.locator('[data-panel=record-method]');
  await method.locator('summary').click();
  assert.match(await method.innerText(), /缺口.*借出.*归还/);
  assert.doesNotMatch(await method.innerText(), /R0[1-4]|私有纪要/);
  await method.locator('summary').click();
  const review = page.locator('[data-panel=record-review]');
  await review.locator('summary').click();
  assert.match(await review.innerText(), /专家裁定/);
  assert.match(await review.innerText(), /已改动.*方法/);
  assert.doesNotMatch(await review.innerText(), /R0[1-4]|私有纪要/);
  await review.locator('summary').click();
  await field('source').fill('租约,借出,归还,轮次\nP91,9,2,乙\nP92,7,7,甲');
  await field('delivery').fill(JSON.stringify({rows:[
    {'租约':'P92','节余':0,'附注':'未核对文字'}, {'租约':'P91','节余':5,'附注':'说明'}
  ]}));
  await field('mapping').fill(JSON.stringify({'缺口':'节余'}));
  await submit('checkRecords');
  const outcome = page.locator('[data-panel=record-check]');
  await outcome.waitFor();
  assert.match(await outcome.innerText(), /共 2 行，一致 1 行，有差异 1 行，未覆盖 0 行/);
  assert.match(await outcome.innerText(), /P91/);
  assert.match(await outcome.innerText(), /推导 7.*成品 5/);
  assert.match(await outcome.innerText(), /未核对的列.*附注/);
  await page.reload();
  await page.locator('[data-act=workPane][data-arg=draft]:visible').first().click();
  const form = page.locator('[data-form=hTalk]');
  const mode = form.locator('[name=rowStudy]');
  assert.equal(await mode.isChecked(), false);
  await page.locator('#h-attachments').setInputFiles({name:'当期.csv',mimeType:'text/csv',
    buffer:Buffer.from('租约,借出,归还,轮次\nP91,9,2,乙\nP92,7,7,甲')});
  await mode.check();
  await form.locator('[name=columns]').fill('租约、缺口');
  await form.locator('[name=text]').fill('请按租约计算并核对工作表。');
  await submit('hTalk');
  await page.locator('.h-artwork').waitFor();
  assert.match(await page.locator('.h-locked').innerText(), /逐行试算.*访谈后/);
  const [download] = await Promise.all([page.waitForEvent('download'),click('hDownload')]);
  assert.match(download.suggestedFilename(), /\.xlsx$/);
  assert.equal(require('node:fs').readFileSync(await download.path()).subarray(0,2).toString(),'PK');
  assert.equal(await page.locator('[data-act=hRecordTrial]').count(), 0);
  const sharing = '[data-act=shareRun],[data-act=hOffer],[data-act=withdrawRun]';
  assert.equal(await page.locator(sharing).count(), 0);
  await page.locator('#h-art .art [data-id="gridr2c1"]').click();
  assert.match(await page.locator('#h-art .rv-head').innerText(), /依据待核/);
  await page.locator('[data-act=workPane][data-arg=runs]:visible').first().click();
  await page.locator('.rh-row').filter({hasText:'仅自己'}).click();
  await page.locator('#rh-art .art').first().waitFor();
  assert.equal(await page.locator(sharing).count(), 0);
  assert.match(await page.locator('.rh-notice').innerText(), /逐行试算/);
  await page.locator('#rh-art .art [data-id="gridr2c0"]').click();
  assert.match(await page.locator('#rh-art .rv-head').innerText(), /原文可查/);
  await page.locator('#rh-art .art [data-id="gridr2c1"]').click();
  const trace = page.locator('#rh-art .mini-trace');
  assert.match(await trace.locator('.rv-head').innerText(), /依据待核/);
  assert.equal(await trace.locator('.rv-value').innerText(), '0');
  assert.match(await trace.innerText(), /B3/);
  assert.match(await trace.innerText(), /C3/);
  assert.deepEqual(errors, []);
  console.log('OK paired records, persisted trial only');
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
