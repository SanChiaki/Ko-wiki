// Optional end-to-end smoke test for the synthetic offline example.
// Run with a local Playwright installation, see docs/ontology-view.md.
const assert = require("node:assert/strict");
const {pathToFileURL} = require("node:url");
const {chromium} = require("playwright");

async function check(browser, path) {
  const page = await browser.newPage({viewport:{width:1366, height:768}, offline:true});
  const errors = [];
  page.setDefaultTimeout(4000);
  page.on("pageerror", error => errors.push(error.message));
  page.on("console", msg => {if (msg.type() === "error") errors.push(msg.text());});
  page.on("request", request => {if (request.url() !== path) errors.push(request.url());});
  const locate = selector => page.locator(selector);
  const click = selector => locate(selector).click();
  const read = selector => locate(selector).innerText();
  const close = () => page.keyboard.press("Escape");
  const view = tab => click('nav [data-ref="' + tab + '"]');
  const dimensions = async width => {
    const sizes = await page.evaluate(() => [document.documentElement.scrollWidth, window.innerWidth]);
    assert.deepEqual(sizes, [width, width]);
  };
  await page.goto(path);
  assert.match(await read("h1"), /电源线利旧/);
  assert.equal(await locate("#wires .wire-input").count(), 4);
  assert.equal(await locate("#wires .wire-output").count(), 1);
  assert.deepEqual(await locate(".metric strong").allTextContents(), ["4", "2"]);
  assert.equal(await locate(".parts .taken").count(), 4);
  assert.match(await read(".working"), /6 − 4 = 2 根/);
  await locate('.logic-step[data-ref="solution.cable-reuse-gap"]').hover();
  assert.equal(await locate(".input-card.traced").count(), 1);
  assert.match(await read(".input-card.traced"), /需求数量/);
  assert.match(await read(".metric.operand"), /计入利旧/);
  assert.match(await read(".metric.traced"), /预计新增/);
  await locate('[data-input="3"]').hover();
  assert.equal(await locate(".logic-step.traced").count(), 1);
  assert.match(await read(".logic-step.traced"), /许可核验/);
  await click('[data-input="2"]');
  assert.match(await read("#drawer"), /核实!D2/);
  assert.match(await read("#drawer"), /survey@2/);
  await click('#drawer [data-do="links"]');
  assert.match(await read("#drawer"), /作为判断输入/);
  await click('#drawer [data-do="pop"]');
  assert.equal(await read("#drawer-heading"), "核实可用量");
  await close();
  await click('.logic-step[data-ref="solution.cable-reuse-gap"]');
  const calculation = await read("#drawer");
  for (const line of ["需求数量 · 6 根", "计入利旧 · 4 根", "预计新增 · 2 根"]) {
    assert.ok(calculation.includes(line), line);
  }
  await close();
  await click('.logic-banner button');
  assert.match(await read("#drawer"), /许可不明时保留未知/);
  await click('#drawer [data-do="method"]');
  assert.match(await read("#drawer"), /判断思路/);
  await close();
  await click('.outputs [data-do="outputs"]');
  assert.match(await read("#drawer"), /工程量估算 → 站点改造方案/);
  await close();

  await click('[data-do="compare"]');
  assert.equal(await locate(".input-card.changed").count(), 1);
  assert.deepEqual(await locate(".metrics .old").allTextContents(), ["3", "3"]);
  await click('[data-do="diff"]');
  assert.match(await read("#drawer"), /3 → 4根/);
  await click('#drawer [data-do="record"]');
  assert.deepEqual(await locate(".metric strong").allTextContents(), ["3", "3"]);
  assert.equal(await read(".title-line .state"), "已替代");
  await click('[data-do="pick"]');
  await click('#picker [data-ref="approved-2"]');
  await click('[data-do="trialMode"]');
  assert.deepEqual(await locate(".metric strong").allTextContents(), ["3", "3"]);
  await click('[data-do="trial"][data-ref="1"]');
  assert.deepEqual(await locate(".metric strong").allTextContents(), ["0", "6"]);
  await click('[data-do="trial"][data-ref="2"]');
  assert.match(await read("#logic"), /暂停计算/);
  assert.match(await read("#result"), /待确认/);
  assert.equal(await locate(".metric strong").count(), 0);
  assert.doesNotMatch(await read(".outputs"), /工程量估算/);
  await click('[data-do="trialMode"]');
  assert.deepEqual(await locate(".metric strong").allTextContents(), ["4", "2"]);

  await view("graph");
  assert.equal(await locate("#map-wires g").count(), 3);
  await click('[data-ref="solution.CableResourceSummary"].neighbor-card');
  assert.match(await read(".focus-title"), /现网电源线/);
  await click('[data-do="nodeList"]');
  await locate("#find-choice").fill("利旧评估");
  assert.equal(await locate("#picker .jump:visible").count(), 1);
  await click("#picker .jump:visible");
  assert.match(await read(".focus-title"), /电源线利旧评估/);
  await click(".edge >> nth=0");
  assert.match(await read("#drawer"), /链接起点/);
  await close();
  await view("library");
  for (const [group, count] of [["objects",7],["links",5],["functions",2],["actions",2]]) {
    await click('.category[data-ref="' + group + '"]');
    assert.equal(await locate(".definition-row").count(), count);
    await click(".definition-row >> nth=0");
    assert.match(await read("#drawer"), /模块/);
    await close();
  }
  await click('.category[data-ref="objects"]');
  await locate("#query").fill("核实可用量");
  assert.equal(await locate(".definition-row").count(), 1);
  await locate("#query").fill("无法匹配的名称");
  assert.match(await read("#entries"), /没有符合条件/);
  await locate("#query").fill("");

  for (const width of [320, 375, 390, 600, 768, 940, 941, 1024, 1280, 1440, 1920]) {
    await page.setViewportSize({width, height:800});
    for (const tab of ["flow", "graph", "library"]) {
      await view(tab);
      await dimensions(width);
      if (tab === "flow") {
        assert.equal(await locate("#wires .wire-input").count(), width > 940 ? 4 : 0);
        await click('[data-do="compare"]');
        await dimensions(width);
        await click('[data-do="compare"]');
      }
    }
  }
  assert.deepEqual(errors, []);
  console.log("Offline decision flow, revisions, trials, graph and directory passed at 11 widths.");
}

(async () => {
  assert.ok(process.argv[2], "Expected the path of the generated example HTML.");
  const browser = await chromium.launch({headless:true});
  try {
    await check(browser, pathToFileURL(process.argv[2]).href);
  } finally {
    await browser.close();
  }
})().catch(error => {console.error(error); process.exitCode = 1;});
