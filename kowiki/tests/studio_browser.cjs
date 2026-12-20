/* Run from repository root with Node 20+, Playwright and a local Chromium.
 * Creates a temporary loopback service. Never writes to a user's workspace.
 */
const { spawn, spawnSync } = require('node:child_process');
const { once } = require('node:events');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'ko-studio-browser-')),
  python = process.env.PYTHON || 'python3';
const args = ['-m', 'kowiki', 'studio'];
const rawEnv = {
  ...process.env,
  KOWIKI_MODEL_PROVIDER: '',
  KOWIKI_DSH_PROJECTS: '',
  KOWIKI_MODEL_URL: '',
  KOWIKI_MODEL: '',
  KOWIKI_MODEL_KEY: '',
};
const grant = spawnSync(
  python,
  [
    ...args,
    'grant',
    '--dir',
    dir,
    '--user',
    'fixture',
    '--role',
    'reviewer',
    '--project',
    '*',
    '--out',
    path.join(dir, 'owner'),
  ],
  { encoding: 'utf8', env: rawEnv }
);
assert.equal(grant.status, 0, grant.stderr);
let port;
const service = spawn(python, [...args, 'serve', '--dir', dir, '--port', '0', '--demo'], {
  stdio: ['ignore', 'pipe', 'inherit'],
  env: rawEnv,
});
const start = new Promise((resolve, reject) => {
  const alarm = setTimeout(() => reject(Error('Studio did not start')), 18000);
  service.once('exit', () => {
    clearTimeout(alarm);
    if (!port) reject(Error('Studio exited'));
  });
  service.stdout.on('data', (chunk) => {
    const address = String(chunk).match(/127\.0\.0\.1:(\d+)/);
    if (address) {
      clearTimeout(alarm);
      port = address[1];
      resolve();
    }
  });
});
let browser;
async function main() {
  await start;
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 }, acceptDownloads: true });
  const page = await context.newPage();
  page.setDefaultTimeout(5000);
  let errors = [];
  page.on('pageerror', (e) => errors.push(e.message));
  page.on('response', (r) => {
    if (!r.ok()) errors.push(r.status() + ' ' + r.url());
  });
  const host = 'http://127.0.0.1:' + port;
  const nav = async (k) => {
    await page.locator('.rail a[href="#' + k + '"]').click();
    await page.locator('main.v-' + k).waitFor();
  };
  const act = (k, a) =>
    page.locator('[data-act="' + k + '"]' + (a === undefined ? '' : '[data-arg="' + a + '"]'));
  const click = (k, a) => act(k, a).first().click();
  const wait = (type = 'op') =>
    page.waitForResponse((r) => r.url().endsWith('/' + type) && r.request().method() === 'POST');
  const save = async (fn, kind = 'op') => {
    const response = wait(kind);
    await fn();
    const res = await response;
    assert.ok(res.ok(), await res.text().then((x) => x.slice(0, 140)));
    const data = await res.json();
    if (data.rev && kind === 'op')
      await page
        .locator('.revision')
        .filter({ hasText: 'r' + data.rev })
        .waitFor();
    return data;
  };
  const submit = (k) => page.locator('form[data-form="' + k + '"] button[type="submit"]').click();
  const download = async (k, a) => {
    const d = page.waitForEvent('download');
    await click(k, a);
    return d;
  };
  await page.goto(host, { waitUntil: 'networkidle' });
  await page.locator('#drawing').waitFor();
  assert.equal(await page.locator('.thumb').count(), 8);
  await page.locator('#drawing [data-id="rru-a"]').dblclick();
  await page.locator('#element-text').waitFor();
  await click('close');
  await click('docs');
  await click('mapping');
  const profileFile = page.waitForEvent('download');
  await click('file', 'profile');
  await page
    .locator('form[data-form=readProfile] input[type=file]')
    .setInputFiles(await (await profileFile).path());
  await submit('readProfile');
  await submit('mapSources');
  await page.locator('[data-act=applyBindings]').waitFor();
  assert.ok((await page.locator('dialog .data-grid tr').count()) > 20);
  await save(() => click('applyBindings'));
  assert.ok((await page.locator('.summary-card').innerText()).includes('76'));
  await save(() => click('suggestChat', '预留一根备用，会怎样？'));
  let changed = await save(() => click('accept'));
  assert.equal(changed.facts.meters.value, 114);
  assert.equal(changed.trace['materials/meters'].status, 'edited');
  await click('viewEdit', 'form');
  await page.locator('input[name="spare"]').fill('8');
  let updated = await save(() => submit('fields'));
  assert.equal(updated.facts.alarm.value, '原机柜');
  await click('viewEdit', 'wiring');
  const el = page.locator('#drawing [data-id="alerts"]');
  const pos = await el.boundingBox();
  const drag = await save(async () => {
    await page.mouse.move(pos.x + pos.width / 2, pos.y + pos.height / 2);
    await page.mouse.down();
    await page.mouse.move(pos.x + pos.width / 2 + 10, pos.y + pos.height / 2 - 32, { steps: 6 });
    await page.mouse.up();
  });
  assert.ok(drag.pages[5].items.find((x) => x.id === 'alerts').y < 453);
  await click('addElement', 'box');
  await page.locator('[name=label]').fill('验证设备');
  await page.locator('#element-text').fill('光纤 {{fiber}}');
  const added = await save(() => submit('editShape'));
  const item = added.pages[5].items.at(-1);
  assert.equal(item.value, '光纤 6');
  await click('connect');
  await page.locator('#drawing [data-id="supply"]').click();
  const connected = await save(() => page.locator('#drawing [data-id="' + item.id + '"]').click());
  assert.equal(connected.pages[5].items.at(-1).end, item.id);
  await click('locateItem');
  await page.locator('.tr-output').waitFor();
  assert.match(await page.locator('.tr-lead').innerText(), /配电端/);
  await nav('graph');
  await page.locator('#at-graph').waitFor();
  assert.equal(await page.locator('.at-dp').count(), 3);
  await click('atPick', 'solution.CableResourceSummary');
  const yFor = (id) =>
    page
      .locator('.at-node[data-arg="' + id + '"]')
      .evaluate((node) => node.transform.baseVal.getItem(0).matrix.f);
  assert.ok((await yFor('solution.CableReuseAssessment')) > (await yFor('solution.CableResourceSummary')));
  await click('atReset');
  await page.locator('[data-act=atPick].at-node[data-arg="solution.CabinetAssessment"]').press('Enter');
  assert.match(await page.locator('.at-inspector').innerText(), /机柜/);
  assert.ok((await page.locator('.at-pulse').count()) >= 4);
  for (const role of ['read', 'write']) {
    const color = await page
      .locator('.at-legend .at-dot.' + role)
      .evaluate((el) => getComputedStyle(el).backgroundColor);
    assert.equal(
      await page
        .locator('.at-edge.on.' + role)
        .first()
        .evaluate((el) => getComputedStyle(el).stroke),
      color
    );
  }
  await click('atPick', 'solution.CableReuseAssessment');
  await page
    .locator('.at-operations [data-act=atImpl][data-arg="functions:solution.cable-reuse-gap"]')
    .click();
  assert.match(await page.locator('.at-inspector').innerText(), /判断逻辑/);
  assert.ok((await page.locator('.at-node.at-fade').count()) > 0);
  assert.equal(await page.locator('.at-legend .at-dot.logic').count(), 1);
  await click('atFocus');
  assert.equal(await page.locator('.at-node.at-fade').count(), 0);
  await click('atWide');
  await page.locator('.atlas.is-wide').waitFor();
  await page.keyboard.press('Escape');
  await click('atReset');
  await page.locator('#at-search').fill('CableResourceSummary');
  assert.equal(await page.locator('.at-tree [data-filter]:visible').count(), 1);
  await click('atReset');
  await click('gMode', 'flow');
  await page.locator('.g-node.sel').waitFor();
  await click('gPick', 'solution.CabinetAssessment');
  assert.ok((await page.locator('.liquid').count()) >= 4);
  assert.match(await page.locator('.io-flow').innerText(), /复用机柜/);
  await click('trial', 'solution.CabinetAssessment');
  await page.locator('#trial-key').selectOption('power');
  await page.locator('form[data-form="tryInput"] [name=value]').fill('1');
  const trial = await save(() => submit('tryInput'), 'trial');
  assert.ok(trial.pages.some((p) => p.id === 'wiring'));
  assert.ok(trial.outputs.some((x) => x.key === 'alarm' && x.after === '新机柜'));
  assert.ok(trial.rev === connected.rev);
  await click('trialMode', 'before');
  await click('trialMode', 'after');
  await click('close');
  await click('gMode', 'project');
  await page.locator('#gCase').selectOption('solution.CableReuseAssessment');
  await page.locator('.g-node[data-act=gEvidence]').first().click();
  await page.locator('dialog .ev-link').first().waitFor();
  await click('close');
  await page.locator('.g-node[data-act=gPage]').first().click();
  await page.locator('dialog [data-act=openTrace]').first().waitFor();
  await click('close');
  await click('gMode', 'detail');
  await page.locator('.g-node[data-act="graphDefinition"]').first().click();
  await page.locator('dialog[open]').waitFor();
  await click('close');
  await click('gMode', 'all');
  await click('gPick', 'solution.CableReuseAssessment');
  await click('openFact', 'reuse');
  await page.locator('.source-box').first().waitFor();
  await page.locator('.source-box [data-act=locate]').first().click();
  await page.locator('.found').waitFor();
  await click('close');
  await nav('knowledge');
  await click('libDoc', 'history@1');
  await click('libEntry', 'case-4');
  assert.match(await page.locator('.library-article').innerText(), /告警/);
  await click('askEntry', 'case-4');
  await click('demoExpert');
  await save(() => submit('beginInterview'));
  await page.locator('#reply-dora').fill('尚未提交的说明');
  await click('sliceView', 'map');
  await page.locator('.at-mini-graph .at-node').first().waitFor();
  await click('slicePick');
  await page.locator('.at-mini-graph .at-node[data-role=logic]').waitFor();
  await click('sliceView', 'card');
  assert.equal(await page.locator('#reply-dora').inputValue(), '尚未提交的说明');
  for (const [k, value] of Object.entries({
    D: '告警终点如何确定？',
    O: '核对同站设备与机柜状态。',
    R: '柜体变更时先复核告警端点。',
    A: '在接线图标记新端点并复核。',
  })) {
    await page.locator('[name=verdict][value=added]').check({ force: true });
    await page.locator('#reply-dora').fill(value);
    if (k === 'R') {
      await click('trialInterview');
      await page.locator('#trial-key').selectOption('power');
      await page.locator('form[data-form="tryInput"] [name=value]').fill('1');
      await page
        .locator('form[data-form="tryInput"] [name=prediction]')
        .fill('供电余量不足，需重新核对告警终点。');
      await save(() => submit('tryInput'), 'trial');
      await submit('trialNote');
      assert.match(await page.locator('#reply-dora').inputValue(), /条件对照/);
    }
    await save(() => submit('answerInterview'));
  }
  for (const c of await page.locator('[name=confirmed]').all()) await c.check();
  await page.locator('[name=accept]').fill('各页终点一致');
  await save(() => submit('submitInterview'));
  await page.getByText('切换为演示审核人').click();
  await click('doraReview', 'approve');
  await page.locator('textarea[name=comment]').fill('演示，通过');
  await page.locator('[name=checked]').check();
  await save(() => submit('reviewInterview'));
  await click('doraActivate');
  const activated = await save(() => click('confirm'));
  assert.equal(activated.conversations[0].status, 'active');
  await nav('work');
  await click('generate');
  const doc = await save(() => click('updateDeck'));
  assert.equal(doc.pages.length, 9);
  await click('exports');
  const fromBundle = page.waitForEvent('download');
  await click('file', 'bundle');
  const zip = await fromBundle;
  assert.ok(zip.suggestedFilename().endsWith('.zip'));
  await nav('report');
  await page.locator('.score-hero').waitFor();
  await click('assessStart');
  const example = await download('targetCatalog');
  assert.match(example.suggestedFilename(), /xlsx$/);
  let result = await save(() => submit('assess'), 'assess');
  assert.equal(result.delivery.state, 'blocked');
  assert.equal(result.ontology.total, 16);
  await click('rSection', 'fidelity');
  await click('comparePage', '0');
  await page.locator('.compare-grid').waitFor();
  await click('close');
  await click('rTab', 'ontology');
  assert.equal(await page.locator('.test-slices article').count(), 3);
  await click('pairTests', 'solution.CabinetAssessment');
  assert.match(await page.locator('.pair-check').first().innerText(), /更换机柜/);
  await click('close');
  await click('rTab', 'diagnose');
  assert.ok((await page.locator('.diagnose-row').count()) >= 1);
  await click('rTab', 'history');
  await page.locator('#compare-run').selectOption({ index: 1 });
  await page.locator('.delta-card').first().waitFor();
  const rep = await download('printReport');
  assert.match(rep.suggestedFilename(), /html$/);
  await click('assessStart');
  const sceneBook = await download('sample', 'scenes');
  await page.locator('dialog [data-act=upload][data-arg=rubric]').click();
  await page.locator('#upload-raw').setInputFiles({
    name: 'scenes.xlsx',
    mimeType: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    buffer: fs.readFileSync(await sceneBook.path()),
  });
  await save(() => submit('upload'));
  if (!(await page.locator('form[data-form=assess]').count())) await click('assessStart');
  const groupReport = await save(() => submit('assess'), 'assess');
  assert.equal(groupReport.delivery.elements.scenes.length, 1);
  await click('sceneInfo', '0');
  assert.match(await page.locator('dialog[open]').innerText(), /定位到第 4 页/);
  assert.equal(groupReport.delivery.elements.awaiting, 1);
  await page.locator('dialog [data-act="rowInfo"][data-arg="elements/5"]').click();
  await page.locator('form[data-form="judge"] select[name=percent]').selectOption('50');
  await page.locator('form[data-form="judge"] textarea[name=reason]').fill('应列出预留理由。');
  const reviewed = await save(() => submit('judge'), 'assess');
  assert.equal(reviewed.delivery.elements.awaiting, 0);
  assert.equal(reviewed.reviewParent, groupReport.id);
  await page.locator('.rules').filter({ hasText: '应列出预留理由' }).waitFor();
  await nav('tour');
  await click('storyNext');
  assert.match(await page.locator('.story-sheet h2').innerText(), /需求/);
  const story = await download('storyFile');
  assert.match(fs.readFileSync(await story.path(), 'utf8'), /电源线/);
  await nav('graph');
  await click('gMode', 'atlas');
  for (const width of [390, 960, 1366]) {
    await page.setViewportSize({ width, height: width === 390 ? 844 : 760 });
    for (const route of ['work', 'graph', 'trace', 'report', 'knowledge', 'dora', 'tour']) {
      await nav(route);
      if (route === 'graph' && width === 390) {
        await click('atBrowse');
        await page.locator('#at-finder').fill('CabinetAssessment');
        await page
          .locator('.at-side-browser [data-act=atPick][data-arg="solution.CabinetAssessment"]')
          .click();
        await click('atDetails');
        await page.locator('.at-inspector').waitFor();
        await page.locator('.at-bar [data-act=atReset]').click();
      }
      const issue = await page.evaluate(() => {
        const els = [
          document.documentElement,
          document.querySelector('#root'),
          document.querySelector('main'),
        ];
        return els.map((e) => e.scrollWidth - e.clientWidth);
      });
      assert.ok(
        issue.every((d) => d < 3),
        width + ': ' + route + ' / ' + issue.join(',')
      );
    }
  }
  await page.setViewportSize({ width: 1280, height: 820 });
  await nav('work');
  await click('projects');
  await click('choose', 'stock');
  await page.locator('button.proj').filter({ hasText: '盘点复核' }).waitFor();
  await nav('graph');
  await page.locator('#at-graph').waitFor();
  await click('gMode', 'flow');
  await page.locator('.g-node.sel').waitFor();
  assert.match(await page.locator('.io-flow').innerText(), /建议复盘/);
  await nav('report');
  await page.locator('.score-hero').waitFor();
  assert.match(await page.locator('.score-hero').innerText(), /覆盖不完整/);
  await nav('work');
  await click('account');
  await page.locator('#modal details summary').click();
  await page.locator('#key-file').setInputFiles(path.join(dir, 'owner'));
  await page.waitForFunction(
    () => document.querySelector('form[data-form="login"] [name="key"]').value.length > 0
  );
  await submit('login');
  await page.locator('dialog[open]').waitFor({ state: 'hidden' });
  await click('projects');
  await click('create');
  await page.locator('input[name="name"]').fill('库存项目');
  await page.locator('select[name=type]').selectOption('generic');
  await save(() => submit('create'), 'create');
  await page.locator('button.proj').filter({ hasText: '库存项目' }).waitFor();
  await click('docs');
  await page.locator('#modal [data-act=upload]').click();
  await page
    .locator('#upload-raw')
    .setInputFiles({ name: 'table.csv', mimeType: 'text/csv', buffer: Buffer.from('编号,数量\nK1,27\n') });
  await save(() => submit('upload'));
  await click('chooseCell', 'data!B2');
  const bound = await save(() => submit('bindSource'));
  assert.equal(bound.fields.field1.value, '27');
  await click('generate');
  const instance = await save(() => click('updateDeck'));
  assert.equal(instance.trace['result-1/answer'].value, '27');
  assert.deepEqual(errors, []);
  console.log(
    'PASS · slides, chat, impact, diagrams, lineage, graph, library, DORA, reports, tour, 3 widths, authenticated generic project'
  );
}
main()
  .catch((e) => {
    console.error(e);
    process.exitCode = 1;
  })
  .finally(async () => {
    if (browser) await browser.close();
    if (service.exitCode === null && service.signalCode === null) {
      service.kill('SIGTERM');
      await once(service, 'exit').catch(() => {});
    }
    fs.rmSync(dir, { recursive: true, force: true });
  });
