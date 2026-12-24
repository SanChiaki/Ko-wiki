// One reading for both the authoring and project workspaces. An action may be
// declared without an execution record. No default result or rule is inferred.
import { U, esc, ic } from './ui.js';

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

export function actionView(key, status = '') {
  const wording = U.s.reading?.actions?.[key];
  const title = actionName(key);
  const phrase = (name, lines) => lines?.length
    ? `<div class="act-phrase"><h4>${name}</h4>${lines.map(text => `<p>${esc(text)}</p>`).join('')}</div>`
    : '';
  const body = wording?.description;
  const outputs = wording?.outputs || [];
  return `<section class="act-reading">
    <div class="act-eyebrow">${ic('bolt', 15)} 动作${status}</div>
    <h2>${esc(title)}</h2>
    ${phrase('适用条件', wording?.conditions)}
    ${body && body !== title ? `<p class="act-what">${esc(body)}</p>` : !body ? '<p class="act-missing">这项动作还缺少业务说明。</p>' : ''}
    ${body && wording.needsWording ? '<p class="act-missing">这里只展示了触发条件和动作名称，处置说明待核实。</p>' : ''}
    ${phrase('例外情况', wording?.exceptions)}
    ${outputs.length ? `<div class="act-phrase"><h4>影响的内容</h4><div class="act-outputs">${outputs.map(item => `<span>${esc(item)}</span>`).join('')}</div></div>` : ''}
  </section>${U.graphHost?.tools('actions', key) || feedbackLinks(key)}`;
}

export function actionList(scope, mode = 'atlas') {
  const keys = (scope.actions || []).filter(key => U.s.graph.actions[key]);
  if (!keys.length) return `<p class="act-missing">这个决策暂时没有定义动作。</p>`;
  const atlas = mode === 'atlas';
  return `<div class="ob-actions act-list" aria-label="动作">${keys.map(key =>
    `<button class="act-item" data-act="${atlas ? 'atImpl' : 'graphDefinition'}"
       data-arg="${atlas ? 'actions' : 'action'}:${esc(key)}"><i>${ic('bolt', 16)}</i>
      <span>${esc(actionName(key))}${U.graphHost?.marker('actions', key) || ''}</span>${ic('right', 15)}</button>`
  ).join('')}</div>`;
}
