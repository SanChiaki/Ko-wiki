// The panorama follows declared link direction. Operations on a card are
// bindings, never extra ontology links. A single operation can be explored
// separately through its declared dependencies.
import { empty, esc, ic } from './ui.js';
import {
  concepts,
  distinct,
  graphData,
  label,
  linkName,
  neighborhood,
  object,
  objectForPath,
  title,
} from './definitions.js';

const operations = ['functions', 'actions'];
const binding = (type, key) => ({ type, key, id: type + ':' + key });
const bindings = (o) => operations.flatMap((type) => (o[type] || []).map((key) => binding(type, key)));
const name = (n) => (n.type === 'objects' ? label(n.key) : title(graphData()[n.type][n.key], n.key));

function operationMap(item) {
  const center = binding(item.tab, item.key);
  const nodes = new Map([[center.id, center]]),
    edges = [];
  function join(id, text, outgoing = false, type = 'objects') {
    const node = type === 'objects' ? { id, key: id, type } : binding(type, id);
    nodes.set(node.id, node);
    const [a, b] = outgoing ? [center.id, node.id] : [node.id, center.id];
    const old = edges.find((e) => e.a === a && e.b === b);
    if (old) old.text += ' · ' + text;
    else edges.push({ a, b, text, lit: true });
  }
  for (const k of item.owners) join(k, '绑定');
  const direct = new Set([...(item.def.uses || []), ...(item.def.reads || [])].map((p) => objectForPath(p)));
  for (const k of item.reads) join(k, direct.has(k) ? '读取' : '核验读取');
  for (const k of item.writes) join(k, item.tab === 'functions' ? '返回' : '写入', true);
  for (const k of item.criteria) join(k, '核验依据', false, 'functions');
  if (item.tab === 'functions') {
    for (const [k, v] of Object.entries(graphData().actions)) {
      if (v.criteria?.includes(item.key)) join(k, '用于核验', true, 'actions');
    }
  }
  return {
    nodes: [...nodes.values()].map((n) => ({ ...n, lit: true, selected: n === center, rows: [] })),
    edges,
    center: center.id,
  };
}

function panorama(a, item) {
  if (item && a.focus) return operationMap(item);
  const g = graphData(),
    link = g.links[a.link];
  const related = a.select ? neighborhood(a.select) : null;
  const active = item
    ? [...item.owners, ...item.reads, ...item.writes]
    : link
      ? [link.from, link.to]
      : related?.objects;
  const wanted = new Set(active || []);
  const used = new Set(),
    nodes = [];
  for (const [id, o] of Object.entries(g.objects)) {
    const lit = !active || wanted.has(id);
    if (a.focus && !lit) continue;
    const selected = !link && !item && a.select === id;
    const rows = a.focus && !selected ? [] : bindings(o);
    for (const row of rows) {
      used.add(row.id);
      row.selected = item?.tab === row.type && item?.key === row.key;
      row.lit = !active || selected || row.selected;
    }
    nodes.push({ id, key: id, type: 'objects', lit, selected, rows });
  }
  if (!a.focus)
    for (const type of operations)
      for (const key of Object.keys(g[type])) {
        const node = binding(type, key);
        if (used.has(node.id)) continue;
        const selected = item?.key === key && item?.tab === type;
        nodes.push({ ...node, lit: !active || selected, selected, rows: [] });
      }
  const edges = [];
  for (const [id, l] of Object.entries(g.links)) {
    const lit = !active || (link ? id === a.link : !item && related?.links.includes(id));
    if (a.focus && !lit) continue;
    edges.push({ id, a: l.from, b: l.to, text: linkName(l), lit, selected: id === a.link, role: l.role });
  }
  if (a.focus) {
    const byId = new Map(nodes.map((n) => [n.id, n]));
    for (const e of edges) {
      const n = byId.get(e.b);
      if (!n) continue;
      const declared = Object.keys(g.links[e.id].fields || {});
      n.fields = distinct([...(n.fields || []), ...declared]);
    }
  }
  return { nodes, edges, center: a.focus && !link ? a.select : '' };
}

function columns({ nodes, edges, center }) {
  const byId = new Map(nodes.map((n) => [n.id, n]));
  const adjacent = new Map(nodes.map((n) => [n.id, []]));
  for (const e of edges) {
    adjacent.get(e.a)?.push(e);
    if (e.a !== e.b) adjacent.get(e.b)?.push(e);
  }
  const peers = (n) =>
    adjacent
      .get(n.id)
      .map((e) => byId.get(e.a === n.id ? e.b : e.a))
      .filter(Boolean);
  // Keep bound objects together and place their related definitions on either side.
  const cols = [[], [], []],
    loose = [];
  for (const node of nodes) {
    const links = adjacent.get(node.id);
    node.linkCount = links.length;
    let col;
    if (center) {
      if (node.id === center) col = 1;
      else if (links.some((e) => (e.role === 'input' ? e.b === node.id : e.b === center))) col = 0;
      else col = 2;
    } else if (
      node.rows.length ||
      (links.some((e) => e.a === node.id && e.role === 'input') &&
        links.some((e) => e.a === node.id && e.role === 'output'))
    )
      col = 1;
    else if (links.some((e) => e.b === node.id && e.role === 'input')) col = 0;
    else if (links.some((e) => e.role === 'output')) col = 2;
    if (col === undefined) loose.push(node);
    else {
      node.col = col;
      cols[col].push(node);
    }
  }
  for (const node of loose) {
    const peer = peers(node).find((n) => n.col !== undefined);
    const min = Math.min(...cols.map((c) => c.length));
    node.col =
      peer && peer.col !== 1 && nodes.length > 3 ? peer.col : cols.findIndex((c) => c.length === min);
    cols[node.col].push(node);
  }
  // Sort each column by its neighbors' relative height, preserving ties.
  for (let pass = 0; pass < 5; pass++) {
    for (const col of cols)
      col.forEach((n, i) => {
        n.order = (i + 0.5) / col.length;
      });
    for (const n of nodes) {
      const others = peers(n);
      n.orderNext = (n.order + others.reduce((sum, x) => sum + x.order, 0)) / (others.length + 1);
    }
    for (const col of cols) col.sort((a, b) => a.orderNext - b.orderNext);
  }
  return cols.filter((c) => c.length);
}
const width = 184;
const gap = 114;
function arrange(map, mobile) {
  const cols = columns(map);
  const padding = map.edges.some((e) => e.a === e.b) ? 65 : 30;
  for (const n of map.nodes) {
    n.w = width;
    const count = n.rows.length + (n.fields?.length || 0);
    n.h = 58 + (count ? 7 + n.rows.length * 30 + (n.fields?.length || 0) * 24 : 0);
  }
  if (mobile) {
    const dense = cols.some((col) => col.length > 2);
    const w = 2 * width + (dense ? 114 : 56);
    let y = padding;
    for (const col of cols) {
      for (let i = 0; i < col.length; i += 2) {
        const row = col.slice(i, i + 2),
          h = Math.max(...row.map((n) => n.h));
        row.forEach((n, j) => {
          n.x =
            row.length === 1 && !dense
              ? (w - width) / 2
              : dense
                ? 31 + j * (width + 52)
                : 14 + j * (width + 28);
          n.y = y + (h - n.h) / 2;
          n.portable = dense;
        });
        y += h + 42;
      }
      y += 16;
    }
    return { width: w, height: y - 26 };
  }
  const heights = cols.map((col) => col.reduce((sum, n) => sum + n.h, 0));
  const height = Math.max(320, ...cols.map((col, i) => heights[i] + (col.length - 1) * 56 + 2 * padding));
  const idx = new Map(map.nodes.map((n) => [n.id, n.col]));
  const row = new Map();
  for (const col of cols) col.forEach((n, i) => row.set(n.id, i));
  const detour = map.edges.some(
    (e) => idx.get(e.a) === idx.get(e.b) && Math.abs(row.get(e.a) - row.get(e.b)) > 1
  );
  const left = detour ? 56 : 20;
  cols.forEach((col, i) => {
    const space =
      col.length === 1 ? 0 : Math.min(154, (height - 2 * padding - heights[i]) / (col.length - 1));
    let y = (height - heights[i] - space * (col.length - 1)) / 2;
    col.forEach((n) => {
      n.x = left + i * (width + gap);
      n.y = y;
      y += n.h + space;
    });
  });
  return { width: 2 * left + cols.length * width + (cols.length - 1) * gap, height };
}

// Route parallel (including opposite) links in separate lanes. A clickable
// path and a keyboard-accessible tree entry survive even if a caption won't fit.
function route(a, b, offset, nodes, mobile) {
  const ax = a.x + a.w / 2,
    bx = b.x + b.w / 2,
    ay = a.y + a.h / 2,
    by = b.y + b.h / 2;
  const curve = (x1, y1, x2, y2, x3, y3, x4, y4) => ({
    path: `M${x1} ${y1}C${x2} ${y2} ${x3} ${y3} ${x4} ${y4}`,
    x: (x1 + 3 * x2 + 3 * x3 + x4) / 8,
    y: (y1 + 3 * y2 + 3 * y3 + y4) / 8,
  });
  if (a === b)
    return curve(ax - 27, a.y - 2, ax - 57, a.y - 60 - offset, ax + 57, a.y - 60 - offset, ax + 27, a.y - 4);
  if (a.portable && Math.abs(ay - by) > Math.max(a.h, b.h) + 66) {
    const sign = ax < 220 ? 1 : -1;
    const step = bx !== ax ? sign : -sign;
    const x1 = ax + step * (a.w / 2 + 2),
      x2 = bx + (bx === ax ? step : -step) * (b.w / 2 + 4);
    const mid = x1 + step * (17 + Math.min(6, Math.abs(offset) / 6));
    return {
      path: `M${x1} ${ay} Q${mid} ${ay} ${mid} ${ay + Math.sign(by - ay) * 13}V${by - Math.sign(by - ay) * 13}Q${mid} ${by} ${x2} ${by}`,
      x: mid,
      y: (ay + by) / 2,
    };
  }
  if (ax === bx || (mobile && ay !== by)) {
    const sign = Math.sign(by - ay);
    const between = nodes.some(
      (n) => n !== a && n !== b && n.x === a.x && n.y > Math.min(a.y, b.y) && n.y < Math.max(a.y, b.y)
    );
    if (between && ax === bx) {
      const side = a.col === 0 ? -1 : 1;
      const x = ax + side * (a.w / 2 + 2),
        bend = x + side * 54 + offset;
      return curve(x, ay, bend, ay, bend, by, x + side * 3, by);
    }
    const start = ay + sign * (a.h / 2 + 2),
      end = by - sign * (b.h / 2 + 5);
    return curve(
      ax + offset * 0.6,
      start,
      ax + offset * 1.12,
      (start + end) / 2,
      bx + offset * 1.12,
      (start + end) / 2,
      bx + offset * 0.6,
      end
    );
  }
  const dir = Math.sign(bx - ax),
    start = ax + dir * (a.w / 2 + 2),
    end = bx - dir * (b.w / 2 + 5);
  const mid = (start + end) / 2;
  const y1 = ay + Math.max(8 - a.h / 2, Math.min(a.h / 2 - 8, offset * 0.55 + (by - ay) * 0.07));
  const y2 = by + Math.max(8 - b.h / 2, Math.min(b.h / 2 - 8, offset * 0.55 + (ay - by) * 0.07));
  if (Math.abs(bx - ax) > width + gap + 2) {
    const midCol = nodes.filter((n) => n.x > Math.min(a.x, b.x) && n.x < Math.max(a.x, b.x));
    const candidates = midCol.flatMap((n) => [n.y - 20, n.y + n.h + 20]);
    const y =
      candidates.sort((x, y) => Math.abs((ay + by) / 2 - x) - Math.abs((ay + by) / 2 - y))[0] ||
      (ay + by) / 2;
    const p = start + dir * gap * 0.5,
      q = end - dir * gap * 0.5;
    return {
      path: `M${start} ${y1} C${p} ${y1} ${p - dir * 20} ${y} ${p + dir * 20} ${y} H${q - dir * 20} C${q + dir * 20} ${y} ${q} ${y2} ${end} ${y2}`,
      x: mid,
      y,
    };
  }
  return curve(start, y1, mid, y1 + offset, mid, y2 + offset, end, y2);
}

function trim(text, max) {
  let s = '',
    length = 0;
  for (const ch of text) {
    length += ch.charCodeAt(0) > 255 ? 1 : 0.57;
    if (length > max) return s.slice(0, -1) + '…';
    s += ch;
  }
  return s;
}
const icon = (type, x, y, size) => ic(concepts[type][1], size).replace('<svg ', `<svg x="${x}" y="${y}" `);
function attributes(type, key, selected, caption) {
  const act = type === 'objects' ? 'atPick' : type === 'links' ? 'atLink' : 'atImpl';
  const arg = type === 'objects' || type === 'links' ? key : type + ':' + key;
  return `data-act="${act}" data-arg="${esc(arg)}" data-type="${type}" role="button" tabindex="0" aria-label="${esc(concepts[type][0] + ' · ' + caption)}" aria-pressed="${selected}"`;
}

function node(n) {
  const o = n.type === 'objects' && object(n.key),
    caption = name(n);
  const attrs = Object.keys(o?.properties || {}).length;
  const badge = o
    ? [
        o.role === 'decision' && '决策点',
        n.fields?.length
          ? n.fields.length + ' 个关联属性'
          : attrs
            ? attrs + ' 个属性'
            : n.linkCount + ' 条链接',
      ]
        .filter(Boolean)
        .join('  ·  ')
    : concepts[n.type][0];
  const fields = (n.fields || [])
    .map((key, i) => {
      const v = o.properties?.[key] || {};
      return `<g transform="translate(0 ${58 + i * 24})" class="at-prop"><title>${esc(v.label || key)}</title>
      <path d="M12 0H${n.w - 12}" stroke="#ecf1f9"/><text x="14" y="17" font-size="13">${esc(trim(v.label || key, 9.6))}</text>
      <text x="${n.w - 15}" y="17" text-anchor="end" font-size="12">${esc(trim(v.unit || '', 4))}</text></g>`;
    })
    .join('');
  const rows = n.rows
    .map((r, i) => {
      const text = name(r);
      return `<g transform="translate(8 ${58 + (n.fields?.length || 0) * 24 + i * 30})" class="at-node at-binding ont-${r.type} ${r.selected ? 'picked' : ''} ${r.lit ? '' : 'at-fade'}" ${attributes(r.type, r.key, r.selected, text)} data-owner="${esc(n.key)}">
      <title>${esc(text)}</title><rect width="${n.w - 16}" height="27" rx="6" class="at-bind-bg"/>
      ${icon(r.type, 8, 5.5, 16)}<text x="30" y="18.5" font-size="${text.length > 10 ? 12 : 13.5}" font-weight="570">${esc(trim(text, 11.2))}</text>
    </g>`;
    })
    .join('');
  return `<g transform="translate(${n.x} ${n.y})" class="at-card ont-${n.type} ${n.selected ? 'is-picked' : ''} ${n.lit ? '' : 'at-fade'}">
    <g class="at-node ${n.selected ? 'picked' : ''}" ${attributes(n.type, n.key, n.selected, caption)}>
    <title>${esc(caption)} · ${esc(badge)}</title>
    <rect width="${n.w}" height="${n.h}" rx="12" class="at-shape"/>
    <rect width="31" height="31" x="10" y="13" rx="9" class="at-icon-block"/>
    ${icon(n.type, 16, 19, 19)}
    <text x="50" y="25" font-size="15.5" font-weight="680" class="at-title">${esc(trim(caption, 8))}</text>
    <text x="50" y="44" font-size="12.8" class="at-subtitle">${esc(badge)}</text>
    ${fields}</g>${rows}
  </g>`;
}

function connectors(map, box, mobile) {
  const nodes = new Map(map.nodes.map((n) => [n.id, n]));
  const lanes = new Map();
  for (const e of map.edges) {
    const key = [e.a, e.b].sort().join('/');
    if (!lanes.has(key)) lanes.set(key, []);
    lanes.get(key).push(e);
  }
  const paths = [],
    tags = [],
    occupied = [...map.nodes];
  for (const group of lanes.values())
    for (const [i, e] of group.entries()) {
      const a = nodes.get(e.a),
        b = nodes.get(e.b);
      if (!a || !b) continue;
      const { path, x, y } = route(
        a,
        b,
        (i - (group.length - 1) / 2) * (a.x === b.x ? 108 : 34),
        map.nodes,
        mobile
      );
      const color = e.id ? 'links' : a.type !== 'objects' ? a.type : b.type;
      const caption = name(a) + ' → ' + e.text + ' → ' + name(b);
      const style = `ont-${color} ${e.lit ? '' : 'at-fade'} ${e.selected ? 'picked' : ''}`;
      paths.push(`<g class="at-node at-connector ${style}" ${e.id ? attributes('links', e.id, !!e.selected, caption) : ''}>
      <title>${esc(caption)}</title>
      <path d="${path}" class="at-hit"/>
      <path d="${path}" class="at-line ${e.id ? '' : 'dependency'}" marker-end="url(#head-${color})"/>
    </g>`);
      if (!e.lit) continue;
      const txt = trim(e.text, 7);
      const w = Math.max(
        45,
        Array.from(txt).reduce((n, c) => n + (c.charCodeAt(0) > 255 ? 13 : 7.25), 14)
      );
      if (
        x < w / 2 ||
        x + w / 2 > box.width ||
        y < 12 ||
        y > box.height - 12 ||
        occupied.some(
          (r) =>
            x + w / 2 > r.x - 3 && x - w / 2 < r.x + r.w + 3 && y + 12 > r.y - 2 && y - 12 < r.y + r.h + 2
        )
      )
        continue;
      occupied.push({ x: x - w / 2, y: y - 12, w, h: 24 });
      tags.push(`<g transform="translate(${x} ${y})" class="at-link-label ${style}" ${e.id ? `data-act="atLink" data-arg="${esc(e.id)}"` : ''} aria-hidden="true">
      <title>${esc(caption)}</title><rect x="${-w / 2}" y="-11" rx="6" height="22" width="${w}"/>
      <text text-anchor="middle" y="4.6" font-size="12.7" font-weight="560">${esc(txt)}</text>
    </g>`);
    }
  return paths.join('') + tags.join('');
}

export function ontologyMap(a, item, mobile) {
  const map = panorama(a, item);
  if (!map.nodes.length) return empty('还没有本体定义', '可导入一份候选或已发布的本体版本。', 'graph');
  const box = arrange(map, mobile);
  if (!mobile) {
    // A single link should not grow to the size of the entire canvas.
    const pad = Math.max(0, (608 - box.width) / 2);
    box.width += pad * 2;
    for (const n of map.nodes) n.x += pad;
  }
  const arrows = ['links', 'functions', 'actions']
    .map(
      (t) =>
        `<marker id="head-${t}" class="ont-${t}" markerUnits="userSpaceOnUse" markerWidth="10" markerHeight="10" refX="7" refY="4" orient="auto"><path d="M0 0L8 4L0 8Z" fill="var(--tone)"/></marker>`
    )
    .join('');
  return `<svg id="at-graph" class="at-svg" viewBox="0 0 ${box.width} ${box.height}" role="group" aria-label="对象、链接、函数与动作">
    <defs>${arrows}</defs><g class="at-viewport">${connectors(map, box, mobile)}${map.nodes.map(node).join('')}</g>
    </svg>`;
}
