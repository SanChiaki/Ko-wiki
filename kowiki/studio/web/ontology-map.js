// The diagram is a view. Only the gray catalog edges are formal ontology links.
// A decision opens a scoped set of definitions. The object network can be panned independently.
import { manyTasks } from './decision-directory.js';
import { clusters, pageSize, relationshipLabels, fit, objectCard } from './object-cards.js';
import { layerButton, settings, visibleBands } from './graph-settings.js';
import { relationLayout, layerLayout, cardPath } from './atlas-layout.js';
import { U, $, $$, esc, ic, btn } from './ui.js';
import {
  arc,
  decisionItems,
  graphData,
  functionType,
  subject,
  label,
  linkName,
  object,
  objectForPath,
  description,
  title,
} from './definitions.js';
import { running, projection, evidence, focusOf, resource, statusLabel, factText } from './projection.js';

const relation = {
  read: '读取',
  effect: '影响',
  scope: '适用范围',
  returns: '函数返回',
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
// List each function once. An action can reference shared checks.
function decisionNotes(task, focus, a) {
  if (!task) return '';
  const visible = (type) =>
    task[type].filter((k) => graphData()[type][k] && (!focus || focus[type].includes(k)));
  const actions = visible('actions').map((k) => resource('actions', k));
  const functions = visible('functions');
  // Keep a decision's object positions when opening the same item in project
  // records, even when only a subset of functions was actually used.
  const lanes = Math.min(3, Math.max(functions.length, actions.length));
  const item = (type, key) => {
    const def = graphData()[type][key];
    const state = evidence(type, key, task).state;
    const [kind, icon] = decisionItems[type];
    const tag = type === 'functions' ? functionType(def) : kind;
    const name = title(def, key);
    const version = type === 'functions' && def.version ? 'v' + def.version : '';
    return `<button class="at-node lp-entry ont-${type}" data-type="${type}" data-id="${esc(key)}" data-act="atImpl" data-arg="${esc(type + ':' + key)}"
     title="${esc([kind, name, version].filter(Boolean).join(' · '))}" aria-pressed="${a.tab === type && a.impl === key}">
     <b>${ic(icon, 14)}${tag}</b><span>${esc(name)}</span>${running() ? badgeState(type, state) : version ? `<small>${esc(version)}</small>` : ''}</button>`;
  };
  const why = functions.map((k) => item('functions', k));
  const rows = actions.map((it) => {
    const checks = it.criteria.filter((k) => functions.includes(k));
    const before = checks.length
      ? `<div class="ob-checks">${checks.map((k) => `<button class="fn-condition" title="${esc('提交前校验 · ' + title(graphData().functions[k], k))}" data-act="atImpl" data-arg="${esc('functions:' + k)}">${ic('check', 14)}${esc(title(graphData().functions[k], k))}</button>`).join('')}</div>${ic('arrow', 15)}`
      : '';
    return `<div class="ob-step">${before}${item('actions', it.key)}</div>`;
  });
  const section = (title, style, lines) =>
    lines.length
      ? `<section class="lp-shelf ${style}" aria-label="${title}">
  <h3>${title}<small>${lines.length} 项</small></h3><div class="lp-items scroll" style="--fn-rows:${lanes}" data-scroll="${style}-${esc(task.key)}">${lines.join('')}</div></section>`
      : '';
  if (running()) {
    const records = ['functions', 'actions'].flatMap((type) =>
      visible(type)
        .filter((k) => evidence(type, k, task).state !== 'absent')
        .map((k) => item(type, k))
    );
    return records.length
      ? `<div class="lp-shelves" style="--lanes:1">${section('关联记录', 'ob-records', records)}</div>`
      : '';
  }
  const sections = [
    section(decisionItems.functions[0], 'ob-basis', why),
    section(decisionItems.actions[0], 'ob-effects', rows),
  ].filter(Boolean);
  return sections.length
    ? `<div class="lp-shelves" style="--lanes:${sections.length}">${sections.join('')}</div>`
    : '';
}

function page(rows, index, limit, edges = false) {
  const action = edges ? 'atEdges' : 'atPage';
  const total = Math.ceil(rows.length / limit);
  const i = Math.min(index || 0, Math.max(total - 1, 0));
  const tools =
    total > 1
      ? `<div class="lp-pager"><button data-act="${action}" data-arg="-1" ${!i ? 'disabled' : ''}>${edges ? '上批链接' : '上一页'}</button><small>${i + 1} / ${total}</small><button data-act="${action}" data-arg="1" ${i + 1 === total ? 'disabled' : ''}>${edges ? '下批链接' : '下一页'}</button></div>`
      : '';
  return { rows: rows.slice(i * limit, (i + 1) * limit), tools };
}
function groupCards(list) {
  return `<div class="lp-clusters" aria-label="按模块和相邻链接浏览">${list
    .map(({ id, name, members, internal, external }) => {
      const sample = members.map(label).join('、');
      return `<button class="lp-cluster" data-act="atCluster" data-arg="${esc(id)}" title="${esc(name + ' · ' + sample)}">
    <div>${ic('stack', 16)}<b>${esc(label(id))}${members.length > 1 ? '等' : ''}</b><small>${members.length} 对象</small></div>
    <span>${esc(name)} · ${running() ? members.filter((k) => evidence('objects', k).rows.length).length + ' 个对象有记录' : internal + ' 组内链接 · ' + external + ' 跨组链接'}</span>
    <small>${esc(sample)}</small>
    </button>`;
    })
    .join('')}</div>`;
}

// Pick a readable window rather than shrinking hundreds of labels. A lookup
// always reaches its own neighbours, including objects in another cluster.
const edgePageSize = 28;
function networkScope(a, focus, task) {
  const g = graphData(),
    groups = clusters();
  const all = Object.keys(g.objects);
  // Always place objects using the pinned definitions. Missing evidence can
  // remove an arrow in the project view, but must not rearrange its endpoints.
  const topology = Object.entries(g.links);
  const links = running()
    ? topology
        .filter(([k]) => evidence('links', k, task).rows.length)
        .map(([key, link]) => {
          const [from, to] = arc(link);
          return [key, { ...link, from, to, label: '实际依赖' }];
        })
    : topology;
  const cluster = groups.find((c) => c.id === a.cluster);
  const narrowed = focus && (a.focus || groups.length);
  const back =
    groups.length && (activeKey(a) || cluster)
      ? '<button class="lp-group-back" data-act="atGroups">全部分组</button>'
      : '';
  if (groups.length && !cluster && !activeKey(a)) {
    const { rows, tools } = page(groups, a.groupPage, pageSize);
    return {
      ids: all,
      topology,
      edges: links,
      cards: groupCards(rows),
      groups: rows,
      nav: tools,
      scope:
        groups.length +
        ' 组 · ' +
        all.length +
        ' 对象 · ' +
        links.length +
        (running() ? ' 条实际依赖' : ' 条链接'),
    };
  }
  const pin = narrowed && !task && a.tab === 'objects' && a.select;
  const scope =
    task && !a.focus && groups.length ? task.objects : narrowed ? focus.objects : cluster?.members || all;
  const keys = pin && scope.includes(pin) ? scope.filter((k) => k !== pin) : scope;
  const chunk = page(
    keys,
    a.nearPage,
    groups.length ? (pin ? pageSize - 1 : pageSize) : Math.max(1, all.length)
  );
  const ids = pin ? [pin, ...chunk.rows] : chunk.rows;
  const set = new Set(ids);
  const pairs = links.filter(
    ([k, l]) =>
      set.has(l.from) && set.has(l.to) && (!narrowed || (task && !a.focus) || focus.links.includes(k))
  );
  // A dense module can have more edges than the small set of visible nodes.
  const paged = page(pairs, chunk.tools ? a.edgePage : a.nearPage, edgePageSize, !!chunk.tools);
  const edges = paged.rows;
  const used = running() ? ids.filter((k) => evidence('objects', k, task).rows.length).length : 0;
  const stats =
    (cluster && !activeKey(a) ? label(cluster.id) + '等 · ' : '') +
    (running()
      ? '有记录 ' + used + ' / ' + ids.length
      : ids.length + (ids.length < scope.length ? ' / ' + scope.length : '') + ' 个') +
    (!running() && task && task.dependencies.length ? ' · ' + task.dependencies.length + ' 条决策依赖' : '') +
    (task && !pairs.length
      ? ''
      : ' · ' + edges.length + (edges.length < pairs.length ? ' / ' + pairs.length : '') + ' 条链接');
  return { ids, edges, topology, nav: back + chunk.tools + paged.tools, scope: stats };
}

export function ontologyMap(a, searchBox, tools, directory) {
  const focus = currentFocus(a),
    scoped = a.focus && focus,
    task = openTask(a);
  const tasks = [...projection().tasks.values()].filter((t) => !scoped || focus.decisions.includes(t.key));
  const quick = !directory.panel && !manyTasks() && tasks.length > 0;
  const view = networkScope(a, focus, task);
  const layers = decisionNotes(task, scoped, a);
  const overview = `<div class="lp-task-band at-bar">
   ${searchBox}
   ${quick ? `<button data-act="dnToggle" class="lp-band-label" title="打开决策目录">追踪决策</button>${decisions(tasks, a)}` : directory.toggle}
   ${!quick && task ? `<span class="dn-context" title="${esc(task.name)}">${ic('target', 15)}${esc(task.name)}</span>` : ''}
   <div class="push"></div>${layerButton()}
   ${
     !view.cards
       ? `${running() ? '' : `<button class="ob-option" data-act="atLabels" aria-pressed="${!a.noLabels}">${ic('link', 15)}链接名称</button>`}
   ${!task && !settings().plain ? btn('atFoldAll', a.folded?.length ? '全部展开' : '按层聚合', 'stack', 'slim plain') : ''}`
       : ''
   }
   ${tools}
 </div>`;
  const controls =
    view.nav || view.cards
      ? `<div class="lp-graph-head"><span class="lp-object-count">${esc(view.scope)}</span>${view.nav}</div>`
      : '';
  return `<div class="lp-board ${task ? 'lp-expanded' : 'lp-overview'} ${running() ? 'in-run' : ''}" id="at-graph">
  ${overview}
  <div class="lp-network ${view.cards ? 'lp-grouped' : ''}">
  ${view.cards || ''}<svg class="at-svg" id="lp-svg" role="group" aria-label="${running() ? '项目取值与引用' : '对象及其链接'}"></svg>
  </div>
  ${layers}${controls}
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

function bandRows(model, task, grouped) {
  return model.rows
    .map((b) => {
      const side = model.left - 5,
        p = model.collapsed.get(b.index);
      const marker = ic(b.closed ? 'right' : 'down', 13).replace('<svg ', '<svg x="17" y="4" ');
      const title = `${grouped ? '查看' : b.closed ? '展开' : '收起'}${b.title} · ${b.ids.length} 类对象 · ${b.meaning}`;
      const trigger = task
        ? ''
        : ` data-act="atFold" data-arg="${b.index}" role="button" tabindex="0" ${grouped ? '' : 'aria-expanded="' + !b.closed + '"'} aria-label="${title}"`;
      const members = b.ids.slice(0, 12).map(label).join('、') + (b.ids.length > 12 ? '…' : '');
      const own = p?.internal ? ' · ' + p.internal + ' 条层内链接' : '';
      return `<g class="ob-band band-${b.index}">
 <rect class="ob-tint" x="9" y="${b.y - b.h / 2}" width="${model.width - 18}" height="${b.h}" rx="11"/>
 <g class="at-node ob-band-head" transform="translate(0 ${b.y})"${trigger}>
 <title>${task ? b.title + ' · ' + b.meaning : title}</title><rect x="12" y="-21" width="${side - 13}" height="42" rx="6"/>
 <text x="18" y="-4">${b.title}</text>${task ? '' : marker}
 <text class="ob-count" x="${task ? 18 : 34}" y="15">${b.ids.length} 类</text>
 </g>
 ${
   p
     ? `<g class="at-node ob-stack" transform="translate(${p.x} ${p.y})"${trigger}><title>${esc(members)}</title>
 <rect x="${-p.w / 2}" y="-18" width="${p.w}" height="36" rx="8"/>
 <text text-anchor="middle" y="5">${esc(fit(members, (p.w - 32) / 13 - own.length) + own)}</text></g>`
     : ''
 }</g>`;
    })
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
  const rule = description(subject(task.id)) || task.q?.acceptance || task.q?.question || '尚未补充判断依据';
  const summary = running()
    ? results.length
      ? results
          .map(([, f]) => f.label + ' ' + (f.conflict ? '冲突' : f.pending ? '待核' : factText(f)))
          .join('　·　')
      : '当前修订没有判断记录'
    : rule;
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

// Aggregate the visible page by neighbouring objects if role bands are off.
function groupLayout(groups, edges, width, height) {
  const members = new Map(groups.flatMap((g) => g.members.map((id) => [id, g.id])));
  const pairs = edges.map(([k, l]) => [k, { from: members.get(l.from), to: members.get(l.to) }]);
  const model = relationLayout(
    groups.map((g) => g.id),
    pairs,
    width,
    height,
    null
  );
  const positions = new Map();
  let headings = '';
  for (const g of groups) {
    const p = model.positions.get(g.id);
    p.band = g.id;
    p.closed = true;
    for (const id of g.members) positions.set(id, p);
    const text = label(g.id) + (g.members.length > 1 ? ' 等' : '');
    headings += `<g class="at-node ob-stack band-0" data-act="atCluster" data-arg="${esc(g.id)}" role="button" tabindex="0" transform="translate(${p.x} ${p.y})"><title>${esc(g.members.map(label).join('、'))}</title>
    <rect x="${-p.w / 2}" y="${-p.h / 2}" width="${p.w}" height="${p.h}" rx="8"/>
    <text text-anchor="middle" y="-4">${esc(fit(text, (p.w - 14) / 13))}</text>
    <text text-anchor="middle" y="14">${g.members.length} 类对象</text></g>`;
  }
  return { ...model, positions, headings };
}
function renderNetwork(a, svg) {
  const task = openTask(a),
    view = networkScope(a, currentFocus(a), task);
  const { ids, edges, cards } = view;
  const width = Math.max(485, svg.clientWidth),
    available = Math.max(200, svg.clientHeight);
  let model;
  if (settings().plain) {
    if (cards) {
      model = groupLayout(view.groups, view.topology, width, available);
    } else {
      const visible = new Set(ids);
      // Bound placement cost independently of the page of arrows on screen.
      const neighbours = view.topology.filter(([, l]) => visible.has(l.from) && visible.has(l.to));
      model = relationLayout(ids, neighbours.slice(0, edgePageSize), width, available, task);
    }
  } else {
    const bands = visibleBands();
    const closed = cards ? bands.map((b) => b.index) : task ? [] : a.folded || [];
    model = layerLayout(bands, ids, closed, width, available, !!task);
  }
  const { height, positions } = model;
  svg.setAttribute('viewBox', `0 0 ${width} ${height}`);
  const grouped = new Map();
  for (const [key, l] of edges) {
    const from = positions.get(l.from),
      to = positions.get(l.to);
    if (!from || !to) continue;
    if (from === to && from.closed) {
      from.internal = (from.internal || 0) + 1;
      continue;
    }
    const ends = [from.closed ? from.band : l.from, to.closed ? to.band : l.to];
    const token = JSON.stringify(ends);
    if (!grouped.has(token)) grouped.set(token, []);
    grouped.get(token).push([key, l, from, to]);
  }
  const lines = [];
  for (const pairs of grouped.values()) {
    const collapsed = pairs.some(([, l, p, q]) => p.closed || q.closed);
    for (const [i, [key, l, p, q]] of pairs.entries()) {
      if (collapsed && i) continue;
      const route = cardPath(p, q, collapsed ? 0 : (i - (pairs.length - 1) / 2) * 38, model);
      const multi = collapsed && pairs.length > 1;
      const txt = multi
        ? pairs.length + ' 条链接'
        : label(l.from) + ' → ' + linkName(l) + ' → ' + label(l.to);
      const target = multi
        ? `data-act="atRelations" data-arg="${esc(JSON.stringify(pairs.map(([k]) => k)))}" data-caption="${txt}"`
        : `data-act="atLink" data-arg="${esc(key)}" data-type="links" data-id="${esc(key)}"`;
      lines.push(`<g ${target} role="button" tabindex="0" class="at-connector at-node" aria-label="${esc('链接 · ' + txt)}" aria-pressed="${key === a.link}">
       <title>${esc(txt)}</title><path d="${route}" class="at-hit"/><path class="at-line" d="${route}" marker-end="url(#lp-link)"/></g>`);
    }
  }
  const nodes = ids
    .map((k) => {
      const p = positions.get(k);
      if (!p || p.closed) return '';
      p.degree = edges.filter(([, l]) => l.from === k || l.to === k).length;
      return objectCard(k, p, task, a.tab === 'objects' && a.select === k);
    })
    .join('');
  svg.innerHTML =
    markers('lp-') +
    `<g class="at-viewport">${settings().plain ? model.headings || '' : bandRows(model, task, !!cards)}${lines.join('')}${decisionOverlay(model, task, a)}${nodes}</g>`;
  if (!running() && (cards || !a.noLabels)) relationshipLabels(svg, model);
  if (!ids.length && !task)
    svg.innerHTML =
      '<text class="lp-no-objects" x="50%" y="50%" text-anchor="middle">当前范围还没有业务对象</text>';
}

function attributeHint(item) {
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
  if (!task)
    return projection().tasks.size ? '点对象看链接 · 点决策追踪路径' : '点对象查看属性和链接';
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
        ? label(key) + ' · ' + focus.links.length + ' 条链接'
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
  for (const lane of $$('.lp-groups, .lp-items', board)) {
    const hit = $('.lp-picked', lane) || $('.lp-related:not(.lp-idle)', lane) || $('.lp-related', lane);
    if (!hit) continue;
    const box = lane.getBoundingClientRect(),
      r = hit.getBoundingClientRect();
    if (r.left < box.left || r.right > box.right)
      lane.scrollLeft += (r.left + r.right - box.left - box.right) / 2;
    if (r.top < box.top || r.bottom > box.bottom) lane.scrollTop += r.top - box.top - 4;
  }
}
