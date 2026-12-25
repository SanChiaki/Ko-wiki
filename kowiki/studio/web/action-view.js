// One reading for both the authoring and project workspaces. An action may be
// declared without an execution record. No default result or rule is inferred.
import { U, esc, ic, cut } from './ui.js';
import { origins } from './decision-review.js';

export function topicRoute(key = '', correct = false) {
  const links = U.s.conversation?.topicLinks;
  if (U.graphHost || !links || !Object.keys(links).length || (key && !Object.hasOwn(links, key))) return '';
  const pin = U.s.selection;
  return '/?agent=' + encodeURIComponent(pin.agent) + '#chat/' + encodeURIComponent(pin.version) +
    (correct ? '/correct/' : '/select/') + encodeURIComponent(links[key] || '');
}

export function feedbackLinks(key) {
  const href = topicRoute(key);
  if (!href) return '';
  return `<div class="actions di-links">
    <a class="btn slim primary" data-dora-link href="${esc(href)}" target="_blank" rel="noopener">${ic('interview',16)}发起访谈</a>
    <a class="btn slim" data-correct-link href="${esc(topicRoute(key, true))}" target="_blank" rel="noopener">${ic('edit',16)}提出修改</a>
  </div>`;
}
export const actionName = (key) =>
  (U.s.reading?.actions?.[key]?.title ?? U.s.graph.actions[key]?.label) || '待补充动作名称';

function owners(rows) {
  const groups = new Map();
  for (const row of rows || []) {
    // Older individual paths have no owner id. Never join unrelated records by label.
    const key = row.owner || row;
    if (!groups.has(key)) groups.set(key, { ...row, fields: [] });
    if (row.property) groups.get(key).fields.push(row);
  }
  return [...groups.values()];
}
function paths(rows, operation = '') {
  if (!rows?.length) return '';
  return `<div class="act-paths">${owners(rows).map(group => {
    const badge = operation || (group.result ? '上游决策结果' : group.fields.length ? '' : '属性待明确');
    return `<div class="act-branch" data-owner="${esc(group.owner || '')}">
      <div class="act-owner">${ic(group.result ? 'target' : 'cube',14)}<b>${esc(group.object)}</b>
        ${badge ? `<small>${badge}</small>` : ''}</div>
      ${group.fields.length ? `<ul>${group.fields.map(row =>
        `<li class="act-path" aria-label="${esc(row.object + '.' + row.property)}">
          <span>${esc(row.property)}</span>${row.unit ? `<small>${esc(row.unit)}</small>` : ''}
        </li>`).join('')}</ul>` : ''}</div>`;
  }).join('')}</div>`;
}

function description(text) {
  if (!text) return '<p class="act-gap">动作的判断条件和处置方式待补充。</p>';
  const body = `<p class="act-what">${esc(text)}</p>`;
  if (text.length <= 160) return body;
  return `<details class="act-context act-long"><summary>
    <span class="act-peek">${esc(cut(text, 90))}</span>
    <span class="act-more">展开完整判断逻辑</span><span class="act-less">收起完整判断逻辑</span>
  </summary>${body}</details>`;
}

function logic(view, context) {
  const lines = (label, values) => (values || []).map(text =>
    `<p><b>${label}</b>${esc(text)}</p>`
  ).join('');
  return `<section class="act-part act-rule">
    <h4>${ic('target', 15)}判断逻辑</h4>
    ${lines('适用条件', view.conditions)}${lines('校核', view.checks)}
    ${description(view.description)}
    ${view.description && view.needsWording ? '<p class="act-gap">已有触发条件，处置说明待核实。</p>' : ''}
    ${lines('例外', view.exceptions)}
    ${context?.logic?.length ? `<details class="act-context"><summary>查看所属决策的判断依据</summary>
      ${context.logic.map(text => `<p>${esc(text)}</p>`).join('')}</details>` : ''}
  </section>`;
}

function readSection(view, context) {
  const direct = paths(view.reads);
  const scoped = paths(context?.reads) || paths(context?.inputs);
  return `<section class="act-part act-read">
    <h4>${ic('cube', 15)}读取${!direct && scoped ? '<small>决策共用</small>' : ''}</h4>
    ${direct || scoped || '<p class="act-gap">尚未声明读取的对象和属性。</p>'}
    ${!direct && scoped ? '<p class="act-gap">本动作具体读取哪些项，仍需确认。</p>' : ''}
  </section>`;
}

function writeSection(view) {
  const fields = paths(view.results, '记录结果') + paths(view.edits, '修改属性') + paths(view.creates, '新建对象');
  const outputs = view.outputs?.length
    ? `<div class="act-outputs">${view.outputs.map(item => `<span>${esc(item)}</span>`).join('')}</div>` : '';
  return `<section class="act-part act-write">
    <h4>${ic('edit', 15)}写入${view.onlyOutputs ? '<small>仅交付结果</small>' : ''}</h4>
    ${fields}${outputs && fields ? '<div class="act-caption">交付内容</div>' : ''}${outputs}
    ${!fields && !outputs ? '<p class="act-gap">尚未声明写入位置或交付结果。</p>' : ''}
  </section>`;
}

export function actionView(key, status = '', owner = '') {
  const view = U.s.reading?.actions?.[key] || {};
  const context = U.s.reading?.actionContext?.[owner];
  const evidence = U.s.reading?.reviews?.[owner]?.actionSources?.[key];
  return `<section class="act-reading">
    <div class="act-eyebrow">${ic('bolt', 15)} 动作定义${status}</div>
    <h2>${esc(actionName(key))}</h2>
    ${logic(view, context)}
    ${evidence?.length ? origins(evidence) : ''}
    ${readSection(view, context)}
    ${writeSection(view)}
  </section>${U.graphHost?.tools('actions', key) || feedbackLinks(key)}`;
}

function preview(key) {
  const view = U.s.reading?.actions?.[key];
  const text = view?.conditions?.[0] || view?.description;
  const addresses = rows => owners(rows).map(p =>
    (p.result ? '决策结果 · ' : '') + p.object +
    (p.fields.length > 1 ? '（' + p.fields.length + ' 项）' : p.fields.length ? '（' + p.fields[0].property + '）' : ''));
  const reads = addresses(view?.reads);
  const writes = [...addresses(view?.results), ...addresses(view?.edits), ...addresses(view?.creates)];
  const line = (type, name, rows) => rows.length ?
    `<span class="act-destination ${type}"><b>${name}</b><span title="${esc(rows.join('、'))}">${esc(rows.join('、'))}</span>${rows.length>1?`<b>${rows.length} 组</b>`:''}</span>` : '';
  return `<span class="act-summary">
    <strong>${esc(actionName(key))}${U.graphHost?.marker('actions', key) || ''}</strong>
    ${text && text !== actionName(key) ? `<span class="act-brief">${esc(text)}</span>` : ''}
    ${line('read', '读取', reads)}
    ${line('write', '写入', writes.length ? writes : view?.outputs || [])}
  </span>`;
}

export function actionList(scope, mode = 'atlas') {
  const keys = (scope.actions || []).filter(key => U.s.graph.actions[key]);
  if (!keys.length) return `<p class="act-missing">这个决策暂时没有定义动作。</p>`;
  const atlas = mode === 'atlas';
  return `<div class="ob-actions act-list" aria-label="动作">${keys.map(key =>
    `<button class="act-item" data-act="${atlas ? 'atImpl' : 'graphDefinition'}"
       data-arg="${atlas ? 'actions' : 'action'}:${esc(key)}"><i>${ic('bolt', 16)}</i>
      ${preview(key)}${ic('right', 15)}</button>`
  ).join('')}</div>`;
}
