import {
  U,
  $,
  $$,
  ic,
  ico,
  btn,
  pill,
  badge,
  esc,
  opts,
  act,
  form,
  modal,
  close,
  confirmDo,
  navigate,
  run,
  call,
  op,
  toast,
  download,
  date,
  label,
  submit,
  tip,
  roleNames,
  canWrite,
  byId,
  empty,
} from './ui.js';
import { editor, afterEditor, editorKey } from './editor.js';
import { centerPage, afterCenter } from './version-workspace.js';
import { agent, afterAgent } from './agent.js';
import { graph, afterGraph, graphKey } from './graph.js';
import { trace, afterTrace } from './trace.js';
import { report, afterReport } from './report.js';
import { knowledge, dora, afterLibrary } from './knowledge.js';
import { install, unload, extensionTour, extensionKey } from './extensions.js';
import './sources.js';
import './scenarios.js';

const routes = {
  work: ['工作台', 'layout', editor, afterEditor],
  agent: ['Agent 定义', 'target', agent, afterAgent],
  graph: ['本体图谱', 'graph', graph, afterGraph],
  center: ['本体中心', 'stack', centerPage, afterCenter],
  trace: ['血缘', 'flow', trace, afterTrace],
  report: ['评测', 'score', report, afterReport],
  knowledge: ['知识', 'book', knowledge, afterLibrary],
  dora: ['访谈', 'interview', dora, afterLibrary],
};
const logo = `<img src="/mark.svg" class="logo" alt=""><b>Ko-wiki</b>`;
function shell() {
  const s = U.s;
  const link = ([k, [n, i]]) =>
    `<a class="rail-link" href="#${k}" aria-current="${U.view === k ? 'page' : 'false'}" title="${esc(n)}">${ic(i, 21)}<span>${k === 'agent' ? 'Agent<em> 定义</em>' : esc(n)}</span></a>`;
  return `<header class="mast"><a class="brand" href="#work">${logo}<span>Studio</span></a>
 <i class="slash"></i><button class="proj" data-act="projects"><span>${esc(s.name)}</span>${s.selection.ontology?`<small class="vc-version-chip">Agent v${esc(s.selection.version)}</small>`:''}${ic('down', 15)}</button>
 ${s.demo ? pill('合成示例', 'warm') : ''}
 <div class="push"></div>
 ${U.info.builder ? `<a href="/builder.html" class="revision" title="进入 Agent 中心">${ic('cube', 16)}${U.info.role==='author'?'使用 Agent':'构建向导'}</a>` : ''}
 <button class="revision" data-act="history" title="查看修订历史">${ic('time', 16)}<span>修订 </span>r${s.rev}</button>
 <div class="mast-actions">${ico('journey', 'guide', '使用指南')}${btn('docs', '资料', 'project', 'plain')}${btn('exports', '导出', 'download', 'primary')}</div>
 <button class="profile" data-act="account" title="${esc(s.user)} · ${roleNames[s.role]}" aria-label="账户与身份">${esc(roleNames[s.role].slice(0, 1))}</button>
 </header>
 <div class="layout"><nav aria-label="工作区" class="rail">${Object.entries(routes)
   .filter(([key]) => key !== 'tour')
   .map(link)
   .join(
     ''
   )}<div class="push"></div>${routes.tour ? link(['tour', routes.tour]) : ''}</nav><main id="main" class="v-${U.view}"></main></div>`;
}
function render() {
  if (!U.s) return;
  if (!Object.hasOwn(routes, U.view)) U.view = 'work';
  document.title = routes[U.view][0] + ' · ' + U.s.name + ' | Ko-wiki';
  const prev = $('#main')?.classList.contains('v-' + U.view),
    saved = prev ? $$('[data-scroll]').map((el) => [el.dataset.scroll, el.scrollTop, el.scrollLeft]) : [];
  const v = routes[U.view];
  $('#root').innerHTML = shell();
  $('#main').innerHTML = v[2]();
  for (const el of $$('[data-scroll]')) {
    const memory = saved.find((a) => a[0] === el.dataset.scroll);
    if (memory) {
      el.scrollTop = memory[1];
      el.scrollLeft = memory[2];
    }
  }
  if (v[3]) v[3]();
}
U.render = render;
function lock(message) {
  unload();
  close();
  U.s = null;
  $('#root').innerHTML = `<section class="entrance"><article class="card">
 <div class="brand">${logo}<span>Studio</span></div><h1>登录工作区</h1>
 <p>${esc(message || '使用管理员分配的个人凭证访问项目。')}</p>${loginForm()}
 ${U.key ? btn('logout', '清除凭证，重新连接', 'back', 'plain') : ''}</article></section>`;
}
function loginForm() {
  return `<form data-form="login" class="vform">${label('访问凭证', '<input type="password" name="key" required autocomplete="off" placeholder="仅保存到当前浏览器会话">')}${label('或选择本机凭证文件', '<input type="file" id="key-file" accept=".key,.txt">')}${submit('连接工作区')}</form>`;
}
U.changes['key-file'] = async (_v, el) => {
  const file = el.files[0];
  if (!file) return;
  if (file.size > 512) {
    toast('请选择管理员提供的凭证文件', true);
    return;
  }
  el.form.elements.key.value = (await file.text()).trim();
};
function resetView() {
  Object.assign(U, {
    sub: 'ppt',
    item: '',
    page: '',
    mode: 'local',
    trace: '',
    trPage: '',
    trFilter: '',
    traceQuery: '',
    traceFocus: '',
    doc: '',
    entry: '',
    librarySearch: '',
    thread: '',
    atlas: null,
    questionId: '',
    agentQuery: '',
    agentReturn: '',
    sliceTab: 'card',
    sliceImpl: '',
    gSelected: '',
    gMode: '',
    gEvidenceMap: false,
    gDirectory: null,
    gFlowRange: null,
    gScope: 'definition',
    gTransform: null,
    gLayer: '',
    report: null,
    reportTab: 'delivery',
    reportLoading: null,
    previous: null,
    connect: null,
    mobileChat: false,
    fieldDraft: {},
    chatDraft: '',
    talkStep: 0,
    film: null,
    reportSection: 'elements',
    libBasis: '',
    libObject: '',
    family: '',
    submission: '',
    interviewStep: '',
    previewData: null,
    previewParams: null,
    mapping: null,
    trial: null,
    fieldReason: '',
    onlyFail: false,
    pageOrder: false,
    pageFailures: false,
    gFocus: false,
    chatLen: 0,
  });
}
async function boot(reset = false) {
  try {
    U.info = await call('/api/info');
    if (!U.info.projects.length) {
      if (U.info.builder) {
        location.replace('/builder.html');
        return;
      }
      unload();
      U.s = null;
      close();
      $('#root').innerHTML =
        `<section class="entrance"><article class="card"><div class="brand">${logo}</div>${empty('当前身份没有可用项目', U.info.unavailable ? '项目需要其他应用或版本。请使用对应的企业仓和版本锁启动。' : '请创建项目，或联系管理员分配权限。', 'project')}<div class="actions">${U.info.canCreate ? btn('create', '新建项目', 'add', 'primary') : ''}${btn('logout', '切换账户')}</div></article></section>`;
      return;
    }
    if (!U.info.projects.some((p) => p.project === U.pid)) {
      reset = true;
      U.pid = U.info.projects[0].project;
    }
    localStorage.koProject = U.pid;
    const old = U.s;
    U.s = await call('state');
    if (reset || old?.id !== U.pid) resetView();
    try {
      await install();
    } catch (e) {
      lock('界面扩展加载失败，请检查宿主版本。' + e.message);
      return;
    }
    if (U.s.extension.tour) routes.tour = [U.s.extension.tour, 'play', extensionTour];
    else delete routes.tour;
    if (!byId(U.page)) U.page = (U.s.pages.find((p) => p.kind === U.s.extension.landing) || U.s.pages[0]).id;
    if (!U.s.reports.some((r) => r.id === U.report?.id)) {
      U.report = null;
      U.previous = null;
    }
    if (U.s.role !== 'expert' && U.s.role !== 'reviewer' && !U.s.demo) {
      U.doc = '';
      U.entry = '';
      U.thread = '';
    }
    close();
    render();
  } catch (e) {
    if (e.status === 403) {
      lock(e.message);
      return;
    }
    throw e;
  }
}
U.refresh = boot;
export function roleButton(role) {
  return U.info.demoUser && U.s.role !== role
    ? btn('switch', '切换为演示' + roleNames[role], 'swap', '', role)
    : '';
}
function account() {
  modal(
    '账户与身份',
    `<div class="identity"><b>${esc(U.s.user)}</b>${badge(U.s.role)}</div>
 ${
   U.info.demoUser
     ? `<p>演示身份用于体验不同职责。所有操作都记在示例项目中。请勿上传内部资料。</p>
 <div class="grid2 roles">${Object.entries(roleNames)
   .filter(([r]) => r !== 'publisher')
   .map(([r, n]) => btn('switch', n, r === U.s.role ? 'check' : 'user', r === U.s.role ? 'active' : '', r))
   .join('')}</div>`
     : btn('logout', '退出此账户', 'lock')
 }
 <hr><details><summary>使用个人凭证登录</summary>${loginForm()}</details>`,
    'small'
  );
}
function history() {
  modal(
    '修订历史',
    `<p>每次写入都保留快照。恢复会生成新修订，仅恢复输入和页面，保留当前评审、项目选版与验收资料。</p>
 <div class="history-list">${U.s.history.map((r) => `<div class="history-row"><span class="mono">r${r.rev}</span><div><b>${esc(r.action)}</b><small>${esc(r.actor)} · ${date(r.time)}</small></div>${r.rev === U.s.rev ? pill('当前', 'green') : canWrite() ? btn('restore', '恢复', '', 'slim', r.rev) : ''}${ico('revFile', 'download', '下载此版 PPTX', r.rev)}</div>`).join('')}</div>`
  );
}
function exportsMenu() {
  const s = U.s;
  const items = [
    ['pptx', 'ppt', '可编辑 PPTX', '原生文本、图形和连接线，每页备注含溯源索引。'],
    ['bundle', 'stack', '完整交付包', 'PPTX、可离线阅读的血缘页、JSON 和证据清单 CSV。'],
    ['traceHtml', 'book', '血缘阅读版', '按页面查看原文与判断依据，点击字段反查影响。'],
    ['lineage', 'flow', '血缘数据', '逐项导出原文位置、依赖、版本和修改记录。'],
  ];
  for (const item of s.extension.exports.filter((x) => x.area === 'export'))
    items.push([item.key, 'download', item.label, item.description]);
  const risks = Object.values(s.trace).filter((t) =>
    ['pending', 'unbound', 'edited'].includes(t.status)
  ).length;
  modal(
    '导出当前修订 · r' + s.rev,
    `${risks ? tip('有 ' + risks + ' 个要素待核、手工改写或缺依据。导出用于复核，不代表验收通过。', 'warn') : ''}<div class="action-list">${items.map(([k, i, t, d]) => `<button data-act="file" data-arg="${k}">${ic(i, 22)}<div><b>${esc(t)}</b><small>${esc(d)}</small></div>${ic('download')}</button>`).join('')}</div>`,
    'small'
  );
}
act({
  close,
  confirm: () => U.confirmAction?.(),
  nav: (n) => navigate(n),
  account,
  history,
  exports: exportsMenu,
  reload: async () => {
    await boot();
    toast('已读取最新修订');
  },
  projects: () =>
    modal(
      '项目',
      `<div class="action-list">${U.info.projects.map((p) => `<button data-act="choose" data-arg="${esc(p.project)}">${ic('project', 20)}<div><b>${esc(p.name)}</b><small>${esc(p.agentName ? p.agentName+' · v'+p.agentVersion : (U.info.applications.find(([k]) => k === p.kind)?.[1] || '通用交付')+' · 独立项目')} · ${p.demo ? '合成示例' : '项目空间'}</small></div>${p.project === U.pid ? ic('check') : ic('right')}</button>`).join('')}</div><div class="actions end">${U.info.canCreate ? btn('create', '新建项目', 'add', 'primary') : ''}${btn('account', '账户与凭证', 'user')}</div>`,
      'small'
    ),
  choose: async (pid) => {
    U.pid = pid;
    await boot(true);
  },
  create: () =>
    modal(
      '新建项目',
      `<form class="vform" data-form="create">${label('项目名称', '<input name="name" maxlength="96" required>')}${label('起点', `<select name="type">${opts(U.info.applications)}</select>`)}${tip('项目独立保存。也可以通过命令行载入现有 Ko-wiki 候选、锁定版本和案例。')}${submit('创建项目')}</form>`,
      'small'
    ),
  switch: async (role) => {
    sessionStorage.koDemo = U.role = role;
    await boot();
    toast('当前身份为演示' + roleNames[role]);
  },
  logout: async () => {
    U.key = '';
    delete sessionStorage.koKey;
    resetView();
    await boot(true);
  },
  restore: (r) =>
    confirmDo(
      '恢复到 r' + r,
      '将当前输入和文稿替换为此修订的快照。当前修订仍可从历史中读取。',
      () =>
        op({ kind: 'restore', revision: +r }, '已创建新的修订', () => {
          U.item = '';
          U.fieldDraft = {};
        }),
      '恢复工作稿'
    ),
  file: async (k) => {
    await download(k, { rev: U.s.rev });
    if (k !== 'profile') close();
    toast('文件已生成');
  },
  revFile: (r) => download('pptx', { rev: r }),
});
form({
  login: async (f) => {
    sessionStorage.koKey = U.key = f.key.trim();
    await boot(true);
  },
  create: async (f) => {
    const { id } = await call('/api/create', f);
    U.pid = id;
    U.view = 'work';
    historyReplace('work');
    await boot(true);
  },
});
function historyReplace(view) {
  window.history.replaceState(null, '', '#' + view);
}
document.addEventListener('click', (e) => {
  if (e.target === $('#modal') && e.target.getBoundingClientRect().top > e.clientY) {
    close();
    return;
  }
  const el = e.target.closest('[data-act]');
  if (!el || el.disabled) return;
  const handler = U.handlers[el.dataset.act];
  if (handler) {
    e.preventDefault();
    run(() => handler(el.dataset.arg || '', el, e));
  }
});
document.addEventListener('submit', (e) => {
  const f = e.target;
  if (!f.dataset.form) return;
  e.preventDefault();
  const handler = U.forms[f.dataset.form];
  if (handler) run(() => handler(Object.fromEntries(new FormData(f)), f));
});
document.addEventListener('change', (e) => {
  const h = Object.hasOwn(U.changes, e.target.id) && U.changes[e.target.id];
  if (h) run(() => h(e.target.value, e.target));
});
document.addEventListener('input', (e) => {
  const h = Object.hasOwn(U.inputs, e.target.id) && U.inputs[e.target.id];
  if (h) h(e.target.value, e.target);
});
document.addEventListener('keydown', (e) => {
  if (!U.s || e.defaultPrevented || $('#modal').open) return;
  if (graphKey(e)) return;
  extensionKey(e);
  if (U.view === 'work' && U.sub !== 'extension') editorKey(e);
});
window.addEventListener('hashchange', () => {
  U.view = location.hash.slice(1) || 'work';
  close();
  render();
});
$('#modal').addEventListener('cancel', close);
U.view = location.hash.slice(1) || 'work';
run(() => boot(true).catch((e) => lock(e.message)));
