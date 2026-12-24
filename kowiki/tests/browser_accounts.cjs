/* Synthetic accounts only. Exercise both Studio entry points through the visible form. */
const assert = require('node:assert/strict');

async function signIn(page, { username, password }) {
  const form = page.locator('form[data-form=login]:visible');
  const name = form.locator('[name=username]');
  const secret = form.locator('[name=password]');
  await name.fill(username);
  await secret.fill(password);
  assert.equal(await secret.getAttribute('type'), 'password');
  // Login replaces the entire document. Read identity only from the new document.
  const [ready] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/api/info') && r.ok()),
    page.waitForResponse((r) => r.url().endsWith('/api/studio/login')).then((r) => assert.equal(r.status(), 200)),
    form.locator('button[type=submit]').click(),
  ]);
  assert.equal((await ready.json()).name, username);
  await form.waitFor({ state: 'hidden' });
  const session = (await page.context().cookies()).find((c) => c.name === 'ko_studio');
  assert.ok(session?.httpOnly);
  assert.equal(await page.evaluate(() => sessionStorage.getItem('koKey')), null);
  assert.ok(!page.url().includes(password));
}

// Only the initial, anonymous session check may ask the visitor to log in.
function checkResponses(page, errors) {
  let anonymous = true;
  page.on('response', (response) => {
    const path = new URL(response.url()).pathname;
    if (anonymous && path === '/api/info' && response.status() === 401) {
      anonymous = false;
      return;
    }
    if (path === '/api/studio/login') anonymous = false;
    if (response.status() >= 400) errors.push([path, response.status()]);
  });
}
module.exports = { signIn, checkResponses };
