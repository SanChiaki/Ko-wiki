/* Exercise the real builder page with synthetic capabilities and no live Studio or provider. */
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

async function main() {
  const browser = await chromium.launch({ headless: true, executablePath: process.env.CHROMIUM_PATH });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 900 } });
    const errors = [];
    page.on('pageerror', (error) => errors.push(error.message));
    page.setDefaultTimeout(5000);
    let current;
    await page.route('**/*', (route) => {
      const url = new URL(route.request().url());
      if (url.origin !== 'http://studio.test') return route.abort();
      if (url.pathname === '/api/info')
        return route.fulfill({ json: { name: current.actor, role: current.role, builder: current.teams.length > 0 } });
      if (url.pathname === '/api/studio/laboratory') return route.fulfill({ json: { users: {} } });
      if (url.pathname === '/api/studio/builder' && url.searchParams.get('op') === 'list')
        return route.fulfill({ json: current });
      if (url.pathname === '/api/studio/builder' && url.searchParams.get('op') === 'ontologyList')
        return route.fulfill({ json: { ontologies: [] } });
      if (/^\/[a-z-]+\.(html|css|svg|js)$/.test(url.pathname))
        return route.fulfill({ path: path.join(__dirname, '../studio/web', url.pathname) });
      errors.push(url.pathname);
      return route.abort();
    });
    const create = page.locator('[data-act="create"]');
    async function home(options) {
      current = {
        actor: '甲',
        role: 'developer',
        roles: { developer: '开发者', user: '用户' },
        teams: ['team-a'],
        agents: [],
        releases: [],
        ...options,
      };
      await page.goto('http://studio.test/builder.html#agents');
      await page.reload();
      await page.locator('main.center').waitFor();
      return page.locator('main.center').innerText();
    }
    assert.match(await home({ role: 'user' }), /选择已发布的版本/);
    assert.equal(await create.count(), 0);
    assert.match(await home({ teams: [], offerings: [{}] }), /没有团队权限/);
    assert.equal(await create.count(), 0);
    const draft = {
      id: 'agent-1',
      name: '已有草稿',
      team: 'team-a',
      actor: '乙',
      status: 'draft',
      rev: 3,
      version: '1.0.0',
      time: '2026-01-01T00:00:00Z',
    };
    const info = await home({ offerings: [], growthTeams: [], agents: [draft] });
    assert.match(info, /暂无可用的构建方式/);
    assert.match(info, /已有草稿/);
    assert.equal(await create.count(), 0);
    await home({ teams: ['team-a', 'team-b'], offerings: [], growthTeams: ['team-b'] });
    await create.first().click();
    await page.locator('select[name=team]').waitFor();
    assert.deepEqual(await page.locator('select[name=team] option').allTextContents(), ['team-b']);
    assert.equal(await page.locator('select[name=mode]').inputValue(), 'grow');
    await home({ offerings: [{ id: 'example' }], growthTeams: [] });
    await create.first().click();
    assert.equal(await page.locator('select[name=team]').inputValue(), 'team-a');
    assert.match(await page.locator('dialog').innerText(), /已接入的交付组件/);
    await home({ teams: ['team-a', 'team-b'], offerings: [{ id: 'example' }], growthTeams: ['team-b'] });
    await create.first().click();
    const team = page.locator('select[name=team]');
    assert.equal(await team.inputValue(), 'team-b');
    await team.selectOption('team-a');
    assert.equal(await page.locator('select[name=mode]').inputValue(), 'component');
    assert.equal(await page.locator('option[value=grow]').getAttribute('disabled'), '');
    await team.selectOption('team-b');
    assert.equal(await page.locator('option[value=grow]').getAttribute('disabled'), null);
    assert.deepEqual(errors, []);
    console.log('PASS · user, project-only, disabled, team-scoped growth and component creation');
  } finally {
    await browser.close();
  }
}
main().catch((err) => {
  console.error(err);
  process.exitCode = 1;
});
