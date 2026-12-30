/* Synthetic only. The fixture gates model calls so a desktop test can observe intermediate UI.
   Latency and scheduling measurements use an independent run with no gates. */
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {once} = require('node:events');
const {join} = require('node:path');
const {createInterface} = require('node:readline');
const {chromium} = require('playwright');
const {signIn, checkResponses} = require('./browser_accounts.cjs');

const host = `
import json, sys, threading
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from kowiki.agent.authoring import collection, selection, study_inbox
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
from kowiki.tests.test_pilot_host import PilotHost, TEAM
from kowiki.tests.test_growth import TABLE
from kowiki.workspace import applications
test = PilotHost()
finish = threading.Event()
try:
    test.setUp()
    direct = sys.argv[1] == "direct"
    late = sys.argv[1] == "late"
    linked = sys.argv[1] == "linked"
    if sys.argv[1] == "inventory":
        assert test.inventory()["status"] == "needs_examples"
    elif sys.argv[1] == "conflict":
        test.named_lists()
        assert test.fx.call("learn", "--allow-dsh")["status"] == "complete_with_gaps"
    elif late:
        test.enterContext(applications.Registry(examples=False, legacy_builds=True).activate())
        test.query_question(unavailable=True)
    elif direct:
        test.create_direct(TABLE + "".join(f"R{i},3,3\\n" for i in range(3,6100)), investigate=True)
    else:
        test.linked()
    owner = account(test.store, test.actor.name, "developer", [TEAM])
    classify = selection.classify
    def hold(s):
        if not direct and s.path == test.s.path:
            assert finish.wait(45)
        return classify(s)
    def verify_independent_work():
        q, = study_inbox.snapshot(test.s)["items"]
        assert q["delivered"] and not q["replies"]
    test.after = verify_independent_work
    with Server(test.store) as http, patch.object(selection, "classify", hold), ThreadPoolExecutor(1) as pool:
        threading.Thread(target=http.serve_forever, daemon=True).start()
        print(json.dumps(dict(port=http.server_port, owner=owner, id=test.key)))
        try:
            if linked:
                assert sys.stdin.readline().strip() == "start"
                job = pool.submit(collection.advance, test.s, allow_images=False)
            if linked or direct:
                assert sys.stdin.readline().strip() == "continue"
                test.release.set()
            if linked:
                assert sys.stdin.readline().strip() == "finish"
                finish.set()
                assert job.result()["status"] == "waiting"
            sys.stdin.readline()
            if late:
                assert not any(q["delivered"] for q in study_inbox.snapshot(test.s)["items"])
        finally:
            finish.set()
            test.release.set()
            http.shutdown()
finally:
    test.doCleanups()
`;

async function exercise(browser, mode) {
  const server = spawn(process.env.PYTHON || 'python3', ['-u', '-B', '-c', host, mode], {stdio:['pipe','pipe','inherit']});
  const exit = once(server,'exit');
  const lines = createInterface({input:server.stdout});
  const step = cmd => server.stdin.write(cmd + '\n');
  const direct = mode === 'direct';
  const page = await browser.newPage({viewport:{width:1440, height:990}});
  const errors = [];
  const capture = async name => {
    if (!process.env.PILOT_CAPTURE) return;
    await page.evaluate(() => window.scrollTo({top:0, behavior:'instant'}));
    await page.screenshot({
      path:join(process.env.PILOT_CAPTURE, name+'.png'), animations:'disabled', fullPage:true,
    });
  };
  page.setDefaultTimeout(16000);
  page.on('pageerror', err => errors.push(err.message));
  checkResponses(page,errors);
  let passed = false;
  try {
    const [line] = await Promise.race([once(lines,'line'), exit.then(() => {throw Error('pilot startup failed');})]);
    const {port,owner,id} = JSON.parse(line);
    const base = 'http://127.0.0.1:' + port;
    const status = async () => {
      const res = await page.request.get(base+'/api/studio/builder?op=detail&id='+id, {headers:{'X-Ko-Studio':'1'}});
      assert.equal(res.status(),200);
      return res.json();
    };
    const req = op => page.waitForResponse(r => r.request().method()==='POST' &&
        r.url().endsWith('/builder') && r.request().postDataJSON().op===op && r.ok());
    await page.goto(base+'/?agent='+id+'#work');
    await signIn(page,owner);
    if (mode === 'conflict') {
      const study = page.locator('#live-study');
      await study.locator('.ls-caption').filter({hasText:'未建立本体范围'}).waitFor();
      assert.match(await study.innerText(), /doc2@1 的登记用途待核/);
      assert.equal(await study.locator('.ls-ontology,[data-checkpoint-trial]').count(),0);
      assert.equal((await status()).learning.state,'needs_review');
      await capture('scope-review');
      assert.deepEqual(errors,[]);
      passed = true;
      return;
    }
    if (mode === 'inventory') {
      const study = page.locator('#live-study');
      const scope = study.locator('.ls-ontology');
      await scope.locator('summary').filter({hasText:'归还'}).click();
      await scope.locator('.ls-proof summary').click();
      const question = study.locator('[data-study-question]');
      await question.locator('textarea').fill('已核实，通知授权需另行确认。');
      await Promise.all([req('replyStudy'),question.locator('button').click()]);
      await question.getByText('已核实，通知授权需另行确认。').waitFor();
      assert.match(await scope.innerText(), /C.txt line:1/);
      assert.doesNotMatch(await scope.innerText(), /通知授权需另行确认/);
      assert.equal((await status()).learning.ontology.items.length,3);
      await capture('inventory-and-inbox');
      await page.setViewportSize({width:390,height:860});
      assert.ok(await page.evaluate(() => document.body.scrollWidth <= innerWidth));
      assert.deepEqual(errors,[]);
      passed = true;
      return;
    }
    if (mode === 'late') {
      await page.locator('.desk-tabs [data-arg=gaps]').click();
      const note = page.locator('details.ls-questions:visible').filter({hasText:'交接后更新的问题和共享纪要'}).first();
      await note.locator('summary').first().click();
      await note.getByText('这笔差额交给谁？').waitFor();
      await note.locator('summary').filter({hasText:'核对提问依据'}).click();
      assert.deepEqual(await note.locator('.ls-query tbody tr').first().locator('td').allTextContents(), ['R1','8','5']);
      assert.equal(await note.locator('textarea,button,[data-study-question]').count(),0);
      assert.equal((await status()).studyLater[0].delivered,false);
      await capture('late-proof');
      assert.deepEqual(errors,[]);
      passed = true;
      return;
    }
    const container = page.locator(direct ? '#progress' : '#live-study');
    const ack = req('receiveStudy');
    if (direct) {
      await page.locator('[data-act=askGrowth]:visible').first().click();
      const form = page.locator('form[data-form=continueGrowth]');
      const enable = form.locator('input[name=studyPilot]');
      assert.equal(await enable.isChecked(),false);
      await enable.check();
      await form.locator('[name=authorized]').check();
      await form.locator('[type=submit]').click();
    } else {
      await container.filter({hasText:'已登记'}).waitFor();
      step('start');
    }
    const row = container.locator('[data-study-question]');
    await row.filter({hasText:'在责任人裁定之前'}).waitFor();
    await ack;
    // The refresh that brings the question can still carry the checkpoint before its candidate.
    if (!direct) await container.locator('[data-checkpoint-trial]').waitFor();
    const snapshot = await status();
    const first = direct ? snapshot.studyPanel : snapshot.learning;
    assert.equal(first.inbox.items[0].delivered,true);
    assert.equal(first.inbox.open,1);
    if (direct) {
      await container.filter({hasText:'尚未读完整份资料'}).waitFor();
      assert.equal(first.findings[0].point.source,'in1@1/data!A2');
      await capture('direct-reading');
    } else {
      assert.equal(first.ready,3);
      await capture('confirmed-question');
      await row.locator('textarea').fill('保留输入直到下一次刷新');
      let injected = false;
      const disconnect = async route => {
        const request = route.request();
        if (!injected && request.method() === 'POST' && request.postDataJSON().op === 'syncStudy') {
          injected = true;
          return route.abort('internetdisconnected');
        }
        await route.continue();
      };
      await page.route('**/api/studio/builder', disconnect);
      await container.locator('[data-sync-error]').waitFor();
      assert.equal(await row.locator('textarea').inputValue(),'保留输入直到下一次刷新');
      step('continue');
      await container.locator('.ls-meter').filter({hasText:'材料就绪'}).filter({hasText:'5 / 5'}).waitFor();
      assert.equal(await row.locator('textarea').inputValue(),'保留输入直到下一次刷新');
      const next = (await status()).learning;
      assert.equal(next.inbox.open,1);
      assert.equal(next.inbox.items[0].replies.length,0);
      await capture('completed-without-reply');
    }
    await row.locator('input').check();
    await row.locator('textarea').fill('暂不清楚，<em>待查原件</em>');
    if (direct) {
      let injected = false;
      const loseReceipt = async route => {
        const request = route.request();
        if (!injected && request.method() === 'POST' && request.postDataJSON().op === 'replyStudy') {
          injected = true;
          assert.equal((await route.fetch()).status(), 200);
          return route.abort('connectionreset');
        }
        await route.continue();
      };
      await page.route('**/api/studio/builder', loseReceipt);
      await row.locator('button').click();
      await row.locator('button:enabled').waitFor();
      assert.equal(await row.locator('textarea').inputValue(),'暂不清楚，<em>待查原件</em>');
      assert.equal((await status()).studyPanel.inbox.items[0].replies.length,1);
    }
    await Promise.all([req('replyStudy'),row.locator('button').click()]);
    await row.filter({hasText:'暂不清楚，<em>待查原件</em>'}).waitFor();
    assert.equal(await row.locator('em').count(),0);
    await row.locator('textarea').fill('已核实，先复点。');
    await Promise.all([req('replyStudy'),row.locator('button').click()]);
    await row.filter({hasText:'已核实，先复点。'}).waitFor();
    await capture(mode+'-answered');
    const received = await status();
    assert.equal(received.rev,snapshot.rev);
    assert.equal((direct ? received.studyPanel : received.learning).inbox.items[0].state,'review');
    assert.equal((direct ? received.studyPanel : received.learning).inbox.items[0].replies.length,2);
    step(direct?'continue':'finish');
    if (direct) {
      await page.locator('body:not([aria-busy=true])').waitFor({timeout:25000});
      await page.locator('[data-act=openStudyInbox]:visible').first().click();
      await page.locator('dialog[open] [data-study-question]').filter({hasText:'已核实，先复点。'}).waitFor();
      const ask = page.locator('dialog[open] [data-study-question]').filter({hasText:'谁负责复点？'});
      await ask.locator('summary').click();
      assert.deepEqual(await ask.locator('.ls-query tbody tr').first().locator('td').allTextContents(), ['R1','8','5']);
      assert.match(await ask.innerText(), /请核对查询条件能否回答原问题/);
      await ask.locator('summary').click();
      const evidence = page.locator('dialog[open] .ls-questions').filter({hasText:'交叉核查'});
      await evidence.locator('summary').click();
      assert.match(await evidence.innerText(),/核对借还数量不符/);
      assert.deepEqual(await evidence.locator('.ls-query tbody tr').first().locator('td').allTextContents(), ['R1','8','5']);
      await evidence.locator('.ls-query').scrollIntoViewIfNeeded();
      await capture('direct-recheck');
      await page.keyboard.press('Escape');
    } else {
      await page.locator('#live-study').waitFor({state:'hidden'});
      const editable = await status();
      assert.equal(editable.studyReplies[0].replies.length,2);
    }
    const final = await status();
    assert.ok(final.growth.waiting.length);
    assert.ok(!JSON.stringify(final.growth).includes('已核实，先复点'));
    assert.deepEqual(errors,[]);
    passed = true;
  } catch (error) {
    console.error(mode, page.url(), (await page.locator('body').innerText()).slice(-1600), errors);
    await capture(mode+'-error');
    throw error;
  } finally {
    await page.close();
    server.stdin.end();
    const [code] = await exit;
    if (passed) assert.equal(code,0);
  }
}

(async () => {
  const browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  try {
    for (const mode of ['linked','direct','late','inventory','conflict']) await exercise(browser,mode);
    console.log('OK learning pilots, visible delivery, continued work and authenticated replies');
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode=1;});
