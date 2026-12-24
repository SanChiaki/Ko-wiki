/* Desktop exercise using synthetic native Office documents only. */
const assert = require('node:assert/strict');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { spawn } = require('node:child_process');
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');

const host = spawn(
  process.env.PYTHON || 'python3',
  [
    '-u',
    '-c',
    `
from tempfile import TemporaryDirectory
from threading import Thread
from io import StringIO
from contextlib import redirect_stdout
import sys,json,base64
from pptx import Presentation
from kowiki.tests.test_native_inputs import binary,page,grid
from kowiki.tests.test_adaptive_delivery import Adaptive,TableRun,TABLE
from kowiki.studio import server,applications
from kowiki.studio.store import Store
from kowiki.tests.studio_accounts import account
from kowiki.adaptive import author,pages,case_audit

with TemporaryDirectory() as td, applications.Registry(examples=False).activate():
    store=Store(td)
    obj=Adaptive()
    with redirect_stdout(StringIO()):
        obj.setUp()
        obj.s.invoke=TableRun()
        deck=Presentation()
        frame=grid(page(deck,"租约"),[v.split(',') for v in TABLE.splitlines()])
        s,p=author.replay(obj.s,"revised",files=[("供核对.pptx",binary(deck))])
        author.produce(s,p,preferences={"formats":["xlsx","pptx","docx"]})
        pages.attach(store,p,s)
        s.put("fieldReview", {
            "changes":[{"label":"签收数量",
                        "before":{"table":"T1","column":"C","role":"primary","reason":"总量"},
                        "after":{"table":"T1","column":"B","role":"primary","reason":"按签收明细交叉核对"}}],
            "warnings":["需复核计量单位"],
            "observed":[{"detail":"T2","columns":[{"table":"T1","column":"B","label":"签收","equal":4,"numeric":5}]}],
            "sampleLimit":2000
        })
        case_audit.register(store,p,s)
        store.create(p)
        user=account(store,"使用人","user",[p["id"]])
        layout=Presentation()
        grid(page(layout,"固定标题"),[["参考","清空"],["保留","将被替换"]])
    http=server.Server(store)
    print(json.dumps([http.server_port,user,base64.b64encode(binary(layout)).decode()]))
    Thread(target=http.serve_forever,daemon=True).start()
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
    obj.doCleanups()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] }
);
let page, browser;
const errors = [];
async function main() {
  const [port, user, ppt] = JSON.parse((await once(createInterface({ input: host.stdout }), 'line'))[0]);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  page = await browser.newPage({ viewport: { width: 1440, height: 930 } });
  page.on('pageerror', (err) => errors.push(err.message));
  checkResponses(page, errors);
  const click = async (act, arg = '') =>
    page
      .locator('[data-act="' + act + '"]' + arg + ':visible')
      .first()
      .click();
  page.setDefaultTimeout(7000);
  await page.goto('http://127.0.0.1:' + port);
  await signIn(page, user);
  await page.locator('#drawing').waitFor();
  assert.equal(await page.locator('[data-act=generate]').count(), 0);
  await click('replaceInputs');
  assert.match(await page.locator('dialog[open]').innerText(), /候选试做/);
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('.rail a[href="#dora"], .rail a[href="#report"]').count(), 0);
  await click('work-open');
  const review = page.locator('dialog[open] .kw-binding-review');
  await review.locator(':scope > summary').click();
  assert.match(await review.innerText(), /T1.C.*→.*T1.B/);
  assert.match(await review.innerText(), /需复核计量单位/);
  await review.locator('details > summary').click();
  assert.match(await review.innerText(), /4 \/ 5/);
  await page.keyboard.press('Escape');
  await click('exports');
  assert.match(await page.locator('dialog[open]').innerText(), /Excel 工作簿/);
  assert.equal(await page.locator('.action-list button').first().getAttribute('data-arg'), 'xlsx');
  await click('office');
  await page
    .locator('input[name=attachment]')
    .setInputFiles({
      name: '标准.pptx',
      mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
      buffer: Buffer.from(ppt, 'base64'),
    });
  await page.locator('input[name=approved]').check();
  await page.locator('form[data-form=office-pick] button[type=submit]').click();
  await page.locator('#office-fix').click();
  await page.locator('#office-list button').filter({ hasText: '将被替换' }).click();
  await page.locator('#office-values button').first().click();
  await page.locator('#office-approve').check();
  await page.locator('#office-clear').click();
  assert.ok(await page.locator('#office-save').isDisabled());
  await page.locator('#office-values button').first().click();
  await page.locator('#office-approve').check();
  assert.match(await page.locator('#office-count').innerText(), /填充 1.*保留 1/);
  const ready = page.waitForEvent('download');
  await page.locator('#office-save').click();
  assert.match((await ready).suggestedFilename(), /office\.zip$/);
  await click('docs');
  await click('preview');
  await page.locator('#preview-sheet').selectOption({ index: 1 });
  await page.locator('[data-act=chooseCell][data-arg*="/R2C3"]').first().click();
  assert.match(await page.locator('dialog[open]').innerText(), /slide:1\/table:\d+\/R2C3/);
  assert.equal(await page.locator('.quote-source').innerText(), '5');
  assert.deepEqual(errors, []);
  console.log('OK user Office binding, approval invalidation, export, PPT cell backtrace');
}
main()
  .catch(async (err) => {
    process.exitCode = 1;
    console.error(err.message, errors);
    if (page) console.error((await page.locator('body').innerText()).slice(-620));
  })
  .finally(async () => {
    await browser?.close();
    host.stdin.end('\n');
  });
