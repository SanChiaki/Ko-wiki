// A read-only projection of the loaded ontology. Questions, decisions and
// their implementations have distinct identities, even in a tiny project.
import {
  U,
  $,
  $$,
  act,
  btn,
  close,
  cut,
  display,
  empty,
  esc,
  ic,
  ico,
  modal,
  navigate,
  pill,
  search,
  tabbar,
  tip,
} from './ui.js';
const narrow = window.matchMedia('(max-width:760px)');
narrow.addEventListener('change', () => {
  if (U.view === 'graph' && U.gMode === 'atlas' && U.s) {
    fit();
    U.render();
  }
});
const data = () => U.s.graph;
const obj = (k) => data().objects[k];
const label = (k) => obj(k)?.label || k?.split('.').at(-1) || '未命名';
const distinct = (x) => Array.from(new Set(x.filter(Boolean)));
const decisions = () => Object.keys(data().objects).filter((k) => obj(k).role === 'decision');
const getA = () =>
  (U.atlas ||= {
    select: '',
    question: '',
    impl: '',
    tab: 'actions',
    focus: false,
    big: false,
    query: '',
    z: 1,
    x: 0,
    y: 0,
  });
const edges = () =>
  Object.values(data().links)
    .map((l) => ({
      a: l.role === 'input' ? l.to : l.from,
      b: l.role === 'input' ? l.from : l.to,
      kind: l.role === 'input' ? 'read' : l.role === 'output' ? 'write' : 'ref',
      link: l,
    }))
    .filter((e) => obj(e.a) && obj(e.b));
const io = (id, list = edges()) => ({
  read: distinct(list.filter((e) => e.b === id && e.kind !== 'ref').map((e) => e.a)),
  write: distinct(list.filter((e) => e.a === id && e.kind !== 'ref').map((e) => e.b)),
  ref: distinct(
    list.filter((e) => e.kind === 'ref' && (e.a === id || e.b === id)).map((e) => (e.a === id ? e.b : e.a))
  ),
});
const swatch = {
  read: ['#086b9f', '#e4f4fe', '输入'],
  write: ['#057869', '#dff7ef', '输出'],
  decision: ['#5f41c8', '#f0eaff', '决策点'],
  ref: ['#647892', '#eef2fa', '关联'],
  both: ['#b36018', '#fff3df', '读写'],
  logic: ['#5740c9', '#eee9ff', '函数或动作'],
  text: ['#ad6210', '#fff1da', '输出名称'],
};
const shade = (k, links = edges()) =>
  obj(k)?.role === 'decision'
    ? 'decision'
    : links.some((e) => e.kind === 'write' && e.b === k)
      ? 'write'
      : links.some((e) => e.kind === 'read' && e.a === k)
        ? 'read'
        : 'ref';
const objectForPath = (k) =>
  obj(k) ? k : obj(k?.slice(0, k.lastIndexOf('.'))) ? k.slice(0, k.lastIndexOf('.')) : '';
const qualify = (key, owner) => (key.includes('.') ? key : owner.split('.')[0] + '.' + key);
function implSummary(id, tab, key) {
  const g = data(),
    def = g[tab]?.[key];
  if (!def) return null;
  const checks =
    tab === 'actions' ? (def.criteria || []).map((k) => g.functions[qualify(k, key)]).filter(Boolean) : [];
  const a = distinct([...(def.reads || []), ...(def.uses || []), ...checks.flatMap((c) => c.reads || [])]);
  const b = distinct([...(def.edits || []), ...(def.creates || []), def.returns]);
  const resolve = (k) => objectForPath(k) || objectForPath(qualify(k, key));
  const reads = distinct(a.map(resolve)),
    writes = distinct(b.map(resolve));
  const outputs = (def.outputs || []).filter((v) => typeof v === 'string');
  return { id, key, tab, def, reads, writes, outputs, fields: a, changed: b, checks };
}
function descriptor(a) {
  const g = data(),
    id = a.select;
  const item = a.impl && g[a.tab]?.[a.impl] ? implSummary(id, a.tab, a.impl) : null;
  const q = a.question ? g.questions[a.question] : null;
  const focus = item ? { read: item.reads, write: item.writes, ref: [] } : io(id);
  return { id, item, q, focus };
}
const short = (s, n) => cut(String(s || ''), n);
const getTitle = (v, k) =>
  v?.label ||
  v?.title ||
  v?.outputs?.[0] ||
  short((v?.does || v?.statement || k.split('.').at(-1)).split(/[，。；]/)[0], 24);
const description = (d) => d?.statement || d?.does || d?.description || '';
const iconTypes = { actions: 'bolt', functions: 'fn', questions: 'chat' };
const sectionNames = { questions: '业务问题', actions: '动作', functions: '函数' };
const listButtons = (ids, compact = false) =>
  distinct(ids)
    .map(
      (k) =>
        `<button data-act="atPick" data-arg="${esc(k)}" class="at-tag ${shade(k)}" title="${esc(k)}">${esc(compact ? short(label(k), 13) : label(k))}</button>`
    )
    .join('');
function itemBtn(tab, k, active = false) {
  const v = data()[tab]?.[k];
  if (!v) return '';
  const text = getTitle(v, k);
  return `<button class="at-branch ${active ? 'active' : ''}" data-act="atImpl" data-arg="${esc(tab + ':' + k)}" aria-pressed="${active}" title="${esc(description(v) || text)}">${ic(iconTypes[tab], 14)}<span>${esc(short(text, 42))}</span>${ic('right', 13)}</button>`;
}
function tree(drawer = false) {
  const g = data(),
    a = getA(),
    ds = decisions(),
    qs = Object.entries(g.questions);
  const records = Object.keys(g.objects).filter((k) => !ds.includes(k));
  const order = [...ds, ...records];
  const links = edges();
  const section = (name, arr, html) =>
    arr.length
      ? `<details open class="at-tree-section"><summary>${ic('down', 12)}${esc(name)}<small>${arr.length}</small></summary>${arr.map(html).join('')}</details>`
      : '';
  const objRow = (k) =>
    `<button data-filter="${esc([k, label(k), ...Object.keys(obj(k)?.properties || {}), ...Object.values(obj(k)?.properties || {}).map((p) => p.label)].join(' '))}" data-act="atPick" data-arg="${esc(k)}" class="at-tree-btn ${k === a.select ? 'chosen' : ''}" title="${esc(label(k))}"><i class="at-dot ${shade(k, links)}"></i><span>${esc(label(k))}</span><small>${obj(k).role === 'decision' ? (obj(k).actions || []).length + ' 动作' : Object.keys(obj(k).properties || {}).length + ' 属性'}</small></button>`;
  const defRow = (tab) => (k) =>
    `<div data-filter="${esc(k + ' ' + getTitle(g[tab][k], k) + ' ' + description(g[tab][k]))}">${itemBtn(tab, k, a.tab === tab && a.impl === k)}</div>`;
  return `<aside class="at-tree card"><div class="at-nav-top"><strong>${ic('stack', 16)}结构</strong>${ico('atReset', 'refresh', '回到本体总览')}</div>
 <div class="at-search">${search(drawer ? 'at-finder' : 'at-search', '查找定义与属性', a.query)}</div>
 <div class="at-tree-body scroll" data-scroll="at-tree">${section('决策点', ds, objRow)}${section('对象', records, objRow)}
 ${section('业务问题', qs, ([k, q]) => `<button class="at-tree-btn ${a.question === k ? 'chosen' : ''}" data-act="atQuestion" data-filter="${esc(k + ' ' + q.question)}" data-arg="${esc(k)}" title="${esc(q.question)}">${ic('chat', 13)}<span>${esc(q.question)}</span></button>`)}
 ${['functions', 'actions'].map((t) => section(sectionNames[t], Object.keys(g[t]), defRow(t))).join('')}
 <small class="at-no-match" hidden>没有匹配的定义</small>
 ${order.length ? '' : empty('项目还没有定义')}</div></aside>`;
}
function layers() {
  const a = getA(),
    g = data(),
    ids = decisions(),
    qs = Object.entries(g.questions),
    d = obj(a.select);
  const related = ids.includes(a.select) ? a.select : '';
  const name = U.s.name;
  return `<section class="at-layers">
 <div class="at-goal"><button data-act="atReset" title="返回项目全貌"><span>${ic('target', 14)}交付目标</span><b>${esc(name)}</b></button>${ico('atBrowse', 'stack', '查看全部定义', '', 'at-browse')}${ico('atWide', a.big ? 'close' : 'zoom', a.big ? '退出大图' : '放大图谱')}</div>
 ${qs.length ? `<div class="at-ribbon"><span class="at-rail-label">业务问题<small>${qs.length}</small></span><div class="at-ribbon-items scroll" data-scroll="at-questions">${qs.map(([k, v], i) => `<button data-act="atQuestion" class="at-question ${k === a.question ? 'active' : ''}" data-arg="${esc(k)}" aria-pressed="${k === a.question}" title="${esc(v.question)}"><i>${String(i + 1).padStart(2, '0')}</i><span>${esc(v.question)}</span></button>`).join('')}</div>${qs.length > 3 ? ico('atAllQuestions', 'panel', '查看全部业务问题') : ''}</div>` : ''}
 ${
   ids.length
     ? `<div class="at-ribbon"><span class="at-rail-label">决策点<small>${ids.length}</small></span><div class="at-ribbon-items scroll" data-scroll="at-decisions">
 ${ids.map((k) => `<button class="at-dp ${related === k ? 'active' : ''}" data-act="atPick" data-arg="${esc(k)}" aria-pressed="${related === k}">${ic('target', 15)}<b>${esc(label(k))}</b><span>${(obj(k).functions || []).length} 函数 · ${(obj(k).actions || []).length} 动作</span></button>`).join('')}</div></div>`
     : ''
 }
 ${
   d && (d.actions?.length || d.functions?.length)
     ? `<div class="at-ribbon at-operations"><div class="at-switch">${['functions', 'actions']
         .filter((t) => d[t]?.length)
         .map(
           (t) =>
             `<button data-act="atTab" data-arg="${t}" aria-pressed="${a.tab === t}">${sectionNames[t]} ${d[t].length}</button>`
         )
         .join('')}</div>
 <div class="at-ribbon-items scroll" data-scroll="at-ops-${esc(a.tab + a.select)}">${(d[a.tab] || []).map((k) => itemBtn(a.tab, k, a.impl === k)).join('')}</div></div>`
     : ''
 }
 </section>`;
}
function access(ids, caption) {
  return `<div class="at-access"><h4>${esc(caption)} <small>${ids.length}</small></h4><div class="at-tags">${listButtons(ids) || '<small>未声明</small>'}</div></div>`;
}
function issueText(x) {
  const text = String(x),
    pairs = Object.entries(data().questions);
  const key = text.split(' ')[0];
  const hit = pairs.find(([k]) => k === key || k.endsWith('.' + key));
  if (!hit) return text;
  const suffix = text
    .slice(key.length)
    .trim()
    .replace('仍为 hypothesis', '仍为假设')
    .replace('仍为 open', '尚未解决');
  return short(hit[1].question || hit[0], 25) + '　' + suffix;
}
function meta() {
  let s = U.s,
    g = data(),
    n = (k) => Object.keys(g[k] || {}).length;
  const counts = [
    [n('objects'), '对象', 'cube'],
    [n('links'), '关系', 'link'],
    [decisions().length, '决策点', 'target'],
    [n('questions'), '业务问题', 'chat'],
    [n('functions'), '函数', 'fn'],
    [n('actions'), '动作', 'bolt'],
  ];
  return `<div class="at-ins-head">${pill(s.selection?.candidate ? '候选试用' : s.demo ? '合成示例' : '项目定义', 'blue')}<h2>${esc(s.name)}</h2></div>
 <div class="at-counts">${counts.map(([m, t, k]) => `<div>${ic(k, 16)}<b>${m}</b><span>${t}</span></div>`).join('')}</div>
 <section><h3>从哪里看起</h3><p>选择业务问题，查看它对应的对象和验收要求。再点决策点，沿输入和输出追踪它会影响的交付内容。</p>
 ${decisions()
   .slice(0, 4)
   .map(
     (k) =>
       `<button class="at-go" data-act="atPick" data-arg="${esc(k)}">${ic('target', 15)}${esc(label(k))}${ic('right', 14)}</button>`
   )
   .join('')}</section>
 ${s.issues?.length ? `<section class="at-cautions"><h3>${ic('alert', 14)} 候选待核 · ${s.issues.length}</h3>${s.issues.map((x) => `<p>${esc(issueText(x))}</p>`).join('')}</section>` : ''}
 ${s.guidance ? `<details><summary>项目经验</summary><p class="prose">${esc(s.guidance)}</p></details>` : ''}${origin('')}`;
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
function actionDetail(d) {
  const it = d.item,
    def = it.def,
    fields = (parts) =>
      distinct(
        parts.map((p) => {
          const id = objectForPath(p),
            f = p.split('.').at(-1);
          return id === p ? label(id) : id ? label(id) + ' · ' + (obj(id).properties?.[f]?.label || f) : p;
        })
      )
        .map((s) => `<li>${esc(s)}</li>`)
        .join('');
  return `<div class="at-ins-head">${pill(it.tab === 'actions' ? '业务动作' : def.kind === 'calculation' ? '计算函数' : '核验函数', it.tab === 'actions' ? 'green' : 'blue')}
 <h2>${esc(getTitle(def, it.key))}</h2>${d.id ? btn('atPick', label(d.id), 'back', 'slim plain', d.id) : ''}</div>
 <section><h3>${it.tab === 'actions' ? '动作说明' : '判断逻辑'}</h3><p>${esc(description(def) || '没有补充说明')}</p>
 ${it.checks.map((f) => `<p>${esc(f.statement)}</p>`).join('')}
 ${def.exceptions?.length ? `<p>例外　${esc(display(def.exceptions))}</p>` : ''}
 ${def.applies_when ? `<p>适用条件　${esc(display(def.applies_when))}</p>` : ''}</section>
 <section class="at-rw">
 ${access(it.reads, '读取对象')}${it.fields.length ? `<ul>${fields(it.fields)}</ul>` : ''}
 ${access(it.writes, it.tab === 'actions' ? '创建或写入' : '返回字段所属对象')}${it.changed.length ? `<ul>${fields(it.changed)}</ul>` : ''}
 ${it.outputs.length ? `<h4>声明的输出名称</h4><div class="at-tags">${it.outputs.map((t) => pill(t, 'amber')).join('')}</div>` : ''}
 ${!it.reads.length && !it.writes.length ? tip('尚未声明对象级读写。图中保留所属决策的上下文，输出名称单列。', 'warn') : ''}</section>
 ${btn('graphDefinition', '展开完整定义', 'stack', 'slim', (it.tab === 'actions' ? 'action:' : 'fn:') + it.key)}
 ${origin(d.id)}`;
}
function inspector() {
  const a = getA(),
    d = descriptor(a),
    owner = obj(d.id);
  if (d.item) return actionDetail(d);
  if (!owner && !d.q) return meta();
  const io = d.focus,
    dec = owner?.role === 'decision',
    ctl = U.s.controls?.[d.id];
  const questions = Object.entries(data().questions).filter(([, q]) => q.object === d.id);
  const room = `<div class="at-tools">
 ${ctl ? btn('trial', '改变输入试算', 'swap', 'slim primary', d.id) : ''}
 ${dec ? btn('askObject', '发起访谈', 'interview', 'slim', d.id) : ''}
 ${d.id ? btn('atClassic', '查看决策流', 'flow', 'slim', d.id) : ''}</div>`;
  return `${d.q ? `<section class="at-question-focus">${pill('业务问题', 'blue')}<h3>${esc(d.q.question)}</h3><small>验收要求</small><p>${esc(d.q.acceptance || '未声明')}</p></section>` : ''}
 ${
   owner
     ? `<div class="at-ins-head">${pill(dec ? '决策点' : '业务对象', dec ? 'violet' : 'blue')}<h2>${esc(label(d.id))}</h2><p>${esc(owner.description || owner.identity || '')}</p>${room}</div>
 ${dec ? `<section class="at-rw">${access(io.read, '决策输入')}${access(io.write, '输出与影响')}</section>` : ''}
 ${['functions', 'actions'].map((t) => (owner[t]?.length ? `<details open class="at-decls"><summary>${t === 'functions' ? '判断逻辑' : '业务动作'} · ${owner[t].length}</summary>${owner[t].map((k) => itemBtn(t, k)).join('')}</details>` : '')).join('')}
 ${!dec ? `<section class="at-rw">${io.read.length ? access(io.read, '上游') : ''}${io.write.length ? access(io.write, '下游') : ''}${io.ref.length ? access(io.ref, '关联对象') : ''}</section>` : ''}
 ${features(d.id)}
 ${questions.length && !d.q ? `<details><summary>关联业务问题 · ${questions.length}</summary>${questions.map(([k, q]) => btn('atQuestion', q.question, 'chat', 'link slim', k)).join('')}</details>` : ''}
 ${origin(d.id)}`
     : tip('当前问题未绑定对象。')
 }`;
}
// Only formal object paths enter the read/write picture. A free-text output
// stays a separate label. No inferred edge is silently added to the ontology.
export function network(a) {
  const d = descriptor(a),
    g = data(),
    list = edges(),
    item = d.item,
    ids = Object.keys(g.objects);
  let nodes = ids.map((k) => ({ k, text: label(k), type: shade(k, list) })),
    paths = list;
  let focus = d.id;

  if (item) {
    const token = 'impl:' + item.key;
    nodes.push({ k: token, text: getTitle(item.def, item.key), type: 'logic' });
    focus = token;
    paths = [
      ...list,
      ...item.reads.map((k) => ({ a: k, b: token, kind: 'read' })),
      ...item.writes.map((k) => ({ a: token, b: k, kind: 'write' })),
    ];
    if (d.id && !item.reads.includes(d.id) && !item.writes.includes(d.id))
      paths.push({ a: d.id, b: token, kind: 'bind' });
    item.outputs.forEach((text, i) => {
      const key = 'output:' + i;
      nodes.push({ k: key, text, type: 'text' });
      paths.push({ a: token, b: key, kind: 'named' });
    });
  }
  const active = new Set(focus ? [focus] : []);
  for (const e of paths) {
    e.on = !!focus && (e.a === focus || e.b === focus);
    if (e.on) {
      active.add(e.a);
      active.add(e.b);
    }
  }
  if (!focus) for (const n of nodes) active.add(n.k);
  if (a.focus) {
    nodes = nodes.filter((n) => active.has(n.k));
    paths = paths.filter((e) => active.has(e.a) && active.has(e.b));
  }
  for (const n of nodes) {
    n.lit = active.has(n.k);
    n.picked = n.k === focus;
    const left = paths.some((e) => e.on && e.a === n.k && e.kind !== 'ref');
    const right = paths.some((e) => e.on && e.b === n.k && e.kind !== 'ref');
    // A decision can itself be downstream of the selected input. Keep its icon and direction.
    n.downstream = right && !left;
    if (!['decision', 'logic', 'text'].includes(n.type) && focus && n.lit)
      n.type = left && right ? 'both' : left ? 'read' : right ? 'write' : 'ref';
  }
  return { nodes, paths, focus };
}
function positions(map, mini = false) {
  const phone = !mini && narrow.matches;
  const n = map.nodes.length,
    base = mini || phone ? 365 : 787;
  const maxCols = mini || phone ? 3 : n <= 12 ? 5 : n <= 29 ? 7 : n <= 55 ? 8 : 10;
  const width = mini || phone ? base : Math.max(base, maxCols * 124);
  const mid = map.nodes.filter((t) => t.picked || (!map.focus && t.type === 'decision'));
  const rest = map.nodes.filter((t) => !mid.includes(t));
  const right = rest.filter((t) => t.downstream || t.type === 'write' || t.type === 'text');
  const left = rest.filter((t) => !right.includes(t));
  const bands = [];
  const arrange = (items, cols, mode) => {
    if (!items.length) return;
    const count = Math.ceil(items.length / cols);
    let i = 0;
    for (let j = 0; j < count; j++) {
      const size = Math.ceil((items.length - i) / (count - j));
      bands.push({ items: items.slice(i, i + size), mode });
      i += size;
    }
  };
  // Keep inputs, the selected decision and outputs in separate rows.
  arrange(left, maxCols, 'in');
  arrange(mid, Math.min(4, maxCols), 'middle');
  arrange(right, maxCols, 'out');
  const h = mini || phone ? 98 : n <= 10 ? 121 : n < 19 ? 100 : 93;
  const height = Math.max(mini ? 210 : 355, h * bands.length + 31);
  const gap = (height - 26) / Math.max(1, bands.length);
  const pos = new Map();
  for (const [r, b] of bands.entries()) {
    const count = b.items.length,
      span = count === 1 ? 0 : Math.min(width - 123, (count - 1) * (mini ? 119 : count <= 3 ? 212 : 161));
    b.items.forEach((node, i) => {
      const frac = count === 1 ? 0 : i / (count - 1) - 0.5;
      const x = width / 2 + frac * span + (count > 2 && span < width - 130 ? (r % 2 ? -12 : 12) : 0);
      const bend = count > 2 ? Math.cos((i + r * 0.5) * 2.4) * Math.min(gap * 0.07, 8) : 0;
      const y = gap * (r + 0.5) - 3 + bend;
      pos.set(node.k, {
        ...node,
        x,
        y,
        r: node.picked ? 24 : node.type === 'decision' ? 21 : mini ? 14 : 17,
        index: r,
      });
    });
  }
  return { width, height, pos };
}
function caption(text, wide) {
  const letters = Array.from(text);
  let s = [''],
    w = 0;
  for (const c of letters) {
    const v = /[^\u0000-\u00ff]/.test(c) ? 1 : 0.58;
    if (w + v > wide) {
      if (s.length === 2) {
        s[1] = s[1].slice(0, -1) + '…';
        break;
      }
      s.push('');
      w = 0;
    }
    s[s.length - 1] += c;
    w += v;
  }
  // Balance labels without splitting short identifiers such as LLD or LTE.
  if (s.length === 2 && !s[1].endsWith('…')) {
    const widths = letters.map((c) => (/[^\u0000-\u00ff]/.test(c) ? 1 : 0.58));
    const total = widths.reduce((x, y) => x + y, 0);
    let best = Infinity,
      left = 0;
    for (let i = 1; i < letters.length; i++) {
      left += widths[i - 1];
      if (left > wide || total - left > wide) continue;
      const breaksWord = /[a-z0-9]/i.test(letters[i - 1]) && /[a-z0-9]/i.test(letters[i]);
      const score = Math.abs(2 * left - total) + (breaksWord ? wide : 0);
      if (score < best) {
        s = [letters.slice(0, i).join(''), letters.slice(i).join('')];
        best = score;
      }
    }
  }
  return s;
}
function symbol(t, mini = false) {
  const [stroke, fill, captionText] = swatch[t.type];
  const actName = ['logic', 'text'].includes(t.type) ? '' : mini ? 'localObject' : 'atPick';
  const title = t.text + ' · ' + captionText;
  const attrs = actName
    ? `role="button" data-act="${actName}" data-arg="${esc(t.k)}" tabindex="0" aria-label="${esc(title)}"`
    : '';
  const solid = t.picked || t.type === 'decision' || t.type === 'logic';
  const lines = caption(t.text, mini ? 6.35 : t.picked || t.type === 'logic' ? 9 : 7.25);
  const icon = {
    decision: 'target',
    read: 'cube',
    write: 'stack',
    both: 'swap',
    logic: 'bolt',
    ref: 'cube',
    text: 'file',
  }[t.type];
  return `<g class="at-node ${t.picked ? 'picked' : ''} ${!t.lit ? 'at-fade' : ''}" transform="translate(${t.x} ${t.y})" ${attrs} data-role="${t.type}"><title>${esc(title)}</title>
 ${t.picked ? `<circle r="${t.r + 6}" fill="none" stroke="${stroke}" stroke-width="2" stroke-opacity=".36"/>` : ''}
 <circle r="${t.r}" stroke-width="1.8" stroke="${stroke}" fill="${solid ? stroke : fill}"/>
 <g transform="translate(${mini ? -7 : -9} ${mini ? -7 : -9})" color="${solid ? '#fff' : stroke}">${ic(icon, mini ? 14 : 18)}</g>
 <text text-anchor="middle" font-size="${mini ? 15.3 : 15.1}" font-weight="${t.picked ? 750 : 600}" stroke="#fff" stroke-width="5" stroke-linejoin="round" paint-order="stroke" fill="${t.picked ? stroke : '#233950'}">${lines.map((s, i) => `<tspan x="0" y="${t.r + 19 + i * 17}">${esc(s)}</tspan>`).join('')}</text></g>`;
}

function edgePath(e, pos) {
  const a = pos.get(e.a),
    b = pos.get(e.b);
  if (!a || !b) return '';
  const dx = b.x - a.x,
    dy = b.y - a.y,
    d = Math.hypot(dx, dy) || 1;
  if (e.a === e.b) return `M${a.x - 6},${a.y - a.r}c-35,-36 47,-36 20,0`;
  const ux = dx / d,
    uy = dy / d;
  const sx = a.x + ux * a.r,
    sy = a.y + uy * a.r,
    ex = b.x - ux * (b.r + 4),
    ey = b.y - uy * (b.r + 4);
  const bend =
    a.index === b.index ? Math.min(72, d * 0.2) : Math.abs(dy) > 100 ? Math.min(37, Math.abs(dx) * 0.2) : 10;
  return `M${sx},${sy} Q${(sx + ex) / 2 + uy * bend},${(sy + ey) / 2 - (a.index === b.index ? 1 : ux) * bend} ${ex},${ey}`;
}
function frame(map, mini = false) {
  if (!map.nodes.length) return empty('当前项目没有对象定义', '先导入一份候选或模块版本。', 'graph');
  const { width, height, pos } = positions(map, mini);
  const id = mini ? 'slice' : 'main';
  const arrow = (id, c) =>
    `<marker id="${id}" markerUnits="userSpaceOnUse" markerWidth="8" markerHeight="8" refX="6" refY="3.5" orient="auto"><path d="M0 0L7 3.5L0 7Z" fill="${c}"/></marker>`;
  const colors = {
    base: '#9bacc4',
    read: swatch.read[0],
    write: swatch.write[0],
    ref: '#7a8da7',
    named: '#b77922',
    bind: '#8266b8',
  };
  const lines = map.paths
    .sort((a, b) => Number(a.on) - Number(b.on))
    .map((e) => {
      const v = e.on
        ? e.kind === 'read' || e.kind === 'write'
          ? e.a === map.focus
            ? 'write'
            : 'read'
          : e.kind
        : 'base';
      const path = edgePath(e, pos);
      const text = (pos.get(e.a)?.text || label(e.a)) + ' → ' + (pos.get(e.b)?.text || label(e.b));
      const active = e.on && ['read', 'write'].includes(v);
      return `<path d="${path}" class="at-edge ${e.on ? 'on' : ''} ${e.kind} ${!e.on && map.focus ? 'at-fade' : ''}" stroke="${colors[v]}" stroke-width="${e.on ? 2.2 : 1.15}" marker-end="url(#at-${id}-${v})"><title>${esc(text)}</title></path>${active ? `<path d="${path}" class="at-pulse ${v}" stroke="#fff" stroke-width="1.45"/>` : ''}`;
    })
    .join('');
  return `<svg class="at-svg" ${mini ? '' : 'id="at-graph"'} viewBox="0 0 ${width} ${height}" role="group" aria-label="${mini ? '访谈决策关联图' : '可交互的本体对象关系图'}" xmlns="http://www.w3.org/2000/svg">
 <defs>${Object.entries(colors)
   .map(([v, c]) => arrow('at-' + id + '-' + v, c))
   .join('')}</defs><g class="at-viewport"><g fill="none">${lines}</g>${Array.from(pos.values())
   .sort((a, b) => Number(a.lit) - Number(b.lit))
   .map((p) => symbol(p, mini))
   .join('')}</g></svg>`;
}
function legend(map, mini = false) {
  const keys = [
    'read',
    'decision',
    'write',
    'ref',
    ...['both', 'logic', 'text'].filter((k) => map.nodes.some((n) => n.type === k)),
  ];
  return `<div class="at-legend">${keys.map((k) => `<span><i class="at-dot ${k}"></i>${swatch[k][2]}</span>`).join('')}<span class="at-hint">滚轮缩放 · 拖动平移</span>${mini ? '' : `<div class="at-zooms">${ico('atZoom', 'minus', '缩小图谱', '0.85')}<button id="at-zoom-pct" data-act="atFit" title="适应画布">100%</button>${ico('atZoom', 'add', '放大图谱', '1.2')}</div>`}</div>`;
}
export function atlas() {
  const a = getA();
  if (a.select && !obj(a.select)) Object.assign(a, { select: '', question: '', impl: '' });
  const m = network(a),
    d = descriptor(a);
  return `<div class="atlas ${a.big ? 'is-wide' : ''}">
 ${tree()}<section class="at-center card">${layers()}
 <div class="at-bar"><b>${ic('graph', 16)}对象关系</b><small>${m.nodes.filter((n) => obj(n.k) && n.lit).length} / ${Object.keys(data().objects).length}</small>
 <div class="push"></div>${a.select || a.impl ? btn('atDetails', '详情', '', 'slim at-details') + btn('atFocus', a.focus ? '显示全部' : '只看关联', 'filter', 'slim ' + (a.focus ? 'active' : '')) : ''}
 ${btn('atReset', '还原视角', 'refresh', 'slim plain')}</div>
 <div class="at-stage">${frame(m)}</div>
 ${d.item ? `<div class="at-path-note">${d.item.reads.length || d.item.writes.length ? '实线为已声明的读写关系，虚线标记所属决策和文本输出。' : '尚未声明对象级读写。虚线标出所属决策和输出名称。'}</div>` : ''}${legend(m)}
 </section>
 <aside class="at-inspector card scroll" data-scroll="at-info-${esc(a.impl || a.question || a.select)}">${inspector()}</aside></div>`;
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
function filter(value) {
  const q = value.trim().toLowerCase();
  for (const el of $$('.at-tree [data-filter]'))
    el.hidden = !!q && !el.dataset.filter.toLowerCase().includes(q);
  for (const part of $$('.at-tree-section')) {
    part.hidden = !part.querySelector('[data-filter]:not([hidden])');
    if (q) part.open = true;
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
  }
  if (!el) return;
  pan();
  for (const row of $$('.at-ribbon-items')) {
    const selected = row.querySelector('.active');
    if (selected)
      row.scrollLeft = Math.max(
        0,
        selected.offsetLeft - row.offsetLeft - (row.clientWidth - selected.offsetWidth) / 2
      );
  }
  const coords = (e) => new DOMPoint(e.clientX, e.clientY).matrixTransform(el.getScreenCTM().inverse());
  el.addEventListener(
    'wheel',
    (e) => {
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
function pick(id, extra = {}) {
  const d = obj(id);
  const a = getA();
  const tab = d?.functions?.length ? 'functions' : 'actions';
  Object.assign(a, { select: d ? id : '', question: '', impl: '', tab, x: 0, y: 0, z: 1 }, extra);
  U.gSelected = a.select;
  U.gMode = 'atlas';
  U.gTransform = null;
  U.gFocus = false;
  U.gLayer = '';
  close();
  if (U.view !== 'graph') navigate('graph');
  else U.render();
}
function atImpl(value) {
  const a = getA(),
    pos = value.indexOf(':'),
    tab = value.slice(0, pos),
    key = value.slice(pos + 1);
  if (!['actions', 'functions'].includes(tab) || !data()[tab]?.[key]) return;
  const owner = [a.select, ...Object.keys(data().objects)].find((k) => obj(k)?.[tab]?.includes(key)) || '';
  pick(owner, { tab, impl: a.impl === key ? '' : key, question: owner === a.select ? a.question : '' });
}
function allQuestions() {
  const q = Object.entries(data().questions);
  modal(
    '业务问题',
    `<div class="vstack">${q.map(([k, v]) => btn('atQuestion', v.question, 'chat', 'plain', '' + k)).join('')}</div>`
  );
}
act({
  atPick: (id) => pick(id),
  atImpl,
  atZoom: (k) => zoom(+k),
  atFit: fit,
  atTab: (tab) => {
    Object.assign(getA(), { tab, impl: '' });
    fit();
    U.render();
  },
  atQuestion: (q) => pick(data().questions[q]?.object || '', { question: q }),
  atAllQuestions: allQuestions,
  atDetails: () => $('.at-inspector')?.scrollIntoView({ block: 'start' }),
  atBrowse: () => {
    modal('定义与属性', tree(true), 'at-side-browser');
    filter(getA().query);
    $('#at-finder').focus();
  },
  localObject: (id) => {
    const v = obj(id);
    if (!v) return;
    const fields = Object.entries(v.properties || {})
      .map(
        ([k, r]) =>
          `<div class="at-field"><span>${esc(r.label || k)}</span><small>${esc(r.unit || r.type || '')}</small></div>`
      )
      .join('');
    modal(
      label(id),
      `<div class="vstack"><p>${esc(v.description || v.identity || '')}</p>${fields}${btn('atPick', '在本体全景中打开', 'graph', 'slim', id)}</div>`
    );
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
    const wide = getA().big;
    U.atlas = null;
    pick('', { big: wide });
  },
  atClassic: (id) => {
    U.gSelected = id;
    U.gLayer = '';
    U.gFocus = false;
    U.gTransform = null;
    U.gMode = obj(id)?.role === 'decision' ? 'flow' : 'all';
    U.render();
  },
});
U.inputs['at-search'] = U.inputs['at-finder'] = (q) => {
  getA().query = q;
  for (const el of $$('#at-finder,#at-search')) if (el.value !== q) el.value = q;
  filter(q);
};
export function sliceTabs() {
  return `<div class="at-slice-tabs">${tabbar(
    'sliceView',
    [
      ['card', '决策卡'],
      ['map', '本体图谱'],
    ],
    U.sliceTab || 'card'
  )}</div>`;
}
export function interviewSlice(c) {
  const id = c.object,
    def = obj(id);
  if (!def) return empty('该版本未找到对应决策');
  const keys = ['functions', 'actions'].flatMap((t) => (def[t] || []).map((k) => [t, k]));
  const pair = keys.find(([t, k]) => k === U.sliceImpl);
  const a = { select: id, focus: true, impl: pair?.[1], tab: pair?.[0] };
  const info = descriptor(a),
    m = network(a);
  return `<div class="at-slice">
 <div class="at-coverage">${['D', 'O', 'R', 'A'].map((k, i) => `<b class="${c.answers?.[k] ? 'done' : ''}">${c.answers?.[k] ? ic('check', 12) : k}${['决策', '对象', '关系', '动作'][i]}</b>`).join('')}</div>
 <h4>判断与动作 · ${keys.length}</h4>
 <div class="at-slice-ops scroll" data-scroll="slice-ops-${esc(id)}">${keys.map(([t, k]) => `<button data-act="slicePick" data-arg="${esc(k)}" aria-pressed="${a.impl === k}">${ic(iconTypes[t], 13)}<span>${esc(getTitle(data()[t][k], k))}</span></button>`).join('') || '<small>当前决策尚未绑定函数或动作。</small>'}</div>
 ${info.item ? `<p>${esc(description(info.item.def))}</p>` : ''}
 <div class="at-mini-graph">${frame(m, true)}</div>${legend(m, true)}
 ${info.item && !info.item.reads.length && !info.item.writes.length ? tip('尚未声明对象读写，已单列输出名称。', 'warn') : ''}
 <div class="actions">${btn('atPick', '展开决策图', 'zoom', 'slim', id)}${btn('doraLog', '变更记录', 'time', 'slim', c.id)}</div>
 </div>`;
}
