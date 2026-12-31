/* Synthetic browser regression, no provider or network access. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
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
import json,os,tempfile,base64
from pptx import Presentation
from kowiki.tests.test_native_inputs import binary, page, grid
from kowiki.tests.test_growth import TEAM, Fake, TABLE, HISTORY
from kowiki.studio import server,applications,dsh
from kowiki.studio.store import Store
from kowiki.tests.studio_accounts import account
os.environ.update(KOWIKI_MODEL_PROVIDER="dsh",KOWIKI_BUILDER_MODEL_TEAMS=TEAM)
dsh.run=Fake()
dsh.available=lambda:True
with tempfile.TemporaryDirectory() as td, applications.Registry(examples=False, legacy_builds=True).activate():
    store=Store(td)
    http=server.Server(store)
    sample=Presentation()
    page(sample, "旧样例请勿使用其中的数量")
    carrier=Presentation()
    grid(page(carrier,"借还情况"),[line.split(",") for line in TABLE.splitlines()])
    def fixture(d): return base64.b64encode(binary(d)).decode("ascii")
    print(json.dumps([http.server_port,account(store,"张工","developer",[TEAM]),TABLE,HISTORY,fixture(sample),fixture(carrier)]))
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
  const [port, user, table, history, sample, carrier] = JSON.parse(first);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  page = await browser.newPage({ viewport: { width: 1440, height: 930 } });
  // Replay the historical adaptive-delivery/1 transcript and case explorer.
  // agent_browser.cjs covers the current Agent protocol without request rewriting.
  await page.route('**/api/studio/builder', route => {
    const r=route.request(), data=r.method()==='POST' && r.postDataJSON();
    if(data?.op==='create') return route.continue({postData:JSON.stringify({...data,runtime:'adaptive-delivery/1'})});
    return route.continue();
  });
  page.on('pageerror', (err) => errors.push(err.message));
  checkResponses(page, errors);
  page.setDefaultTimeout(7800);
  const click = (act, extra = '') => page.locator(`[data-act="${act}"]${extra}:visible`).first().click();
  const field = (name, value) => page.locator(`[name="${name}"]:visible`).first().fill(value);
  const submit = (name) => page.locator(`form[data-form="${name}"] button[type="submit"]`).click();
  const done = () => page.locator('body:not([aria-busy="true"])').waitFor();
  await page.goto(`http://127.0.0.1:${port}/builder.html#agents`);
  await signIn(page, user);
  await click('create');
  await field('name', '租约核对');
  assert.equal(await page.locator('select[name="mode"]').inputValue(), 'grow');
  await submit('create');
  await page.locator('#job-canvas').waitFor();
  const workUrl = page.url();
  assert.match(workUrl, /\/?\?agent=[\w-]+#work$/);
  const shell = await page.locator('#job-workbench').elementHandle();
  await field('deliver', '租借实物复核');
  await click('step', '[data-arg="2"]');
  await page.locator('#job-rail [data-arg="0"]').click();
  assert.equal(await page.locator('[name=deliver]').inputValue(), '租借实物复核');
  await page.getByText('交付文件与表达偏好', { exact: false }).first().click();
  await page.locator('[name=format_docx]').check();
  await field('expression', '面向内部评审人员');
  await submit('contract');
  await page.locator('#job-brief:not([open])').waitFor();
  assert.equal(page.url(), workUrl);
  await click('upload', '[data-arg="elements"]');
  assert.equal(await page.locator('dialog [name=category]').inputValue(), 'elements');
  assert.match(await page.locator('dialog').innerText(), /验收要素表/);
  await page.keyboard.press('Escape');
  await page.getByText('参考样式（选填）').click();
  await click('upload', '[data-arg="template"]');
  const ppt = (name, data) => ({
    name,
    mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    buffer: Buffer.from(data, 'base64'),
  });
  await page.locator('dialog[open] input[type=file]').setInputFiles([ppt('授权样本.pptx', sample)]);
  await page.locator('dialog[open] [name="authorized"]').check();
  await submit('upload');
  await click('upload', '[data-arg="past"]');
  await field('case', 'S1');
  await field('edition', 'v1');
  await page.locator('dialog[open] input[type=file]').setInputFiles([
    { name: '实物.csv', mimeType: 'text/csv', buffer: Buffer.from(table) },
    { name: '交付.txt', mimeType: 'text/plain', buffer: Buffer.from(history) },
  ]);
  await page.locator('[name="purpose1"]').selectOption('pastOut');
  await page.locator('dialog[open] [name="authorized"]').check();
  await submit('upload');
  await click('askGrowth');
  await page.locator('dialog[open] [name=authorized]').check();
  await submit('continueGrowth');
  await done();
  await page.locator('.job-activity').filter({ hasText: '修改动作说明' }).waitFor();
  await click('growthMap', '[data-arg="business.chase"]');
  await page.locator('#builder-graph .act-list').waitFor();
  assert.equal(await page.locator('[data-act=k-edit], [data-act=add-action], [data-act=map-check]').count(), 0);
  await click('doraGrowth');
  for (const dim of 'DORA') await field(dim, '按归还时间核对');
  await submit('replyGrowth');
  await done();
  await page.locator('#job-rail [data-arg="1"]').click();
  await click('askGrowth');
  await page.locator('dialog[open] [name=authorized]').check();
  await submit('continueGrowth');
  await done();
  await click('growthMap', '[data-arg=""]');
  await page.locator('#builder-graph').waitFor();
  await page.locator('#builder-graph').filter({ hasText: '核对单' }).waitFor();
  assert.equal(await page.locator('.step-trigger, .steps, [data-act=growthStages]').count(), 0);
  assert.equal(await shell.evaluate((el) => el.isConnected), true);
  assert.equal(page.url(), workUrl);
  await page.locator('#builder-graph .lp-task').first().click();
  assert.match(await page.locator('.act-item').first().innerText(), /租约（数量）/);
  await page.locator('.act-item').first().click();
  await page.locator('.act-reading').waitFor();
  assert.match(await page.locator('.act-reading').innerText(), /标记疑似缺口/);
  assert.match(await page.locator('.act-rule').innerText(), /判断逻辑[\s\S]*证据不足时/);
  assert.equal(await page.locator('.act-read .act-owner b').innerText(), '租约');
  assert.equal(await page.locator('.act-read .act-path span').innerText(), '数量');
  assert.doesNotMatch(await page.locator('.act-read').innerText(), /决策共用|business\./);
  assert.equal(await page.locator('.act-write .act-owner b').innerText(), '核对单');
  assert.equal(await page.locator('.act-write .act-path span').innerText(), '追查状态');
  assert.match(await page.locator('.act-write').innerText(), /写入[\s\S]*核对单/);
  await click('k-edit');
  assert.deepEqual(await page.locator('dialog[open] [name]:visible').evaluateAll(rows => rows.map(r => r.name)),
    ['title', 'body', 'why']);
  await page.keyboard.press('Escape');
  await page.locator('#job-rail [data-arg="1"]').click();
  await click('step', '[data-arg="3"]');
  assert.match(await page.locator('.trial-input').innerText(), /历史输入/);
  await field('request', '仅这次突出待核事项');
  assert.match(await page.locator('.trial-input').innerText(), /每次交付都包含 Word/);
  assert.equal(await page.locator('.trial-input [name=format_docx]').count(), 0);
  await page.locator('[name=format_xlsx]').check();
  await page.locator('[name=consent]').check();
  await submit('trial');
  await done();
  await page.locator('#art svg').first().waitFor();
  await page.locator('summary').filter({ hasText: '交付安排 · Word、Excel' }).waitFor();
  await page.locator('.case-audit > summary').click();
  async function checkExample() {
    const example = page.locator('.case-audit .kw-case-pages');
    await example.locator(':scope > summary').click();
    assert.match(await example.innerText(), /1 \/ 1 个案例/);
    assert.match(await example.innerText(), /直接引用 1/);
    const target = example.locator('article [data-act="example-page"]').first();
    const idx = await target.getAttribute('data-arg');
    await target.click();
    assert.equal(await page.locator('#trial-page').inputValue(), idx);
    await example.locator(':scope > summary').click();
  }
  await checkExample();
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
  for (const ext of ['docx', 'xlsx']) {
    const saved = page.waitForEvent('download');
    await click('file', `[data-arg^="${ext}|"]`);
    assert.ok((await saved).suggestedFilename().endsWith('.' + ext));
  }
  await page.locator('#job-rail [data-arg="1"]').click();
  await page.locator('#job-brief > summary').click();
  await page.locator('[data-form="adaptiveSettings"] summary').filter({ hasText: '交付文件与表达偏好' }).click();
  assert.ok(await page.locator('[name=format_docx]').isChecked());
  await page.locator('[name=format_pptx]').check();
  await field('expression', '按评审问题组织');
  await submit('adaptiveSettings');
  await done();
  assert.equal(page.url(), workUrl);
  assert.equal(await shell.evaluate((el) => el.isConnected), true);
  await click('step', '[data-arg="3"]');
  await click('upload', '[data-arg="trial"]');
  const picker = page.locator('dialog[open] input[type=file]');
  assert.equal(await picker.getAttribute('accept'), null);
  await page.locator('dialog[open] input[name=directory]').check();
  assert.ok(await picker.evaluate(el => el.webkitdirectory));
  await page.locator('dialog[open] input[name=directory]').uncheck();
  assert.equal(await picker.evaluate(el => el.webkitdirectory), false);
  await page.locator('dialog[open] input[type=file]').setInputFiles([ppt('核对记录.pptx', carrier)]);
  await submit('upload');
  await done();
  assert.equal(await page.locator('[name=request]').inputValue(), '仅这次突出待核事项');
  assert.ok(await page.locator('[name=format_xlsx]').isChecked());
  await page.locator('[name=format_xlsx]').uncheck();
  await page.locator('[name=consent]').check();
  await submit('trial');
  await done();
  await page.locator('#art svg').first().waitFor();
  await page.locator('summary').filter({ hasText: '交付安排 · PPT、Word' }).waitFor();
  await page.locator('.case-audit > summary').click();
  await checkExample();
  await field('entity', 'R2');
  await submit('case-evidence');
  await page.locator('.kw-case-detail').filter({ hasText: 'slide:1/table:' }).waitFor();
  assert.equal(await page.locator('select[name=attempt] option').count(), 2);
  await click('library');
  const library = page.locator('[data-library-list]');
  await library.locator('.ws-source').first().waitFor();
  assert.doesNotMatch(await library.innerText(), /核对记录\.pptx|试做输入/);
  assert.match(await library.innerText(), /历史输入/);
  assert.match(await library.innerText(), /已学习/);
  if (process.env.KOWIKI_TEST_ARTIFACTS) {
    const path = require('node:path').join(process.env.KOWIKI_TEST_ARTIFACTS, '09-knowledge.png');
    await page.screenshot({ path, animations:'disabled' });
  }
  await click('libraryBy', '[data-arg="subjects"]');
  assert.doesNotMatch(await library.innerText(), /核对记录\.pptx|试做输入/);
  assert.deepEqual(errors, []);
  console.log(
    'OK empty registry, task, intake, seven learning steps, human DORA, graph, trial, template, exports, equivalent PPT replay'
  );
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
