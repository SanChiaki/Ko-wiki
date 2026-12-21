// The diagram is a view. Only the gray catalog edges are formal ontology links.
// A decision opens a scoped set of definitions. The object network can be panned independently.
import { cardColumns, relationshipLabels, objectLayout, objectCard, cardPath } from './object-cards.js';
import { U, $, $$, esc, ic, cut } from './ui.js';
import {
  decisionItems,
  graphData,
  isDecision,
  label,
  linkName,
  object,
  objectForPath,
  arc,
  title,
} from './definitions.js';
import { capabilities, running, projection, evidence, focusOf, resource, statusLabel } from './projection.js';

const relation = {
  read: '读取',
  effect: '影响',
  scope: '业务方法适用范围',
  binding: '决策关联',
  returns: '函数返回',
  write: '动作写入',
};
const colors = {
  read: '#2567db',
  effect: '#008973',
  write: '#008973',
  returns: '#088c79',
  scope: '#d17a21',
  binding: '#8056d6',
  link: '#a6b6cc',
};
const short = (x, n) => cut(String(x || ''), n);
export const activeKey = (a) => a.task || a.link || a.impl || a.select;
export const currentFocus = (a) => (activeKey(a) ? focusOf(a.tab, activeKey(a)) : null);
export const openTask = (a) => projection().tasks.get(a.context);
const badgeState = (kind, state) => {
  if (!running()) return '';
  const text =
    state === 'used'
      ? kind === 'functions'
        ? '有结果'
        : '有记录'
      : state === 'linked'
        ? '稿件引用'
        : statusLabel[state];
  return `<small class="lp-status is-${state}">${text}</small>`;
};

function taskRow(t, a) {
  const chosen = t.key === a.context;
  return `<button data-act="atTask" data-arg="${esc(t.key)}" class="lp-task at-node" data-type="decisions" data-id="${esc(t.key)}"
 aria-pressed="${chosen}" aria-label="${esc('查看决策 · ' + t.name)}" title="${esc(t.q?.question || t.name)}">
   <b>${ic('target', 16)}<span>${esc(t.name)}</span>${badgeState('decisions', t.run.status)}</b>
 </button>`;
}

function decisions(tasks, a) {
  const groups = new Map();
  for (const t of tasks) {
    if (!groups.has(t.topic)) groups.set(t.topic, []);
    groups.get(t.topic).push(t);
  }
  if (!groups.size) return '';
  return `<div class="lp-groups scroll" data-scroll="lp-tasks" aria-label="决策事项">${[...groups]
    .map(
      ([name, items]) => `<section class="lp-topic" style="--count:${items.length}">
 <h3><span>${esc(name || '决策事项')}</span></h3><div class="lp-task-row">${items.map((t) => taskRow(t, a)).join('')}</div></section>`
    )
    .join('')}</div>`;
}
function shelf(type, keys, task, a) {
  const entries = keys.map((k) => [k, graphData()[type][k], evidence(type, k, task).state]);
  const done = entries.filter(([, , s]) => !['absent', 'linked', 'missing', 'conflict'].includes(s)).length;
  const summary = running() ? done + ' / ' + entries.length : entries.length;
  return `<section class="lp-shelf ont-${type}" data-shelf="${type}">
 <h3>${ic(decisionItems[type][1], 16)}${decisionItems[type][0]}<small title="${running() ? '有明确引用、结果或选择的条目 / 当前范围的定义' : '当前范围的定义'}">${summary}</small></h3>
 <div class="lp-items scroll" data-scroll="lp-${type}">
 ${entries
   .map(([k, v, state]) => {
     const name = title(v, k);
     const details = type === 'methods' ? ' · v' + v.version : '';
     return `<button class="at-node lp-entry" data-type="${type}" data-id="${esc(k)}" data-act="atImpl" data-arg="${esc(type + ':' + k)}" title="${esc(name + details)}" aria-pressed="${a.tab === type && a.impl === k}">
    <span>${esc(name)}</span>${running() ? badgeState(type, state) : type === 'methods' ? `<small>v${esc(v.version)}</small>` : ''}</button>`;
   })
   .join('')}</div></section>`;
}

export function ontologyMap(a) {
  const focus = currentFocus(a);
  const scoped = a.focus && focus;
  const task = openTask(a);
  const tasks = [...projection().tasks.values()].filter((t) => !scoped || focus.decisions.includes(t.key));
  const sections = [];
  let rows = 0;
  if (task) {
    for (const t of capabilities) {
      const keys = task[t].filter((k) => graphData()[t][k] && (!scoped || focus[t].includes(k)));
      if (!keys.length) continue;
      rows = Math.max(rows, Math.min(3, keys.length));
      sections.push(shelf(t, keys, task, a));
    }
  }
  const n = scoped ? focus.objects.length : Object.keys(graphData().objects).length;
  const network = `<div class="lp-network"><div class="lp-graph-head"><span>${ic('cube', 14)}业务对象<small class="lp-object-count"></small></span><span class="lp-hover" aria-live="polite"></span></div>
   <svg class="at-svg" id="lp-svg" role="group" aria-label="业务对象及其关系"></svg></div>`;
  const chooser = task ? decisions(tasks, a) : '';
  const layers = sections.length
    ? `<div class="lp-shelves" style="--lanes:${sections.length}">${sections.join('')}</div>`
    : '';
  return `<div class="lp-board ${task ? 'lp-expanded' : 'lp-overview'} ${running() ? 'in-run' : ''}" id="at-graph" style="--rows:${rows};--card-rows:${Math.min(8, Math.ceil(n / 2))}">
   ${chooser + layers + network}
   ${sections.length ? '<svg class="lp-wires" aria-hidden="true"></svg>' : ''}
 </div>`;
}

// Sort by declared relations, then by the barycenter of neighbors. Stable ties retain
// catalog order, so changing between the contract and observed run never shuffles nodes.
function arrange(ids, edges, w, h, cards) {
  const peers = new Map(ids.map((k) => [k, []]));
  const sources = new Set(),
    targets = new Set(),
    reads = new Set(),
    writes = new Set();
  for (const [, l] of edges) {
    peers.get(l.from).push(l.to);
    peers.get(l.to).push(l.from);
    if (l.role === 'input') reads.add(l.to);
    if (l.role === 'output') writes.add(l.to);
    if (l.role) {
      const [a, b] = arc(l);
      sources.add(a);
      targets.add(b);
    }
  }
  const columns = Array.from({ length: 5 }, () => []);
  const free = [];
  for (const id of ids) {
    if (isDecision(id)) columns[2].push(id);
    else if (reads.has(id)) columns[1].push(id);
    else if (writes.has(id) && !sources.has(id)) columns[4].push(id);
    else if (targets.has(id)) columns[3].push(id);
    else if (sources.has(id)) columns[1].push(id);
    else free.push(id);
  }
  for (const k of free) {
    const toRight = peers.get(k).some((other) => writes.has(other));
    const col = toRight ? 4 : 0;
    columns[col].push(k);
  }
  let cols = columns.filter((c) => c.length);
  const portrait = w < 470;
  const maxRows = Math.max(
    3,
    Math.ceil(ids.length / Math.max(1, Math.round(Math.sqrt((ids.length * w) / (2 * h)))))
  );
  if (cards) cols = cardColumns(cols, ids.length, w, h);
  else if (
    cols.length < Math.min(3, ids.length) ||
    cols.some((c) => c.length > maxRows + 1) ||
    portrait ||
    cols.length * 100 > w
  ) {
    const count = Math.min(
      ids.length,
      portrait
        ? ids.length <= 4
          ? 2
          : 3
        : Math.min(Math.floor(w / 100), Math.max(3, Math.round(Math.sqrt((ids.length * w) / (1.9 * h)))))
    );
    const ordered = cols.flat();
    cols = Array.from({ length: count }, (_, i) =>
      ordered.slice(Math.round((i * ids.length) / count), Math.round(((i + 1) * ids.length) / count))
    );
  }
  const ranks = new Map();
  for (let i = 0; i < 6; i++) {
    for (const c of cols) c.forEach((k, j) => ranks.set(k, (j + 0.5) / c.length));
    const value = (k) =>
      (ranks.get(k) + peers.get(k).reduce((t, x) => t + ranks.get(x), 0)) / (peers.get(k).length + 1);
    for (const c of cols) c.sort((a, b) => value(a) - value(b));
  }
  if (cards) return objectLayout(cols, w, h, peers);
  const width = Math.max(w, cols.length * 98 + 14);
  const height = Math.max(h, Math.max(0, ...cols.map((c) => c.length)) * 56 + 16);
  const positions = new Map();
  const dx = (width - 14) / cols.length;
  for (const [i, col] of cols.entries())
    col.forEach((id, j) => {
      const dy = (height - 17) / col.length;
      const delta = col.length === 1 ? 0 : (i % 2 ? -1 : 1) * Math.min(7, (dy - 56) / 3);
      positions.set(id, { x: Math.round(7 + dx * (i + 0.5)), y: Math.round((j + 0.5) * dy + delta), dx });
    });
  return { width, height, positions };
}

function pathBetween(a, b, sweep) {
  const dx = b.x - a.x,
    dy = b.y - a.y;
  if (!dx && !dy) return `M${a.x - 15},${a.y - 6} c-40,-48 70,-48 32,0`;
  const unit = Math.hypot(dx, dy);
  const bend = (dx === 0 ? 32 : Math.abs(dx) > a.dx * 1.3 ? 28 * Math.sign(dy || 1) : 0) + sweep;
  const mid = { x: (a.x + b.x) / 2 - (bend * dy) / unit, y: (a.y + b.y) / 2 + (bend * dx) / unit };
  const pt = (p, r) => {
    const d = Math.hypot(mid.x - p.x, mid.y - p.y) || 1;
    return [p.x + (r * (mid.x - p.x)) / d, p.y + (r * (mid.y - p.y)) / d].join(',');
  };
  return `M${pt(a, 17)} Q${mid.x},${mid.y} ${pt(b, 19)}`;
}

function markers(prefix) {
  return `<defs>${Object.entries(colors)
    .map(
      ([k, c]) =>
        `<marker id="${prefix}${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="${c}"/></marker>`
    )
    .join('')}</defs>`;
}

function renderNetwork(a, svg) {
  const g = graphData(),
    focus = currentFocus(a);
  const ids = Object.keys(g.objects).filter((k) => !a.focus || !focus || focus.objects.includes(k));
  const present = new Set(ids);
  const edges = Object.entries(g.links).filter(
    ([k, l]) => present.has(l.from) && present.has(l.to) && (!a.focus || !focus || focus.links.includes(k))
  );
  const box = svg.getBoundingClientRect();
  const w = Math.max(260, Math.round(box.width)),
    h = Math.max(150, Math.round(box.height));
  const selected = openTask(a);
  const model = arrange(ids, edges, w, h, !selected);
  const { width, height, positions } = model;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const counts = new Map(),
    seen = new Map();
  function pair(l) {
    return [l.from, l.to].sort().join('/');
  }
  edges.forEach(([, l]) => counts.set(pair(l), (counts.get(pair(l)) || 0) + 1));
  const lines = edges
    .map(([k, l]) => {
      const key = pair(l),
        i = seen.get(key) || 0;
      seen.set(key, i + 1);
      const shift = (i - (counts.get(key) - 1) / 2) * 38 * (l.from > l.to ? -1 : 1);
      const route = (selected ? pathBetween : cardPath)(positions.get(l.from), positions.get(l.to), shift);
      const txt = label(l.from) + ' → ' + linkName(l) + ' → ' + label(l.to);
      return `<g data-type="links" data-id="${esc(k)}" data-act="atLink" data-arg="${esc(k)}" role="button" tabindex="0" class="at-connector at-node" aria-label="${esc('关系 · ' + txt)}" aria-pressed="${k === a.link}">
     <title>${esc(txt)}</title><path d="${route}" class="at-hit"/><path class="at-line" d="${route}" marker-end="url(#lp-link)"/><path class="lp-motion" d="${route}"/></g>`;
    })
    .join('');
  const nodes = ids
    .map((k) => {
      const p = positions.get(k),
        name = label(k);
      const n = Object.keys(object(k).properties || {}).length;
      const state = evidence('objects', k, selected).state;
      const pressed = a.tab === 'objects' && a.select === k;
      if (!selected) return objectCard(k, p, state, pressed);
      const labelText = short(name, Math.floor(Math.min(p.dx - 8, 180) / 12.6));
      const text = `对象 · ${name} · ${n} 个属性${running() ? ' · ' + statusLabel[state] : ''}`;
      return `<g class="at-node lp-object" data-type="objects" data-id="${esc(k)}" data-act="atPick" data-arg="${esc(k)}" role="button" tabindex="0" transform="translate(${p.x} ${p.y})" aria-pressed="${pressed}" aria-label="${esc(text)}">
      <title>${esc(text)}</title><circle class="halo" r="20"/><circle class="core" r="15"/>
      ${ic('cube', 16).replace('<svg ', '<svg x="-8" y="-8" ')}
      <text text-anchor="middle" y="33">${esc(labelText)}</text>
      ${running() && ['manual', 'missing', 'conflict'].includes(state) ? `<circle cx="13" cy="-12" r="5" class="lp-dot is-${state}"/>` : ''}
    </g>`;
    })
    .join('');
  svg.innerHTML = markers('lp-') + `<g class="at-viewport">${lines}${nodes}</g>`;
  if (!selected && ids.length) relationshipLabels(svg, model);
  if (!ids.length)
    svg.innerHTML = `<text class="lp-no-objects" x="50%" y="50%" text-anchor="middle">没有直接关联的业务对象</text>`;
}

function attributeHint(item) {
  const name = (path) => {
    const id = objectForPath(path, item.key),
      key = path.split('.').at(-1);
    return id === path ? label(id) : object(id)?.properties?.[key]?.label || key;
  };
  const parts = [];
  if (item.fields.length) parts.push('读取 ' + item.fields.map(name).join('、'));
  if (item.changed?.length)
    parts.push((item.tab === 'functions' ? '返回 ' : '写入 ') + item.changed.map(name).join('、'));
  return parts.join(' → ') || item.name;
}

function highlight(board, a, type, key) {
  const focus = focusOf(type, key),
    model = projection();
  const task = type === 'decisions' ? model.tasks.get(key) : openTask(a);
  const selected = type === 'decisions' ? task : null;
  const item = resource(type, key);
  const reads = item?.reads || selected?.reads || [];
  const writes = item?.writes || selected?.writes || [];
  const bound = selected ? [selected.id] : item?.owners || [];
  for (const el of $$('.at-node[data-type]', board)) {
    const { type: t, id: k } = el.dataset;
    const relevant = !focus || focus[t]?.includes(k);
    const active = t === type && k === key;
    let state;
    if (running()) {
      if (t === 'decisions') state = model.tasks.get(k)?.run.status;
      else state = evidence(t, k, task).state;
    }
    el.classList.toggle('at-fade', !relevant);
    el.classList.toggle('lp-idle', relevant && !active && (state === 'absent' || state === 'linked'));
    el.classList.toggle('lp-related', !!focus && relevant);
    el.classList.toggle('lp-picked', active);
    if (t === 'objects') {
      el.dataset.flow = bound.includes(k)
        ? 'anchor'
        : reads.includes(k)
          ? 'read'
          : writes.includes(k)
            ? 'effect'
            : '';
    }
    if (t === 'links') {
      const l = graphData().links[k];
      // Gray arrows follow catalog direction. Colored arrows and pulses both
      // follow the information. Selecting a link restores its formal direction.
      let flow =
        focus && (task || item) && type !== 'links' && relevant && l.role
          ? l.role === 'input'
            ? 'read'
            : 'effect'
          : 'link';
      if (running() && state === 'absent') flow = 'link';
      el.dataset.flow = flow;
      el.style.setProperty('--tone', colors[flow]);
      const line = $('.at-line', el);
      line.setAttribute('marker-start', flow === 'read' ? 'url(#lp-read)' : 'none');
      line.setAttribute('marker-end', flow === 'read' ? 'none' : 'url(#lp-' + flow + ')');
    }
  }
  for (const group of $$('.lp-shelf', board)) {
    const match =
      !!focus &&
      focus[group.dataset.shelf]?.some(
        (k) => !running() || evidence(group.dataset.shelf, k, task).state !== 'absent'
      );
    group.classList.toggle('lp-active', match);
  }
  const count = $('.lp-object-count', board);
  const listed = focus?.objects || Object.keys(graphData().objects);
  const used = listed.filter((k) => evidence('objects', k, task).rows.length).length;
  count.textContent = running() ? used + ' / ' + listed.length : listed.length;
  count.title = running() ? '有实际记录的对象 / 当前范围内的对象' : '当前范围内的对象';
  const hint = $('.lp-hover', board);
  hint.textContent =
    type === 'links' && key
      ? [
          label(graphData().links[key].from),
          linkName(graphData().links[key]),
          label(graphData().links[key].to),
        ].join(' → ')
      : type === 'objects'
        ? label(key) + ' · ' + focus.links.length + ' 条关系'
        : item
          ? attributeHint(item)
          : selected?.name || (matchMedia('(pointer:fine)').matches ? '悬停预览 · 点击锁定' : '点选查看关联');
  hint.title = hint.textContent;
  const green = $('.lp-green', board.closest('.at-center'));
  if (green) {
    const returns = type === 'functions' && item?.writes?.length;
    green.classList.toggle('returns', !!returns);
    green.querySelector('b').textContent = returns
      ? '返回'
      : type === 'actions' && item?.writes?.length
        ? '写入'
        : '影响';
  }
  return { focus, task, selected, item, type, key };
}

// Anchor a connector to a measured element so long labels, breakpoints, zoom,
// scrolling and full-screen all use the same geometry.
function wires(board, mode) {
  const overlay = $('.lp-wires', board);
  if (!overlay || !mode) return;
  const { focus, task, selected, item, type, key } = mode;
  const base = board.getBoundingClientRect();
  const shapes = [];
  const groups = $$('.lp-shelf', board),
    tasks = $$('.lp-task', board);
  const network = $('.lp-network', board).getBoundingClientRect();
  const points = new Map();
  const point = (el, side) => {
    const r = el.getBoundingClientRect();
    return {
      x: r.left + r.width / 2 - base.left,
      y: (side === 'top' ? r.top : side === 'bottom' ? r.bottom : r.top + r.height / 2) - base.top,
    };
  };
  for (const o of $$('.lp-object', board)) {
    const circle = $('.core', o);
    const p = point(circle),
      r = circle.getBoundingClientRect().width / 2;
    if (p.y > network.top - base.top && p.y < network.bottom - base.top && p.x > 0 && p.x < base.width)
      points.set(o.dataset.id, { x: p.x, y: p.y, r });
  }
  function join(a, b, kind, arrow = false) {
    if (!a || !b) return;
    if (a.x < 0 || b.x < 0 || a.x > base.width || b.x > base.width) return;
    const dy = b.y - a.y;
    const bend = Math.abs(dy) > 50 ? 0.48 : 0.72;
    const d = `M${a.x},${a.y} C${a.x},${a.y + dy * bend} ${b.x},${b.y - dy * bend} ${b.x},${b.y}`;
    const directed = arrow ? `marker-end="url(#lp-over-${kind})"` : '';
    shapes.push(
      `<path d="${d}" data-relation="${kind}" aria-label="${relation[kind] || ''}" class="lp-wire ${kind} at-line dependency" stroke="${colors[kind] || '#bccee8'}" ${directed}/>`
    );
    if (arrow) shapes.push(`<path d="${d}" class="lp-pulse" stroke="${colors[kind]}"/>`);
  }
  for (const el of tasks) {
    const k = el.dataset.id,
      t = projection().tasks.get(k),
      relevant = !focus || focus.decisions.includes(k);
    if (!relevant) continue;
    if (t !== task) continue;
    for (const group of groups) {
      const which = group.dataset.shelf;
      if (
        [...group.querySelectorAll('.lp-entry')]
          .map((el) => el.dataset.id)
          .some(
            (k) =>
              (!focus || focus[which].includes(k)) &&
              (!running() || !['absent', 'linked'].includes(evidence(which, k, t).state))
          )
      ) {
        const start = point(el, 'bottom'),
          end = point(group, 'top');
        const adjust = Math.max(-22, Math.min(22, (end.x - start.x) / 9));
        start.x += adjust;
        end.x -= adjust;
        join(start, end, 'binding');
      }
    }
  }
  if (focus) {
    for (const group of groups) {
      const which = group.dataset.shelf;
      const paths = new Set();
      const origin = point(group, 'bottom');
      const connect = (id, kind) => {
        const token = kind + ':' + id;
        if (!points.has(id) || paths.has(token) || !focus.objects.includes(id)) return;
        if (type === 'objects' && id !== key) return;
        paths.add(token);
        const p = points.get(id);
        const peer = item?.reads.includes(id) && item?.writes.includes(id);
        const side = peer ? (kind === 'read' ? -1 : 1) : Math.max(-1, Math.min(1, (p.x - origin.x) / 130));
        const socket = { x: origin.x + side * Math.min(30, group.clientWidth * 0.18), y: origin.y };
        const edge = peer ? side * 0.57 : Math.max(-0.64, Math.min(0.64, (socket.x - p.x) / 130));
        const pointOnCircle = { x: p.x + (p.r + 2) * edge, y: p.y - (p.r + 2) * Math.sqrt(1 - edge * edge) };
        if (kind === 'read') join(pointOnCircle, socket, 'read', true);
        else join(socket, pointOnCircle, kind, kind !== 'scope');
      };
      for (const k of focus[which]) {
        const r = resource(which, k);
        if (!r || (item && item !== r)) continue;
        const ev = evidence(which, k, task);
        if (running() && ['absent', 'linked'].includes(ev.state)) continue;
        if (which === 'methods') r.owners.forEach((id) => connect(id, 'scope'));
        else {
          // A result reference proves which actual parent values were involved.
          // A textual action output is never converted into an object write.
          if (running() && which === 'actions') continue;
          const reads = running()
            ? ev.rows.flatMap(([, v]) => (v.parents || []).map((p) => U.s.facts[p]?.object))
            : r.reads;
          for (const id of new Set(reads)) if (item || !r.owners.includes(id)) connect(id, 'read');
          if ((!running() && which === 'actions') || (which === 'functions' && (item || !selected)))
            for (const id of r.writes) {
              if (running() && !ev.rows.some(([, f]) => f.object === id && !f.pending && f.value != null))
                continue;
              connect(id, which === 'functions' ? 'returns' : 'write');
            }
        }
      }
    }
  }
  overlay.innerHTML = markers('lp-over-') + shapes.join('');
}

let resize;
export function mountMap(a, onReady) {
  const board = $('#at-graph'),
    svg = $('#lp-svg');
  if (!board || !svg) return;
  resize?.disconnect();
  let mode;
  const lock = () => {
    mode = highlight(board, a, a.tab, activeKey(a));
    wires(board, mode);
  };
  let size;
  const redraw = () => {
    if (!board.isConnected) return;
    // An observer also fires on initial layout. Avoid replacing a focused
    // SVG node between keydown and activation when nothing has resized.
    const shape = svg.clientWidth + '/' + svg.clientHeight;
    if (shape === size) return;
    size = shape;
    const active = svg.contains(document.activeElement) ? document.activeElement.dataset : null;
    renderNetwork(a, svg);
    onReady();
    lock();
    if (active)
      $$('.at-node', svg)
        .find((n) => n.dataset.type === active.type && n.dataset.id === active.id)
        ?.focus({ preventScroll: true });
  };
  const pending = () => wires(board, mode);
  board.addEventListener('positions', pending);
  $('.lp-groups', board)?.addEventListener('scroll', pending, { passive: true });
  const previewNode = (e) => e.target.closest('.at-node[data-type], .lp-task-link');
  function preview(e) {
    if (activeKey(a) || e.pointerType === 'touch') return;
    const node = previewNode(e);
    if (!node || node.contains(e.relatedTarget)) return;
    mode = highlight(board, a, node.dataset.type, node.dataset.id);
    wires(board, mode);
  }
  function clear(e) {
    if (activeKey(a)) return;
    const node = previewNode(e);
    if (node && !node.contains(e.relatedTarget)) lock();
  }
  for (const area of [board, $('.at-inspector')]) {
    area.addEventListener('pointerover', preview);
    area.addEventListener('pointerout', clear);
    area.addEventListener('focusin', preview);
    area.addEventListener('focusout', clear);
  }
  redraw();
  resize = new ResizeObserver(redraw);
  resize.observe(svg);
  // Reveal the current neighbourhood inside each lane without scrolling the page.
  for (const lane of $$('.lp-groups, .lp-items', board)) {
    const hit = $('.lp-picked', lane) || $('.lp-related:not(.lp-idle)', lane) || $('.lp-related', lane);
    if (!hit) continue;
    const box = lane.getBoundingClientRect(),
      r = hit.getBoundingClientRect();
    if (r.left < box.left || r.right > box.right)
      lane.scrollLeft += (r.left + r.right - box.left - box.right) / 2;
    if (r.top < box.top || r.bottom > box.bottom) lane.scrollTop += r.top - box.top - 4;
  }
  pending();
}
