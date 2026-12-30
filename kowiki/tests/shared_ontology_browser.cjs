/* Two developers and two synthetic Agents around one published ontology. The model is a fixed transcript. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

const server = spawn(process.env.PYTHON || 'python3', ['-Bu', '-c', `
import json, sys, threading, traceback
from contextlib import redirect_stdout
from kowiki.studio import server
from kowiki.tests import shared_ontology_fixture as demo
from kowiki.tests.studio_accounts import account
x=demo.Pair()
try:
    with redirect_stdout(sys.stderr):
        x.setUp()
    keeper=account(x.store, x.expert.name, "developer", [demo.TEAM])
    other=account(x.store, x.other.name, "developer", [demo.TEAM])
    http=server.Server(x.store)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    print(json.dumps([http.server_port,keeper,other,x.first["id"]]))
    for line in sys.stdin:
        command=json.loads(line)
        try:
            with redirect_stdout(sys.stderr):
                if key:=command.get("learn"):
                    with x.acting({"id":key}):
                        x.learn()
                if key:=command.get("heavier"):
                    # The team moves to tons while an older request still counts pieces.
                    book=x.get("ontologyList")["ontologies"][0]["book"]
                    x.post({**x.asking({"id":key}, "按个更清楚"),
                            "edits":[{"op":"set","id":"property:loan.qty","body":{"unit":"个"}}]}, x.other)
                    x.newer(book, edits=[{"op":"set","id":"property:loan.qty","body":{"unit":"吨"}}])
                if key:=command.get("overtake"):
                    # A colleague drops an object and moves the Agent while its developer still has the old page open.
                    current=x.get("ontologyList")["ontologies"][0]
                    content=x.get("ontologyOpen", team=demo.TEAM, book=current["book"])["content"]
                    borrower=next(k for k, o in content["objects"].items() if o["label"]=="借用人")
                    done=x.newer(current["book"], edits=[{"op":"delete","id":"object:"+borrower}])
                    with x.acting({"id":key}):
                        x.move(done, done["version"])
                if key:=command.get("revise"):
                    current=x.get("ontologyList")["ontologies"][0]
                    done=x.newer(current["book"], edits=[{"op":"set","id":"property:memo.+1","body":{"label":"归档号","type":"string"}}])
                    with x.acting({"id":key}):
                        x.move(done, done["version"])
                if key:=command.get("redefine"):
                    x.rewrite({"id":key}, "business.notice", title="仓库", identity="库房编号")
                if key:=command.get("release"):
                    x.release(x.first if key==x.first["id"] else {"id":key})
                s=x.draft({"id":command["show"]}) if command.get("show") else {}
                result={"ref":s.get("ontologyRef"), "seed":s.get("ontologySeed"), "items":sorted(s.get("items",{})),
                        "books":[(b["name"],b["version"],b["owner"]) for b in x.get("ontologyList")["ontologies"]]}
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
const host = async (command = {}) => {
  const pending = once(lines, 'line');
  server.stdin.write(JSON.stringify(command) + '\n');
  const r = JSON.parse((await pending)[0]);
  assert(!r.failed);
  return r;
};
let browser, p;
const dialog = () => p.locator('dialog[open]');
const click = (k, arg) => p.locator(`[data-act="${k}"]${arg === undefined ? '' : `[data-arg="${arg}"]`}:visible`).first().click();
const field = k => p.locator(`dialog[open] [name="${k}"]:visible`).first();
const done = () => p.locator('body:not([aria-busy="true"])').waitFor();
const post = op => p.waitForResponse(r => r.ok() && r.request().method() === 'POST' &&
  new URL(r.url()).pathname.endsWith('builder') && r.request().postDataJSON().op === op);
const submit = async (form, op) => {
  const saved = op && post(op);
  await p.locator(`form[data-form="${form}"] button[type=submit]`).click();
  const reply = op && await (await saved).json();
  await done();
  return reply;
};
const shot = async (name, fullPage = true) => {
  if (p && process.env.KOWIKI_TEST_ARTIFACTS)
    await p.screenshot({path:process.env.KOWIKI_TEST_ARTIFACTS + '/shared-ontology-' + name + '.png',fullPage,timeout:5000});
};
const fits = async () => assert.equal(await p.evaluate(() =>
  document.documentElement.scrollWidth <= innerWidth + 1 &&
  [...document.querySelectorAll('dialog[open]')].every(d => d.scrollWidth <= d.clientWidth + 2)), true);

// Open an item from the first page. It must stop where it is settled, and leave the list afterwards.
const listed = async (origin, title) => {
  await p.goto(origin + '/builder.html');
  await p.locator('#todo-list > :not(p)').first().waitFor();
  return p.locator('[data-todo]').filter({hasText:title});
};
const todo = async (origin, title, place) => {
  await (await listed(origin, title)).locator('[data-act=todoGo]').click();
  const target = p.locator(place + '.landed');
  await target.waitFor();
  assert.equal(await target.evaluate(el => el === document.activeElement), true);
};

(async () => {
  const [port, keeper, other, first] = JSON.parse((await once(lines, 'line'))[0]);
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  async function login(account, hash) {
    const context = await browser.newContext({viewport:{width:1440,height:940}, deviceScaleFactor:Number(process.env.KOWIKI_TEST_SCALE || 1)});
    p = await context.newPage();
    p.setDefaultTimeout(9500);
    p.on('pageerror', e => { console.error(e.message); errors.push(e.stack); });
    checkResponses(p, errors);
    await p.goto(base + '/builder.html' + hash);
    await signIn(p, account);
    return p;
  }

  // The maintainer takes chosen objects out of a learned Agent and publishes them on their own.
  const owner = await login(keeper, '#ontology');
  await p.getByText('还没有共用本体').waitFor();
  await click('ontologyNew');
  await field('name').fill('租借记录');
  await field('source').selectOption(first);
  const objects = p.locator('dialog [name=object]');
  await objects.first().waitFor();
  assert.equal(await objects.count(), 2);
  await fits();
  await shot('01-extract', false);
  await submit('ontologyNew', 'ontologyPreview');
  assert.match(await dialog().innerText(), /租借记录 1\.0[\s\S]*租约 关联 核对单|租借记录 1\.0[\s\S]*核对单 关联 租约/);
  await field('checked').check();
  const published = await submit('ontologyPublish', 'ontologyPublish');
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'1.0'}).waitFor();
  assert.deepEqual((await host()).books, [['租借记录','1.0',keeper.username]]);
  await p.locator('.on-object').filter({hasText:'租约'}).locator('tbody tr').first().waitFor();

  // A new Agent names the ontology at creation. Learning adds only what is its own.
  const developer = await login(other, '');
  await click('create');
  await field('name').fill('催还通知');
  await field('ontology').selectOption({label:'租借记录 1.0'});
  await shot('02-create', false);
  const made = await submit('create', 'create');
  await p.locator('textarea[name=deliver]:visible').fill('催还通知');
  assert.match(await p.locator('.growth').innerText(), /引用 租借记录 1\.0/);
  await submit('contract', 'contract');
  const learned = await host({learn:made.id, show:made.id});
  assert.deepEqual(learned.ref, learned.seed);
  assert(learned.items.includes('object-business.loan') && learned.items.includes('object-business.notice'));
  await p.goto(base + '/?agent=' + made.id + '#work/knowledge');
  const panel = p.locator('.on-bound');
  await panel.filter({hasText:'共用本体 · 租借记录 1.0'}).waitFor();
  await shot('03-agent');

  // What this Agent added can be offered to everyone. A shared definition can only be changed the same way.
  await click('ontologyAsk');
  await dialog().getByText('租约 · 联系方式').click();
  await field('why').fill('通知需要联系方式，其他 Agent 也会用到');
  await fits();
  await shot('04-suggest', false);
  await submit('ontologyAsk', 'suggestOntology');
  await click('ontologyAsk');
  await dialog().locator('.on-other a').click();
  await p.getByText('直接在下面修改，再提给维护人').waitFor();
  await p.locator('.on-object').filter({hasText:'租约'}).locator('[data-act=ontologyObject]').click();
  await p.locator('dialog .on-field').first().locator('[name=fieldUnit]').fill('个');
  await submit('ontologyObject');
  assert.match(await p.locator('.on-bar').innerText(), /1 处修改，还没有保存/);
  await click('ontologySuggest');
  await field('why').fill('口径按个计');
  // This form returns to the Agent, so its response body is gone with the page.
  await p.locator('form[data-form=ontologySuggest] button[type=submit]').click();
  await p.waitForURL('**/?agent=' + made.id + '#work/knowledge');
  await panel.waitFor();
  assert.deepEqual((await host()).books, [['租借记录','1.0',keeper.username]]);

  // The maintainer takes one, returns the other, and adds a new object of their own.
  p = owner;
  await p.goto(base + '/builder.html#ontology');
  await p.locator('.wiki-book').filter({hasText:'2 条建议待处理'}).filter({hasText:'1 个 Agent 引用'}).click();
  const requests = p.locator('.on-request[data-request=open]');
  await requests.nth(1).waitFor();
  assert.equal(await requests.count(), 2);
  await todo(base, '2 条修改建议等待处理', '.on-request[data-request=open]');
  await requests.nth(1).waitFor();
  p = developer;
  const others = await listed(base, '2 条修改建议等待处理');
  await p.locator('.todo-others > summary').click();
  assert.match(await others.innerText(), new RegExp('由 ' + keeper.username + ' 维护'));
  p = owner;
  const unit = requests.filter({hasText:'口径按个计'});
  await unit.locator('[data-act=ontologyReturn]').click();
  await field('why').fill('单位由台账统一，暂不改');
  await field('checked').check();
  await submit('ontologyReturn', 'ontologyReturn');
  await requests.first().waitFor();
  assert.equal(await requests.count(), 1);
  await requests.locator('[name=ontologyTake]').check();
  await p.locator('#on-definitions').getByText('加对象').click();
  await field('label').fill('借用人');
  await field('identity').fill('工号');
  await field('description').fill('借出时登记的责任人');
  await click('ontologyFieldAdd');
  await p.locator('dialog .on-field [name=fieldLabel]').fill('部门');
  await fits();
  await submit('ontologyObject');
  await p.locator('#on-definitions').getByText('加关系').click();
  await field('from').selectOption({label:'借用人'});
  await field('label').fill('借走');
  await field('to').selectOption({label:'租约'});
  await submit('ontologyRelation');
  // Dropping a new row leaves no trace, and an existing one can be restored.
  await p.locator('.on-object').filter({hasText:'核对单'}).locator('[data-act=ontologyRemove]').click();
  await p.locator('.on-object[data-gone=true]').locator('[data-act=ontologyUndo]').click();
  assert.match(await p.locator('.on-bar').innerText(), /3 处修改，纳入 1 条建议/);
  await shot('05-maintain');
  await click('ontologyPreview');
  await dialog().getByText('核对 · 租借记录 1.1').waitFor();
  const changes = await dialog().innerText();
  for (const text of ['1 个 Agent 引用旧版','变化 · 4 项','属性 · 租约 · 联系方式','对象 · 借用人','关系 · 借用人 借走 租约'])
    assert(changes.includes(text), text);
  await field('note').fill('补充借用人和联系方式');
  await field('checked').check();
  await fits();
  await shot('06-review', false);
  await submit('ontologyPublish', 'ontologyPublish');
  await p.locator('.wiki-layout a[aria-current=true]').filter({hasText:'1.1'}).waitFor();
  assert.equal(await p.locator('.on-bar').count(), 0);
  assert.equal(await requests.count(), 0);

  // The Agent stays on its version until its developer reviews the difference.
  assert.equal(await (await listed(base, '条修改建议等待处理')).count(), 0);
  await p.goto(base + '/builder.html#ontology/' + published.book);
  p = developer;
  await todo(base, '“租借记录”已有 1.1，请决定是否换用', '.on-bound');
  await panel.filter({hasText:'已有 1.1，当前仍用 1.0'}).waitFor();
  assert.equal((await host({show:made.id})).ref.version, '1.0');
  await click('ontologyChoose');
  await click('ontologyPlan');
  await dialog().getByText('核对变化 · 租借记录 1.1').waitFor();
  assert.match(await dialog().innerText(), /1\.0 到 1\.1 · 4 项变化[\s\S]*没有判断需要重新核对[\s\S]*是否催还 只是多了可用的定义/);
  await fits();
  await shot('07-move', false);
  await field('why').fill('采用维护人确认的联系方式');
  await field('checked').check();
  await submit('ontologyBind', 'bindOntology');
  await panel.filter({hasText:'共用本体 · 租借记录 1.1'}).waitFor();
  assert.equal(await (await listed(base, '“租借记录”已有')).count(), 0);
  assert((await host({show:made.id})).items.some(k => k.startsWith('object-business.object-')));

  // The original Agent adopts the same ontology later. A narrow screen keeps every step usable.
  await p.setViewportSize({width:390,height:844});
  await p.goto(base + '/?agent=' + first + '#work/knowledge');
  await panel.filter({hasText:'引用共用本体'}).waitFor();
  await click('ontologyChoose');
  await click('ontologyPlan', published.book + '|1.0');
  await dialog().getByText('与本 Agent 已有的定义相同，直接沿用').first().waitFor({state:'attached'});
  await fits();
  await shot('08-narrow', false);
  await p.keyboard.press('Escape');

  // A shared field in another unit is never taken over unasked. The difference is shown and chosen by name.
  await host({heavier:made.id});
  await click('ontologyChoose');
  await click('ontologyPlan', published.book + '|2.0');
  await dialog().getByText('先核对口径 · 租借记录 2.0').waitFor();
  assert.match(await dialog().innerText(), /不会自动改写[\s\S]*租约 · 数量[\s\S]*单位\s+件\s+共用为 吨/);
  assert.equal((await host({show:first})).ref, null);
  await fits();
  await shot('10-measure', false);
  await field('accept').check();
  await submit('ontologyAccept');
  await dialog().getByText('首次引用 · 租借记录 2.0').waitFor();
  const adopted = await dialog().innerText();
  assert.match(adopted, /会改成共用定义 · 1 项[\s\S]*单位\s+件\s+改为 吨[\s\S]*请重新核对[\s\S]*是否追查/);
  await fits();
  await dialog().locator('details summary').click();
  const handled = text => dialog().locator('details p').filter({hasText:text}).innerText();
  assert.match(await handled('租约 · 数量'), /采用共用定义/);
  assert.doesNotMatch(await handled('租约 · 数量'), /沿用/);
  assert.match(await handled('租约 · 期限'), /直接沿用/);
  await shot('11-adopt', false);
  await field('why').fill('团队统一按吨登记');
  await field('checked').check();
  await submit('ontologyBind', 'bindOntology');
  await panel.filter({hasText:'共用本体 · 租借记录 2.0'}).waitFor();

  // The maintainer sees at once that an older request no longer fits, and can only return it.
  p = owner;
  await p.reload();
  await requests.first().waitFor();
  assert.match(await requests.innerText(), /退回后按新版重提：租约 · 数量（已被另行修改）/);
  assert.equal(await requests.locator('[name=ontologyTake]').isDisabled(), true);
  await shot('12-stale', false);

  const conflict = async press => {
    const answer = p.waitForResponse(r => r.status() === 409);
    await press();
    await answer;
    await done();
    assert.deepEqual(errors.splice(0), [['/api/studio/builder', 409]]);
  };

  // An open page can be overtaken. What was typed stays, and only the typed words are sent.
  p = developer;
  await p.setViewportSize({width:1440,height:940});
  await p.goto(base + '/builder.html#ontology/' + published.book + '/1.1/' + made.id);
  const describe = async (object, prop, text) => {
    await p.locator('.on-object').filter({has:p.getByRole('heading', {name:object})}).locator('[data-act=ontologyObject]').click();
    const rows = p.locator('dialog .on-field');
    const names = await rows.locator('[name=fieldLabel]').evaluateAll(all => all.map(v => v.value));
    await rows.nth(names.indexOf(prop)).locator('[name=fieldDescription]').fill(text);
    await submit('ontologyObject');
  };
  await describe('租约', '数量', '按台账登记');
  await describe('借用人', '部门', '借出时所在的部门');
  await host({overtake:made.id});
  await click('ontologySuggest');
  assert.match(await dialog().innerText(), /基于 1\.1 · 2 项修改/);
  await field('why').fill('含义写清楚');
  await conflict(() => p.locator('form[data-form=ontologySuggest] button[type=submit]').click());
  const moved = p.locator('#on-moved');
  await moved.filter({hasText:'已换为 租借记录 3.0'}).waitFor();
  await done();
  assert.match(await moved.innerText(), /你填的内容还在，提交前请逐项核对[\s\S]*3\.0 已不存在，没有保留：借用人 · 部门/);
  assert.match(p.url(), /\/3\.0\/[^/]+$/);
  assert.match(await p.locator('.on-bar').innerText(), /1 处修改/);
  await shot('13-overtaken', false);
  await click('ontologySuggest');
  assert.equal(await field('why').inputValue(), '含义写清楚');
  const sending = await dialog().innerText();
  assert.match(sending, /基于 3\.0 · 1 项修改[\s\S]*租约 · 数量[\s\S]*含义\s+未填写\s+改为 按台账登记/);
  assert.doesNotMatch(sending, /单位/);
  await fits();
  await shot('14-resend', false);
  await p.locator('form[data-form=ontologySuggest] button[type=submit]').click();
  await p.waitForURL('**/?agent=' + made.id + '#work/knowledge');
  p = owner;
  await p.reload();
  const rewritten = requests.filter({hasText:'含义写清楚'});
  await rewritten.waitFor();
  assert.doesNotMatch(await rewritten.innerText(), /单位|退回后按新版重提/);
  await rewritten.locator('[name=ontologyTake]').check();

  // The same holds for the maintainer's own page and for the choice of an Agent's extensions.
  p = developer;
  await panel.waitFor();
  await click('ontologyAsk');
  await dialog().locator('label').filter({hasText:'标识 通知号'}).click();
  await field('why').fill('通知单各处通用');
  await host({revise:made.id});
  await conflict(() => p.locator('form[data-form=ontologyAsk] button[type=submit]').click());
  await panel.filter({hasText:'租借记录 3.1'}).waitFor();
  assert.equal(await field('why').inputValue(), '通知单各处通用');
  assert.equal(await dialog().locator('[name=item]:checked').count(), 1);
  // The shared version is the same now, but a colleague gives the ticked object another meaning.
  assert.equal(await p.locator('#on-changed').count(), 0);
  await dialog().locator('label').filter({hasText:'催还单 针对 租约'}).click();
  await host({redefine:made.id});
  await conflict(() => p.locator('form[data-form=ontologyAsk] button[type=submit]').click());
  const renewed = p.locator('#on-changed');
  await renewed.waitFor();
  assert.match(await renewed.innerText(), /勾选已取消：催还单[\s\S]*名称\s+催还单\s+改为 仓库[\s\S]*唯一标识\s+通知号\s+改为 库房编号/);
  assert.equal(await field('why').inputValue(), '通知单各处通用');
  assert.equal(await dialog().locator('[name=item]:checked').count(), 0);
  await fits();
  await shot('15-changed', false);
  await dialog().locator('label').filter({hasText:'标识 库房编号'}).click();
  await field('why').fill('仓库各处通用');
  const asked = await submit('ontologyAsk', 'suggestOntology');
  assert.deepEqual(asked.changes.map(c => c.title), ['仓库', '仓库 · 催还状态']);
  p = owner;
  await conflict(() => click('ontologyPreview'));
  await p.locator('#on-moved').filter({hasText:'本体已有新版'}).waitFor();
  assert.match(await p.locator('.on-bar').innerText(), /纳入 1 条建议/);
  assert.equal(await rewritten.locator('[name=ontologyTake]').isChecked(), true);
  await click('ontologyPreview');
  await dialog().getByText('核对 · 租借记录 4.0').waitFor();
  await p.keyboard.press('Escape');
  p = developer;
  await p.setViewportSize({width:390,height:844});
  await p.goto(base + '/builder.html#ontology/' + published.book);
  await p.locator('.on-object').first().waitFor();
  await fits();
  await shot('09-narrow');
  assert.equal(await p.locator('[data-act=ontologyObject]').count(), 0);
  assert.deepEqual(errors, []);
  console.log('OK shared ontology published, referenced by two Agents, extended by suggestion and moved after review');
})().catch(async error => {
  console.error(error);
  if (p) {
    await shot('error').catch(() => {});
    console.error(await p.locator('#toast').textContent({timeout:1000}).catch(() => ''));
  }
  process.exitCode = 1;
}).finally(async () => {
  server.stdin.end();
  if (browser) await browser.close();
});
