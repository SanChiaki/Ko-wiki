// Show only the field dependencies and excerpts attached to this definition revision.
import { U, act, btn, esc, ic, modal, sourceBadge } from './ui.js';
import { label } from './definitions.js';

const titles = { visual: '图像判读 · 待核', input: '项目输入', reference: '通用资料', history: '历史交付', elements: '要素表',
  edit: '修订说明', interview: '访谈记录' };
const basis = { stated: '原文概括', inferred: '模型归纳', open: '依据待核' };
const control = (id, field = '', index = -1, trail = []) => JSON.stringify([id, field, index, trail]);
const fieldLabel = (v) => esc(v.object) + '<span>.</span>' + esc(v.property);
const unit = (v) => v.unit ? `<small>${esc(v.unit)}</small>` : '';

export function address(name) {
  if (/^visual:[0-9]+$/.test(name)) return '图像 ' + name.slice(7);
  const [, type, index] = /^(slide|page|paragraph|line):(\d+)$/.exec(name) || [];
  return type ? `第 ${index} ${{line:'行', paragraph:'段'}[type] || '页'}` : name;
}
export function origins(list) {
  if (!U.graphHost) return '';
  if (!list.length) return '<small class="dr-warn">未绑定原文</small>';
  return `<details class="dr-evidence"><summary>${ic('file', 13)} ${esc([...new Set(list.map(v =>
    v.simulated ? '模拟访谈' : titles[v.kind]))].join(' · '))}　${list.length} 处</summary>
    ${list.map(v => `<div>${sourceBadge(v.sourceTag)}${v.ref ? U.graphHost.citation(v.ref, address(v.location), v.location, v.offset) ||
      esc(address(v.location)) : esc(v.by)}
      <blockquote>${esc(v.quote)}</blockquote>
      ${v.column ? `<small class="${v.present ? '' : 'dr-warn'}">${v.present
        ? `本列有 ${esc(v.present)} 条非空记录。表头只说明字段含义。`
        : '本列没有数据，不能用来证明本次取值。'}</small>` : ''}</div>`).join('')}</details>`;
}
function elements(id, rows, index, trail) {
  const tab = (name, i) => btn('reviewDecision', name, '', 'slim', control(id, '', i, trail),
    `aria-pressed="${index === i}"`);
  const v = rows[index] || (rows.length === 1 && rows[0]);
  return `${rows.length > 1 ? `<div class="dr-tabs">${tab('全部要素', -1)}
    ${rows.map((a,i) => tab(a.name, i)).join('')}</div>` : ''}
    ${v ? `<div class="dr-concern"><b>${esc(v.group)}</b> / ${esc(v.name)}
      ${v.sources.length ? origins(v.sources) : `<small>${v.listed ? '要素表' : '自主归纳'}</small>`}</div>`
      : '<small>选择具体要素，查看它的原文和判断依据。</small>'}`;
}
function selection(r, index, field = '') {
  const element = r.elements[index];
  const outputs = r.outputs.filter(v => !element || element.results.includes(v.field));
  const shown = outputs.filter(v => !field || v.field === field);
  const filtered = !!(field || element);
  const inputs = r.inputs.filter(v => !filtered || shown.some(a => a.reads.includes(v.field)));
  const logic = r.logic.map((v, i) => ({...v, i})).filter(v => !filtered || shown.some(a => a.steps.includes(v.i)));
  return {element, inputs, logic, outputs};
}
export function decisionReview(id) {
  const r = U.s.reading?.reviews?.[id];
  if (!r?.elements.length) return '';
  const focus = U.gDirectory?.focus;
  const index = focus?.id === id ? r.elements.findIndex(v => v.name === focus.name) : -1;
  const {element, inputs, logic, outputs} = selection(r, index);
  const open = (name, icon, cls = '') => btn('reviewDecision', name, icon, 'slim ' + cls, control(id, '', index));
  return `<div class="dr-summary">
    <div class="dr-topic">${ic('stack', 15)} ${esc(element?.name || r.elements.slice(0, 2).map(v => v.name).join('、'))}
      ${!element && r.elements.length > 2 ? '等 ' + r.elements.length + ' 项' : ''}</div>
    <div class="dr-chain">${[['输入', inputs], ['处理逻辑', logic], ['输出', outputs]].map(([name, a]) =>
      `<span>${name} <b>${a.length}</b></span>`).join(ic('right', 12))}</div>
    <div class="dr-answer">${outputs.slice(0, 4).map(v =>
      btn('reviewDecision', v.property, '', 'dr-field', control(id, v.field, index), `title="${esc('查看依据 · ' + v.object + ' · ' + v.property)}"`)
    ).join('') || '<small>待补充结果属性</small>'}
      ${outputs.length > 4 ? open('查看全部 ' + outputs.length + ' 项', 'right', 'plain') : ''}</div>
    <div class="dr-tools">${open('展开依据', 'eye', 'soft')}${outputs.length ? U.graphHost?.benchmark?.(id, element?.name) || '' : ''}</div>
  </div>`;
}
function openReview(arg) {
  const [id, field, index, trail = []] = JSON.parse(arg);
  const r = U.s.reading.reviews[id];
  const {element, inputs: attributes, logic, outputs} = selection(r, index, field);
  const back = trail.length ? btn('reviewDecision', '返回 ' + label(trail.at(-1)[0]), 'left', 'slim dr-back',
    control(...trail.at(-1), trail.slice(0, -1))) : '';
  const upstream = v => U.s.reading.reviews[v.owner]?.outputs.some(o => o.field === v.field)
    ? btn('reviewDecision', '追溯上游决策', 'flow', 'slim dr-upstream',
        control(v.owner, v.field, -1, [...trail, [id, field, index]]))
    : '<small>上游决策的结果</small>';
  const select = (key, title, info = '') =>
    `<button type="button" data-act="reviewDecision" aria-pressed="${field === key}"
      data-arg="${esc(control(id,key,index,trail))}">${esc(title)}${info}</button>`;
  const inputs = attributes.map(v => `<article><b>${fieldLabel(v)}</b>${unit(v)}
    ${v.upstream ? upstream(v) : ''}
    ${element && v.elements?.length > 1 && v.sources.length > 1
      ? `<div class="dr-shared">${esc(v.elements.length)} 项要素共用此属性，需核对适用列。</div>` : ''}
    ${v.upstream && !v.sources.length ? '' : origins(v.sources)}</article>`).join('');
  const steps = logic.map(v => {
    const cites = v.sources.some(s => s.kind === 'edit' || s.kind === 'interview');
    return `<article class="dr-step"><header><b>${String(v.i+1).padStart(2,'0')}</b>
      <small class="${v.basis === 'open' ? 'dr-warn' : ''}">${cites ? '修订后待核' : basis[v.basis]}</small></header>
      <p>${esc(v.text)}</p>
      <div class="dr-read">${r.inputs.filter(k => v.reads.includes(k.field)).map(k =>
        `<span title="${esc(k.object)}">${esc(k.property)}</span>`).join('') || '输入关联待核'}</div>
      ${origins(v.sources)}</article>`;
  }).join('');
  modal(label(id) + ' · 决策依据', `<div class="dr-full">
    ${back}<div class="dr-lead"><div>${elements(id, r.elements, index, trail)}</div><div class="actions">${U.graphHost?.logicTools?.(id) || ''}
      ${(!element || outputs.length) ? U.graphHost?.benchmark?.(id, element?.name) || '' : ''}</div></div>
    <p>${esc(U.s.reading.decisions[id])}</p>
    ${U.graphHost ? '<small>模型标注了资料出处和判断依据。请核对原文是否适用，尤其是共用属性和由案例归纳的条件。</small>' : ''}
    <div class="dr-columns">
      <section><h3>输入属性 ${ic('right',15)}</h3>${inputs || '<p>尚未关联输入。</p>'}</section>
      <section><h3>处理逻辑 ${ic('right',15)}</h3>${steps || '<p>还未标明该结果对应的判断条款。</p>'}</section>
      <section class="dr-outputs"><h3>输出结果</h3><p>点选结果，查看涉及的输入和判断。</p>
        ${outputs.length ? select('', '全部结果', `<small>${outputs.length}</small>`) : '<p>此要素还没有绑定结果属性。</p>'}
        ${outputs.map(v => select(v.field, v.property,
          `<small>${v.owner === id ? '' : esc(v.object) + ' · '}${v.unit ? esc(v.unit) + ' · ' : ''}${v.steps.length ? v.steps.length + ' 条逻辑' : '关联待核'}</small>`)).join('')}
      </section>
    </div>
    <footer>${U.graphHost ? '引用可定位原文。资料内容是否适用、归纳是否可靠，需要结合项目条件核对。'
      : '当前显示所选版本的定义。项目实际值及其来源见项目实例。'}</footer>
    </div>`, 'huge dr-dialog');
  const active = document.querySelector('.dr-outputs [aria-pressed=true]');
  if (active && field) active.parentElement.scrollTop = active.offsetTop - active.parentElement.clientHeight / 2;
}
act({ reviewDecision: openReview });
