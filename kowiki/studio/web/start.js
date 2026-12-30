// Load account controls before either workspace. A failed module import stays
// failed for the lifetime of this document, so always offer a real reload.
document.getElementById('startup-help').remove();
document.body.setAttribute('aria-busy', 'true');
let workspace;
let retired = false;

function styles() {
  const links = document.getElementById('workspace-styles').content;
  const ready = Array.from(links.querySelectorAll('link'), link => new Promise((resolve, reject) => {
    link.onload = resolve;
    link.onerror = () => reject(Error('工作区样式加载失败，请重新加载。'));
  }));
  document.head.append(links);
  return Promise.all(ready);
}

async function open() {
  const builder = document.body.dataset.entry === 'builder';
  const account = await import('./account.js');
  account.setupAccount(builder ? ' Agent 中心' : '工作台', () => {
    retired = true;
    workspace?.clearWorkspace();
  });
  account.destination(builder ? 'agent' : 'project');
  const unbind = account.bindEntry();
  try {
    const info = await account.accountInfo();
    if (!info || retired) return;
    const module = builder ? import('./builder.js') : import('./app.js');
    const [app] = await Promise.all([module.catch(() => {
      throw Error('工作区模块未能加载，请重新加载。');
    }), styles()]);
    // Another tab may have signed out during the download.
    if (retired) return;
    workspace = app;
    unbind();
    await app.start(info);
  } catch (error) {
    if (!retired) account.connectionError(error, false);
  }
}

open().catch(() => {
  // The account module itself could not load. This path has no UI dependencies.
  const reload = document.createElement('button');
  reload.dataset.act = 'retryStudio';
  reload.textContent = '重新加载';
  reload.addEventListener('click', () => location.reload());
  document.getElementById('root').replaceChildren('无法加载登录界面。', reload);
}).finally(() => {
  if (!workspace) document.body.removeAttribute('aria-busy');
});
