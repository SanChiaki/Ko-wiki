/* Only synthetic inputs and model outputs. The browser uses real login, storage and files. */
const { chromium } = require('playwright');
const { signIn, checkResponses, navigationWait } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const fs = require('node:fs');
const assert = require('node:assert/strict');

const server = spawn(
  process.env.PYTHON || 'python3',
  [
    '-u',
    '-c',
    `
import json,sys,threading
from contextlib import redirect_stdout
from unittest.mock import patch
from kowiki.studio import server
from kowiki.tests import agent_fixture as fx
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_harness import receipt, suggest
from kowiki.tests.test_job_trace import trial, write_case
from pathlib import Path
from tempfile import TemporaryDirectory
from kowiki.agent.authoring import refinement
from kowiki.agent import dsh
x=fx.Sandbox()
try:
    with redirect_stdout(sys.stderr):
        x.setUp()
        fx.trial_and_validate(x)
        fx.publish(x)
        x.edit("fork",version="1.1.0")
    dev=account(x.store,'建模人','developer',[fx.history.TEAM])
    folder=TemporaryDirectory()
    x.addCleanup(folder.cleanup)
    files,rows=trial()
    files["成品/另一份.pptx"]=files["成品/交付.pptx"]
    files["资料/其他库存.csv"]=files["资料/库存.csv"]
    rows.extend([dict(rows[1],id="up",reason="先核对原始行。"),
                 dict(rows[0],id="other",source="资料/其他库存.csv#B2"),
                 dict(rows[1],id="other_d",inputs=["other"]),
                 dict(rows[2],id="other_p",decision="other_d",artifact="成品/另一份.pptx")])
    rows[1]["inputs"]=["up"]
    write_case(Path(folder.name),files,rows)
    (Path(folder.name)/"私有说明.txt").write_text("do not upload")
    inputs = Path(folder.name, "当期项目")
    (inputs / "原表").mkdir(parents=True)
    (inputs / "原表" / "归还.tsv").write_text(fx.history.fixture.TABLE.replace(",", chr(9)), encoding="utf-8")
    for i in range(47):
        (inputs / f"说明{i}.log").write_text("Unselected project input", encoding="utf-8")
    with (inputs / "待查附件.bin").open("wb") as handle:
        handle.truncate(25 * 1024**2)
    original=fx.task
    def with_details(prompt):
        reply=original(prompt)
        if reply.get("tool")=="draft":
            reply["pages"].append({"title":"归还明细","items":[{
                "kind":"text","id":"details","label":"归还量","box":[48,105,1150,62],
                "text":"已归还 {{paid}} 件","refs":["paid"]
            }]})
        return reply
    fx.task=with_details
    def model(prompt,*,timeout):
        if prompt.startswith(refinement.INSTRUCTIONS):
            if "以后" in prompt.splitlines()[-1]:
                return suggest(prompt,timeout=timeout)
            return receipt(prompt,{"reply":"已核对。","changes":[]})
        return x.runner(prompt,timeout=timeout)
    with patch.object(dsh,"run",model):
        http=server.Server(x.store)
        threading.Thread(target=http.serve_forever,daemon=True).start()
        print(json.dumps([http.server_port,dev,x.user_account,fx.history.fixture.TABLE,x.meta['id'],folder.name]))
        sys.stdin.readline()
        http.shutdown()
        http.server_close()
finally:
    x.doCleanups()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] }
);
const errors = [];
const out = process.env.KOWIKI_TEST_ARTIFACTS;
let p, browser;
const click = (a) =>
  p
    .locator('[data-act="' + a + '"]:visible')
    .first()
    .click();
const field = (k) => p.locator('[name="' + k + '"]:visible').first();
const wait = () => p.locator('body:not([aria-busy=true])').waitFor();
const submit = async (name) => {
  await p
    .locator('form[data-form="' + name + '"] button[type=submit]:visible')
    .first()
    .click();
  await wait();
};
async function shot(name) {
  if (!out) return;
  fs.mkdirSync(out, { recursive: true });
  await p.screenshot({ path: out + '/' + name + '.png', animations: 'disabled' });
}
async function fit() {
  assert.ok(
    await p.evaluate(
      () =>
        document.documentElement.scrollWidth <= innerWidth + 1 &&
        [...document.querySelectorAll('.h-layout,.h-canvas,.h-stream,.h-content')].every(
          (n) => n.scrollWidth <= n.clientWidth + 1
        )
    )
  );
}
async function main() {
  const [port, dev, user, table, id, jobDir] = JSON.parse(
    (await once(createInterface({ input: server.stdout }), 'line'))[0]
  );
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const login = async (credentials, width) => {
    const page = await browser.newPage({ viewport: { width, height: 900 }, locale: 'zh-CN' });
    page.setDefaultTimeout(8000);
    page.on('pageerror', (e) => errors.push(e.message));
    checkResponses(page, errors);
    await page.route('**/*', (r) => {
      const u = new URL(r.request().url());
      return ['http:', 'https:'].includes(u.protocol) && u.origin !== base ? r.abort() : r.continue();
    });
    await page.goto(base + '/builder.html#agents');
    await signIn(page, credentials);
    return page;
  };
  p = await login(user, 1366);
  const userPage = p;
  await click('directoryTrace');
  await p.locator('[data-job-picker]').setInputFiles(jobDir);
  const selectDeck = async (name, source) => {
    await p.locator('[data-pptx]').selectOption(name);
    await p.locator('[data-read]:enabled').waitFor();
    assert.deepEqual(await p.locator('[data-checklist] input:checked').evaluateAll(
      boxes => boxes.map(b => b.value).sort()), ['agent.json','job.json',source].sort());
  };
  await selectDeck('成品/另一份.pptx','资料/其他库存.csv');
  await selectDeck('成品/交付.pptx','资料/库存.csv');
  await p.locator('[data-log]').selectOption('');
  await p.locator('[data-read]:enabled').waitFor();
  assert.equal(await p.locator('[data-checklist] input:checked').count(),0);
  await p.locator('[data-log]').selectOption('成品/observations.jsonl');
  const traceResponse = p.waitForResponse(r => r.url().endsWith('/api/studio/directory-trace'));
  await p.locator('[data-read]').click();
  const trace = await traceResponse;
  const traceRequest = trace.request().postDataJSON();
  assert.deepEqual(Object.keys((await trace.json()).nodes).sort(), ['d','f','up']);
  assert.deepEqual(traceRequest.files.map(f => f.path).sort(),
    ['agent.json','job.json','成品/observations.jsonl','成品/交付.pptx','资料/库存.csv'].sort());
  await p.locator('.dt-art button[aria-label="旁注 7 个"]').click();
  assert.match(await p.locator('.dt-proof').innerText(), /没有出件引用/);
  await p.locator('.dt-art button[aria-label="结余 7 个"]').click();
  await p.locator('[data-source]').click();
  assert.deepEqual(await p.locator('.dt-decision > p').allInnerTexts(), ['核对原表存量。','先核对原始行。']);
  assert.match(await p.locator('.dt-original').innerText(), /资料\/库存.csv#B2/);
  assert.equal(await p.locator('.dt-original tbody tr:last-child .dt-current').innerText(), '7');
  await p.locator('.dt-dialog .modal-head button').click();
  await p.locator('.dt-host').waitFor({state:'detached'});
  assert.equal(await p.locator('[data-chat-entry][href*="#chat/draft"]').count(), 0);
  await p.getByText('与 Agent 对话', { exact: true }).click();
  await p.locator('.h-workspace').waitFor();
  await fit();
  await shot('01-released');
  const releaseView = view=>p.locator('#job-rail [data-view="'+view+'"]').click();
  assert.deepEqual(await p.locator('#job-rail [data-view] span').allTextContents(), ['工作台','本体','知识','评测']);
  await click('releaseContext');
  await p.locator('.ws-choice[aria-current=true]').filter({hasText:'发布版对话 · v1.0.0'}).waitFor();
  await click('close');
  await releaseView('graph');
  await p.locator('#builder-graph [data-act=atTask]:visible').first().waitFor();
  await click('atTask');
  assert.equal(await p.locator('#builder-graph [data-act=k-edit]').count(),0);
  await p.locator('#builder-graph [data-act=hDoraStart]:visible').first().waitFor();
  await shot('release-graph');
  await releaseView('knowledge');
  await p.locator('.ws-library').filter({hasText:'业务目标'}).waitFor();
  await releaseView('work');
  await p
    .locator('#h-attachments')
    .setInputFiles({ name: '归还.csv', mimeType: 'text/csv', buffer: Buffer.from(table) });
  await field('scope').fill('归还核查');
  await field('text').fill('生成两页归还复核稿。');
  let proceed;
  const paused = new Promise((resolve) => {
    proceed = resolve;
  });
  await p.route(
    '**/api/studio/builder',
    async (route) => {
      await paused;
      await route.continue();
    },
    { times: 1 }
  );
  await p.locator('form[data-form=hTalk] button[type=submit]').click();
  try {
    const indicator = p.locator('#progress .h-elapsed:visible');
    await indicator.waitFor();
    assert(
      await indicator.evaluate((el) => {
        const parent = el.closest('#progress').getBoundingClientRect();
        const text = el.getBoundingClientRect();
        return (
          parent.height >= 40 &&
          text.top >= 0 &&
          text.bottom <= innerHeight &&
          text.top >= parent.top &&
          text.bottom <= parent.bottom
        );
      })
    );
    await shot('00-pending');
  } finally {
    proceed();
  }
  await wait();
  assert.equal(await p.locator('.h-elapsed').count(), 0);
  await p.locator('.h-artwork .art').waitFor();
  await fit();
  const pageHint = () => p.locator('[data-chat-page]').innerText();
  assert.equal(await pageHint(), '正在看第 1 页');
  await field('text').fill('本次改标题。以后没有日期请单列待核。');
  await click('hNext');
  assert.equal(await pageHint(), '正在看第 2 页');
  assert.equal(await field('text').inputValue(), '本次改标题。以后没有日期请单列待核。');
  const request = p.waitForRequest((r) => r.method() === 'POST' && r.postData()?.includes('"action":"send"'));
  await submit('hTalk');
  assert.equal((await request).postDataJSON().page, 2);
  await click('hPreview');
  await p.locator('.h-compare').waitFor();
  assert.equal(await pageHint(), '预览第 1 页 · 对话基于当前稿第 1 页');
  await click('hCancelPreview');
  assert.equal(await pageHint(), '正在看第 2 页');
  assert.equal(await p.locator('.h-paging span').innerText(), '2 / 2');
  await click('hPrev');
  assert.equal(await pageHint(), '正在看第 1 页');
  await click('hPreview');
  await p.locator('.h-compare').waitFor();
  await fit();
  assert.equal(await p.locator('[data-act=hSave]').count(), 0);
  assert(
    await p.locator('[data-form=hAccept]').evaluate((n) => n.getBoundingClientRect().bottom <= innerHeight)
  );
  await shot('02-revision');
  await submit('hAccept');
  await p.getByText('已应用到本稿', { exact: true }).waitFor();
  await p.getByText('检查与依据', { exact: true }).click();
  await p.locator('.h-evidence').waitFor();
  await shot('03-review');
  await p.locator('.h-tabs [data-arg=review]').click();
  const review = p.locator('[data-form=hrReview]');
  assert.equal(await review.locator(':checked').count(), 0);
  assert.equal(await review.getByText('确认合入草稿').count(), 0);
  await review.locator('summary').click();
  await review.locator('textarea').fill('归还日期缺失时列入待核，并说明怎样补证。');
  await p.locator('.h-tabs [data-arg=work]').click();
  await p.locator('.h-tabs [data-arg=review]').click();
  assert.equal(await review.locator('textarea').inputValue(), '归还日期缺失时列入待核，并说明怎样补证。');
  await review.locator('[name=selected]').check();
  await review.locator('[name=confirm]').check();
  await fit();
  await shot('04-share');
  await submit('hrReview');
  await p.getByText('等待专家评审', { exact: true }).waitFor();
  const url = p.url();
  await p.reload();
  await p.locator('.h-artwork').waitFor();
  await releaseView('report');
  await p.locator('.h-evidence').waitFor();
  assert.ok((await p.locator('.h-evidence .source-badge').allTextContents()).includes('一线输入'));
  await releaseView('graph');
  await p.locator('#builder-graph [data-act=gMode][data-arg=project]').first().click();
  await p.locator('#builder-graph').filter({hasText:'实际依赖'}).waitFor();
  await p.locator('#builder-graph [data-act=atTask]:visible').first().click();
  await p.locator('#builder-graph').filter({hasText:'核对实物，日期待补'}).waitFor();
  assert.ok((await p.locator('#builder-graph .lp-sources .source-badge').allTextContents()).includes('一线输入'));
  await shot('release-instance');
  await p.locator('#lp-svg .ob-card[data-id="business.loan"]').click();
  await p.locator('.at-inspector .ob-outcome').filter({hasText:'核对实物，日期待补'}).waitFor();
  assert.equal(await p.locator('.at-inspector .ob-sample').count(),0);
  await releaseView('work');
  await p.locator('.h-artwork').waitFor();
  await click('hSave');
  assert(await p.locator('#project-investigate').isChecked());
  await click('hProject');
  await p.locator('.chat-side').waitFor(navigationWait);
  await click('observeShow');
  await p.locator('dialog .disc-finding').filter({hasText:'签收范围'}).waitFor();
  await click('close');
  await field('text').fill('以后应列出日期何时补齐。');
  await submit('speak');
  await click('hrProject');
  await p.locator('dialog .hr-change').waitFor();
  await shot('05-existing');
  await click('close');
  p = await login(dev, 1512);
  await p.locator('[data-act=open][data-arg="' + id + '"]').click();
  await click('runtime');
  await p.locator('.hr-inbox').waitFor();
  const box = p.locator('.hr-inbox');
  assert.ok(!(await box.innerText()).includes('本次改标题'));
  await box.locator('[name=confirm]').check();
  await shot('06-approve');
  await box.locator('button[value=merge]').click();
  await p.locator('dialog[open]').waitFor({ state: 'hidden' });
  await wait();
  await p.locator('#job-rail [data-arg="1"]').click();
  await p.locator('#job-canvas .h-workspace').waitFor();
  await fit();
  await shot('07-draft');
  const developer = p;
  await click('hInvite');
  await field('member').selectOption(user.username);
  await field('confirm').check();
  await submit('hAccess');
  p = userPage;
  await p.goto(base + '/builder.html#agents');
  await p.getByText('受邀试用', { exact: false }).first().waitFor();
  await p.locator('[data-chat-entry][href*="preview-"]').first().click();
  await p.locator('.h-workspace').waitFor(navigationWait);
  assert.equal(await p.locator('[data-act=hCase]').count(), 0);
  assert.equal(await p.locator('[data-act=hInvite]').count(), 0);
  await field('text').fill('以后应说明待核事项的影响。');
  await submit('hTalk');
  await p.locator('.hr-change').waitFor();
  assert.equal(await p.getByText('确认合入草稿', { exact: true }).count(), 0);
  await shot('08-invited');
  const blocks = [];
  p.on('response', r => { if (r.url().endsWith('/api/studio/input')) blocks.push(r.status()); });
  await p.locator('#h-folder').setInputFiles(require('node:path').join(jobDir, '当期项目'));
  await p.locator('#h-attachments').setInputFiles({name:'补充说明', mimeType:'text/plain', buffer:Buffer.from('另选一份')});
  await p.locator('.h-selected').filter({hasText:'已选 50 份'}).waitFor();
  await p.locator('.h-chips').filter({hasText:'当期项目/原表/归还.tsv'}).waitFor();
  await shot('08-directory');
  await field('text').fill('按前面讨论生成一页，保持待核。');
  await submit('hTalk');
  await p.locator('.h-artwork .art').waitFor();
  assert.deepEqual(blocks, Array(13).fill(200));
  assert.match(await p.locator('.h-origin summary').innerText(), /共 50 份 · 已打开 1 份 · 未查阅 49 份/);
  await p.locator('.h-origin summary').click();
  const openedSource = p.locator('.h-origin li').filter({hasText:'当期项目/原表/归还.tsv · 已打开'});
  await openedSource.waitFor();
  await openedSource.scrollIntoViewIfNeeded();
  await shot('08-coverage');
  await p.locator('.h-origin summary').click();
  assert.equal(await p.locator('[data-act=hSave]').count(), 0);
  await fit();
  p = developer;
  await click('hInvite');
  await click('hRevoke');
  await click('hRevokeNow');
  await wait();
  await click('hCase');
  await p.locator('dialog[open] [data-act=hSelect]').first().click();
  await field('text').fill('请生成归还复核方案。');
  await submit('hTalk');
  await p.locator('.h-artwork').waitFor();
  const [download] = await Promise.all([p.waitForEvent('download'), click('hDownload')]);
  assert.equal(
    fs
      .readFileSync(await download.path())
      .subarray(0, 2)
      .toString(),
    'PK'
  );
  await p.locator('#job-rail [data-arg="2"]').click();
  await p.locator('#builder-graph').waitFor();
  await p.locator('#job-rail [data-arg="1"]').click();
  await p.locator('#job-canvas .h-artwork').waitFor();
  p = userPage;
  await p.goto(url);
  await p.locator('.h-tabs [data-arg=review]').click();
  await p.getByText('已合入开发草稿', { exact: true }).waitFor();
  assert.deepEqual(errors, []);
  console.log('OK shared conversation, draft trial, release, project chat, feedback and approval');
}
main()
  .catch(async (e) => {
    console.error(e.message, errors);
    if (p) {
      console.error(p.url(), (await p.locator('body').innerText()).slice(-700));
      await shot('failed');
    }
    process.exitCode = 1;
  })
  .finally(async () => {
    if (browser) await browser.close();
    server.stdin.end('\n');
  });
