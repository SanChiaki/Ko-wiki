import { $, badge, btn, call, close, esc, ic, modal, roleNames, run, toast } from './ui.js';
import { sessionChanged, watchSession } from './session.js';

let info;
let labUsers = {};
let title;
const accountPath = '/api/studio/';
const dialog = 'auth-dialog';
const errors = '<p role="alert" class="auth-error" hidden></p>';

// Keep only a public destination through sign-in. Access always comes from the server's list.
export function destination(param) {
  const value = new URLSearchParams(location.search).get(param);
  const id = /^[a-z0-9][a-z0-9-]*$/.test(value || '') ? value : '';
  let search = id ? '?' + param + '=' + id : '';
  const hash = /^#[a-zA-Z0-9./_%-]+$/.test(location.hash) ? location.hash : '';
  const trial = new URLSearchParams(location.search).get('trial');
  if (id && param === 'agent' && /^#work\/review(\/|$)/.test(hash) && /^trial-[a-f0-9]{10}$/.test(trial || ''))
    search += '&trial=' + trial;
  if (location.search !== search || location.hash !== hash)
    history.replaceState(null, '', location.pathname + search + hash);
  return id;
}

function secret(name, label, auto = 'current-password') {
  return `<label><span>${label}</span><input type="password" name="${name}" required autocomplete="${auto}"></label>`;
}

function loginForm() {
  return `<form class="auth-form" method="post" data-form="login">
    <label><span>账号</span><input name="username" type="text" autocomplete="username" autocapitalize="none" spellcheck="false" required></label>
    ${secret('password', '密码')}${errors}
    <button type="submit" class="btn primary">登录${ic('arrow', 17)}</button>
  </form>`;
}

function picker() {
  const choices = Object.entries(labUsers).map(([name, role]) =>
    `<button type="button" class="auth-option" data-act="lab" data-arg="${esc(name)}">
      ${ic('user', 17)}<b>${esc(name)}</b><small>${esc(roleNames[role])}</small>${ic('right', 15)}
    </button>`
  );
  return `<div class="auth-options">${choices.join('')}</div>`;
}

function screen(heading, detail, content, message = '') {
  close();
  document.title = heading + ' · Ko-wiki Studio';
  $('#root').innerHTML = `<main class="auth-screen"><section aria-labelledby="auth-heading" class="auth-card">
    <div class="auth-brand"><img src="/mark.svg" alt="" width="28" height="28">Ko-wiki <span>Studio</span></div>
    <h1 id="auth-heading">${esc(heading)}</h1>
    <p>${esc(detail)}</p>
    ${message ? `<p role="status" class="auth-status">${esc(message)}</p>` : ''}
    ${content}
  </section></main>`;
  $('#root input[name=username]')?.focus();
}

function signIn(message) {
  if (Object.keys(labUsers).length)
    screen('选择演练身份', '本机演练仅供体验，请使用合成资料。', picker(), message);
  else screen('登录' + title, '使用管理员分配的账号和密码。', loginForm(), message);
}

export function setupAccount(entry, reset) {
  title = entry;
  watchSession((message) => {
    info = null;
    reset();
    close();
    const modal = $('#modal');
    if ($('#progress', modal)) document.body.append($('#progress'));
    modal.replaceChildren();
    $('#root').replaceChildren();
    $('#toast').className = 'notice';
    $('#toast').textContent = '';
    if (message) signIn(message);
  });
  // Dismissing a file picker inside the dialog also fires a bubbling cancel event.
  $('#modal').addEventListener('cancel', (e) => {
    if (e.target === e.currentTarget) close();
  });
}

export async function accountInfo() {
  try {
    info = await call('/api/info');
  } catch (err) {
    if (err.expired) return null;
    if (err.status !== 401) throw err;
    info = null;
  }
  if (!info || info.lab) labUsers = (await call(accountPath + 'laboratory')).users;
  if (!info) signIn();
  return info;
}

export function connectionError(err, accountAvailable = true) {
  if (err.expired) return;
  const actions = btn('retryStudio', '重新加载', 'refresh', 'primary') +
    (info && accountAvailable ? btn('account', '查看账号', 'user') : '');
  screen('无法打开' + title, err.message, `<div class="auth-buttons">${actions}</div>`);
}

function option(action, label, icon) {
  return `<button type="button" class="auth-option" data-act="${action}">
    ${ic(icon, 17)}<b>${label}</b>${ic('right', 15)}
  </button>`;
}

export function account() {
  let body;
  if (info.demoUser) {
    const roles = Object.entries(roleNames).map(([role, label]) =>
      btn('switch', label, role === info.role ? 'check' : 'user', role === info.role ? 'active' : '', role)
    );
    body = `<p>演示身份仅用于合成示例，请勿上传内部资料。</p>
      <div class="auth-buttons">${roles.join('')}</div>
      <details><summary>使用账号密码登录</summary>${loginForm()}</details>`;
  } else if (info.lab) {
    body = picker() + btn('logout', '退出演练', 'lock', 'auth-exit');
  } else {
    body = `<div class="auth-options">
      ${option('switchAccount', '切换账号', 'swap')}
      ${option('password', '修改密码', 'lock')}
      ${option('logout', '退出登录', 'back')}
    </div><p class="auth-note">切换账号或退出前，请先保存未完成的修改。</p>`;
  }
  modal('账号与身份', `<div class="auth-person">${ic('user')}<b>${esc(info.name)}</b>${badge(info.role)}</div>${body}`, dialog);
}

function password() {
  if (!info || info.demoUser || info.lab) return;
  modal('修改密码', `<p>正在修改 ${esc(info.name)} 的密码。新密码需为 15 至 256 个字符。</p>
    <form method="post" class="auth-form" data-form="password">
      <input type="hidden" name="username" autocomplete="username" value="${esc(info.name)}">
      ${secret('currentPassword', '当前密码')}
      ${secret('newPassword', '新密码', 'new-password')}
      ${secret('confirmPassword', '确认新密码', 'new-password')}
      ${errors}
      <button type="submit" class="btn primary">保存新密码</button>
    </form>`, dialog);
}

export const accountActions = {
  account,
  password,
  retryStudio: () => location.reload(),
  switchAccount: () => modal('切换账号', '<p>登录成功后，当前浏览器中的其他 Studio 标签页会同步切换。</p>' + loginForm(), dialog),
  logout: async () => {
    await call(accountPath + 'logout', {});
    localStorage.removeItem('koProject');
    sessionChanged('logout');
  },
  lab: async (name) => {
    if (!Object.hasOwn(labUsers, name)) return;
    await call(accountPath + 'laboratory', { name });
    if (info && info.name !== name) localStorage.removeItem('koProject');
    sessionChanged('login');
  },
};

async function submit(form, target, body) {
  const button = $('button[type=submit]', form);
  const message = $('.auth-error', form);
  message.hidden = true;
  button.disabled = true;
  let focus = form.elements.password || form.elements.currentPassword;
  try {
    if (target === 'password') {
      const length = Array.from(body.newPassword).length;
      if (!body.newPassword.trim() || length < 15 || length > 256) {
        focus = form.elements.newPassword;
        throw Error('新密码需为 15 至 256 个字符，不能全为空格。');
      }
      if (body.newPassword !== form.elements.confirmPassword.value) {
        focus = form.elements.confirmPassword;
        throw Error('两次输入的新密码不一致，请重新确认。');
      }
    } else if (!body.username) {
      focus = form.elements.username;
      throw Error('请输入账号。');
    }
    const result = await call(accountPath + target, body);
    if (target === 'login' && info && info.name !== result.name) localStorage.removeItem('koProject');
    form.reset();
    sessionChanged(target);
    if (target === 'password') {
      close();
      toast('密码已修改。');
    }
  } catch (err) {
    if (err.expired || !form.isConnected) return;
    message.textContent = err.message;
    message.hidden = false;
    focus.value = '';
    focus.focus();
  } finally {
    button.disabled = false;
  }
}

export const accountForms = {
  login: ({ username, password }, form) => submit(form, 'login', { username: username.trim(), password }),
  password: ({ currentPassword, newPassword }, form) => submit(form, 'password', { currentPassword, newPassword }),
};

// Only handle the signed-out screen here. The workspace owns all events once started.
export function bindEntry() {
  const entry = new AbortController();
  $('#root').addEventListener('submit', (event) => {
    const form = event.target;
    if (form.dataset.form !== 'login') return;
    event.preventDefault();
    event.stopPropagation();
    run(() => accountForms.login(Object.fromEntries(new FormData(form)), form));
  }, { signal: entry.signal });
  $('#root').addEventListener('click', (event) => {
    const button = event.target.closest('[data-act]');
    if (!button || !['lab', 'retryStudio'].includes(button.dataset.act)) return;
    event.preventDefault();
    event.stopPropagation();
    run(() => accountActions[button.dataset.act](button.dataset.arg));
  }, { signal: entry.signal });
  return () => entry.abort();
}
