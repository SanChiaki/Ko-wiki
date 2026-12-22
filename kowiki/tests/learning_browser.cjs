/* Full synthetic review in isolated browser sessions. No real model or persistent accounts. */
const { chromium } = require('playwright');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const path = require('node:path');

const server = spawn(
  process.env.PYTHON || 'python3',
  [
    '-u',
    '-c',
    `
import sys,json,threading,os,io
from contextlib import redirect_stdout
from kowiki.tests.test_learning_runtime import LearningRuntime,TEAM,fixture
from kowiki.studio.server import Server
test=LearningRuntime()
try:
    with redirect_stdout(io.StringIO()):
        test.setUp()
        test.sealed_case()
        test.runner.unseen=False
    user=test.user_key
    key=test.meta["id"]
    os.environ["KOWIKI_DSH_RELEASES"]=key+"@1.0.0"
    roles={r.role:test.store.grant(r.name,r.role,(TEAM,))for r in (test.expert,test.assessor,test.publisher)}
    with Server(test.store)as host:
        print(json.dumps(dict(port=host.server_port,tokens={**roles,"author":user},key=key,table=fixture.TABLE)))
        threading.Thread(target=host.serve_forever,daemon=True).start()
        sys.stdin.readline()
        host.shutdown()
finally:
    test.doCleanups()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] }
);
let browser, page;
const errors = [];
async function main() {
  const rl = createInterface({ input: server.stdout });
  const { port, tokens, key, table } = JSON.parse((await once(rl, 'line'))[0]);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const visit = async (role, step) => {
    if (page) await page.close();
    page = await browser.newPage({ viewport: { width: 1366, height: 868 } });
    page.on('pageerror', (err) => errors.push(err.message));
    page.on('response', (r) => {
      if (r.status() >= 400) errors.push([r.url().split('?')[0], r.status()]);
    });
    page.setDefaultTimeout(6000);
    await page.addInitScript((token) => {
      sessionStorage.koKey = token;
    }, tokens[role]);
    await page.goto(
      'http://127.0.0.1:' + port + '/builder.html' + (step === undefined ? '' : '#' + key + '/' + step)
    );
  };
  const visible = (s) => page.locator(s + ':visible').first();
  const click = async (act) => visible('[data-act="' + act + '"]').click();
  const f = (id) => page.locator('form[data-form="' + id + '"]').first();
  const send = async (id) => {
    await f(id).locator('button[type="submit"]').last().click();
    await page.locator('body:not([aria-busy=true])').waitFor();
  };
  const step = async (act) => {
    await click(act);
    const input = f('intention');
    for (const check of await input.locator('[type=checkbox]').all()) await check.check();
    await input.locator('[name=why]').fill('仅限本次合成回归测试');
    await send('intention');
    await input.waitFor({ state: 'hidden' });
    console.log(act);
  };
  const snap = async (id) => {
    const overflow = await page.evaluate(() =>
      [document.documentElement, ...document.querySelectorAll('dialog[open], .kw-prereq, .modal-body')]
        .filter((el) => el.clientWidth > 0 && el.scrollWidth > el.clientWidth + 6)
        .map((el) => el.className)
    );
    assert.deepEqual(overflow, []);
    if (process.env.KO_TEST_SHOTS)
      await page.screenshot({ path: path.join(process.env.KO_TEST_SHOTS, id + '.png') });
  };
  await visit('expert', 1);
  await page.locator('details.kw-group summary').filter({ hasText: '差额' }).first().click();
  await click('work-bind');
  await f('work-binding')
    .getByText(/B2.*借出/)
    .waitFor();
  await snap('01-source-binding');
  await visit('reviewer', 4);
  const section = page.locator('details').filter({ hasText: '验收资料与对照' }).first();
  await section.locator('summary').first().click();
  await visible('[data-act="criteria"][data-arg=probes]').click();
  const editor = f('rule');
  await editor.locator('[name=testKind]').selectOption('behavior');
  await editor.locator('[name=result]').selectOption('business.chase/state');
  assert.equal(await editor.locator('[name=testObject]').inputValue(), 'business.chase');
  assert.equal(await editor.locator('[name=expected] option').count(), 5);
  assert.equal(await editor.locator('[name="given-business.loan.qty"]').count(), 1);
  await snap('02-exercise');
  await page.keyboard.press('Escape');
  await click('report');
  const votes = f('votes');
  const rows = votes.locator('details.proof-page');
  await rows.first().waitFor();
  assert.equal(await rows.count(), 2);
  for (const el of await rows.all()) {
    await el.locator('summary').click();
    await el
      .getByText(/R9.csv/)
      .first()
      .waitFor();
    await el.locator('input[type=checkbox]').check();
    await el.locator('[name^=basis]').fill('合成用例，已核对日期缺失与待办说明');
    await el.locator('input[type=checkbox]').scrollIntoViewIfNeeded();
    await snap('03-assessment');
    await el.locator('summary').click();
  }
  await votes.locator('[name=consent]').check();
  await send('votes');
  await step('attest');
  await visit('expert', 5);
  await step('submit');
  await visit('reviewer', 5);
  await step('approve');
  await visit('publisher', 5);
  await step('publish');
  await snap('04-release');
  await visit('author');
  await click('use');
  const project = f('use');
  await project.locator('[name=name]').fill('合成借阅核对');
  await project.locator('[name=scope]').fill('实物租约');
  await project
    .locator('input[type=file]')
    .setInputFiles({ name: '输入.csv', mimeType: 'text/csv', buffer: Buffer.from(table) });
  await project.locator('[type=submit]').click();
  await page.waitForURL(/\/#work/);
  await click('work-open');
  await f('case-evidence').locator('[name=entity]').fill('R1');
  await send('case-evidence');
  await page.locator('.kw-case-detail').filter({ hasText: 'B2' }).waitFor();
  await snap('05-selection');
  const filters = page.locator('.kw-filters');
  const find = filters.locator('input');
  await find.fill('unknown-case-no-result');
  assert.equal(await page.locator('details.kw-group:visible').count(), 0);
  await find.fill('');
  await filters.locator('select').selectOption('changed');
  assert.ok((await page.locator('details.kw-group:visible').count()) > 0);
  const review = page.locator('.kw-recheck').first();
  await review
    .locator('xpath=ancestor::details[contains(@class,"kw-group")]')
    .locator('summary')
    .first()
    .click();
  await review.locator('summary').click();
  assert.match(await review.innerText(), /缺日期/);
  assert.match(await review.innerText(), /原判断/);
  await visible('[data-act="work-open"][data-arg="goal"]').click();
  const plan = f('work-plan');
  await plan.locator('textarea').fill('核对 R1 的租借差额');
  await plan.locator('[type=checkbox]').check();
  await send('work-plan');
  await page.locator('.kw-work h2').filter({ hasText: '3' }).first().waitFor();
  await snap('06-result');
  assert.deepEqual(errors, []);
  console.log(
    'OK evidence review, method exercise, role separation, release, project, source row and requested result'
  );
}
main()
  .catch(async (error) => {
    console.error(error.message, errors);
    if (page) {
      if (process.env.KO_TEST_SHOTS)
        await page.screenshot({ path: path.join(process.env.KO_TEST_SHOTS, 'test-fail.png') });
      console.error((await page.locator('body').innerText()).slice(-450));
    }
    process.exitCode = 1;
  })
  .finally(async () => {
    await browser?.close();
    server.stdin.end('\n');
  });
