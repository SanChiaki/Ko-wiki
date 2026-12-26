/* Synthetic Harness registration and two private trials on opposite sides of a correction. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {createInterface} = require('node:readline');
const {createHash} = require('node:crypto');
const {readFile, writeFile} = require('node:fs/promises');
const {join} = require('node:path');
const {chromium} = require('playwright');
const {signIn, checkResponses} = require('./browser_accounts.cjs');

async function verify({port, owner, member, id, total, out}, advance) {
  const base = 'http://127.0.0.1:' + port;
  const errors = [];
  const report = {id, total, trials: []};
  const browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  const capture = async (page, label) => {
    if (out) await page.screenshot({path:join(out, label + '.png'), animations:'disabled'});
  };
  const watch = page => {
    page.setDefaultTimeout(out ? 120000 : 18000);
    page.on('pageerror', e => errors.push(e.message));
    checkResponses(page, errors);
  };
  const open = async user => {
    const page = await browser.newPage({viewport:{width:1440, height:940}});
    watch(page);
    await page.goto(base);
    if (user === owner) {
      // Login immediately navigates twice when a linked Agent takes precedence over the project.
      const form = page.locator('form[data-form=login]:visible');
      await form.locator('[name=username]').fill(user.username);
      await form.locator('[name=password]').fill(user.password);
      await form.locator('button[type=submit]').click();
    } else await signIn(page, user);
    return page;
  };
  const read = async (page, url) => {
    const response = await page.request.get(base + url, {headers:{'X-Ko-Studio':'1'}});
    assert.equal(response.status(), 200);
    return response.json();
  };
  let page;
  try {
    const guest = await open(member);
    await guest.locator('.ws-context').filter({hasText:'原项目'}).waitFor();
    assert.equal((await read(guest,'/api/info')).learningAgent, undefined);
    assert.deepEqual((await read(guest,'/api/studio/builder?op=list')).agents, []);
    await guest.close();
    page = await open(owner);
    const status = () => read(page, '/api/studio/builder?op=detail&id=' + id);
    const list = () => read(page, '/api/studio/builder?op=list');
    const panel = page.locator('#live-study');
    const button = panel.locator('[data-checkpoint-trial]');
    await panel.filter({hasText:'已登记'}).waitFor();
    assert.equal(new URL(page.url()).searchParams.get('agent'), id);
    assert.equal(await button.count(), 0);
    report.registered = await status();
    assert.equal(report.registered.learning.total, total);
    await capture(page,'01-registered');
    await advance('start');
    await button.waitFor();
    report.early = await status();
    assert.ok(report.early.learning.checkpoint.covered < total);
    assert.equal(report.early.learning.trials.length, 1);
    assert.equal(report.early.rev, 2);
    await capture(page,'02-first');
    const download = async (t, name) => {
      const [item] = await Promise.all([t.waitForEvent('download'), t.locator('[data-act=hDownload][data-arg=pptx]').click()]);
      const bytes = await readFile(await item.path());
      if (out) await writeFile(join(out, name + '.pptx'), bytes);
      return createHash('sha256').update(bytes).digest('hex');
    };
    const trial = async (term, name) => {
      const [t] = await Promise.all([page.waitForEvent('popup'), button.click()]);
      watch(t);
      await t.locator('.h-title').filter({hasText:'阶段试用'}).waitFor();
      await t.locator('#h-attachments').setInputFiles({name:'新项目.csv',mimeType:'text/csv',
        buffer:Buffer.from('租约,借出,归还\nA88,9,7\n')});
      await t.locator('form[data-form=hTalk] textarea').fill('请按本次输入完成归还核对');
      await t.locator('form[data-form=hTalk] button[type=submit]').click();
      await t.locator('.h-deckbar').filter({hasText:term}).waitFor();
      await capture(t, name);
      const [, version, thread] = new URL(t.url()).hash.split('/');
      const data = await read(t, '/api/studio/builder?' + new URLSearchParams({op:'conversation',id,version,thread}));
      const agent = data.thread.project.run.agent;
      assert.equal(agent.id, id);
      assert.equal(agent.digest, (await status()).learning.trials[0].digest);
      assert.equal(data.canMerge || data.canShare, false);
      report.trials.push({agent, version, term, deck:await download(t, name)});
      return t;
    };
    const before = await trial('30 天','03-before');
    await advance('resume');
    if (out) {
      await page.waitForFunction(n => document.querySelectorAll('#live-study progress')[1]?.value === n, total-1,
                                 {timeout:600000});
      report.blocked = await status();
      assert.equal(report.blocked.rev, report.early.rev);
      assert.equal(report.blocked.learning.images.remaining, 1);
      await panel.filter({hasText:'1 张待处理'}).waitFor();
      await capture(page,'04-blocked');
      await advance('revise');
    }
    await page.waitForFunction(pin => {
      const button = document.querySelector('[data-checkpoint-trial]');
      return button && !button.href.endsWith(pin);
    }, report.trials[0].version);
    report.revised = await status();
    assert.equal(report.revised.learning.checkpoint.covered, total);
    await capture(page,'05-revised');
    const after = await trial('15 天','06-after');
    assert.notEqual(report.trials[0].agent.digest, report.trials[1].agent.digest);
    await after.close();
    await advance('finish');
    await page.locator('.ws-context').filter({hasText:'团队草稿'}).waitFor();
    await page.locator('#job-canvas').waitFor();
    assert.equal(new URL(page.url()).searchParams.get('agent'), id);
    await capture(page, '07-handoff');
    const result = await status();
    const index = await list();
    assert.deepEqual(index.agents.map(a => a.id), [id]);
    assert.deepEqual(index.releases, []);
    assert.deepEqual((await read(page, '/api/info')).projects.map(p => p.project), ['existing']);
    assert.equal(Object.keys(result.docs).length, total);
    assert.equal(result.growth.next, 'distill');
    report.final = {id:result.id, rev:result.rev, documents:Object.keys(result.docs).length,
                    checkpoint:result.harnessCheckpoint, status:result.status, next:result.growth.next,
                    agents:index.agents.length, newProjects:0, releases:0};
    await before.close();
    await page.locator('[data-act=hHistory]').click();
    const previous = page.locator('#modal .ls-history a');
    await previous.first().waitFor();
    assert.equal(await previous.count(), 2);
    const [archive] = await Promise.all([
      page.waitForEvent('popup'),
      page.locator('#modal .ls-history a[href*="' + report.trials[0].version + '"]').click(),
    ]);
    watch(archive);
    await archive.locator('.h-locked').waitFor();
    assert.equal(await download(archive,'old-replay'), report.trials[0].deck);
    report.pinnedOutputUnchanged = true;
    assert.deepEqual(errors, []);
    return report;
  } catch(e) {
    if (page) console.error(page.url(), (await page.locator('body').innerText()).slice(0,800),errors);
    throw e;
  } finally {
    await browser.close();
  }
}
module.exports = {verify};

if (require.main === module) {
  const server = spawn(process.env.PYTHON || 'python3', ['-u','-c',`
import json, shlex, sys, threading
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from kowiki import cli
from kowiki.agent.authoring import collection, selection
from kowiki.agent.authoring.session import Session
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_live_study import LiveStudy, TEAM
from kowiki.tests.test_study_checkpoints import NEW
from kowiki.workspace import projects

test = LiveStudy()
resume, finish = threading.Event(), threading.Event()
try:
    test.setUp()
    fx, store = test.fx, test.store
    store.create(projects.new(store, "existing", "原项目", kind="generic"))
    owner = account(store, "开发甲", "developer", [TEAM, "existing"])
    member = account(store, "用户乙", "user", [TEAM, "existing"])
    recipe = Path("kowiki/skills/kowiki-learn/SKILL.md").read_text(encoding="utf-8")
    line, = [line for line in recipe.splitlines() if " studio link-study " in line]
    values = {"<学习目录>": str(fx.study), "<Studio工作区>": str(store.root), "<团队标识>": TEAM}
    commands = shlex.split(line)
    args = cli.build_parser(studio=True).parse_args([values.get(v, v) for v in commands[commands.index("studio"):]])
    assert args.func(args)["id"] == test.key
    def hold(prompt, **kw):
        if selection.READ in prompt and NEW in prompt:
            assert resume.wait(60)
        return test.model(prompt, **kw)
    classify = selection.classify
    def wait(s):
        if s.path == fx.study:
            assert finish.wait(60)
        return classify(s)
    fx.mock.side_effect = hold
    with Server(store) as http, patch.object(selection, "classify", wait), ThreadPoolExecutor(1) as pool:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=http.server_port, owner=owner, member=member, id=test.key, total=4)))
        try:
            assert sys.stdin.readline().strip() == "start"
            fx.mock.assert_not_called()
            job = pool.submit(collection.advance, Session(fx.study), allow_images=True)
            assert sys.stdin.readline().strip() == "resume"
            resume.set()
            assert sys.stdin.readline().strip() == "finish"
            finish.set()
            assert job.result()["status"] == "waiting"
            sys.stdin.readline()
        finally:
            resume.set()
            finish.set()
            http.shutdown()
finally:
    test.doCleanups()
`], {stdio:['pipe','pipe','inherit']});
  const exited = once(server,'exit');
  const lines = createInterface({input:server.stdout});
  async function main() {
    const [line] = await Promise.race([once(lines,'line'), exited.then(() => {throw Error('Studio startup failed');})]);
    await verify(JSON.parse(line), step => server.stdin.write(step + '\n'));
  }
  main().catch(e => {console.error(e); process.exitCode=1;}).finally(async () => {
    server.stdin.end();
    if ((await exited)[0] !== 0) process.exitCode=1;
    if (!process.exitCode) console.log('OK live Harness registration, pinned trial, revised trial and editable handoff');
  });
}
