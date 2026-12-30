/* A finished draft moves to another edition, or takes one more project. Fictional files and scripted replies only. */
const assert = require('node:assert/strict');
const { spawn } = require('node:child_process');
const { createInterface } = require('node:readline');
const { chromium } = require('playwright');
const { checkResponses, signIn } = require('./browser_accounts.cjs');

const projects = process.argv.includes('--projects');
const setup = projects ? `
from kowiki.tests import test_added_cases as cases
fixture = cases.AddedCases()
fixture.setUp()
store, meta, team = fixture.store, fixture.f.meta, cases.decision.TEAM
files = {"input": cases.encoded(cases.TABLE.replace("R1", "K7").encode()), "output": cases.encoded(cases.delivery())}
def answers(condition):
    return {"C1": {"O1": {"value": 5, "status": "conditional", "condition": condition}, "O2": cases.decision.fact(3)}}
fixture.f.fake.values = answers("签收凭证齐全时")
def merge():
    fixture.f.meta["rev"] = fixture.f.state()["rev"]
    fixture.revise(answers("签收凭证不齐全时"))
` : `
from kowiki.tests import test_wiki_rebase as wiki
fixture = wiki.Journey()
fixture.setUp()
fixture.first()
fixture.x.build()
fixture.second(wiki.FIRST.replace("36", "24"), wiki.SPARE, wiki.RADIO.replace("第6条", "第7条"), "第8条 海上平台禁止利旧。", "第9条 完工照片留存一年。")
store, meta, team, files = fixture.x.store, fixture.x.meta, wiki.demo.TEAM, {}
def merge():
    fixture.x.meta = {**meta, "rev": fixture.x.load()["rev"]}
    fixture.reword("核实环境", "核实使用不超过 24 个月、环境")
`;
const server = spawn(process.env.PYTHON || 'python3', ['-u', '-c', `
import json, sys, threading
from kowiki.studio.server import Server
from kowiki.tests.studio_accounts import account
${setup}
try:
    user = account(store, '建模人', 'developer', [team])
    http = Server(store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print("READY " + json.dumps([http.server_port, user, meta["id"], files]))
    for line in sys.stdin:
        if line.strip() != "merge":
            break
        # Another developer merges a revision while the page is open.
        merge()
        print("MERGED", flush=True)
    http.shutdown()
    http.server_close()
finally:
    fixture.doCleanups()
`], {stdio:['pipe', 'pipe', 'inherit']});

let browser, page;
const errors = [];
const lines = createInterface({input:server.stdout});
const said = prefix => new Promise((resolve, reject) => {
  const read = line => {
    if (!line.startsWith(prefix)) return;
    lines.off('line', read);
    resolve(line.slice(prefix.length));
  };
  lines.on('line', read);
  server.once('exit', code => reject(Error('fixture exited with ' + code)));
});
const dialog = () => page.locator('dialog[open]');
const idle = () => page.locator('body:not([aria-busy=true])').waitFor();
const fits = async box => assert.equal(await box.evaluate(el => el.scrollWidth <= el.clientWidth + 2), true);
async function revised() {
  const merged = said('MERGED');
  server.stdin.write('merge\n');
  await merged;
  await page.reload();
}
async function submit(fill) {
  await fill?.(dialog().locator('form'));
  await dialog().locator('button.primary[type=submit]').click();
  await dialog().waitFor({state:'hidden'});
  await idle();
}

// Open the item from the first page. It must stop at the row or project that settles it.
async function todo(title, place) {
  const back = page.url();
  await page.goto(new URL('/builder.html', back).href);
  await page.locator('.todo-card').first().waitFor();
  await page.locator('[data-todo]').filter({hasText:title}).locator('[data-act=todoGo]').click();
  const target = page.locator(place + '.landed');
  await target.waitFor();
  assert.equal(await target.evaluate(el => el === document.activeElement), true);
}
async function settled(title) {
  await page.goto(new URL('/builder.html', page.url()).href);
  await page.locator('.todo-card').first().waitFor();
  assert.equal(await page.locator('[data-todo]').filter({hasText:title}).count(), 0);
}

async function editions() {
  const panel = page.locator('[data-du=wiki]');
  const row = text => panel.locator('.du-row').filter({hasText:text});
  await page.locator('[data-act=duEditions]').click();
  assert.match(await dialog().innerText(), /线缆知识库 · K2/);
  assert.equal(await dialog().locator('[data-act=duEdition]').count(), 1);
  await dialog().locator('[data-act=duEdition]').click();
  const manual = dialog().locator('label').filter({hasText:'手册.txt'}).locator('input');
  await manual.waitFor();
  assert.equal(await manual.isChecked(), true);
  assert.equal(await dialog().locator('label').filter({hasText:'附录.txt'}).locator('input').isChecked(), false);
  await submit(form => form.locator('[name=authorized]').check());
  await panel.getByText('撤回这次更换').click();
  await submit();
  await panel.waitFor({state:'detached'});
  assert.match(await page.locator('.ws-library').innerText(), /知识引用 · K1/);
  await page.locator('[data-act=duEditions]').click();
  await dialog().locator('[data-act=duEdition]').click();
  await submit(form => form.locator('[name=authorized]').check());

  await panel.getByText('K1 换到 K2 · 4 处待处理').waitFor();
  await todo('换用 K2 后还有 4 处变化待处理', '[data-du=wiki] .du-row[data-state=open]');
  assert.match(await row('24 个月').innerText(), /36 个月[^]*24 个月[^]*涉及/);
  assert.match(await row('完工后张贴标签').innerText(), /删除/);
  assert.equal(await row('海上平台').locator('.du-about').count(), 0);
  assert.match(await row('行首数字变了').innerText(), /条号改变[^]*第6条 射频线缆[^]*第7条 射频线缆/);
  await fits(panel);

  await row('海上平台').locator('summary').click();
  await row('海上平台').getByText('第9条 完工照片留存一年。').waitFor();

  await panel.getByText('查看', {exact:true}).click();
  assert.match(await dialog().innerText(), /第6条 射频线缆[^]*第7条 射频线缆/);
  await page.keyboard.press('Escape');

  // A judgment is never settled in a batch, so its row offers no tick.
  assert.equal(await row('24 个月').locator('[data-du-pick]').count(), 0);
  const loose = panel.locator('[data-du-pick]');
  const count = await loose.count();
  assert.ok(count > 1);
  for (let i = 0; i < count; i++) await loose.nth(i).check();
  await panel.getByText('一起处理选中的条目').click();
  assert.match(await dialog().innerText(), new RegExp('共 ' + count + ' 处'));
  await submit(async form => {
    await form.locator('[name=why]').fill('本 Agent 不处理');
    await form.locator('[name=confirmed]').check();
  });
  await panel.getByText(new RegExp('· ' + (4 - count) + ' 处待处理')).waitFor();
  await row('24 个月').getByText('处理', {exact:true}).click();
  assert.match(await dialog().innerText(), /先到图谱里提出修改并合入/);
  assert.equal(await dialog().locator('[name=outcome] option').count(), 1);
  await submit(async form => {
    await form.locator('[name=why]').fill('定义里没有写死年限');
    await form.locator('[name=confirmed]').check();
  });
  await panel.locator('.du-done > summary').click();
  await row('24 个月').getByText('改回待处理').click();
  await idle();
  await row('24 个月').getByText('处理', {exact:true}).waitFor();

  await revised();
  await row('24 个月').getByText('处理', {exact:true}).click();
  assert.equal(await dialog().locator('.du-changes').isVisible(), false);
  await dialog().locator('[name=outcome]').selectOption('revised');
  await submit(async form => {
    await form.locator('[name=change]').check();
    await form.locator('[name=confirmed]').check();
  });
  await panel.getByText('K1 换到 K2 · 已全部处理').waitFor();
  // A revision written against the new edition would lose its ground, so the switch now stays.
  assert.equal(await panel.getByText('撤回这次更换').count(), 0);
  await settled('换用 K2 后');
}

async function history(files) {
  const panel = page.locator('[data-du=cases]');
  const upload = (name, data) => ({name, mimeType:'application/octet-stream', buffer:Buffer.from(data, 'base64')});
  await panel.getByText('追加历史项目', {exact:true}).click();
  await submit(async form => {
    await form.locator('[name=case]').fill('B');
    await form.locator('[name=edition]').fill('v1');
    await form.locator('[name=inputs]').setInputFiles(upload('清单B.csv', files.input));
    await form.locator('[name=outputs]').setInputFiles(upload('盘点B.pptx', files.output));
    await form.locator('[name=authorized]').check();
  });
  const box = panel.locator('.du-case');
  await todo('追加案例“B”还没有对照完', '.du-case');
  await box.getByText('用现有定义对照').click();
  await submit(form => form.locator('[name=authorized]').check());
  await box.getByText('2 处待处理').waitFor();
  await todo('追加案例“B”还有 2 处差异待处理', '.du-case .du-row[data-state=open]');
  const diff = box.locator('.du-row[data-kind=difference]'), gap = box.locator('.du-row[data-kind=uncovered]');
  const cells = await diff.locator('.du-table tbody tr').allInnerTexts();
  assert.ok(cells.some(v => /4/.test(v) && /5/.test(v)), cells.join('\n'));
  assert.match(await gap.innerText(), /逾期超过三十天的另发催收函/);
  await fits(panel);
  await gap.locator('[data-act=readQuote]').click();
  assert.match(await dialog().last().innerText(), /逾期超过三十天的另发催收函/);
  await page.keyboard.press('Escape');
  await gap.getByText('处理', {exact:true}).click();
  await submit(async form => {
    await form.locator('[name=why]').fill('催收函由法务另行处理');
    await form.locator('[name=confirmed]').check();
  });
  await box.getByText('1 处待处理').waitFor();
  assert.match(await diff.innerText(), /签收凭证齐全时[^]*依据 核对租约，清单B\.csv · data · A、B、C/);
  await diff.getByText('处理', {exact:true}).click();
  await submit(async form => {
    await form.locator('[name=why]').fill('凭证齐全时可以接受');
    await form.locator('[name=confirmed]').check();
  });
  await box.getByText('已全部处理').waitFor();

  // Same numbers under the opposite condition. The earlier reason is shown, but it settles nothing.
  await revised();
  await box.getByText('按新定义重新对照').click();
  await submit(form => form.locator('[name=authorized]').check());
  await box.getByText('1 处待处理').waitFor();
  assert.match(await diff.innerText(), /签收凭证不齐全时[^]*上次处理：不用修改定义 · 凭证齐全时可以接受[^]*结果或依据已经变化/);
  assert.equal(await diff.getAttribute('data-state'), 'open');
  assert.equal(await gap.getAttribute('data-state'), 'keep');
  await fits(panel);
  if (process.env.SHOT) await panel.screenshot({path:process.env.SHOT});
  await box.locator('[data-act=duDrop]').click();
  await submit(form => form.locator('[name=why]').fill('资料版本登记有误'));
  await box.waitFor({state:'detached'});
  await settled('追加案例“B”');
}

async function main() {
  const [port, user, id, files] = JSON.parse(await said('READY '));
  browser = await chromium.launch({headless:true, executablePath:process.env.CHROMIUM_PATH || undefined});
  page = await browser.newPage({viewport:{width:1440, height:900}});
  page.setDefaultTimeout(9500);
  page.on('pageerror', err => errors.push(err.message));
  checkResponses(page, errors);
  await page.goto(`http://127.0.0.1:${port}/?agent=${id}#work/knowledge`);
  await signIn(page, user);
  await page.locator('[data-du=cases]').waitFor();
  await (projects ? history(files) : editions());
  assert.deepEqual(errors, []);
  console.log(projects ? 'OK added project compared, settled and withdrawn' : 'OK knowledge edition switched, undone and settled');
}
main().catch(async err => {
  console.error(err, errors);
  if (page) {
    console.error((await page.locator('body').innerText()).slice(0, 2600));
    if (process.env.SHOT) await page.screenshot({path:process.env.SHOT, fullPage:true});
  }
  process.exitCode = 1;
}).finally(async () => {
  await browser?.close();
  server.stdin.end('\n');
});
