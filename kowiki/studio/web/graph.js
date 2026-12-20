import {
  U,
  $,
  $$,
  ic,
  ico,
  btn,
  pill,
  badge,
  esc,
  display,
  cut,
  opts,
  act,
  modal,
  close,
  navigate,
  tabbar,
  empty,
  tip,
  search,
  toast,
  words,
} from './ui.js';
import { availableCases, instance, projectTools, inputLinks } from './instances.js';
import { atlas, afterAtlas } from './atlas.js';
const palette = {
  source: ['#2365a8', '#ebf5ff', 'file', '项目原件'],
  decision: ['#6a46d2', '#f2edff', 'target', '决策点'],
  object: ['#2760d7', '#e9f1ff', 'cube', '业务对象'],
  result: ['#007e74', '#def7f0', 'stack', '工程结果'],
  deliver: ['#12716b', '#d9f4ee', 'ppt', '交付件'],
  method: ['#965510', '#fff1d9', 'book', '经验'],
  fn: ['#a15915', '#fff2da', 'fn', '函数'],
  action: ['#b44a65', '#ffeaf0', 'bolt', '动作'],
  question: ['#53647e', '#e8edf6', 'chat', '问题'],
};
const ag = () => U.s.graph;
const names = () => Object.entries(ag().objects);
const factsFor = (k) => Object.entries(U.s.facts).filter(([id, v]) => v.object === k);
const nameOf = (k) => ag().objects[k]?.label || k?.split('.').at(-1) || '未命名';
const val = (v) => display(v.value) + (v.value == null ? '' : v.unit || '');
const decisions = () => names().filter(([k, o]) => o.role === 'decision');
const sources = () => Object.values(ag().links);
const arc = (e) => (e.role === 'input' ? [e.to, e.from] : [e.from, e.to]);
function base() {
  const connections = new Map();
  for (const l of sources()) {
    const [a, b] = arc(l),
      neutral = !['input', 'output'].includes(l.role),
      key = (neutral ? 'r' : 'f') + a + '/' + b;
    if (!ag().objects[a] || !ag().objects[b]) continue;
    if (!connections.has(key)) connections.set(key, { a, b, neutral, links: [] });
    connections.get(key).links.push(l);
  }
  const edges = Array.from(connections.values());
  const nodes = names().map(([id, o]) => {
    let to = edges.some((e) => !e.neutral && e.b === id),
      from = edges.some((e) => !e.neutral && e.a === id);
    let type =
      o.role === 'decision'
        ? 'decision'
        : to && !from
          ? 'deliver'
          : to && edges.some((e) => e.b === id && ag().objects[e.a]?.role === 'decision')
            ? 'result'
            : 'object';
    const cnt = Object.keys(o.properties || {}).length;
    const facts = factsFor(id);
    const fact = facts.find(([k, v]) => ['decision', 'record', 'calc'].includes(v.kind));
    return {
      id,
      type,
      label: nameOf(id),
      sub: fact ? fact[1].label + ' ' + val(fact[1]) : cnt ? cnt + ' 项属性' : palette[type][3],
      module: id.split('.')[0],
      o,
    };
  });
  return { nodes, edges };
}
function related(selected, edges) {
  const seen = new Set([selected]),
    routes = new Set();
  for (const out of [true, false]) {
    const visited = new Set(),
      q = [selected];
    for (let i = 0; i < q.length; i++) {
      const here = q[i];
      if (visited.has(here)) continue;
      visited.add(here);
      for (const e of edges) {
        if ((out ? e.a : e.b) !== here) continue;
        if (e.neutral && here !== selected) continue;
        routes.add(e);
        const next = out ? e.b : e.a;
        seen.add(next);
        if (!e.neutral && !visited.has(next)) q.push(next);
      }
    }
  }
  return { seen, routes };
}
function build() {
  if (U.gMode === 'project' && availableCases().length) return instance();
  let { nodes, edges } = base(),
    used = new Set(edges.filter((e) => !e.neutral).flatMap((e) => [e.a, e.b]));
  if (U.gMode === 'flow' && used.size) {
    edges = edges.filter((e) => !e.neutral);
    nodes = nodes.filter((n) => used.has(n.id) || n.type === 'decision');
  }
  if (U.gLayer) nodes = nodes.filter((n) => n.module === U.gLayer);
  if (!nodes.some((n) => n.id === U.gSelected))
    U.gSelected = nodes.find((n) => n.type === 'decision')?.id || nodes[0]?.id || '';
  const id = U.gSelected,
    keep = new Set(nodes.map((n) => n.id));
  edges = edges.filter((e) => keep.has(e.a) && keep.has(e.b));
  if (U.gMode === 'detail' && ag().objects[id]) {
    const def = ag().objects[id];
    edges = edges.filter((e) => e.a === id || e.b === id);
    let nearby = new Set([id, ...edges.flatMap((e) => [e.a, e.b])]);
    nodes = nodes.filter((n) => nearby.has(n.id));
    const add = (key, type, label, sub, back) => {
      const uid = type + ':' + key;
      nodes.push({ id: uid, type, label, sub, key });
      edges.push({ a: back ? uid : id, b: back ? id : uid, definition: true, links: [] });
    };
    for (const [k, m] of Object.entries(ag().methods))
      if (m.applies_to?.includes(id)) add(k, 'method', m.title, '适用经验 · ' + m.version, true);
    for (const k of def.functions || []) add(k, 'fn', ag().functions[k]?.label || k, '判断函数', true);
    for (const k of def.actions || []) add(k, 'action', ag().actions[k]?.does || k, '可用动作', false);
    for (const [k, q] of Object.entries(ag().questions))
      if (q.object === id) add(k, 'question', q.question, '交付问题', true);
  }
  const reach = related(id, edges);
  if (U.gFocus && U.gMode !== 'detail') {
    nodes = nodes.filter((n) => reach.seen.has(n.id));
    edges = edges.filter((e) => reach.routes.has(e));
  }
  return { nodes, edges, ...reach };
}
// Rank the actual directed subgraph. Links within a cycle remain visible at the same depth.
function rank(items, edges) {
  const adjacency = new Map(items.map((n) => [n.id, []]));
  for (const e of edges) if (!e.neutral) adjacency.get(e.a).push(e.b);
  const ids = new Map(),
    low = new Map(),
    stack = [],
    onstack = new Set(),
    part = new Map(),
    groups = [];
  function visit(k) {
    ids.set(k, ids.size);
    low.set(k, ids.get(k));
    stack.push(k);
    onstack.add(k);
    for (const j of adjacency.get(k)) {
      if (!ids.has(j)) {
        visit(j);
        low.set(k, Math.min(low.get(k), low.get(j)));
      } else if (onstack.has(j)) low.set(k, Math.min(low.get(k), ids.get(j)));
    }
    if (ids.get(k) === low.get(k)) {
      let n,
        g = { depth: 0, parents: new Set(), next: new Set() };
      do {
        n = stack.pop();
        onstack.delete(n);
        part.set(n, g);
      } while (n !== k);
      groups.push(g);
    }
  }
  for (const node of items) if (!ids.has(node.id)) visit(node.id);
  for (const e of edges) {
    let a = part.get(e.a),
      b = part.get(e.b);
    if (!e.neutral && a !== b) {
      a.next.add(b);
      b.parents.add(a);
    }
  }
  const order = groups.filter((g) => !g.parents.size);
  for (let i = 0; i < order.length; i++)
    for (const next of order[i].next) {
      next.depth = Math.max(next.depth, order[i].depth + 1);
      next.parents.delete(order[i]);
      if (!next.parents.size) order.push(next);
    }
  const cols = [];
  for (const n of items) {
    n.col = part.get(n.id).depth;
    (cols[n.col] ??= []).push(n);
  }
  return cols;
}
function layout(map) {
  const { nodes, edges } = map,
    loc = new Map(nodes.map((n) => [n.id, n]));
  if (!nodes.length) return { ...map, loc, width: 800, height: 600, cols: [] };
  let cols = rank(nodes, edges);
  if (cols.length === 1 && nodes.length > 5) {
    const size = Math.ceil(Math.sqrt(nodes.length * 0.72));
    cols = [];
    for (const [i, n] of nodes.entries()) {
      n.col = Math.floor(i / size);
      (cols[n.col] ??= []).push(n);
    }
  }
  // Barycentric sweeps keep siblings around their shared inputs.
  for (let pass = 0; pass < 5; pass++) {
    for (const col of cols)
      col.forEach((n, i) => {
        n.order = (i + 0.5) / col.length;
      });
    for (const col of cols) {
      for (const n of col) {
        const near = edges
          .filter((e) => !e.neutral && (pass % 2 ? e.b : e.a) === n.id)
          .map((e) => loc.get(pass % 2 ? e.a : e.b).order);
        n.bary = near.length ? near.reduce((a, b) => a + b) / near.length : n.order;
      }
      col.sort((a, b) => a.bary - b.bary);
    }
  }
  const w = 176,
    h = 76,
    gap = 54,
    row = 116,
    top = 67,
    margin = 42;
  const max = Math.max(...cols.map((c) => c.length));
  const height = Math.max(490, max * row + top + 14),
    width = 2 * margin + cols.length * w + (cols.length - 1) * gap;
  cols.forEach((col, i) => {
    const dy = Math.min(row * 1.56, (height - top - 15) / col.length);
    col.forEach((n, j) => {
      n.x = margin + i * (w + gap);
      n.y = top + (height - top - 15) / 2 + (j - (col.length - 1) / 2) * dy - h / 2;
      n.w = w;
      n.h = h;
    });
  });
  // Skip-level edges enter the free gutter above or below intervening boxes.
  for (const [idx, e] of edges.entries()) {
    const a = loc.get(e.a),
      b = loc.get(e.b),
      ay = a.y + h / 2,
      by = b.y + h / 2;
    const source = a.x + w,
      target = b.x;
    if (a.col === b.col) {
      const l = a.x - 24 - (idx % 2) * 8;
      e.d = `M${a.x} ${ay} C${l - 6} ${ay} ${l - 6} ${by} ${b.x} ${by}`;
    } else if (b.col - a.col === 1) {
      const mid = (source + target) / 2;
      e.d = `M${source} ${ay} C${mid + 10} ${ay} ${mid - 10} ${by} ${target} ${by}`;
    } else {
      const crossed = nodes.filter((n) => n.col > Math.min(a.col, b.col) && n.col < Math.max(a.col, b.col));
      let y = (ay + by) / 2;
      const clear = (t) => !crossed.some((n) => t > n.y - 12 && t < n.y + h + 12);
      for (let i = 0; i < height; i += 5) {
        if (clear(y - i)) {
          y -= i;
          break;
        }
        if (clear(y + i)) {
          y += i;
          break;
        }
      }
      const p = source + gap * 0.48,
        q = target - gap * 0.48;
      e.d = `M${source} ${ay} C${p + 16} ${ay} ${p - 16} ${y} ${p + 12} ${y} L${q - 12} ${y} C${q + 16} ${y} ${q - 16} ${by} ${target} ${by}`;
    }
  }
  return { ...map, cols, loc, width, height };
}
const labelFor = (n, mode, index, count) => {
  if (mode === 'project') return n[0].lane || '项目实例';
  if (count === 1) return '对象';
  if (mode === 'detail')
    return index === 0 ? '关联输入与依据' : index === count - 1 ? '影响与动作' : '当前对象';
  if (!index) return '业务输入';
  if (index === count - 1) return '交付结果';
  if (n.some((x) => x.type === 'decision')) return index === 1 ? '分析与决策' : '关联决策';
  return '执行结果';
};
const arrows = () =>
  ['#a9b8d0', '#3065dd', '#089285', '#a2adc0', '#b48337']
    .map(
      (c, i) =>
        `<marker id="marker-${i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="${c}"/></marker>`
    )
    .join('');
function node(n, m) {
  const [color, bg, icon, type] = palette[n.type],
    sel = U.gSelected === n.id,
    dim = !m.seen.has(n.id);
  const act = n.open || (n.key ? 'graphDefinition' : 'gPick');
  const iconSVG = ic(icon, 17).replace('<svg ', '<svg x="12" y="14" ');
  return `<g transform="translate(${n.x} ${n.y})" role="button" tabindex="0" data-act="${act}" data-arg="${esc(n.arg || n.id)}" class="g-node ${sel ? 'sel' : ''} ${dim ? 'dim' : ''}" aria-label="${esc(n.label + '，' + type)}" style="--node:${color};--light:${bg}">
 <title>${esc(n.label + ' · ' + n.sub)}</title>
 <rect x="0" y="0" width="${n.w}" height="${n.h}" rx="12" class="node-card"/>
 <rect x="7" y="9" width="27" height="27" rx="8" fill="${sel ? '#ffffff2b' : bg}"/>
 ${iconSVG}
 <text x="41" y="28" class="node-title">${esc(shortLabel(n.label, 14.8))}</text>
 <text class="sub" x="14" y="58">${esc(shortLabel(n.sub, 20))}</text>
 </g>`;
}
function shortLabel(label, w) {
  let n = 0,
    out = '';
  for (const c of String(label)) {
    n += c.charCodeAt(0) > 255 ? 1.75 : 1;
    if (n > w) return out.slice(0, -1) + '…';
    out += c;
  }
  return out;
}
function scene(m) {
  if (!m.nodes.length) return empty('此范围内没有可显示的对象', '选择其他模块或查看业务全图。', 'graph');
  const links = m.edges.map((e, ix) => {
    const lit = m.routes.has(e),
      up = e.b === U.gSelected || isAncestor(e.b, U.gSelected, m.edges);
    const kind = e.neutral ? 3 : e.definition ? 4 : up ? 1 : 2;
    const active = lit ? kind : 0;
    const title = e.links.map((l) => l.label || l.as_role || l.name).join(' · ');
    const clickable = e.links.length
      ? `data-act="gEdge" data-arg="${ix}" tabindex="0" role="button" aria-label="${esc(title)}"`
      : '';
    return `<g ${clickable} class="g-edge e${active} ${lit ? 'lit' : ''}"><title>${esc(title)}</title>
   <path d="${e.d}" class="hit"/><path d="${e.d}" class="route" marker-end="url(#marker-${active})"/>
   ${lit && !e.neutral ? `<path d="${e.d}" class="liquid"/>` : ''}</g>`;
  });
  const headings = m.cols
    .map(
      (col, i) =>
        `<g class="col-name" transform="translate(${col[0].x} 24)"><text x="0" y="10">${String(i + 1).padStart(2, '0')}　${labelFor(col, U.gMode, i, m.cols.length)}</text><path d="M0 24H176"/></g>`
    )
    .join('');
  return `<svg id="graph-svg" viewBox="0 0 ${m.width} ${m.height}" aria-label="本体关系图" role="group"><defs>${arrows()}</defs><g id="viewport">${headings}${links.filter((_, i) => !m.routes.has(m.edges[i])).join('')}${links.filter((_, i) => m.routes.has(m.edges[i])).join('')}${m.nodes.map((n) => node(n, m)).join('')}</g></svg>`;
}
function isAncestor(id, selected, edges) {
  const found = new Set([id]);
  for (const k of found) for (const edge of edges) if (edge.a === k && !edge.neutral) found.add(edge.b);
  return found.has(selected);
}

const factrow = ([k, v]) =>
  `<button class="fact-row" data-act="openFact" data-arg="${esc(k)}"><span>${esc(cut(v.label, 34))}</span><strong>${esc(cut(val(v), 44))}</strong>${ic('right', 13)}</button>`;
function neighbors(id, role) {
  const group = sources()
    .filter((l) => ['input', 'output'].includes(l.role))
    .map(arc)
    .filter(([a, b]) => (role === 'in' ? b : a) === id);
  const target = Array.from(new Set(group.map(([a, b]) => (role === 'in' ? a : b))));
  return target.map((k) => btn('gPick', nameOf(k), role === 'in' ? 'cube' : 'arrow', 'slim', k)).join('');
}
function definitionList(id, o) {
  const g = ag(),
    props = Object.entries(o.properties || {}),
    types = { integer: '整数', string: '文本', number: '数值', boolean: '布尔', date: '日期' };
  const questions = Object.entries(g.questions).filter(([k, q]) => q.object === id);
  const functions = o.functions || [],
    actions = o.actions || [];
  const relationships = sources().filter((l) => l.from === id || l.to === id);
  const block = (title, list, fn) =>
    list.length
      ? `<details class="def-section"><summary>${title}　${list.length}</summary>${list.map(fn).join('')}</details>`
      : '';
  return `<div class="schema-info">
 <small>${esc(id)} · ${esc(g.modules[id.split('.')[0]])}</small>
 ${o.identity ? `<p>识别范围　${esc(o.identity)}</p>` : ''}
 ${block('属性', props, ([k, v]) => `<div class="def-line"><div><b>${esc(v.label || k)}</b><small>${esc(k)}</small></div>${pill([types[v.type] || v.type, v.unit, v.required ? '必填' : ''].filter(Boolean).join(' · '))}</div>`)}
 ${block('链接', relationships, (l) => `<button class="def-line" data-act="gPick" data-arg="${esc(l.from === id ? l.to : l.from)}"><div><b>${esc(nameOf(l.from === id ? l.to : l.from))}</b><small>${esc(l.label || l.as_role || l.name)} · ${l.role === 'input' ? '输入' : l.role === 'output' ? '输出' : '关联'}</small></div>${ic('right', 14)}</button>`)}
 ${block('函数', functions, (k) => defButton('fn', k, g.functions[k]?.label || k))}
 ${block('动作', actions, (k) => defButton('action', k, g.actions[k]?.does || k))}
 ${block('交付问题', questions, ([k, v]) => defButton('question', k, v.question))}
 </div>`;
}
const defButton = (type, key, label) =>
  `<button class="def-line" data-act="graphDefinition" data-arg="${esc(type + ':' + key)}">${esc(label)}${ic('right', 14)}</button>`;
function detail() {
  const id = U.gSelected,
    o = ag().objects[id];
  if (!o) return empty('点击对象查看定义');
  const n = U.gMap.nodes.find((n) => n.id === id);
  const isDecision = o.role === 'decision';
  const related = factsFor(id),
    own = new Set(related.map(([k]) => k));
  const parents = new Set(related.flatMap(([, v]) => v.parents || []).filter((k) => !own.has(k)));
  const children = Object.entries(U.s.facts).filter(
    ([k, v]) => !own.has(k) && v.parents?.some((p) => own.has(p))
  );
  const affected = Object.values(U.s.trace).filter((t) => t.path.some((k) => own.has(k)));
  const pages = new Set(affected.map((t) => t.page));
  const methods = Object.entries(ag().methods).filter(([k, m]) => m.applies_to?.includes(id));
  const why = Array.from(
    new Set(
      related
        .filter(([k, v]) => ['decision', 'record', 'note', 'proposal', 'pending', 'mapping'].includes(v.kind))
        .map(([k, v]) => (v.kind === 'note' ? v.value : v.logic))
        .filter(Boolean)
    )
  );
  const outputs = related.filter(([k, v]) => !['note', 'method'].includes(v.kind));
  const stage = (n, title, data, c = '') =>
    `<section class="io-step ${c}"><div class="io-title"><i>${n}</i><b>${title}</b></div>${data}</section>`;
  const inList = U.gMode === 'project' ? inputLinks(U.gMap) : neighbors(id, 'in'),
    outList = neighbors(id, 'out');
  return `<div class="detail-heading">
 <div class="pushrow">${pill(palette[n?.type || 'object'][3], isDecision ? 'violet' : 'blue')}${btn('gInspect', U.gMode === 'detail' ? '业务全图' : '展开定义', 'stack', 'link slim')}</div>
 <div class="pushrow"><h2>${esc(nameOf(id))}</h2>${U.s.controls?.[id] ? btn('trial', '试改条件', 'swap', 'slim', id) : ''}</div>
 ${o.description ? `<p>${esc(o.description)}</p>` : ''}
 ${U.gMode === 'project' ? '<p class="instance-note">当前修订的证据与引用。切换到决策流查看本体声明的关系。</p>' : ''}
 </div><div class="g-body">
 ${
   isDecision
     ? `<div class="io-flow">
 ${stage(
   '1',
   '输入',
   `<div class="actions">${inList || '<small>未声明输入链接</small>'}</div>${Array.from(parents)
     .filter((k) => U.s.facts[k])
     .map((k) => factrow([k, U.s.facts[k]]))
     .join('')}`
 )}
 ${stage(
   '2',
   '判断依据',
   `${why.length ? why.map((w) => (w.length > 108 ? `<details class="instance-logic"><summary>${esc(cut(w, 60))}</summary><p>${esc(w)}</p></details>` : `<p>${esc(w)}</p>`)).join('') : !methods.length ? '<p>本次没有可回放的实例。请核对已声明的函数与适用范围。</p>' : ''}
 ${methods.map(([k, v]) => `<button class="method-link" data-act="graphDefinition" data-arg="${esc('method:' + k)}">${ic('book', 15)}<span>${esc(cut(v.title, 34))} · v${esc(v.version)}</span>${ic('right', 14)}</button>`).join('')}
 ${(o.functions || []).map((k) => defButton('fn', k, ag().functions[k]?.label || k)).join('')}`,
   'logic'
 )}
 ${stage('3', '输出与影响', `${outputs.map(factrow).join('')}${children.map(factrow).join('')}<div class="actions">${outList || '<small>未声明输出链接</small>'}</div>`, 'out')}
 </div>`
     : `<div class="g-values"><h3>项目实例</h3>${related.map(factrow).join('') || '<p>仅有定义，尚未关联项目事实。</p>'}
 <div class="actions">${inList}${outList}</div>${methods.map(([k, v]) => defButton('method', k, v.title)).join('')}</div>`
 }
 ${affected.length ? `<button class="affected" data-act="traceObject" data-arg="${esc(id)}"><span>${ic('flow', 16)} 影响 ${pages.size} 页 · ${affected.length} 个要素</span>${ic('arrow', 16)}</button>` : ''}
 ${definitionList(id, o)}
 <div class="actions">${btn('askObject', '访谈此对象', 'interview', 'slim', id)}${btn('libraryObject', '相关知识', 'book', 'slim', id)}</div>
 </div>`;
}
function graphDef(arg) {
  const t = arg.split(':')[0],
    key = arg.slice(t.length + 1),
    g = ag();
  const v = g[{ fn: 'functions', action: 'actions', method: 'methods', question: 'questions' }[t]]?.[key];
  if (!v) return;
  const fields = {
    statement: '核验内容',
    returns: '结果定义',
    reads: '读取属性',
    does: '动作内容',
    criteria: '核验函数',
    applies_when: '适用条件',
    exceptions: '例外',
    uses: '使用',
    outputs: '输出',
    creates: '创建',
    edits: '编辑',
    acceptance: '接受条件',
    mapping: '计算方式',
    applies_to: '适用对象',
    version: '版本',
  };
  const lines = Object.entries(fields)
    .filter(([k]) => v[k] != null && v[k] !== '' && (!Array.isArray(v[k]) || v[k].length))
    .map(
      ([k, label]) =>
        `<div class="def-info"><small>${label}</small><div class="prose">${esc(Array.isArray(v[k]) ? v[k].map((x) => (ag().objects[x] ? nameOf(x) : display(x))).join('\n') : display(v[k]))}</div></div>`
    )
    .join('');
  modal(
    palette[t][3],
    `<h2>${esc(v.title || v.question || v.label || v.does || key)}</h2><small>${esc(key)}</small>${lines}${v.body ? `<article class="method-note">${esc(v.body.trim()).replace(/^#+ (.+)$/gm, '<b>$1</b>')}</article>` : ''}`
  );
}
function edgeDetail(ix) {
  const e = U.gMap.edges[ix],
    a = nameOf(e.a),
    b = nameOf(e.b);
  modal(
    '链接定义',
    `<h2>${esc(a)} → ${esc(b)}</h2>${e.links
      .map(
        (
          l
        ) => `<div class="def-info"><b>${esc(l.label || l.as_role || l.name)}</b><p>${esc(l.name)} · ${l.role === 'input' ? '输入关系，图中按信息流方向展示' : l.role === 'output' ? '输出关系' : '对象关联'}</p><small>定义方向　${esc(nameOf(l.from) + ' → ' + nameOf(l.to))}</small>
 ${Object.entries(l.fields || {})
   .map(
     ([k, unit]) => `<p>${esc(ag().objects[l.to]?.properties?.[k]?.label || k)} ${unit ? pill(unit) : ''}</p>`
   )
   .join('')}</div>`
      )
      .join('')}
 <div class="actions end">${btn('gPick', a, 'cube', '', e.a)}${btn('gPick', b, 'arrow', 'primary', e.b)}</div>`
  );
}
export function graph() {
  const examples = availableCases();
  if (!U.gMode) U.gMode = 'atlas';
  if (U.gMode === 'project' && !examples.length) U.gMode = 'all';
  const g = ag(),
    m = (U.gMap = U.gMode === 'atlas' ? null : layout(build()));
  return `<div class="titlebar"><div><h1>本体图谱</h1><p>${names().length} 个对象　${sources().length} 条链接　${decisions().length} 个决策点　${Object.keys(g.functions).length} 个函数　${Object.keys(g.actions).length} 个动作</p></div>
 <div class="actions">${tabbar(
   'gMode',
   [
     ['atlas', '本体全景', 'layout'],
     ['flow', '决策流', 'flow'],
     ...(examples.length ? [['project', '项目实例', 'file']] : []),
     ['all', '业务全图', 'graph'],
     ['detail', '定义关系', 'stack'],
   ],
   U.gMode
 )}
 ${btn('gModules', '项目选版', 'stack')}</div></div>
 ${
   U.gMode === 'atlas'
     ? atlas()
     : `<section class="graph-grid">
 <div class="g-canvas card"><div class="g-tools"><div class="g-search-wrap">${search('graph-query', '查找对象、属性或方法')}<div class="matches" hidden></div></div>
 ${U.gMode === 'project' ? projectTools() : `<select id="gModule" aria-label="按本体模块筛选">${opts([['', '全部模块'], ...Object.entries(g.modules).map(([k, v]) => [k, k + ' · ' + v])], U.gLayer)}</select>`}
 ${btn('gFocus', '只看关联', 'filter', 'slim ' + (U.gFocus ? 'active' : ''), '', ['detail', 'project'].includes(U.gMode) ? 'disabled' : '')}</div>
 <div class="graph-stage">${scene(m)}
 <div class="zoom-group">${ico('gZoom', 'minus', '缩小', '0.84')}<button data-act="gReset" aria-label="恢复适应大小" id="zoom-state">100%</button>${ico('gZoom', 'add', '放大', '1.2')}${ico('gReset', 'zoom', '适应窗口')}</div></div>
 <div class="g-caption"><span class="enter">上游输入</span><span class="dec">决策点</span><span class="leave">下游影响</span><div class="push"></div><small>${m.nodes.length} 个节点 · 滚轮缩放，拖动平移</small></div></div>
 <aside class="g-detail card scroll" data-scroll="g-${esc(U.gSelected)}">${detail()}</aside></section>`
 }`;
}
function transform() {
  let el = $('#viewport');
  if (!el) return;
  let v = U.gTransform || { x: 0, y: 0, z: 1 };
  U.gTransform = v;
  el.setAttribute('transform', `translate(${v.x} ${v.y}) scale(${v.z})`);
  $('#zoom-state').textContent = Math.round(v.z * 100) + '%';
}
function zoom(k, p) {
  const v = U.gTransform;
  if (!v) return;
  const z = Math.min(5, Math.max(0.5, v.z * k));
  const x = p?.x ?? U.gMap.width / 2,
    y = p?.y ?? U.gMap.height / 2;
  U.gTransform = { x: x - ((x - v.x) * z) / v.z, y: y - ((y - v.y) * z) / v.z, z };
  transform();
}
export function afterGraph() {
  if (U.gMode === 'atlas') return afterAtlas();
  const svg = $('#graph-svg');
  if (!svg) return;
  transform();
  const position = (e) => new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  svg.addEventListener(
    'wheel',
    (e) => {
      if (e.ctrlKey || e.metaKey || Math.abs(e.deltaY) > 0) {
        e.preventDefault();
        zoom(Math.exp(-e.deltaY * 0.0018), position(e));
      }
    },
    { passive: false }
  );
  svg.addEventListener('pointerdown', (e) => {
    if (e.target.closest('[data-act]') || e.button !== 0) return;
    const start = position(e),
      v = { ...U.gTransform };
    svg.setPointerCapture(e.pointerId);
    svg.onpointermove = (evt) => {
      const next = position(evt);
      U.gTransform = { ...v, x: v.x + next.x - start.x, y: v.y + next.y - start.y };
      transform();
    };
    svg.onpointerup = svg.onpointercancel = () => {
      svg.onpointermove = null;
    };
  });
  svg.addEventListener('keydown', (e) => {
    if (['Enter', ' '].includes(e.key) && e.target.closest('[data-act]')) {
      e.preventDefault();
      e.target.closest('[data-act]').dispatchEvent(new MouseEvent('click', { bubbles: true }));
    }
  });
  const input = $('#graph-query');
  input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter') $('.matches button')?.click();
    if (e.key === 'Escape') $('.matches').hidden = true;
  });
  input.onfocus = () => U.inputs['graph-query'](input.value);
  input.onblur = () =>
    setTimeout(() => {
      const d = $('.matches');
      if (d && !d.contains(document.activeElement)) d.hidden = true;
    }, 180);
}
function select(id, fromOther = false) {
  if (!ag().objects[id]) return;
  const was = U.gMap?.loc.has(id);
  if (U.gMode === 'project' && !fromOther && availableCases().some(([key]) => key === id)) {
    U.gSelected = id;
    U.gTransform = null;
    close();
    U.render();
    return;
  }
  if (!was || fromOther) {
    U.gMode = 'all';
    U.gLayer = '';
    U.gFocus = false;
    U.gTransform = null;
  }
  if (U.gFocus || U.gMode === 'detail') U.gTransform = null;
  U.gSelected = id;
  if (fromOther) navigate('graph');
  else {
    close();
    U.render();
  }
}
function change(k, v) {
  U[k] = v;
  U.gTransform = null;
  U.render();
}
act({
  gMode: (m) => {
    if (m === 'atlas' && U.gMode !== 'atlas' && U.gSelected && ag().objects[U.gSelected])
      return U.handlers.atPick(U.gSelected);
    U.gFocus = false;
    if (m === 'project') U.gLayer = '';
    change('gMode', m);
  },
  gInspect: () => {
    U.gFocus = false;
    change('gMode', U.gMode === 'detail' ? 'all' : 'detail');
  },
  gPick: (id) => select(id),
  openObject: (id) => select(id, true),
  gEdge: edgeDetail,
  graphDefinition: graphDef,
  gFocus: () => change('gFocus', !U.gFocus),
  gZoom: (k) => zoom(+k),
  gReset: () => {
    U.gTransform = null;
    transform();
  },
  gModules: () =>
    modal(
      '项目选版',
      `<p>本项目固定使用以下定义与经验。后续评审不会自动替换当前选版。</p><div class="vstack">${Object.entries(
        ag().modules
      )
        .map(([k, v]) => `<div class="pushrow"><b>${esc(k)}</b>${pill(v, 'blue')}</div>`)
        .join('')}${Object.entries(ag().methods)
        .map(([k, v]) => defButton('method', k, v.title + ' · ' + v.version))
        .join('')}${tip(U.s.guidance || '项目通过 Ko-wiki 候选或锁定版本加载。')}</div>`
    ),
});
U.changes.gModule = (v) => {
  U.gFocus = false;
  change('gLayer', v);
};
U.inputs['graph-query'] = (t) => {
  const needle = t.trim().toLowerCase();
  const matches = names().filter(([k, v]) =>
    (
      k +
      JSON.stringify(v) +
      Object.values(ag().methods)
        .filter((m) => m.applies_to?.includes(k))
        .map((m) => m.title)
    )
      .toLowerCase()
      .includes(needle)
  );
  const el = $('.matches');
  el.hidden = false;
  el.innerHTML =
    matches
      .slice(0, 45)
      .map(
        ([k, v]) =>
          `<button data-act="gPick" data-arg="${esc(k)}">${ic(v.role === 'decision' ? 'target' : 'cube', 15)}<span>${esc(nameOf(k))}</span></button>`
      )
      .join('') || '<p>没有找到对象</p>';
};
