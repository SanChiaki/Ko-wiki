/* Verify the same read-only scope in Studio when a knowledge batch has no matched delivery. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');
const {checkResponses} = require('./browser_accounts.cjs');

const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import json, sys, threading
from kowiki.builder import study_entry, handoff
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_ontology_study import OntologyStudy, workbook, cp
from kowiki.workspace import projects
from kowiki.workspace.store import Store

test = OntologyStudy()
try:
    test.setUp()
    fx, team = test.fx, 'team-owner'
    store = Store(fx.tmp / 'workspace')
    store.create(projects.new(store, 'existing', '原项目', kind='generic'))
    owner = account(store, '开发甲', 'developer', [team, 'existing'])
    fx.put("A.xlsx", workbook(True))
    fx.put("B.txt", cp.OLD)
    agent = fx.register("--agent-name", "借还管理")["agent"]
    study_entry.register(store, handoff.Study(fx.study, team))
    with Server(store) as http:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=http.server_port, owner=owner, key=agent['id'])))
        try:
            assert sys.stdin.readline().strip() == 'start'
            result = fx.learn()
            assert result['status'] == 'needs_examples'
            sys.stdin.readline()
        finally:
            http.shutdown()
finally:
    test.doCleanups()
`], {stdio:['pipe','pipe','inherit']});

const exited = once(server, 'exit');
const lines = createInterface({input:server.stdout});
async function main() {
  const [line] = await Promise.race([once(lines,'line'), exited.then(() => {throw Error('Studio startup failed');})]);
  const {port,owner,key} = JSON.parse(line);
  const browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  const errors = [];
  try {
    const page = await browser.newPage({viewport:{width:1300,height:980}});
    page.setDefaultTimeout(18000);
    page.on('pageerror', error => errors.push(error.message));
    checkResponses(page, errors);
    await page.goto('http://127.0.0.1:' + port);
    const form = page.locator('form[data-form=login]:visible');
    await form.locator('[name=username]').fill(owner.username);
    await form.locator('[name=password]').fill(owner.password);
    await form.locator('button[type=submit]').click();
    const panel = page.locator('#live-study');
    await panel.filter({hasText:'已登记'}).waitFor();
    server.stdin.write('start\n');
    const draft = panel.locator('.ls-ontology');
    await draft.filter({hasText:'3 个要素'}).waitFor();
    await panel.filter({hasText:'待补充案例'}).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('agent'), key);
    assert.equal(await draft.locator(':scope > details').count(), 2);
    await draft.locator('summary').filter({hasText:'归还'}).click();
    await draft.getByText('原版规定归还后 30 天复核。').waitFor();
    assert.match(await draft.innerText(), /要素 原表!A4 · 分组 原表!B3/);
    await draft.locator('.ls-proof summary').click();
    assert.match(await draft.innerText(), /B.txt line:1/);
    assert.equal(await panel.locator('[data-checkpoint-trial]').count(), 0);
    if (process.env.ONTOLOGY_SCREENSHOT)
      await page.screenshot({path:process.env.ONTOLOGY_SCREENSHOT,fullPage:true,animations:'disabled'});
    await page.setViewportSize({width:390,height:860});
    assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
    assert.deepEqual(errors, []);
  } finally {
    await browser.close();
  }
}

main().catch(e => {console.error(e); process.exitCode = 1;}).finally(async () => {
  server.stdin.end();
  if ((await exited)[0] !== 0) process.exitCode = 1;
  if (!process.exitCode) console.log('OK read-only ontology checkpoint, evidence and missing pairs');
});
