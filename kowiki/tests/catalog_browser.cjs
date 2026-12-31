/* Isolated Studio, synthetic users and synthetic model. No production data or network. */
const { chromium } = require('playwright');
const { signIn, checkResponses } = require('./browser_accounts.cjs');
const { spawn } = require('node:child_process');
const { once } = require('node:events');
const { createInterface } = require('node:readline');
const assert = require('node:assert/strict');

const versioned = process.argv.includes('--versioned');
const configured = versioned || process.argv.includes('--configured');
const pdf = configured || process.argv.includes('--pdf');
const server = spawn(process.env.PYTHON || 'python3', ['-Bu', '-c', `
import json, sys, threading
from contextlib import redirect_stdout
from kowiki.studio import server
from kowiki.tests import agent_fixture as fx, test_catalog_workspace as example
from kowiki.tests.studio_accounts import account
x=fx.Sandbox()
try:
    with redirect_stdout(sys.stderr):
        x.setUp()
        if sys.argv[1] == 'versioned':
            from kowiki.tests.test_manual_catalog import TABLE_RELEASE, add_pdf
            limited = TABLE_RELEASE.replace("BOX7", "EXCLUDING\\nBOX7")
            add_pdf(x, TABLE_RELEASE+'年度方案 36 件', limited+'月度方案 18 件', first=TABLE_RELEASE+'季度方案 12 件')
        elif sys.argv[1] == 'configured':
            from kowiki.tests.test_manual_catalog import QUARTER, YEAR, add_pdf
            add_pdf(x, YEAR, first=QUARTER)
        elif sys.argv[1] == 'pdf':
            from kowiki.tests.test_manual_catalog import OTHER, add_pdf
            add_pdf(x, OTHER)
        fx.trial_and_validate(x)
        fx.publish(x)
    fx.task=example.task
    dev=account(x.store, "建模人", "developer", [fx.history.TEAM])
    http=server.Server(x.store)
    threading.Thread(target=http.serve_forever,daemon=True).start()
    print(json.dumps([http.server_port,dev,x.user_account,fx.history.fixture.TABLE,example.MANUAL]))
    sys.stdin.readline()
    http.shutdown()
    http.server_close()
finally:
    x.doCleanups()
`, versioned?'versioned':configured?'configured':pdf?'pdf':'csv'], {stdio:['pipe','pipe','inherit']});

const errors = [];
let browser, p;
const field = k => p.locator('dialog[open] [name="' + k + '"]').first();
const click = a => p.locator('[data-act="' + a + '"]:visible').first().click();
const submit = k => p.locator('form[data-form="' + k + '"] button[type=submit]').click();
const file = (name, text) => ({name, mimeType:'text/csv', buffer:Buffer.from(text)});
const shot = async name => {
  if (process.env.KOWIKI_TEST_ARTIFACTS)
    await p.screenshot({path:process.env.KOWIKI_TEST_ARTIFACTS + '/' + name + '.png'});
};

(async () => {
  const [port, dev, user, data, source] = JSON.parse((await once(createInterface({input:server.stdout}), 'line'))[0]);
  const base = 'http://127.0.0.1:' + port;
  browser = await chromium.launch({executablePath:process.env.CHROMIUM_PATH || undefined});
  async function login(account) {
    p = await browser.newPage({viewport:{width:1440,height:940}});
    p.setDefaultTimeout(10000);
    p.on('pageerror', e => errors.push(e.stack));
    checkResponses(p, errors);
    await p.goto(base + '/builder.html#agents');
    await signIn(p, account);
  }
  await login(dev);
  const editor = p;
  await click('catalogs');
  if (pdf) {
    await click('manualStart');
    await p.locator('#manual-pdf img').waitFor();
    assert.match(await p.locator('.manual-item').innerText(), versioned ? /季度方案 12 件/ : /单笔租约的数量为 12 件/);
    if (versioned) await field('basis0').fill('季度单笔上限');
    assert.equal(await field('keep0').isChecked(),false);
    await field('property0').selectOption('business.loan.qty');
    await field('catalogId').fill('loan-items');
    await field('revision').fill('1.0.0');
    await field('keep0').check();
    await field('checks0').fill('租约=R1');
    await p.locator('#manual-zoom').click();
    assert.ok(await p.locator('#manual-pdf.zoomed img').count());
    await p.locator('#manual-next').click();
    await p.locator('#manual-pdf img[alt*="第 3 页"]').waitFor();
    assert.equal(await p.locator('#manual-page').inputValue(), '3');
    assert.match(await p.locator('.manual-item').innerText(), /36 件/);
    assert.equal(await field('keep1').isChecked(), false);
    assert.equal(await p.locator('#manual-next').isDisabled(), !versioned);
    await field('keep1').check();
    await field('basis1').fill('');
    await p.locator('#manual-prev').click();
    await field('authorized').check();
    await submit('manualExtract');
    await field('basis1').waitFor();
    assert.equal(await p.locator('#manual-page').inputValue(), '3');
    assert.equal(await field('keep1').isChecked(), true);
    await field('keep1').uncheck();
    await p.locator('#manual-prev').click();
    assert.equal(await field('checks0').inputValue(), '租约=R1');
    await p.locator('#manual-page').selectOption('2');
    await p.locator('#manual-pdf img').waitFor();
    await p.getByText('本页没有可提取的规格。').waitFor();
    await p.locator('#manual-jump').selectOption('0');
    await p.locator('#manual-pdf img').waitFor();
    assert.ok(await field('keep0').isChecked());
    assert.equal(await field('checks0').inputValue(), '租约=R1');
    await field('authorized').check();
    await field('required0').check();
    assert.equal(await field('authorized').isChecked(), false);
    assert.equal(await p.locator('#manual-count').innerText(), versioned ? '已选 1 / 3 条' : '已选 1 / 2 条');
    if (configured) {
      const platform = versioned ? '\n平台=BOX7 REF V101R009C09' : '';
      await field('checks0').fill('方案=季度方案' + platform);
      if (versioned) {
        assert.equal(await field('later0').isChecked(), false);
        await field('later0').check();
      }
      await p.locator('#manual-next').click();
      await field('property1').selectOption('business.loan.qty');
      await field('basis1').fill('单笔租约年度上限');
      await field('checks1').fill('方案=年度方案' + platform);
      if (versioned) await field('later1').check();
      await field('required1').check();
      await field('keep1').check();
      if (versioned) {
        await p.locator('#manual-next').click();
        await p.getByText(/版本范围含限制/).waitFor();
        assert.ok(await p.locator('#manual-next').isDisabled());
        assert.equal(await field('keep2').count(), 0);
        assert.equal(await field('later2').count(), 0);
        await p.locator('#manual-prev').click();
      }
      assert.equal(await p.locator('#manual-count').innerText(), versioned ? '已选 2 / 3 条' : '已选 2 / 2 条');
      await p.locator('#manual-prev').click();
    }
    await field('authorized').check();
    await shot('catalog-manual');
    await submit('manualExtract');
    await field('checked').waitFor();
    assert.match(await p.locator('.catalog-list').innerText(), /第 1 页/);
    if (configured) {
      assert.equal(await p.locator('.catalog-item').count(), 1);
      assert.equal(await p.locator('.catalog-options > section').count(), 2);
      assert.match(await p.locator('.catalog-options').innerText(), /逐行核对 方案=年度方案/);
      assert.match(await p.locator('.catalog-options').innerText(), /逐行核对 方案=季度方案/);
      if (versioned) assert.match(await p.locator('.catalog-options').innerText(), /平台 ≥ BOX7 REF V101R009C09/);
    } else assert.match(await p.locator('.catalog-list').innerText(), /逐行核对 租约=R1/);
    await click('manualBack');
    await p.locator('#manual-pdf img').waitFor();
    assert.ok(await field('keep0').isChecked());
    if (versioned) assert.ok(await field('later0').isChecked());
    await field('authorized').check();
    await submit('manualExtract');
  } else {
    await click('catalogImport');
    await field('file').setInputFiles(file('手册.csv', source));
    for (const [name,value] of Object.entries({catalogId:'loan-items',revision:'1.0.0',edition:'R3',
      identity:'标识',keys:'租约',column0:'定额',basis0:'单笔租约'})) await field(name).fill(value);
    await field('required0').check();
    await field('authorized').check();
    await submit('catalogExtract');
  }
  await field('checked').waitFor();
  assert.match(await p.locator('.catalog-list').innerText(), /12 件/);
  await shot('catalog-review');
  await field('checked').check();
  await submit('catalogConfirm');
  await p.locator('dialog[open]').waitFor({state:'hidden'});
  await login(user);
  await click('use');
  assert.equal(await p.locator('[data-act=catalogs]').count(), 0);
  await field('name').fill('合成目录使用');
  await field('scope').fill('R1');
  const input = versioned ? '型号,借出,归还,方案,平台\nR1,8,5,年度方案,BOX7 REF V101R010C00\n'
    : configured ? '租约,借出,归还,方案\nR1,8,5,年度方案\n' : data;
  await field('files').setInputFiles(file('归还.csv',input));
  if (await field('investigate').count()) await field('investigate').uncheck();
  assert.equal(await field('catalogDigest').inputValue(), '');
  const [pin] = await field('catalogDigest').selectOption({index:1});
  await shot('catalog-project');
  const state = p.waitForResponse(r=>r.ok() && new URL(r.url()).pathname.endsWith('/state'));
  await submit('use');
  await p.locator('.ar-summary').waitFor();
  const snapshot = await (await state).json();
  assert.equal(snapshot.selection.catalog.digest, pin);
  assert.equal(snapshot.facts.quota.value, configured ? 36 : 12);
  assert.equal(snapshot.facts.quota.catalog.edition, 'R3');
  if (configured) {
    assert.ok(snapshot.facts.quota.catalog.variant);
    const evidence = [{header:'方案',address:'D2',value:'年度方案'}];
    if (versioned) evidence.unshift({header:'平台',address:'E2',value:'BOX7 REF V101R010C00',
      minimum:'BOX7 REF V101R009C09',quote:'BOX7 REF V101R009C09 and later versions'});
    assert.deepEqual(snapshot.facts.quota.catalog.checks, evidence);
  } else if (pdf) assert.deepEqual(snapshot.facts.quota.catalog.checks, [{header:'租约', address:'A2', value:'R1'}]);
  await p.locator('.rail-link[href="#report"]').click();
  await p.locator('#ar-target').selectOption('p1/note');
  await click('elementProof');
  await p.waitForURL('**/?project=' + snapshot.id + '#trace');
  const shared = p.getByText(pdf ? /共享实例 · product-/ : /共享实例 · a/).first();
  await shared.waitFor();
  await shared.scrollIntoViewIfNeeded();
  await shot('catalog-lineage');
  await p.locator('.rail-link[href="#knowledge"]').click();
  await p.getByText(/共享实例目录 · loan-items/).first().waitFor();
  await p.getByText(configured ? /单笔租约年度上限.*R3.*第 3 页/ : pdf ? /单笔租约.*R3.*第 1 页/ : /单笔租约.*R3.*C2/).first().waitFor();
  assert.equal(await p.locator('.catalog-groups .catalog-spec').count(), 1);
  if (pdf) {
    const text = await p.locator('.catalog-group .catalog-checks').innerText();
    assert.match(text, configured ? /按本行自动匹配.*D2 方案=年度方案/s : /A2 租约=R1/);
    if (versioned) assert.match(text, /E2 平台=BOX7 REF V101R010C00.*同系列版本下限.*V101R009C09/s);
    if (configured) assert.doesNotMatch(await p.locator('.catalog-group').innerText(), /季度方案/);
    await shot('catalog-knowledge');
  }
  p = editor;
  await click('catalogs');
  await click('catalogInspect');
  await p.getByText(/恢复授权前无法查看、下载/).waitFor();
  await field('checked').check();
  await submit('catalogConfirm');
  await p.locator('dialog[open]').waitFor({state:'hidden'});
  await click('catalogs');
  await p.getByText('复核并授权', {exact:true}).waitFor();
  assert.deepEqual(errors, []);
  console.log(versioned ? '同系列版本下限审核、取值与撤权通过' : configured ? '同一属性多配置审核、自动选值与撤权通过' : pdf ? '已学习 PDF 原页复核、审批、项目引用与撤权通过' : '共享目录 · 提取、审核、授权、项目选版、取值、回查与撤权通过');
})().catch(async err => {
  console.error(err, errors);
  if (p) {
    console.error((await p.locator('body').innerText()).slice(-580));
    await shot('catalog-error');
  }
  process.exitCode = 1;
}).finally(async () => {
  if (browser) await browser.close();
  server.stdin.end();
});
