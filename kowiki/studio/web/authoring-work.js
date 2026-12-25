import { navigation } from './workspace-shell.js';
import { addKnowledge } from './knowledge-intake.js';
import { discoveryBanner, discoveryView } from './discoveries.js';
// A workbench can show another artifact without navigating away from the Agent.
// Gates, publication permissions and the scope of validation data come from the host.
import { B, $, e, ic, cut, link, notice, space, btn, date } from './build-base.js';
import { growthContract, learning, gaps } from './build-growth.js';
import { contract, materials } from './build-study.js';

export function jobRail(s) {
  const selected = B.overview ? 'overview' : B.library ? 'knowledge' : ({2:'graph',4:'report',5:'version'})[B.step] || 'work';
  const dest = s.gates.steps[1].view !== 'open' ? 0 : 1;
  return navigation(selected, {
    overview:'data-act="overview"',
    work:`data-act="step" data-arg="${dest}"`, graph:'data-act="step" data-arg="2"',
    knowledge:'data-act="library"', report:'data-act="step" data-arg="4"',
  }, `<button data-act="step" data-arg="5" aria-current="${selected==='version'?'page':'false'}" class="job-tool" title="版本管理与发布">${ic('stack',21)}<span>版本</span></button>
    <button data-act="gates" class="job-tool" title="发布条件与协作待办">${ic('check',20)}<span>待办</span></button>`);
}

export function checklistLink(s, row, index) {
  if (s.canConverse && index === 1) {
    return s.growth?.waiting?.length
      ? link('workPane', '查看知识缺口', 'gaps')
      : link('workPane', '学习资料', 'learn');
  }
  if (s.canConverse && index === 3) return link('workPane', '团队试做', 'team');
  return link('step', row.done ? '查看' : '去处理', index);
}

export function job() {
  const s = space();
  const grow = s.mode === 'grow';
  const intake = s.gates.steps[1].view === 'open';
  const goal = grow ? growthContract() : contract();
  const saved = s.contract.deliver;
  const summary = `<details id="job-brief" class="job-section" ${B.step === 0 ? 'open' : ''}>
    <summary>${ic('target', 17)}<strong>交付目标</strong><span>${e(cut(saved, 85))}</span></summary>
    ${goal}</details>`;
  return `${s.canConverse ? '' : `<div class="job-heading"><h1>工作台</h1>${addKnowledge(s)}
    ${s.gates.canRunTrial || s.attempts.length ? btn('step', '试做与记录', 'ppt', 'slim', 3) : ''}</div>`}
    ${!intake ? `<section id="job-brief">${goal}</section>` : summary + (grow ? learning() : materials())}`;
}

export function workspaceTabs(pane, data, interview) {
  const tab = (id, icon, label, count = 0) =>
    `<button type="button" data-act="workPane" data-arg="${id}" aria-pressed="${pane === id}">
      ${ic(icon, 16)}${label}${count ? `<em>${count}</em>` : ''}</button>`;
  return `<nav class="desk-tabs" aria-label="工作台内容">
    ${tab('draft', interview ? 'interview' : 'ppt', interview ? '当前访谈' : '工作稿')}
    ${tab('learn', 'book', '学习资料')}
    ${tab('discoveries', 'spark', '调查发现', space()?.investigations?.at(-1)?.findings.length || 0)}
    ${tab('gaps', 'chat', '知识缺口', data.waiting + (space()?.assessmentQuestions?.length || 0))}
    ${tab('team', 'history', '试做记录')}
    ${addKnowledge(space(),'ki-add')}
  </nav>`;
}

function personalRows(threads) {
  return threads.map(r =>
    `<button class="desk-recent" data-act="hHistoryGo" data-arg="${e(r.id)}">${ic('ppt',16)}<b>${e(r.name)}</b>
    <small>r${r.base}　${date(r.updated)}</small>${ic('right',16)}</button>`).join('');
}

export function myDrafts(d) {
  const rows = d.threads.filter(r => r.hasOutput);
  return `<section class="card pad desk-personal">
    <div class="headrow"><h2>我的工作稿</h2>${btn('hHistory','全部对话','history','slim')}</div>
    ${rows.length ? personalRows(rows.slice(0, 4)) : '<p>在左侧选用输入并发送交付要求，生成的工作稿只有你能看到。</p>'}
  </section>`;
}

export function draftChecks() {
  const h = B.parked, t = h?.data?.thread;
  if (!space().canConverse || !t?.project || h.data.id !== space().id) return '';
  const r = t.project.review;
  return `<section class="card pad desk-personal">
    <div class="headrow"><h2>当前工作稿 · ${e(t.name)}</h2>${btn('draftEvidence', '查看检查与依据', 'flow', 'slim')}</div>
    <p>r${t.base}　·　${r.pages} 页　·　${r.linked} / ${r.elements} 个要素有依据　·　${r.counts.error} 项错误</p>
    <small>这是个人工作稿的成品检查。独立评测使用另一个项目，结果用于发布审核。</small>
  </section>`;
}

export function deskStart(d) {
  const s = space();
  const recent = d.threads.filter(r => r.hasOutput).slice(0, 3);
  return `<div class="desk-start">
    <div class="desk-kicker">${ic('spark',16)} 当前草稿 · r${s.rev}</div>
    <h2>用一组输入试做</h2>
    <p>选择输入，在左侧说明交付要求。生成的工作稿先保存在你的对话中。</p>
    ${discoveryBanner(s)}
    <div class="desk-files">
      ${d.cases.map((row, n) => `<button type="button" data-act="hSelect" data-arg="${n}">
        <i>${ic('history', 19)}</i><span><small>历史输入 · ${row.files.length} 份</small>
        <b>${e(row.id)}</b><span>${row.files.map(e).join('　')}</span></span>${ic('right',16)}</button>`).join('')}
      <button type="button" class="desk-upload" data-act="hPick">
        <i>${ic('upload',19)}</i><span><b>添加新输入</b><span>上传本次使用的表格、文档或 PPT</span></span>${ic('right',16)}</button>
    </div>
    ${s.assessmentQuestions?.length ? `<div class="desk-gap-line">${ic('chat',18)}<span><b>评测后 Agent 发起了 ${s.assessmentQuestions.length} 项访谈</b>
      <small>${e(s.assessmentQuestions[0].subject)}</small></span>${link('workPane','查看问题','gaps')}</div>` : ''}
    ${d.waiting ? `<div class="desk-gap-line">${ic('interview',18)}<span><b>${d.waiting} 组访谈待完成</b>
      <small>可以先出稿，再核对分歧对结果的影响。</small></span>${link('workPane','查看分歧','gaps')}</div>` : ''}
    ${recent.length ? `<h3>最近的工作稿</h3>${personalRows(recent)}` : ''}
    <div class="desk-shortcuts">${btn('workPane','管理学习资料','book','slim','learn')}
      ${d.topics.length ? btn('hDoraStart','主动发起访谈','interview','slim') : ''}</div>
  </div>`;
}

export function deskPanel(pane, team) {
  if (pane === 'discoveries') return discoveryView(space());
  if (pane === 'gaps') return gaps();
  if (pane === 'learn') return job();
  if (pane === 'team') return `<div class="desk-team">
    <div class="desk-note"><b>团队试做</b>下方输入和结果对开发团队可见。用历史输入直接生成的个人首稿也可在预览中登记，无需重新生成。</div>
    ${team()}</div>`;
  return '';
}

export function openBrief() {
  const brief = $('#job-brief');
  if (brief) {
    brief.open = true;
    brief.scrollIntoView({ block: 'start' });
  }
}

// Keep an unsent brief in the live document only for this Agent revision.
// Never cache case files, interview answers, validation inputs or account data.
export function swapCanvas({ s, header, body, layout, draft, locked }) {
  const root = $('#root');
  if (!$('#job-canvas')) {
    root.innerHTML = `<header></header><div id="job-workbench">
      <nav id="job-rail" aria-label="工作区"></nav>
      <main id="job-canvas"></main></div>`;
  }
  const canvas = $('#job-canvas');
  const cacheKey = `${s.id}/${s.rev}`;
  const brief = $('#job-brief');
  if (B.brief?.key !== cacheKey) B.brief = null;
  if (canvas.dataset.revision === cacheKey && brief) B.brief = { key: cacheKey, node: brief };
  root.querySelector('header').outerHTML = header;
  $('#job-rail').innerHTML = jobRail(s);
  canvas.className = 'stage ' + layout;
  canvas.dataset.revision = cacheKey;
  canvas.innerHTML = `<div id="changed"></div>
    ${draft ? `<div class="draft-note">已保留一份冲突草稿 ${link('draft', '查看草稿')}</div>` : ''}
    ${locked ? notice('该版本已固定，可在发布区查看版本记录。', 'blue', 'lock') : ''}
    ${body}`;
  restoreBrief();
}

export function restoreBrief() {
  if (B.brief && $('#job-brief')) {
    $('#job-brief').replaceWith(B.brief.node);
    if (B.step === 0) openBrief();
    B.brief = null;
  }
}
