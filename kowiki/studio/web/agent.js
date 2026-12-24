import { reviewCard } from './journey.js';
import { toolButtons } from './extensions.js';
import { U, $, $$, act, btn, cut, empty, esc, ic, ico, navigate, pill, search, titlebar } from './ui.js';
import {
  canTrace,
  implementation,
  title,
  isDecision,
  concepts,
  graphData,
  label,
  neighborhood,
  subject,
  questions,
  questionTarget,
  distinct,
} from './definitions.js';

function question(id, q, index) {
  const target = questionTarget(id),
    related = target && neighborhood(target);
  const flow = canTrace(target);
  const state = target
    ? isDecision(target, id)
      ? '决策事项'
      : q.mapping
        ? '映射对象'
        : '关联对象'
    : '尚未绑定对象';
  const caption = q.question || id;
  const hit = [
    id,
    caption,
    q.decision,
    q.topic,
    q.acceptance,
    q.scope,
    target,
    target && label(target),
    q.mapping,
    q.query?.property,
  ]
    .filter(Boolean)
    .join(' ');
  return `<article class="agent-question ${U.agentReturn === id ? 'last' : ''}" data-question="${esc(id)}" data-match="${esc(hit)}">
    <div class="aq-number">${String(index + 1).padStart(2, '0')}</div>
    <div class="aq-body">
      <h3>${target ? `<button data-act="agentQuestion" data-arg="${esc(id)}" title="在本体全景中定位">${esc(caption)}${ic('next', 15)}</button>` : esc(caption)}</h3>
      <p><b>验收要求</b>${esc(q.acceptance || '尚未声明')}</p>
      ${q.scope || q.mapping ? `<small>${esc([q.scope && '范围 · ' + q.scope, q.mapping && '映射 · ' + q.mapping, q.query?.property].filter(Boolean).join('　'))}</small>` : ''}
      <div class="aq-bound">
        ${
          target
            ? `<span class="aq-object" title="${state} · ${esc(target)}">${ic(isDecision(target, id) ? 'target' : 'cube', 15)}${esc(label(target))}</span>
        <div class="aq-counts" aria-label="直接关联的定义">${Object.entries(concepts)
          .filter(([type]) => type !== 'functions')
          .map(
            ([type, [name, icon]]) =>
              `<span class="ont-${type}" title="${name} ${related[type].length}">${ic(icon, 14)}${name} ${related[type].length}</span>`
          )
          .join('')}</div>`
            : pill(state, 'amber') + '<small>可在交付定义中指定对象或映射属性。</small>'
        }
      </div>
    </div>
    ${
      target
        ? `<div class="aq-links">${btn('agentQuestion', '本体全景', 'graph', 'slim', id)}
      ${flow ? btn('agentDecision', '决策流', 'flow', 'slim plain', id) : '<small>暂无关联决策</small>'}</div>`
        : ''
    }
  </article>`;
}
function dependencies() {
  const g = graphData(),
    s = U.s,
    modules = Object.entries(g.modules),
    actions = Object.entries(g.actions);
  const sel = s.selection || {};
  const guidance = distinct([s.guidance, ...Object.values(s.agent?.guidance || g.guidance || {})]);
  const controls = Object.keys(s.controls || {}).filter(subject);
  return `<aside class="agent-assets">
    <section class="card"><h2>${ic('stack', 18)}选用本体${btn('gModules', '项目选版', 'stack', 'slim plain')}</h2>
    ${modules.map(([k, v]) => `<div class="ag-version"><span title="${esc(k)}">${esc(sel.ontology?.modules[k]?.name || k)}</span>${pill(v, 'blue')}</div>`).join('') || '<p>项目尚未选择本体版本。</p>'}
    ${sel.ontology ? `<small>${esc(sel.agentName)} · v${esc(sel.version)} · 项目已锁定</small>` : sel.candidate || sel.lock || sel.template ? `<small>${esc(sel.candidate ? '候选 · ' + sel.candidate : sel.lock ? '版本锁 · ' + sel.lock : '模板 · ' + sel.template)}</small>` : ''}
    </section>
    ${reviewCard()}
    ${guidance.length ? `<section class="card"><h2>${ic('info', 18)}适用约束</h2>${guidance.map((text) => `<p class="prose">${esc(text)}</p>`).join('')}</section>` : ''}
    ${
      actions.length
        ? `<details class="card agent-issues"><summary>动作 · ${actions.length}</summary>
    ${actions
      .map(
        ([id, m]) => `<button class="ag-method" data-act="graphDefinition" data-arg="action:${esc(id)}">
    ${ic('bolt', 16)}<span>${esc(title(m, id))}<small>${esc(implementation('actions', id).owners.map(label).join(' · '))}</small></span>${ic('right', 15)}</button>`
      )
      .join('')}
    </details>`
        : ''
    }
    <section class="card"><h2>${ic('swap', 18)}工具与试算</h2>
      ${controls.length ? `<p>以下对象支持在当前项目中改变输入、预览影响。</p><div class="actions">${controls.map((k) => btn('trial', label(k), 'swap', 'slim', k)).join('')}</div>` : '<p>当前项目没有可用的试算入口。</p>'}
      ${s.tools.length ? `<small>已连接的只读工具</small><div class="actions">${toolButtons()}</div>` : '<small>当前身份和选版没有额外的工具预览。</small>'}
    </section>
  </aside>`;
}
function issue(x) {
  const text = String(x),
    key = text.split(' ')[0];
  const row = Object.entries(questions()).find(([k]) => k === key || k.endsWith('.' + key));
  if (!row) return text;
  return (
    cut(row[1].question || row[0], 35) +
    '　' +
    text.slice(key.length).trim().replace('仍为 hypothesis', '仍为假设').replace('仍为 open', '尚未解决')
  );
}
export function agent() {
  const s = U.s,
    entries = Object.entries(questions()),
    goal = s.agent?.goal || s.name;
  const linked = entries.filter(([k]) => questionTarget(k)).length;
  return `${titlebar('Agent 定义', s.selection.ontology ? s.selection.agentName + ' · v' + s.selection.version + '　项目使用已发布的本体。' : '查看交付目标、业务问题和当前版本依据。', btn('agentMap', '浏览本体', 'graph') + btn('nav', '进入工作台', 'layout', 'primary', 'work'))}
    <div class="agent-scroll scroll" data-scroll="agent"><div class="agent-content">
      <header class="agent-goal">
        <div><b>${ic('target', 17)}交付目标</b><h2>${esc(goal)}</h2></div>
        <div class="ag-stat"><b>${linked} <small>/ ${entries.length}</small></b><span>问题已关联本体</span></div>
      </header>
      <div class="agent-columns">
        <div class="aq-column">
          <section class="agent-questions card">
            <header><h2>业务问题 ${pill(entries.length, 'blue')}</h2>${entries.length ? search('agent-search', '查找问题、验收要求或对象', U.agentQuery) : ''}</header>
            ${entries.map(([id, q], i) => question(id, q, i)).join('')}
            ${entries.length ? `<div id="agent-none" hidden>${empty('没有匹配的业务问题', '可以尝试输入对象名。', 'search')}</div>` : empty('还没有业务问题', '可导入含交付问题和验收要求的候选或已选版本。', 'chat')}
          </section>
          ${s.issues?.length ? `<details class="card agent-issues"><summary>候选待核 · ${s.issues.length}</summary>${s.issues.map((x) => `<p>${esc(issue(x))}</p>`).join('')}</details>` : ''}
        </div>
        ${dependencies()}
      </div>
    </div></div>`;
}

function filter(value) {
  U.agentQuery = value;
  const q = value.toLowerCase().trim();
  for (const row of $$('.agent-question')) row.hidden = !row.dataset.match.toLowerCase().includes(q);
  const none = $('#agent-none');
  if (none) none.hidden = !!$('.agent-question:not([hidden])');
}
U.inputs['agent-search'] = filter;
export function afterAgent() {
  filter(U.agentQuery || '');
  const row = $('.agent-question.last:not([hidden])');
  if (row) row.scrollIntoView({ block: 'nearest' });
}

export function questionContext() {
  const q = questions()[U.questionId];
  if (!q) return '';
  return `<div class="question-context">
    ${btn('returnAgent', 'Agent 定义', 'back', 'slim plain')}
    ${ic('right', 14)}<button class="qc-anchor" data-act="locateQuestion" title="${esc(q.question)}">${esc(q.question)}</button>
    <div class="push"></div>${ico('exitQuestion', 'close', '退出问题定位')}
  </div>`;
}
act({
  agentQuestion: (id) => U.handlers.locateQuestion(id, 'atlas'),
  agentDecision: (id) => U.handlers.locateQuestion(id, 'flow'),
  agentMap: () => {
    U.atlas = null;
    U.questionId = '';
    U.handlers.atPick('');
  },
  returnAgent: () => {
    U.agentReturn = U.questionId;
    navigate('agent');
  },
});
