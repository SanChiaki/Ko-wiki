/* Full synthetic review in isolated browser sessions. No real model or persistent accounts. */
const { chromium } = require('playwright');
const { signIn, checkResponses, navigationWait } = require('./browser_accounts.cjs');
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
import sys,json,threading,os,io,base64
from pptx import Presentation
from kowiki.tests.test_native_inputs import page,binary,grid
from contextlib import redirect_stdout
from kowiki.tests.test_learning_runtime import LearningRuntime,TEAM,fixture
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
test=LearningRuntime()
try:
    with redirect_stdout(io.StringIO()):
        test.setUp()
        test.assessor=test.expert
        if os.environ.get('KO_TEST_DOCUMENT'):
            # A nonstandard option proves the browser reads the service policy.
            from kowiki.quality import policy
            policy._READINGS = {100:"完全满足", 35:"样例判读", 0:"未满足"}
            from openpyxl import Workbook
            from kowiki.tests.test_native_inputs import binary
            book=Workbook()
            book.active.append(['租约','待还','说明'])
            book.active.append(['R9',4,'来源不含结算日期'])
            test.sealed_case(('独立参考.xlsx',binary(book)))
        else:
            test.sealed_case()
            if not os.environ.get('KO_TEST_ARCHIVED'):
                from kowiki.tests.test_visual_quality import attach
                state=test.load()
                raw=test.store.blob(state["id"],state["validation"]["deck"])
                from kowiki.agent.artifacts import fidelity
                attach(test.store,state["id"],raw,[(n,80,120) for n in range(len(fidelity.extract(raw)))])
        if os.environ.get('KO_TEST_ARCHIVED'):
            test.audit("feedback", cause="delivery", why="请核对上次验收的扣分原因")
        test.runner.unseen=False
    user=test.user_account
    key=test.meta["id"]
    os.environ["KOWIKI_DSH_RELEASES"]=key+"@1.0.0"
    developer=account(test.store,test.expert.name,"developer",(TEAM,))
    template=Presentation()
    page(template,"参考样稿中的旧说明不得传入运行")
    sample=base64.b64encode(binary(template)).decode()
    carrier=Presentation()
    grid(page(carrier,"租约"),[r.split(",") for r in fixture.TABLE.splitlines()])
    ppt=base64.b64encode(binary(carrier)).decode()
    with Server(test.store)as host:
        print(json.dumps(dict(port=host.server_port,users={"developer":developer,"user":user},key=key,table=fixture.TABLE,sample=sample,ppt=ppt)))
        threading.Thread(target=host.serve_forever,daemon=True).start()
        sys.stdin.readline()
        host.shutdown()
finally:
    test.doCleanups()
`,
  ],
  {
    stdio: ['pipe', 'pipe', 'inherit'],
    env: { ...process.env, KO_TEST_ARCHIVED: process.argv.includes('--archived') ? '1' : '' },
  }
);
let browser, page;
const errors = [];
async function main() {
  const rl = createInterface({ input: server.stdout });
  const { port, users, key, table, sample, ppt } = JSON.parse((await once(rl, 'line'))[0]);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const visit = async (role, step) => {
    if (page) await page.close();
    page = await browser.newPage({ viewport: { width: 1366, height: 868 } });
    page.on('pageerror', (err) => errors.push(err.message));
    checkResponses(page, errors);
    page.setDefaultTimeout(6000);
    await page.goto(
      'http://127.0.0.1:' + port + '/builder.html' + (step === undefined ? '#agents' : '#' + key + '/' + step)
    );
    await signIn(page, users[role]);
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
  if (process.argv.includes('--archived')) {
    await visit('developer', 4);
    await page.getByText('上一次验收 · 只读', { exact: true }).waitFor();
    assert.match(await page.locator('.ac-total').innerText(), /未测/);
    assert.equal(await f('validate').count(), 0);
    assert.equal(await page.locator('[data-act=attest], [data-act=submit]').count(), 0);
    const receipt = page.waitForResponse((r) => r.url().includes('op=reportReview') && r.ok());
    await click('report');
    const review = await (await receipt).json();
    assert.equal(review.current, false);
    assert.equal(review.canReview, false);
    assert.deepEqual(review.signable, []);
    const pages = Object.keys(review.report.sourceReview);
    assert.ok(pages.length > 0);
    const dialog = page.locator('dialog[open]');
    await dialog.getByText('验收报告 · 只读', { exact: true }).waitFor();
    const shown = await dialog.locator('details[data-proof-page]').evaluateAll((rows) =>
      rows.map((row) => row.dataset.proofPage)
    );
    assert.deepEqual(shown.sort(), pages.sort());
    assert.equal(await dialog.locator('form[data-form=votes], [data-act=feedback], input[type=checkbox]').count(), 0);
    const download = page.waitForEvent('download');
    await dialog.getByRole('button', { name: '下载详细报告' }).click();
    assert.match((await download).suggestedFilename(), /\.html$/);
    await snap('archived-report');
    assert.deepEqual(errors, []);
    console.log('OK feedback preserves read-only evidence');
    return;
  }
  await visit('developer', 1);
  await page.locator('details.kw-group summary').filter({ hasText: '差额' }).first().click();
  await click('work-bind');
  await f('work-binding')
    .getByText(/B2.*借出/)
    .waitFor();
  await snap('01-source-binding');
  await visit('developer', 4);
  const section = page.locator('details').filter({ hasText: '验收资料与对照' }).first();
  await section.locator('summary').first().click();
  assert.equal(await page.locator('.ac-grid .ac-rate').count(), 4);
  assert.match(await page.locator('.ac-total strong').innerText(), /100\s*\/ 100/);
  await snap('02-capability');
  await visible('[data-act="criteria"][data-arg=probes]').click();
  const editor = f('rule');
  await editor.locator('[name=testKind]').selectOption('behavior');
  await editor.locator('[name=result]').selectOption('business.chase/state');
  assert.equal(await editor.locator('[name=testObject]').inputValue(), 'business.chase');
  assert.equal(await editor.locator('[name=expected] option').count(), 5);
  assert.equal(await editor.locator('[name="given-business.loan.qty"]').count(), 1);
  await snap('02-exercise');
  await page.keyboard.press('Escape');
  if (!process.env.KO_TEST_DOCUMENT) {
    const evaluation = f('validate');
    await evaluation.locator('[name=deliveryMode]').selectOption('autonomous');
    await evaluation.locator('[name=visualProfile]').selectOption('technical');
    await evaluation.locator('[name=visualGoal]').fill('核对租约表格');
    await evaluation.locator('[name=independent]').check();
    await evaluation.locator('[name=consent]').check();
    await send('validate');
    await page.getByText('请打开报告，核对成品页图并判读视觉质量。').first().waitFor();
    assert.equal(await page.locator('[data-act=attest]').count(),0);
  } else {
    assert.equal(await f('validate').locator('[name=deliveryMode]').count(),0);
  }
  // Withhold page-level permission once without changing the raw eligibility of
  // any evidence item. A client reimplementing the policy would offer checkboxes.
  const withheld = /\/api\/studio\/builder\?op=reportReview(?:&|$)/;
  await page.route(withheld, async (route) => {
    const response = await route.fetch();
    const result = await response.json();
    assert.equal(result.signable.length, 2);
    assert.equal(result.report.ontology.capability.total, 100);
    await route.fulfill({response, json: {...result, signable: []}});
  }, {times: 1});
  await click('report');
  const locked = f('votes').locator('details.proof-page');
  await locked.first().waitFor();
  assert.equal(await locked.count(), 2);
  assert.equal(await locked.locator('input[type=checkbox]').count(), 0);
  const assessment = page.locator('dialog[open]');
  assert.equal(await assessment.locator('.lr').count(), 1);
  for (const [i,key] of ['ontology','elements','files'].entries()) {
    const section = assessment.locator(`[data-lr-section="${key}"]`);
    await assessment.locator(`[data-lr-pick="${i}"]`).click();
    await assessment.locator(`[data-lr-goto="${key}"]`).click();
    assert.ok(await section.evaluate(el=>el.open && el.contains(document.activeElement)));
  }
  assert.equal(await locked.locator('input[type=checkbox]').count(), 0);
  await page.keyboard.press('Escape');
  await f('votes').waitFor({state: 'hidden'});
  await click('report');
  const votes = f('votes');
  const rows = votes.locator('details.proof-page');
  await rows.first().waitFor();
  assert.equal(await rows.count(), 2);
  for (const el of await rows.all()) {
    assert.equal(await el.evaluate(node => node.open), true);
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
  if (process.env.KO_TEST_DOCUMENT) {
    await votes.getByText('同格式文件对照', { exact: true }).waitFor();
    for (const target of ['参考稿', 'Excel 成品']) {
      const download = page.waitForEvent('download');
      await votes.getByRole('button', { name: target, exact: true }).click();
      assert.match((await download).suggestedFilename(), /\.xlsx$/);
    }
    for (const k of ['scope', 'values', 'use']) {
      const vote = votes.locator('[name=docVote_' + k + ']');
      assert.equal(await vote.inputValue(), '');
      assert.equal(await vote.evaluate(el => el.checkValidity()), false);
      assert.equal(await vote.locator('option[value="35"]').textContent(), '样例判读 · 35%');
      assert.equal(await vote.locator('option[value="50"]').count(), 0);
      await vote.selectOption('100');
      await votes.locator('[name=docNote_' + k + ']').fill('已核对 R9 待还四件及日期缺口。');
    }
    await snap('03-comparison');
  } else {
    const panel = page.locator('dialog[open] .vq-panel');
    assert.match(await panel.innerText(),/技术详读[\s\S]*核对租约表格/);
    await panel.locator('.vq-viewer img[src]').waitFor();
    await panel.locator('[data-vq-page]').selectOption('1');
    await panel.getByAltText('第 2 页成品图').waitFor();
    await panel.locator('.vq-viewer').scrollIntoViewIfNeeded();
    await snap('03-visual-viewer');
    const decision = votes.locator('[name=visualVote]');
    assert.equal(await decision.inputValue(),'');
    await decision.selectOption('100');
    await votes.locator('[name=visualReason]').fill('已逐页核对合成演练的成品图');
  }
  await votes.locator('button[name=only]').click();
  await votes.waitFor({state: 'hidden'});
  await step('attest');
  await visible('[data-act="step"][data-arg="5"]').click();
  await step('submit');
  await step('approve');
  await step('publish');
  await snap('04-release');
  await click('home');
  await visible('[data-act="use"]').waitFor();
  assert.equal(await page.locator('[data-act="edition"]').count(), 1);
  await visit('user');
  await visible('[data-act="use"]').waitFor();
  assert.equal(await page.locator('[data-act="create"], [data-act="edition"], [data-act="open"]').count(), 0);
  await click('use');
  const project = f('use');
  await project.locator('[name=name]').fill('合成借阅核对');
  await project.locator('[name=scope]').fill('实物租约');
  await project
    .locator('input[type=file][name=files]')
    .setInputFiles({ name: '输入.csv', mimeType: 'text/csv', buffer: Buffer.from(table) });
  await project.locator('[name=request]').fill('优先列出需要补证的实物');
  await project.locator('details summary').first().click();
  await project.locator('[name=format_docx]').check();
  await project.locator('[name=format_pptx]').check();
  await project.locator('[name=style]').setInputFiles({
    name: '参考样式.pptx',
    mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    buffer: Buffer.from(sample, 'base64'),
  });
  await project.locator('[name=authorized]').check();
  await snap('05-new-project');
  const generated = page.waitForResponse((r) => /\/api\/project-[^/]+\/state$/.test(r.url()) && r.ok());
  await project.locator('[type=submit]').click();
  const state = await (await generated).json();
  await page.waitForURL('**/?project=' + state.id + '#work');
  assert.equal(state.deliveryPlan.instruction, '优先列出需要补证的实物');
  assert.ok(state.deliveryPlan.formats.includes('docx'));
  assert.ok(state.deliveryPlan.style.source);
  assert.ok(!JSON.stringify(state).includes('参考样稿中的旧说明'));
  await click('work-open');
  const draftIndex = page.locator('.kw-case-pages');
  await draftIndex.locator(':scope > summary').click();
  assert.match(await draftIndex.innerText(), /R1/);
  assert.match(await draftIndex.innerText(), /直接引用 1/);
  assert.equal(state.exampleUsage[0].entity, 'R1');
  const exampleLink = draftIndex.locator('article [data-act="page"]').first();
  assert.equal(await exampleLink.getAttribute('data-arg'), state.pages[state.exampleUsage[0].pages[0] - 1].id);
  await exampleLink.click();
  await page.locator('dialog[open]').waitFor({ state: 'hidden' });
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
  await page.keyboard.press('Escape');
  assert.equal(await page.locator('[data-act=generate]').count(), 0);
  await page.locator('#draft-msg').fill('尚未发送的复核意见');
  await click('replaceInputs');
  await page.locator('dialog[open]').filter({ hasText: '未发送的对话' }).waitFor();
  await page.getByRole('button', { name: '取消', exact: true }).click();
  assert.equal(await page.locator('#draft-msg').inputValue(), '尚未发送的复核意见');
  await page.locator('#draft-msg').fill('');
  // Returning to the Agent center loads a new document. Check session restoration
  // separately so the form still has the ordinary interaction deadline.
  const [restored] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/info') && r.ok(), navigationWait),
    click('replaceInputs'),
  ]);
  assert.equal((await restored.json()).name, users.user.username);
  await project.waitFor();
  assert.match(await page.locator('dialog[open]').innerText(), /沿用同一版本另建工作稿/);
  assert.equal(await project.locator('[name=id]').inputValue(), key);
  assert.equal(await project.locator('[name=version]').inputValue(), state.selection.version);
  assert.equal(await project.locator('[name=files]').inputValue(), '');
  assert.equal(await project.locator('[name=request]').inputValue(), '');
  await project.locator('[name=name]').fill('合成借阅核对 · 幻灯片');
  await project.locator('[name=scope]').fill('实物租约');
  await project.locator('[name=files]').setInputFiles({
    name: '输入.pptx',
    mimeType: 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
    buffer: Buffer.from(ppt, 'base64'),
  });
  await project.locator('details summary').first().click();
  await project.locator('[name=format_docx]').check();
  await snap('07-same-release');
  const next = page.waitForResponse((r) => /\/api\/project-[^/]+\/state$/.test(r.url()) && r.ok());
  await project.locator('[type=submit]').click();
  const second = await (await next).json();
  await page.waitForURL('**/?project=' + second.id + '#work');
  assert.notEqual(second.id, state.id);
  assert.equal(second.selection.releaseHash, state.selection.releaseHash);
  assert.equal(second.docs['in1@1'].ext, '.pptx');
  assert.equal(second.deliveryPlan.instruction, '');
  assert.ok(second.deliveryPlan.formats.includes('docx'));
  assert.match(JSON.stringify(second.facts), /slide:1\/table:/);
  await snap('08-ppt-input');
  await page.goto('http://127.0.0.1:' + port + '/builder.html#use/' + key + '/1.0.0/stale');
  await page.locator('dialog[open]').filter({ hasText: '无法沿用原版本' }).waitFor();
  assert.equal(await project.count(), 0);
  assert.deepEqual(errors, []);
  console.log(
    'OK evidence review, single-developer release, user isolation, source row, requested result, same-release PPT input'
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
