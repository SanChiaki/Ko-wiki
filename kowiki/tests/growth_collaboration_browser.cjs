/* One synthetic revision in three independent desktop sessions. No live model or user data. */
const { chromium } = require('playwright');
const { signIn } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

const server = spawn(
  process.env.PYTHON || 'python3',
  [
    '-u',
    '-c',
    `
import contextlib, io, json, sys, threading
from kowiki.tests.test_growth_collaboration import GrowthCollaboration, TEAM
from kowiki.studio import server
from kowiki.tests.studio_accounts import account
fixture = GrowthCollaboration()
with contextlib.redirect_stdout(io.StringIO()):
    fixture.start()
try:
    http = server.Server(fixture.store)
    users = [account(fixture.store, n, 'developer', [TEAM]) for n in ('甲', '乙')]
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port, *users]))
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
finally:
    fixture.doCleanups()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] }
);

let browser;
const errors = [];
async function main() {
  const reader = createInterface({ input: server.stdout });
  const [port, one, two] = JSON.parse((await once(reader, 'line'))[0]);
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  async function answer(user, key, by) {
    const p = await browser.newPage({ viewport: { width: 1440, height: 930 } });
    p.setDefaultTimeout(7500);
    p.on('pageerror', (err) => errors.push(err.message));
    await p.goto('http://127.0.0.1:' + port + '/builder.html#agents');
    await signIn(p, user);
    await p.locator('[data-act=open]').first().click();
    await p.locator('[data-act=doraGrowth][data-arg=' + key + ']').click();
    const f = p.locator('form[data-form=replyGrowth]');
    for (const dim of 'DORA') await f.locator('[name=' + dim + ']').fill(by + dim);
    return p;
  }

  async function submit(p) {
    const response = p.waitForResponse(
      (r) => r.request().method() === 'POST' && r.request().postDataJSON().op === 'replyGrowth'
    );
    await p.locator('form[data-form=replyGrowth] button[type=submit]').click();
    const r = await response;
    await p.locator('body:not([aria-busy="true"])').waitFor();
    return [r.status(), await r.json()];
  }

  const [first, second, stale] = await Promise.all([
    answer(one, 'chase', '甲'),
    answer(two, 'receipt', '乙'),
    answer(two, 'chase', '乙草稿'),
  ]);
  // Make the most recent edit a different judgment from the one being compared.
  assert.equal((await submit(first))[0], 200);
  const [code, saved] = await submit(second);
  assert.equal(code, 200);
  assert.equal(saved.updated, true);
  assert.equal((await submit(stale))[0], 409);
  const conflict = await stale.locator('#conflict').innerText();
  assert.match(conflict, /甲 保存的答复/);
  assert.match(conflict, /甲A/);
  assert.doesNotMatch(conflict, /receipt/);
  assert.equal(await stale.locator('dialog [name=A]').inputValue(), '乙草稿A');
  await stale.locator('[data-act=draft-open]').click();
  await stale.locator('[data-act=draft]').waitFor();
  const labels = await stale.locator('.growth-talk').allTextContents();
  assert.ok(labels[0].includes('甲 · 已答复'));
  assert.ok(labels[1].includes('乙 · 已答复'));
  await stale.locator('[data-act=draft]').click();
  assert.match(await stale.locator('dialog [name=saved]').inputValue(), /乙草稿A/);
  assert.deepEqual(errors, []);
  console.log('OK separate DORA decisions merged, correct author compared, conflicting draft retained');
}

main()
  .catch((err) => {
    console.error(err);
    process.exitCode = 1;
  })
  .finally(async () => {
    await browser?.close();
    server.stdin.end('\n');
  });
