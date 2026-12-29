// Render the evaluator's observations verbatim. Opening a layer never grades the run.
import { esc as e, ic } from './ui.js';

const names = ['业务决策', '本体实例', '文件忠实度'];
const questions = ['取舍是否符合委托与证据', '对象、关系、取值和来源是否正确', '成品是否忠实于所选版本'];
const stages = { trial:'历史试做', assessment:'本次送验稿', delivery:'交付稿', selection:'首次选案观察 · 未出件', clarification:'已暂停 · 未出件',
  incomplete:'保留稿 · 未完成' };
const states = { checked:'所列项相符', different:'有差异', missing:'缺证未判', pending:'待独立核验',
  skipped:'未运行', matched:'回读一致', stale:'待复查' };
const labels = { ...states, pending:'待核', record:'运行记录', same:'相符', equivalent:'符合可选预期', matched:'一致' };
const ids = ['L1','L2','L3'];

function basis(value) {
  if (!/^[0-9a-f]{64}$/.test(value)) return e(value) || '—';
  return `<details class="lr-digest"><summary title="展开完整摘要"><code>${e(value.slice(0,16))}…</code></summary>${e(value)}</details>`;
}

function evidence(row, references) {
  if (!row.check) return `<td>${e(row.label)}</td><td>${e(row.actual)}</td><td>${basis(row.basis)}</td>`;
  const key = row.check.join('-');
  const ref = references?.get(key);
  if (!ref) return `<td>${e(row.label)}</td><td colspan="2">请查阅同一份独立验收报告</td>`;
  return `<td>${e(row.label)}</td>
    <td>${Object.hasOwn(ref.row,'actual') ? e(JSON.stringify(ref.row.actual)) : '缺少观测'}</td>
    <td><button type="button" class="lr-jump" data-lr-source="${e(key)}">${e(ref.axis)} · 查看原判据 ${ic('right',14)}</button></td>`;
}

function panel(layer, i, expanded, references, action) {
  return `<div class="lr-detail" data-lr-detail="${i}" ${expanded ? '' : 'hidden'}>
    <div class="lr-note">${ic('info',15)}<span>${e(layer.note)}</span>${action || ''}
      ${layer.rows.length > 8 ? `<input type="search" aria-label="筛选${names[i]}证据" placeholder="筛选核对项、值或依据">` : ''}
    </div>
    ${layer.rows.length ? `<div class="lr-scroll" tabindex="0"><table aria-label="${names[i]}证据">
      <thead><tr><th>核对项</th><th>实际记录</th><th>依据与对照</th><th>状态</th></tr></thead>
      <tbody>${layer.rows.map(row=>`<tr data-state="${e(row.state)}">${evidence(row, references)}
        <td><span class="lr-status">${e(labels[row.state])}</span></td></tr>`).join('')}</tbody></table>
      <div class="lr-empty" role="status" hidden>当前预览没有匹配项。</div></div>` : ''}
    ${layer.omitted ? `<small>另有 ${e(layer.omitted)} 条未展开，请查阅完整回执。</small>` : ''}
  </div>`;
}

export function layerReview(report, { tabs, references, actions = [] } = {}) {
  if (!report) return '';
  const first = report.firstDifference;
  const open = tabs ? -1 : ids.indexOf(first);
  const attr = i => tabs ? `data-lr-tab="${e(tabs[i].key)}" aria-pressed="false"` +
    (tabs[i].tab ? ` data-xr-tab="${e(tabs[i].key)}"` : '') : '';
  return `<section class="lr" aria-label="按环节查看证据">
    <div class="lr-header">
      ${tabs ? '' : '<strong>按环节查看证据</strong>'}
      <span>${e(stages[report.stage] || '运行记录')}</span>
      ${report.scope ? `<span class="lr-scope" title="${e(report.scope)}">${e(report.scope)}</span>` : ''}
      ${report.result ? `<code title="${e(report.result)}">所选版本 ${e(report.result.slice(0,12))}</code>` : ''}
      <div class="lr-outlook">
        ${first ? `<b>${ic('alert',15)}${references ? '已定位差异' : '首个已知差异'} · ${e(first)}</b>` : ''}
        ${report.gaps.length ? `<span>${e(report.gaps.join('、'))} 待补证或判读</span>` : ''}
      </div>
    </div>
    <div class="lr-grid">${report.layers.map((r,i)=>`<button type="button" class="lr-card" data-lr-pick="${i}" ${attr(i)}
      aria-expanded="${open === i}" data-state="${e(r.state)}">
      <span class="lr-title"><b>${ids[i]}</b><strong>${names[i]}</strong>
      <span class="lr-status">${e(states[r.state])}</span></span>
      <span class="lr-question">${tabs ? e(tabs[i].title) : questions[i]}</span>
      <span class="lr-summary">${e(r.summary)}${ic('down',16)}</span>
    </button>`).join('')}</div>
    ${report.layers.map((r,i)=>panel(r,i,open === i,references,actions[i])).join('')}
    <div class="lr-footer">${tabs ? '选择环节打开原评测，点同一环节展开或收起证据。' :
      references ? '仅展示能定位到本稿的检查。未关联或未展开的判据仍按原表验收，分数和放行条件不变。' :
      '展开各层查看依据。回读一致仅说明文件与本稿相符，业务结论需单独核验。'}</div>
  </section>`;
}

export function selectLayer(root, next) {
  root.querySelectorAll('[data-lr-pick]').forEach(b => b.setAttribute('aria-expanded', String(b.dataset.lrPick === next)));
  root.querySelectorAll('[data-lr-detail]').forEach(d => { d.hidden = d.dataset.lrDetail !== next; });
}

document.addEventListener('click', event => {
  const pick = event.target.closest('[data-lr-pick]');
  if (pick && !pick.dataset.lrTab) selectLayer(pick.closest('.lr'),
    pick.getAttribute('aria-expanded') === 'true' ? '' : pick.dataset.lrPick);
});

document.addEventListener('input', event => {
  if (!event.target.matches('.lr-note input[type=search]')) return;
  const body = event.target.closest('.lr-detail').querySelector('.lr-scroll');
  const term = event.target.value.trim().toLowerCase();
  for (const row of body.querySelectorAll('tbody tr')) row.hidden = !row.textContent.toLowerCase().includes(term);
  body.querySelector('.lr-empty').hidden = !!body.querySelector('tbody tr:not([hidden])');
  body.scrollTop = 0;
});

// Local files are untrusted. Resolve pointers only within the containing report.
export function localShape(r, business) {
  const keys = (obj, list) => obj && Object.keys(obj).length === list.length && list.every(k => Object.hasOwn(obj,k));
  const text = x => typeof x === 'string' && x.length <= 720 && Array.from(x).length <= 360;
  const rowStates = ['record','same','equivalent','matched','different','missing','pending'];
  const digest = x => typeof x === 'string' && /^[0-9a-f]{64}$/.test(x);
  return keys(r,['format','businessAccepted','run','result','scope','stage','layers','firstDifference','gaps']) &&
    r.format === 'ko-layer-review/1' && r.businessAccepted === false && digest(r.run) &&
    ['delivery','incomplete','selection','clarification'].includes(r.stage) &&
    (r.result === '' || digest(r.result)) && text(r.scope) &&
    (r.firstDifference === '' || ids.includes(r.firstDifference)) &&
    Array.isArray(r.gaps) && r.gaps.length <= 3 && r.gaps.every(k=>ids.includes(k)) &&
    Array.isArray(r.layers) && r.layers.length === 3 && r.layers.every((layer,i) =>
      keys(layer,['state','summary','note','rows','omitted']) && text(layer.state) && Object.hasOwn(states,layer.state) &&
      (i === 2 ? layer.state !== 'checked' : layer.state !== 'matched') &&
      text(layer.summary) && text(layer.note) && Number.isSafeInteger(layer.omitted) && layer.omitted >= 0 &&
      Array.isArray(layer.rows) && layer.rows.length <= 80 && layer.rows.every(row =>
        (keys(row,['label','actual','basis','state']) && Object.values(row).every(text) && rowStates.includes(row.state)) ||
        (keys(row,['label','check','state']) && text(row.label) && rowStates.includes(row.state) &&
          Array.isArray(row.check) && row.check.length === 2 && typeof row.check[0] === 'string' &&
          Number.isSafeInteger(row.check[1]) && business?.axes?.[row.check[0]]?.rows?.[row.check[1]]?.label === row.label)));
}

export const sectionLink = (key,title) =>
  `<button type="button" class="lr-jump" data-lr-goto="${e(key)}">${e(title)} ${ic('right',14)}</button>`;

document.addEventListener('click', event => {
  const pick = event.target.closest('[data-lr-goto]');
  if (!pick) return;
  const root = pick.closest('dialog,.ar-board');
  const target = root?.querySelector(`[data-lr-section="${pick.dataset.lrGoto}"]`);
  if (!target) return;
  if (target.matches('details')) target.open = true;
  const focus = target.querySelector('summary,h2,select') || target;
  if (!focus.matches('summary,select')) focus.tabIndex = -1;
  focus.focus({ preventScroll:true });
  target.scrollIntoView({ block:'start' });
});
