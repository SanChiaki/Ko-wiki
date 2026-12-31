/* A synthetic Agent and a scripted DSH behind the real tool endpoint. No provider is contacted.
   --learning starts from uploaded files instead of a difference report. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { checkResponses, signIn } = require('./browser_accounts.cjs');
const learning = process.argv.includes('--learning');
const server = spawn(process.env.PYTHON || 'python3', ['-u', '-c', `
import json,sys,threading,time
from kowiki.tests.test_embedded import FromScratch, Script, Talks, cases, learn, propose, replay
from kowiki.tests.studio_accounts import account
from kowiki.tests.wiki_fixture import TEAM
from kowiki.studio.server import Server
learning = sys.argv[1] == 'learning'
x = FromScratch() if learning else Talks()

def report(turn, words):
    if words.startswith('后台工作'):
        turn.tool('replay_status')
        return turn.say('口头清点改成**待核**，两处结果跟着变。请在页面上核对重跑结果，再决定要不要合入。')
    if words == '一直想':
        turn.say('我再查一遍原文。')
        turn.closed.wait(60)
        raise __import__('kowiki.agent.dsh_session', fromlist=['x']).Stopped('closed')
    if words == '出个错':
        raise ValueError('DSH 未能启动或中途退出，请检查账号、额度和网络后重试')
    turn.tool('read_difference')
    turn.tool('read_definition')
    turn.say('试答把**口头清点**也算进去了，成品没有算。')
    picked = turn.ask()[0]
    propose(turn, quote=(picked['selected'] or [picked['custom']])[0])
    turn.tool('start_replay')
    turn.say('修改已经提出，正在重跑历史案例。')
Script.play = learn if learning else report
if not learning:
    # One number is corrected. The other stays, under the opposite condition.
    under = lambda text: {**cases.fact(5), 'status':'conditional', 'condition':text}
    replay.Wording.before = {'O1':under('签收凭证齐全时'), 'O2':cases.fact(4)}
    replay.Wording.after = {'O1':under('签收凭证不齐全时'), 'O2':cases.fact(3)}
try:
    x.setUp()
    x.early = False
    user = account(x.store, '复核员', 'developer', [TEAM])
    http = Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port, user, x.meta['id'], x.report, replay.METHOD, replay.STRICT]))
    for line in sys.stdin:
        if not line.strip():
            break
        if line.strip() == 'elsewhere':
            x.meta['rev'] = x.state()['rev']
            x.post('review', key=x.propose('另一种写法。', via=None), outcome='merge', why='换一种写法')
        print(json.dumps({'items': x.state()['items'].get(replay.METHOD, {}).get('body'),
                          'answers': [a['answer'] for a in x.state().get('growth', {}).get('answers', [])],
                          'changes': [[c['status'], c['by'], c.get('review', {}).get('replay')] for c in x.state()['changes'].values()]}))
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`, learning ? 'learning' : 'report'], {stdio:['pipe', 'pipe', 'inherit']});

let browser, page;
const errors = [], lines = createInterface({input:server.stdout});
const shots = process.env.SHOTS;
const shot = async name => shots && page.screenshot({path:`${shots}/${name}.png`});
async function main() {
  const [port,user,id,report,,strict] = JSON.parse((await once(lines, 'line'))[0]);
  const draft = async (ask = 'state') => {
    const reply = once(lines, 'line');
    server.stdin.write(ask + '\n');
    return JSON.parse((await reply)[0]);
  };
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  const context = await browser.newContext({viewport:{width:1440,height:900}, deviceScaleFactor:shots ? 2 : 1});
  page = await context.newPage();
  page.setDefaultTimeout(12000);
  page.on('pageerror', err => errors.push(err.message));
  checkResponses(page, errors);
  const root = `http://127.0.0.1:${port}/?agent=${id}`;
  const click = selector => page.locator(selector).first().click();
  const talk = page.locator('#talk');
  const state = value => page.locator(`#talk[data-state=${value}]`).waitFor();
  const say = async text => { await page.locator('#talk-say textarea').fill(text); await page.keyboard.press('Enter'); };
  await page.goto(root + '#work/benchmark/' + report);
  if (learning) return fromScratch({root, user, click, state, say, talk, draft});
  await signIn(page, user);
  const before = await draft();

  // Start from the difference, answer one question, and read the replay.
  await click('.bk-report [data-act=talkAsk]');
  await page.locator('form[data-form=talkBegin] textarea').fill('口头清点不该算');
  await shot('1-start');
  await page.locator('form[data-form=talkBegin] [name=authorized]').check();
  await click('form[data-form=talkBegin] button[type=submit]');
  await state('asking');
  assert.equal(await page.locator('#talk-say').isVisible(), false);
  await shot('2-question');
  await page.reload();
  await state('asking');
  assert.match(await talk.innerText(), /口头清点不该算[\s\S]*读评测差异[\s\S]*只有口头清点算不算数/);
  // The first page lists the question too, and opens the conversation that asked it.
  const asked = page.locator('[data-todo]').filter({hasText:'DSH 在对话里问了你一个问题'});
  await page.goto(`http://127.0.0.1:${port}/builder.html`);
  await asked.locator('[data-act=todoGo]').click();
  await state('asking');
  await page.locator('.tk-option').filter({hasText:'没有盘点记录都写待核'}).click();
  await click('form[data-form=talkAnswer] button[type=submit]');
  await state('idle');
  assert.match(await page.locator('#talk-log').innerText(), /两处结果跟着变/);
  assert.equal(await page.locator('#talk-log b').filter({hasText:/^待核$/}).count(), 1);
  assert.equal((await draft()).items, before.items);
  // Beside the panel the workbench is narrower. Its tabs must neither overlap nor be cut off.
  assert.equal(await page.locator('.desk-tabs button').evaluateAll(tabs => tabs.some((tab, i) => {
    const next = tabs[i + 1];
    return next && [...tab.children, tab].some(v => v.getBoundingClientRect().right > next.getBoundingClientRect().left + 1)
      || tab.getBoundingClientRect().right > tab.parentElement.getBoundingClientRect().right;
  })), false);
  await shot('3-proposal');

  // The person reads both wordings, the basis and the replay, then merges with their own login.
  await click('.tk-card[data-status=pending] [data-act=talkReview]');
  const dialog = page.locator('#modal[open]');
  await dialog.locator('.cr-case').first().waitFor();
  const text = await dialog.innerText();
  assert.match(text, /经 DSH 提出/);
  assert.match(text, /没有盘点记录都写待核/);
  assert.match(text, /第 1 次重跑：2 处变化，没有变差/);
  assert.match(text, /1 处只有条件或待核原因变了/);
  assert.match(text, /签收凭证齐全时[\s\S]*签收凭证不齐全时[\s\S]*数值没变/);
  assert.ok(text.includes(strict));
  await shot('4-review');
  await dialog.locator('form[data-form=review] textarea[name=why]').fill('与成品一致');
  await click('form[data-form=review] button[type=submit]:not([value])');
  await page.locator('#modal:not([open])').waitFor({state:'attached'});
  await page.locator('.tk-card[data-status=merge]').waitFor();
  const merged = await draft();
  assert.equal(merged.items, strict);
  assert.equal(merged.changes[0][0], 'merge');
  assert.equal(merged.changes[0][1], '复核员');
  assert.ok(merged.changes[0][2]);

  // Stop, a readable failure, continue, and abandon.
  await say('一直想');
  await state('running');
  await page.locator('.tk-dsh').filter({hasText:'再查一遍原文'}).waitFor();
  await click('[data-act=talkStop]');
  await state('stopped');
  assert.match(await talk.innerText(), /已停止。记录保留/);
  await say('出个错');
  await state('failed');
  assert.match(await talk.innerText(), /请检查账号、额度和网络/);
  await shot('5-failed');
  // Another change made this result obsolete. The record stays readable and says why it cannot go on.
  assert.equal((await draft('elsewhere')).items, '另一种写法。');
  await page.reload();
  await page.locator('#talk-foot').filter({hasText:'这份评测已经失效，请重新回放'}).waitFor();
  assert.equal(await page.locator('#talk-say').isVisible(), false);
  assert.match(await talk.innerText(), /两处结果跟着变/);
  await click('#talk-foot [data-act=talkDrop]');
  await click('form[data-form=talkDrop] button[type=submit]');
  await state('dropped');
  assert.equal((await draft()).items, '另一种写法。');
  await click('[data-act=talkHide]');
  assert.equal(await talk.count(), 0);
  assert.deepEqual(errors, []);
  console.log('OK conversation, question, replay, personal merge, stop and record');
}
async function fromScratch({root, user, click, state, say, talk, draft}) {
  await page.goto(root + '#work');
  await signIn(page, user);
  await click('[data-act=talkAsk]');
  await page.locator('form[data-form=talkBegin] textarea').fill('帮我从这个项目学一个');
  await page.locator('form[data-form=talkBegin] [name=authorized]').check();
  await click('form[data-form=talkBegin] button[type=submit]');
  await page.locator('.tk-dsh').filter({hasText:'需要你时再问'}).waitFor();
  await state('idle');
  assert.match(await talk.innerText(), /开始学习资料[\s\S]*学习资料已结束/);
  await say('签收凭证必须留存，没有就写待核');
  const card = page.locator('[data-draft] form');
  await card.waitFor();
  await state('idle');
  await page.locator('.job-activity').filter({hasText:'项判断待澄清'}).waitFor();
  await shot('6-interview');
  assert.match(await card.innerText(), /决定？[\s\S]*依据？/);
  // Keep these notes open in a second tab. A new study asks again, so they can no longer be recorded.
  const old = await page.context().newPage();
  old.setDefaultTimeout(12000);
  old.on('pageerror', err => errors.push(err.message));
  await old.goto(root + '#work');
  await old.locator('.desk-tabs button').filter({hasText:'学习资料'}).click();
  await old.locator('[data-act=talkAsk]').first().click();
  await old.locator('[data-draft] textarea').first().fill('旧页面上的旧答案');
  await page.locator('summary').filter({hasText:'历史资料与参考样式'}).click();
  await click('[data-act=restartGrowth]');
  await page.locator('form[data-form=resetGrowth] input[name=why]').fill('资料要重看');
  await click('form[data-form=resetGrowth] button[type=submit]');
  await page.locator('[data-draft]').filter({hasText:'这份纪要没有记录'}).waitFor();
  assert.equal(await card.count(), 0);
  await say('重新开始');
  await page.locator('.tk-dsh').filter({hasText:'需要你时再问'}).nth(1).waitFor();
  await state('idle');
  await say('签收凭证必须留存，没有就写待核');
  await card.waitFor();
  await state('idle');
  // The newer notes do not vouch for the older ones. The old tab is refused and shows what replaced them.
  await old.locator('[data-draft] button[type=submit]').click();
  await old.locator('[data-draft]').filter({hasText:'已有更新的纪要'}).waitFor();
  assert.equal(await old.locator('[data-draft] form').count(), 1);
  assert.notEqual(await old.locator('[data-draft] form textarea').first().inputValue(), '旧页面上的旧答案');
  assert.deepEqual((await draft()).answers, []);
  await old.close();
  await card.locator('textarea').first().fill('签收凭证必须留存，缺失时写待核');
  await card.locator('button[type=submit]').click();
  await page.locator('.tk-dsh').filter({hasText:'学完了'}).waitFor();
  await state('idle');
  assert.match(await page.locator('[data-draft]').last().innerText(), /已按你确认的内容记录/);
  assert.equal((await draft()).answers[0], '签收凭证必须留存，缺失时写待核');
  assert.match(await talk.innerText(), /纪要已确认，请继续/);

  // The finished study opens the ontology conversation. Its proposal goes through the existing group review.
  await click('#job-rail [data-act=library], #job-rail [data-arg=knowledge]');
  await click('.ev-home [data-act=talkAsk]');
  await page.locator('form[data-form=talkBegin] textarea').fill('租约其实叫借用合同');
  await page.locator('form[data-form=talkBegin] [name=authorized]').check();
  await click('form[data-form=talkBegin] button[type=submit]');
  await page.locator('.tk-dsh').filter({hasText:'本体修改可以复核了'}).waitFor();
  await state('idle');
  await click('.tk-card[data-status=pending] [data-act=talkReview]');
  const dialog = page.locator('#modal[open]');
  await dialog.locator('form[data-form=reviewEvolution]').waitFor();
  assert.match(await dialog.innerText(), /对话中的原话 · 复核员[\s\S]*租约其实叫借用合同/);
  await shot('7-ontology');
  await dialog.locator('form[data-form=reviewEvolution] textarea').fill('叫法已核对');
  await dialog.locator('form[data-form=reviewEvolution] [name=confirmed]').check();
  await click('form[data-form=reviewEvolution] button[type=submit]:not([value])');
  await page.locator('.tk-card[data-status=merge]').waitFor();
  assert.deepEqual(errors, []);
  console.log('OK learning conversation, confirmed interview, ontology group review');
}
main().catch(async err => {
  console.error(err);
  if (page) { await page.screenshot({path:'/tmp/talk-failure.png'}).catch(() => {}); console.error((await page.locator('body').innerText().catch(() => '')).slice(0, 1500)); }
  process.exitCode = 1;
}).finally(async () => {
  await browser?.close();
  server.stdin.end('\n');
});
