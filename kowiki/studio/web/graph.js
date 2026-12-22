import {
  U,
  $,
  ic,
  ico,
  btn,
  pill,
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
  words,
} from './ui.js';
import { projectVersion } from './version-workspace.js';
import { availableCases, caseFacts, instance, projectTools, inputLinks } from './instances.js';
import { atlas, afterAtlas, showAtlas, scopeSwitch, syncInstance } from './atlas.js';
import { observed, observedDetails, observedTools } from './observed.js';
import { running, projection, taskFor } from './projection.js';
import { decisionDirectory, mountDirectory, manyTasks } from './decision-directory.js';
import { questionContext } from './agent.js';
import {
  arc,
  canTrace,
  explanation,
  graphData as ag,
  flowData,
  bindings,
  subject,
  isFlow,
  isDecision as decisionObject,
  label as nameOf,
  linkName,
  questionTarget,
  title,
} from './definitions.js';
const phone = window.matchMedia('(max-width:760px)');
phone.addEventListener('change', () => {
  if (U.view === 'graph' && U.gMode !== 'atlas' && U.s) {
    U.gTransform = null;
    U.render();
  }
});
const palette = {
  source: ['#2365a8', '#ebf5ff', 'file', '项目原件'],
  decision: ['#6a46d2', '#f2edff', 'target', '决策点'],
  object: ['#2760d7', '#e9f1ff', 'cube', '业务对象'],
  result: ['#007e74', '#def7f0', 'stack', '工程结果'],
  deliver: ['#12716b', '#d9f4ee', 'ppt', '交付件'],
  method: ['#965510', '#fff1d9', 'book', words.method],
  fn: ['#a15915', '#fff2da', 'fn', '函数'],
  action: ['#b44a65', '#ffeaf0', 'bolt', '动作'],
};
const names = () => Object.entries(flowData().nodes);
const val = (v) => display(v.value) + (v.value == null ? '' : v.unit || '');
const sources = () => Object.values(flowData().edges);
function base() {
  const connections = new Map();
  for (const l of sources().filter(isFlow)) {
    const [a, b] = arc(l),
      key = a + '/' + b;
    if (!canTrace(a) || !canTrace(b)) continue;
    if (!connections.has(key)) connections.set(key, { a, b, links: [] });
    connections.get(key).links.push(l);
  }
  const edges = Array.from(connections.values());
  const nodes = names().map(([id, o]) => {
    let to = edges.some((e) => e.b === id),
      from = edges.some((e) => e.a === id);
    let type = decisionObject(id)
      ? 'decision'
      : to && !from
        ? 'deliver'
        : to && edges.some((e) => e.b === id && decisionObject(e.a))
          ? 'result'
          : 'object';
    const cnt = Object.keys(o.properties || o.results || {}).length;
    const declarations = [
      o.functions?.length && o.functions.length + ' 个函数',
      o.actions?.length && o.actions.length + ' 个动作',
    ]
      .filter(Boolean)
      .join(' · ');
    return {
      id,
      type,
      label: nameOf(id),
      sub: declarations || (cnt ? cnt + (o.results ? ' 个结果字段' : ' 项属性') : palette[type][3]),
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
    const adjacent = new Map();
    for (const edge of edges) {
      const key = out ? edge.a : edge.b;
      if (!adjacent.has(key)) adjacent.set(key, []);
      adjacent.get(key).push(edge);
    }
    const visited = new Set(),
      q = [selected];
    for (let i = 0; i < q.length; i++) {
      const here = q[i];
      if (visited.has(here)) continue;
      visited.add(here);
      for (const e of adjacent.get(here) || []) {
        routes.add(e);
        const next = out ? e.b : e.a;
        seen.add(next);
        if (!visited.has(next)) q.push(next);
      }
    }
  }
  return { seen, routes };
}
function build() {
  if (U.gMode === 'project') return instance(running());
  if (running()) return observed();
  let { nodes, edges } = base();
  const used = new Set(edges.flatMap((e) => [e.a, e.b]));
  nodes = nodes.filter(
    (n) => (used.has(n.id) || n.type === 'decision') && (!U.gLayer || n.module === U.gLayer)
  );
  const keep = new Set(nodes.map((n) => n.id));
  edges = edges.filter((e) => keep.has(e.a) && keep.has(e.b));
  const crowded = manyTasks() || nodes.length > 18;
  if (!U.gSelected || (U.gLayer && !keep.has(U.gSelected))) {
    const first = [...projection().tasks.values()].find((t) => keep.has(t.id));
    U.gSelected = first?.id || nodes.find((n) => n.type === 'decision')?.id || '';
  }
  const range = U.gFlowRange || (crowded ? 'direct' : U.gFocus ? 'chain' : 'all');
  const reach = related(U.gSelected, edges);
  if (!nodes.some((n) => n.type === 'decision' && reach.seen.has(n.id))) {
    return { nodes: [], edges: [], ...reach, range };
  }
  // Direct links keep the input → decision → impact path legible, even on a
  // large connected graph. The chain view follows transitive dependencies.
  if (range === 'direct') {
    edges = edges.filter((e) => e.a === U.gSelected || e.b === U.gSelected);
    const ids = new Set([U.gSelected, ...edges.flatMap((e) => [e.a, e.b])]);
    nodes = nodes.filter((n) => ids.has(n.id));
  } else if (range === 'chain') {
    nodes = nodes.filter((n) => reach.seen.has(n.id));
    edges = edges.filter((e) => reach.routes.has(e));
  }
  return { nodes, edges, ...reach, range };
}
// Rank the actual directed subgraph. Links within a cycle remain visible at the same depth.
function rank(items, edges) {
  const adjacency = new Map(items.map((n) => [n.id, []]));
  for (const e of edges) adjacency.get(e.a).push(e.b);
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
    if (a !== b) {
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
// On a narrow screen stack the same ranks vertically. Long connections
// enter side gutters so a label or a card never hides the middle of a path.
function portrait(map, cols, loc) {
  const width = 450;
  let y = 18;
  for (const col of cols) {
    y += 35;
    col.forEach((n, i) => {
      n.x = col.length === 1 ? 137 : i % 2 ? 240 : 34;
      n.y = y + Math.floor(i / 2) * 105;
      n.w = 176;
      n.h = 76;
    });
    y += Math.ceil(col.length / 2) * 105 + 15;
  }
  for (const [idx, e] of map.edges.entries()) {
    const a = loc.get(e.a),
      b = loc.get(e.b);
    const x1 = a.x + 88,
      x2 = b.x + 88,
      y1 = a.y + 76,
      y2 = b.y;
    if (y2 >= y1 && y2 - y1 < 100) {
      const mid = (y1 + y2) / 2;
      e.d = `M${x1} ${y1} C${x1} ${mid} ${x2} ${mid} ${x2} ${y2}`;
    } else if (a.y === b.y && a !== b) {
      const right = a.x < b.x;
      e.d = `M${a.x + (right ? 176 : 0)} ${a.y + (right ? 26 : 50)}H${b.x + (right ? 0 : 176)}`;
    } else if (a === b) {
      e.d = `M${a.x} ${a.y + 24}c-34 -18 -34 47 0 29`;
    } else {
      const side = (x1 + x2) / 2 > width / 2 ? width - 14 - (idx % 4) * 4 : 14 + (idx % 4) * 4;
      const d = y2 < y1 ? -1 : 1;
      const start = d > 0 ? y1 : a.y,
        end = d > 0 ? y2 : y2 + 76;
      e.d = `M${x1} ${start} Q${x1} ${start + 14 * d} ${side} ${start + 14 * d} V${end - 14 * d} Q${x2} ${end - 14 * d} ${x2} ${end}`;
    }
  }
  return { ...map, loc, cols, width, height: y + 15, portrait: true };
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
          .filter((e) => (pass % 2 ? e.b : e.a) === n.id)
          .map((e) => loc.get(pass % 2 ? e.a : e.b).order);
        n.bary = near.length ? near.reduce((a, b) => a + b) / near.length : n.order;
      }
      col.sort((a, b) => a.bary - b.bary);
    }
  }
  if (phone.matches) return portrait(map, cols, loc);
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
    if (a === b) {
      e.d = `M${a.x} ${ay - 17}c-45 -25 -45 60 0 34`;
    } else if (a.col === b.col) {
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
  if (running())
    return n.every((x) => x.type === 'object')
      ? '项目事实'
      : index === count - 1
        ? '结果'
        : n.some((x) => x.type === 'decision')
          ? '业务判断'
          : '派生计算';
  if (count === 1) return n[0].type === 'decision' ? '决策点' : '对象';
  if (n.some((x) => x.type === 'decision')) return index <= 1 ? '分析与决策' : '关联决策';
  if (!index) return '业务输入';
  if (index === count - 1) return '交付结果';
  return '执行结果';
};
const arrows = () =>
  ['#a9b8d0', '#3065dd', '#089285']
    .map(
      (c, i) =>
        `<marker id="marker-${i}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="${c}"/></marker>`
    )
    .join('');
function node(n, m) {
  const [color, bg, icon, type] = palette[n.type],
    sel = U.gSelected === n.id,
    dim = !m.seen.has(n.id);
  const act = n.open || 'gPick';
  const wrapped = n.type === 'decision' && !n.open && shortLabel(n.label, 14.8) !== n.label;
  const first = wrapped ? shortLabel(n.label, 14.8).slice(0, -1) : n.label;
  const split = wrapped && n.label.length - first.length <= 2 ? Math.ceil(n.label.length / 2) : first.length;
  const iconSVG = ic(icon, 17).replace('<svg ', '<svg x="12" y="14" ');
  return `<g transform="translate(${n.x} ${n.y})" role="button" tabindex="0" data-act="${act}" data-arg="${esc(n.arg || n.id)}" class="g-node ${n.flag === '约束冲突' ? 'has-conflict' : n.flag === '待核' ? 'has-missing' : n.flag ? 'is-manual' : ''} ${sel ? 'sel' : ''} ${dim ? 'dim' : ''}" aria-label="${esc(n.label + '，' + type)}" style="--node:${color};--light:${bg}">
 <title>${esc(n.label + ' · ' + n.sub)}</title>
 <rect x="0" y="0" width="${n.w}" height="${n.h}" rx="12" class="node-card"/>
 <rect x="7" y="9" width="27" height="27" rx="8" fill="${sel ? '#ffffff2b' : bg}"/>
 ${iconSVG}
 <text x="41" y="28" class="node-title">${esc(shortLabel(first.slice(0, split), 14.8))}</text>
 <text class="${wrapped ? 'node-wrap' : 'sub'}" x="14" y="56">${esc(shortLabel(wrapped ? n.label.slice(split) : n.sub, wrapped ? 18 : 20))}</text>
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
  if (!m.nodes.length) {
    const project = U.gMode === 'project';
    if (project && U.graphHost) return U.graphHost.emptyCase();
    return empty(
      project
        ? '当前修订没有匹配的项目实例'
        : m.observed && m.task
          ? '本次修订没有这项决策的记录'
          : '当前范围没有关联决策',
      project
        ? '可以选择其他有事实的对象，或在工作台补充数据。'
        : '选择其他对象或模块，或在本体全景中查看对象的全部关系。',
      project ? 'file' : 'flow'
    );
  }
  const links = m.edges.map((e, ix) => {
    const lit = m.routes.has(e),
      up = m.observed ? e.input : e.b === U.gSelected || isAncestor(e.b, U.gSelected, m.edges);
    const kind = up ? 1 : 2;
    const active = lit ? kind : 0;
    const title = e.links.map((l) => linkName(l)).join(' · ');
    const clickable = e.links.length
      ? `data-act="gEdge" data-arg="${ix}" tabindex="0" role="button" aria-label="${esc(title)}"`
      : '';
    return `<g ${clickable} class="g-edge e${active} ${lit ? 'lit' : ''}"><title>${esc(title)}</title>
   <path d="${e.d}" class="hit"/><path d="${e.d}" class="route" marker-end="url(#marker-${active})"/>
   ${lit ? `<path d="${e.d}" class="liquid"/>` : ''}</g>`;
  });
  const headings = m.cols
    .map(
      (col, i) =>
        `<g class="col-name" transform="translate(${m.portrait ? 35 : col[0].x} ${m.portrait ? col[0].y - 25 : 24})"><text x="0" y="10">${String(i + 1).padStart(2, '0')}　${labelFor(col, U.gMode, i, m.cols.length)}</text>${m.portrait ? '' : '<path d="M0 24H176"/>'}</g>`
    )
    .join('');
  return `<svg id="graph-svg" viewBox="0 0 ${m.width} ${m.height}" aria-label="${U.gMode === 'project' ? '项目实例图' : '决策流图'}"  role="group"><defs>${arrows()}</defs><g id="viewport">${headings}${links.filter((_, i) => !m.routes.has(m.edges[i])).join('')}${links.filter((_, i) => m.routes.has(m.edges[i])).join('')}${m.nodes.map((n) => node(n, m)).join('')}</g></svg>`;
}
function isAncestor(id, selected, edges) {
  const found = new Set([id]);
  for (const k of found) for (const edge of edges) if (edge.a === k) found.add(edge.b);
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
    props = Object.entries(o.properties || o.results || {}),
    types = { integer: '整数', string: '文本', number: '数值', boolean: '布尔', date: '日期' };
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
 ${block(o.results ? '结果字段' : '属性', props, ([k, v]) => `<div class="def-line"><div><b>${esc(v.label || k)}</b><small>${esc(k)}</small></div>${pill([types[v.type] || v.type, v.unit, v.required ? '必填' : ''].filter(Boolean).join(' · '))}</div>`)}
 ${block(o.results ? '决策依赖' : words.link, relationships, (l) => `<button class="def-line" data-act="gPick" data-arg="${esc(l.from === id ? l.to : l.from)}"><div><b>${esc(nameOf(l.from === id ? l.to : l.from))}</b><small>${esc(linkName(l))} · ${l.role === 'input' ? '输入' : l.role === 'output' ? '输出' : '关联'}</small></div>${ic('right', 14)}</button>`)}
 ${block('函数', functions, (k) => defButton('fn', k, g.functions[k]?.label || k))}
 ${block('动作', actions, (k) => defButton('action', k, g.actions[k]?.does || k))}
 </div>`;
}
const defButton = (type, key, label) =>
  `<button class="def-line" data-act="graphDefinition" data-arg="${esc(type + ':' + key)}">${esc(label)}${ic('right', 14)}</button>`;
function detail() {
  if (U.gMap.observed) return observedDetails(U.gMap);
  if (U.gMode === 'project' && U.graphHost?.historical) return U.graphHost.historyDetail();
  const id = U.gSelected,
    o = subject(id);
  if (!o || !U.gMap.nodes.length)
    return `${empty(o ? nameOf(id) : '没有选中的对象', U.gMode === 'project' ? '这里只展示当前修订中实际存在的记录。' : '输入和输出关系由本体显式声明。', 'cube')}<div class="actions">${btn('gMode', '返回本体全景', 'graph', 'slim', 'atlas')}</div>`;
  const n = U.gMap.nodes.find((n) => n.id === id);
  if (U.gMode === 'project' && !running()) {
    return `<div class="detail-heading">${pill('实例对应的定义', 'blue')}<h2>${esc(nameOf(id))}</h2><p>${esc(o.description || o.identity || '查看此实例引用的属性与关系。')}</p>
    ${btn('gScope', U.graphHost ? '核对试做取值' : '核对本次取值', 'play', 'slim primary', 'run')}</div>
    ${U.graphHost?.tools('objects', id) || ''}<div class="g-body">${definitionList(id, o)}<div class="actions">${neighbors(id, 'in')}${neighbors(id, 'out')}</div></div>`;
  }
  const isDecision = decisionObject(id);
  const related = U.gMode === 'project' ? caseFacts(id) : [],
    own = new Set(related.map(([k]) => k));
  const parents = new Set(related.flatMap(([, v]) => v.parents || []).filter((k) => !own.has(k)));
  const children = Object.entries(U.s.facts).filter(
    ([k, v]) => !own.has(k) && v.parents?.some((p) => own.has(p))
  );
  const affected = Object.values(U.s.trace).filter((t) => t.path.some((k) => own.has(k)));
  const pages = new Set(affected.map((t) => t.page));
  const methods = Object.entries(ag().methods).filter(([k, m]) => bindings(m).includes(id));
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
  const project = U.gMode === 'project';
  const inList = U.gMode === 'project' ? inputLinks(U.gMap) : neighbors(id, 'in'),
    outList = project ? '' : neighbors(id, 'out');
  return `<div class="detail-heading">
 <div class="pushrow">${pill(palette[n?.type || 'object'][3], isDecision ? 'violet' : 'blue')}${btn('gMode', '本体全景', 'graph', 'link slim', 'atlas')}</div>
 <div class="pushrow"><h2>${esc(nameOf(id))}</h2>${U.s.controls?.[id] ? btn('trial', '试改条件', 'swap', 'slim', id) : ''}</div>
 ${o.description ? `<p>${esc(o.description)}</p>` : ''}
 ${
   U.gMode === 'project'
     ? `<p class="instance-note">${
         U.graphHost
           ? (U.s.archived ? '旧版试做 · 只读。' : '本版试做。') +
             esc(U.s.scope) +
             ' · r' +
             U.s.rev +
             '，可追溯到原表和试做稿。'
           : '当前修订的证据与引用。切到「定义」可查看对象和关系。'
       }</p>`
     : ''
 }
 </div>${U.graphHost?.tools('objects', id) || ''}<div class="g-body">
 ${
   isDecision
     ? `<div class="io-flow">
 ${stage(
   '1',
   project ? '项目依据' : '输入',
   `<div class="actions">${inList || (project ? '<small>当前记录没有原件引用</small>' : '<small>未声明输入关系</small>')}</div>${
     project
       ? Array.from(parents)
           .filter((k) => U.s.facts[k])
           .map((k) => factrow([k, U.s.facts[k]]))
           .join('')
       : ''
   }`
 )}
 ${stage(
   '2',
   '判断依据',
   `${project && why.length ? why.map((w) => (w.length > 108 ? `<details class="instance-logic"><summary>${esc(cut(w, 60))}</summary><p>${esc(w)}</p></details>` : `<p>${esc(w)}</p>`)).join('') : !methods.length && !o.functions?.length ? '<p>尚未声明函数或业务方法。</p>' : ''}
 ${methods.map(([k, v]) => `<button class="method-link" data-act="graphDefinition" data-arg="${esc('method:' + k)}">${ic('book', 15)}<span>${esc(cut(v.title, 34))} · v${esc(v.version)}</span>${ic('right', 14)}</button>`).join('')}
 ${(o.functions || []).map((k) => defButton('fn', k, ag().functions[k]?.label || k)).join('')}`,
   'logic'
 )}
 ${stage('3', '输出与影响', project ? outputs.map(factrow).join('') + children.map(factrow).join('') : `<div class="actions">${outList || '<small>未声明输出关系</small>'}</div>${(o.actions || []).map((k) => defButton('action', k, title(ag().actions[k], k))).join('')}`, 'out')}
 ${!project && !U.graphHost?.noRun ? btn('gScope', '查看本次判断与计算', 'play', 'slim primary', 'run') : ''}
 </div>`
     : `<div class="g-values"><h3>${project ? '项目实例' : '关联定义'}</h3>${project ? related.map(factrow).join('') : ''}
 <div class="actions">${inList}${outList}</div>${methods.map(([k, v]) => defButton('method', k, v.title)).join('')}</div>`
 }
 ${affected.length ? `<button class="affected" data-act="traceObject" data-arg="${esc(id)}"><span>${ic('flow', 16)} 影响 ${pages.size} 页 · ${affected.length} 个要素</span>${ic('arrow', 16)}</button>` : ''}
 ${project ? '' : definitionList(id, o)}
 ${U.graphHost ? '' : `<div class="actions">${isDecision ? btn('askObject', '访谈此决策', 'interview', 'slim', id) : ''}${btn('libraryObject', '相关知识', 'book', 'slim', id)}</div>`}
 </div>`;
}
function graphDef(arg) {
  const t = arg.split(':')[0],
    key = arg.slice(t.length + 1),
    g = ag();
  const v = g[{ fn: 'functions', action: 'actions', method: 'methods' }[t]]?.[key];
  if (!v) return;
  const fields = {
    statement: '函数逻辑',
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
    applies_to: '适用对象',
    decisions: '适用决策',
    version: '版本',
  };
  const lines = Object.entries(fields)
    .filter(([k]) => v[k] != null && v[k] !== '' && (!Array.isArray(v[k]) || v[k].length))
    .map(
      ([k, label]) =>
        `<div class="def-info"><small>${label}</small><div class="prose">${esc(Array.isArray(v[k]) ? v[k].map((x) => (subject(x) ? nameOf(x) : display(x))).join('\n') : explanation(v[k]))}</div></div>`
    )
    .join('');
  modal(
    palette[t][3],
    `<h2>${esc(v.title || v.label || v.does || key)}</h2><small>${esc(key)}</small>${U.graphHost?.tools({ fn: 'functions', action: 'actions', method: 'methods' }[t], key) || ''}${lines}${v.body ? `<article class="method-note">${esc(v.body.trim()).replace(/^#+ (.+)$/gm, '<b>$1</b>')}</article>` : ''}`
  );
}
function edgeDetail(ix) {
  const e = U.gMap.edges[ix],
    a = nameOf(e.a),
    b = nameOf(e.b);
  modal(
    '关系定义',
    `<h2>${esc(a)} → ${esc(b)}</h2>${e.links
      .map(
        (
          l
        ) => `<div class="def-info"><b>${esc(linkName(l))}</b><p>${esc(l.name)} · ${l.role === 'input' ? '输入关系，图中按信息流方向展示' : l.role === 'output' ? '输出关系' : '对象关联'}</p><small>定义方向　${esc(nameOf(l.from) + ' → ' + nameOf(l.to))}</small>
 ${
   U.graphHost?.tools(
     'links',
     Object.keys(flowData().edges).find((k) => flowData().edges[k] === l)
   ) || ''
 }
 ${Object.entries(l.fields || {})
   .map(
     ([k, unit]) =>
       `<p>${esc((subject(l.to)?.properties || subject(l.to)?.results)?.[k]?.label || k)} ${unit ? pill(unit) : ''}</p>`
   )
   .join('')}</div>`
      )
      .join('')}
 <div class="actions end">${btn('gPick', a, 'cube', '', e.a)}${btn('gPick', b, 'arrow', 'primary', e.b)}</div>`
  );
}
// The same SVG controls are interactive in the workbench and the builder.
export function graphKey(e) {
  if (e.defaultPrevented || U.view !== 'graph' || $('#modal').open) return false;
  if (e.key === 'Escape' && !U.gMap && U.atlas?.big) {
    e.preventDefault();
    U.handlers.atWide();
    return true;
  }
  const node = e.target.closest('svg .at-node[data-act],svg .g-node[data-act],svg .g-edge[data-act]');
  if (node && ['Enter', ' '].includes(e.key)) {
    e.preventDefault();
    node.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    return true;
  }
  return false;
}

function instanceOverview() {
  return (
    U.gMode === 'project' &&
    !U.graphHost?.historical &&
    !U.graphHost?.noRun &&
    projection().tasks.size > 0 &&
    Object.keys(ag().objects).length > 0 &&
    Object.keys(U.s.facts).length > 0
  );
}
export function graph() {
  if (!U.gMode) U.gMode = 'atlas';
  if (U.questionId && !questionTarget(U.questionId)) U.questionId = '';
  const g = ag(),
    project = U.gMode === 'project',
    layered = U.gMode === 'atlas' || (instanceOverview() && !U.gEvidenceMap);
  if (project && layered) syncInstance(U.gSelected);
  const m = (U.gMap = layered ? null : layout(build()));
  const dir =
    U.gMode === 'flow'
      ? decisionDirectory(
          m.task?.key || taskFor(U.gSelected)?.key,
          decisionObject(U.gSelected) ? '' : U.gSelected
        )
      : null;
  const modes = tabbar(
    'gMode',
    [
      ['atlas', '本体全景', 'graph'],
      ['flow', '决策流', 'flow'],
      ['project', '项目实例', 'file'],
    ],
    U.gMode
  );
  const intro =
    U.gMode === 'flow'
      ? running()
        ? '按记录回看输入值、计算和判断结果'
        : '沿箭头追踪前置判断和下游影响'
      : project
        ? '核对本次取值、原始依据和稿件引用'
        : '';
  const heading = U.graphHost
    ? U.graphHost.toolbar(modes)
    : `<div class="titlebar"><div><h1>${U.gMode === 'flow' ? '决策流' : project ? '项目实例' : '本体图谱'}</h1><p>${intro || (U.s.selection.ontology ? 'Agent v' + esc(U.s.selection.version) + '　·　' : '') + Object.keys(g.objects).length + ' 类对象　' + Object.keys(g.links).length + ' 条关系　' + projection().tasks.size + ' 项决策'}</p></div>
 <div class="actions">${modes} ${project && layered ? pill('当前修订 r' + U.s.rev, 'green') : scopeSwitch()}${btn('gModules', '项目选版', 'stack')}</div></div>`;
  return `${heading}
 ${questionContext()}
 ${
   !m
     ? atlas()
     : `<section class="graph-grid ${dir?.panel ? 'with-decisions' : ''} ${m.portrait ? 'portrait' : ''}">
 ${dir?.panel || ''}<div class="g-canvas card"><div class="g-tools">${dir?.toggle || ''}
 ${instanceOverview() ? btn('gEvidenceMap', '返回实例图谱', 'back', 'slim') : ''}
 ${U.graphHost ? (project ? U.graphHost.casePicker() : scopeSwitch()) : ''}
 ${
   project
     ? projectTools()
     : m.observed
       ? observedTools(m)
       : `<div class="g-search-wrap">${search('graph-query', '查找对象、属性或业务方法')}<div class="matches" hidden></div></div>
 <select id="gModule" aria-label="按本体模块筛选">${opts([['', '全部模块'], ...Object.entries(g.modules).map(([k, v]) => [k, (g.selection?.ontology?.modules[k]?.name || k) + ' · ' + v])], U.gLayer)}</select>
 ${tabbar(
   'gFlowRange',
   [
     ['direct', '直接关联'],
     ['chain', '上下游'],
     ['all', '全图'],
   ],
   m.range
 )}`
 }${project && U.graphHost ? scopeSwitch() : ''}</div>
 <div class="graph-stage">${scene(m)}${flowLocator(m)}
 ${m.nodes.length ? `<div class="zoom-group">${ico('gZoom', 'minus', '缩小', '0.84')}<button data-act="gReset" aria-label="恢复适应大小" id="zoom-state">100%</button>${ico('gZoom', 'add', '放大', '1.2')}${ico('gReset', 'zoom', '适应窗口')}</div>` : ''}</div>
 <div class="g-caption">${project ? (U.graphHost?.historical ? '<span class="enter">原始文件</span><span class="leave">已关联摘录</span>' : '<span class="enter">项目依据</span><span class="leave">结果与引用</span>') : m.observed ? '<span class="enter">项目事实</span><span class="leave">关联结果</span>' : '<span class="enter">上游输入</span><span class="dec">决策事项</span><span class="leave">下游影响</span>'}<div class="push"></div><small>${m.nodes.length} 个节点 · 滚轮缩放，拖动平移</small></div></div>
 <aside class="g-detail card scroll" data-scroll="g-${U.gMode}-${esc(U.gSelected)}">${detail()}</aside></section>`
 }`;
}
// A small locator keeps distant branches discoverable at reading scale.
// Its window accounts for the empty margins from SVG preserveAspectRatio.
function flowLocator(m) {
  if (U.gMode !== 'flow' || !m.nodes.length || m.portrait) return '';
  const routes = m.edges
    .map(
      (e) =>
        `<path d="${e.d}" stroke="${m.routes.has(e) ? '#96a5d8' : '#d8dfea'}" stroke-width="4" fill="none"/>`
    )
    .join('');
  const cards = m.nodes
    .map(
      (n) =>
        `<rect x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="15" fill="${n.id === U.gSelected ? '#6244d5' : m.seen.has(n.id) ? '#7394d4' : '#d3dded'}"/>`
    )
    .join('');
  return `<button class="g-locator" hidden aria-label="定位到图中选定区域" title="点击缩略图移动视野，按回车回到选中项">
 <svg viewBox="0 0 ${m.width} ${m.height}" aria-hidden="true">${routes}${cards}
 <rect id="g-window" fill="#4271f1" fill-opacity=".09" stroke="#365ad0" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg></button>`;
}
function syncLocator(v) {
  const mini = $('.g-locator');
  if (!mini) return;
  const m = U.gMap,
    svg = $('#graph-svg'),
    scale = svgScale();
  const w = svg.clientWidth / scale,
    h = svg.clientHeight / scale;
  const x = ((m.width - w) / 2 - v.x) / v.z,
    y = ((m.height - h) / 2 - v.y) / v.z;
  mini.hidden = v.z < 1.08;
  if (mini.hidden) return;
  const box = $('#g-window');
  for (const [k, n] of Object.entries({ x, y, width: w / v.z, height: h / v.z })) box.setAttribute(k, n);
  mini.onclick = (e) => {
    if (!e.detail) {
      U.gTransform = null;
      centerSelection();
      transform();
      return;
    }
    const p = new DOMPoint(e.clientX, e.clientY).matrixTransform($('svg', mini).getScreenCTM().inverse());
    const center = (n, l) => l / 2 - Math.min(l, Math.max(0, n)) * v.z;
    U.gTransform = { x: center(p.x, m.width), y: center(p.y, m.height), z: v.z };
    transform();
  };
}
function svgScale() {
  return $('#graph-svg')?.getScreenCTM()?.a || 1;
}
function centerSelection() {
  const m = U.gMap;
  if (U.gMode !== 'flow' || U.gTransform || m.portrait) return;
  const z = 0.94 / svgScale();
  if (z < 1.12) return;
  const focus =
    m.loc.get(U.gSelected) ||
    m.nodes.find((n) => n.type === 'decision') ||
    m.nodes.at(Math.floor(m.nodes.length / 2));
  if (!focus) return;
  const shift = (extent, p) => Math.max(extent * (1 - z), Math.min(0, extent / 2 - p * z));
  U.gTransform = { x: shift(m.width, focus.x + focus.w / 2), y: shift(m.height, focus.y + focus.h / 2), z };
}
function transform() {
  let el = $('#viewport');
  if (!el) return;
  let v = U.gTransform || { x: 0, y: 0, z: 1 };
  U.gTransform = v;
  $('#graph-svg').classList.toggle('magnified', v.z !== 1);
  el.setAttribute('transform', `translate(${v.x} ${v.y}) scale(${v.z})`);
  $('#zoom-state').textContent = Math.round(v.z * 100) + '%';
  syncLocator(v);
}
function zoom(k, p) {
  const v = U.gTransform;
  if (!v) return;
  const z = Math.min(Math.max(5, 2 / svgScale()), Math.max(0.5, v.z * k));
  const x = p?.x ?? U.gMap.width / 2,
    y = p?.y ?? U.gMap.height / 2;
  U.gTransform = { x: x - ((x - v.x) * z) / v.z, y: y - ((y - v.y) * z) / v.z, z };
  transform();
}
function setupSearch() {
  const input = $('#graph-query');
  if (!input) return;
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
export function afterGraph() {
  mountDirectory();
  setupSearch();
  if (!U.gMap) return afterAtlas();
  const svg = $('#graph-svg');
  if (!svg) return;
  centerSelection();
  transform();
  if ($('.g-locator')) {
    const observer = new ResizeObserver(() => {
      if (svg.isConnected && U.gTransform) syncLocator(U.gTransform);
      else observer.disconnect();
    });
    observer.observe(svg);
  }
  const position = (e) => new DOMPoint(e.clientX, e.clientY).matrixTransform(svg.getScreenCTM().inverse());
  svg.addEventListener(
    'wheel',
    (e) => {
      if (e.ctrlKey || e.metaKey || (!phone.matches && Math.abs(e.deltaY) > 0)) {
        e.preventDefault();
        zoom(Math.exp(-e.deltaY * 0.0018), position(e));
      }
    },
    { passive: false }
  );
  svg.addEventListener('pointerdown', (e) => {
    if (
      e.target.closest('[data-act]') ||
      e.button !== 0 ||
      (phone.matches && e.pointerType === 'touch' && U.gTransform.z === 1)
    )
      return;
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
}
function change(k, v) {
  U[k] = v;
  U.gTransform = null;
  U.render();
}

function show(mode, id, question = '') {
  if (!['atlas', 'flow', 'project'].includes(mode)) return;
  U.gEvidenceMap = false;
  if (mode === 'project') U.gScope = 'run';
  else if (U.gMode === 'project' && mode === 'atlas') U.gScope = 'definition';
  if (mode === 'atlas') return showAtlas(id, question);
  U.gSelected = id;
  if (mode === 'flow' && (U.gMode !== mode || question)) U.gFlowRange = null;
  U.gMode = mode;
  U.gLayer = '';
  U.gTransform = null;
  U.gFocus = mode === 'flow' && Boolean(question || decisionObject(id));
  U.questionId = question;
  if (U.atlas) U.atlas.big = false;
  navigate('graph');
}
function locateQuestion(id, mode) {
  const target = questionTarget(id);
  if (!target) return;
  U.agentReturn = id;
  U.atlas = null;
  show(mode, target, id);
}
act({
  locateQuestion: (id, mode) => (id ? locateQuestion(id, mode) : locateQuestion(U.questionId, U.gMode)),
  exitQuestion: () => show(U.gMode, U.gSelected),
  gScope: (scope) => {
    if (!['definition', 'run'].includes(scope) || (scope === 'run' && U.graphHost?.noRun)) return;
    if (U.gScope === scope) return;
    U.gScope = scope;
    U.gTransform = null;
    if (U.gMode === 'flow' && scope === 'run') U.gLayer = '';
    U.render();
  },
  gEvidenceMap: () => {
    if (!instanceOverview()) return;
    U.gEvidenceMap = !U.gEvidenceMap;
    U.gScope = 'run';
    U.gTransform = null;
    if (U.atlas) U.atlas.big = false;
    U.render();
  },
  gMode: (mode) => {
    if (U.graphHost) return U.graphHost.mode(mode);
    const target = questionTarget(U.questionId);
    show(mode, target || U.gSelected, target ? U.questionId : '');
  },
  gPick: (id) => {
    if (!subject(id)) return;
    close();
    if (!canTrace(id) && U.gMode !== 'project') return showAtlas(id);
    if (U.gMode === 'project' && !availableCases().some(([key]) => key === id)) return showAtlas(id);
    if (!U.gMap?.loc.has(id) || (U.questionId && !U.gMap.seen.has(id))) {
      U.gLayer = '';
      U.gFocus = false;
      U.questionId = '';
    }
    U.gTransform = null;
    U.gSelected = id;
    U.render();
  },
  openObject: (id) => showAtlas(id),
  openFlow: (id) => show('flow', id, U.questionId && questionTarget(U.questionId) === id ? U.questionId : ''),
  gEdge: edgeDetail,
  graphDefinition: graphDef,
  gFlowRange: (range) => {
    if (!['direct', 'chain', 'all'].includes(range)) return;
    U.gFocus = range !== 'all';
    change('gFlowRange', range);
  },
  gZoom: (k) => zoom(+k),
  gReset: () => {
    U.gTransform = null;
    transform();
  },
  gModules: () =>
    modal(
      '项目选版',
      `${projectVersion()}<p>本项目固定使用以下定义与业务方法。后续评审不会自动替换当前选版。</p><div class="vstack">${Object.entries(
        ag().modules
      )
        .map(
          ([k, v]) =>
            `<div class="pushrow"><b>${esc(U.s.selection.ontology?.modules[k]?.name || k)}</b>${pill(v, 'blue')}</div>`
        )
        .join('')}${Object.entries(ag().methods)
        .map(([k, v]) => defButton('method', k, v.title + ' · ' + v.version))
        .join('')}${tip(U.s.guidance || '项目通过 Ko-wiki 候选或锁定版本加载。')}</div>`
    ),
});
U.changes.gModule = (v) => {
  U.questionId = '';
  U.gFocus = false;
  change('gLayer', v);
};
U.inputs['graph-query'] = (t) => {
  const needle = t.trim().toLowerCase();
  const matches = names().filter(
    ([k, v]) =>
      canTrace(k) &&
      (
        k +
        JSON.stringify(v) +
        Object.values(ag().methods)
          .filter((m) => bindings(m).includes(k))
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
          `<button data-act="gPick" data-arg="${esc(k)}">${ic(decisionObject(k) ? 'target' : 'cube', 15)}<span>${esc(nameOf(k))}</span></button>`
      )
      .join('') || '<p>没有找到对象</p>';
};
