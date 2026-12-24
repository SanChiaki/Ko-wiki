// A workbench can show another artifact without navigating away from the Agent.
// Gates, publication permissions and the scope of validation data come from the host.
import { B, $, e, ic, cut, pill, link, notice, space } from './build-base.js';
import { growthContract, learning } from './build-growth.js';
import { contract, materials } from './build-study.js';

const tools = [
  [1, '作业', 'layout'], [2, '本体', 'graph'], [3, '试做', 'ppt'],
  [4, '验收', 'score'], [5, '发布', 'upload'],
];

export function jobRail(s) {
  const active = B.step === 0 ? 1 : B.step;
  const waiting = s.growth?.waiting?.length;
  return tools.map(([n, label, icon]) => {
    const dest = n === 1 && s.gates.steps[1].view !== 'open' ? 0 : n;
    return `<button data-act="step" data-arg="${dest}" aria-current="${active === n ? 'page' : 'false'}"
      title="${label}" class="job-tool">${ic(icon, 21)}<span>${label}</span>
      ${n === 1 && waiting ? '<i aria-label="有待回答的访谈"></i>' : ''}</button>`;
  }).join('') + `<div class="job-spacer"></div>
    <button data-act="gates" class="job-tool" title="发布条件与协作待办">${ic('check', 20)}<span>待办</span></button>
    ${B.hasProjects ? `<a class="job-tool" href="/" title="打开已有项目">${ic('project', 20)}<span>项目</span></a>` : ''}`;
}

export function job() {
  const s = space();
  const grow = s.mode === 'grow';
  const intake = s.gates.steps[1].view === 'open';
  const goal = grow ? growthContract() : contract();
  const saved = s.contract.deliver;
  const pending = s.gates.steps[s.gates.step];
  const summary = `<details id="job-brief" class="job-section" ${B.step === 0 ? 'open' : ''}>
    <summary>${ic('target', 17)}<strong>交付目标</strong><span>${e(cut(saved, 85))}</span></summary>
    ${goal}</details>`;
  return `<div class="job-heading"><h1>作业</h1>
    ${!intake ? '' : ![0, 1].includes(s.gates.step) ? `<div class="job-pending"><span>${e(pending.missing[0] || '')}</span>${link('step', pending.title, s.gates.step)}</div>`
      : pill(grow && s.growth?.waiting?.length ? '等待专家答复' : '编辑中', 'blue')}</div>
    ${!intake ? `<section id="job-brief">${goal}</section>` : summary + (grow ? learning() : materials())}`;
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
  if (B.brief && $('#job-brief')) {
    $('#job-brief').replaceWith(B.brief.node);
    if (B.step === 0) openBrief();
    B.brief = null;
  }
}
