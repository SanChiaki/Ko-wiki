// The browser handles the HttpOnly cookie. A name only guards against a different
// account being used by another tab between opening a draft and saving it.
let actorName = null;
let channel;
let clearPage;
const pending = new AbortController();

export function watchSession(onEnd) {
  sessionStorage.removeItem('koKey');
  localStorage.removeItem('koKey');
  clearPage = onEnd;
  if ('BroadcastChannel' in window) {
    channel = new BroadcastChannel('ko-studio-session');
    channel.onmessage = ({ data }) => {
      if (data === 'logout') retire('其他标签页已退出登录。');
      if (data === 'login') restart();
      if (data === 'check') checkSession();
    };
  }
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) restart();
  });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) checkSession();
  });
}

function checkSession() {
  // Another device may have revoked access. Do not discard local edits for a transient
  // network failure or a password change that kept this browser signed into the same account.
  if (actorName) request('/api/info').catch(() => {});
}

function retire(message) {
  actorName = null;
  pending.abort();
  clearPage(message);
}

function restart() {
  // Drop module-local editor state too. A stale form must never be submitted by a new account.
  retire();
  location.reload();
}

export function sessionChanged(action) {
  channel?.postMessage(action === 'password' ? 'check' : action);
  if (action === 'logout') retire('已退出登录。');
  if (action === 'login') restart();
}

const expired = () => Object.assign(Error('登录状态已变更，请重新登录。'), { expired: true });
export async function request(path, body, download = false) {
  const entry = path === '/api/studio/login' || path === '/api/studio/laboratory';
  const info = path === '/api/info';
  const signal = entry ? undefined : pending.signal;
  if (signal?.aborted) throw expired();
  const headers = { 'X-Ko-Studio': '1' };
  if (actorName && !entry) headers['X-Ko-Actor'] = encodeURIComponent(actorName);
  if (body) headers['Content-Type'] = 'application/json';
  let res;
  try {
    res = await fetch(path, {
      method: body ? 'POST' : 'GET',
      body: body ? JSON.stringify(body) : undefined,
      headers,
      cache: 'no-store',
      credentials: 'same-origin',
      mode: 'same-origin',
      signal,
    });
  } catch {
    if (signal?.aborted) throw expired();
    throw Error('暂时无法连接 Studio，请检查网络后重试。');
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    if (signal?.aborted) throw expired();
    if (res.status === 401 && actorName && !entry) {
      if (!info) channel?.postMessage('check');
      retire(data.error || '登录已过期，请重新登录。');
      throw expired();
    }
    throw Object.assign(Error(data.error || '请求失败，请重试。'), { status: res.status });
  }
  const result = download ? res : await res.json().catch(() => {
    if (signal?.aborted) throw expired();
    throw Error('无法读取 Studio 的响应，请稍后重试。');
  });
  if (signal?.aborted) throw expired();
  if (info) actorName = result.name;
  return result;
}
