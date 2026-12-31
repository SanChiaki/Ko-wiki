/* A synthetic project takes back the PPT edited in Office. The edit itself is scripted OOXML. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const os = require('node:os');
const path = require('node:path');

const server = spawn(process.env.PYTHON || 'python3', ['-Bu', '-c', `
import json, sys, threading, traceback
from contextlib import redirect_stdout
from io import BytesIO
from pathlib import Path
from pptx import Presentation
from kowiki.studio import server
from kowiki.tests import wiki_fixture as demo
from kowiki.tests.studio_accounts import account
from kowiki.workspace import service
x=demo.Workshop()
def edit(source, texts, target):
    work=Presentation(BytesIO(Path(source).read_bytes()))
    for slide in work.slides:
        for shape in slide.shapes:
            if (text:=texts.get(shape.name.removeprefix("kw:"))) is None:
                continue
            first,*rest=shape.text_frame.paragraphs
            for p in rest:
                p._p.getparent().remove(p._p)
            for run in first.runs[1:]:
                run._r.getparent().remove(run._r)
            first.runs[0].text=text
    if "move" in texts:
        next(s for s in work.slides[0].shapes if s.name=="kw:"+texts["move"]).left+=600000
    work.save(target)
try:
    with redirect_stdout(sys.stderr):
        x.setUp(); x.wiki(); x.build(); x.release()
        pid=x.project(name="A站改造方案")
        actor=x.store.session_actor(x.user_session)
        def modify(kind, **body):
            return service.modify(x.store,pid,{"kind":kind,"rev":x.store.get(pid)["rev"],**body},actor)
        turn=modify("chat",model=True,text="按本次补证修改工作稿",authorizedFacts=True,
                    supplements=[{"name":"补证.txt","data":demo.encoded(demo.PROOF)}])["messages"][-1]["id"]
        modify("accept",turn=turn,replace=True)
        x.edit("fork",version="1.1.0")
        dev=account(x.store,x.expert.name,"developer",[demo.TEAM])
    http=server.Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port,x.user_account,pid,dev,x.meta["id"]]))
    for line in sys.stdin:
        command=json.loads(line)
        try:
            with redirect_stdout(sys.stderr):
                if "edit" in command:
                    edit(command["edit"],command["texts"],command["save"])
                if "retitle" in command:
                    modify("deck",op="edit",page="p1",item="head",props={"text":command["retitle"]})
                    modify("agentCheck")
                s=x.store.get(pid)
                result={"rev":s["rev"],"final":s.get("finalization"),"returned":bool(s.get("officeReturn")),
                        "draft":[s["pages"],s["records"]]}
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
const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'kowiki-office-'));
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
const within = k => p.locator('dialog[open] [data-act="' + k + '"]').first();
const field = k => p.locator('dialog[open] [name="' + k + '"]:visible').first();
const submit = k => p.locator('form[data-form="' + k + '"] button[type=submit]').click();
const review = () => p.locator('dialog[open] .office-review');
const changes = kind => p.locator(`dialog[open] .office-change[data-kind="${kind}"]`);
const shot = async (name, fullPage = false) => {
  if (p && process.env.KOWIKI_TEST_ARTIFACTS)
    await p.screenshot({path:process.env.KOWIKI_TEST_ARTIFACTS + '/office-' + name + '.png',fullPage,timeout:5000});
};
const saved = async (locator, name) => {
  const pending = p.waitForEvent('download');
  await locator.click();
  const target = path.join(folder, name);
  await (await pending).saveAs(target);
  return target;
};
const send = async file => {
  // Pass bytes so that a Chinese file name does not depend on the browser's locale.
  await field('file').setInputFiles({name:path.basename(file), buffer:fs.readFileSync(file),
    mimeType:'application/vnd.openxmlformats-officedocument.presentationml.presentation'});
  await submit('officeReturn');
  await review().waitFor();
};

(async () => {
  const [port, user, pid, dev, agent] = JSON.parse((await once(lines, 'line'))[0]);
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  const login = async (account, address) => {
    const context = await browser.newContext({viewport:{width:1440,height:940},
      deviceScaleFactor:Number(process.env.KOWIKI_TEST_SCALE || 1)});
    p = await context.newPage();
    p.setDefaultTimeout(14000);
    p.on('pageerror', e => { console.error(e.message); errors.push(e.stack); });
    checkResponses(p, errors);
    await p.goto(base + address);
    await signIn(p, account);
    return p;
  };
  const owner = await login(user, '/?project=' + pid + '#work');
  const scope = p.locator('.project-scope');
  await scope.waitFor();
  assert.match(await scope.innerText(), /工作稿 · 仅本项目/);

  // The draft goes out as an ordinary file and comes back with one contradicting figure.
  await click('officeReturn');
  const draft = await result();
  const original = await saved(within('officeSource'), '本稿.pptx');
  const wrong = path.join(folder, '客户改稿.pptx');
  await result({edit:original, save:wrong, texts:{'p1/note':'利旧 4 根，新增 3 根', move:'p1/reason'}});
  await field('file').evaluate(el => el.dispatchEvent(new Event('cancel', {bubbles:true})));
  assert.equal(await field('file').isVisible(), true);
  await shot('01-return');
  await send(wrong);
  const conflicts = p.locator('dialog[open] .office-conflicts');
  assert.match(await conflicts.innerText(), /新增/);
  assert.match(await changes('text').innerText(), /改数字/);
  assert.equal(await changes('text').locator('del').innerText(), '2');
  assert.equal(await changes('text').locator('ins').innerText(), '3');
  assert.equal(await changes('move').isVisible(), false);
  await p.locator('dialog[open] .office-layout summary').click();
  assert.equal(await changes('move').isVisible(), true);
  assert.equal(await field('checked').isChecked(), false);
  await shot('02-conflict');
  // Ticking the box is not enough while a figure disagrees.
  await field('checked').check();
  await submit('officeFinal');
  assert.equal(await field('reason0').evaluate(el => el.validity.valueMissing), true);
  assert.equal((await result()).final, null);
  await p.keyboard.press('Escape');
  assert.match(await scope.innerText(), /已传回 客户改稿\.pptx/);

  // Withdraw it, correct the file and return it again.
  await click('officeReview');
  await review().waitFor();
  await within('officeDrop').click();
  await p.locator('dialog[open]').waitFor({state:'hidden'});
  assert.equal((await result()).returned, false);
  await click('officeReturn');
  const right = path.join(folder, '客户改稿-更正.pptx');
  await result({edit:original, save:right, texts:{'p1/note':'利旧 4 根，新增 2 根，已与客户核对', move:'p1/reason'}});
  await send(right);
  assert.equal(await conflicts.count(), 0);
  await shot('03-review');
  await field('checked').check();
  await submit('officeFinal');
  await within('finalDownload').waitFor();
  await shot('04-final');
  const frozen = await saved(within('finalDownload'), '定稿.pptx');
  assert.deepEqual(fs.readFileSync(frozen), fs.readFileSync(right));
  await p.keyboard.press('Escape');
  assert.match(await scope.innerText(), /已定稿 · 客户改稿-更正\.pptx/);
  assert.equal(await p.locator('[data-act=officeReview]:visible').count(), 0);

  // The working draft is untouched. A reason is kept when the contradicting file is chosen on purpose.
  await click('officeReturn');
  await send(wrong);
  const why = '客户要求多备 1 根，明细按合同另行更新。';
  await field('reason0').fill(why);
  await field('checked').check();
  await submit('officeFinal');
  await within('finalDownload').waitFor();
  await p.keyboard.press('Escape');
  await click('finalReview');
  const receipt = p.locator('dialog[open] .proof-receipt');
  await receipt.waitFor();
  assert((await receipt.innerText()).includes(why));
  await shot('05-receipt');
  const after = await result();
  assert.deepEqual(after.draft, draft.draft);
  assert.equal(after.final.office.name, '客户改稿.pptx');
  await p.locator('dialog[open] summary').filter({hasText:'改用系统里的工作稿定稿'}).click();
  await field('checked').check();
  await submit('confirmProject');
  await p.locator('dialog[open] .proof-receipt').filter({hasNotText:'客户改稿'}).waitFor();
  assert.equal((await result()).final.office, undefined);
  assert.doesNotMatch(await scope.textContent(), /待核对/);

  // The owner offers the confirmed files. The developer opens them and declines with a reason.
  await within('caseOffer').click();
  const files = p.locator('dialog[open] .case-files li');
  assert.deepEqual(await files.locator('b').allInnerTexts(), ['勘测.csv', '补证.txt', 'A站改造方案-定稿.pptx']);
  assert.equal(await field('share').isChecked(), false);
  await shot('06-offer');
  await field('share').check();
  await submit('caseOffer');
  const status = p.locator('dialog[open] .case-offer');
  await status.filter({hasText:'等待开发者接收'}).waitFor();
  assert.equal(await within('caseOffer').count(), 0);
  const developer = await login(dev, '/builder.html#' + agent);
  await click('runtime');
  const offered = p.locator('dialog[open] [data-case]');
  await offered.waitFor();
  assert.match(await offered.innerText(), /A站改造方案[^]*Agent 写成/);
  const shared = await saved(offered.locator('[data-act=file]').last(), '案例定稿.pptx');
  assert.equal(fs.readFileSync(shared).subarray(0, 2).toString(), 'PK');
  await shot('07-inbox');
  await within('caseDecline').click();
  await field('why').fill('已有同类案例，暂不需要。');
  await submit('caseDecline');
  await p.locator('dialog[open]').waitFor({state:'hidden'});
  p = owner;
  await p.reload();
  await scope.waitFor();
  await click('finalReview');
  await status.filter({hasText:'未接收。理由：已有同类案例'}).waitFor();

  // Offered again, then the draft is edited. The earlier consent stays visible and can be taken back at once.
  await within('caseOffer').click();
  await field('share').check();
  await submit('caseOffer');
  await status.filter({hasText:'等待开发者接收'}).waitFor();
  p = developer;
  await p.reload();
  await click('runtime');
  await offered.waitFor();
  p = owner;
  await result({retitle:'电源线改造方案 修订'});
  await p.reload();
  await scope.waitFor();
  assert.match(await scope.innerText(), /当前为工作稿，保留定稿/);
  await click('finalReview');
  await status.filter({hasText:'同意提供之前的定稿 A站改造方案-定稿.pptx'}).waitFor();
  assert.equal(await within('caseOffer').count(), 0);
  await shot('08-stale-offer');
  await within('caseWithdraw').click();
  await status.filter({hasText:'已撤回'}).waitFor();
  assert.equal(await within('caseWithdraw').count(), 0);
  // The inbox the developer left open no longer hands the file over. After a refresh it is gone.
  p = developer;
  const old = errors.length;
  await within('caseTake').click();
  await submit('caseTake');
  await p.locator('#toast').filter({hasText:'已有处理结果'}).waitFor();
  errors.splice(old);
  await p.reload();
  await p.locator('[data-act=runtime]:visible').first().waitFor();
  await click('runtime');
  await p.locator('dialog[open]').waitFor();
  assert.equal(await offered.count(), 0);

  // The revised draft is confirmed from Office with a reason, offered and received under another name.
  p = owner;
  await p.keyboard.press('Escape');
  await click('officeReturn');
  const revised = await saved(within('officeSource'), '修订稿.pptx');
  const spare = path.join(folder, '客户终稿.pptx');
  await result({edit:revised, save:spare, texts:{'p1/note':'利旧 4 根，新增 3 根'}});
  await send(spare);
  await field('reason0').fill(why);
  await field('checked').check();
  await submit('officeFinal');
  await within('finalDownload').waitFor();
  await p.keyboard.press('Escape');
  await click('finalReview');
  await within('caseOffer').click();
  await field('share').check();
  await submit('caseOffer');
  await status.filter({hasText:'等待开发者接收'}).waitFor();
  p = developer;
  await p.reload();
  await click('runtime');
  await offered.waitFor();
  await within('caseTake').click();
  assert.equal(await field('case').inputValue(), 'A站改造方案');
  await field('case').fill('历史案例甲');
  await shot('08-receive');
  await submit('caseTake');
  const added = p.locator('[data-du=cases] [data-case]');
  await added.waitFor();
  await p.reload();
  await added.waitFor();
  assert.match(await added.innerText(), /历史案例甲[^]*A站改造方案[^]*同意提供[^]*不能当作独立证据[^]*Office 里改过 1 个[^]*补证\.txt/);
  assert((await added.innerText()).includes(why));
  await shot('09-added');
  p = owner;
  await p.reload();
  await scope.waitFor();
  await click('finalReview');
  await status.filter({hasText:'接收为案例'}).waitFor();
  assert.equal(await within('caseWithdraw').count(), 0);
  assert.deepEqual(errors, []);
  console.log('OK returned PPT listed, contradictions settled, exact file finalized, case received');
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
  fs.rmSync(folder, {recursive:true, force:true});
});
