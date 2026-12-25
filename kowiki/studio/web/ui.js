import { request } from './session.js';

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
export const esc = (x) =>
  String(x ?? '')
    .replaceAll('&', '&amp;')
    .replaceAll('<', '&lt;')
    .replaceAll('>', '&gt;')
    .replaceAll('"', '&quot;')
    .replaceAll("'", '&#39;');
export const display = (x) => (x == null ? '待核' : typeof x === 'object' ? JSON.stringify(x) : String(x));
export const cut = (x, n = 54) => (String(x || '').length > n ? String(x).slice(0, n) + '…' : x || '');
export const fmt = (x) => (x == null ? '未测' : Number(x.toFixed(2)).toString());
export const date = (x) =>
  new Date(x).toLocaleString('zh-CN', {
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  });
export const roleNames = { developer: '开发者', user: '用户' };
export const words = {
  input: '业务输入',
  reference: '参考资料',
  history: '历史交付',
  rubric: '专家要素表',
  gold: '参照 PPT',
  submission: '待评 PPT',
  probes: '能力用例',
  linked: '原文可查',
  edited: '有改写',
  template: '模板内容',
  pending: '待核',
  unbound: '缺少依据',
  observed: '观察',
  open: '未决',
  hypothesis: '假设',
  fact: '事实',
  mapping: '统计',
  proposal: '建议',
  record: '已确认',
  decision: '决策',
  calc: '计算',
  method: '规则说明',
  interview: '访谈',
  note: '判断说明',
  object: '对象',
  action: '动作',
  function: '规则',
  question: '交付问题',
  link: '关系',
  draft: '访谈中',
  rehearsed: '演练完成',
  returned: '已退回',
  submitted: '待评审',
  approved: '已审核 · 待采用',
  active: '已采用',
  pass: '通过',
  blocked: '关键项阻断',
  incomplete: '覆盖不完整',
  failed: '未达标',
  ...roleNames,
};
const shapes = {
  guide: 'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M9 9a3 3 0 1 1 4 2.84c-.7.24-1 .72-1 1.66M12 17v.1',
  project: 'M3 7h18v12H3z M3 7V4h7l2 3M8 12h8',
  home: 'M2 10 12 2l10 8M5 9v12h14V9M10 21v-8h4v8',
  edit: 'M15 5 19 9M4 20l4-1 13-13-4-4L4 15Z M13 20h8',
  graph: 'M12 2a3 3 0 1 1-.1 0m-7 13a3 3 0 1 1-.1 0m14 0a3 3 0 1 1-.1 0M6 15l5-7m2 0 5 7M8 18h8',
  flow: 'M4 3h6v6H4zM14 15h6v6h-6zM7 9v7q0 2 2 2h5M10 6h6q2 0 2 2v3m-3-2 3 3 3-3',
  score: 'M3 20h18M5 16v-5m6.5 5V6M18 16v-3M15 6l2 2 4-5',
  book: 'M12 6Q8 3 2 4v15q6-1 10 2 4-3 10-2V4q-6-1-10 2v15',
  chat: 'M3 4h18v13H9l-6 4ZM7 9h10M7 13h5',
  interview: 'M5 15H3V4h15v2M8 9h13v10h-3v3l-4-3H8ZM11 13h7m-7 3h4',
  play: 'M4 4h16v12H4zM8 21l4-5 4 5M10 7l5 3-5 3Z',
  download: 'M12 3v12m5-5-5 5-5-5M4 15v4q0 2 2 2h12q2 0 2-2v-4',
  up: 'M5 15l7-7 7 7',
  down: 'M5 9l7 7 7-7',
  left: 'm15 5-7 7 7 7',
  right: 'm9 5 7 7-7 7',
  back: 'M20 12H4m6-6-6 6 6 6',
  arrow: 'M4 12h16m-6-6 6 6-6 6',
  send: 'M12 20V4M5 11l7-7 7 7',
  add: 'M12 4v16M4 12h16',
  minus: 'M4 12h16',
  close: 'M5 5 19 19M19 5 5 19',
  check: 'M4 12l5 5L20 6',
  link: 'M10 14a5 5 0 0 0 7.5 0l3-3a5 5 0 0 0-7-7L12 5.5M14 10a5 5 0 0 0-7.5 0l-3 3a5 5 0 0 0 7 7l1.5-1.5',
  spark: 'M11 3Q11 12 2 12 11 12 11 21 11 12 20 12 11 12 11 3ZM19 2v5m-2.5-2.5h5m-3 12v5m-2.5-2.5h5',
  time: 'M3 10a9 9 0 1 1 1 7M3 10V4m0 6h5m4-3v5l3 2',
  layout: 'M3 4h18v16H3zM9 4v16M9 10h12',
  overview: 'M3 3h7v10H3zM14 3h7v6h-7zM3 17h7v4H3zM14 13h7v8h-7z',
  ppt: 'M3 4h18v13H3zM7 21h10m-5-4v4M7 9h10M7 12h5',
  form: 'M4 3h16v18H4zM8 8h2m3 0h3m-8 4h2m3 0h3m-8 4h2m3 0h3',
  site: 'M8 22l4-16 4 16M4 22h16m-11-6h6M12 6V2M8 4Q5 7 8 10m8-6q3 3 0 6M5 2Q0 7 5 12M19 2q5 5 0 10',
  wire: 'M2 3h7v5H2zM15 16h7v5h-7zM9 5.5h7q2 0 2 2V16M6 13v5h5m-3-3 3 3-3 3',
  box: 'M3 4h18v16H3z',
  oval: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
  text: 'M5 8V4h14v4M12 4v16m-4 0h8',
  file: 'M5 3h9l5 5v13H5ZM14 3v6h5M9 13h6m-6 4h4',
  upload: 'M12 16V3M6 9l6-6 6 6M4 16v5h16v-5',
  zoom: 'M7 3H3v4m14-4h4v4M3 17v4h4m10 0h4v-4',
  search: 'M18 10a7.5 7.5 0 1 1-15 0 7.5 7.5 0 1 1 15 0zm-2 6 5 5',
  copy: 'M8 8h13v13H8zM16 5V3H3v13h2',
  trash: 'M3 6h18m-15 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7',
  filter: 'M3 6h6m4 0h8M3 18h11m4 0h3M3 12h2m4 0h12M9 4v4m-4 2v4m9 2v4',
  eye: 'M2 12Q12-3 22 12 12 27 2 12Zm14 0a4 4 0 1 1-8 0 4 4 0 1 1 8 0',
  lock: 'M4 10h16v11H4zM7 10V7a5 5 0 0 1 10 0v3m-5 5v2',
  stack: 'M2 7 12 2l10 5-10 5ZM2 12l10 5 10-5M2 17l10 5 10-5',
  user: 'M16 7a4 4 0 1 1-8 0 4 4 0 1 1 8 0ZM4 21q0-7 8-7t8 7',
  info: 'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0ZM12 11v5m0-9v.5',
  alert: 'M12 3 2 21h20ZM12 10v4m0 3v.4',
  fn: 'M16 3c-2-1-5-1-6 3L7 18q-1 4-5 2M5 10h10m0 3 6 7m0-7-6 7',
  bolt: 'M14 2 4 14h7l-1 8 10-12h-7Z',
  next: 'M6 18 18 6M7 6h11v11',
  target: 'M19 10a8 8 0 1 1-6-5M11 13l5-5V5l4-3v3h3l-4 3h-3M15 13a4 4 0 1 1-4-4',
  history: 'M4 3h16v18H4zM8 8h8m-8 4h5m-5 4h7',
  refresh: 'M20 9a9 9 0 1 0 0 7m0-7V3m0 6h-6',
  panel: 'M3 4h18v16H3zM10 4v16',
  swap: 'M4 7h16m-4-4 4 4-4 4M20 17H4m4-4-4 4 4 4',
  more: 'M4 12h.2m7.8 0h.2m7.8 0h.2',
  cube: 'M3 7l9-5 9 5v10l-9 5-9-5ZM3 7l9 5 9-5m-9 5v10',
};
export function ic(n, w = 18) {
  return `<svg viewBox="0 0 24 24" width="${w}" height="${w}" fill="none" stroke="currentColor" stroke-width="${n === 'more' ? 3.7 : 1.8}" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true" class="icon"><path d="${shapes[n] || shapes.file}"/></svg>`;
}
export const btn = (act, name, i = '', cls = '', arg = '', extra = '') =>
  `<button type="button" data-act="${act}" data-arg="${esc(arg)}" class="btn ${cls}" ${extra}>${i ? ic(i, 16) : ''}${esc(name)}</button>`;
export const ico = (act, i, name, arg = '', cls = '', extra = '') =>
  `<button type="button" data-act="${act}" data-arg="${esc(arg)}" class="ib ${cls}" title="${esc(name)}" aria-label="${esc(name)}" ${extra}>${ic(i, 18)}</button>`;
export const pill = (text, c = '') => `<span class="pill ${c}">${esc(text)}</span>`;
export const sourceBadge = tag => tag == null ? '' :
  `<span class="source-badge" data-tag="${esc(tag)}">${esc(tag || '来源待确认')}</span>`;
export const inputTag = ref => U.s.docs?.[ref]?.sourceTag ?? U.s.sourceTags?.[ref];
export const badge = (kind) =>
  pill(
    words[kind] || kind,
    ['linked', 'observed', 'active', 'pass', 'fact', 'approved'].includes(kind)
      ? 'green'
      : ['blocked', 'failed', 'returned', 'unbound'].includes(kind)
        ? 'red'
        : ['pending', 'hypothesis', 'edited', 'open', 'submitted', 'incomplete', 'draft'].includes(kind)
          ? 'amber'
          : 'blue'
  );
export const opts = (arr, value) =>
  arr
    .map((x) => {
      const [k, n] = Array.isArray(x) ? x : [x, x];
      return `<option value="${esc(k)}" ${String(k) === String(value) ? 'selected' : ''}>${esc(n)}</option>`;
    })
    .join('');
export const reviewOptions = (policy) => [
  ['', '请选择'],
  ...(policy?.reviewChoices ?? []).map(([value, text]) => [value, text + ' · ' + value + '%']),
];
export function selectedPercent(input) {
  if (typeof input !== 'string' || !input.trim()) throw Error('请选择判读结果');
  return Number(input);
}
export const tabbar = (k, entries, current) =>
  `<div class="seg">${entries.map(([id, label, i]) => `<button data-act="${k}" data-arg="${esc(id)}" aria-pressed="${current === id}">${i ? ic(i, 16) : ''}${esc(label)}</button>`).join('')}</div>`;
export const empty = (a, b = '', icon = 'info') =>
  `<div class="empty">${ic(icon, 27)}<strong>${esc(a)}</strong>${b ? `<p>${esc(b)}</p>` : ''}</div>`;
export const titlebar = (a, b, tools = '') =>
  `<div class="titlebar"><div><h1>${esc(a)}</h1><p>${esc(b)}</p></div><div class="actions">${tools}</div></div>`;
export const tip = (txt, style = '') =>
  `<div class="tip ${style}">${ic(style === 'warn' ? 'alert' : 'info', 16)}<div>${esc(txt)}</div></div>`;
export const label = (t, child, cls = '') =>
  `<label class="control ${cls}"><span>${esc(t)}</span>${child}</label>`;
export const submit = (txt, cls = '') =>
  `<button type="submit" class="btn primary ${cls}">${esc(txt)}</button>`;
export const code = (x) => `<code>${esc(x)}</code>`;
export const search = (id, label, v = '') =>
  `<label class="search">${ic('search', 17)}<input type="search" id="${id}" aria-label="${esc(label)}" placeholder="${esc(label)}" value="${esc(v)}"></label>`;
export const U = {
  info: null,
  s: null,
  pid: localStorage.koProject || '',
  role: Object.hasOwn(roleNames, sessionStorage.koDemo) ? sessionStorage.koDemo : 'user',
  view: 'work',
  page: '',
  sub: 'ppt',
  item: '',
  mode: 'local',
  trace: '',
  busy: false,
  render() {},
  handlers: {},
  forms: {},
  changes: {},
  inputs: {},
  runs: null,
};
export function act(map) {
  Object.assign(U.handlers, map);
}
export function form(map) {
  Object.assign(U.forms, map);
}
export const byId = (id) => U.s.pages.find((p) => p.id === id);
export function active() {
  return byId(U.page) || U.s.pages[0];
}
export const canWrite = () => Object.hasOwn(roleNames, U.s.role);
let notice;
export function toast(t, isError = false) {
  let el = $('#toast');
  if ($('#modal').open) $('#modal').append(el);
  else document.body.append(el);
  el.textContent = t;
  el.className = 'notice show' + (isError ? ' error' : '');
  clearTimeout(notice);
  notice = setTimeout(() => (el.className = 'notice'), isError ? 5300 : 2700);
}
export function close() {
  const d = $('#modal');
  $('form[data-form="login"], form[data-form="password"]', d)?.reset();
  if ($('#toast', d)) document.body.append($('#toast'));
  if (d.open) d.close();
}
export function modal(title, content, cls = '') {
  const d = $('#modal');
  if ($('#toast', d)) document.body.append($('#toast'));
  d.className = cls;
  d.innerHTML = `<div class="modal-head"><h2 id="modal-title">${esc(title)}</h2>${ico('close', 'close', '关闭')}</div><section class="modal-body">${content}</section>`;
  if (!d.open) d.showModal();
  d.scrollTop = 0;
}
export function confirmDo(title, question, fn, button = '确认') {
  U.confirmAction = fn;
  modal(
    title,
    `<p class="lead">${esc(question)}</p><div class="actions end">${btn('close', '取消')}${btn('confirm', button, '', 'primary')}</div>`,
    'small'
  );
}
export function query(obj) {
  return new URLSearchParams(Object.entries(obj).filter(([k, v]) => v != null)).toString();
}
export function call(api, body, blob = false) {
  const path = api.startsWith('/') ? api : '/api/' + U.pid + '/' + api;
  return request(path, body, blob, U.role);
}
export async function download(what, params = {}) {
  const res = await call('file?' + query({ what, ...params }), null, true);
  return saveResponse(res);
}
export async function saveResponse(res) {
  const url = URL.createObjectURL(await res.blob()),
    a = document.createElement('a');
  a.href = url;
  a.download = decodeURIComponent(res.headers.get('content-disposition').split("''").pop());
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 40000);
}
export async function op(data, notice = '', after) {
  const old = U.s.rev;
  U.s = await call('op', { rev: old, ...data });
  if (after) after(U.s);
  close();
  U.render();
  if (notice) toast(notice);
  return U.s;
}
export function navigate(name) {
  close();
  if (U.graphHost) return U.graphHost.navigate(name);
  if (location.hash === '#' + name) {
    U.view = name;
    U.render();
  } else location.hash = name;
}
export async function run(task) {
  if (U.busy) {
    toast('操作正在进行，请稍候');
    return;
  }
  let timeout = setTimeout(() => {
    $('#progress').hidden = false;
  }, 220);
  try {
    U.busy = true;
    document.body.setAttribute('aria-busy', 'true');
    await task();
  } catch (e) {
    if (e.expired) return;
    if (e.status === 409)
      modal(
        '项目已有新修订',
        `<p>${esc(e.message)}</p><div class="actions end">${btn('reload', '读取新版', 'refresh', 'primary')}</div>`,
        'small'
      );
    else toast(e.message || '操作未完成', true);
  } finally {
    U.busy = false;
    document.body.removeAttribute('aria-busy');
    clearTimeout(timeout);
    $('#progress').hidden = true;
  }
}
export function formatRef(e) {
  const a = e.name || e.ref || e.by || '项目输入';
  return `<strong>${esc(a)}</strong><small>${esc([e.location, e.header].filter(Boolean).join(' · ') || e.reason || '')}</small>`;
}
export function timeMark(r) {
  return 'r' + r.rev + ' · ' + date(r.time);
}
export const filename = (ref) => U.s.docs[ref]?.name || ref;
