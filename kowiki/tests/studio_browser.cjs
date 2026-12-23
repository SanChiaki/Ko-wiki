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
  assert.equal(await page.locator('.thumb').count(), 1);
  assert.equal(await page.locator('.rail a[href="#tour"]').count(), 0);
  assert.equal(await act('viewEdit', 'extension').count(), 0);
  await click('journey');
  await click('pathTab', 'expert');
  assert.match(await page.locator('dialog[open]').innerText(), /核对本体/);
  await click('close');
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
  const shelves = () =>
    page.locator('.lp-entry').evaluateAll((nodes) => [...new Set(nodes.map((n) => n.dataset.type))]);
  const scope = (arg) => page.locator('.g-tools [data-act=gScope][data-arg="' + arg + '"]').click();
  await page.locator('button.proj').filter({ hasText: '盘点复核' }).waitFor();
  await nav('agent');
  assert.equal(await page.locator('.agent-question').count(), 1);
  assert.equal(await page.locator('a[href="#center"], [data-arg="center"]').count(), 0);
  await click('gModules');
  assert.match(await page.locator('dialog[open]').innerText(), /项目选版/);
  assert.equal(await page.locator('dialog[open] [data-act=vcCompare]').count(), 0);
  await click('close');
  // A bookmark from a previous release still opens the current project's graph.
  await page.goto(host + '/#center');
  await page.locator('main.v-graph').waitFor();
  assert.equal(new URL(page.url()).hash, '#graph');
  await nav('agent');
  await nav('graph');
  await page.locator('.at-bar [data-act=atReset]').click();
  assert.deepEqual(await countTypes(), [2, 0, 0, 0]);
  assert.equal(await atNode('inventory.Recount').count(), 0);
  assert.equal(await page.locator('.at-inspector, .ob-lens').count(), 0);
  const layer = page.locator('[data-act=atLayers]');
  assert.equal(await layer.getAttribute('aria-pressed'), 'false');
  assert.equal(await page.locator('.ob-band, [data-act=atFoldAll]').count(), 0);
  await click('atLayers');
  assert.equal(await layer.getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('.ob-band').count(), 2);
  await click('atFoldAll');
  assert.equal(await page.locator('.ob-stack').count(), 2);
  assert.equal(await page.locator('.lp-object').count(), 0);
  await page.locator('.ob-stack').first().press('Enter');
  assert.equal(await page.locator('.lp-object').count(), 1);
  await click('atFoldAll');
  const businessState = () =>
    page.evaluate(async () => {
      const { U } = await import('/ui.js');
      return JSON.stringify([U.s.rev, U.s.agent, U.s.graph, U.s.facts]);
    });
  const initial = await businessState();
  await click('atLayers');
  assert.equal(await page.locator('.ob-band').count(), 0);
  assert.equal(await page.locator('.lp-object').count(), 2);
  await atNode('inventory.Batch').click();
  await page.locator('#at-layer').selectOption('0');
  assert.match(await atNode('inventory.Batch').getAttribute('class'), /band-0/);
  await page.reload();
  await atNode('inventory.Batch').waitFor();
  assert.match(await atNode('inventory.Batch').getAttribute('class'), /band-0/);
  await atNode('inventory.Batch').click();
  await click('atRestoreLayers');
  assert.match(await atNode('inventory.Batch').getAttribute('class'), /band-1/);
  assert.equal(await businessState(), initial);
  assert.equal(await taskLink('inventory.review').count(), 1);
  assert.deepEqual(await shelves(), []);
  await taskLink('inventory.review').press('Enter');
  assert.equal(await page.locator('.lp-wires .read').count(), 1);
  assert.equal(await page.locator('.lp-wires .effect').count(), 1);
  assert.match(await page.locator('.ob-lens .ob-reason').textContent(), /绝对差额/);
  assert.equal(await page.locator('.ob-checks').count(), 0);
  assert.deepEqual(await shelves(), ['functions', 'actions']);
  assert.equal(await page.locator('.lp-entry[data-type=methods]').count(), 0);
  assert.equal(await page.locator('[data-act=gScope], [data-act=atRun]').count(), 0);
  await click('atWide');
  assert.equal(await page.locator('.atlas.is-wide [data-act=gScope]').count(), 0);
  await click('atWide');
  await click('atProject');
  assert.equal(await page.locator('[data-act=gScope]').count(), 0);
  assert.match(await page.locator('.ob-lens .ob-reason').textContent(), /建议复盘/);
  assert.equal(await page.locator('.lp-wires .read').count(), 1);
  assert.equal(await page.locator('.lp-wires .effect').count(), 0);
  await click('gEvidenceMap');
  assert.equal(await page.locator('#gCase').inputValue(), 'inventory.Recount');
  assert.equal(await page.locator('[data-act=gScope]').count(), 0);
  await click('gEvidenceMap');
  assert.equal(await atNode('inventory.review').getAttribute('aria-pressed'), 'true');
  await click('gMode', 'atlas');
  assert.equal(await page.locator('.lp-wires .effect').count(), 1);
  await nav('agent');
  await click('agentQuestion', 'inventory.review');
  await page.locator('#at-graph').waitFor();
  assert.deepEqual(await countTypes(), [2, 0, 1, 1]);
  await click('gMode', 'flow');
  await page.locator('.g-node.sel').waitFor();
  assert.doesNotMatch(await page.locator('.io-flow').innerText(), /建议复盘/);
  assert.deepEqual(await page.locator('[data-act=gScope]').allTextContents(), ['决策逻辑', '本次判断']);
  await scope('run');
  assert.match(await page.locator('.lp-results').innerText(), /建议复盘/);
  await click('gMode', 'atlas');
  assert.equal(await page.locator('[data-act=gScope], .lp-results, .lp-dot').count(), 0);
  assert.match(await detail(), /绝对差额超过允许差额时建议复盘/);
  assert.doesNotMatch(await detail(), /本次结果|输入与出处|稿件引用/);
  await click('gMode', 'project');
  await click('openJudgment');
  assert.equal(await page.locator('[data-act=gScope][data-arg=run]').getAttribute('aria-pressed'), 'true');
  assert.match(await page.locator('.lp-results').innerText(), /建议复盘/);
  await scope('definition');
  await nav('report');
  await page.locator('.score-hero').waitFor();
  assert.match(await page.locator('.score-hero').innerText(), /覆盖不完整/);
  await nav('work');
  await click('exports');
  const bundle = await download('file', 'bundle');
  assert.ok(fs.statSync(await bundle.path()).size > 2048);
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
  assert.match(await page.locator('.ob-lens').textContent(), /当前修订没有判断记录/);
  assert.equal(await page.locator('.lp-wires .read, .lp-wires .effect').count(), 0);
  await click('gEvidenceMap');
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
  assert.equal(await page.locator('[data-act=gScope]').count(), 0);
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
    s.agent.decisions = {};
    s.agent.dependencies = {};
    s.graph = { ...s.graph, objects: {}, actions: {}, functions: {}, links: {} };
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
  assert.equal(await page.locator('.lp-cluster').count(), 6);
  // This is a different project. It must not inherit the inventory graph's layout.
  assert.equal(await layer.getAttribute('aria-pressed'), 'false');
  assert.equal(await page.locator('.ob-band').count(), 0);
  assert.equal(await page.locator('.ob-stack').count(), 6);
  await click('atLayers');
  assert.equal(await page.locator('.lp-object').count(), 0);
  assert.equal(await page.locator('.ob-stack').count(), 2);
  assert.equal(await page.locator('.ob-caption text').textContent(), '24 条链接');
  await page.locator('.ob-stack').first().press('Enter');
  assert.equal(await page.locator('dialog[open] [data-act=atPick]').count(), 24);
  await page.keyboard.press('Escape');
  await page.locator('[data-act=atRelations]').press('Enter');
  assert.equal(await page.locator('dialog[open] [data-act=atLink]').count(), 24);
  await page.locator('dialog[open] [data-act=atLink]').first().click();
  assert.equal(await page.locator('dialog[open]').count(), 0);
  assert.equal(await page.locator('.lp-object').count(), 2);
  await page.locator('.lp-group-back').click();
  await page.locator('.lp-cluster').first().press('Enter');
  assert.equal(await page.locator('.lp-object').count(), 9);
  await page.locator('.lp-group-back').click();
  assert.equal(await page.locator('.dn-row').count(), 24);
  assert.equal(await page.locator('.dn-list details').count(), 5);
  await page.locator('[data-dn-fold]').click();
  assert.equal(await page.locator('.dn-row:visible').count(), 0);
  await page.locator('[data-dn-fold]').click();
  await page.locator('#dn-query').fill('输入 23');
  assert.equal(await page.locator('.dn-row:visible').count(), 1);
  await page.locator('#dn-query').press('Enter');
  await page.locator('#dn-query').press('Escape');
  assert.equal(await page.locator('.dn-row:visible').count(), 24);
  await click('dnToggle');
  assert.equal(await page.locator('.dn-panel').count(), 0);
  await click('dnToggle');
  assert.equal(await page.locator('.dn-row[aria-pressed=true]').getAttribute('data-id'), 'test.q23');
  assert.equal(await page.locator('.at-tree [data-type="decisions"] [data-act="atTask"]').count(), 24);
  assert.equal(await page.locator('.lp-object').count(), 2);
  assert.equal(await atNode('test.B23').count(), 1);
  assert.equal(await page.locator('.lp-entry').count(), 1);
  assert.deepEqual(await shelves(), ['functions']);
  for (const selector of ['.dn-row[aria-pressed=true]', '.lp-entry.lp-related']) {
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
  assert.equal(await page.locator('[data-act=gScope], .lp-results').count(), 0);
  await click('gMode', 'project');
  assert.match(await detail(), /待评审/);
  assert.match(await detail(), /工作稿未引用/);
  assert.equal(await page.locator('.at-connector').count(), 0);
  assert.equal(await page.locator('.lp-wires .read').count(), 0);
  await click('atFocus');
  // A declared link and function do not prove that either was used.
  assert.deepEqual(await countTypes(), [2, 0, 0, 0]);
  await click('gMode', 'atlas');
  await click('gMode', 'flow');
  assert.equal(await act('gFlowRange', 'direct').getAttribute('aria-pressed'), 'true');
  assert.equal(await page.locator('.g-node').count(), 2);
  await click('gFlowRange', 'all');
  assert.equal(await page.locator('.g-node').count(), 48);
  assert.ok(await page.locator('.g-locator').isVisible());
  await click('gFlowRange', 'chain');
  assert.equal(await page.locator('.g-node').count(), 2);
  await click('gMode', 'atlas');
  // Sharing an object must not silently select the first question. A
  // decision without a question also keeps its scope when opening a function.
  await page.locator('.ob-back').click();
  assert.equal(await page.locator('[data-act=gScope]').count(), 0);
  await page.evaluate(async () => {
    const { U } = await import('/ui.js');
    const s = structuredClone(U.s);
    s.agent.questions['test.copy'] = { ...s.agent.questions['test.q1'], decision: '备选处置' };
    delete s.agent.questions['test.q2'];
    const record = s.graph.objects['test.A2'];
    s.agent.decisions['test.A2'] = {
      label: record.label,
      functions: record.functions,
      results: record.properties,
    };
    s.agent.dependencies.link2 = s.graph.links.link2;
    delete s.graph.links.link2;
    delete s.graph.objects['test.A2'];
    for (const i of [1, 2]) {
      const k = 'test.m' + i;
      s.graph.functions[k] = {
        label: '复核规则 ' + i,
        kind: 'logic',
        sourceRef: k,
        version: '1.0.0',
        statement: '核实条件',
      };
      (i === 1 ? s.graph.objects['test.A1'] : s.agent.decisions['test.A2']).functions.push(k);
    }
    U.s = s;
    U.render();
  });
  assert.deepEqual(await shelves(), []);
  // Exact citations only. Being in scope is not proof that a function was used.
  assert.deepEqual(
    await page.evaluate(async () => {
      const { U } = await import('/ui.js');
      const { evidence } = await import('/projection.js');
      const original = U.s;
      const check = (record) => {
        const s = structuredClone(original);
        Object.assign(s.facts.out1, record);
        U.s = s;
        return evidence('functions', 'test.m1').state;
      };
      const states = [
        check({ methods: [{ id: 'test.m1', version: '1.0.0' }] }),
        check({ methodRefs: ['test.m1@2.0.0'] }),
        check({ methodRefs: ['test.m1@1.0.0'] }),
        check({ judgment: { methodRefs: [{ key: 'test.m1', version: '1.0.0' }] } }),
        check({ methodRefs: 'test.m1@1.0.0' }),
        check({ function: 'test.m1' }),
      ];
      U.s = original;
      return states;
    }),
    ['absent', 'absent', 'seen', 'seen', 'seen', 'absent']
  );
  await page.locator('#at-search').fill('test.A1');
  await page.locator('.at-tree [data-act=atPick][data-arg="test.A1"]').click();
  assert.deepEqual(await shelves(), []);
  assert.equal(await page.locator('.at-inspector .lp-task-link').count(), 2);
  await taskLink('test.copy').click();
  assert.match(await detail(), /备选处置/);
  assert.deepEqual(
    await page
      .locator('.lp-entry[data-type=functions][data-id^="test.m"]')
      .evaluateAll((rows) => rows.map((row) => row.dataset.id)),
    ['test.m1']
  );
  await page.locator('.ob-back').click();
  await click('atBrowse');
  await page.locator('#at-finder').fill('复核规则不存在');
  assert.equal(await page.locator('.at-side-browser .at-tree-btn:visible').count(), 0);
  await page.locator('#at-finder').fill('@test.A2');
  await page.locator('.at-side-browser [data-arg="@test.A2"]').press('Enter');
  await atNode('functions:test.f2').click();
  assert.equal(await page.locator('.question-context').count(), 0);
  assert.deepEqual(await shelves(), ['functions']);
  assert.equal(
    await page.locator('.lp-entry[data-type=functions][data-id^="test.m"]').getAttribute('data-id'),
    'test.m2'
  );
  await atNode('functions:test.m2').click();
  await click('atFocus');
  assert.equal(await atNode('test.B2').count(), 1);
  assert.equal(await page.locator('.lp-wires .scope').count(), 0);
  await page.locator('.ob-back').click();
  assert.deepEqual(await shelves(), []);
  assert.deepEqual(errors, []);
  console.log(
    'PASS · core only, guide, exports, stock, agent, ontology, graph, reports, authenticated generic project'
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
