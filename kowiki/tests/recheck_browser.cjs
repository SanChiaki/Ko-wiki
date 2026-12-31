/* One page for the independent project, one page to sign it, then an edit and one rerun.
   Synthetic material and a scripted model. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');
const fs = require('node:fs');

// With --inputs: a question was raised on a table that has been replaced since. The page must name both files.
const inputs = process.argv.includes('--inputs');
const server = spawn(process.env.PYTHON || 'python3', ['-Bu', '-c', `
import json, sys, threading, traceback
from contextlib import redirect_stdout
from kowiki.studio import server
from kowiki.quality import visual
from kowiki.tests.studio_accounts import account
from PIL import Image
from kowiki.tests.test_recheck import Recheck, element, judgment, picture, scripted, three_pages, fixture
from kowiki.tests.test_stability import both
x=Recheck()
variants={"same":three_pages,"words":both(element("reason",text="请补充检测证明和客户许可"),three_pages),"result":both(judgment(value="不宜利旧"),three_pages)}
active=scripted(three_pages); active.start()
try:
    with redirect_stdout(sys.stderr):
        x.setUp()
        if ${inputs ? 'True' : 'False'}:
            x.questioned_trial()
            x.reword()
            x.withdraw("旧表.csv")
            x.table("新表.csv","新版乙站",6)
        else:
            x.signed_trial()
        sent=len(x.runner.prompts)
        dev=account(x.store,x.expert.name,"developer",[fixture.TEAM])
        seen=[]
        def draw(root):
            # The first attempt fails, as a busy desktop renderer would.
            seen.append(root)
            for n in range(1 if len(seen)==1 else 3): Image.new("RGB",(1280,720),"#d2edf5").save(root/f"page-{n+1}.png")
        visual._renderers=lambda: iter([("合成渲染",draw)])
        http=server.Server(x.store,render_local=True)
        threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port,dev,x.meta["id"],fixture.encoded(fixture.reference(parts=fixture.PARTS)),fixture.encoded(picture())]))
    for line in sys.stdin:
        command=json.loads(line)
        try:
            with redirect_stdout(sys.stderr):
                x.meta["rev"]=command["rev"]
                if command.get("model"):
                    active.stop()
                    active=scripted(variants[command["model"]]); active.start()
                if command.get("text"): x.reword(command["text"])
                if command.get("swap"):
                    table="站点,需求根数,现有根数,环境\\nH站,8,3,沿海\\n"
                    x.edit("upload",name="试做.csv",use="trial",case="T",data=fixture.encoded(table))
                    x.photo("后图.png","black")
                s=x.load()
                result={"rev":s["rev"],"proof":s.get("proof"),"witness":bool(s.get("witness")),"read":x.handed_over(sent),"images":(s.get("validation") or {}).get("allowImages"),"mode":(s.get("validation") or {}).get("delivery",{}).get("deliveryMode")}
        except Exception:
            traceback.print_exc()
            result={"failed":True}
        print(json.dumps(result))
    http.shutdown()
finally:
    active.stop()
    with redirect_stdout(sys.stderr): x.doCleanups()
`], { stdio: ['pipe', 'pipe', 'inherit'], cwd: require('node:path').resolve(__dirname, '../..') });

(async () => {
  const lines = createInterface({ input: server.stdout });
  const [port, developer, id, reference, picture] = JSON.parse((await once(lines, 'line'))[0]);
  const ask = async command => {
    server.stdin.write(JSON.stringify(command) + '\n');
    const reply = JSON.parse((await once(lines, 'line'))[0]);
    assert(!reply.failed, '合成数据准备失败，见上方日志');
    return reply;
  };
  const browser = await chromium.launch();
  const p = await (await browser.newContext({ viewport: { width: 1360, height: 900 }, deviceScaleFactor: 2 })).newPage();
  p.setDefaultTimeout(9000);
  const errors = [];
  checkResponses(p, errors);
  p.on('pageerror', error => errors.push(error.message));
  const shot = async name => {
    if (process.env.KO_SHOTS) await p.screenshot({ path: `${process.env.KO_SHOTS}/${name}.png` });
  };
  const open = async () => {
    await p.goto(`http://127.0.0.1:${port}/?agent=${id}#work`);
    await p.reload();
    await p.locator('#job-canvas').waitFor();
  };
  const dialog = p.locator('dialog[open]');
  const act = (name, root = p) => root.locator(`[data-act="${name}"]`).first();
  const send = name => p.locator(`form[data-form="${name}"] button.primary[type=submit]`).click();
  const rev = async () => Number((await p.locator('.ws-context small, .crumb-scope small').first().innerText()).match(/r(\d+)/)[1]);
  let state;
  try {
    await p.goto(`http://127.0.0.1:${port}/builder.html`);
    await signIn(p, developer);
    if (inputs) {
      await p.locator('[data-todo]', { hasText: '改动后还没有重跑' }).locator('[data-act=todoGo]').click();
      const rows = dialog.locator('[data-input] p');
      await rows.first().waitFor();
      const shown = (await rows.allInnerTexts()).map(v => v.replace(/\s+/g, ' ').trim());
      assert.deepEqual(shown, ['新表.csv 本次出稿 新增', '旧表.csv 仅用于原问题回放']);
      assert.match(await dialog.innerText(), /标为“仅用于原问题回放”的文件也会交给模型/);
      await shot('10-inputs');
      const revision = await rev();
      assert.deepEqual((await ask({ rev: revision })).read, [], '确认前没有交给模型');
      await dialog.locator('[name=checked]').check();
      await send('recheck');
      await p.locator('form[data-form=recheckSign]').waitFor();
      const { read } = await ask({ rev: await rev() });
      assert.deepEqual(read, [[['新表.csv'], ['新版乙站']], [['旧表.csv'], ['旧版甲站']]]);
      assert.deepEqual(errors, []);
      console.log('确认页：' + shown.join('；') + '\n模型读到：' + read.map(([f, v]) => f + '（' + v + '）').join('；'));
      console.log('OK 重跑前列出的文件与模型读到的一致');
      return;
    }
    // The first page lists only what waits for this person, and opens the place that settles it.
    const todo = async title => {
      await p.goto(`http://127.0.0.1:${port}/builder.html`);
      await p.locator('[data-todo]').first().waitFor();
      const row = p.locator('.todo-card > [data-todo]', { hasText: title });
      await row.locator('[data-act=todoGo]').click();
    };
    await p.locator('[data-todo]').first().waitFor();
    await shot('00-inbox');
    assert.equal(await p.locator('.agent-card').count(), 0);
    // The whole independent project goes in once. Nothing is filled in or ticked beforehand.
    await todo('请使用独立项目进行验收');
    await p.locator('#recheck[data-next=exam]').waitFor();
    const exam = p.locator('form[data-form=exam]');
    await exam.waitFor();
    assert.equal(await exam.locator('.ex-picks input:checked, [name=independent]:checked').count(), 0);
    assert.deepEqual(await exam.locator('.ex-row select:not([name$=-result])').evaluateAll(els => [...new Set(els.map(el => el.value))]), ['']);
    assert.deepEqual([await exam.locator('[name=deliveryMode]').inputValue(), await exam.locator('[name=render]').isChecked()],
      ['autonomous', true], '验收约定按这份草稿的设置带出');
    const set = (name, value) => exam.locator(`[name="${name}"]`).fill(value);
    const choose = (name, label) => exam.locator(`[name="${name}"]`).selectOption({ label });
    await set('case', 'V');
    await exam.locator('[name=inputs]').setInputFiles([{ name: '独立输入.csv', mimeType: 'text/csv',
      buffer: Buffer.from('站点,需求根数,现有根数,环境\nV站,9,5,沿海\n') },
      { name: '现场.png', mimeType: 'image/png', buffer: Buffer.from(picture, 'base64') }]);
    await exam.locator('[name=reference]').setInputFiles({ name: '独立预期.pptx', mimeType: 'application/octet-stream',
      buffer: Buffer.from(reference, 'base64') });
    await choose('part0', '第 1 页 · 工程量');
    await choose('op0', '待核');
    await choose('part1', '第 1 页（整页）');
    await choose('op1', '包含');
    await exam.locator('[name=independent]').check();
    await send('exam');
    await p.locator('#toast').filter({ hasText: '第 1 页 整页：请填写应有的结果' }).waitFor();
    await set('want1', '需求 9 根');
    await exam.locator('.ex-picks', { hasText: '站点' }).first().getByText('站点', { exact: true }).click();
    await choose('q0', '哪些电源线可以利旧');
    await exam.locator('.ex-decision .ex-picks').getByText('站点', { exact: true }).click();
    await set('c0-0:business.site.qty', '9');
    await choose('c0-0-want', '有条件');
    await set('c0-1:business.site.qty', '空值');
    await choose('c0-1-want', '待补证');
    await exam.locator('[name=allowImages]').check();
    await shot('00-exam');
    await send('exam');
    // The material is kept when the run itself fails, and the page says that only the run is left.
    await p.locator('#toast').filter({ hasText: '合成渲染 失败' }).waitFor();
    await todo('请使用独立项目进行验收');
    await p.locator('#recheck[data-next=start]').waitFor();
    await act('exam').click();
    await exam.waitFor();
    assert.equal(await exam.locator('[type=file], [name=case]:not([readonly])').count(), 0);
    await exam.locator('[name=independent]').check();
    await exam.locator('[name=allowImages]').check();
    await send('exam');
    const first = p.locator('form[data-form=votes]');
    await first.waitFor();
    assert.doesNotMatch(await dialog.innerText(), /和上次签认的验收稿对照/);
    await shot('00-first-sheet');
    assert.equal((await ask({ rev: await rev() })).mode, 'autonomous');
    assert.equal(await first.locator('[name=visualVote]').inputValue(), '', '视觉质量由人判读，不预先给分');
    await first.locator('[name=visualVote]').selectOption('100');
    // The score alone would pass with the last page unread. The signature waits until every page is checked.
    const boxes = first.locator('details.proof-page input[type=checkbox]');
    assert.equal(await boxes.count(), 3);
    await boxes.nth(0).check();
    await boxes.nth(1).check();
    await first.locator('[name=why]').fill('逐页核对了来源，仍缺检测证明和客户许可。');
    await first.locator('[name=checked]').check();
    await send('votes');
    await p.locator('#toast').filter({ hasText: '还有 1 页来源没有核对' }).waitFor();
    await dialog.waitFor({ state: 'hidden' });
    assert.equal((await ask({ rev: await rev() })).witness, false);
    await todo('独立验收等你逐页核对并签认');
    await first.waitFor();
    assert.equal(await dialog.locator('details.proof-page[open]').count(), 1, '只展开还没核对的一页');
    await shot('00-one-page-left');
    await dialog.locator('details.proof-page[open] input[type=checkbox]').check();
    await first.locator('[name=why]').fill('最后一页也已核对，接地仍待检测。');
    await first.locator('[name=checked]').check();
    await send('votes');
    await dialog.waitFor({ state: 'hidden' });
    state = await ask({ rev: await rev() });
    assert.deepEqual([state.witness, state.images], [true, true], '分两次签认后仍保留首次验收时的读图授权');
    assert.equal(await p.locator('#recheck').count(), 0, '没有改动时不提示重跑');
    state = await ask({ rev: state.rev, text: '核定可以利旧的数量' });
    const signed = state.proof;

    // One tick on the list, then everything runs up to the sheet a person must sign.
    await todo('改动后还没有重跑');
    await p.locator('#recheck[data-next=trial]').waitFor();
    const card = dialog.locator('[data-change]');
    await card.first().waitFor();
    assert.equal(await card.count(), 1);
    assert.match(await card.innerText(), /核实[\s\S]*核定利旧量[\s\S]*核定可以利旧的数量/);
    assert.equal(await dialog.locator('[name=checked]').isChecked(), false);
    const pictures = p.locator('form [name=images]');
    assert.equal(await pictures.inputValue(), 'yes', '带出首次验收时的选择');
    assert.match(await dialog.innerText(), /用上次签认的那份输入重新出稿/);
    assert.equal(await dialog.locator('[data-input], [name=trialImages]').count(), 0, '输入没换时不多问');
    await shot('01-changes');
    await dialog.locator('[name=checked]').check();
    await send('recheck');
    const sheet = p.locator('form[data-form=votes]');
    await sheet.waitFor();
    assert.match(await dialog.innerText(), /和上次签认的验收稿对照[\s\S]*与上次签认时相同/);
    const pages = sheet.locator('details.proof-page');
    assert(await pages.count() > 0);
    assert.equal(await sheet.locator('input[type=checkbox]:checked').count(), 0, '独立验收不能预先勾选');
    await shot('02-sheet');
    assert.equal(await sheet.locator('[name=visualVote]').inputValue(), '', '重跑后重新判读');
    await sheet.locator('[name=visualVote]').selectOption('100');
    await send('votes');
    await p.locator('#toast').filter({ hasText: '请填写签认说明' }).waitFor();
    for (const box of await pages.locator('input[type=checkbox]').all()) await box.check();
    await sheet.locator('[name=why]').fill('逐页核对了来源，仍缺检测证明和客户许可。');
    await sheet.locator('[name=checked]').check();
    await shot('03-signed-sheet');
    await send('votes');
    await dialog.waitFor({ state: 'hidden' });
    await p.locator('.status-trigger', { hasText: /发布检查|可送审/ }).waitFor();
    assert.equal(await p.locator('#recheck').count(), 0);
    state = await ask({ rev: await rev() });
    assert.deepEqual([state.witness, state.images], [true, true]);
    assert.equal(state.proof.kept.trial, signed.id, '一致的试做沿用原签认');
    assert.deepEqual([state.proof.by, state.proof.time, state.proof.why], [signed.by, signed.time, signed.why]);

    // Another wording of the same draft goes back to the person before the holdout is touched.
    state = await ask({ rev: state.rev, text: '核定现场能利旧的数量', model: 'result' });
    // A report from before the choice was recorded asks for it. Nothing runs until the person answers.
    const older = async route => {
      const response = await route.fetch(), data = await response.json();
      if (data.recheck?.sight) data.recheck.sight.allowed = null;
      await route.fulfill({ response, json: data });
    };
    await p.route('**/api/studio/builder?*', older);
    await open();
    await act('recheck').click();
    await dialog.locator('[name=checked]').check();
    await send('recheck');
    assert.match(await dialog.innerText(), /上次的验收报告没有记录是否允许识别图片，请重新选择/);
    assert.equal(await pictures.evaluate(el => el.validity.valueMissing), true);
    await shot('04-choose-pictures');
    await p.unroute('**/api/studio/builder?*', older);
    assert.equal((await ask({ rev: await rev() })).rev, state.rev);
    // The trial input was replaced as well. The files are named, and pictures need a new answer before the rerun.
    state = await ask({ rev: state.rev, swap: true });
    await open();
    assert.match(await p.locator('#recheck').innerText(), /1 处改动，试做输入也换过/);
    await act('recheck').click();
    const files = dialog.locator('[data-input]');
    assert.match(await files.innerText(), /试做\.csv 本次出稿 新增\s*后图\.png 本次出稿 新增\s*勘测\.csv 不再使用/);
    await dialog.locator('[name=checked]').check();
    await send('recheck');
    assert.equal(await dialog.locator('[name=trialImages]').evaluate(el => el.validity.valueMissing), true);
    await shot('04-swapped-input');
    assert.equal((await ask({ rev: state.rev })).rev, state.rev);
    await dialog.locator('[name=trialImages]').selectOption('no');
    await pictures.selectOption('no');
    await dialog.locator('[name=checked]').check();
    await send('recheck');
    const verdict = p.locator('form[data-form=recheckSign]');
    await verdict.waitFor();
    assert.equal(await pictures.inputValue(), 'no', '同一轮里改过的选择带到签认这一步');
    assert.match(await dialog.innerText(), /有变化[\s\S]*不宜利旧[\s\S]*试做输入与上次签认时不同/);
    await shot('04-changed-trial');
    await p.keyboard.press('Escape');
    await todo('重跑结果有变化，等你核对');
    await p.locator('#recheck[data-next=sign]').waitFor();
    await verdict.locator('[name=why]').fill('新的判断符合这次改动。');
    assert.equal(await pictures.inputValue(), 'yes', '关掉重开后回到上次验收时的选择');
    await pictures.selectOption('no');
    await ask({ rev: await rev(), model: 'result' });
    await send('recheckSign');
    await sheet.waitFor();
    assert.match(await dialog.innerText(), /有变化/);
    await shot('05-changed-sheet');
    state = await ask({ rev: await rev() });
    assert.deepEqual([state.witness, state.images], [false, false]);
    await p.goto(`http://127.0.0.1:${port}/builder.html`);
    const left = p.locator('.todo-card > [data-todo]');
    await left.first().waitFor();
    assert.deepEqual(await left.locator('b').allInnerTexts(), ['独立验收等你逐页核对并签认']);
    await p.locator('.center-tabs a', { hasText: 'Agent 中心' }).click();
    await p.locator('.agent-card').waitFor();
    assert.deepEqual(errors, [['/api/studio/builder', 400]], '只有故意失败的那次渲染报错');
    console.log('OK 改动后一键重跑与签认单');
  } catch (error) {
    await shot('fail');
    throw error;
  } finally {
    await browser.close();
    server.stdin.end();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
