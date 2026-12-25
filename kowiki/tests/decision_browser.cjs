/* Independent synthetic team, real desktop form submits. No private data or external provider. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { checkResponses, signIn } = require('./browser_accounts.cjs');
const server = spawn(process.env.PYTHON || 'python3', ['-u', '-c', `
import json,sys,threading
from kowiki.tests.test_decision_cases import DecisionHosts, TEAM
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_knowledge import reply
from kowiki.agent.authoring.knowledge import INSTRUCTIONS
from kowiki.agent import dsh
from unittest.mock import patch
from kowiki.studio.server import Server
x = DecisionHosts()
try:
    x.setUp()
    x.enterContext(patch.object(dsh, "run", lambda p, **kw:
        reply(p, **kw) if p.startswith(INSTRUCTIONS) else x.fake(p, **kw)))
    user = account(x.store, '复核员', 'developer', [TEAM])
    http = Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    original = next(d for d in x.get()['docs'].values() if d['name'] == '盘点.pptx')
    print(json.dumps([http.server_port, user, x.meta['id'], original['sha']]))
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`], {stdio:['pipe', 'pipe', 'inherit']});

let browser, page;
const errors = [];
async function main() {
  const line = (await once(createInterface({input:server.stdout}), 'line'))[0];
  const [port,user,id,originalSha] = JSON.parse(line);
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  page = await browser.newPage({viewport:{width:1440,height:900}});
  page.setDefaultTimeout(8500);
  page.on('pageerror', err => errors.push(err.message));
  checkResponses(page, errors);
  const root = `http://127.0.0.1:${port}/?agent=${id}`;
  const click = selector => page.locator(selector).first().click();
  const done = () => page.locator('body:not([aria-busy=true])').waitFor();
  const graph = async () => {
    await click('#job-rail [data-arg="2"]');
    await page.locator('.lp-topic').filter({hasText:'归还管理'}).waitFor();
    await click('[data-act=dnToggle]');
    await page.locator('.dn-panel').waitFor();
    assert.deepEqual((await page.locator('.dn-section').allInnerTexts()).map(t => t.replace(/\s*\d+$/, '')), ['决策', '对象']);
    assert.match(await page.locator('.dn-panel').innerText(), /归还管理/);
    await page.locator('#dn-query').fill('数量');
    const loan = page.locator('.dn-object:visible').filter({hasText:'租约'}).first();
    await loan.click();
    assert.match(await page.locator('.dn-object[aria-pressed=true]').innerText(), /租约/);
    assert.equal(await page.locator('.dn-row[data-decision="business.chase"]').count(), 2);
    await page.locator('#dn-query').fill('待核登记');
    assert.equal(await page.locator('.dn-row:visible').count(), 1);
    await click('.dn-panel .dn-row:visible');
    await page.locator('.dr-topic').filter({hasText:'待核登记'}).waitFor();
    assert.doesNotMatch(await page.locator('.dr-answer').innerText(), /归还/);
    await page.locator('.dn-panel').waitFor();
    await page.locator('#dn-query').fill('跟进');
    await click('.dn-panel .dn-row[data-element="跟进"]');
    await page.locator('.dr-topic').filter({hasText:'跟进'}).waitFor();
  };
  await page.goto(root + '#work');
  await signIn(page,user);
  await graph();
  await click('.dr-field');
  const view = page.locator('.dr-dialog[open]');
  await view.waitFor();
  assert.match(await view.innerText(), /租约\.数量/);
  assert.match(await view.innerText(), /证据不足时待核/);
  assert.equal(await view.locator('.dr-outputs button[aria-pressed=true]').innerText().then(v => v.includes('归还')),true);
  await view.locator('.dr-tabs button').filter({hasText:'待核登记'}).click();
  assert.doesNotMatch(await view.locator('.dr-outputs').innerText(), /归还/);
  assert.match(await view.locator('.dr-outputs').innerText(), /待核/);
  await view.locator('.dr-tabs button').filter({hasText:'跟进'}).click();
  assert.match(await view.locator('.dr-outputs').innerText(), /归还/);
  assert.match(await view.locator('.dr-concern').innerText(), /要素表/);
  await click('.dr-columns section:first-child .dr-evidence summary');
  await click('.dr-columns .dr-evidence [data-act=map-source]');
  await page.locator('.doc-body').filter({hasText:'借出'}).waitFor();
  await page.keyboard.press('Escape');
  await click('.dr-tools [data-act=reviewDecision]');
  await view.locator('.dr-tabs button').filter({hasText:'跟进'}).click();
  await click('.dr-dialog [data-act=benchmarkAsk]');
  assert.deepEqual(JSON.parse(await page.locator('[name=selection]').inputValue()), ['business.chase', '跟进']);
  await page.locator('form[data-form=benchmark] [name=authorized]').check();
  await click('form[data-form=benchmark] button[type=submit]');
  await done();
  await page.locator('dialog[open] .bk-report').waitFor();
  const original = page.locator('.bk-original').filter({hasText:'盘点.pptx'}).getByText('下载原件');
  const [download] = await Promise.all([page.waitForEvent('download'), original.click()]);
  assert.equal(download.suggestedFilename(), '盘点.pptx');
  const bytes = require('node:fs').readFileSync(await download.path());
  assert.equal(require('node:crypto').createHash('sha256').update(bytes).digest('hex'), originalSha);
  assert.equal(await page.locator('.bk-case td .bk-mismatch').count(), 2);
  assert.equal(await page.locator('.bk-case td .bk-match').count(),1);
  await click('.bk-case .bench-proof > summary');
  assert.match(await page.locator('.bk-case .bench-proof').innerText(),/存量共8件/);
  await page.keyboard.press('Escape');
  await click('#job-rail [data-arg="4"]');
  assert.match(await page.locator('.ac-total').innerText(), /未测/);
  assert.equal(await page.locator('.ac-panel .ac-rate').count(), 4);
  assert.match(await page.locator('.ac-replay .ac-heading').innerText(), /跟进/);
  assert.match(await page.locator('.ac-replay .ac-rate').nth(2).innerText(), /决策覆盖率\s+100%/);
  assert.match(await page.locator('.ac-replay .ac-rate').nth(3).innerText(), /决策用例通过率\s+0%/);
  assert.equal(await page.locator('.ac-prior').count(), 0);
  await page.locator('.ac-panel summary').click();
  assert.match(await page.locator('.ac-panel').innerText(), /50.*覆盖率/);
  const key = await page.locator('.bk-panel [data-act=benchmarkReport]').getAttribute('data-arg');
  await click('.ac-heading [data-act=benchmarkReport]');
  await original.waitFor();
  await page.keyboard.press('Escape');
  await page.goto('about:blank');
  await page.goto(root + '#work/benchmark/' + key);
  await page.locator('dialog[open] .bk-report').waitFor();
  assert.match(await page.locator('.bk-report .ac-scope').innerText(), /决策覆盖率 100%.*用例通过率 0%/);
  assert.match(await page.locator('.ar-question').innerText(), /已发出但尚未签收/);
  await click('[data-act=auditTalk]');
  const submitForm = async id => {
    await click('form[data-form=' + id + '] button[type=submit]');
    await done();
  };
  await submitForm('hInterview');
  await page.locator('form[data-form=hTalk] textarea').fill('签收后才计入。');
  await submitForm('hTalk');
  await page.getByText('如果只有口头签收，还需要补凭证吗？', {exact:true}).first().waitFor();
  await page.locator('form[data-form=hTalk] textarea').fill('需要补签收凭证。');
  await submitForm('hTalk');
  await page.locator('[data-form=hDoraConfirm] [name=confirmed]').check();
  await submitForm('hDoraConfirm');
  await click('.h-content [data-act=benchmarkReport]');
  await click('[data-act=auditPrepare]');
  await page.locator('[data-form=auditPrepare] [name=authorized]').check();
  await submitForm('auditPrepare');
  assert.match(await page.locator('.ar-patch').innerText(), /签收记录/);
  await page.locator('.ar-approval .ar-sources summary').first().click();
  assert.equal(await page.locator('.ar-approval .ar-heading').first().evaluate(el=>getComputedStyle(el).position),'static');
  assert.match(await page.locator('.ar-approval .ar-sources .ar-note').first().innerText(), /签收凭证齐全/);
  await page.locator('[data-form=auditAccept] [name=confirmed]').check();
  await page.locator('[data-form=auditAccept] [name=authorized]').check();
  await submitForm('auditAccept');
  await page.locator('.ar-compare').waitFor();
  const scoreDetails = page.locator('.ar-score .ac-scope').first();
  await scoreDetails.locator('summary').click();
  assert.ok(await scoreDetails.evaluate(node =>
    node.getBoundingClientRect().bottom <= node.closest('.ar-score').getBoundingClientRect().bottom + 1));
  await scoreDetails.locator('summary').click();
  await original.waitFor();
  assert.match(await page.locator('.ar-compare').innerText(), /修订前/);
  await page.locator('.ar-prior summary').click();
  assert.match(await page.locator('.ar-prior').innerText(), /签收凭证齐全/);
  await page.locator('.ar-compare summary').filter({hasText:'已确认的修订'}).click();
  await page.locator('.ar-compare .ar-sources summary').first().click();
  assert.match(await page.locator('.ar-compare .ar-sources .ar-note').first().innerText(), /签收凭证齐全/);
  await page.getByText('原问题复核 · 2 项', {exact:true}).click();
  await page.getByText('分项仍然有差异', {exact:true}).first().waitFor();
  await click('[data-act=auditControl]');
  await page.locator('[data-form=auditControl] [name=authorized]').check();
  await submitForm('auditControl');
  await page.locator('.ar-control').waitFor();
  assert.equal(await page.locator('.ar-score .bk-stats').count(), 2);
  await click('.bk-report [data-act=map-show]');
  assert.equal((await page.locator('.dr-topic').innerText()).trim(), '跟进');
  assert.deepEqual(await page.locator('.build-head .slash').allTextContents(), ['', '']);
  await click('#job-rail [data-arg="4"]');
  await page.locator('.ac-replay .ac-prior').first().waitFor();
  assert.equal(await page.locator('.ac-replay .ac-prior').count(), 2);
  await click('#job-rail [data-view=overview]');
  await page.locator('.ov-plot').waitFor();
  assert.equal(await page.locator('[data-point]').count(), 2);
  assert.equal(await page.locator('.ov-current .ac-prior').count(), 2);
  assert.match(await page.locator('.ov-current .ac-heading').innerText(), /跟进/);
  await page.getByLabel('趋势横轴').selectOption('knowledge');
  await page.getByLabel('趋势指标').selectOption('decisions.accuracy');
  await click('[data-point="0"]');
  assert.match(await page.locator('.ov-point').innerText(), /4 份/);
  assert.match(await page.locator('.ov-foot').innerText(), /没有变化/);
  await page.goto('about:blank');
  await page.goto(root + '#work/decision-business.chase/element/' + encodeURIComponent('待核登记'));
  await page.locator('.dr-topic').filter({hasText:'待核登记'}).waitFor();
  assert.doesNotMatch(await page.locator('.dr-answer').innerText(), /归还/);
  await click('.dr-tools [data-act=reviewDecision]');
  await click('.dr-dialog [data-act=k-edit]');
  await page.locator('form[data-form=edit] [name=body]').fill('资料不全时先核实归还数量。');
  await page.locator('form[data-form=edit] [name=why]').fill('核对归还凭证');
  await click('form[data-form=edit] button[type=submit]');
  await done();
  await click('.dr-tools [data-act=reviewDecision]');
  await click('.dr-dialog [data-act=k-review]');
  await page.locator('dialog[open]').filter({hasText:'核对归还凭证'}).waitFor();
  await page.keyboard.press('Escape');
  await click('#job-rail [data-view=work]');
  await click('[data-act=addKnowledge]');
  await page.locator('[name=mode][value=text]').check();
  await page.locator('[data-form=newKnowledge] [name=title]').fill('合成规范');
  await page.locator('[data-form=newKnowledge] [name=text]').fill('签收规范规定应核实凭证和日期，空白应待核。');
  await page.locator('[data-form=newKnowledge] [name=authorized]').check();
  await submitForm('newKnowledge');
  await page.locator('.ki-result[open]').waitFor();
  assert.match(await page.locator('.ki-result').innerText(), /2 条待复核/);
  const ki = page.locator('.ws-source').filter({hasText:'合成规范.txt'}).first();
  assert.equal(await ki.locator('.ki-meta .source-badge').innerText(),'产品文档');
  await ki.locator('.ki-result details summary').first().click();
  await ki.locator('[data-act=readQuote]:visible').first().click();
  await page.locator('dialog[open] .doc-body .quote').filter({hasText:'签收规范规定'}).waitFor();
  assert.equal(await page.locator('dialog[open] .doc-body .quote').count(),1);
  await page.keyboard.press('Escape');
  await ki.locator('[data-act=tagKnowledge]').click();
  await page.locator('[name=tag]').selectOption('历史方案');
  await submitForm('tagKnowledge');
  assert.equal(await ki.locator('.ki-meta .source-badge').innerText(),'历史方案');
  await ki.locator('[data-act=reviewKnowledge]').last().click();
  await page.locator('form[data-form=reviewKnowledge] [name=confirmed]').check();
  await click('form[data-form=reviewKnowledge] button.primary');
  await done();
  await ki.getByText('已合入草稿',{exact:true}).waitFor();
  await click('#job-rail [data-view=overview]');
  await page.locator('.ov-plot').waitFor();
  assert.equal(await page.locator('[data-size=knowledge]').innerText(),'5');
  assert.match(await page.locator('.ov-point').innerText(), /4 份/);
  assert.deepEqual(errors, []);
  console.log('OK decision evidence, result focus, source, isolated replay, report, logic review');
}
main().catch(async err => {
  console.error(err, errors);
  if (page) console.error((await page.locator('body').innerText()).slice(-1000));
  process.exitCode=1;
}).finally(async () => {
  await browser?.close();
  server.stdin.end('\n');
});
