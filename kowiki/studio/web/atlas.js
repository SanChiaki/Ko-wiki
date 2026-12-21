// One definition explorer shared by the panorama and its focused neighborhoods.
import { U, $, $$, act, btn, cut, display, esc, ic, ico, modal, navigate, pill, search } from './ui.js';
import {
  arc,
  canTrace,
  concepts,
  description,
  distinct,
  explanation,
  graphData as data,
  implementation,
  isFlow,
  label,
  linkName,
  linksOf,
  neighborhood,
  object as obj,
  objectForPath,
  questionTarget,
  title,
} from './definitions.js';
import { ontologyMap } from './ontology-map.js';

const narrow = window.matchMedia('(max-width:760px)');
narrow.addEventListener('change', () => {
  if (U.view === 'graph' && U.gMode === 'atlas' && U.s) {
    fit();
    U.render();
  }
});
const getA = () =>
  (U.atlas ||= {
    select: '',
    link: '',
    impl: '',
    tab: 'objects',
    focus: false,
    big: false,
    query: '',
    z: 1,
    x: 0,
    y: 0,
  });
const short = (s, n) => cut(String(s || ''), n);
const icon = (type, size = 15) => `<i class="ont-${type} at-icon">${ic(concepts[type][1], size)}</i>`;
const kind = (type) => `<span class="ont-${type} at-kind">${icon(type)}${concepts[type][0]}</span>`;
const current = (a) => a.link || a.impl || a.select;
const listButtons = (ids) =>
  distinct(ids)
    .map(
      (k) =>
        `<button data-act="atPick" data-arg="${esc(k)}" class="at-tag" title="${esc(k)}">${esc(label(k))}</button>`
    )
    .join('');
const implButton = (t, k) =>
  `<button data-act="atImpl" data-arg="${esc(t + ':' + k)}" class="at-branch" title="${esc(description(data()[t][k]))}">${icon(t)}<span>${esc(title(data()[t][k], k))}</span>${ic('right', 13)}</button>`;

function row(type, k, v) {
  const a = getA(),
    chosen = a.tab === type && current(a) === k;
  const link = type === 'links',
    o = type === 'objects';
  const name = link ? linkName(v) : o ? label(k) : title(v, k);
  const hint = link
    ? label(v.from) + ' → ' + label(v.to)
    : o
      ? v.role === 'decision'
        ? '决策点'
        : Object.keys(v.properties || {}).length + ' 属性'
      : '';
  const action = link ? 'atLink' : o ? 'atPick' : 'atImpl';
  const fields = Object.entries(v.properties || {}).flatMap(([field, s]) => [field, s.label]);
  const match = [k, name, hint, v.name, v.as_role, ...(v.aliases || []), ...fields, description(v)].join(' ');
  return `<button data-act="${action}" data-arg="${esc(link || o ? k : type + ':' + k)}" data-filter="${esc(match)}" title="${esc(name + ' · ' + (link ? hint : k))}" class="at-tree-btn ${chosen ? 'chosen' : ''}" aria-pressed="${chosen}">${icon(type, 14)}
  <span>${esc(name)}${link ? `<small>${esc(hint)}</small>` : ''}</span>
  ${o ? `<small class="${v.role === 'decision' ? 'at-role' : ''}">${esc(hint)}</small>` : ''}</button>`;
}
function tree(drawer = false) {
  const a = getA();
  const sections = Object.entries(concepts).map(([type, [name]]) => {
    const entries = Object.entries(data()[type]);
    return `<details ${type === a.tab ? 'open' : ''} class="at-tree-section" data-type="${type}">
      <summary>${ic('down', 12)}${icon(type, 16)}${name}<small>${entries.length}</small></summary>
      <div class="at-section-list scroll" data-scroll="${drawer ? 'drawer' : 'index'}-${type}">${entries.map(([k, v]) => row(type, k, v)).join('') || '<small class="at-none">暂无定义</small>'}</div>
      </details>`;
  });
  return `<aside class="at-tree card"><div class="at-nav-top"><strong>${ic('stack', 16)}本体目录</strong>${ico('atReset', 'refresh', '回到本体总览')}</div>
   <div class="at-search">${search(drawer ? 'at-finder' : 'at-search', '查找定义与属性', a.query)}</div>
   <div class="at-tree-body scroll" data-scroll="at-tree-${a.tab}">${sections.join('')}
   <small class="at-no-match" hidden>没有匹配的定义</small></div></aside>`;
}

function meta() {
  const hints = {
    objects: '描述事物及其属性。需要追溯的决策也可以建成对象。',
    links: '带箭头的实线连接两个对象，方向遵循链接定义。',
    functions: '读取属性，完成核验或计算，可以返回一个结果。',
    actions: '声明允许的操作、核验条件和输出。',
  };
  const owners = Object.keys(data().objects).filter(
    (k) => obj(k).actions?.length || obj(k).functions?.length
  );
  return `<div class="at-ins-head"><h2>读懂这张图</h2></div>
   <div class="at-guide">${Object.keys(concepts)
     .map((t) => `<div>${kind(t)}<p>${hints[t]}</p></div>`)
     .join('')}</div>
   ${
     owners.length
       ? `<section><h3>查看对象的函数与动作</h3>${owners
           .slice(0, 5)
           .map(
             (k) =>
               `<button class="at-go" data-act="atPick" data-arg="${esc(k)}">${icon('objects')}${esc(label(k))}${ic('right', 14)}</button>`
           )
           .join('')}</section>`
       : ''
   }
   ${origin('')}`;
}

function origin(id) {
  const s = U.s,
    g = data(),
    sel = s.selection || {},
    own = Object.values(s.knowledge?.entries || {}).filter((x) => x.object === id);
  const refs = distinct(own.flatMap((x) => (x.evidence || []).map((e) => e.ref)));
  const rows = (s.conversations || []).filter((v) => v.object === id);
  return `<section class="at-origin"><h3>来源与状态</h3><button class="at-line-link" data-act="gModules">${ic('stack', 15)}${esc(sel.candidate ? '候选 · ' + sel.candidate : sel.lock ? '版本锁 · ' + sel.lock : '项目选版')}${ic('right', 14)}</button>
 ${id ? `<p>${esc(id.split('.')[0])} · ${esc(g.modules[id.split('.')[0]] || '当前定义')}</p>` : ''}
 ${rows.length ? `<p>关联访谈 ${rows.length} 条，其中 ${rows.filter((v) => v.simulation_only).length} 条为模拟记录。</p>` : ''}
 ${refs.length ? `<small>关联资料</small><p>${refs.map((ref) => esc(s.docs[ref]?.name || ref)).join('、')}</p>` : ''}
 ${id ? btn('libraryObject', '查看相关知识', 'book', 'slim', id) : ''}</section>`;
}

function features(id) {
  const v = obj(id);
  if (!v) return '';
  const declared = Object.entries(v.properties || {});
  const facts = Object.entries(U.s.facts).filter(([, f]) => f.object === id);
  const keys = new Set(facts.map(([k]) => k));
  const affected = Object.values(U.s.trace).filter((r) => r.path.some((k) => keys.has(k)));
  const pageCount = new Set(affected.map((t) => t.page)).size;
  const methods = Object.entries(data().methods).filter(([, m]) => m.applies_to?.includes(id));
  return `${affected.length ? `<button class="at-go" data-act="traceObject" data-arg="${esc(id)}">${ic('flow', 16)}影响 ${pageCount} 页 · ${affected.length} 个要素${ic('arrow', 14)}</button>` : ''}
 ${facts.length ? `<details ${facts.length <= 3 ? 'open' : ''}><summary>项目数据与判断 · ${facts.length}</summary>${facts.map(([k, f]) => `<button class="at-fact" data-act="openFact" data-arg="${esc(k)}"><small>${esc(short(f.label, 44))}</small><b>${esc(short(display(f.value) + (f.value != null ? f.unit || '' : ''), 76))}</b></button>`).join('')}</details>` : ''}
 ${declared.length ? `<details ${v.role !== 'decision' ? 'open' : ''}><summary>属性 · ${declared.length}</summary>${declared.map(([k, r]) => `<div class="at-field"><span title="${esc(k)}">${esc(r.label || k)}</span><small>${esc(r.unit || r.type || '未指定')}</small></div>`).join('')}</details>` : ''}
 ${methods.length ? `<section><h3>已选经验</h3>${methods.map(([k, m]) => btn('graphDefinition', m.title, 'book', 'slim', 'method:' + k)).join('')}</section>` : ''}`;
}

function fields(paths) {
  return `<ul>${paths
    .map((path) => {
      const owner = objectForPath(path),
        key = path.split('.').at(-1);
      const text =
        owner === path
          ? label(path)
          : owner
            ? label(owner) + ' · ' + (obj(owner).properties?.[key]?.label || key)
            : path;
      return `<li title="${esc(path)}">${esc(text)}</li>`;
    })
    .join('')}</ul>`;
}
function operationDetail(it) {
  const v = it.def,
    action = it.tab === 'actions';
  const targets = action
    ? it.criteria
    : Object.keys(data().actions).filter((k) => data().actions[k].criteria?.includes(it.key));
  return `<div class="at-ins-head">${kind(it.tab)}
      <h2>${esc(title(v, it.key))}</h2><small>${esc(it.key)}</small>
      <div class="at-tags">${it.owners.length ? listButtons(it.owners) : '<small>尚未绑定对象</small>'}</div>
    </div>
    <section><h3>${action ? '动作说明' : v.kind === 'calculation' ? '计算逻辑' : '核验逻辑'}</h3>
      <p>${esc(description(v) || '没有补充说明')}</p>
      ${v.applies_when ? `<p>适用条件　${esc(explanation(v.applies_when))}</p>` : ''}
      ${v.exceptions?.length ? `<p>例外　${esc(explanation(v.exceptions))}</p>` : ''}
      ${targets.length ? `<h4>${action ? '核验函数' : '用于动作'}</h4>${targets.map((k) => implButton(action ? 'functions' : 'actions', k)).join('')}` : ''}
    </section>
    <section class="at-rw">
      ${it.fields.length ? `<h3>读取${action && it.criteria.length ? '（含核验函数）' : ''}</h3>${fields(it.fields)}` : ''}
      ${it.changed.length ? `<h3>${action ? '创建或写入' : '返回属性'}</h3>${fields(it.changed)}` : ''}
      ${it.outputs.length ? `<h3>声明的输出名称</h3><div class="at-tags">${it.outputs.map((t) => pill(t, 'amber')).join('')}</div>` : ''}
      ${action && !it.changed.length ? '<p>此动作未声明创建或修改对象。</p>' : ''}
    </section>
    ${btn('graphDefinition', '完整定义', 'stack', 'slim', (action ? 'action:' : 'fn:') + it.key)}`;
}
function linkItem(id, key, v) {
  const forward = v.from === id;
  return `<button class="at-branch" data-act="atLink" data-arg="${esc(key)}">${icon('links')}
    <span>${esc(linkName(v))}<small>${forward ? '→' : '←'} ${esc(label(forward ? v.to : v.from))}</small></span>${ic('right', 13)}</button>`;
}
function linkDetail(v) {
  const [a, b] = arc(v);
  const fields = Object.entries(v.fields || {});
  const endpoints = (a, b) =>
    `<div class="at-tags">${listButtons([a])}${ic('arrow', 15)}${listButtons([b])}</div>`;
  return `<div class="at-ins-head">${kind('links')}<h2>${esc(linkName(v))}</h2><small>${esc([v.module, v.name].filter(Boolean).join(' · '))}</small></div>
    <section><h3>定义方向</h3>${endpoints(v.from, v.to)}
      ${v.as_role ? `<p>关系角色　${esc(v.as_role)}</p>` : ''}
      ${['qualification', 'cardinality', 'takes'].map((key, i) => (v[key] ? `<p>${['限定条件', '基数', '取值'][i]}　${esc(explanation(v[key]))}</p>` : '')).join('')}
    </section>
    ${
      isFlow(v)
        ? `<section><h3>信息流向 · ${v.role === 'input' ? '输入' : '输出'}</h3>${endpoints(a, b)}
      ${v.role === 'input' ? '<p>输入链接指向被读取的对象。决策流从提供数据的对象画向使用者。</p>' : ''}
      ${canTrace(v.from) ? btn('openFlow', '查看决策流', 'flow', 'slim', v.from) : ''}</section>`
        : ''
    }
    ${fields.length ? `<section><h3>关联属性 · ${fields.length}</h3>${fields.map(([k, u]) => `<div class="at-field"><span title="${esc(k)}">${esc(obj(v.to)?.properties?.[k]?.label || k)}</span><small>${esc(u || '')}</small></div>`).join('')}</section>` : ''}`;
}
function inspector(a, item) {
  if (item) return operationDetail(item);
  if (a.link) return linkDetail(data().links[a.link]);
  const id = a.select,
    o = obj(id);
  if (!o) return meta();
  const links = linksOf(id);
  const dec = o.role === 'decision';
  return `<div class="at-ins-head">
     <div class="inline">${kind('objects')}${dec ? pill('决策点', 'blue') : ''}</div>
     <h2>${esc(label(id))}</h2><small>${esc(id)}</small>
     ${o.description ? `<p>${esc(o.description)}</p>` : ''}
     ${o.identity ? `<p>识别范围　${esc(o.identity)}</p>` : ''}
     ${o.parents?.length ? `<div class="at-tags">继承自 ${listButtons(o.parents)}</div>` : ''}
     <div class="at-tools">
     ${canTrace(id) ? btn('openFlow', '查看决策流', 'flow', 'slim primary', id) : ''}
     ${U.s.controls?.[id] ? btn('trial', '试算', 'swap', 'slim', id) : ''}
     ${dec ? btn('askObject', '发起访谈', 'interview', 'slim', id) : ''}</div>
    </div>
    ${links.length ? `<details open><summary>${icon('links')}链接 · ${links.length}</summary>${links.map(([k, l]) => linkItem(id, k, l)).join('')}</details>` : ''}
    ${['functions', 'actions'].map((t) => (o[t]?.length ? `<details open><summary>${icon(t)}${concepts[t][0]} · ${o[t].length}</summary>${o[t].map((k) => implButton(t, k)).join('')}</details>` : '')).join('')}
    ${features(id)}
    ${origin(id)}`;
}

function legend() {
  return `<div class="at-legend">${Object.entries(concepts)
    .map(([t, [n]]) => `<span data-type="${t}">${icon(t, 16)}${n}</span>`)
    .join('')}<span class="at-hint">滚轮缩放 · 拖动平移</span>
    <div class="at-zooms">${ico('atZoom', 'minus', '缩小图谱', '0.85')}<button id="at-zoom-pct" data-act="atFit" title="适应画布">100%</button>${ico('atZoom', 'add', '放大图谱', '1.2')}</div>
  </div>`;
}
export function atlas() {
  const a = getA();
  if (current(a) && !data()[a.tab]?.[current(a)])
    Object.assign(a, { select: '', link: '', impl: '', tab: 'objects', focus: false });
  const item = a.impl && implementation(a.tab, a.impl);
  return `<div class="atlas ${a.big ? 'is-wide' : ''}">
    ${tree()}
    <section class="at-center card">
      <div class="at-bar">
        ${ico('atBrowse', 'panel', '打开本体目录', '', 'at-browse')}
        <b>${ic('graph', 16)}${a.focus ? (item ? '绑定与依赖' : '关联定义') : '全部定义'}</b>
        <div class="push"></div>
        ${current(a) ? btn('atDetails', '详情', '', 'slim at-details') + btn('atFocus', a.focus ? '显示全部' : '只看关联', 'filter', 'slim ' + (a.focus ? 'active' : '')) : ''}
        ${btn('atReset', '还原视角', 'refresh', 'slim plain')}
        ${ico('atWide', a.big ? 'close' : 'zoom', a.big ? '退出大图' : '展开大图')}
      </div>
      <div class="at-stage">${ontologyMap(a, item, narrow.matches)}</div>
      ${a.focus && item ? '<div class="at-path-note">虚线表示函数或动作的依赖，不计入对象链接。</div>' : ''}
      ${legend()}
    </section>
    <aside class="at-inspector card scroll" data-scroll="at-info-${a.tab}-${esc(current(a))}">${inspector(a, item)}</aside>
  </div>`;
}
function pan() {
  const a = getA(),
    v = $('#at-graph .at-viewport');
  if (!v) return;
  v.closest('svg').classList.toggle('magnified', a.z !== 1);
  v.setAttribute('transform', `translate(${a.x} ${a.y}) scale(${a.z})`);
  $('#at-zoom-pct').textContent = Math.round(a.z * 100) + '%';
}
function zoom(k, p) {
  const a = getA(),
    el = $('#at-graph');
  if (!el) return;
  const z = Math.min(6, Math.max(0.45, a.z * k));
  p = p || { x: el.viewBox.baseVal.width / 2, y: el.viewBox.baseVal.height / 2 };
  a.x = p.x - ((p.x - a.x) * z) / a.z;
  a.y = p.y - ((p.y - a.y) * z) / a.z;
  a.z = z;
  pan();
}
function fit() {
  Object.assign(getA(), { x: 0, y: 0, z: 1 });
  pan();
}
function searchKey(e) {
  if (e.key === 'Enter') {
    e.preventDefault();
    e.target.closest('.at-tree').querySelector('details[open] [data-filter]:not([hidden])')?.click();
  }
}
function filter(value) {
  const q = value.trim().toLowerCase();
  for (const el of $$('.at-tree [data-filter]'))
    el.hidden = !!q && !el.dataset.filter.toLowerCase().includes(q);
  for (const part of $$('.at-tree-section')) {
    part.hidden = !!q && !part.querySelector('[data-filter]:not([hidden])');
    if (q) {
      part.removeAttribute('name');
      part.open = true;
    } else {
      part.open = part.dataset.type === getA().tab;
      part.setAttribute('name', part.closest('.at-side-browser') ? 'drawer-index' : 'definition-index');
    }
  }
  for (const warning of $$('.at-no-match'))
    warning.hidden = !!$('.at-tree-section:not([hidden])', warning.closest('.at-tree'));
}
export function afterAtlas() {
  const a = getA(),
    el = $('#at-graph'),
    input = $('#at-search');
  if (input) {
    input.value = a.query;
    filter(a.query);
    input.addEventListener('keydown', searchKey);
  }
  if (!el) return;
  pan();
  const selected = $('.at-tree-btn.chosen');
  if (selected && !selected.hidden && !narrow.matches) selected.scrollIntoView({ block: 'nearest' });
  const coords = (e) => new DOMPoint(e.clientX, e.clientY).matrixTransform(el.getScreenCTM().inverse());
  el.addEventListener(
    'wheel',
    (e) => {
      if (narrow.matches && !e.ctrlKey && !e.metaKey) return;
      e.preventDefault();
      zoom(Math.exp(-e.deltaY * 0.0015), coords(e));
    },
    { passive: false }
  );
  el.addEventListener('pointerdown', (e) => {
    if (
      e.target.closest('[data-act]') ||
      e.button !== 0 ||
      (narrow.matches && e.pointerType === 'touch' && a.z === 1)
    )
      return;
    const start = coords(e),
      x = a.x,
      y = a.y;
    el.setPointerCapture(e.pointerId);
    el.onpointermove = (f) => {
      const p = coords(f);
      a.x = x + p.x - start.x;
      a.y = y + p.y - start.y;
      pan();
    };
    el.onpointerup = el.onpointercancel = () => {
      el.onpointermove = null;
    };
  });
}

function select(id, tab = 'objects', key = '', question = '', focus = false) {
  const a = getA();
  Object.assign(a, {
    select: obj(id) ? id : '',
    tab,
    link: tab === 'links' ? key : '',
    impl: ['actions', 'functions'].includes(tab) ? key : '',
    x: 0,
    y: 0,
    z: 1,
    focus,
  });
  U.questionId = question;
  U.gSelected = a.select;
  U.gMode = 'atlas';
  U.gTransform = null;
  U.gFocus = false;
  U.gLayer = '';
  navigate('graph');
}

export function showAtlas(id, question = '') {
  const a = getA();
  a.big = false;
  a.query = '';
  select(id, 'objects', '', question, !!question);
}
function contextFor(type, key) {
  const target = questionTarget(U.questionId);
  return target && neighborhood(target)[type].includes(key) ? U.questionId : '';
}
act({
  atPick: (id) => {
    if (U.view !== 'graph') return showAtlas(id);
    select(id, 'objects', '', contextFor('objects', id), !!id && getA().focus);
  },
  atLink: (key) => {
    const link = data().links[key];
    if (!link) return;
    const id = [link.from, link.to].includes(getA().select) ? getA().select : link.from;
    select(id, 'links', key, contextFor('links', key), true);
  },
  atImpl: (value, el) => {
    const i = value.indexOf(':'),
      tab = value.slice(0, i),
      key = value.slice(i + 1);
    if (!['functions', 'actions'].includes(tab)) return;
    const item = implementation(tab, key);
    if (!item) return;
    const id = [el?.dataset.owner, getA().select, ...item.owners].find((k) => item.owners.includes(k));
    select(id, tab, key, contextFor(tab, key), true);
  },
  atZoom: (k) => zoom(+k),
  atFit: fit,
  atDetails: () => $('.at-inspector')?.scrollIntoView({ block: 'start' }),
  atBrowse: () => {
    modal('本体目录', tree(true), 'at-side-browser');
    filter(getA().query);
    $('#at-finder').addEventListener('keydown', searchKey);
    $('#at-finder').focus();
  },
  atWide: () => {
    const a = getA();
    a.big = !a.big;
    fit();
    U.render();
  },
  atFocus: () => {
    const a = getA();
    a.focus = !a.focus;
    fit();
    U.render();
  },
  atReset: () => {
    const big = getA().big;
    U.atlas = null;
    getA().big = big;
    select('');
  },
});
U.inputs['at-search'] = U.inputs['at-finder'] = (q) => {
  getA().query = q;
  for (const el of $$('#at-finder,#at-search')) if (el.value !== q) el.value = q;
  filter(q);
};
