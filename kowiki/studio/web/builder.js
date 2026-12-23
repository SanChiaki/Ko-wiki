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
  expert,
  reviewer,
  mine,
  role,
  who,
  handlers,
  forms,
  run,
  fetchData,
  send,
  laboratory,
  file64,
  progress,
} from './build-base.js';
import { contract, materials } from './build-study.js';
import { resetGraph, suspendGraph, toGraph } from './build-graph.js';
import { knowledge, mountKnowledge } from './build-knowledge.js';
import { trial, acceptance, release, hydrate } from './build-verification.js';

import { growthContract, learning, modePicker, growthPicker, growthStages } from './build-growth.js';
const steps = [contract, materials, knowledge, trial, acceptance, release];
const taskKeys = ['scope', 'sources', 'definition', 'trial', 'validation', 'release'];
const icons = ['target', 'project', 'cube', 'ppt', 'score', 'lock'];
const roleWords = {
  expert: '业务专家',
  reviewer: '验收与审核',
  publisher: '发布负责人',
  author: '方案使用人',
};
const logo = `<a class="brand" href="/builder.html"><img src="/mark.svg" alt="">Ko-wiki <span>Studio</span></a>`;
const avatar = (name, index = 0) =>
  `<span title="${e(name)}" class="avatar v${index % 4}">${e(name.slice(-1))}</span>`;
function logoHead() {
  const s = B.s;
  const revision = s?.history[0];
  return `<header class="${s ? 'build-head' : ''}">
  ${logo}<span class="slash">/</span>
  ${
    s
      ? `<button class="crumb" data-act="home">Agent 中心</button><span class="slash">/</span>
    <div class="build-name"><b class="crumb name" title="${e(s.name)}">${e(s.name)}</b>
      <small class="stamp" title="${e(revision.actor + ' 更新于 ' + date(revision.time))}">v${e(s.version)} · r${s.rev}${B.index.lab ? ' · 合成演练' : ''}</small></div>
    ${stepPicker()}
    <div class="push"></div>
    <div class="quick-tools">
      ${btn('how', '怎么做', 'guide', 'slim plain')}
      ${who(taskKeys[B.step], '分工')}
      <button class="ib" data-act="note" aria-label="给同事留言" title="给同事留言" ${expert() || reviewer() ? '' : 'hidden'}>${ic('chat', 17)}</button>
      <button class="online" data-act="team" id="presence" title="团队与协作留言" aria-label="查看团队协作">${ic('user')} 协作</button>
      <button class="status-trigger" data-act="gates" aria-label="${e(s.gates.label)}，查看发布条件、任务和动态" title="查看发布条件、任务和动态">${ic('history', 16)}<span>${e(s.gates.label)}</span>${todoBadge()}</button>
    </div>`
      : `<b class="crumb">Agent 中心</b>${B.index.lab ? pill('合成演练', 'amber') : ''}<div class="push"></div>`
  }
  <button class="person" data-act="login" aria-label="${e(mine())}，切换身份">${avatar(mine())}<span>${e(mine())}<small>${e(B.index.roles[role()])}</small></span>${ic('down', 15)}</button></header>`;
}
function stepPicker() {
  if (space().mode === 'grow') return growthPicker();
  const g = space().gates;
  const title = g.steps[B.step].title;
  return `<button class="step-trigger" data-current="${B.step}" data-act="steps" aria-haspopup="dialog" aria-label="构建步骤，当前${e(title)}，已完成 ${g.done} / 6 步">
    <span class="step-caption"><small>0${B.step + 1}</small><b>${e(title)}</b>${ic('down', 15)}</span>
    <span class="mini-steps" aria-hidden="true">${g.steps.map((r, i) => `<i class="${r.done ? 'done' : i === g.step ? 'now' : ''} ${i === B.step ? 'picked' : ''}"></i>`).join('')}</span></button>`;
}
function stepList() {
  const s = space(),
    g = s.gates;
  const choices = g.steps
    .map((r, i) => {
      const current = i === B.step;
      let word = r.done ? '已完成' : i === g.step ? '待处理' : '未开始';
      if (!r.done && i === 4 && s.validation && !g.validation) word = '需重新验收';
      if (!r.done && i === 3 && s.attempts.length && !g.trial) word = '需重新试做';
      return `<button class="step ${r.done ? 'done' : ''}" data-act="step" data-arg="${i}" aria-current="${current ? 'step' : 'false'}">
      <span class="step-no">${r.done ? ic('check', 15) : '0' + (i + 1)}</span><span><b>${e(r.title)}</b>
        <small>${e((!r.done && i === g.step && r.missing[0]) || r.criterion)}</small></span>
      ${pill(word, r.done ? 'green' : i === g.step ? 'blue' : 'gray')}</button>`;
    })
    .join('');
  modal(
    '构建步骤',
    `<div class="step-progress"><strong>已完成 ${g.done} / 6 步</strong>${link('gates', '查看待办与发布条件')}</div>
     <nav class="steps" aria-label="构建步骤">${choices}</nav>
     <div class="actions footer">
     ${small('how', '怎么做', '', 'guide')}${who(taskKeys[B.step], '分配这一步')}${small('team', '团队协作', '', 'user')}
     ${expert() || reviewer() ? small('note', '留言', '', 'chat') : ''}${small('home', 'Agent 中心', '', 'back')}</div>`,
    'step-drawer'
  );
}
function todoBadge() {
  const s = space();
  const n =
    Object.entries(s.tasks).filter(([k, v]) => v.name === mine() && taskOpen(k)).length +
    Object.values(s.changes).filter(
      (c) =>
        (expert() || reviewer()) &&
        c.status === 'pending' &&
        c.by !== mine() &&
        !c.interview?.contributors?.includes(mine())
    ).length +
    Object.values(s.issues).filter(
      (i) => expert() && i.status === 'amending' && i.amendments.at(-1).by !== mine()
    ).length;
  return n ? `<i aria-label="${n} 项待办">${n}</i>` : '';
}

function loginPanel() {
  const auth = form(
    'login',
    input('token', '个人凭证', '', '粘贴个人访问凭证', 'type="password" required autocomplete="off"'),
    '进入工作区'
  );
  const actors = Object.entries(B.labUsers)
    .map(
      ([name, r], i) =>
        `<button class="person-row" data-act="lab" data-arg="${e(name)}">${avatar(name, i)}<span>${e(name)}</span><small>${e(roleWords[r])}</small>${ic('next', 16)}</button>`
    )
    .join('');
  return actors
    ? `<p>这是本机合成演练。所有账号和审批均为模拟，请只使用合成资料。</p><div class="people-picker">${actors}</div>`
    : auth;
}
function login(message = '') {
  resetGraph();
  B.s = null;
  B.index = null;
  $('#root').innerHTML = `<header>${logo}</header><main class="landing"><section class="intro">
 <div class="eyebrow">KO-WIKI STUDIO</div><h1>从业务经验到<br>可验证的 Agent</h1>
 <p>把产品资料、历史案例和专家判断连到交付件上。先试做，和同事一起核对，再向团队发布。</p>
 <div class="journey">${['定义任务', '学习与试做', '验证能力', '发布版本'].map((x, i) => `<span>${ic(icons[i])}${x}</span>`).join('')}</div>
 </section><article class="card signin"><h2>${Object.keys(B.labUsers).length ? '选择演练身份' : '登录团队空间'}</h2>${message ? notice(message, 'amber') : ''}${loginPanel()}</article></main>`;
}
async function loadIndex() {
  B.index = await fetchData('list');
}
const caption = (s) =>
  ({ review: '审核中', draft: '构建中', published: '已发布', approved: '待发布' })[s.status];
function showHome() {
  const s = B.index;
  const use = role() === 'author';
  const agents = s.agents;
  const releases = s.releases;
  const create = role() === 'expert' ? primary('create', '新建 Agent', '', 'add') : '';
  const card = (
    a
  ) => `<article class="card agent-card"><div class="headrow">${iconTile('cube')}${pill(caption(a), a.status === 'published' ? 'green' : 'blue')}</div><h2>${e(a.name)}</h2>
 <small>${e(a.team)}　·　v${e(a.version)}　·　r${a.rev}</small><div class="actions between"><small>${e(a.actor)} 更新于 ${date(a.time)}</small>${link('open', a.status === 'published' ? '查看发布' : '进入向导', a.id, 'arrow')}</div></article>`;
  const releaseCard = (
    a
  ) => `<article class="card agent-card"><div class="headrow">${iconTile('play', 'green')}${pill('v' + a.version, 'green')}</div><h2>${e(a.name)}</h2><p>${e(a.contract.deliver)}</p>
 <small>${e(a.contract.boundary)}</small>${versionStrip(a.ontology, '引用本体')}<div class="actions between"><small>${e(a.team)} · ${date(a.time)}</small>${use ? (a.ontology ? primary('use', '新建工作稿', a.id + '|' + a.version, 'add') : pill('历史版，请重新发布', 'amber')) : link('edition', '查看定版记录', a.id + '|' + a.version)}</div></article>`;
  $('#root').innerHTML =
    logoHead() +
    `<main class="center">
 <div class="welcome"><div><div class="eyebrow">${use ? '使用 AGENT' : '开发 AGENT'}</div><h1>${use ? '选择已发布的版本' : '团队构建空间'}</h1>
 <p>${use ? '按版本创建项目，已有项目保持原来的本体和函数。' : '从交付目标出发，与同事一起整理知识、验证结果、发布版本。'}</p></div>
 <div class="actions">${use ? '<a class="btn" href="/">已有项目</a>' : ''}${create}${ico('home', 'refresh', '刷新')}</div></div>
 ${!s.teams.length ? notice('当前凭证没有团队权限。请让工作区管理员将个人账号加入同一团队。', 'amber') : ''}
 ${s.lab ? notice('本机演练与正式版本分开保存。可开多个标签页，分别选择不同的演练身份。', 'blue', 'info') : ''}
 ${!use ? `<div class="section-title"><h2>开发中的 Agent <span class="count">${agents.length}</span></h2></div><section class="card-grid">${agents.map(card).join('') || `<div class="card start-card">${iconTile('stack')}<h2>${create ? '从空白定义开始' : '等待团队创建 Agent'}</h2><p>${create ? '先写清使用者和要交付的结果。构建向导会逐步说明每一步要做什么。' : '有任务时可在这里查看进度和处理交接。'}</p>${create ? link('create', '打开构建向导', '', 'arrow') : ''}</div>`}</section>` : ''}
 ${releases.length || use ? `<div class="section-title"><h2>开放给团队的版本 <span class="count">${releases.length}</span></h2></div><section class="card-grid">${releases.map(releaseCard).join('') || '<p class="muted">团队还没有已发布版本。</p>'}</section>` : ''}
 </main>`;
}
async function home() {
  resetGraph();
  close();
  B.s = null;
  B.trial = null;
  B.presence = [];
  B.page = 0;
  B.token = '';
  history.replaceState(null, '', location.pathname);
  await loadIndex();
  showHome();
}
async function open(id, n) {
  resetGraph();
  B.s = await fetchData('detail', { id });
  B.tab = 'map';
  B.selected = '';
  B.query = '';
  B.listFilter = 'all';
  B.trial = null;
  B.page = 0;
  B.token = '';
  B.presence = [];
  B.focus = '';
  await go(n ?? B.s.gates.step);
  await presence();
}
async function boot() {
  const info = await laboratory();
  B.labUsers = info.users;
  if (!B.session) return login();
  try {
    await loadIndex();
  } catch (err) {
    delete sessionStorage.koKey;
    B.session = '';
    return login(err.message);
  }
  const [id, p] = location.hash.slice(1).split('/');
  if (id && B.index.agents.some((a) => a.id === id)) await open(id, p ? Number(p) : undefined);
  else {
    if (id) history.replaceState(null, '', location.pathname);
    showHome();
  }
}
const taskText = (k) =>
  space().items[k]?.title ||
  space().issues[k]?.label ||
  space().sessions?.[k]?.subject ||
  space()
    .groups.flatMap((g) => g.study?.suggestions || [])
    .find((x) => x.id === k)?.title ||
  space().gates.steps[taskKeys.indexOf(k)]?.title ||
  '归档任务';
function taskOpen(key) {
  const s = space();
  if (s.status !== 'draft') return false;
  const idx = taskKeys.indexOf(key);
  if (idx !== -1) return !s.gates.steps[idx].done;
  if (s.issues[key]) return s.issues[key].status !== 'closed';
  if (s.sessions?.[key]) return s.sessions[key].status === 'open';
  if (s.items[key]) return !s.gates.steps[2].done;
  return s.groups.some((g) => g.study?.suggestions.some((x) => x.id === key && !x.resolution));
}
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
  const done = g.done === 6;
  const me = role() === g.owner;
  const needed = step.missing[0];
  const tasks = Object.entries(s.tasks).filter(([k, v]) => v.name === mine() && taskOpen(k));
  const amendments = expert()
    ? Object.values(s.issues).filter((i) => i.status === 'amending' && i.amendments.at(-1).by !== mine())
    : [];
  const changes = Object.values(s.changes).filter(
    (c) =>
      (expert() || reviewer()) &&
      c.status === 'pending' &&
      c.by !== mine() &&
      !c.interview?.contributors?.includes(mine())
  );
  return `<aside class="side"><section class="card next-card">
 <div class="headrow"><b>发布进度</b>${pill(g.label, done ? 'green' : g.step === 3 && g.unresolved ? 'amber' : 'blue')}</div>
 <h3>${done ? '当前版本已开放' : e(needed)}</h3>
 <p>${done ? '新项目可选用这一版。历史项目继续使用各自选定的版本。' : `下一步由<b>${e(B.index.roles[g.owner])}</b>处理。${me ? '你可以在此完成。' : ''}`}</p>
 ${g.step !== B.step ? primary('step', '回到当前任务', g.step) : link('steps', '切换步骤')}
 </section>
 ${
   tasks.length || changes.length || amendments.length
     ? `<section class="card side-box"><b>我的待办</b>${amendments.length ? link('step', '复核 ' + amendments.length + ' 条预期更正', 3) : ''}${changes.length ? link('reviews', '复核 ' + changes.length + ' 条同事修改') : ''}${tasks
         .slice(0, 4)
         .map(([key]) => link('task-go', cut(taskText(key), 21), key))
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
 ${expert() || reviewer() ? btn('note', '给同事留言', 'chat', 'wide') : ''}</section></aside>`;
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
  const s = space();
  if (!s) return;
  const g = s.gates;
  const same = B.step === step;
  const scroll = keep && same ? window.scrollY : 0;
  B.step = step = Number.isInteger(step) && step >= 0 && step <= 5 ? step : g.step;
  const r = g.steps[step];
  history.replaceState(null, '', `#${s.id}/${step}`);
  document.title = `${r.title} · ${s.name} · Ko-wiki`;
  const draft = B.localDraft?.id === s.id;
  const redirect = step > g.step && !r.done && !(step === 3 && s.attempts.length) && step !== 5;
  const body = redirect
    ? `<div class="card pad">${notice('前一步还有事项要完成。' + g.steps[g.step].missing[0], 'amber', 'lock') + primary('step', '前往' + g.steps[g.step].title, g.step)}</div>`
    : s.mode === 'grow' && step < 2
      ? step === 0
        ? growthContract()
        : learning()
      : steps[step]();
  const pane = step === 2 && !redirect && s.connector;
  const isGraph = pane && B.tab === 'map';
  suspendGraph();
  $('#root').innerHTML =
    logoHead() +
    `<main class="stage ${isGraph ? 'map-stage' : pane ? 'review-stage' : step === 0 ? 'brief-stage' : ''}">
    <div id="changed"></div>
    ${draft ? `<div class="draft-note">已保留一份冲突草稿 ${link('draft', '查看草稿')}</div>` : ''}
    ${
      pane
        ? ''
        : `<div class="top-title"><h1>${e(r.title)}</h1>${s.mode === 'grow' && step === 1 && r.done && g.done < 4 ? pill('候选已生成', 'blue') : r.done ? pill('已完成', 'green') : ''}<span>${e(r.criterion)}</span>
       ${step !== g.step && !r.done ? link('step', '回到当前任务', g.step) : ''}</div>`
    }
    ${s.status !== 'draft' && step !== 5 && !isGraph ? notice('该版本已固定，可查看记录。若需修改，请到审核与发布查看后续操作。', 'blue', 'lock') : ''}
    ${body}
    ${r.done && step < 5 && !pane && !(s.mode === 'grow' && step === 1) ? `<div class="end-row">${primary('step', '继续 · ' + g.steps[step + 1].title, step + 1)}</div>` : ''}
    </main>`;
  showPresence();
  if (isGraph) await mountKnowledge();
  else if (!redirect) await hydrate();
  window.scrollTo(0, scroll);
}
B.go = go;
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
function how() {
  if (space().mode === 'grow') return growthStages();
  const s = space(),
    step = s.gates.steps[B.step];
  const tips = [
    [
      ['先写一件能验收的事', '用自己的话写清楚谁在什么情况下，提供哪些输入，期待得到哪份成果。'],
      ['说明不能做什么', '把需要人确认的事项、适用范围和不能代办的操作写在边界里。'],
      ['提前留出验收资料', '请另外一位同事保留至少一套未用于学习或试做的输入、参考稿和核查标准。'],
    ],
    [
      [
        '产品说明、方案包、手册和规范',
        '可以单独学习。注明版本和适用范围，同名多版本要说明各自在什么条件下适用。',
      ],
      [
        '历史项目',
        '输入与定稿放入同一项目文件夹，再选上一级目录。确认每个项目的编号和文件用途，核对后再提交。',
      ],
      [
        '查看提取结果',
        '本地提取保留原文和表头。若团队已授权，可选模型归纳。候选只提供线索，下一步决定如何使用。',
      ],
    ],
    [
      ['先选交付组件', '组件提供输入格式、初始定义、可选计算和交付模板。开始关联证据或修改后将锁定选择。'],
      [
        '逐条对照原文',
        '已有的内容选“关联已有定义”，可复用的新知识选“提炼为新定义”。一次性特例选“仅留证据”。',
      ],
      [
        '在图谱上核对',
        '选择对象类型核对属性，点击链接类型、函数或操作类型提出修改。在决策上发起 DORA 访谈，保存后可共同续答。用“项目实例”查历史摘录和试做取值。',
      ],
      [
        '写清楚，再验证',
        '修改函数定义会更新判断依据。运行方式由交付组件执行，已有选项可在“业务定义 → 计算选项”调整。改动须由未参与该项编写的人复核。',
      ],
    ],
    [
      ['试做一份完整交付件', '对照列名和单位上传本轮输入，填入表内的范围编号。请勿使用留给验收人的资料。'],
      [
        '从错误处开始',
        '点选出错的数值、文字或图形，查看依据并登记正确预期。可关联定义修改、计算方式或发起访谈。',
      ],
      [
        '回放原问题',
        '同事复核后重新确认定义，用更新后的版本试做。系统会复验当时的输入。若预期误录，请另一位专家复核更正。',
      ],
      ['确认修正', '核查所有受影响的页面，关闭问题后确认试做。待处理问题和失败的检查会阻止进入验收。'],
    ],
    [
      [
        '独立验收人接手',
        '上传独立项目输入和参考稿。验收清单支持导入或在网页编制，标准应在看生成稿之前确定。',
      ],
      [
        '核对两类结果',
        '交付稿看要素、页面对应与来源。本体看对象类型、链接类型、业务问题与行为回放。准备同一条件只变化一项的对照用例。',
      ],
      [
        '处理不确定项',
        '待判读由验收人给出依据。存在问题就回流，说明现象和范围，勿透露原答。两项都通过后签认。',
      ],
    ],
    [
      ['业务专家送审', '核对证据、合入记录和适用边界后固定当前版本。送审期间暂停修改。'],
      [
        '审核与授权分开',
        '审核人可通过或退回。退回会形成待办，须重新确认及验收。审核通过后由发布负责人开放给团队。',
      ],
      ['继续更新', '使用者从 Agent 中心选择已发布版本。后续改进请新建下一版，旧项目保持原有选版。'],
    ],
  ];
  const members = s.members.map((m) => m.role);
  const missing = ['expert', 'reviewer', 'publisher', 'author'].filter((role) => !members.includes(role));
  modal(
    '怎么做 · ' + step.title,
    notice(step.criterion, 'blue', 'target') +
      tips[B.step].map(([a, b], i) => line('check', i + 1 + '　' + a, b)).join('') +
      (missing.length
        ? notice(
            '当前团队未配置' +
              missing.map((r) => B.index.roles[r]).join('、') +
              '。请联系管理员准备相应账号。',
            'amber'
          )
        : '') +
      (step.done
        ? notice('这一步已完成。', 'green', 'check')
        : notice(step.missing.join('。') || '请先完成前置步骤。', 'amber')) +
      `<div class="actions footer">${btn('team', '查看团队分工', 'user') + btn('close', '继续操作', 'arrow', 'primary')}</div>`
  );
}
function checklist() {
  const g = space().gates;
  modal(
    '进度与待办',
    right() +
      `<div class="checklist"><h3>发布检查清单</h3><div class="headrow"><h2>${space().mode === 'grow' ? '已完成 ' + [0, 1, 1, 1, 2, 3, 4][g.done] + ' / 4 步' : '已完成 ' + g.done + ' / 6 步'}</h2>${pill(g.label, 'blue')}</div>${g.steps.map((v, i) => line(v.done ? 'check' : icons[i], v.title, v.done ? v.criterion : v.missing.join('。'), link('step', v.done ? '查看' : '去处理', i), v.done ? 'green' : i === g.step ? 'amber' : 'gray')).join('')}</div>`,
    'progress-drawer'
  );
}
function team() {
  const s = space();
  modal(
    '团队协作',
    `<h3>当前成员</h3><div class="team">${s.members
      .map((m, i) => {
        const online = B.presence.find((t) => t.actor === m.name);
        return `<div class="person-row">${avatar(m.name, i)}<b>${e(m.name)}</b><small>${e(B.index.roles[m.role])}</small>${online ? pill(s.gates.steps[online.step]?.title || '在线', 'green') : ''}</div>`;
      })
      .join('')}</div><h3>分工</h3>${
      Object.entries(s.tasks)
        .map(([k, v]) => line('user', v.name + ' · ' + taskText(k), v.why || v.by + ' 分配', who(k)))
        .join('') || '<p>可在每一步或单条定义旁分配任务。其他专家仍可并行处理不同条目。</p>'
    }
 <h3>协作留言</h3>${
   s.notes
     .slice()
     .reverse()
     .map((n) => line('chat', n.by + ' · ' + date(n.time), n.why, link('step', '查看步骤', n.step)))
     .join('') || '<p>还没有留言。</p>'
 }
 ${expert() || reviewer() ? btn('note', '给同事留言', 'chat') : ''}
 <h3>修订记录</h3>${s.history.map((h) => line('history', 'r' + h.rev + '　' + h.actor + ' · ' + date(h.time), h.event, '', 'gray')).join('')}`
  );
}
function newProject(key) {
  const [id, version] = key.split('|');
  const r = B.index.releases.find((a) => a.id === id && a.version === version);
  const layouts = new Map();
  for (const entry of r.intake) {
    const key = entry.layout || 1;
    layouts.set(key, [...(layouts.get(key) || []), entry.sheets.join('、')]);
  }
  const expected = [...layouts.values()].map((set) => set.join(' ＋ ')).join(' 或 ');
  modal(
    '用已发布版本新建项目',
    form(
      'use',
      hidden('id', id) +
        hidden('version', version) +
        notice(r.name + ' v' + version + '　' + r.contract.boundary) +
        (r.mode === 'grow'
          ? notice('本次输入和已发布定义将交给 dsh Flash 生成工作稿。请核对资料使用范围。', 'blue', 'lock')
          : '') +
        input('name', '工作稿名称', '', '项目名称', 'maxlength="96" required') +
        input(
          'scope',
          r.mode === 'grow' ? '本次项目范围' : '输入中的' + (r.intake[0]?.scope || '范围标识'),
          '',
          r.mode === 'grow' ? '填写项目或批次名称' : '逐字匹配本项目'
        ) +
        `<label class="field"><span>选择全部输入表</span><input type="file" required multiple name="files" accept=".xlsx,.csv"></label>
  <small>按工作表名称识别，请提供一套完整输入，合计不超过 24 MB。<br>${e(expected)}</small>
  <details><summary>核对列名与单位</summary>${r.intake.map((t) => line('form', t.sheets.join('、'), [...new Set([t.scope, ...t.fields])].filter(Boolean).join('、'))).join('')}</details>`,
      r.mode === 'grow' ? '用 Flash 生成并进入工作台' : '生成并进入工作台'
    )
  );
}
async function setSession(token) {
  resetGraph();
  close();
  B.session = sessionStorage.koKey = token;
  B.s = null;
  B.index = null;
  B.trial = null;
  B.localDraft = null;
  B.change = null;
  B.report = null;
  B.criteria = null;
  B.reportPending = [];
  try {
    await boot();
  } catch (err) {
    login(err.message);
  }
}
handlers({
  home,
  open,
  edition,
  how,
  steps: stepList,
  step: (value) => (Number(value) === 2 ? toGraph() : go(Number(value))),
  gates: checklist,
  team,
  use: newProject,
  login: () =>
    modal('切换身份', loginPanel() + btn('logout', '退出当前账号', 'lock', 'wide'), 'small-dialog'),
  logout: () => {
    delete sessionStorage.koKey;
    location.replace('/builder.html');
  },
  lab: async (name) => setSession((await laboratory(name)).key),
  create: () =>
    modal(
      '从零开始构建',
      form(
        'create',
        notice('新 Agent 初始没有业务定义。资料和变更只对本团队的授权成员开放。') +
          input('name', 'Agent 名称', '', '例如，项目评审助手', 'required maxlength="64"') +
          select(
            'team',
            '协作团队',
            B.index.teams.map((t) => [t, t]),
            B.index.growthTeams?.[0] || ''
          ) +
          modePicker(),
        '开始构建'
      ),
      'small-dialog'
    ),
  note: () =>
    modal(
      '给同事留言',
      form(
        'intention',
        hidden('op', 'note') +
          hidden('step', B.step) +
          area('why', '与这一步相关的补充说明', '', '简要说明待核项或建议的下一步。不要填入独立验收答案。'),
        '发送到团队记录'
      ),
      'small-dialog'
    ),
  'task-go': (key) => {
    if (B.s.items[key] && !['option', 'guidance'].includes(B.s.items[key].kind)) return toGraph(key);
    if (taskKeys.includes(key)) return key === 'definition' ? toGraph() : go(taskKeys.indexOf(key));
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
  login: ({ token }) => setSession(token.trim()),
  create: async (data) => {
    if (data.mode === 'grow' && !B.index.growthTeams.includes(data.team))
      throw Error('所选团队未开通 dsh Flash，请联系管理员或选择已开通团队');
    const result = await send({ op: 'create', ...data });
    close();
    await open(result.id);
  },
  use: async ({ id, version, name, scope }, f) => {
    progress('正在读取项目输入，生成可编辑工作稿…');
    const inputs = [];
    if (Array.from(f.elements.files.files).reduce((n, x) => n + x.size, 0) > 24 * 1024 ** 2)
      throw Error('本次输入合计超过 24 MB，请按项目范围拆分。');
    for (const x of f.elements.files.files) inputs.push({ name: x.name, data: await file64(x) });
    const result = await send({ op: 'use', id, version, name, scope, inputs });
    localStorage.koProject = result.project;
    location.assign('/#work');
  },
});
setInterval(() => {
  if (!B.busy) presence();
}, 6000);
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) presence();
});
run(boot);

function followLocation() {
  if (B.busy) {
    clearTimeout(B.pendingNavigation);
    B.pendingNavigation = setTimeout(followLocation, 80);
    return;
  }
  run(async () => {
    if (!B.session) return;
    const [id, n] = location.hash.slice(1).split('/');
    if (!id) return home();
    await loadIndex();
    if (!B.index.agents.some((a) => a.id === id)) return home();
    await open(id, n === undefined ? undefined : Number(n));
  });
}
window.addEventListener('hashchange', followLocation);
