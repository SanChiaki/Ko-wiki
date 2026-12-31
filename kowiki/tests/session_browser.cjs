/* Exercise account switching, password changes and sign-out across both Studio entry points. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { randomBytes } = require('node:crypto');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { signIn } = require('./browser_accounts.cjs');

const server = spawn(process.env.PYTHON || 'python3', ['-u', '-c', `
import json, sys, tempfile, threading
from kowiki.studio import projects, server
from kowiki.studio.store import Store
from kowiki.tests.studio_accounts import account

with tempfile.TemporaryDirectory() as tmp, tempfile.TemporaryDirectory() as lab_dir:
    store = Store(tmp)
    store.create(projects.new(store, "alpha", "开发工作稿"))
    store.create(projects.new(store, "beta", "业务工作稿"))
    developer = account(store, "开发甲", "developer", ["team-a", "alpha"])
    user = account(store, "业务乙", "user", ["beta"])
    with server.Server(store) as http, server.Server(Store(lab_dir), builder_lab=True) as lab:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        threading.Thread(target=lab.serve_forever, daemon=True).start()
        print(json.dumps([http.server_port, developer, user, lab.server_port]))
        sys.stdin.readline()
        lab.shutdown()
        http.shutdown()
`], { stdio: ['pipe', 'pipe', 'inherit'] });
let browser;

async function main() {
  const [port, developer, user, labPort] = JSON.parse((await once(createInterface({ input: server.stdout }), 'line'))[0]);
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH || undefined });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const other = await browser.newContext();
  const errors = [];
  const open = async (ctx, path, unavailable) => {
    const p = await ctx.newPage();
    p.setDefaultTimeout(7500);
    p.on('pageerror', (e) => errors.push(e.message));
    const requests = [];
    if (unavailable) {
      p.on('request', r => requests.push(new URL(r.url()).pathname));
      await p.route('**/' + unavailable, route => route.abort('failed'), { times: 1 });
    }
    await p.goto(base + path);
    if (unavailable) {
      await form(p).waitFor();
      assert.ok(!requests.includes('/' + unavailable));
      assert.deepEqual(requests.filter(path => path.endsWith('.js')).sort(),
        ['/account.js', '/session.js', '/start.js', '/ui.js']);
      assert.equal(requests.filter(path => path === '/api/info').length, 1);
    }
    return p;
  };
  const action = (p, name) => p.locator('[data-act="' + name + '"]:visible').first().click();
  const form = (p) => p.locator('form[data-form=login]:visible');
  const reject = async (p, person) => {
    await form(p).locator('[name=username]').fill(person.username);
    await form(p).locator('[name=password]').fill(person.password);
    const failed = p.waitForResponse((r) => r.url().endsWith('/api/studio/login'));
    await form(p).locator('button[type=submit]').click();
    assert.equal((await failed).status(), 401);
    await form(p).locator('[role=alert]').waitFor();
    assert.equal(await p.locator('button.ws-context').count(), 0);
  };

  // Anonymous login must not depend on the editor or the Agent catalog.
  const interrupted = await other.newPage();
  interrupted.setDefaultTimeout(7500);
  await interrupted.route('**/start.js', route => route.abort('failed'), { times: 1 });
  await interrupted.goto(base + '/');
  await assert.rejects(signIn(interrupted, user), /Studio 启动失败/);
  await interrupted.route('**/account.js', route => route.abort('failed'), { times: 1 });
  await interrupted.goto(base + '/');
  await action(interrupted, 'retryStudio');
  await form(interrupted).waitFor();
  await interrupted.close();
  const guest = await open(other, '/builder.html', 'build-catalog.js');
  await guest.close();
  const work = await open(context, '/?project=beta#work', 'editor.js');
  assert.equal(await work.locator('[data-act=lab]').count(), 0);
  await reject(work, { ...user, password: developer.password });
  await signIn(work, user);
  // The first authenticated download fails. Reload must preserve the selected project.
  await work.locator('#root [data-act=retryStudio]').waitFor();
  assert.equal(await form(work).count(), 0);
  await action(work, 'retryStudio');
  await work.locator('button.ws-context').filter({ hasText: '业务工作稿' }).waitFor();
  await action(work, 'account');
  await action(work, 'switchAccount');
  await signIn(work, developer);
  await work.locator('button.ws-context').filter({ hasText: '开发工作稿' }).waitFor();
  assert.doesNotMatch(await work.locator('body').innerText(), /业务工作稿/);
  const second = await open(other, '/');
  await signIn(second, developer);
  await second.locator('button.ws-context').waitFor();
  const builder = await open(context, '/builder.html');
  await action(builder, 'login');
  await action(builder, 'password');
  const pass = builder.locator('form[data-form=password]');
  const updated = { ...developer, password: randomBytes(24).toString('hex') };
  await pass.locator('[name=currentPassword]').fill(developer.password);
  await pass.locator('[name=newPassword]').fill(updated.password);
  await pass.locator('[name=confirmPassword]').fill(user.password);
  await pass.locator('[type=submit]').click();
  await pass.locator('[role=alert]').waitFor();
  await pass.locator('[name=confirmPassword]').fill(updated.password);
  const change = builder.waitForResponse((r) => r.url().endsWith('/api/studio/password'));
  await pass.locator('[type=submit]').click();
  assert.equal((await change).status(), 200);
  await second.reload();
  await reject(second, developer);
  await signIn(second, updated);
  await second.locator('button.ws-context').waitFor();
  await work.locator('button.ws-context').waitFor();
  await action(builder, 'login');
  await action(builder, 'logout');
  await Promise.all([form(work).waitFor(), form(builder).waitFor()]);
  assert.equal(await work.locator('button.ws-context').count(), 0);
  assert.equal(await builder.locator('.welcome').count(), 0);
  await second.reload();
  await second.locator('button.ws-context').waitFor();
  // A lab uses its own workspace and browser context. The picker still issues a session.
  const lab = await browser.newPage();
  lab.setDefaultTimeout(7500);
  lab.on('pageerror', (e) => errors.push(e.message));
  await lab.goto('http://127.0.0.1:' + labPort + '/builder.html#agents');
  await lab.locator('.auth-screen [data-act=lab]').first().waitFor();
  assert.equal(await form(lab).count(), 0);
  for (const [name, role] of [['林悦', 'developer'], ['周岚', 'user']]) {
    const ready = lab.waitForResponse(r => r.url().endsWith('/api/info') && r.ok());
    await lab.locator('[data-act=lab][data-arg="' + name + '"]').click();
    const info = await (await ready).json();
    assert.deepEqual([info.name, info.role, info.lab], [name, role, true]);
    await lab.locator('.person').filter({ hasText: name }).waitFor();
    await action(lab, 'login');
    assert.equal(await lab.locator('[data-act=password], [data-act=switchAccount]').count(), 0);
  }
  await action(lab, 'logout');
  await lab.locator('.auth-screen [data-act=lab]').first().waitFor();
  assert.deepEqual(errors, []);
  console.log('PASS · account switch, wrong password, change password, session revocation and tab sign-out');
}

main().catch((err) => {
  process.exitCode = 1;
  console.error(err);
}).finally(async () => {
  await browser?.close();
  server.stdin.end('\n');
});
