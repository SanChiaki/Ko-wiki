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
  const cable = 'solution.CableReuseAssessment',
    resource = 'solution.CableResourceSummary';
  const types = ['objects', 'links', 'functions', 'actions'];
  const atNode = (key) => page.locator('#at-graph .at-node[data-arg="' + key + '"]');
  const taskLink = (key) => page.locator('.at-inspector .lp-task-link[data-arg="' + key + '"]');
  const countTypes = () =>
    page
      .locator('#at-graph .at-node[data-type]')
      .evaluateAll((nodes) =>
        ['objects', 'links', 'functions', 'actions'].map(
          (t) => nodes.filter((n) => n.dataset.type === t).length
        )
      );
  const detail = () => page.locator('.at-inspector').innerText();
  const tabs = () => page.locator('.titlebar [data-act=gMode]').allTextContents();
  await nav('graph');
  await page.locator('#at-graph').waitFor();
  assert.deepEqual(await tabs(), ['本体全景', '决策流', '项目实例']);
  const shelves = () => page.locator('.lp-shelf').evaluateAll((ns) => ns.map((n) => n.dataset.shelf));
  const overview = async () => {
    assert.deepEqual(await countTypes(), [12, 16, 0, 0]);
    assert.deepEqual(await shelves(), []);
    assert.equal(await page.locator('.lp-wires,.lp-entry,.lp-shelves').count(), 0);
    assert.equal(await page.locator('.ob-card').count(), 12);
    assert.equal(await page.locator('.ob-open').count(), 3);
    assert.deepEqual(await page.locator('.lp-lines span').allTextContents(), [
      '对象',
      '关系',
      '函数',
      '动作',
    ]);
    assert.equal(await page.locator('.at-inspector [data-act=atImpl]').count(), 0);
  };
  const scope = (arg) => page.locator('.titlebar [data-act=gScope][data-arg="' + arg + '"]').click();
  await overview();
  assert.deepEqual(await page.locator('.titlebar [data-act=gScope]').allTextContents(), ['定义', '本次运行']);
  assert.doesNotMatch(await page.locator('.v-graph').innerText(), /专家经验|专家方法|业务经验|链接/);
  assert.match(await page.locator('.v-graph .titlebar').innerText(), /16 条关系/);
  assert.deepEqual(
    await page.locator('.at-tree-section').evaluateAll((ns) => ns.map((n) => n.dataset.type)),
    [...types, 'methods', 'decisions', 'goal']
  );
  assert.deepEqual(
    await page.locator('.at-tree-section[open]').evaluateAll((ns) => ns.map((n) => n.dataset.type)),
    ['objects']
  );
  assert.equal(await page.locator('.lp-task,.lp-groups').count(), 0);
  assert.equal(await page.locator('.lp-task-link').count(), 3);
  assert.match(await atNode(cable).locator('.ob-functions').textContent(), /函数 2/);
  assert.match(await atNode(cable).locator('.ob-actions').textContent(), /动作 2/);
  assert.match(await atNode(resource).locator('.ob-props').textContent(), /现有数量/);
  assert.doesNotMatch(await page.locator('.at-tree').innerText(), /业务问题|本场景利旧/);
  await taskLink('solution.cable').hover();
  await overview();
  assert.ok(await page.locator('.lp-object.at-fade').count());
  assert.equal(await atNode(cable).getAttribute('aria-pressed'), 'false');
  for (const width of [768, 1180, 1440]) {
    await page.setViewportSize({ width, height: width === 1440 ? 900 : 725 });
    await page.evaluate(
      () => new Promise((done) => requestAnimationFrame(() => requestAnimationFrame(done)))
    );
    assert.ok(
      await page.locator('.ob-card').evaluateAll(
        (cards) =>
          cards.length === 12 &&
          cards.every((card) => {
            const box = card.querySelector('.core').getBoundingClientRect();
            const node = card.querySelector('.ob-name').getBoundingClientRect();
            return node.height >= 11 && node.left > box.left && node.right <= box.right;
          })
      ),
      'object card titles at ' + width
    );
  }
  await atNode(resource).press('Enter');
  assert.match(await detail(), /属性[\s\S]*核实可用量[\s\S]*关联决策/);
  assert.equal(
    await page.locator('.lp-shelves,.at-inspector .lp-detail-cap,.at-inspector [data-act=atImpl]').count(),
    0
  );
  assert.equal(await page.locator('.lp-overview .at-connector[data-flow=read]').count(), 0);
  await page.locator('.at-bar [data-act=atReset]').click();
  await atNode(cable).click();
  assert.deepEqual(await page.locator('.lp-topic h3').allTextContents(), ['电源配套', '信号接入']);
  assert.equal(await page.locator('.lp-task').count(), 3);
  assert.deepEqual(await countTypes(), [12, 16, 2, 2]);
  assert.deepEqual(await shelves(), ['methods', 'functions', 'actions']);
  assert.deepEqual(await page.locator('.lp-lines span').allTextContents(), [
    '读取',
    '影响',
    '适用',
    '关联',
    '关系',
  ]);
  assert.equal(await page.locator('.lp-shelf.lp-active').count(), 3);
  assert.match(await page.locator('.lp-shelf.ont-methods h3').textContent(), /业务方法/);
  await atNode('methods:solution.cable-reuse').press('Enter');
  assert.match(await detail(), /业务方法[\s\S]*判断思路[\s\S]*约束[\s\S]*出处/);
  assert.deepEqual(await shelves(), ['methods', 'functions', 'actions']);
  await atNode('solution.SolutionItem').click();
  assert.match(await detail(), /计算新增量/);
  assert.doesNotMatch(await detail(), /核对空间与供电/);
  await taskLink('solution.cabinet').click();
  assert.deepEqual(await shelves(), ['functions']);
  await atNode('solution.SolutionItem').click();
  assert.match(await detail(), /核对空间与供电/);
  assert.doesNotMatch(await detail(), /计算新增量|关联决策的业务方法/);
  await page.locator('.ob-back').click();
  await overview();
  assert.equal(await page.locator('.at-tree-body').evaluate((n) => n.scrollTop), 0);
  await scope('run');
  await overview();
  await scope('definition');
  await taskLink('solution.alarm').click();
  assert.deepEqual(await shelves(), ['actions']);
  assert.deepEqual(await countTypes(), [12, 16, 0, 1]);
  assert.match(await page.locator('.lp-entry').innerText(), /复核告警端点/);
  await atNode('solution.alarm').click();
  await overview();
  await taskLink('solution.cabinet').press('Enter');
  assert.deepEqual(await shelves(), ['functions']);
  assert.deepEqual(await countTypes(), [12, 16, 1, 0]);
  assert.match(await page.locator('.lp-entry').innerText(), /核对空间与供电/);
  assert.match(await detail(), /机柜处置/);
  assert.equal(await page.locator('.at-connector:not(.at-fade)').count(), 4);
  await click('atFocus');
  assert.deepEqual(await countTypes(), [4, 4, 1, 0]);
  assert.equal(await page.locator('.at-connector[aria-label*="告警端点"]').count(), 2);
  await click('atReset');
  await page.locator('#at-search').fill('CableResourceSummary');
  assert.equal(await page.locator('.at-tree [data-filter]:visible').count(), 1);
  await click('atReset');
  await page.locator('#at-search').fill('核实可用量');
  assert.ok(await page.locator('.at-tree [data-act=atPick][data-arg="' + resource + '"]').isVisible());
  await nav('agent');
  assert.equal(await page.locator('.agent-question').count(), 3);
  assert.match(await page.locator('.agent-assets').innerText(), /业务方法/);
  assert.match(await page.locator('.aq-counts').first().innerText(), /关系/);
  await page.locator('#agent-search').fill('缺口');
  assert.equal(await page.locator('.agent-question:visible').count(), 1);
  await page.locator('.agent-question h3 [data-arg="solution.cable"]').click();
  await page.locator('#at-graph').waitFor();
  assert.match(await page.locator('.question-context').innerText(), /利旧和新增/);
  assert.equal(await atNode('solution.cable').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('.lp-wires .binding').count(), 3);
  assert.ok(await page.locator('.lp-wires .read').count());
  assert.ok(await page.locator('.lp-wires .scope').count());
  await atNode('solution.cabinet').hover();
  assert.match(await detail(), /利旧和新增/);
  await click('atFocus');
  assert.equal(await page.locator('#at-search').inputValue(), '');
  assert.deepEqual(await countTypes(), [5, 4, 2, 2]);
  assert.match(await detail(), /电源线利旧评估/);
  await page.locator('.at-connector[aria-label*="现网电源线"]').press('Enter');
  assert.match(
    await detail(),
    /定义方向[\s\S]*电源线利旧评估[\s\S]*现网电源线[\s\S]*信息流向[\s\S]*现网电源线[\s\S]*电源线利旧评估/
  );
  assert.deepEqual(await countTypes(), [2, 1, 0, 0]);
  await click('locateQuestion');
  await atNode('functions:solution.cable-reuse-gap').click();
  assert.match(await detail(), /计算逻辑[\s\S]*预.*新增/);
  assert.ok((await page.locator('.at-line.dependency').count()) >= 2);
  assert.ok(await page.locator('.lp-wires .returns').count());
  assert.match(await page.locator('.lp-hover').textContent(), /读取 需求数量、计入利旧 → 返回 预计新增/);
  assert.equal(await page.locator('.lp-property').count(), 3);
  assert.match(await detail(), /读取属性[\s\S]*需求数量[\s\S]*返回属性/);
  const positions = () =>
    page.locator('.lp-object').evaluateAll((ns) => ns.map((n) => n.getAttribute('transform')));
  const beforeRun = await positions();
  await scope('run');
  assert.deepEqual(await positions(), beforeRun);
  assert.match(await detail(), /实际依赖[\s\S]*用线需求[\s\S]*计入利旧[\s\S]*新增电源线/);
  assert.match(await page.locator('.lp-formula').innerText(), /max\(6 − 3, 0\) = 3 根/);
  await click('locateQuestion');
  assert.match(await detail(), /人工修订/);
  assert.match(await detail(), /114米/);
  assert.match(await detail(), /未记录采用/);
  assert.match(await detail(), /未记录执行/);
  assert.ok(await page.locator('.lp-pages [data-act=openTrace]').count());
  assert.equal(await page.locator('.lp-object-count').innerText(), '4 / 5');
  assert.equal(await page.locator('.lp-object .lp-dot.is-manual').count(), 1);
  assert.equal(await page.locator('.lp-shelf.ont-functions h3 small').innerText(), '2 / 2');
  await page.locator('.lp-pages [data-act=openTrace]').filter({ hasText: 'P4' }).click();
  await page.locator('.tr-output').waitFor();
  await nav('graph');
  assert.equal(await page.locator('.lp-wires .scope').count(), 0);
  assert.equal(await page.locator('.lp-wires .binding').count(), 1);
  await click('gMode', 'flow');
  await page.locator('#run-task').waitFor();
  assert.equal(await page.locator('#run-task').inputValue(), 'solution.cable');
  assert.match(await page.locator('.graph-stage').innerText(), /114米/);
  await click('runCapability', 'functions:solution.cable-reuse-gap');
  assert.match(await detail(), /实际依赖/);
  await scope('definition');
  await atNode(resource).press('Enter');
  assert.match(await detail(), /关联决策的业务方法/);
  assert.equal(await page.locator('.lp-wires .scope').count(), 0);
  assert.match(await detail(), /关联决策[\s\S]*电源线利旧[\s\S]*哪些能力用到它/);
  await click('locateQuestion');
  await atNode('actions:solution.estimate').click();
  assert.match(await detail(), /核验函数[\s\S]*数量与许可核验[\s\S]*电源线工程量估算/);
  assert.equal(await page.locator('.lp-wires .write').count(), 0);
  assert.ok((await page.locator('.at-fade').count()) > 0);
  await click('atFocus');
  assert.equal(await page.locator('.at-node[data-type=objects][aria-label*="工程量估算"]').count(), 0);
  const svgState = () => page.locator('#lp-svg .at-viewport').getAttribute('transform');
  const resetView = await svgState();
  await click('atZoom', '1.2');
  assert.notEqual(await svgState(), resetView);
  await click('atFit');
  assert.equal(await svgState(), resetView);
  await click('atWide');
  await page.locator('.atlas.is-wide').waitFor();
  await page.keyboard.press('Escape');
  await click('gMode', 'flow');
  await page.locator('.g-node.sel[data-arg="' + cable + '"]').waitFor();
  assert.ok(await page.locator('.g-node[data-arg="' + resource + '"]').isVisible());
  assert.equal(await page.locator('.g-node[data-arg="solution.CabinetAssessment"]').count(), 0);
  await click('gMode', 'project');
  assert.match(await page.locator('.g-detail').innerText(), /实例对应的定义/);
  await scope('run');
  await page.locator('.g-node[data-act=gPage]').first().waitFor();
  assert.equal(await page.locator('#gCase').inputValue(), cable);
  await click('returnAgent');
  await page.locator('.agent-question.last[data-question="solution.cable"]').waitFor();
  await page.locator('#agent-search').fill('');
  await click('agentDecision', 'solution.cabinet');
  assert.equal(await page.locator('#run-task').inputValue(), 'solution.cabinet');
  await scope('definition');
  await page.locator('.g-node.sel[data-arg="solution.CabinetAssessment"]').waitFor();
  await click('gMode', 'atlas');
  assert.equal(await atNode('solution.cabinet').getAttribute('aria-pressed'), 'true');
  await click('exitQuestion');
  assert.equal(await page.locator('.question-context').count(), 0);
  await click('atReset');
  await click('gMode', 'flow');
  await page.locator('.g-node.sel').waitFor();
  await click('gPick', 'solution.CabinetAssessment');
  assert.ok((await page.locator('.liquid').count()) >= 4);
  assert.doesNotMatch(await page.locator('.io-flow').innerText(), /复用机柜/);
  await scope('run');
  assert.match(await page.locator('.lp-results').innerText(), /复用机柜/);
  await scope('definition');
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
  await scope('run');
  await page.locator('#gCase').selectOption('solution.CableReuseAssessment');
  await page.locator('.g-node[data-act=gEvidence]').first().click();
  await page.locator('dialog .ev-link').first().waitFor();
  await click('close');
  await page.locator('.g-node[data-act=gPage]').first().click();
  await page.locator('dialog [data-act=openTrace]').first().waitFor();
  await click('close');
  await page.locator('.g-detail [data-act=graphDefinition]').first().click();
  await page.locator('dialog[open]').waitFor();
  await click('close');
  await click('gMode', 'atlas');
  await page
    .locator('.at-inspector details')
    .filter({ hasText: '项目数据与判断' })
    .evaluate((el) => (el.open = true));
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
    for (const route of ['work', 'agent', 'graph', 'trace', 'report', 'knowledge', 'dora', 'tour']) {
      await nav(route);
      if (route === 'graph' && width === 390) {
        await page.locator('.at-bar [data-act=atReset]').click();
        await atNode(cable).click();
        assert.deepEqual(await shelves(), ['methods', 'functions', 'actions']);
        assert.ok(await page.locator('.lp-groups').evaluate((n) => n.scrollWidth <= n.clientWidth + 2));
        await page.locator('.ob-back').click();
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
  await nav('agent');
  assert.equal(await page.locator('.agent-question').count(), 1);
  await nav('graph');
  await page.locator('.at-bar [data-act=atReset]').click();
  assert.deepEqual(await countTypes(), [3, 2, 0, 0]);
  await atNode('inventory.Recount').press('Enter');
  assert.deepEqual(await shelves(), ['functions', 'actions']);
  assert.equal(await page.locator('.lp-entry[data-type=methods]').count(), 0);
  await nav('agent');
  await click('agentQuestion', 'inventory.review');
  await page.locator('#at-graph').waitFor();
  assert.deepEqual(await countTypes(), [3, 2, 1, 1]);
  await click('gMode', 'flow');
  await page.locator('.g-node.sel').waitFor();
  assert.doesNotMatch(await page.locator('.io-flow').innerText(), /建议复盘/);
  await scope('run');
  assert.match(await page.locator('.lp-results').innerText(), /建议复盘/);
  await scope('definition');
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
  await nav('agent');
  assert.equal(await page.locator('.agent-question').count(), 0);
  await click('agentMap');
  await page.locator('.atlas').waitFor();
  assert.deepEqual(await tabs(), ['本体全景', '决策流', '项目实例']);
  await click('gMode', 'flow');
  assert.match(await page.locator('.graph-stage').innerText(), /业务判断/);
  await click('gMode', 'project');
  assert.match(await page.locator('.graph-stage').innerText(), /没有匹配的项目实例/);
  // A real imported candidate with no decisions. Two questions refer to the
  // same object, a third is unbound, and an ordinary link is not a flow.
  const seed = spawnSync(
    python,
    [
      '-c',
      `
from pathlib import Path
import sys
from examples.delivery import FIXTURE
from kowiki import learning, registry
from kowiki.sources import Sources, read_mapping
from kowiki.studio import projects
from kowiki.studio.store import Store

db = Store(Path(sys.argv[1]))
folder = Path(sys.argv[1]) / "import-test"
learning.init(folder, "counts", "核对批次", "stock")
draft = read_mapping(FIXTURE / "draft.yaml")
del draft["questions"]["counted"]["object"]
draft["questions"]["other"] = dict(question="批次名称？", object="Batch", acceptance="列明批次。")
draft["questions"]["unknown"] = dict(question="批次是否需要处置？", acceptance="请专家补充。")
evidence = draft["findings"][0]["evidence"][:2]
draft["findings"].extend([
    dict(question="other", answer="A 批次和 B 批次", basis="observed", evidence=evidence),
    dict(question="unknown", answer="待核", basis="open", evidence=evidence, limits="只有核对数量。"),
])
(folder / "draft.yaml").write_text(registry.dump(draft), encoding="utf-8")
src = Sources(folder)
src.add(FIXTURE / "before.csv", "scan@1", "input")
src.add(FIXTURE / "history.txt", "report@1", "history")
learning.check(folder, freeze="first")
s = projects.ingest(db, "mapped", "映射验证", folder, candidate="first")
s["fields"]["answer1"]["value"] = "甲"
s["fields"]["answer2"]["value"] = "乙"
db.create(s)
`,
      dir,
    ],
    { env: rawEnv, encoding: 'utf8' }
  );
  assert.equal(seed.status, 0, seed.stderr);
  await page.reload();
  await click('projects');
  await click('choose', 'mapped');
  await page.locator('button.proj').filter({ hasText: '映射验证' }).waitFor();
  await nav('agent');
  assert.match(await page.locator('.agent-goal').innerText(), /核对批次/);
  assert.equal(await page.locator('.agent-question').count(), 3);
  const unbound = page.locator('[data-question="stock.unknown"]');
  assert.match(await unbound.innerText(), /尚未绑定对象/);
  assert.equal(await unbound.locator('button').count(), 0);
  assert.equal(await act('agentDecision').count(), 0);
  await click('agentQuestion', 'stock.counted');
  await atNode('stock.Batch').waitFor();
  assert.equal(await page.locator('.lp-task').count(), 0);
  assert.deepEqual(await shelves(), []);
  await click('atFocus');
  assert.deepEqual(await countTypes(), [2, 1, 0, 0]);
  await click('gMode', 'flow');
  assert.match(await page.locator('.graph-stage').innerText(), /没有关联决策/);
  await click('gMode', 'project');
  await scope('run');
  assert.match(await page.locator('.graph-stage').innerText(), /甲/);
  assert.doesNotMatch(await page.locator('.graph-stage').innerText(), /乙/);
  await click('returnAgent');
  await click('agentQuestion', 'stock.other');
  await page.locator('#at-graph').waitFor();
  await click('gMode', 'project');
  assert.match(await page.locator('.graph-stage').innerText(), /乙/);
  assert.doesNotMatch(await page.locator('.graph-stage').innerText(), /甲/);
  // Stress the read-only projection in this tab. A judgement on a plain
  // object needs no new type. Independent populated objects are not a trace.
  await nav('graph');
  await click('gMode', 'atlas');
  await page.locator('.at-bar [data-act=atReset]').click();
  await page.evaluate(async () => {
    const { U } = await import('/ui.js');
    const s = structuredClone(U.s);
    s.agent.questions = {};
    s.graph = { ...s.graph, objects: {}, actions: {}, methods: {}, functions: {}, links: {} };
    s.trace = {};
    s.facts = {};
    s.controls = {};
    for (let i = 0; i < 24; i++) {
      const id = 'test.A' + i,
        source = 'test.B' + i,
        fn = 'test.f' + i,
        q = 'test.q' + i;
      s.agent.questions[q] = {
        topic: '分组 ' + Math.floor(i / 5),
        question: '如何交付 ' + i,
        decision: '交付选择 ' + i,
        object: id,
      };
      s.graph.objects[id] = {
        label: '方案 ' + i,
        functions: [fn],
        properties: { result: { label: '选择' } },
      };
      s.graph.objects[source] = { label: '输入 ' + i, properties: { source: { label: '条件' } } };
      s.graph.functions[fn] = { label: '核对 ' + i, reads: [source + '.source'], returns: id + '.result' };
      s.graph.links['link' + i] = { from: id, to: source, role: 'input', name: '读取 ' + i };
      s.facts['in' + i] = { kind: 'input', object: source, parents: [], label: '条件', value: i };
      s.facts['out' + i] = {
        kind: 'proposal',
        object: id,
        question: q,
        parents: [],
        label: '交付建议',
        value: '建议 ' + i,
      };
    }
    U.s = s;
    U.render();
  });
  await page.locator('#at-search').fill('test.q23');
  await page.locator('#at-search').press('Enter');
  assert.equal(await page.locator('.lp-task').count(), 24);
  assert.equal(await page.locator('.lp-object').count(), 48);
  assert.equal(await page.locator('.lp-entry').count(), 1);
  assert.deepEqual(await shelves(), ['functions']);
  for (const selector of ['.lp-task.lp-picked', '.lp-entry.lp-related']) {
    assert.ok(
      await page.locator(selector).evaluate((el) => {
        const b = el.getBoundingClientRect(),
          r = el.closest('.scroll').getBoundingClientRect();
        return (
          b.left >= r.left - 1 && b.right <= r.right + 1 && b.top >= r.top - 1 && b.bottom <= r.bottom + 1
        );
      })
    );
  }
  await scope('run');
  assert.match(await detail(), /待评审/);
  assert.match(await detail(), /工作稿未引用/);
  assert.equal(await page.locator('.at-connector[data-flow=read]').count(), 0);
  await click('atFocus');
  assert.deepEqual(await countTypes(), [2, 1, 1, 0]);
  // Sharing an object must not silently select the first question. A
  // decision without a question also keeps its scope when opening a function.
  await page.locator('.ob-back').click();
  await scope('definition');
  await page.evaluate(async () => {
    const { U } = await import('/ui.js');
    const s = structuredClone(U.s);
    s.agent.questions['test.copy'] = { ...s.agent.questions['test.q1'], decision: '备选处置' };
    delete s.agent.questions['test.q2'];
    s.graph.objects['test.A2'].role = 'decision';
    for (const i of [1, 2]) {
      const k = 'test.m' + i;
      s.graph.methods[k] = {
        title: '复核规则 ' + i,
        applies_to: ['test.A' + i],
        version: '1.0.0',
        body: '核实条件',
      };
    }
    U.s = s;
    U.render();
  });
  assert.deepEqual(await shelves(), []);
  await atNode('test.A1').press('Enter');
  assert.deepEqual(await shelves(), []);
  assert.equal(await page.locator('.at-inspector .lp-task-link').count(), 2);
  await taskLink('test.copy').click();
  assert.match(await detail(), /备选处置/);
  assert.deepEqual(
    await page
      .locator('.lp-entry[data-type=methods]')
      .evaluateAll((rows) => rows.map((row) => row.dataset.id)),
    ['test.m1']
  );
  await page.locator('.ob-back').click();
  await atNode('test.A2').press('Enter');
  await atNode('functions:test.f2').click();
  assert.equal(await page.locator('.question-context').count(), 0);
  assert.deepEqual(await shelves(), ['methods', 'functions']);
  assert.equal(await page.locator('.lp-entry[data-type=methods]').getAttribute('data-id'), 'test.m2');
  await page.locator('.ob-back').click();
  assert.deepEqual(await shelves(), []);
  assert.deepEqual(errors, []);
  console.log(
    'PASS · slides, chat, impact, diagrams, lineage, Agent questions, ontology, flow, instances, library, DORA, reports, tour, 3 widths, authenticated generic project'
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
