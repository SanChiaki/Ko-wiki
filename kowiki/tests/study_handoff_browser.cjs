/* From mixed Harness inputs through a real sign-in. Only synthetic files and a fixed dsh transcript. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');

const server = spawn(process.env.PYTHON || 'python3', ['-u', '-c', `
import json, os, shlex, sys, threading
from pathlib import Path
from kowiki import cli
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_unified_study import UnifiedStudy
from kowiki.workspace import projects, projects_cli
from kowiki.workspace.store import Store

fx = UnifiedStudy()
try:
    fx.setUp()
    fx.pair()
    fx.register()
    result = fx.learn()
    assert result["next"] == "distill"
    fx.mock.reset_mock()
    fx.mock.side_effect = AssertionError("unexpected model request")
    os.environ["KOWIKI_BUILDER_MODEL_TEAMS"] = "team-test"
    store = Store(fx.tmp / "workspace")
    store.create(projects.new(store, "existing", "原项目", kind="generic"))
    owner = account(store, "开发甲", "developer", ["team-test", "existing"])
    member = account(store, "用户乙", "user", ["team-test", "existing"])
    recipe = Path("kowiki/skills/kowiki-learn/SKILL.md").read_text(encoding="utf-8")
    line, = [line for line in recipe.splitlines() if " studio serve " in line]
    commands = shlex.split(line)
    values = {"<Studio工作区>": str(store.root), "<学习目录>": str(fx.study),
              "<团队标识>": "team-test", "<Agent名称>": "借还核对"}
    args = cli.build_parser(studio=True).parse_args([values.get(arg, arg) for arg in commands[commands.index("studio"):]])
    with Server(store, study=projects_cli.startup_study(args)) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(json.dumps([http.server_port, owner, member]))
        sys.stdin.readline()
        http.shutdown()
    fx.mock.assert_not_called()
finally:
    fx.doCleanups()
`], { stdio: ['pipe', 'pipe', 'inherit'] });
let browser;
const exited = once(server, 'exit');

async function main() {
  const lines = createInterface({ input: server.stdout });
  const [line] = await Promise.race([once(lines, 'line'), exited.then(() => { throw Error('Studio failed to start'); })]);
  const [port, owner, member] = JSON.parse(line);
  const base = 'http://127.0.0.1:' + port;
  const errors = [];
  browser = await chromium.launch({ headless:true, executablePath:process.env.CHROMIUM_PATH || undefined });
  async function open(path = '/') {
    const page = await browser.newPage({ viewport: {width: 1440, height: 940} });
    page.setDefaultTimeout(12000);
    page.on('pageerror', err => errors.push(err.message));
    checkResponses(page, errors);
    await page.goto(base + path);
    return page;
  }
  const headers = { 'X-Ko-Studio':'1' };
  const read = async (page, endpoint) => (await page.request.get(base + endpoint, { headers })).json();
  const endpoint = base + '/api/studio/open-study';
  const post = (page, data) => page.request.post(endpoint, { headers, data });
  const project = page => page.locator('.ws-context').filter({hasText:'原项目'}).waitFor();
  const draft = async page => {
    await page.waitForURL(/\?agent=agent-[a-f0-9]+#work$/);
    await page.locator('.ws-context').filter({hasText:'借还核对'}).filter({hasText:'团队草稿'}).waitFor();
    await page.locator('#job-canvas').filter({hasText:'A.csv'}).waitFor();
    return new URL(page.url()).searchParams.get('agent');
  };
  const ordinary = await open();
  assert.equal((await post(ordinary, {key:'x'})).status(), 401);
  await signIn(ordinary, member);
  await project(ordinary);
  assert.equal((await read(ordinary, '/api/info')).study, undefined);
  const explicit = await open('/?project=existing#work');
  await signIn(explicit, owner);
  await project(explicit);
  const { study } = await read(explicit, '/api/info');
  assert.match(study, /^[0-9a-f]{64}$/);
  assert.equal((await post(ordinary, {key:study})).status(), 403);
  assert.equal((await explicit.request.get(endpoint, {headers})).status(), 400);
  assert.equal((await post(explicit, {key:study, path:'other'})).status(), 400);
  assert.equal((await post(explicit, {key:'other'})).status(), 400);
  const list = () => read(explicit, '/api/studio/builder?op=list');
  assert.equal((await list()).agents.length, 0);
  const page = await open();
  const form = page.locator('form[data-form=login]:visible');
  await form.locator('[name=username]').fill(owner.username);
  await form.locator('[name=password]').fill(owner.password);
  await form.locator('[type=submit]').click();
  const id = await draft(page);
  await page.goto(base + '/');
  assert.equal(await draft(page), id);
  assert.deepEqual((await list()).agents.map(a => [a.id, a.rev, a.status]), [[id,1,'draft']]);
  assert.deepEqual((await read(page, '/api/info')).projects.map(p => p.project), ['existing']);
  await page.goto(base + '/builder.html#agents');
  await page.getByText('已有项目', {exact:true}).click();
  await project(page);
  assert.deepEqual(errors, []);
}

main().catch(err => { console.error(err); process.exitCode = 1; }).finally(async () => {
  await browser?.close();
  server.stdin.end('\n');
  if ((await exited)[0] !== 0) process.exitCode = 1;
  if (!process.exitCode) console.log('OK Harness study to one editable Agent, no new project');
});
