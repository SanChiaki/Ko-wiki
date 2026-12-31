/* Desktop-only dual-entry test. Simulated model and isolated accounts, real HTTP and Office files. */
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
from kowiki.studio import server
from kowiki.tests import agent_fixture as fx
from kowiki.tests.studio_accounts import account
x=fx.Sandbox()
try:
    with redirect_stdout(sys.stderr):
        from kowiki.tests.test_business import portable_example
        offline=portable_example()
        x.setUp()
        fx.trial_and_validate(x)
    x.audit('attest',checked=True,why='合成流程签认')
    original=fx.task
    resume=threading.Event()
    def pause_first_delivery(prompt):
        data=json.loads(prompt.split(fx.MARK, 1)[1])
        if data["job"]["mode"]=="create" and data["job"]["scope"]=="R1":
            if not data["events"]:
                return {"tool":"instances","plan":{"object":"business.loan","table":"T1","key":"A",
                        "bindings":{"business.loan.qty":"B"},"fields":{"lent":{"label":"借出","column":"B"}},"views":[]}}
        reply=original(prompt)
        if reply.get("tool")=="draft" and data["job"]["scope"]=="签收说明":
            reply["formats"]=["docx"]
        if reply.get("tool")=="record" and not resume.is_set():
            reply["items"][-1]["state"]="proposal"
        if reply.get("tool")=="record" and data["job"].get("population"):
            reply["items"].insert(0,{"id":"loans","label":"借出台账","sql":"SELECT A, 借出 FROM T1 ORDER BY _row"})
            reply["items"][-1]["refs"].append("loans")
            reply["items"][-1]["targets"]=[]
        if reply.get("tool")=="finish" and not resume.is_set():
            resume.wait(14)
        return reply
    fx.task=pause_first_delivery
    dev=account(x.store,'建模人','developer',[fx.history.TEAM])
    colleague=account(x.store,'同事','developer',[fx.history.TEAM])
    from kowiki.tests.test_page_vision import export, flash
    from kowiki.tests.test_visual_quality import flash as quality
    from kowiki.quality import visual
    from kowiki.agent import dsh
    text_turn=dsh.run
    def read_image(prompt, **kw):
        if "images" not in kw:
            return text_turn(prompt, **kw)
        return (quality if "hierarchy" in prompt else flash)(prompt, **kw)
    dsh.run=read_image
    visual._renderers=lambda: iter([("合成渲染",export)])
    from kowiki.quality import layers
    from kowiki.tests.test_layer_review import check, example, observation
    with redirect_stdout(sys.stderr):
        snapshots=[layers.observe(example(), checks=[
            check("本次只接受登记口径", ["choices",0,"answers","measure"], "计入预报"),
            check("核对余量", ["instances",0,"lots","007","数量"], 38),
            check("原件未列明", ["instances",0,"lots","007","来源"], "清点单"),
        ])]
        for pause in (False,True):
            result,binding=observation(pause=pause)
            snapshots.append(layers.observe(result, binding=binding))
        snapshots.append(offline)
    http=server.Server(x.store,render_local=True)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    print(json.dumps([http.server_port,dev,x.user_account,fx.history.fixture.TABLE,x.meta['id'],fx.history.fixture.HISTORY,colleague,snapshots]))
    if sys.stdin.readline().strip()=="resume":
        resume.set()
        sys.stdin.readline()
    resume.set()
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`,
  ],
  { stdio: ['pipe', 'pipe', 'inherit'] },
);
let browser, p;
const errors = [];
const out = process.env.KOWIKI_TEST_ARTIFACTS;
async function shot(name) {
  if (!out) return;
  fs.mkdirSync(out, { recursive: true });
  await p.screenshot({ path: out + '/' + name + '.png' });
}
const vis = (s) => p.locator(s + ':visible').first();
const button = (a, k = '') => vis(`[data-act="${a}"]${k ? '[data-arg="' + k + '"]' : ''}`);
const click = (a, k) => button(a, k).click();
const field = (k) => vis(`[name="${k}"]`);
const submit = (k) => vis(`form[data-form="${k}"] button[type=submit]`).click();
const closed = () => p.locator('dialog[open]').waitFor({ state: 'hidden' });
const ready = () => p.locator('body:not([aria-busy="true"])').waitFor();
async function intention(act, why) {
  await click(act);
  if (await field('checked').isVisible()) await field('checked').check();
  if (why) await field('why').fill(why);
  await submit('intention');
  await closed();
  await ready();
}
async function grab(act, key, filename) {
  const target = (await p.locator('dialog[open]').count())
    ? p.locator('dialog[open] [data-act="' + act + '"][data-arg="' + key + '"]').first()
    : button(act, key);
  const [d] = await Promise.all([p.waitForEvent('download'), target.click()]);
  await ready();
  if (out) await d.saveAs(out + '/' + filename);
  return fs.readFileSync(await d.path());
}
async function reviewLayers(snapshots) {
  await click('localLayerReview');
  const local = p.locator('dialog[open] .lr-local');
  const input = local.locator('input[type=file]');
  const requests = [];
  const observe = r => { if (r.method() === 'POST') requests.push(r.url()); };
  p.on('request', observe);
  const pick = value => input.setInputFiles({
    name:'层级报告.json', mimeType:'application/json', buffer:Buffer.from(JSON.stringify(value)),
  });
  await pick(snapshots[0]);
  const panel = local.locator('.lr');
  const states = () => panel.locator('.lr-card .lr-status').allTextContents();
  await panel.filter({hasText:'首个已知差异 · L1'}).waitFor();
  assert.deepEqual(await states(), ['有差异','缺证未判','回读一致']);
  assert.match(await panel.innerText(), /首选[\s\S]+重复采用[\s\S]+改选/);
  await shot('layers-local-choice');
  const search = panel.getByRole('searchbox');
  await search.fill('重复采用');
  assert.equal(await panel.locator('tbody tr:visible').count(),1);
  await search.fill('不在当前试算中');
  await panel.getByText('当前预览没有匹配项。').first().waitFor();
  await search.fill('');
  await panel.locator('[data-lr-pick="1"]').click();
  assert.match(await panel.innerText(), /核对余量[\s\S]+data!B3/);
  await shot('layers-local-values');
  await panel.locator('[data-lr-pick="2"]').click();
  assert.match(await panel.innerText(), /DOCX ↔ PPTX/);
  await shot('layers-local-files');
  await panel.locator('.lr-digest summary').first().click();
  assert.ok((await panel.locator('.lr-digest[open]').first().innerText()).match(/[0-9a-f]{64}/));
  await pick(snapshots[1]);
  await panel.filter({hasText:'首次选案观察'}).waitFor();
  assert.deepEqual(await states(), ['待独立核验','待独立核验','未运行']);
  await pick(snapshots[2]);
  await panel.filter({hasText:'已暂停'}).waitFor();
  assert.deepEqual(await states(), ['待独立核验','未运行','未运行']);
  await panel.locator('[data-lr-pick="0"]').click();
  await shot('layers-local-pause');
  const quality = snapshots[3];
  await pick(quality);
  const business = local.locator('[data-panel=business]');
  await business.getByText('独立业务验收 · 未通过').waitFor();
  assert.equal(await business.locator('[data-business-check]').count(), 4);
  assert.deepEqual(await states(), ['有差异','所列项相符','回读一致']);
  assert.equal(await panel.locator('[data-lr-source]').count(), 4);
  assert.doesNotMatch(await panel.innerText(), /催还/);
  await shot('joint-business');
  for (const [i,key] of [[0,'decision'],[1,'constraint'],[1,'calculation'],[2,'consistency']]) {
    const source = panel.locator(`[data-lr-source="${key}-0"]`);
    if (!await source.isVisible()) await panel.locator(`[data-lr-pick="${i}"]`).click();
    await source.click();
    const checked = business.locator(`[data-business-check="${key}-0"]`);
    await checked.waitFor();
    assert.ok(await checked.evaluate(el=>el===document.activeElement));
    if (i===0) {
      assert.match(await checked.innerText(), /核对实物，日期待补[\s\S]*催还/);
      await shot('joint-original');
    }
    await checked.locator('[data-lr-back]').click();
    assert.ok(await source.evaluate(el=>el===document.activeElement));
  }
  for (const invalid of [
    {...quality, run:'a'.repeat(64)}, {...quality, fileDigest:'f'.repeat(64)}, quality.layerReview,
    {...quality, businessAccepted:true}, {...quality, business:{...quality.business, axes:{}}},
  ]) {
    await pick(invalid);
    await local.getByText(/无法读取/).waitFor();
    assert.equal(await business.count(),0);
  }
  const injected = '<img src=x onerror="alert(1)">';
  await pick({...snapshots[0], scope:injected});
  await panel.getByText(injected).waitFor();
  assert.equal(await panel.locator('img').count(),0);
  const longText = '𠮷'.repeat(360);
  await pick({...snapshots[0], scope:longText});
  await panel.getByText(longText).waitFor();
  await pick({...snapshots[0], scope:longText+'x'});
  await local.getByText(/无法读取/).waitFor();
  assert.equal(await panel.count(),0);
  await pick({...snapshots[0], businessAccepted:true});
  await local.getByText(/无法读取/).waitFor();
  assert.equal(await panel.count(),0);
  await pick('x'.repeat(1024 * 1024));
  await local.getByText(/文件过大/).waitFor();
  assert.deepEqual(requests,[]);
  p.off('request', observe);
  await click('close');
  await closed();
  await p.locator('.lr-local').waitFor({state:'detached'});
}
async function authorFromBlank(table, history, teammate) {
  await click('create');
  await field('name').fill('全新归还复核');
  assert.equal(await field('mode').inputValue(), 'grow');
  await submit('create');
  await field('deliver').fill('租借实物复核');
  await submit('contract');
  await click('upload', 'past');
  await field('case').fill('S1');
  await field('edition').fill('v1');
  await p.locator('dialog[open] input[type=file]').setInputFiles([
    { name: '实物.csv', mimeType: 'text/csv', buffer: Buffer.from(table) },
    { name: '交付.txt', mimeType: 'text/plain', buffer: Buffer.from(history) },
  ]);
  await field('purpose1').selectOption('pastOut');
  await field('authorized').check();
  await submit('upload');
  async function learn() {
    await click('askGrowth');
    await field('authorized').check();
    await submit('continueGrowth');
    await ready();
  }
  await learn();
  const shell = await p.locator('#job-workbench').elementHandle();
  assert.deepEqual(await p.locator('#job-rail .ws-primary [data-view] span').allTextContents(), ['概览','工作台','本体','知识','评测']);
  assert.equal(await p.locator('#job-rail [data-arg="5"]').innerText(), '版本');
  await click('overview');
  await p.locator('.ov-empty').waitFor();
  assert.equal(await p.locator('.ov-cards h2').first().innerText(), '本体');
  assert.equal(await p.locator('.ov-counts > div').count(), 5);
  assert.equal(await p.locator('.ov-tags .source-badge').count(), 3);
  await p.locator('#job-rail [data-view=work]').click();
  await click('workPane', 'draft');
  await shot('start');
  await p.locator('.desk-start [data-act=hSelect]').first().click();
  await field('text').fill('这一次只用历史输入试做。');
  await click('workPane', 'gaps');
  assert.equal(await field('text').inputValue(), '这一次只用历史输入试做。');
  assert.equal(await p.locator('.h-chips>span').count(), 1);
  let submissions = 0;
  const track = r => {
    if (r.method() === 'POST' && r.postData()?.includes('"op":"conversation"')) submissions++;
  };
  p.on('request', track);
  await p.route('**/api/studio/builder?*op=conversationProgress*', r => r.abort(), { times: 1 });
  await submit('hTalk');
  await p.locator('#progress .h-elapsed').filter({hasText: '正在重连'}).waitFor();
  await p.locator('#progress .h-elapsed').filter({hasText: '已回读 1 页'}).waitFor({ timeout: 10000 });
  p.off('request', track);
  assert.equal(submissions, 1);
  await shot('generating');
  server.stdin.write('resume\n');
  await p.locator('#job-canvas .h-artwork').waitFor();
  assert.match(p.url(), /#work\/chat\//);
  assert.equal(await p.locator('[data-act=workPane][data-arg=gaps] em').innerText(), '1');
  const privateDeck = await grab('hDownload', 'pptx', 'before-interview.pptx');
  await click('runtime');
  const early = JSON.parse(await grab('file', 'trialJson', 'before-interview.json'));
  assert.equal(early.status, 'trial');
  await click('close');
  assert.equal(await p.locator('[data-act=workPane][data-arg=gaps] em').innerText(), '1');
  await p.locator('#h-art [data-id=note]').click();
  await p.locator('.mini-trace').filter({hasText:'data!B2'}).waitFor();
  assert.match(await p.locator('.mini-trace').innerText(), /lent-paid/);
  assert.match(await p.locator('#h-art .rv-head').innerText(), /依据待核/);
  await p.locator('#h-art [name=trialToken]').selectOption('p1/link');
  assert.match(await p.locator('#h-art .rv-head').innerText(), /依据待核/);
  await shot('connector-lineage');
  await p.locator('#h-art [name=trialToken]').selectOption('p1/note');
  const ownTrace = JSON.parse(await grab('hDownload','lineage','private-trace.json'));
  assert.equal(ownTrace.format, 'ko-lineage/1');
  assert.equal(ownTrace.facts.lent.evidence[0].location,'data!B2');
  await shot('private-lineage');
  await click('workPane','runs');
  await p.locator('.rh-row').filter({hasText:'仅自己'}).waitFor();
  assert.equal(await p.locator('form[data-form=trial]').count(), 0);
  const runsURL = p.url();
  assert.match(runsURL, /#work\/runs$/);
  await teammate.goto(runsURL);
  await teammate.locator('.rh-empty').waitFor(navigationWait);
  await click('filterRuns','team');
  assert.equal(await p.locator('.rh-row').count(),0);
  await click('filterRuns','private');
  assert.equal(await p.locator('.rh-row').count(),1);
  await click('step', '4');
  await click('draftEvidence');
  await p.locator('.h-evidence').waitFor();
  const linked = p.locator('.h-evidence details.h-fact').filter({hasText:'data!B2'}).first();
  await linked.locator('summary').click();
  await linked.locator('[data-act=hTrace][data-arg="p1/note"]').click();
  await p.locator('#h-art .mini-trace').filter({hasText:'data!B2'}).waitFor();
  assert.equal(await p.locator('[data-act=hOffer]').count(),0);
  await click('shareRun');
  await p.locator('dialog[open]').filter({hasText:'保留原有验证'}).waitFor();
  await shot('share-confirmation');
  await click('confirmRunVisibility');
  await closed();
  await ready();
  const owner = p;
  p = teammate;
  await click('reloadRuns');
  await p.locator('.rh-row').filter({hasText:'团队可见'}).waitFor();
  assert.match(await p.locator('.rh-row').innerText(), /未纳入/);
  await click('openRun');
  await p.locator('#rh-art .art').waitFor();
  const sharedURL = p.url();
  assert.match(sharedURL, /#work\/runs\/run-/);
  await p.reload();
  await p.locator('#rh-art .art').waitFor(navigationWait);
  await p.locator('[name=trialToken]').selectOption('p1/note');
  await p.locator('.mini-trace').filter({hasText:'data!B2'}).waitFor();
  assert.equal(await p.locator('[data-act=hOffer],[data-act=withdrawRun],[data-act=shareRun]').count(), 0);
  assert.ok(!(await p.locator('body').innerText()).includes('这一次只用历史输入试做。'));
  await shot('shared-lineage');
  const runKey = sharedURL.split('/').at(-1);
  const sharedTrace = JSON.parse(await grab('file','runLineage|' + runKey,'shared-trace.json'));
  assert.deepEqual(sharedTrace.elements,ownTrace.elements);
  assert.deepEqual(await grab('file','runFile|'+runKey+'|pptx','shared.pptx'),privateDeck);
  p = owner;
  await field('text').fill('尚未发出的追问');
  await click('workPane','runs');
  await click('openRun',runKey);
  await click('withdrawRun');
  await click('confirmRunVisibility');
  await ready();
  await click('workPane','learn');
  await click('workPane','draft');
  await p.locator('.rh-sharing [data-act=shareRun]').waitFor();
  assert.match(await p.locator('.rh-sharing').innerText(), /仅自己/);
  assert.equal(await field('text').inputValue(), '尚未发出的追问');
  await teammate.reload();
  await teammate.locator('.rh-empty').waitFor(navigationWait);
  await click('workPane','runs');
  await click('openRun',runKey);
  await click('shareRun');
  await click('confirmRunVisibility');
  await ready();
  await click('workPane','learn');
  await click('workPane','draft');
  await p.locator('.rh-sharing [data-act=withdrawRun]').waitFor();
  assert.match(await p.locator('.rh-sharing').innerText(), /团队可见/);
  assert.equal(await field('text').inputValue(), '尚未发出的追问');
  await field('text').fill('');
  await shot('shared-after-navigation');
  await click('hOffer');
  await p.locator('dialog[open]').filter({hasText:'这一次只用历史输入试做。'}).waitFor();
  assert.equal(await p.locator('#record-investigate').isChecked(), false);
  await shot('verify-confirmation');
  await click('hRecordTrial');
  await closed();
  await ready();
  await click('workPane', 'runs');
  await p.locator('.rh-row').filter({hasText:'本版待确认'}).waitFor();
  assert.equal(await p.locator('.rh-row').count(), 1);
  await click('openRun');
  await p.locator('#art .art').first().waitFor();
  assert.deepEqual(await p.locator('.rh-result [data-act=file]').allInnerTexts(), ['PPTX','导出血缘']);
  await shot('registered-originals');
  await p.locator('#art [data-id="note"]').click();
  assert.match(await p.locator('#art .mini-trace').innerText(), /data!B2/);
  await click('traceClear');
  assert.equal(p.url(),sharedURL);
  const deckKey = await p.locator('.rh-history [data-arg^="deck|"]').first().getAttribute('data-arg');
  assert.deepEqual(await grab('file', deckKey, 'shared-trial.pptx'), privateDeck);
  await click('step', '5');
  assert.equal(await p.locator('[data-act=submit]').count(), 0);
  await click('workPane', 'gaps');
  assert.equal(await p.locator('[data-act=workPane][data-arg=gaps] em').innerText(), '1');
  await p.locator('.growth-talk [data-act=hDoraStart]').first().click();
  await submit('hInterview');
  await p.locator('.h-interview .h-stream').filter({ hasText: '先核实哪项信息' }).waitFor();
  assert.equal(await shell.evaluate(node => node.isConnected), true);
  assert.equal(await p.locator('form[data-form=replyGrowth]').count(), 0);
  await field('text').fill('按归还时间核对');
  await click('hPauseDora');
  await p.locator('.h-artwork').waitFor();
  assert.equal(await field('text').inputValue(), '');
  assert.equal(await p.locator('[data-act=workPane][data-arg=gaps] em').innerText(), '1');
  await p.locator('.desk-context [data-act=hDoraRead]').click();
  await p.locator('.h-interview').waitFor();
  assert.equal(await field('text').inputValue(), '按归还时间核对');
  await submit('hTalk');
  await p.locator('.h-turn:not(.h-mine)').filter({ hasText: '「按归还时间核对」没有凭证' }).waitFor();
  await shot('dynamic-question');
  await p.reload();
  await p.locator('.h-turn:not(.h-mine)').filter({ hasText: '「按归还时间核对」没有凭证' }).waitFor(navigationWait);
  await ready();
  await click('hDoraReview');
  await field('finding').waitFor();
  assert.equal(await p.locator('form[data-form=hrReview]').count(), 0);
  assert.equal(await field('resolve').isChecked(), false);
  await field('resolve').check();
  await field('confirmed').check();
  await submit('hDoraConfirm');
  await p.locator('form[data-form=hrReview]').waitFor();
  assert.equal(await p.locator('[data-act=hTrial]').count(), 0);
  const interviewURL = p.url();
  await field('selected').check();
  await field('confirm').check();
  await submit('hrReview');
  await p.locator('.hr-toolbar').filter({ hasText: '已合入的修改 · 1' }).waitFor();
  await click('hTrial');
  await p.locator('.h-trial').waitFor();
  await p.reload();
  await p.locator('.h-trial').waitFor(navigationWait);
  assert.equal(await p.locator('.h-interview').count(), 0);
  await click('hCase');
  await click('hSelect');
  assert.equal(await p.locator('.h-chips>span').count(), 1);
  await field('text').fill('使用当前口径，做一页实物核对稿。');
  await submit('hTalk');
  await p.locator('.h-artwork .art').waitFor();
  const trialURL = p.url();
  const initial = await grab('hDownload', 'pptx', 'first-check.pptx');
  await p.reload();
  await p.locator('.h-trial [data-act=hHistoryGo]').click();
  await p.locator('.h-interview').waitFor();
  assert.equal(p.url(), interviewURL);
  await p.locator('.di-next [data-act=hHistoryGo]').click();
  await p.locator('.h-artwork .art').waitFor();
  assert.equal(p.url(), trialURL);
  assert.deepEqual(await grab('hDownload', 'pptx', 'original-check.pptx'), initial);
  await field('text').fill('请改一下标题，强调实物归还。');
  await submit('hTalk');
  await button('hPreview').waitFor();
  await click('workPane', 'runs');
  await p.locator('.rh-list').waitFor();
  await click('hPreview');
  await p.locator('form[data-form=hAccept]').waitFor();
  assert.match(await p.locator('.h-deckbar').innerText(), /候选改稿/);
  assert.match(await p.locator('.h-compare').innerText(), /实物归还复查/);
  await shot('preview-first-click');
  await click('hCancelPreview');
  assert.deepEqual(await grab('hDownload', 'pptx', 'preview-cancelled.pptx'), initial);
  await p.locator('.h-trial [data-act=hHistoryGo]').click();
  await click('hTrial');
  await click('hPrior');
  await click('hPriorPick');
  await p.locator('dialog[open]').filter({hasText:'实物.csv'}).waitFor();
  await click('hRunAgain');
  await p.locator('.h-artwork .art').waitFor();
  assert.notEqual(p.url(), trialURL);
  await p.locator('.h-trial [data-act=hHistoryGo]').click();
  await p.locator('.h-interview').waitFor();
  await p.locator('[data-back-graph]').click();
  await p.locator('#builder-graph [data-act=hDoraLogs]').first().waitFor();
  await click('hDoraLogs');
  await p.locator('dialog[open]').filter({ hasText: '先核实归还时间' }).waitFor();
  await p.keyboard.press('Escape');
  // Returning from an action interview must restore the decision on the
  // canvas, not just the action text in the inspector.
  const panel = p.locator('#builder-graph .at-inspector:visible');
  await panel.locator('.act-item').first().click();
  const actionId = await panel.locator('[data-act=hDoraStart]').getAttribute('data-arg');
  assert.match(actionId, /^action-/);
  const target = new URL(p.url());
  target.hash = 'work/' + encodeURIComponent(actionId);
  await p.goto('about:blank');
  await p.goto(target.href);
  await panel.locator('.act-reading').waitFor();
  assert.equal(await panel.locator('.act-read .act-path').getAttribute('aria-label'), '租约.数量');
  assert.equal(await panel.locator('.act-write .act-path').getAttribute('aria-label'), '核对单.追查状态');
  assert.match(await panel.locator('.act-write').innerText(), /核对单/);
  assert.equal(await panel.locator('[data-act=hDoraStart]').getAttribute('data-arg'), actionId);
  await p.locator('#at-graph .ob-lens').waitFor();
  await panel.locator('.ob-up').click();
  await panel.locator('.act-item').first().waitFor();
  await click('step', '1');
  await ready();
  await click('workPane', 'learn');
  await learn();
  await click('step', '5');
  await p.locator('#job-canvas [data-act=k-confirm]').waitFor();
  assert.equal(await p.locator('#job-canvas [data-act=submit]').count(), 0);
  await click('workPane', 'learn');
  await click('growthMap');
  await p.locator('#builder-graph').filter({ hasText: '核对单' }).waitFor();
  await shot('empty-graph');
  await click('step','5');
  await p.locator('#job-canvas [data-act=k-confirm]').click();
  await field('checked').check();
  await field('why').fill('仅核对合成用例');
  await submit('intention');
  await closed();
  await ready();
  await click('workPane','runs');
  await p.locator('.rh-list').waitFor();
  await shot('history');
  await click('workPane','verify');
  await p.locator('.trial-input [name=scope]').fill('R1');
  await field('investigate').check();
  await field('consent').check();
  await submit('trial');
  await ready();
  await p.locator('.ar-trial [data-act=trialProof]').first().waitFor({ state: 'attached' });
  assert.match(await p.locator('.ar-trial').innerText(), /1\/1 个决策有直接或间接引用，其中 1 个待核/);
  const receiptKey = await p.locator('.ar-trial [data-arg^="trialReview|"]').getAttribute('data-arg');
  assert.match(receiptKey, /^trialReview\|trial-/);
  const receipt = JSON.parse(await grab('file', receiptKey, 'trial-review.json'));
  const firstDeck = await grab('file', receiptKey.replace('trialReview|', 'deck|'), 'first-trial.pptx');
  assert.equal(receipt.run.basis, receipt.review.basis);
  assert.equal(receipt.review.artifacts.pptx.sha256, require('node:crypto').createHash('sha256').update(firstDeck).digest('hex'));
  const trialResult = await grab('file', receiptKey.replace('trialReview|', 'trialResult|'), 'trial-result.zip');
  assert.equal(trialResult.subarray(0, 2).toString(), 'PK');
  await p.locator('.ar-coverage summary').click();
  await click('trialProof');
  await p.locator('.mini-trace').waitFor();
  await shot('trial-proof');
  await click('runtime');
  const definition = JSON.parse(await grab('file', 'trialJson', 'trial.json'));
  assert.equal(definition.status, 'trial');
  assert.equal(definition.format, 'ko-agent/1');
  await click('close');
  await click('step', '2');
  await click('gMode', 'project');
  const population = p.locator('#instance-index');
  await population.getByText('未指定实例或分组的判断 · 1 条').click();
  assert.match(await population.locator('table[aria-label="未指定实例或分组的判断"]').innerText(),
    /是否追查[\s\S]*R1[\s\S]*核对实物，日期待补/);
  assert.match(await population.locator('.xr-summary').innerText(), /单项关联 0[\s\S]*未关联 2/);
  await population.locator('.iv-field[data-status="value"]').filter({hasText:'8件'}).waitFor();
  await population.getByLabel('按属性对比').selectOption('business.loan.qty');
  await population.locator('tr[data-entity="1"]').filter({hasText:'3件'}).click();
  await population.locator('.iv-field[data-status="value"]').filter({hasText:'3件'}).waitFor();
  await population.getByRole('button',{name:'输入字段 3'}).click();
  assert.match(await population.locator('.iv-content').innerText(),/借出[\s\S]*data!B3[\s\S]*3/);
  await population.getByLabel('按属性对比').selectOption('col:C');
  await population.locator('.iv-content .iv-selected').filter({hasText:'data!C3'}).waitFor();
  assert.match(await population.locator('.iv-content .iv-input').first().innerText(), /data!C3/);
  await p.locator('button[data-pop="graph"]').click();
  const loan = p.locator('#lp-svg [data-id="business.loan"].ob-card');
  await loan.filter({hasText:'已取值'}).waitFor();
  assert.match(await loan.getAttribute('aria-label'), /R2.*已取值/);
  await loan.click();
  await panel.locator('.iv-field').filter({hasText:'3件'}).waitFor();
  await p.getByLabel('图谱当前实例').selectOption({label:'租约 · R1'});
  await panel.locator('.iv-field').filter({hasText:'8件'}).waitFor();
  assert.doesNotMatch(await panel.innerText(), /原表示例|本次输入样例|3件/);
  await panel.locator('.iv-field').filter({hasText:'8件'}).locator('summary').click();
  const valueCell=panel.locator('.iv-source').filter({hasText:'data!B2'}).first();
  await valueCell.waitFor();
  await panel.locator('button[data-pop="list"]').waitFor();
  assert.match(await panel.locator('.ob-reads').innerText(), /借出[\s\S]*8/);
  assert.match(await panel.locator('.iv-input').first().innerText(), /借出[\s\S]*data!B2[\s\S]*8/);
  assert.match(await panel.locator('.ob-evidence').innerText(), /核对实物，日期待补/);
  await shot('object-evidence');
  await panel.locator('.ob-reads [data-arg="loans"]').click();
  const tableSample = p.locator('dialog[open] .xr-sample');
  assert.match(await tableSample.innerText(), /借出[\s\S]*R1\s+8[\s\S]*R2\s+3/);
  await p.keyboard.press('Escape');
  await closed();
  await valueCell.click();
  await p.locator('dialog[open]').filter({hasText:'data!B2'}).waitFor();
  await p.keyboard.press('Escape');
  await closed();
  await click('gEvidenceMap');
  await click('gEvidenceDecision', 'business.chase');
  await p.locator('.g-detail').filter({hasText:'核对实物，日期待补'}).waitFor();
  await click('gEvidenceMap');
  await p.locator('#lp-svg [data-id="business.memo"].ob-card').click();
  assert.equal(await panel.locator('.ob-sample').count(), 0);
  await panel.locator('.ob-outcome').first().click();
  await p.locator('dialog[open]').filter({hasText:'未明确约定归还日期'}).waitFor();
  await p.keyboard.press('Escape');
  await closed();
  await click('step', '4');
  const execution = p.locator('#trial-observer');
  await execution.locator('.xr-row').first().waitFor();
  assert.equal(await execution.locator('.xr-row').count(),1);
  assert.equal(await execution.locator('.lr-card').count(),3);
  assert.equal(await execution.locator('.xr-tabs').count(),0);
  assert.equal(await execution.locator('[data-lr-pick="0"][data-xr-tab=decisions][aria-pressed=true]').count(),1);
  await execution.locator('[data-lr-pick="0"]').click();
  assert.match(await execution.locator('.lr').innerText(), /核对实物，日期待补/);
  await shot('layers-trial');
  await execution.locator('[data-lr-pick="0"]').click();
  assert.ok((await execution.locator('.xr-row .source-badge').allTextContents()).includes('一线输入'));
  await execution.locator('[data-act=exploreShow]').first().click();
  await p.locator('.disc-finding').filter({hasText:'需要复核签收范围'}).waitFor();
  await click('exploreEvidence');
  await p.locator('.disc-proof').filter({hasText:'本次第 1 页'}).waitFor();
  await click('close');
  await click('exploreNote');
  await p.locator('form[data-form="exploreNote"] textarea').fill('对照原始签收凭证，暂保留分歧。');
  await submit('exploreNote');
  await p.locator('.disc-verification').filter({hasText:'暂保留分歧'}).waitFor();
  assert.match(p.url(), /#work\/discoveries\/investigation-/);
  await p.reload();
  await p.locator('.disc-verification').filter({hasText:'暂保留分歧'}).waitFor();
  await click('library');
  await p.locator('.ws-library').filter({hasText:'资料与引用'}).waitFor();
  await click('libraryBy','subjects');
  await p.locator('[data-library-list]').waitFor();
  await click('libraryBy','docs');
  await click('step','4');
  await execution.locator('.xr-key').first().click();
  const example = execution.locator('.xr-case').first();
  await example.waitFor();
  assert.match(await example.innerText(),/实际输入[\s\S]*本次判断逻辑[\s\S]*本次输出/);
  await example.locator('[data-xr-page]').first().click();
  await execution.locator('.xr-pair-detail').waitFor();
  const vision = execution.locator('[data-vision]');
  assert.equal(await vision.isDisabled(), true);
  assert.match(await vision.innerText(), /dsh Flash.*生成图片并判读/);
  await execution.locator('[data-render-pages]').click();
  await execution.locator('img[data-frame=actual][src]').waitFor();
  assert.match(await execution.innerText(), /页面图 · 合成渲染/);
  assert.match(await execution.innerText(), /0 张试做页已读/);
  assert.equal(await vision.isDisabled(), true);
  await execution.locator('[data-send-pages]').check();
  await vision.click();
  await execution.locator('.xr-verdict').filter({hasText:'合成图 · 已检查文字和图形'}).waitFor();
  assert.match(await execution.innerText(), /1 张试做页已读/);
  assert.equal(await vision.count(), 0);
  await shot('page-vision');
  const quality = execution.locator('[data-quality]');
  assert.equal(await quality.isDisabled(),true);
  await execution.locator('[data-profile]').selectOption('briefing');
  await execution.locator('.vq-panel').filter({hasText:'投屏汇报'}).waitFor();
  await execution.locator('[data-send-quality]').check();
  await quality.click();
  await execution.locator('.vq-reading > summary').first().click();
  await execution.locator('.vq-reading').filter({hasText:'信息层级与重点'}).waitFor();
  assert.equal(await execution.locator('.vq-reading .vq-item').count(),5);
  assert.equal(await quality.count(),0);
  assert.match(await execution.locator('.vq-panel').innerText(), /逐页均分 100 分/);
  await shot('trial-quality');
  await execution.locator('[data-show-key]').first().click();
  await execution.locator('.xr-case').first().waitFor();
  await shot('review-execution');
  const pinned=new URL(p.url());
  pinned.searchParams.set('trial', 'trial-fffffffffe');
  pinned.hash='#work/review';
  await p.goto(pinned.href);
  await execution.locator('[data-latest]').waitFor(navigationWait);
  assert.equal(await execution.locator('.xr-row').count(),0);
  pinned.searchParams.set('trial', receiptKey.split('|')[1]);
  await p.goto(pinned.href);
  await execution.locator('.xr-row').first().waitFor(navigationWait);
  assert.equal(await execution.locator('[data-trial]').inputValue(),receiptKey.split('|')[1]);
  await click('step', '5');
  await intention('proof', '在发布检查中核对本版试做记录');
  await p.locator('#job-canvas').filter({hasText:'在发布检查中核对本版试做记录'}).waitFor({state:'attached'});
  assert.equal(await p.locator('#job-canvas [data-act=submit]').count(), 0);
  await click('workPane','runs');
  await click('workPane','verify');
  await p.locator('.trial-input [name=scope]').fill('签收说明');
  await field('consent').check();
  await submit('trial');
  await ready();
  const wordKey = await p.locator('.rh-result [data-arg^="docx|"]').getAttribute('data-arg');
  const word = await grab('file', wordKey, 'original.docx');
  pinned.searchParams.set('trial', wordKey.split('|')[1]);
  pinned.hash = '#work/review/pages';
  await p.goto(pinned.href);
  await execution.locator('.xr-row').first().waitFor(navigationWait);
  assert.match(await execution.innerText(), /页面评测.*PPTX/);
  assert.equal(await execution.locator('[data-xr-tab=pages],[data-download=deck],[data-xr-page]').count(), 0);
  assert.deepEqual(await grab('file', wordKey, 'review.docx'), word);
  await shot('document-review');
  await execution.locator('[data-trial]').selectOption(receiptKey.split('|')[1]);
  await execution.locator('[data-xr-tab=pages]').click();
  await execution.locator('[data-download=deck]').waitFor();
  assert.equal(await execution.locator('[data-lr-pick="2"][aria-pressed=true]').count(),1);
  await execution.locator('[data-xr-tab=decisions]').click();
  await execution.locator('.xr-row').first().waitFor();
}
async function main() {
  const reader = createInterface({ input: server.stdout });
  const [port, dev, user, table, id, history, colleague, snapshots] = JSON.parse((await once(reader, 'line'))[0]);
  const base = `http://127.0.0.1:${port}`;
  browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || undefined });
  const login = async (account) => {
    const tab = await browser.newPage({ viewport: { width: 1512, height: 946 } });
    tab.setDefaultTimeout(7300);
    p = tab;
    tab.on('pageerror', (e) => errors.push(e.stack));
    await tab.route('**/*', async (route) => {
      const url = new URL(route.request().url());
      if (['http:', 'https:'].includes(url.protocol) && url.origin !== base) {
        errors.push(['unexpected outbound request', url.origin]);
        return route.abort();
      }
      return route.continue();
    });
    checkResponses(tab, errors);
    await tab.goto(base + '/builder.html#agents');
    await signIn(tab, account);
    return tab;
  };
  const teammate = await login(colleague);
  const developer = await login(dev);
  await reviewLayers(snapshots);
  await authorFromBlank(table, history, teammate);
  await teammate.close();
  await p.goto(base + '/builder.html#agents');
  await click('open', id);
  await intention('submit', '合成流程送审');
  await intention('approve', '核对适用范围，仅限本次合成用例');
  await intention('publish', '合成流程发布');
  await p.locator('[data-act=fork]').first().waitFor();
  await click('runtime');
  await shot('release');
  const zip = await grab('file', 'agentZip|' + id + '|1.0.0', 'agent.zip');
  assert.equal(zip.subarray(0, 2).toString(), 'PK');
  const spec = JSON.parse(await grab('file', 'agentJson|' + id + '|1.0.0', 'agent.json'));
  assert.equal(spec.status, 'released');
  const consumer = await login(user);
  await button('use').waitFor();
  assert.equal(await p.locator('[data-act=create],[data-arg^=agentZip]').count(), 0);
  assert.equal(await p.locator('[data-act=localLayerReview]').count(), 0);
  await click('use');
  await field('name').fill('租约归还复核');
  await field('scope').fill('R1');
  await field('files').setInputFiles({ name: '借还.csv', mimeType: 'text/csv', buffer: Buffer.from(table) });
  const firstState = p.waitForResponse((r) => r.ok() && new URL(r.url()).pathname.endsWith('/state'));
  await submit('use');
  await p.locator('.ar-summary').waitFor();
  const snapshot = await (await firstState).json();
  assert.equal(snapshot.selection.agentDigest, spec.digest);
  assert.deepEqual(await p.locator('.ws-primary [data-view] span').allTextContents(), ['工作台','本体','知识','评测']);
  assert.equal(snapshot.conversation.observation.findings.length,1);
  await click('observeShow');
  await p.locator('dialog .disc-finding').filter({hasText:'需要复核签收范围'}).waitFor();
  await click('observeEvidence','0');
  await p.locator('.disc-proof').filter({hasText:'本次第 1 页'}).waitFor();
  await click('close');
  await click('projects');
  await p.locator('.ws-picker .ws-choice[aria-current=true]').filter({hasText:'租约归还复核'}).waitFor();
  await click('close');
  assert.equal(snapshot.agentRun.agent.digest, spec.digest);
  assert.ok(snapshot.facts.audit.judgment.functions.length);
  assert.equal(snapshot.facts.audit.methods, undefined);
  assert.equal(snapshot.agentReview.businessAccepted, false);
  assert.ok(snapshot.agentReview.pending.length);
  assert.ok(snapshot.reviewCurrent);
  assert.ok(snapshot.agentRun.steps.length);
  await shot('workspace');
  assert.match(await p.locator('#drawing').textContent(), /剩余 3 件/);
  assert.equal(await p.locator('[data-act=mode]').count(), 0);
  assert.equal(await p.locator('.rail-link[href="#dora"]').count(), 0);
  assert.equal(await p.locator('.chat-side [data-dora-launch]').count(), 1);
  assert.ok(snapshot.conversation.topicLinks['business.chase']);
  await p.locator('.rail-link[href="#graph"]').click();
  await click('atTask');
  const detail = p.locator('.at-inspector:visible');
  await detail.locator('[data-dora-link]').waitFor();
  assert.match(await detail.locator('[data-dora-link]').getAttribute('href'), /#chat\/1\.0\.0\/select\/decision-business.chase/);
  await detail.locator('.act-item').first().click();
  assert.equal(await detail.locator('.act-read .act-path').getAttribute('aria-label'), '租约.数量');
  assert.equal(await detail.locator('.act-write .act-path').getAttribute('aria-label'), '核对单.追查状态');
  assert.match(await detail.locator('.act-write').innerText(), /核对单/);
  await shot('action-fields');
  const correction = detail.locator('[data-correct-link]');
  assert.match(await correction.getAttribute('href'), /#chat\/1\.0\.0\/correct\/action-/);
  const popup = consumer.waitForEvent('popup');
  await correction.click();
  p = await popup;
  p.setDefaultTimeout(8000);
  p.on('pageerror', e => errors.push(e.stack));
  checkResponses(p, errors);
  await field('correction').fill('这次使用者的私有说明不能发给他人，缺少凭证只标为待核。');
  await submit('hInterview');
  await field('finding').waitFor();
  assert.match(await p.locator('.di-summary').innerText(), /只对你可见/);
  assert.equal(await p.locator('.di-saved').count(), 0);
  await field('confirmed').check();
  await submit('hDoraConfirm');
  const feedback = p.locator('form[data-form=hrReview]');
  await feedback.waitFor();
  assert.match(await feedback.innerText(), /提交给专家/);
  assert.doesNotMatch(await feedback.innerText(), /合入草稿/);
  assert.equal(await feedback.locator('input:checked').count(), 0);
  await p.close();
  p = consumer;
  await p.locator('.rail-link[href="#work"]').click();
  await p.locator('#drawing').waitFor();
  assert.equal(await p.locator('.rail-link[href="#report"]').count(), 1);
  const utterance = '结论有什么依据？';
  const question = p.waitForRequest((r) => r.method() === 'POST' && new URL(r.url()).pathname.endsWith('/op'));
  await field('text').fill(utterance);
  await submit('speak');
  const sent = (await question).postDataJSON();
  assert.equal(sent.text, utterance);
  assert.equal(sent.model, true);
  assert.equal(sent.kind, 'chat');
  assert.deepEqual(Object.keys(sent).filter(k => !['kind','model','text','page','rev'].includes(k)), []);
  await p.locator('.agent-msg').filter({ hasText: '已核对本项目' }).first().waitFor();
  await p.locator('.ar-answer summary').click();
  assert.match(await p.locator('.ar-answer').innerText(), /8-5 = 3/);
  await shot('answer-sources');
  const citation = p.locator('.ar-answer [data-act=locate]').first();
  const location = await citation.innerText();
  await citation.click();
  const focused = p.locator('dialog[open] td.found [data-act=chooseCell]');
  await focused.waitFor();
  assert.equal(await focused.getAttribute('data-arg'), location);
  await click('close');
  await closed();
  await field('text').fill('改标题');
  await submit('speak');
  await click('agentPreview');
  await p.locator('.ar-compare').waitFor();
  assert.match(await p.locator('.ar-compare').innerText(), /实物归还复查/);
  assert.doesNotMatch(await p.locator('#drawing').textContent(), /实物归还复查/);
  await shot('preview');
  await click('applyAgent');
  await closed();
  await p.locator('#drawing').filter({ hasText: '实物归还复查' }).waitFor();
  await click('agentReview');
  await p.locator('.ar-board').waitFor();
  assert.equal(await p.locator('[data-act=referenceScore]').count(), 0);
  await p.getByText('首次生成记录', { exact: true }).waitFor();
  assert.deepEqual(await p.locator('.lr-card .lr-status').allTextContents(), ['待独立核验','待独立核验','回读一致']);
  await p.locator('[data-lr-pick="1"]').click();
  assert.match(await p.locator('.lr').innerText(), /data!B2/);
  if (out) await p.locator('#toast.show').waitFor({state:'hidden'});
  await shot('layers-project');
  await p.locator('[data-lr-goto=source]').click();
  assert.ok(await p.locator('#ar-target').evaluate(el=>el===document.activeElement));
  await p.locator('[data-lr-pick="1"]').click();
  await p.locator('.ar-coverage summary').click();
  assert.match(await p.locator('.ar-coverage').innerText(), /第 1 页/);
  await p.locator('.ar-board .ar-steps summary').first().click();
  await shot('review');
  const { run, review: rep } = JSON.parse(await grab('reviewFile', '', 'evaluation.json'));
  assert.equal(run.agent.digest, spec.digest);
  assert.equal(rep.businessAccepted, false);
  assert.equal(rep.decisions.length, 1);
  assert.ok(rep.fileCheck.traceability.linked);
  const counts = rep.fileCheck.traceability;
  assert.ok(Number.isInteger(counts.excludedTemplates));
  assert.ok((await p.locator('.ar-board').innerText()).includes(`另有 ${counts.excludedTemplates} 项按版式处理`));
  await p.locator('#ar-target').selectOption('p1/note');
  await click('elementProof');
  await p.waitForURL('**/?project=' + snapshot.id + '#trace');
  await p.getByText('本次判断引用的规则', { exact: true }).first().waitFor();
  assert.equal(await p.getByText('适用的规则说明', { exact: true }).count(), 0);
  await p.locator('.rail-link[href="#report"]').click();
  await p.locator('#ar-target').waitFor();
  await p.locator('#ar-target').selectOption('p1/note');
  await click('elementReport');
  await field('cause').selectOption('function');
  await field('why').fill('请区分应归还日和实物归还日。');
  await field('share').check();
  await submit('agentFeedback');
  await closed();
  await p.getByText('团队待收取', { exact: true }).waitFor();
  await click('agentCheck');
  await ready();
  await click('exports');
  const ppt = await grab('file', 'pptx', 'delivery.pptx');
  assert.equal(ppt.subarray(0, 2).toString(), 'PK');
  await closed();
  await p.locator('.rail-link[href="#work"]').click();
  await click('pageNew');
  await field('title').fill('人工复核补充');
  await submit('pageNew');
  await closed();
  await ready();
  assert.equal(await p.locator('.thumb').count(), 2);
  await click('agentReview');
  await button('agentCheck').waitFor();
  assert.match(await p.locator('.ar-head').innerText(), /内容已修改/);
  assert.equal(await p.locator('#ar-target').count(), 0);
  assert.deepEqual(await p.locator('.lr-card .lr-status').allTextContents(), ['待复查','待复查','待复查']);
  await shot('stale');
  await click('agentCheck');
  await ready();
  await p.locator('#ar-target').waitFor();
  assert.match(await p.locator('.ar-head').innerText(), /2 个页面/);
  await click('history');
  await click('restore', '1');
  await click('confirm');
  await closed();
  await ready();
  await p.locator('.rail-link[href="#work"]').click();
  await p.locator('.thumb').first().waitFor();
  assert.equal(await p.locator('.thumb').count(), 1);
  assert.doesNotMatch(await p.locator('#drawing').textContent(), /实物归还复查/);
  await click('agentReview');
  p = developer;
  await p.reload();
  await click('runtime');
  await p.locator('dialog[open]').filter({ hasText: '请区分应归还日' }).waitFor();
  await shot('inbox');
  await p.locator('dialog[open] [data-act=fork]').click();
  await field('version').fill('1.1.0');
  await submit('intention');
  await closed();
  await click('runtime');
  await click('takeFeedback');
  await closed();
  await click('fix');
  await button('issue-dora').waitFor();
  await shot('feedback');
  await click('issue-map');
  await closed();
  await p.locator('.build-head').waitFor();
  await shot('graph');
  p = consumer;
  await p.reload();
  await p.getByText('已进入开发工作台', { exact: true }).waitFor();
  assert.match(await p.locator('.ws-context').innerText(), /1.0.0/);
  assert.deepEqual(errors, []);
  console.log(
    'OK release, portable bundle, user creation, chat, approval, evidence, coverage, stale report, recheck, restore, feedback, fork and graph',
  );
}
main()
  .catch(async (e) => {
    if (p) {
      console.log(
        (await p.locator('body').innerText()).slice(0, 300),
        (await p.locator('body').innerText()).slice(-220),
      );
      await shot('failed');
    }
    console.log(errors);
    console.error(e);
    process.exitCode = 1;
  })
  .finally(async () => {
    if (browser) await browser.close();
    server.stdin.end('\n');
  });
