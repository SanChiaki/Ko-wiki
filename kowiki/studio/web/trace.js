import { graphData, subject, sourceFunction } from './definitions.js';
import {
  U,
  $,
  esc,
  cut,
  display,
  btn,
  ico,
  ic,
  badge,
  pill,
  opts,
  tip,
  search,
  titlebar,
  words,
  act,
  modal,
  navigate,
  byId,
  empty,
} from './ui.js';
import { catalogEvidence, catalogIdentity, factLabel, evidenceLink } from './sources.js';
import { artwork, tokenItem } from './drawing.js';
const traces = () => Object.values(U.s.trace);
const fval = (v) => v.catalog?.action === 'match' ? catalogIdentity(v.catalog) :
  display(v.value) + (v.value == null ? '' : v.unit || '');
const related = (k) => traces().filter((t) => t.path.includes(k));
const objLabel = (k) => subject(k)?.label || k;
const stateWord = (t) => (t.status === 'linked' ? '已关联' : words[t.status] || t.status);
// A generated table can reuse a bound header as its column label. Keep the
// original binding in the expression view and show the resolved header here.
function shownLabel(t) {
  const key = /^\{\{([\w.-]+)\}\}$/.exec(t?.label)?.[1];
  const field = key && Object.hasOwn(U.s.facts, key) && U.s.facts[key];
  return field?.verified && !field.pending && field.value != null ? display(field.value) : t?.label;
}
const rawTitle = (t) => t.value || t.endpoints.map((k) => shownLabel(U.s.trace[k])).join(' → ') || shownLabel(t);
function focus(t) {
  if (!U.traceFocus) return true;
  let { kind, id } = U.traceFocus;
  if (kind === 'fact') return t.path.includes(id);
  if (kind === 'object') return t.object === id || t.path.some((k) => U.s.facts[k].object === id);
  if (kind === 'doc') return t.path.some((k) => U.s.facts[k].evidence?.some((e) => e.ref === id));
  return false;
}
function matches(t) {
  const search = U.traceQuery?.toLowerCase().trim();
  if (!focus(t)) return false;
  if (U.trPage && t.pageId !== U.trPage) return false;
  if (U.trFilter && t.status !== U.trFilter) return false;
  if (
    search &&
    ![
      t.label,
      shownLabel(t),
      t.id,
      t.value,
      byId(t.pageId)?.title,
      ...t.path.map(
        (k) =>
          [U.s.facts[k].label, U.s.facts[k].catalog?.subject, U.s.facts[k].catalog?.location,
           ...(U.s.facts[k].catalog?.checks || []).map(c=>[c.address, c.header, c.value, c.minimum].join(' ')),
           ...(U.s.facts[k].evidence || []).map((e) => [e.name, e.location])].join(' ')
      ),
    ]
      .join(' ')
      .toLowerCase()
      .includes(search)
  )
    return false;
  return true;
}
function pickList() {
  const selected = traces().filter(matches);
  const groups = new Map();
  for (const t of selected) {
    if (!groups.has(t.pageId)) groups.set(t.pageId, []);
    groups.get(t.pageId).push(t);
  }
  return `<div class="pushrow list-label"><small>${selected.length} / ${traces().length} 个要素</small>${btn('trReset', '清空筛选', '', 'link slim')}</div>${
    Array.from(
      groups,
      ([
        id,
        items,
      ]) => `<div class="tr-group"><div class="tr-heading"><span>P${String(byId(id).number).padStart(2, '0')}</span> ${esc(byId(id).title)}</div>
 ${items
   .map(
     (
       t
     ) => `<button class="tr-target ${U.trace === t.id ? 'current' : ''}" data-act="trSelect" data-arg="${esc(t.id)}">
 <i class="dot ${t.status}"></i><div><b class="ellip">${esc(rawTitle(t))}</b><small class="ellip">${esc(shownLabel(t))} · ${stateWord(t)}</small></div>${ic('right', 14)}</button>`
   )
   .join('')}</div>`
    ).join('') || empty('没有匹配的要素', '换一个页面、状态或关键词。', 'search')
  }`;
}
function picker() {
  const s = U.s;
  return `<aside class="card tr-picker"><div class="vstack">
 ${search('trace-query', '查要素、数值、表名或位置', U.traceQuery)}
 <div class="inline"><select aria-label="选择页" id="trace-page">${opts([['', '全部页面'], ...s.pages.map((p) => [p.id, p.number + ' · ' + p.title])], U.trPage)}</select>
 <select aria-label="证据状态" id="trace-filter">${opts(
   [
     ['', '全部状态'],
     ['linked', '已关联'],
     ['edited', '有改写'],
     ['pending', '待核'],
     ['unbound', '缺少依据'],
     ['template', '模板内容'],
   ],
   U.trFilter
 )}</select></div>
 ${U.traceFocus ? `<div class="trace-cond pushrow"><span>${esc(U.traceFocus.name)}</span>${ico('trReset', 'close', '清除条件')}</div>` : ''}</div>
 <div id="trace-list" class="scroll" data-scroll="tr-list">${pickList()}</div></aside>`;
}
function factSource(k) {
  const v = U.s.facts[k];
  if (!v) return '';
  const evidence = v.evidence || [],
    tr = related(k);
  const replaced = evidence.find((e) => e.replaced)?.replaced;
  return `<article class="source-box"><div class="pushrow"><b>${esc(factLabel(v))}</b><strong>${esc(cut(fval(v), 80))}</strong></div>
 ${v.catalog ? catalogEvidence(v.catalog) : evidence.length ? evidence.map((e) => evidenceLink(e)).join('') : tip('没有绑定原文。' + (v.logic || ''), 'warn')}
 ${replaced ? `<details><summary>修订前的原文</summary>${evidenceLink(replaced)}</details>` : ''}
 <div class="pushrow"><small>${v.verified ? '已核对位置' : v.pending ? '待核实' : '需人工复核'} · ${esc(v.scope)}</small>
 ${btn('openFact', '影响 ' + tr.length + ' 项', 'arrow', 'link slim', k)}</div></article>`;
}
function factPath(k) {
  const f = U.s.facts,
    v = f[k];
  const parents = v.parents?.map((x) => f[x]).filter(Boolean) || [];
  return `<article class="calc-step">
 <div class="pushrow"><div class="inline">${v.catalog ? pill('共享目录') : badge(v.kind)}<b>${esc(cut(factLabel(v), 80))}</b></div>${v.object && subject(v.object) ? btn('openObject', cut(objLabel(v.object), 18), 'graph', 'link slim', v.object) : ''}</div>
 ${parents.length ? `<div class="operand">${parents.map((p) => `<span>${esc(factLabel(p))} <b>${esc(cut(fval(p), 35))}</b></span>`).join('')}</div>` : ''}
 ${v.formula ? `<div class="lp-formula">${esc(v.formula)}</div>` : ''}
 ${v.formula && v.formula === v.logic ? '' : `<p class="prose">${esc(v.logic || '按选定定义读取项目记录。')}</p>`}
 <div class="outcome"><span>得到</span><strong>${esc(cut(fval(v), 500))}</strong>${btn('openFact', '反查影响', 'arrow', 'link slim', k)}</div>
 ${
   v.judgment?.functions?.length
     ? `<small>本次判断引用的规则</small><div class="actions">${v.judgment.functions
         .map((id) => {
           const def = graphData().functions[id];
           return def
             ? btn('graphDefinition', cut(def.label || id, 32), 'fn', 'slim', 'fn:' + id)
             : `<span>${esc(id)} · 历史版本</span>`;
         })
         .join('')}</div>`
     : ''
 }
 ${
   v.methods?.length
     ? `<small>适用的规则说明</small><div class="actions">${v.methods
         .map((m) => {
           const ref = sourceFunction(m.id, m.version);
           const text = cut(m.title, 25) + ' · v' + m.version;
           return ref
             ? btn('graphDefinition', text, 'fn', 'slim', 'fn:' + ref[0])
             : `<span>${esc(text)} · 历史版本</span>`;
         })
         .join('')}</div>`
     : ''
 }
 ${catalogEvidence(v.catalog)}
 ${v.evidence?.length ? v.evidence.map((e) => evidenceLink(e)).join('') : ''}</article>`;
}
function detail(t) {
  if (!t)
    return `<div class="card">${empty(U.traceFocus ? '没有引用此依据的页面' : '选择一个要素', '从页面要素或输入条件开始溯源。', 'flow')}</div>`;
  const page = byId(t.pageId),
    i = tokenItem(t.id),
    o = t.origin;
  const inputs = t.path.filter((k) => U.s.facts[k].kind === 'input' || U.s.facts[k].catalog?.action === 'read'),
    derived = t.path.filter((k) => !inputs.includes(k));
  const sourceCount = new Set(
    t.path.flatMap((k) => U.s.facts[k].catalog?.source || U.s.facts[k].evidence?.map((e) => e.ref).filter(Boolean) || [])
  ).size;
  const output = rawTitle(t);
  const edited = o.type === 'manual' || o.type === 'model';
  const info =
    t.status === 'pending'
      ? '上游信息仍待核实。不能从未知条件推断确定数量。'
      : t.status === 'edited'
        ? '包含人工或模型变更。以下原文仅说明可核对的部分，修改本身需要独立复核。'
        : t.status === 'unbound'
          ? '该业务内容缺少可采信的依据。'
          : '';
  return `<section class="trace-main">
 <article class="card tr-output"><div class="tr-lead">
 <div class="inline">${pill('第 ' + t.page + ' 页 · ' + cut(page.title, 32), 'blue')}${badge(t.status)}</div>
 <h2>${esc(cut(output, 160))}</h2>
 <p>${esc(shownLabel(t))}　·　${sourceCount} 份依据　·　${derived.length} 步处理</p>
 <div class="actions">${U.s.wikiTrace ? btn('projectProof','查条款与计算','book','',t.id) : ''}${btn('openSlide', '定位到画布', 'next', 'primary', t.id)}${btn('trInfo', '要素明细', 'info', '', t.id)}</div>
 </div>
 <button class="tr-art" data-act="openSlide" data-arg="${esc(t.id)}" title="在画布中查看">${artwork(page, i.id)}</button>
 </article>
 ${info ? tip(info, 'warn') : ''}
 <div class="lineage-rail"><span>${ic('project', 17)} 原始依据</span>${ic('arrow', 17)}<span>${ic('fn', 18)} 计算与判断</span>${ic('arrow', 17)}<span>${ic('ppt', 17)} 呈现与修订</span></div>
 <section class="card tr-block"><h3><span>01</span>原始依据</h3>
 ${
   inputs.length
     ? `<div class="source-cards">${inputs.map(factSource).join('')}</div>`
     : derived.length
       ? `<p>依据随下方的项目记录逐项展示。</p>`
       : edited
         ? `<p>该内容由 ${esc(o.by)} 在 r${o.rev} 写入，没有绑定业务数据。</p>`
         : `<p>来自 ${esc(o.ref || '页面模板')} 的固定文字或布局。此类要素不计入业务证据覆盖率。</p>`
 }
 </section>
 <section class="card tr-block"><h3><span>02</span>计算与判断</h3>
 ${derived.length ? `<div class="calc-list">${derived.map(factPath).join('')}</div>` : `<p>${inputs.length ? '直接使用上游输入，未经过中间计算。' : t.endpoints.length ? '根据两个端点生成连线。' : '此要素没有运行计算或业务判断。'}</p>`}
 </section>
 <section class="card tr-block"><h3><span>03</span>呈现与修订</h3>
 ${t.delivery && U.s.publication ? `<p>${esc(U.s.publication.catalog.variants[t.delivery.variant].name)}　·　P${t.page}　·　${esc(byId(t.pageId)?.title)}。业务值来自上述依据，参考样式只参与呈现。</p>` : ''}
 ${t.endpoints.length ? `<div class="inline">${t.endpoints.map((k) => btn('openTrace', U.s.trace[k]?.label || k, 'link', 'slim', k)).join(ic('arrow'))}</div>` : ''}
 ${t.expression ? `<div class="formula">${esc(t.expression)}</div><div class="prose">${esc(t.value)}</div>` : `<p>${i.kind === 'line' ? '按端点位置绘制连线。' : '图形的属性和尺寸保存在工作稿中。'}</p>`}
 <hr><div class="muteline">${ic(edited ? 'edit' : 'layout', 15)}<span>${edited ? esc((o.type === 'model' ? '模型提案，经确认' : '手工编辑') + ' · ' + o.by + ' · r' + o.rev + ' · ' + o.reason) : esc('模板 · ' + o.ref)}</span></div>
 ${o.prior ? `<details><summary>查看修改前文字</summary><div class="prose">${esc(o.prior)}</div></details>` : ''}
 ${t.geometryChange ? `<small>布局修订　${esc(t.geometryChange.by)} · r${t.geometryChange.rev} · ${esc(t.geometryChange.reason)}</small>` : ''}
 </section></section>`;
}
function ensure() {
  if (!Object.hasOwn(U.s.trace, U.trace)) {
    const t = U.s.trace[U.s.extension.trace] || traces().find((t) => t.direct.length) || traces()[0];
    U.trace = t?.id || '';
  }
}
export function trace() {
  ensure();
  const total = traces(),
    n = total.filter((t) => t.status !== 'template'),
    linked = n.filter((t) => t.status === 'linked');
  return `${titlebar('数据血缘', `${total.length} 个页面要素，${n.length} 个承载业务内容，${linked.length} 个有可核对的来源`, btn('byFact', '从输入反查', 'swap') + btn('file', '导出血缘', 'download', '', 'lineage'))}
 <div class="trace-grid">${picker()}<div id="tr-detail" class="scroll" data-scroll="trace-${esc(U.trace)}">${detail(U.s.trace[U.trace])}</div></div>`;
}
export function afterTrace() {
  const current = $('.tr-target.current'),
    box = $('#trace-list');
  if (current && box) {
    const b = box.getBoundingClientRect(),
      r = current.getBoundingClientRect();
    if (r.top < b.top || r.bottom > b.bottom) box.scrollTop += r.top - b.top - 66;
  }
}
function reflect() {
  const rows = traces().filter(matches);
  if (!rows.some((r) => r.id === U.trace)) U.trace = rows[0]?.id || '';
  $('#trace-list').innerHTML = pickList();
  $('#trace-list').scrollTop = 0;
  $('#tr-detail').innerHTML = detail(U.s.trace[U.trace]);
  $('#tr-detail').scrollTop = 0;
}
function choose(t, { filter = '', keep = false } = {}) {
  U.trace = t || '';
  if (!keep) {
    U.traceQuery = U.trPage = U.trFilter = '';
    U.traceFocus = filter;
  }
  if (U.view !== 'trace') navigate('trace');
  else {
    navigate('trace');
    if (matchMedia('(max-width:760px)').matches) $('#tr-detail')?.scrollIntoView({ block: 'start' });
  }
}
function focusOn(kind, id, name) {
  const filter = { kind, id, name };
  U.traceFocus = filter;
  const subset = traces().filter(focus);
  if (!subset.length) {
    U.traceFocus = '';
    const v = U.s.facts[id];
    modal(
      name,
      `<div class="vstack">${v ? (v.kind === 'input' ? factSource(id) : factPath(id)) : ''}${tip('当前工作稿没有引用此项。')}</div>`
    );
    return;
  }
  choose(subset.find((t) => t.direct.includes(id) && t.direct.length === 1)?.id || subset[0].id, { filter });
}
function byFact() {
  const f = Object.entries(U.s.facts);
  modal(
    '从输入反查',
    `<div class="vstack">${tip('选中一项，查看它直接或间接影响的所有页面要素。')}
 <h3>业务资料</h3>${Object.values(U.s.docs)
   .filter((d) => ['input', 'reference'].includes(d.role))
   .map(
     (d) =>
       `<button class="fact-row" data-act="trDoc" data-arg="${esc(d.ref)}"><span>${esc(d.name)}</span><small>${esc(d.ref)}</small>${ic('right', 15)}</button>`
   )
   .join('')}
 <h3>输入与判断</h3><div>${f.map(([k, v]) => `<button class="fact-row" data-act="openFact" data-arg="${esc(k)}"><span>${esc(factLabel(v))}</span><strong>${esc(cut(fval(v), 38))}</strong>${pill(related(k).length + ' 项')}${ic('right', 13)}</button>`).join('')}</div></div>`
  );
}
act({
  trSelect: (t) => choose(t, { keep: true }),
  openTrace: (token) => choose(token),
  openFact: (k) => focusOn('fact', k, U.s.facts[k]?.label || k),
  traceObject: (id) => focusOn('object', id, objLabel(id)),
  trDoc: (id) => focusOn('doc', id, U.s.docs[id].name),
  byFact,
  trReset: () => choose(U.trace),
  trInfo: (k) => {
    const t = U.s.trace[k],
      i = tokenItem(k);
    modal(
      '要素明细',
      `<div class="vstack"><h3>${esc(shownLabel(t))}</h3><div class="prose">${esc(rawTitle(t))}</div>
 <small>PowerPoint 对象名</small><code>kw:${esc(t.id)}</code>
 <p>修订 r${U.s.rev}　·　${esc(t.scope.join('、') || '页面模板')}　·　${esc(i.kind)}</p>
 <p>${i.points ? '端点　' + i.points.join('，') : '坐标　' + i.x + '，' + i.y + '　尺寸　' + i.w + ' × ' + i.h}</p>
 <details><summary>查看完整记录</summary><pre class="prose">${esc(JSON.stringify(t, null, 2))}</pre></details></div>`
    );
  },
});
U.inputs['trace-query'] = (v) => {
  U.traceQuery = v;
  reflect();
};
U.changes['trace-page'] = (v) => {
  U.trPage = v;
  reflect();
};
U.changes['trace-filter'] = (v) => {
  U.trFilter = v;
  reflect();
};
