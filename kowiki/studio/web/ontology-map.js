// The diagram is a view. Only the gray catalog edges are formal ontology links.
// A decision opens a scoped set of definitions. The object network can be panned independently.
import { manyTasks } from './decision-directory.js';
import { relationshipLabels, fit, objectCard } from './object-cards.js';
import { layerButton, settings, visibleBands } from './graph-settings.js';
import { relationLayout, layerLayout, cardPath } from './atlas-layout.js';
import { U, $, $$, esc, ic } from './ui.js';
import {
  arc,
  decisionItems,
  graphData,
  subject,
  label,
  linkName,
  object,
  objectForPath,
  description,
} from './definitions.js';
import { running, projection, evidence, focusOf, resource, statusLabel, factText } from './projection.js';

const relation = {
  read: '读取',
  effect: '影响',
  scope: '适用范围',
  returns: '规则输出',
  write: '动作写入',
};
const colors = {
  read: '#2567db',
  effect: '#008973',
  write: '#008973',
  returns: '#088c79',
  scope: '#d17a21',
  link: '#a6b6cc',
};
export const activeKey = (a) => a.task || a.link || a.impl || a.select;
export const openTask = (a) => projection().tasks.get(a.context);
// A scoped function can be attached to a decision without declaring reads.
function mappedFocus(type, key, task) {
  const focus = focusOf(type, key);
  if (task && focus && !focus.objects.length && resource(type, key)) {
    return { ...focus, objects: task.objects, links: task.links };
  }
  return focus;
}
const currentFocus = (a) => mappedFocus(a.tab, activeKey(a), openTask(a));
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
 aria-pressed="${chosen}" aria-label="${esc('查看决策 · ' + t.name)}" title="${esc([t.name, t.q?.question].filter(Boolean).join(' · '))}">
   <b>${ic('target', 16)}<span>${esc(t.name)}</span>${badgeState('decisions', t.run.status)}</b>
 </button>`;
}

function decisions(tasks, a) {
  const groups = new Map();
  for (const t of tasks) {
    if (!groups.has(t.topic)) groups.set(t.topic, []);
    groups.get(t.topic).push(t);
  }
  if (!groups.size) return '<small class="lp-no-tasks">当前范围没有已声明的决策</small>';
  return `<div class="lp-groups scroll" data-scroll="lp-tasks" aria-label="决策事项">${[...groups]
    .map(
      ([name, items]) => `<section class="lp-topic" style="--count:${items.length}">
 <h3><span>${esc(name || '未分组')}</span></h3><div class="lp-task-row">${items.map((t) => taskRow(t, a)).join('')}</div></section>`
    )
    .join('')}</div>`;
}
// A selection highlights the neighbourhood. Only the explicit focus control
// narrows the drawing. Use the pinned topology even if a run has fewer edges.
function networkScope(a, task) {
  const g = graphData();
  const focus = a.focus && currentFocus(a);
  const ids = focus ? focus.objects : Object.keys(g.objects);
  const visible = new Set(ids);
  const topology = Object.entries(g.links).filter(([, l]) => visible.has(l.from) && visible.has(l.to));
  const allowed = focus && new Set(focus.links);
  const links = allowed ? topology.filter(([k]) => allowed.has(k)) : topology;
  const edges = running()
    ? links
        .filter(([k]) => evidence('links', k, task).rows.length)
        .map(([key, link]) => {
          const [from, to] = arc(link);
          return [key, { ...link, from, to, label: '实际依赖' }];
        })
    : links;
  return { ids, topology, edges };
}

export function ontologyMap(a, searchBox, tools, directory) {
  const task = openTask(a),
    focus = a.focus && currentFocus(a);
  const tasks = [...projection().tasks.values()].filter((t) => !focus || focus.decisions.includes(t.key));
  const quick = !directory.panel && !manyTasks() && tasks.length > 0;
  return `<div class="lp-board ${task ? 'lp-expanded' : 'lp-overview'} ${running() ? 'in-run' : ''}" id="at-graph">
  <div class="lp-task-band at-bar">
   ${searchBox}
   ${quick ? `<button data-act="dnToggle" class="lp-band-label" title="查找对象、属性或决策">本体目录</button>${decisions(tasks, a)}` : directory.toggle}
   ${!quick && task && !directory.panel ? `<span class="dn-context" title="${esc(task.name)}">${ic('target', 15)}${esc(task.name)}</span>` : ''}
   <div class="push"></div>${layerButton()}
   ${running() ? '' : `<button class="ob-option" data-act="atLabels" aria-pressed="${!a.noLabels}">${ic('link', 15)}关系名称</button>`}
   ${tools}
  </div>
  <div class="lp-network">
   <svg class="at-svg" id="lp-svg" role="group" aria-label="${running() ? '项目取值与引用' : '对象及其关系'}"></svg>
  </div>
 </div>`;
}

function markers(prefix) {
  return `<defs>${Object.entries(colors)
    .map(
      ([k, c]) =>
        `<marker id="${prefix}${k}" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse"><path d="M0 0 10 5 0 10Z" fill="${c}"/></marker>`
    )
    .join('')}</defs>`;
}

function bandRows(model) {
  return model.rows
    .map(
      (b) => `<g class="ob-band band-${b.index}">
 <rect class="ob-tint" x="9" y="${b.y - b.h / 2}" width="${model.width - 18}" height="${b.h}" rx="11"/>
 <g class="ob-band-head" transform="translate(18 ${b.y})">
 <title>${b.title} · ${b.meaning}</title>
 <text y="-4">${b.title}</text>
 <text class="ob-count" y="15">${b.ids.length} 个对象</text>
 </g></g>`
    )
    .join('');
}

// The decision is a reading of existing objects, never another object in
// the catalog. A declared influence is distinct from a recorded write.
function decisionOverlay(model, task, a) {
  if (!task) return '';
  const { lens } = model,
    detail = a.impl ? resource(a.tab, a.impl) : null;
  const item = detail?.objects.length ? detail : null;
  const { x, y, w, h } = lens;
  const title = detail ? task.name + '　 /　' + detail.name : task.name;
  const results = task.run.results.filter(([, f]) => f.kind !== 'note');
  const state = task.run.status;
  const overview = task.actions.length ? task.actions.length + ' 个动作' : '暂未定义动作';
  const summary = running()
    ? results.length
      ? results
          .map(([, f]) => f.label + ' ' + (f.conflict ? '冲突' : f.pending ? '待核' : factText(f)))
          .join('　·　')
      : '当前修订没有判断记录'
    : overview;
  const hint = detail
    ? (running() ? statusLabel[evidence(detail.tab, detail.key, task).state] + ' · ' : '') +
      attributeHint(detail)
    : summary;
  const limit = Math.max(14, (w - 60) / 13.5);
  const status = running() && !detail ? ' · ' + statusLabel[state] : '';
  const recorded = (a, b) => !running() || task.run.index.arcs.has(a + '→' + b);
  const adjacent = [];
  for (const [name, ids] of [
    ['前置', task.upstream.filter((k) => recorded(k, task.id))],
    ['后续', task.downstream.filter((k) => recorded(task.id, k))],
  ]) {
    if (ids.length) adjacent.push(name + ' · ' + (ids.length === 1 ? label(ids[0]) : ids.length + ' 项决策'));
  }
  const heading = [title + status, ...(detail ? [] : adjacent)].join('　  /　  ');
  let arcs = '';
  function trace(k, kind, inbound) {
    const p = model.positions.get(k);
    if (!p) return;
    const path = inbound ? [k, task.id] : [task.id, k];
    const ev = item && running() ? evidence(item.tab, item.key, task) : null;
    if (running()) {
      if (item) {
        if (['absent', 'linked'].includes(ev.state) || item.tab === 'actions') return;
        if (
          inbound &&
          !ev.rows.some(([, f]) => (f.parents || []).some((key) => U.s.facts[key]?.object === k))
        )
          return;
        if (!inbound && !ev.rows.some(([, f]) => f.object === k && !f.pending && f.value != null)) return;
      } else if (!task.run.index.arcs.has(path.join('→'))) return;
    }
    const verts = inbound ? [p, lens] : [lens, p];
    const offset =
      (item ? item.reads : task.reads).includes(k) && (item ? item.writes : task.writes).includes(k)
        ? inbound
          ? -24
          : 24
        : 0;
    const d = cardPath(...verts, offset, model);
    const text = relation[kind] + ' · ' + label(k);
    arcs += `<g data-target="${esc(k)}"><title>${esc(text)}</title><path class="lp-wire ${kind} at-line dependency" data-relation="${kind}" stroke="${colors[kind]}" d="${d}" marker-end="url(#lp-${kind})"/><path class="lp-pulse" stroke="${colors[kind]}" d="${d}"/></g>`;
  }
  if (item?.def.sourceRef) {
    for (const id of item.owners) if (object(id)) trace(id, 'scope', true);
  } else {
    for (const k of item ? item.reads : task.reads) trace(k, 'read', true);
    for (const k of item ? item.writes : task.writes)
      trace(k, !item ? 'effect' : item.tab === 'functions' ? 'returns' : 'write', false);
  }
  const symbol = ic(detail ? decisionItems[detail.tab][1] : 'target', 18).replace(
    '<svg ',
    '<svg x="14" y="18" '
  );
  const target =
    a.tab !== 'decisions' ? `data-act="atTask" data-arg="${esc(task.key)}"` : `data-act="atDetails"`;
  return `<g class="lp-wires">${arcs}</g><g transform="translate(${x - w / 2} ${y - h / 2})" class="at-node ob-lens" ${target} role="button" tabindex="0" aria-label="${esc(heading + ' · ' + hint)}">
 <title>${esc(heading + ' · ' + hint)}</title>
 <rect width="${w}" height="${h}" rx="10"/>${symbol}
 <text x="42" y="21">${esc(fit(heading, limit))}</text><text class="ob-reason" x="42" y="41">${esc(fit(hint, limit))}</text>
 </g>`;
}

function renderNetwork(a, svg) {
  const task = openTask(a);
  const { ids, edges, topology } = networkScope(a, task);
  const width = Math.max(485, svg.clientWidth),
    height = Math.max(200, svg.clientHeight);
  const plain = settings().plain;
  const model = plain
    ? relationLayout(ids, topology, width, height, task)
    : layerLayout(visibleBands(), ids, width, height, !!task);
  const { positions } = model;
  svg.setAttribute('viewBox', `0 0 ${model.width} ${model.height}`);
  svg.classList.toggle('dense', edges.length > 32);
  const grouped = new Map();
  for (const [key, l] of edges) {
    const from = positions.get(l.from),
      to = positions.get(l.to);
    if (!from || !to) continue;
    from.degree = (from.degree || 0) + 1;
    if (from !== to) to.degree = (to.degree || 0) + 1;
    // Keep parallel and reverse links individually addressable.
    const token = JSON.stringify([l.from, l.to].sort());
    if (!grouped.has(token)) grouped.set(token, []);
    grouped.get(token).push([key, l, from, to]);
  }
  const lines = [];
  for (const pairs of grouped.values()) {
    for (const [i, [key, l, p, q]] of pairs.entries()) {
      const offset = (i - (pairs.length - 1) / 2) * Math.min(38, 104 / pairs.length);
      const route = cardPath(p, q, offset, model);
      const txt = label(l.from) + ' → ' + linkName(l) + ' → ' + label(l.to);
      lines.push(`<g data-act="atLink" data-arg="${esc(key)}" data-type="links" data-id="${esc(key)}" role="button" tabindex="0" class="at-connector at-node" aria-label="${esc('关系 · ' + txt)}" aria-pressed="${key === a.link}">
       <title>${esc(txt)}</title><path d="${route}" class="at-hit"/><path class="at-line" d="${route}" marker-end="url(#lp-link)"/></g>`);
    }
  }
  const icons = model.boxes.every((box) => box.w >= 166);
  const nodes = ids
    .map((k) => objectCard(k, positions.get(k), task, a.tab === 'objects' && a.select === k, icons))
    .join('');
  svg.innerHTML =
    markers('lp-') +
    `<g class="at-viewport">${plain ? '' : bandRows(model)}${lines.join('')}${decisionOverlay(model, task, a)}${nodes}</g>`;
  if (!running() && !a.noLabels) relationshipLabels(svg, model);
  if (!ids.length && !task)
    svg.innerHTML =
      '<text class="lp-no-objects" x="50%" y="50%" text-anchor="middle">当前范围还没有业务对象</text>';
}

function attributeHint(item) {
  if (item.tab === 'actions') return U.s.reading?.actions?.[item.key]?.outputs.join('、') || '动作说明';
  if (item.def.sourceRef) {
    const intro = (item.def.statement || '').split('\n').find((s) => s.trim() && !s.trim().startsWith('#'));
    return '判断 · ' + (intro?.trim() || '自然语言定义');
  }
  const name = (path) => {
    const id = objectForPath(path, item.key),
      key = path.split('.').at(-1);
    return id === path ? label(id) : (subject(id)?.properties || subject(id)?.results)?.[key]?.label || key;
  };
  const parts = [];
  if (item.fields.length) parts.push('读取 ' + item.fields.map(name).join('、'));
  if (item.changed?.length)
    parts.push((item.tab === 'functions' ? '返回 ' : '写入 ') + item.changed.map(name).join('、'));
  if (!parts.length && item.outputs?.length) parts.push('输出 ' + item.outputs.join('、'));
  return (
    parts.join(' → ') ||
    description(item.def) ||
    item.def.body
      ?.trim()
      .replace(/^# .*\n/, '')
      .trim()
      .split('\n')[0] ||
    item.name
  );
}

function taskHint(task) {
  if (!task) return projection().tasks.size ? '点对象看关系 · 点决策追踪路径' : '点对象查看属性和关系';
  if (!running())
    return task.name + ' · ' + task.reads.length + ' 项输入 · ' + task.actions.length + ' 个动作';
  const reads = task.reads.filter((key) => task.run.index.arcs.has(key + '→' + task.id));
  const writes = task.writes.filter((key) => task.run.index.arcs.has(task.id + '→' + key));
  return (
    '有依赖记录的输入 ' +
    reads.length +
    '/' +
    task.reads.length +
    ' · 影响对象 ' +
    writes.length +
    '/' +
    task.writes.length
  );
}
function highlight(board, a, type, key) {
  const model = projection();
  const task = type === 'decisions' ? model.tasks.get(key) : openTask(a);
  const focus = mappedFocus(type, key, task);
  const item = resource(type, key);
  const selected = type === 'decisions' || (item && !item.objects.length) ? task : null;
  const reads = selected?.reads || item?.reads || [];
  const writes = selected?.writes || item?.writes || [];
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
  }
  const hint = $('.lp-hover', board.closest('.at-center'));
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
          : taskHint(selected);
  hint.title = hint.textContent;
}

let resize;
export function mountMap(a, onReady) {
  const board = $('#at-graph'),
    svg = $('#lp-svg');
  if (!board || !svg) return;
  resize?.disconnect();
  // During a workspace or identity change the previous DOM can still receive
  // a focus or pointer event while its snapshot is already gone.
  const snapshot = U.s;
  const current = () => board.isConnected && U.s === snapshot && U.view === 'graph';
  const lock = () => highlight(board, a, a.tab, activeKey(a));
  let size;
  const redraw = () => {
    if (!current()) return;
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
  const previewNode = (e) => e.target.closest('.at-node[data-type], .lp-task-link, .dn-row');
  function preview(e) {
    if (!current() || activeKey(a) || e.pointerType === 'touch') return;
    const node = previewNode(e);
    if (!node || node.contains(e.relatedTarget)) return;
    highlight(board, a, node.dataset.type, node.dataset.id);
  }
  function clear(e) {
    if (!current() || activeKey(a)) return;
    const node = previewNode(e);
    if (node && !node.contains(e.relatedTarget)) lock();
  }
  for (const area of [board, $('.at-inspector'), $('.dn-panel')].filter(Boolean)) {
    area.addEventListener('pointerover', preview);
    area.addEventListener('pointerout', clear);
    area.addEventListener('focusin', preview);
    area.addEventListener('focusout', clear);
  }
  redraw();
  resize = new ResizeObserver(redraw);
  resize.observe(svg);
  // Reveal the current neighbourhood inside each lane without scrolling the page.
  for (const lane of $$('.lp-groups', board)) {
    const hit = $('.lp-picked', lane) || $('.lp-related:not(.lp-idle)', lane) || $('.lp-related', lane);
    if (!hit) continue;
    const box = lane.getBoundingClientRect(),
      r = hit.getBoundingClientRect();
    if (r.left < box.left || r.right > box.right)
      lane.scrollLeft += (r.left + r.right - box.left - box.right) / 2;
    if (r.top < box.top || r.bottom > box.bottom) lane.scrollTop += r.top - box.top - 4;
  }
}
