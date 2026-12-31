/* Synthetic Studio journey. Study, trial, independent checks and sign-off use the same headless services. */
const { chromium } = require('playwright');
const { signIn, checkResponses, navigationWait } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const fs = require('node:fs');

const server = spawn(process.env.PYTHON || 'python3', ['-Bu', '-c', `
import json, sys, threading, traceback
from contextlib import redirect_stdout
from functools import partial
from kowiki.studio import server
from kowiki.tests import wiki_fixture as demo
from kowiki.tests.test_wiki_revisions import inland_group
from kowiki.tests.studio_accounts import account
from kowiki.workspace import service as workspace
demo.task=partial(demo.task,check_scope=True)
demo.task=demo.exploring("沿海 检测 电源线")
x=demo.Workshop()
try:
    x.setUp()
    dev=account(x.store, x.expert.name, "developer", [demo.TEAM])
    http=server.Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port,dev,x.user_account,demo.RULE,demo.APPENDIX,demo.INPUT,demo.PROOF]))
    for line in sys.stdin:
        command=json.loads(line)
        try:
            with redirect_stdout(sys.stderr):
                if command.get("study"):
                    x.meta={"id": command["study"], "rev":command["rev"]}
                    draft=x.load()
                    assert len(draft["wiki"]["sources"])==len(draft["docs"])==1
                    assert next(iter(draft["docs"].values()))["name"]=="手册.txt"
                    x.study("内陆")
                    card=next(c for c in x.load()["items"].values() if c["kind"]=="method")
                    x.edit("change",key=card["id"],editAs="wording",title=card["title"],
                           body=card["body"].replace("检测","检验"),why="统一专家用语")
                if command.get("trial"):
                    x.meta.update(rev=command["trial"])
                    assert x.load()["items"]["decision-business.reuse"]["review"]["wikiNeeds"]["aliases"]=={"检测":"检验"}
                    x.approve_definition()
                    x.edit("trial",scope="合成试做",consent=True)
                if command.get("assessment"):
                    x.meta.update(rev=command["assessment"])
                    assert x.load()["proof"]["wikiDecisions"][0]["choice"]=="none"
                    x.assessment_inputs("内陆")
                    x.audit("validate",scope="V",independent=True,consent=True)
                    assert not x.load()["validation"]["passed"]
                if command.get("release"):
                    x.meta.update(rev=command["release"])
                    assert x.latest()["wikiDecisions"][0]["choice"]=="none"
                    assert x.load()["validation"]["passed"]
                    demo.base.publish(x)
                rows=x.store.projects()
                with x.store.connection() as db:
                    feedback=db.execute("SELECT message FROM agent_feedback").fetchall()
                result={"projects":rows, "messages":[r[0] for r in feedback]}
                if command.get("group"):
                    result["group"]=inland_group(x)
                if pid:=command.get("retitle"):
                    assert len(x.store.get(pid)["finalization"]["wikiDecisions"])==12
                    actor=x.store.session_actor(x.user_session)
                    workspace.modify(x.store,pid,{"rev":x.store.get(pid)["rev"], "kind":"deck","op":"edit",
                                     "page":"p1","item":"head","props":{"text":"站点核对明细"}},actor)
                    workspace.modify(x.store,pid,{"rev":x.store.get(pid)["rev"], "kind":"agentCheck"},actor)
                if command.get("onlyProject"):
                    result["readonly"]=account(x.store, "项目协作者", "user", [command["onlyProject"]])
        except Exception:
            traceback.print_exc()
            result={"failed":True}
        print(json.dumps(result))
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`], {stdio:['pipe','pipe','inherit']});

const lines = createInterface({input:server.stdout});
const errors = [];
const result = async (command = {}) => {
  const pending = once(lines, 'line');
  server.stdin.write(JSON.stringify(command) + '\n');
  const r = JSON.parse((await pending)[0]);
  assert(!r.failed);
  return r;
};
let browser, p;
const click = k => p.locator('[data-act="' + k + '"]:visible').first().click();
const field = k => p.locator('dialog[open] [name="' + k + '"]:visible').first();
const submit = k => p.locator('form[data-form="' + k + '"] button[type=submit]').click();
const done = () => p.locator('body:not([aria-busy="true"])').waitFor();
const shot = async (name, fullPage = true) => {
  if (p && process.env.KOWIKI_TEST_ARTIFACTS)
    await p.screenshot({path:process.env.KOWIKI_TEST_ARTIFACTS + '/wiki-' + name + '.png',fullPage,timeout:5000});
};
const upload = (name, text) => ({name, mimeType:'text/plain', buffer:Buffer.from(text)});
const tab = label => p.locator('.center-tabs a').filter({hasText:label}).click();
const fill = async (name, value) => field(name).fill(value);
const state = () => p.waitForResponse(r=>r.ok() && new URL(r.url()).pathname.endsWith('/state'));
const post = op => p.waitForResponse(r => r.ok() && r.request().method()==='POST' &&
  new URL(r.url()).pathname.endsWith('builder') && r.request().postDataJSON().op===op);

(async () => {
  const [port, dev, user, rule, appendix, data, proof] = JSON.parse((await once(lines, 'line'))[0]);
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  async function login(account, hash) {
    const context = await browser.newContext({viewport:{width:1440,height:940}});
    p = await context.newPage();
    p.setDefaultTimeout(14000);
    p.on('pageerror', e => { console.error(e.message); errors.push(e.stack); });
    checkResponses(p, errors);
    await p.goto(base + '/builder.html' + hash);
    await signIn(p, account);
    return p;
  }
  const developer = await login(dev, '#knowledge');
  await click('wikiNew');
  await fill('name','线缆知识库');
  await field('manuals').setInputFiles([upload('手册.txt',rule),upload('附录.txt',appendix)]);
  await fill('scope','站点改造');
  await field('analyze').check();
  await field('authorized').check();
  await submit('wikiImport');
  await field('checked').check();
  await submit('wikiPublish');
  await p.waitForURL(/#knowledge\/[a-f0-9]{64}$/);
  const sources = p.locator('#wiki-pages .wiki-source');
  await sources.first().waitFor();
  const first = p.url();
  // A fresh document restores its account before opening the pinned edition.
  // Keep the normal click deadline separate from these navigation steps.
  const [identity] = await Promise.all([
    p.waitForResponse(r => r.url().endsWith('/api/info') && r.ok(), navigationWait),
    p.reload(navigationWait),
  ]);
  assert.equal((await identity.json()).name, dev.username);
  const selected = p.locator('.wiki-layout a[aria-current=true]');
  await selected.waitFor(navigationWait);
  assert.equal(new URL(await selected.getAttribute('href'), base).href, first);
  assert.equal(await selected.locator('b').innerText(), 'K1');
  assert.equal(await sources.count(), 2);
  const firstAppendix = sources.filter({hasText:'附录.txt'});
  await firstAppendix.locator('summary').click();
  await firstAppendix.locator('.wiki-body').filter({hasText:'海桐'}).waitFor();
  await shot('01-library');
  assert.equal((await result()).projects.length, 0);
  await tab('Agent 中心');
  await click('create');
  await fill('name','方案智能体');
  await submit('create');
  await p.locator('textarea[name=deliver]:visible').fill('电源线改造方案');
  await submit('contract');
  await click('wikiChoose');
  await click('wikiSelect');
  const checks = p.locator('dialog [name=source]');
  await checks.first().waitFor();
  assert.equal(await checks.count(),2);
  await checks.first().check();
  await field('authorized').check();
  await shot('02-bind');
  const applied = post('bindWiki');
  await submit('wikiBind');
  const meta = await (await applied).json();
  await done();
  assert.equal((await result({study:meta.id, rev:meta.rev})).projects.length,0);
  await p.reload();
  await p.locator('#job-rail [data-arg="2"]').click();
  await p.locator('[data-act=k-tab][data-arg=changes]:visible').first().click();
  await click('k-review');
  assert.match(await p.locator('dialog .wiki-needs').innerText(), /修改后的判断已不含原用语.*检测/);
  assert.equal(await field('term1').inputValue(), '检测');
  await fill('wording1', '检验');
  await fill('why', '判断改用检验，查原文仍用检测。');
  await shot('02-terms');
  const reviewed = post('review');
  await p.locator('form[data-form=review] .primary').click();
  const merged = await (await reviewed).json();
  await done();
  await p.locator('[data-act=k-tab][data-arg=definition]:visible').first().click();
  await p.locator('[data-act=k-focus]').filter({hasText:'哪些电源线可以利旧'}).first().click();
  await click('k-edit');
  await click('k-terms');
  assert.equal(await field('wording1').inputValue(), '检验');
  await fill('term1', '防腐检测');
  await fill('why', '只调整查询原词，保留业务用语。');
  const proposed = post('change');
  await submit('editTerms');
  assert.equal((await (await proposed).json()).rev, merged.rev + 1);
  await done();
  await click('k-review');
  await p.locator('dialog .wiki-needs').filter({hasText:'仅调整必查词'}).waitFor();
  assert.match(await p.locator('dialog .wiki-needs').innerText(), /检测.*改为.*防腐检测/);
  await fill('why', '暂不限定检测种类，本次仍用已复核的规范原词。');
  await shot('02-terms-only', false);
  const canceled = post('review');
  await p.locator('form[data-form=review] [value=cancel]').click();
  const kept = await (await canceled).json();
  await done();
  assert.equal((await result({trial:kept.rev})).projects.length,0);
  await p.reload();
  await p.locator('.desk-tabs [data-arg="runs"]').click();
  await click('openRun');
  await click('proof');
  const scope = async name => {
    const question = p.locator('dialog .scope-question');
    await question.waitFor();
    assert.match(await question.innerText(), /环境 · 内陆/);
    assert.match(await question.innerText(), /仍待核/);
    assert.equal(await field('scope0').inputValue(), '');
    await field('scope0').selectOption('none');
    await fill('why0', '已核对手册和附录，本案例无环境附加条款，保留待核。');
    await question.evaluate(el => el.scrollIntoView({block:'center',behavior:'instant'}));
    await shot(name, false);
  };
  await fill('why', '试做稿仍待项目方补证。');
  await scope('02-trial-scope');
  const proofDone = post('proof');
  await submit('wikiProof');
  const checked = await (await proofDone).json();
  await done();
  assert.equal((await result({assessment:checked.rev})).projects.length,0);
  await p.reload();
  await p.locator('#job-rail [data-arg="4"]').click();
  await p.locator('details.xr-archive > summary').click();
  await click('report');
  await field('verified0').check();
  await fill('basis0','原始输入没有证明，已列出待核条件。');
  await scope('02-assessment-scope');
  const votesDone = post('validate');
  await p.locator('form[data-form=votes] button[name=only]').click();
  const graded = await (await votesDone).json();
  await done();
  assert.equal((await result({release:graded.rev})).projects.length,0);

  const customer = await login(user, '#projects');
  await click('chooseVersion');
  await click('use');
  await p.locator('form[data-form=use]').waitFor();
  await p.keyboard.press('Escape');
  assert.equal((await result()).projects.length,0);
  await tab('Agent 中心');
  await click('wikiRead');
  const origins = await p.locator('dialog .wiki-needs').innerText();
  assert(origins.includes('哪些电源线可以利旧') && origins.includes('第4条') && !origins.includes('海桐'));
  assert(origins.includes('必查术语 · 客户许可、检测') && origins.includes('按本次取值补查 · 站点的环境'));
  assert(origins.includes('判断用语“检验”查询规范原词“检测”'));
  await shot('03-origins');
  await p.keyboard.press('Escape');
  await click('use');
  await p.locator('form[data-form=use]').waitFor();
  await p.keyboard.press('Escape');
  assert.equal((await result()).projects.length,0);
  await tab('我的项目');
  await click('chooseVersion');
  const create = async (name, survey = data) => {
    await click('use');
    await fill('name', name);
    await fill('scope','A站');
    await field('files').setInputFiles(upload('勘测.csv',survey));
    if (await field('investigate').count()) await field('investigate').uncheck();
    const response = state();
    await submit('use');
    const snap = await (await response).json();
    await p.waitForURL(base + '/?project=' + snap.id + '#work');
    await p.locator('.project-scope').waitFor();
    return snap;
  };
  const initial = await create('A站改造方案');
  assert.equal((await result()).projects.length,1);
  assert.equal(initial.wikiTrace.queries[1].hits[0].building,false);
  assert(initial.agentReview.pending.length);
  await shot('04-draft');
  await click('supplement');
  await fill('facts', proof);
  await field('authorizedFacts').check();
  await submit('projectSupplement');
  await click('agentPreview');
  await shot('05-confirm');
  await click('applyAgent');
  await p.locator('.thumb').nth(3).click();
  await p.locator('#drawing [data-id=detailr1c2]').click();
  await p.locator('.proof-open[data-arg="p4/detailr1c2"]').click();
  const evidence = await p.locator('dialog .project-proof').innerText();
  for (const t of ['新增','6-4 = 2 根','海桐','第4条','现场补证','无需留备','勘测.csv','line:1']) assert(evidence.includes(t), t);
  assert(evidence.includes('采用') && evidence.includes('项目补证-r1.txt'));
  assert(evidence.includes('必查条件') && evidence.includes('环境 · 沿海') && evidence.includes('有原文'));
  await shot('06-evidence');
  await p.locator('dialog .proof-query').last().scrollIntoViewIfNeeded();
  await shot('06-appendix');
  assert(!evidence.includes('拆查线索'));
  await p.locator('dialog [data-act=projectProof]').click();
  const lead = p.locator('dialog .proof-query').filter({hasText:'沿海 检测 电源线'});
  await lead.scrollIntoViewIfNeeded();
  const suggestion = await lead.innerText();
  assert(suggestion.includes('拆查线索 · 命中 沿海、检测 · 未覆盖 电源线'),suggestion);
  assert(suggestion.includes('本次查询只提供线索，须按命中词核实后再引用'));
  await shot('06-lead');
  await p.keyboard.press('Escape');
  assert.equal(await p.locator('.thumb.current').getAttribute('data-arg'),'p4');
  await click('finalReview');
  await field('checked').check();
  await submit('confirmProject');
  const file = p.waitForEvent('download');
  await click('finalDownload');
  const frozen = await file;
  assert(frozen.suggestedFilename().includes(initial.id + '-r3-final.pptx'));
  if (process.env.KOWIKI_TEST_ARTIFACTS)
    await frozen.saveAs(process.env.KOWIKI_TEST_ARTIFACTS + '/wiki-final.pptx');
  assert.equal(fs.readFileSync(await frozen.path()).subarray(0,2).toString(),'PK');
  await p.keyboard.press('Escape');
  assert.deepEqual((await result()).messages,[]);
  await click('reportIssue');
  await fill('why','请确认环境限制的覆盖范围');
  await field('share').check();
  await submit('agentFeedback');
  await done();
  assert.deepEqual((await result()).messages,['请确认环境限制的覆盖范围']);

  p=developer;
  await p.goto(first);
  await click('wikiNext');
  await field('manuals').setInputFiles(upload('说明.txt','新版术语说明。'));
  await fill('scope','站点改造');
  await field('authorized').check();
  await submit('wikiImport');
  await field('checked').check();
  await submit('wikiPublish');
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'K2'}).waitFor();
  // The notice about the new edition opens the part of the library page where it is settled.
  await p.goto(base+'/builder.html');
  await p.locator('[data-todo]').filter({hasText:'知识 K2 已发布'}).first().locator('[data-act=todoGo]').click();
  const landed = p.locator('.wiki-bound.landed');
  await landed.waitFor();
  assert.equal(await landed.evaluate(el => el === document.activeElement), true);
  await shot('06-todo-landed');

  p=customer;
  await p.locator('.mast a[href="/builder.html#projects"]').click();
  await p.locator('.center-project').waitFor();
  await shot('07-projects');
  const resume = state();
  await p.locator('.center-project').click();
  const saved = await (await resume).json();
  assert.equal(saved.rev,5);
  assert.equal(saved.id,initial.id);
  assert.equal(saved.wikiTrace.latest,2);
  assert.equal(saved.wikiTrace.version,1);
  assert(saved.projectDelivery.current);
  assert.equal(saved.selection.version,'1.0.0');
  await p.locator('.project-scope').waitFor();
  await p.locator('.mast .ws-context').filter({hasText:'已有 K2'}).waitFor();
  await shot('08-reopened');

  const viewer = (await result({onlyProject:initial.id})).readonly;
  await login(viewer, '#projects');
  await p.locator('.center-project').waitFor();
  assert.equal(await p.locator('[data-act=chooseVersion]').count(),0);
  const limited = state();
  await p.locator('.center-project').click();
  const snapshot = await (await limited).json();
  assert(snapshot.wikiTrace.gap && !snapshot.canRepeatRelease);
  assert(!JSON.stringify(snapshot).includes('海桐'));
  await p.locator('.project-scope').waitFor();
  await shot('08-project-only');

  const other = await customer.context().newPage();
  p=other;
  await p.goto(base+'/builder.html#agents');
  const second = await create('另一份方案');
  assert.notEqual(second.id,initial.id);
  assert.equal((await result()).projects.length,2);
  for (const place of ['内陆','沿海地区']) {
    await p.goto(base + '/builder.html#projects');
    await click('chooseVersion');
    await create(place + '方案', data.replace('沿海', place));
    await click('supplement');
    await fill('facts', proof);
    await field('authorizedFacts').check();
    await submit('projectSupplement');
    await click('agentPreview');
    await click('applyAgent');
    await p.locator('.project-scope').filter({hasText:'适用范围待确认'}).waitFor();
    await click('finalReview');
    const question = p.locator('dialog .scope-question');
    const text = await question.innerText();
    assert(text.includes('已查，未找到明确条款') && text.includes(place));
    assert.equal(await field('scope0').inputValue(),'');
    assert.equal(await field('scope0').locator('optgroup option').count(), place === '内陆' ? 2 : 1);
    const evidence = question.locator('summary');
    await evidence.click();
    assert((await question.innerText()).includes('技术合格且得到客户许可'));
    await evidence.click();
    if (place === '内陆') await field('scope0').selectOption('none');
    else {
      assert(text.includes('海桐') && text.includes('已引用'));
      await field('scope0').selectOption({index:1});
    }
    const reason = place === '内陆' ? '已核对站点位置，本项目沿用通用要求。' : '本站适用沿海附录，已核实检测证明。';
    await fill('why0',reason);
    await field('checked').check();
    await shot(place === '内陆' ? '08-inland' : '08-coastal');
    await submit('confirmProject');
    await p.locator('dialog [data-act=finalDownload]').waitFor();
    assert((await question.innerText()).includes(reason));
    await p.keyboard.press('Escape');
  }
  const group = (await result({group:true})).group;
  await p.goto(base + '/?project=' + group + '#work');
  await click('finalReview');
  const split = p.locator('dialog [data-scope-split]');
  const cards = p.locator('dialog .scope-question:visible');
  await split.waitFor();
  assert.equal(await cards.count(),1);
  assert.match(await cards.innerText(), /S01站.*S12站/);
  await split.check();
  assert.equal(await cards.count(),12);
  await split.uncheck();
  await field('scope0').selectOption('none');
  const why = '已核对 12 个内陆站点，均适用通用手册。';
  await fill('why0', why);
  await field('checked').check();
  await shot('08-group', false);
  await submit('confirmProject');
  await p.locator('dialog [data-act=finalDownload]').waitFor();
  await result({retitle:group});
  await p.reload();
  await click('finalReview');
  assert.equal(await field('scope0').inputValue(), 'none');
  assert.equal(await field('why0').inputValue(), why);
  assert.equal(await field('checked').isChecked(), false);
  await shot('08-retitle', false);
  await field('checked').check();
  await submit('confirmProject');
  await p.locator('dialog [data-act=finalDownload]').waitFor();
  const again = customer.waitForResponse(r=>r.ok() && new URL(r.url()).pathname.endsWith('/state'));
  await customer.reload();
  assert.equal((await (await again).json()).id, initial.id);
  p=developer;
  await p.goto(first);
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'K1'}).waitFor();
  await firstAppendix.locator('summary').click();
  await firstAppendix.locator('[data-act=wikiAccess]').click();
  await field('audience').selectOption('developers');
  await field('checked').check();
  const revoke = post('wikiAccess');
  await submit('wikiAccess');
  await revoke;

  p=customer;
  await click('projectProof');
  const redacted = await p.locator('dialog .project-proof').innerText();
  assert(redacted.includes('原文暂不可用') && redacted.includes('第4条') && !redacted.includes('海桐'));
  await shot('09-permissions');
  await p.keyboard.press('Escape');
  await p.goto(base+'/builder.html#projects');
  await click('chooseVersion');
  const unavailable = await create('待核的另一站');
  assert(unavailable.wikiTrace.gap && unavailable.agentRun.incomplete);
  assert.equal(unavailable.wikiTrace.queries[1].status, 'unavailable');
  assert(!JSON.stringify(unavailable).includes('海桐'));
  assert(unavailable.wikiTrace.checks.some(c => !c.covered && c.condition.includes('沿海')));
  await shot('10-restricted');

  // A later edition cannot clear a previous order. Explicit withdrawal restores
  // eligible projects while preserving both the original file and the source ACL.
  p=developer;
  await p.locator('.wiki-layout a').filter({hasText:'K2'}).click();
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'K2'}).waitFor();
  await click('wikiNext');
  await field('manuals').setInputFiles(upload('复核要求.txt','新版核对使用范围。'));
  await fill('scope','站点改造');
  await field('reviewPrevious').check();
  await field('authorized').check();
  await submit('wikiImport');
  await field('checked').check();
  await submit('wikiPublish');
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'K3'}).waitFor();
  const recheck = async () => {
    p=customer;
    const pending = state();
    const url = base + '/?project=' + initial.id + '#work';
    if (p.url() === url) await p.reload();
    else await p.goto(url);
    const snapshot = await (await pending).json();
    assert.equal(snapshot.id, initial.id);
    return snapshot;
  };
  const flagged = await recheck();
  assert(flagged.wikiTrace.mustReview && flagged.projectDelivery.current && !flagged.canRepeatRelease);
  p=developer;
  await click('wikiWithdrawReview');
  await fill('reason','复核范围误选，确认原版可继续使用。');
  await field('checked').check();
  const withdrawal = post('wikiWithdrawReview');
  await submit('wikiWithdrawReview');
  await withdrawal;
  await p.locator('.wiki-layout .callout').filter({hasText:'复核范围误选'}).waitFor();
  assert.equal(await p.locator('[data-act=wikiWithdrawReview]').count(),0);
  await shot('11-withdrawal');
  const restored = await recheck();
  assert(!restored.wikiTrace.mustReview && restored.canRepeatRelease && restored.projectDelivery.current);
  assert.equal(restored.wikiTrace.version, 1);
  assert.equal(restored.wikiTrace.latest, 3);
  assert(restored.wikiTrace.gap && !JSON.stringify(restored).includes('海桐'));
  assert.deepEqual(errors,[]);
  console.log('OK Wiki edition, Agent references, two project entry points, source, proof, final PPT and return');
})().catch(async error => {
  console.error(error);
  if (p) {
    await shot('error').catch(()=>{});
    console.error(await p.locator('#toast').textContent({timeout:1000}).catch(()=>''));
  }
  process.exitCode=1;
}).finally(async () => {
  server.stdin.end();
  if (browser) await browser.close();
});
