import { navigation, scopeButton, switchContext } from './workspace-shell.js';
import { request as studioRequest } from './session.js';
import {
  U,
  $,
  $$,
  ic,
  ico,
  btn,
  pill,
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
import { accountActions, accountForms, accountInfo, connectionError, destination } from './account.js';
import { editor, afterEditor, editorKey, initialChatMode } from './editor.js';
import { agent, afterAgent } from './agent.js';
import { graph, afterGraph, graphKey } from './graph.js';
import { trace, afterTrace } from './trace.js';
import { report, afterReport } from './report.js';
import { knowledge, dora, afterLibrary } from './knowledge.js';
import { topicRoute } from './action-view.js';
import { install, unload, extensionTour, extensionKey } from './extensions.js';
import './sources.js';
import './office.js';
import './scenarios.js';

const routes = {
  work: ['工作台', 'layout', editor, afterEditor],
  agent: ['Agent 定义', 'target', agent, afterAgent],
  graph: ['本体图谱', 'graph', graph, afterGraph],
  trace: ['血缘', 'flow', trace, afterTrace],
  report: ['评测', 'score', report, afterReport],
  knowledge: ['知识', 'book', knowledge, afterLibrary],
  dora: ['访谈', 'interview', dora, afterLibrary],
};
const logo = `<img src="/mark.svg" class="logo" alt=""><b>Ko-wiki</b>`;
const hasView = (key) => (key === 'dora' && U.s.agentRun) ? !!topicRoute() :
  (key === 'report' && U.s.agentRun) || U.s.role === 'developer' || !['report', 'dora'].includes(key);
function projectVersion(s) {
  if (!s.selection.ontology) return 'r' + s.rev;
  const v = 'v' + s.selection.version, t = s.wikiTrace;
  if (!t) return v + ' · 已锁定';
  const status = t.mustReview ? '须复核' : t.latest ? '已有 K' + t.latest : '已锁定';
  return v + ' · K' + t.version + ' · ' + status;
}
function shell() {
  const s = U.s;
  const link = ([k, [n, i]]) => k === 'dora' && topicRoute()
    ? `<a class="rail-link" data-dora-launch href="${esc(topicRoute())}" target="_blank" rel="noopener" title="在新窗口访谈这版 Agent">${ic(i, 21)}<span>访谈</span></a>` :
    `<a class="rail-link" href="#${k}" aria-current="${U.view === k ? 'page' : 'false'}" title="${esc(n)}">${ic(i, 21)}<span>${esc(n)}</span></a>`;
  const actions=Object.fromEntries(['work','graph','knowledge','report'].filter(hasView).map(k=>[k,`href="#${k}"`]));
  const tools = (s.agentRun ? ['agent'] : ['agent', 'trace', 'dora']).filter(hasView).map(k =>
    link([k, [{agent:'版本',trace:'血缘',dora:'访谈'}[k],routes[k][1]]])).join('');
  return `<header class="mast"><a class="brand" href="${U.info.builder?'/builder.html':'#work'}">${logo}<span>Studio</span></a>
 <i class="slash"></i>${scopeButton('projects', s.name, projectVersion(s), s.selection.agentName || '当前项目')}
 ${s.selection.trialRev ? pill('试做 r' + s.selection.trialRev + ' · 未发布', 'warm') : s.demo ? pill('合成示例', 'warm') : ''}
 <div class="push"></div>
 ${!U.info.demoUser ? `<a href="/builder.html#projects" class="revision" title="返回我的项目">${ic('project',16)}我的项目</a>` : ''}
 ${U.info.builder ? `<a href="/builder.html#agents" class="revision" title="进入 Agent 中心">${ic('cube', 16)}Agent 中心</a>` : ''}
 <button class="revision" data-act="history" title="查看修订历史">${ic('time', 16)}<span>修订 </span>r${s.rev}</button>
 <div class="mast-actions">${ico('journey', 'guide', '使用指南')}${btn('docs', '资料', 'project', 'plain')}${btn('exports', '导出', 'download', 'primary')}</div>
 <button class="profile" data-act="account" title="${esc(s.user)} · ${roleNames[s.role]}" aria-label="账号与身份">${esc(roleNames[s.role].slice(0, 1))}</button>
 </header>
 <div class="layout"><nav aria-label="工作区" class="rail">${navigation(U.view,actions,tools,routes.tour ? link(['tour', routes.tour]) : '')}</nav><main id="main" class="v-${U.view}"></main></div>`;
}
function render() {
  if (!U.s) return;
  if (!Object.hasOwn(routes, U.view) || !hasView(U.view)) {
    U.view = U.view === 'center' ? 'graph' : 'work';
    historyReplace(U.view);
  }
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
export function clearWorkspace() {
  if (U.s && new URLSearchParams(location.search).has('project'))
    window.history.replaceState(null, '', location.pathname + location.hash);
  unload();
  U.s = null;
  U.info = null;
  U.pid = '';
  U.confirmAction = null;
  resetView();
}
function resetView() {
  U.referenceScore = false;
  Object.assign(U, {
    sub: 'ppt',
    item: '',
    page: '',
    mode: initialChatMode(U.s),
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
    gFlowScope: 'definition',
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
async function boot(reset = false, initialInfo) {
  try {
    U.info = initialInfo || await accountInfo();
    if (!U.info) return;
    const project = destination('project');
    if (U.info.study && !U.s && !project && !location.hash && location.pathname === '/') {
      $('#root').innerHTML = '<div class="splash"><img src="/mark.svg" alt="" />正在打开 Agent 草稿…</div>';
      const { id } = await studioRequest('/api/studio/open-study', { key: U.info.study });
      location.replace('/?agent=' + encodeURIComponent(id) + '#work');
      return;
    }
    if (U.info.learningAgent && !U.s && !project && !location.hash && location.pathname === '/') {
      location.replace('/?agent=' + encodeURIComponent(U.info.learningAgent) + '#work');
      return;
    }
    if (project && (!reset || !U.s)) {
      if (!U.info.projects.some((item) => item.project === project)) {
        close();
        $('#root').innerHTML = `<section class="entrance"><article class="card">
          <div class="brand">${logo}<span>Studio</span></div>
          ${empty('无法打开指定项目', '项目不可用或当前账号没有访问权限。', 'lock')}
          <div class="actions"><a class="btn primary" href="/">返回工作台</a>${btn('account', '查看账号', 'user')}</div>
        </article></section>`;
        return;
      }
      U.pid = project;
    }
    if (!U.info.projects.length) {
      if (U.info.builder) {
        location.replace('/builder.html');
        return;
      }
      unload();
      U.s = null;
      close();
      $('#root').innerHTML =
        `<section class="entrance"><article class="card"><div class="brand">${logo}</div>${empty('当前账号没有可用项目', U.info.unavailable ? '项目需要其他应用或版本。请使用对应的企业仓和版本锁启动。' : '请创建项目，或联系管理员分配权限。', 'project')}<div class="actions">${U.info.canCreate ? btn('create', '新建项目', 'add', 'primary') : ''}${btn('account', '查看账号', 'user')}</div></article></section>`;
      return;
    }
    if (!U.info.projects.some((p) => p.project === U.pid)) {
      reset = true;
      U.pid = U.info.projects[0].project;
    }
    localStorage.koProject = U.pid;
    if (reset && project && project !== U.pid)
      window.history.replaceState(null, '', '/?project=' + encodeURIComponent(U.pid) + location.hash);
    const old = U.s;
    U.s = await call('state');
    if (reset || old?.id !== U.pid || old?.user !== U.s.user || old?.role !== U.s.role) resetView();
    if (!U.s.model) U.mode = 'local';
    try {
      await install();
    } catch (e) {
      clearWorkspace();
      connectionError(Error('界面扩展加载失败，请检查宿主版本。' + e.message));
      return;
    }
    if (U.s.extension.tour) routes.tour = [U.s.extension.tour, 'play', extensionTour];
    else delete routes.tour;
    if (!byId(U.page)) U.page = (U.s.pages.find((p) => p.kind === U.s.extension.landing) || U.s.pages[0]).id;
    if (!U.s.reports.some((r) => r.id === U.report?.id)) {
      U.report = null;
      U.previous = null;
    }
    if (U.s.role !== 'developer') {
      U.doc = '';
      U.entry = '';
      U.thread = '';
    }
    close();
    render();
  } catch (e) {
    if (e.expired) return;
    if (e.status === 403) {
      clearWorkspace();
      connectionError(e);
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
  if (s.deliveryPlan?.formats) {
    items.splice(1, 0, ['docx','file','Word 文稿','按本次交付内容组织可编辑的说明与依据。'], ['xlsx','form','Excel 工作簿','包括本次生成的明细、清单来源及待核项。']);
    const order = s.deliveryPlan.formats;
    items.find(([key]) => key === 'bundle')[3] = order.join('、').toUpperCase() + ' 和离线血缘说明、JSON 与证据清单 CSV。';
    items.sort(([a], [b]) => (order.includes(a) ? order.indexOf(a) : 9) - (order.includes(b) ? order.indexOf(b) : 9));
  }
  if (s.agentRun && s.reviewCurrent)
    items.push(['agentReview','score','交付评测 JSON','当前稿的成品回读、引用情况和待人工确认项。']);
  if (s.deliveryPlan && Object.keys(s.facts).length) items.push(['formal-template','layout','套用正式模板','选择空白 PPT、Word 或 Excel，明确指定保留和填充的区域。']);
  for (const item of s.extension.exports.filter((x) => x.area === 'export'))
    items.push([item.key, 'download', item.label, item.description]);
  const risks = Object.values(s.trace).filter((t) =>
    ['pending', 'unbound', 'edited'].includes(t.status)
  ).length;
  modal(
    '导出当前修订 · r' + s.rev,
    `${risks ? tip('有 ' + risks + ' 个要素待核、手工改写或缺依据。导出用于复核，不代表验收通过。', 'warn') : ''}<div class="action-list">${items.map(([k, i, t, d]) => `<button data-act="${k==='formal-template'?'office':'file'}" data-arg="${esc(k)}">${ic(i, 22)}<div><b>${esc(t)}</b><small>${esc(d)}</small></div>${ic('download')}</button>`).join('')}</div>`,
    'small'
  );
}
act({
  close,
  confirm: () => U.confirmAction?.(),
  nav: (n) => navigate(n),
  ...accountActions,
  history,
  exports: exportsMenu,
  reload: async () => {
    await boot();
    toast('已读取最新修订');
  },
  projects: async () => {
    if (U.info.builder) {
      const index = await studioRequest('/api/studio/builder?op=list');
      return switchContext({projects:U.info.projects,index,agent:U.s.selection.agent,current:U.pid,
        extra: U.info.canCreate ? btn('create','新建项目','add','primary') : ''});
    }
    return modal(
      '项目',
      `<div class="action-list">${U.info.projects.map((p) => `<button data-act="choose" data-arg="${esc(p.project)}">${ic('project', 20)}<div><b>${esc(p.name)}</b><small>${esc(p.agentName ? p.agentName+' · v'+p.agentVersion : (U.info.applications.find(([k]) => k === p.kind)?.[1] || '通用交付')+' · 独立项目')} · ${p.demo ? '合成示例' : '项目空间'}</small></div>${p.project === U.pid ? ic('check') : ic('right')}</button>`).join('')}</div><div class="actions end">${U.info.canCreate ? btn('create', '新建项目', 'add', 'primary') : ''}${btn('account', '账号与身份', 'user')}</div>`,
      'small'
    );
  },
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
    if (!U.info.demoUser || !Object.hasOwn(roleNames, role)) return;
    sessionStorage.koDemo = U.role = role;
    await boot();
    toast('当前身份为演示' + roleNames[role]);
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
  ...accountForms,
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
export function start(info) {
  U.view = location.hash.slice(1) || 'work';
  return run(() => boot(true, info).catch(connectionError));
}
