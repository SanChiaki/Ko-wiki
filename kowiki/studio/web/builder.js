import { withChatWait } from './harness-review.js';
import { followStudy, stopStudy } from './live-study.js';
import { scopeButton, switchContext } from './workspace-shell.js';
import { centers, recent, releaseChoices, versionAction, chooseVersion, projects } from './centers.js';
import { libraryRoute, clearLibrary, wikiLink } from './knowledge-center.js';
import { todoPage } from './todo-inbox.js';
import { ontologyRoute, clearOntologies } from './ontology-center.js';
import { ontologyOptions, ontologySelect, ontologyChoice } from './ontology-reference.js';
import { openDirectoryTrace } from './directory-trace.js';
import { localReport } from './business-view.js';
import { knowledgeLibrary, mountInventory } from './discoveries.js';
import { overviewPage, mountOverview } from './overview.js';
import { accessButton, chatEntry, mountDesk, openChat, parkChat } from './harness.js';
import { agentLabel, exportsFor, runtimeButton } from './build-runtime.js';
import { inputRows, selectedFiles } from './input-upload.js';
import { catalogChoice, mountCatalogs } from './build-catalog.js';
import { projectFields, projectOptions } from './adaptive.js';
import { accountActions, accountForms, connectionError, destination } from './account.js';
import { versionStrip } from './version-summary.js';
import {
  B,
  $,
  e,
  ic,
  btn,
  ico,
  pill,
  date,
  cut,
  primary,
  small,
  link,
  line,
  iconTile,
  notice,
  form,
  input,
  area,
  select,
  hidden,
  modal,
  close,
  space,
  canEdit,
  mine,
  role,
  who,
  handlers,
  forms,
  watch,
  run,
  fetchData,
  send,
  progress,
  toast,
} from './build-base.js';
import { checklistLink, deskPanel, draftChecks, job, openBrief, swapCanvas } from './authoring-work.js';
import { resetGraph, suspendGraph, toGraph } from './build-graph.js';
import { knowledge, mountKnowledge } from './build-knowledge.js';
import { trial, acceptance, archivedReport, release, hydrate, verificationInput, incidentRows } from './build-verification.js';
import { records, resetHistory, readHistory, historyPath } from './run-history.js';
import { assessmentOverview, benchmarkPanel, openReport } from './build-benchmark.js';
import { executionShell, mountExecution } from './build-execution.js';
import { mountTalk } from './talk.js';

import { modePicker } from './build-growth.js';
const surfaces = [job, job, knowledge, trial, acceptance, release];
const myAssignments = (s) => s.gates.openTasks.filter((k) => s.tasks[k].name === mine());
const icons = ['target', 'project', 'cube', 'ppt', 'score', 'lock'];
const logo = `<a class="brand" href="/builder.html"><img src="/mark.svg" alt="">Ko-wiki <span>Studio</span></a>`;
const avatar = (name, index = 0) =>
  `<span title="${e(name)}" class="avatar v${index % 4}">${e(name.slice(-1))}</span>`;
function logoHead(label = 'Agent 中心') {
  const s = B.s;

  return `<header class="${s ? 'build-head' : ''}">
  ${logo}<span class="slash" aria-hidden="true"></span>
  ${
    s
      ? `<button class="crumb" data-act="home">Agent 中心</button><span class="slash" aria-hidden="true"></span>
    ${scopeButton('workContext',s.name,`v${s.version} · r${s.rev}`,B.index.lab || s.simulationOnly ? '模拟草稿' : s.status==='draft'?'团队草稿':caption(s))}
    <div class="push"></div>
    <div class="quick-tools">
      ${s.canConverse ? accessButton(s) : ''}
      ${runtimeButton(s)}
      ${who(s.gates.steps[B.step].key, '分工')}
      <button class="ib" data-act="note" aria-label="给同事留言" title="给同事留言" ${canEdit() ? '' : 'hidden'}>${ic('chat', 17)}</button>
      <button class="online" data-act="team" id="presence" title="团队与协作留言" aria-label="查看团队协作">${ic('user')} 协作</button>
      <button class="status-trigger" data-act="gates" aria-label="${e(s.gates.label)}，查看发布条件、任务和动态" title="查看发布条件、任务和动态">${ic('history', 16)}<span>${s.canConverse ? '发布检查' : e(s.gates.label)}</span>${todoBadge()}</button>
    </div>`
      : `<b class="crumb">${e(label)}</b>${B.index.lab ? pill('合成演练', 'amber') : ''}<div class="push"></div>`
  }
  <button class="person" data-act="login" aria-label="${e(mine())}，账号与身份">${avatar(mine())}<span>${e(mine())}<small>${e(B.index.roles[role()])}</small></span>${ic('down', 15)}</button></header>`;
}
function todoBadge() {
  const s = space();
  const n =
    myAssignments(s).length +
    Object.values(s.changes).filter((c) => canEdit() && c.status === 'pending').length +
    Object.values(s.issues).filter((i) => canEdit() && i.status === 'amending').length;
  return n ? `<i aria-label="${n} 项待办">${n}</i>` : '';
}

async function loadIndex() {
  B.index = await fetchData('list');
}
const caption = (s) =>
  s.learning ? '学习中' : ({ review: '审核中', draft: '构建中', published: '已发布', approved: '待发布' })[s.status];
function creationTeams() {
  const s = B.index;
  if (s.role !== 'developer') return [];
  return s.teams.filter((team) => s.offerings?.length || s.growthTeams?.includes(team));
}
watch({
  team: (el) => {
    const mode = el.form?.elements.namedItem('mode');
    const shared = $('#create-ontology');
    if (shared) shared.innerHTML = ontologySelect(B.ontologyOptions, el.value);
    const growth = mode?.querySelector('option[value="grow"]');
    if (!growth) return;
    growth.disabled = !B.index.growthTeams.includes(el.value);
    if (growth.disabled) mode.value = 'component';
  },
});
function showHome() {
  document.title = 'Agent 中心 · Ko-wiki Studio';
  clearLibrary();
  const s = B.index;
  const use = role() === 'user';
  const agents = s.agents;
  const releases = s.releases;
  const previews = s.previews || [];
  const create = creationTeams().length ? primary('create', '新建 Agent', '', 'add') : '';
  const unavailable = !s.teams.length
    ? '当前账号没有团队权限。请使用已有项目，或联系管理员加入团队。'
    : !use && !create
      ? '暂无可用的构建方式。请联系管理员为团队启用 dsh Flash，或接入交付组件。已有 Agent 仍可查看。'
      : '';
  const card = (
    a
  ) => `<article class="card agent-card"><div class="headrow">${iconTile('cube')}${pill(caption(a), a.status === 'published' ? 'green' : 'blue')}</div><h2>${e(a.name)}</h2>
 ${agentLabel(a)}<small>${e(a.team)}　·　${a.learning ? 'Harness 学习' : 'v' + e(a.version)}${a.rev ? '　·　r' + a.rev : ''}</small><div class="actions between"><small>${e(a.actor)} 更新于 ${date(a.time)}</small><div class="actions">${link('open', a.status === 'published' ? '查看发布' : '打开工作台', a.id, 'arrow')}</div></div></article>`;
  const releaseCard = (
    a
  ) => `<article class="card agent-card"><div class="headrow">${iconTile('play', 'green')}${pill('v' + a.version, 'green')}</div><h2>${e(a.name)}</h2><p>${e(a.contract.deliver)}</p>
 <small>${e(a.contract.boundary)}</small>${versionStrip(a.ontology, '引用本体')}${a.wikiVersion ? wikiLink(a) : ''}<div class="actions between"><small>${e(a.team)} · ${date(a.time)}</small></div><div class="actions">${use ? '' : link('edition', '查看定版记录', a.id + '|' + a.version)}${!use && a.catalogs ? link('catalogs', '共享实例目录', a.id + '|' + a.version, 'cube') : ''}${chatEntry(a, a.version)}${versionAction(a)}</div>${exportsFor(a)}</article>`;
  $('#root').innerHTML =
    logoHead() +
    `<main class="center hub">${centers('agents')}
 <div class="welcome"><div><div class="eyebrow">KO-WIKI STUDIO</div><h1>${use && !previews.length ? '选择已发布的版本' : 'Agent 中心'}</h1>
 <p>${use ? '可以直接对话、提供新输入、生成工作稿，再把可复用的修改建议提交给专家。' : '从交付目标出发，整理知识、验证结果、发布版本。你也可以和其他开发者协作。'}</p></div>
 <div class="actions">${B.hasProjects ? '<a class="btn" href="/#work">已有项目</a>' : ''}${btn('directoryTrace', '打开作业目录', 'ppt')}${use ? '' : btn('localLayerReview','查看本机报告','score')}${create}${ico('home', 'refresh', '刷新')}</div></div>
 ${recent()}
 ${unavailable ? notice(unavailable, 'amber') : ''}
 ${s.lab ? notice('本机演练与正式版本分开保存。要体验多人协作，请分别在不同浏览器或浏览器个人资料中选择身份。', 'blue', 'info') : ''}
 ${!use && (agents.length || create) ? `<div class="section-title"><h2>开发中的 Agent <span class="count">${agents.length}</span></h2></div><section class="card-grid">${agents.map(card).join('') || `<div class="card start-card">${iconTile('stack')}<h2>从空白定义开始</h2><p>在工作台写下交付目标，放入历史样例或专家资料。</p>${link('create', '新建 Agent', '', 'arrow')}</div>`}</section>` : ''}
 ${previews.length ? `<div class="section-title"><h2>受邀试用 <span class="count">${previews.length}</span></h2></div>
 <section class="card-grid">${previews.map(r=>`<article class="card agent-card">
   <div class="headrow">${iconTile('chat')}${pill('草稿 r'+r.rev+' · 未发布','amber')}</div>
   <h2>${e(r.name)}</h2><p>只使用你提供的输入。可以提交建议，不能创建正式项目。</p>
   <div class="actions">${chatEntry(r,r.version)}</div></article>`).join('')}</section>`:''}
 ${releases.length || (use && !previews.length) ? `<div class="section-title"><h2>开放给团队的版本 <span class="count">${releases.length}</span></h2></div>${releases.length ? `<section class="card-grid">${releases.map(releaseCard).join('')}</section>` : `<section class="card ar-empty-release">${iconTile('cube')}<div><h2>团队还没有已发布版本。</h2><p>${B.hasProjects?'可以继续使用已有项目。':'开发者邀请你试用草稿，或向团队发布 Agent 后，你就能在这里对话并上传资料。'}</p></div>${btn('home','刷新版本','refresh','slim')}</section>`}` : ''}
 </main>`;
}
function resetDesk() {
  resetHistory();
  stopStudy();
  B.harness = B.parked = B.nextConversation = null;
  B.workPane = 'draft';
  B.exploration = '';
  B.openInvestigations = false;
  B.reviewFocus = null;
}
function leaveWorkspace() {
  resetDesk();
  B.brief = null;
  resetGraph();
  close();
  B.s = null;
  B.trial = null;
  B.presence = [];
  B.page = 0;
  B.token = '';
  history.replaceState(null, '', '/builder.html');
}
async function home() {
  leaveWorkspace();
  history.replaceState(null, '', '/builder.html#agents');
  await loadIndex();
  showHome();
}
function showTodo() {
  clearLibrary();
  const create = creationTeams().length ? primary('create', '新建 Agent', '', 'add') : '';
  return todoPage(logoHead('待办'), create + (releaseChoices() ? btn('chooseVersion', '新建项目', 'add') : ''));
}
async function todo() {
  leaveWorkspace();
  await loadIndex();
  await showTodo();
}
// Each item opens its own release step first, so closing a dialog leaves the person beside the evidence.
async function openTodo(key) {
  const [id, act, arg, step] = JSON.parse(key);
  if (act === 'ontology') {
    history.pushState(null, '', '#ontology/' + encodeURIComponent(arg));
    await centerRoute();
    return landOn('requests');
  }
  await open(id, act === 'step' ? Number(arg) : step ?? undefined);
  if (!B.s || act === 'step') return;
  if (act === 'validate') $('details.xr-archive')?.setAttribute('open', '');
  await B.handlers[act]?.(arg);
}
// A panel names its place. Go to the first row that is still open there, or to the panel itself.
function landOn(place) {
  const panel = [...document.querySelectorAll('[data-place]')].find(el => el.dataset.place === place);
  if (!panel) return toast('这一项已经处理完，或已由其他人更新');
  const target = panel.querySelector('[data-state=open]') || panel;
  target.tabIndex = -1;
  target.classList.add('landed');
  target.focus({ preventScroll: true });
  target.scrollIntoView({ block: 'center' });
}
async function open(id, n) {
  resetDesk();
  B.brief = null;
  resetGraph();
  const row = B.index.agents.find(a => a.id === id);
  if (row?.tracking || row?.learning) {
    B.s = null;
    if (await followStudy(row, logoHead('Agent 学习'), () => run(() => open(id, n)))) return;
  }
  B.s = await fetchData('detail', { id });
  const route = location.hash.match(/^#(?:chat\/draft|work\/chat)(?:\/(.*))?$/);
  if (route && B.s.canConverse) {
    const [, session = '', focus = ''] = (route[1] || '').match(/^([^/]*)(?:\/(.*))?$/);
    B.nextConversation = session === 'try' ? {trialOf: focus} : {thread: session};
  }
  const focus = location.hash.startsWith('#work/') ? decodeURIComponent(location.hash.slice(6)) : '';
  const report = B.s.decisionReports?.find(v => v.current && 'benchmark/' + v.id === focus);
  if (report) n = 4;
  if (focus === 'knowledge' || focus === 'overview') n = focus;
  if (focus === 'discoveries' || focus.startsWith('discoveries/')) {
    n = 1;
    B.openInvestigations = true;
    B.exploration = focus.slice('discoveries/'.length);
  }
  const routeMatch = /^review(?:\/(pages|population|decisions)(?:\/(.+))?)?$/.exec(focus);
  if (routeMatch) {
    n = 4;
    const [, tab, value] = routeMatch;
    const requested = new URLSearchParams(location.search).get('trial');
    const key = B.s.attempts.find(x => x.id===requested && x.agentRun)?.id;
    B.reviewFocus = {tab, key, missing: !!requested&&!key, target: tab==='pages' ? {side:'gold',page:Number(value)} : value};
  }
  const [target, element] = focus.split('/element/');
  if (target && Object.hasOwn(B.s.items, target)) {
    B.mapTarget = target;
    B.mapElement = element;
    n = 2;
  }
  B.tab = 'map';
  const runsRoute = /^runs(?:\/([a-z0-9-]+))?$/.exec(focus);
  if (runsRoute && B.s.runtime) n = 3;
  B.selected = runsRoute?.[1] || '';
  B.query = '';
  B.listFilter = 'all';
  B.trial = null;
  B.page = 0;
  B.token = '';
  B.presence = [];
  B.focus = '';
  await go(n ?? (B.s.status === 'published' ? 5 : B.s.gates.steps[1].view === 'open' ? 1 : 0));
  if (report) await openReport(report.id);
  await presence();
}
function conversationRoute(target) {
  if (!target || !location.hash.startsWith('#chat/')) return false;
  const version = location.hash.split('/')[1];
  return version === 'draft' || version.startsWith('checkpoint-') ? B.index.agents.some(a => a.id === target) :
    [...B.index.releases,...(B.index.previews||[])].some(a => a.id === target && a.version === version);
}
function chat(target) {
  if (location.hash.startsWith('#chat/draft')) return open(target);
  close();
  resetDesk();
  resetGraph();
  B.s = null;
  B.brief = null;
  return openChat(target, logoHead('工作台'));
}
async function centerRoute() {
  const route = location.hash.split('/')[0];
  if (!['', '#agents', '#knowledge', '#ontology', '#projects'].includes(route)) return false;
  resetDesk();
  resetGraph();
  close();
  B.s = null;
  clearLibrary();
  if (!route) await showTodo();
  else if (route === '#agents') showHome();
  else if (route === '#projects') projects(logoHead('我的项目'));
  else if (route === '#ontology') await ontologyRoute(logoHead('本体中心'));
  else await libraryRoute(logoHead('知识中心'));
  return true;
}
async function boot(info) {
  B.projects = info.projects || [];
  B.hasProjects = !!B.projects.length;
  if (info.demoUser) {
    location.replace('/');
    return;
  }
  await loadIndex();
  const target = destination('agent');
  if (target) {
    if (conversationRoute(target)) return chat(target);
    if (B.index.agents.some((a) => a.id === target)) return open(target);
    history.replaceState(null, '', '/builder.html');
    showHome();
    const releases = B.index.releases.filter((a) => a.id === target && a.ontology && !a.wikiUpdate?.mustReview);
    if (releases.length) {
      const buttons = releases.map((r) => primary('use', r.name + ' · v' + r.version, target + '|' + r.version));
      modal('选择已发布的版本', `<div class="vstack">${buttons.join('')}</div>`, 'small-dialog');
    } else modal('无法打开指定 Agent', notice('Agent 不可用或当前账号没有访问权限。', 'amber'), 'small-dialog');
    return;
  }
  if (await centerRoute() || openSameRelease()) return;
  const [id, p] = location.hash.slice(1).split('/');
  if (id && B.index.agents.some((a) => a.id === id)) await open(id, p ? Number(p) : undefined);
  else {
    history.replaceState(null, '', location.pathname);
    await showTodo();
  }
}
const taskText = (k) =>
  space().items[k]?.title ||
  space().issues[k]?.label ||
  space().sessions?.[k]?.subject ||
  space()
    .groups.flatMap((g) => g.study?.suggestions || [])
    .find((x) => x.id === k)?.title ||
  space().gates.steps.find((step) => step.key === k)?.title ||
  '归档任务';
async function edition(arg) {
  const [id, version] = arg.split('|');
  const r = await fetchData('edition', { id, version });
  const items = Object.values(r.items);
  const name = (k) => items.find((x) => x.key === k)?.title || '';
  const detail = (v) =>
    [
      v.start ? name(v.start) + ' → ' + name(v.target) : name(v.target),
      v.options?.find(([k]) => k === v.value)?.[1],
      v.properties?.map((p) => p.label + (p.unit ? '（' + p.unit + '）' : '')).join('、'),
      v.body,
    ]
      .filter(Boolean)
      .join(' · ');
  modal(
    '定版记录 · v' + r.version,
    notice(
      '定版于 r' + r.rev + ' · ' + r.team + ' · ' + date(r.release.time) + '。只读，后续草稿不影响这一版。',
      'green',
      'lock'
    ) +
      `<h2>${e(r.name)}</h2><p>${e(r.contract.deliver)}</p><small>${e(r.contract.boundary)}</small>
  ${versionStrip(r.ontologyLock)}
  <h3>放行依据</h3>
  ${line('score', '交付稿 ' + r.delivery.score + ' 分　·　本体 ' + r.ontology.score + ' 分', r.witness.by + ' 签认 · ' + r.witness.why, '', 'green')}
  ${line('send', r.submission.by + ' 送审', r.submission.why)}
  ${line('check', r.approval.by + ' 审核', r.approval.why)}
  ${line('play', r.release.by + ' 发布', r.release.why)}
  <details><summary>合入的修改 · ${r.changes.length}</summary>
  ${r.changes.map((c) => line(c.interview ? 'interview' : 'edit', c.title, c.by + ' 提交，' + c.checked + ' 复核 · ' + c.why)).join('')}</details>
  <details><summary>定版定义 · ${items.length}</summary>
  ${items.map((v) => line(v.kind === 'function' ? 'fn' : 'cube', v.title, detail(v), pill(B.index.types[v.kind] || '计算选项'))).join('')}</details>
  <small class="hash">版本摘要　${e(r.release.hash)}</small>`,
    'wide-dialog'
  );
}
function right() {
  const s = space(),
    g = s.gates;
  const step = g.steps[g.step];
  const done = s.status === 'published';
  const needed = step.missing[0];
  const tasks = myAssignments(s);
  const amendments = canEdit()
    ? Object.values(s.issues).filter((i) => i.status === 'amending')
    : [];
  const changes = Object.values(s.changes).filter((c) => canEdit() && c.status === 'pending');
  return `<aside class="side"><section class="card next-card">
 <div class="headrow"><b>发布进度</b>${pill(g.label, done ? 'green' : g.step === 3 && g.unresolved ? 'amber' : 'blue')}</div>
 <h3>${done ? '当前版本已开放' : e(needed)}</h3>
 <p>${done ? '新项目可选用这一版。历史项目继续使用各自选定的版本。' : '你可以自行完成，也可以分配给团队中的其他开发者。'}</p>
 ${g.step !== B.step ? primary('step', '处理待办', g.step) : link('close', '回到工作区')}
 </section>
 ${
   tasks.length || changes.length || amendments.length
     ? `<section class="card side-box"><b>我的待办</b>${amendments.length ? link('step', '复核 ' + amendments.length + ' 条预期更正', 3) : ''}${changes.length ? link('reviews', '复核 ' + changes.length + ' 项修改') : ''}${tasks
         .slice(0, 4)
         .map((key) => link('task-go', cut(taskText(key), 21), key))
         .join('')}</section>`
     : ''
 }
 <section class="card side-box"><div class="headrow"><b>团队动态</b>${link('team', '全部')}</div><div class="feed">
 ${s.history
   .slice(0, 4)
   .map(
     (h, i) =>
       `<div>${avatar(h.actor, i)}<div><b>${e(h.actor)}</b><small>${date(h.time)}</small><p>${e(cut(h.event, 56))}</p></div></div>`
   )
   .join('')}</div>
 ${s.notes.length ? notice(cut(s.notes.at(-1).by + ' · ' + s.notes.at(-1).why, 85), 'blue', 'chat') : ''}
 ${canEdit() ? btn('note', '给同事留言', 'chat', 'wide') : ''}</section></aside>`;
}
function showPresence() {
  if (!$('#presence')) return;
  const names = B.presence.map((x) => x.actor);
  $('#presence').innerHTML = names.length
    ? `<span>${names
        .slice(0, 4)
        .map((v, i) => avatar(v, i))
        .join('')}</span> ${names.length} 人在线`
    : ic('user') + ' 团队';
}
async function go(step, keep = false) {
  close();
  let s = space();
  if (!s) return;
  B.library = step === 'knowledge';
  B.overview = step === 'overview';
  if (B.library || B.overview) step = 1;
  step = Number.isInteger(step) && step >= 0 && step <= 5 ? step : s.gates.step;
  const validation = step === 4;
  if (validation !== s.validationView && (s.sealedCount || s.decisionReports?.length)) {
    const scoped = await fetchData('detail', validation ? { section: 'validation' } : {});
    if (s !== space()) return;
    s = B.s = scoped;
  }
  const historyView = step === 3 && s.runtime;
  if (historyView) {
    await readHistory();
    if (space()?.id !== s.id) return;
    s = space();
  }
  const g = s.gates;
  const same = B.step === step;
  const scroll = keep && same ? window.scrollY : 0;
  if (step === 3) B.workPane = 'runs';
  else if (step < 2 && (!s.canConverse || step === 0)) B.workPane = 'learn';
  else if (step === 1 && !keep) B.workPane = 'draft';
  if (B.openInvestigations) { B.workPane = 'discoveries'; B.openInvestigations = false; }
  B.step = step;
  const r = g.steps[step];
  const url = '/?agent=' + encodeURIComponent(s.id) + '#work' + (historyView ? historyPath() : B.overview ? '/overview' : B.library ? '/knowledge' : '');
  if (location.pathname + location.search + location.hash !== url) history.replaceState(null, '', url);
  document.title = `${s.name} · 工作台 · Ko-wiki`;
  const redirect = !historyView && !['open', 'preview'].includes(r.view);
  if (r.view === 'preview') B.tab = 'map';
  const pane = step === 2 && !redirect && s.connector;
  const isGraph = pane && B.tab === 'map';
  const desk = !B.library && !B.overview && s.canConverse && !redirect && [0,1,3].includes(step);
  if (!desk) parkChat();
  suspendGraph();
  const blocked = `<div class="card pad">${notice(g.steps[g.step].missing[0] || '请核对发布条件。', 'amber', 'lock')}
    <div class="actions">${primary('step', g.steps[g.step].title, g.step)}</div></div>`;
  const review = validation && s.runtime && Object.values(s.items).some(it=>it.kind==='decision');
  const assessment = validation ? assessmentOverview() + benchmarkPanel() : '';
  const runContent = () => B.workPane === 'verify' ? verificationInput() : records(trial, incidentRows);
  const existing = B.overview ? overviewPage(s) : B.library ? knowledgeLibrary(s) : desk ? '<div id="desk-host"></div>' : historyView ? runContent() : redirect
    ? assessment + blocked + (r.view === 'archived' ? archivedReport() : '')
    : (pane || step < 2 ? '' : `<div class="top-title"><h1>${validation ? '评测' : e(r.title)}</h1>${r.done ? pill('已完成', 'green') : ''}</div>`) +
      assessment + (validation ? draftChecks() : '') + surfaces[step]();
  const body = review ? executionShell() +
    `<details class="xr-archive" ${s.attempts.some(t=>t.agentRun)?'':'open'}><summary>能力指标、历史回放与独立验收</summary>${existing}</details>` : existing;
  swapCanvas({
    s, header: logoHead(), body,
    layout: desk ? 'desk-stage' : isGraph ? 'map-stage' : pane ? 'review-stage' : step < 2 ? 'job-stage' : '',
    draft: B.localDraft?.id === s.id,
    locked: s.status !== 'draft' && step !== 5 && !isGraph,
  });
  if (desk) {
    const target = B.nextConversation;
    B.nextConversation = null;
    await mountDesk(B.workPane, deskPanel(B.workPane, runContent), target);
  }
  showPresence();
  if (review) {
    const focus = B.reviewFocus;
    B.reviewFocus = null;
    await mountExecution(focus || {});
  }
  if (isGraph) await mountKnowledge();
  else if (B.overview) await mountOverview(s);
  else if (B.library) await mountInventory(s);
  else if (!redirect && !B.library) await hydrate();
  window.scrollTo(0, scroll);
  mountTalk();
}
B.go = go;
B.showDesk = (pane, target = null) => {
  B.workPane = pane;
  B.nextConversation = target;
  if (pane === 'runs') B.selected = '';
  return go(pane === 'runs' ? 3 : 1, true);
};
async function presence() {
  if (!B.s || document.hidden) return;
  const s = B.s;
  try {
    const info = await fetchData('activity', { step: B.step });
    if (s !== B.s || !$('#presence')) return;
    B.presence = info.presence;
    showPresence();
    if (info.rev > s.rev && $('#changed')) {
      $('#changed').innerHTML =
        `<div class="draft-note">${ic('refresh')} 有同事更新至 r${info.rev}。当前填写不会自动替换。${link('reload', '读取新版')}</div>`;
    }
  } catch (err) {
    if (err.status === 403 && $('#changed'))
      $('#changed').innerHTML = notice('团队授权已变更，请重新登录。', 'amber');
  }
}
function checklist() {
  const g = space().gates;
  modal(
    '进度与待办',
    right() +
      `<div class="checklist"><h3>发布检查清单</h3>${g.steps.map((v, i) => line(v.done ? 'check' : icons[i], v.title, v.done ? v.criterion : v.missing.join('。'), checklistLink(space(), v, i), v.done ? 'green' : i === g.step ? 'amber' : 'gray')).join('')}</div>`,
    'progress-drawer'
  );
}
function team() {
  const s = space();
  modal(
    '团队协作',
    `<h3>团队开发者</h3><div class="team">${s.members
      .map((m, i) => {
        const online = B.presence.find((t) => t.actor === m.name);
        return `<div class="person-row">${avatar(m.name, i)}<b>${e(m.name)}</b><small>${e(B.index.roles[m.role])}</small>${online ? pill(s.gates.steps[online.step]?.title || '在线', 'green') : ''}</div>`;
      })
      .join('')}</div><h3>分工</h3>${
      Object.entries(s.tasks)
        .map(([k, v]) => line('user', v.name + ' · ' + taskText(k), v.why || v.by + ' 分配', who(k)))
        .join('') || '<p>可在每一步或单条定义旁分配任务。其他开发者可并行处理不同条目。</p>'
    }
 <h3>协作留言</h3>${
   s.notes
     .slice()
     .reverse()
     .map((n) => line('chat', n.by + ' · ' + date(n.time), n.why, link('step', '查看工作项', n.step)))
     .join('') || '<p>还没有留言。</p>'
 }
 ${canEdit() ? btn('note', '给同事留言', 'chat') : ''}
 <h3>修订记录</h3>${s.history.map((h) => line('history', 'r' + h.rev + '　' + h.actor + ' · ' + date(h.time), h.event, '', 'gray')).join('')}`
  );
}
function openSameRelease() {
  const [op, id, version, hash] = location.hash.slice(1).split('/');
  if (op !== 'use') return false;
  leaveWorkspace();
  showHome();
  // A project grant alone cannot authorize starting another run of this Agent.
  const original = B.index.releases.find(
    (r) => r.id === id && r.version === version && r.hash === hash && r.ontology && r.mode === 'grow'
  );
  if (original?.wikiUpdate?.mustReview)
    modal('当前规范须复核', notice('维护者已暂停沿用旧知识。请确认新版本后另建项目，原工作稿保持不变。', 'amber'));
  else if (original) newProject(id + '|' + version, true);
  else modal('无法沿用原版本', notice('原发布版本不可用或当前账号未获该团队授权。原工作稿保持不变。', 'amber'));
  return true;
}
function newProject(key, sameRelease = false, trial = null) {
  const [id, version] = key.split('|');
  const r = trial || B.index.releases.find((a) => a.id === id && a.version === version);
  if (!r || r.wikiUpdate?.mustReview) throw Error('该版本暂不可用，请核对知识更新或团队授权');
  const layouts = new Map();
  for (const entry of r.intake) {
    const key = entry.layout || 1;
    layouts.set(key, [...(layouts.get(key) || []), entry.sheets.join('、')]);
  }
  const expected = [...layouts.values()].map((set) => set.join(' ＋ ')).join(' 或 ');
  modal(
    trial ? '用当前草稿试做' : sameRelease ? '沿用同一版本另建工作稿' : '用已发布版本新建项目',
    form(
      'use',
      hidden('id', id) +
        hidden('version', version) +
        (trial ? hidden('trialRev', trial.rev) : '') +
        notice(r.name + ' v' + version + '　' + r.contract.boundary) +
        (r.wikiVersion ? notice('本项目沿用知识 K' + r.wikiVersion + '。运行时按你的权限查证条款。本次输入仅保存到项目。', 'green', 'book') : '') +
        (sameRelease ? notice('请选齐新工作稿的全部输入。原稿的资料、修订和手工编辑会留在原项目。') : '') +
        (trial
          ? notice('仅供演练。dsh Flash 将读取本次资料及草稿生成工作稿。不会发布，也不会作为独立验收。', 'amber')
          : r.mode === 'grow'
          ? notice('本次输入和已发布定义将交给 dsh Flash 生成工作稿。请核对资料使用范围。', 'blue', 'lock')
          : '') +
        input('name', '工作稿名称', '', '项目名称', 'maxlength="96" required') +
        input(
          'scope',
          r.mode === 'grow' ? '本次项目范围' : '输入中的' + (r.intake[0]?.scope || '范围标识'),
          '',
          r.mode === 'grow' ? '填写项目或批次名称' : '逐字匹配本项目'
        ) +
        (!trial && r.mode==='grow' && r.canConverse
          ? '<label class="tick"><input type="checkbox" name="investigate" checked><span>生成后允许 Flash 自主调查本次输入和工作稿。结果仅自己可见，另计模型调用。</span></label>' : '') +
        catalogChoice(r) +
        (r.mode === 'grow' ? projectFields(r.requiredFormats) : `<label class="field"><span>选择全部输入表</span><input type="file" required multiple name="files" accept=".xlsx,.csv"></label>
  <small>按工作表名称识别，请提供一套完整输入。<br>${e(expected)}</small>
  <details><summary>核对列名与单位</summary>${r.intake.map((t) => line('form', t.sheets.join('、'), [...new Set([t.scope, ...t.fields])].filter(Boolean).join('、'))).join('')}</details>`),
      r.mode === 'grow' ? '用 Flash 生成并进入工作台' : '生成并进入工作台',
      btn('close', '取消')
    )
  );
}
export function clearWorkspace() {
  clearLibrary();
  clearOntologies();
  B.projects = [];
  resetDesk();
  B.brief = null;
  resetGraph();
  clearTimeout(B.pendingNavigation);
  B.s = null;
  mountTalk();
  B.index = null;
  B.trial = null;
  B.drafts = {};
  B.localDraft = null;
  B.change = null;
  B.report = null;
  B.criteria = null;
  B.reportPending = [];
  B.reportSources = [];
  B.reportId = null;
  B.presence = [];
}
handlers({
  chooseVersion,
  directoryTrace: openDirectoryTrace,
  localLayerReview: localReport,
  home,
  todo,
  todoGo: openTodo,
  open,
  edition,
  brief: openBrief,
  workContext: () => switchContext({projects:B.projects,index:B.index,agent:B.s.id,
    extra:btn('directoryTrace', '打开作业目录', 'ppt')}),
  library: async place => {
    await go('knowledge');
    if (place) landOn(place);
  },
  overview: () => go('overview'),
  workPane: (pane) => B.showDesk(pane),
  draftEvidence: () => {
    if (B.parked) B.parked.tab = 'evidence';
    return B.showDesk('draft');
  },
  step: (value) => (Number(value) === 2 ? toGraph() : go(Number(value))),
  gates: checklist,
  team,
  use: (key) => newProject(key),
  useTrial: () => newProject(B.s.id + '|' + B.s.version, false, B.s),
  ...accountActions,
  login: accountActions.account,
  create: async () => {
    const teams = creationTeams();
    const options = B.index.growthTeams?.length ? await ontologyOptions() : [];
    const first = B.index.growthTeams?.[0] || teams[0];
    modal(
      '从零开始构建',
      form(
        'create',
        notice('新 Agent 初始没有业务定义。资料和变更只对本团队的授权成员开放。') +
          input('name', 'Agent 名称', '', '例如，项目评审助手', 'required maxlength="64"') +
          select(
            'team',
            '协作团队',
            teams.map((t) => [t, t]),
            first
          ) +
          (modePicker() || notice('本团队使用已接入的交付组件构建。如需从零学习，请联系管理员启用 dsh Flash。')) +
          (options.length ? `<div id="create-ontology">${ontologySelect(options, first)}</div>` : ''),
        '开始构建'
      ),
      'small-dialog'
    );
    B.ontologyOptions = options;
  },
  note: () =>
    modal(
      '给同事留言',
      form(
        'intention',
        hidden('op', 'note') +
          hidden('step', B.step) +
          area('why', '补充说明', '', '简要说明待核项或建议的下一步。不要填入独立验收答案。'),
        '发送到团队记录'
      ),
      'small-dialog'
    ),
  'task-go': (key) => {
    if (B.s.items[key] && !['option', 'guidance'].includes(B.s.items[key].kind)) return toGraph(key);
    const pos = space().gates.steps.findIndex((step) => step.key === key);
    if (pos !== -1) return key === 'definition' ? toGraph() : go(pos);
    if (B.s.issues[key]) return go(3);
    if (B.s.sessions?.[key]) return toGraph(B.s.sessions[key].target);
    B.tab = B.s.items[key] ? 'definition' : 'hints';
    B.focus = key;
    B.listFilter = 'all';
    B.query = '';
    return go(2);
  },
  reviews: () => {
    B.tab = 'changes';
    return go(2);
  },
});
forms({
  ...accountForms,
  create: async ({ontology, ...data}) => {
    if (data.mode === 'grow' && !B.index.growthTeams.includes(data.team))
      throw Error('所选团队未开通 dsh Flash，请联系管理员或选择已开通团队');
    const result = await send({ op: 'create', ...data, ...(data.mode === 'grow' ? {runtime:'ko-agent/1', ...ontologyChoice(ontology)} : {}) });
    close();
    await open(result.id);
  },
  use: async (data, f) => {
    const { id, version, name, scope } = data;
    const files = [...f.elements.files.files, ...selectedFiles(f.elements.projectFolder?.files || [])];
    if (!files.length) throw Error('请选择本次项目的文件或目录');
    progress('正在登记项目输入，生成可编辑工作稿…');
    const options = await projectOptions(data, f);
    const inputs = await inputRows(files);
    const start = data.trialRev ? { op: 'useTrial', rev: Number(data.trialRev) } : { op: 'use', version };
    const result = await withChatWait(send({ ...start, id, name, scope, inputs, catalogDigest:data.catalogDigest,
      investigate:!!data.investigate, ...options }));
    location.assign('/?project=' + encodeURIComponent(result.project) + '#work');
  },
});
setInterval(() => {
  if (!B.busy) presence();
}, 6000);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) presence();
});
mountCatalogs(home);
export function start(info) {
  return run(() => boot(info).catch(connectionError));
}

function followLocation() {
  if (B.busy) {
    clearTimeout(B.pendingNavigation);
    B.pendingNavigation = setTimeout(followLocation, 80);
    return;
  }
  run(async () => {
    if (!B.index) return;
    if (location.hash === '#work' && space()) return;
    const target = destination('agent');
    if (target && (location.hash.startsWith('#chat/') || location.hash.startsWith('#work'))) {
      if (!B.index.agents.some(a => a.id === target)) await loadIndex();
      if (conversationRoute(target)) return chat(target);
      if (/^#work(\/|$)/.test(location.hash) && B.index.agents.some(a => a.id === target)) return open(target);
    }
    const [id, n] = location.hash.slice(1).split('/');
    await loadIndex();
    if (await centerRoute() || openSameRelease()) return;
    if (!B.index.agents.some((a) => a.id === id)) return home();
    await open(id, n === undefined ? undefined : Number(n));
  });
}
window.addEventListener('hashchange', followLocation);
