/* Synthetic browser regression, no provider or network access. */
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

const python = process.env.PYTHON || 'python3';
const server = spawn(
  python,
  [
    '-u',
    '-c',
    `
import json,os,tempfile
from kowiki.tests.test_growth import TEAM, Fake, TABLE, HISTORY
from kowiki.studio import server,applications,dsh
from kowiki.studio.store import Store
os.environ.update(KOWIKI_MODEL_PROVIDER="dsh",KOWIKI_BUILDER_MODEL_TEAMS=TEAM)
dsh.run=Fake()
dsh.available=lambda:True
with tempfile.TemporaryDirectory() as td, applications.Registry(examples=False).activate():
    store=Store(td)
    http=server.Server(store)
    print(json.dumps([http.server_port,store.grant("张工","expert",[TEAM]),TABLE,HISTORY]))
    import threading,sys
    threading.Thread(target=http.serve_forever,daemon=True).start()
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] }
);
let browser, page;
const errors = [];
async function main() {
  const reader = createInterface({ input: server.stdout });
  const first = (await once(reader, 'line'))[0];
  const [port, key, table, history] = JSON.parse(first);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  page = await browser.newPage({ viewport: { width: 1440, height: 930 } });
  page.on('pageerror', (err) => errors.push(err.message));
  page.on('response', (r) => {
    if (r.status() >= 400) errors.push([r.url().split('?')[0], r.status()]);
  });
  page.setDefaultTimeout(7800);
  const click = (act, extra = '') => page.locator(`[data-act="${act}"]${extra}:visible`).first().click();
  const field = (name, value) => page.locator(`[name="${name}"]:visible`).first().fill(value);
  const submit = (name) => page.locator(`form[data-form="${name}"] button[type="submit"]`).click();
  const done = () => page.locator('body:not([aria-busy="true"])').waitFor();
  await page.goto(`http://127.0.0.1:${port}/builder.html`);
  await field('token', key);
  await submit('login');
  await click('create');
  await field('name', '租约核对');
  assert.equal(await page.locator('select[name="mode"]').inputValue(), 'grow');
  await submit('create');
  await field('deliver', '租借实物复核');
  await submit('contract');
  await click('upload', '[data-arg="past"]');
  await field('case', 'S1');
  await field('edition', 'v1');
  await page.locator('input[type=file]').setInputFiles([
    { name: '实物.csv', mimeType: 'text/csv', buffer: Buffer.from(table) },
    { name: '交付.txt', mimeType: 'text/plain', buffer: Buffer.from(history) },
  ]);
  await page.locator('[name="purpose1"]').selectOption('pastOut');
  await page.locator('[name="authorized"]').check();
  await submit('upload');
  await click('askGrowth');
  await page.locator('[name=authorized]').check();
  await submit('continueGrowth');
  await done();
  await click('doraGrowth');
  for (const dim of 'DORA') await field(dim, '按归还时间核对');
  await submit('replyGrowth');
  await done();
  await click('askGrowth');
  await page.locator('[name=authorized]').check();
  await submit('continueGrowth');
  await done();
  await click('growthMap', '[data-arg=""]');
  await page.locator('#builder-graph').waitFor();
  await page.locator('#builder-graph').filter({ hasText: '核对单' }).waitFor();
  await click('growthStages');
  assert.equal(await page.locator('dialog .step').count(), 4);
  await page.locator('dialog .step[data-arg="1"]').click();
  await click('step', '[data-arg="3"]');
  await page.locator('[name=consent]').check();
  await submit('trial');
  await done();
  await page.locator('#art svg').first().waitFor();
  await page.locator('.case-audit > summary').click();
  await field('entity', 'R2');
  await submit('case-evidence');
  await page.locator('.kw-case-detail').filter({ hasText: 'B3' }).waitFor();
  assert.ok((await page.locator('.kw-case-detail').innerText()).includes('R2'));
  await field('entity', 'R1');
  await submit('case-evidence');
  await page.locator('.kw-case-detail').filter({ hasText: 'B2' }).waitFor();
  await page.locator('.kw-peer').filter({ hasText: '候选' }).waitFor();
  assert.ok((await page.locator('.kw-peer').innerText()).includes('主条件'));
  await page.locator('.case-audit > summary').click();
  const download = page.waitForEvent('download');
  await click('file', '[data-arg^="deck|"]');
  assert.match((await download).suggestedFilename(), /\.pptx$/i);
  assert.deepEqual(errors, []);
  console.log('OK empty registry, task, intake, seven learning steps, human DORA, graph, trial, download');
}
main()
  .catch(async (e) => {
    console.error(e.message, errors);
    if (page) console.error((await page.locator('body').innerText()).slice(-700));
    process.exitCode = 1;
  })
  .finally(async () => {
    await browser?.close();
    server.stdin.end('\n');
  });
